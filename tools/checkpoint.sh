#!/usr/bin/env bash
set -euo pipefail
EP="$1"
MILESTONE="$2"
python3 tools/episode_state.py stage "$EP" "$MILESTONE"
git add -- content/queue.json "$EP"
if [ -f content/usage.jsonl ]; then git add -- content/usage.jsonl; fi
if [ -f content/review_log.jsonl ]; then git add -- content/review_log.jsonl; fi
if ! git diff --cached --quiet; then
  bash tools/persist_git.sh "stage: $EP $MILESTONE"
fi
python3 tools/timeline_notion.py || echo 'Dashboard refresh pending; queue is the source of truth.' >> "${GITHUB_STEP_SUMMARY:-/dev/stderr}"
