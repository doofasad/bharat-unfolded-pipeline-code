#!/usr/bin/env python3
"""Check the seed gate refuses what cannot be built, and passes what can.

The gate exists because a subject picked for its numbers can carry only
measurements and administrative facts. Such a packet compiles, then the writer
produces a specification sheet and the style gate rejects it every time. The
gate refuses the packet instead, with a one-clause reason, and the subject stays
on the list for a decision.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("seed_from_sheet", os.path.join(ROOT, "tools", "seed_from_sheet.py"))
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)

ROW = {"slug": "99-test-subject", "title": "T", "title_main": "T", "title_sub": "", "pillar": "bridge",
       "angle": "a test angle", "change_before": "before", "change_after": "after",
       "change_duration": "twenty years"}


def fact(claim):
    return {"claim": claim, "src1_url": "https://a.example.org/x", "src1_publisher": "A",
            "src2_url": "https://b.example.org/y", "src2_publisher": "B"}


def photos(n):
    return [{"file": "p%d.jpg" % i, "commons_page": "https://commons.wikimedia.org/wiki/File:P%d.jpg" % i,
             "author": "Someone", "licence": "CC BY 4.0"} for i in range(n)]


STAKE_FACTS = [fact("Villagers were cut off every monsoon until the bridge opened."),
               fact("The bridge is 1.2 km long."), fact("It opened in 1998.")]

cases = []

# 1. A subject with a stake, a change over time and enough photos compiles.
cases.append(("a complete subject compiles", ROW, STAKE_FACTS, photos(6), []))

# 2. Administrative facts only: refused, with a one-clause reason.
admin = [fact("It became a UNESCO World Heritage Site in 2021."),
         fact("It was India's 40th World Heritage Site."),
         fact("The site is 1,500 years old.")]
cases.append(("administrative facts only are refused", ROW, admin, photos(6),
              ["no fact carries a stake for people"]))

# 3. Too few photos: refused, because scenes would repeat.
cases.append(("five photos are refused", ROW, STAKE_FACTS, photos(5), ["needs at least 6 photos"]))

# 4. No change over time: refused.
row_no_change = dict(ROW, change_after="")
cases.append(("no change over time is refused", row_no_change, STAKE_FACTS, photos(6),
              ["missing required change_after"]))

# 5. A measurement dressed as a stake is still not a stake.
measurements = [fact("The bridge is 1.2 km long."), fact("The deck is 12 metres wide."),
                fact("The tower is 180 metres tall.")]
cases.append(("measurements only are refused", ROW, measurements, photos(6),
              ["no fact carries a stake for people"]))

# 6. Money and odds against are stakes too: a cost figure or a first attempt is not
#    an administrative fact, and a seed built on one can carry a story.
cost = [fact("The whole mission was budgeted at about Rs 450 crore, a fraction of other Mars missions."),
        fact("India reached Mars orbit on its first attempt, where other countries had failed."),
        fact("The spacecraft carried five instruments.")]
cases.append(("a cost and a first attempt are stakes", ROW, cost, photos(6), []))

# 7. A superlative listing is administrative, not a stake.
listing = [fact("It is the tallest dam in India."), fact("It is the 40th World Heritage Site."),
           fact("It was inaugurated in 2006.")]
cases.append(("a superlative listing is refused", ROW, listing, photos(6),
              ["no fact carries a stake for people"]))

fail = 0
for name, row, facts, pics, expected in cases:
    bad = seed.check_episode(row, facts, pics)
    hit = all(any(want in b for b in bad) for want in expected) and (expected or not bad)
    print(("PASS " if hit else "FAIL ") + name)
    if not hit:
        fail += 1
        print("   expected %r, got %r" % (expected, bad))
print("%d/%d" % (len(cases) - fail, len(cases)))
sys.exit(1 if fail else 0)
