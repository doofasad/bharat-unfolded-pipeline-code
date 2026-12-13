"""Stage 2: voice the narration, and give the end card the outro that was already paid for.

In:  episodes/NN/script.json (the end card line may be in it)
Out: episodes/NN/audio/segN.wav and durs.json

What is voiced: the narration lines only. The end card line is never sent to Sarvam. It becomes the
last segment instead, copied from content/assets/outro_closer.wav, the closer voice episode 04 paid
for, so the video ends with one end card carrying real audio and no credits are spent on it.

durs.json has one entry per segment, narration first, then the end card, which is exactly the length
of scenes.json (narration scenes plus the renderer's end card scene).

Guard: never regenerates an existing narration segment unless --force is passed explicitly.
Needs SARVAM_API_KEY in the environment (repo secret, added by the owner)."""
import datetime, hashlib, json, os, re, shutil, subprocess, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draft_episode import is_end_card, narration_indices, CLOSER   # one definition of the end card

d = sys.argv[1]
force = "--force" in sys.argv
key = os.environ.get("SARVAM_API_KEY")
if not key:
    print("FAIL: SARVAM_API_KEY not set"); sys.exit(1)
lines = json.load(open(os.path.join(d, "script.json"), encoding="utf-8"))
out = os.path.join(d, "audio"); os.makedirs(out, exist_ok=True)
SETTINGS = {"model": "bulbul:v3", "speaker": "shubh", "language": "hi-IN", "pace": 0.92,
            "pace_method": "ffmpeg atempo"}
OUTRO = os.path.join("content", "assets", "outro_closer.wav")
USAGE = os.path.join("content", "usage.jsonl")


def log_use(chars):
    """One line per billed TTS request, so the credit report can project runway."""
    try:
        os.makedirs("content", exist_ok=True)
        with open(USAGE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "tts", "provider": "sarvam", "model": "bulbul:v3",
                                "chars": chars,
                                "at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).replace(microsecond=0).isoformat()},
                               ensure_ascii=False) + "\n")
    except Exception as e:
        print("usage log skipped:", e)


def tts(text, dest):
    if is_end_card(text):
        raise SystemExit("REFUSED: the end card must never be voiced: %r" % text[:60])
    body = json.dumps({"text": text, "target_language_code": "hi-IN", "speaker": "shubh",
                       "model": "bulbul:v3", "output_audio_codec": "wav"}).encode()
    req = urllib.request.Request("https://api.sarvam.ai/text-to-speech", data=body,
                                 headers={"api-subscription-key": key, "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    log_use(len(text))
    import base64
    open(dest, "wb").write(base64.b64decode(r["audios"][0]))


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", p]))


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


narr = [lines[i] for i in narration_indices(lines)]
skipped = len(lines) - len(narr)
print("script lines: %d, narration: %d, end card lines kept for the screen: %d" % (len(lines), len(narr), skipped))

mp = os.path.join(d, "voice_manifest.json")
man = json.load(open(mp)) if os.path.exists(mp) else {"settings": SETTINGS, "segments": []}
man["settings"] = SETTINGS
segs = man.get("segments", [])
stale = [i for i, seg in enumerate(segs) if i < len(narr) and seg.get("text") != narr[i]]
if stale and not force:
    print("FAIL: text changed for segments", stale, "- script approval and --force needed to regenerate")
    sys.exit(1)

durs, entries = [], []
for i, line in enumerate(narr):
    raw = os.path.join(out, "raw%d.wav" % i); seg = os.path.join(out, "seg%d.wav" % i)
    if os.path.exists(seg) and i not in stale and not force:
        print("keep", seg)
    else:
        if not os.path.exists(raw) or force or i in stale:
            print("tts line", i, len(line), "chars"); tts(line, raw)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-filter:a", "atempo=0.92", seg], check=True)
    dd = dur(seg); durs.append(dd)
    entries.append({"text": line, "duration": round(dd, 3), "kind": "narration", "sha256": sha(seg)})

# the end card: the cached outro, never the API
card = os.path.join(out, "seg%d.wav" % len(narr))
if not os.path.exists(OUTRO):
    raise SystemExit("FAIL: the cached outro is missing at %s; refusing to build a video with a "
                     "silent or missing end card" % OUTRO)
if not os.path.exists(card) or sha(card) != sha(OUTRO):
    shutil.copyfile(OUTRO, card)
    print("end card: copied the cached outro, Sarvam not called")
else:
    print("end card: cached outro already in place")
dd = dur(card); durs.append(dd)
entries.append({"text": CLOSER, "duration": round(dd, 3), "kind": "end_card", "audio": OUTRO,
                "sha256": sha(card)})

man["segments"] = entries
json.dump(man, open(mp, "w"), ensure_ascii=False, indent=1)
json.dump(durs, open(os.path.join(d, "durs.json"), "w"))
print("segments %d (narration %d + end card 1), voiced chars this run %d"
      % (len(durs), len(narr), sum(len(x) for x in narr) if force else 0))
print("durs", [round(x, 2) for x in durs])
