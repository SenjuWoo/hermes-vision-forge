"""Booru tagger worker: runs inside the tagger venv (numpy, Pillow, onnxruntime).

Reads one JSON request on stdin, writes one JSON answer on stdout (or, with
--serve, one request/answer per line with the models kept loaded):
  in : {"models": {"wd": {"onnx": path, "tags": path}, "kagami": {...}},
        "images": [base64 bytes, ...]}
  out: {"results": [{"wd": [[name, category, prob], ...], "kagami": [...]}, ...],
        "seconds": {...}, "providers": [...]}
Every probability >= 0.05 is returned; thresholds are applied by the caller.
Preprocessing follows the reference code of both models (they share the
WD v3 training pipeline): alpha onto white, white square pad, bicubic 448,
scale to [-1, 1], RGB -> BGR, NCHW.
"""
import base64
import csv
import io
import json
import sys
import time

import numpy as np
from PIL import Image

SIDE = 448
FLOOR = 0.05


def preprocess(data: bytes) -> np.ndarray:
    im = Image.open(io.BytesIO(data))
    im.seek(0)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    im = im.convert("RGB")
    w, h = im.size
    if w != h:
        s = max(w, h)
        bg = Image.new("RGB", (s, s), (255, 255, 255))
        bg.paste(im, ((s - w) // 2, (s - h) // 2))
        im = bg
    im = im.resize((SIDE, SIDE), Image.Resampling.BICUBIC)
    x = np.asarray(im, dtype=np.float32) / 255.0
    x = (x - 0.5) / 0.5
    x = x[:, :, ::-1]
    return np.ascontiguousarray(x.transpose(2, 0, 1))[None]


def load_tags(path: str) -> list:
    with open(path, encoding="utf-8", newline="") as fh:
        return [(r["name"], int(r.get("category") or 0)) for r in csv.DictReader(fh)]


_SESSIONS: dict = {}


def _sessions(models: dict, providers_wanted) -> tuple[dict, dict, list]:
    """Load (or reuse) one session per model; keyed on the model path."""
    import onnxruntime as ort
    have = set(ort.get_available_providers())
    providers = [p for p in (providers_wanted or ["CPUExecutionProvider"]) if p in have] or ["CPUExecutionProvider"]
    out, timing = {}, {}
    for key, m in models.items():
        sk = (m["onnx"], tuple(providers))
        if sk not in _SESSIONS:
            t0 = time.time()
            so = ort.SessionOptions()
            so.log_severity_level = 3
            sess = ort.InferenceSession(m["onnx"], so, providers=providers)
            _SESSIONS[sk] = (sess, sess.get_inputs()[0].name, sess.get_outputs()[0].name, load_tags(m["tags"]))
            timing[f"load_{key}"] = round(time.time() - t0, 2)
        out[key] = _SESSIONS[sk]
    return out, timing, providers


def answer(req: dict) -> dict:
    sessions, timing, providers = _sessions(req["models"], req.get("providers"))
    results = []
    t0 = time.time()
    for b64 in req["images"]:
        x = preprocess(base64.b64decode(b64))
        one = {}
        for key, (sess, inp, out, tags) in sessions.items():
            p = sess.run([out], {inp: x})[0][0].astype(np.float64)
            if out == "logits" or p.min() < 0 or p.max() > 1:
                p = 1.0 / (1.0 + np.exp(-p))
            idx = np.nonzero(p >= FLOOR)[0]
            idx = idx[np.argsort(-p[idx])]
            one[key] = [[tags[i][0], tags[i][1], round(float(p[i]), 4)] for i in idx if i < len(tags)]
        results.append(one)
    timing["infer"] = round(time.time() - t0, 2)
    return {"results": results, "seconds": timing, "providers": providers}


def main() -> int:
    if "--serve" in sys.argv:
        # one JSON request per stdin line, one JSON answer per stdout line;
        # models stay loaded between requests (the MCP server keeps this alive)
        for line in sys.stdin.buffer:
            if not line.strip():
                continue
            try:
                resp = answer(json.loads(line.decode("utf-8")))
            except Exception as e:  # report, keep serving
                resp = {"error": f"{type(e).__name__}: {e}"}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        return 0
    sys.stdout.write(json.dumps(answer(json.loads(sys.stdin.buffer.read().decode("utf-8")))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
