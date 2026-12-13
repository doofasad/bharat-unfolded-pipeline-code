#!/usr/bin/env python3
"""Upload an episode to YouTube from the runner, with a resumable upload.

Why this exists: the Apps Script poster inlines the whole video as base64 in one request and dies at
Google's six minute execution limit, which cost the channel its 11 Dec post. The runner has 45 minutes
and no such wall, and a resumable upload survives a dropped connection instead of restarting.

All real uploads use the durable intent and receipt ledger.

Scope: exactly https://www.googleapis.com/auth/youtube.upload, and nothing else. This file calls one
YouTube endpoint, videos.insert, with part=snippet,status. It never reads analytics, comments, playlists
or channel settings, so a broader scope would be privilege we do not use and cannot justify.

Env:  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
Usage: python3 tools/post_youtube.py <episode-dir> [--dry-run]
       python3 tools/post_youtube.py --check-token      exchange the token, upload nothing
Exit: 0 uploaded (prints the video URL) or the token is good, 1 refused or failed, 3 the secrets are not set

No secrets are printed: the token exchange is reported by status, token lifetime, the granted
scope and whether the refresh token carries a Testing expiry. Never the token or secret itself.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import upload_ledger

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = ("https://www.googleapis.com/upload/youtube/v3/videos"
              "?uploadType=resumable&part=snippet,status")
CHUNK = 8 * 1024 * 1024          # 8 MB, a multiple of 256 KB as Google requires
CATEGORY = "28"                  # Science & Technology

# The token endpoint's reply, kept for --check-token to report. It holds no secret: only lifetimes
# and the granted scope. The access token itself is never stored here.
LAST_EXCHANGE = {}


def have_secrets():
    return all(os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def access_token():
    body = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        got = json.load(r)
    LAST_EXCHANGE.clear()
    for k in ("expires_in", "scope", "refresh_token_expires_in"):
        if k in got:
            LAST_EXCHANGE[k] = got[k]
    tok = got.get("access_token")
    if not tok:
        raise RuntimeError("the token exchange returned no access token")
    return tok


def start_session(tok, title, desc, size):
    body = json.dumps({
        "snippet": {"title": title[:95], "description": desc[:4900], "categoryId": CATEGORY},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }).encode()
    req = urllib.request.Request(UPLOAD_URL, data=body, method="POST", headers={
        "Authorization": "Bearer " + tok,
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(size),
        "X-Upload-Content-Type": "video/mp4",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            location = r.headers.get("Location")
    except urllib.error.HTTPError as e:
        # A refusal here happens before a single byte moves: the API not enabled on the project, the
        # granted scope not being youtube.upload, or quota. Google puts the reason in the body, and
        # without it every failure is a guess (11 Dec 2026: a bare "HTTP Error 403" cost a round trip).
        raise RuntimeError("the upload session was refused: HTTP %s %s"
                           % (e.code, e.read().decode("utf-8", "replace")[:600]))
    if not location:
        raise RuntimeError("no resumable session URL came back")
    return location


def accepted_offset(headers, sent, end):
    """The server's cumulative inclusive Range decides the next byte, never the local chunk."""
    value = headers.get("Range")
    if value is None:
        return sent  # no acknowledgement: retry the same offset, do not skip forward
    match = re.fullmatch(r"bytes=0-([0-9]+)", value.strip())
    if not match:
        raise RuntimeError("invalid upload acknowledgement range")
    next_offset = int(match.group(1)) + 1
    if not sent <= next_offset <= end + 1:
        raise RuntimeError("upload acknowledgement regressed or exceeded the chunk")
    return next_offset


def upload(session, path, tries=4):
    """Send the acknowledged remainder of the same resumable session; bound zero progress."""
    size = os.path.getsize(path)
    sent = 0
    with open(path, "rb") as f:
        while sent < size:
            f.seek(sent)
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            for attempt in range(1, tries + 1):
                req = urllib.request.Request(session, data=chunk, method="PUT", headers={
                    "Content-Length": str(len(chunk)),
                    "Content-Range": "bytes %d-%d/%d" % (sent, end, size),
                    "Content-Type": "video/mp4",
                })
                headers = None
                try:
                    with urllib.request.urlopen(req, timeout=600) as r:
                        if r.status in (200, 201):
                            return json.load(r)
                        if r.status == 308:
                            headers = r.headers
                        else:
                            raise RuntimeError("unexpected upload status %d" % r.status)
                except urllib.error.HTTPError as e:
                    if e.code == 308:
                        headers = e.headers
                    elif attempt == tries:
                        raise RuntimeError("upload failed at byte %d: HTTP %s" % (sent, e.code)) from None
                    else:
                        print("chunk failed (HTTP %s), retrying in %ds" % (e.code, 5 * attempt))
                except (OSError, TimeoutError) as e:
                    if attempt == tries:
                        raise RuntimeError("chunk transport failed at byte %d (%s)" %
                                           (sent, type(e).__name__)) from None
                if headers is not None:
                    next_offset = accepted_offset(headers, sent, end)
                    if next_offset > sent:
                        sent = next_offset
                        break
                if attempt < tries:
                    time.sleep(5 * attempt)
            else:
                raise RuntimeError("upload made no confirmed progress at byte %d" % sent)
    raise RuntimeError("upload finished without a video id")


def api_enabled(tok):
    """Is the YouTube Data API switched on for this project?

    A perfect token is not enough: API enablement is a separate switch, and when it is off every upload
    is refused with 403 accessNotConfigured no matter how good the credentials are (11 Dec 2026: exactly
    that, on a project nobody had enabled it on). A deliberately invalid insert tells the two apart
    without publishing anything, because an enabled API rejects the empty body with 400 and a disabled
    one never looks at the body at all.
    """
    # Deliberately broken JSON: a valid body opens a resumable session (HTTP 200) and leaves an
    # abandoned session behind, which is a worse probe than a body the API must reject. Broken JSON
    # cannot create anything; it can only be answered 400 (API on) or 403 accessNotConfigured (API off).
    req = urllib.request.Request(UPLOAD_URL, data=b'{"snippet":', method="POST", headers={
        "Authorization": "Bearer " + tok,
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": "0",
        "X-Upload-Content-Type": "video/mp4",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            print("api check: the endpoint answered HTTP %s for a body it should have rejected: %s"
                  % (r.status, r.read().decode("utf-8", "replace")[:200]))
            return True
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        if "accessNotConfigured" in detail or "has not been used in project" in detail:
            print("api check: FAIL - the YouTube Data API v3 is not enabled on this project: %s"
                  % detail[:300])
            return False
        print("api check: the API is enabled; it answered HTTP %s for the empty body: %s"
              % (e.code, detail[:200]))
        return True
    except Exception as e:
        print("api check: could not reach the upload endpoint: %s" % str(e)[:200])
        return True


def check_token():
    """Prove the refresh token still works without uploading anything.

    This exists because a project left in Testing hands out a refresh token that dies after seven days.
    The failure looks like a working pipeline that suddenly stops posting, so there is a weekly workflow
    that runs this and speaks only when the answer is no.
    """
    if not have_secrets():
        print("FAIL: YT_CLIENT_ID, YT_CLIENT_SECRET and YT_REFRESH_TOKEN are not all set; "
              "no upload attempted")
        return 3
    try:
        tok = access_token()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        print("FAIL: the refresh token was refused: HTTP %s %s" % (e.code, body))
        if "invalid_grant" in body:
            print("That is the seven day expiry: the Google Cloud project is in Testing. "
                  "See YOUTUBE-SETUP.md, step 1.")
        return 1
    except Exception as e:
        print("FAIL: the token exchange failed: %s" % str(e)[:200])
        return 1
    if not tok:
        print("FAIL: the token exchange returned no access token")
        return 1
    print("token ok: the refresh token still exchanges for an access token")
    print("access token lives %s seconds" % LAST_EXCHANGE.get("expires_in"))
    print("granted scope: %s" % LAST_EXCHANGE.get("scope"))
    rte = LAST_EXCHANGE.get("refresh_token_expires_in")
    if rte:
        print("refresh token expires in %s seconds (%.1f days): the project is in Testing, so the "
              "daily post stops when it lapses. Publish the app to In production, or move the app to a "
              "Personal-mode project. See YOUTUBE-SETUP.md, step 3." % (rte, float(rte) / 86400))
    else:
        print("refresh token: no Testing expiry returned, so the app is not in Testing")
    if not api_enabled(tok):
        return 1
    return 0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--check-token" in sys.argv:
        return check_token()
    if not args:
        print(__doc__)
        return 2
    folder = upload_ledger.episode_key(args[0])
    video = os.path.join(folder, "final.mp4")
    if "--dry-run" not in sys.argv and os.environ.get('CONFIRM_POST') != 'yes':
        raise RuntimeError('post gate not confirmed')
    missing = [k for k in ('YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN') if not os.environ.get(k)]
    if missing and "--dry-run" not in sys.argv:
        raise RuntimeError('missing ' + ', '.join(missing) + '; no upload attempted')
    if not os.path.exists(video):
        print("FAIL: no %s to upload" % video)
        return 1
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    title = meta.get("title", "")
    desc = subprocess.check_output([sys.executable, os.path.join(os.path.dirname(__file__),
                                                                "make_description.py"), folder]).decode()
    if "--dry-run" in sys.argv:
        print("would upload %s (%.1f MB) as %r" % (video, os.path.getsize(video) / 1e6, title[:60]))
        return 0
    tok = access_token()
    # Opening a resumable session sends no video bytes. Check API availability first; any
    # rejection here is not an uncertain upload. Reserve immediately before the first PUT.
    session = start_session(tok, title, desc, os.path.getsize(video))
    previous = upload_ledger.begin(folder)
    if previous:
        print('Recovered video already on YouTube: ' + upload_ledger.public_check(previous['video_id']))
        return 0
    try:
        got = upload(session, video)
    except Exception:
        # The server may have accepted the last chunk; do not print a session URL or retry
        # using a new session. The durable intent remains until reconciled.
        raise RuntimeError('upload outcome unknown; check YouTube Studio before attempting another upload') from None
    vid = got.get('id')
    upload_ledger.record(folder, vid)
    print('https://youtu.be/' + vid, flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit('FAIL: ' + str(exc))
