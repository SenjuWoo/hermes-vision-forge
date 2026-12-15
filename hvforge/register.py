"""Register the vision MCP server with every AI client found on this machine,
so any agent can call local vision when it needs it.

Client CLIs are used where they exist (`claude mcp add -s user`, `grok mcp
add`) because those clients rewrite their own config files while running;
the rest are edited in place after a timestamped backup. Every operation is
idempotent: re-running updates a moved path and changes nothing otherwise.
Hermes is not given the MCP by default: it reaches this server through the
skill/CLI, or through opt-in `auxiliary.vision` wiring (`configure`).

Two coordination rules with the Ultimate AI Starter Bundle (uabs):
- A client that already reaches this server through an aggregator (its MCP
  config contains a `toolbox` server) keeps that route: the forge does not
  add a direct entry beside it. The bundle parks direct entries and launches
  this server through the aggregator, so a duplicate direct entry would be
  undone at the next bundle install anyway.
- The routing skill (`skills/hermes-vision/SKILL.md` with {{PYTHON}} /
  {{SCRIPT}} placeholders) is the forge's own record and is **not** installed
  into provider skill dirs by default: the bundle parks any external
  `hermes-vision` skill copy and carries the last-resort rules in its own
  `backroom-consult` skill, so an installed copy would just be moved aside.
  `register --skill` (or HERMES_VISION_INSTALL_SKILL=1) opts back in.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .common import MCP_NAME, ROOT, SCRIPT, console_python, log, run

SKILL_NAME = "hermes-vision"
SKILL_SRC = ROOT / "skills" / SKILL_NAME / "SKILL.md"


def server_command() -> tuple[str, list[str]]:
    return console_python(), [str(SCRIPT), "mcp"]


def _backup(p: Path) -> None:
    shutil.copy2(p, p.with_name(f"{p.name}.hermesvision-backup-{datetime.now():%Y%m%d-%H%M%S}"))
    olds = sorted(p.parent.glob(f"{p.name}.hermesvision-backup-*"))
    for old in olds[:-2]:
        old.unlink(missing_ok=True)


# ---------------------------------------------------------------- formats
def _paths_in(text: str, paths: list[str]) -> bool:
    """Every path appears in `text` in one of the spellings clients write:
    raw backslashes (TOML literal strings), forward slashes, or JSON-escaped."""
    return all(any(form in text for form in (p, p.replace("\\", "/"), p.replace("\\", "\\\\")))
               for p in map(str, paths))


def toml_block(cmd: str, args: list[str]) -> str:
    q = lambda s: json.dumps(s.replace("\\", "/"))  # forward slashes: no TOML escape surprises
    return f"[mcp_servers.{MCP_NAME}]\ncommand = {q(cmd)}\nargs = [{', '.join(q(a) for a in args)}]\n"


def toml_remove(text: str) -> tuple[str, bool]:
    out, skipping, changed = [], False, False
    header = re.compile(r"^\s*\[\[?[^\]]+\]\]?\s*(#.*)?$")
    mine = {f"[mcp_servers.{MCP_NAME}]", f'[mcp_servers."{MCP_NAME}"]'}
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s in mine or s.startswith(f"[mcp_servers.{MCP_NAME}.") or s.startswith(f'[mcp_servers."{MCP_NAME}".'):
            skipping, changed = True, True
            continue
        if skipping and header.match(line):
            skipping = False
        if not skipping:
            out.append(line)
    return "".join(out), changed


def toml_upsert(text: str, cmd: str, args: list[str]) -> tuple[str, bool]:
    block = toml_block(cmd, args)
    if block in text:
        return text, False
    base, _ = toml_remove(text)
    base = base.rstrip("\n")
    return (base + "\n\n" if base else "") + block, True


def json_upsert(text: str, cmd: str, args: list[str]) -> tuple[str, bool]:
    data = json.loads(text) if text.strip() else {}
    servers = data.setdefault("mcpServers", {})
    want = {"command": cmd, "args": args}
    if servers.get(MCP_NAME) == want:
        return text, False
    servers[MCP_NAME] = want
    return json.dumps(data, indent=2) + "\n", True


def json_remove(text: str) -> tuple[str, bool]:
    data = json.loads(text) if text.strip() else {}
    if MCP_NAME not in data.get("mcpServers", {}):
        return text, False
    del data["mcpServers"][MCP_NAME]
    return json.dumps(data, indent=2) + "\n", True


# ---------------------------------------------------------------- targets
def _file_targets() -> list[dict]:
    home = Path.home()
    return [
        {"app": "Codex", "path": home / ".codex" / "config.toml", "kind": "toml"},
        {"app": "Kimi", "path": home / ".kimi-code" / "mcp.json", "kind": "json"},
    ]


def skill_roots() -> list[Path]:
    home = Path.home()
    roots = [home / ".claude" / "skills", home / ".agents" / "skills", home / ".grok" / "skills",
             home / ".kimi-code" / "skills"]
    return [r for r in roots if r.is_dir()]


def render_skill() -> str:
    cmd, args = server_command()
    body = SKILL_SRC.read_text(encoding="utf-8")
    return body.replace("{{PYTHON}}", cmd.replace("\\", "/")).replace("{{SCRIPT}}", str(SCRIPT).replace("\\", "/"))


def skill_drift() -> dict[str, bool]:
    """Installed skill copies vs the rendered source, by sha256 of the content
    (never a version stamp): {skill root's parent folder name: matches}."""
    import hashlib
    want = hashlib.sha256(render_skill().encode("utf-8")).hexdigest()
    out: dict[str, bool] = {}
    for root in skill_roots():
        dest = root / SKILL_NAME / "SKILL.md"
        if dest.exists():
            try:  # text mode: the copy is written with the platform's line endings
                got = hashlib.sha256(dest.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
            except (OSError, UnicodeDecodeError):
                got = ""
            out[root.parent.name] = got == want
    return out


def _cli(exe: str, *args: str, timeout: int = 120):
    path = shutil.which(exe)
    if not path:
        return None
    return run([path, *args], timeout=timeout)


def _toml_aggregators(text: str) -> list[str]:
    """Names of `[mcp_servers.<name>]` sections whose name contains 'toolbox'
    (an aggregator such as uabs-toolbox proxying several MCP servers)."""
    out: list[str] = []
    for m in re.finditer(r"^\s*\[mcp_servers\.(\"[^\"]+\"|[A-Za-z0-9_-]+)(\.[^\]]*)?\]", text, re.M):
        name = m.group(1).strip('"')  # `[mcp_servers.toolbox.env]` is a sub-table of `toolbox`
        if "toolbox" in name.lower() and name not in out:
            out.append(name)
    return out


def _via(aggs: list[str]) -> str:
    return f"via {', '.join(aggs)} (aggregator; direct registration skipped — the bundle launches hermes-vision through it)"


def _claude(cmd: str, args: list[str], remove_only: bool) -> str:
    if not remove_only:
        try:
            data = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))
            agg = _aggregator_names(data.get("mcpServers") or {})
            if agg:
                return _via(agg)
        except (OSError, ValueError):
            pass
    if not shutil.which("claude"):
        return "skipped (claude CLI not found)"
    get = _cli("claude", "mcp", "get", MCP_NAME)
    present = get is not None and get.returncode == 0
    if remove_only:
        if not present:
            return "not registered"
        r = _cli("claude", "mcp", "remove", "-s", "user", MCP_NAME)
        return "removed" if r and r.returncode == 0 else f"remove failed: {(r.stderr if r else '')[-200:]}"
    if present and str(SCRIPT) in (get.stdout or "") and cmd in (get.stdout or ""):
        return "already registered"
    if present:
        _cli("claude", "mcp", "remove", "-s", "user", MCP_NAME)
    r = _cli("claude", "mcp", "add", "-s", "user", MCP_NAME, "--", cmd, *args)
    return "registered (user scope)" if r and r.returncode == 0 else f"FAILED: {((r.stdout or '') + (r.stderr or ''))[-300:] if r else ''}"


def _grok(cmd: str, args: list[str], remove_only: bool) -> str:
    cfg = Path.home() / ".grok" / "config.toml"
    text = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
    if not remove_only:
        agg = _toml_aggregators(text)
        if agg:
            return _via(agg)
    if not shutil.which("grok"):
        return "skipped (grok CLI not found)"
    present = f"[mcp_servers.{MCP_NAME}]" in text
    if remove_only:
        if not present:
            return "not registered"
        r = _cli("grok", "mcp", "remove", MCP_NAME)
        return "removed" if r and r.returncode == 0 else "remove failed"
    if present and _paths_in(text, [cmd, *args]):
        return "already registered"
    if present:  # stale entry (moved folder / other Python): replace it
        _cli("grok", "mcp", "remove", MCP_NAME)
    r = _cli("grok", "mcp", "add", MCP_NAME, cmd, "--", *args)
    return "registered" if r and r.returncode == 0 else f"FAILED: {((r.stdout or '') + (r.stderr or ''))[-300:] if r else ''}"


def register(apps: set[str] | None = None, remove: bool = False,
             install_skill: bool | None = None) -> list[str]:
    cmd, args = server_command()
    want = {a.lower() for a in apps} if apps else None
    if install_skill is None:
        install_skill = (os.environ.get("HERMES_VISION_INSTALL_SKILL") == "1"
                         or (want is not None and "skills" in want))
    report: list[str] = []
    if want is None or "claude" in want:
        report.append(f"Claude Code: {_claude(cmd, args, remove)}")
    if want is None or "grok" in want:
        report.append(f"Grok: {_grok(cmd, args, remove)}")
    for t in _file_targets():
        if want is not None and t["app"].lower() not in want:
            continue
        p: Path = t["path"]
        if not p.exists():
            report.append(f"{t['app']}: skipped (no {p.name})")
            continue
        try:
            text = p.read_text(encoding="utf-8")
            if not remove:
                if t["kind"] == "toml":
                    agg = _toml_aggregators(text)
                else:
                    try:
                        agg = _aggregator_names((json.loads(text).get("mcpServers") or {}))
                    except ValueError:
                        agg = []
                if agg:
                    report.append(f"{t['app']}: {_via(agg)}")
                    continue
            if t["kind"] == "toml":
                new, did = toml_remove(text) if remove else toml_upsert(text, cmd, args)
            else:
                new, did = json_remove(text) if remove else json_upsert(text, cmd, args)
        except (OSError, ValueError) as e:
            report.append(f"{t['app']}: FAILED to read {p.name}: {e}")
            continue
        if did:
            _backup(p)
            p.write_text(new, encoding="utf-8")
            report.append(f"{t['app']}: {'removed' if remove else 'registered'} ({p})")
        else:
            report.append(f"{t['app']}: {'not registered' if remove else 'already registered'}")
    if want is None or "skills" in want:
        if not remove and not install_skill:
            report.append("skill: not installed (opt in with: register --skill; the bundle parks this skill)")
        else:
            body = None if remove else render_skill()
            for root in skill_roots():
                dest = root / SKILL_NAME / "SKILL.md"
                if remove:
                    if dest.exists():
                        dest.unlink()
                        try:
                            dest.parent.rmdir()
                        except OSError:
                            pass
                        report.append(f"skill removed: {dest}")
                    continue
                if dest.exists() and dest.read_text(encoding="utf-8") == body:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(body, encoding="utf-8")
                report.append(f"skill installed: {dest}")
    for line in report:
        log(line)
    log("restart those apps / start new chats to load the hermes-vision tools")
    return report


def _aggregator_names(entries) -> list[str]:
    """MCP servers that proxy other servers (an aggregator such as uabs-toolbox):
    their command/args mention 'toolbox'. A client with one reaches this
    server's tools through it, so a missing direct entry is not a defect."""
    out = []
    for name, ent in (entries or {}).items():
        if "toolbox" in json.dumps(ent).lower():
            out.append(name)
    return out


def registration_report() -> dict[str, str]:
    """Read-only: which clients have the MCP entry, pointing at this checkout."""
    out: dict[str, str] = {}
    home = Path.home()
    claude_json = home / ".claude.json"
    try:
        data = json.loads(claude_json.read_text(encoding="utf-8"))
        servers = data.get("mcpServers") or {}
        ent = servers.get(MCP_NAME)
        agg = _aggregator_names(servers)
        out["Claude Code"] = ("registered" if ent and str(SCRIPT) in json.dumps(ent).replace("\\\\", "\\") else
                              "stale path" if ent else
                              f"via {', '.join(agg)} (aggregator)" if agg else "not registered")
    except (OSError, ValueError):
        out["Claude Code"] = "unknown"
    for app, p in (("Codex", home / ".codex" / "config.toml"), ("Grok", home / ".grok" / "config.toml")):
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if f"[mcp_servers.{MCP_NAME}]" not in text:
            agg = _toml_aggregators(text)
            out[app] = f"via {', '.join(agg)} (aggregator)" if agg else "not registered"
        else:
            out[app] = "registered" if _paths_in(text, [str(SCRIPT)]) else "stale path"

    kimi = home / ".kimi-code" / "mcp.json"
    if kimi.exists():
        try:
            servers = json.loads(kimi.read_text(encoding="utf-8")).get("mcpServers") or {}
            ent = servers.get(MCP_NAME)
            agg = _aggregator_names(servers)
            out["Kimi"] = ("registered" if ent and str(SCRIPT) in (ent.get("args") or []) else
                           "stale path" if ent else
                           f"via {', '.join(agg)} (aggregator)" if agg else "not registered")
        except (OSError, ValueError):
            out["Kimi"] = "unknown"
    out["skills"] = (", ".join(str(r.parent.name) for r in skill_roots() if (r / SKILL_NAME / "SKILL.md").exists())
                     or "none (not installed by default: the bundle parks this skill; tools stay reachable via MCP/CLI)")
    return out
