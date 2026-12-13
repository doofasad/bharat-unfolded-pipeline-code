"""Export only fields the restricted dashboard needs. No credentials or source files."""
import json
from pathlib import Path
from datetime import datetime
from episode_state import STAGES, read

records = []
for e in read()['episodes']:
    times = {stage: e.get('stages', {}).get(stage) for stage in STAGES}
    for value in times.values():
        if value:
            datetime.fromisoformat(value.replace('Z','+00:00'))
    out = {'slug':e['dir'].split('/')[-1], 'title':(e.get('title') or '').split('|')[0].strip(),
           'status':e['status'], 'stages':times}
    if e['status'] == 'blocked':
        out['reason'] = e['reason']
        out['blocked_stage'] = e.get('blocked_stage')
    activity = max([x for x in times.values() if x] + [e.get('blocked_at') or ''])
    records.append((activity,out))
records.sort(key=lambda p:p[0], reverse=True)

# The page reads a blocked row's stage and reason to draw the card, and it now trusts the data
# instead of papering over it: an episode marked blocked with no valid stage or no reason would
# render a card that says nothing true. Refuse to write such a record.
problems = []
for _, out in records:
    if out['status'] == 'blocked':
        if out.get('blocked_stage') not in STAGES:
            problems.append("%s: blocked with blocked_stage=%r" % (out['slug'], out.get('blocked_stage')))
        reason = (out.get('reason') or '').strip()
        if not reason:
            problems.append("%s: blocked with no reason" % out['slug'])
        elif reason.count('.') > 1 or len(reason) > 160:
            problems.append("%s: blocked reason is not one clause (%r)" % (out['slug'], reason[:80]))
if problems:
    raise SystemExit("status.json not written, the queue does not satisfy the dashboard's contract:\n  "
                     + "\n  ".join(problems))
path = Path('dashboard/public/status.json')
path.write_text(json.dumps({'episodes':[p[1] for p in records]},ensure_ascii=False,indent=2)+'\n')
