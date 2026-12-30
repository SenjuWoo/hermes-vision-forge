"""Local booru taggers: WD EVA02 (2026 canary) + Kagami-24k, offline.

Both models run on onnxruntime inside a private venv (.runtime/tagger-venv)
so the forge itself stays stdlib-only. WD EVA02 ships as timm safetensors
only, so install exports it to ONNX once (torch CPU + timm, in a throwaway
export venv deleted afterwards) and checks the export against PyTorch.

WD EVA02 gives the rating plus character tags (it names anime/game
characters); Kagami-24k has a 24k general vocabulary (concepts, explicit acts,
clothing). General tags are merged: a tag's score is the mean over the
models whose vocabulary holds it, kept at >= the general threshold.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import time
from pathlib import Path

from .common import MODELS_DIR, RUNTIME_DIR, Artifact, FileLock, log, run

TAGGER_DIR = MODELS_DIR / "taggers"
VENV = RUNTIME_DIR / "tagger-venv"
EXPORT_VENV = RUNTIME_DIR / "tagger-export-venv"
WORKER = Path(__file__).resolve().parent / "tagger_worker.py"
LOCK = RUNTIME_DIR / "tagger.lock"

WD_REPO, WD_REV = "ashen-sensored/wd-eva02-tagger-2026-canary", "c45a59a3f17c0ca6066072b1c213e0c12a90e242"
WD_WEIGHTS = Artifact("model.safetensors", 1283805204, "85b3e260415826ecee98b1619cccf37560937b431633791361ebc28fad02d351")
WD_TAGS = Artifact("selected_tags.csv", 467782, "3f78c28ee0d50779edb320733f76aeaf4184694cbd09c631deef6889865f9178")
WD_ARCH, WD_CLASSES = "eva02_large_patch14_448", 16473
KG_REPO, KG_REV = "Redstonexs/kagami-24k", "fbf04252c68c9cbf03c8b343e537e3cd7594c8a1"
KG_ONNX = Artifact("model_prob.onnx", 659930533, "d7dc9b48a47668cffaff185dcc81cc6903173a29f27cca8a80a918fd7071ef92")
KG_TAGS = Artifact("selected_tags.csv", 867626, "37282c29f2971e025ca3ba31f00ff131d36a05abac0b0d7c7327c7c5caaa5b0f")

WD_DIR = TAGGER_DIR / "wd-eva02-2026-canary"
KG_DIR = TAGGER_DIR / "kagami-24k"
WD_ONNX = WD_DIR / "model.onnx"

# Runtime venv (always) and the one-off export venv. Pinned; all have
# Windows/Linux wheels for CPython 3.10-3.14, except the export-only torch
# (3.11+ since 2.15) and onnx (3.11+ since 1.24).
RUNTIME_PKGS = ["onnxruntime==1.32.0", "numpy==2.5.5", "pillow==13.0.0"]
EXPORT_PKGS = ["timm==1.0.32", "safetensors==0.8.0", "onnx==1.24.0", "onnxscript==0.7.2",
               "onnxruntime==1.32.0", "numpy==2.5.5", "pillow==13.0.0"]
TORCH_PKG, TORCH_INDEX = "torch==2.16.0", "https://download.pytorch.org/whl/cpu"

# Thresholds: WD canary's published P=R point for characters is ~0.6; 0.5
# keeps lookalikes visible with their score. General 0.45 on the merged mean
# was the best precision/recall balance on labelled Danbooru posts.
THRESHOLDS = {"general": 0.45, "character": 0.5}

_EXPORT_SCRIPT = r'''
import sys, numpy as np, timm, torch
from safetensors.torch import load_file
src, out, arch, n = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
m = timm.create_model(arch, pretrained=False, num_classes=n)
m.load_state_dict(load_file(src), strict=True)
m.eval()
x = torch.randn(1, 3, 448, 448)
torch.onnx.export(m, (x,), out, input_names=["input"], output_names=["logits"], opset_version=17,
                  dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}})
import onnxruntime as ort
s = ort.InferenceSession(out, providers=["CPUExecutionProvider"])
with torch.no_grad():
    ref = m(x).numpy()
diff = float(np.abs(ref - s.run(None, {"input": x.numpy()})[0]).max())
print("max_abs_diff", diff)
sys.exit(0 if diff < 1e-3 else 3)
'''


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


MISSING = "taggers not installed — run: python hermes_vision.py install-taggers"


def installed() -> bool:
    return (venv_python(VENV).exists() and WD_ONNX.exists() and (WD_DIR / "model.export.onnx.data").exists() and (WD_DIR / "selected_tags.csv").exists()
            and (KG_DIR / "model_prob.onnx").exists() and (KG_DIR / "selected_tags.csv").exists())


def _venv(venv: Path, pkgs: list[str], extra_index: tuple[str, str] | None = None) -> Path:
    py = venv_python(venv)
    if not py.exists():
        log(f"creating venv {venv.name}")
        r = run([sys.executable, "-m", "venv", str(venv)], timeout=600)
        if r.returncode:
            raise RuntimeError(f"venv creation failed: {r.stderr[-800:]}")
    pip = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q"]
    if extra_index:
        pkg, index = extra_index
        log(f"pip: {pkg} (CPU build)")
        r = run(pip + [pkg, "--index-url", index], timeout=3600)
        if r.returncode:
            raise RuntimeError(f"pip install {pkg} failed: {r.stderr[-1500:]}")
    log(f"pip: {' '.join(pkgs)}")
    r = run(pip + pkgs, timeout=3600)
    if r.returncode:
        raise RuntimeError(f"pip install failed: {r.stderr[-1500:]}")
    return py


def install(cache: dict | None = None, keep_export_env: bool = False) -> dict:
    """Download, verify and (for WD) export both taggers. Idempotent."""
    from .download import fetch
    hf = "https://huggingface.co/{}/resolve/{}/{}"
    with FileLock(LOCK, timeout=7200):
        WD_DIR.mkdir(parents=True, exist_ok=True)
        KG_DIR.mkdir(parents=True, exist_ok=True)
        fetch(hf.format(KG_REPO, KG_REV, "onnx/model_prob.onnx"), KG_DIR / "model_prob.onnx", KG_ONNX, cache)
        fetch(hf.format(KG_REPO, KG_REV, "selected_tags.csv"), KG_DIR / "selected_tags.csv", KG_TAGS, cache)
        fetch(hf.format(WD_REPO, WD_REV, "selected_tags.csv"), WD_DIR / "selected_tags.csv", WD_TAGS, cache)
        _venv(VENV, RUNTIME_PKGS)
        if not WD_ONNX.exists():
            weights = WD_DIR / "model.safetensors"
            fetch(hf.format(WD_REPO, WD_REV, "model.safetensors"), weights, WD_WEIGHTS, cache)
            py = _venv(EXPORT_VENV, EXPORT_PKGS, (TORCH_PKG, TORCH_INDEX))
            script = RUNTIME_DIR / "tagger_export.py"
            script.write_text(_EXPORT_SCRIPT, encoding="utf-8")
            tmp = WD_DIR / "model.export.onnx"
            log("exporting WD EVA02 to ONNX (one-off, ~1 min)")
            t0 = time.time()
            r = run([py, script, weights, tmp, WD_ARCH, WD_CLASSES], timeout=3600, cwd=str(WD_DIR))
            script.unlink(missing_ok=True)
            if r.returncode:
                raise RuntimeError(f"WD EVA02 ONNX export failed: {(r.stdout + r.stderr)[-2000:]}")
            diff = [ln for ln in r.stdout.splitlines() if ln.startswith("max_abs_diff")]
            log(f"export done in {time.time() - t0:.0f}s ({diff[-1] if diff else 'parity checked'})")
            # the graph references its weights as model.export.onnx.data: that
            # file keeps its name, only the graph file is renamed into place
            os.replace(tmp, WD_ONNX)
            weights.unlink(missing_ok=True)  # the ONNX holds the same weights
            if not keep_export_env:
                shutil.rmtree(EXPORT_VENV, ignore_errors=True)
    log("taggers ready: WD EVA02 2026 canary + Kagami-24k")
    return {"wd": str(WD_ONNX), "kagami": str(KG_DIR / "model_prob.onnx")}


# -------------------------------------------------------------------- run
def _vocab(path: Path) -> dict[str, int]:
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["name"]: int(r.get("category") or 0) for r in csv.DictReader(fh)}


def merge(raw: dict, wd_vocab: set, kg_vocab: set, thresholds: dict | None = None) -> dict:
    """Combine one image's raw worker output into rating / characters / tags."""
    th = dict(THRESHOLDS, **(thresholds or {}))
    wd = raw.get("wd") or []
    kg = raw.get("kagami") or []
    rating = sorted(((p, n) for n, c, p in wd if c == 9), reverse=True)
    chars = [(n, p) for n, c, p in wd if c == 4 and p >= th["character"]]
    wd_g = {n: p for n, c, p in wd if c == 0}
    kg_g = {n: p for n, c, p in kg if c == 0}
    merged = []
    for name in set(wd_g) | set(kg_g):
        scores = [d.get(name, 0.0) for d, vocab in ((wd_g, wd_vocab), (kg_g, kg_vocab)) if name in vocab]
        score = sum(scores) / len(scores) if scores else 0.0
        if score >= th["general"]:
            merged.append((name, round(score, 3)))
    merged.sort(key=lambda x: -x[1])
    return {"rating": rating[0][1] if rating else "", "rating_scores": {n: round(p, 3) for p, n in rating},
            "characters": [{"name": n, "score": round(p, 3)} for n, p in chars],
            "tags": [{"name": n, "score": s} for n, s in merged]}


class _Worker:
    """The tagger worker kept running with both models loaded, for long-lived
    callers (the MCP server). Exits after IDLE_S idle seconds to give back
    its ~2 GB of RAM; the next call starts it again (~4 s)."""
    IDLE_S = 900

    def __init__(self):
        import threading
        self.proc = None
        self.lock = threading.Lock()
        self.last = 0.0
        self.reaper = None

    def _start(self):
        import subprocess
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        self.proc = subprocess.Popen([str(venv_python(VENV)), str(WORKER), "--serve"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
        if self.reaper is None:
            import threading
            self.reaper = threading.Thread(target=self._reap, daemon=True)
            self.reaper.start()

    def _reap(self):
        while True:
            time.sleep(30)
            with self.lock:
                if self.proc and self.proc.poll() is None and time.time() - self.last > self.IDLE_S:
                    self.close()

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.wait(10)
            except Exception:
                self.proc.kill()
            self.proc = None

    def ask(self, req: dict) -> dict:
        with self.lock:
            self.last = time.time()
            for attempt in (1, 2):
                if not self.proc or self.proc.poll() is not None:
                    self._start()
                try:
                    self.proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
                    self.proc.stdin.flush()
                    line = self.proc.stdout.readline()
                    if not line:
                        raise OSError("tagger worker exited")
                    out = json.loads(line.decode("utf-8"))
                    if out.get("error"):
                        raise RuntimeError(f"tagger failed: {out['error']}")
                    self.last = time.time()
                    return out
                except (OSError, ValueError):
                    self.close()
                    if attempt == 2:
                        raise
        raise RuntimeError("unreachable")


KEEP_ALIVE = False  # set by long-lived callers (mcp.serve)
_WORKER: _Worker | None = None


def _run_worker(req: dict, timeout: float) -> dict:
    global _WORKER
    if KEEP_ALIVE:
        if _WORKER is None:
            _WORKER = _Worker()
        return _WORKER.ask(req)
    import subprocess
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    p = subprocess.run([str(venv_python(VENV)), str(WORKER)], input=json.dumps(req).encode("utf-8"),
                       capture_output=True, timeout=timeout, **kw)
    if p.returncode:
        raise RuntimeError(f"tagger failed: {p.stderr.decode('utf-8', 'replace')[-1500:]}")
    return json.loads(p.stdout.decode("utf-8"))


_VOCAB: dict = {}


def _vocabs() -> tuple[set, set]:
    if not _VOCAB:
        _VOCAB["wd"] = set(_vocab(WD_DIR / "selected_tags.csv"))
        _VOCAB["kg"] = set(_vocab(KG_DIR / "selected_tags.csv"))
    return _VOCAB["wd"], _VOCAB["kg"]


def tag_images(images: list[str], thresholds: dict | None = None, timeout: float = 600,
               fresh: bool = False) -> dict:
    from . import cache
    from .vision import load_image
    if not installed():
        raise RuntimeError(MISSING)
    loaded = [load_image(s) for s in images]
    t0 = time.time()
    # raw scores are cached per image (thresholds apply afterwards, so any
    # threshold reuses the same entry); the key names both model pins
    ckey = {"wd": WD_REV, "kagami": KG_REV}
    digests = [cache.image_digest(u) for u, _ in loaded]
    raws = [None if fresh else cache.get("tags", d, ckey) for d in digests]
    todo = [i for i, r in enumerate(raws) if r is None]
    worker_seconds = None
    if todo:
        req = {"models": {"wd": {"onnx": str(WD_ONNX), "tags": str(WD_DIR / "selected_tags.csv")},
                          "kagami": {"onnx": str(KG_DIR / "model_prob.onnx"),
                                     "tags": str(KG_DIR / "selected_tags.csv")}},
               "images": [loaded[i][0].partition(",")[2] for i in todo]}
        out = _run_worker(req, timeout)
        worker_seconds = out.get("seconds")
        for i, raw in zip(todo, out["results"]):
            raws[i] = raw
            cache.put("tags", digests[i], ckey, raw)
    wd_vocab, kg_vocab = _vocabs()
    results = []
    for (_, label), raw in zip(loaded, raws):
        raw = {k: v for k, v in raw.items() if k in ("wd", "kagami")}
        m = merge(raw, wd_vocab, kg_vocab, thresholds)
        m["image"] = label
        results.append(m)
    r = {"results": results, "seconds": round(time.time() - t0, 1), "worker_seconds": worker_seconds,
         "cached": len(images) - len(todo)}
    r["text"] = format_tags(r)
    log(f"tags: {len(results)} image(s) in {r['seconds']} s ({r['cached']} cached)")
    return r


def grounding_prompt(images: list[str], prompt: str = "") -> str:
    """Prefix a vision question with the taggers' findings. On anime/illustration
    art this names the characters and cut hallucinated objects in A/B runs;
    the model is told to describe only what it sees."""
    r = tag_images(images)
    lines = []
    for m in r["results"]:
        lines.append(f"{m['image']}: rating {m['rating'] or '?'}; characters: "
                     + (", ".join(c["name"] for c in m["characters"]) or "none recognised")
                     + "; tags: " + ", ".join(t["name"] for t in m["tags"][:60]))
    hint = ("Reference tags from a local booru tagger (precise on anime/illustration art, unreliable on photos; "
            "use them for character names, acts, pose and clothing, but describe only what you actually see; with "
            "several characters, tie a name to a figure only when that character's known look makes it clear):\n"
            + "\n".join(lines))
    return f"{prompt.strip()}\n\n{hint}" if prompt.strip() else hint


def format_tags(r: dict) -> str:
    blocks = []
    for m in r["results"]:
        b = [f"BOORU TAGS for {m['image']} (local WD EVA02 2026 + Kagami-24k; scores 0-1)"]
        if m["rating"]:
            b.append(f"rating: {m['rating']} ({', '.join(f'{k} {v}' for k, v in m['rating_scores'].items())})")
        b.append("characters: " + (", ".join(f"{c['name']} ({c['score']})" for c in m["characters"]) or "none recognised"))
        b.append("tags: " + ", ".join(t["name"] for t in m["tags"]))
        blocks.append("\n".join(b))
    return "\n\n".join(blocks)


def status() -> dict:
    return {"installed": installed(), "venv": str(VENV), "wd": WD_ONNX.exists(),
            "kagami": (KG_DIR / "model_prob.onnx").exists()}
