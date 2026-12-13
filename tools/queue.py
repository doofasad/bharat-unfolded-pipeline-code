#!/usr/bin/env python3
"""Thin compatibility commands for the queue. Episode transitions live in episode_state.py."""
import sys

import episode_state as state

if __name__ == '__main__':
    args = sys.argv[1:]
    cmd = args[0] if args else ''
    if cmd in ('mark-failed', 'mark-skipped'):
        state.block(args[1], args[2] if len(args) > 2 else ('Skipped' if cmd == 'mark-skipped' else 'Build gate failed'), 'built' if cmd == 'mark-failed' else None)
    elif cmd == 'status':
        for row in state.read()['episodes']:
            print(row['status'], row['dir'], row.get('reason', row.get('video_url', '')))
    elif cmd in ('next', 'add'):
        sys.argv = [sys.argv[0], 'next-build' if cmd == 'next' else 'propose', *args[1:]]
        sys.exit(state.cli())
    else:
        sys.exit('Use episode_state.py; only the durable YouTube receipt can mark an episode posted.')
