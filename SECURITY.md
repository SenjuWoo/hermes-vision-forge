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

- The local vision server binds to `127.0.0.1` only and has no API key by
  design (local trusted use). Do not expose port 8080 to a network: anyone
  who can reach it can use your GPU. If you need remote access, put it
  behind an authenticated reverse proxy you control.
- The installer downloads a pinned llama.cpp build and model weights from
  their official public sources (GitHub releases / Hugging Face) over HTTPS,
  then runs them locally. Verify the pinned release tag in
  `hermes_vision.py` if you have any doubt about provenance.
- Hermes profile configs are backed up before being modified; the installer
  never prints config contents or secrets.
