"""Special image sources an AI can name instead of a path:

  clipboard   the image currently on the Windows clipboard
  screen      a screenshot of the whole virtual desktop (all monitors)

Captured to .runtime/captures/ (the newest 20 are kept) and then handled
like any local file. Windows only; uses the built-in PowerShell + .NET.
"""
from __future__ import annotations

import os
import subprocess
import time

from .common import RUNTIME_DIR

CAPTURE_DIR = RUNTIME_DIR / "captures"
KEEP = 20
NAMES = {"clipboard", "screen", "screenshot"}

_PS_CLIPBOARD = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$img = [System.Windows.Forms.Clipboard]::GetImage()
if ($img -eq $null) {
  $files = [System.Windows.Forms.Clipboard]::GetFileDropList()
  if ($files.Count -gt 0) { Write-Output ("FILE:" + $files[0]); exit 0 }
  Write-Output 'ERR:no image on the clipboard (copy an image or an image file first)'; exit 3
}
$img.Save($env:HV_OUT, [System.Drawing.Imaging.ImageFormat]::Png)
"""

_PS_SCREEN = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace W -Name D -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[void][W.D]::SetProcessDPIAware()
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
$bmp.Save($env:HV_OUT, [System.Drawing.Imaging.ImageFormat]::Png)
"""


def is_special(src: str) -> bool:
    return src.strip().lower() in NAMES


def capture(src: str) -> str:
    """Path of a PNG holding the clipboard image or a fresh screenshot."""
    if os.name != "nt":
        raise RuntimeError("clipboard/screen capture is Windows-only")
    kind = "clipboard" if src.strip().lower() == "clipboard" else "screen"
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    out = CAPTURE_DIR / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.png"
    env = dict(os.environ, HV_OUT=str(out))
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command",
                        _PS_CLIPBOARD if kind == "clipboard" else _PS_SCREEN],
                       capture_output=True, text=True, timeout=60, env=env, creationflags=0x08000000)
    line = (p.stdout or "").strip()
    if line.startswith("ERR:"):
        raise RuntimeError(line[4:])
    if p.returncode:
        raise RuntimeError(f"{kind} capture failed: {(p.stderr or p.stdout).strip()[-300:]}")
    if line.startswith("FILE:"):  # an image file copied in Explorer
        return line[5:]
    _prune()
    return str(out)


def _prune() -> None:
    files = sorted(CAPTURE_DIR.glob("*.png"), key=lambda f: f.stat().st_mtime)
    for f in files[:-KEEP]:
        f.unlink(missing_ok=True)


def resolve(src: str) -> str:
    return capture(src) if is_special(src) else src

