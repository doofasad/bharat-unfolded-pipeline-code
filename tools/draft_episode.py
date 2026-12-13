#!/usr/bin/env python3
"""Draft one episode from a topic seed in content/topics/NN-slug.json.

The seed carries what has to stay verified: the facts (two sources from two
publishers each), the licensed Wikimedia photos, the music credit and the title.
This script asks Gemini 3.5 Flash-Lite for the nine Hindi narration lines, then refuses any
line that carries a figure the seed did not already verify, and writes
script.json, meta.json and scenes.json into episodes/<slug>/.

Usage: python3 tools/draft_episode.py content/topics/03-atal-tunnel.json
Env:   GEMINI_API_KEY              Gemini key (only script-writing provider)
       FAKE_LINES=/tmp/lines.json  skip the model and use these lines (local tests)
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLOSER = "कल मिलते हैं Bharat Unfolded की अगली कहानी के साथ। Funda Mentality को फ़ॉलो करें।"
MUSIC = {"title": "Documentary", "author": "AtlasAudio", "licence": "Pixabay Content License"}
KB = [
    {"z0": 1.00, "z1": 1.18, "fx": 0.50, "fy": 0.50, "tx": 0.50, "ty": 0.50},
    {"z0": 1.18, "z1": 1.02, "fx": 0.40, "fy": 0.50, "tx": 0.62, "ty": 0.50},
    {"z0": 1.02, "z1": 1.16, "fx": 0.62, "fy": 0.48, "tx": 0.38, "ty": 0.52},
    {"z0": 1.14, "z1": 1.02, "fx": 0.50, "fy": 0.42, "tx": 0.50, "ty": 0.56},
]
MAGNITUDE = ("सौ", "हज़ार", "हजार", "लाख", "करोड़", "अरब")
# 'अरब' is also the first word of अरब सागर, the Arabian Sea, which is where half this series is built.
# A proper name is not a magnitude in words: the phrase is removed before the check. Without this,
# seed 27 (Mumbai Coastal Road) was thrown out three drafts in a row on 12 Dec 2026 for saying
# अरब सागर, and the whole 16:00 slot drafted nothing.
MAGNITUDE_PROPER = ("अरब सागर", "अरब महासागर", "अरब देश", "अरब अमीरात")
NUM = re.compile(r"\d+(?:[.,]\d+)?")
NO_CHANGE = "NO_SOURCED_CHANGE"
SYSTEM = f"""Write a Bharat Unfolded short in natural, spoken Hindi. Sound like someone telling a
friend what changed, not someone reading a translated project sheet. Plain Hindi syntax;
a familiar technical noun is fine, but never put an English phrase such as “north of Manali”
inside a Hindi sentence. Use one idea per line. Facts outrank style and the brief's angle.

HARD RULES
1. The numbered facts and their quoted source text are your only evidence. The title and
angle are editorial hints, not evidence. Do not reuse a detail from an example unless a
numbered fact for this episode actually gives it.
2. Never say or imply a cause, motive, reason or purpose unless a fact explicitly gives that
link. Two facts appearing together do not show that one caused the other. If the facts do
not say why, the script does not say why. No invented problem, season, condition, or scene,
including in the hook. No claims about safety, lives saved, time saved, money saved or an
economic benefit unless a fact explicitly states that result. Do not turn an estimate into
actual spending, an inauguration into completion, or a narrower fact into a broader claim.
3. Build around at least one verified change over time: estimate versus later estimate,
planned versus built, or before versus after. If there is no documented change, even in the
source quotes, do not draft. Reply with exactly ["{NO_CHANGE}"] so the workflow can flag the
seed instead. A date on its own is not a change over time.
4. Before writing any number, identify its named fact (F1, F2, and so on). It must match
that fact's quantity, unit, event, actor and time. The numbers for a contrast may come from
two identified facts. Do not put those labels in the narration. Use digits, at most two
numbers per line, and never state the same unit or measurement twice in a line. A line
whose only job is to deliver a number is forbidden. At most one line may be built around a
measurement, and only when that measurement is the point. Skip figures the story does not
need. Don't spell out numeric magnitudes or paraphrase them to avoid these rules.
5. Write a statement as line 1, at most 60 characters, not a question or greeting. Use a
verified tension or outcome as the hook. Name the subject early. The last spoken line
lands on a sourced consequence or change; don't recap or tack on another statistic.
Avoid filler, English syntax and Hindi that sounds translated. Say each line aloud in
your head before sending it. Use 8 narration lines, each under 120 characters. Aim for 500
to 700 characters including the fixed line 9, which is an on-screen card, not narration.

WORKED EXAMPLES (Atal Tunnel)
Bad: रोहतांग दर्रा बर्फ से बंद रहता था, इसलिए यह सुरंग बनाई गई।
Fixed: अटल टनल से पहाड़ के उस पार का सफर छोटा हो गया।
Why: the new route is shorter; the supplied facts did not say snow closed the pass or why
it was built. Use the verified change instead of an invented cause or scene.
Bad: इस सुरंग की कुल लंबाई 9.02 km लंबी है।
Fixed: शुरुआत में खर्च कम आँका गया था, फिर अनुमान बढ़ गया।
Why: the redundant dimension adds no story. The two dated estimates give a real change.
Bad: ड्रिलिंग 25 km north of Manali के South Portal से शुरू हुई।
Fixed: खुदाई मनाली के उत्तर में, सुरंग के दक्षिणी मुहाने से शुरू हुई।
Why: the same sourced action and location, in spoken Hindi, without an unnecessary figure.

Before returning the script, check each hook detail, claim and figure against a named fact;
delete it if you cannot. Check there is a sourced before and after, every line is worth
saying, and the last spoken line lands. Return only a JSON array of 9 strings, no notes,
labels or markdown. Line 9 must be exactly:
{CLOSER}"""


# The end card is text on screen, never narration. This pattern is the single source of truth: the
# writer marks the line, voice.py refuses to send it to Sarvam, and build_scenes leaves it out of the
# scene list so the renderer draws exactly one end card.
SIGN_OFF = ("कल मिलते हैं", "मिलते हैं अगली", "अगली कहानी", "फ़ॉलो करें", "फॉलो करें", "फ़ॉलो",
            "फॉलो", "सब्सक्राइब", "subscribe", "follow us", "follow")
CHANNEL = ("funda mentality",)


def flat(text):
    return re.sub(r"[\s,।.!?\"'’“”()\[\]-]", "", str(text)).lower()


def is_end_card(line, index=None, total=None):
    n = flat(line)
    if CLOSER and n == flat(CLOSER):
        return True
    if any(flat(c) in n for c in CHANNEL) and any(flat(m) in n for m in SIGN_OFF):
        return True
    if index is not None and total and index >= total - 2 and any(flat(m) in n for m in SIGN_OFF):
        return True
    return False


def narration_indices(lines):
    return [i for i, l in enumerate(lines) if not is_end_card(l, i, len(lines))]


def log_use(kind, model, usage, provider="sarvam"):
    """Every billed call writes one line, so the credit report can price the work.

    provider says who answered: sarvam is the paid one, gemini and groq are the free tiers.
    """
    try:
        import datetime as _dt
        os.makedirs("content", exist_ok=True)
        with open(os.path.join("content", "usage.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, "provider": provider, "model": model,
                                "usage": usage or {},
                                "at": _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=5, minutes=30))).replace(microsecond=0).isoformat()},
                               ensure_ascii=False) + "\n")
    except Exception as e:
        print("usage log skipped:", e)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def norm(text):
    return re.sub(r"[,\s]", "", str(text))


def magnitude_in_words(line):
    """True when the line leans on a magnitude word (सौ, हज़ार, लाख, करोड़, अरब) with no figure behind it.

    अरब सागर (the Arabian Sea) is a place name, not a billion: it is stripped before the check.
    """
    text = line
    for phrase in MAGNITUDE_PROPER:
        text = text.replace(phrase, " ")
    return any(w in text for w in MAGNITUDE)


VAGUE = re.compile(r"(?<![\u0900-\u097F])(?:सैकड़ों|सैकड़ा|हज़ारों|हजारों|हज़ार|हजार|लाखों|लाख|"
                    r"करोड़ों|करोड़|अरबों|सौ)(?![\u0900-\u097F])")


def strip_vague_magnitude(line):
    """Drop a magnitude said in words (हज़ारों किसानों -> किसानों) when no fact gives the figure.

    The check is right that 'हज़ारों किसानों' is a claim nothing backs, but the writer reaches for it
    again and again: three rewrites in a row on seed 31 (Noida airport) kept it and the whole run went
    red. Removing the vague quantifier keeps the rest of the line, which is what the check wants.
    """
    text = line
    for k, phrase in enumerate(MAGNITUDE_PROPER):
        text = text.replace(phrase, "\u0001%d\u0001" % k)
    stripped = VAGUE.sub("", text)
    if stripped != text:
        # "हज़ारों साल पुरानी" loses its only number with the quantifier, and "साल पुरानी" on its own is
        # not Hindi: drop the bare measure word too so the line still reads.
        stripped = re.sub(r"(साल|सालों|वर्ष|अरसा)\s+(पुरान[ीाे])", r"बहुत \2", stripped)
        stripped = re.sub(r"(साल|सालों|वर्ष)\s+(पहले)", r"बहुत \2", stripped)
    text = stripped
    for k, phrase in enumerate(MAGNITUDE_PROPER):
        text = text.replace("\u0001%d\u0001" % k, phrase)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return re.sub(r"\s+([।,;:])", r"\1", text)


def source_quote(fact, limit=260):
    """The sourced sentence behind a fact, trimmed for a prompt.

    A seed claim is cut at about 140 characters ("... at Nariman Point to"), and the cut hides the reason
    a project exists. The writer then invents the reason and the reviewer rightly flags it as unsupported:
    on 12 Dec 2026 every draft of seed 27 failed on a premise that the source quote states outright
    ("to ease traffic congestion"). The quote is the verified sentence, so both models get it; when the
    claim is the quote's own opening, only the part the claim cut off is passed.
    """
    claim = (fact.get("claim") or "").strip()
    core = re.sub(r"[.\s]+$", "", claim)          # a truncated claim ends in "..."
    for src in fact.get("sources") or []:
        if not isinstance(src, dict):
            continue
        quote = re.sub(r"\s+", " ", (src.get("quote") or "").strip())
        if not quote:
            continue
        if core and quote.startswith(core):
            tail = quote[len(core):].strip()
            if len(tail) < 12:
                return ""      # the quote only repeats the claim: nothing new to give the models
            quote = "... " + tail
        if len(quote) > limit:
            quote = quote[:limit].rsplit(" ", 1)[0].rstrip(",;:") + " ..."
        return quote
    return ""


def fact_line(fact):
    """One fact as the writer sees it: the claim, its figure, and the sourced sentence behind it."""
    text = fact["claim"]
    value = fact.get("value")
    if value is not None:
        text += (" = " + str(value) + " " + fact.get("unit", "")).rstrip()
    quote = source_quote(fact)
    if quote:
        text += "  [source: " + quote + "]"
    return "- " + text


def allowed_numbers(seed):
    allowed = set()
    for fact in seed["facts"]:
        for value in (fact.get("value"), fact.get("claim"), source_quote(fact)):
            if value is None:
                continue
            for m in NUM.findall(str(value)):
                allowed.add(norm(m))
    for m in NUM.findall(seed.get("title", "") + " " + seed.get("title_main", "")):
        allowed.add(norm(m))
    for extra in seed.get("allowed_numbers", []):
        allowed.add(norm(extra))
    return allowed


def writer_prompt(seed, feedback=None):
    """The exact prompt the writer gets: the series SYSTEM, then the facts and the ask.

    Kept separate from the call so a measurement (tools/burn_probe.py) can send the same words to
    another model and compare like with like.
    """
    facts = "\n".join("F%d %s" % (i, fact_line(f)) for i, f in enumerate(seed["facts"], 1))
    user = (
        "Topic: %s\nAngle: %s\n\nNumbered verified facts (the only evidence you may use):\n%s\n\n"
        "Return the 9 lines, or the exact subject flag if no fact gives a change."
        % (seed.get("title_main", ""), seed.get("angle", ""), facts)
    )
    change = seed.get("change_over_time") or {}
    if change:
        user += ("\n\nSourced change to build around (check against the numbered facts): "
                 "Before: %s After: %s Elapsed: %s" %
                 (change.get("before", ""), change.get("after", ""), change.get("duration", "")))
    if feedback:
        user += (
            "\n\nThe previous draft failed these checks: %s\nRewrite all nine lines and fix every point. "
            "Do not add a number, date or name that is not in the facts above." % feedback
        )
    return SYSTEM, user


GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
UA = "BharatUnfolded/1.0 (+https://github.com/doofasad/bharat-unfolded)"


def call_gemini(system, user, max_tokens=2000):
    """Gemini is the only script writer. Its set is the owner's style reference (10 Dec 2026)."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": max_tokens}}
    req = urllib.request.Request(
        GEMINI_API % GEMINI_MODEL, data=json.dumps(body).encode(),
        headers={"x-goog-api-key": key, "Content-Type": "application/json", "User-Agent": UA}, method="POST")
    with urllib.request.urlopen(req, timeout=240) as r:
        p = json.load(r)
    cand = (p.get("candidates") or [{}])[0]
    text = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts") or [])
    return text, (p.get("usageMetadata") or {})


def ask_model(seed, feedback=None):
    fake = os.environ.get("FAKE_LINES")
    if fake:
        return load(fake)
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("FAIL: GEMINI_API_KEY not set (and FAKE_LINES not given)")
    try:
        text, usage = call_gemini(*writer_prompt(seed, feedback))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            print("FAIL: Gemini writer quota or rate limit hit (HTTP 429); no fallback", file=sys.stderr)
            raise SystemExit(75) from None
        raise SystemExit("FAIL: writer %s returned HTTP %s; no fallback" % (GEMINI_MODEL, e.code)) from None
    except Exception as e:
        raise SystemExit("FAIL: writer %s unavailable (%s); no fallback" % (GEMINI_MODEL, type(e).__name__)) from None
    log_use("writer_chat", GEMINI_MODEL, usage, "gemini")
    if not (text and text.strip()):
        raise SystemExit("FAIL: writer %s produced an empty reply; no fallback" % GEMINI_MODEL)
    print("writer: %s" % GEMINI_MODEL)
    lines = parse_lines(text)
    if lines == [NO_CHANGE]:
        print("Subject held: supplied facts do not document a change over time.", file=sys.stderr)
        raise SystemExit(76)
    return lines


def parse_lines(text):
    """Read the writer's reply as a script.

    The writer sometimes answers with one JSON array, sometimes with an array wrapped in
    explanation, and sometimes with nine one-item arrays, one per line. All three are read.
    """
    raw = text.strip()
    body = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()

    def as_list(value):
        if isinstance(value, list) and all(isinstance(x, str) for x in value):
            return [x.strip() for x in value if x.strip()]
        return None

    for candidate in (body, raw):
        try:
            got = as_list(json.loads(candidate))
            if got:
                return got
        except json.JSONDecodeError:
            pass
        i, j = candidate.find("["), candidate.rfind("]")
        if i != -1 and j > i:
            try:
                got = as_list(json.loads(candidate[i:j + 1]))
                if got:
                    return got
            except json.JSONDecodeError:
                pass

    pieces = []
    for chunk in re.findall(r"\[[^\[\]]*\]", body, re.S):
        try:
            got = as_list(json.loads(chunk))
        except json.JSONDecodeError:
            continue
        if got:
            pieces.extend(got)
    if len(pieces) >= 8:
        print("writer: reply was one array per line, joined %d lines" % len(pieces))
        return pieces

    out = []
    for line in body.splitlines():
        s = line.strip().strip(",")
        s = re.sub(r"^(?:\d+[.)]|[-*\u2022])\s*", "", s)
        if s.startswith("[") and s.endswith("]"):
            s = s[1:-1]
        s = s.strip().strip('"').strip("'").strip()
        if len(s) < 5 or s.endswith(":") or s.startswith("[") or s.startswith("{"):
            continue
        out.append(s)
    if len(out) >= 8:
        print("writer: reply was not JSON, read it as a plain list of %d lines" % len(out))
        return out
    raise SystemExit("FAIL: model reply is not a script. Raw reply:\n" + raw[:1200])


def repairable_problem(problem):
    """A code-check message this file can fix in the line itself, instead of losing the draft.

    The magnitude message starts with the line number ("line 8 claims a magnitude in words"), so it has
    to be matched on its text, not its start: matching on the start made the repair never fire and two
    scheduled runs died on a word-magnitude after it was supposed to be handled (12 Dec 2026).
    """
    return problem.startswith("line 1 is") or "claims a magnitude in words" in problem


def shorten_hook(line, limit=60):
    """Cut a hook to the limit at a clause or word boundary, dropping a particle that would dangle.

    The hook limit is the one check the writer kept missing (71, 66 and 61 characters on 12 Dec 2026),
    and three misses cost the whole slot. A long hook is a subtitle problem, not a reason to throw the
    script away: shorten it here and keep the draft.
    """
    text = line.strip()
    if len(text) <= limit:
        return text
    head = text[:limit]
    for sep in ("।", ",", ";", "—", " और ", " बल्कि ", " लेकिन ", " क्योंकि "):
        idx = head.rfind(sep)
        if idx >= 25:
            return head[:idx].strip().rstrip(" ,;:।—")
    cut = head.rsplit(" ", 1)[0].rstrip(" ,;:।")
    words = cut.split()
    while words and words[-1] in ("का", "की", "के", "से", "में", "पर", "को", "ने", "और", "था", "थी",
                                 "थे", "है", "हैं", "गया", "गई", "गए", "हुआ", "हुई", "हुए", "कर", "करके"):
        words.pop()
    return " ".join(words).rstrip(" ,;:।") or head.rstrip()


def check_lines(seed, lines):
    bad = []
    if not 9 <= len(lines) <= 10:
        bad.append("needs 9 lines (10 if the closer sits on its own line), got %d" % len(lines))
    if lines and lines[-1] != CLOSER:
        if CLOSER in lines:
            lines.remove(CLOSER)
        lines.append(CLOSER)
    if lines and len(lines[0].strip()) > 60:
        bad.append("line 1 is %d characters, the hook limit is 60: %s" % (len(lines[0].strip()), lines[0].strip()))
    if lines:
        first = lines[0].strip()
        if first.startswith("\u0915\u094d\u092f\u093e") or any(w in first for w in (
                "\u0907\u0938 \u0935\u0940\u0921\u093f\u092f\u094b \u092e\u0947\u0902",
                "\u0906\u091c \u0939\u092e", "\u0928\u092e\u0938\u094d\u0915\u093e\u0930")):
            bad.append("line 1 must not open with a question or a greeting: %s" % first)
    allowed = allowed_numbers(seed)
    for i, line in enumerate(lines):
        for m in NUM.findall(line):
            if norm(m) not in allowed:
                bad.append("line %d has an unverified number %s: %s" % (i + 1, m, line))
        if magnitude_in_words(line) and not NUM.search(line):
            bad.append("line %d claims a magnitude in words, not backed by a fact: %s" % (i + 1, line))
        if len(line) > 130:
            bad.append("line %d is %d characters, too long for one subtitle" % (i + 1, len(line)))
    total = sum(len(x) for x in lines)
    if not 450 <= total <= 750:
        bad.append("script is %d characters, the gate needs 450 to 750" % total)
    return bad


def credit(photo):
    return "फ़ोटो: %s (%s)" % (photo["author"], photo["licence"])


def numeric_facts(seed):
    out = []
    for fact in seed["facts"]:
        value = fact.get("value")
        if value is None:
            continue
        digits = norm(value)
        if not re.match(r"^\d+(\.\d+)?$", digits):
            continue
        out.append({
            "target": float(digits),
            "decimals": 1 if "." in digits else 0,
            "unit": fact.get("unit", ""),
            "label": fact.get("short", ""),
        })
    return out


def build_scenes(seed, lines):
    photos = seed["photos"]
    overlays = seed.get("overlays") or {}
    nums = numeric_facts(seed)
    scenes = []
    keep = narration_indices(lines)          # an end-card line is drawn by the renderer, not as a scene
    for pos, i in enumerate(keep):
        photo = photos[i % len(photos)]
        scene = {"photo": photo["file"], "kb": KB[i % len(KB)], "dim": seed.get("dim", 45), "credit": credit(photo)}
        overlay = overlays.get(str(i))
        if overlay is None and pos == 0:
            overlay = {"type": "title", "main": seed["title_main"], "sub": seed.get("title_sub", "")}
        if overlay is None and pos == 1 and nums:
            items = []
            for k, fact in enumerate(nums[:2]):
                items.append({"y": 320 + 260 * k, "t": round(0.8 + 1.6 * k, 1), "target": fact["target"],
                              "decimals": fact["decimals"], "unit": fact["unit"],
                              "label": (" " + fact["label"]).rstrip()})
            overlay = {"type": "counters", "items": items}
        if overlay is None and pos == len(keep) - 2 and seed.get("stamp"):
            overlay = {"type": "stamp", "text": seed["stamp"]}
        if overlay:
            scene["overlay"] = overlay
        scenes.append(scene)
    scenes.append({"photo": photos[0]["file"],
                   "kb": {"z0": 1.0, "z1": 1.08, "fx": 0.5, "fy": 0.45, "tx": 0.5, "ty": 0.45},
                   "end_card": True})
    return scenes


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def queue_state(directory):
    """posted / approved / None for this episode, from the one list that decides production."""
    path = os.path.join(ROOT, "content", "queue.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            q = json.load(f)
    except (OSError, ValueError):
        return None
    for e in q.get("episodes", []):
        if e.get("dir", "").rstrip("/") == directory.rstrip("/"):
            return e.get("status")
    return None


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    seed_path = sys.argv[1]
    seed = load(seed_path)
    slug = seed["slug"]
    folder = os.path.join(ROOT, "episodes", slug)
    if os.path.exists(os.path.join(folder, "audio")):
        print("FAIL: %s already has audio; a voice is made once and never regenerated" % folder)
        return 1
    if "--force" not in sys.argv:
        state = queue_state("episodes/" + slug)
        if state in ("posted", "built", "blocked"):
            print("FAIL: %s is %s in the production queue; not redrafting it" % (folder, state))
            return 1
        if os.path.exists(os.path.join(folder, "script.json")):
            # a script that was parked (a failed gate, or one he held) is expected to come back from
            # its seed; it is not in the queue, so nothing he approved is being overwritten
            print("%s has an unapproved script.json from an earlier attempt; redrafting it" % folder)

    lines = None
    bad = []
    feedback = None
    for attempt in range(1, 5):
        lines = ask_model(seed, feedback)
        bad = check_lines(seed, lines)
        if not bad:
            break
        print("draft %d rejected: %s" % (attempt, "; ".join(bad)))
        feedback = "; ".join(bad) + (
            ". Write exactly nine lines. Line 1 must be 60 characters or fewer. The whole script must be "
            "500 to 700 characters, so make the other lines 45 to 80 characters long by describing the same "
            "fact in more words. Use only the figures listed in the facts, written as digits, and add no new "
            "number, date or name."
        )
    if bad and lines and all(repairable_problem(b) for b in bad):
        # A long hook and a magnitude said in words are both repaired in the line itself, instead of
        # losing the whole draft to them.
        if any(b.startswith("line 1 is") for b in bad):
            print("hook was %d characters, shortening it: %s" % (len(lines[0].strip()), lines[0].strip()))
            lines[0] = shorten_hook(lines[0])
            print("hook is now %d characters: %s" % (len(lines[0]), lines[0]))
        for i, line in enumerate(lines):
            fixed = strip_vague_magnitude(line)
            if fixed != line:
                print("line %d: dropped the word-magnitude: %s" % (i + 1, fixed))
                lines[i] = fixed
        bad = check_lines(seed, lines)
    if bad:
        for b in bad:
            print("FAIL:", b)
        print("Nothing written after 4 drafts. Fix the seed or re-run.")
        return 1

    write_json(os.path.join(folder, "script.json"), lines)
    write_json(os.path.join(folder, "meta.json"), {
        # the owner asked for 4K from the episode after Atal Setu; 04 keeps 1080x1920 because it is
        # already rendered and posts that way
        "scale": 2,
        "title": seed["title"],
        # the brief's angle travels with the episode so the reviewer can check the script delivers it
        "angle": seed.get("angle", ""),
        "change_over_time": seed.get("change_over_time", {}),
        "format": seed.get("format", "E"),
        "facts": seed["facts"],
        "photos": seed["photos"],
        "music": seed.get("music") or MUSIC,
    })
    write_json(os.path.join(folder, "scenes.json"), build_scenes(seed, lines))
    print("drafted episodes/%s (%d lines, %d characters)" % (slug, len(lines), sum(len(x) for x in lines)))
    for line in lines:
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
