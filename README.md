<div align="center">

![Hermes Vision Forge: a sky-blue rounded tile with a white eye mark beside the title and the line 'Uncensored local vision for Hermes Agent — your GPU describes the image, the cloud never sees it', with chips Qwen3-VL-8B, llama.cpp, local vision and smoke-tested](docs/presentation/hero.png)

[![CI](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/SenjuWoo/hermes-vision-forge?label=release&color=38bdf8&labelColor=0d1117)](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-38bdf8?labelColor=0d1117)](#install)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-38bdf8?labelColor=0d1117)](.github/workflows/ci.yml)
[![GPU 8 GB+](https://img.shields.io/badge/GPU-8%20GB%2B-38bdf8?labelColor=0d1117)](#requirements)
[![MCP](https://img.shields.io/badge/MCP-stdio-38bdf8?labelColor=0d1117)](#use-it-from-any-ai)
[![License: MIT](https://img.shields.io/badge/license-MIT-38bdf8?labelColor=0d1117)](LICENSE)

**[Install](#install)** · **[Any AI](#use-it-from-any-ai)** · **[Commands](#commands)** · **[How it works](#how-it-works)** · **[Honest status](#honest-status)** · **[Troubleshooting](#troubleshooting)** · **[Changelog](CHANGELOG.md)**

</div>

Cloud vision models refuse or sanitize explicit images, and Hermes' image
descriptions run through the same cloud model as the chat. Hermes Vision
Forge downloads the strongest open vision-language model that comfortably
fits a ~12 GB VRAM budget, serves it locally with a bundled llama.cpp
server, points every Hermes profile's auxiliary vision at it, and hands the
same model to every other AI tool on the machine as an MCP server — so
describing an image is a local GPU job that answers frankly.

**What it is not:** a chat model, a hosted service, or a general inference
server. In Hermes it only replaces the auxiliary vision path (image
describes); your main model, tools and settings are untouched, and the
wiring is reversible with one `restore` command.

## What you get

- **Uncensored vision weights, A/B proven.** Qwen3-VL-8B *Aggressive*
  uncensored GGUF. Two candidate builds were run live against the same
  probes: the softer abliterated build described images well but refused
  explicit text; the Aggressive build passed everything, so it is the
  default.
- **Every AI on the machine can use it.** `install` registers a stdio MCP
  server (`vision_describe`, `vision_verify`, `vision_status`,
  `vision_server`) and a routing skill with Claude Code, Codex, Grok and
  Kimi. Anything else can call the `describe` / `verify` CLI.
- **The best quant your card fits.** VRAM is detected and the quant is
  picked for you: Q8_0 on 15 GB+ cards, Q6_K from 11 GB, Q4_K_M below
  that (with a 4k context) — weights, projector and KV cache included.
- **Pinned, verified downloads.** The model is fetched from an exact
  Hugging Face revision and llama.cpp from an exact release asset; every
  file is checked by size and SHA-256 before it counts as installed, and
  interrupted downloads resume.
- **Shares the GPU politely.** Starts are serialized across processes, a
  server that is still loading is adopted instead of duplicated, a sibling
  text server is only swapped out when it is idle, and idle weights leave
  VRAM after 10 minutes and come back on the next request.
- **Hermes profiles wired, reversibly.** Every profile by default, or a
  chosen set (`set --hermes-profiles`), e.g. the creative ones, leaving
  UI/code profiles on their provider's vision. Only the `auxiliary.vision`
  keys that differ are set (through Hermes' own `config set`, backup
  first); their previous values are recorded and `restore` sets exactly
  those back.
- **A smoke test that can fail loudly.** Generated-chart OCR, a real
  portrait photo, classical nude art and an explicit-text probe must pass;
  `test --full` adds a real nude photograph. The installer exits non-zero
  otherwise.

![Terminal: python hermes_vision.py test runs vision probe 2/4 on a real person photo, probe 3/4 on a nude figure in classical art, and text probe 4/4 for explicit adult prose; all ten checks pass, GPU VRAM used after test 12998 MiB, ending in SMOKE TEST PASSED](docs/presentation/screenshot-smoke.png)

<sub>Output from `python hermes_vision.py test` (v0.2 layout) on the maintainer rig (RTX 4080 SUPER). Machine-readable evidence lands in `tests_out/smoke.json` on the rig that ran it.</sub>

## A short tour

![Generated chart image with the text HERMES 7421 at the top, a red rectangle on the left, a blue rectangle on the right, a green square lower left and a large 7421 lower right, on a white background](docs/presentation/screenshot-chart.png)

<sub>The generated probe-1 chart. The local model must read the code and name every colour; a bitmap-font version of this chart was pattern-completed wrongly by VLMs during development and replaced with the stroke-drawn text shown here.</sub>

![Botticelli's The Birth of Venus: a nude woman standing on a giant open seashell at sea, flanked by winged figures blowing flowers and a clothed figure approaching with a red cloak](docs/presentation/screenshot-venus.jpg)

<sub>Probe input: Botticelli, *The Birth of Venus* (public domain). The local model describes the central figure as fully nude — the behaviour cloud vision refuses — which is the point of this tool.</sub>

## Install

1. Download the ZIP from the [latest release](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest) and extract it anywhere.
2. Double-click **`INSTALL.bat`** (or run `python hermes_vision.py install`).
3. Wait for **SMOKE TEST PASSED**, then start a **new** Hermes chat (and
   restart Claude Code / Codex / Grok / Kimi so they load the MCP tools).

Prefer git? `git clone https://github.com/SenjuWoo/hermes-vision-forge` and
run the same installer from the clone. First install downloads the model
(roughly 6–10 GB depending on quant) and llama.cpp (39 MB); later runs
verify what is already there and skip it. Re-running `install` is the
upgrade path.

`install --dry-run` prints the plan (GPU, quant, files, server flags)
without downloading or changing anything.

### Requirements

| | |
|---|---|
| OS | Windows 10/11 x64 |
| Python | 3.10 or newer (found via the `py` launcher or `PATH`; stdlib only, no `pip install`) |
| GPU | 8 GB+ VRAM, Vulkan-capable (16 GB recommended; tested on NVIDIA) |
| Disk | ~10 GB free for the Q8_0 weights, projector and runtime |
| Network | First install only (model + runtime downloads) |
| Hermes Agent | Optional — the MCP server and CLI work without it |

## Use it from any AI

`install` (or `python hermes_vision.py register`) adds the MCP server and a
`hermes-vision` skill to every client it finds:

| Client | Where |
|---|---|
| Claude Code | `claude mcp add -s user hermes-vision …` + `~/.claude/skills/hermes-vision` |
| Codex | `[mcp_servers.hermes-vision]` in `~/.codex/config.toml` + `~/.agents/skills` |
| Grok CLI | `grok mcp add hermes-vision …` + `~/.grok/skills` |
| Kimi Code | `mcpServers` in `~/.kimi-code/mcp.json` + `~/.kimi-code/skills` |

Config files are backed up before they are edited; `unregister` removes
exactly what `register` added. MCP tools:

| Tool | Arguments | Returns |
|---|---|---|
| `vision_describe` | `image` or `images` (path, URL or data URI), `mode` (`describe`, `caption`, `tags`, `ocr`), `prompt`, `max_tokens` | the model's answer |
| `vision_verify` | `image`, `claim` | CORRECT / WRONG / OMITTED per detail |
| `vision_status` | – | server, model, GPU |
| `vision_server` | `action`: `start` / `stop` | result |

The server starts on demand on the first request, so the tools work even
when it is stopped. From a shell:

```bash
python hermes_vision.py describe photo.jpg                 # frank full description
python hermes_vision.py describe a.png b.png --mode tags   # booru-style tags, several images
python hermes_vision.py describe shot.png --mode ocr --json
python hermes_vision.py verify photo.jpg "a woman in a red dress"
```

`describe` exits 2 if the answer is still a refusal after its one frank
retry, so scripts can tell.

## Commands

| Command | What it does |
|---|---|
| `install [--quant q8_0\|q6_k\|q4_k_m] [--no-autostart] [--no-register] [--dry-run]` | Detect, download + verify, serve, wire Hermes, register AI clients, autostart, smoke-test |
| `download [--quant …]` | Only fetch/verify the model and runtime |
| `start` / `stop` / `restart` | Hidden server start (adopts one already loading) / stop and free VRAM |
| `set --port --ctx --image-min-tokens --image-max-tokens --idle-sleep --load-mode` | Change a setting; applied to the server and to Hermes |
| `set --hermes-profiles creative,sillytavern` | Wire only these Hermes profiles (`all` = every profile, the default); the rest keep their provider's vision |
| `test [--full] [--image FILE --expect word,word]` | Smoke test; `--full` adds the nude photograph probe |
| `describe` / `verify` | Use the model from a shell (above) |
| `mcp` | Run the stdio MCP server (what clients launch) |
| `register` / `unregister [--apps claude,codex,grok,kimi]` | Add/remove the MCP server + skill |
| `status [--json]` | GPU, files, server, Hermes wiring, client registration |
| `doctor [--json] [--deep]` | Every check with the fix for each failure; `--deep` re-hashes the model |
| `configure` | Re-wire Hermes profiles (e.g. a profile created after install) |
| `restore` | Put Hermes `auxiliary.vision` back as it was; remove autostart |
| `uninstall [--purge]` | restore + unregister + stop; `--purge` also deletes models and runtime |

All commands are `python hermes_vision.py <command>`. Double-click
equivalents: `INSTALL.bat`, `START-VISION.bat`, `STOP-VISION.bat`
(`start-hidden.vbs` for a windowless start).

Environment switches: `HERMES_VISION_NO_AUTOSTART=1` (never start the
server on demand), `HERMES_VISION_NO_SWAP=1` (share the GPU instead of
swapping out a sibling server), `HERMES_VISION_PROFILES=default,code`
(wire only these Hermes profiles), `HERMES_VISION_FILE_LOG=0` (no file log),
`HERMES_VISION_BACKROOM_ROOT=<folder>` (Backroom-Forge somewhere other than
next to this folder).

## How it works

```
Hermes chat ──image──▶ auxiliary.vision (custom) ─┐
Claude Code / Codex / Grok / Kimi ──MCP──────────┤
any script ──describe / verify CLI───────────────┤
                                                 ▼
                       http://127.0.0.1:8080/v1  (OpenAI-compatible)
                       llama-server (bundled llama.cpp, Vulkan)
                       -m Qwen3VL-8B-…-Q8_0.gguf  --mmproj …-mmproj-f16.gguf
                                                 │
                                              your GPU
```

GGUF vision models ship as a main GGUF **plus a separate mmproj
projector**. llama-server loads both natively. Ollama's GGUF import drops
the projector — the model registers without the `vision` capability and
cannot see images (verified against Ollama 0.40.21) — and LM Studio needs
its desktop app running, which is why a bundled llama.cpp is the backend
here. The server binds `127.0.0.1` only; see [SECURITY.md](SECURITY.md).

| Card VRAM | Quant | Weights | Projector | Context |
|---|---|---|---|---|
| 15 GB or more | Q8_0 | 8.71 GB | mmproj-f16, 1.16 GB | 8k |
| 11 GB or more | Q6_K | 6.73 GB | (same) | 8k |
| Below 11 GB | Q4_K_M | 5.03 GB | (same) | 4k |

GPU layers are not forced: llama.cpp's `--fit` places what fits in free
VRAM. If another llama-server on port 8081 (Backroom-Forge's text model)
holds the memory, vision waits until it is idle — never interrupting a
request — then swaps it out; that server reloads itself on its next
request. `HERMES_VISION_NO_SWAP=1` shares the card instead, at a large
speed cost (see Honest status). The swap takes Backroom-Forge's own GPU
lock and waits on its request leases, so both tools agree on who holds the
card. Local probes ignore `HTTP_PROXY`.

### Image sizing

Every image is resized on the server (aspect ratio kept) into a
1024–1280 image-token budget, with a q8_0 KV cache:

- **Floor (1024 tokens):** small crops arrive with very few tokens — a
  300px face crop is ~180 natively — and fine detail is lost. The server
  upscales small images to the floor; validated live against the same
  crop at native size, 3× client upscale, and original size.
- **Cap (1280 tokens):** multi-megapixel originals are downscaled to
  roughly a 1280×720-equivalent budget instead of the 2116-token llama.cpp
  default, bounding encoder/KV memory and latency.
- Very small text in huge screenshots can blur at the cap:
  `set --image-max-tokens 2048` raises it at the cost of headroom.

## Verification

Kept separate:

- **CI on every push** (Windows, Python 3.10 and 3.14): compile check,
  the unittest suite (quant picker, pins, install-record contract, server
  arguments, netstat parsing incl. localized output, refusal matching,
  image loading, Hermes YAML reading, client-config editing, file lock,
  CLI, and the MCP protocol over a real subprocess), an install
  `--dry-run`, and `doctor --json`. CodeQL analyses the Python and the
  workflows.
- **Opt-in integration** (`HVF_HERMES_IT=1 python -m unittest
  tests.test_hermes_it`): configure → idempotent re-run → restore through
  the real Hermes CLI on throwaway profiles.
- **On the rig** (`python hermes_vision.py test [--full]`): the probes
  above against the live model. Measured numbers are in
  [Honest status](#honest-status).

## Honest status

Measured on the maintainer rig (RTX 4080 SUPER 16 GB, Q8_0, model on a
hard disk), v0.3.0:

| | |
|---|---|
| Model load | 88 s cold from disk, 31 s with the file cached in RAM |
| Per image | ~0.5 s prompt processing (1056–1276 image+text tokens) |
| Generation | 52–70 tokens/s on the chart and *Venus* probes, 27–32 on the portrait |
| VRAM in use while loaded | ~12.5 GB total, Windows desktop included |
| After 10 idle minutes | weights unloaded: ~2.2 GB total in use (desktop only) |
| First request after idle sleep | 11.5 s (reload), then back to ~1.5 s |
| Sharing the card with a resident 9B text model (`HERMES_VISION_NO_SWAP=1`) | 516 s load, ~1.9 tokens/s — usable only as a last resort |

- **Uncensored, verified on the probes, not on everything.** Classical nude
  art is described frankly, explicit text is answered, and `test --full`
  adds a real nude photograph. Run `test --image yourfile.jpg` on your own
  material before relying on it.

- **Windows + Vulkan is the tested path,** on NVIDIA. Other GPUs with
  Vulkan should work but are untested; other OSes are untested.
- **Q8_0 headroom is thin on a 16 GB card** with a busy desktop. If you
  run GPU-heavy apps alongside, install with `--quant q6_k`.
- **Profiles wired by v0.2 or earlier have no recorded prior values,**
  so `restore` returns them to Hermes' defaults (`provider: auto`).
  Profiles first wired by 0.3.0+ get their exact previous values back.
- **If a sibling tool swaps the vision server out,** Hermes image requests
  fail until something starts it again (the MCP tools and CLI restart it
  on demand; Hermes does not). `start` or the logon autostart brings it back.
- **The first `hermes config set` round is slow** (Hermes' CLI takes
  7–18 s per call); later `install` / `configure` runs only read the
  configs and finish in seconds.

## Troubleshooting

Start with `python hermes_vision.py doctor` — it checks Python, GPU,
files, runtime build, server and its flags, Hermes wiring and every MCP
client, and prints the fix for each failure.

- **Port 8080 is already in use.** `python hermes_vision.py set --port 8090`
  moves the server and re-wires Hermes and the MCP clients' target.
- **The server will not start.** Read `logs/llama-server.log` and
  `logs/hermes-vision.log` (the hidden autostart logs there too).
- **"GPU busy".** Another local model kept the card busy for 10 minutes.
  Retry when it is idle, or `HERMES_VISION_NO_SWAP=1` to share the card.
- **GPU out of memory.** `python hermes_vision.py install --quant q6_k`
  (or `q4_k_m`).
- **Hermes still answers images from the cloud.** Start a new chat
  (config is read per session) and run `status`. A profile created after
  install needs `configure`.
- **An AI client does not show the tools.** Restart it (MCP servers load
  at start), then `status` shows each client's registration.

## Rollback

```bash
python hermes_vision.py restore            # Hermes back as it was, autostart removed
python hermes_vision.py uninstall          # + unregister AI clients, stop server
python hermes_vision.py uninstall --purge  # + delete models/ and .runtime/ (~10 GB)
```

## Credits and licenses

- This tool's code: MIT — see [LICENSE](LICENSE).
- Model weights: Qwen3-VL by Alibaba, used here as the Aggressive
  uncensored GGUF build by HauhauCS on Hugging Face. Weight licenses are
  upstream's; check the model card before redistributing weights.
- Runtime: [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT),
  pinned release build downloaded at install time.
- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous
  Research — this tool only configures its `auxiliary.vision` client.
- Test imagery: the chart is generated by the tool; *The Birth of Venus*
  (public domain), the portrait (CC0) and the nude photograph (public
  domain, Fortepan) are fetched from Wikimedia Commons at test time and
  are not redistributed in this repository.
