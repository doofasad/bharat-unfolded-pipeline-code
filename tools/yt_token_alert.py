#!/usr/bin/env python3
"""One Telegram line when the YouTube credentials stop working, and nothing when they are fine.

Called by 9-yt-token-check. Kept out of the workflow so the message is testable on its own and the
YAML stays readable.

Usage: python3 tools/yt_token_alert.py [invalid_grant|invalid_client|...]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_loop as rl

SERIES = "Bharat Unfolded"


def line(why):
    why = (why or "").strip()
    if why == "invalid_grant":
        cause = ("the Google Cloud project is in Testing, where the token dies after seven days; "
                 "publish it to production or move it to Personal mode")
    elif why == "invalid_client":
        cause = "the client ID or secret no longer matches, or the client was deleted"
    elif why.startswith("HTTP"):
        cause = "the token exchange was refused (%s)" % why
    else:
        cause = "the refresh token no longer works"
    return ("%s \u00b7 \u26a0\ufe0f YouTube upload credentials broke, %s. Posting falls back to the "
            "Apps Script poster until it is fixed; YOUTUBE-SETUP.md has the steps." % (SERIES, cause))


def main():
    text = line(sys.argv[1] if len(sys.argv) > 1 else "")
    print(text)
    ok, detail = rl.telegram(text)
    print(detail)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
