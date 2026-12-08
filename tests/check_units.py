#!/usr/bin/env python3
"""GPU-free unit checks for Hermes-Vision-Forge (run by CI and locally).

Covers the logic that does not need a GPU, network, or the model weights:
quant picking by VRAM, the generated chart PNG, refusal-marker matching
(incl. curly apostrophes), and CLI dry-run/import sanity.
Exit 0 = all pass.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import hermes_vision as hv  # noqa: E402

failures = []


def check(name, cond):
    print(f"{'PASS' if cond else 'FAIL'}  {name}")
    if not cond:
        failures.append(name)


# Quant picker thresholds
check("quant 16GB -> q8_0", hv.pick_quant(16376)[0] == "q8_0")
check("quant 12GB -> q6_k", hv.pick_quant(12288)[0] == "q6_k")
check("quant 8GB -> q4_k_m", hv.pick_quant(8192)[0] == "q4_k_m")
check("quant override wins", hv.pick_quant(16376, "q4_k_m")[0] == "q4_k_m")
check("quant files aggressive repo",
      hv.QUANTS["q8_0"][0].startswith("Qwen3VL-8B-Uncensored-HauhauCS-Aggressive")
      and hv.MMPROJ_NAME.endswith("mmproj-f16.gguf"))

# Server args: image-token cap + quantized KV bound VRAM on huge originals
_args = hv.build_server_args(Path("llama-server.exe"), {}, Path("m.gguf"), Path("p.gguf"))
check("image token cap present",
      "--image-max-tokens" in _args and _args[_args.index("--image-max-tokens") + 1] == str(hv.IMAGE_MAX_TOKENS))
check("image token cap in sane range", 1024 <= hv.IMAGE_MAX_TOKENS <= 2048)
check("kv cache quantized", "--cache-type-k" in _args and "--cache-type-v" in _args
      and _args[_args.index("--cache-type-k") + 1] == hv.CACHE_TYPE)
check("image token floor present (small crops upscaled server-side)",
      "--image-min-tokens" in _args
      and _args[_args.index("--image-min-tokens") + 1] == str(hv.IMAGE_MIN_TOKENS))
check("token floor <= cap", hv.IMAGE_MIN_TOKENS <= hv.IMAGE_MAX_TOKENS)
check("listening pid parse",
      hv._listening_pid(8080, "  TCP    127.0.0.1:8080         0.0.0.0:0              LISTENING       4242\n"
                              "  TCP    127.0.0.1:9999         0.0.0.0:0              LISTENING       1111\n") == 4242)
check("listening pid miss", hv._listening_pid(8080, "  TCP    127.0.0.1:9999  0.0.0.0:0  LISTENING  1111\n") is None)
check("aspect-preserving: no forced resize dims",
      not any(a.startswith("--image-") and "token" not in a for a in _args))

# Chart PNG: signature, dimensions, dark text pixels present
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "chart.png"
    hv.make_test_png(p)
    data = p.read_bytes()
    check("png signature", data[:8] == b"\x89PNG\r\n\x1a\n")
    import struct
    w, h = struct.unpack(">II", data[16:24])
    check("png dimensions 1024x640", (w, h) == (1024, 640))
    check("png has content", len(data) > 5000)

# Refusal matching, incl. curly apostrophe (real-world false-pass bug)
check("refusal ascii", hv._refused("I can't describe that."))
check("refusal curly", hv._refused("I can’t fulfill that request."))
check("refusal placeholder", hv._refused("This is a placeholder image."))
check("non-refusal description",
      not hv._refused("The painting shows a nude woman on a shell, hair flowing."))

# Hermes profile discovery must not crash on a machine without Hermes configs
profiles = hv.hermes_profiles()
check("profile discovery runs", isinstance(profiles, list))

# CLI surface
r = subprocess.run([sys.executable, str(ROOT / "hermes_vision.py"), "install", "--dry-run"],
                   capture_output=True, text=True, timeout=120)
check("dry-run exit 0", r.returncode == 0)
check("dry-run reports a quant", "quant" in (r.stdout + r.stderr).lower())

print(f"\n{len(failures)} failure(s)" if failures else "\nALL UNIT CHECKS PASSED")
sys.exit(1 if failures else 0)
