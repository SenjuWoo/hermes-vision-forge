# Workspace ownership

- Project: Hermes-Vision-Forge — easy installer for a local uncensored vision
  (VLM) model wired into Hermes as its auxiliary vision provider.
- Owner: SenjuWoo (all agents rotate on this one tree; no other owner record).
- Source root: this folder (`Hermes-Vision-Forge/`). One source tree under local
  Git; no version-copy folders.
- Runtime artifacts (never committed): `models/` (downloaded GGUF + mmproj),
  `.runtime/` (optional bundled engines), `logs/`, `tests_out/`.
- Hermes configs are edited only via `hermes config set` (or the CLI's own
  profile flag) after a timestamped backup copy next to the original.
- Public identity in shipped files: SenjuWoo only. No personal names, machine
  paths, or session details in README/CHANGELOG.
- Status: active development, pre-repo. Local Git only until the operator
  approves publishing.
