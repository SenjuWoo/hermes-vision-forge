"""Command line: python hermes_vision.py <command> [options]."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .common import DEFAULTS, MODELS, load_record, log, model_spec, save_record

QUANT_CHOICES = ["q8_0", "q6_k", "q4_k_m"]


def _settings_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--port", type=int, help=f"server port (default {DEFAULTS['port']})")
    p.add_argument("--ctx", type=int, dest="ctx_size", help=f"context size (default {DEFAULTS['ctx_size']})")
    p.add_argument("--image-min-tokens", type=int, help=f"image token floor (default {DEFAULTS['image_min_tokens']})")
    p.add_argument("--image-max-tokens", type=int, help=f"image token cap (default {DEFAULTS['image_max_tokens']})")
    p.add_argument("--idle-sleep", type=int, dest="sleep_idle_seconds",
                   help=f"unload weights from VRAM after N idle seconds, 0 = never (default {DEFAULTS['sleep_idle_seconds']})")
    p.add_argument("--hermes-profiles", metavar="all|NAME,NAME",
                   help="Hermes profiles declared to use the local model (all|NAME,NAME); "
                        "profiles not declared keep their provider's vision by design")
    p.add_argument("--accurate-idle", type=int, dest="accurate_idle_restore_seconds",
                   help="swap the default model back after the accurate model idles N seconds (default 300)")
    p.add_argument("--load-mode", choices=["auto", "mmap", "none", "dio"],
                   help="llama.cpp model loading mode (default: recorded / auto)")


def _model_quant(rec: dict, args, vram_mib: int) -> tuple[str, str]:
    """Model and quant: an explicit flag wins, else the installed one, else auto by VRAM."""
    from .gpu import pick_model, pick_quant
    model = pick_model(vram_mib, args.model) if (getattr(args, "model", None) or not rec["exists"]) else rec["model"]
    quant = pick_quant(vram_mib, args.quant) if (getattr(args, "quant", None) or not rec.get("quant")) else rec["quant"]
    return model, quant


def _apply_settings(rec: dict, args) -> list[str]:
    changed = []
    for k in ("port", "ctx_size", "image_min_tokens", "image_max_tokens", "sleep_idle_seconds", "load_mode",
              "accurate_idle_restore_seconds"):
        v = getattr(args, k, None)
        if v is not None and rec.get(k) != v:
            rec[k] = None if (k == "load_mode" and v == "auto") else v
            changed.append(k)
    hp = getattr(args, "hermes_profiles", None)
    if hp is not None:
        names = None if hp.strip().lower() in ("all", "*", "") else sorted({n.strip() for n in hp.split(",") if n.strip()})
        if rec.get("hermes_profiles") != names:
            rec["hermes_profiles"] = names
            changed.append("hermes_profiles")
    if rec["image_min_tokens"] > rec["image_max_tokens"]:
        raise SystemExit("--image-min-tokens must not exceed --image-max-tokens")
    return changed


def cmd_install(args) -> int:
    from .download import download_model, ensure_runtime
    from .gpu import gpu_vram_mib
    from .hermes import configure, profiles, targets
    from .register import register
    from .server import server_flags, server_info, start_server, stop_server
    from .smoke import smoke_test
    rec = load_record()
    total, name = gpu_vram_mib()
    model, quant = _model_quant(rec, args, total)
    spec = model_spec(model)
    art = spec.quants[quant]
    log(f"Hermes-Vision-Forge {__version__}")
    log(f"GPU: {name}, {total} MiB VRAM -> model {spec.label}, quant {quant} ({art.name}, {art.gb} GB + projector {spec.mmproj.gb} GB)")
    if getattr(args, "ctx_size", None) is None and not rec["exists"]:
        from .gpu import ctx_for
        rec["ctx_size"] = ctx_for(quant)
    changed = _apply_settings(rec, args)
    if args.dry_run:
        log("dry run: would download/verify model + llama.cpp, start the server, wire "
            f"{len(targets(rec))} Hermes profile(s), register MCP clients, "
            + ("" if args.no_taggers else "install the local booru taggers, ")
            + ("download the accurate model, " if args.accurate else "") + "and run the smoke test")
        return 0
    cache = rec.get("verified") or {}
    download_model(spec, quant, cache)
    ensure_runtime()
    # Restart when the file changes, a setting changes, or a running server is
    # still on other weights (e.g. after `download --model` updated the record).
    running = (server_info(rec).get("model_path") or "") if rec["exists"] else ""
    swap = (rec.get("main_gguf") not in (None, art.name)
            or any(k not in ("hermes_profiles", "accurate_idle_restore_seconds") for k in changed)
            or bool(running and not running.replace("\\", "/").endswith("/" + art.name)))
    rec.update({"model": model, "quant": quant, "main_gguf": art.name, "mmproj": spec.mmproj.name, "verified": cache})
    rec["server_flags"] = server_flags(rec)
    save_record(rec)
    rec = load_record()
    if swap:
        stop_server(rec)  # pick up a new model/quant/settings
    log(start_server(rec))
    if profiles():
        configure(rec)
    else:
        log("no Hermes profiles found — skipping Hermes wiring (run `configure` after installing Hermes)")
    if not args.no_register:
        register()
    if not args.no_autostart:
        from .autostart import install_autostart
        install_autostart()
    if not args.no_taggers:
        from . import tagger
        try:
            tagger.install()
        except Exception as e:  # the vision server works without them
            log(f"tagger install failed ({e}) — retry with: python hermes_vision.py install-taggers")
    if args.accurate:
        from . import accurate
        accurate.install(args.accurate if args.accurate != "auto" else None)
    rc = smoke_test()
    log("INSTALL COMPLETE — start a NEW Hermes chat (or restart your AI apps) to use local vision."
        if rc == 0 else "install finished but the smoke test FAILED — see above")
    return rc


def cmd_download(args) -> int:
    from .download import download_model, ensure_runtime
    from .gpu import gpu_vram_mib
    from .server import server_flags
    rec = load_record()
    model, quant = _model_quant(rec, args, gpu_vram_mib()[0])
    spec = model_spec(model)
    cache = rec.get("verified") or {}
    download_model(spec, quant, cache)
    ensure_runtime()
    if not rec.get("quant") or args.quant or args.model:
        rec.update({"model": model, "quant": quant, "main_gguf": spec.quants[quant].name, "mmproj": spec.mmproj.name})
    rec["verified"] = cache
    rec["server_flags"] = server_flags(rec)
    save_record(rec)
    return 0


def cmd_set(args) -> int:
    from .hermes import configure, profiles
    from .server import port_pids, server_flags, server_up, start_server, stop_server
    rec = load_record()
    if not rec["exists"]:
        raise SystemExit("not installed yet — run: python hermes_vision.py install")
    old_port = rec["port"]
    changed = _apply_settings(rec, args)
    if args.model and model_spec(args.model.lower()).key != rec["model"]:
        # Switching models: fetch + verify the new pin first (the old files stay
        # on disk, so switching back is instant), then restart on the new weights.
        from .download import download_model
        spec = model_spec(args.model.lower())
        from .gpu import gpu_vram_mib, need_mib
        total = gpu_vram_mib()[0]
        need = need_mib(rec["quant"], int(rec["ctx_size"]), spec)
        if total and need > total - 1024:
            log(f"warning: {spec.label} {rec['quant']} needs ~{need} MiB of a {total} MiB card — less than "
                "1 GB left for the desktop; llama.cpp will offload layers if it does not fit (slower)")
        cache = rec.get("verified") or {}
        download_model(spec, rec["quant"], cache)
        rec.update({"model": spec.key, "main_gguf": spec.quants[rec["quant"]].name,
                    "mmproj": spec.mmproj.name, "verified": cache})
        changed.append("model")
    if not changed:
        log("nothing to change")
        return 0
    server_keys = [k for k in changed if k not in ("hermes_profiles", "accurate_idle_restore_seconds")]
    was_up = bool(server_keys) and (server_up(dict(rec, port=old_port)) or bool(port_pids(old_port)))
    if was_up:
        stop_server(dict(rec, port=old_port))
    rec["server_flags"] = server_flags(rec)
    save_record(rec)
    rec = load_record()
    log(f"updated: {', '.join(changed)}")
    if ("port" in changed or "hermes_profiles" in changed) and profiles():
        configure(rec)
    if was_up:
        log(start_server(rec))
    return 0


def _print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))


def _emit(r: dict, as_json: bool) -> None:
    if as_json:
        _print(json.dumps({k: v for k, v in r.items() if k != "text"}, indent=2, ensure_ascii=False))
    else:
        _print(r["text"])


def cmd_describe(args) -> int:
    from . import api
    if args.cmd == "verify":
        r = api.verify(args.image, args.claim)
    else:
        r = api.describe(args.images, args.mode, args.prompt or "", args.max_tokens, accurate=args.accurate,
                         ground_tags=args.ground_tags, fresh=args.fresh)
    _emit(r, args.json)
    return 2 if r.get("refused") else 0


def cmd_lens(args) -> int:
    from .inputs import resolve
    from .lens import identify
    r = identify(resolve(args.image), hl=args.hl, describe_locally=args.describe, max_matches=args.max_matches)
    _emit(r, args.json)
    return 0 if (r.get("overview") or r.get("visual_matches") or r.get("web_results")) else 2


def cmd_tags(args) -> int:
    from . import api
    r = api.tags(args.images, args.general, args.character, fresh=args.fresh, top=args.top)
    _emit(r, args.json)
    return 0


def cmd_search(args) -> int:
    from . import api
    r = api.search(args.image, args.engines, "full" if args.full else "brief", fresh=args.fresh)
    _emit(r, args.json)
    found = any((e.get("results") or e.get("overview") or e.get("feature_results")) for e in r["engines"].values())
    return 0 if found else 2


def cmd_identify(args) -> int:
    from . import api
    r = api.identify(args.image, web=not args.local, describe_image=not args.no_describe, engines=args.engines,
                     fresh=args.fresh)
    _emit(r, args.json)
    return 0 if (r.get("characters") or r.get("best") or r.get("description")) else 2


def cmd_batch(args) -> int:
    from . import api
    r = api.batch(args.folder, ops=args.ops, out=args.output, recursive=args.recursive, limit=args.limit,
                  sidecar=args.sidecar, trigger=args.trigger or "", fresh=args.fresh)
    _emit(r, args.json)
    return 1 if r["errors"] and not r["ok"] else 0


def cmd_saucenao_key(args) -> int:
    from .websearch import saucenao_key, set_saucenao_key
    if args.clear:
        set_saucenao_key("")
        log("SauceNAO key removed")
        return 0
    import getpass
    key = getpass.getpass("SauceNAO api key (input hidden; saucenao.com > Account > api): ").strip()
    if not key:
        log("no key entered — nothing changed")
        return 1
    if not all(c.isalnum() for c in key):
        log("that does not look like a SauceNAO key (letters and digits only) — nothing changed")
        return 1
    set_saucenao_key(key)
    log(f"SauceNAO key saved to .runtime/keys.json ({len(saucenao_key())} chars; never printed or committed)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hermes_vision.py",
                                 description="Hermes-Vision-Forge: local vision for Hermes and any AI tool")
    ap.add_argument("--version", action="version", version=f"Hermes-Vision-Forge {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("install", help="download + verify, start server, wire Hermes, register AI clients, smoke-test")
    p.add_argument("--model", choices=list(MODELS), help="vision model (default: auto by VRAM, or the installed one)")
    p.add_argument("--quant", choices=QUANT_CHOICES, help="force a quant (default: auto by VRAM, or the installed one)")
    p.add_argument("--no-autostart", action="store_true", help="skip the logon autostart shortcut")
    p.add_argument("--no-register", action="store_true", help="skip MCP/skill registration for Claude/Codex/Grok/Kimi")
    p.add_argument("--dry-run", action="store_true", help="print the plan and exit")
    p.add_argument("--no-taggers", action="store_true",
                   help="skip the local booru taggers (WD EVA02 + Kagami-24k, ~2 GB)")
    p.add_argument("--accurate", nargs="?", const="auto", choices=["auto", "q4_k_m", "iq3_m"],
                   help="also download the accurate model, UNSEEN Gemma-4-26B-A4B NSFW (12-17 GB)")
    _settings_args(p)
    p = sub.add_parser("download", help="only download/verify the model files and llama.cpp runtime")
    p.add_argument("--model", choices=list(MODELS))
    p.add_argument("--quant", choices=QUANT_CHOICES)
    p = sub.add_parser("set", help="change model or server settings (port, ctx, image tokens, idle sleep) and apply them")
    p.add_argument("--model", choices=list(MODELS), help="switch the vision model (downloads it if missing)")
    _settings_args(p)
    sub.add_parser("configure", help="wire the declared Hermes profiles' auxiliary.vision to the local server")
    sub.add_parser("start", help="start the vision server (hidden); adopts one that is already loading")
    sub.add_parser("stop", help="stop the vision server and free its VRAM")
    sub.add_parser("restart", help="stop, then start the vision server")
    p = sub.add_parser("test", help="vision smoke test")
    p.add_argument("--full", action="store_true", help="also probe a real nude photograph (photographic case)")
    p.add_argument("--image", help="also probe your own image file")
    p.add_argument("--expect", default="", help="comma-separated words the --image answer must contain")
    p = sub.add_parser("identify", help="START HERE: characters, source, description and tags in one call")
    p.add_argument("image", help="path, URL, data URI, 'clipboard' or 'screen'")
    p.add_argument("--local", action="store_true", help="no web search: the image stays on this machine")
    p.add_argument("--no-describe", action="store_true", help="skip the local caption (faster, no GPU)")
    p.add_argument("--engines", help="search engines (default saucenao,iqdb,ascii2d,tracemoe,yandex,lens)")
    p.add_argument("--fresh", action="store_true", help="ignore cached answers for this image")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p = sub.add_parser("describe", help="describe image(s) with the local model (prints the answer)")
    p.add_argument("images", nargs="+", help="paths, URLs, data URIs, 'clipboard' or 'screen'")
    p.add_argument("--mode", choices=["describe", "caption", "tags", "ocr"], default="describe")
    p.add_argument("--prompt", help="specific question/instruction")
    p.add_argument("--max-tokens", type=int, default=1024)
    p.add_argument("--accurate", action="store_true", help="answer with the accurate model (Gemma-4-26B-A4B NSFW)")
    p.add_argument("--ground-tags", action="store_true",
                   help="anime/illustration: feed the local booru tags + character names to the model first")
    p.add_argument("--fresh", action="store_true", help="ignore the cached answer")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p = sub.add_parser("verify", help="check a caption/claim against an image")
    p.add_argument("image")
    p.add_argument("claim")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("lens", help="identify an image on the web with Google Lens (free, no key; sends the image to Google)")
    p.add_argument("image", help="path, URL, data URI, 'clipboard' or 'screen'")
    p.add_argument("--describe", action="store_true", help="also add the local model's description")
    p.add_argument("--max-matches", type=int, default=25, help="visual matches to print (default 25)")
    p.add_argument("--hl", default="en", help="result language (default en)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p = sub.add_parser("tags", help="booru tags + characters + rating with the local WD EVA02 and Kagami-24k taggers")
    p.add_argument("images", nargs="+", help="paths, URLs, data URIs, 'clipboard' or 'screen'")
    p.add_argument("--general", type=float, help="general tag threshold (default 0.45)")
    p.add_argument("--character", type=float, help="character tag threshold (default 0.5)")
    p.add_argument("--top", type=int, help="keep only the N strongest general tags")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("search", help="reverse image search: SauceNAO, IQDB, ascii2d, trace.moe, Yandex, E-Hentai")
    p.add_argument("image", help="path, URL, data URI, 'clipboard' or 'screen'")
    p.add_argument("--engines", help="comma list (saucenao,iqdb,ascii2d,tracemoe,yandex,ehentai,lens) or all")
    p.add_argument("--full", action="store_true", help="every hit per engine (default: best matches + 3 per engine)")
    p.add_argument("--fresh", action="store_true", help="ignore results cached in the last 3 days")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("batch", help="tag/caption a folder into JSONL (+ optional LoRA .txt sidecars); resumable")
    p.add_argument("folder")
    p.add_argument("--ops", default="tags,caption", help="comma list: tags, caption, describe")
    p.add_argument("--output", help="JSONL path (default <folder>/hermes-vision.jsonl)")
    p.add_argument("--recursive", action="store_true")
    p.add_argument("--limit", type=int, default=0, help="new images this run (0 = all)")
    p.add_argument("--sidecar", choices=["none", "tags", "caption", "both"], default="none")
    p.add_argument("--trigger", help="trigger word prepended to sidecar files")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("cache", help="answer cache: stats, or --clear")
    p.add_argument("--clear", action="store_true")
    p = sub.add_parser("saucenao-key", help="store your free SauceNAO api key (hidden prompt)")
    p.add_argument("--clear", action="store_true", help="remove the stored key")
    sub.add_parser("install-taggers", help="download/export the local booru taggers (WD EVA02 + Kagami-24k)")
    p = sub.add_parser("install-accurate", help="download the accurate model (UNSEEN Gemma-4-26B-A4B NSFW)")
    p.add_argument("--quant", choices=["q4_k_m", "iq3_m"], help="default: q4_k_m on 16 GB+, iq3_m below")
    sub.add_parser("swap-back", help=argparse.SUPPRESS)
    sub.add_parser("mcp", help="run the stdio MCP server (for AI clients)")
    p = sub.add_parser("register", help="register the MCP server + skill with Claude Code, Codex, Grok, Kimi")
    p.add_argument("--apps", help="comma list: claude,grok,codex,kimi,skills (default: all found)")
    p = sub.add_parser("unregister", help="remove the MCP server + skill from AI clients")
    p.add_argument("--apps")
    p = sub.add_parser("status", help="GPU, files, server, Hermes wiring, client registration")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("doctor", help="diagnose problems and print the fix for each")
    p.add_argument("--json", action="store_true")
    p.add_argument("--deep", action="store_true", help="re-hash the model files (slow)")
    sub.add_parser("restore", help="put Hermes auxiliary.vision back as it was and remove autostart")
    p = sub.add_parser("uninstall", help="restore Hermes, unregister clients, stop server, remove autostart")
    p.add_argument("--purge", action="store_true", help="also delete downloaded models and runtime (~10 GB)")
    sub.add_parser("version", help="print the version")
    args = ap.parse_args(argv)

    try:
        return _dispatch(args)
    except KeyboardInterrupt:
        log("interrupted")
        return 130
    except Exception as e:
        log(f"ERROR: {e}")
        return 1


def _dispatch(args) -> int:
    c = args.cmd
    if c == "install":
        return cmd_install(args)
    if c == "download":
        return cmd_download(args)
    if c == "set":
        return cmd_set(args)
    if c == "configure":
        from .hermes import configure
        configure(load_record())
        return 0
    if c in ("start", "stop", "restart"):
        from .server import start_server, stop_server
        rec = load_record()
        if c in ("stop", "restart"):
            log(stop_server(rec))
            from .server import sibling
            other = sibling(rec)
            if other and c == "stop":
                log(f"accurate model: {stop_server(other)}")
        if c in ("start", "restart"):
            log(start_server(rec))
        return 0
    if c == "test":
        from .smoke import smoke_test
        return smoke_test(full=args.full, image=args.image, expect=[w for w in args.expect.split(",") if w.strip()])
    if c in ("describe", "verify"):
        return cmd_describe(args)
    if c == "identify":
        return cmd_identify(args)
    if c == "batch":
        return cmd_batch(args)
    if c == "cache":
        from . import cache
        if args.clear:
            log(f"cache cleared ({cache.clear()} entries)")
        else:
            print(json.dumps(cache.stats()))
        return 0
    if c == "lens":
        return cmd_lens(args)
    if c == "tags":
        return cmd_tags(args)
    if c == "search":
        return cmd_search(args)
    if c == "saucenao-key":
        return cmd_saucenao_key(args)
    if c == "install-taggers":
        from . import tagger
        tagger.install()
        return 0
    if c == "install-accurate":
        from . import accurate
        log(f"accurate model ready ({accurate.install(args.quant)}) — use: describe --accurate IMAGE")
        return 0
    if c == "swap-back":
        from .accurate import swap_back_loop
        return swap_back_loop()
    if c == "mcp":
        from .mcp import serve
        return serve()
    if c in ("register", "unregister"):
        from .register import register
        apps = {a.strip() for a in args.apps.split(",")} if args.apps else None
        register(apps, remove=(c == "unregister"))
        return 0
    if c == "status":
        from .doctor import print_status, status_dict
        if args.json:
            print(json.dumps(status_dict(), indent=2))
            return 0
        return print_status()
    if c == "doctor":
        from .doctor import doctor
        return doctor(args.json, args.deep)
    if c == "restore":
        from .autostart import remove_autostart
        from .hermes import restore
        restore(load_record())
        remove_autostart()
        return 0
    if c == "uninstall":
        return cmd_uninstall(args)
    if c == "version":
        print(__version__)
        return 0
    return 2


def cmd_uninstall(args) -> int:
    import shutil
    from .autostart import remove_autostart
    from .common import MODELS_DIR, RUNTIME_DIR
    from .hermes import profiles, restore
    from .register import register
    from .server import stop_server
    rec = load_record()
    if profiles():
        restore(rec)
    register(remove=True)
    remove_autostart()
    log(stop_server(rec))
    if args.purge:
        for d in (MODELS_DIR, RUNTIME_DIR):
            if d.exists():
                shutil.rmtree(d)
                log(f"deleted {d}")
    log("uninstalled" + ("" if args.purge else " (models/ and .runtime/ kept; --purge deletes them)"))
    return 0
