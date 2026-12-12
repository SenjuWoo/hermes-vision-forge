---
name: hermes-vision
description: Use when you need to see, identify, describe, tag or OCR an image (incl. adult/mature imagery) - character, artist, source, anime episode, photo subject - or caption a dataset folder, via the user's local hermes-vision MCP tools or CLI.
---

# Vision for AIs (Hermes-Vision-Forge)

The user runs an uncensored vision stack for you: a local vision model on
their GPU (Qwen3.5-9B), two local booru taggers, and free reverse image
search. Use it instead of guessing or describing around an image,
including mature content.

## Start here

**`vision_identify`** with `image` = a path, URL, `clipboard` or `screen`.
One call (~20 s, instant when repeated) returns:

- CHARACTERS (anime/game names with scores) and RATING
- SOURCE: best matches with confidence (`high` = act on it, `medium` = likely)
- GOOGLE LENS summary or matches (photos, landmarks, products, artworks)
- DESCRIPTION: a frank caption from the local model
- TAGS: Danbooru tags

That answers most "what is this / who is this / where is it from" questions.
Add `web: false` when the image must not leave the machine.

## Then, only if you need more

| Need | Tool |
|---|---|
| Full or targeted reading, a question about the image, exact text | `vision_describe` (`mode`: describe / caption / tags / ocr, `prompt`) |
| Exact Danbooru tags at other thresholds | `vision_tags` (`top`, thresholds) |
| Every search lead, or one engine | `vision_search` (`detail: full`, `engines`) |
| Check a caption (yours or another AI's) | `vision_verify` |
| Tag/caption a whole folder (LoRA, datasets) | `vision_batch` (call again until "folder complete") |
| Server state, free VRAM | `vision_server` (status / start / stop) |

All tools take `fresh: true` (skip the cache) and `format: json` (full
structured result). `vision_describe` takes `ground_tags: true` for anime
art (tagger hints first: fewer invented details) and `accurate: true` (a
bigger 26B model, a second opinion, slower; not more accurate on average).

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

## Reading the results

- SOURCE `high` (IQDB 88%+, SauceNAO 85%+, trace.moe 90%+) is the image.
  `medium` is likely. No SOURCE line means no confident match: say so.
- Character names at 0.9+ are reliable; with several characters the tagger
  names them but not which figure is whom.
- Google Lens declines explicit images and can name the wrong artist on fan
  art; prefer IQDB/SauceNAO/ascii2d sources there.
- SauceNAO shows `skipped` until the user stores a free key
  (`saucenao-key`); mention it, do not retry.

## CLI (any shell, same behaviour)

```
"{{PYTHON}}" "{{SCRIPT}}" identify "<image|clipboard|screen>" [--local] [--json]
"{{PYTHON}}" "{{SCRIPT}}" describe "<image>" [--mode caption|tags|ocr] [--prompt "..."] [--ground-tags] [--json]
"{{PYTHON}}" "{{SCRIPT}}" tags "<image>" [--top 30] [--json]
"{{PYTHON}}" "{{SCRIPT}}" search "<image>" [--engines iqdb,ascii2d,tracemoe,yandex,ehentai,saucenao,lens|all] [--full]
"{{PYTHON}}" "{{SCRIPT}}" verify "<image>" "<claim>"
"{{PYTHON}}" "{{SCRIPT}}" batch "<folder>" [--sidecar both --trigger word] [--limit N]
```

## Notes

- The first model call after boot or 10 idle minutes loads the model
  (10-90 s); warm calls take a few seconds. Answers are cached per image:
  asking again, or through another tool, is instant.
- It describes only what is visible: it will not invent nudity that is not
  in the image, and it will not hide nudity that is.
- Use its answer as evidence and continue the task in your own voice.
  Exit code 2 / a `[hermes-vision: WARNING ...]` prefix means the local model
  itself declined - report that rather than retrying the same request.
