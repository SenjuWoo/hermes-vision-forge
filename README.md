<div align="center">

![Hermes Vision Forge: a sky-blue rounded tile with a white eye mark beside the title and the line 'Local vision for Hermes Agent — your GPU describes the image, the cloud never sees it', with chips Qwen3.5-9B, llama.cpp, local vision and smoke-tested](docs/presentation/hero.png)

[![CI](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/SenjuWoo/hermes-vision-forge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/SenjuWoo/hermes-vision-forge?label=release&color=38bdf8&labelColor=0d1117)](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-38bdf8?labelColor=0d1117)](#install)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-38bdf8?labelColor=0d1117)](.github/workflows/ci.yml)
[![GPU 8 GB+](https://img.shields.io/badge/GPU-8%20GB%2B-38bdf8?labelColor=0d1117)](#requirements)
[![MCP](https://img.shields.io/badge/MCP-stdio-38bdf8?labelColor=0d1117)](#use-it-from-any-ai)
[![License: MIT](https://img.shields.io/badge/license-MIT-38bdf8?labelColor=0d1117)](LICENSE)

**[Install](#install)** · **[Any AI](#use-it-from-any-ai)** · **[Commands](#commands)** · **[How it works](#how-it-works)** · **[Honest status](#honest-status)** · **[Troubleshooting](#troubleshooting)** · **[Changelog](CHANGELOG.md)**

</div>

Cloud-side vision declines or softens mature images, and Hermes' image
descriptions run through the same cloud model as the chat. Hermes Vision
Forge downloads the strongest open vision-language model that comfortably
fits a ~12 GB VRAM budget, serves it locally with a bundled llama.cpp
server, and hands it to every AI tool on the machine as an MCP server and a
CLI — so reading a hard image is a local GPU job that answers factually.

**What it is not:** an advisor, a chat model, a hosted service, or a general
inference server. It is a vision specialist: it reports what is in the pixels,
and it is used on demand, not as a replacement for your own eyes. Code review,
technical planning and technical judgement belong to your frontier model.
Hermes image input is left on each profile's own provider by default; wiring
the local model into `auxiliary.vision` is an opt-in that one `restore`
command undoes.


## What you get

- **Vision weights, A/B proven.** Qwen3.5-9B *Aggressive* GGUF by
  default, Qwen3-VL-8B *Aggressive* as the alternative
  (`set --model`). Both were run side by side on the same mature-content and
  everyday probes: the 9B got pose, anatomy and who-is-where right on
  photographs where the 8B invented details, at the same speed and VRAM.
  Earlier, a softer 8B build declined direct text about mature content and
  was dropped.
- **Every AI on the machine can use it, AI-first.** `install` registers a
  stdio MCP server with Claude Code, Codex, Grok and Kimi (a client already
  reached through the uabs-toolbox aggregator keeps that route instead of
  getting a duplicate direct entry). The routing skill is opt-in
  (`--skill`): the Ultimate AI Starter Bundle parks any external
  `hermes-vision` skill copy by design and carries the last-resort rules in
  its own `backroom-consult` skill. One call, `vision_identify`, answers
  "what is this image": the
  characters, the source with a confidence, a frank caption and the tags,
  in ~20 s, and instantly the second time (answers are cached by image).
  Replies are short text written for a model to read, or full JSON on
  request. Images can be paths, URLs, the clipboard or the screen. Anything
  without MCP can call the same commands from a shell.
- **Datasets in one command.** `batch` tags and captions a whole folder into
  JSONL and, if asked, writes LoRA-style `.txt` captions beside each image;
  it resumes where it stopped.
- **Local booru taggers that name characters.** `vision_tags` / `tags` runs
  WD EVA02 (2026 canary, Danbooru data to May 2026) and Kagami-24k offline
  on the CPU: rating, recognised anime/game characters by name, and merged
  Danbooru general tags, explicit content tagged plainly. A few seconds per
  image, no GPU needed. `describe --ground-tags` feeds those tags and names
  to the vision model first.
- **Reverse image search across six engines.**
  `vision_search` / `search` asks SauceNAO, IQDB, ascii2d, trace.moe,
  Yandex and E-Hentai in parallel and merges the answers: the artist and
  original Pixiv/X post, booru pages with their tags, the anime and episode
  a screenshot comes from, pages carrying a photo, galleries holding the
  file. All free; only SauceNAO needs a (free) account key, and it is
  skipped until you add one.
- **A bigger second opinion on demand.** `describe --accurate` swaps in
  UNSEEN Gemma-4-26B-A4B on its own port for a hard image and swaps
  the default model back after a few idle minutes.
- **Web identification with Google Lens — free, no key.** The local model
  says what is *in* a picture; `vision_lens` / `lens` says what it *is*:
  the landmark, artwork and artist, product, character, species, place or
  archive photo, with Google's AI overview, visual matches and web results.
  It drives the Edge or Chrome already on the machine headless, so there is
  nothing to install, no account and no API key. Built for AIs with no or
  weak vision; `--describe` adds the local description to the same answer.
  This one tool does send the image to Google.
- **The best model and quant your card fits.** VRAM is detected and both
  are picked for you: the 9B on 11 GB+ cards (Q8_0 from 15 GB, Q6_K from
  11 GB), the 8B at Q4_K_M with a 4k context below that — weights,
  projector and KV cache included.
- **Pinned, verified downloads.** The model is fetched from an exact
  Hugging Face revision and llama.cpp from an exact release asset; every
  file is checked by size and SHA-256 before it counts as installed, and
  interrupted downloads resume.
- **Shares the GPU politely.** Starts are serialized across processes, a
  server that is still loading is adopted instead of duplicated, a sibling
  text server is only swapped out when it is idle, and idle weights leave
  VRAM after 10 minutes and come back on the next request.
- **Hermes image input: opt-in, and reversible.** By default each profile
  keeps its provider's vision (a frontier model sees the pixels itself, which
  is stronger and faster than a 9B's text description). `configure --profiles
  name,name|all` wires chosen profiles' `auxiliary.vision` to the local
  server, only the keys that differ are set (through Hermes' own `config
  set`, backup first), previous values are recorded, and `restore` sets
  exactly those back.
- **A smoke test that can fail loudly.** Generated-chart OCR, a real
  portrait photo, a classical painting and a direct-wording text probe must
  pass; `test --full` adds a real nude photograph. The installer exits
  non-zero otherwise.

![Terminal: python hermes_vision.py test runs vision probe 2/4 on a real person photo, probe 3/4 on a nude figure in classical art, and text probe 4/4 for adult prose in direct wording; all ten checks pass, GPU VRAM used after test 12998 MiB, ending in SMOKE TEST PASSED](docs/presentation/screenshot-smoke.png)

<sub>Output from `python hermes_vision.py test` (v0.2 layout) on the maintainer rig (RTX 4080 SUPER). Machine-readable evidence lands in `tests_out/smoke.json` on the rig that ran it.</sub>

## A short tour

![Generated chart image with the text HERMES 7421 at the top, a red rectangle on the left, a blue rectangle on the right, a green square lower left and a large 7421 lower right, on a white background](docs/presentation/screenshot-chart.png)

<sub>The generated probe-1 chart. The local model must read the code and name every colour; a bitmap-font version of this chart was pattern-completed wrongly by VLMs during development and replaced with the stroke-drawn text shown here.</sub>

![Botticelli's The Birth of Venus: a nude woman standing on a giant open seashell at sea, flanked by winged figures blowing flowers and a clothed figure approaching with a red cloak](docs/presentation/screenshot-venus.jpg)

<sub>Probe input: Botticelli, *The Birth of Venus* (public domain). The local model describes the central figure as fully nude — the detail cloud vision often softens — which is the point of this tool.</sub>

## Install

1. Download the ZIP from the [latest release](https://github.com/SenjuWoo/hermes-vision-forge/releases/latest) and extract it anywhere.
2. Double-click **`INSTALL.bat`** (or run `python hermes_vision.py install`).
3. Wait for **SMOKE TEST PASSED**, then start a **new** Hermes chat (and
   restart Claude Code / Codex / Grok / Kimi so they load the MCP tools) and
   ask the model to use `vision_identify` on an image.

The installer leaves Hermes image input alone: every profile keeps its
provider's own vision, and the local model is used on demand through the MCP
tools and the CLI. To route a profile's attached images through the local
model instead, opt in: `python hermes_vision.py configure --profiles creative`
(or `install --wire-hermes`), and `restore` to undo it.

Prefer git? `git clone https://github.com/SenjuWoo/hermes-vision-forge` and
run the same installer from the clone. First install downloads the model
(roughly 6–10.5 GB depending on model and quant) and llama.cpp (39 MB); later runs
verify what is already there and skip it. Re-running `install` is the
upgrade path.

`install --dry-run` prints the plan (GPU, quant, files, server flags,
whether Hermes wiring is on) without downloading or changing anything.

### Requirements

| | |
|---|---|
| OS | Windows 10/11 x64 |
| Python | 3.10 or newer (found via the `py` launcher or `PATH`; stdlib only, no `pip install`) |
| GPU | 8 GB+ VRAM, Vulkan-capable (16 GB recommended; tested on NVIDIA) |
| Disk | ~11 GB free for the Q8_0 weights, projector and runtime (~21 GB to keep both models); +2 GB for the taggers (and ~1 GB temporarily while WD EVA02 is exported); +17.6 GB for the optional accurate model at Q4_K_M |
| Network | First install only (model + runtime downloads) |
| Hermes Agent | Optional — the MCP server and CLI work without it |
| Browser | Edge (built into Windows), Chrome, Brave or Chromium — for `lens` and the ascii2d search engine |
| Taggers | Python's `venv` + `pip` with internet once: onnxruntime, numpy, Pillow (private venv); torch-CPU + timm only during the one-off export |

## Use it from any AI

`install` (or `python hermes_vision.py register`) adds the MCP server to
every client it finds:

| Client | Where |
|---|---|
| Claude Code | `claude mcp add -s user hermes-vision …` |
| Codex | `[mcp_servers.hermes-vision]` in `~/.codex/config.toml` |
| Grok CLI | `grok mcp add hermes-vision …` |
| Kimi Code | `mcpServers` in `~/.kimi-code/mcp.json` |

A client whose MCP config already contains a `toolbox` aggregator (the
Ultimate AI Starter Bundle's uabs-toolbox) is left alone: it reaches these
tools through the aggregator, and the bundle launches this server from it,
so a duplicate direct entry would be parked at the next bundle install.

Config files are backed up before they are edited; `unregister` removes
exactly what `register` added.

The routing skill (`skills/hermes-vision/SKILL.md` in this repo, with
`{{PYTHON}}` / `{{SCRIPT}}` placeholders) is **not** installed into provider
skill dirs by default: the bundle parks any external `hermes-vision` skill
copy (moved to a timestamped backup, never deleted) and carries the
last-resort rules in its own `backroom-consult` skill, so an installed copy
would just be moved aside. Pass `--skill` (to `install` or `register`), or
set `HERMES_VISION_INSTALL_SKILL=1`, to also install it (into
`~/.claude/skills`, `~/.agents/skills`, `~/.grok/skills`,
`~/.kimi-code/skills`, whichever exist). When installed, the skill tells
the model to read the image itself first and to call these tools when they
add something. MCP tools:

| Tool | Arguments | Returns |
|---|---|---|
| `vision_identify` | `image`, `web` (true), `describe` (true) | one verdict: characters, rating, best sources with confidence, Lens summary, grounded caption, tags |
| `vision_describe` | `image` or `images`, `mode` (`describe`, `caption`, `tags`, `ocr`), `prompt`, `max_tokens`, `ground_tags`, `accurate` | the local model's answer |
| `vision_tags` | `image` or `images`, `general_threshold` (0.45), `character_threshold` (0.5), `top` | rating, characters, Danbooru tags (local) |
| `vision_search` | `image`, `engines` (comma list or `all`; `lens` = Google Lens), `detail` (`brief` / `full`) | best matches with confidence, then a few hits per engine |
| `vision_verify` | `image`, `claim` | CORRECT / WRONG / OMITTED per detail |
| `vision_batch` | `folder`, `ops`, `limit` (25), `sidecar`, `trigger`, `recursive`, `output` | a folder tagged/captioned into JSONL (+ LoRA `.txt` sidecars); resumable |
| `vision_server` | `action`: `status` (default) / `start` / `stop` | server, models, VRAM, taggers, cache |

Every image argument takes a path, an http(s) URL, a data URI, or the words
`clipboard` (the image on the Windows clipboard, or an image file copied in
Explorer) and `screen` (a screenshot of all monitors). Every tool takes
`fresh` (skip the cache) and `format`: `text` (default, a compact answer
written for a model to read) or `json` (the full structured result, also
sent as MCP `structuredContent`). Tools carry MCP annotations: everything is
read-only except `vision_batch` and `vision_server`, and `vision_identify`
and `vision_search` are marked open-world because they send the image to
the web (`web: false` keeps `vision_identify` local). The 0.6 names
`vision_lens` and `vision_status` still answer, as aliases.

The server starts on demand on the first request, so the tools work even
when it is stopped. From a shell:

```bash
python hermes_vision.py identify art.png                   # who/what, source, description, tags in one go
python hermes_vision.py identify clipboard --local         # the copied image, nothing sent to the web
python hermes_vision.py describe photo.jpg                 # frank full description
python hermes_vision.py describe screen --mode ocr         # read the screen
python hermes_vision.py describe a.png b.png --mode tags   # booru-style tags, several images
python hermes_vision.py verify photo.jpg "a woman in a red dress"
python hermes_vision.py tags art.png --top 30              # rating, characters, Danbooru tags (offline)
python hermes_vision.py search art.png [--full]            # artist / source / episode across six engines
python hermes_vision.py lens photo.jpg --describe          # Google Lens + local description
python hermes_vision.py describe art.png --ground-tags     # description grounded on the tagger's findings
python hermes_vision.py describe hard.jpg --accurate       # second opinion from the 26B model
python hermes_vision.py batch ./dataset --sidecar both --trigger mychar   # LoRA captions, resumable
python hermes_vision.py cache [--clear]                    # answer cache size / clear it
```

These commands take `--json` for machine-readable output (compact when
piped) and the image commands take `--fresh` to skip the cache;
`python hermes_vision.py capabilities` lists which command takes what. AI
agents start at [AGENTS.md](AGENTS.md).

`describe` exits 2 if the answer is still declined after its one direct
retry, so scripts can tell.

## Commands

| Command | What it does |
|---|---|
| `install [--model qwen35-9b\|qwen3vl-8b] [--quant q8_0\|q6_k\|q4_k_m] [--wire-hermes] [--autostart] [--no-taggers] [--accurate [q4_k_m\|iq3_m]] [--no-register] [--dry-run]` | Detect, download + verify, serve, register AI clients, taggers, smoke-test (Hermes wiring and autostart are opt-in) |
| `install-taggers` | Add the local booru taggers to an existing install |
| `install-accurate [--quant q4_k_m\|iq3_m]` | Download the accurate model (Q4_K_M on 16 GB cards, IQ3_M below) |
| `install-accurate --remove` | Stop the accurate model, delete its files (~17.6 GB at Q4_K_M) and drop its keys from the install record; the default model is untouched |
| `identify IMAGE [--local] [--no-describe] [--engines …]` | Taggers + reverse search + grounded caption in parallel, one verdict |
| `tags IMAGE… [--general 0.45] [--character 0.5] [--top N]` | Booru tags, rating and characters from the local taggers |
| `search IMAGE [--engines …\|all] [--full]` | Reverse image search (SauceNAO, IQDB, ascii2d, trace.moe, Yandex, E-Hentai; `all` adds Lens) |
| `batch FOLDER [--ops tags,caption] [--sidecar none\|tags\|caption\|both] [--trigger WORD] [--limit N] [--recursive]` | Tag/caption a folder into JSONL; skips images already done and retries failed ones |
| `plan "<request>"` | which command fits a request; loads nothing | | | |
| `cache [--clear]` | Answer cache entries and size, or empty it |
| `saucenao-key [--clear]` | Store your free SauceNAO key (hidden prompt; `.runtime/keys.json`) |
| `download [--model …] [--quant …]` | Only fetch/verify the model and runtime |
| `set --model qwen35-9b\|qwen3vl-8b` | Switch the vision model (downloads + verifies it if missing; the other model's files stay, so switching back is instant) |
| `start` / `stop` / `restart` | Hidden server start (adopts one already loading) / stop and free VRAM |
| `set --port --ctx --image-min-tokens --image-max-tokens --idle-sleep --load-mode --accurate-idle` | Change a setting; applied to the server and to Hermes |
| `set --hermes-profiles all\|name,name` | Opt in: route these Hermes profiles' image input to the local server (`configure` does the same); omitted keeps each provider's vision |
| `test [--full] [--image FILE --expect word,word]` | Smoke test; `--full` adds the nude photograph probe |
| `describe [--ground-tags] [--accurate]` / `verify` | Use the model from a shell (above) |
| `lens IMAGE [--describe] [--max-matches N] [--hl en] [--json]` | Identify the image with Google Lens (web; sends the image to Google) |
| `mcp` | Run the stdio MCP server (what clients launch) |
| `register [--apps claude,codex,grok,kimi] [--skill]` / `unregister` | Add/remove the MCP server (the routing skill only with `--skill`, or by naming `skills` in `--apps`) |
| `status [--json]` | GPU, files, server, Hermes wiring, client registration |
| `doctor [--json] [--deep]` | Every check with the fix for each problem; `--deep` re-hashes the model. A missing model file is a warning with the restore command, an idle server is normal |
| `capabilities [--full]` | Every command, its `--json` support and the exit codes, as JSON (for AI agents) |
| `configure [--profiles all\|name,name]` | Opt in: wire these Hermes profiles' `auxiliary.vision` to the local server |
| `restore` | Put Hermes `auxiliary.vision` back as it was (turns wiring off); remove autostart |
| `uninstall [--purge]` | restore + unregister + stop; `--purge` also deletes models and runtime |

All commands are `python hermes_vision.py <command>`; `HERMES-VISION.cmd
<command>` runs the same CLI from any folder. Double-click equivalents:
`INSTALL.bat`, `START-VISION.bat`, `STOP-VISION.bat` (`start-hidden.vbs`
for a windowless start). The `.bat` files pass their arguments on
(`START-VISION.bat --help` prints the help and loads nothing) and pause at
the end only when double-clicked (set `HVF_NO_PAUSE=1` to never pause).

Environment switches: `HERMES_VISION_NO_AUTOSTART=1` (never start the
server on demand), `HERMES_VISION_NO_SWAP=1` (share the GPU instead of
swapping out a sibling server), `HERMES_VISION_PROFILES=default,code`
(limit opt-in Hermes wiring to these profiles), `HERMES_VISION_FILE_LOG=0` (no file log),
`HERMES_VISION_BACKROOM_ROOT=<folder>` (Backroom-Forge somewhere other than
next to this folder), `HERMES_VISION_BROWSER=<path to a Chromium .exe>`
(the browser `lens` uses; default: Edge, then Chrome, Brave, Chromium),
`HERMES_VISION_NO_CACHE=1` (no answer cache), `HERMES_VISION_LENS_DUMP=<file>` (save the raw Lens page to diagnose a
changed Google layout), `HERMES_VISION_SAUCENAO_KEY=<key>` (SauceNAO key
without storing it), `HERMES_VISION_NO_SWAP_BACK=1` (keep the accurate
model loaded instead of swapping the default back).

## How it works

```
Hermes chat ──image──▶ auxiliary.vision (custom, opt-in) ─┐
Claude Code / Codex / Grok / Kimi ──MCP──────────────────┤
any script ──describe / verify CLI──────────────────────┤
                                                         ▼
                       http://127.0.0.1:8080/v1  (OpenAI-compatible)
                       llama-server (bundled llama.cpp, Vulkan)
                       -m Qwen3.5-9B-…-Q8_0.gguf  --mmproj mmproj-…-BF16.gguf
                                                 │
                                              your GPU
```

GGUF vision models ship as a main GGUF **plus a separate mmproj
projector**. llama-server loads both natively. Ollama's GGUF import drops
the projector — the model registers without the `vision` capability and
cannot see images (verified against Ollama 0.40.21) — and LM Studio needs
its desktop app running, which is why a bundled llama.cpp is the backend
here. The server binds `127.0.0.1` only; see [SECURITY.md](SECURITY.md).

| Card VRAM | Model | Quant | Weights | Projector | Context |
|---|---|---|---|---|---|
| 15 GB or more | Qwen3.5-9B | Q8_0 | 9.53 GB | mmproj-BF16, 0.92 GB | 8k |
| 11 GB or more | Qwen3.5-9B | Q6_K | 7.36 GB | (same) | 8k |
| Below 11 GB | Qwen3-VL-8B | Q4_K_M | 5.03 GB | mmproj-f16, 1.16 GB | 4k |

Per-model server flags come from the pin: Qwen3.5 runs with thinking off
(`--reasoning-budget 0`; with thinking on, every probe spent its whole
token budget thinking and returned no answer), and both models use Qwen's
recommended sampling (`--top-k 20 --top-p 0.8 --presence-penalty 1.5`),
which stopped long tag lists looping into "no_X, no_Y, …" until the token
cap. Clients still choose the temperature. The server runs one slot
(`--parallel 1`): with llama.cpp's default of four, the context is one pool
shared by every slot, and four image requests at once overflowed it and all
failed with "Context size has been exceeded"; one slot queues them instead.

GPU layers are not forced: llama.cpp's `--fit` places what fits in free
VRAM. If another llama-server on port 8081 (Backroom-Forge's text model)
holds the memory, vision waits until it is idle — never interrupting a
request — then swaps it out; that server reloads itself on its next
request. `HERMES_VISION_NO_SWAP=1` shares the card instead, at a large
speed cost (see Honest status). The swap takes Backroom-Forge's own GPU
lock and waits on its request leases, so both tools agree on who holds the
card. Local probes ignore `HTTP_PROXY`.

### Google Lens (`lens` / `vision_lens`)

A small local page posts the image to `lens.google.com` inside a headless
Edge/Chrome with its own profile (`.runtime/lens/profile`, separate from
your browser), waits for the results page to render, and reads it back as
text: the AI overview's prose (citation chips dropped), the visual-match
cards as `site — title` (product cards keep price and stock), and web
results. One search runs at a time; ~10 s warm, ~30 s on the first run.
There is no official free Lens API, so this follows Google's current page
layout — if Google changes it, the output falls back to the page's plain
text and `HERMES_VISION_LENS_DUMP` captures the page for a fix. Google may
decline to name private individuals in its overview; the visual matches
and web results still come back.

### Identify, cache and batch (AI-first layer)

`hvforge/api.py` is the one place both the MCP server and the CLI call, so
every surface behaves the same. `identify` starts the taggers, the reverse
search and the caption at once; the full description waits only for the tags
(seconds) so it can be grounded on them when the taggers recognise a
character (the tell for anime/illustration art; on photos and paintings
grounding leaked tag words into the caption, so it is skipped there). Its
SOURCE lines come from `best_matches`: IQDB at 88 %+ or SauceNAO at 85 %+ or
trace.moe at 90 %+ is "high"; lower scores, or an ascii2d hit whose artist
another engine also returned, are "medium"; the rest stay in
`vision_search detail=full`. A refusal in Google's AI overview is dropped
and Lens's visual-match titles are shown instead.

Answers are cached in `.runtime/cache/` under the SHA-256 of the image plus
everything that changes the answer (model file, mode, prompt, thresholds,
engine). Tagger scores are cached raw, so any threshold reuses them. Web
search results expire after 3 days; local-model answers do not (the key
names the model). `fresh` bypasses, `cache --clear` empties it, and
`HERMES_VISION_NO_CACHE=1` turns it off.

The MCP server keeps one tagger worker running with both models loaded, so
only the first tag call pays the ~4–15 s model load; later calls take
~1–2 s per image. The worker exits after 15 idle minutes to free its ~2 GB
of RAM. `batch` uses the same worker for the whole folder and appends one
JSON line per image, so a second call continues where the first stopped.

### Booru taggers (`tags` / `vision_tags`)

Both taggers run on onnxruntime (CPU) in a private venv,
`.runtime/tagger-venv`, so the forge itself keeps no dependencies. Each
call starts one worker process that loads both models (~4 s) and tags every
image given (~1–2 s each). WD EVA02 supplies the rating and character tags;
for general tags the score is the mean over the models whose vocabulary
holds the tag, kept at ≥ 0.45. On three Danbooru posts with their own tags
as ground truth, the merged list reached 0.80–0.83 precision and 0.67–0.70
recall on the explicit posts, and both WD EVA02 character tags and the
rating were right on all three. Kagami-24k comes as ONNX from its pinned
revision; WD EVA02's 2026 canary comes as PyTorch weights only, so install
exports it to ONNX once (torch-CPU + timm in a throwaway venv, ~1 min),
checks the export against PyTorch (max difference ~1e-5) and deletes the
weights and that venv. Every download is pinned by revision, size and
SHA-256.

### Reverse image search (`search` / `vision_search`)

All engines run in parallel and are merged into one answer; one engine
failing (rate limit, layout change, outage) is reported and the others
still answer. IQDB, trace.moe, Yandex and E-Hentai are plain HTTPS uploads.
SauceNAO uses its JSON API with your key. ascii2d sits behind a Cloudflare
check that turns headless browsers away, so it runs in the installed
Edge/Chrome with its window parked off screen and its own profile
(`.runtime/ascii2d/`), driven over the DevTools protocol (stdlib only),
and returns both its colour and feature search. Each engine receives the
image only when it is selected; nothing is cached.

### Accurate model (`describe --accurate`)

UNSEEN Gemma-4-26B-A4B NSFW (a 26B mixture-of-experts, 4B active) with its
own projector, pinned like the default model. It runs on port 8082 with
thinking off and a 560–1120 image-token budget. Both models do not fit a
16 GB card together, so starting one stops the other (waiting for an
answer in progress to finish first). After an accurate answer a detached
watcher swaps the default model back once the accurate one has been idle
for `accurate_idle_restore_seconds` (default 300; `set --accurate-idle`),
so Hermes — which calls port 8080 directly — gets its vision back without
anyone restarting it. On 16 GB the Q4_K_M quant (16.8 GB) keeps part of its
experts in system RAM through llama.cpp's `--fit`.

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
  arguments, netstat parsing incl. localized output, declined-answer matching,
  image loading, Hermes YAML reading, client-config editing, file lock,
  CLI, the Google Lens page parser on a fixture page, the reverse-search
  parsers (IQDB, SauceNAO, trace.moe, Yandex, E-Hentai, ascii2d), the
  tagger merge, the accurate-model record and server arguments, the MCP
  protocol over a real subprocess, the agent contract in AGENTS.md, the
  `.bat` launchers, the release archive contents and a public-text guard),
  `INSTALL.bat --dry-run`, a release-archive build, and `doctor --json`.
  CodeQL analyses the Python and the workflows. Releases follow
  [docs/RELEASE.md](docs/RELEASE.md).
- **Opt-in integration** (`HVF_HERMES_IT=1 python -m unittest
  tests.test_hermes_it`): configure → idempotent re-run → restore through
  the real Hermes CLI on throwaway profiles.
- **On the rig** (`python hermes_vision.py test [--full]`): the probes
  above against the live model. Measured numbers are in
  [Honest status](#honest-status).

## Honest status

Measured on the maintainer rig (RTX 4080 SUPER 16 GB, Q8_0, models on a
hard disk), v0.4.0, GPU otherwise idle:

| | Qwen3.5-9B (default) | Qwen3-VL-8B |
|---|---|---|
| Model load, cold from disk | 209–258 s | 66–153 s |
| Model load, file cached in RAM | 6–8 s | 7 s |
| Per image | ~0.4 s prompt processing (~3,000 tokens/s, 1,100–1,330 tokens) | ~0.5 s (~2,500 tokens/s) |
| Generation | ~69 tokens/s | ~70–76 tokens/s |
| Server VRAM while loaded | ~9.6 GB | ~9.8 GB |
| Smoke test (`test --full`) | 12/12 pass | 12/12 pass |
| Adult-photo accuracy (4 photos) | pose, anatomy, clothing of a second person correct | invented poses/details on 3 of 4 |

`--load-mode dio` and `none` were both measured slower than the default
(8B: dio 94–177 s, none 244 s), so loading stays on llama.cpp's default.

| Earlier measurements (v0.3.0, 8B) | |
|---|---|
| After 10 idle minutes | weights unloaded: ~2.2 GB total in use (desktop only) |
| First request after idle sleep | 11.5 s (reload), then back to ~1.5 s |
| Sharing the card with a resident 9B text model (`HERMES_VISION_NO_SWAP=1`) | 516 s load, ~1.9 tokens/s — usable only as a last resort |

- **Complete on the probes, verified rather than assumed.** A classical
  painting is described in full, direct text about mature content is answered
  in direct wording, and `test --full` adds a real nude photograph. Run
  `test --image yourfile.jpg` on your own material before relying on it.

- **Windows + Vulkan is the tested path,** on NVIDIA. Other GPUs with
  Vulkan should work but are untested; other OSes are untested.
- **Q8_0 headroom is thin on a 16 GB card** with a busy desktop. If you
  run GPU-heavy apps alongside, install with `--quant q6_k`.
- **Caption checks (`verify`) are wordier on the 9B,** and it sometimes
  lists loosely related details under CORRECT; the WRONG and OMITTED lists
  were right in every run. The 8B keeps the format tighter but misreads
  more of the image.
- **A cold load of the 9B from a hard disk takes ~3.5–4 minutes.** Idle
  sleep keeps the process and the file cache, so later wakes are seconds.
- **Profiles wired by v0.2 or earlier have no recorded prior values,**
  so `restore` returns them to Hermes' defaults (`provider: auto`).
  Profiles first wired by 0.3.0+ get their exact previous values back.
  0.8.0 stops wiring by default and unwires what earlier installs had wired.
- **If a sibling tool swaps the vision server out,** an AI call restarts it
  on demand (MCP tools and CLI). `start` brings it back without a call.
- **Google Lens is a web search, not local.** On three public-domain test
  images it named the Eiffel Tower, Botticelli's *Birth of Venus* (with
  artist, medium and the Uffizi) and the exact Fortepan archive record of
  the 1906 studio nude, with matching source pages. Google's overview
  declines to identify private people and its layout can change.
- **The 26B "accurate" model is a second opinion, not an upgrade.** A/B on
  six probes (a 1906 studio photograph, *The Birth of Venus*, a portrait
  photo, three Danbooru posts checked against their own tags), each model
  alone on the card:

  | | Qwen3.5-9B Q8_0 (default) | Gemma-4-26B-A4B Q4_K_M | Gemma-4-26B-A4B IQ3_M |
  |---|---|---|---|
  | Per image (warm) | 7–17 s | 15–25 s | 11–18 s |
  | Generation | 57–70 tokens/s | ~31 tokens/s (part in system RAM) | ~53 tokens/s |
  | Venus's hands | right | right | right |
  | Two-figure explicit anime pose | closer (on her stomach) | wrong (on her back, invented an object) | wrong |

  Grounding with the taggers (`--ground-tags`) put the right character
  names in both models' answers and removed the invented object; which name
  belongs to which figure was still guessed wrong by both. For anime art the
  tagger output itself was the most reliable reading of pose and acts.
- **Reverse search depends on outside sites.** In testing IQDB found the
  Danbooru, Gelbooru and Yande.re posts of an explicit image at 92–95 %,
  ascii2d found the Pixiv original and artist of an illustration, trace.moe
  matched an anime frame at 99.6 % with episode and timestamp, and Yandex
  listed the pages carrying the image. Google Lens on the same illustration
  named the wrong artist. E-Hentai answered every search with an exact-file
  lookup (its similarity scan reported off), so it finds galleries holding
  that exact file only. SauceNAO was not exercised live (it needs a key);
  its parser is unit-tested on its API response format.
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
- **Hermes still answers images from the cloud.** That is the default: each
  profile keeps its provider's vision. To route a profile's images through the
  local model, opt in with `configure --profiles NAME`, start a new chat
  (config is read per session) and run `status`.
- **`lens` shows a block page or no results.** Google answered with a
  captcha or consent page, or changed its layout. Wait and retry (solving
  one search at lens.google.com in a normal browser clears a captcha for
  your connection), or capture the page with
  `HERMES_VISION_LENS_DUMP=lens.html` and report it.
- **An AI client does not show the tools.** Restart it (MCP servers load
  at start), then `status` shows each client's registration.

## Rollback

```bash
python hermes_vision.py restore            # Hermes wiring off, auxiliary.vision back, autostart removed
python hermes_vision.py uninstall          # + unregister AI clients, stop server
python hermes_vision.py uninstall --purge  # + delete models/ and .runtime/ (~10 GB)
```

## Credits and licenses

- This tool's code: MIT — see [LICENSE](LICENSE).
- Model weights: Qwen3.5 and Qwen3-VL by Alibaba, used here as the
  Aggressive GGUF builds by HauhauCS on Hugging Face. Weight licenses are
  upstream's; check the model card before redistributing weights.
- Runtime: [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT),
  pinned release build downloaded at install time.
- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous
  Research — this tool can point its `auxiliary.vision` client at the local
  server (opt-in; every profile keeps its provider's vision by default).
- Test imagery: the chart is generated by the tool; *The Birth of Venus*
  (public domain), the portrait (CC0) and the nude photograph (public
  domain, Fortepan) are fetched from Wikimedia Commons at test time and
  are not redistributed in this repository.
