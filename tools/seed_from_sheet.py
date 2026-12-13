#!/usr/bin/env python3
"""Compile the seed sheet into topic seeds the daily job can draft from.

The sheet is three tables, kept as CSV in content/seeds/ (and mirrored into
content/seeds.xlsx so it opens in Excel or Google Sheets):

  episodes.csv  slug,status_deprecated_use_queue_json,pillar,title,title_main,title_sub,angle,stamp,added_by,added_on
  facts.csv     slug,claim,value,unit,short,src1_url,src1_publisher,src2_url,src2_publisher
  photos.csv    slug,file,commons_page,author,licence

Only proposed episodes in content/queue.json compile; the sheet status is ignored.

Usage:
  python3 tools/seed_from_sheet.py                 compile ready rows
  python3 tools/seed_from_sheet.py --strict        exit 1 if any row is invalid
  python3 tools/seed_from_sheet.py --xlsx          write content/seeds.xlsx from the CSVs
  python3 tools/seed_from_sheet.py --from-xlsx     read content/seeds.xlsx instead of the CSVs
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS = os.path.join(ROOT, "content", "seeds")
TOPICS = os.path.join(ROOT, "content", "topics")
QUEUE = os.path.join(ROOT, "content", "queue.json")
XLSX = os.path.join(ROOT, "content", "seeds.xlsx")
MUSIC = {"title": "Documentary", "author": "AtlasAudio", "licence": "Pixabay Content License"}
ALLOWED_LICENCE = ("cc0", "cc by", "public domain", "godl")
SLUG = re.compile(r"^\d{2}-[a-z0-9]+(-[a-z0-9]+)*$")
CHANGE = ("change_before", "change_after", "change_duration")
TABLES = {"episodes": "episodes.csv", "facts": "facts.csv", "photos": "photos.csv"}
GATE_REPORT = os.path.join(SEEDS, "gate_report.json")
MIN_PHOTOS = 6
# A fact carries a stake when it names people, an obstacle or a consequence for them.
# Administrative facts (a listing, an inauguration, a rank) and bare measurements do not.
STAKE = re.compile(
    r"\b(villager|villagers|people|family|families|farmer|farmers|worker|workers|builder|builders|"
    r"resident|residents|commuter|commuters|passenger|passengers|student|students|patient|patients|"
    r"soldier|soldiers|traveller|travellers|traveler|travelers|fisher|fishers|fishermen|crew|"
    r"flood|floods|flooded|flooding|monsoon|landslide|landslides|storm|storms|drought|cut off|stranded|blocked|"
    r"closed for|detour|delay|delays|shortage|risk|risks|threat|threatened|lost|killed|injured|"
    r"died|evacuated|rescued|relief|buried|hours instead|days instead|instead of|so that|allowed them|"
    r"could not|no longer|struggle|struggled|cost|costs|budget|budgeted|cheap|cheaper|afford|"
    r"expensive|crore|first attempt|maiden attempt|failed|failure|despite|no other|only country)\b", re.I)
ADMIN = re.compile(r"\b(unesco|world heritage|inaugurat|rank|ranked|tallest|largest|longest|"
                   r"40th|listed|listing|award)\b", re.I)


def read_csv(name):
    path = os.path.join(SEEDS, TABLES[name])
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def read_xlsx():
    from openpyxl import load_workbook
    wb = load_workbook(XLSX, read_only=True, data_only=True)
    out = {}
    for name in TABLES:
        if name not in wb.sheetnames:
            out[name] = []
            continue
        rows = list(wb[name].iter_rows(values_only=True))
        if not rows:
            out[name] = []
            continue
        head = [str(h or "").strip() for h in rows[0]]
        out[name] = [dict(zip(head, [("" if c is None else str(c)).strip() for c in r])) for r in rows[1:]]
    return out


def write_xlsx():
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name in TABLES:
        rows = read_csv(name)
        ws = wb.create_sheet(name)
        head = list(rows[0].keys()) if rows else []
        if head:
            ws.append(head)
            for row in rows:
                ws.append([row.get(h, "") for h in head])
            for i, col in enumerate(head, start=1):
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(12, min(45, len(col) + 8))
            ws.freeze_panes = "A2"
    wb.save(XLSX)
    print("wrote", XLSX)


def eligible_slugs():
    with open(QUEUE, encoding="utf-8") as f:
        rows = json.load(f)["episodes"]
    return {os.path.basename(e["dir"]) for e in rows if e["status"] == "proposed"
            and not e.get("stages", {}).get("reviewed")}


def check_episode(row, facts, photos):
    bad = []
    slug = row["slug"]
    if not SLUG.match(slug):
        bad.append("%s: slug must look like 03-atal-tunnel" % slug)
    for key in ("title", "title_main", "pillar", "angle"):
        if not row.get(key):
            bad.append("%s: missing %s" % (slug, key))
    for key in CHANGE:
        if not row.get(key):
            bad.append("%s: missing required %s" % (slug, key))
    if len(facts) < 3:
        bad.append("%s: needs at least 3 facts, has %d" % (slug, len(facts)))
    if len(photos) < MIN_PHOTOS:
        bad.append("%s: needs at least %d photos so scenes do not repeat, has %d"
                   % (slug, MIN_PHOTOS, len(photos)))
    if facts and not any(STAKE.search(f.get("claim", "")) and not ADMIN.search(f.get("claim", ""))
                         for f in facts):
        bad.append("%s: no fact carries a stake for people, only measurements or administrative facts" % slug)
    for f in facts:
        if not f.get("claim"):
            bad.append("%s: a fact row has no claim" % slug)
        urls = [f.get("src1_url", ""), f.get("src2_url", "")]
        pubs = [f.get("src1_publisher", ""), f.get("src2_publisher", "")]
        if any(not u.startswith("https://") for u in urls):
            bad.append("%s: every fact needs two https source URLs: %s" % (slug, f.get("claim", "")[:60]))
        if len(set(urls)) < 2:
            bad.append("%s: the two sources must be different URLs: %s" % (slug, f.get("claim", "")[:60]))
        if any(not p for p in pubs) or len({p.lower() for p in pubs}) < 2:
            bad.append("%s: the two sources must be different publishers: %s" % (slug, f.get("claim", "")[:60]))
        if any("example.com" in u for u in urls):
            bad.append("%s: placeholder source URL left in: %s" % (slug, f.get("claim", "")[:60]))
    files = set()
    for p in photos:
        if not p.get("file") or not re.search(r"\.(jpe?g|png)$", p["file"], re.I):
            bad.append("%s: photo needs a .jpg or .png file name" % slug)
        if p.get("file") in files:
            bad.append("%s: duplicate photo file %s" % (slug, p.get("file")))
        files.add(p.get("file"))
        if not p.get("commons_page", "").startswith("https://commons.wikimedia.org/wiki/File:"):
            bad.append("%s: photo %s needs its Wikimedia Commons page" % (slug, p.get("file")))
        if not p.get("author"):
            bad.append("%s: photo %s needs an author" % (slug, p.get("file")))
        if not p.get("licence") or not p["licence"].lower().startswith(ALLOWED_LICENCE):
            bad.append("%s: photo %s licence must be CC0, CC BY, CC BY-SA, public domain or GODL, got '%s'"
                       % (slug, p.get("file"), p.get("licence")))
    return bad


def main():
    if "--xlsx" in sys.argv:
        write_xlsx()
        return 0
    strict = "--strict" in sys.argv
    if os.path.exists(XLSX) and "--from-xlsx" in sys.argv:
        tables = read_xlsx()
        print("reading content/seeds.xlsx")
    else:
        tables = {name: read_csv(name) for name in TABLES}

    by_slug = {}
    for row in tables["episodes"]:
        if row.get("slug"):
            by_slug.setdefault(row["slug"], {"row": row, "facts": [], "photos": []})
    for row in tables["facts"]:
        if row.get("slug") in by_slug:
            by_slug[row["slug"]]["facts"].append(row)
    for row in tables["photos"]:
        if row.get("slug") in by_slug:
            by_slug[row["slug"]]["photos"].append(row)

    eligible = eligible_slugs()
    problems = []
    compiled = 0
    ideas = 0
    for slug, item in sorted(by_slug.items()):
        row = item["row"]
        if slug not in eligible:
            continue
        existing = os.path.join(TOPICS, slug + ".json")
        if not item["facts"] and not item["photos"]:
            ideas += 1
            if os.path.isfile(existing):
                os.remove(existing)
            continue
        bad = check_episode(row, item["facts"], item["photos"])
        if bad:
            problems.extend(bad)
            if os.path.isfile(existing):
                os.remove(existing)
            continue
        seed = {
            "slug": slug,
            "title": row["title"],
            "title_main": row["title_main"],
            "title_sub": row.get("title_sub", ""),
            "angle": row["angle"],
            "change_over_time": {k.removeprefix("change_"): row[k] for k in CHANGE},
            "stamp": row.get("stamp", ""),
            "format": "E",
            "facts": [
                {
                    "claim": f["claim"],
                    "value": f.get("value", ""),
                    "unit": f.get("unit", ""),
                    "short": f.get("short", ""),
                    "sources": [
                        {"url": f["src1_url"], "publisher": f["src1_publisher"], "quote": f.get("src1_quote", "")},
                        {"url": f["src2_url"], "publisher": f["src2_publisher"], "quote": f.get("src2_quote", "")},
                    ],
                }
                for f in item["facts"]
            ],
            "photos": [
                {"file": p["file"], "page": p["commons_page"], "author": p["author"],
                 "licence": p["licence"], "source": "Wikimedia Commons"}
                for p in item["photos"]
            ],
            "music": MUSIC,
        }
        os.makedirs(TOPICS, exist_ok=True)
        with open(os.path.join(TOPICS, slug + ".json"), "w", encoding="utf-8") as fh:
            json.dump(seed, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        compiled += 1
        print("compiled content/topics/%s.json" % slug)

    print("compiled %d ready seed(s), %d idea row(s), %d problem(s)" % (compiled, ideas, len(problems)))
    for p in problems:
        print("PROBLEM:", p)
    # One-clause reasons per refused subject, so a subject that cannot be built stays
    # visible with the reason it was refused instead of quietly going missing.
    refused = {}
    for p in problems:
        slug, _, why = p.partition(": ")
        refused.setdefault(slug, []).append(why)
    try:
        os.makedirs(SEEDS, exist_ok=True)
        with open(GATE_REPORT, "w", encoding="utf-8") as fh:
            json.dump(refused, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        if refused:
            print("refused %d subject(s); reasons in content/seeds/gate_report.json" % len(refused))
    except OSError as e:
        print("could not write the gate report (%s); the problems above are the record" % type(e).__name__)
    if problems and strict:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
