"""status (what is) and doctor (what is wrong, and the fix) — both fast:
no Hermes CLI calls, no model load."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import __version__
from .common import LLAMA_BUILD, MODELS_DIR, ROOT, base_url, dumps, load_record, model_spec
from .download import find_llama_server, runtime_build, verify
from .gpu import gpu_used_free_mib, gpu_vram_mib, need_mib, pick_model, pick_quant
from .hermes import hermes_exe, wiring_report
from .register import registration_report
from .server import server_flags, server_info


PATH_ENVS = {"HERMES_VISION_BACKROOM_ROOT": "dir", "HERMES_VISION_BROWSER": "file"}


def configured_paths_missing() -> list[str]:
    """Paths the user configured (environment switches) that no longer exist."""
    out = []
    for env, kind in PATH_ENVS.items():
        val = os.environ.get(env)
        if not val:
            continue
        p = Path(val)
        if not (p.is_dir() if kind == "dir" else p.is_file()):
            out.append(f"{env} points at a missing {'folder' if kind == 'dir' else 'file'}")
    return out


def _lens_browser() -> str | None:
    from .lens import find_browser
    return find_browser()


def _extras(rec: dict) -> dict:
    """Taggers, accurate model and reverse-search setup (no network, no model load)."""
    from . import accurate, tagger
    from .websearch import saucenao_key
    out = {"taggers": tagger.status(), "saucenao_key": bool(saucenao_key()),
           "accurate": {"installed": accurate.available(rec), "quant": rec.get("accurate_quant"),
                        "port": rec.get("accurate_port")}}
    if out["accurate"]["installed"]:
        from .common import accurate_record
        from .server import health
        out["accurate"]["state"] = health(int(accurate_record(rec)["port"]))
    return out


def status_dict(fast: bool = False) -> dict:
    rec = load_record()
    total, name = gpu_vram_mib()
    used, free = gpu_used_free_mib()
    quant = rec.get("quant") or pick_quant(total)
    spec = model_spec(rec.get("model") or pick_model(total))
    main = MODELS_DIR / (rec.get("main_gguf") or spec.quants[quant].name)
    exe = find_llama_server()
    out = {
        "forge_version": __version__,
        "root": str(ROOT),
        "installed": rec["exists"],
        "gpu": {"name": name, "total_mib": total, "used_mib": used, "free_mib": free,
                "auto_quant": pick_quant(total), "auto_model": pick_model(total)},
        "model": {"key": spec.key, "name": spec.label, "quant": quant, "file": main.name, "present": main.exists(),
                  "mmproj_present": (MODELS_DIR / (rec.get("mmproj") or spec.mmproj.name)).exists(),
                  "est_vram_mib": need_mib(quant, int(rec["ctx_size"]), spec)},
        "runtime": {"exe": str(exe) if exe else None},
        "server": server_info(rec),
        "settings": {k: rec.get(k) for k in ("port", "ctx_size", "image_min_tokens", "image_max_tokens",
                                             "cache_type", "sleep_idle_seconds", "load_mode", "vision_timeout")},
        "hermes": wiring_report(rec),
        # the bundle doctor follows this declared set (null = every profile)
        "hermes_profiles": rec.get("hermes_profiles"),
        "lens": {"browser": _lens_browser()},
        "extras": _extras(rec),
    }
    if not fast:
        out["runtime"]["build"] = runtime_build(exe) if exe else None
        out["clients"] = registration_report()
    return out


def print_status() -> int:
    s = status_dict()
    g, m, srv = s["gpu"], s["model"], s["server"]
    print(f"Hermes-Vision-Forge {s['forge_version']}  ({s['root']})")
    print(f"GPU     {g['name']}: {g['total_mib']} MiB total, {g['used_mib']} used, {g['free_mib']} free "
          f"(auto quant {g['auto_quant']})")
    print(f"Model   {m['name']}: {m['file']} [{m['quant']}] {'present' if m['present'] else 'MISSING'}; projector "
          f"{'present' if m['mmproj_present'] else 'MISSING'}; ~{m['est_vram_mib']} MiB VRAM when loaded")
    print(f"Runtime {s['runtime']['exe'] or 'NOT DOWNLOADED'} (build {s['runtime'].get('build')})")
    extra = f", sleeping={srv.get('sleeping')}" if srv.get("state") == "ok" else ""
    print(f"Server  {srv['state']} at {srv['base_url']}{extra}")
    st = s["settings"]
    print(f"Config  ctx {st['ctx_size']}, image tokens {st['image_min_tokens']}-{st['image_max_tokens']}, "
          f"KV {st['cache_type']}, idle sleep {st['sleep_idle_seconds']}s, load mode {st['load_mode'] or 'auto'}")
    x = s["extras"]
    acc = x["accurate"]
    print(f"Taggers {'installed (WD EVA02 2026 + Kagami-24k)' if x['taggers']['installed'] else 'not installed'}")
    print(f"Accurate {('Gemma-4-26B-A4B ' + str(acc['quant']) + ', ' + acc.get('state', 'down') + ' on :' + str(acc['port'])) if acc['installed'] else 'not installed (install-accurate)'}")
    print(f"Search  SauceNAO key {'set' if x['saucenao_key'] else 'not set (saucenao-key)'}; IQDB, ascii2d, trace.moe, Yandex, E-Hentai need none")
    for h in s["hermes"]:
        mode = "" if h["image_input_mode"] == "auto" else f" image_input_mode={h['image_input_mode']}"
        if h["wired"]:
            state = "local model (opt-in: attached images are read by the 9B and passed as text)"
        else:
            state = "provider vision (local vision over MCP/CLI)"
        print(f"Hermes  [{h['profile']}] {state}"
              f" (provider={h['provider'] or '-'}, base_url={h['base_url'] or '-'}){mode}")

    for app, state in s.get("clients", {}).items():
        print(f"Client  {app}: {state}")
    return 0


def doctor(as_json: bool = False, deep: bool = False) -> int:
    rec = load_record()
    checks: list[dict] = []

    def add(name: str, level: str, detail: str, fix: str = ""):
        checks.append({"check": name, "level": level, "detail": detail, "fix": fix})

    add("python", "ok" if sys.version_info >= (3, 10) else "fail", sys.version.split()[0], "install Python 3.10+")
    total, gname = gpu_vram_mib()
    add("gpu", "ok" if total else "warn", f"{gname} {total} MiB", "install the GPU driver; CPU fallback is very slow")
    if not rec["exists"]:
        add("install", "fail", "no install record", "python hermes_vision.py install")
        from .tagger import installed as taggers_ready
        add("taggers", "ok" if taggers_ready() else "warn",
            "WD EVA02 2026 + Kagami-24k" if taggers_ready() else "not installed (vision_tags / `tags` need them)",
            "python hermes_vision.py install-taggers")
    else:
        quant = rec["quant"]
        main = MODELS_DIR / rec["main_gguf"]
        cache = dict(rec.get("verified") or {})  # a copy, so a change is seen and saved below

        def check_file(path, art):
            # Size + cached hash by default (fast); --deep re-hashes (~2 min for Q8_0 on an HDD).
            if deep:
                cache.pop(path.name, None)
                return verify(path, art, cache)
            if path.name in cache:
                return verify(path, art, cache)
            return path.exists() and path.stat().st_size == art.size
        spec = model_spec(rec)
        proj = MODELS_DIR / spec.mmproj.name
        # The record must not vouch for a file that is gone: drop its cached hash.
        for name in [n for n in cache if not (MODELS_DIR / n).exists()]:
            cache.pop(name)
        files = [(main, spec.quants[quant]), (proj, spec.mmproj)]
        gone = [(p, a) for p, a in files if not p.exists()]
        bad = [p for p, a in files if p.exists() and not check_file(p, a)]
        if bad:
            add("model files", "fail", f"{', '.join(p.name for p in bad)}: corrupt (size or sha256 differs from "
                "the pin)", "python hermes_vision.py download")
        elif gone:
            gb = sum(a.gb for _, a in gone)
            add("model files", "warn",
                f"{', '.join(p.name for p, _ in gone)} not on disk: local describe/identify captions/verify "
                "are unavailable until restored; taggers, search and lens still work. The fix re-fetches "
                f"{gb:.1f} GB from the pinned {spec.repo}@{spec.revision[:8]} and checks its sha256",
                "python hermes_vision.py download")
        else:
            add("model files", "ok", f"{main.name} + {proj.name}"
                + ("" if deep else " (sha256 cached from download; --deep re-hashes)"))
        exe = find_llama_server()
        build = runtime_build(exe) if exe else None
        add("runtime", "ok" if build == LLAMA_BUILD else "fail", f"llama-server build {build} (pinned {LLAMA_BUILD})",
            "python hermes_vision.py download")
        info = server_info(rec)
        x = _extras(rec)
        swapped = info["state"] != "ok" and x["accurate"].get("state") in ("ok", "loading")
        wired_on = rec.get("hermes_wiring") == "on"
        if info["state"] in ("ok", "loading") or swapped:
            add("server", "ok", f"{info['state']} at {base_url(rec)}" + (
                " (accurate model swapped in; the default comes back after "
                f"{rec.get('accurate_idle_restore_seconds')} s idle)" if swapped else ""))
        elif wired_on:
            add("server", "warn", f"{info['state']} at {base_url(rec)}; Hermes image input is wired to it (opt-in)",
                "python hermes_vision.py start (wired Hermes profiles cannot read images while it is down)")
        else:
            add("server", "ok", f"idle at {base_url(rec)} (starts on the first MCP/CLI call)")
        add("taggers", "ok" if x["taggers"]["installed"] else "warn",
            "WD EVA02 2026 + Kagami-24k" if x["taggers"]["installed"] else "not installed (vision_tags / `tags` need them)",
            "python hermes_vision.py install-taggers")
        add("accurate model", "ok", (f"Gemma-4-26B-A4B {x['accurate']['quant']}" if x["accurate"]["installed"]
                                     else "not installed (optional: describe --accurate)"))
        add("saucenao key", "ok" if x["saucenao_key"] else "warn",
            "set" if x["saucenao_key"] else "not set — SauceNAO is skipped in vision_search (others work)",
            "free account at saucenao.com, then: python hermes_vision.py saucenao-key")
        if info["state"] == "ok" and info.get("model_path") and rec["main_gguf"] not in str(info["model_path"]):
            add("server model", "warn", f"serving {info['model_path']}", "python hermes_vision.py restart")
        if info["state"] == "ok":
            # Another tool (e.g. Backroom-Forge) may have spawned the server without our flags.
            from .server import is_llama, pid_cmdline, port_pids
            want = server_flags(rec)
            pids = [p for p in port_pids(int(rec["port"])) if is_llama(p)]
            cmd = pid_cmdline(pids[0]) if pids else ""
            missing = [f for f in ("--image-min-tokens", "--image-max-tokens", "--cache-type-k") if f in want and f not in cmd]
            if not cmd:
                add("server flags", "warn", "could not read the server command line")
            elif missing:
                add("server flags", "warn", f"running server lacks {', '.join(missing)} (started by another tool?)",
                    "python hermes_vision.py restart")
            else:
                add("server flags", "ok", "running server uses the recorded flags")
        if cache != (rec.get("verified") or {}):
            from .common import save_record
            rec["verified"] = cache
            save_record(rec)
    hx = hermes_exe()
    rep = wiring_report(rec)
    if not rep:
        add("hermes", "warn", "no Hermes profiles found",
            "install Hermes Agent, then: python hermes_vision.py configure --profiles all")
    else:
        wired = [h["profile"] for h in rep if h["wired"]]
        if wired:
            add("hermes image input", "warn",
                f"local model replaces the provider's vision in {', '.join(wired)} (opt-in): attached images are "
                "read by the local 9B and handed to the main model as text, which is weaker and slower than a "
                "frontier model's own vision for UI, text and ordinary images",
                "python hermes_vision.py restore (or install --no-wire-hermes); the MCP tools keep working")
        elif rec.get("hermes_wiring") == "on":
            add("hermes image input", "warn", "wiring is on but no profile points at the local server",
                "python hermes_vision.py configure --profiles all")
        else:
            add("hermes image input", "ok",
                "each profile keeps its provider's vision (recommended); local vision is used on demand through "
                "the MCP tools and the CLI")
        native = [h["profile"] for h in rep if h["image_input_mode"] == "native"]
        if native and wired:
            add("hermes image mode", "warn", f"agent.image_input_mode=native in {', '.join(native)}: attached "
                "images skip the wired local model and go straight to the main model",
                "hermes config set agent.image_input_mode auto (or leave it: native is the stronger route)")
        add("hermes cli", "ok" if hx else "warn", hx or "not on PATH", "needed for configure/restore")

    from .autostart import autostart_installed
    add("autostart", "ok" if not autostart_installed() else "warn",
        "off — the server starts on the first call and its weights leave VRAM after "
        f"{rec.get('sleep_idle_seconds')} s idle" if not autostart_installed() else
        "server starts at logon (opt-in) and holds the GPU while loaded; a resident server can disturb "
        "desktop capture (computer-use)",
        "delete the Startup shortcut, or re-run install without --autostart")
    lb = _lens_browser()

    add("lens browser", "ok" if lb else "warn", lb or "no Edge/Chrome/Brave/Chromium found",
        "install Edge or Chrome, or set HERMES_VISION_BROWSER (vision_lens and the ascii2d engine need it)")
    for app, state in registration_report().items():
        if app == "skills":
            if state.startswith("none"):
                # Not a defect: the bundle parks any external hermes-vision skill
                # copy by design (last-resort rules live in its backroom-consult
                # skill); the tools stay reachable over MCP/CLI either way.
                add("skill", "ok",
                    "not installed in provider skill dirs (by design since 0.8.1: the Ultimate AI Starter "
                    "Bundle parks this skill and carries the last-resort rules itself; local vision stays "
                    "reachable over MCP/CLI)",
                    "opt in to also install the forge skill: python hermes_vision.py register --skill")
            else:
                from .register import skill_drift
                drift = [root for root, same in skill_drift().items() if not same]
                if drift:
                    add("skill", "warn", f"installed copy differs from the source by content hash in: "
                        f"{', '.join(drift)}", "python hermes_vision.py register --skill")
                else:
                    add("skill", "ok", f"installed in: {state} (content hash matches the source)")
        elif state != "registered" and not state.startswith("via "):
            add(f"mcp {app}", "warn", state, "python hermes_vision.py register")
        else:
            add(f"mcp {app}", "ok", state)
    missing_paths = configured_paths_missing()
    add("configured paths", "warn" if missing_paths else "ok",
        "; ".join(missing_paths) if missing_paths else "every configured path exists",
        "fix or unset the named environment variable")
    worst = "fail" if any(c["level"] == "fail" for c in checks) else ("warn" if any(c["level"] == "warn" for c in checks) else "ok")
    if as_json:
        print(dumps({"verdict": worst, "forge_version": __version__, "checks": checks}))
    else:
        for c in checks:
            tag = {"ok": " OK ", "warn": "WARN", "fail": "FAIL"}[c["level"]]
            print(f"[{tag}] {c['check']}: {c['detail']}" + (f"\n        fix: {c['fix']}" if c["level"] != "ok" and c["fix"] else ""))
        print(f"verdict: {worst.upper()}")
    return 1 if worst == "fail" else 0
