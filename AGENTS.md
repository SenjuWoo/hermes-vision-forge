# Agents

Hermes-Vision-Forge runs a local vision model (Qwen3.5-9B GGUF on llama.cpp),
booru taggers and reverse image search for any AI tool. It is a last resort:
read the image yourself first, call this when your own vision is unavailable
or declined, or for tags, character names and sources. It is never the
default vision route. This file is the agent contract; `CLAUDE.md` points here.

## Entry

- `python hermes_vision.py <command>` from this folder, or `HERMES-VISION.cmd
  <command>` from any folder. Stdlib only, Python 3.10+.
- Start with `capabilities` (every command, its `--json` support, exit codes;
  under 8 KB, `--full` adds usage), then `doctor --json` and `status --json`.
- Gate: `python -m unittest discover -s tests` (no GPU, no network).
- `--json` gives one JSON document on stdout (compact when piped; progress
  lines go to stderr). A usage error under `--json` is
  `{"ok":false,"error":"usage","message","fix","next"}` on stdout, stderr
  empty, exit 2; `next` names the subcommand's `--help`.
- `--help` and `--version` (also on `START-VISION.bat` / `STOP-VISION.bat`)
  load nothing and never pause. No command prompts except `saucenao-key`,
  which refuses without a console; set `HERMES_VISION_SAUCENAO_KEY` instead.

Exit codes: `0` ok; `1` the action failed (doctor: verdict FAIL); `2` usage
error, or describe/verify got a declined answer, or identify/lens/search found
nothing; `130` interrupted.

## GPU

`start`, `restart`, `test`, `describe`, `verify`, `identify` (unless
`--no-describe`), `lens --describe`, caption ops in `batch` and `install`
load a model on the GPU (10 s to 4 min) and may stop Backroom-Forge's text
server on :8081 to free VRAM. `doctor`, `status`, `capabilities`, `tags`,
`search`, `lens`, `cache` and every `--help` do not.

## Rules

- Never commit `models/`, `.runtime/`, `logs/`, `tests_out/`, `dist/`.
- Backroom-Forge reads port 8080, `.runtime/install.json` keys (`main_gguf`,
  `mmproj`, `ctx_size`, `port`, `server_flags`) and `.runtime/server.json`
  `pid`: add keys, never rename them.
- Hermes `auxiliary.vision` wiring, logon autostart and the routing skill
  (`skills/hermes-vision/SKILL.md`) are opt-in; keep them off by default.
- The local prompts in `hvforge/vision.py` and `hvforge/smoke.py` are direct
  on purpose (adult content is in scope); a test guards their wording.

## Learning loop

- Before working, read `lesson-inbox/` and judge each lesson on its merits:
  reproduce a defect and fix it with a test, fold in anything else that
  holds, then close it with `lesson.py done <file> --into "<file or commit>"`
  (or `--into "rejected: <reason>"`).
- What you learn about another owner's tool, forge or skill that the next
  agent should not have to rediscover goes to that owner with the bundle's
  `lesson.py drop <owner>`; a defect is only one case of that.

## Records

`CHANGELOG.md` history. Release: `docs/RELEASE.md`. `STATE.md`, `PLAN.md` and
`QUALITY.md` are in the repo and left out of the release archive.
