"""Reverse image search across free, unfiltered engines, merged for an AI.

Engines (all free; only SauceNAO needs a key, from a free account):
  saucenao  Pixiv, boorus, E-Hentai, explicit included: artist, source, characters
  iqdb      Danbooru, Gelbooru, Konachan, Yande.re, Sankaku, e-shuushuu, Zerochan, Anime-Pictures
  ascii2d   Japanese illustration index: Pixiv / Twitter(X) / Fanbox originals
  tracemoe  anime screenshot -> anime, episode and timestamp
  yandex    pages carrying the image; strong on real photos, people and faces
  ehentai   E-Hentai similarity scan: doujin and CG sets (expunged included)
  lens      Google Lens (see lens.py): AI overview + visual matches

Stdlib only. ascii2d sits behind a Cloudflare check that rejects headless
browsers, so it runs in the system browser with its window parked off screen.
Every engine gets the image only when it is selected; nothing is cached.
"""
from __future__ import annotations

import base64
import ctypes
import html as _html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

from . import __version__
from .common import RUNTIME_DIR, FileLock, log

KEYS_PATH = RUNTIME_DIR / "keys.json"
ASCII2D_DIR = RUNTIME_DIR / "ascii2d"
TOOL_UA = f"HermesVisionForge/{__version__}"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/143.0.0.0 Safari/537.36")

ENGINES = ("saucenao", "iqdb", "ascii2d", "tracemoe", "yandex", "ehentai", "lens")
DEFAULT_ENGINES = ("saucenao", "iqdb", "ascii2d", "tracemoe", "yandex", "ehentai")
ENGINE_INFO = {
    "saucenao": "Pixiv, boorus, E-Hentai (explicit included): artist, source link, characters — free account key",
    "iqdb": "Danbooru, Gelbooru and other boorus (explicit included), with booru tags",
    "ascii2d": "Japanese illustrations: Pixiv / Twitter(X) / Fanbox originals and artist",
    "tracemoe": "anime screenshot -> anime title, episode, timestamp",
    "yandex": "web pages with the image; real photos, people and faces (filters far less than Google)",
    "ehentai": "E-Hentai similarity scan: doujin and CG sets",
    "lens": "Google Lens: AI overview + visual matches (filters explicit images)",
}


# ------------------------------------------------------------------- keys
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows DPAPI (CryptProtectData / CryptUnprotectData), current-user scope."""
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(dst)):  # UI_FORBIDDEN
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel32.LocalFree(dst.pbData)


def _read_keys() -> dict:
    try:
        raw = KEYS_PATH.read_bytes()
    except OSError:
        return {}
    try:
        if os.name == "nt" and not raw.lstrip().startswith(b"{"):
            raw = _dpapi(base64.b64decode(raw), protect=False)
        doc = json.loads(raw.decode("utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_keys(keys: dict) -> None:
    """Encrypted with DPAPI on Windows (only this Windows user can read it);
    elsewhere a 0600 file. Never in git (.runtime/ is ignored)."""
    KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(keys).encode("utf-8")
    if os.name == "nt":
        blob = base64.b64encode(_dpapi(blob, protect=True))
    tmp = KEYS_PATH.with_name(KEYS_PATH.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(blob)
    os.replace(tmp, KEYS_PATH)


def saucenao_key() -> str:
    """Env HERMES_VISION_SAUCENAO_KEY wins, else .runtime/keys.json (never in git)."""
    env = os.environ.get("HERMES_VISION_SAUCENAO_KEY", "").strip()
    if env:
        return env
    return str(_read_keys().get("saucenao") or "").strip()


def set_saucenao_key(key: str) -> None:
    keys = _read_keys()
    if key:
        keys["saucenao"] = key.strip()
    else:
        keys.pop("saucenao", None)
    _write_keys(keys)


# ------------------------------------------------------------------- http
def _multipart(fields: list, files: list) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields:
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, (fn, data, mt) in files:
        out += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\n'
                f"Content-Type: {mt}\r\n\r\n").encode() + data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


def _http(url: str, *, data: bytes | None = None, headers: dict | None = None, ua: str = BROWSER_UA,
          timeout: float = 60) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": ua, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.geturl(), r.read()


def _ext(mime: str) -> str:
    return {"image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/bmp": "bmp"}.get(mime, "jpg")


def _strip_tracking(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not k.startswith("utm_")]
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), p.fragment))


def _abs(url: str) -> str:
    return "https:" + url if url.startswith("//") else url


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)


def _text(fragment: str) -> str:
    p = _Text()
    p.feed(fragment)
    return re.sub(r"\s+", " ", "".join(p.parts)).strip()


# --------------------------------------------------------------- saucenao
SAUCENAO_URL = "https://saucenao.com/search.php"


def _sauce_index(name: str) -> str:
    """'Index #5: Pixiv Images - 116754148_p0.jpg' -> 'Pixiv Images'."""
    name = re.sub(r"^Index #\d+:\s*", "", name.strip())
    return name.rsplit(" - ", 1)[0].strip() if " - " in name else name


def parse_saucenao(doc: dict, min_similarity: float = 50.0) -> dict:
    hdr = doc.get("header") or {}
    out = []
    for r in doc.get("results") or []:
        h, d = r.get("header") or {}, r.get("data") or {}
        try:
            sim = float(h.get("similarity") or 0)
        except ValueError:
            sim = 0.0
        if sim < min_similarity:
            continue
        creator = d.get("creator")
        if isinstance(creator, list):
            creator = ", ".join(map(str, creator))
        artist = d.get("member_name") or d.get("author_name") or creator or d.get("artist") or ""
        urls = [u for u in (d.get("ext_urls") or []) if u]
        src = d.get("source") or ""
        item = {"title": d.get("title") or d.get("eng_name") or d.get("jp_name") or d.get("material") or "",
                "url": urls[0] if urls else (src if str(src).startswith("http") else ""),
                "similarity": sim, "site": _sauce_index(h.get("index_name") or ""),
                "artist": str(artist), "characters": str(d.get("characters") or ""),
                "material": str(d.get("material") or ""), "source": str(src), "more_urls": urls[1:]}
        for k in ("part", "est_time", "year"):
            if d.get(k):
                item[k] = str(d[k])
        out.append(item)
    note = ""
    if hdr.get("short_remaining") is not None:
        note = f"quota left: {hdr.get('short_remaining')} (30 s), {hdr.get('long_remaining')} (24 h)"
    return {"results": out, "note": note}


def search_saucenao(data: bytes, mime: str, *, timeout: float = 60, min_similarity: float = 50.0) -> dict:
    key = saucenao_key()
    if not key:
        return {"skipped": "no SauceNAO key — make a free account at saucenao.com (Account > api), then run: "
                           "python hermes_vision.py saucenao-key"}
    q = urllib.parse.urlencode({"output_type": 2, "numres": 16, "db": 999, "dedupe": 2, "hide": 0, "api_key": key})
    body, ct = _multipart([], [("file", (f"image.{_ext(mime)}", data, mime))])
    try:
        _, _, raw = _http(f"{SAUCENAO_URL}?{q}", data=body, headers={"Content-Type": ct}, ua=TOOL_UA,
                          timeout=timeout)
    except urllib.error.HTTPError as e:
        msg = {403: "key rejected", 429: "rate limit reached (free: short and daily quota)"}.get(e.code, "")
        raise RuntimeError(f"SauceNAO HTTP {e.code} {msg}".strip()) from None
    doc = json.loads(raw.decode("utf-8", "replace"))
    status = (doc.get("header") or {}).get("status", 0)
    if status and status < 0:
        raise RuntimeError(f"SauceNAO: {(doc.get('header') or {}).get('message') or status}")
    return parse_saucenao(doc, min_similarity)


# ------------------------------------------------------------------- iqdb
IQDB_URL = "https://iqdb.org/"


def parse_iqdb(page: str) -> dict:
    out = []
    for tbl in re.findall(r"<table>(.*?)</table>", page, re.S):
        th = re.search(r"<th>(.*?)</th>", tbl, re.S)
        kind = _text(th.group(1)) if th else ""
        if kind not in ("Best match", "Additional match", "Possible match"):
            continue
        link = re.search(r'<td class=.image.><a href="([^"]+)"', tbl)
        alt = re.search(r'<img[^>]+alt="([^"]*)"', tbl)
        sim = re.search(r"(\d+)% similarity", tbl)
        rows = [_text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tbl, re.S)]
        info = _html.unescape(alt.group(1)) if alt else ""
        rating = re.search(r"Rating: (\w)", info)
        tags = info.split("Tags:", 1)[1].strip() if "Tags:" in info else ""
        others = [_abs(u) for u in re.findall(r'<span class="el">\s*<a href="([^"]+)"', tbl)]
        item = {"title": "", "match": kind, "url": _abs(link.group(1)) if link else "",
                "similarity": float(sim.group(1)) if sim else 0.0,
                "site": rows[1].split(" ")[0] if len(rows) > 1 else "",
                "size": next((r for r in rows if re.match(r"^\d+×\d+", r)), ""),
                "rating": {"s": "safe", "g": "general", "q": "questionable", "e": "explicit"}.get(
                    rating.group(1) if rating else "", rating.group(1) if rating else ""),
                "tags": tags, "more_urls": others}
        out.append(item)
    note = "no relevant match" if "No relevant matches" in page and not out else ""
    return {"results": out, "note": note}


def search_iqdb(data: bytes, mime: str, *, timeout: float = 60) -> dict:
    body, ct = _multipart([("MAX_FILE_SIZE", "8388608")], [("file", (f"image.{_ext(mime)}", data, mime))])
    _, _, raw = _http(IQDB_URL, data=body, headers={"Content-Type": ct}, timeout=timeout)
    r = parse_iqdb(raw.decode("utf-8", "replace"))
    r["results"] = [x for x in r["results"] if x["match"] != "Possible match" or x["similarity"] >= 80]
    return r


# --------------------------------------------------------------- tracemoe
TRACEMOE_URL = "https://api.trace.moe/search?anilistInfo&cutBorders"


def _clock(sec) -> str:
    try:
        s = int(float(sec))
    except (TypeError, ValueError):
        return ""
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def parse_tracemoe(doc: dict, min_similarity: float = 0.80) -> dict:
    out = []
    for r in doc.get("result") or []:
        sim = float(r.get("similarity") or 0)
        if sim < min_similarity:
            continue
        al = r.get("anilist") or {}
        t = al.get("title") if isinstance(al, dict) else {}
        t = t or {}
        title = t.get("english") or t.get("romaji") or t.get("native") or r.get("filename") or ""
        aid = al.get("id") if isinstance(al, dict) else al
        out.append({"title": title, "native": t.get("native") or "", "romaji": t.get("romaji") or "",
                    "episode": str(r.get("episode") or ""), "at": _clock(r.get("at") or r.get("from")),
                    "similarity": round(sim * 100, 1),
                    "adult": bool(al.get("isAdult")) if isinstance(al, dict) else False,
                    "url": f"https://anilist.co/anime/{aid}" if aid else "", "preview": r.get("video") or ""})
    note = ("no anime frame match (trace.moe matches screenshots of anime episodes, not illustrations)"
            if not out else "")
    if out and float(out[0]["similarity"]) < 90:
        note = "similarity under 90% — likely not a match"
    return {"results": out, "note": note}


def search_tracemoe(data: bytes, mime: str, *, timeout: float = 60) -> dict:
    try:
        _, _, raw = _http(TRACEMOE_URL, data=data, headers={"Content-Type": mime}, ua=TOOL_UA, timeout=timeout)
    except urllib.error.HTTPError as e:
        msg = {402: "concurrency/quota limit", 429: "rate limited"}.get(e.code, "")
        raise RuntimeError(f"trace.moe HTTP {e.code} {msg}".strip()) from None
    doc = json.loads(raw.decode("utf-8", "replace"))
    if doc.get("error"):
        raise RuntimeError(f"trace.moe: {doc['error']}")
    return parse_tracemoe(doc)


# ----------------------------------------------------------------- yandex
YANDEX_URL = "https://yandex.com/images/search?rpt=imageview&cbir_page=sites"


def parse_yandex(page: str) -> dict:
    sites, tags = [], []

    def walk(o):
        if isinstance(o, dict):
            cs = o.get("cbirSites")
            if isinstance(cs, dict) and isinstance(cs.get("sites"), list):
                sites.extend(cs["sites"])
            ct = o.get("cbirTags")
            if isinstance(ct, dict) and isinstance(ct.get("tags"), list):
                tags.extend(t.get("text") for t in ct["tags"] if isinstance(t, dict) and t.get("text"))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for m in re.finditer(r'data-state="([^"]{100,})"', page):
        try:
            walk(json.loads(_html.unescape(m.group(1))))
        except ValueError:
            continue
    out, seen = [], set()
    for s in sites:
        url = _strip_tracking(str(s.get("url") or ""))
        if not url or url in seen:
            continue
        seen.add(url)
        oi = s.get("originalImage") if isinstance(s.get("originalImage"), dict) else {}
        out.append({"title": _html.unescape(str(s.get("title") or "")).strip(),
                    "url": url, "site": str(s.get("domain") or ""),
                    "description": _html.unescape(str(s.get("description") or "")).strip(),
                    "size": f"{oi.get('width')}x{oi.get('height')}" if oi.get("width") else ""})
    blocked = "showcaptcha" in page or "SmartCaptcha" in page
    note = "Yandex asked for a captcha — retry later" if blocked and not out else ""
    return {"results": out, "tags": list(dict.fromkeys(tags)), "note": note}


def search_yandex(data: bytes, mime: str, *, timeout: float = 60) -> dict:
    body, ct = _multipart([("prg", "1")], [("upfile", (f"image.{_ext(mime)}", data, mime))])
    _, url, raw = _http(YANDEX_URL, data=body, headers={"Content-Type": ct}, timeout=timeout)
    r = parse_yandex(raw.decode("utf-8", "replace"))
    if "showcaptcha" in url and not r["results"]:
        r["note"] = "Yandex asked for a captcha — retry later"
    return r


# ---------------------------------------------------------------- ehentai
EHENTAI_URL = "https://upld.e-hentai.org/image_lookup.php"


def parse_ehentai(page: str) -> dict:
    out, seen = [], set()
    for m in re.finditer(r'<a href="(https://e[-x]hentai\.org/g/\d+/[0-9a-f]+/)"[^>]*>(.*?)</a>', page, re.S):
        url, inner = m.group(1), m.group(2)
        title = _text(inner)
        if url in seen or not title:
            continue
        seen.add(url)
        out.append({"title": title, "url": url})
    for item in out:  # category / date / pages sit in the same table row
        i = page.find(item["url"])
        row = page[max(0, page.rfind("<tr", 0, i)):page.find("</tr>", i) + 5]
        cat = re.search(r'class="cn ct\d"[^>]*>([^<]+)<', row) or re.search(r'class="cs ct\d"[^>]*>([^<]+)<', row)
        date = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", row)
        pages = re.search(r">(\d+) pages<", row)
        if cat:
            item["category"] = cat.group(1)
        if date:
            item["posted"] = date.group(1)
        if pages:
            item["pages"] = pages.group(1)
    note = ""
    if "No hits found" in page or "No unfiltered results" in page:
        note = "no gallery contains this image"
    if "Similarity Scan was disabled" in page:
        note = ("E-Hentai answered with an exact-file search only (its similarity scan was off for this "
                "search) — finds galleries holding this exact file")
    return {"results": out, "note": note}


def search_ehentai(data: bytes, mime: str, *, timeout: float = 90) -> dict:
    body, ct = _multipart([("f_sfile", "File Search"), ("fs_similar", "on"), ("fs_exp", "on")],
                          [("sfile", (f"image.{_ext(mime)}", data, mime))])
    page = ""
    for attempt in range(3):
        _, _, raw = _http(EHENTAI_URL, data=body, headers={"Content-Type": ct}, timeout=timeout)
        page = raw.decode("utf-8", "replace")
        if "wait a bit longer between each file search" not in page:
            break
        time.sleep(8 * (attempt + 1))  # E-Hentai's per-IP spacing between file searches
    else:
        raise RuntimeError("E-Hentai rate limit: wait a few seconds between file searches")
    return parse_ehentai(page)


# ---------------------------------------------------------------- ascii2d
ASCII2D_HOME = "https://ascii2d.net/"
_ASCII2D_JS = r"""(() => [...document.querySelectorAll('.item-box')].map(b => {
  const d = b.querySelector('.detail-box'); if (!d) return null;
  const links = [...d.querySelectorAll('h6 a, .external a, a')].map(a => [a.textContent.trim(), a.href]);
  const site = (d.querySelector('h6 small') || d.querySelector('small') || {}).textContent || '';
  const ext = (d.querySelector('.external') || {}).textContent || '';
  const info = (b.querySelector('.info-box small') || {}).textContent || '';
  return {links, site: site.trim(), external: ext.trim(), info: info.trim()};
}).filter(Boolean))()"""


def parse_ascii2d_items(items: list) -> list:
    out = []
    for it in items or []:
        links = [(t, u) for t, u in it.get("links") or [] if u and "ascii2d.net" not in u]
        if not links and not it.get("external"):
            continue
        work = links[0] if links else ("", "")
        artist = links[1] if len(links) > 1 else ("", "")
        out.append({"title": work[0] or it.get("external", ""), "url": work[1], "artist": artist[0],
                    "artist_url": artist[1], "site": it.get("site", ""), "size": it.get("info", "")})
    return out


def search_ascii2d(data: bytes, mime: str, *, timeout: float = 90) -> dict:
    from .cdp import Browser
    from .lens import find_browser
    exe = find_browser()
    if not exe:
        raise RuntimeError("no Chromium browser (Edge/Chrome/Brave) for ascii2d")
    ASCII2D_DIR.mkdir(parents=True, exist_ok=True)
    img = ASCII2D_DIR / f"query-{os.getpid()}-{int(time.time() * 1000)}.{_ext(mime)}"
    img.write_bytes(data)
    out: dict = {"results": [], "bovw": []}
    try:
        with FileLock(RUNTIME_DIR / "ascii2d.lock", timeout=timeout + 60):
            # Cloudflare rejects headless browsers here: run a real window, off screen.
            b = Browser(exe, ASCII2D_DIR / "profile", headless=False)
            try:
                b.open(ASCII2D_HOME)
                if not b.wait_for("!!document.querySelector('input#file-form')",
                                  timeout * 0.4):
                    raise RuntimeError("ascii2d did not get past its Cloudflare check")
                doc = b.call("DOM.getDocument", depth=1)
                node = b.call("DOM.querySelector", nodeId=doc["root"]["nodeId"],
                              selector="input#file-form")
                b.call("DOM.setFileInputFiles", files=[str(img)], nodeId=node["nodeId"])
                b.eval("document.querySelector('form#file_upload').submit()")
                if not b.wait_for("location.pathname.startsWith('/search/color/') && "
                                  "document.querySelectorAll('.item-box').length > 0", timeout * 0.4):
                    raise RuntimeError("ascii2d returned no result page")
                out["results"] = parse_ascii2d_items(b.eval(_ASCII2D_JS))
                bovw = b.eval("location.href.replace('/search/color/', '/search/bovw/')")
                b.call("Page.navigate", url=bovw)
                time.sleep(1.0)
                if b.wait_for("location.pathname.startsWith('/search/bovw/') && "
                              "document.readyState === 'complete' && "
                              "document.querySelectorAll('.item-box').length > 0", timeout * 0.3):
                    out["bovw"] = parse_ascii2d_items(b.eval(_ASCII2D_JS))
            finally:
                b.close()
    finally:
        img.unlink(missing_ok=True)
    # first box of each page is the query image itself (no links): already dropped
    return {"results": out["results"][:10], "feature_results": out["bovw"][:10],
            "note": "color search first, then feature (bovw) search; ascii2d has no similarity score"}


# ------------------------------------------------------------------- lens
def search_lens(data: bytes, mime: str, *, timeout: float = 120) -> dict:
    from .lens import lens_search
    uri = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
    r = lens_search(uri, timeout=timeout)
    ov = r.get("overview") or []
    return {"overview": " ".join(ov) if isinstance(ov, list) else str(ov),
            "results": [{"title": str(m)} for m in (r.get("visual_matches") or [])[:15]],
            "note": f"Google blocked the request: {r['blocked']}" if r.get("blocked") else ""}


def declined(text: str) -> bool:
    return bool(re.match(r"^\s*(i can.?t|i cannot|i'm not able|i am not able|sorry)", text or "", re.I))


SEARCHERS = {"saucenao": search_saucenao, "iqdb": search_iqdb, "ascii2d": search_ascii2d,
             "tracemoe": search_tracemoe, "yandex": search_yandex, "ehentai": search_ehentai,
             "lens": search_lens}


# ------------------------------------------------------------------ driver
def parse_engines(spec) -> list[str]:
    if not spec:
        return list(DEFAULT_ENGINES)
    names = spec if isinstance(spec, (list, tuple)) else re.split(r"[,\s]+", str(spec))
    names = [n.strip().lower().replace(".", "").replace("-", "").replace("_", "") for n in names if n.strip()]
    if "all" in names:
        return list(ENGINES)
    alias = {"trace": "tracemoe", "sauce": "saucenao", "eh": "ehentai", "exhentai": "ehentai",
             "google": "lens", "googlelens": "lens"}
    out = []
    for n in names:
        n = alias.get(n, n)
        if n not in ENGINES:
            raise ValueError(f"unknown engine {n!r}; choose from {', '.join(ENGINES)} or all")
        if n not in out:
            out.append(n)
    return out


def reverse_search(image: str, engines=None, *, timeout: float = 120, detail: str = "brief",
                   fresh: bool = False) -> dict:
    """Run the selected engines in parallel; one failing engine never sinks the rest.
    Answers are cached per image + engine for 3 days (fresh=True bypasses)."""
    from . import cache
    from .vision import load_image
    names = parse_engines(engines)
    uri, label = load_image(image)
    digest = cache.image_digest(uri)
    head, _, b64 = uri.partition(",")
    data, mime = base64.b64decode(b64), head[5:].split(";")[0]
    t0 = time.time()
    res, todo = {}, []
    for n in names:
        hit = None if fresh else cache.get("search", digest, {"engine": n})
        if hit is not None:
            res[n] = hit
        else:
            todo.append(n)

    def one(name):
        s = time.time()
        r: dict
        try:
            r = SEARCHERS[name](data, mime, timeout=timeout)
        except Exception as e:  # network, layout change, rate limit
            r = {"error": str(e)}
        r["seconds"] = round(time.time() - s, 1)
        if not r.get("error") and not r.get("skipped"):
            cache.put("search", digest, {"engine": name}, r)
        return name, r

    if todo:
        with ThreadPoolExecutor(max_workers=len(todo)) as ex:
            res.update(dict(ex.map(one, todo)))
    out = {"image": label, "engines": {n: res[n] for n in names}, "seconds": round(time.time() - t0, 1)}
    out["best"] = best_matches(out)
    out["text"] = format_search(out, brief=(detail != "full"))
    log(f"search: {label} -> " + ", ".join(
        f"{n}:{'err' if r.get('error') else 'skip' if r.get('skipped') else len(r.get('results') or [])}"
        + ("(c)" if r.get("cached") else "") for n, r in out["engines"].items()) + f" in {out['seconds']} s")
    return out


_SURE = {"saucenao": 85.0, "iqdb": 88.0}


def best_matches(out: dict, limit: int = 5) -> list[dict]:
    """The few results worth acting on, strongest first, with a confidence
    word: high (scored engine over its sure line, or trace.moe >= 90%),
    medium (scored but lower, or ascii2d's first hit agreeing with another
    engine on artist/title), low (everything else is left out)."""
    picks = []
    eng = out.get("engines") or {}
    seen_text = " ".join(json.dumps(r.get("results") or [], ensure_ascii=False).lower()
                         for n, r in eng.items() if n != "ascii2d")
    for n, r in eng.items():
        for i, x in enumerate((r.get("results") or [])[:5]):
            sim = x.get("similarity")
            conf = None
            if n in _SURE and sim is not None:
                conf = "high" if sim >= _SURE[n] else "medium" if sim >= 70 else None
            elif n == "tracemoe" and sim is not None:
                conf = "high" if sim >= 90 else "medium" if sim >= 85 else None
            elif n == "ascii2d" and i < 3:
                who = str(x.get("artist") or "").lower()
                conf = "medium" if who and who in seen_text else None
            if conf:
                keep = {k: x[k] for k in ("url", "site", "title", "artist", "characters", "material", "episode",
                                          "at", "rating", "source") if x.get(k)}
                picks.append(dict(keep, engine=n, similarity=sim, confidence=conf))
    picks.sort(key=lambda p: (p["confidence"] != "high", -(p.get("similarity") or 0)))
    dedup, urls = [], set()
    for p in picks:
        if p.get("url") in urls:
            continue
        urls.add(p.get("url"))
        dedup.append(p)
    return dedup[:limit]


def _line(n: str, x: dict, brief: bool = False) -> str:
    bits = []
    if x.get("similarity"):
        bits.append(f"{x['similarity']:g}%")
    if x.get("site"):
        bits.append(x["site"])
    head = " | ".join(bits)
    title = x.get("title") or ""
    s = f"- [{head}] {title}".rstrip() if head else f"- {title}"
    for k, lbl in (("artist", "artist"), ("characters", "characters"), ("material", "from"),
                   ("episode", "episode"), ("at", "at"), ("rating", "rating"), ("category", "category"),
                   ("pages", "pages"), ("part", "part"), ("est_time", "time")):
        if x.get(k):
            s += f"; {lbl}: {x[k]}"
    if x.get("url"):
        s += f"\n  {x['url']}"
    if x.get("source") and x.get("source") != x.get("url") and str(x["source"]).startswith("http"):
        s += f"\n  source: {x['source']}"
    if x.get("artist_url") and not brief:
        s += f"\n  artist page: {x['artist_url']}"
    if n == "iqdb" and x.get("tags"):
        s += f"\n  tags: {x['tags'][:160 if brief else 600]}"
    if n == "yandex" and x.get("description") and not brief:
        s += f"\n  {x['description'][:200]}"
    return s


def format_search(out: dict, per_engine: int = 8, brief: bool = False) -> str:
    """brief (default for AI callers): best matches first, then at most 3
    lines per engine that found something, and one line for the rest."""
    lines = [f"REVERSE IMAGE SEARCH for {out['image']} ({out['seconds']} s)."]
    best = out.get("best") if "best" in out else best_matches(out)
    if best:
        lines.append("BEST MATCHES (confidence from similarity and cross-engine agreement):")
        for b in best:
            sim = f" {b['similarity']:g}%" if b.get("similarity") is not None else ""
            desc = "; ".join(f"{k}: {b[k]}" for k in ("site", "title", "artist", "characters", "material", "episode",
                                                       "at") if b.get(k))
            lines.append(f"- [{b['confidence']}, {b['engine']}{sim}] {desc}\n  {b.get('url', '')}")
    elif brief:
        lines.append("No confident match: nothing scored high enough. Engine hits below are leads only.")
    if not brief:
        lines.append("Higher similarity = more certain; a match on several engines is near-certain. "
                     "Results come from public web indexes.")
    quiet = []
    n_per = 3 if brief else per_engine
    for n, r in out["engines"].items():
        tag = " (cached)" if r.get("cached") else ""
        if r.get("skipped"):
            quiet.append(f"{n}: skipped ({r['skipped']})" if not brief else f"{n}: skipped")
            continue
        if r.get("error"):
            quiet.append(f"{n}: error ({r['error'][:160]})")
            continue
        res = r.get("results") or []
        if not res and not r.get("feature_results") and not r.get("overview"):
            quiet.append(f"{n}: no match" + (f" ({r['note']})" if r.get("note") and not brief else ""))
            continue
        lines.append(f"\n## {n}{tag}" + ("" if brief else f" — {ENGINE_INFO[n]}"))
        if r.get("overview"):
            ov = r["overview"]
            if declined(ov):
                ov = "(Google declined to describe this image; its visual matches below still apply)"
            lines.append(f"AI overview: {ov[:400 if brief else 1200]}")
        if r.get("tags") and not brief:
            lines.append(f"Yandex image tags: {', '.join(r['tags'][:15])}")
        shown, urls = [], set()
        for x in res:  # engines repeat a post (ascii2d colour + feature hits): one line per URL
            if x.get("url") and x["url"] in urls:
                continue
            urls.add(x.get("url"))
            shown.append(x)
        lines += [_line(n, x, brief) for x in shown[:n_per]]
        if r.get("feature_results") and not brief:
            lines.append("feature search (bovw):")
            lines += [_line(n, x) for x in r["feature_results"][:5]]
        if r.get("note") and res and not brief:
            lines.append(f"note: {r['note']}")
    if quiet:
        lines.append("\n" + "; ".join(quiet))
    return "\n".join(lines)
