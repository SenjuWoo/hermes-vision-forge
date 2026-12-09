"""Resumable, verified downloads of the pinned model files and llama.cpp runtime.

Every file is checked against its pinned size and sha256. A verified file is
remembered in the install record by (size, mtime) so later runs skip the
multi-GB re-hash; a file that changed on disk is hashed again.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

from . import __version__
from .common import (LLAMA_BUILD, LLAMA_TAG, LLAMA_ZIP, LLAMA_ZIP_URL, MODELS_DIR, ModelSpec,
                     RUNTIME_DIR, RUNTIME_MANIFEST, Artifact, atomic_write_json, log, read_json, run)

USER_AGENT = f"HermesVisionForge/{__version__}"


def sha256_file(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _stamp(path: Path) -> list:
    st = path.stat()
    return [st.st_size, int(st.st_mtime)]


def verify(path: Path, art: Artifact, cache: dict | None = None) -> bool:
    """True when `path` matches the pinned size + sha256 (cached by size/mtime)."""
    if not path.exists() or path.stat().st_size != art.size:
        return False
    key = path.name
    if cache is not None and cache.get(key) == _stamp(path) + [art.sha256]:
        return True
    log(f"verifying sha256 of {path.name} ({art.gb} GB)...")
    t0 = time.time()
    ok = sha256_file(path) == art.sha256
    log(f"  {'OK' if ok else 'MISMATCH'} in {time.time() - t0:.0f}s")
    if ok and cache is not None:
        cache[key] = _stamp(path) + [art.sha256]
    return ok


def _curl(url: str, part: Path) -> None:
    curl = shutil.which("curl")
    if not curl:
        raise FileNotFoundError("curl")
    cmd = [curl, "-fL", "--retry", "5", "--retry-delay", "5", "--retry-all-errors",
           "-A", USER_AGENT, "-o", str(part), url]
    if part.exists() and part.stat().st_size > 0:
        cmd[1:1] = ["-C", "-"]
    subprocess.run(cmd, check=True)


def _urllib(url: str, part: Path) -> None:
    """Stdlib fallback with HTTP Range resume."""
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if have:
        req.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(req, timeout=60) as r:
        mode = "ab" if have and r.status == 206 else "wb"
        with open(part, mode) as fh:
            shutil.copyfileobj(r, fh, 8 * 1024 * 1024)


def fetch(url: str, dest: Path, art: Artifact, cache: dict | None = None) -> Path:
    """Download `url` to `dest` unless a verified copy is already there.
    Bytes land in `<dest>.part` and are renamed only after the hash matches,
    so an interrupted or corrupt download never looks installed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if verify(dest, art, cache):
        log(f"present and verified: {dest.name}")
        return dest
    part = dest.with_name(dest.name + ".part")
    if dest.exists():
        # Legacy partial (old versions wrote straight to dest): resume from it.
        if dest.stat().st_size < art.size and not part.exists():
            dest.rename(part)
        else:
            dest.unlink()
    if part.exists() and part.stat().st_size > art.size:
        part.unlink()
    for attempt in (1, 2):
        log(f"downloading {dest.name} ({art.gb} GB){' — resuming' if part.exists() else ''}...")
        try:
            _curl(url, part)
        except FileNotFoundError:
            _urllib(url, part)
        except subprocess.CalledProcessError as e:
            if attempt == 2:
                raise RuntimeError(f"download failed ({e.returncode}): {url}") from e
            log(f"curl exit {e.returncode}; retrying once")
            continue
        if part.stat().st_size == art.size and sha256_file(part) == art.sha256:
            part.replace(dest)
            if cache is not None:
                cache[dest.name] = _stamp(dest) + [art.sha256]
            log(f"downloaded and verified: {dest.name}")
            return dest
        log(f"{dest.name}: size/hash mismatch after download — restarting from zero")
        part.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name} failed verification twice — check disk/network, then re-run")


def download_model(spec: ModelSpec, quant: str, cache: dict | None = None) -> tuple[Path, Path]:
    art = spec.quants[quant]
    main = fetch(f"{spec.base}/{art.name}", MODELS_DIR / art.name, art, cache)
    mmproj = fetch(f"{spec.base}/{spec.mmproj.name}", MODELS_DIR / spec.mmproj.name, spec.mmproj, cache)
    return main, mmproj


# ------------------------------------------------------------------- runtime
def find_llama_server() -> Path | None:
    if not RUNTIME_DIR.is_dir():
        return None
    hits = sorted(RUNTIME_DIR.rglob("llama-server.exe"))
    return hits[0] if hits else None


def runtime_build(exe: Path) -> int | None:
    """Build number from `llama-server --version` ("version: ... (build 13056, ...)")."""
    try:
        r = run([exe, "--version"], timeout=30)
    except Exception:
        return None
    import re
    m = re.search(r"build (\d+)", (r.stdout or "") + (r.stderr or ""))
    return int(m.group(1)) if m else None


def ensure_runtime() -> Path:
    """The pinned llama.cpp build in .runtime/, replacing a different build."""
    exe = find_llama_server()
    if exe:
        build = runtime_build(exe)
        if build == LLAMA_BUILD:
            return exe
        log(f"llama.cpp runtime is build {build}, pinned {LLAMA_BUILD} — replacing")
        _remove_runtime_files()
    log(f"downloading llama.cpp {LLAMA_TAG} (Vulkan x64) from ggml-org...")
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RUNTIME_DIR / LLAMA_ZIP.name
    fetch(LLAMA_ZIP_URL, zip_path, LLAMA_ZIP)
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        for n in names:  # refuse path traversal from a tampered archive
            if Path(n).is_absolute() or ".." in Path(n).parts:
                raise RuntimeError(f"unsafe path in runtime zip: {n}")
        z.extractall(RUNTIME_DIR)
    zip_path.unlink(missing_ok=True)
    atomic_write_json(RUNTIME_MANIFEST, {"tag": LLAMA_TAG, "files": names})
    exe = find_llama_server()
    if not exe:
        raise RuntimeError(f"llama-server.exe not found after extracting {LLAMA_ZIP.name}")
    log(f"llama.cpp ready: {exe.name} (build {runtime_build(exe)})")
    return exe


def _remove_runtime_files() -> None:
    """Delete only files a previous runtime extraction created (manifest), or
    the known llama.cpp binaries when an old install left no manifest."""
    man = read_json(RUNTIME_MANIFEST, {}) or {}
    files = man.get("files") or [p.name for p in RUNTIME_DIR.iterdir()
                                 if p.is_file() and (p.suffix.lower() in (".exe", ".dll")
                                                     or p.name.startswith("LICENSE"))]
    for n in files:
        try:
            (RUNTIME_DIR / n).unlink(missing_ok=True)
        except OSError as e:
            raise RuntimeError(f"cannot replace runtime file {n} ({e}) — stop the vision server first") from e
    RUNTIME_MANIFEST.unlink(missing_ok=True)
