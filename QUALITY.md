# Quality assessment

How good the current version really is, scored from evidence. "Done" means the
tasks are finished; this file says whether the result is good. Re-assess after
every release or any change that touches what is scored here.

Version: 0.10.0
Commit: 2e08e0054d5b
Date: 2026-12-30
Assessor: claude-sonnet-5-6, the session that made the changes, from the commands below
Verdict: usable-with-gaps
Bar: a local tagger-plus-captioner with reverse image search behind one CLI; not compared side by side for this version

| Dimension | Score | Evidence |
|---|---|---|
| Works as asked (every requested feature, end to end) | 3 | run: 105 unit, CLI and MCP tests pass (1 skipped); `plan` and `doctor --json` ran. No model load in this version |
| Output quality (look, feel, sound, craft against the bar) | 3 | user: not re-judged; no description or tag output was produced for this version |
| Robustness (errors, edge cases, bad input, other mods/apps) | 3 | run: batch fail-then-succeed test; suite passes from a clone inside a user profile |
| Code and data health (structure, no dead or copied leftovers) | 3 | run: `build_release.py --check` lists 50 files with none missing |
| Install, docs and packaging (a stranger can use it) | 3 | cmd: `INSTALL.bat --dry-run`; the real install was not run |
| Evidence (what was really run or seen, not assumed) | 3 | run: the gate above; no GPU path |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small
gaps, 5 matches the bar. A 4 or 5 needs evidence from running, seeing or
comparing the result, not from reading the code. The verdict can be no better
than the lowest score allows.

## Weakest points
- The first answer of the accurate or default model takes minutes on a cold start.

## Not checked
- Any model load (weights are not on the test PC), tagger downloads, the Lens and ascii2d engines, the Hermes wiring.

## Next to raise the score
- Restore the 9B model and run `python hermes_vision.py test`.
