"""Logon autostart: a Startup-folder shortcut to start-hidden.vbs (no admin,
no scheduled task, removable by deleting one file)."""
from __future__ import annotations

import os
from pathlib import Path

from .common import ROOT, log, run

LNK_NAME = "Hermes Vision (local).lnk"


def startup_folder() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def install_autostart() -> bool:
    if os.name != "nt":
        log("autostart: Windows only — skipped")
        return False
    vbs = ROOT / "start-hidden.vbs"
    lnk = startup_folder() / LNK_NAME
    if not vbs.exists():
        log("start-hidden.vbs missing — skipping autostart shortcut")
        return False
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_ps_quote(lnk)});"
          f"$s.TargetPath='wscript.exe';$s.Arguments={_ps_quote(chr(34) + str(vbs) + chr(34))};"
          f"$s.WorkingDirectory={_ps_quote(ROOT)};$s.WindowStyle=7;$s.Save()")
    r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=120)
    if lnk.exists():
        log(f"autostart shortcut installed: {lnk.name} (server starts hidden at logon; log: logs/hermes-vision.log)")
        return True
    log(f"autostart shortcut FAILED (exit {r.returncode}): {(r.stderr or '')[-300:]} — "
        "fallback: run START-VISION.bat after logon")
    return False


def remove_autostart() -> None:
    lnk = startup_folder() / LNK_NAME
    if lnk.exists():
        lnk.unlink()
        log(f"removed autostart shortcut: {lnk.name}")


def autostart_installed() -> bool:
    return (startup_folder() / LNK_NAME).exists()
