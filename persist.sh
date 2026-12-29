#!/usr/bin/env bash
set -eu
case "${1:-weather}" in
  weather) git add -- data/ledger.csv data/summary.json data/forecasts.csv data/trial.md data/coverage.md ;;
  wallet) git add -- data/wallet/ledger.csv data/wallet/state.json data/wallet/results.md ;;
  *) exit 2 ;;
esac
if ! git diff --cached --quiet; then
  git config user.name 'github-actions[bot]'
  git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
  git commit -m "Record ${1:-weather} paper scanner state"
  for attempt in 1 2 3; do
    if git push origin HEAD:"${GITHUB_REF_NAME}"; then exit 0; fi
    # An independent scanner may have advanced main. Never overwrite a conflicting edit.
    git fetch --depth=100 origin "${GITHUB_REF_NAME}"
    git merge-base --is-ancestor HEAD FETCH_HEAD && exit 0
    git merge-base --is-ancestor HEAD^ FETCH_HEAD || exit 1
    git rebase FETCH_HEAD
  done
  exit 1
fi
