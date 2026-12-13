#!/usr/bin/env python3
"""The credit line and the credit alerts for the Bharat Unfolded automation.

Two things, one tool:
  --dashboard   the once-a-day block: how much was used, what is left, the runway, and the pipeline
                counts he asked for (ideas pending, scripts queued, episodes posted).
  --alerts      the checks that must not wait for the daily line: a balance under 20 per cent of the
                pack it was bought with, and a pack inside 14 days of expiry. Fires once when a
                condition is crossed, and stays quiet until it recovers and crosses again.

Sarvam has no balance endpoint, so the balance is the anchor the owner read off Settings > Billing
(content/credit_anchor.json) minus everything billed since (content/usage.jsonl). That is a computed
balance, not a read one, and the line says so when the anchor is old.

Prices, from Sarvam's published pay-as-you-go rates on 10 Dec 2026:
  sarvam-105b  Rs 10 per 1M input, Rs 25 per 1M output
  bulbul:v3    Rs 3 per 1,000 characters
Groq and Gemini are free tiers here, so their tokens cost nothing and are counted separately.

Usage: python3 tools/credits_line.py --dashboard [--dry-run] | --alerts [--dry-run]
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import review_loop as rl                      # one Telegram sender for the whole pipeline

IST = timezone(timedelta(hours=5, minutes=30))
ANCHOR = os.path.join(ROOT, "content", "credit_anchor.json")
USAGE = os.path.join(ROOT, "content", "usage.jsonl")
STATE = os.path.join(ROOT, "content", "credit_alert_state.json")
PRICES = {"sarvam-105b": (10.0, 25.0), "gemma4": (35.0, 90.0)}
PER_1K_CHARS = 3.0
LOW_FRACTION = 0.20
EXPIRY_DAYS = 14


def now():
    return datetime.now(IST).replace(microsecond=0)


def parse(s):
    try:
        return datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def usage_rows():
    out = []
    if not os.path.exists(USAGE):
        return out
    for line in open(USAGE, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def tokens(row):
    usage = row.get("usage") or {}
    tin = usage.get("prompt_tokens") or usage.get("promptTokenCount") or 0
    tout = usage.get("completion_tokens") or usage.get("candidatesTokenCount") or 0
    return int(tin), int(tout)


def cost(row):
    """Rupees for one billed row, and the units it used. Free providers return zero."""
    if row.get("kind") == "tts":
        chars = row.get("chars") or 0
        return chars / 1000.0 * PER_1K_CHARS, chars
    price = PRICES.get(str(row.get("model") or ""))
    tin, tout = tokens(row)
    if not price:
        return 0.0, tin + tout          # groq, gemini: free tier, counted in tokens only
    return (tin / 1e6) * price[0] + (tout / 1e6) * price[1], tin + tout


def money():
    anchor = load(ANCHOR, {})
    balance = float(anchor.get("balance") or 0.0)
    as_of = parse(anchor.get("as_of"))
    rows = usage_rows()
    spent_since = spent_24h = spent_7d = 0.0
    tts_chars = 0
    free_tokens = 0
    calls = 0
    cut24, cut7 = now() - timedelta(hours=24), now() - timedelta(days=7)
    for row in rows:
        at = parse(row.get("at"))
        if at is None:
            continue
        c, units = cost(row)
        if row.get("kind") == "tts":
            tts_chars += units
        elif c == 0:
            free_tokens += units
        if as_of and at >= as_of:
            spent_since += c
        if at >= cut24:
            spent_24h += c
            calls += 1
        if at >= cut7:
            spent_7d += c
    left = balance - spent_since
    burn = spent_7d / 7.0 if spent_7d else 0.0
    per_episode = None
    # one episode costs its voice plus five drafts' worth of paid calls; measured on 11 Dec 2026
    voice = tts_chars / 1000.0 * PER_1K_CHARS
    return {"balance_at_anchor": balance, "as_of": as_of, "left": left, "spent_since": spent_since,
            "spent_24h": spent_24h, "spent_7d": spent_7d, "burn": burn, "tts_chars": tts_chars,
            "free_tokens": free_tokens, "calls": calls, "anchor": anchor}


def episode_cost():
    """What one episode costs, measured rather than averaged over quiet days.

    A posted episode is one voice (its own narration characters, at Rs 3 per 1,000) plus the paid
    reviewer calls behind the drafts that fed the queue. The voice figure is taken from the scripts
    the pipeline actually has, so it tracks the 450 to 750 character bar instead of a guess.
    """
    chars = []
    eps = os.path.join(ROOT, "episodes")
    if os.path.isdir(eps):
        for name in sorted(os.listdir(eps)):
            path = os.path.join(eps, name, "script.json")
            if not os.path.exists(path):
                continue
            lines = load(path, [])
            if isinstance(lines, list) and lines:
                # the closer is on screen, not in the voice: the last line is not billed
                chars.append(sum(len(str(x)) for x in lines[:-1]))
    voice_chars = (sum(chars) / len(chars)) if chars else 600
    voice = voice_chars / 1000.0 * PER_1K_CHARS
    reviewer = []
    for row in usage_rows():
        if row.get("kind") == "reviewer_chat":
            c, _ = cost(row)
            if c > 0:
                reviewer.append(c)
    per_review = (sum(reviewer[-10:]) / len(reviewer[-10:])) if reviewer else 0.03
    return voice + 5 * per_review, voice_chars, per_review


def runway(m):
    """Days and episodes the balance still covers, from the measured cost of one episode."""
    per_episode, voice_chars, per_review = episode_cost()
    if per_episode <= 0:
        return None, None
    episodes = m["left"] / per_episode
    return episodes, episodes          # one episode a day, so days and episodes are the same


def counts():
    queue = load(os.path.join(ROOT, "content", "queue.json"), {"episodes": []})
    rows = queue.get("episodes", [])
    proposed = [e for e in rows if e.get("status") == "proposed" and not e.get("stages", {}).get("reviewed")]
    queued = [e for e in rows if e.get("status") in ("proposed", "built") and e.get("stages", {}).get("reviewed")]
    queued.sort(key=lambda e: e["stages"]["reviewed"])
    return {"seeds": len(proposed), "waiting": sum(bool(e.get("stages", {}).get("written")) for e in proposed),
            "queued": queued, "posted": sum(e.get("status") == "posted" for e in rows)}


def provider_usage(hours=24):
    """Calls and tokens per provider in the window, which is what a free tier is limited in."""
    cut = now() - timedelta(hours=hours)
    out = {}
    for row in usage_rows():
        at = parse(row.get("at"))
        if at is None or at < cut:
            continue
        prov = str(row.get("provider") or "sarvam")
        tin, tout = tokens(row)
        slot = out.setdefault(prov, {"calls": 0, "tokens": 0})
        slot["calls"] += 1
        slot["tokens"] += tin + tout
    return out


def provider_lines(m, hours=24):
    """One line per provider that is actually in use, in the unit that provider bills in.

    Sarvam bills rupees from a prepaid pack, so it shows the balance and the runway in episodes.
    Groq and Gemini are free tiers with a daily token cap, so they show tokens used against the cap
    and no balance, because there is no balance to show.
    """
    used = provider_usage(hours)
    lines = []
    sarv = used.get("sarvam", {"calls": 0, "tokens": 0})
    days, episodes = runway(m)
    lines.append("Sarvam · %.2f credits · about %s episodes" % (
        m["left"], ("%d" % episodes) if episodes else "?"))
    if "gemini" in used:
        lines.append("Gemini · free tier · %s tokens today · no balance" % "{:,}".format(used["gemini"]["tokens"]))
    if "groq" in used:
        lines.append("Groq · free tier · %s of 200,000 tokens today" % "{:,}".format(used["groq"]["tokens"]))
    return lines


def full_breakdown():
    """The expanded form, sent when he types "credits": every provider, who uses it, what it costs,
    what stops when it runs out."""
    m = money()
    days, episodes = runway(m)
    used = provider_usage()
    anchor = m["anchor"] or {}
    lines = ["<b>Credits, full breakdown</b>", ""]
    lines.append("<b>Sarvam</b> · %.2f credits left (prepaid, 1 credit = 1 rupee)" % m["left"])
    lines.append("  read from his %s figure minus Rs %.2f billed since" % (
        (m["as_of"].strftime("%d %b %H:%M") if m["as_of"] else "anchor"), m["spent_since"]))
    lines.append("  used by: 0a-draft (reviewer), 0-daily (voice), 7-script-duel, 3-voice, reviewer self-test")
    lines.append("  burn: about Rs 0.03 a draft for the reviewer, about Rs 1.47 an episode for the voice")
    lines.append("  runway: about %s episodes" % (("%d" % episodes) if episodes else "?"))
    lines.append("  expiry: %s" % ("none recorded; the anchor note says credits do not expire, unverified on Sarvam's side"
                                   if not anchor.get("expires_on") else anchor.get("expires_on")))
    lines.append("  if it runs out: no voice and no reviewer, so no episode can be finished")
    lines.append("")
    lines.append("<b>Groq</b> · free tier, 200,000 tokens and 1,000 requests a day")
    lines.append("  used by: 7-script-duel (cross-review), 9-burn-probe")
    lines.append("  today: %s tokens, %d calls" % ("{:,}".format(used.get("groq", {}).get("tokens", 0)),
                                                   used.get("groq", {}).get("calls", 0)))
    lines.append("  if it runs out: the optional cross-review stops")
    lines.append("")
    lines.append("<b>Gemini</b> · free tier, no balance")
    lines.append("  used by: 0a-draft (the writer), 7-script-duel, 9-burn-probe")
    lines.append("  today: %s tokens, %d calls" % ("{:,}".format(used.get("gemini", {}).get("tokens", 0)),
                                                   used.get("gemini", {}).get("calls", 0)))
    lines.append("  if it runs out: drafting stops; there is no fallback writer")
    lines.append("")
    lines.append("<b>YouTube upload</b> · the resumable uploader with a duplicate protection ledger")
    lines.append("  quota is not visible to me; default is 10,000 units a day and one upload is about 1,600")
    lines.append("  if it runs out: the poster refuses the upload and the post fails")
    lines.append("")
    lines.append("<b>Notion, Telegram, Wikimedia Commons</b> · free, no credits")
    lines.append("<b>GitHub Actions</b> · private repo, minutes are billable in principle; the API reports none to this token, so I cannot read it")
    return "\n".join(lines)


def dashboard_text():
    m, c = money(), counts()
    days, episodes = runway(m)
    anchor_age = ""
    if m["as_of"]:
        age = (now() - m["as_of"]).total_seconds() / 3600.0
        anchor_age = " (balance computed from his %s reading, %.0f h old)" % (
            m["as_of"].strftime("%d %b %H:%M"), age) if age >= 12 else ""
    order = ", ".join(str(e.get("dir", "")).split("/")[-1] for e in c["queued"]) or "none"
    per = provider_lines(m)
    lines = [
        "<b>Bharat Unfolded · %s</b>" % now().strftime("%d %b, %H:%M"),
        "Seeds unused: %d" % c["seeds"],
        "Scripts drafted, waiting on nothing: %d" % c["waiting"],
        "Queued for production: %d (%s)" % (c["queued"] and len(c["queued"]) or 0, order),
        "Posted to date: %d" % c["posted"],
    ] + per + [
        "Runway: %s" % ("about %d episodes (%d days)" % (episodes, days) if days else "not measurable yet"),
    ]
    return "\n".join(lines), m, c


def alert_texts():
    m = money()
    anchor = m["anchor"] or {}
    out = []
    pack = float(anchor.get("topup_credits") or anchor.get("balance") or 0.0)
    if pack > 0:
        floor = pack * LOW_FRACTION
        if m["left"] <= floor:
            out.append(("low", "<b>Sarvam credits low</b>\nRs %.2f left, under 20%% of the Rs %.0f pack. "
                               "About %s episodes at the current rate. Top up: Sarvam Settings &gt; Billing."
                        % (m["left"], pack, ("%d" % runway(m)[1]) if runway(m)[0] else "unknown")))
    expires = parse(anchor.get("expires_on"))
    if expires:
        days = (expires - now()).days
        if days <= EXPIRY_DAYS:
            out.append(("expiry", "<b>Sarvam credits expire soon</b>\n%s, in %d days. Rs %.2f unspent."
                        % (expires.strftime("%d %b %Y"), max(days, 0), m["left"])))
    return out, m


def dashboard_keys(text):
    """Three buttons and the share link. The share button carries the dashboard itself, so a tap
    opens WhatsApp with the whole block composed and he only has to send."""
    import notify_line
    return {"inline_keyboard": [[
        {"text": "Credits", "callback_data": "credits"},
        {"text": "Queue", "callback_data": "queue"},
        {"text": "Next up", "callback_data": "next"},
        {"text": "Logs", "callback_data": "logs"},
    ], [notify_line.share_button(notify_line.context_block("dashboard", "", "", None, None, 0,
                                                           os.environ.get("GITHUB_RUN_ID")) + "\n\n" + text)]]}


def send(text, markup=None):
    ok, detail = rl.telegram(text, parse_mode="HTML", reply_markup=markup)
    print(("sent: " if ok else "NOT sent: ") + detail)
    return ok


def main():
    dry = "--dry-run" in sys.argv
    if "--dashboard" in sys.argv:
        text, m, c = dashboard_text()
        print(text)
        if not dry:
            send(text, dashboard_keys(text))
        return 0
    if "--credits" in sys.argv:
        text = full_breakdown()
        print(text)
        if not dry:
            send(text)
        return 0
    if "--alerts" in sys.argv:
        state = load(STATE, {})
        fired = state.get("fired") or {}
        texts, m = alert_texts()
        active = {kind for kind, _ in texts}
        for kind in list(fired):
            if kind not in active:            # recovered: let it fire again if it crosses again
                fired.pop(kind, None)
        sent = 0
        for kind, text in texts:
            if fired.get(kind):
                print("already sent: %s" % kind)
                continue
            print(text)
            if not dry and send(text):
                fired[kind] = now().isoformat()
                sent += 1
        if not texts:
            print("no alert: balance Rs %.2f, no expiry recorded" % m["left"])
        if not dry:
            state["fired"] = fired
            state["checked_at"] = now().isoformat()
            rl.save(state, STATE)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
