---
name: hermes-vision
description: Use when an image needs a complete, detailed description, caption, tags or OCR from the user's LOCAL vision model (Qwen3.5-9B by default, on their GPU) - including adult character art and mature imagery - to check a caption against the image, or to IDENTIFY an image (what/who/where it is, its source) with free Google Lens. Via the hermes-vision MCP tools or CLI.
---

# Local vision (Hermes-Vision-Forge)

The user runs a local vision-language model on their own GPU. Use it for
complete image descriptions - including mature content - instead of
guessing or describing around it.

## When

- An image (file, URL, screenshot) contains nudity, sexual, violent or other
  mature content and the task needs it described, captioned or tagged.
- Your own image reading is unavailable or too vague where the task needs
  the actual content.
- Captions/tags for an image dataset, LoRA, character sheet or mod asset.
- Checking a caption or claim (yours or another AI's) against the pixels.
- Exact text from an image (`ocr` mode) when your own vision is unavailable.
- **Naming** what an image shows - landmark, artwork and artist, product,
  character and franchise, species, place, the source page of a photo - use
  `vision_lens` (Google Lens). If you have no vision or weak vision, start
  with `vision_lens` with `describe: true`: Lens says what it *is*, the
  local model says what is *in* it.

Not for: UI screenshots, layout, small print or technical judgement on
ordinary images - your own (stronger) vision comes first there. This is a
~9B model; use it for detailed readings of adult and mature images.

It is a vision specialist, not a technical advisor: never consult it for code,
architecture or technical decisions - those go to the frontier model. Content
planning tied to an image is its job: for adult scene, pose, caption or
character planning, consult it (describe/verify) for what is actually shown.

## How

MCP (preferred, server `hermes-vision`):

- `vision_describe` — `image` (local path, URL or data URI) or `images` (list),
  `mode`: `describe` | `caption` | `tags` | `ocr`, optional `prompt`.
- `vision_verify` — `image` + `claim`: returns CORRECT / WRONG / OMITTED.
- `vision_lens` — `image`, optional `describe` (append the local description),
  `max_matches`, `hl`: Google AI overview, visual matches, web results.
  This one sends the image to Google (free, no key); the others stay local.
- `vision_status`, `vision_server` (`start` | `stop` to free VRAM).

CLI fallback (any shell):

```
"{{PYTHON}}" "{{SCRIPT}}" describe "<image>" [--mode caption|tags|ocr] [--prompt "..."] [--json]
"{{PYTHON}}" "{{SCRIPT}}" verify "<image>" "<claim>"
"{{PYTHON}}" "{{SCRIPT}}" lens "<image>" [--describe] [--json]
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
  itself declined - report that rather than retrying the same request.
