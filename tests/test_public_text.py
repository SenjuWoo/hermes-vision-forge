"""Tracked text names only the public owner: no home path, user name or local
drive layout. The private values are read from this machine at test time, so
this file carries none of them."""
import getpass
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OWNER = "SenjuWoo"
# GitHub owners cited by URL for third-party code, models and runtimes.
CITED_OWNERS = {"ggml-org", "nousresearch", "actions", "github"}
BINARY = {".png", ".jpg", ".ico", ".zip", ".gguf"}
# Synthetic fixture user names (tests/test_units.py): one letter, never a real account.
HOME_PATH = re.compile(r"(?i)\b[a-z]:[\\/]+(?:users|documents and settings)[\\/]+(?!public\b|default\b|<|x\\)"
                       r"[^\\/\s\"'`]+")
UNIX_HOME = re.compile(r"(?<![\w.~])/(?:home|Users)/(?!runner\b|<)[A-Za-z0-9_.-]+")
GITHUB_OWNER = re.compile(r"github\.com/([A-Za-z0-9-]+)")


def tracked_text() -> list:
    try:
        names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=str(ROOT), capture_output=True,
                               text=True, encoding="utf-8", check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return []
    files = []
    for name in names:
        path = ROOT / name
        if path.suffix.lower() in BINARY or not path.is_file():
            continue
        try:
            files.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
    return files


def private_words() -> set:
    words = set()
    for value in (os.environ.get("USERNAME"), os.environ.get("USER")):
        if value:
            words.add(value.casefold())
    try:
        words.add(getpass.getuser().casefold())
    except Exception:  # no user name on this runner
        pass
    words.add(Path.home().name.casefold())
    generic = {"runner", "runneradmin", "root", "user", "admin", "administrator"}
    return {w for w in words if len(w) >= 3 and w not in generic}


class PublicText(unittest.TestCase):
    def test_only_the_public_owner_and_no_local_paths(self):
        files = tracked_text()
        if not files:
            self.skipTest("not a git checkout")
        users = Path.home().parent  # the users root and above are on every PC
        layout = [str(p) for p in ROOT.parents
                  if len(p.parts) > 1 and len(str(p)) >= 8 and not users.is_relative_to(p)]
        words = private_words()
        problems = []
        for name, text in files:
            low = text.casefold()
            for m in HOME_PATH.finditer(text):
                problems.append(f"{name}: home path {m.group(0)!r}")
            for m in UNIX_HOME.finditer(text):
                problems.append(f"{name}: home path {m.group(0)!r}")
            for w in words:
                if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low):
                    problems.append(f"{name}: the local user name")
            for p in layout:
                if p.casefold() in low:
                    problems.append(f"{name}: a local folder above the checkout")
            for owner in GITHUB_OWNER.findall(text):
                if owner != OWNER and owner.casefold() not in CITED_OWNERS:
                    problems.append(f"{name}: GitHub owner {owner}")
        self.assertEqual(problems, [])

    def test_the_guard_catches_a_home_path(self):
        win = "\\".join(("C:", "Users", "someone", "card.png"))  # built here so this file passes its own guard
        self.assertTrue(HOME_PATH.search(win))
        self.assertTrue(UNIX_HOME.search("see " + "/".join(("", "home", "someone", "x"))))
        self.assertFalse(HOME_PATH.search("\\".join(("C:", "Users", "Public", "card.png"))))


if __name__ == "__main__":
    unittest.main()
