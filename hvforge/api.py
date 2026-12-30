"""AI-facing operations, shared by the MCP server and the CLI.

Every function returns a dict with a compact "text" answer (what an AI
reads) plus structured fields (what a program reads). Results are cached by
image content (see cache.py); fresh=True bypasses the cache.
"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import cache
from .common import load_record, log

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def _images(images) -> list[str]:
    if isinstance(images, str):
        images = [images]
    from .inputs import resolve
    out = [resolve(str(x)) for x in (images or []) if str(x).strip()]
    if not out:
        raise ValueError("no image given")
    return out


def _notes(r: dict) -> str:
    notes = []
    if r.get("server_note") and "already up" not in r["server_note"]:
        notes.append(f"[hermes-vision: {r['server_note']}]")
    if r.get("retried"):
        notes.append("[hermes-vision: first answer declined; retried with the direct prompt]")
    if r.get("refused"):
        notes.append("[hermes-vision: WARNING - the local model still appears to have declined; raw text follows]")
    if r.get("accurate"):
        notes.append(f"[hermes-vision: answered by {r['model']}]")
    if r.get("cached"):
        notes.append("[hermes-vision: cached answer for this exact image; fresh=true re-runs]")
    return ("\n".join(notes) + "\n") if notes else ""


# ------------------------------------------------------------------ describe
def describe(images, mode: str = "describe", prompt: str = "", max_tokens: int = 1024, *,
             accurate: bool = False, ground_tags: bool = False, fresh: bool = False) -> dict:
    from . import vision
    imgs = _images(images)
    rec = load_record()
    model_id = "accurate:" + str(rec.get("accurate_quant")) if accurate else str(rec.get("main_gguf"))
    digests = [cache.image_digest(vision.load_image(s)[0]) for s in imgs]
    key = {"model": model_id, "mode": mode, "prompt": prompt, "max_tokens": max_tokens, "ground": ground_tags,
           "images": digests[1:]}
    hit = None if fresh or mode == "verify" else cache.get("describe", digests[0], key)
    if hit:
        hit["text_out"] = _notes(hit) + hit["text"]
        return _shape(hit)
    q = prompt
    if ground_tags:
        from .tagger import grounding_prompt, installed
        if installed():
            q = grounding_prompt(imgs, prompt)
    if accurate:
        from . import accurate as acc
        r = acc.describe(imgs, q, mode, max_tokens)
    else:
        r = vision.describe(imgs, q, mode, max_tokens, rec=rec)
    r = {k: r.get(k) for k in ("text", "mode", "images", "model", "refused", "retried", "seconds",
                                "server_note", "accurate")}
    if not r.get("refused"):
        cache.put("describe", digests[0], key, {k: v for k, v in r.items() if k != "server_note"})
    r["text_out"] = _notes(r) + (r["text"] or "")
    return _shape(r)


def _shape(r: dict) -> dict:
    out = dict(r)
    out["answer"] = out.pop("text")
    out["text"] = out.pop("text_out")
    return out


def verify(image: str, claim: str) -> dict:
    from . import vision
    r = vision.verify(_images(image)[0], claim, rec=load_record())
    r = {k: r.get(k) for k in ("text", "images", "model", "refused", "retried", "seconds", "server_note")}
    r["text_out"] = _notes(r) + (r["text"] or "")
    return _shape(r)


# ---------------------------------------------------------------------- tags
def tags(images, general_threshold: float | None = None, character_threshold: float | None = None,
         *, fresh: bool = False, top: int | None = None) -> dict:
    from .tagger import format_tags, tag_images
    th = {}
    if general_threshold is not None:
        th["general"] = float(general_threshold)
    if character_threshold is not None:
        th["character"] = float(character_threshold)
    r = tag_images(_images(images), th, fresh=fresh)
    if top:
        for m in r["results"]:
            m["tags"] = m["tags"][:top]
        r["text"] = format_tags(r)
    return r


# -------------------------------------------------------------------- search
def search(image: str, engines=None, detail: str = "brief", *, fresh: bool = False) -> dict:
    from .websearch import reverse_search
    return reverse_search(_images(image)[0], engines, detail=detail, fresh=fresh)


# ------------------------------------------------------------------ identify
IDENTIFY_ENGINES = "saucenao,iqdb,ascii2d,tracemoe,yandex,lens"


def identify(image: str, *, web: bool = True, describe_image: bool = True, engines: str | None = None,
             fresh: bool = False) -> dict:
    """Everything at once: local tags + characters, reverse search (web=True)
    and a tag-grounded caption, run in parallel and merged into one verdict."""
    from .tagger import MISSING as TAGGERS_MISSING, installed as taggers_ready
    image = _images(image)[0]  # capture clipboard/screen once for every job
    t0 = time.time()
    out: dict = {"image": image, "errors": {}}
    tag_done = threading.Event()

    def do_tags():
        try:
            if not taggers_ready():
                out["errors"]["tags"] = TAGGERS_MISSING
            else:
                r = tags([image], fresh=fresh)["results"][0]
                out["rating"], out["characters"] = r["rating"], r["characters"]
                out["tags"] = [t["name"] for t in r["tags"][:40]]
        except Exception as e:
            out["errors"]["tags"] = str(e)
        finally:
            tag_done.set()

    def do_search():
        try:
            r = search(image, engines or IDENTIFY_ENGINES, fresh=fresh)
            out["best"] = r["best"]
            out["engines"] = {n: ("error" if e.get("error") else "skipped" if e.get("skipped")
                                  else f"{len(e.get('results') or [])} hits") for n, e in r["engines"].items()}
            lens = r["engines"].get("lens") or {}
            from .websearch import declined
            ov = str(lens.get("overview") or "")
            if ov and not declined(ov):
                out["web_overview"] = ov[:600]
            if lens.get("results"):
                out["web_matches"] = [x.get("title") for x in lens["results"][:5] if x.get("title")]
        except Exception as e:
            out["errors"]["search"] = str(e)

    def do_describe():
        tag_done.wait(120)  # grounding needs the tags; they are seconds away
        try:
            # tag grounding helps on anime/illustration art (named characters
            # are the tell) and hurts on photos and paintings (tag leakage)
            grounded = bool(out.get("characters"))
            r = describe([image], "describe", max_tokens=900, ground_tags=grounded, fresh=fresh)
            out["description"] = r["answer"]
            out["described_by"] = r.get("model")
            if r.get("refused"):
                out["errors"]["describe"] = "the local model declined"
        except Exception as e:
            out["errors"]["describe"] = str(e)

    jobs = [do_tags] + ([do_search] if web else []) + ([do_describe] if describe_image else [])
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        list(ex.map(lambda f: f(), jobs))
    out["seconds"] = round(time.time() - t0, 1)
    if not out["errors"]:
        out.pop("errors")
    out["text"] = format_identify(out)
    log(f"identify: {image} in {out['seconds']} s")
    return out


def format_identify(o: dict) -> str:
    lines = [f"IDENTIFY {Path(str(o['image'])).name} ({o['seconds']} s)"]
    if o.get("characters"):
        lines.append("CHARACTERS: " + ", ".join(f"{c['name']} ({c['score']:.2f})" for c in o["characters"]))
    if o.get("rating"):
        lines.append(f"RATING: {o['rating']}")
    best = o.get("best") or []
    if best:
        lines.append("SOURCE:")
        for b in best[:3]:
            sim = f" {b['similarity']:g}%" if b.get("similarity") is not None else ""
            desc = "; ".join(f"{k}: {b[k]}" for k in ("site", "title", "artist", "characters", "material", "episode",
                                                       "at") if b.get(k))
            lines.append(f"- [{b['confidence']}, {b['engine']}{sim}] {desc} {b.get('url', '')}".rstrip())
    elif "best" in o:
        lines.append("SOURCE: no confident web match (vision_search detail=full lists every lead)")
    if o.get("web_overview"):
        lines.append(f"GOOGLE LENS: {o['web_overview']}")
    elif o.get("web_matches"):
        lines.append("GOOGLE LENS MATCHES: " + " | ".join(o["web_matches"]))
    if o.get("description"):
        lines.append(f"DESCRIPTION: {o['description']}")
    if o.get("tags"):
        lines.append("TAGS: " + ", ".join(o["tags"]))
    for k, v in (o.get("errors") or {}).items():
        lines.append(f"[{k} unavailable: {v[:200]}]")
    return "\n".join(lines)


# --------------------------------------------------------------------- batch
def _list_images(folder: Path, recursive: bool) -> list[Path]:
    it = folder.rglob("*") if recursive else folder.glob("*")
    return sorted(p for p in it if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def _is_error_row(line: str, paths: set) -> bool:
    try:
        row = json.loads(line)
        return "error" in row and row["path"] in paths
    except (ValueError, KeyError, TypeError):
        return False


def batch(folder: str, *, ops=("tags", "caption"), out: str | None = None, recursive: bool = False,
          limit: int = 0, sidecar: str = "none", trigger: str = "", fresh: bool = False) -> dict:
    """Caption and/or tag a folder of images into JSONL (one line per image).
    Resumable: images already in the output file are skipped, so calling it
    again continues. limit caps how many new images this call handles.
    sidecar=tags|caption|both also writes <image>.txt next to each image
    (LoRA training convention); trigger is prepended to every sidecar."""
    from . import tagger
    tagger.KEEP_ALIVE = True  # one tagger load for the whole folder
    root = Path(os.path.expandvars(os.path.expanduser(folder))).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"folder not found: {folder}")
    ops = [o.strip() for o in (ops.split(",") if isinstance(ops, str) else ops) if o.strip()]
    bad = [o for o in ops if o not in ("tags", "caption", "describe")]
    if bad or not ops:
        raise ValueError(f"ops must be from tags, caption, describe (got {ops})")
    if sidecar not in ("none", "tags", "caption", "both"):
        raise ValueError("sidecar must be none, tags, caption or both")
    dest = Path(out).resolve() if out else root / "hermes-vision.jsonl"
    done, failed, lines = set(), set(), []
    if dest.exists():
        # "\n" only: splitlines() would also cut a row at the U+2028 a caption may hold
        lines = dest.read_text(encoding="utf-8").split("\n")
        if lines[-1] == "":
            lines.pop()
    for line in lines:
        try:
            old = json.loads(line)
            (failed if "error" in old else done).add(old["path"])
        except (ValueError, KeyError):
            pass
    files = _list_images(root, recursive)
    # untried images first, so a few broken files cannot use up every limit
    todo = sorted((p for p in files if str(p) not in done), key=lambda p: str(p) in failed)
    if limit:
        todo = todo[:limit]
    retry = failed & {str(p) for p in todo}
    if retry:  # drop the old error rows of the images about to run again, atomically
        keep = [line for line in lines if not _is_error_row(line, retry)]
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_text("".join(line + "\n" for line in keep), encoding="utf-8")
        os.replace(tmp, dest)
    t0, n_ok, errors = time.time(), 0, []
    with open(dest, "a", encoding="utf-8") as fh:
        for p in todo:
            row: dict = {"path": str(p), "file": p.name}
            try:
                if "tags" in ops:
                    r = tags([str(p)], fresh=fresh)["results"][0]
                    row.update(rating=r["rating"], characters=[c["name"] for c in r["characters"]],
                               tags=[t["name"] for t in r["tags"]])
                for mode in ("caption", "describe"):
                    if mode in ops:
                        d = describe([str(p)], mode, ground_tags=("tags" in ops), fresh=fresh)
                        row[mode] = d["answer"]
                        if d.get("refused"):
                            row["refused"] = True
                if sidecar != "none":
                    parts = [trigger.strip()] if trigger.strip() else []
                    if sidecar in ("tags", "both") and row.get("tags"):
                        parts.append(", ".join(t.replace("_", " ") for t in row.get("characters", []) + row["tags"]))
                    if sidecar in ("caption", "both") and (row.get("caption") or row.get("describe")):
                        parts.append(row.get("caption") or row.get("describe"))
                    p.with_suffix(".txt").write_text("\n".join(parts), encoding="utf-8")
                n_ok += 1
            except Exception as e:
                row["error"] = str(e)
                errors.append(f"{p.name}: {e}")
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
    left = len([p for p in files if str(p) not in done]) - len(todo)
    r = {"folder": str(root), "output": str(dest), "processed": len(todo), "ok": n_ok, "errors": errors[:20],
         "already_done": len(done), "retried": len(retry), "remaining": left, "total": len(files), "seconds": round(time.time() - t0, 1)}
    r["text"] = (f"BATCH {root.name}: {n_ok}/{len(todo)} done this call in {r['seconds']} s; "
                 f"{len(done) + len(todo)}/{len(files)} in {dest}" + (f"; {len(retry)} retried" if retry else "")
                 + (f"; {left} left - call again to continue" if left else "; folder complete")
                 + (f"\nerrors: {'; '.join(errors[:5])}" if errors else ""))
    return r
