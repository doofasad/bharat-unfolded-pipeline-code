"""Notion HTTP and block helpers for the read-only timeline."""
import json
import os
import urllib.error
import urllib.request

KEY = os.environ.get("NOTION_API_KEY", "")
PAGE = os.environ.get("NOTION_PAGE_ID", "")
API = "https://api.notion.com/v1/"
VERSION = "2022-06-28"

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + KEY,
                                          "Notion-Version": VERSION,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise SystemExit("FAIL: notion %s %s -> HTTP %s %s" % (method, path, e.code, detail))


def children(block_id):
    out, cursor = [], None
    while True:
        path = "blocks/%s/children?page_size=100" % block_id
        if cursor:
            path += "&start_cursor=" + cursor
        page = api("GET", path)
        out.extend(page.get("results", []))
        if not page.get("has_more"):
            return out
        cursor = page.get("next_cursor")


def rich_text(block):
    kind = block.get("type", "")
    payload = block.get(kind) or {}
    return "".join(part.get("plain_text", "") for part in (payload.get("rich_text") or []))


def para(text):
    return {"object": "block", "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": text[:1900]}}]}}


def code(text):
    return {"object": "block", "type": "code",
            "code": {"rich_text": [{"type": "text", "text": {"content": text[:1900]}}], "language": "plain text"}}


def heading(text, level=2):
    key = "heading_%d" % level
    return {"object": "block", "type": key,
            key: {"rich_text": [{"type": "text", "text": {"content": text[:1900]}}]}}


def set_text(block_id, text, kind):
    body = {kind: {"rich_text": [{"type": "text", "text": {"content": text[:1900]}}]}}
    api("PATCH", "blocks/" + block_id, body)


def append(page_id, blocks, after=None):
    body = {"children": blocks}
    if after:
        body["after"] = after
    return api("PATCH", "blocks/%s/children" % page_id, body)
