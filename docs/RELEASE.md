# Release

The one release path. Asset name: `Hermes-Vision-Forge-vX.Y.Z.zip`.

1. Bump `__version__` in `hvforge/__init__.py` (the only version file) and
   add `## X.Y.Z — YYYY-MM-DD` at the top of `CHANGELOG.md` (patch for fixes,
   minor when behaviour or the CLI contract changes).
2. Gate on the final tree:
   - `python -m unittest discover -s tests`
   - `cmd /c INSTALL.bat --dry-run` (the documented installer, prints the plan)
   - `python hermes_vision.py doctor --json`
   - on a rig with the model: `python hermes_vision.py test` (loads the GPU
     model; record NOT RUN when it cannot run)
3. Commit on `main`, push, and wait for CI (Python 3.10 and 3.14 on Windows)
   and CodeQL to pass on that exact SHA. Check alerts: Dependabot,
   code scanning and secret scanning must be 0 open.
4. Build from the clean tree: `python tools/build_release.py --check`. It
   writes `dist/Hermes-Vision-Forge-vX.Y.Z.zip` and
   `dist/release-notes-vX.Y.Z.md` (the CHANGELOG section) and prints the
   sha256 and size.
5. Tag and publish on that SHA:
   `git tag vX.Y.Z <sha>`, `git push origin vX.Y.Z`,
   `gh release create vX.Y.Z dist/Hermes-Vision-Forge-vX.Y.Z.zip --title vX.Y.Z --notes-file dist/release-notes-vX.Y.Z.md`.
   Never move a published tag or replace a published asset; a mistake gets a
   new patch version.
6. Download the asset again, compare sha256 and size, extract it to a fresh
   folder and run `python hermes_vision.py --version` and
   `python hermes_vision.py install --dry-run` there.
7. Install on this PC (the forge runs in place from this checkout):
   `INSTALL.bat` or `python hermes_vision.py install`, then
   `python hermes_vision.py doctor`. It must show no FAIL, and the skill line
   must say the installed copy matches the source by content hash (or that no
   copy is installed).
