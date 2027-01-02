#!/usr/bin/env bash
set -eu
case "${1:-weather}" in
  weather) git add -- data/ledger.csv data/summary.json data/forecasts.csv data/trial.md data/coverage.md data/forecast-cache.json data/weather-decisions/ ;;
  wallet) git add -- data/wallet/ledger.csv data/wallet/state.json data/wallet/results.md ;;
  *) exit 2 ;;
esac
if ! git diff --cached --quiet; then
  git config user.name 'github-actions[bot]'
  git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
  git commit -m "Record ${1:-weather} paper scanner state"
  # Bound each network call so a stalled connection cannot consume the job.
  for attempt in 1 2 3; do
    if (( attempt > 1 )); then sleep "$((2 ** (attempt - 1)))"; fi
    if timeout -k 2s 15s git push origin HEAD:"${GITHUB_REF_NAME}"; then exit 0; fi
    echo "Push attempt $attempt failed. Checking remote state." >&2
    if ! timeout -k 2s 15s git fetch --depth=100 origin "${GITHUB_REF_NAME}"; then
      echo "Remote check failed. Skipping rebase." >&2
      continue
    fi
    # An independent scanner may have advanced main. Never overwrite a conflicting edit.
    git merge-base --is-ancestor HEAD FETCH_HEAD && exit 0
    if (( attempt == 3 )); then break; fi
    git merge-base --is-ancestor HEAD^ FETCH_HEAD || exit 1
    git rebase FETCH_HEAD
  done
  echo "Could not confirm scanner state on GitHub after 3 attempts." >&2
  exit 1
fi
