#!/usr/bin/env bash
# No argument or --dry-run only prepares and checks. Publishing is explicit.
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 1 )); then echo 'Use --dry-run or --publish' >&2; exit 2; fi
case "${1:---dry-run}" in
  --dry-run) flags=(--dry-run) ;;
  --publish) flags=() ;;
  *) echo 'Use --dry-run or --publish' >&2; exit 2 ;;
esac
unset PDFBLOOD_SITE_PREVIEW
scripts/site.sh
python3 scripts/check_site.py
for file in build/site/*.js build/site/engine/tools.js; do node --check "$file"; done
export WRANGLER_SEND_METRICS=false
exec wrangler deploy --config site/wrangler.jsonc "${flags[@]}"
