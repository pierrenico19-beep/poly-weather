#!/usr/bin/env bash
set -eu
git add -- data/ledger.csv data/summary.json
if ! git diff --cached --quiet; then
  git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m "Record paper scanner state"
  git push origin HEAD:"${GITHUB_REF_NAME}"
fi
