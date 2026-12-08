# STATE — Hermes-Vision-Forge

- Goal: easy one-command install of the best uncensored local vision model
  fitting ~12 GB VRAM, wired into Hermes (`auxiliary.vision`), proven working,
  then publishable as a repo.
- Rig: RTX 4080 SUPER 16 GB (16376 MiB), Ryzen 7 9800X3D, 32 GB RAM,
  Windows 11. Hermes v0.23.6, 10 profiles (default + 9 named).
- FINAL model (A/B tested live 2026-12-07): Qwen3-VL-8B **Aggressive
  uncensored** GGUF by HauhauCS. Q8_0 8.71 GB + mmproj-f16 1.16 GB installed
  and serving. Runner-up mradermacher abliterated passed all image probes
  but refused explicit text — its files were deleted from `models/`.
- Backend: bundled llama.cpp b13056 (Vulkan x64) `llama-server` on
  127.0.0.1:8080, alias `hermes-vision-uncensored`, detached + PID file,
  logon autostart shortcut installed. Ollama ruled out (GGUF import drops
  mmproj); LM Studio app binary missing on this PC.
- Done: installer CLI, bats/vbs, README/CHANGELOG, model download, server,
  all 10 Hermes profiles wired (timestamped backups taken), autostart,
  smoke test PASSED 10/10 (chart OCR+colors, portrait photo, nude Venus
  described frankly, explicit-text probe answered), Hermes-level
  `vision_analyze` proof via local aux model. VRAM under test: 15,450 MiB
  total in use incl. desktop (Q8_0 on 16 GB card).
- Next: operator go → publish GitHub repo (public, MIT) from this tree.
- Last good version: v0.1.0 (local git, tagged; not yet pushed).
- Build/run: double-click `INSTALL.bat`, or `python hermes_vision.py install`.
  Daily ops: `start` / `stop` / `test` / `status` / `restore`.
- Open items: none for v0.1.0. Known limits: Q8_0 headroom <1 GB on 16 GB
  card with desktop apps open (picker uses Q6_K on smaller cards);
  photographic-explicit (non-art) image refusal not directly probed —
  artistic nudity passes frankly and the text probe passes.
- Log: `logs/llama-server.log`; smoke evidence `tests_out/smoke.json`.
- Dead ends (recorded so no agent re-walks them): Ollama GGUF+mmproj import
  (no vision capability); LM Studio `lms` (app binary gone); bitmap-font
  chart text (VLMs misread); ASCII-only refusal matching (curly apostrophes).
