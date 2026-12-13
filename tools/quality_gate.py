"""Stage 4d: final quality gate on episodes/NN/final.mp4.
Checks: the size the episode's scale asks for (2160x3840 at scale 2, else 1080x1920); audio/video durations match; total == sum(durs), which already ends with the end card;
the end card segment is the cached outro, byte for byte; no missing photos/audio; no black frames (scene midpoints);
subtitle and credit boxes inside safe margins (renderer constants); and no scene uses a
photograph of a political figure - the owner's rule is that none appears in any video. That check
runs on the built file's frames and on every photograph the build consumed, against content/media/banned_media.json."""
import hashlib, json, os, subprocess, sys
# spec.py lives with the renderer; the gate reads the same size the renderer used
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "render"))
import spec as SP
d = sys.argv[1]
B = os.path.join(d, "build")
f = os.path.join(d, "final.mp4")
bad = []
def probe(v):
    r = subprocess.check_output(["ffprobe","-v","error","-select_streams",v,"-show_entries","stream=width,height,duration","-of","json",f])
    return json.loads(r)["streams"][0]
D = json.load(open(os.path.join(d, "durs.json")))
SC = json.load(open(os.path.join(d, "scenes.json"), encoding="utf-8"))
meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
v = probe("v:0"); a = probe("a:0")
_W,_H=SP.size(meta); _K=SP.scale_of(meta)
if (v["width"], v["height"]) != (_W, _H): bad.append(f"size {v['width']}x{v['height']}, expected {_W}x{_H}")
vd, ad = float(v["duration"]), float(a["duration"])
if abs(vd - ad) > 0.15: bad.append(f"a/v duration mismatch {vd:.2f} vs {ad:.2f}")
want = sum(D)                       # durs.json ends with the end card's own length
if abs(vd - want) > 0.35: bad.append(f"total {vd:.2f} != sum(durs) {want:.2f}")
if SC and SC[-1].get("end_card"):
    card = os.path.join(d, "audio", f"seg{len(D) - 1}.wav")
    outro = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content", "assets", "outro_closer.wav")
    if os.path.exists(card) and os.path.exists(outro):
        h = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
        if h(card) != h(outro): bad.append("end card audio is not the cached outro")
for sc in SC:
    if sc.get("photo") and not os.path.exists(os.path.join(d, "photos", sc["photo"])): bad.append(f"missing photo {sc['photo']}")
# The owner's rule: no political figure in any frame. This is the last gate before a file is
# allowed to exist, and it looks at the built file, not the storyboard: on 48 a storyboard that
# was already clean still rendered the removed photograph, because the renderer follows
# scenes.json and a stale segment kept the old frame. Two passes, both against
# content/media/banned_media.json: (a) every photograph the build consumed, and (b) frames
# sampled three times per segment plus the last frame of the file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import banned_media as BM

# A credit line must name the creator of the photograph on that scene, and must not name a
# banned figure. 48 shipped a hook crediting "Narendra Modi (CC BY 3.0)" over Chinakpradhan's
# photograph: the photo was swapped in scenes.json and its credit was not, so every viewer read
# a political figure's name on the first frame of the video.
_lic = {}
_lp = os.path.join(d, "photos_licences.json")
if os.path.exists(_lp):
    for r in json.load(open(_lp, encoding="utf-8")):
        _lic[r["file"]] = r
_ALLOW_LIC = __import__("re").compile(r"^(CC0|CC BY(?!-SA)|Public domain|GODL)", __import__("re").I)
for name, rec in _lic.items():
    if not _ALLOW_LIC.match(rec.get("licence") or ""):
        bad.append("photograph %s is %s, which is not on the allowed licence list"
                   % (name, rec.get("licence") or "unlicensed"))
for i, sc in enumerate(SC):
    if not sc.get("photo"):
        continue
    cred = sc.get("credit") or ""
    rec = _lic.get(sc["photo"])
    if rec and cred and rec.get("creator") and rec["creator"].split()[0].lower() not in cred.lower():
        bad.append("scene %d credit does not name the photographer of %s (credit says %r, photo is by %s)"
                   % (i, sc["photo"], cred, rec["creator"]))
    fig = BM.banned_text_hit(cred)
    if fig:
        bad.append("scene %d credit names %s" % (i, fig.title()))

BAN = BM.load()
if BAN.get("files"):
    from PIL import Image
    photo_dir = os.path.join(d, "photos")
    if os.path.isdir(photo_dir):
        for name in sorted(os.listdir(photo_dir)):
            pth = os.path.join(photo_dir, name)
            if not os.path.isfile(pth):
                continue
            try:
                im = Image.open(pth)
            except Exception:
                continue
            for rec in BAN["files"]:
                if BM.best_corr(im, rec.get("fingerprints", [])) >= BM.MATCH_CORR:
                    bad.append("photograph used by the build is banned: %s (%s)" % (name, rec.get("reason", "")))
    starts_q, acc = [], 0.0
    for dur in D:
        starts_q.append(acc); acc += dur
    samples = [st + D[i] * frac for i, st in enumerate(starts_q) for frac in (0.1, 0.5, 0.9)]
    samples.append(max(0.0, vd - 0.2))
    for t in samples:
        frame = "/tmp/qg_ban.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % t, "-i", f, "-frames:v", "1", frame], check=False)
        if not os.path.exists(frame):
            continue
        im = Image.open(frame)
        for rec in BAN["files"]:
            if BM.best_corr(im, rec.get("fingerprints", [])) >= BM.MATCH_CORR:
                bad.append("frame at %.1fs contains a banned photograph: %s (%s)" % (t, rec.get("name"), rec.get("reason", "")))
        os.remove(frame)

for i in range(len(D)):
    if not os.path.exists(os.path.join(d, "audio", f"seg{i}.wav")): bad.append(f"missing audio seg{i}")
starts = [0.0]
for x in D: starts.append(starts[-1] + x)
mids = [starts[i] + D[i] / 2 for i in range(len(D)) if not SC[i].get("end_card")]
for t in mids:
    subprocess.run(["ffmpeg","-y","-v","error","-ss",f"{t:.2f}","-i",f,"-vframes","1","/tmp/qg.png"], check=True)
    from PIL import Image
    import numpy as np
    if np.asarray(Image.open("/tmp/qg.png").convert("L")).mean() < 8: bad.append(f"black frame at {t:.1f}s")
# safe margins: renderer constants - subtitle box y=1262 h=72 (max width W-60), credit box y 1830-1885
if SP.px(1262,_K) + SP.px(72,_K) > _H - SP.px(40,_K) or SP.px(1885,_K) > _H - SP.px(20,_K): bad.append("subtitle/credit box outside safe margins")
for b in bad: print("FAIL:", b)
print("QUALITY GATE:", "OK" if not bad else "BLOCKED", f"({vd:.1f}s, {len(D)} segments, last one the end card)")
sys.exit(1 if bad else 0)
