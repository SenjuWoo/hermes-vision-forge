"""Build the release ZIP: dist/Hermes-Vision-Forge-vX.Y.Z.zip.

    python tools/build_release.py            # clean tree required
    python tools/build_release.py --check    # also list the archive and check it

The archive holds every file Git tracks (or would track) except the CI
folder and Git's own dotfiles, under one `Hermes-Vision-Forge/` folder. The
version comes from hvforge/__init__.py and must have a CHANGELOG section
headed `## X.Y.Z — YYYY-MM-DD`; that section is written next to the ZIP as the
release notes. Entries carry the last commit's time, so the same tree builds
the same bytes. Steps around it: docs/RELEASE.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "Hermes-Vision-Forge"
EXCLUDE_PREFIXES = (".github/",)
EXCLUDE_FILES = {".gitattributes", ".gitignore", "STATE.md", "PLAN.md", "QUALITY.md"}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout


def version() -> str:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "hvforge" / "__init__.py").read_text(encoding="utf-8"))
    if not m:
        raise SystemExit("no __version__ in hvforge/__init__.py")
    return m.group(1)


def changelog_section(ver: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(ver)} — \d{{4}}-\d{{2}}-\d{{2}}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"CHANGELOG.md has no '## {ver} — YYYY-MM-DD' section")
    return m.group(0).strip() + "\n"


def release_files() -> list[str]:
    """Tracked plus untracked-but-not-ignored files, minus the exclusions."""
    names = _git("ls-files", "-co", "--exclude-standard", "-z").split("\0")
    out = []
    for n in sorted({n for n in names if n}):
        if n in EXCLUDE_FILES or n.startswith(EXCLUDE_PREFIXES) or not (ROOT / n).is_file():
            continue
        out.append(n)
    return out


def build(out_dir: Path, allow_dirty: bool = False) -> Path:
    if not allow_dirty and _git("status", "--porcelain").strip():
        raise SystemExit("working tree is not clean: commit first (or --allow-dirty for a local test build)")
    ver = version()
    notes = changelog_section(ver)
    try:
        stamp = time.localtime(int(_git("log", "-1", "--format=%ct").strip()))[:6]
    except (subprocess.CalledProcessError, ValueError):
        stamp = (2026, 1, 1, 0, 0, 0)
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / f"{NAME}-v{ver}.zip"
    tmp = zpath.with_name(zpath.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in release_files():
            info = zipfile.ZipInfo(f"{NAME}/{n}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, (ROOT / n).read_bytes())
    tmp.replace(zpath)
    (out_dir / f"release-notes-v{ver}.md").write_text(notes, encoding="utf-8")
    return zpath


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "dist"), help="output folder (default dist/)")
    ap.add_argument("--allow-dirty", action="store_true", help="build from an uncommitted tree (test builds)")
    ap.add_argument("--check", action="store_true", help="list the archive and check its entry point")
    args = ap.parse_args(argv)
    z = build(Path(args.out), args.allow_dirty)
    data = z.read_bytes()
    result = {"zip": str(z.relative_to(ROOT)) if z.is_relative_to(ROOT) else str(z), "bytes": len(data),
              "sha256": hashlib.sha256(data).hexdigest(), "version": version()}
    if args.check:
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
        need = [f"{NAME}/{n}" for n in ("hermes_vision.py", "hvforge/cli.py", "AGENTS.md", "INSTALL.bat")]
        missing = [n for n in need if n not in names]
        result.update({"files": len(names), "missing": missing})
        if missing:
            print(json.dumps(result))
            return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
