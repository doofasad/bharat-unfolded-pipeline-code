"""One-time, fail-closed migration of the old queue and review events."""
import csv
import hashlib
import json
from pathlib import Path
from episode_state import TRANSITIONS, STATES, digest, read, save

q = read()
review = json.loads(Path('content/review.json').read_text())['scripts']
by = {e['dir']: e for e in review}
rows = {e['dir']: e for e in q['episodes']}
for e in review:
    rows.setdefault(e['dir'], {'dir': e['dir'], 'title': e.get('title', ''), 'status': e['status']})
for e in rows.values():
    old = e['status']
    r = by.get(e['dir'], {})
    e['status'] = TRANSITIONS.get(old, old)
    assert e['status'] in STATES
    stages = e.setdefault('stages', {})
    # Preserve known historical milestones only; do not invent stage timestamps.
    if e.get('posted_at'):
        stages['posted'] = e['posted_at']
    if r.get('submitted_at'):
        stages['written'] = r['submitted_at']
    if old == 'approved':
        file = Path(e['dir']) / 'script.json'
        expected = r.get('script_sha')
        if (expected and e.get('approved_at') == r.get('approved_at') and
                e.get('approved_by') == r.get('approved_by') and file.is_file() and
                hashlib.sha1(file.read_bytes()).hexdigest()[:16] == expected):
            stages['reviewed'] = e['approved_at']
            e['approved_script_sha256'] = digest(e['dir'])
        else:
            e['status'] = 'blocked'
            e['reason'] = 'No matching recorded review for the current script'
    elif e['status'] == 'blocked':
        e['reason'] = ' '.join((e.get('note') or r.get('note') or old).split())
    for k in ('approved_mtime', 'auto_approved_at', 'note'):
        e.pop(k, None)
sheet = Path('content/seeds/episodes.csv')
with sheet.open(encoding='utf-8', newline='') as stream:
    reader = csv.DictReader(stream)
    fields = reader.fieldnames
    seed_rows = list(reader)
for row in seed_rows:
    key = 'episodes/' + row['slug']
    if key not in rows:
        rows[key] = {'dir': key, 'title': row['title'], 'status': 'proposed', 'stages': {}}
    if row.get('added_on'):
        rows[key]['stages'].setdefault('proposed',row['added_on'])
q['episodes'] = list(rows.values())
save(q)
with sheet.open('w', encoding='utf-8', newline='') as stream:
    fields = ['status_deprecated_use_queue_json' if k == 'status' else k for k in fields]
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n', extrasaction='ignore')
    writer.writeheader()
    writer.writerows(seed_rows)
register = Path('docs/seed-register.csv')
with register.open(encoding='utf-8', newline='') as stream:
    next(stream)
    identities = list(csv.DictReader(stream))
for row in identities:
    k = 'episodes/' + row['slug']
    if k in rows:
        continue
    blocked = row.get('state') == 'cut'
    record = {'dir': k, 'title': row['title'], 'status': 'blocked' if blocked else 'proposed', 'stages': {}}
    if blocked:
        record['reason'] = ' '.join((row.get('note') or 'Not selected').split())
    q['episodes'].append(record)
save(q)
with register.open('w', encoding='utf-8', newline='') as stream:
    stream.write('# Bharat Unfolded subject and alias register. Episode state is in content/queue.json.\n')
    writer = csv.DictWriter(stream, fieldnames=['slug', 'title', 'aliases', 'subject_type'], lineterminator='\n', extrasaction='ignore')
    writer.writeheader()
    writer.writerows(identities)
