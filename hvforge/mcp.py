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

_IMAGE_DESC = ("Local file path (preferred), http(s) URL, data:image/... URI, or the word 'clipboard' (image "
               "on the Windows clipboard) or 'screen' (screenshot of all monitors). png/jpeg/gif/bmp/webp, <= 25 MB.")
_IMG = {"type": "string", "description": _IMAGE_DESC}
_IMGS = {"type": "array", "items": {"type": "string"}, "description": "Several images (instead of `image`)."}
_FRESH = {"type": "boolean", "default": False,
          "description": "Ignore the cached answer for this image and run again."}
_FORMAT = {"type": "string", "enum": ["text", "json"], "default": "text",
           "description": "text = compact answer for reading; json = full structured result."}
_LOCAL = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_WEB = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}

TOOLS = [
    {
        "name": "vision_identify",
        "title": "Identify an image (characters, source, description, tags)",
        "description": (
            "One call answers 'what is this image': local booru taggers (rating, anime/game CHARACTER names, "
            "tags), reverse image search (artist, source post, anime episode, pages with the photo; SauceNAO, "
            "IQDB, ascii2d, trace.moe, Yandex, Google Lens) and a local description run in parallel and come back "
            "as one short verdict: characters, rating, best sources with confidence, description, tags. Mature "
            "content is reported as it appears. web=false keeps the image on this machine. ~15-40 s (first call "
            "after boot can add a model load); repeat calls on the same image are cached and instant."),
        "annotations": _WEB,
        "inputSchema": {"type": "object", "properties": {
            "image": _IMG,
            "web": {"type": "boolean", "default": True,
                    "description": "Also reverse-search the web (sends the image to those sites)."},
            "describe": {"type": "boolean", "default": True, "description": "Include the local caption."},
            "fresh": _FRESH, "format": _FORMAT}, "required": ["image"]},
    },
    {
        "name": "vision_describe",
        "title": "Describe / caption / OCR an image locally",
        "description": (
            "Ask the user's LOCAL vision model (on their GPU; nothing leaves the machine) about one or more "
            "images: use it when your own reading is unavailable, when the provider declined or softened the "
            "content, or when you need a specific question answered. mode: describe (full detail, default), "
            "caption (one dense paragraph for datasets/prompts), tags (booru-style from the VLM), ocr (exact "
            "text). prompt asks a specific question. ground_tags=true (anime/illustration) feeds the booru "
            "taggers' tags and character names to the model first: fewer invented details. accurate=true uses "
            "the bigger Gemma-4-26B-A4B as a second opinion (swaps in, slower; not more accurate on average)."),
        "annotations": _LOCAL,
        "inputSchema": {"type": "object", "properties": {
            "image": _IMG, "images": _IMGS,
            "mode": {"type": "string", "enum": ["describe", "caption", "tags", "ocr"], "default": "describe"},
            "prompt": {"type": "string", "description": "Specific question or instruction."},
            "max_tokens": {"type": "integer", "default": 1024, "minimum": 32, "maximum": 4096},
            "ground_tags": {"type": "boolean", "default": False},
            "accurate": {"type": "boolean", "default": False},
            "fresh": _FRESH, "format": _FORMAT}},
    },
    {
        "name": "vision_tags",
        "title": "Booru tags + character names (local)",
        "description": (
            "Danbooru tags from two LOCAL taggers (WD EVA02 2026 + Kagami-24k; CPU, ~1-2 s per image once "
            "loaded): rating, recognised anime/game CHARACTERS with scores, general tags. Best on "
            "anime/manga/game art; unreliable on photos. Exact Danbooru vocabulary for prompts and datasets."),
        "annotations": _LOCAL,
        "inputSchema": {"type": "object", "properties": {
            "image": _IMG, "images": _IMGS,
            "general_threshold": {"type": "number", "default": 0.45, "minimum": 0.05, "maximum": 0.99},
            "character_threshold": {"type": "number", "default": 0.5, "minimum": 0.05, "maximum": 0.99},
            "top": {"type": "integer", "minimum": 1, "description": "Keep only the N strongest general tags."},
            "fresh": _FRESH, "format": _FORMAT}},
    },
    {
        "name": "vision_search",
        "title": "Reverse image search (artist / source / episode)",
        "description": (
            "Reverse image search across six free engines in parallel: saucenao (Pixiv/boorus: artist, source, "
            "characters; needs the user's free key), iqdb (boorus, with tags), ascii2d (Pixiv/X originals), "
            "tracemoe (anime frame -> title, episode, time), yandex (pages with the photo; people, faces), "
            "ehentai (galleries with this exact file), lens (Google: names landmarks, products, artworks; "
            "filters explicit images). Returns BEST MATCHES with confidence, then a few hits per engine. Sends "
            "the image to the chosen sites. ~10-40 s; cached 3 days."),
        "annotations": _WEB,
        "inputSchema": {"type": "object", "properties": {
            "image": _IMG,
            "engines": {"type": "string", "description": (
                "Comma list (saucenao,iqdb,ascii2d,tracemoe,yandex,ehentai,lens) or 'all'. "
                "Default: all except lens.")},
            "detail": {"type": "string", "enum": ["brief", "full"], "default": "brief"},
            "fresh": _FRESH, "format": _FORMAT}, "required": ["image"]},
    },
    {
        "name": "vision_verify",
        "title": "Check a caption against the image",
        "description": (
            "Check a caption or claim (yours or another AI's) against the pixels with the local model. Returns "
            "CORRECT / WRONG / OMITTED, naming left-out detail and hallucinations."),
        "annotations": _LOCAL,
        "inputSchema": {"type": "object", "properties": {
            "image": _IMG, "claim": {"type": "string"}, "format": _FORMAT}, "required": ["image", "claim"]},
    },
    {
        "name": "vision_batch",
        "title": "Tag/caption a whole folder (datasets, LoRA)",
        "description": (
            "Tag and/or caption every image in a folder into a JSONL file (one line per image). Resumable: "
            "call again to continue; `limit` images per call (default 25) keeps each call short. "
            "sidecar=tags|caption|both also writes <image>.txt beside each image (LoRA training format), "
            "with `trigger` prepended."),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": {
            "folder": {"type": "string"},
            "ops": {"type": "string", "default": "tags,caption", "description": "Comma list: tags, caption, describe."},
            "output": {"type": "string", "description": "JSONL path (default <folder>/hermes-vision.jsonl)."},
            "recursive": {"type": "boolean", "default": False},
            "limit": {"type": "integer", "default": 25, "minimum": 0, "description": "0 = no limit."},
            "sidecar": {"type": "string", "enum": ["none", "tags", "caption", "both"], "default": "none"},
            "trigger": {"type": "string", "description": "Trigger word for sidecar files."},
            "fresh": _FRESH, "format": _FORMAT}, "required": ["folder"]},
    },
    {
        "name": "vision_server",
        "title": "Local vision server status / start / stop",
        "description": ("status (default): server state, models, VRAM, taggers, cache. start: load the model now. "
                        "stop: free the GPU's VRAM."),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["status", "start", "stop"], "default": "status"}}},
    },
]
LEGACY = {"vision_status": "vision_server", "vision_lens": "vision_search"}  # still answered, not listed


def _out(r, fmt: str = "text", is_error: bool = False) -> dict:
    """text: the compact answer only; json: the structured result as text
    and as structuredContent (for clients that read it)."""
    if isinstance(r, str):
        out = {"content": [{"type": "text", "text": r}]}
    elif fmt == "json":
        data = {k: v for k, v in r.items() if k != "text"}
        out = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
               "structuredContent": data}
    else:
        out = {"content": [{"type": "text", "text": r.get("text") or json.dumps(r, ensure_ascii=False)}]}
    if is_error:
        out["isError"] = True
    return out


def _imgs(args: dict) -> list[str]:
    return [str(x) for x in (args.get("images") or [])] or ([str(args["image"])] if args.get("image") else [])


def call_tool(name: str, args: dict) -> dict:
    from . import api
    args = args or {}
    fmt = str(args.get("format") or "text")
    fresh = bool(args.get("fresh"))
    if name == "vision_identify":
        return _out(api.identify(str(args.get("image") or ""), web=args.get("web", True) is not False,
                                 describe_image=args.get("describe", True) is not False, fresh=fresh), fmt)
    if name == "vision_describe":
        r = api.describe(_imgs(args), str(args.get("mode") or "describe"), str(args.get("prompt") or ""),
                         int(args.get("max_tokens") or 1024), accurate=bool(args.get("accurate")),
                         ground_tags=bool(args.get("ground_tags")), fresh=fresh)
        return _out(r, fmt)
    if name == "vision_tags":
        return _out(api.tags(_imgs(args), args.get("general_threshold"), args.get("character_threshold"),
                             fresh=fresh, top=int(args["top"]) if args.get("top") else None), fmt)
    if name in ("vision_search", "vision_lens"):
        engines = args.get("engines") or ("lens" if name == "vision_lens" else None)
        return _out(api.search(str(args.get("image") or ""), engines, str(args.get("detail") or "brief"),
                               fresh=fresh), fmt)
    if name == "vision_verify":
        return _out(api.verify(str(args.get("image") or ""), str(args.get("claim") or "")), fmt)
    if name == "vision_batch":
        return _out(api.batch(str(args.get("folder") or ""), ops=str(args.get("ops") or "tags,caption"),
                              out=args.get("output") or None, recursive=bool(args.get("recursive")),
                              limit=int(args.get("limit", 25) or 0), sidecar=str(args.get("sidecar") or "none"),
                              trigger=str(args.get("trigger") or ""), fresh=fresh), fmt)
    if name in ("vision_server", "vision_status"):
        action = str(args.get("action") or "status")
        if action == "status":
            from .doctor import status_dict
            from . import cache
            st = status_dict(fast=True)
            st["cache"] = cache.stats()
            return _out(json.dumps(st, ensure_ascii=False))
        from .server import sibling, start_server, stop_server
        rec = load_record()
        if action == "start":
            return _out(start_server(rec))
        if action == "stop":
            notes = [stop_server(rec)]
            other = sibling(rec)
            if other:
                notes.append(f"accurate model: {stop_server(other)}")
            return _out("; ".join(notes))
        return _out(f"unknown action {action!r} (status|start|stop)", is_error=True)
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
                "instructions": (
                    "Local vision on the user's GPU, on demand: use these tools when your own vision is "
                    "unavailable, when the provider declined or softened the content, or when the task needs "
                    "booru tags, character names, artist/source, an anime episode or a folder captioned. For "
                    "ordinary images you can see, read them yourself first; for UI screenshots, small print and "
                    "technical judgement your own reading is stronger and faster. vision_identify: who/what, "
                    "source, description and tags in one call. vision_describe: full or targeted reading (ocr, "
                    "questions). vision_tags: Danbooru tags and character names. vision_search: artist, source, "
                    "episode across six engines. vision_verify: check a caption. vision_batch: whole folders. "
                    "Images can be paths, URLs, 'clipboard' or 'screen'. Answers are cached per image."),

            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = str(params.get("name") or "")
            if name not in {t["name"] for t in TOOLS} and name not in LEGACY:
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"unknown tool: {name}"}}
            try:
                result = call_tool(name, params.get("arguments") or {})
            except Exception as e:  # tool failures are results the model can read, not protocol errors
                log(f"tool {name} failed: {e}\n{traceback.format_exc()}")
                result = _out(f"hermes-vision error: {e}", is_error=True)
        elif method in ("resources/list", "prompts/list"):
            result = {method.split("/")[0]: []}
        else:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve() -> int:
    set_protocol_stdout(True)
    from . import tagger
    tagger.KEEP_ALIVE = True  # keep the taggers loaded between calls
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
