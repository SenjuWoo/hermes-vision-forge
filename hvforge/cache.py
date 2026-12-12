"""Result cache keyed by image content, so an AI asking twice about the same
picture (or one picture through several tools) gets the answer instantly.

Entries live in .runtime/cache/<kind>/<digest>.json. The key covers the image
bytes plus every parameter that changes the answer (model file, prompt,
thresholds, engines). Web search results expire (the web changes); local
model results do not, because the key already names the model. Pass
fresh=True to any tool to bypass and refresh an entry.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .common import RUNTIME_DIR

CACHE_DIR = RUNTIME_DIR / "cache"
TTL = {"search": 3 * 86400, "lens": 3 * 86400}  # seconds; kinds not listed never expire
MAX_FILES = 4000


def disabled() -> bool:
    return os.environ.get("HERMES_VISION_NO_CACHE", "").strip() not in ("", "0")


def image_digest(data_uri: str) -> str:
    """sha256 of the image bytes' base64 (stable per file, cheap)."""
    return hashlib.sha256(data_uri.partition(",")[2].encode("ascii")).hexdigest()


def _path(kind: str, digest: str, params) -> Path:
    ph = hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return CACHE_DIR / kind / f"{digest[:32]}-{ph}.json"


def get(kind: str, digest: str, params) -> dict | None:
    if disabled():
        return None
    p = _path(kind, digest, params)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ttl = TTL.get(kind)
    if ttl and time.time() - float(doc.get("_t", 0)) > ttl:
        return None
    out = doc.get("v")
    if isinstance(out, dict):
        out = dict(out, cached=True)
    return out


def put(kind: str, digest: str, params, value: dict) -> None:
    if disabled():
        return
    p = _path(kind, digest, params)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"_t": time.time(), "v": value}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
        _prune()
    except OSError:
        pass  # a cache that cannot write is just a miss next time


def _prune() -> None:
    files = list(CACHE_DIR.rglob("*.json"))
    if len(files) <= MAX_FILES:
        return
    files.sort(key=lambda f: f.stat().st_mtime)
    for f in files[: len(files) - MAX_FILES]:
        f.unlink(missing_ok=True)


def clear() -> int:
    n = 0
    for f in CACHE_DIR.rglob("*.json"):
        f.unlink(missing_ok=True)
        n += 1
    return n


def stats() -> dict:
    files = list(CACHE_DIR.rglob("*.json")) if CACHE_DIR.exists() else []
    return {"entries": len(files), "mib": round(sum(f.stat().st_size for f in files) / 2**20, 2)}
