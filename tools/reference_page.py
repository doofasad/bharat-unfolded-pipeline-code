#!/usr/bin/env python3
"""Render the AI-document extraction and the judge's verdicts as one page.

One renderer for both outputs, so the markdown in the repo and the Notion page cannot disagree:
  content/reference/ai-scripts-by-tool.md      the readable file that stays with the project
  /tmp/reference-chunks/*.md                   the same text, split for Notion appends

Input:  content/reference/ai-scripts.json    the extraction, as written in the five documents
        content/reference/ai-script-scores.json   what tools/judge_extraction.py found
Usage:  python3 tools/reference_page.py [--chunks DIR]
"""
import argparse
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "content", "reference", "ai-scripts.json")
SCORES = os.path.join(ROOT, "content", "reference", "ai-script-scores.json")
MD = os.path.join(ROOT, "content", "reference", "ai-scripts-by-tool.md")
ACCURACY = ("unsupported_number", "model:drift", "model:unsupported", "vague_magnitude")

TOOL_INTRO = {
    "ChatGPT": "Numbered fields per episode (TITLE, HOOK, FACTS, SCRIPT, VISUALS, SCENE LIST, WHY IT WORKS).",
    "Grok": "Starts with a summary table of the 10 titles, then one block per episode: English title, Hindi title, HOOK, FACTS, SCRIPT, VISUALS, SCENE LIST.",
    "Gemini": "Numbered fields per episode, titled \"Production Blueprint\". Scripts are numbered lines 1 to 9.",
    "Wabi": "One block per topic with a Hindi title, HOOK, FACTS, SCRIPT, VISUALS, SCENE LIST, WHY IT WORKS and, where it had one, a research caveat.",
    "Thaura": "One block per topic with HOOK, FACTS with two source links each, a single-paragraph SCRIPT with its character count, VISUALS and SCENES.",
}


def load(path, fallback=None):
    if not os.path.exists(path):
        return fallback
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def held_on(entry):
    """Why a script is held, in the terms the pipeline uses."""
    why = []
    if "structure" in entry.get("held_by", []):
        why.append("shape")
    if any(k in ACCURACY for k in entry.get("held_by", [])):
        why.append("accuracy")
    if "spec_sheet" in entry.get("held_by", []):
        why.append("spec sheet")
    if any(not j.get("failed") and j.get("score", 100) < 80 for j in (entry.get("judges") or {}).values()):
        why.append("style score")
    return why


def judge_lines(entry):
    """The verdict block for one script: score, verdict, what failed, and what each judge said."""
    out = []
    if not entry:
        out.append("Judge: not scored yet.")
        out.append("")
        return out
    judges = entry.get("judges") or {}
    scores = ", ".join("%s %s/100" % (p.capitalize(), j.get("score")) for p, j in judges.items()
                       if not j.get("failed"))
    head = "Judge: %s" % entry.get("verdict", "unjudged")
    if entry.get("score") is not None:
        head += ", %d/100" % entry["score"]
    if scores:
        head += " (%s)" % scores
    if entry.get("seed"):
        head += ". Seed: %s (%d verified facts)" % (entry["seed"], entry.get("facts", 0))
    else:
        head += ". No seed behind this script"
    out.append(head + ".")
    if entry.get("style_only"):
        out.append("Style only: %s, so nothing here is an accuracy verdict." %
                   (entry.get("no_seed_reason") or "the pipeline has no verified facts for this topic"))
    why = held_on(entry)
    if entry.get("verdict") == "held" and why:
        out.append("Held on: %s." % ", ".join(why))
    if entry.get("verdict") == "pass":
        out.append("Passed every rule the pipeline enforces, at %d/100 or better." % 80)
    code = entry.get("code_flags") or []
    if code:
        out.append("Checked in code, the same checks the pipeline runs:")
        for f in code:
            out.append("- line %s [%s] %s" % (f.get("line") or "-", f.get("kind"), f.get("why")))
    else:
        out.append("Checked in code: nothing found.")
    for p in ("groq", "gemini"):
        j = judges.get(p)
        if not j:
            continue
        if j.get("failed"):
            out.append("%s: no verdict (%s)." % (p.capitalize(),
                                                (j.get("problems") or ["no reply"])[0][:160]))
            continue
        if j.get("summary"):
            out.append("%s's read: %s" % (p.capitalize(), j["summary"]))
        if j.get("fix") and j["fix"].strip().lower() not in ("nothing", "none"):
            out.append("%s would change: %s" % (p.capitalize(), j["fix"]))
        for f in j.get("lines") or []:
            out.append("- line %s [%s] %s" % (f.get("line") or "-", f.get("kind"),
                                              f.get("why")))
    out.append("")
    return out


def head(data, scores):
    entries = (scores or {}).get("scripts") or {}
    total = sum(len(d["topics"]) for d in data)
    judged = [e for e in entries.values() if e.get("score") is not None]
    passed = [e for e in judged if e.get("verdict") == "pass"]
    held = [e for e in judged if e.get("verdict") == "held"]
    with_seed = [e for e in entries.values() if e.get("seed")]
    no_seed = [e for e in entries.values() if not e.get("seed")]
    shape = [e for e in held if "structure" in e.get("held_by", [])]
    acc = [e for e in held if any(k in ACCURACY for k in e.get("held_by", []))]
    spec = [e for e in held if "spec_sheet" in e.get("held_by", [])]
    style = [e for e in held if e.get("score") is not None and e["score"] < 80]
    means = {}
    for p in ("groq", "gemini"):
        vals = [j["score"] for e in judged for p2, j in (e.get("judges") or {}).items()
                if p2 == p and not j.get("failed")]
        if vals:
            means[p] = sum(vals) / len(vals)
    lines = [
        "# The 50 scripts in the five AI documents",
        "",
        "Every topic and its complete Hindi script, exactly as written in the document it came from, "
        "grouped by the AI that wrote it. Topics are in each document's own order and keep its own "
        "numbering. The scripts themselves are untouched: not corrected, shortened or rewritten.",
        "",
        "Under each script is the judge's verdict: the score, whether it passes the pipeline's rules, "
        "the lines that failed, and what each judge said about it.",
        "",
        "Totals: 5 documents, 50 topics, 50 scripts, 370 script lines, 22,040 characters of Hindi.",
        "",
        "- ChatGPT - Bharat Unfolded, 10 Verified Episode Ideas (PDF, 14 pages): 10 topics, 10 scripts, 90 lines",
        "- Grok - Bharat_Unfolded_10_Episode_Ideas (Word): 10 topics, 10 scripts, 90 lines",
        "- Gemini - Bharat Unfolded: Production Blueprint (PDF, 19 pages): 10 topics, 10 scripts, 90 lines",
        "- Wabi - 10 Hindi Documentary Shorts Ideas (Word): 10 topics, 10 scripts, 90 lines",
        "- Thaura - Bharat Unfolded 10 Episode Ideas (PDF, 9 pages): 10 topics, 10 scripts, 10 lines",
        "",
        "How the text was taken out of the files. The Word documents were read directly. The three "
        "PDFs needed care: their Hindi is a text layer that different extractors break differently, so "
        "each PDF's text was pulled with two independent extractors and checked against the document's "
        "own claim about itself. ChatGPT and Wabi say \"9 lines\" for each script and every one has "
        "exactly 9; Thaura states each script's character count and the extraction reproduces all ten "
        "to the character; Gemini's scripts are numbered 1 to 9 and every one has 9. Five ChatGPT lines "
        "where one extractor had dropped a letter were taken from the other. Nothing was typed by hand.",
        "",
    ]
    if judged:
        lines += [
            "How the scripts were judged. Each one went to two free models, Groq and Gemini, with the "
            "pipeline's own reviewer instructions, and the score is computed by the same code the "
            "pipeline uses: the shape rules (nine lines, the series closer, 450 to 750 characters, a "
            "hook of 60 or fewer), figures in digits traceable to a verified fact, one measurement-only "
            "line at most, and the hard rule that a claim no fact backs, or a line that changes a "
            "fact's meaning, holds the script whatever its style score. %d of the %d scripts have a "
            "seed with verified facts behind them and were judged against those facts; %d have no seed "
            "in the pipeline (%s), so those are marked style only and no accuracy verdict is claimed "
            "for them."
            % (len(with_seed), total, len(no_seed),
               "; ".join("%s %d" % (e["tool"], e["num"]) for e in no_seed) or "none"),
            "",
            "The tally. %d judged: %d passed and %d were held. Of the held, %d fail the shape rules, "
            "%d carry an accuracy hold, %d read as a specification sheet, and %d fall under the 80 "
            "style mark. Mean score %s. A pass means the pipeline would render it as it stands."
            % (len(judged), len(passed), len(held), len(shape), len(acc), len(spec), len(style),
               ", ".join("%s %.1f" % (p.capitalize(), v) for p, v in means.items()) or "n/a"),
            "",
        ]
    else:
        lines += ["The judge's verdicts are not in this file yet.", ""]
    return lines


def render(doc, entries):
    out = ["## %s" % doc["tool"], "", doc["sent"], "", TOOL_INTRO[doc["tool"]], ""]
    for t in doc["topics"]:
        out.append("### %d. %s" % (t["num"], t["title"]))
        out.append("")
        if t.get("hindi"):
            out.append("Hindi title: %s" % t["hindi"])
            out.append("")
        if t.get("hook"):
            out.append("Hook: %s" % t["hook"])
            out.append("")
        if t.get("label"):
            out.append("In the document: %s" % t["label"])
            out.append("")
        out.append("```")
        for line in t["script"]:
            out.append(line)
        out.append("```")
        out.append("")
        if t.get("note"):
            out.append("The document's own note: %s" % t["note"])
            out.append("")
        out.extend(judge_lines(entries.get("%s:%d" % (doc["tool"], t["num"]))))
    return out


def split_blocks(body, max_blocks=80, max_chars=9000):
    """Keep every append inside Notion's limits without ever cutting a script in half.

    Two limits bit: a request takes at most 100 blocks (judge verdicts added five or six per topic,
    so the old char-based split produced 140-block chunks), and one block's text is capped at 2000
    characters. A break inside a ``` fence is worse than either: the converter then treats everything
    that follows as one code block, which is how a 3,614-character block appeared. So a break is only
    allowed outside a fence.
    """
    parts, cur, cur_chars, cur_blocks, fence = [], [], 0, 0, False
    for line in body.split("\n"):
        starts_fence = line.strip().startswith("```")
        block = bool(line.strip()) and not fence and not starts_fence
        over = cur and not fence and (
            (block and cur_blocks >= max_blocks) or cur_chars + len(line) + 1 > max_chars)
        if over:
            parts.append("\n".join(cur).rstrip() + "\n")
            cur, cur_chars, cur_blocks = [], 0, 0
        cur.append(line)
        cur_chars += len(line) + 1
        if block:
            cur_blocks += 1
        if starts_fence:
            fence = not fence
    if cur:
        parts.append("\n".join(cur).rstrip() + "\n")
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", default="/tmp/reference-chunks")
    args = ap.parse_args()
    data = load(DATA)
    scores = load(SCORES, {}) or {}
    entries = scores.get("scripts") or {}
    head_lines = head(data, scores)
    md = head_lines[:]
    for doc in data:
        md.extend(render(doc, entries))
    text = "\n".join(md).rstrip() + "\n"
    with open(MD, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote %s: %d characters, %d lines, %d scripts judged"
          % (os.path.relpath(MD, ROOT), len(text), text.count("\n"), len(entries)))
    if args.chunks:
        os.makedirs(args.chunks, exist_ok=True)
        for old in os.listdir(args.chunks):
            os.remove(os.path.join(args.chunks, old))
        chunks = [("00-head.md", "\n".join(head_lines).rstrip() + "\n")]
        for i, doc in enumerate(data, 1):
            body = "\n".join(render(doc, entries)).rstrip() + "\n"
            parts = split_blocks(body)
            for k, part in enumerate(parts, 1):
                name = "%02d%s-%s.md" % (i, "" if len(parts) == 1 else chr(96 + k), doc["tool"].lower())
                chunks.append((name, part))
        for name, part in chunks:
            with open(os.path.join(args.chunks, name), "w", encoding="utf-8") as f:
                f.write(part)
            print("chunk %-16s %6d chars" % (name, len(part)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
