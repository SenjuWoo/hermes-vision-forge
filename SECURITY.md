# Security policy

## Supported versions

Only the latest tagged release receives security fixes. Older tags are
best-effort: upgrade to the current release first.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's private
vulnerability reporting: open this repository's **Security** tab and choose
**Report a vulnerability**. Do not open a public issue for security reports,
and do not include secrets, tokens, or private data in any report.

## Scope notes

- **Loopback only, no API key.** The vision server binds `127.0.0.1` and runs
  without `--api-key` so local tools (Hermes, the MCP server, sibling tools)
  can call it. llama-server also answers browser requests from any origin
  (it logs "CORS allows all origins"), so a web page open on this PC could
  send it requests and use your GPU. It cannot read your files: it only sees
  images a caller sends it. Stop the server (`STOP-VISION.bat`) when you do
  not want it reachable, and never expose port 8080 to a network; put it
  behind an authenticated reverse proxy if you need remote access.
- **Pinned, verified downloads.** Model weights are fetched from an exact
  Hugging Face revision and llama.cpp from an exact ggml-org release tag,
  over HTTPS; each file is checked against a pinned size and SHA-256
  (`hvforge/common.py`) before it is used, and runtime ZIP entries are
  checked for path traversal before extraction.
- **Config changes are reversible and minimal.** Hermes is changed only
  through `hermes config set`, after a timestamped backup (two kept per
  profile); prior `auxiliary.vision` values are recorded (never the API key)
  so `restore` puts back exactly what was there. AI-client registration
  backs up each edited config file first; `unregister` removes only the
  `hermes-vision` entries. Config contents and secrets are never printed.
- **The MCP server reads only the images it is asked to describe** (local
  paths, http(s) URLs or data URIs up to 25 MB) and sends them to the local
  server; nothing leaves the machine except URL fetches the caller asked for.
- **What leaves the machine.** `vision_describe`, `vision_verify` and
  `vision_tags` run locally. `vision_lens` sends the image to Google, and
  `vision_search` sends it to each selected engine (SauceNAO, IQDB, ascii2d,
  trace.moe, Yandex, E-Hentai) and nowhere else; nothing is cached.
- **The SauceNAO key** is read from `HERMES_VISION_SAUCENAO_KEY` or
  `.runtime/keys.json` (git-ignored), entered through a hidden prompt, sent
  only to saucenao.com and never printed or logged.
- **Browser automation.** Lens and ascii2d run the installed Edge/Chrome
  with their own profiles under `.runtime/`, separate from your browser
  profile. ascii2d's run opens a DevTools port on a random loopback port for
  the duration of one search, without `--remote-allow-origins`, so web pages
  cannot attach to it.
- **Tagger packages.** `install-taggers` creates private venvs under
  `.runtime/` and installs pinned versions of onnxruntime, numpy and Pillow
  (plus torch-CPU, timm, onnx and onnxscript for the one-off export, removed
  afterwards) from PyPI and the official PyTorch index. The model files
  themselves are size- and SHA-256-pinned like the vision model.
