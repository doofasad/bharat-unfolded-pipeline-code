#!/usr/bin/env python3
"""One structured line per pipeline step, written to a dated file in the repo.

Why a file in the repo: a GitHub run's log expires with the run, and the run is exactly what you want
to read a day later when a post went missing. These lines outlive the run, can be grepped, and rotate.

A line is JSON, one per step:
  {"ts":"2026-12-11T18:20:11+05:30","date":"2026-12-11","run":"48784257988","episode":"03-atal-tunnel",
   "step":"Post to YouTube","outcome":"failure","seconds":617.2,"detail":"HTTP 400: Bad Request"}

Rotation: logs/ holds the newest KEEP_DAYS dated files; older ones are deleted on every write. Rotation
runs from the same step as the write, which is scheduled with `if: always()`, so it happens on failed
runs too.

Never fatal: every operation is wrapped, and a logging failure prints one line and returns 0. Logging is
never allowed to be the reason a build fails.

No secrets: values are redacted before they are written. A token, key, password, bearer header or a
signed URL query is replaced with ***; long base64/hex blobs are dropped to their length.

Usage:
  python3 tools/steplog.py --from-run RUN_ID [--episode DIR]   read a run's steps from the API and log them
  python3 tools/steplog.py --line STEP OUTCOME --episode DIR [--seconds N] [--detail TEXT]
  python3 tools/steplog.py --recent [N]                        the last N failure lines, for the Logs button
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(ROOT, "logs")
KEEP_DAYS = 14

SECRET_PATTERNS = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}"), r"\1***"),
    (re.compile(r"(?i)((?:token|key|secret|password|sig|signature)=)[^&\s\"']{6,}"), r"\1***"),
    (re.compile(r"(?i)(api[_-]?subscription-key[\"']?\s*[:=]\s*)[^,\s\"'}]{6,}"), r"\1***"),
    (re.compile(r"\b[A-Za-z0-9+/]{120,}={0,2}\b"), lambda m: "<redacted %d chars>" % len(m.group(0))),
    (re.compile(r"\b[0-9a-fA-F]{40,}\b"), lambda m: "<redacted %d hex chars>" % len(m.group(0))),
]


def now():
    return datetime.now(IST).replace(microsecond=0)


def redact(text):
    out = str(text or "")
    for pattern, repl in SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out[:500]


def path_for(day):
    return os.path.join(LOGS, "%s.jsonl" % day)


def rotate():
    """Keep the newest KEEP_DAYS files. Runs on every write, including from a failed run."""
    try:
        if not os.path.isdir(LOGS):
            return
        files = sorted(f for f in os.listdir(LOGS) if re.match(r"^\d{4}-\d{2}-\d{2}\.jsonl$", f))
        for name in files[:-KEEP_DAYS] if len(files) > KEEP_DAYS else []:
            os.remove(os.path.join(LOGS, name))
    except Exception as e:
        print("steplog rotate skipped: %s" % str(e)[:120])


def write(lines):
    if not lines:
        return 0
    try:
        os.makedirs(LOGS, exist_ok=True)
        day = now().strftime("%Y-%m-%d")
        with open(path_for(day), "a", encoding="utf-8") as f:
            for line in lines:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        rotate()
        print("steplog: wrote %d line(s) to logs/%s.jsonl" % (len(lines), day))
    except Exception as e:
        print("steplog write skipped: %s" % str(e)[:120])
    return 0


def line(step, outcome, episode="", seconds=None, detail="", run=None):
    return {"ts": now().isoformat(), "date": now().strftime("%Y-%m-%d"),
            "run": run or os.environ.get("GITHUB_RUN_ID") or "", "episode": episode or "",
            "step": step, "outcome": outcome,
            "seconds": round(float(seconds), 1) if seconds is not None else None,
            "detail": redact(detail)}


def from_run(run_id, episode=""):
    """Read the run's own steps from the Actions API: name, conclusion and real duration."""
    try:
        out = subprocess.run(["gh", "api", "repos/%s/actions/runs/%s/jobs" % (os.environ.get("GITHUB_REPOSITORY", ""), run_id)],
                             capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            print("steplog: could not read the run: %s" % (out.stderr or out.stdout)[:160])
            return 0
        data = json.loads(out.stdout)
    except Exception as e:
        print("steplog: could not read the run: %s" % str(e)[:120])
        return 0
    lines = []
    for job in data.get("jobs") or []:
        for step in job.get("steps") or []:
            started, done = step.get("started_at"), step.get("completed_at")
            secs = None
            try:
                if started and done:
                    fmt = "%Y-%m-%dT%H:%M:%SZ"
                    secs = (datetime.strptime(done, fmt) - datetime.strptime(started, fmt)).total_seconds()
            except Exception:
                secs = None
            outcome = step.get("conclusion") or step.get("status") or "unknown"
            if step.get("status") != "completed":
                continue
            lines.append(line(step.get("name", "?"), outcome, episode, secs,
                              "job %s" % job.get("name", ""), run=run_id))
    return write(lines)


def recent(n=8):
    """The most recent failure lines, newest first, across the kept files. For the Logs button."""
    rows = []
    try:
        if os.path.isdir(LOGS):
            for name in sorted(os.listdir(LOGS)):
                if not name.endswith(".jsonl"):
                    continue
                for raw in open(os.path.join(LOGS, name), encoding="utf-8"):
                    try:
                        row = json.loads(raw)
                    except ValueError:
                        continue
                    if str(row.get("outcome")) not in ("success", "skipped", "completed"):
                        rows.append(row)
    except Exception as e:
        print("steplog recent failed: %s" % str(e)[:120])
    rows.sort(key=lambda r: str(r.get("ts")), reverse=True)
    return rows[:int(n)]


def arg(name, default=""):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def main():
    try:
        if "--from-run" in sys.argv:
            return from_run(arg("--from-run"), arg("--episode"))
        if "--line" in sys.argv:
            return write([line(arg("--line"), arg("--outcome", "info"), arg("--episode"),
                               arg("--seconds") or None, arg("--detail"))])
        if "--recent" in sys.argv:
            for row in recent(arg("--n", "8")):
                print("%s · %s · %s · %s · %s" % (row.get("ts", ""), row.get("episode", "") or "-",
                                                  row.get("step", ""), row.get("outcome", ""),
                                                  (row.get("detail") or "")[:120]))
            return 0
        print(__doc__)
        return 2
    except Exception as e:                      # logging must never fail a build
        print("steplog skipped: %s" % str(e)[:160])
        return 0


if __name__ == "__main__":
    sys.exit(main())
