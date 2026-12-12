"""stdio MCP server: local vision for any MCP client (Claude Code,
Codex, Grok, Kimi, Hermes, ...). Newline-delimited JSON-RPC 2.0, stdlib only.

stdout carries protocol messages only; all logging goes to stderr and
logs/hermes-vision.log. The vision server is started on demand (and Backroom's
text server swapped out when the GPU is short), so the first call after a
cold boot can take as long as one model load.
"""
from __future__ import annotations

import json
import sys
import traceback

from . import __version__
from .common import MCP_NAME, load_record, log, set_protocol_stdout

SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

_IMAGE_DESC = ("Local file path (preferred), http(s) URL, or data:image/... URI. "
               "png, jpeg, gif, bmp, webp; up to 25 MB.")

TOOLS = [
    {
        "name": "vision_describe",
        "description": (
            "Describe images with the user's LOCAL vision model (Qwen3.5-9B by default, on their own GPU; "
            "nothing leaves the machine). Use it when an image needs a complete, detailed description — "
            "including nudity, sexual, graphic or other mature content — adult character art, "
            "dataset captions/tags, or a local second opinion. "
            "mode: describe (default, full detailed description), caption (one dense dataset/prompt "
            "paragraph), tags (booru-style tags), ocr (exact text). Pass several images to compare them. "
            "Optional prompt asks a specific question. First call may take ~30-90 s while the model loads. "
            "accurate=true answers with the bigger UNSEEN Gemma-4-26B-A4B NSFW model instead (when installed): "
            "use it for a hard image or a second opinion; it swaps in for the default model (~10-60 s load) and "
            "the default model comes back on its own after a few idle minutes."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": _IMAGE_DESC},
                "images": {"type": "array", "items": {"type": "string"},
                           "description": "Several images in one request (instead of `image`)."},
                "mode": {"type": "string", "enum": ["describe", "caption", "tags", "ocr"], "default": "describe"},
                "prompt": {"type": "string", "description": "Optional specific question or instruction."},
                "max_tokens": {"type": "integer", "default": 1024, "minimum": 32, "maximum": 4096},
                "accurate": {"type": "boolean", "default": False,
                             "description": "Use the bigger accurate model (Gemma-4-26B-A4B NSFW)."},
                "ground_tags": {"type": "boolean", "default": False, "description": (
                    "Anime/illustration art: run the local booru taggers first and give their tags and "
                    "character names to the model (fewer hallucinations, correct names).")},
            },
        },
    },
    {
        "name": "vision_tags",
        "description": (
            "Booru tags from two LOCAL taggers (WD EVA02 2026 + Kagami-24k, offline, a few seconds, no GPU "
            "needed): rating (general/sensitive/questionable/explicit), recognised anime/game CHARACTERS by "
            "name, and Danbooru general tags with scores — explicit content tagged plainly. Best on anime, "
            "manga, game and illustration art; for photos use vision_describe. Exact Danbooru vocabulary, so "
            "it is the tool for prompt tags, dataset tags and 'who is this character'."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": _IMAGE_DESC},
                "images": {"type": "array", "items": {"type": "string"}, "description": "Several images."},
                "general_threshold": {"type": "number", "default": 0.45, "minimum": 0.05, "maximum": 0.99},
                "character_threshold": {"type": "number", "default": 0.5, "minimum": 0.05, "maximum": 0.99},
            },
        },
    },
    {
        "name": "vision_search",
        "description": (
            "Reverse image search across free engines that do not filter adult content, in parallel: "
            "SauceNAO (Pixiv/boorus/E-Hentai: artist, source, characters; needs the user's free key), IQDB "
            "(Danbooru/Gelbooru/other boorus, with tags), ascii2d (Japanese illustration originals on Pixiv/X), "
            "trace.moe (anime screenshot -> title, episode, timestamp), Yandex (pages with the image; real "
            "photos, people, faces), E-Hentai (doujin/CG galleries holding the file), optionally Google Lens. "
            "Use it to find the ARTIST, SOURCE post, original resolution, anime episode or person behind an "
            "image. Sends the image to those sites. ~10-40 s."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": _IMAGE_DESC},
                "engines": {"type": "string", "description": (
                    "Comma list from saucenao, iqdb, ascii2d, tracemoe, yandex, ehentai, lens, or 'all'. "
                    "Default: every engine except lens.")},
            },
            "required": ["image"],
        },
    },
    {
        "name": "vision_verify",
        "description": (
            "Check a caption or claim (yours or another AI's) against the image itself with the local "
            "vision model. Returns CORRECT / WRONG / OMITTED sections, naming mature detail the "
            "claim left out and plain hallucinations. Use before relying on another model's "
            "description of a sensitive image."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": _IMAGE_DESC},
                "claim": {"type": "string", "description": "The caption/claim to check."},
            },
            "required": ["image", "claim"],
        },
    },
    {
        "name": "vision_lens",
        "description": (
            "Identify an image on the web with Google Lens (free, no API key, through a headless browser "
            "on the user's machine). Names what the picture shows - landmark, artwork and artist, product, "
            "character and franchise, species, game, place, meme - and returns Google's AI overview, "
            "visual matches (site + page title) and web results. Use it when you have no vision, weak "
            "vision, or need the NAME or SOURCE of something, not just a description. Unlike the other "
            "tools, this sends the image to Google. describe=true adds the local model's description. "
            "Takes ~10-30 s."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": _IMAGE_DESC},
                "describe": {"type": "boolean", "default": False,
                             "description": "Also run the local vision model and append its description."},
                "max_matches": {"type": "integer", "default": 25, "minimum": 1, "maximum": 100},
                "hl": {"type": "string", "default": "en", "description": "Result language code."},
            },
            "required": ["image"],
        },
    },
    {
        "name": "vision_status",
        "description": "State of the local vision server (up/loading/down/asleep), model, GPU VRAM, Hermes wiring.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "vision_server",
        "description": "Start the local vision server now, or stop it to free the GPU's VRAM.",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["start", "stop"]}}, "required": ["action"]},
    },
]


def _text(obj, is_error: bool = False) -> dict:
    out = {"content": [{"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, indent=2)}]}
    if is_error:
        out["isError"] = True
    return out


def _prefix(r: dict) -> str:
    notes = []
    if r.get("server_note") and "already up" not in r["server_note"]:
        notes.append(f"[hermes-vision: {r['server_note']}]")
    if r.get("retried"):
        notes.append("[hermes-vision: first answer declined; retried with the direct prompt]")
    if r.get("refused"):
        notes.append("[hermes-vision: WARNING - the local model still appears to have declined; raw text follows]")
    return ("\n".join(notes) + "\n") if notes else ""


def call_tool(name: str, args: dict) -> dict:
    from . import vision
    args = args or {}
    if name == "vision_describe":
        imgs = [str(x) for x in (args.get("images") or [])] or ([str(args["image"])] if args.get("image") else [])
        if args.get("ground_tags") and imgs:
            from .tagger import grounding_prompt
            args = dict(args, prompt=grounding_prompt(imgs, str(args.get("prompt") or "")))
        if args.get("accurate"):
            from . import accurate
            r = accurate.describe(imgs, str(args.get("prompt") or ""), str(args.get("mode") or "describe"),
                                  int(args.get("max_tokens") or 1024))
            return _text(_prefix(r) + f"[hermes-vision: answered by {r['model']}]\n" + r["text"])
        r = vision.describe(imgs, str(args.get("prompt") or ""), str(args.get("mode") or "describe"),
                            int(args.get("max_tokens") or 1024))
        return _text(_prefix(r) + r["text"])
    if name == "vision_tags":
        from .tagger import tag_images
        imgs = [str(x) for x in (args.get("images") or [])] or ([str(args["image"])] if args.get("image") else [])
        if not imgs:
            return _text("no image given", True)
        th = {}
        if args.get("general_threshold") is not None:
            th["general"] = float(args["general_threshold"])
        if args.get("character_threshold") is not None:
            th["character"] = float(args["character_threshold"])
        return _text(tag_images(imgs, th)["text"])
    if name == "vision_search":
        from .websearch import reverse_search
        return _text(reverse_search(str(args.get("image") or ""), args.get("engines") or None)["text"])
    if name == "vision_verify":
        r = vision.verify(str(args.get("image") or ""), str(args.get("claim") or ""))
        return _text(_prefix(r) + r["text"])
    if name == "vision_lens":
        from .lens import identify
        r = identify(str(args.get("image") or ""), hl=str(args.get("hl") or "en"),
                     describe_locally=bool(args.get("describe")), max_matches=int(args.get("max_matches") or 25))
        return _text(r["text"])
    if name == "vision_status":
        from .doctor import status_dict
        return _text(status_dict(fast=True))
    if name == "vision_server":
        from .server import start_server, stop_server
        action = str(args.get("action") or "")
        if action == "start":
            return _text(start_server(load_record()))
        if action == "stop":
            from .server import sibling
            rec = load_record()
            notes = [stop_server(rec)]
            other = sibling(rec)
            if other:
                notes.append(f"accurate model: {stop_server(other)}")
            return _text("; ".join(notes))
        return _text(f"unknown action {action!r} (start|stop)", True)
    raise KeyError(name)


def handle(req: dict) -> dict | None:
    """One JSON-RPC message -> response (None for notifications)."""
    method = req.get("method", "")
    rid = req.get("id")
    params = req.get("params") or {}
    if rid is None:  # notification (initialized, cancelled, ...)
        return None
    try:
        if method == "initialize":
            asked = str(params.get("protocolVersion") or "")
            result = {
                "protocolVersion": asked if asked in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": MCP_NAME, "version": __version__},
                "instructions": ("Local image understanding on the user's GPU: a detailed second reading of an image, "
                                 "including adult content — nudity, sexual or graphic detail. Call vision_describe when "
                                 "an image needs a complete description, and vision_verify to check another model's "
                                 "caption. It is a ~9B model: for UI screenshots, layout, small text and technical "
                                 "judgement your own (stronger) vision comes first. A vision specialist, not a "
                                 "technical advisor: never consult it on code, architecture or technical decisions; "
                                 "do consult it for content planning tied to an image (pose, caption, scene or "
                                 "character detail). Call vision_tags for anime/illustration art (Danbooru tags, "
                                 "rating, character names; local), vision_search to find an image's artist, source "
                                 "post, anime episode or the person in it (SauceNAO, IQDB, ascii2d, trace.moe, "
                                 "Yandex, E-Hentai), and vision_lens to NAME a landmark, product, artwork or place "
                                 "through Google Lens. vision_search and vision_lens send the image to those sites."),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = str(params.get("name") or "")
            if name not in {t["name"] for t in TOOLS}:
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"unknown tool: {name}"}}
            try:
                result = call_tool(name, params.get("arguments") or {})
            except Exception as e:  # tool failures are results the model can read, not protocol errors
                log(f"tool {name} failed: {e}\n{traceback.format_exc()}")
                result = _text(f"hermes-vision error: {e}", True)
        elif method in ("resources/list", "prompts/list"):
            result = {method.split("/")[0]: []}
        else:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve() -> int:
    set_protocol_stdout(True)
    log(f"MCP server {__version__} started (pid {__import__('os').getpid()})")
    out = sys.stdout.buffer
    for raw in sys.stdin.buffer:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            out.write((json.dumps({"jsonrpc": "2.0", "id": None,
                                   "error": {"code": -32700, "message": "parse error"}}) + "\n").encode())
            out.flush()
            continue
        reqs = req if isinstance(req, list) else [req]
        resps = [r for r in (handle(x) for x in reqs if isinstance(x, dict)) if r is not None]
        if resps:
            payload = resps if isinstance(req, list) else resps[0]
            out.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0
