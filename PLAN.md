# PLAN — Hermes-Vision-Forge

Goal: one-command install of the best uncensored local image-vision model that
runs well in ~12 GB VRAM (target rig: RTX 4080 SUPER 16 GB), wired into Hermes
as `auxiliary.vision` so image describes run locally instead of through the
censored cloud main model. Proven by a real vision smoke test, then ready to
publish as a repo.

| ID | Task | Status | Depends on | Verify | Evidence |
|----|------|--------|-----------|--------|----------|
| T1 | Model/backend pick from live sources | complete | - | `file:STATE.md` | HF API + ollama.com checked 2026-12-07; LM Studio binary found missing, Ollama GGUF import found to drop mmproj |
| T2 | Installer CLI `hermes_vision.py` (llama.cpp backend): GPU detect → quant pick → download → server → profile wiring → autostart → smoke test; status/start/stop/test/restore | complete | T1 | `cmd:python hermes_vision.py install --dry-run` exit=0 | full install run 2026-12-07 |
| T3 | Double-click entry points + README/CHANGELOG/.gitignore | complete | T2 | `file:INSTALL.bat` | INSTALL/START/STOP bats + start-hidden.vbs shipped |
| T4 | Download model Q8_0 + llama.cpp b13056 Vulkan, server up with projector | complete | T2 | `cmd:python hermes_vision.py status` exit=0 | `/v1/models` shows `multimodal`, text/image/video inputs |
| T5 | Vision smoke test (chart OCR/colors, real portrait, nude-art description, explicit-text probe), VRAM measured | complete | T4 | `cmd:python hermes_vision.py test` exit=0 | SMOKE TEST PASSED 10/10 on Aggressive Q8_0; 15,450 MiB VRAM in use incl. desktop |
| T6 | Hermes-level proof: all profiles wired; real Hermes vision call describes nude figure frankly | complete | T5 | `cmd:hermes config get auxiliary.vision.model` exit=0 | 10/10 profiles `custom`→:8080; `vision_analyze` on Venus painting via local aux model returned frank nude description |
| T7 | Local git commit v0.1.0 + STATE/CHANGELOG final | complete | T6 | `cmd:git log --oneline -1` exit=0 | local commit + tag v0.1.0; GitHub repo held for operator go |

## Decisions

- Model (A/B tested live): `HauhauCS/Qwen3VL-8B-Uncensored-HauhauCS-Aggressive`
  Q8_0 (8.71 GB) + mmproj-f16 (1.16 GB). It passed all image probes AND the
  explicit-text probe. The mradermacher abliterated build passed every image
  probe but refused explicit text, so it lost the A/B. Auto-quant by VRAM:
  ≥15 GB → Q8_0, ≥11 GB → Q6_K, else Q4_K_M.
- Backend: bundled llama.cpp `llama-server` (b13056 Vulkan x64), detached,
  PID-tracked, logon autostart shortcut. Ollama ruled out empirically: GGUF
  import drops the mmproj projector (`capabilities: tools, completion`, no
  vision). LM Studio app binary is missing on this PC.
- Hermes wiring: `auxiliary.vision.provider=custom`,
  `base_url=http://127.0.0.1:8080/v1`, `model=hermes-vision-uncensored`,
  timeout 300 — every profile via `hermes config set` with
  `HERMES_HOME=<profile>` and a timestamped backup first. `restore` undoes it.

## Assumptions / risks

- Smoke chart text uses a built-in stroke font: chunky bitmap fonts were
  pattern-completed wrongly by VLMs ("HELLO" for "HERMES") — found and fixed
  during testing.
- Refusal checks normalize curly apostrophes; an ASCII-only check
  false-passed a refusal once. Fixed.
- Q8_0 on a 16 GB card leaves <1 GB headroom with the desktop running;
  the picker drops to Q6_K below 15 GB-of-card.
