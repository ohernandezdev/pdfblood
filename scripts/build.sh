#!/usr/bin/env bash
# Rebuilds the release binary ./pdfblood.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
$CAP blood build bp.main -o ./pdfblood
