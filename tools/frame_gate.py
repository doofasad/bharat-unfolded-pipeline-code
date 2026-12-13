"""Stage 4e: frame-level quality gate. Samples the final MP4 at 5 fps and scores
every scene STRONG / OK / WEAK with reasons. Any WEAK blocks (exit 1) unless --override.
Checks: black frames, frozen/static holds, blur, washed-out grey veil, subtitle presence
and progression, subtitle legibility contrast, motion energy on animated scenes, end card still.
Run: python3 tools/frame_gate.py episodes/NN [--override]"""
import json, os, subprocess, sys, shutil, tempfile
import numpy as np
from PIL import Image

d = sys.argv[1]
override = "--override" in sys.argv
FPS = 5
D = json.load(open(os.path.join(d, "durs.json")))   # ends with the end card
SC = json.load(open(os.path.join(d, "scenes.json"), encoding="utf-8"))
S = json.load(open(os.path.join(d, "script.json"), encoding="utf-8")) + [None]
f = os.path.join(d, "final.mp4")
tmp = tempfile.mkdtemp(prefix="fg_")
subprocess.run(["ffmpeg","-y","-v","error","-i",f,"-vf",f"fps={FPS},scale=270:480",os.path.join(tmp,"%05d.png")], check=True)
frames = sorted(os.listdir(tmp))
def gray(p): return np.asarray(Image.open(os.path.join(tmp,p)).convert("L"), dtype=np.float32)
G = [gray(p) for p in frames]
means = np.array([g.mean() for g in G])
stds = np.array([g.std() for g in G])
sharp = np.array([np.abs(np.diff(g, axis=1)).mean() + np.abs(np.diff(g, axis=0)).mean() for g in G])
diff = np.array([np.abs(G[i+1]-G[i]).mean() for i in range(len(G)-1)] + [0.0])
band = [g[int(1255/1920*480):int(1345/1920*480), :] for g in G]   # subtitle band
bandstd = np.array([b.std() for b in band])
banddiff = np.array([np.abs(band[i+1]-band[i]).mean() for i in range(len(band)-1)] + [0.0])
shutil.rmtree(tmp)

starts = [0.0]
for x in D[:-1]: starts.append(starts[-1] + x)
rows = []; any_weak = False
ANIM = ("scherzer","lift","sensor")
for i, sc in enumerate(SC):
    i0 = int(round(starts[i]*FPS)); i1 = min(int(round((starts[i]+D[i])*FPS)), len(G)-1)
    sl = slice(i0, max(i1, i0+2))
    black = float((means[sl] < 8).mean())
    frozen = float((diff[sl] < 0.25).mean())
    med_sharp = float(np.median(sharp[sl])); med_std = float(np.median(stds[sl])); med_mean = float(np.median(means[sl]))
    veil = med_std < 28 and med_mean > 55
    energy_top = float(np.median([np.abs(G[j+1][:int(1200/1920*480)]-G[j][:int(1200/1920*480)]).mean() for j in range(i0, max(i1-1, i0+1))]))
    reasons = []; marks = []
    def weak(r): marks.append("WEAK"); reasons.append(r)
    def ok(r): marks.append("OK"); reasons.append(r)
    if black > 0.02: weak(f"black frames {black*100:.0f}%")
    ov = sc.get("overlay")
    is_anim = bool(ov and ov.get("type") in ANIM)
    if sc.get("end_card"):
        if frozen < 0.85: ok("end card not fully still")
    else:
        # scenes with an animated SVG overlay certify motion via the energy check below;
        # the global frozen metric misreads dark diagram scenes, so skip it there
        if not is_anim:
            if frozen > 0.55: weak(f"frozen {frozen*100:.0f}% of scene")
            elif frozen > 0.4: ok(f"much of scene static ({frozen*100:.0f}%)")
        if med_sharp < 2.0: weak(f"blurry (sharpness {med_sharp:.1f})")
        elif med_sharp < 3.0: ok(f"soft image (sharpness {med_sharp:.1f})")
        if veil: weak(f"washed-out grey veil (contrast {med_std:.0f})")
        elif med_std < 34 and med_mean > 55: ok(f"low contrast ({med_std:.0f})")
        if S[i]:
            has_caption = float((bandstd[sl] > 12).mean())
            if has_caption < 0.3: weak("subtitle missing in a voiced scene")
            elif has_caption < 0.6: ok("subtitle present only part of the scene")
            if D[i] > 4.2 and float((banddiff[sl] > 2.0).sum()) < 1: ok("subtitle never changes within scene")
            if float(np.median(bandstd[sl])) < 10: ok("subtitle band low legibility contrast")
        if is_anim and energy_top < 0.30:
            weak(f"animated overlay shows no motion (energy {energy_top:.2f})")
    level = "WEAK" if "WEAK" in marks else ("OK" if marks else "STRONG")
    if level == "WEAK": any_weak = True
    rows.append((i, D[i], level, "; ".join(reasons) or "-"))

print(f"{'scene':<6}{'dur(s)':<8}{'verdict':<9}reasons")
for i, dur, lv, rs in rows:
    print(f"S{i:<5}{dur:<7.1f}{lv:<9}{rs}")
overall = "BLOCKED (WEAK scenes)" if any_weak else "PASS"
print("FRAME GATE:", overall)
sys.exit(1 if any_weak and not override else 0)
