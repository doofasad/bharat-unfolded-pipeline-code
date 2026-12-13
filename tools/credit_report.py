#!/usr/bin/env python3
"""What the Sarvam credits are doing, and how long they last.

Sarvam has no balance endpoint, so the only honest way to answer "how many days left" is: a balance
the owner read off Settings > Billing at a known time (content/credit_anchor.json), minus everything
billed since then (content/usage.jsonl), divided by the recent daily burn.

Every billed call appends a line to usage.jsonl: the seed factory logs its chat calls, voice.py logs
each TTS request with its character count. Groq and Gemini free tiers log zero cost.

Prices used, from Sarvam's published rates on 2026-12-10:
  sarvam-105b   10 rupees per 1M input tokens, 25 rupees per 1M output tokens
  bulbul:v3      3 rupees per 1,000 characters

The anchor file records the balance in "credits". One credit is treated as one rupee, which is the
reading that matches the dashboard, and the report says so rather than hiding it.

Exit: 0 fine, 2 seven days or fewer left, 3 three days or fewer left, 4 no anchor or no usage yet.
"""
import json, os, sys
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANCHOR = os.path.join(ROOT, "content", "credit_anchor.json")
USAGE = os.path.join(ROOT, "content", "usage.jsonl")

PRICES = {
    "sarvam-105b": {"in_per_m": 10.0, "out_per_m": 25.0},
    "bulbul:v3": {"per_1k_chars": 3.0},
}


def parse(s):
    try:
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def cost_of(row):
    model = row.get("model", "")
    usage = row.get("usage") or {}
    if row.get("kind") == "tts":
        chars = row.get("chars") or 0
        return chars / 1000.0 * PRICES["bulbul:v3"]["per_1k_chars"], chars
    p = PRICES.get(model)
    if not p:
        return 0.0, 0            # groq, gemini: free tier
    tin, tout = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
    return (tin / 1e6) * p["in_per_m"] + (tout / 1e6) * p["out_per_m"], tin + tout


def main():
    warn = "--warn" in sys.argv
    if not os.path.exists(ANCHOR):
        print("no credit anchor yet: read the balance off Sarvam Settings > Billing and write content/credit_anchor.json")
        return 4
    anchor = json.load(open(ANCHOR, encoding="utf-8"))
    as_of = parse(anchor.get("as_of"))
    balance = float(anchor["balance"])
    rows = []
    if os.path.exists(USAGE):
        for line in open(USAGE, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    spent_since = 0.0
    by_day = {}
    calls = {"tts_chars": 0, "chat_calls": 0}
    for r in rows:
        at = parse(r.get("at"))
        if not at or (as_of and at < as_of):
            continue
        c, units = cost_of(r)
        spent_since += c
        day = at.astimezone(IST).strftime("%Y-%m-%d")
        by_day[day] = by_day.get(day, 0.0) + c
        if r.get("kind") == "tts":
            calls["tts_chars"] += units
        else:
            calls["chat_calls"] += 1
    left = balance - spent_since
    today = datetime.now(IST).date()
    days = sorted(by_day)
    # Project from the last three days that actually had a billed call; a day with no build is not
    # evidence of a low burn, and the day of the anchor is partial.
    anchor_day = as_of.astimezone(IST).strftime("%Y-%m-%d") if as_of else ""
    counted = [d for d in days if d != anchor_day] or days   # the anchor day is partial
    counted = counted[-3:]
    avg = sum(by_day[d] for d in counted) / len(counted) if counted else 0.0
    print(f"anchor      {balance:.2f} credits at {anchor.get('as_of')}")
    print(f"spent since {spent_since:.2f}  ({calls['tts_chars']} TTS chars, {calls['chat_calls']} chat calls)")
    print(f"left now    {left:.2f} credits")
    if counted:
        for d in counted:
            print(f"  {d}  {by_day[d]:.2f}")
        print(f"daily burn  {avg:.2f} over the last {len(counted)} billed day(s)")
        if avg > 0:
            dl = left / avg
            print(f"runway      {dl:.1f} days at this rate (about {(today + timedelta(days=int(dl))).isoformat()})")
        else:
            print("runway      no burn recorded yet, so no projection")
    else:
        print("no billed day since the anchor, so no projection yet")
        return 4 if warn else 0
    if avg <= 0:
        return 0
    dl = left / avg
    warn_at = anchor.get("warn_at_days") or [7, 3]
    if dl <= min(warn_at):
        print(f"WARNING: {dl:.1f} days of credits left. Top up at Sarvam Settings > Billing.")
        return 3 if warn else 0
    if dl <= max(warn_at):
        print(f"WARNING: {dl:.1f} days of credits left. Top up at Sarvam Settings > Billing.")
        return 2 if warn else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
