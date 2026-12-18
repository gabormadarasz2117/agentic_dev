#!/usr/bin/env bash
# Create a fresh clone of the main repo with one fixture applied and committed.
# Usage: experiments/setup_run.sh task-002 1   ->  prints the clone path
set -euo pipefail
TASK="$1"; RUN="$2"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$(dirname "$MAIN")/agentic-dev-poc-exp-${TASK}-r${RUN}"
test -d "$MAIN/fixtures/$TASK" || { echo "no fixture $TASK" >&2; exit 1; }
rm -rf "$DEST"
git clone -q "$MAIN" "$DEST"
cp -a "$MAIN/fixtures/$TASK/." "$DEST/"
cd "$DEST"
git add -A
git -c user.name=poc-exp -c user.email=poc@example.invalid commit -q -m "experiment $TASK run $RUN: fixture"
test -z "$(git status --porcelain)" || { echo "dirty after setup" >&2; exit 1; }
echo "$DEST"
