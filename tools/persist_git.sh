#!/usr/bin/env bash
# Queue commits must fail the job if they cannot be pushed. Never force a retry.
set -euo pipefail
if ! git diff --cached --quiet -- content/queue.json && [ -f tools/dashboard_status.py ]; then
  python3 tools/dashboard_status.py
  git add dashboard/public/status.json
fi
git -c user.name=doofasad -c user.email=dafasad1@gmail.com commit -m "$1"
git pull --rebase --autostash origin main
git push origin HEAD:main
