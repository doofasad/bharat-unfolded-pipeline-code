"""Isolated state/phone bar proof; never sends, publishes, or mutates the production queue."""
import json
import os
import pathlib
import tempfile
from unittest.mock import patch

import episode_state as s
import timeline_notion as t

root = pathlib.Path.cwd()
q = json.loads((root / 'content/queue.json').read_text())
assert len({r['dir'] for r in q['episodes']}) == len(q['episodes'])
assert all(r['status'] in s.STATES for r in q['episodes'])
assert all(bool(r.get('reason')) == (r['status'] == 'blocked') for r in q['episodes'])
assert all(s.digest(r['dir']) == r['approved_script_sha256'] for r in q['episodes'] if s.eligible(r))
assert len([r for r in q['episodes'] if r['status'] == 'posted']) >= 5
with tempfile.TemporaryDirectory() as scratch, patch.dict(os.environ, {'QUEUE_PATH': scratch + '/queue.json'}):
    directory = 'episodes/fixture'
    row = {'dir': directory, 'title': 'Synthetic fixture', 'status': 'proposed', 'stages': {'proposed': s.now()}}
    pathlib.Path(os.environ['QUEUE_PATH']).write_text(json.dumps({'episodes':[row]}))
    try:
        os.chdir(scratch)
        pathlib.Path(directory).mkdir(parents=True)
        pathlib.Path(directory, 'script.json').write_text('["fixture"]')
        s.stage(directory, 'written'); s.stage(directory, 'reviewed'); s.stage(directory, 'voiced'); s.stage(directory, 'built')
        row = s.read()['episodes'][0]
        assert row['status'] == 'built' and s.eligible(row)
        assert row['approved_script_sha256'] == s.digest(directory)
        assert all(len(line) <= 39 for line in t.bar(row).splitlines())
        s.block(directory, 'Synthetic block')
        row = s.read()['episodes'][0]
        assert not s.eligible(row) and 'Synthetic block' in t.bar(row)
        with patch.object(s.sys, 'argv', ['', 'next-build']):
            assert s.cli() == 4
    finally:
        os.chdir(root)
print('PASS: state snapshots, approval bytes, transitions, reason preservation, compact six-stage progress bar')
