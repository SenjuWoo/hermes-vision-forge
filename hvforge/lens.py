"""Google Lens web identification through a headless Chromium browser.

The local model describes what is in an image; Lens names it: the landmark,
artwork, product, character, species, game or person, the pages the image
appears on, and Google's AI overview of it. Free, no API key, no extra
packages: the image is posted to lens.google.com from the machine's own
Edge/Chrome/Brave running headless with a private profile under .runtime/,
and the rendered results page is read back as text.

Unlike the local tools, this one sends the image to Google.
"""
from __future__ import annotations

import base64
import html as _html
import os
import re
import shutil
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path

from .common import RUNTIME_DIR, FileLock, log

LENS_DIR = RUNTIME_DIR / "lens"
LENS_LOCK = RUNTIME_DIR / "lens.lock"
UPLOAD_URL = "https://lens.google.com/v3/upload?hl={hl}&re=df&ep=subb"

_PF = os.environ.get("ProgramFiles", r"C:\Program Files")
_PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
_LAD = os.environ.get("LOCALAPPDATA", "")
BROWSER_CANDIDATES = [
    Path(_PF86) / "Microsoft/Edge/Application/msedge.exe",
    Path(_PF) / "Microsoft/Edge/Application/msedge.exe",
    Path(_PF) / "Google/Chrome/Application/chrome.exe",
    Path(_PF86) / "Google/Chrome/Application/chrome.exe",
    Path(_LAD) / "Google/Chrome/Application/chrome.exe",
    Path(_PF) / "BraveSoftware/Brave-Browser/Application/brave.exe",
    Path(_LAD) / "BraveSoftware/Brave-Browser/Application/brave.exe",
    Path(_LAD) / "Chromium/Application/chrome.exe",
]
_PATH_NAMES = ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium", "chromium-browser", "brave")


def find_browser() -> str | None:
    """HERMES_VISION_BROWSER wins, then the usual install paths, then PATH."""
    env = os.environ.get("HERMES_VISION_BROWSER", "").strip().strip('"')
    if env:
        return env if Path(env).is_file() or shutil.which(env) else None
    for p in BROWSER_CANDIDATES:
        if str(p) and p.is_file():
            return str(p)
    for n in _PATH_NAMES:
        w = shutil.which(n)
        if w:
            return w
    return None


# ------------------------------------------------------------ page -> lines
_BLOCK = {"address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset", "figcaption",
          "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav",
          "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul", "cite", "g-section-with-header"}
_SKIP = {"script", "style", "noscript", "template", "svg", "head"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Text(HTMLParser):
    """Rendered DOM -> text lines. Block tags break lines; aria-hidden
    subtrees (Google's citation chips) and scripts are dropped; each line
    remembers the link (<a>) it sits in so result cards stay together."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.links: list[int | None] = []
        self.cur: list[str] = []
        self.stack: list[tuple[str, bool, int | None]] = []  # (tag, hidden, link id)
        self.n_links = 0

    def _hidden(self) -> bool:
        return bool(self.stack) and self.stack[-1][1]

    def _link(self) -> int | None:
        return self.stack[-1][2] if self.stack else None

    def _flush(self):
        s = re.sub(r"\s+", " ", "".join(self.cur).replace("\u2060", "").replace("\xa0", " ")).strip()
        if s:
            self.lines.append(s)
            self.links.append(self._cur_link)
        self.cur = []

    _cur_link: int | None = None

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCK:
            self._flush()
        if tag in _VOID:
            return
        a = dict(attrs)
        hidden = self._hidden() or tag in _SKIP or a.get("aria-hidden") == "true"
        link = self._link()
        if tag == "a" and link is None:
            self.n_links += 1
            link = self.n_links
        self.stack.append((tag, hidden, link))

    def handle_startendtag(self, tag, attrs):
        if tag in _BLOCK:
            self._flush()

    def handle_endtag(self, tag):
        if tag in _BLOCK:
            self._flush()
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break

    def handle_data(self, data):
        if self._hidden():
            return
        if not self.cur:
            self._cur_link = self._link()
        self.cur.append(data)


def page_items(dom: str) -> tuple[list[str], list[int | None]]:
    """(lines, link id per line)."""
    p = _Text()
    p.feed(dom)
    p.close()
    p._flush()
    return p.lines, p.links


def page_lines(dom: str) -> list[str]:
    return page_items(dom)[0]


# ------------------------------------------------------------ lines -> result
_OVERVIEW_START = re.compile(r"^(AI Mode reply for \d+ images?|AI Overview)$", re.I)
_OVERVIEW_END = ("AI can make mistakes", "What would you like", "Are you looking for", "Copied to clipboard",
                 "Dive deeper in AI Mode", "About this response")
_NOISE = re.compile(r"^(AI Overview|AI Mode Conversation|AI Mode replied:?|Thinking.*|Searching|Quick Facts|"
                    r"Ask about|Send|Read more|See more|Show more|Copy|Share|More|Feedback|\(\d+\))$", re.I)
_CHIP = re.compile(r"^\S.{0,60} \+\d+$")  # citation chip: "Wikipedia +2"
_VM_END = ("See more", "Web results", "Footer Links", "Page navigation", "People also search for", "Related searches")
_WEB_END = ("Footer Links", "Page navigation", "Related searches", "People also search for", "More results")
_TERMINAL = (".", "!", "?", ":", ";")


def _cut(lines: list[str], start: int, ends: tuple[str, ...]) -> int:
    """Index of the first line at/after start that begins with an end marker."""
    for k in range(start, len(lines)):
        if lines[k].startswith(ends):
            return k
    return len(lines)


def parse_results(lines: list[str], links: list | None = None) -> dict:
    """Lens results page text -> overview / visual matches / web results.

    `links` (one id per line, None outside links) keeps a result card's lines
    together and tells the AI overview's prose from its source cards."""
    links = links if links is not None else [None] * len(lines)
    blocked = next((s for s in lines[:80] if re.search(r"unusual traffic|not a robot|Before you continue to Google",
                                                      s, re.I)), None)
    overview: list[str] = []
    for i, s in enumerate(lines):
        if not _OVERVIEW_START.match(s):
            continue
        keep: list[str] = []
        for k in range(i + 1, _cut(lines, i + 1, _OVERVIEW_END)):
            b = lines[k]
            if _NOISE.match(b) or _CHIP.match(b):
                continue
            # a sentence cut mid-way: "Housed in the" + linked "Uffizi Galleries" + "."
            open_sentence = bool(keep) and re.search(r"[a-z,]$", keep[-1]) and len(keep[-1].split()) >= 3
            if open_sentence and (links[k] is not None or len(b) < 60 or b[:1] in ".,;:)"):
                keep[-1] += ("" if b[:1] in ".,;:)" else " ") + b
            elif links[k] is None and b not in keep and (len(b) >= 25 or (b.endswith(_TERMINAL) and len(b) >= 8)
                                                            or (re.search(r"[a-z,]$", b) and len(b.split()) >= 3)):
                keep.append(b)  # prose; linked lines here are source cards, short ones prices/labels
        keep = [x for x in keep if len(x) > 2]
        if keep:
            overview = keep
            break
    # "Visual matches" is also a tab label near the top; the result block is the
    # occurrence followed by linked result cards.
    visual: list[str] = []
    for i in reversed(range(len(lines))):  # the results heading comes after the tab label
        s = lines[i]
        if s != "Visual matches" or i + 1 >= len(lines) or links[i + 1] is None and (
                i + 2 >= len(lines) or links[i + 2] is None):
            continue
        cur_id, pending, item = None, [], []
        for k in range(i + 1, _cut(lines, i + 1, _VM_END)):
            if links[k] is None:
                pending.append(lines[k])  # e.g. a product price shown above its card
                continue
            line = lines[k].strip("· ").strip()
            if not line:
                continue
            if links[k] != cur_id:
                if item:
                    visual.append(" — ".join(item))
                cur_id, item, pending = links[k], pending + [line], []
            else:
                item.append(line)
        if item:
            visual.append(" — ".join(item))
        if visual:
            break
    seen: set = set()
    visual = [v for v in visual if not (v in seen or seen.add(v))]
    web: list[str] = []
    for i, s in enumerate(lines):
        if s == "Web results":
            # each result renders its site/URL pair twice; drop the repeat
            for k in range(i + 1, _cut(lines, i + 1, _WEB_END)):
                s2 = re.sub(r"\s*Read more$", "", lines[k]).strip()
                if s2 and s2 not in web[-2:]:
                    web.append(s2)
            web = web[:60]
            break
    if not overview and not visual and not web:
        main = [s for s in lines if len(s) > 2]
        return {"overview": [], "visual_matches": [], "web_results": [], "fallback_text": main[:120],
                "blocked": blocked}
    return {"overview": overview, "visual_matches": visual, "web_results": web, "blocked": blocked}


def format_results(r: dict, max_matches: int = 25) -> str:
    out = ["Google Lens (web search — the image was sent to Google)"]
    if r.get("blocked"):
        out.append(f"WARNING: Google answered with a block page: {r['blocked']}")
    if r.get("overview"):
        out.append("\nIDENTIFICATION (Google AI overview):")
        out.extend(r["overview"])
    if r.get("visual_matches"):
        out.append(f"\nVISUAL MATCHES ({min(len(r['visual_matches']), max_matches)} of {len(r['visual_matches'])}):")
        out.extend(f"- {v}" for v in r["visual_matches"][:max_matches])
    if r.get("web_results"):
        out.append("\nWEB RESULTS:")
        out.extend(r["web_results"])
    if r.get("fallback_text"):
        out.append("\nPAGE TEXT (results layout not recognised):")
        out.extend(r["fallback_text"])
    if len(out) == 1:
        out.append("No results came back.")
    return "\n".join(out)


# ------------------------------------------------------------------ search
_UPLOAD_PAGE = """<!doctype html><html><body>
<form id="f" method="POST" enctype="multipart/form-data" action="{action}">
<input type="file" name="encoded_image" id="i"></form>
<script>
const b = atob("{b64}"); const a = new Uint8Array(b.length);
for (let k = 0; k < b.length; k++) a[k] = b.charCodeAt(k);
const dt = new DataTransfer(); dt.items.add(new File([a], "{name}", {{type: "{mime}"}}));
document.getElementById("i").files = dt.files; document.getElementById("f").submit();
</script></body></html>"""


def _decode(uri: str) -> tuple[bytes, str]:
    head, _, data = uri.partition(",")
    return base64.b64decode(data), head[5:].split(";")[0]


def run_browser(browser: str, page: Path, profile: Path, budget_ms: int, timeout: float) -> str:
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           "--disable-extensions", "--mute-audio", "--lang=en-US", f"--user-data-dir={profile}",
           f"--virtual-time-budget={budget_ms}", "--dump-dom", page.as_uri()]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
    return r.stdout.decode("utf-8", "replace")


def lens_search(image: str, *, hl: str = "en", budget_ms: int = 15000, timeout: float = 120,
                browser: str | None = None) -> dict:
    """Upload one image (path, URL or data URI) to Google Lens; return parsed results."""
    from .vision import load_image
    browser = browser or find_browser()
    if not browser:
        raise RuntimeError("no Chromium browser found for Google Lens (Edge, Chrome, Brave or Chromium); "
                           "set HERMES_VISION_BROWSER to its .exe")
    uri, label = load_image(image)
    data, mime = _decode(uri)
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/bmp": "bmp",
           "image/webp": "webp"}.get(mime, "jpg")
    LENS_DIR.mkdir(parents=True, exist_ok=True)
    page = LENS_DIR / f"upload-{os.getpid()}-{int(time.time() * 1000)}.html"
    page.write_text(_UPLOAD_PAGE.format(action=_html.escape(UPLOAD_URL.format(hl=re.sub(r"[^A-Za-z-]", "", hl) or "en")),
                                        b64=base64.b64encode(data).decode("ascii"), name=f"image.{ext}",
                                        mime=mime), encoding="utf-8")
    t0 = time.time()
    try:
        # one headless browser per profile at a time
        with FileLock(LENS_LOCK, timeout=timeout + 30):
            dom = run_browser(browser, page, LENS_DIR / "profile", budget_ms, timeout)
    finally:
        try:
            page.unlink()
        except OSError:
            pass
    secs = round(time.time() - t0, 1)
    dump = os.environ.get("HERMES_VISION_LENS_DUMP", "").strip()
    if dump:  # keep the raw page to diagnose a changed Google layout
        Path(dump).write_text(dom, encoding="utf-8")
    if not dom.strip():
        raise RuntimeError(f"the headless browser returned no page ({Path(browser).name}); "
                           "check network access to lens.google.com")
    r = parse_results(*page_items(dom))
    r.update({"image": label, "seconds": secs, "browser": Path(browser).name, "engine": "google-lens"})
    log(f"lens: {label} -> {len(r['visual_matches'])} visual matches, overview "
        f"{'yes' if r['overview'] else 'no'}, {secs} s via {r['browser']}")
    return r


def identify(image: str, *, hl: str = "en", describe_locally: bool = False, max_matches: int = 25) -> dict:
    """Lens results as text for an AI, optionally followed by the local model's
    description (what is shown) next to Lens's identification (what it is)."""
    r = lens_search(image, hl=hl)
    text = format_results(r, max_matches=max_matches)
    if describe_locally:
        from .vision import describe
        try:
            d = describe([image])
            r["local_description"] = d["text"]
            text += "\n\nLOCAL MODEL DESCRIPTION (on this machine):\n" + d["text"]
        except Exception as e:  # Lens results still stand on their own
            r["local_description_error"] = str(e)
            text += f"\n\n[local description unavailable: {e}]"
    r["text"] = text
    return r
