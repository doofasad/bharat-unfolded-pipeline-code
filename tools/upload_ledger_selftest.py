"""No network, credentials, notifications or videos. Use a disposable Git remote."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).parent.resolve()


def git(*args, cwd=None):
    return subprocess.check_output(['git', *args], cwd=cwd, text=True).strip()


def run(code, cwd):
    return subprocess.run([sys.executable, '-c', code], cwd=cwd, text=True, capture_output=True,
                          env={**os.environ, 'PYTHONPATH': str(ROOT)})


def good(result):
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout, end='')


def fixture(tmp):
    remote, a, b = (Path(tmp) / n for n in ('remote.git', 'a', 'b'))
    git('init', '--bare', '--initial-branch=main', str(remote))
    git('clone', str(remote), str(a))
    git('config', 'user.name', 'Fixture', cwd=a)
    git('config', 'user.email', 'fixture@example.invalid', cwd=a)
    (a / 'content').mkdir()
    (a / 'content/queue.json').write_text(json.dumps({'episodes': [
        {'dir':'episodes/91-fixture', 'status':'approved'}, {'dir':'episodes/92-fixture', 'status':'approved'}]}))
    (a / 'content/state.json').write_text('{}\n')
    git('add', '.', cwd=a)
    git('commit', '-m', 'Fixture queue', cwd=a)
    git('push', 'origin', 'HEAD:main', cwd=a)
    blob = subprocess.check_output(['git','hash-object','-w','--stdin'], input='{}\n', text=True, cwd=a).strip()
    tree = subprocess.check_output(['git','mktree'], input=f'100644 blob {blob}\tuploads.json\n', text=True, cwd=a).strip()
    tip = git('commit-tree', tree, '-m', 'Initial fixture ledger', cwd=a)
    git('push', 'origin', f'{tip}:refs/heads/bharat-upload-ledger', cwd=a)
    git('clone', str(remote), str(b))
    return remote, a, b


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as t:
        remote, a, b = fixture(t)
        (a / 'fake-upload-count').write_text('0')
        good(run('''import upload_ledger as l
from pathlib import Path
assert l.begin('episodes/91-fixture') is None
Path('fake-upload-count').write_text('1')
l.record('episodes/91-fixture','fixture0001')
l.repair()
''', a))
        hook = remote / 'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nwhile read old new ref; do [ "$ref" != refs/heads/main ] || exit 1; done\nexit 0\n')
        hook.chmod(0o755)
        git('add', 'content', cwd=a)
        failed = subprocess.run(['bash', str(ROOT / 'persist_git.sh'), 'Fixture queue write'], cwd=a, capture_output=True, text=True)
        assert failed.returncode != 0 and 'pre-receive hook declined' in failed.stderr, failed.stderr
        assert 'posted' not in git('show','main:content/queue.json', cwd=remote)
        assert git('show','main:content/state.json',cwd=remote) == '{}'
        print('First run: fake upload succeeded; receipt persisted; main push rejected; remote queue/state unchanged.')
        hook.unlink()
        good(run('''from unittest.mock import patch
import upload_ledger as l,json
from pathlib import Path
l.repair()
q=json.loads(Path('content/queue.json').read_text())
assert q['episodes'][0]['status']=='posted'
assert q['episodes'][0]['video_url'].endswith('fixture0001')
with patch.object(l,'public_check') as check:
    l.check_video('episodes/91-fixture')
    check.assert_called_once_with('fixture0001')
assert l.begin('episodes/91-fixture')['video_id']=='fixture0001'
''', b))
        assert (a / 'fake-upload-count').read_text() == '1'
        print('Next scheduled guard and 5b checks: recovered the existing ID, no second upload.')
    with tempfile.TemporaryDirectory() as t:
        _, a, b = fixture(t)
        # Force both workers to read the same ledger tip before either sees the other.
        gate = Path(t) / 'gate'; gate.mkdir()
        script = '''import upload_ledger as l, sys,time
from pathlib import Path
old=l.save
gate=Path(sys.argv[1]); ep=sys.argv[2]
def rendezvous(tip, records):
    (gate / ep.split('/')[-1]).touch()
    deadline=time.monotonic()+15
    while len(list(gate.iterdir()))<2:
        if time.monotonic()>deadline: raise Exception('rendezvous timeout')
        time.sleep(.03)
    return old(tip,records)
l.save=rendezvous
l.begin(ep)
print('Only a winning reservation can call the fake uploader')
'''
        env = {**os.environ, 'PYTHONPATH': str(ROOT)}
        ps=[subprocess.Popen([sys.executable,'-c',script,str(gate),ep],cwd=work,env=env,
                             stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            for work,ep in ((a,'episodes/91-fixture'),(b,'episodes/92-fixture'))]
        out=[p.communicate(timeout=30) for p in ps]
        assert sorted(p.returncode for p in ps)==[0,1], out
        assert sum('winning reservation' in stdout for stdout,_ in out)==1, out
        blocked=run('import upload_ledger as l; l.repair()',a)
        assert blocked.returncode!=0 and 'outcome unknown' in blocked.stderr, blocked.stderr
        print('Overlapping runs for different episodes: one intent won; loser did not upload; unresolved intent blocks next run.')
