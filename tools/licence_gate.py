#!/usr/bin/env python3
"""Media licence gate for Bharat Unfolded. Fail closed.

Where it sits: after the media step (tools/fetch_photos.py) and before the episode is queued
(0a-draft.yml). An episode reaches the queue only when every image it uses has an APPROVED record.

Policy (owner, 12 December 2026), implemented in tools/media_policy.py:
  CC0, public domain          APPROVED
  CC BY, every version        APPROVED
  CC BY-SA, every version     MANUAL_REVIEW
  NC or ND anywhere           REJECTED
  unrecognised or missing     MANUAL_REVIEW
  sheet and page disagree     MANUAL_REVIEW
Nothing is approved because evidence is absent. Every decision carries a reason.

The licence is always the one on the file's Commons page, read from extmetadata at verification
time. A file name, a page title or a seed-sheet value never decides anything.

State
  content/media/register.jsonl   one JSON record per asset, append only, newest line wins
  content/media/index.json       generated view for auditing the whole channel

Commands
  verify DIR [DIR...]   verify the images an episode uses, write records, exit 0/2/1
  check  DIR            no network: fail unless every asset has an APPROVED record with a matching
                        sha256. This is the gate the pipeline runs.
  index                 rebuild content/media/index.json from the register
  dry-run               verify every episode in the repo, write nothing into episode folders or the
                        live register, and print the report
  show                  print the register as a table

Exit codes: 0 approved / clean, 2 something needs a human, 1 something is rejected, 3 usage.
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commons_media as CM
import media_policy as MP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_VERSION = "1.0"
DEFAULT_MEDIA = os.path.join(ROOT, "content", "media")
# Episodes built before the policy. Their folders are frozen: the dry-run may report what the gate
# would have said, but nothing about them is written anywhere.
FROZEN = ("01-chenab-bridge", "02-pamban-bridge", "03-atal-tunnel", "04-mumbai-trans-harbour-link",
          "05-bogibeel-bridge", "06-dhola-sadiya-bridge", "07-anji-khad-bridge")


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def episode_name(path):
    return os.path.basename(os.path.abspath(path).rstrip("/"))


def rel_episode(path):
    return "episodes/" + episode_name(path)


def assets_used(episode_dir):
    """Every image the finished video shows, in scene order. scenes.json is the truth here: a file
    can sit in meta.json and never be used, and a file can be used and be missing from meta.json
    (episode 02's PIB frames are exactly that)."""
    scenes = load_json(os.path.join(episode_dir, "scenes.json"), []) or []
    meta = load_json(os.path.join(episode_dir, "meta.json"), {}) or {}
    sheet = {p.get("file"): p for p in (meta.get("photos") or []) if p.get("file")}
    seen, out = set(), []
    for scene in scenes:
        name = scene.get("photo")
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"file": name, "sheet": sheet.get(name)})
    return out


def load_register(media):
    """key -> newest record for that key."""
    path = os.path.join(media, "register.jsonl")
    latest = {}
    if not os.path.exists(path):
        return latest
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            latest[rec.get("asset_key") or rec.get("file")] = rec
    return latest


def append_register(media, records):
    if not records:
        return
    os.makedirs(media, exist_ok=True)
    with open(os.path.join(media, "register.jsonl"), "a", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def verify_asset(episode_dir, asset, sleep=0.4):
    """Verify one image and return its record. Never raises for a bad asset: a failure is a record."""
    name = asset["file"]
    sheet = asset["sheet"] or {}
    photo_path = os.path.join(episode_dir, "photos", name)
    rec = {
        "gate_version": GATE_VERSION,
        "policy": MP.POLICY_ID,
        "episode": rel_episode(episode_dir),
        "file": name,
        "asset_key": None,
        "source": None,
        "source_page_status": None,
        "source_confirmed_at": None,
        "creator": None,
        "creator_field": None,
        "licence": None,
        "licence_version": None,
        "licence_url": None,
        "usage_terms": None,
        "commercial_allowed": None,
        "commercial_term": None,
        "derivatives_allowed": None,
        "derivatives_term": None,
        "attribution_required": None,
        "attribution_term": None,
        "attribution": None,
        "evidence": {},
        "integrity": {"sha256": None, "bytes": None, "file_present": os.path.exists(photo_path)},
        "decision": MP.MANUAL_REVIEW,
        "reason": "",
        "sheet_licence": sheet.get("licence"),
        "sheet_author": sheet.get("author"),
    }
    if rec["integrity"]["file_present"]:
        rec["integrity"]["sha256"] = sha256_file(photo_path)
        rec["integrity"]["bytes"] = os.path.getsize(photo_path)

    def finish(decision, reason):
        rec["decision"], rec["reason"] = decision, reason
        rec["verified_at"] = now_iso()
        return rec

    if not sheet:
        rec["asset_key"] = "nofile:%s:%s" % (rel_episode(episode_dir), name)
        return finish(MP.MANUAL_REVIEW, "the image is used in the video but has no entry in "
                                        "meta.json, so it has no source page on record")
    page = (sheet.get("page") or "").strip()
    if not page:
        rec["asset_key"] = "nofile:%s:%s" % (rel_episode(episode_dir), name)
        return finish(MP.MANUAL_REVIEW, "the meta.json entry carries no source page")
    if not CM.file_title_from_page(page):
        rec["asset_key"] = "file:%s" % page
        rec["source"] = page
        return finish(MP.MANUAL_REVIEW,
                      "the source is not a Wikimedia Commons file page (%s); outside this gate"
                      % sheet.get("source", "unknown source"))
    time.sleep(sleep)
    ev = CM.fetch_asset(page)
    rec["source"] = ev["source"]
    rec["asset_key"] = "commons:%s" % (ev["source"] or page)
    if ev["page"]:
        rec["source_page_status"] = ev["page"]["status"]
        rec["source_confirmed_at"] = now_iso()
        rec["evidence"]["page"] = ev["page"]
    if ev["error"]:
        return finish(MP.MANUAL_REVIEW, ev["error"])
    rec["licence"] = ev["licence"]
    rec["licence_version"] = MP.version_of(ev["licence"])
    rec["licence_url"] = ev["licence_url"]
    rec["usage_terms"] = ev["usage_terms"]
    rec["creator"] = ev["creator"] or None
    rec["creator_field"] = ev["creator_field"] or None
    rec["attribution_required"] = ev["attribution_required"]
    rec["evidence"]["source_url"] = ev["source"]
    rec["evidence"]["licence_metadata"] = (ev["info"] or {}).get("metadata") or {}
    rec["evidence"]["fetched_at"] = now_iso()
    rec["evidence"]["api"] = "commons.wikimedia.org/w/api.php prop=imageinfo iiprop=url|mime|extmetadata"

    verdict = MP.decide(ev["licence"], sheet.get("licence"))
    for k in ("commercial_allowed", "commercial_term", "derivatives_allowed", "derivatives_term",
              "attribution_required", "attribution_term"):
        rec[k] = verdict[k]
    family = verdict["family"]

    if (ev["mime"] or "") and ev["mime"] not in CM.BITMAP_MIME:
        return finish(MP.MANUAL_REVIEW, "the file is %s, not a bitmap photograph" % ev["mime"])

    creator = rec["creator"]
    if not creator:
        if family == "PUBLIC_DOMAIN":
            creator = "public domain, no creator named on the file page"
            rec["creator"] = creator
        elif family in ("CC_BY", "CC_BY_SA"):
            return finish(MP.MANUAL_REVIEW,
                          "the licence requires attribution and the file page names no creator")
        else:
            creator = "not named on the file page"
            rec["creator"] = creator

    title = os.path.splitext(os.path.basename(ev["title"] or name))[0].replace("_", " ")
    rec["attribution"] = {
        "onscreen": MP.credit_onscreen(creator, ev["licence"]),
        "description": MP.credit_description(title, creator, ev["licence"],
                                             ev["licence_url"], ev["source"], family),
    }
    revision_sha1 = (ev["info"] or {}).get("sha1")
    rec["integrity"]["commons_revision_sha1"] = revision_sha1
    rec["integrity"]["commons_revision_matches"] = (
        rec["integrity"]["file_present"] and CM.matches_bytes(photo_path, revision_sha1))
    if verdict["decision"] == MP.APPROVED and not rec["integrity"]["commons_revision_matches"]:
        return finish(MP.MANUAL_REVIEW, "local file is missing or does not match the verified Commons revision")
    return finish(verdict["decision"], verdict["reason"])


def verify_episode(episode_dir, media, write=True, sleep=0.4, frozen=False):
    records = []
    for asset in assets_used(episode_dir):
        try:
            rec = verify_asset(episode_dir, asset, sleep=sleep)
        except (CM.CommonsError, OSError, ValueError) as exc:
            rec = {"episode": rel_episode(episode_dir), "file": asset["file"],
                   "decision": MP.MANUAL_REVIEW, "reason": str(exc), "verified_at": now_iso(),
                   "source": (asset["sheet"] or {}).get("page"), "licence": None,
                   "integrity": {"commons_revision_matches": False}}
        if frozen:
            rec["frozen"] = True
        records.append(rec)
    if write:
        append_register(media, records)
    worst = 0
    for rec in records:
        if rec["decision"] == MP.REJECTED:
            worst = max(worst, 1)
        elif rec["decision"] == MP.MANUAL_REVIEW:
            worst = max(worst, 2)
    if any(r["decision"] == MP.REJECTED for r in records):
        worst = 1
    return records, worst


def report_lines(records):
    out = []
    for rec in records:
        out.append("%-12s %-42s %-22s %s" % (rec["decision"], rec["file"],
                                             rec["licence"] or "-", rec["reason"]))
    return out


def cmd_verify(args):
    media = args.media
    worst = 0
    rejected = False
    for episode in args.episodes:
        records, code = verify_episode(episode, media, write=True, sleep=args.sleep)
        rejected |= code == 1
        worst = max(worst, code)
        print("== %s" % rel_episode(episode))
        for line in report_lines(records):
            print("   " + line)
        blocked = [r for r in records if r["decision"] != MP.APPROVED]
        if blocked:
            print("   BLOCKED: %d of %d images need attention" % (len(blocked), len(records)))
        else:
            print("   OK: %d images approved" % len(records))
    cmd_index(argparse.Namespace(media=media, quiet=True))
    return 1 if rejected else worst


def cmd_check(args):
    """The pipeline gate. No network: it trusts the register, and the register only ever holds what
    was verified against the live page."""
    register = load_register(args.media)
    failures = []
    for episode in args.episodes:
        for asset in assets_used(episode):
            name = asset["file"]
            keys = [k for k in register if register[k].get("file") == name
                    and register[k].get("episode") == rel_episode(episode)]
            rec = register[keys[-1]] if keys else None
            if rec is None:
                failures.append("%s: no licence record" % name)
                continue
            if rec["decision"] != MP.APPROVED:
                failures.append("%s: %s (%s)" % (name, rec["decision"], rec["reason"]))
                continue
            photo = os.path.join(episode, "photos", name)
            if not os.path.isfile(photo):
                failures.append("%s: local file missing" % name)
            else:
                if not rec["integrity"].get("sha256"):
                    failures.append("%s: the record carries no sha256" % name)
                elif sha256_file(photo) != rec["integrity"]["sha256"]:
                    failures.append("%s: the file changed after it was verified" % name)
    if failures:
        print("LICENCE GATE: BLOCKED")
        for f in failures:
            print("  " + f)
        return 1
    print("LICENCE GATE: PASS")
    return 0


def cmd_index(args):
    register = load_register(args.media)
    episodes = {}
    for rec in register.values():
        episodes.setdefault(rec.get("episode"), []).append({
            "file": rec.get("file"),
            "licence": rec.get("licence"),
            "licence_url": rec.get("licence_url"),
            "creator": rec.get("creator"),
            "decision": rec.get("decision"),
            "reason": rec.get("reason"),
            "sha256": (rec.get("integrity") or {}).get("sha256"),
            "source": rec.get("source"),
            "verified_at": rec.get("verified_at"),
            "frozen": bool(rec.get("frozen")),
        })
    counts = {MP.APPROVED: 0, MP.MANUAL_REVIEW: 0, MP.REJECTED: 0}
    for rec in register.values():
        counts[rec.get("decision")] = counts.get(rec.get("decision"), 0) + 1
    index = {
        "generated_at": now_iso(),
        "policy": MP.POLICY_ID,
        "gate_version": GATE_VERSION,
        "counts": counts,
        "assets": len(register),
        "episodes": {k: sorted(v, key=lambda r: r["file"] or "") for k, v in sorted(episodes.items())},
    }
    save_json(os.path.join(args.media, "index.json"), index)
    if not getattr(args, "quiet", False):
        print("index: %d assets, %s" % (index["assets"], counts))
    return 0


def cmd_show(args):
    register = load_register(args.media)
    print("%-12s %-12s %-38s %-22s %s" % ("DECISION", "EPISODE", "FILE", "LICENCE", "REASON"))
    for rec in sorted(register.values(), key=lambda r: (r.get("episode") or "", r.get("file") or "")):
        print("%-12s %-12s %-38s %-22s %s" % (rec.get("decision"), (rec.get("episode") or "").
                                              replace("episodes/", "")[:12], rec.get("file"),
                                              rec.get("licence") or "-", rec.get("reason")))
    return 0


def cmd_line(args):
    """One line naming the images that need a licence decision. Written for the hold note."""
    register = load_register(args.media)
    ep = rel_episode(args.episode)
    recs = [r for r in register.values() if r.get("episode") == ep]
    blocked = [r for r in recs if r["decision"] != MP.APPROVED]
    if not blocked:
        print("licence: all %d images approved" % len(recs))
        return 0
    kind = "rejected" if any(r["decision"] == MP.REJECTED for r in blocked) else "need a decision"
    parts = ["%s (%s)" % (r["file"], r["licence"] or "no licence") for r in blocked]
    print("licence: %d of %d images %s: %s" % (len(blocked), len(recs), kind, ", ".join(parts)))
    return 0


def cmd_dry_run(args):
    """Verify every episode in the repo without touching the live register or any episode folder."""
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    media = os.path.join(out, "media")
    if os.path.exists(os.path.join(media, "register.jsonl")):
        os.remove(os.path.join(media, "register.jsonl"))
    base = os.path.join(ROOT, "episodes")
    dirs = sorted(os.path.join(base, d) for d in os.listdir(base)
                  if os.path.isdir(os.path.join(base, d))) if os.path.isdir(base) else []
    if args.episodes:
        dirs = [d for d in dirs if episode_name(d) in set(args.episodes)]
    rows, total = [], {MP.APPROVED: 0, MP.MANUAL_REVIEW: 0, MP.REJECTED: 0}
    for episode in dirs:
        frozen = episode_name(episode) in FROZEN
        records, _ = verify_episode(episode, media, write=True, sleep=args.sleep, frozen=frozen)
        for rec in records:
            total[rec["decision"]] = total.get(rec["decision"], 0) + 1
            rows.append({
                "episode": rec["episode"], "file": rec["file"],
                "frozen": "yes" if frozen else "no",
                "licence": rec["licence"] or "", "decision": rec["decision"],
                "reason": rec["reason"], "source": rec["source"] or "",
                "licence_url": rec["licence_url"] or "", "creator": rec["creator"] or "",
                "sha256": rec["integrity"]["sha256"] or "",
            })
        print("%-34s %-8s %s" % (episode_name(episode), "frozen" if frozen else "new",
                                 ", ".join("%s=%d" % (d, sum(1 for r in records if r["decision"] == d))
                                           for d in (MP.APPROVED, MP.MANUAL_REVIEW, MP.REJECTED))))
    with open(os.path.join(out, "report.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["episode"])
        w.writeheader()
        w.writerows(rows)
    save_json(os.path.join(out, "report.json"), {
        "generated_at": now_iso(), "policy": MP.POLICY_ID, "gate_version": GATE_VERSION,
        "counts": total, "assets": len(rows), "rows": rows})
    cmd_index(argparse.Namespace(media=media, quiet=True))
    print("DRY RUN: %d assets, %d approved, %d manual review, %d rejected"
          % (len(rows), total[MP.APPROVED], total[MP.MANUAL_REVIEW], total[MP.REJECTED]))
    print("report: %s" % os.path.join(out, "report.csv"))
    return 0


def main():
    p = argparse.ArgumentParser(description="Media licence gate")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify")
    v.add_argument("episodes", nargs="+")
    v.add_argument("--media", default=DEFAULT_MEDIA)
    v.add_argument("--sleep", type=float, default=0.4)
    v.set_defaults(fn=cmd_verify)
    c = sub.add_parser("check")
    c.add_argument("episodes", nargs="+")
    c.add_argument("--media", default=DEFAULT_MEDIA)
    c.set_defaults(fn=cmd_check)
    i = sub.add_parser("index")
    i.add_argument("--media", default=DEFAULT_MEDIA)
    i.set_defaults(fn=cmd_index)
    s = sub.add_parser("show")
    s.add_argument("--media", default=DEFAULT_MEDIA)
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("line")
    s.add_argument("episode")
    s.add_argument("--media", default=DEFAULT_MEDIA)
    s.set_defaults(fn=cmd_line)
    d = sub.add_parser("dry-run")
    d.add_argument("--out", default=os.path.join(ROOT, "content", "media-dryrun"))
    d.add_argument("--sleep", type=float, default=0.4)
    d.add_argument("episodes", nargs="*")
    d.set_defaults(fn=cmd_dry_run)
    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
