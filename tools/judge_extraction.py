#!/usr/bin/env python3
"""Judge the 50 scripts from the five AI documents by the pipeline's own reviewer rules.

Why this shape: a score is only worth something if it is the score the pipeline would give. So the
code checks, the hard-flag list, the deductions and the pass mark are imported from
tools/review_episode.py, not re-written here. Only the model pass is different: two free providers
(Groq and Gemini) instead of the paid Sarvam reviewer, so scoring 50 scripts costs nothing.

Where a script's topic has a seed with verified facts in the repo, the judge gets those facts and its
accuracy verdicts mean what they mean in the pipeline. Where it does not, the entry is marked
style_only, the unsupported-number check is skipped, and the judge is told not to use the accuracy
verdicts. Nothing is invented for those three scripts.

Writes content/reference/ai-script-scores.json, one entry per script, resumable: a run that dies
halfway keeps everything it scored and the next run picks up the rest.

Usage:
  python3 tools/judge_extraction.py                    # judge every script, both providers
  python3 tools/judge_extraction.py --providers groq   # one provider
  python3 tools/judge_extraction.py --only ChatGPT:3   # one script
  python3 tools/judge_extraction.py --force            # re-judge what is already scored
  python3 tools/judge_extraction.py --dry              # code checks only, no API calls, no write
Env: GROQ_API_KEY, GEMINI_API_KEY
"""
import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import review_episode as R  # noqa: E402  the pipeline's own rules, score and pass mark

IST = timezone(timedelta(hours=5, minutes=30))
DATA = os.path.join(ROOT, "content", "reference", "ai-scripts.json")
OUT = os.path.join(ROOT, "content", "reference", "ai-script-scores.json")
GROQ_MODEL = "openai/gpt-oss-120b"
GEMINI_MODEL = "gemini-3.5-flash-lite"
MODEL = {"groq": GROQ_MODEL, "gemini": GEMINI_MODEL}
UA = "BharatUnfolded/1.0 (+https://github.com/doofasad/bharat-unfolded)"
MIN_GAP = {"groq": 2.6, "gemini": 4.6}          # free-tier pacing: 30 rpm and 15 rpm
MAX_TOKENS = 3000

# Which seed each AI topic is about. The pipeline holds a verified fact list for these, and that list
# is what the judge is given. Anything not listed here has no seed, so its accuracy is not judged.
SEED = {
    ("ChatGPT", 1): "04-mumbai-trans-harbour-link", ("ChatGPT", 2): "12-tehri-dam",
    ("ChatGPT", 3): "28-chandrayaan-3", ("ChatGPT", 4): "33-statue-of-unity",
    ("ChatGPT", 5): "30-ins-vikrant", ("ChatGPT", 6): "06-dhola-sadiya-bridge",
    ("ChatGPT", 7): "03-atal-tunnel", ("ChatGPT", 8): "05-bogibeel-bridge",
    ("ChatGPT", 9): "37-brihadeeswara-temple", ("ChatGPT", 10): "09-vizhinjam-port",
    ("Grok", 1): "03-atal-tunnel", ("Grok", 2): "33-statue-of-unity",
    ("Grok", 3): "05-bogibeel-bridge", ("Grok", 4): "38-pir-panjal-tunnel",
    ("Grok", 5): "12-tehri-dam", ("Grok", 6): "39-bandra-worli-sea-link",
    ("Grok", 7): "06-dhola-sadiya-bridge", ("Grok", 8): "40-kailasa-temple-ellora",
    ("Grok", 9): "41-iron-pillar-delhi", ("Grok", 10): "42-chand-baori",
    ("Gemini", 1): "01-chenab-bridge", ("Gemini", 2): "40-kailasa-temple-ellora",
    ("Gemini", 3): "43-pslv-c37-104-satellites", ("Gemini", 4): "44-lonar-crater-lake",
    ("Gemini", 5): "03-atal-tunnel", ("Gemini", 6): "45-living-root-bridges",
    ("Gemini", 7): "30-ins-vikrant", ("Gemini", 8): "41-iron-pillar-delhi",
    ("Gemini", 9): "46-dholavira-reservoirs",
    ("Wabi", 1): "03-atal-tunnel", ("Wabi", 2): "05-bogibeel-bridge",
    ("Wabi", 3): "38-pir-panjal-tunnel", ("Wabi", 4): "48-kolkata-underwater-metro",
    ("Wabi", 5): "12-tehri-dam", ("Wabi", 6): "14-bhakra-nangal",
    ("Wabi", 7): "46-dholavira-reservoirs", ("Wabi", 8): "49-rani-ki-vav",
    ("Wabi", 9): "28-chandrayaan-3", ("Wabi", 10): "50-mangalyaan",
    ("Thaura", 1): "03-atal-tunnel", ("Thaura", 2): "33-statue-of-unity",
    ("Thaura", 3): "04-mumbai-trans-harbour-link", ("Thaura", 4): "12-tehri-dam",
    ("Thaura", 5): "28-chandrayaan-3", ("Thaura", 6): "06-dhola-sadiya-bridge",
    ("Thaura", 7): "40-kailasa-temple-ellora", ("Thaura", 10): "30-ins-vikrant",
}
# Topics the pipeline has no seed for. The verdict on these is style only, and the page says so.
NO_SEED = {
    ("Gemini", 10): "the pipeline has no verified facts for thorium or the Kalpakkam fast breeder; "
                    "seed 47-pfbr-thorium is still only an idea",
    ("Thaura", 8): "the pipeline has no seed for Jantar Mantar",
    ("Thaura", 9): "the pipeline has no seed for Lothal",
}
ACCURACY = ("unsupported_number", "model:drift", "model:unsupported")

FIX_ASK = ('\n\nAlso add to the same JSON a "fix" key: one sentence naming the single change that '
           'would most improve this script, or "nothing" if it needs no change.')
NO_FACTS = ('\n\nThere is no verified fact list for this topic, so accuracy cannot be checked at all. '
            'Do not use the drift or unsupported verdicts. Judge only the wording, the language, the '
            'pronunciation, and whether the script is spec, dry or off_angle.')

GAP_LOCK = {p: threading.Lock() for p in MODEL}
GAP_LAST = {p: 0.0 for p in MODEL}
WRITE_LOCK = threading.Lock()


def post_json(url, body, headers, timeout=240):
    headers = dict(headers, **{"User-Agent": UA})
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def call_groq(system, user):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY not set")
    p = post_json("https://api.groq.com/openai/v1/chat/completions",
                  {"model": GROQ_MODEL, "temperature": 0.1, "max_tokens": MAX_TOKENS,
                   "reasoning_effort": "low",
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": user}]},
                  {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    text = p["choices"][0]["message"].get("content") or ""
    return text, p.get("usage") or {}


def call_gemini(system, user):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
           % (GEMINI_MODEL, key))
    p = post_json(url, {"systemInstruction": {"parts": [{"text": system}]},
                        "contents": [{"parts": [{"text": user}]}],
                        "generationConfig": {"temperature": 0.1, "maxOutputTokens": MAX_TOKENS}},
                  {"Content-Type": "application/json"})
    cand = (p.get("candidates") or [{}])[0]
    text = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts") or [])
    return text, p.get("usageMetadata") or {}


CALL = {"groq": call_groq, "gemini": call_gemini}


def paced(provider):
    """Hold this provider's calls to its free-tier rate: they run in parallel, the gap does not."""
    with GAP_LOCK[provider]:
        gap = MIN_GAP[provider] - (time.time() - GAP_LAST[provider])
        if gap > 0:
            time.sleep(gap)
        GAP_LAST[provider] = time.time()


def load(path, fallback=None):
    if not os.path.exists(path):
        return fallback
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def seed_of(slug):
    """The verified facts, angle and title the pipeline holds for a seed."""
    for path in (os.path.join(ROOT, "content", "topics", slug + ".json"),
                 os.path.join(ROOT, "episodes", slug, "meta.json")):
        d = load(path)
        if d:
            return d.get("facts") or [], d.get("angle", "") or "", d.get("title", "") or ""
    return [], "", ""


def prompt(title, angle, facts, lines, has_facts):
    parts = ["Episode: %s" % title]
    if angle:
        parts.append("Brief's angle: %s" % angle)
    if has_facts:
        rows = []
        for fact in facts:
            row = "- " + fact["claim"]
            if fact.get("value") is not None:
                row += " = %s %s" % (fact["value"], fact.get("unit", ""))
            src = R.sources_of(fact)
            if src:
                row += "  [" + src + "]"
            rows.append(row.rstrip())
        parts.append("\nVerified facts:\n" + "\n".join(rows))
    else:
        parts.append("\nVerified facts: none. This topic has no fact list in the pipeline.")
    parts.append("\nNarration lines:\n" + "\n".join("%d. %s" % (i, l) for i, l in enumerate(lines, 1)))
    parts.append("\nReview every line now." + FIX_ASK)
    return "\n".join(parts)


def judge(provider, lines, facts, title, angle):
    """One provider's read of one script: its flags, its score, its words."""
    system = R.SYSTEM + ("" if facts else NO_FACTS)
    user = prompt(title, angle, facts, lines, bool(facts))
    problems, usage = [], {}
    for attempt in range(3):
        try:
            paced(provider)
            text, usage = CALL[provider](system, user)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            problems.append("HTTP %s %s" % (e.code, detail))
            if e.code in (429, 500, 502, 503):
                time.sleep(20 * (attempt + 1))
                continue
            break
        except Exception as e:
            problems.append(str(e)[:200])
            time.sleep(5 * (attempt + 1))
            continue
        obj = R.parse_reply(text) if text else None
        if obj:
            flags = []
            for item in obj.get("lines") or []:
                if not isinstance(item, dict):
                    continue
                verdict = str(item.get("verdict", "")).strip().lower()
                if verdict in ("", "ok"):
                    continue
                if not facts and verdict in ("drift", "unsupported"):
                    continue        # no fact list: an accuracy verdict here would be invented
                n = str(item.get("n", item.get("line", ""))).strip()
                flags.append({"line": int(n) if n.isdigit() else 0, "kind": "model:" + verdict,
                              "why": str(item.get("why", ""))[:300]})
            return {"flags": flags, "summary": str(obj.get("summary", ""))[:400],
                    "fix": str(obj.get("fix", ""))[:300], "usage": usage,
                    "model": MODEL[provider], "problems": problems}
        problems.append("reply was not the JSON asked for: %s" % (text or "")[:200])
        time.sleep(3)
    return {"flags": None, "summary": "", "fix": "", "usage": usage,
            "model": MODEL[provider], "problems": problems}


def entry_for(tool, num, topic, providers):
    lines = [str(x).strip() for x in topic["script"]]
    slug = SEED.get((tool, num))
    facts, angle, seed_title = seed_of(slug) if slug else ([], "", "")
    has_facts = bool(facts)
    code_flags = R.code_checks(lines, facts, [], (topic.get("title", ""),))
    if not has_facts:
        code_flags = [f for f in code_flags if f["kind"] != "unsupported_number"]
    entry = {"tool": tool, "num": num, "title": topic["title"], "hindi": topic.get("hindi", ""),
             "seed": slug, "seed_title": seed_title, "facts": len(facts),
             "style_only": not has_facts, "no_seed_reason": NO_SEED.get((tool, num), ""),
             "lines": len(lines), "characters": sum(len(x) for x in lines),
             "code_flags": code_flags, "judges": {}}
    # plain threads, not ThreadPoolExecutor: tools/queue.py shadows the stdlib queue module
    results, errors = {}, {}

    def work(p):
        try:
            results[p] = judge(p, lines, facts, topic.get("title", ""), angle)
        except Exception as e:                      # a provider that dies must not kill the run
            errors[p] = str(e)[:200]

    threads = [threading.Thread(target=work, args=(p,)) for p in providers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for p in providers:
        got = results.get(p) or {"flags": None, "summary": "", "fix": "", "usage": {},
                                 "model": MODEL[p], "problems": [errors.get(p, "no result")]}
        if got["flags"] is None:
            entry["judges"][p] = {"model": got["model"], "failed": True,
                                  "problems": got["problems"], "usage": got["usage"]}
            continue
        flags = code_flags + got["flags"]
        score, deductions = R.score_of(flags)
        hard = sorted({f["kind"] for f in flags if f["kind"] in R.HARD})
        entry["judges"][p] = {
            "model": got["model"], "score": score,
            "verdict": "pass" if score >= R.PASS_SCORE and not hard else "held",
            "hard": hard, "deductions": deductions,
            "summary": got["summary"], "fix": got["fix"], "lines": got["flags"],
            "usage": got["usage"], "problems": got["problems"],
        }
    scored = [j for j in entry["judges"].values() if not j.get("failed")]
    entry["score"] = min(j["score"] for j in scored) if scored else None
    entry["verdict"] = ("unjudged" if not scored else
                        "pass" if all(j["verdict"] == "pass" for j in scored) else "held")
    held_by = sorted({k for j in scored for k in j["hard"]})
    entry["held_by"] = held_by
    entry["accuracy_held"] = any(k in ACCURACY for k in held_by)
    entry["style_held"] = any(k not in ACCURACY for k in held_by) or any(
        not j.get("failed") and j["score"] < R.PASS_SCORE for j in entry["judges"].values())
    entry["judged_at"] = datetime.now(IST).replace(microsecond=0).isoformat()
    return entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--providers", default="groq,gemini")
    ap.add_argument("--only", action="append", default=[], help="tool:num, repeatable")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true", help="code checks only, no API calls, no write")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    data = load(DATA)
    if not data:
        print("no %s: the extraction has to be committed first" % DATA)
        return 2
    done = {} if args.force else (load(args.out, {}) or {})
    entries = done.get("scripts") or {}
    wanted = set(args.only)
    todo = []
    for doc in data:
        for topic in doc["topics"]:
            key = "%s:%d" % (doc["tool"], topic["num"])
            if wanted and key not in wanted:
                continue
            have = entries.get(key) or {}
            if not args.force and have and all(p in (have.get("judges") or {}) for p in providers):
                continue
            todo.append((doc["tool"], topic))
    print("%d script(s) to judge on %s" % (len(todo), ", ".join(providers)))
    if args.dry:
        for tool, topic in todo:
            slug = SEED.get((tool, topic["num"]))
            facts = seed_of(slug)[0] if slug else []
            lines = [str(x).strip() for x in topic["script"]]
            flags = R.code_checks(lines, facts, [], (topic.get("title", ""),))
            if not facts:
                flags = [f for f in flags if f["kind"] != "unsupported_number"]
            print("%-8s %2d %-52s seed=%-30s facts=%d flags=%d %s"
                  % (tool, topic["num"], topic["title"][:52], slug or "-", len(facts), len(flags),
                     ",".join(sorted({f["kind"] for f in flags}))))
        return 0
    for tool, topic in todo:
        key = "%s:%d" % (tool, topic["num"])
        entry = entry_for(tool, topic["num"], topic, providers)
        with WRITE_LOCK:
            entries[key] = entry
            done["scripts"] = entries
            done["updated_at"] = datetime.now(IST).replace(microsecond=0).isoformat()
            os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(done, f, ensure_ascii=False, indent=1)
                f.write("\n")
        print("%-8s %2d %-45s %-8s %3s  %s" % (tool, topic["num"], topic["title"][:45],
                                               entry["verdict"], entry["score"],
                                               ",".join(entry["held_by"]) or "-"))
    print("wrote %s: %d script(s) on record" % (args.out, len(entries)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
