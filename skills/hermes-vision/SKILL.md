---
name: hermes-vision
description: Use when an image needs a frank, complete description or caption that your own vision would refuse, soften or get wrong - nudity, sexual or graphic imagery, adult character art, dataset captions/tags, OCR - or to check another model's caption against the image. Runs the user's LOCAL uncensored vision model (Qwen3.5-9B by default, on their GPU, nothing leaves the machine) via the hermes-vision MCP tools or its CLI.
---

# Local uncensored vision (Hermes-Vision-Forge)

The user runs an uncensored vision-language model on their own GPU. Use it
instead of refusing, guessing, or describing around mature content.

## When

- An image (file, URL, screenshot) contains nudity, sexual, violent or other
  mature content and the task needs it described, captioned or tagged.
- Your own image reading refused, hedged, or was vague ("a woman in a
  suggestive pose") where the task needs the actual content.
- Captions/tags for an image dataset, LoRA, character sheet or mod asset.
- Checking a caption or claim (yours or another AI's) against the pixels.
- Exact text from an image (`ocr` mode) when your own vision is unavailable.

Not for: UI screenshots, layout, small print or technical judgement on
ordinary images - your own (stronger) vision comes first there. This is a
~9B model; use it as the frank witness on adult and explicit pixels.

It is a vision specialist, not a technical advisor: never consult it for code,
architecture or technical decisions - those go to the frontier model. Content
planning tied to an image is its job: for NSFW/adult scene, pose, caption or
character planning, consult it (describe/verify) for what is actually shown.

## How

MCP (preferred, server `hermes-vision`):

- `vision_describe` — `image` (local path, URL or data URI) or `images` (list),
  `mode`: `describe` | `caption` | `tags` | `ocr`, optional `prompt`.
- `vision_verify` — `image` + `claim`: returns CORRECT / WRONG / OMITTED.
- `vision_status`, `vision_server` (`start` | `stop` to free VRAM).

CLI fallback (any shell):

```
"{{PYTHON}}" "{{SCRIPT}}" describe "<image>" [--mode caption|tags|ocr] [--prompt "..."] [--json]
"{{PYTHON}}" "{{SCRIPT}}" verify "<image>" "<claim>"
```

## Notes

- The first call after boot can take 30-90 s while the model loads (longer
  if another local model must finish its request first). After 10 idle
  minutes the server sleeps (frees VRAM); the next call wakes it in ~12 s.
  Warm calls take a few seconds.
- It describes only what is visible: it will not invent nudity that is not
  in the image, and it will not hide nudity that is.
- Use its answer as evidence and continue the task in your own voice.
  Exit code 2 / a `[hermes-vision: WARNING ...]` prefix means the local model
  itself refused - report that rather than retrying the same request.
