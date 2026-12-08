# Changelog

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
  (described frankly), and an explicit-text probe. Model chosen by live
  A/B test: the Aggressive uncensored build passed all probes; a softer
  abliterated build refused the text probe and was rejected.
  Verified on an RTX 4080 SUPER 16 GB: Q8_0, ~15.4 GB VRAM in use total
  (incl. desktop), all 10 Hermes profiles wired and proven end-to-end
  through Hermes' own vision path.
