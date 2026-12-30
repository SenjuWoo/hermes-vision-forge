# Changelog

## 0.10.0 — 2026-12-30

**Fixed**
- **`batch` retries images that failed.** A second call used to count a row with
  an error as done and report success, leaving holes in a dataset. The reply
  now also says how many were `retried`.
- **`identify` without the taggers says so** (`errors.tags` and the command that
  installs them); `doctor` lists the taggers before an install too.
- The test gate passes in a clone inside the user profile.

**Added**
- `plan "<request>"`: which command fits, without loading anything.

## 0.9.3 — 2026-12-18

Pin update.

**Changed**
- **onnx 1.23.2 -> 1.24.0** for the one-off WD EVA02 ONNX export
  (throwaway venv, removed after the export). The export script ran
  unchanged with the other pins on CPython 3.14: ONNX parity against
  PyTorch 1.2e-5 (the gate is 1e-3), 39 s, and the new graph gives the same
  logits as the installed WD EVA02 model (max difference 0). The exporter
  still writes opset 18 (its request for 17 cannot be down-converted, on
  1.23.2 as on 1.24.0), so the model the runtime loads is unchanged.
  onnx 1.24 needs CPython 3.11+, the same floor torch already sets for the
  export; the tagger runtime venv is unchanged.

## 0.9.2 — 2026-12-18

Agent docs.

**Changed**
- `AGENTS.md` has a learning-loop rule: read the local `lesson-inbox/`
  before working and close each lesson on its merits; anything another
  tool's owner should not have to rediscover goes to that owner with the AI
  bundle's `lesson.py drop`, not only defects.

## 0.9.1 — 2026-12-17

Pin update.

**Changed**
- **torch 2.15.0 -> 2.16.0** for the one-off WD EVA02 ONNX export (CPU
  wheel, throwaway venv). The export script ran unchanged on 2.16.0 with the
  other pins: ONNX parity against PyTorch 3e-9 (the gate is 1e-3), 53 s.
  torch 2.16 removes the TorchScript frontend (`torch.jit.script`/`trace`);
  the export already uses the `torch.export`-based exporter, so nothing else
  changes. torch needs CPython 3.11+ (true since 2.15).
- `upstreams.json`: llama.cpp stays on b13056 with a recorded hold. b13435
  loads, keeps every server flag the forge passes, and answered through the
  accurate model, but was slower than b13056 in a same-PC comparison (first
  answer and warm generation); it is re-checked once the default model is
  back on disk.

## 0.9.0 — 2026-12-15

Agent-first pass: the launchers and the CLI keep their promises to an AI
caller, doctor tells forge health apart from what the PC has, and a release
has one documented path.

**Fixed**
- **`START-VISION.bat` / `STOP-VISION.bat` pass their arguments on.**
  `start-vision --help` used to start the server and load the model;
  now `--help`, `/?` and `--version` print and exit without loading
  anything, every other argument reaches `hermes_vision.py start|stop`, the
  exit code comes back, and a failed start is no longer re-run blindly
  through `py -3`. They (and `INSTALL.bat`) pause only for a double-click:
  never with arguments, never when stdin is not a console, never with
  `HVF_NO_PAUSE=1`. `HERMES_VISION_PYTHON` picks the interpreter.
- **Health probes answer "down" in 0.3 s.** A refused loopback port cost
  ~2 s per HTTP probe on Windows; a socket pre-probe now skips the request.
  `doctor` with the server down: 4.7 s measured before, ~1 s after.
- **Doctor: a missing model file is a named warning, not a red forge.** It
  names the file and the exact restore command (`download`, which re-fetches
  the pinned revision and checks its sha256), says what still works, and
  drops the cached hash of any file that is gone so the install record never
  vouches for it. A corrupt file is still a FAIL. Doctor also saves the
  record when it changes (an in-place edit hid every change before).
- **Doctor: an idle server is normal.** Since 0.8.0 the server starts on the
  first call, so "down" is OK unless Hermes image input is wired to it.
- `--help` no longer lists `swap-back ==SUPPRESS==`; the internal command
  still runs for the accurate model's idle watcher.
- A missing model file now tells you to run `download` everywhere (the
  server said `install`).
- A Codex/Grok `[mcp_servers.toolbox.env]` sub-table no longer counts as a
  second aggregator (`via toolbox, toolbox.env`).
- `saucenao-key` refuses without a console instead of waiting on a hidden
  prompt; set `HERMES_VISION_SAUCENAO_KEY` for non-interactive use.

**Added**
- `capabilities [--full]`: every command, its `--json` support, which ones
  load the GPU, and the exit codes, as JSON under 8 KB.
- `--json` on `start`, `stop`, `restart`, `test`, `cache`,
  `install-accurate`, `register`, `unregister` and `version`. JSON output is
  compact when piped, and progress lines go to stderr under `--json`.
- A usage error under `--json` is one envelope on stdout
  (`{"ok":false,"error":"usage","message","fix","next"}`), stderr empty,
  exit 2; `next` names the subcommand's `--help`. A runtime failure under
  `--json` is an envelope too (exit 1).
- `install-accurate --remove`: stops the accurate model, deletes its files
  (~17.6 GB at Q4_K_M) and drops its keys from the install record.
- Doctor reports installed routing-skill copies that drift from the source
  by content hash, and configured paths (`HERMES_VISION_BACKROOM_ROOT`,
  `HERMES_VISION_BROWSER`) that no longer exist.
- `HERMES-VISION.cmd`: the full CLI from any folder.
- `AGENTS.md` (the agent contract) and `CLAUDE.md` pointing at it;
  `docs/RELEASE.md` and `tools/build_release.py` for the release ZIP.
- `uabs-companion.json` lists the new launcher and every agent verb.

**Tests**
- New: agent contract (byte ceilings for `capabilities`, `doctor --json`,
  `status --json`; usage envelope; `--help` starts nothing), the `.bat`
  launchers (forwarding, exit code, no pause off a console, `INSTALL.bat
  --dry-run`), fast health probe, doctor's missing-model warning and record
  pruning, skill drift, `install-accurate --remove`, the release archive
  holding every file the docs name, and a public-text guard. CI runs
  `INSTALL.bat --dry-run` and the release-archive build.

## 0.8.1 — 2026-12-13

Coordination with the Ultimate AI Starter Bundle (uabs v8.69.2+): the bundle
parks any external `hermes-vision` skill copy and launches the MCP server
through its uabs-toolbox aggregator, so the forge stops fighting it.

**Changed**
- **The routing skill is opt-in now.** `install`/`register` no longer copy
  `skills/hermes-vision/SKILL.md` into provider skill dirs; the bundle parks
  such copies by design (moved to a timestamped backup, never deleted) and
  carries the last-resort rules in its own `backroom-consult` skill. Pass
  `--skill` (to `install` or `register`), name `skills` in `--apps`, or set
  `HERMES_VISION_INSTALL_SKILL=1` to install it anyway. The in-repo source
  skill is unchanged.
- **No duplicate direct MCP entry beside an aggregator.** A client whose MCP
  config already contains a `toolbox` server (Claude Code / Grok on a
  uabs-managed machine) keeps that route; `register` reports
  `via <name> (aggregator; direct registration skipped)` instead of adding a
  direct entry the bundle would park at its next install. Codex/Kimi (no
  aggregator) still get direct entries.
- **`doctor`/`status` treat the parked state as correct.** An absent skill
  now reports OK ("the bundle parks this skill; tools stay reachable via
  MCP/CLI") instead of a warning asking to re-register, and the same applies
  to aggregator-routed MCP. `unregister` still removes forge-installed
  copies on request.

**Tests**
- 82 tests pass (6 new: skill skipped by default, skill installed when
  named, TOML aggregator parsing, direct entry skipped under an aggregator,
  direct entry added without one, descriptive absent-skill report; dry-run
  plan wording for `--skill`).

## 0.8.0 — 2026-12-13

Local vision is opt-in for Hermes image input, and nothing sits in VRAM from
logon.

**Changed**
- **`install` no longer points Hermes `auxiliary.vision` at the local model.**
  An explicit auxiliary backend makes Hermes route every attached image
  through it and hand the main model a text description instead of the pixels
  (`agent/image_routing.py`), which replaces a frontier model's own, stronger
  and faster vision for screenshots, small print and ordinary photos. The
  default leaves every profile on its provider; the MCP tools and the CLI keep
  serving local vision on demand. `install --wire-hermes` (or
  `configure --profiles NAME,NAME|all`) opts in, `restore` undoes it, and an
  upgrade from 0.7.0 unwires what earlier installs had wired.
- **No autostart shortcut by default.** The server starts on the first call
  and its weights leave VRAM after 10 idle minutes; `install --autostart`
  keeps the logon shortcut for those who want it. A resident model holds the
  GPU while loaded, which can disturb desktop capture (computer-use).
- `status` and `doctor` say which route each profile uses, flag opt-in wiring
  with its trade-off, and report the autostart state.
- MCP tool descriptions, the server instructions and the installed skill put
  the model's own reading first and scope the tools to what they add: content
  a provider declined or softened, booru tags and character names,
  reverse-search sourcing, folder captioning. Wording only — prompts, tools and
  answers are unchanged.

**Tests**
- New: opt-in default (a 0.7 record counts as off), `configure` refusing
  without opt-in, the install flag matrix, `unwire`, and a skill/MCP wording
  guard. 75 tests pass.

## 0.7.0 — 2026-12-11

AI-first: fewer calls, shorter answers, faster repeats.

**New**
- **`vision_identify` / `identify`: one call answers "what is this image".**
  The taggers, the reverse search (SauceNAO, IQDB, ascii2d, trace.moe,
  Yandex, Google Lens) and a local caption run in parallel and come back
  as one short verdict: characters, rating, best sources with a
  confidence (`high` / `medium`), the Lens summary, the caption and the
  tags. About 20 s on an explicit anime image in testing, instant when
  asked again. `web: false` / `--local` keeps the image on the machine.
  The caption is grounded on the tags only when a character is
  recognised (anime/illustration art), because on paintings and photos
  tag words leaked into the caption.
- **Answer cache keyed by image content.** Every tool remembers its answer
  under the image's SHA-256 plus every setting that changes it (model,
  mode, prompt, thresholds, engine). Search results expire after 3 days.
  `fresh` / `--fresh` bypasses, `cache [--clear]` shows or empties it,
  `HERMES_VISION_NO_CACHE=1` turns it off.
- **Taggers stay loaded in the MCP server.** The first tag call loads both
  models; later calls take ~2 s instead of ~10–15 s. The worker exits
  after 15 idle minutes to free its ~2 GB of RAM.
- **`vision_batch` / `batch`: tag and caption a folder** into JSONL,
  optionally writing LoRA-style `.txt` captions (with a trigger word)
  next to each image. It resumes: images already in the output are
  skipped, and `limit` keeps each MCP call short.
- **`clipboard` and `screen` as images.** Any image argument accepts the
  image on the Windows clipboard (or an image file copied in Explorer) or
  a screenshot of all monitors.
- **Compact replies by default.** `vision_search` now leads with BEST
  MATCHES and shows at most 3 deduplicated hits per engine, with one line
  for engines that found nothing (about 1.1k characters instead of 5k on
  a test image); `detail: full` / `--full` gives everything. Every tool
  takes `format: json` for the full structured result, also sent as MCP
  `structuredContent`.
- MCP tools carry titles and annotations (read-only, open-world).
  `vision_status` and `vision_server` merged into
  `vision_server action=status|start|stop`; Google Lens is an engine of
  `vision_search` (`engines: lens`). The old names still answer.
- `tags --top N`, `search --full`, `--fresh` and `--json` on every
  image command.

**Fixed**
- IQDB results no longer show "Best match" as their title.
- A Google AI overview that declines an explicit image is replaced by a
  note, and Lens's visual-match titles (which often name the artist) are
  shown instead.

- Audit (pre-release): restored the strong local prompt wording v0.4.2 had
  neutralised (describe/caption/verify/frank retry and the smoke text
  probe now again say without softening/euphemism/omission, explicit
  wording, do not refuse). `identify` now uses the full describe mode
  instead of the shorter caption mode.

## 0.6.1 — 2026-12-11

- The SauceNAO key in `.runtime/keys.json` is now encrypted with Windows
  DPAPI (readable only by your Windows user; a 0600 file elsewhere). A key
  saved by 0.6.0 as plain JSON is still read and is re-encrypted the next
  time it is saved. 0.6.0 was tagged but never released.

## 0.6.0 — 2026-12-11

**New**
- **Local booru taggers, offline:** `vision_tags` (MCP) and `tags IMAGE…`.
  WD EVA02 tagger (2026 canary, Danbooru data to May 2026) gives the rating
  and recognised anime/game **characters by name**; Kagami-24k adds a 24k
  general vocabulary. Their general tags are merged (mean score over the
  models that know the tag, kept at ≥ 0.45). Explicit content is tagged
  plainly. Runs on the CPU in a few seconds with onnxruntime in a private
  venv (`.runtime/tagger-venv`), so the forge itself stays stdlib-only.
  WD EVA02 ships as PyTorch weights only: install exports it to ONNX once
  and checks the export against PyTorch (max difference ~1e-5), then
  deletes the export environment. `install` sets the taggers up
  (`--no-taggers` skips; `install-taggers` adds them to an existing install).
- **Reverse image search across free engines that do not filter adult
  content:** `vision_search` (MCP) and `search IMAGE [--engines …]`, all in
  parallel, merged into one answer: SauceNAO (Pixiv, boorus, E-Hentai:
  artist, source, characters), IQDB (Danbooru, Gelbooru, Yande.re,
  Zerochan and more, with their tags), ascii2d (Japanese illustration
  originals on Pixiv and X, colour and feature search), trace.moe (anime
  screenshot → title, episode, timestamp), Yandex (pages carrying the
  image; real photos, people, faces) and E-Hentai (galleries holding the
  file); `--engines all` adds Google Lens. One failing engine never sinks
  the rest. SauceNAO is the one opt-in: a free account key, stored with
  `saucenao-key` (hidden prompt, `.runtime/keys.json`, never printed) or
  `HERMES_VISION_SAUCENAO_KEY`; without it SauceNAO is skipped.
- **Accurate model, on demand:** `describe --accurate` / `vision_describe`
  `accurate: true` answers with UNSEEN Gemma-4-26B-A4B NSFW (`install
  --accurate` or `install-accurate`; Q4_K_M on 16 GB cards, IQ3_M below).
  It runs on its own port (8082), swaps the default model out while it
  works, and a detached watcher swaps the default model back after
  `set --accurate-idle` seconds idle (default 300), so Hermes, which
  talks to port 8080 directly, gets its vision back on its own.
- **Tag-grounded descriptions:** `describe --ground-tags` /
  `vision_describe` `ground_tags: true` runs the taggers first and hands
  their tags and character names to the model. On anime art this named
  the characters and removed a hallucinated object in testing.
- `status` and `doctor` report taggers, accurate model and SauceNAO key.

**Notes**
- A/B on six probes (photo, painting, portrait, three Danbooru posts with
  their tags as ground truth): the 26B did not out-score the default 9B,
  which matched or beat it on pose; it is a second opinion, not an upgrade.
  The taggers were the most reliable source for characters, acts and
  viewpoint on anime art.
- ascii2d sits behind a Cloudflare check that turns headless browsers
  away, so it runs in the system browser with its window parked off screen
  (own profile under `.runtime/ascii2d/`).
- E-Hentai answered every search in testing with an exact-file lookup (its similarity scan reported off); results say so.

## 0.5.0 — 2026-12-11

**New**
- Google Lens web identification, free and without an API key:
  `vision_lens` (MCP) and `python hermes_vision.py lens IMAGE`. The local
  model says what is in a picture; Lens names what it is — landmark,
  artwork and artist, product, character, species, place, the archive or
  page a photo comes from — and returns Google's AI overview, the
  visual-match cards (site — title, products with price and stock) and
  web results. It runs the Edge or Chrome already installed, headless, with
  its own profile under `.runtime/lens/`; nothing extra to install.
  `describe` / `--describe` appends the local model's description, so an
  AI with no or weak vision gets identity and content in one call. Unlike
  the other tools this one sends the image to Google.
- `doctor` checks for a browser Lens can use and `status` reports it;
  `HERMES_VISION_BROWSER` picks one, `HERMES_VISION_LENS_DUMP` saves the raw
  page if Google's layout changes.
- The routing skill and MCP instructions route "what/who/where is this"
  questions to `vision_lens`. Re-run `python hermes_vision.py register`
  after upgrading and restart MCP clients to pick it up.

**Fixed**
- The vision server now runs one request slot (`--parallel 1`). With
  llama.cpp's default four slots the 8k context was one pool shared by all
  of them; four image requests arriving together overflowed it and every
  one failed with "Context size has been exceeded". Requests now queue and
  each gets the whole context. `install.json`'s `server_flags` is
  refreshed on the next server start; `restart` applies it now.

## 0.4.3 — 2026-12-09

**Changed**
- Small wording tidy-up in the module documentation. No behaviour change:
  same model, prompts, pins and commands as 0.4.2.

## 0.4.2 — 2026-12-09

**Changed**
- Wording pass across the routing skill, MCP server instructions and tool
  descriptions, the local vision prompts, README and CLI help: the same
  local model and the same complete-description behaviour, in neutral
  terms (local vision, adult content, detailed readings, declined
  answers). No behaviour change — model pins, the server alias, prompt
  content coverage and the declined-answer retry are unchanged; the
  model display labels simply drop one adjective. Re-run
  `python hermes_vision.py register` after upgrading so installed
  clients pick up the refreshed skill, and restart MCP clients so they
  reload the server instructions.

## 0.4.1 — 2026-12-08

**Changed**
- Routing wording (skill, MCP instructions, README): the vision specialist
  is now "not a *technical* advisor" — never consult it for code,
  architecture or technical decisions, but **do** consult it for adult and
  other content planning tied to an image (pose, caption, scene or
  character detail). The earlier blanket "never consult it for plans"
  wrongly ruled out exactly that use. No behaviour change in the tools
  themselves.
- Docs and CLI help now frame Hermes wiring consistently as a declared
  set: only profiles declared via `set --hermes-profiles` route vision to
  the local server; profiles not declared keep their provider's vision by
  design. Wording only — the declared-set behaviour is unchanged.

## 0.4.0 — 2026-12-08

**New**
- Qwen3.5-9B Aggressive is the default vision model on cards
  with 11 GB or more. Side by side with the Qwen3-VL-8B on the same probes
  (four adult photographs, classical nude art, a portrait, a generated
  chart, tags, caption checks and adult text), the 9B got pose, anatomy
  and a second person's clothing right where the 8B invented details, at
  the same speed and VRAM. 8 GB cards keep the 8B.
- `install --model`, `download --model` and `set --model qwen35-9b|qwen3vl-8b`
  choose or switch the model. Switching downloads and verifies the new pin
  first; the old files stay, so switching back is instant. Existing installs
  keep their 8B until you switch.
- Per-model server flags come from the pin and land in `server_flags` for
  sibling tools: thinking is off for Qwen3.5 (with it on, every probe spent
  its token budget thinking and answered nothing), and both models use
  Qwen's recommended sampling, which stops long tag lists from looping.
- `status` / `status --json` name the model (`model.key`, `model.name`,
  `gpu.auto_model`); `install.json` records `model`.
- The README, skill and MCP instructions say plainly that this is a vision
  specialist, not an advisor: code, plans and technical decisions belong to
  the frontier model.

**Measured, not adopted**
- `--load-mode dio` loaded slower than the default (8B: 94–177 s vs 7–66 s),
  so loading stays on llama.cpp's default.

**Upgrade**
- `python hermes_vision.py set --model qwen35-9b` (about 10.5 GB download),
  then restart your AI apps so they pick up the refreshed skill.

## 0.3.1 — 2026-12-08

**New**
- `set --hermes-profiles creative,sillytavern` (or `all`, the default) chooses
  which Hermes profiles send images to the local model. The local 8B model is
  the detailed reader for adult images; profiles that mostly read
  UI, code or layout screenshots can stay on their provider's stronger vision.
  Profiles taken out of the set are put back as they were. `status`, `doctor`
  and `status --json` (`hermes_profiles`) report the declared set.
- The MCP instructions and the skill now say what the tools are for (adult
  images) and that UI screenshots and technical judgement belong to
  the calling model's own vision.

**Fixed**
- Health checks, requests and server probes to the local llama-server no
  longer go through `HTTP_PROXY` / `HTTPS_PROXY`; with a proxy set, the server
  was reported down.
- Swapping out Backroom-Forge's text server now takes Backroom's GPU lock and
  honours its request leases, so a text server that has just loaded for a
  waiting request is no longer killed before that request arrives.

## 0.3.0 — 2026-12-08

Audit and upgrade release: every AI tool on the machine can now use local
vision, the server shares the GPU safely, and several broken paths are fixed.
Run `python hermes_vision.py install` again (idempotent: verified files are
not re-downloaded) and restart your AI apps.

**New**
- `describe <image...>` (modes `describe`, `caption`, `tags`, `ocr`; `--prompt`,
  `--json`) and `verify <image> <claim>` from any shell; paths, URLs or data URIs.
- `mcp`: a stdio MCP server (`vision_describe`, `vision_verify`,
  `vision_status`, `vision_server`) and `register` / `unregister`, which add it
  plus a routing skill to Claude Code, Codex, Grok and Kimi (install does this
  by default; `--no-register` skips it).
- `doctor` (every check with its fix, `--json`, `--deep` re-hash), `set`
  (port, context, image-token budget, idle sleep, load mode — stored in the
  install record and applied to the server and Hermes), `restart`,
  `uninstall [--purge]`, `--version`.
- Idle sleep: the server unloads its weights after 10 idle minutes and reloads
  on the next request, keeping the port (`--idle-sleep 0` turns it off).
- One automatic retry with a direct system prompt when an answer is declined.
- `HERMES_VISION_PROFILES=default,code` limits Hermes wiring to the named
  profiles; `HERMES_VISION_NO_AUTOSTART=1` never starts the server on demand.
- `test --full` adds a real nude photograph probe (the photographic case);
  `test --image <file> --expect words` probes your own image.

**Fixed**
- Cold starts failed the install/test: a hard 240 s load deadline met a
  measured 4-minute cold load. Readiness now follows `/health` (503 while
  loading) and only a dead process ends the wait.
- Concurrent starts (two agents, autostart, a sibling tool) spawned duplicate
  servers that thrashed the disk and VRAM. Starts are serialised by a file
  lock, a server that is still loading is adopted, and `stop` only kills
  processes that really are llama-server.
- GPU sharing with Backroom-Forge's text server: vision waits until that
  server is idle (never mid-request) before taking the VRAM;
  `HERMES_VISION_NO_SWAP=1` shares the card instead (partial offload: slow,
  about 2 tokens/s next to a resident 9B text model). `-ngl 999` was removed
  so llama.cpp's `--fit` offloads what does not fit instead of aborting.
  If a load is killed (another tool swapping in its own model), the retry
  checks free VRAM again instead of reloading into a shared card.
- Port listeners are found on non-English Windows too (the netstat state word
  is localized); only llama-server processes are ever stopped.
- `restore` did nothing when backups had been cleaned up, and by design
  copied whole stale config files back. It now records each profile's prior
  `auxiliary.vision` values (before the first write, so a half-failed
  configure is still restorable) and sets exactly those keys back.
- `status` took ~6 minutes (30 Hermes CLI calls); it now reads the configs
  directly (~8 s). `configure` runs profiles in parallel, skips unchanged
  keys and keeps two backups per profile instead of one per run forever.
- Downloads are pinned (exact Hugging Face revision, llama.cpp release
  asset) and verified by size + SHA-256; partial files never look installed;
  `download --quant` is honoured; a different runtime build is replaced.
- Smoke-test photos are pinned Commons files (results comparable across
  runs); unreachable probe images are reported as skipped, not failed.
- Declined-answer detection no longer flags ordinary descriptions ("unable to see
  her face").
- `INSTALL.bat` no longer claims to install Ollama and finds Python via the
  `py` launcher; hidden autostart runs log to `logs/hermes-vision.log`.

**Internal**
- Opt-in integration test (`HVF_HERMES_IT=1`) runs configure -> restore
  through the real Hermes CLI on throwaway profiles.
- Code split into the `hvforge/` package (`hermes_vision.py` stays the entry
  point); unittest suite (units, CLI, MCP protocol) on Python 3.10 and 3.14 in CI.
- `install.json` gains `server_flags` (for sibling tools that spawn this
  model) and verified-file hashes; existing keys are unchanged.

## 0.2.0 — 2026-12-08

Image sizing and VRAM optimization. Restart the vision server
(`python hermes_vision.py stop` then `start`) to pick this up.

- `--image-max-tokens 1280`: multi-megapixel originals downscale
  (aspect preserved) to roughly a 1280×720-equivalent budget instead of
  the 2116-token default, bounding worst-case encoder/KV memory.
- `--image-min-tokens 1024`: small crops are upscaled server-side to a
  useful token floor. Validated on a 300px face crop — freckles and hair
  detail that native size lost (and that a manual 3× upscale only partly
  recovered) are resolved at the floor, with no client-side upscaling.
- `--cache-type-k/v q8_0`: KV cache quantized (~half the fp16 KV VRAM at
  8k context for this architecture).
- Reliability: server start retries once after an early exit (transient
  logon/GPU contention), `stop` finds the listening pid via `netstat`
  when its state file is missing, and smoke-test requests retry once
  across a concurrent server restart by another Hermes chat.
- Measured on a 10.8 MP image: peak VRAM +487 MiB over same-moment idle
  (uncapped baseline +561 MiB); full smoke test passes on the new args.

## 0.1.1 — 2026-12-08

Presentation release — no installer behavior changes.

- README rebuilt to the house standard: centered hero with descriptive alt
  text, CI/release/platform/license badges, nav line, "What you get",
  a tour with real smoke-test imagery (`docs/presentation/`), requirements
  table, how-it-works diagram, verification section separating CI-proven
  from rig-proven claims, honest-status limits, troubleshooting, rollback.
- Releases now ship a ready-to-run ZIP asset (double-click `INSTALL.bat`
  after extracting) with its SHA-256 in the release notes.
- CodeQL workflow's checkout pin aligned with the CI workflow (v7.0.1).

## 0.1.0 — 2026-12-07

First release.

- One-command installer (`INSTALL.bat` / `python hermes_vision.py install`):
  GPU detection, VRAM-based quant pick (Q8_0 / Q6_K / Q4_K_M), resumable
  model download, bundled llama.cpp (b13056, Vulkan x64) download.
- Local vision server: `llama-server` with the mmproj projector, alias
  `hermes-vision-uncensored`, OpenAI-compatible API on
  `http://127.0.0.1:8080/v1`, hidden/detached with PID-tracked start/stop.
- Hermes wiring for every profile (`auxiliary.vision` → local server) with
  timestamped config backups and a `restore` command.
- Logon autostart shortcut (`--no-autostart` to skip).
- Built-in smoke test, four probes: generated chart image (code + color
  accuracy), a real portrait photo, a nude figure in classical art
  (described in full), and an adult-text probe. Model chosen by live
  A/B test: the Aggressive build passed all probes; a softer
  abliterated build declined the text probe and was rejected.
  Verified on an RTX 4080 SUPER 16 GB: Q8_0, ~15.4 GB VRAM in use total
  (incl. desktop), all 10 Hermes profiles wired and proven end-to-end
  through Hermes' own vision path.
