"""Wikimedia Commons client for the licence gate.

Everything here reads the licence from the file's own page metadata (extmetadata) fetched at
verification time. Nothing reads a licence out of a file name, a page title or the seed sheet.

Network calls are serialised by the caller; this module does not sleep.
"""
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "bharat-unfolded-licence-gate/1.0 "
                    "(https://github.com/doofasad/bharat-unfolded)"}
PAGE_HOST = "commons.wikimedia.org"
META_KEYS = ("LicenseShortName", "LicenseUrl", "UsageTerms", "Artist", "Credit",
             "AttributionRequired", "Copyrighted", "ImageDescription", "ObjectName", "License")
BITMAP_MIME = ("image/jpeg", "image/png", "image/webp", "image/tiff")


class CommonsError(Exception):
    pass


def _open(url, timeout=45):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.geturl(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, url, e.read()
    except Exception as e:  # noqa: BLE001 - the gate must record a failure, never crash on it
        return 0, url, str(e).encode()


def api(params, timeout=45):
    q = urllib.parse.urlencode(params)
    status, _, body = _open(API + "?" + q, timeout=timeout)
    if status != 200:
        raise CommonsError("the Commons API answered HTTP %s" % status)
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        raise CommonsError("the Commons API did not return JSON")


def strip_html(value):
    if not value:
        return ""
    s = re.sub(r"<[^>]*>", " ", str(value))
    s = html.unescape(s)
    return " ".join(s.split()).strip()


def file_title_from_page(url):
    """'https://commons.wikimedia.org/wiki/File:Foo.jpg' -> 'File:Foo.jpg'. None when it is not one."""
    if not url or not isinstance(url, str):
        return None
    try:
        p = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    if p.hostname not in (PAGE_HOST, "www." + PAGE_HOST):
        return None
    path = urllib.parse.unquote(p.path)
    if not path.startswith("/wiki/File:"):
        return None
    title = path[len("/wiki/"):]
    title = title.split("#")[0]
    if len(title) <= len("File:"):
        return None
    return title


def canonical_page(title):
    return "https://" + PAGE_HOST + "/wiki/" + urllib.parse.quote(title.replace(" ", "_"),
                                                                  safe=":/")


def norm_title(title):
    """The API normalises 'File:A_b.jpg' to 'File:A b.jpg'; compare on that form."""
    return " ".join((title or "").replace("_", " ").split()).strip()


def imageinfo(titles):
    """Batch imageinfo for File: titles. Returns {title: dict} with the licence metadata only."""
    out = {}
    titles = list(dict.fromkeys(t for t in titles if t))
    for i in range(0, len(titles), 20):
        chunk = titles[i:i + 20]
        data = api({
            "action": "query", "format": "json", "formatversion": "2",
            "titles": "|".join(chunk), "prop": "imageinfo",
            "iiprop": "url|mime|size|extmetadata|sha1",
            "iiextmetadatafilter": "|".join(META_KEYS),
        })
        for page in (data.get("query") or {}).get("pages") or []:
            title = page.get("title")
            info = {"title": title, "missing": bool(page.get("missing")),
                    "descriptionurl": None, "file_url": None, "mime": None, "size": None,
                    "sha1": None, "metadata": {}}
            ii = (page.get("imageinfo") or [None])[0]
            if ii:
                info.update({"descriptionurl": ii.get("descriptionurl"),
                             "file_url": ii.get("url"), "mime": ii.get("mime"),
                             "size": ii.get("size"), "sha1": ii.get("sha1")})
                md = ii.get("extmetadata") or {}
                for k in META_KEYS:
                    if k in md:
                        info["metadata"][k] = md[k].get("value")
            out[norm_title(title)] = info
            out[title] = info
    return out


def confirm_page(page_url):
    """Fetch the source page itself and report what came back."""
    status, final_url, body = _open(page_url)
    text = body.decode("utf-8", "replace") if body else ""
    title = file_title_from_page(final_url) or file_title_from_page(page_url)
    looks_missing = "Wikipedia does not have a file page" in text or "noarticletext" in text
    return {
        "requested_url": page_url,
        "status": status,
        "final_url": final_url,
        "redirected": bool(final_url and final_url.rstrip("/") != page_url.rstrip("/")),
        "title": title,
        "page_looks_missing": looks_missing,
    }


def fetch_asset(page_url):
    """Verify one source page and return its evidence. Never raises for a bad asset."""
    ev = {"source": page_url, "error": None, "page": None, "info": None,
          "licence": "", "licence_url": "", "creator": "", "creator_field": "",
          "attribution_required": None, "usage_terms": "", "title": "", "mime": ""}
    title = file_title_from_page(page_url)
    if not title:
        ev["error"] = "not a Wikimedia Commons file page"
        return ev
    page = confirm_page(page_url)
    ev["page"] = page
    if page["status"] != 200:
        ev["error"] = "the source page answered HTTP %s" % page["status"]
        return ev
    if page["page_looks_missing"]:
        ev["error"] = "the source page says the file does not exist"
        return ev
    title = page["title"] or title
    items = imageinfo([title])
    info = items.get(norm_title(title)) or items.get(title) or {}
    ev["info"] = info
    if not info or info.get("missing"):
        ev["error"] = "Commons reports no such file page"
        return ev
    md = info.get("metadata") or {}
    ev["title"] = info.get("title") or title
    ev["mime"] = info.get("mime") or ""
    ev["licence"] = strip_html(md.get("LicenseShortName"))
    ev["licence_url"] = strip_html(md.get("LicenseUrl"))
    ev["usage_terms"] = strip_html(md.get("UsageTerms"))
    for field in ("Artist", "Credit"):
        value = strip_html(md.get(field))
        if value and not ev["creator"]:
            ev["creator"], ev["creator_field"] = value, field
    ar = md.get("AttributionRequired")
    if ar is not None:
        ev["attribution_required"] = str(ar).strip().lower() == "true"
    if info.get("descriptionurl"):
        ev["source"] = info["descriptionurl"]
    return ev


def search_candidates(query, limit=10):
    """Commons file search restricted to bitmaps. Returns File: titles."""
    data = api({
        "action": "query", "format": "json", "formatversion": "2",
        "list": "search", "srsearch": "%s filetype:bitmap" % query,
        "srnamespace": "6", "srlimit": str(limit),
    })
    hits = ((data.get("query") or {}).get("search") or [])
    return [h.get("title") for h in hits if h.get("title")]


def name_tokens(value):
    return [t for t in re.split(r"[^a-z0-9]+", (value or "").casefold()) if len(t) > 2]


def matches_bytes(path, commons_sha1):
    """Commons reports SHA-1 in base 36. Also accept its hexadecimal representation."""
    import hashlib
    import re
    if not isinstance(commons_sha1, str) or not re.fullmatch(r'[a-z0-9]{1,40}', commons_sha1):
        return False
    h = hashlib.sha1()  # Wikimedia's revision checksum, not a security signature
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1048576), b''):
            h.update(chunk)
    digest = h.hexdigest()
    if len(commons_sha1) == 40:
        return digest == commons_sha1
    return int(digest, 16) == int(commons_sha1, 36)
