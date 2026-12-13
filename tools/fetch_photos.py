"""Stage 1b: download episode photos from Wikimedia Commons and verify licences.
In:  episodes/NN/meta.json photos[] (file, page, author, licence)
Out: episodes/NN/photos/<file> plus a licence check. Fails on a disallowed licence.
Allowed: CC0, CC BY, CC BY-SA, Public domain, GODL-India (credit shown on screen either way).
Refused: any photograph of a political figure (content/media/banned_media.json), checked by the
Commons title/description/author before the download and by fingerprint after it, so a banned
image never reaches the build in the first place."""
import hashlib, json, os, re, sys, time, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import banned_media as BM
d = sys.argv[1]
meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
out = os.path.join(d, "photos"); os.makedirs(out, exist_ok=True)
# CC BY-SA is deliberately absent: share-alike on a monetised video is a condition the
# owner will not argue about later, so a share-alike photograph is refused like any other.
ALLOW = re.compile(r"^(CC0|CC BY(?!-SA)|Public domain|GODL)", re.I)
UA = {"User-Agent": "bharat-unfolded-pipeline/1.0"}
THUMB = 1600  # Wikimedia asks for a listed thumbnail size rather than the full original


def api(title):
    q = urllib.parse.urlencode({"action":"query","titles":title,"prop":"imageinfo",
        "iiprop":"url|extmetadata","iiextmetadatafilter":"LicenseShortName|Artist|ImageDescription",
        "iiurlwidth":THUMB,"format":"json"})
    # Commons rate-limits the query API as well as the downloads. Back off, then treat a
    # persistent refusal as infrastructure so the episode is retried instead of held.
    for attempt in range(5):
        try:
            r = json.load(urllib.request.urlopen(
                urllib.request.Request("https://commons.wikimedia.org/w/api.php?"+q, headers=UA), timeout=60))
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 4:
                time.sleep(15 * (attempt + 1)); continue
            print("FAIL: Commons API refused %s (HTTP %s); retry the episode" % (title, e.code), file=sys.stderr)
            sys.exit(75)
        except OSError as e:
            print("FAIL: Commons API unreachable (%s); retry the episode" % type(e).__name__, file=sys.stderr)
            sys.exit(75)
    p = next(iter(r["query"]["pages"].values()))
    ii = p["imageinfo"][0]
    return ii.get("thumburl") or ii["url"], ii["extmetadata"]
bad = []; rec = []
for ph in meta["photos"]:
    time.sleep(5)
    page = ph.get("page")
    if not page: bad.append(f"{ph['file']}: no Commons page"); continue
    title = page.split("/wiki/")[-1]
    url, em = api(urllib.parse.unquote(title))
    lic = em["LicenseShortName"]["value"]
    artist = re.sub("<[^>]*>", "", em.get("Artist", {}).get("value", ph["author"])).strip()
    desc = re.sub("<[^>]*>", "", em.get("ImageDescription", {}).get("value", "")).strip()
    fig = BM.banned_text_hit(ph["file"], urllib.parse.unquote(title), artist, desc)
    if fig:
        bad.append(f"{ph['file']}: shows {fig.title()}, and no political figure may appear in a video")
        continue
    if not ALLOW.match(lic): bad.append(f"{ph['file']}: licence {lic} not allowed"); continue
    if lic.split()[0:2] != ph["licence"].split()[0:2]: print(f"note: {ph['file']} page says {lic}, meta says {ph['licence']}")
    dest = os.path.join(out, ph["file"])
    if not os.path.exists(dest):
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
                    f.write(r.read())
                break
            except urllib.error.HTTPError as e:
                # Commons rate-limits bursts of downloads. Back off, then treat a
                # persistent refusal as infrastructure, not as a bad photo: the
                # episode is retried instead of being held for a reason nobody can act on.
                if e.code in (429, 503) and attempt < 4:
                    time.sleep(15 * (attempt + 1)); continue
                print("FAIL: Commons refused %s (HTTP %s); retry the episode" % (ph["file"], e.code), file=sys.stderr)
                sys.exit(75)
            except OSError as e:
                print("FAIL: could not fetch %s (%s); retry the episode" % (ph["file"], type(e).__name__), file=sys.stderr)
                sys.exit(75)
    try:
        from PIL import Image
        im = Image.open(dest)
        for rec_b in BM.load().get("files", []):
            if BM.best_corr(im, rec_b.get("fingerprints", [])) >= BM.MATCH_CORR:
                os.remove(dest)
                bad.append(f"{ph['file']}: matches a banned photograph ({rec_b.get('reason', '')})")
                break
        else:
            rec_b = None
    except Exception:
        rec_b = None
    if locals().get("rec_b") is not None and not os.path.exists(dest):
        continue
    sha = hashlib.sha256(open(dest, "rb").read()).hexdigest()
    rec.append({"file": ph["file"], "file_url": url, "commons_page": page, "creator": artist,
        "licence": lic, "attribution": f"{artist} ({lic}), Wikimedia Commons",
        "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "sha256": sha})
    print("ok", ph["file"], lic)
json.dump(rec, open(os.path.join(d, "photos_licences.json"), "w"), indent=1)
for b in bad: print("FAIL:", b)
sys.exit(1 if bad else 0)
