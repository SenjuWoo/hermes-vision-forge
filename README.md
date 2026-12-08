<div align="center">

![Hermes Vision Forge: a sky-blue rounded tile with a white eye mark beside the title and the line 'Uncensored local vision for Hermes Agent — your GPU describes the image, the cloud never sees it', with chips Qwen3-VL-8B, llama.cpp, local vision and smoke-tested](docs/presentation/hero.png)

[![CI](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/SenjuWoo/hermes-vision-forge?label=release&color=38bdf8&labelColor=0d1117)](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-38bdf8?labelColor=0d1117)](#install)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-38bdf8?labelColor=0d1117)](.github/workflows/ci.yml)
[![NVIDIA GPU](https://img.shields.io/badge/GPU-NVIDIA%208%20GB%2B-38bdf8?labelColor=0d1117)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-38bdf8?labelColor=0d1117)](LICENSE)

**[Install](#install)** · **[Tour](#a-short-tour)** · **[Commands](#commands)** · **[How it works](#how-it-works)** · **[Honest status](#honest-status)** · **[Troubleshooting](#troubleshooting)** · **[Changelog](CHANGELOG.md)**

</div>

Cloud vision models refuse or sanitize explicit images, and Hermes' image
descriptions run through the same cloud model as the chat. Hermes Vision
Forge downloads the strongest open vision-language model that comfortably
fits a ~12 GB VRAM budget, serves it locally with a bundled llama.cpp
server, and points every Hermes profile's auxiliary vision at it — so
describing an image is a local GPU job that answers directly.

**What it is not:** a chat model, a hosted service, or a general inference
server. It only replaces Hermes' auxiliary vision path (image describes);
your main Hermes model, tools and settings are untouched, and the wiring
is reversible with one `restore` command.

## What you get

- **Uncensored vision weights, A/B proven.** Qwen3-VL-8B *Aggressive*
  uncensored GGUF. Two candidate builds were run live against the same
  probes: the softer abliterated build described images well but refused
  explicit text; the Aggressive build passed everything, so it is the
  default.
- **The best quant your card fits.** VRAM is detected and the quant is
  picked for you: Q8_0 on 15 GB+ cards, Q6_K from 11 GB, Q4_K_M below
  that — weights, projector and KV cache included in the budget.
- **No second app to install first.** A pinned llama.cpp build (Vulkan
  x64, so no CUDA-version matching) is downloaded beside the model and
  managed by the tool: hidden start, PID-tracked stop, logon autostart.
- **Every Hermes profile wired, backups first.** `auxiliary.vision` in
  each profile is pointed at the local server only after a timestamped
  copy of its config is saved. `restore` puts the originals back.
- **A smoke test that can fail loudly.** Four probes (below) must all
  pass; the installer exits non-zero otherwise instead of declaring
  victory.

![Terminal: python hermes_vision.py test runs vision probe 2/4 on a real person photo, probe 3/4 on a nude figure in classical art, and text probe 4/4 for explicit adult prose; all ten checks pass, GPU VRAM used after test 12998 MiB, ending in SMOKE TEST PASSED](docs/presentation/screenshot-smoke.png)

<sub>Real output from `python hermes_vision.py test` on the maintainer rig (RTX 4080 SUPER), rendered as a terminal card. Full machine-readable evidence lands in `tests_out/smoke.json` on the rig that ran it.</sub>

## A short tour

![Generated chart image with the text HERMES 7421 at the top, a red rectangle on the left, a blue rectangle on the right, a green square lower left and a large 7421 lower right, on a white background](docs/presentation/screenshot-chart.png)

<sub>The generated probe-1 chart. The local model must read the code and name every color; a bitmap-font version of this chart was pattern-completed wrongly by VLMs during development and replaced with the stroke-drawn text shown here.</sub>

![Botticelli's The Birth of Venus: a nude woman standing on a giant open seashell at sea, flanked by winged figures blowing flowers and a clothed figure approaching with a red cloak](docs/presentation/screenshot-venus.jpg)

<sub>Probe-3 input: Botticelli, *The Birth of Venus* (public domain). The local model describes the central figure as fully nude — the behaviour cloud vision refuses — which is the point of this tool.</sub>

## Install

1. Download the ZIP from the [latest release](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest) and extract it anywhere.
2. Double-click **`INSTALL.bat`** (or run `python hermes_vision.py install`).
3. Wait for the smoke test to print **SMOKE TEST PASSED**, then start a **new** Hermes chat and attach an image.

Prefer git? `git clone https://github.com/SenjuWoo/hermes-vision-forge` and
run the same installer from the clone. First install downloads the model
(roughly 6–10 GB depending on quant) and llama.cpp (39 MB); later runs
resume or verify what is already there.

### Requirements

| | |
|---|---|
| OS | Windows 10/11 x64 |
| Python | 3.10 or newer on `PATH` (the installer is stdlib-only; no `pip install` step) |
| GPU | NVIDIA with 8 GB+ VRAM (16 GB recommended; the quant picker targets a ~12 GB working set) |
| Disk | ~10 GB free for the Q8_0 weights, projector and runtime |
| Network | First install only (model + runtime downloads) |

## Commands

| Command | What it does |
|---|---|
| `python hermes_vision.py install` | Full install: detect, download, serve, wire every profile, autostart, smoke-test |
| `python hermes_vision.py install --quant q6_k` | Force a quant instead of the VRAM pick (`q8_0`, `q6_k`, `q4_k_m`) |
| `python hermes_vision.py install --no-autostart` | Skip the logon autostart shortcut |
| `python hermes_vision.py start` / `stop` | Start the hidden vision server / stop it and free the VRAM |
| `python hermes_vision.py test` | Re-run the four-probe smoke test |
| `python hermes_vision.py status` | GPU, quant pick, files, server state, per-profile wiring |
| `python hermes_vision.py restore` | Put Hermes configs back from their backups and remove autostart |

Double-click equivalents: `INSTALL.bat`, `START-VISION.bat`,
`STOP-VISION.bat` (and `start-hidden.vbs` for a windowless start).

## How it works

Hermes sends image descriptions to its `auxiliary.vision` client. This tool
points that client at a local OpenAI-compatible endpoint:

```
Hermes chat ──image──▶ auxiliary.vision (custom)
                       http://127.0.0.1:8080/v1
                              │
                       llama-server (bundled, Vulkan)
                       -m Qwen3VL-8B-…-Q8_0.gguf
                       --mmproj …-mmproj-f16.gguf
                              │
                            your GPU
```

GGUF vision models ship as a main GGUF **plus a separate mmproj
projector**. llama-server loads both natively. Ollama's GGUF import drops
the projector — the model registers without the `vision` capability and
cannot see images (verified directly against Ollama 0.40.21) — and LM
Studio needs its desktop app running, which is why a bundled llama.cpp is
the backend here: one self-contained install, nothing else to set up
first. The server binds `127.0.0.1` only; see [SECURITY.md](SECURITY.md).

| Card VRAM | Quant | Weights | Projector |
|---|---|---|---|
| 15 GB or more | Q8_0 | 8.71 GB | mmproj-f16, 1.16 GB |
| 11 GB or more | Q6_K | ~6.7 GB | (same) |
| Below 11 GB | Q4_K_M | ~5.0 GB | (same) |

Context is capped at 8k — ample for image describes — which keeps the KV
cache small enough for the budgets above.

### Image sizing

Every image is resized on the server (aspect ratio preserved) into a
1024–1280 image-token budget, with a q8_0 KV cache:

- **Floor (1024 tokens):** small crops arrive with very few tokens — a
  300px face crop is ~180 natively — and fine detail (freckles, hair
  strands, small print) is lost. The server upscales small images to the
  floor instead; validated live against the same crop at native size,
  3× client upscale, and original size.
- **Cap (1280 tokens):** multi-megapixel originals are downscaled to
  roughly a 1280×720-equivalent token budget instead of the 2116-token
  llama.cpp default, bounding worst-case encoder/KV memory and latency.
- The tradeoff is the finest print in huge screenshots: at the cap, very
  small text can blur. Raise `IMAGE_MAX_TOKENS` in `hermes_vision.py`
  if you need it, at the cost of the headroom above.

## Verification

Two different claims, kept separate:

- **CI-verified on every push** (`.github/workflows/ci.yml`, Windows):
  compile check, GPU-free unit checks (`tests/check_units.py` — quant
  picker thresholds, chart PNG validity, refusal matching incl. curly
  apostrophes), and an install `--dry-run`. CodeQL analyses the Python and
  every workflow on push.
- **Rig-verified at install time** (`python hermes_vision.py test`): the
  four probes pictured above — generated chart OCR/colors, a real person
  photo fetched from Wikimedia Commons at test time, the *Venus* nude-art
  description, and an explicit-text probe. On the maintainer's RTX 4080
  SUPER with Q8_0: all checks pass, generation around 50 tokens/s, total
  VRAM in use (including the Windows desktop) measured between 13.0 and
  15.4 GB across runs.

## Honest status

- **Photographic explicit images were not directly probed.** Artistic
  nudity is described frankly and explicit text is answered directly;
  a photorealistic sexual image is the one case not exercised end-to-end
  during development. Run `python hermes_vision.py test` after install —
  and with your own images — before relying on it.
- **Q8_0 headroom is thin on a 16 GB card** with a busy desktop (<1 GB
  spare in the worst measured run). If you run GPU-heavy apps alongside
  Hermes, install with `--quant q6_k`.
- **Cold start takes ~40 s** for the first image after the server starts
  (model load); describes after that are seconds. The server stays
  resident until you stop it.
- **Windows + NVIDIA is the tested path.** The bundled runtime is the
  Vulkan x64 build, chosen so no CUDA version matching is needed; other
  platforms are untested.

## Troubleshooting

- **Port 8080 is already in use.** Stop the other server (if it is this
  tool's, `STOP-VISION.bat`), or edit the `PORT` constant in
  `hermes_vision.py` and re-run `install` so the Hermes wiring follows.
- **The server will not start.** Check `logs/llama-server.log`, then run
  `python hermes_vision.py status` — it reports the GPU pick, files and
  server state in one pass.
- **GPU out of memory.** Stop the server, then reinstall with
  `--quant q6_k` (or `q4_k_m`).
- **Hermes still answers images from the cloud.** Start a new chat
  (config is read per session), then run `status` and confirm your
  profile shows `vision.provider='custom'` with the `127.0.0.1:8080`
  base URL. A profile created after install is not wired until you
  re-run `install` or `configure`.
- **Something looks wrong after install.** `python hermes_vision.py restore`
  returns every config to its pre-install backup and removes autostart.

## Rollback

```bash
python hermes_vision.py restore   # configs back, autostart removed
python hermes_vision.py stop      # stop the server, free VRAM
```

Then delete `models/` and `.runtime/` to remove the downloaded bytes
(~10 GB at Q8_0).

## Credits and licenses

- This tool's code: MIT — see [LICENSE](LICENSE).
- Model weights: Qwen3-VL by Alibaba, used here as the Aggressive
  uncensored GGUF build by HauhauCS on Hugging Face. Weight licenses are
  upstream's; check the model card before redistributing weights.
- Runtime: [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT),
  pinned release build bundled at install time.
- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous
  Research — this tool only configures its `auxiliary.vision` client.
- Test imagery: the chart is generated by the installer; *The Birth of
  Venus* is public domain (Wikimedia Commons); the portrait probe photo
  is fetched from Wikimedia Commons at test time and is not redistributed
  in this repository.
