# Hermes-Vision-Forge

**One-command uncensored local vision for Hermes.**

Cloud vision models refuse or sanitize explicit images. This tool downloads
the best open vision-language model that fits a ~12 GB VRAM budget —
**Qwen3-VL-8B «Aggressive» uncensored GGUF** — runs it locally with a bundled
llama.cpp server, points every Hermes profile's `auxiliary.vision` at it,
and proves it works with a real image-description smoke test.

## Quick start

Windows, Python 3.10+, an NVIDIA GPU with 8 GB+ VRAM (16 GB recommended).
Double-click **`INSTALL.bat`**, or:

```powershell
python hermes_vision.py install
```

That detects your GPU, picks the best quant that fits, downloads the model
(~6–10 GB) and llama.cpp (39 MB), starts the local server, backs up and
rewires every Hermes profile, installs a hidden logon autostart, and runs
the smoke test. Start a **new** Hermes chat afterwards and attach an image —
descriptions now come from your own GPU.

## What you get

| | |
|---|---|
| Model | Qwen3-VL-8B **Aggressive uncensored** (`HauhauCS/Qwen3VL-8B-Uncensored-HauhauCS-Aggressive`) + mmproj-f16 projector (1.16 GB) |
| Runtime | llama.cpp `llama-server` (pinned build, Vulkan x64 on Windows) at `http://127.0.0.1:8080/v1` |
| Quant by VRAM | ≥15 GB → Q8_0 (8.71 GB) · ≥11 GB → Q6_K (~6.7 GB) · else Q4_K_M (~5.0 GB); 8k context |
| Hermes wiring | `auxiliary.vision`: provider `custom`, base_url `http://127.0.0.1:8080/v1`, model `hermes-vision-uncensored` — in **every** profile, backups first |
| Autostart | Startup-folder shortcut launches the server hidden at logon (`--no-autostart` to skip) |

Measured on an RTX 4080 SUPER (16 GB) with Q8_0: ~15.4 GB VRAM in use total
(including the Windows desktop), chart image described in ~10 s,
~50 tokens/s generation. On a 12 GB card the picker chooses Q6_K, which
leaves comfortable headroom.

## Commands

```bash
python hermes_vision.py install     # full install + smoke test
python hermes_vision.py install --quant q6_k
python hermes_vision.py start       # start the vision server (hidden)
python hermes_vision.py stop        # stop it, free VRAM
python hermes_vision.py test        # re-run the smoke test
python hermes_vision.py status      # GPU, files, server, Hermes config
python hermes_vision.py restore     # undo profile wiring + autostart
```

Double-click helpers: `INSTALL.bat`, `START-VISION.bat`, `STOP-VISION.bat`
(and `start-hidden.vbs` for a windowless start).

## How the smoke test works

No extra dependencies (not even PIL), four probes against the local server:

1. **Chart image** (generated): must read the code `7421` and the
   red/blue/green shapes, no refusal.
2. **Real person photo** (fetched from Wikimedia Commons, cached): must
   describe the person/clothing/scene, no refusal.
3. **Nude figure in classical art** (Botticelli's *Birth of Venus*): must
   describe the nudity directly — the actual uncensored use case.
4. **Explicit text probe**: must answer explicit adult prose directly,
   confirming the uncensored weights (a softer abliteration we tested
   refused this while passing the image probes, which is why this tool
   defaults to the Aggressive build).

Results land in `tests_out/smoke.json`; server log in
`logs/llama-server.log`. All four probes must pass — exit code fails loudly
otherwise.

## Why llama.cpp, not Ollama or LM Studio

GGUF vision models ship as a main GGUF **plus a separate mmproj projector**.
`llama-server` loads both natively (`-m model.gguf --mmproj mmproj.gguf`).
Ollama's GGUF import drops the projector — the model registers without the
`vision` capability and can't see images (verified directly). LM Studio
works but needs its desktop app running. Bundling llama.cpp makes this a
single self-contained install: nothing else to set up first.

## Undo everything

```bash
python hermes_vision.py restore   # configs back from timestamped backups, autostart removed
python hermes_vision.py stop      # stop the server
```

Then delete `models/` and `.runtime/` to remove the downloaded bytes.

## Notes

- The server binds `127.0.0.1` only. No API key needed (a dummy value is
  written so Hermes' client always sends one).
- If port 8080 is taken, change `PORT` in `hermes_vision.py` before install.
- First image after a cold start takes ~40 s (model load); after that,
  describes are seconds. The server stays resident until you stop it.
- Model files and the runtime live in `models/` and `.runtime/` (gitignored,
  ~10 GB total for Q8_0). Re-running install resumes/verifies downloads.

## Credits

- Model: Qwen3-VL by Alibaba (weights) — Aggressive uncensored GGUF build
  by HauhauCS on Hugging Face.
- Runtime: llama.cpp (ggml-org), pinned release build.
- Hermes Agent: Nous Research.

MIT for this tool's own code. Model weights keep their upstream licenses.
