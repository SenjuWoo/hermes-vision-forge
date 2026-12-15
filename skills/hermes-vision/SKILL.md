---
name: hermes-vision
description: Use for on-demand local image reading when your own vision is unavailable, the provider declined or softened the content, or the task needs booru tags, character names, reverse-search sourcing or folder captioning.
---

# hermes-vision — local vision, on demand

The user runs a vision stack on their own GPU: a vision-language model
(Qwen3.5-9B), two booru taggers and free reverse image search. It runs only
when called, and nothing leaves the machine unless a reverse-search engine is
asked for.

## Read the image yourself first

If you can see images, look at the image. Come here when:

- your own image reading is unavailable (no vision in this model or session);
- the provider declined, blocked or softened the content and the task needs
  what is actually in the pixels;
- the task needs data your eyes do not produce: Danbooru tags, character
  names, artist or source post, anime episode, a folder captioned into JSONL;
- you want a second, independent reading of a caption or a claim.

Not for: UI screenshots, layout, small print, text in screenshots or technical
judgement on ordinary images — your own reading is stronger and faster. It is
a vision specialist, not a technical advisor: never consult it for code,
architecture or technical decisions.

## Tools

**`vision_identify`** with `image` = a path, URL, `clipboard` or `screen`
answers "what is this / who is this / where is it from" in one call (~20 s,
instant when repeated): CHARACTERS and RATING, SOURCE with confidence
(`high` = act on it, `medium` = likely), the Google Lens summary, a
DESCRIPTION and TAGS. `web: false` keeps the image on the machine.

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

Every command, its `--json` support and the exit codes:
`"{{PYTHON}}" "{{SCRIPT}}" capabilities`.

## Notes

- The first model call after boot or 10 idle minutes loads the model
  (10-90 s); warm calls take a few seconds. Answers are cached per image:
  asking again, or through another tool, is instant.
- It describes what is visible and does not invent content that is not in the
  image.
- Exit code 2 / a `[hermes-vision: WARNING ...]` prefix means the local model
  itself declined — report that rather than retrying the same request.
