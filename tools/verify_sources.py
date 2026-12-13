#!/usr/bin/env python3
"""Check an episode's facts against its sources, live, before anything is built.

Whoever filled the seed row (the owner, ChatGPT, Claude, Gemini or this agent), the same
check runs: for every fact, fetch both source URLs and look for the fact's figure, or for
the exact quote the row carries for that source, in the page text. A fact passes when at
least one of its two sources contains it.

Per source the outcome is:
  corroborated  the page loaded and contains the figure or the quote
  missing       the page loaded but the figure or quote is not in it
  blocked       the page refused or timed out, so it proves nothing either way
  hand_checked  the page refuses this machine, and a person or agent read it elsewhere and
                recorded the exact quote in content/seeds/hand_checked_sources.json

A fact passes when at least one of its sources was corroborated by this checker AND every
other source is either corroborated or hand-checked with its quote. A hand-checked entry
can never be the only evidence: two hand-checked sources and nothing readable fails, so a
publisher refusing this machine is recorded honestly instead of being read as a bad fact,
and the record cannot become a way around the two-publisher rule.

Exit 1 unless every fact passes.
Writes episodes/NN-slug/source_check.json with what was found where.

Usage: python3 tools/verify_sources.py episodes/NN-slug [--timeout 25] [--allow-blocked]
"""
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; bharat-unfolded-check/1.0; +https://github.com/doofasad/bharat-unfolded)"
MONTHS = ("january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december")


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(4_000_000)
            charset = r.headers.get_content_charset() or "utf-8"
            return "ok", raw.decode(charset, "replace")
    except urllib.error.HTTPError as e:
        return ("blocked" if e.code in (401, 403, 429, 503) else "dead"), "HTTP %s" % e.code
    except Exception as e:  # timeouts, TLS, DNS
        return "blocked", str(e)[:120]


def text_of(page):
    page = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    page = html.unescape(page)
    return re.sub(r"\s+", " ", page).strip()


def squeeze(s):
    s = re.sub(r"\s+", " ", s).strip().casefold()
    # Wikipedia leaves a space before a citation-stripped full stop ("Manali . Some"), so
    # compare with spaces before punctuation removed.
    return re.sub(r"\s+([.,;:!?)\]])", r"\1", s)


def needles(fact):
    """The strings that would show this fact on a page."""
    out = set()
    value = str(fact.get("value", "")).strip()
    unit = str(fact.get("unit", "")).strip()
    if value:
        out.add(value)
        out.add(value.replace(",", ""))
        if unit:
            out.add(value + unit)
            out.add(value + " " + unit.strip())
    if not out:
        out.update(re.findall(r"\d[\d,.]*", fact.get("claim", "")))
    low = value.lower()
    for month in MONTHS:
        if month in low:
            year = re.search(r"(19|20)\d{2}", low)
            if year:
                out.add("%s %s" % (month, year.group(0)))
                out.add("%s %s" % (year.group(0), month))
    return {squeeze(x) for x in out if x}


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAND_CHECKED = os.path.join(ROOT, "content", "seeds", "hand_checked_sources.json")


def hand_checked(slug):
    """Sources a person or agent read elsewhere, keyed by episode slug, quote included."""
    if not os.path.exists(HAND_CHECKED):
        return {}
    try:
        with open(HAND_CHECKED, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {entry["url"]: entry for entry in data.get(slug, []) if entry.get("url") and entry.get("quote")}


def check_source(source, fact, timeout, hand=None):
    url = source["url"] if isinstance(source, dict) else source
    quote = source.get("quote", "") if isinstance(source, dict) else ""
    state, body = fetch(url, timeout)
    if state != "ok":
        entry = (hand or {}).get(url)
        if entry:
            return {"url": url, "outcome": "hand_checked",
                    "detail": "%s; read by %s via %s on %s" % (body, entry.get("confirmed_by", "?"),
                                                               entry.get("route", "?"), entry.get("confirmed_at", "?"))}
        return {"url": url, "outcome": state, "detail": body}
    page = squeeze(text_of(body))
    if quote:
        if squeeze(quote) in page:
            return {"url": url, "outcome": "corroborated", "detail": "quote found"}
        # a stale or paraphrased quote must not block a fact the page still carries
        found = [n for n in needles(fact) if n and n in page]
        if found:
            return {"url": url, "outcome": "corroborated",
                    "detail": "quote not found but figure is: " + ", ".join(found[:3])}
        return {"url": url, "outcome": "missing", "detail": "quote not found"}
    found = [n for n in needles(fact) if n and n in page]
    return {"url": url, "outcome": "corroborated" if found else "missing",
            "detail": ("found: " + ", ".join(found[:3])) if found else "figure not found"}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = sys.argv[1]
    timeout = 25
    if "--timeout" in sys.argv:
        timeout = int(sys.argv[sys.argv.index("--timeout") + 1])
    allow_blocked = "--allow-blocked" in sys.argv
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    slug = os.path.basename(os.path.normpath(folder))
    hand = hand_checked(slug)

    results = []
    failed = 0
    for fact in meta["facts"]:
        checks = [check_source(s, fact, timeout, hand) for s in fact["sources"]]
        corroborated = [c for c in checks if c["outcome"] == "corroborated"]
        unresolved = [c for c in checks if c["outcome"] not in ("corroborated", "hand_checked")]
        if corroborated and not unresolved:
            status = "corroborated"
        elif corroborated:
            status = "missing"
        elif any(c["outcome"] == "hand_checked" for c in checks):
            status = "unverified"   # hand-checked only: the record cannot stand alone
        elif all(c["outcome"] in ("blocked", "dead") for c in checks):
            status = "blocked"
        else:
            status = "missing"
        if status != "corroborated" and not (allow_blocked and status == "blocked"):
            failed += 1
        results.append({"claim": fact["claim"], "value": fact.get("value", ""), "status": status, "checks": checks})
        print("%-12s %s" % (status.upper(), fact["claim"][:80]))
        for c in checks:
            print("             %-12s %s (%s)" % (c["outcome"], c["url"][:95], c["detail"]))

    out = {"checked_at": __import__("datetime").datetime.utcnow().isoformat(timespec="seconds") + "Z",
           "facts": results, "failed": failed}
    with open(os.path.join(folder, "source_check.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("SOURCE CHECK:", "OK" if failed == 0 else "BLOCKED (%d fact(s) not corroborated)" % failed)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
