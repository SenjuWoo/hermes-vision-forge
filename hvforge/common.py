"""Paths, pinned artifacts, the install record, logging and process helpers.

The install record (`.runtime/install.json`) and server state file
(`.runtime/server.json`) are a contract: sibling tools (Backroom-Forge) read
`main_gguf`, `mmproj`, `ctx_size`, `port` and `server.json`'s `pid`, and find
the runtime by globbing `.runtime/**/llama-server.exe`. Keep those keys and
that layout stable; add keys, never rename them.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "hermes_vision.py"
MODELS_DIR = ROOT / "models"
RUNTIME_DIR = ROOT / ".runtime"
LOGS_DIR = ROOT / "logs"
TESTS_OUT = ROOT / "tests_out"
RECORD_PATH = RUNTIME_DIR / "install.json"
SERVER_STATE_PATH = RUNTIME_DIR / "server.json"
HERMES_PRIOR_PATH = RUNTIME_DIR / "hermes-prior.json"
RUNTIME_MANIFEST = RUNTIME_DIR / "runtime-manifest.json"
TOOL_LOG = LOGS_DIR / "hermes-vision.log"
SERVER_LOG = LOGS_DIR / "llama-server.log"

MODEL_ALIAS = "hermes-vision-uncensored"
MCP_NAME = "hermes-vision"


@dataclass(frozen=True)
class Artifact:
    name: str
    size: int
    sha256: str

    @property
    def gb(self) -> float:
        return round(self.size / 1e9, 2)


# ------------------------------------------------------------------ model pins
# Each model is pinned to an exact Hugging Face revision so `main` moving
# upstream can never swap weights under an existing install. Sizes and sha256
# come from the HF tree API for that revision (LFS oid == sha256 of the file).


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    repo: str
    revision: str
    quants: dict
    mmproj: Artifact
    kv_kib_per_token: int      # q8_0 KV estimate, for the VRAM fit check
    server_extra: tuple = ()   # llama-server flags this model needs

    @property
    def base(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}"


# Qwen's recommended non-thinking sampling for both families; without the
# presence penalty long tag lists were measured looping into "no_X, no_Y, ..."
# until the token cap (B1 bench, 2026-12-08). Clients still set temperature.
QWEN_SAMPLING = ("--top-k", "20", "--top-p", "0.8", "--presence-penalty", "1.5")

MODELS: dict[str, ModelSpec] = {
    # Default since 0.4.0: more accurate on explicit photographs (pose, anatomy,
    # who-is-where) than the 8B in a side-by-side on the same probes, same speed
    # class and VRAM. Thinking is switched off server-side: with it on, every
    # probe spent its whole token budget thinking and returned no answer.
    "qwen35-9b": ModelSpec(
        "qwen35-9b", "Qwen3.5-9B Uncensored Aggressive",
        "HauhauCS/Qwen3.5-9B-Uncensored-HauhauCS-Aggressive", "0a41c68809d375475f954be12ba7c40efa56c2a9",
        {"q8_0": Artifact("Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q8_0.gguf", 9527501184,
                          "99e7f2201c0046b05d2825e4d8be6a2efad2b87b071cd55d37bdd9fbe201a58b"),
         "q6_k": Artifact("Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q6_K.gguf", 7359259008,
                          "c0ba7beb68fd3fe47891bd549486d38dcf62d00817296ea314ad37017f5a4986"),
         "q4_k_m": Artifact("Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf", 5627044224,
                            "2ca636d9e81d3d23ca9b60c234fe185d30ec082eeba69ce770fdb0c76559a4f5")},
        Artifact("mmproj-Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-BF16.gguf", 921704448,
                 "05f662501f8bd45607b079723a3e238a4e888fd085a10a53f4057a0e250f6934"),
        # hybrid attention: only every 4th layer keeps a KV cache
        kv_kib_per_token=24, server_extra=("--reasoning-budget", "0") + QWEN_SAMPLING),
    "qwen3vl-8b": ModelSpec(
        "qwen3vl-8b", "Qwen3-VL-8B Uncensored Aggressive",
        "HauhauCS/Qwen3VL-8B-Uncensored-HauhauCS-Aggressive", "131a3da6324520b0471196ed0012386d701543a6",
        {"q8_0": Artifact("Qwen3VL-8B-Uncensored-HauhauCS-Aggressive-Q8_0.gguf", 8709519456,
                          "5ab780e687ee9fcfcfa4bcc83fd6f749dce55039eddb76d8b3817d63c9ebeee9"),
         "q6_k": Artifact("Qwen3VL-8B-Uncensored-HauhauCS-Aggressive-Q6_K.gguf", 6725900384,
                          "0447bbaea9f2844b9ca5fa975c04d56d44a5e53deb37ae4497e46194fde508cf"),
         "q4_k_m": Artifact("Qwen3VL-8B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf", 5027784800,
                            "56ffae5a3741a9d46ee88520c4511fbc610d7ff67d0f8e7e4dd98b102fe5f016")},
        Artifact("Qwen3VL-8B-Uncensored-HauhauCS-Aggressive-mmproj-f16.gguf", 1162568832,
                 "a36cc092c85e262bc7339a81c4940bd8866e27a1eb004a8ceb2f03a3d9b8a2b8"),
        # 36 layers x 8 KV heads x 128 dims x K+V at q8_0
        kv_kib_per_token=76, server_extra=QWEN_SAMPLING),
}
DEFAULT_MODEL = "qwen35-9b"
LEGACY_MODEL = "qwen3vl-8b"  # what installs from before 0.4.0 (no "model" key) hold


def model_spec(rec_or_key) -> ModelSpec:
    """The ModelSpec for an install record (or a model key). A record without a
    model key predates 0.4.0 and therefore holds the 8B."""
    key = rec_or_key if isinstance(rec_or_key, str) else (rec_or_key.get("model") or LEGACY_MODEL)
    if key not in MODELS:
        raise ValueError(f"unknown model {key!r}; choose one of {', '.join(MODELS)}")
    return MODELS[key]


# ---------------------------------------------------------------- runtime pin
# Official ggml-org release asset; sha256 is the GitHub asset digest.
LLAMA_TAG = "b13056"
LLAMA_BUILD = 13056  # what `llama-server --version` reports as "build N"
LLAMA_ZIP = Artifact(f"llama-{LLAMA_TAG}-bin-win-vulkan-x64.zip", 38717198,
                     "c969971b327c8d7b64f28a7d685fda22a94edaeb67e2710d5ff70937adcb20c5")
LLAMA_ZIP_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/{LLAMA_ZIP.name}"

# ------------------------------------------------------------ server defaults
DEFAULTS = {
    "port": 8080,
    "ctx_size": 8192,
    # Qwen-VL needs >=1024 image tokens for reliable detail/grounding (llama.cpp
    # warns below that); small crops are upscaled server-side to this floor.
    "image_min_tokens": 1024,
    # ~1280x720-equivalent cap (llama.cpp default 2116): bounds encoder/KV
    # memory and latency on multi-megapixel originals; aspect preserved.
    "image_max_tokens": 1280,
    "cache_type": "q8_0",
    # Unload weights from VRAM after this many idle seconds; the process keeps
    # the port and reloads on the next request (0 = never sleep).
    "sleep_idle_seconds": 600,
    "vision_timeout": 300,
}


# ------------------------------------------------------------------- logging
_log_lock = threading.Lock()
_stdout_is_protocol = False  # True while serving MCP: stdout carries JSON-RPC only


def set_protocol_stdout(on: bool) -> None:
    global _stdout_is_protocol
    _stdout_is_protocol = on


def log(msg: str) -> None:
    """Console line plus a timestamped copy in logs/hermes-vision.log, so a
    hidden (pythonw/autostart/MCP) run still leaves evidence of what failed."""
    line = f"[hermes-vision] {msg}"
    stream = sys.stderr if _stdout_is_protocol else sys.stdout
    with _log_lock:
        if stream is not None:  # pythonw has no console streams
            try:
                print(line, file=stream, flush=True)
            except (OSError, ValueError, UnicodeEncodeError):
                try:
                    print(line.encode("ascii", "replace").decode(), file=stream, flush=True)
                except Exception:
                    pass
        if os.environ.get("HERMES_VISION_FILE_LOG") == "0":  # tests keep the real log clean
            return
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            rotate(TOOL_LOG, 2_000_000)
            with open(TOOL_LOG, "a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
        except OSError:
            pass


def rotate(path: Path, max_bytes: int) -> None:
    """Keep one previous generation (`<name>.1`) once a log passes max_bytes."""
    try:
        if path.exists() and path.stat().st_size > max_bytes:
            old = path.with_name(path.name + ".1")
            old.unlink(missing_ok=True)
            path.rename(old)
    except OSError:
        pass  # a log held open by a running server is rotated on its next start


def run(cmd, *, env=None, timeout=600, cwd=None) -> subprocess.CompletedProcess:
    """Captured, text-mode subprocess with no console window on Windows."""
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run([str(c) for c in cmd], env=env, timeout=timeout, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, **kw)  # never block on a prompt


def console_python() -> str:
    """The interpreter other tools should launch us with: python.exe, never
    pythonw.exe (an MCP server needs real stdio)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        alt = exe.with_name("python.exe")
        if alt.exists():
            return str(alt)
    return str(exe)


_LOCAL_OPENER = None


def local_urlopen(url_or_req, timeout: float):
    """urlopen for the loopback llama-servers that ignores HTTP(S)_PROXY:
    urllib would otherwise route 127.0.0.1 through a configured proxy (unless
    NO_PROXY lists it) and every health check would report the server down.
    Remote downloads keep using urllib.request.urlopen (proxy-aware)."""
    global _LOCAL_OPENER
    import urllib.request
    if _LOCAL_OPENER is None:
        _LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return _LOCAL_OPENER.open(url_or_req, timeout=timeout)


class FileLock:
    """Cross-process exclusive lock on a file (msvcrt on Windows, fcntl
    elsewhere). Serialises server starts between several MCP instances, the
    CLI and logon autostart so only one process ever spawns the server."""

    def __init__(self, path: Path, timeout: float = 1200):
        self.path, self.timeout, self.fh = path, timeout, None

    def __enter__(self):
        import time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+b")
        t0 = time.time()
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() - t0 > self.timeout:
                    self.fh.close()
                    raise TimeoutError(f"timed out waiting for {self.path.name}")
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()


# -------------------------------------------------------------------- record
def atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_record() -> dict:
    """The install record merged over defaults (older records gain new keys).
    `exists` tells callers whether an install actually happened."""
    raw = read_json(RECORD_PATH, None)
    rec = dict(DEFAULTS)
    rec.update({"quant": None, "main_gguf": None, "mmproj": None, "model": None})
    if isinstance(raw, dict):
        rec.update({k: v for k, v in raw.items() if v is not None})
        rec["model"] = rec.get("model") or LEGACY_MODEL
    rec["exists"] = isinstance(raw, dict)
    rec["model_alias"] = MODEL_ALIAS
    rec["base_url"] = f"http://127.0.0.1:{int(rec['port'])}/v1"
    return rec


def save_record(rec: dict) -> None:
    from . import __version__
    out = {k: v for k, v in rec.items() if k != "exists"}
    out["model_alias"] = MODEL_ALIAS
    out["base_url"] = f"http://127.0.0.1:{int(out['port'])}/v1"
    out["llama_tag"] = LLAMA_TAG
    spec = model_spec(out.get("model") or DEFAULT_MODEL)
    out["model"] = spec.key
    out["mmproj"] = out.get("mmproj") or spec.mmproj.name  # Backroom reads it
    out["hf_repo"] = spec.repo
    out["hf_revision"] = spec.revision
    out["forge_version"] = __version__
    out.setdefault("installed_at", datetime.now().isoformat(timespec="seconds"))
    out["updated_at"] = datetime.now().isoformat(timespec="seconds")
    atomic_write_json(RECORD_PATH, out)


def base_url(rec: dict) -> str:
    return f"http://127.0.0.1:{int(rec['port'])}/v1"
