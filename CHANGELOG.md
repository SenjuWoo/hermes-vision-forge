# Changelog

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
