"""GPU memory probes and the VRAM-based quant pick."""
from __future__ import annotations

import os
import shutil

from .common import DEFAULT_MODEL, LEGACY_MODEL, ModelSpec, model_spec, run


def _smi(query: str) -> list[list[str]]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    try:
        r = run([smi, f"--query-gpu={query}", "--format=csv,noheader,nounits"], timeout=30)
    except Exception:
        return []
    if r.returncode != 0:
        return []
    return [[p.strip() for p in ln.split(",")] for ln in r.stdout.strip().splitlines() if ln.strip()]


def _registry_vram_mib() -> tuple[int, str]:
    """Any-vendor fallback (AMD/Intel run the Vulkan build too): the largest
    `HardwareInformation.qwMemorySize` among display adapters."""
    if os.name != "nt":
        return 0, "unknown"
    ps = ("$k='HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}';"
          "Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object {"
          " $p=Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue;"
          " if($p.'HardwareInformation.qwMemorySize'){"
          "  '{0}|{1}' -f $p.'HardwareInformation.qwMemorySize',$p.DriverDesc } }")
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30)
    except Exception:
        return 0, "unknown"
    best = (0, "unknown")
    for ln in (r.stdout or "").splitlines():
        size, _, name = ln.partition("|")
        try:
            mib = int(size) // (1024 * 1024)
        except ValueError:
            continue
        if mib > best[0]:
            best = (mib, name.strip() or "GPU")
    return best


def gpu_vram_mib() -> tuple[int, str]:
    """(total MiB, name) of the largest GPU; 0 when nothing is detectable."""
    rows = _smi("name,memory.total")
    best = (0, "")
    for row in rows:
        try:
            mib = int(row[1])
        except (IndexError, ValueError):
            continue
        if mib > best[0]:
            best = (mib, row[0])
    if best[0]:
        return best
    mib, name = _registry_vram_mib()
    return (mib, name) if mib else (0, "no GPU detected")


def gpu_used_free_mib() -> tuple[int, int]:
    """(used, free) MiB on the largest NVIDIA GPU; (-1, -1) when unknown."""
    rows = _smi("memory.total,memory.used,memory.free")
    best = None
    for row in rows:
        try:
            total, used, free = (int(x) for x in row[:3])
        except ValueError:
            continue
        if best is None or total > best[0]:
            best = (total, used, free)
    return (best[1], best[2]) if best else (-1, -1)


def need_mib(quant: str, ctx_size: int, spec: ModelSpec | str = DEFAULT_MODEL) -> int:
    """Resident estimate for the vision server: weights + projector + q8_0 KV
    (per-model KiB/token) + compute/encoder buffers. Calibrated on the
    maintainer rig (8B Q8_0 at 8k measured ~9.8 GB, 9B Q8_0 ~9.6 GB)."""
    spec = model_spec(spec) if isinstance(spec, str) else spec
    weights = spec.quants[quant].size + spec.mmproj.size
    kv = ctx_size * spec.kv_kib_per_token * 1024
    overhead = 900 * 1024 * 1024
    return int((weights + kv + overhead) / (1024 * 1024))


def ctx_for(quant: str) -> int:
    """Context per tier: 8 GB cards (Q4_K_M) get 4096 so weights + projector +
    KV still leave ~1 GB for the desktop; one image (<=1280 tokens) plus a long
    answer fits in 4096."""
    return 4096 if quant == "q4_k_m" else 8192


def pick_model(vram_mib: int, override: str | None = None) -> str:
    """The 9B for cards with >=11 GB; 8 GB cards keep the 8B, whose Q4_K_M
    working set leaves the desktop its ~1 GB (the 9B's would not)."""
    if override:
        return model_spec(override.lower()).key
    return DEFAULT_MODEL if vram_mib >= 11 * 1024 else LEGACY_MODEL


def pick_quant(vram_mib: int, override: str | None = None) -> str:
    """Largest quant whose full working set fits the card with ~1.5 GB left
    for the desktop: 16 GB cards get Q8_0, 12 GB Q6_K, 8 GB Q4_K_M."""
    if override:
        key = override.lower().replace("-", "_")
        if key not in ("q8_0", "q6_k", "q4_k_m"):
            raise ValueError(f"unknown quant {override!r}; choose one of q8_0, q6_k, q4_k_m")
        return key
    if vram_mib >= 15 * 1024:
        return "q8_0"
    if vram_mib >= 11 * 1024:
        return "q6_k"
    return "q4_k_m"
