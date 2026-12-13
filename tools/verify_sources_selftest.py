#!/usr/bin/env python3
"""The hand-checked record must not become a back door.

A publisher that refuses this machine is a fetcher problem, not a bad fact, so a source a
person or agent read elsewhere can be recorded with its exact quote. It can only ever be
the second source: a fact still needs one publisher this checker read itself.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("vs", os.path.join(ROOT, "tools", "verify_sources.py"))
vs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vs)

FACT = {"claim": "The crossing takes about an hour today.", "value": "", "unit": "", "sources": [
    {"url": "https://readable.example/a", "quote": "about an hour"},
    {"url": "https://blocked.example/b", "quote": "two minutes"}]}
HAND = {"https://blocked.example/b": {"url": "https://blocked.example/b", "quote": "two minutes",
                                     "confirmed_by": "agent", "route": "tool fetch", "confirmed_at": "2026-12-13"}}


def run(states):
    """states: url -> (state, body)"""
    original = vs.fetch
    vs.fetch = lambda url, timeout: states[url]
    try:
        checks = [vs.check_source(s, FACT, 25, HAND) for s in FACT["sources"]]
    finally:
        vs.fetch = original
    corroborated = [c for c in checks if c["outcome"] == "corroborated"]
    unresolved = [c for c in checks if c["outcome"] not in ("corroborated", "hand_checked")]
    if corroborated and not unresolved:
        return "corroborated"
    if corroborated:
        return "missing"
    if any(c["outcome"] == "hand_checked" for c in checks):
        return "unverified"
    return "blocked" if all(c["outcome"] in ("blocked", "dead") for c in checks) else "missing"


cases = [
    ("one readable plus one hand-checked passes",
     {"https://readable.example/a": ("ok", "the crossing takes about an hour"),
      "https://blocked.example/b": ("blocked", "HTTP 403")}, "corroborated"),
    ("two hand-checked and nothing readable fails",
     {"https://readable.example/a": ("blocked", "HTTP 403"),
      "https://blocked.example/b": ("blocked", "HTTP 403")}, "unverified"),
    ("a blocked source with no record still fails",
     {"https://readable.example/a": ("ok", "the crossing takes about an hour"),
      "https://blocked.example/b": ("blocked", "HTTP 403")}, "missing"),
    ("a readable page that does not carry the quote fails",
     {"https://readable.example/a": ("ok", "nothing relevant here"),
      "https://blocked.example/b": ("blocked", "HTTP 403")}, "unverified"),
]

fail = 0
for name, states, expected in cases:
    # the third case removes the record, so the blocked source counts as unresolved
    saved = dict(HAND)
    if name.startswith("a blocked source with no record"):
        HAND.clear()
    got = run(states)
    HAND.update(saved)
    ok = got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " (got %s)" % got))
    fail += 0 if ok else 1
print("%d/%d" % (len(cases) - fail, len(cases)))
sys.exit(1 if fail else 0)
