"""The owner's rule: no political figure in any Bharat Unfolded video.

One list, used twice: fetch_photos.py refuses a candidate at fetch time, and
quality_gate.py refuses a built file whose frames still contain one. The list
lives in content/media/banned_media.json.

Each entry keeps a 64x64 greyscale fingerprint of the photograph under several
crops rather than the photograph itself, so the repository never stores the
image. A frame matches when its normalised correlation against any crop of a
banned photograph reaches MATCH_CORR.

Measured on 48-kolkata-underwater-metro, whose built file carried the banned
frame: frames containing it scored 0.67 and 0.89; every other frame in the file
scored below 0.20.
"""
import base64
import json
import os

MATCH_CORR = 0.45
N = 64
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST_PATH = os.path.join(HERE, "content", "media", "banned_media.json")


def _np():
    import numpy as np
    return np


def crops(im):
    """The photograph as the renderer might frame it: square and 9:16 portrait, several zooms."""
    W, H = im.size
    out = []
    for r in (1.0, .9, .8, .7, .6, .5, .4):
        cw, ch = int(W * r), int(H * r)
        out.append(im.crop(((W - cw) // 2, (H - ch) // 2, (W - cw) // 2 + cw, (H - ch) // 2 + ch)))
        cw = int(min(W, int(H * 9 / 16)) * r)
        ch = int(cw * 16 / 9)
        if ch > H:
            ch = H
            cw = int(ch * 9 / 16)
        out.append(im.crop(((W - cw) // 2, (H - ch) // 2, (W - cw) // 2 + cw, (H - ch) // 2 + ch)))
    return out


def thumb(im, n=N):
    np = _np()
    from PIL import Image
    a = np.asarray(im.convert("L").resize((n, n), Image.LANCZOS), dtype=np.float64)
    a -= a.mean()
    sd = a.std()
    a = a / sd if sd else a
    return a.reshape(N, N)


SCALE = 40.0  # a unit-std 64x64 thumb fits in int8 at this scale


def fingerprint(im):
    np = _np()
    a = np.clip(thumb(im), -3.1, 3.1)
    return base64.b64encode((a * SCALE).astype(np.int8).tobytes()).decode()


def decode(fp):
    np = _np()
    a = np.frombuffer(base64.b64decode(fp), dtype=np.int8).astype(np.float64) / SCALE
    a -= a.mean()
    sd = a.std()
    a = a / sd if sd else a
    return a.reshape(N, N)


def corr(a, b):
    np = _np()
    return float((a * b).sum() / a.size)


def best_corr(im, prints):
    t = thumb(im)
    return max((corr(t, decode(p)) for p in prints), default=0.0)


def load(path=LIST_PATH):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return {"figures": [], "files": []}
    return data


def banned_text_hit(*texts, path=LIST_PATH):
    """True when a candidate's author/title/description names a banned figure."""
    data = load(path)
    import re as _re
    hay = _re.sub(r"[_\-]+", " ", " ".join(t or "" for t in texts).lower())
    for fig in data.get("figures", []):
        if fig.lower() in hay:
            return fig
    return None


def add(image_path, name, reason, page="", path=LIST_PATH):
    from PIL import Image
    im = Image.open(image_path)
    data = load(path)
    data.setdefault("files", [])
    data["files"] = [f for f in data["files"] if f.get("name") != name]
    data["files"].append({"name": name, "reason": reason, "commons_page": page,
                          "crops": len(crops(im)), "fingerprints": [fingerprint(c) for c in crops(im)]})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(data, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(path, "a").write("\n")
    return data["files"][-1]


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if not a or a[0] != "add":
        print("usage: banned_media.py add <image> --name NAME --reason REASON [--page URL]")
        sys.exit(2)
    kw = {}
    i = 2
    while i < len(a):
        kw[a[i].lstrip("-").replace("-", "_")] = a[i + 1]
        i += 2
    rec = add(a[1], kw["name"], kw["reason"], kw.get("page", ""))
    print("added", rec["name"], rec["crops"], "crop fingerprints")
