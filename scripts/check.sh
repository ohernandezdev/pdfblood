#!/usr/bin/env bash
# The whole check: repository addresses in the docs and the package, the README's numbers and examples, types, lints, unit tests, the build,
# the cases, the command line, personal data, redaction, the packages, damaged input and parity with pdfplumber. Run scripts/setup.sh once first.
#
#   scripts/check.sh                      all of it: what a release needs
#   scripts/check.sh --changed [BASE]     what the files ask for that differ from BASE (origin/main)
#   scripts/check.sh --plan --changed     which that would be, and why
#
# The steps, what they take and which files ask for them are in tools/check.py, whose --help has the rest.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
[ -x .venv/bin/python ] && [ -d corpus ] && [ -d build/html-tree ] || { echo "run scripts/setup.sh first" >&2; exit 1; }
mkdir -p build
exec $CAP python3 -I tools/check.py "$@"
