---
name: hermes-vision
description: Use when an image needs a detailed description, caption, booru tags or OCR from the user's LOCAL vision model (incl. adult/mature imagery), a caption checked against the image, or the image IDENTIFIED - character, artist, source post, anime episode, person, place - via local taggers, free reverse image search or Google Lens. Via the hermes-vision MCP tools or CLI.
---

# Local vision (Hermes-Vision-Forge)

The user runs a local vision-language model on their own GPU (Qwen3.5-9B by
default), two local booru taggers, and free reverse image search. Use them
for complete image readings - including mature content - instead of
guessing or describing around it.

## Which tool

| Need | Tool |
|---|---|
| What is in the picture, in full (incl. nudity, sex, gore) | `vision_describe` |
| Anime/manga/game art: exact Danbooru tags, rating, **which character** | `vision_tags` |
| **Who drew it / where it was posted / which anime episode / who is this person** | `vision_search` |
| What a landmark, product, artwork, species or place is | `vision_lens` |
| Is a caption (yours or another AI's) right | `vision_verify` |

No vision or weak vision? Start with `vision_tags` (art) or `vision_lens`
(photos, objects) for the identity, then `vision_describe` for the content.
For anime art, `vision_describe` with `ground_tags: true` gives the model the
tags and character names first: fewer invented details, right names.

## When

- An image (file, URL, screenshot) contains nudity, sexual, violent or other
  mature content and the task needs it described, captioned or tagged.
- Your own image reading is unavailable or too vague where the task needs
  the actual content.
- Captions/tags for an image dataset, LoRA, character sheet or mod asset.
- Checking a caption or claim (yours or another AI's) against the pixels.
- Exact text from an image (`ocr` mode) when your own vision is unavailable.
- Finding the artist, original post, higher resolution, doujin, anime
  episode or the person in a photo.

Not for: UI screenshots, layout, small print or technical judgement on
ordinary images - your own (stronger) vision comes first there.

It is a vision specialist, not a technical advisor: never consult it for code,
architecture or technical decisions - those go to the frontier model. Content
planning tied to an image is its job: for adult scene, pose, caption or
character planning, consult it (describe/verify) for what is actually shown.

## How

MCP (preferred, server `hermes-vision`):

- `vision_describe` — `image` (local path, URL or data URI) or `images`,
  `mode`: `describe` | `caption` | `tags` | `ocr`, optional `prompt`;
  `ground_tags: true` (anime/illustration: tagger hints first);
  `accurate: true` (bigger UNSEEN Gemma-4-26B-A4B model as a second
  opinion; it swaps in, first load ~10-150 s).
- `vision_tags` — `image` or `images`, optional `general_threshold` (0.45),
  `character_threshold` (0.5). Local, offline, a few seconds.
- `vision_search` — `image`, optional `engines` (comma list of saucenao,
  iqdb, ascii2d, tracemoe, yandex, ehentai, lens, or `all`; default all but
  lens). Sends the image to those sites. ~10-40 s.
- `vision_verify` — `image` + `claim`: returns CORRECT / WRONG / OMITTED.
- `vision_lens` — `image`, optional `describe`, `max_matches`, `hl`: Google
  AI overview, visual matches, web results (sends the image to Google;
  Google filters explicit images).
- `vision_status`, `vision_server` (`start` | `stop` to free VRAM).

CLI fallback (any shell):

```
"{{PYTHON}}" "{{SCRIPT}}" describe "<image>" [--mode caption|tags|ocr] [--prompt "..."] [--ground-tags] [--accurate] [--json]
"{{PYTHON}}" "{{SCRIPT}}" tags "<image>" [--json]
"{{PYTHON}}" "{{SCRIPT}}" search "<image>" [--engines iqdb,ascii2d,tracemoe,yandex,ehentai,saucenao|all] [--json]
"{{PYTHON}}" "{{SCRIPT}}" verify "<image>" "<claim>"
"{{PYTHON}}" "{{SCRIPT}}" lens "<image>" [--describe] [--json]
```

## Reading the results

- `vision_search`: a match found by several engines, or IQDB/SauceNAO at
  90%+ similarity, is near-certain. ascii2d has no score - its hits count
  only when title or artist agree with another engine. trace.moe under 90%
  is usually not the anime. SauceNAO says `skipped` until the user stores a
  free key (`saucenao-key`); say so rather than retrying.
- `vision_tags`: character names at 0.9+ are reliable; with several
  characters the tagger names them but does not say which figure is whom.
- Google Lens can name the wrong artist on fan art; prefer IQDB, ascii2d
  and SauceNAO for art sources.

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
