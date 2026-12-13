#!/usr/bin/env python3
"""The duel: two free models draft the same script, each reads the other's draft, and the existing
reviewer scores both. The higher score wins and becomes the episode's script.

Why this shape: one model drafting alone gives one opinion. Here Groq and Gemini draft from the same
verified facts, each is asked to find claims in the other's draft that the facts do not support, and
the reviewer that already guards the series scores both drafts. Two independent models agreeing that
a line is unsupported is a hard flag, and a hard flag kills that draft whatever it scores.

Nothing is published here. The winner is written as script.json and scenes.json exactly as the normal
writer writes them, and every later gate (facts, reviewer, sources, render) still runs on top.

Usage:  duel_script.py <episode-dir> [--dry-run] [--providers=groq,gemini]
Env:    GROQ_API_KEY, GEMINI_API_KEY, SARVAM_API_KEY (for the reviewer)
Exit:   0 winner written (or dry-run with a winner), 1 no usable draft, 2 a provider or the reviewer
        could not run
"""
import json, os, re, sys, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import draft_episode as D
import review_episode as R

IST = timezone(timedelta(hours=5, minutes=30))
GROQ_MODEL = "openai/gpt-oss-120b"
GEMINI_MODEL = "gemini-3.5-flash-lite"


def now():
    return datetime.now(IST).replace(microsecond=0).isoformat()


def log_use(kind, provider, model, usage, extra=None):
    row = {"kind": kind, "provider": provider, "model": model, "usage": usage or {}, "at": now()}
    if extra:
        row.update(extra)
    try:
        os.makedirs("content", exist_ok=True)
        with open(os.path.join("content", "usage.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:
        print("usage log skipped:", e)


UA = "BharatUnfolded/1.0 (+https://github.com/doofasad/bharat-unfolded)"


def post_json(url, body, headers, timeout=240):
    # Groq sits behind Cloudflare, which answers 403 error 1010 to Python's default User-Agent.
    headers = dict(headers, **{"User-Agent": UA})
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300].replace("\n", " ")
        raise RuntimeError("HTTP %s from %s: %s" % (e.code, url.split("?")[0].split("/")[2], detail))


def call_groq(system, user):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY not set")
    p = post_json("https://api.groq.com/openai/v1/chat/completions",
                  # gpt-oss-120b is a reasoning model: without reasoning_effort none its thinking
                  # eats the token budget and content comes back empty.
                  {"model": GROQ_MODEL, "temperature": 0.5, "max_tokens": 3000, "reasoning_effort": "low",
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                  {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    text = p["choices"][0]["message"].get("content") or ""
    log_use("duel_draft", "groq", GROQ_MODEL, p.get("usage"))
    return text


def call_gemini(system, user):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
           % (GEMINI_MODEL, key))
    p = post_json(url, {"systemInstruction": {"parts": [{"text": system}]},
                        "contents": [{"parts": [{"text": user}]}],
                        "generationConfig": {"temperature": 0.5, "maxOutputTokens": 2000}},
                  {"Content-Type": "application/json"})
    cand = (p.get("candidates") or [{}])[0]
    text = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts") or [])
    log_use("duel_draft", "gemini", GEMINI_MODEL, p.get("usageMetadata"))
    return text


PROVIDERS = {"groq": call_groq, "gemini": call_gemini}


def user_prompt(seed):
    facts = "\n".join("- %s%s" % (f["claim"], (" = " + str(f["value"]) + " " + f.get("unit", "")).rstrip())
                      for f in seed["facts"])
    return ("Topic: %s\nAngle: %s\n\nVerified facts (the only numbers you may use):\n%s\n\n"
            "Write the 9 lines now as a JSON array of strings."
            % (seed.get("title_main", ""), seed.get("angle", ""), facts))


def cross_prompt(seed, lines):
    facts = "\n".join("- %s%s" % (f["claim"], (" = " + str(f["value"]) + " " + f.get("unit", "")).rstrip())
                      for f in seed["facts"])
    numbered = "\n".join("%d. %s" % (i, l) for i, l in enumerate(lines, 1))
    return ("Verified facts:\n%s\n\nAnother writer's narration lines:\n%s\n\n"
            "Name every line that states a claim, number, date or name that the facts above do not "
            "support. Do not comment on style. Answer only as JSON: "
            '{"flags": [{"line": <number>, "why": "<short reason>"}]}. '
            "Use an empty list when every line is supported." % (facts, numbered))


def parse_flags(text):
    body = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    i, j = body.find("{"), body.rfind("}")
    if i == -1 or j <= i:
        return []
    try:
        obj = json.loads(body[i:j + 1])
    except json.JSONDecodeError:
        return []
    out = []
    for f in obj.get("flags") or []:
        if isinstance(f, dict):
            n = str(f.get("line", "")).strip()
            if n.isdigit():
                out.append({"line": int(n), "why": str(f.get("why", ""))[:200]})
    return out


def score_draft(seed, lines, title):
    """The series reviewer scores this draft. Returns score, hard flags, all flags."""
    scenes = D.build_scenes(seed, lines)
    flags = R.code_checks(lines, seed["facts"], scenes, (title,))
    used, obj = R.ask(os.environ["SARVAM_API_KEY"], seed["facts"], lines, title)
    for item in obj.get("lines") or []:
        if not isinstance(item, dict):
            continue
        verdict = str(item.get("verdict", "")).strip().lower()
        if verdict in ("", "ok"):
            continue
        n = str(item.get("n", item.get("line", ""))).strip()
        flags.append({"line": int(n) if n.isdigit() else 0, "kind": "model:" + verdict,
                      "why": str(item.get("why", ""))[:300]})
    score, _ = R.score_of(flags)
    return score, [f for f in flags if f["kind"] in R.HARD], flags, used


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    # The base writer is Gemini: the owner read the five AI sets and picked its scripts as the style
    # reference (10 Dec 2026). Groq is the second opinion, not a second draft: it reads the Gemini
    # draft and names every claim the facts do not back. The series reviewer (Sarvam) has the final
    # say. One draft, one cross-review, one review.
    provs = ["gemini"]
    cross_provs = ["groq"]
    for a in sys.argv[1:]:
        if a.startswith("--providers="):
            provs = [p for p in a.split("=", 1)[1].split(",") if p]
        if a.startswith("--cross="):
            cross_provs = [p for p in a.split("=", 1)[1].split(",") if p]
    if not args:
        print(__doc__)
        return 2
    folder = args[0].rstrip("/")
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    seed = dict(meta)
    seed.setdefault("facts", meta.get("facts") or [])
    seed.setdefault("title_main", meta.get("title_main") or meta.get("title", ""))
    if not seed["facts"]:
        print("no facts in %s/meta.json; nothing to draft from" % folder)
        return 2
    title = meta.get("title") or seed["title_main"]

    drafts, errors = {}, {}
    for name in provs:
        try:
            text = PROVIDERS[name](D.SYSTEM, user_prompt(seed))
            lines = D.parse_lines(text)
            problems = D.check_lines(seed, lines)
            drafts[name] = {"lines": lines, "problems": problems}
            print("%s drafted %d lines, %d code-check problem(s)" % (name, len(lines), len(problems)))
        except (RuntimeError, urllib.error.URLError, urllib.error.HTTPError, SystemExit) as e:
            errors[name] = str(e)[:300]
            print("%s did not answer: %s" % (name, errors[name]))
    if not drafts:
        print("no provider produced a draft; nothing written")
        return 2
    if len(drafts) == 1:
        print("one draft, as configured: Gemini writes it, Groq cross-reviews it, the reviewer scores it")

    for name, d in drafts.items():
        others = [o for o in cross_provs if o != name]
        d["cross"] = []
        if not others:
            print("%s has no second opinion configured; cross-review skipped" % name)
        for reviewer in others:
            try:
                text = PROVIDERS[reviewer](D.SYSTEM, cross_prompt(seed, d["lines"]))
                found = parse_flags(text)
                log_use("duel_cross", reviewer, GROQ_MODEL if reviewer == "groq" else GEMINI_MODEL, {})
                d["cross"].append({"reviewer": reviewer, "of": name, "flags": found})
                print("%s cross-reviewed the %s draft: %d flag(s)" % (reviewer, name, len(found)))
            except Exception as e:
                print("%s could not cross-review the %s draft: %s" % (reviewer, name, str(e)[:200]))

    for name, d in drafts.items():
        score, hard, flags, used = score_draft(seed, d["lines"], title)
        official = {f["line"] for f in flags if f["line"]}
        agreed = set()
        for c in d["cross"]:
            for f in c["flags"]:
                if f["line"] in official:
                    agreed.add(f["line"])
        d.update({"score": score, "hard": hard, "flags": flags, "reviewer_model": used,
                  "agreed_hard_lines": sorted(agreed)})
        print("%s scored %d, %d hard flag(s), %d line(s) flagged by both models"
              % (name, score, len(hard), len(agreed)))

    usable = {n: d for n, d in drafts.items() if not d["hard"] and not d["agreed_hard_lines"]}
    ranked = sorted(usable.items(), key=lambda kv: -kv[1]["score"])
    result = {"at": now(), "episode": folder, "base": provs, "cross": cross_provs, "errors": errors,
              "drafts": {n: {"score": d["score"], "hard": d["hard"], "problems": d["problems"],
                             "agreed_hard_lines": d["agreed_hard_lines"], "cross": d["cross"],
                             "lines": d["lines"]} for n, d in drafts.items()},
              "winner": ranked[0][0] if ranked else None,
              "reason": ("highest score with no hard flag" if ranked
                         else "every draft carried a hard flag, so nothing is written")}
    if ranked:
        result["winning_score"] = ranked[0][1]["score"]
        if len(ranked) > 1:
            result["margin"] = ranked[0][1]["score"] - ranked[1][1]["score"]
    print("winner:", result["winner"] or "none", "-", result["reason"])
    with open(os.path.join(folder, "duel.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    if dry:
        print("dry run: duel.json written, script.json left alone")
        return 0 if ranked else 1
    if not ranked:
        return 1
    winner, d = ranked[0]
    with open(os.path.join(folder, "script.json"), "w", encoding="utf-8") as f:
        json.dump(d["lines"], f, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "scenes.json"), "w", encoding="utf-8") as f:
        json.dump(D.build_scenes(seed, d["lines"]), f, ensure_ascii=False, indent=1)
    print("wrote script.json and scenes.json from the %s draft" % winner)
    return 0


if __name__ == "__main__":
    sys.exit(main())
