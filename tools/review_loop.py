#!/usr/bin/env python3
"""Shared Telegram utilities. Episode state is in episode_state.py."""
import argparse, json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone
IST = timezone(timedelta(hours=5,minutes=30))
QUEUE = os.environ.get("QUEUE_PATH", "content/queue.json")

def now():
    return datetime.now(IST).replace(microsecond=0)


def iso(dt):
    return dt.isoformat()


def parse(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def load(path=None, fallback=None):
    path = path or QUEUE
    if not os.path.exists(path):
        return fallback if fallback is not None else {"episodes": []}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data


def save(data, path=None):
    path = path or QUEUE
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def load_queue():
    data = load(QUEUE, {"episodes": []})
    data.setdefault("episodes", [])
    return data


def save_queue(data):
    save(data, QUEUE)


def notion_comment(page_id, text):
    key = os.environ.get("NOTION_API_KEY")
    if not key or not page_id:
        return None
    body = {"parent": {"page_id": page_id}, "rich_text": [{"type": "text", "text": {"content": text[:1900]}}]}
    req = urllib.request.Request("https://api.notion.com/v1/comments", data=json.dumps(body).encode(),
                                 method="POST", headers={"Authorization": f"Bearer {key}",
                                 "Notion-Version": "2022-06-28", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("id")


CHAT_CACHE = os.environ.get("TELEGRAM_CHAT_PATH", "content/telegram.json")


def telegram_chat_id(tok):
    """The chat to alert: TELEGRAM_CHAT_ID if it is set, else the one found before, else the last chat
    that ever messaged the bot. Only the token has to be set by hand."""
    env = os.environ.get("TELEGRAM_CHAT_ID")
    if env:
        return str(env), "TELEGRAM_CHAT_ID"
    if os.path.exists(CHAT_CACHE):
        try:
            with open(CHAT_CACHE, encoding="utf-8") as f:
                cached = json.load(f).get("chat_id")
        except (OSError, ValueError):
            cached = None
        if cached:
            return str(cached), "the chat id saved in " + CHAT_CACHE
    try:
        with urllib.request.urlopen(
                f"https://api.telegram.org/bot{tok}/getUpdates?limit=100&allowed_updates=%5B%22message%22%5D",
                timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:200]
        return None, f"getUpdates returned HTTP {e.code}: {detail}"
    except Exception as e:
        return None, f"getUpdates failed: {e}"
    if not data.get("ok"):
        return None, f"getUpdates said: {data.get('description')}"
    for update in reversed(data.get("result") or []):
        chat = ((update.get("message") or update.get("edited_message") or {}).get("chat") or {})
        if chat.get("id"):
            who = chat.get("username") or chat.get("first_name") or chat.get("title") or "no name"
            try:
                os.makedirs(os.path.dirname(CHAT_CACHE) or ".", exist_ok=True)
                with open(CHAT_CACHE, "w", encoding="utf-8") as f:
                    json.dump({"chat_id": chat["id"], "who": who, "type": chat.get("type"),
                               "found_at": iso(now())}, f, ensure_ascii=False, indent=1)
                    f.write("\n")
            except OSError:
                pass
            return str(chat["id"]), f"getUpdates (chat {who}, {chat.get('type')})"
    return None, ("getUpdates has no message from anyone: send the bot any message once "
                  "(Telegram only keeps updates for 24 hours)")


def esc(text):
    """Telegram's HTML parse mode needs these three escaped, or the message is rejected."""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def tap_data(verb, e):
    """The callback_data a button carries: the verb and the episode folder, inside Telegram's 64 bytes."""
    return ("%s:%s" % (verb, os.path.basename(str(e.get("dir", "")).rstrip("/"))))[:64]


def telegram(text, tok=None, chat=None, parse_mode=None, reply_markup=None):
    """Send one alert. Returns (ok, detail) and never hides why it failed."""
    tok = tok or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not tok:
        return False, "TELEGRAM_BOT_TOKEN is not set, so no alert can be sent"
    if not chat:
        chat, how = telegram_chat_id(tok)
        if not chat:
            if "HTTP 401" in how:
                return False, "the bot token was rejected by Telegram (" + how + ")"
            return False, "no chat to send to: " + how
    payload = {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_markup:
        payload["reply_markup"] = reply_markup
    body = json.dumps(payload).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            got = json.load(r)
    except urllib.error.HTTPError as e:
        return False, f"sendMessage returned HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}"
    except Exception as e:
        return False, f"sendMessage failed: {e}"
    if not got.get("ok"):
        return False, f"sendMessage said: {got.get('description')}"
    msg = (got.get("result") or {}).get("message_id")
    return True, f"chat {chat}, message {msg}, sent at {iso(now())}"


QUEUE_PAGE_URL = os.environ.get(
    "NOTION_QUEUE_URL", "https://app.notion.com/p/Bharat-Unfolded-queue-4327b83d09cc8148bb96d39e11ecf932")


def edit_message(tok, chat, message_id, text, markup=None):
    """Edit an existing message instead of sending another one. Used by the status lines so one
    episode owns one message that changes as it moves."""
    tok = tok or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not (tok and chat and message_id):
        return False
    body = {"chat_id": chat, "message_id": int(message_id), "text": text[:4000], "parse_mode": "HTML",
            "disable_web_page_preview": True}
    if markup:
        body["reply_markup"] = markup
    req = urllib.request.Request("https://api.telegram.org/bot%s/editMessageText" % tok,
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return bool(json.load(r).get("ok"))
    except Exception as e:
        print("could not edit the message: %s" % str(e)[:160])
        return False


def cmd_ping(a):
    text = a.text or ("Bharat Unfolded test alert. If you can read this on your phone, the review "
                      "alert path works. Nothing was posted.")
    ok, detail = telegram(text)
    print(("sent: " + detail) if ok else ("ALERT NOT SENT: " + detail))
    return 0 if ok else 3



if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['ping'])
    parser.add_argument('--text')
    sys.exit(cmd_ping(parser.parse_args()))
