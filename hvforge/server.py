"""llama-server lifecycle: start (or adopt), readiness, stop, VRAM coordination.

Readiness is `/health`: llama-server answers 503 while the model loads and
200 once it can serve. A server that is bound but still loading is adopted,
never doubled. Only processes whose image is llama-server.exe are killed.

GPU sharing: Backroom-Forge's text brain (llama-server on 127.0.0.1:8081)
and this vision server cannot both sit in a 16 GB card. When the vision
server needs VRAM that the text brain holds, it is stopped (the same swap
Backroom performs in the other direction); HERMES_VISION_NO_SWAP=1 turns
that into sharing: both stay loaded and llama.cpp's --fit offloads the
vision layers that do not fit to the CPU.
"""
from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from .common import (ACCURATE_LOG, ACCURATE_STATE_PATH, MODEL_ALIAS, MODELS_DIR, ROOT, RUNTIME_DIR, SERVER_LOG,
                     SERVER_STATE_PATH, FileLock, accurate_record, atomic_write_json, base_url, load_record,
                     local_urlopen, log, model_spec, read_json, rotate, run)
from .download import ensure_runtime
from .gpu import gpu_used_free_mib, need_mib

BACKROOM_TEXT_PORT = 8081
LOAD_DEADLINE_S = 900  # a cold HDD load was measured at ~4 min; only a dead process ends the wait early
SLOTS_UNKNOWN_GRACE_S = 60  # /slots unreadable this long -> assume idle


# ----------------------------------------------------------------- probes
CONNECT_PROBE_S = 0.3  # loopback accept() is kernel-level: a loaded or busy server connects well inside this


def port_open(port: int, timeout: float = CONNECT_PROBE_S) -> bool:
    """A raw TCP connect to 127.0.0.1. Windows retries SYN on a refused
    loopback port, so an HTTP request to a closed port costs ~2 s; this
    answers 'nothing listening' in at most `timeout`."""
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def health(port: int, timeout: float = 3) -> str:
    """'ok' (serving), 'loading' (503), or 'down' (nothing answering)."""
    if not port_open(port):
        return "down"
    try:
        with local_urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            return "ok" if r.status == 200 else "down"
    except urllib.error.HTTPError as e:
        return "loading" if e.code == 503 else "down"
    except Exception:
        return "down"


def server_up(rec: dict | None = None, timeout: float = 3) -> bool:
    rec = rec or load_record()
    return health(int(rec["port"]), timeout) == "ok"


def listening_pids(port: int, netstat_output: str) -> list[int]:
    """Every PID listening on `port` in `netstat -ano` output (pure). Windows
    lets two llama-servers bind one port (SO_REUSEADDR), so expect several.
    The state word is localized (LISTENING, ABHÖREN, ÉCOUTE...), so a TCP
    listener is recognized by its unbound foreign address instead."""
    pids: list[int] = []
    for ln in netstat_output.splitlines():
        parts = ln.split()
        if (len(parts) == 5 and parts[0].upper().startswith("TCP")
                and (parts[2] in ("0.0.0.0:0", "[::]:0") or parts[3].upper() == "LISTENING")):
            if parts[1].endswith(f":{port}") and parts[-1].isdigit():
                pid = int(parts[-1])
                if pid not in pids:
                    pids.append(pid)
    return pids


def port_pids(port: int) -> list[int]:
    if os.name != "nt":
        return []
    try:
        return listening_pids(port, run(["netstat", "-ano", "-p", "TCP"], timeout=30).stdout or "")
    except Exception:
        return []


def pid_image(pid: int) -> str:
    """Executable name of a PID ('' when gone/unknown)."""
    if os.name != "nt":
        return ""
    try:
        out = run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], timeout=30).stdout or ""
    except Exception:
        return ""
    line = out.strip().splitlines()[0] if out.strip() else ""
    return line.split('","')[0].strip('"') if line.startswith('"') else ""


def pid_cmdline(pid: int) -> str:
    """Full command line of a PID ('' when unknown)."""
    if os.name != "nt":
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
        except OSError:
            return ""
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"], timeout=30)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def is_llama(pid: int) -> bool:
    return pid_image(pid).lower() == "llama-server.exe"


def kill(pid: int) -> bool:
    if os.name == "nt":
        r = run(["taskkill", "/PID", str(pid), "/T", "/F"], timeout=60)
        return r.returncode == 0
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except ProcessLookupError:
        return False


# ------------------------------------------------------------------ args
def build_server_args(exe, rec: dict, main_gguf: Path, mmproj: Path) -> list[str]:
    """llama-server argv. Every value comes from the install record so a
    custom port/ctx/token budget survives restarts and autostart."""
    cache = str(rec["cache_type"])
    args = [str(exe), "-m", str(main_gguf), "--mmproj", str(mmproj),
            "-c", str(int(rec["ctx_size"])), "--host", "127.0.0.1", "--port", str(int(rec["port"])),
            # No -ngl: llama.cpp's default --fit puts every layer on the GPU when it
            # fits and offloads the rest when another model holds VRAM. A forced
            # -ngl 999 into a full card was measured crawling >12 min at load.
            "--alias", MODEL_ALIAS, "--flash-attn", "on",
            # One slot: with the default 4 the -c context is one KV pool shared by
            # every slot, and four image requests at once (~2000 tokens each)
            # overflowed it and all failed with "Context size has been exceeded".
            # One slot queues them instead and gives each the whole context.
            "--parallel", "1",
            "--image-min-tokens", str(int(rec["image_min_tokens"])),
            "--image-max-tokens", str(int(rec["image_max_tokens"])),
            "--cache-type-k", cache, "--cache-type-v", cache]
    # per-model flags (thinking off for Qwen3.5, Qwen sampling) from the pin
    args += list(model_spec(rec).server_extra)
    if rec.get("load_mode"):
        args += ["--load-mode", str(rec["load_mode"])]
    if int(rec.get("sleep_idle_seconds") or 0) > 0:
        args += ["--sleep-idle-seconds", str(int(rec["sleep_idle_seconds"]))]
    return args


def server_flags(rec: dict) -> list[str]:
    """The flags after -m/--mmproj, for sibling tools that spawn this model
    themselves (recorded in install.json as `server_flags`)."""
    return build_server_args("x", rec, Path("m"), Path("p"))[5:]


def model_paths(rec: dict) -> tuple[Path, Path]:
    if not rec.get("main_gguf"):
        raise RuntimeError("no install record — run: python hermes_vision.py install")
    return MODELS_DIR / rec["main_gguf"], MODELS_DIR / (rec.get("mmproj") or model_spec(rec).mmproj.name)


# --------------------------------------------------------------- lifecycle
def _accurate(rec: dict) -> bool:
    return rec.get("role") == "accurate"


def state_path(rec: dict) -> Path:
    """server.json belongs to the default model (Backroom reads its pid); the
    accurate model's server keeps its own state and log."""
    return ACCURATE_STATE_PATH if _accurate(rec) else SERVER_STATE_PATH


def log_path(rec: dict) -> Path:
    return ACCURATE_LOG if _accurate(rec) else SERVER_LOG


def sibling(rec: dict) -> dict | None:
    """The other vision server (default <-> accurate), or None if not set up."""
    main = load_record()
    if _accurate(rec):
        return main
    try:
        return accurate_record(main) if main.get("accurate_quant") else None
    except Exception:
        return None


def evict_sibling(rec: dict, wait_idle_s: int = 600) -> str:
    """Stop the other vision server when both would not fit the card. Never
    kills it mid-answer: waits (bounded) for it to go idle first."""
    other = sibling(rec)
    if not other or int(other["port"]) == int(rec["port"]):
        return ""
    if not [p for p in port_pids(int(other["port"])) if is_llama(p)]:
        return ""
    used, free = gpu_used_free_mib()
    need = need_mib(rec.get("quant") or "q8_0", int(rec["ctx_size"]), model_spec(rec))
    if 0 <= need <= free:
        return ""
    t0 = time.time()
    while busy(int(other["port"])) and time.time() - t0 < wait_idle_s:
        time.sleep(2)
    stop_server(other)
    which = "accurate" if _accurate(other) else "default"
    note = f"swapped out the {which} vision model on :{other['port']} to free VRAM"
    log(note)
    return note


def _wait_ready(port: int, proc: subprocess.Popen | None, pid: int | None, deadline_s: int) -> str:
    """Wait for 'ok'. Returns 'ok', 'exited' or 'timeout'; logs progress."""
    t0 = time.time()
    last = 0.0
    while time.time() - t0 < deadline_s:
        if proc is not None and proc.poll() is not None:
            return "exited"
        state = health(port, 5)
        if proc is None and pid and state == "down" and pid not in port_pids(port):
            return "exited"  # the adopted process died while loading
        if state == "ok":
            return "ok"
        if time.time() - last > 30:
            log(f"  waiting for model load... {time.time() - t0:.0f}s ({state})")
            last = time.time()
        time.sleep(2)
    return "timeout"


def _write_state(pid: int, args: list[str] | None, how: str, path: Path = SERVER_STATE_PATH) -> None:
    atomic_write_json(path, {
        "pid": pid, "args": args, "how": how,
        "started_at": datetime.now().isoformat(timespec="seconds")})


def busy(port: int) -> bool | None:
    """True while a llama-server is loading or any slot is processing a
    request (`/slots`); None when that cannot be read."""
    state = health(port)
    if state == "loading":
        return True
    if state == "down":
        return False
    try:
        with local_urlopen(f"http://127.0.0.1:{port}/slots", timeout=5) as r:
            slots = json.loads(r.read())
        return any(s.get("is_processing") for s in slots) if isinstance(slots, list) else None
    except Exception:
        return None


def make_room(rec: dict, wait_idle_s: int = 600) -> str:
    """Free VRAM the vision server needs from Backroom's text brain (8081).
    Never evicts it mid-request or mid-load: waits (bounded) until it is idle,
    so another agent's consult finishes instead of dying."""
    used, free = gpu_used_free_mib()
    need = need_mib(rec.get("quant") or "q8_0", int(rec["ctx_size"]), model_spec(rec))
    if free < 0 or free >= need:
        return ""
    holders = [p for p in port_pids(BACKROOM_TEXT_PORT) if is_llama(p)]
    if not holders:
        if need > used + free:  # bigger than the whole card: offload is the plan, not a failure
            log(f"{model_spec(rec).label} ({need} MiB) is larger than this card: llama.cpp --fit keeps "
                "the overflow in system RAM")
        else:
            log(f"warning: {free} MiB VRAM free, ~{need} MiB needed — expect a slow load or spill")
        return ""
    if os.environ.get("HERMES_VISION_NO_SWAP") == "1":
        log(f"HERMES_VISION_NO_SWAP=1: sharing the GPU with Backroom ({free} MiB free, ~{need} MiB needed) — "
            "llama.cpp --fit offloads what does not fit to the CPU (slower answers)")
        return "shared GPU (partial offload)"
    lock_path = backroom_gpu_lock()
    if lock_path and spawned_by_backroom():
        # Backroom runs `hermes_vision.py start` while it holds its GPU lock:
        # we are already serialised under it, and waiting on our own parent's
        # lock would deadlock until both sides time out.
        lock_path = None
    try:
        # Backroom-Forge starts/swaps its brains under this lock and takes a
        # request lease under it too: holding it means no new consult can
        # slip in between our idle check and the kill.
        with (FileLock(lock_path, timeout=wait_idle_s) if lock_path else contextlib.nullcontext()):
            return _evict_backroom_text(need, free, wait_idle_s)
    except TimeoutError:
        raise RuntimeError(f"GPU busy: Backroom held its GPU lock for {wait_idle_s}s (starting or swapping a "
                           "model) — retry when it is idle") from None


def spawned_by_backroom() -> bool:
    """True when Backroom-Forge launched this process (it then holds its GPU
    lock for us). BACKROOM_GPU_LOCK_HELD=1 says so explicitly; otherwise the
    parent's command line is checked."""
    if os.environ.get("BACKROOM_GPU_LOCK_HELD") == "1":
        return True
    try:
        return "backroom.py" in pid_cmdline(os.getppid()).lower()
    except Exception:
        return False


def backroom_root() -> Path | None:
    env = os.environ.get("HERMES_VISION_BACKROOM_ROOT")
    root = Path(env) if env else ROOT.parent / "Backroom-Forge"
    return root if root.is_dir() else None


def backroom_gpu_lock() -> Path | None:
    root = backroom_root()
    return root / ".runtime" / "gpu.lock" if root else None


def live_text_leases() -> int:
    """Backroom marks each in-flight (or about-to-start) text request with a
    lease file whose byte 0 is locked by the live owner. A lease we can lock
    belongs to a dead process: remove it. Mirrors Backroom's live_leases()."""
    root = backroom_root()
    lease_dir = root / ".runtime" / "leases" if root else None
    if not lease_dir or not lease_dir.is_dir():
        return 0
    live = 0
    for p in lease_dir.glob("text-*.lease"):
        try:
            with FileLock(p, timeout=0):
                pass
        except TimeoutError:
            live += 1
            continue
        except OSError:
            live += 1  # cannot even open it: in use
            continue
        try:
            p.unlink()
        except OSError:
            pass
    return live


def _evict_backroom_text(need: int, free: int, wait_idle_s: int) -> str:
    holders = [p for p in port_pids(BACKROOM_TEXT_PORT) if is_llama(p)]
    if not holders:  # it went away while we waited for the lock
        return ""
    t0, last, unknown_since = time.time(), -1e9, None
    while True:
        if live_text_leases():
            # A loaded-but-idle text server whose caller is about to send its
            # request looks idle on /slots; the lease says otherwise.
            state = True
        else:
            state = busy(BACKROOM_TEXT_PORT)
        # Evicting a busy server kills another agent's in-flight consult (and
        # its client just restarts it: observed live). Wait; never kill busy.
        if state is False:
            break
        if state is None:
            # /slots unreadable: assume busy, but a server started with its
            # slots endpoint disabled never answers it — after a minute of
            # silence, treat it as idle rather than blocking vision forever.
            unknown_since = unknown_since or time.time()
            if time.time() - unknown_since > SLOTS_UNKNOWN_GRACE_S:
                log("Backroom text server does not report its slots — treating it as idle")
                break
        else:
            unknown_since = None
        if time.time() - t0 > wait_idle_s:
            raise RuntimeError(f"GPU busy: Backroom's text server (:{BACKROOM_TEXT_PORT}) has been answering for "
                               f"{wait_idle_s}s and holds the VRAM vision needs — retry when it is idle")
        if time.time() - last > 30:
            log("Backroom text server is busy (loading or answering) — waiting for it to go idle")
            last = time.time()
        time.sleep(3)
    for p in holders:
        kill(p)
    for _ in range(20):
        time.sleep(1)
        if gpu_used_free_mib()[1] >= need or not port_pids(BACKROOM_TEXT_PORT):
            break
    note = f"stopped Backroom text server on :{BACKROOM_TEXT_PORT} to free VRAM ({free} MiB free, ~{need} MiB needed)"
    log(note)
    return note


def start_server(rec: dict | None = None) -> str:
    """Ensure the vision server is serving. Returns a short note of what ran.
    Serialised by a file lock: concurrent callers wait, then see it up."""
    rec = rec or load_record()
    if health(int(rec["port"])) == "ok":
        return "already up"
    with FileLock(RUNTIME_DIR / "start.lock"):
        return _start_locked(rec)


def _start_locked(rec: dict) -> str:
    port = int(rec["port"])
    if health(port) == "ok":
        return "already up (started by another caller)"
    main_gguf, mmproj = model_paths(rec)
    if rec.get("exists") and not _accurate(rec) and rec.get("server_flags") != server_flags(rec):
        # an upgrade changed the flags: keep install.json true for sibling spawners
        from .common import save_record
        rec["server_flags"] = server_flags(rec)
        save_record(rec)
        log("updated server_flags in install.json for this version")
    # Bound but not answering yet (autostart still loading, another agent's
    # start, Backroom's spawn): adopt it instead of racing a second process.
    bound = port_pids(port)
    llama = [p for p in bound if is_llama(p)]
    if bound and not llama:
        raise RuntimeError(f"port {port} is held by {pid_image(bound[0]) or 'another process'} "
                           f"(pid {bound[0]}) — stop it or reinstall with --port")
    if llama:
        log(f"llama-server already bound on :{port} (pid {llama[0]}) — waiting for it to finish loading")
        if _wait_ready(port, None, llama[0], LOAD_DEADLINE_S) == "ok":
            _write_state(llama[0], None, "adopted", state_path(rec))
            return "adopted a loading server"
        log("adopted server never became ready — restarting it")
        for p in llama:
            kill(p)
        time.sleep(2)
    if not main_gguf.exists() or not mmproj.exists():
        raise RuntimeError(f"model files missing ({main_gguf.name} / {mmproj.name}) — run: python hermes_vision.py download")
    exe = ensure_runtime()
    note = "; ".join(x for x in (evict_sibling(rec), make_room(rec)) if x)
    args = build_server_args(exe, rec, main_gguf, mmproj)
    slog = log_path(rec)
    slog.parent.mkdir(parents=True, exist_ok=True)
    rotate(slog, 10_000_000)
    for attempt in (1, 2):
        log(f"starting llama-server on {base_url(rec)} (attempt {attempt}, log: logs/{slog.name})")
        kwargs: dict = {}
        if os.name == "nt":
            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW: survives our exit, no console
            kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
        with open(slog, "ab") as lf:
            proc = subprocess.Popen(args, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    cwd=str(RUNTIME_DIR), close_fds=True, **kwargs)
        _write_state(proc.pid, args, "spawned", state_path(rec))
        t0 = time.time()
        res = _wait_ready(port, proc, proc.pid, LOAD_DEADLINE_S)
        if res == "ok":
            log(f"{'accurate ' if _accurate(rec) else ''}vision server up — model loaded in {time.time() - t0:.0f}s")
            return "; ".join(x for x in (note, f"started in {time.time() - t0:.0f}s") if x)
        tail = slog.read_bytes()[-2500:].decode("utf-8", "replace")
        if res == "timeout":
            kill(proc.pid)
            raise RuntimeError(f"vision server not ready after {LOAD_DEADLINE_S}s. Log tail:\n{tail}")
        if attempt == 1:
            # One retry: transient GPU/driver contention at logon, or another
            # tool killing a half-loaded server. A config error fails twice.
            log(f"llama-server exited early (code {proc.returncode}); retrying once")
            time.sleep(5)
            if health(port) == "ok":  # someone else brought one up meanwhile
                return "adopted a server started concurrently"
            # Whoever killed us usually did it to load their own model (Backroom's
            # text server swaps us out): check the VRAM again before reloading.
            note = "; ".join(x for x in (evict_sibling(rec), make_room(rec)) if x) or note
            continue
        raise RuntimeError(f"llama-server exited early twice (code {proc.returncode}). Log tail:\n{tail}")
    raise AssertionError("unreachable")


def stop_server(rec: dict | None = None) -> str:
    rec = rec or load_record()
    port = int(rec["port"])
    pids = set(p for p in port_pids(port) if is_llama(p))
    spath = state_path(rec)
    state = read_json(spath, {}) or {}
    spid = state.get("pid")
    if isinstance(spid, int) and is_llama(spid):
        pids.add(spid)
    if not pids:
        spath.unlink(missing_ok=True)
        if health(port) != "down":
            return f"something answers on :{port} but no llama-server pid was found — nothing killed"
        return "not running"
    for p in sorted(pids):
        log(f"stopping llama-server pid {p}: {'ok' if kill(p) else 'already gone'}")
    for _ in range(20):
        if not port_pids(port):
            break
        time.sleep(0.5)
    spath.unlink(missing_ok=True)
    return "stopped — VRAM freed" if health(port) == "down" else "warning: still answering after stop"


def server_info(rec: dict | None = None) -> dict:
    rec = rec or load_record()
    port = int(rec["port"])
    info = {"state": health(port), "base_url": base_url(rec), "pids": port_pids(port)}
    if info["state"] == "ok":
        try:
            with local_urlopen(f"http://127.0.0.1:{port}/props", timeout=5) as r:
                props = json.loads(r.read())
            info["model_path"] = props.get("model_path")
            info["build"] = props.get("build_info")
            info["slots"] = props.get("total_slots")
            info["sleeping"] = props.get("is_sleeping")
            info["modalities"] = props.get("modalities")
        except Exception:
            pass
    return info
