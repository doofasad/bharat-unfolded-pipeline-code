#!/usr/bin/env python3
"""Rewrite an episode's script from the reviewer's notes, then re-check it in code.

Used by the daily job when the reviewer scores a script under 80: up to two rewrites, and
if the score is still short the episode is parked instead of posted. The writer is the same
one that drafted the episode, given the reviewer's line-by-line notes as feedback.

It also clears the voice and duration artifacts, because the script changed and
tools/voice.py refuses to reuse audio made for different text.

Usage: python3 tools/revise_episode.py episodes/03-atal-tunnel
Env:   GEMINI_API_KEY
Exit:  0 a new script that passes the code checks, 1 the writer could not fix it
"""
import glob
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import draft_episode as de


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = sys.argv[1].rstrip("/")
    meta = de.load(os.path.join(folder, "meta.json"))
    review = de.load(os.path.join(folder, "review.json")) if os.path.exists(
        os.path.join(folder, "review.json")) else {}
    flags = review.get("flags") or []
    if not flags:
        print("nothing to fix: the reviewer left no flags")
        return 0

    # The owner's rule: a voice is never regenerated. If the audio already exists, this script is
    # being changed after voicing, which would spend credits again. Refuse and let the run park.
    manifest = os.path.join(folder, "voice_manifest.json")
    audio = os.path.join(folder, "audio")
    if os.path.exists(manifest) and os.path.isdir(audio) and any(
            f.endswith(".wav") for f in os.listdir(audio)):
        print("REFUSING: %s already has voice audio. Rewriting the script would spend voice credits "
              "again, and a voice is never regenerated. Park the episode and fix the seed instead." % folder)
        return 1

    notes = "; ".join("line %s: %s (%s)" % (f.get("line") or "-", f.get("why", ""), f.get("kind", ""))
                      for f in flags)
    # The reviewer flags a line or two; rewriting the whole script from scratch loses the length the
    # draft already earned. Hand the writer the current script and keep every unflagged line as it is.
    current = de.load(os.path.join(folder, "script.json")) if os.path.exists(
        os.path.join(folder, "script.json")) else []
    if current:
        notes += (". Current script, one line per number:\n"
                  + "\n".join("%d. %s" % (i + 1, x) for i, x in enumerate(current))
                  + "\nKeep every line the reviewer did not flag exactly as it is, word for word, and change "
                    "only the flagged lines.")
    feedback = (notes + ". Rewrite all nine lines and fix every one of these points. Line 1 must not be a "
                "question and must not open with क्या: make it a statement under 60 characters. Keep every "
                "figure and date exactly as the facts give it. The whole script must be 450 to 750 "
                "characters, so make each fact line 45 to 80 characters long; a script under 450 is "
                "rejected.")
    seed = {
        "title": meta.get("title", ""),
        "title_main": meta.get("title", ""),
        "angle": meta.get("angle") or "",
        "change_over_time": meta.get("change_over_time") or {},
        "facts": meta.get("facts") or [],
        "photos": meta.get("photos") or [],
    }

    lines, bad = None, []
    for attempt in (1, 2, 3):
        lines = de.ask_model(seed, feedback)
        bad = de.check_lines(seed, lines)
        if not bad:
            break
        print("rewrite %d still fails the code checks: %s" % (attempt, "; ".join(bad)))
        feedback = notes + ". Also: " + "; ".join(bad) + (
            ". Write exactly nine lines, the hook under 60 characters, the whole script between 450 and "
            "750 characters, every figure exactly as the facts give it.")
    if bad and lines and all(de.repairable_problem(b) for b in bad):
        # A long hook and a magnitude said in words were throwing away rewrites that were otherwise
        # clean (INS Vikrant, 12 Dec 2026: 66 and 68 characters, run went red). Repair the line and keep
        # the script.
        if any(b.startswith("line 1 is") for b in bad):
            print("hook was %d characters, shortening it: %s" % (len(lines[0].strip()), lines[0].strip()))
            lines[0] = de.shorten_hook(lines[0])
            print("hook is now %d characters: %s" % (len(lines[0]), lines[0]))
        for i, line in enumerate(lines):
            fixed = de.strip_vague_magnitude(line)
            if fixed != line:
                print("line %d: dropped the word-magnitude: %s" % (i + 1, fixed))
                lines[i] = fixed
        bad = de.check_lines(seed, lines)
    if bad:
        for b in bad:
            print("FAIL:", b)
        print("The writer could not produce a clean script in 2 rewrites.")
        return 1

    de.write_json(os.path.join(folder, "script.json"), lines)

    # scenes.json must hold one scene per line plus the end card. When a rewrite changes the line
    # count, a stale scene list silently drops the last line's audio from the video, which the
    # quality gate then blocks on a duration mismatch. Rebuild it from the topic seed.
    scenes_path = os.path.join(folder, "scenes.json")
    scenes = de.load(scenes_path) if os.path.exists(scenes_path) else []
    if len(scenes) != len(lines) + 1:
        seed_path = os.path.join(ROOT, "content", "topics", os.path.basename(folder) + ".json")
        if os.path.exists(seed_path):
            seed_for_scenes = de.load(seed_path)
        else:
            seed_for_scenes = {"title": meta.get("title", ""), "title_main": meta.get("title", ""),
                               "photos": meta.get("photos") or [], "facts": meta.get("facts") or []}
        de.write_json(scenes_path, de.build_scenes(seed_for_scenes, lines))
        print("scenes rebuilt for %d lines (the list held %d scenes)" % (len(lines), len(scenes) - 1))
    elif any(f.get("kind") == "photo_repeat" for f in flags):
        scenes = de.load(scenes_path)
        photos = meta.get("photos") or []
        recent = []
        for scene in scenes:
            if scene.get("end_card"):
                continue
            for photo in photos:
                if photo["file"] in recent[-2:]:
                    continue
                scene["photo"] = photo["file"]
                scene["credit"] = de.credit(photo)
                break
            recent.append(scene["photo"])
        de.write_json(os.path.join(folder, "scenes.json"), scenes)
        print("photos reassigned so none repeats within three scenes")

    for name in ("voice_manifest.json", "durs.json"):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            os.remove(path)
            print("removed", name, "(the script changed)")
    for path in glob.glob(os.path.join(folder, "audio", "*.wav")):
        os.remove(path)
    shutil.rmtree(os.path.join(folder, "build"), ignore_errors=True)
    final = os.path.join(folder, "final.mp4")
    if os.path.exists(final):
        os.remove(final)

    print("rewritten %s (%d lines, %d characters)" % (folder, len(lines), sum(len(x) for x in lines)))
    for line in lines:
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
