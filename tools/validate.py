"""Gate before voice generation. Usage: python tools/validate.py episodes/NN-name
Fails (exit 1) when: script is outside 450-750 characters, a fact has fewer than the needed sources,
a photo lacks author/licence/source, or music credit is missing."""
import json, re, sys, os
d = sys.argv[1]
script = json.load(open(os.path.join(d, "script.json"), encoding="utf-8"))
meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
bad = []
n = sum(len(x) for x in script)
print("script lines:", len(script), "characters:", n)
if not 450 <= n <= 750: bad.append(f"script length {n} outside 450-750")
for f in meta["facts"]:
    need = 2
    urls = [s["url"] if isinstance(s, dict) else s for s in f["sources"]]
    pubs = {s.get("publisher","?") for s in f["sources"] if isinstance(s, dict)}
    if len(set(urls)) < need: bad.append(f"fact needs {need} sources, has {len(set(urls))}: {f['claim']}")
    if isinstance(f["sources"][0], dict) and len(pubs) < need: bad.append(f"fact sources must be 2 distinct publishers, has {pubs}: {f['claim']}")
for p in meta["photos"]:
    # file and page matter as much as the credit: without page the photo fetcher cannot check the
    # licence, and it only runs after the facts and the reviewer have already passed.
    for k in ("file", "page", "author", "licence", "source"):
        if not p.get(k): bad.append(f"photo {p.get('file')} missing {k}")
if not meta.get("music", {}).get("author"): bad.append("music credit missing")
# Owner's rule, 10 December 2026: episode titles stay English. The on-screen card is Hindi
# (title_main / title_sub); the YouTube title, the file name and the search terms are English.
title = meta.get("title", "")
if not title: bad.append("title missing")
if re.search(r"[\u0900-\u097F]", title):
    bad.append(f"title must be English, it carries Devanagari: {title}")
if not title.split("|")[0].strip().isascii():
    bad.append(f"title before the pipe must be plain English: {title}")
# design rule (defect registry #10): the lift diagram must sit on a plain dark backdrop, never on a photo
scj = os.path.join(d, "scenes.json")
if os.path.exists(scj):
    for i, sc in enumerate(json.load(open(scj, encoding="utf-8"))):
        ov = sc.get("overlay") or {}
        if ov.get("type") == "lift" and sc.get("photo"):
            bad.append(f"scene {i}: lift diagram must sit on a plain dark backdrop (remove photo)")
for b in bad: print("FAIL:", b)
print("OK" if not bad else "BLOCKED")
sys.exit(1 if bad else 0)
