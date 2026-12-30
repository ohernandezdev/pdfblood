#!/usr/bin/env bash
# Builds the release binary ./pdfblood, once for the same sources; see built.py.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
python3 -I scripts/built.py pdfblood blood build -o pdfblood
