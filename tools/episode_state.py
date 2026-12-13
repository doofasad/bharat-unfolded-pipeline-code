"""The episode state and six completed milestones live in content/queue.json."""
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path

STAGES = ('proposed', 'written', 'reviewed', 'voiced', 'built', 'posted')
STATES = {'proposed', 'built', 'posted', 'blocked'}
TRANSITIONS = {'idea': 'proposed', 'pending': 'proposed', 'ready': 'proposed',
               'approved': 'proposed', 'held': 'blocked', 'failed': 'blocked', 'skipped': 'blocked'}
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def now():
    return datetime.datetime.now(IST).isoformat(timespec='seconds')


def path():
    return Path(os.environ.get('QUEUE_PATH', 'content/queue.json'))


def read():
    return json.loads(path().read_text(encoding='utf-8'))


def save(q):
    dest = path()
    temp = dest.with_suffix('.tmp')
    temp.write_text(json.dumps(q, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    temp.replace(dest)


def key(value):
    slug = str(value).removeprefix('episodes/').rstrip('/')
    if not re.fullmatch(r'[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*', slug):
        raise ValueError('invalid episode slug')
    return 'episodes/' + slug


def find(q, directory):
    return next((row for row in q['episodes'] if row['dir'] == key(directory)), None)


def digest(directory):
    return hashlib.sha256((Path(key(directory)) / 'script.json').read_bytes()).hexdigest()


def eligible(row):
    return row.get('status') in ('proposed', 'built') and bool(row.get('stages', {}).get('reviewed'))


def stage(directory, milestone):
    if milestone not in STAGES[:-1]:
        raise ValueError('invalid milestone; posted is set only by the upload receipt')
    q = read()
    e = find(q, directory)
    if not e or e['status'] in ('blocked', 'posted'):
        raise ValueError('episode missing, immutable, or blocked')
    marks = e.setdefault('stages', {})
    if milestone in ('voiced', 'built') and not marks.get('reviewed'):
        raise ValueError('episode has no completed review')
    if milestone in ('written', 'reviewed'):
        marks[milestone] = now()
    else:
        marks.setdefault(milestone, now())
    if milestone == 'reviewed':
        e['approved_script_sha256'] = digest(directory)
    if milestone == 'built':
        e['status'] = 'built'
    save(q)


def block(directory, reason, stage=None):
    q = read()
    e = find(q, directory)
    if not e or e['status'] == 'posted':
        raise ValueError('cannot block a missing or posted episode')
    e.update(status='blocked', reason=' '.join(reason.split()), blocked_at=now())
    if stage in STAGES:
        e['blocked_stage'] = stage
    save(q)


def cli():
    args = sys.argv[1:]
    cmd = args[0]
    q = read()
    if cmd == 'stage':
        stage(args[1], args[2])
    elif cmd == 'block':
        block(args[1], args[2], args[3] if len(args) > 3 else None)
    elif cmd == 'next-draft':
        rows = [e for e in q['episodes'] if e['status'] == 'proposed' and not e.get('stages', {}).get('reviewed')]
        if len(args) > 1:
            rows = [e for e in rows if e['dir'] == key(args[1])]
        for e in rows:
            if (Path('content/topics') / (Path(e['dir']).name + '.json')).is_file():
                print(e['dir'])
                return 0
        return 4
    elif cmd == 'assert-build':
        e = find(q, args[1])
        if not e or not eligible(e) or digest(e['dir']) != e.get('approved_script_sha256'):
            raise ValueError('current script is not eligible to publish')
    elif cmd == 'next-build':
        rows = [e for e in q['episodes'] if eligible(e)]
        rows.sort(key=lambda e: e['stages']['reviewed'])
        if len(args) > 1:
            rows = [e for e in rows if e['dir'] == key(args[1])]
        for e in rows:
            try:
                match = digest(e['dir']) == e.get('approved_script_sha256')
            except OSError:
                match = False
            if match:
                print(e['dir'])
                return 0
            block(e['dir'], 'Current script bytes do not match their completed review')
        return 4
    elif cmd == 'propose':
        if find(q, args[1]):
            raise ValueError('episode already in queue')
        q['episodes'].append({'dir': key(args[1]), 'title': args[2], 'status': 'proposed',
                              'stages': {'proposed': now()}})
        save(q)
    else:
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(cli())
    except (ValueError, OSError, IndexError) as e:
        sys.exit(str(e))
