#!/usr/bin/env python3
"""Second-pass reviewer: reads an episode the way an editor would, before anything renders.

Two kinds of check, and a score.

Hard flags (accuracy and copyright: they hold the episode whatever the style score):
  structure         9 or 10 lines, the series closer last, hook 60 characters or less,
                    whole script 450 to 750 characters
  unsupported_number  a figure in a line that is not in the verified facts
  vague_magnitude    सौ/हज़ार/लाख/करोड़/अरब said in words with no figure behind it
  model:drift        the line changes a fact's meaning: a different verb, tense, actor or
                     date (a tunnel inaugurated on a date is not "completed" that year),
                     a number on the wrong thing
  model:unsupported  a claim no fact backs: a superlative, a name, a date, an added benefit,
                     or a premise the seed never gave (a route "closed every winter" with no
                     fact saying so)

Soft flags (wording and style only: these are what the score is made of):
  model:language     a line a Hindi narrator would not say
  model:pronunciation a name, compound word or English word the voice will garble
  mixed_language     an English grammatical phrase inside a Hindi sentence
                     ("north of Manali"); single English nouns (sensor, engineering,
                     vertical lift) are fine
  photo_repeat       the same photo used twice within three scenes

Score: 100 minus the style deductions below, floored at 0. Pass at 80 or more, and only with
no hard flag: an unsupported claim or a changed meaning holds the episode whatever it scores.
A script that says a tunnel was "completed" on the date it was inaugurated, or that carries a
premise the seed never gave, is held.
  language -5 each (max 15)   pronunciation -5 each (max 10)
  mixed_language -5 each (max 10)   photo_repeat -5 each (max 10)

Writes episodes/<slug>/review.json with the score and every attempt in its history, and
appends one line per review to content/review_log.jsonl so the scores are on the record.

Usage: python3 tools/review_episode.py episodes/03-atal-tunnel
Env:   SARVAM_API_KEY      the model pass (without it the run stops with exit 2)
       REVIEW_OFFLINE=1   code checks only, for local work
Exit:  0 pass (score 80 or more, no hard flag), 1 fail, 2 the reviewer itself could not run
"""
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import draft_episode as de  # the closer and the writer's own limits, kept in one place

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
LOG = os.path.join(ROOT, "content", "review_log.jsonl")
PASS_SCORE = 80
NUM = re.compile(r"\d+(?:[.,]\d+)?")
LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z'\u2019\-]*(?:\s+[A-Za-z][A-Za-z'\u2019\-]*)*")
FUNCTION_WORDS = {
    "of", "the", "and", "in", "from", "to", "at", "near", "with", "by", "on", "for",
    "is", "was", "were", "are", "which", "that", "as", "into", "under", "above", "between",
}
MAGNITUDE = ("सौ", "हज़ार", "हजार", "लाख", "करोड़", "अरब")
HARD = ("structure", "unsupported_number", "vague_magnitude", "model:drift", "model:unsupported",
        "spec_sheet")
# A script that reads as a specification sheet is the failure this series keeps hitting: length, width,
# capacity, speed, cost, one line after another. One number inside a sentence that says what happened,
# who it affected or why it matters is fine. Two measurement-only lines cost 20 points; three, or two in
# a row, is a spec sheet and the episode is held.
SPEC_WEIGHT = (10, 30)
YEAR = re.compile(r"\b(?:1[89]\d\d|20\d\d)\b")
UNIT = re.compile(r"(?:km|kms|m|metre|metres|meter|meters|cm|mm|ft|feet|kg|kgs|tonnes?|tons?|mw|gw|kv|kmph|km/h|crore|lakh|billion|million|किमी|मीटर|किलोमीटर|करोड़|लाख|प्रतिशत|%)", re.I)
NUMBER_WORDS = ("एक", "दो", "तीन", "चार", "पाँच", "पांच", "छह", "सात", "आठ", "नौ", "दस", "बीस",
                "तीस", "चालीस", "पचास", "साठ", "सत्तर", "अस्सी", "नब्बे", "सौ")
MEANING = ("जिससे", "क्योंकि", "इसलिए", "वजह", "मदद", "सफर", "लोग", "समय", "बचत", "आसान", "मुश्किल",
           "पहले", "अब", "बाद", "कम", "ज़्यादा", "ज्यादा", "रोज़", "रोज", "साल", "सुरक्षा", "खतरा",
           "मेहनत", "बदल", "गुजर", "गुज़र", "पहुंच")
# Curiosity markers: a problem, an obstacle, a surprise, a person, a change. A script with none of
# them informs without interesting anyone, which is the other half of what he asked for.
STORY = ("मुश्किल", "खतरा", "समस्या", "रोक", "बाधा", "चुनौती", "हैरान", "सरप्राइज़", "अंदाज़ा",
         "पहले", "बदल", "लोग", "मज़दूर", "मजदूर", "इंजीनियर", "वजह", "मदद", "डर", "जोखिम",
         "सपना", "कोशिश", "इंतज़ार", "इंतजार", "गुस्सा", "राहत", "आसान", "भीड़", "परिवार")


def spec_lines(lines):
    """Lines whose only job is to deliver a measurement."""
    out = []
    for i, line in enumerate(lines):
        if line.strip() == de.CLOSER:
            continue
        stripped = YEAR.sub(" ", line)                 # a bare date is scene setting, not a dimension
        if not NUM.search(stripped) and not any(w in line.split() for w in NUMBER_WORDS):
            continue
        if any(m in line for m in MEANING):
            continue
        rest = [w for w in re.split(r"\s+", re.sub(r"[।,.!?\"'()]", " ", stripped))
                if w and not NUM.search(w) and not UNIT.fullmatch(w) and w not in NUMBER_WORDS]
        if len(rest) <= 8:
            out.append(i)
    return out
WEIGHT = {
    "spec_line": SPEC_WEIGHT,
    "dry_script": (15, 15),
    "model:spec": (8, 24),
    "model:dry": (8, 24),
    "model:off_angle": (10, 30),
    "model:flat": (8, 24),
    "model:language": (5, 15),
    "model:pronunciation": (5, 10),
    "pronunciation": (5, 10),
    "mixed_language": (5, 10),
    "photo_repeat": (5, 10),
}
SYSTEM = (
    "You are the fact-checking editor for 'Bharat Unfolded', a Hindi YouTube Short about India's "
    "big engineering projects. You get the verified facts and the narration lines. Judge every line "
    "against the facts only.\n"
    "Verdicts:\n"
    "  ok          the line says what a fact says, or adds nothing that could be wrong.\n"
    "  drift       the line changes a fact's meaning: a different verb or tense (a tunnel inaugurated "
    "on a date is not 'completed' that year), a different actor or place, a cause or effect the fact "
    "does not claim, a number attached to the wrong thing, a date moved to another event.\n"
    "  unsupported the line claims something no fact backs: a superlative (first, longest, biggest, "
    "only), a name, a date, a place, a number written in words, an added benefit.\n"
    "  spec        the line exists only to deliver a measurement, or the script strings measurements "
    "together (length, width, capacity, speed, cost, lane counts) so it reads like a specification "
    "sheet. One number inside a sentence that says what happened, who it affected, or why it matters "
    "is fine. This is a style verdict: it does not need a contradicted fact, it needs the line to be "
    "nothing but a figure.\n"
    "  dry         the script informs but gives nobody a reason to keep watching: no problem, no "
    "obstacle, no surprise, no person affected, no change for people. A script can be accurate and "
    "still be this. Flag it once, on the line that should have carried the stakes.\n"
    "  off_angle   the script informs about the subject but never delivers the brief's angle: the one "
    "surprising or human thing and why a stranger should care. A script about a bridge's numbers when the "
    "angle is the villages that were cut off is off_angle. Judge this once for the whole script, on the "
    "line that should have carried the angle.\n"
    "  flat        the script tells the story but its middle lines still list what the thing has - "
    "length, capacity, speed, cost, how many of each - instead of what happened, who was there and "
    "what it cost them. Flag it once, on the first line that recites a property.\n"
    "  language    the line mixes English grammar into a Hindi sentence in a way a Hindi narrator "
    "would not say it. Single English nouns this series uses (sensor, engineering, vertical lift) "
    "are fine.\n"
    "  pronunciation the line will be read aloud by a Hindi text-to-speech voice: flag a name, an "
    "unusual transliteration, a long compound word, or an English word sitting inside a Hindi "
    "sentence that the voice is likely to garble. Plain Hindi words and the series' usual English "
    "nouns are fine.\n"
    "The owner's style reference is one set of ten scripts he picked out as the best of five AI sets "
    "(the Gemini set). They tell each subject as a problem that people beat: they open on the situation "
    "and name the thing a line or two later, every figure in them is proof of the difficulty or of the "
    "win rather than a property of the thing, the people doing the hard work appear in the middle "
    "lines, and the script ends on what it means for people. Judge every script against that "
    "reference: a script that recites what the thing has, with nobody in it and nothing in the way, is "
    "dry; one that has a story but spends its middle lines on properties is flat.\n"
    "Read every line exactly as it is written, including the Hindi words inside it: a superlative the "
    "line itself qualifies is supported when a fact says the same (सबसे लंबा समुद्री पुल, the longest sea "
    "bridge, is supported by a fact calling it India's longest sea bridge). Never flag a line for a "
    "qualifier it does say.\n"
    "A fact that says a body funded a project supports a line saying the project was funded by that body; "
    "only a claim that the body built or completed the work needs its own support.\n"
    "Check the hook (line 1) first. A hook that sets up a premise no fact gives - a road closed every "
    "winter, a town cut off for months, a problem the project solved - is unsupported, and so is a "
    "habitual 'used to' claim (रहता था, हुआ करता था, हर सर्दी, हर साल, पहले). A fact that a project "
    "shortened a route does not support a claim about what used to happen on that route.\n"
    "The brief's angle is part of the brief, not a claim to check. When the brief gives the episode its "
    "angle (a spacecraft parked where it can watch the sun without blinking), a line that says that angle "
    "in its own words is not an unsupported premise, and a metaphor that restates a fact the facts do "
    "give (a craft that never blinks, because it watches the sun without a day-night pause) is not a new "
    "claim. Flag such a line only when it adds a specific the facts do not give: a number, a date, a "
    "name, a superlative, a cause, an event, or a detail the angle itself does not carry. With no angle in "
    "the brief nothing changes: a premise nobody gave is still unsupported.\n"
    "Apply two checks, in this order. First, check claims for drift or unsupported details. Do not "
    "mark a line factually wrong just for being plain or short. Then check the whole script for style: "
    "spec, dry, off_angle, and flat are style failures even when every line is factually correct. "
    "Check the brief's angle independently of the middle: if the script delivers the angle but the "
    "middle lists properties, choose flat on the first property line, not off_angle. On that line, "
    "choose flat over spec when it is the start of the flat middle. If the middle tells a real story "
    "but it is the wrong story for the brief, choose off_angle, not flat. Do not return ok for an "
    "accurate line that should carry one of these style flags.\n"
    "These are NOT claims and must never be flagged: praise or admiration (शानदार, बेहतरीन, अद्भुत, "
    "गर्व की बात), a plainly implied consequence of a fact (a route that now takes two hours instead of "
    "five makes the journey easier), and a general statement that a thing is in a state or a region "
    "that a fact already places it in. Flag only a factual assertion the facts do not support: a number, "
    "a date, a name, a superlative (first, longest, biggest), a cause, or a premise the facts never give.\n"
    "The closing call-to-action line is series boilerplate and is not sent to you.\n"
    "Write each why as one clause that names the fault: what the line claims that the facts do not "
    "support, or which style failure it is and where it shows. It is read on a phone by the owner "
    "deciding whether the subject is salvageable, so no prefix (Rejected:, Held:, Line 3:), no "
    "instruction or advice to a person, and no second sentence.\n"
    "Reply with JSON and nothing else, no markdown:\n"
    '{"lines":[{"n":1,"verdict":"ok","why":"short reason"}],"summary":"one sentence"}'
)


def load(path, fallback=None):
    if not os.path.exists(path):
        return fallback
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def norm(text):
    return re.sub(r"[,\s]", "", str(text))


def allowed_numbers(facts, titles=()):
    allowed = set()
    for fact in facts:
        for value in (fact.get("value"), fact.get("claim"), de.source_quote(fact)):
            if value is None:
                continue
            for m in NUM.findall(str(value)):
                allowed.add(norm(m))
    for title in titles:
        for m in NUM.findall(title or ""):
            allowed.add(norm(m))
    return allowed


def sources_of(fact):
    out = []
    for s in fact.get("sources") or []:
        if isinstance(s, dict):
            out.append(s.get("publisher") or s.get("url") or "")
        else:
            out.append(str(s))
    return ", ".join(x for x in out if x)


def code_checks(lines, facts, scenes, titles):
    flags = []

    def flag(line, kind, why):
        flags.append({"line": line, "kind": kind, "why": why})

    if not 9 <= len(lines) <= 10:
        flag(0, "structure", "needs 9 lines (10 if the closer sits alone), got %d" % len(lines))
    if lines and lines[-1].strip() != de.CLOSER:
        flag(len(lines), "structure", "the last line is not the series closer")
    if lines and len(lines[0].strip()) > 60:
        flag(1, "structure", "hook is %d characters, the limit is 60: %s"
             % (len(lines[0].strip()), lines[0].strip()))
    total = sum(len(x) for x in lines)
    if not 450 <= total <= 750:
        flag(0, "structure", "script is %d characters, the gate needs 450 to 750" % total)
    allowed = allowed_numbers(facts, titles)
    for i, line in enumerate(lines, 1):
        for m in NUM.findall(line):
            if norm(m) not in allowed:
                flag(i, "unsupported_number", "figure %s is not in the facts: %s" % (m, line))
        if de.magnitude_in_words(line) and not NUM.search(line):
            flag(i, "vague_magnitude", "a magnitude in words with no figure behind it: %s" % line)
        for word in line.split():
            bare = word.strip("।,.;:!?\"'()")
            if len(bare) > 18:
                flag(i, "pronunciation", "a %d-character word is hard for the voice: %s" % (len(bare), bare))
                break
        for run in LATIN_RUN.findall(line):
            words = run.split()
            if len(words) >= 2 and any(w.lower() in FUNCTION_WORDS for w in words):
                flag(i, "mixed_language", "English grammar inside the Hindi line (%s): %s" % (run, line))
                break
    spec = spec_lines(lines)
    if len(spec) >= 2:
        for i in spec:
            flag(i + 1, "spec_line", "this line only delivers a measurement: %s" % lines[i])
    runs = [i for i in spec if i + 1 in spec]
    if len(spec) >= 3 or runs:
        flag(0, "spec_sheet", "the script reads as a specification sheet: %d measurement-only line(s)%s"
             % (len(spec), " including a run of them" if runs else ""))
    body = [l for l in lines if l.strip() != de.CLOSER]
    if body and not any(w in l for l in body for w in STORY):
        flag(0, "dry_script", "nothing is at stake anywhere in the script: no problem, obstacle, "
                              "surprise, person or change for people")
    photos = [s.get("photo") for s in scenes if not s.get("end_card")]
    for i in range(len(photos)):
        for back in (1, 2):
            if i - back >= 0 and photos[i] and photos[i] == photos[i - back]:
                flag(i + 1, "photo_repeat", "scene %d uses %s again, %d scenes after scene %d"
                     % (i + 1, photos[i], back, i - back + 1))
                break
    return flags


def score_of(flags):
    """100 minus the deductions, floored at 0, plus a per-kind breakdown for the log."""
    used, parts = {}, []
    for f in flags:
        kind = f["kind"]
        if kind in HARD or kind not in WEIGHT:
            continue
        each, cap = WEIGHT[kind]
        used[kind] = used.get(kind, 0) + each
        parts.append(kind)
    deduction = sum(min(v, WEIGHT[k][1]) for k, v in used.items())
    return max(0, 100 - deduction), {k: min(v, WEIGHT[k][1]) for k, v in used.items()}


def parse_reply(text):
    body = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = body.find("{"), body.rfind("}")
    if i == -1 or j <= i:
        return None
    try:
        obj = json.loads(body[i:j + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or not isinstance(obj.get("lines"), list):
        return None
    return obj


def ask(key, facts, lines, title, angle=""):
    facts_text = []
    for fact in facts:
        value = fact.get("value")
        line = "- " + fact["claim"]
        if value is not None:
            line += " = %s %s" % (value, fact.get("unit", ""))
        src = sources_of(fact)
        quote = de.source_quote(fact)
        if src or quote:
            line += "  [" + src + (": " + quote if quote else "") + "]"
        facts_text.append(line.rstrip())
    # the fixed series closer is boilerplate, not a claim about the topic: never review it
    numbered = "\n".join("%d. %s" % (i, l) for i, l in enumerate(lines, 1)
                         if not (i == len(lines) and l.strip() == de.CLOSER))
    user = ("Episode: %s\n" % title)
    if angle:
        user += "Brief's angle: %s\n" % angle
    user += ("\nVerified facts:\n%s\n\nNarration lines:\n%s\n\nReview every line now."
             % ("\n".join(facts_text), numbered))
    attempts = [
        {"model": "sarvam-105b", "reasoning_effort": "none", "max_tokens": 3000},
        {"model": "gemma4", "reasoning_effort": None, "max_tokens": 3000},
    ]
    problems = []
    for attempt in attempts:
        body = {"model": attempt["model"], "temperature": 0.1, "max_tokens": attempt["max_tokens"],
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}
        if attempt["reasoning_effort"]:
            body["reasoning_effort"] = attempt["reasoning_effort"]
        req = urllib.request.Request(
            "https://api.sarvam.ai/v2/chat/completions",
            data=json.dumps(body).encode(),
            headers={"api-subscription-key": key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                payload = json.load(r)
        except urllib.error.HTTPError as e:
            problems.append("%s: HTTP %s %s" % (attempt["model"], e.code,
                                                e.read().decode("utf-8", "replace")[:300]))
            continue
        except Exception as e:
            problems.append("%s: %s" % (attempt["model"], e))
            continue
        try:
            text = payload["choices"][0]["message"].get("content")
        except (KeyError, IndexError, TypeError):
            problems.append("%s: no choices[0].message: %s" % (attempt["model"], json.dumps(payload)[:300]))
            continue
        de.log_use("reviewer_chat", attempt["model"], payload.get("usage"))
        if text:
            obj = parse_reply(text)
            if obj:
                print("reviewer: %s" % attempt["model"])
                return attempt["model"], obj
            problems.append("%s: reply was not the JSON asked for: %s" % (attempt["model"], text[:300]))
        else:
            problems.append("%s: empty content, finish_reason=%s"
                            % (attempt["model"], payload["choices"][0].get("finish_reason")))
    raise RuntimeError("; ".join(problems))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = sys.argv[1].rstrip("/")
    slug = os.path.basename(folder)
    script = load(os.path.join(folder, "script.json"))
    if script is None:
        print("REVIEWER UNAVAILABLE: no script.json in %s" % folder)
        return 2
    meta = load(os.path.join(folder, "meta.json"), {}) or {}
    scenes = load(os.path.join(folder, "scenes.json"), []) or []
    facts = meta.get("facts") or []
    lines = [str(x).strip() for x in script]

    print("reviewing %s: %d lines, %d characters" % (slug, len(lines), sum(len(x) for x in lines)))
    flags = code_checks(lines, facts, scenes, (meta.get("title", ""),))
    print("code checks: %d flag(s)" % len(flags))

    # Owner override, per episode and tied to the exact words: the owner read this script and accepted
    # it as written (Atal Tunnel, 10 Dec 2026: "i dont have any problem with script.. no changes further").
    # The override names the script hash it applies to, so it lapses the moment the words change. It
    # replaces the score threshold only; a code-check hard flag still parks the episode.
    override = load(os.path.join(folder, "review_override.json"), {}) or {}
    sha_now = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    owner_ok = bool(override) and override.get("script_sha") == sha_now
    if owner_ok:
        print("OWNER OVERRIDE (%s): %s" % (override.get("accepted_at", ""), override.get("reason", "")))

    model = {"model": None, "summary": "code checks only"}
    if owner_ok:
        model = {"model": None, "summary": "owner accepted this script as written; model pass skipped"}
    elif os.environ.get("REVIEW_OFFLINE") != "1":
        key = os.environ.get("SARVAM_API_KEY")
        if not key:
            print("REVIEWER UNAVAILABLE: SARVAM_API_KEY is not set")
            return 2
        try:
            used, obj = ask(key, facts, lines, meta.get("title", ""), meta.get("angle", ""))
        except RuntimeError as e:
            print("REVIEWER UNAVAILABLE: %s" % e)
            return 2
        model = {"model": used, "summary": str(obj.get("summary", ""))[:400]}
        for item in obj.get("lines") or []:
            if not isinstance(item, dict):
                continue
            verdict = str(item.get("verdict", "")).strip().lower()
            if verdict in ("", "ok"):
                continue
            n = str(item.get("n", item.get("line", ""))).strip()
            flags.append({"line": int(n) if n.isdigit() else 0,
                          "kind": "model:" + verdict,
                          "why": str(item.get("why", ""))[:300]})
    else:
        print("REVIEW_OFFLINE=1: the model pass was skipped")

    score, deductions = score_of(flags)
    hard = [f for f in flags if f["kind"] in HARD]
    suppressed = []
    if owner_ok:
        # He read this exact script and accepted it as written (03-atal-tunnel, 10 Dec 2026:
        # "i dont have any problem with script.. no changes further"). The no-specs rule starts from
        # the next episode, so a spec-only hard flag does not hold words he approved. Every accuracy
        # flag still holds it, and any rewrite changes the hash and lapses the override.
        kept = []
        for f in hard:
            if f["kind"] == "spec_sheet":
                suppressed.append(f["kind"])
                f["suppressed"] = True
            else:
                kept.append(f)
        hard = kept
        if suppressed:
            print("OWNER OVERRIDE: spec_sheet does not hold a script he accepted as written")
    passed = (score >= PASS_SCORE or owner_ok) and not hard
    verdict = "pass" if passed else "fail"
    sha = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    now = datetime.datetime.now(IST).isoformat(timespec="seconds")

    path = os.path.join(folder, "review.json")
    prev = load(path, {}) or {}
    history = [h for h in (prev.get("history") or []) if isinstance(h, dict)][-5:]
    history.append({"attempt": len(history) + 1, "score": score, "verdict": verdict,
                    "deductions": deductions, "hard": [f["kind"] for f in hard],
                    "model": model, "flags": flags, "script_sha": sha, "at": now})
    write(path, {
        "episode": slug,
        "verdict": verdict,
        "score": score,
        "pass_score": PASS_SCORE,
        "attempt": len(history),
        "reviewed_at": now,
        "script_sha": sha,
        "owner_override": ({"accepted_at": override.get("accepted_at"), "reason": override.get("reason"),
                            "suppressed_hard_flags": suppressed}
                           if owner_ok else None),
        "model": model,
        "deductions": deductions,
        "flags": flags,
        "history": history,
    })
    entry = json.dumps({"at": now, "episode": slug, "attempt": len(history), "score": score,
                        "verdict": verdict, "hard": [f["kind"] for f in hard],
                        "soft": deductions, "model": model.get("model")}, ensure_ascii=False)
    if os.environ.get("REVIEW_NO_LOG") != "1":   # the selftest runs must not touch the real log
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(entry + "\n")

    def label(f):
        if f.get("suppressed"):
            return "suppressed"
        return "HARD" if f["kind"] in HARD else "soft"

    for f in flags:
        print("  %s line %s [%s] %s" % (label(f), f["line"] or "-", f["kind"], f["why"]))
    print("REVIEWER: %s, %d/100 (attempt %d, %d hard, %d soft)%s"
          % (verdict.upper(), score, len(history), len(hard), len(flags) - len(hard),
             " - a hard flag fails the script whatever the score" if hard else ""))
    if deductions:
        print("  deductions: %s" % json.dumps(deductions))
    if model.get("summary"):
        print("  model note: %s" % model["summary"])

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n**Reviewer attempt %d: %s, %d/100** (pass at %d)\n"
                    % (len(history), verdict.upper(), score, PASS_SCORE))
            if model.get("model"):
                f.write("model: %s. %s\n" % (model["model"], model.get("summary", "")))
            for fl in flags:
                f.write("- %s line %s, %s: %s\n" % (label(fl), fl["line"] or "-", fl["kind"], fl["why"]))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
