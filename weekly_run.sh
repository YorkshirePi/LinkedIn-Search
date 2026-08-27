#!/usr/bin/env bash
# Weekly Identify SGRT watch — run by cron (Linux/macOS).
# It searches, keeps a state file so only NEW hits are reported, and emails them.
#
# Setup:
#   1. Fill in .env (Google API key + SMTP settings — see .env.example).
#   2. chmod +x weekly_run.sh
#   3. Test it once by hand:   ./weekly_run.sh
#   4. Add to crontab (run `crontab -e`) — e.g. every Monday at 08:00:
#
#        0 8 * * 1  /full/path/to/LinkedIn-Search/weekly_run.sh >> /full/path/to/LinkedIn-Search/weekly.log 2>&1
#
# Use an ABSOLUTE path in cron; cron does not know your shell's working dir.

set -euo pipefail

# cd to the directory this script lives in, so relative paths (.env, config.yaml) work.
cd "$(dirname "$0")"

# If you use a virtualenv, uncomment and point at it:
# source .venv/bin/activate

PYTHON="${PYTHON:-python3}"

echo "===== Identify SGRT weekly run: $(date) ====="
"$PYTHON" search_identify.py \
    --backend google \
    --state seen_state.json \
    --email \
    --out results
echo "===== done: $(date) ====="
