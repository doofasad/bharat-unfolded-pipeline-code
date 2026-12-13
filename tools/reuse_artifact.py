#!/usr/bin/env python3
"""Reuse a finished build of an episode instead of rendering it again.

On 11 Dec 2026 the same episode was rendered four times in one day because every post retry went
through 0-daily from the top. The video was identical every time. This looks for an artifact a
previous run already uploaded and, if it finds a usable one, puts it in place so the run can go
straight to the post step.

It is deliberately timid. Every check that fails means "rebuild", which is exactly what the pipeline
did before this existed, so the worst case is the old behaviour and never a broken run:

  * the artifact must be named final-<slug> for this episode
  * it must not be expired
  * it must be newer than the last commit that touched this episode's script, scenes or meta, so an
    edited script can never be posted as an older video
  * it must contain a final.mp4 over 1 MB that starts like an mp4, and must probe as video if ffprobe
    is available

Usage: python3 tools/reuse_artifact.py <episode-dir> [--out DIR] [--artifact NAME] [--dry-run]
Exit: 0 reused (final.mp4 is in place), 3 nothing usable (the reason is printed), 1 unexpected error
Env: GH_TOKEN or GITHUB_TOKEN, GITHUB_REPOSITORY (owner/name)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone

API = "https://api.github.com"
MIN_BYTES = 1_000_000
FILES_THAT_CHANGE_THE_VIDEO = ("script.json", "scenes.json", "meta.json")


def arg(name, default=""):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def token():
    return os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The artifact zip URL answers 302 to a signed storage URL. urllib would forward our GitHub token
    to that host, which rejects it with a 401, so the redirect is followed by hand without the header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(url):
    """Fetch an artifact archive: take the Location from the 302, then fetch it with no auth header."""
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token(),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=300) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        location = e.headers.get("Location")
        if not location:
            raise RuntimeError("the artifact URL redirected with no Location")
        with urllib.request.urlopen(urllib.request.Request(location), timeout=300) as r:
            return r.read()


def api(url, raw=False):
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token(),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=120) as r:
        if raw:
            return r.read()
        return json.load(r)


def _git(*args):
    return subprocess.run(["git"] + list(args), capture_output=True, text=True, timeout=60)


def last_script_change(episode):
    """Epoch seconds of the last commit that could change what the video looks like.

    Returns None when the answer cannot be trusted. A shallow clone with a single commit is the case
    that matters: git treats every file as newly added there, so the one commit looks like a change to
    every path and the check would reject every artifact. On 11 Dec 2026 that is exactly what happened
    in the runner, one second of difference, and the reuse silently fell back to a full rebuild.
    """
    paths = [os.path.join(episode, f) for f in FILES_THAT_CHANGE_THE_VIDEO]
    try:
        shallow = _git("rev-parse", "--is-shallow-repository").stdout.strip()
        if shallow == "true":
            count = _git("rev-list", "--count", "HEAD").stdout.strip()
            if count.isdigit() and int(count) <= 1:
                return None
        out = _git("log", "-1", "--format=%ct", "--", *paths)
        return int(out.stdout.strip() or 0)
    except Exception:
        return None


def looks_like_mp4(path):
    try:
        with open(path, "rb") as f:
            head = f.read(12)
        return len(head) >= 12 and head[4:8] == b"ftyp"
    except OSError:
        return False


def probes_as_video(path):
    """ffprobe is on the runner but not everywhere; when it is absent this check is skipped."""
    if not shutil.which("ffprobe"):
        return True, "ffprobe not available, size and header checked instead"
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", path],
                             capture_output=True, text=True, timeout=120)
        secs = float((out.stdout or "0").strip() or 0)
        if secs < 5:
            return False, "the file probes as %.1f seconds" % secs
        return True, "probes as %.1f seconds" % secs
    except Exception as e:
        return False, "ffprobe could not read it: %s" % str(e)[:120]


def find_artifact(repo, name):
    """The newest unexpired artifact with this name, or (None, why not)."""
    try:
        got = api("%s/repos/%s/actions/artifacts?name=%s&per_page=100" % (API, repo, name))
    except urllib.error.HTTPError as e:
        return None, "the artifact list was refused: HTTP %s" % e.code
    except Exception as e:
        return None, "the artifact list failed: %s" % str(e)[:120]
    rows = [a for a in got.get("artifacts", []) if not a.get("expired")]
    if not rows:
        return None, "no unexpired artifact named %s" % name
    rows.sort(key=lambda a: a.get("created_at", ""), reverse=True)
    return rows[0], ""


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    episode = sys.argv[1].rstrip("/")
    slug = os.path.basename(episode)
    out_dir = arg("--out") or episode
    name = arg("--artifact") or ("final-" + slug)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    dry = "--dry-run" in sys.argv

    if not token() or not repo:
        print("miss: no token or no GITHUB_REPOSITORY, so nothing can be looked up")
        return 3
    if not os.path.isdir(episode):
        print("miss: %s is not a directory" % episode)
        return 3

    art, why = find_artifact(repo, name)
    if not art:
        print("miss: " + why)
        return 3
    created = art.get("created_at", "")
    try:
        created_epoch = datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except ValueError:
        created_epoch = 0
    changed = last_script_change(episode)
    if changed is None:
        print("miss: the checkout has no usable history, so it cannot be proved that this artifact "
              "matches the current script")
        return 3
    if changed and created_epoch and created_epoch < changed:
        print("miss: the artifact was built %s, before the script's last change %s, so it would post "
              "an older video" % (created, datetime.fromtimestamp(changed, timezone.utc).isoformat()))
        return 3

    print("found: artifact %s built %s, %.1f MB" % (art.get("id"), created, art.get("size_in_bytes", 0) / 1e6))
    if dry:
        print("dry run: would download and use it")
        return 0

    tmp = tempfile.mkdtemp(prefix="reuse-")
    try:
        blob = download(art["archive_download_url"])
        zpath = os.path.join(tmp, "artifact.zip")
        with open(zpath, "wb") as f:
            f.write(blob)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(tmp)
        found = None
        for root, _dirs, files in os.walk(tmp):
            for fn in files:
                if fn == "final.mp4":
                    found = os.path.join(root, fn)
                    break
            if found:
                break
        if not found:
            print("miss: the artifact downloaded but has no final.mp4 inside it")
            return 3
        size = os.path.getsize(found)
        if size < MIN_BYTES:
            print("miss: the final.mp4 in the artifact is only %.1f MB" % (size / 1e6))
            return 3
        if not looks_like_mp4(found):
            print("miss: the final.mp4 in the artifact does not start like an mp4")
            return 3
        ok, detail = probes_as_video(found)
        if not ok:
            print("miss: " + detail)
            return 3
        os.makedirs(out_dir, exist_ok=True)
        dest = os.path.join(out_dir, "final.mp4")
        shutil.copyfile(found, dest)
        print("reused: %s from artifact %s, %.1f MB, %s" % (dest, art.get("id"), size / 1e6, detail))
        return 0
    except Exception as e:
        print("miss: the download failed: %s" % str(e)[:200])
        return 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
