#!/usr/bin/env python3
"""The day's post claim: one file, one writer, and git push as the lock.

Three layers can start a post (0-daily's own crons, the watchdog dispatching 0-daily, and an external
trigger dispatching 0-daily). They all end in the same workflow, but a guard that only *reads* the
queue can be read twice before either run writes, so reading is not a claim. This file makes the
claim atomic:

  claim    write content/day-claim.json for today and push it. A push that is rejected because the
           remote moved means another run wrote first: pull, re-read, and lose. Only one push can
           win, because git refuses a non-fast-forward.
  check    exit 3 when today is posted, or when another run holds today's claim and it is younger
           than the stale timeout (a run that died mid-post must not block the day forever).
  release  mark the claim posted once the queue row is written.

State file: content/day-claim.json
  {"date": "2026-12-11", "state": "posting"|"posted", "by": "<run id or name>", "at": "<iso>"}

Exit codes: 0 free / claim won, 3 posted or held by someone else, 4 the claim could not be pushed.

Usage: python3 tools/day_claim.py check | claim [--by NAME] | release [--by NAME] | abandon [--by NAME]

  release  the post happened: the claim is finished and marked posted
  abandon  the run failed: the day goes back to free at once, so a retry does not wait 90 minutes
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAIM = os.path.join(ROOT, "content", "day-claim.json")
QUEUE = os.path.join(ROOT, "content", "queue.json")
STALE_MINUTES = 90


def now():
    return datetime.now(IST).replace(microsecond=0)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def posted_today():
    today = now().strftime("%Y-%m-%d")
    q = load(QUEUE, {"episodes": []})
    return [e for e in q.get("episodes", []) if str(e.get("posted_at", "")).startswith(today)]


def claim_state():
    c = load(CLAIM, {})
    if c.get("date") != now().strftime("%Y-%m-%d"):
        return None
    # A finished claim holds nothing. Before 11 Dec 2026 a failed run called release, which wrote
    # state "posted", and every later attempt for the next 90 minutes was told another run held the
    # day. A claim only blocks while it is still in progress.
    if c.get("state") in ("posted", "free"):
        return None
    try:
        at = datetime.fromisoformat(str(c.get("at")))
    except (TypeError, ValueError):
        return None
    if now() - at > timedelta(minutes=STALE_MINUTES):
        return None                      # stale: a run that died must not block the day
    return c


def git(*args):
    return subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, text=True)


def write_claim(state, by):
    with open(CLAIM, "w", encoding="utf-8") as f:
        json.dump({"date": now().strftime("%Y-%m-%d"), "state": state, "by": by,
                   "at": now().isoformat()}, f, indent=1)


def push_claim(message):
    git("add", "content/day-claim.json")
    git("commit", "-m", message)
    r = git("push")
    if r.returncode == 0:
        return True
    # someone pushed first: bring the remote in and look again
    git("pull", "--rebase", "--autostash")
    return False


def cmd_check():
    done = posted_today()
    if done:
        print("today is posted: %s %s" % (done[0].get("dir"), done[0].get("video_url", "")))
        return 3
    held = claim_state()
    if held:
        print("another run holds today's claim: %s at %s" % (held.get("by"), held.get("at")))
        return 3
    print("today is free to claim")
    return 0


def cmd_claim(by):
    rc = cmd_check()
    if rc != 0:
        return 3
    write_claim("posting", by)
    if push_claim("claim: %s starts today's post (%s)" % (by, now().strftime("%Y-%m-%d %H:%M"))):
        print("claim won: %s" % by)
        return 0
    held = claim_state()
    print("claim lost: %s" % ("another run holds it (%s)" % held.get("by") if held else "push did not land"))
    return 3


def cmd_release(by):
    write_claim("posted", by)
    if not push_claim("claim: %s finished today's post" % by):
        print("YouTube upload is confirmed but the day claim could not be pushed", file=sys.stderr)
        return 4
    print("claim released as posted")
    return 0


def cmd_abandon(by):
    """Give the day back after a failure, so the next attempt can start at once instead of waiting out
    the 90 minute staleness timeout. This is not the same as release: nothing was posted."""
    write_claim("free", by)
    push_claim("claim: %s gave today's claim back after a failure" % by)
    print("claim abandoned as free; the day can be claimed again now")
    return 0


def main():
    args = [a for a in sys.argv[1:]]
    by = os.environ.get("GITHUB_RUN_ID") or os.environ.get("USER") or "pipeline"
    if "--by" in args:
        by = args[args.index("--by") + 1]
    cmd = args[0] if args else ""
    if cmd == "check":
        return cmd_check()
    if cmd == "claim":
        return cmd_claim(by)
    if cmd == "release":
        return cmd_release(by)
    if cmd == "abandon":
        return cmd_abandon(by)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
