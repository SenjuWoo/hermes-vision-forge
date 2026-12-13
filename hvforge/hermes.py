"""Hermes Agent wiring: point the declared profiles' `auxiliary.vision` at the
local server, and put it back exactly as it was.

Off by default (0.8.0). An explicit `auxiliary.vision` backend makes Hermes
route every attached image through it and hand the main model a text
description instead of the pixels (agent/image_routing.py), so wiring this
9B in for every profile replaces a frontier model's own, stronger vision with
a local caption. The MCP tools and CLI serve local vision on demand; wiring is
opt-in with `configure --profiles NAME,NAME|all` and reversible with `restore`.

Writes go through `hermes config set` (Hermes validates keys and routes the
api_key into the profile's .env). Reads parse config.yaml directly: one
`hermes config get` costs 7-18 s of Hermes start-up, and status used to make
30 of them (~6 min); the file read takes milliseconds.

Restore does not copy whole config files back (that would revert every
unrelated change made since install, and the old backups were found deleted
by cleanup tools): the prior `auxiliary.vision` values of each profile are
recorded in `.runtime/hermes-prior.json` before the first change and set
back key by key.
"""
from __future__ import annotations

import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .common import HERMES_PRIOR_PATH, MODEL_ALIAS, atomic_write_json, base_url, log, read_json, run

VISION_KEYS = ("provider", "base_url", "model", "api_key", "timeout")
# Hermes' own defaults for auxiliary.vision (hermes_cli/config_defaults.py),
# used when a profile was wired before prior values were recorded.
HERMES_DEFAULTS = {"provider": "auto", "base_url": "", "model": "", "api_key": "", "timeout": "120"}
BACKUP_SUFFIX = ".bak-hermesvision-"
KEEP_BACKUPS = 2
WIRING_KEY = "hermes_wiring"  # install record: "on" (opt-in) or "off"


def hermes_root() -> Path:
    env = os.environ.get("HERMES_VISION_HERMES_ROOT")
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local and (Path(local) / "hermes").is_dir():
        return Path(local) / "hermes"
    return Path.home() / ".hermes"


def profile_filter() -> set[str] | None:
    """HERMES_VISION_PROFILES=default,code limits wiring to the named profiles."""
    raw = os.environ.get("HERMES_VISION_PROFILES", "").strip()
    return {n.strip() for n in raw.split(",") if n.strip()} or None


def profiles() -> list[tuple[str, Path]]:
    """Every Hermes profile with a config.yaml (default first), optionally
    narrowed by HERMES_VISION_PROFILES."""
    out = _all_profiles()
    only = profile_filter()
    return [p for p in out if p[0] in only] if only else out


def _all_profiles() -> list[tuple[str, Path]]:
    root = hermes_root()
    out: list[tuple[str, Path]] = []
    if (root / "config.yaml").exists():
        out.append(("default", root / "config.yaml"))
    prof = root / "profiles"
    if prof.is_dir():
        for d in sorted(p for p in prof.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if (d / "config.yaml").exists():
                out.append((d.name, d / "config.yaml"))
    return out


def hermes_exe() -> str | None:
    exe = shutil.which("hermes")
    if exe:
        return exe
    cand = hermes_root() / "bin" / ("hermes.exe" if os.name == "nt" else "hermes")
    return str(cand) if cand.exists() else None


# ------------------------------------------------------------- YAML reading
def _scalar(raw: str) -> str:
    """A YAML scalar as text: quotes removed, trailing comment dropped."""
    s = raw.strip()
    if s[:1] in ("'", '"'):
        q = s[0]
        out, i = [], 1
        while i < len(s):
            c = s[i]
            if q == "'" and c == "'" and s[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            if q == '"' and c == "\\" and i + 1 < len(s):
                out.append(s[i + 1])
                i += 2
                continue
            if c == q:
                break
            out.append(c)
            i += 1
        return "".join(out)
    if " #" in s:
        s = s.split(" #", 1)[0].rstrip()
    return "" if s in ("~", "null") else s


def read_mapping(text: str, path: tuple[str, ...]) -> dict[str, str] | None:
    """Scalar children of the block mapping at `path` (e.g. ('auxiliary','vision')).
    Handles the block style Hermes writes; returns None if the path is absent."""
    lines = text.splitlines()
    depth, indent, i = 0, -1, 0
    while depth < len(path):
        found = False
        while i < len(lines):
            ln = lines[i]
            i += 1
            body = ln.lstrip(" ")
            if not body or body.startswith("#"):
                continue
            ind = len(ln) - len(body)
            if ind <= indent:
                return None  # left the parent block without finding the key
            if body.split(":", 1)[0].strip().strip("'\"") == path[depth] and body.rstrip().endswith(":"):
                indent, depth, found = ind, depth + 1, True
                break
        if not found:
            return None
    out: dict[str, str] = {}
    child = None
    for ln in lines[i:]:
        body = ln.lstrip(" ")
        if not body or body.startswith("#"):
            continue
        ind = len(ln) - len(body)
        if ind <= indent:
            break
        if child is None:
            child = ind
        if ind != child or ":" not in body:
            continue
        k, _, v = body.partition(":")
        if v.strip():
            out[k.strip().strip("'\"")] = _scalar(v)
    return out


def read_vision(cfg: Path) -> dict[str, str]:
    try:
        return read_mapping(cfg.read_text(encoding="utf-8-sig"), ("auxiliary", "vision")) or {}
    except OSError:
        return {}


def image_input_mode(cfg: Path) -> str:
    try:
        agent = read_mapping(cfg.read_text(encoding="utf-8-sig"), ("agent",)) or {}
    except OSError:
        return "auto"
    return agent.get("image_input_mode", "auto") or "auto"


def desired(rec: dict) -> dict[str, str]:
    return {"provider": "custom", "base_url": base_url(rec), "model": MODEL_ALIAS,
            # llama-server runs without --api-key; Hermes needs a non-empty value
            # and stores it in the profile .env as AUXILIARY_VISION_API_KEY.
            "api_key": "llama", "timeout": str(int(rec["vision_timeout"]))}


def is_wired(cur: dict[str, str], rec: dict) -> bool:
    want = desired(rec)
    return (cur.get("provider") == "custom" and cur.get("base_url", "").rstrip("/") == want["base_url"]
            and cur.get("model") == MODEL_ALIAS)


def wiring_mode(rec: dict) -> str:
    """Install record's opt-in state for `auxiliary.vision`: "on" or "off".
    Records written before 0.8.0 have no key; they count as "off" so an
    upgrade stops replacing the provider's vision without being asked."""
    return "on" if str(rec.get(WIRING_KEY) or "").lower() == "on" else "off"


def wiring_enabled(rec: dict) -> bool:
    return wiring_mode(rec) == "on"


def wired_profiles(rec: dict) -> list[str]:
    """Profiles whose auxiliary.vision currently points at this server."""
    return [name for name, cfg in profiles() if is_wired(read_vision(cfg), rec)]


def _diff(cur: dict[str, str], rec: dict) -> list[tuple[str, str]]:
    want = desired(rec)
    changes = []
    for k in VISION_KEYS:
        have = cur.get(k, "")
        if k == "api_key":
            if not have:  # any non-empty key (Hermes stores a ${ENV} reference) is fine
                changes.append((k, want[k]))
        elif have.rstrip("/") != want[k]:
            changes.append((k, want[k]))
    return changes


# ------------------------------------------------------------------ writing
def config_set(cfg: Path, key: str, value: str) -> None:
    exe = hermes_exe()
    if not exe:
        raise RuntimeError("hermes CLI not found on PATH")
    env = dict(os.environ, HERMES_HOME=str(cfg.parent))
    r = run([exe, "config", "set", key, value], env=env, timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"hermes config set {key} failed for {cfg}: {(r.stdout + r.stderr).strip()[-400:]}")


def _backup(cfg: Path) -> Path:
    dest = cfg.with_name(f"{cfg.name}{BACKUP_SUFFIX}{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(cfg, dest)
    olds = sorted(cfg.parent.glob(f"{cfg.name}{BACKUP_SUFFIX}*"))
    for old in olds[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)
    return dest


def _parallel(fn, items):
    # Profiles are independent files; four Hermes processes at once keeps the
    # wall time near one profile's without starving the machine.
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(fn, items))


def declared(rec: dict) -> set[str] | None:
    """Profiles the operator chose for local image input (`configure --profiles`);
    None = every profile (only consulted while opt-in wiring is on)."""
    names = rec.get("hermes_profiles")
    return set(names) if names else None


def targets(rec: dict) -> list[tuple[str, Path]]:
    want = declared(rec)
    return [p for p in profiles() if want is None or p[0] in want]


def configure(rec: dict, force: bool = False) -> list[dict]:
    if not (wiring_enabled(rec) or force):
        raise RuntimeError(
            "Hermes wiring is opt-in: it replaces the provider's own vision with this local model for every "
            "attached image (the main model then reads a text description instead of the pixels). Use the MCP "
            "tools or CLI for local vision, or enable wiring for chosen profiles with: "
            "python hermes_vision.py configure --profiles NAME,NAME (or all)")
    found = targets(rec)
    # profiles taken out of the declared set: put back whatever we wired there
    extra = [p for p in profiles() if p not in found and is_wired(read_vision(p[1]), rec)]
    if extra:
        _restore_items(rec, extra)
    if not found:
        if declared(rec):
            log(f"none of the declared Hermes profiles exist: {', '.join(sorted(declared(rec)))}")
            return []
        raise RuntimeError(f"no Hermes configs found under {hermes_root()}")
    prior = read_json(HERMES_PRIOR_PATH, {}) or {}
    # Record every profile's current values BEFORE the first write, so a
    # failure half way (one profile's `config set` erroring) can still be
    # restored exactly; a re-run never records our own half-written values.
    for name, cfg in found:
        cur = read_vision(cfg)
        if name not in prior and _diff(cur, rec) and not is_wired(cur, rec):
            prior[name] = {k: cur.get(k, HERMES_DEFAULTS[k]) for k in VISION_KEYS}
            prior[name]["api_key"] = ""  # never record secrets; restore clears ours
    atomic_write_json(HERMES_PRIOR_PATH, prior)

    def one(item):
        name, cfg = item
        changes = _diff(read_vision(cfg), rec)
        if not changes:
            return {"profile": name, "changed": [], "ok": True}
        bak = _backup(cfg)
        try:
            for k, v in changes:
                config_set(cfg, f"auxiliary.vision.{k}", v)
        except Exception as e:
            return {"profile": name, "changed": [k for k, _ in changes], "backup": bak.name, "ok": False,
                    "error": str(e)}
        ok = is_wired(read_vision(cfg), rec)
        return {"profile": name, "changed": [k for k, _ in changes], "backup": bak.name, "ok": ok}

    results = _parallel(one, found)
    for r in results:
        if not r["changed"]:
            log(f"[{r['profile']}] already wired")
        else:
            log(f"[{r['profile']}] set {', '.join(r['changed'])} (backup {r['backup']}) -> "
                f"{'OK' if r['ok'] else 'FAILED: ' + r.get('error', 'verify failed')}")
    bad = [r["profile"] for r in results if not r["ok"]]
    if bad:
        raise RuntimeError(f"Hermes wiring verify failed for: {', '.join(bad)}")
    return results


def restore(rec: dict) -> list[str]:
    """Put each wired profile's auxiliary.vision back to its recorded prior
    values (Hermes defaults when nothing was recorded). Profiles pointed
    somewhere else since install are left alone."""
    return _restore_items(rec, profiles())


def unwire(rec: dict) -> list[str]:
    """Turn opt-in wiring off and put every profile we wired back to its own
    provider's vision. Used by an upgrade from a version that wired by default."""
    notes = restore(rec)
    rec[WIRING_KEY] = "off"
    return notes


def _restore_items(rec: dict, items: list[tuple[str, Path]]) -> list[str]:
    prior = read_json(HERMES_PRIOR_PATH, {}) or {}

    def one(item):
        name, cfg = item
        cur = read_vision(cfg)
        # Ours to undo: still wired here, or half-written by a configure that
        # failed (a recorded prior plus one of our values). A profile the user
        # pointed somewhere else since install is left alone.
        want = desired(rec)
        half = name in prior and (cur.get("base_url") == want["base_url"] or cur.get("model") == want["model"])
        if not is_wired(cur, rec) and not half:
            return name, False, f"[{name}] not wired to this server — left as is"
        old = prior.get(name) or HERMES_DEFAULTS
        _backup(cfg)
        for k in VISION_KEYS:
            val = str(old.get(k, HERMES_DEFAULTS[k]))
            if cur.get(k, "") != val:
                config_set(cfg, f"auxiliary.vision.{k}", val)
        return name, True, f"[{name}] restored auxiliary.vision ({'recorded values' if name in prior else 'Hermes defaults'})"

    results = _parallel(one, items)
    for _, _, m in results:
        log(m)
    # Forget only what was put back: profiles outside HERMES_VISION_PROFILES
    # (or left alone above) keep their recorded values for a later restore.
    left = {n: v for n, v in prior.items() if n not in {n for n, done, _ in results if done}}
    if left:
        atomic_write_json(HERMES_PRIOR_PATH, left)
    else:
        HERMES_PRIOR_PATH.unlink(missing_ok=True)
    return [m for _, _, m in results]


def wiring_report(rec: dict) -> list[dict]:
    out = []
    for name, cfg in profiles():
        cur = read_vision(cfg)
        want = declared(rec)
        out.append({"profile": name, "declared": want is None or name in want,
                    "wired": is_wired(cur, rec), "provider": cur.get("provider", ""),
                    "base_url": cur.get("base_url", ""), "model": cur.get("model", ""),
                    "image_input_mode": image_input_mode(cfg), "wiring": wiring_mode(rec)})
    return out

