# State

Version 0.10.0. Release path: `docs/RELEASE.md`. Gate: `python -m unittest discover -s tests`.

## Map
`hermes_vision.py` -> `hvforge/cli.py` (commands), `api.py` (identify, batch),
`vision.py` (local model), `tagger.py`, `websearch.py` + `lens.py` + `cdp.py`
(reverse search), `server.py` (llama.cpp), `doctor.py`, `mcp.py`, `hermes.py`.

## Dead ends and holds
- llama.cpp stays on b13056: newer builds answered the first request slower on
  the test PC (details in `upstreams.json`).
- `-ngl 999` was removed: llama.cpp's own fit offloads what does not fit.

## Current task
None. Open work: `PLAN.md`.
