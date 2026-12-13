#!/usr/bin/env python3
"""What one draft actually costs, measured rather than guessed.

Makes the real calls the pipeline makes, on a throwaway copy of an episode that already has verified
facts, reads the token counts the providers return, and prices them at Sarvam's published rates
(content/credit_anchor.json and credit_report.py use the same table).

Measured per run:
  writer (Sarvam 105B)      the paid path the daily run uses today
  writer (Gemini)           the free base the duel uses
  cross-review (Groq)       the second opinion, on the Gemini draft
  reviewer (Sarvam 105B)    the final say, on the Gemini draft
  speech (Bulbul v3)        characters of narration in the draft, priced at 3 rupees per 1,000

Nothing is written into the repo: the draft goes to a temp copy, the reviewer's log is off, and only
content/usage.jsonl (the billing record) gains its lines, exactly as a real run would.

Usage: python3 tools/burn_probe.py episodes/03-atal-tunnel [--per-day 5]
Env:   SARVAM_API_KEY, GROQ_API_KEY, GEMINI_API_KEY
Exit:  0 measured, 2 a call could not be made (the table says which)
"""
import json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.chdir(ROOT)

import draft_episode as D
import duel_script as U
import review_episode as R

USAGE = os.path.join(ROOT, "content", "usage.jsonl")

# Sarvam's published pay-as-you-go rates, read on 10 Dec 2026 (sarvam.ai/pricing):
#   Sarvam 105B introductory  Rs 10.00 per 1M input, Rs 25.00 per 1M output
#   Bulbul v3                 Rs 3.00 per 1,000 characters
PRICE = {"sarvam-105b": (10.0, 25.0), "gemma4": (35.0, 90.0), "bulbul:v3": 3.0 / 1000.0}
# Groq and Gemini are on their free tiers here, so they cost nothing. Their paid list rates are kept
# for the day that changes: Groq gpt-oss-120b and Gemini Flash-Lite, US dollars per 1M tokens.
PAID_IF_NOT_FREE = {"groq": (0.15, 0.60), "gemini": (0.10, 0.40)}


def gemini_snake(system, user):
    """The same Gemini call with system_instruction spelled the other way, for the day the API
    rejects one spelling. Logs its usage like the main path."""
    import urllib.request
    key = os.environ["GEMINI_API_KEY"]
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
           % (U.GEMINI_MODEL, key))
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": 2000}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": U.UA}, method="POST")
    with urllib.request.urlopen(req, timeout=240) as r:
        p = json.load(r)
    U.log_use("duel_draft", "gemini", U.GEMINI_MODEL, p.get("usageMetadata"))
    cand = (p.get("candidates") or [{}])[0]
    return "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts") or [])


def rows():
    if not os.path.exists(USAGE):
        return []
    out = []
    for line in open(USAGE, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def tokens(row):
    u = row.get("usage") or {}
    tin = u.get("prompt_tokens") or u.get("promptTokenCount") or 0
    tout = u.get("completion_tokens") or u.get("candidatesTokenCount") or 0
    return int(tin), int(tout)


def rupees(model, tin, tout):
    p = PRICE.get(model)
    if not p or not isinstance(p, tuple):
        return 0.0
    return tin / 1e6 * p[0] + tout / 1e6 * p[1]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    per_day = 5
    for a in sys.argv[1:]:
        if a.startswith("--per-day="):
            per_day = int(a.split("=", 1)[1])
    if not args:
        print(__doc__)
        return 2
    folder = args[0].rstrip("/")
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    seed = dict(meta)
    seed.setdefault("facts", meta.get("facts") or [])
    seed.setdefault("title_main", meta.get("title_main") or meta.get("title", ""))
    if not seed["facts"]:
        print("no verified facts in %s/meta.json: nothing to draft from" % folder)
        return 2
    title = meta.get("title") or seed["title_main"]
    before = len(rows())
    steps, failed = [], []

    def step(name, fn):
        try:
            got = fn()
            print("done: %s" % name)
            return got
        except BaseException as e:          # a missing key raises SystemExit, not an Exception
            failed.append("%s: %s" % (name, str(e)[:200]))
            print("FAILED: %s: %s" % (name, str(e)[:200]))
            return None

    # 1. the paid writer the daily run uses today
    sar_lines = step("writer sarvam-105b", lambda: D.ask_model(seed))
    # 2. the free base the duel uses, same SYSTEM prompt and same facts
    gem_text = step("writer gemini", lambda: U.call_gemini(D.SYSTEM, U.user_prompt(seed)))
    if not gem_text:
        # the REST API has accepted both spellings of the system instruction over time; try the other
        # one before calling it a failure
        gem_text = step("writer gemini (snake_case)", lambda: gemini_snake(D.SYSTEM, U.user_prompt(seed)))
    gem_lines = D.parse_lines(gem_text) if gem_text else None
    # 3. the second opinion on the Gemini draft
    if gem_lines:
        step("cross-review groq", lambda: U.call_groq(D.SYSTEM, U.cross_prompt(seed, gem_lines)))
    # 4. the reviewer, on a throwaway copy so no repo file changes
    review = None
    if gem_lines:
        tmp = tempfile.mkdtemp(prefix="burn-probe-")
        probe = os.path.join(tmp, os.path.basename(folder))
        shutil.copytree(folder, probe)
        json.dump(gem_lines, open(os.path.join(probe, "script.json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
        os.environ["REVIEW_NO_LOG"] = "1"        # do not put a probe score in the real review log
        review = step("reviewer sarvam-105b", lambda: R.ask(
            os.environ["SARVAM_API_KEY"], seed["facts"], gem_lines, title))
        shutil.rmtree(tmp, ignore_errors=True)

    new = rows()[before:]
    print("\n--- calls this run ---")
    measured = {}
    for row in new:
        tin, tout = tokens(row)
        kind, model = row.get("kind"), row.get("model") or row.get("provider")
        cost = rupees(model, tin, tout)
        if kind == "tts":
            print("%-18s %-14s %6d chars  Rs %.4f" % (kind, model, row.get("chars") or 0, cost))
            measured[kind] = cost
            continue
        print("%-18s %-14s %6d in / %6d out  Rs %.4f" % (kind, model, tin, tout, cost))
        measured[kind] = measured.get(kind, 0.0) + cost
        measured[kind + ":tokens"] = (tin, tout)

    # speech: the characters the voice will bill for, from the draft the pipeline would keep
    narr = D.narration_indices(gem_lines) if gem_lines else []
    chars = sum(len(gem_lines[i]) for i in narr)
    speech = chars * PRICE["bulbul:v3"]

    paid_path = measured.get("writer_chat", 0.0) + measured.get("reviewer_chat", 0.0)
    free_path = measured.get("reviewer_chat", 0.0)
    print("\n--- per draft ---")
    print("paid writer + reviewer          Rs %.4f" % paid_path)
    print("gemini base + groq cross + reviewer Rs %.4f" % free_path)
    print("narration for speech            %d chars, Rs %.4f per posted episode" % (chars, speech))
    print("\n--- at %d drafts a day ---" % per_day)
    print("drafting, paid writer path      Rs %.2f a day, Rs %.0f a month" % (paid_path * per_day, paid_path * per_day * 30))
    print("drafting, gemini base path      Rs %.2f a day, Rs %.0f a month" % (free_path * per_day, free_path * per_day * 30))
    print("speech, one posted episode      Rs %.2f a day, Rs %.0f a month" % (speech, speech * 30))
    # drafting happens per draft, speech happens once per posted episode: the day's total is
    # per_day drafts plus one voice, not five voices
    paid_day, free_day = paid_path * per_day + speech, free_path * per_day + speech
    print("all in, paid writer path        Rs %.2f a day, Rs %.0f a month" % (paid_day, paid_day * 30))
    print("all in, gemini base path        Rs %.2f a day, Rs %.0f a month" % (free_day, free_day * 30))
    if failed:
        print("\nnot measured: " + "; ".join(failed))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
