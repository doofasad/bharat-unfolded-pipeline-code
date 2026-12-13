"""Stage 4c: motion sanity check on rendered transparent overlays (before compositing).

For every scene with an animated overlay (scherzer / lift / sensor):
  * the overlay must actually MOVE - sampled frames must differ. Catches an
    overlay frozen on one frame (the EOF-repeat defect class) at the source.
  * optional per-scene asserts declared in scenes.json overlay.asserts:
      {"color": "#ffaa00", "not_below": 1040}  -> no pixel near `color` may
      appear below that y in any sampled frame. Catches physically implausible
      motion such as a bridge leaf dipping under its own waterline.
      {"mirror_motion": true}  -> the left and right halves of the overlay must
      EACH show frame-to-frame motion: both movable halves animate, mirrored.

Run: python3 tools/motion_check.py episodes/NN   (exit 1 blocks the render)
"""
import json, os, subprocess, sys, tempfile, shutil
import numpy as np
from PIL import Image

d = sys.argv[1]
B = os.path.join(d, "build")
SC = json.load(open(os.path.join(d, "scenes.json"), encoding="utf-8"))
D = json.load(open(os.path.join(d, "durs.json")))
ANIM = ("scherzer", "lift", "sensor")
FRACS = (0.15, 0.35, 0.55, 0.75, 0.95)
TOL = 60          # per-channel colour distance
MAX_BAD = 5       # tolerated stray pixels below the line (anti-alias fringe)

bad = []
tmp = tempfile.mkdtemp(prefix="mc_")

def frame(mov, t):
    p = os.path.join(tmp, "f.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", mov,
                    "-vframes", "1", "-pix_fmt", "rgba", p], check=True)
    return np.asarray(Image.open(p).convert("RGBA"), dtype=np.int16)

for i, sc in enumerate(SC):
    ov = sc.get("overlay") or {}
    if ov.get("type") not in ANIM:
        continue
    mov = os.path.join(B, f"ov{i}.mov")
    if not os.path.exists(mov):
        bad.append(f"S{i}: overlay file ov{i}.mov missing")
        continue
    ts = [D[i] * f for f in FRACS]
    frames = [frame(mov, t) for t in ts]
    diffs = [np.abs(frames[k + 1] - frames[k]).mean() for k in range(len(frames) - 1)]
    if max(diffs) < 0.5:
        bad.append(f"S{i}: animated overlay shows no motion across samples (max diff {max(diffs):.2f})")
    for a in ov.get("asserts", []):
        if a.get("mirror_motion"):
            half = frames[0].shape[1] // 2
            for side, slc in (("left", slice(0, half)), ("right", slice(half, None))):
                dd = [float(np.abs(frames[k + 1][:, slc, :] - frames[k][:, slc, :]).mean()) for k in range(len(frames) - 1)]
                if max(dd) < 0.5:
                    bad.append(f"S{i}: {side} half of overlay shows no motion - both movable halves must animate, mirrored (max diff {max(dd):.2f})")
            continue
        rgb = tuple(int(a["color"][j:j + 2], 16) for j in (1, 3, 5))
        for t, fr in zip(ts, frames):
            dist = np.abs(fr[:, :, :3] - np.array(rgb)).max(axis=2)
            mask = (dist < TOL) & (fr[:, :, 3] > 128)
            if "not_below" in a:
                n = int(mask[int(a["not_below"]):, :].sum())
                if n > MAX_BAD:
                    bad.append(f"S{i} @ {t:.1f}s: {n}px of {a['color']} below y={a['not_below']} (implausible motion)")
            if "not_above" in a:
                n = int(mask[:int(a["not_above"]), :].sum())
                if n > MAX_BAD:
                    bad.append(f"S{i} @ {t:.1f}s: {n}px of {a['color']} above y={a['not_above']} (implausible motion)")

shutil.rmtree(tmp)
for b in bad:
    print("FAIL:", b)
print("MOTION CHECK:", "OK" if not bad else "BLOCKED")
sys.exit(1 if bad else 0)
