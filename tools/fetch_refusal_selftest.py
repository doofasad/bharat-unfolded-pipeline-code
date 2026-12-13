"""Checks the fetch-time refusal without touching the network.

Run: python3 tools/fetch_refusal_selftest.py <banned image> <an ordinary episode photo>
Both arguments are local image paths; the banned one must match the list and the other must not.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import banned_media as BM
from PIL import Image

bad_img, ok_img = sys.argv[1], sys.argv[2]
fails = []

# 1. text: the Commons title and description name a banned figure
for text in ("File:East_West_underwater_metro_tunnel_as_seen_in_Narendra_Modi's_video.jpg",
             "Narendra Modi rides the East West Metro"):
    if not BM.banned_text_hit(text):
        fails.append("text not refused: %s" % text[:40])
if BM.banned_text_hit("Howrah metro station platform", "Sagnik Bhowmik"):
    fails.append("ordinary caption refused as a political figure")

# 2. fingerprint: the image itself
recs = BM.load().get("files", [])
hit = max(BM.best_corr(Image.open(bad_img), r["fingerprints"]) for r in recs)
miss = max(BM.best_corr(Image.open(ok_img), r["fingerprints"]) for r in recs)
print("banned image score %.3f, ordinary photo score %.3f, threshold %.2f" % (hit, miss, BM.MATCH_CORR))
if hit < BM.MATCH_CORR:
    fails.append("banned image not caught (%.3f)" % hit)
if miss >= BM.MATCH_CORR:
    fails.append("ordinary photo wrongly refused (%.3f)" % miss)

for f in fails: print("FAIL:", f)
print("FETCH REFUSAL:", "OK" if not fails else "BROKEN")
sys.exit(1 if fails else 0)
