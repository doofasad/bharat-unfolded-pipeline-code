import json, sys, os
m = json.load(open(os.path.join(sys.argv[1], "meta.json"), encoding="utf-8"))
out = ["Sources:"] + sorted({(s["publisher"] + ": " + s["url"]) if isinstance(s, dict) else s for f in m["facts"] for s in f["sources"]}) + ["", "Photo credits:"]
out += [f'{p["author"]} ({p["licence"]}), {p["source"]}' for p in m["photos"]]
out += [f'Music: "{m["music"]["title"]}" by {m["music"]["author"]} ({m["music"]["licence"]})', "", "#BharatUnfolded #Shorts"]
print("\n".join(out))
