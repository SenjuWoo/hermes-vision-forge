# Changelog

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
  (described frankly), and an explicit-text probe. Model chosen by live
  A/B test: the Aggressive uncensored build passed all probes; a softer
  abliterated build refused the text probe and was rejected.
  Verified on an RTX 4080 SUPER 16 GB: Q8_0, ~15.4 GB VRAM in use total
  (incl. desktop), all 10 Hermes profiles wired and proven end-to-end
  through Hermes' own vision path.
