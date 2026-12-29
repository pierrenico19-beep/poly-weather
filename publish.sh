#!/usr/bin/env bash
# Explicit, interactive bootstrap from a fresh source archive.
set -euo pipefail
cd "$(dirname "$0")"
command -v gh >/dev/null || { echo "Install GitHub CLI from https://cli.github.com/"; exit 1; }
if ! gh auth status >/dev/null 2>&1; then
  gh auth login --hostname github.com --git-protocol https --web --scopes workflow
fi
owner="$(gh api user --jq .login)"
repo="$owner/poly-weather"
printf 'This will publish code, research and future paper entries in public %s.\n' "$repo"
read -r -p 'Type PUBLIC to create it: ' answer
[ "$answer" = PUBLIC ] || exit 1
python3 -m unittest -q
if [ ! -d .git ]; then
  git init -b main
  git add -- .github/workflows/weather.yml .gitignore README.md docs/strategy-analysis.md \
    markets.py performance.py reporting.py public.py research.py scanner.py test_scanner.py weather.py zones.py persist.sh publish.sh
  git -c user.name="Weather Scanner" -c user.email="scanner@users.noreply.github.com" commit -m "Add weather scanner and account audit"
fi
gh repo create "$repo" --public --source=. --remote=origin --push
echo 'Enter the Telegram secrets in the hidden GitHub CLI prompts. You can also configure these in Settings later.'
gh secret set TELEGRAM_BOT_TOKEN --repo "$repo"
gh secret set TELEGRAM_CHAT_ID --repo "$repo"
gh variable set SCANNER_ENABLED --body true --repo "$repo"
echo "Enabled. Review scheduled runs at https://github.com/$repo/actions"
