#!/usr/bin/env python3
"""One Telegram line per pipeline event: posted, failed, queued, missed, retried.

His spec, 11 Dec 2026: one line each, date, title, status, and the time where it matters. No
paragraphs and no diagnostics. A failure carries a short reason in the same line. A miss (a cron that
never fired) is a different event from a failure (something broke), and a queued script is neither.

  Bharat Unfolded · 11 Dec · Atal Tunnel · ✅ posted 5:56pm
  Bharat Unfolded · 11 Dec · Anji Khad Bridge · ❌ failed, video did not render
  11 Dec · Signature Bridge · queued, posts 12 Dec
  11 Dec · no post went out, GitHub skipped both fires
  11 Dec · Atal Tunnel · retry 2 of 3, upload timed out
  11 Dec · Atal Tunnel · posted 6:04pm, after 1 retry

Retries: a retry line is sent when the wait before it is 20 seconds or more, which is the pipeline's
retry gap. An attempt that succeeds a second after the first failed one sends nothing, because there
was no delay for him to care about.

Usage:
  python3 tools/notify_line.py --status posted --dir episodes/03-atal-tunnel [--retries 1]
  python3 tools/notify_line.py --status failed --dir episodes/XX --reason "video did not render"
  python3 tools/notify_line.py --status queued --dir episodes/XX [--posts-on 2026-12-12]
  python3 tools/notify_line.py --status miss --reason "GitHub skipped both fires"
  python3 tools/notify_line.py --status retry --dir episodes/XX --attempt 2 --max 3 --reason "upload timed out"
Env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (or the chat the bot already knows)
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import review_loop as rl

IST = timezone(timedelta(hours=5, minutes=30))
MAX_REASON = 100
SERIES = "Bharat Unfolded"
ICON = {"posted": "\u2705", "failed": "\u274c", "queued": "\u23f3", "miss": "\u26a0\ufe0f",
        "retry": "\U0001f501"}


def now():
    return datetime.now(IST).replace(microsecond=0)


def arg(name, default=""):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def short_title(directory):
    """The part of the title before the colon: 'Atal Tunnel', not the whole YouTube title."""
    for path in (os.path.join(directory, "meta.json"),):
        try:
            with open(path, encoding="utf-8") as f:
                title = str(json.load(f).get("title") or "")
        except (OSError, ValueError):
            title = ""
        if title:
            head = title.split("|")[0].split(":")[0].strip()
            return head or title
    # fall back to the folder slug: 03-atal-tunnel -> Atal Tunnel
    slug = os.path.basename(str(directory).rstrip("/")).split("-", 1)[-1]
    return " ".join(w.capitalize() for w in slug.replace("_", "-").split("-"))


def short_reason(reason):
    """Enough to know what broke, in one line. Cut by length, not by a fixed word count: five words of
    "the poster refused the upload: HTTP 400" loses the 400, which is the only part worth reading."""
    text = " ".join(str(reason or "").replace("\n", " ").split())
    text = text.replace("FAIL:", " ").strip()
    # A poster error carries a JSON body; the only part worth reading is the provider's own message.
    body = re.search(r'"message"\s*:\s*"([^"]{1,80})"', text)
    if "{" in text:
        text = text.split("{", 1)[0].rstrip(" ,;:")
        if body:
            text = "%s (%s)" % (text, body.group(1))
    if len(text) <= MAX_REASON:
        return text.rstrip(",.;:")
    cut = text[:MAX_REASON].rsplit(" ", 1)[0]
    return (cut or text[:MAX_REASON]).rstrip(",.;:") + "\u2026"


def line_for(status, directory, reason, attempt, maximum, retries, posts_on):
    day = now().strftime("%-d %b")
    title = short_title(directory) if directory else ""
    icon = ICON.get(status, "")
    if status == "posted":
        text = "%s \u00b7 %s \u00b7 %s \u00b7 %s posted %s" % (SERIES, day, title, icon,
                                                              now().strftime("%-I:%M%p").lower())
        if retries:
            text += ", after %d retr%s" % (retries, "y" if retries == 1 else "ies")
        return text
    if status == "failed":
        return "%s \u00b7 %s \u00b7 %s \u00b7 %s failed, %s" % (SERIES, day, title, icon,
                                                               short_reason(reason) or "the run log has it")
    if status == "queued":
        when = posts_on or (now() + timedelta(days=1)).strftime("%-d %b")
        return "%s \u00b7 %s \u00b7 %s \u00b7 %s queued, posts %s" % (SERIES, day, title, icon, when)
    if status == "retry":
        return "%s \u00b7 %s \u00b7 %s \u00b7 %s retry %s of %s, %s" % (
            SERIES, day, title, icon, attempt or "?", maximum or "?",
            short_reason(reason) or "trying again")
    if status == "miss":
        return "%s \u00b7 %s \u00b7 %s no post went out, %s" % (SERIES, day, icon,
                                                                short_reason(reason) or "no run was created")
    raise SystemExit("unknown status %r" % status)


# The Share button hands him a WhatsApp deep link. That route dies when Instinct leaves WhatsApp on
# 14 Dec 2026, so it is a bridge, not the design. Decided 11 Dec 2026: the button is DROPPED on the
# 14th, not repointed. Telegram has no equivalent prefill (t.me/<bot>?start= carries a start payload,
# not free text), and Telegram's own forward control already does the job in one tap once he is on
# Telegram with Instinct, whatever this code does. Do not build a Telegram share.
# Reminder: never send unlabelled sample lines to his chat. On 11 Dec six demo lines were mistaken for
# real events; a demo goes as one message that says it is a demo, or not at all.
INSTINCT_WA = "16508702892"


def share_url(context):
    """A wa.me deep link that opens his WhatsApp thread with Instinct, the message already composed.

    A URL button, not a callback: there is no route from Telegram into his WhatsApp thread that does
    not involve him pressing send, and a callback that pretended otherwise would be worse than a link.
    """
    import urllib.parse
    return "https://wa.me/%s?text=%s" % (INSTINCT_WA, urllib.parse.quote(str(context)[:1200]))


def share_button(context):
    return {"text": "Share with Instinct", "url": share_url(context)}


def context_block(status, directory, reason, attempt, maximum, retries, run_id):
    """What Instinct needs to act without asking: date, title and number, status, time, run, link."""
    title = short_title(directory) if directory else "-"
    num = os.path.basename(str(directory).rstrip("/")).split("-")[0] if directory else "-"
    lines = ["%s · %s · %s (#%s)" % (SERIES, now().strftime("%d %b"), title, num),
             "status: %s at %s" % (status, now().strftime("%-I:%M%p").lower()),
             "channel: Funda Mentality (YouTube Shorts)",
             "run: %s" % (run_id or os.environ.get("GITHUB_RUN_ID") or "-")]
    if reason:
        lines.append("reason: %s" % short_reason(reason))
    if status == "retry":
        lines.append("attempt: %s of %s" % (attempt, maximum))
    if retries:
        lines.append("retries: %s" % retries)
    try:
        import json as _j
        q = _j.load(open(os.path.join(ROOT, "content", "queue.json"), encoding="utf-8"))
        row = [e for e in q.get("episodes", []) if str(e.get("dir", "")).rstrip("/") == str(directory).rstrip("/")]
        if row and row[0].get("video_url"):
            lines.append("video: %s" % row[0]["video_url"])
    except Exception:
        pass
    return "\n".join(lines)


NOTIFY_STATE = os.path.join(ROOT, "content", "notify_state.json")


def _state():
    try:
        with open(NOTIFY_STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(state):
    try:
        os.makedirs(os.path.dirname(NOTIFY_STATE), exist_ok=True)
        with open(NOTIFY_STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
    except OSError as e:
        print("notify state not saved: %s" % str(e)[:120])


def remember(directory, detail):
    """Keep the message id of the line that owns this episode today, so later events edit it rather
    than adding another message to the chat. One episode, one message."""
    if not directory:
        return
    m = re.search(r"message (\d+)", str(detail or ""))
    chat = re.search(r"chat (-?\d+)", str(detail or ""))
    if not m:
        return
    state = _state()
    state[os.path.basename(str(directory).rstrip("/"))] = {
        "chat": chat.group(1) if chat else os.environ.get("TELEGRAM_CHAT_ID", ""),
        "message_id": int(m.group(1)), "date": now().strftime("%Y-%m-%d"), "at": now().isoformat()}
    _save_state(state)


def owner_message(directory):
    """The message this episode already owns today, or None."""
    if not directory:
        return None
    row = _state().get(os.path.basename(str(directory).rstrip("/")))
    if row and row.get("date") == now().strftime("%Y-%m-%d"):
        return row
    return None


def keyboard_for(status, directory):
    """The buttons that sit under each line. Share with Instinct is on every one of them, as a URL
    button, because no route from Telegram into his WhatsApp thread exists without him pressing send.
    """
    slug = os.path.basename(str(directory).rstrip("/")) if directory else ""
    rows = []
    if status == "failed" and slug:
        rows.append([{"text": "Retry now", "callback_data": "retry:" + slug},
                     {"text": "Skip to next", "callback_data": "skip:" + slug}])
    if status == "miss":
        rows.append([{"text": "Post now", "callback_data": "postnow"}])
    ctx = context_block(status, directory, arg("--reason"), arg("--attempt"), arg("--max"),
                        int(arg("--retries", "0") or 0), os.environ.get("GITHUB_RUN_ID"))
    rows.append([share_button(ctx)])
    return {"inline_keyboard": rows}


def main():
    status = arg("--status")
    if status not in ICON:
        print(__doc__)
        return 2
    text = line_for(status, arg("--dir"), arg("--reason"),
                    arg("--attempt"), arg("--max"), int(arg("--retries", "0") or 0), arg("--posts-on"))
    print(text)
    if "--dry-run" in sys.argv:
        return 0
    directory = arg("--dir")
    markup = keyboard_for(status, directory)
    owned = owner_message(directory)
    if owned and owned.get("message_id"):
        # the episode already has a message today: edit it instead of adding another line
        ok = rl.edit_message(os.environ.get("TELEGRAM_BOT_TOKEN"), owned.get("chat"), owned["message_id"],
                             text, markup)
        detail = "edited message %s" % owned["message_id"]
        if not ok:
            ok, detail = rl.telegram(text, reply_markup=markup)
    else:
        ok, detail = rl.telegram(text, reply_markup=markup)
    if ok:
        remember(directory, detail)
    if not ok:
        print("line not sent: " + detail, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
