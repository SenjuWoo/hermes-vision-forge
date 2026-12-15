"""The on-demand accurate model (UNSEEN Gemma-4-26B-A4B NSFW).

`describe(..., accurate=True)` swaps it in on its own port (stopping the
default model when both do not fit the card), answers, and leaves a detached
watcher behind that swaps the default model back once the accurate one has
been idle for `accurate_idle_restore_seconds` — so Hermes, which talks to the
default port directly, gets its vision back without anyone asking.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from .common import (ACCURATE_MODEL, ACCURATE_MODELS, RUNTIME_DIR, SCRIPT, FileLock, accurate_record,
                     console_python, load_record, log, pick_accurate_quant, save_record)

LAST_USE = RUNTIME_DIR / "accurate-last-use"
SWAP_LOCK = RUNTIME_DIR / "swap-back.lock"


def available(rec: dict | None = None) -> bool:
    rec = rec or load_record()
    if not rec.get("accurate_quant"):
        return False
    from .common import MODELS_DIR
    spec = ACCURATE_MODELS[ACCURATE_MODEL]
    return (MODELS_DIR / spec.quants[rec["accurate_quant"]].name).exists() and (MODELS_DIR / spec.mmproj.name).exists()


def install(quant: str | None = None) -> str:
    """Download + verify the accurate model; record it. Does not start it."""
    from .download import download_model, ensure_runtime
    from .gpu import gpu_vram_mib
    rec = load_record()
    if not rec["exists"]:
        raise RuntimeError("install the forge first: python hermes_vision.py install")
    spec = ACCURATE_MODELS[ACCURATE_MODEL]
    total, name = gpu_vram_mib()
    quant = (quant or rec.get("accurate_quant") or pick_accurate_quant(total)).lower().replace("-", "_")
    if quant not in spec.quants:
        raise ValueError(f"unknown accurate quant {quant!r}; choose one of {', '.join(spec.quants)}")
    art = spec.quants[quant]
    log(f"accurate model: {spec.label} {quant} ({art.gb} GB + projector {spec.mmproj.gb} GB) for {name} ({total} MiB)")
    cache = rec.get("verified") or {}
    download_model(spec, quant, cache)
    ensure_runtime()
    rec.update({"accurate_quant": quant, "verified": cache})
    save_record(rec)
    return quant


def _stop_accurate(rec: dict) -> str:
    """Stop the accurate server on its own port if one runs (never the default)."""
    from .server import health, is_llama, port_pids, stop_server
    try:
        arec = accurate_record(rec)
    except RuntimeError:  # record lost the quant: stop by port only
        arec = dict(rec, role="accurate", port=int(rec["accurate_port"]))
    port = int(arec["port"])
    if health(port) == "down" and not [p for p in port_pids(port) if is_llama(p)]:
        return "not running"
    return stop_server(arec)


def remove() -> dict:
    """Delete the accurate model's files (every pinned quant + its projector),
    drop its keys from the install record and report the bytes freed. The
    default model, its record keys and the Backroom contract are untouched."""
    from .common import MODELS_DIR
    rec = load_record()
    spec = ACCURATE_MODELS[ACCURATE_MODEL]
    stopped = _stop_accurate(rec) if rec.get("accurate_quant") else "not installed"
    names = [a.name for a in spec.quants.values()] + [spec.mmproj.name]
    removed, freed = [], 0
    for name in names:
        p = MODELS_DIR / name
        for f in (p, p.with_name(p.name + ".part")):
            if f.exists():
                size = f.stat().st_size
                f.unlink()
                removed.append(f.name)
                freed += size
    verified = dict(rec.get("verified") or {})
    popped = [n for n in names if verified.pop(n, None) is not None]
    changed = bool(popped) or bool(rec.get("accurate_quant"))
    if changed and rec["exists"]:
        rec["verified"] = verified
        rec["accurate_quant"] = None
        save_record(rec)
    LAST_USE.unlink(missing_ok=True)
    log(f"accurate model removed: {len(removed)} file(s), {freed / 1e9:.2f} GB freed; server {stopped}"
        if removed or changed else "accurate model was not installed — nothing removed")
    return {"ok": True, "removed": removed, "freed_bytes": freed, "record_keys_dropped": popped
            + (["accurate_quant"] if changed else []), "server": stopped}


def mark_used() -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    LAST_USE.write_text(str(time.time()), encoding="utf-8")


def spawn_swap_back() -> None:
    """Start the detached idle watcher unless one is already running."""
    try:
        with FileLock(SWAP_LOCK, timeout=0):
            pass
    except TimeoutError:
        return  # a watcher holds the lock
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    subprocess.Popen([console_python(), str(SCRIPT), "swap-back"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)


def swap_back_loop(poll_s: float = 10) -> int:
    """Wait until the accurate server is idle long enough, stop it, restart the
    default model. One watcher at a time (lock); exits if the server is gone."""
    from .server import busy, health, start_server, stop_server
    try:
        lock = FileLock(SWAP_LOCK, timeout=0).__enter__()
    except TimeoutError:
        return 0
    try:
        while True:
            main = load_record()
            arec = accurate_record(main)
            idle_s = int(main.get("accurate_idle_restore_seconds") or 300)
            if health(int(arec["port"])) == "down":
                return 0
            try:
                last = float(LAST_USE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                last = 0.0
            if time.time() - last >= idle_s and busy(int(arec["port"])) is False:
                log(f"accurate model idle for {idle_s}s — swapping the default vision model back")
                log(stop_server(arec))
                if health(int(main["port"])) == "down":
                    log(start_server(main))
                return 0
            time.sleep(poll_s)
    finally:
        lock.__exit__(None, None, None)


def describe(images: list[str], prompt: str = "", mode: str = "describe", max_tokens: int = 1024) -> dict:
    from . import vision
    rec = load_record()
    if not available(rec):
        raise RuntimeError("accurate model not installed — run: python hermes_vision.py install-accurate")
    arec = accurate_record(rec)
    mark_used()
    try:
        r = vision.describe(images, prompt, mode, max_tokens, rec=arec)
    finally:
        mark_used()
        if os.environ.get("HERMES_VISION_NO_SWAP_BACK") != "1":
            try:
                spawn_swap_back()
            except Exception as e:  # restore is best effort; the next default call restarts it anyway
                log(f"could not start the swap-back watcher: {e}")
    r["model"] = f"{ACCURATE_MODELS[ACCURATE_MODEL].label} ({arec['quant']})"
    r["accurate"] = True
    return r


if __name__ == "__main__":  # pragma: no cover
    sys.exit(swap_back_loop())
