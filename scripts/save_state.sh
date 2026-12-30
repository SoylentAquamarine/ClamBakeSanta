#!/usr/bin/env bash
# Commit and push what the bot has recorded.
#     scripts/save_state.sh "message" path [path ...]
# Another job may have pushed in the meantime, so it takes in their changes and
# tries again. Fails if it can't save, so the caller can stop.
set -euo pipefail
message=$1; shift
git config user.name "ClamBakeSantaBot"
git config user.email "bot@users.noreply.github.com"
git add -- "$@"
if ! git diff --cached --quiet; then git commit -q -m "$message"; fi
for try in 1 2 3 4 5; do
  if git push -q; then exit 0; fi
  echo "Push $try didn't go through. Taking in newer changes first."
  git pull -q --rebase --autostash || { git rebase --abort 2>/dev/null || true; }
  sleep $((try * 3))
done
echo "Could not save to GitHub." >&2
exit 1
