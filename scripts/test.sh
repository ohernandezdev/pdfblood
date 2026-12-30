#!/usr/bin/env bash
# What a change has to pass: types, lints, unit tests, the build, and the tests that need nothing but Python 3 and the program.
# Takes a minute or two. scripts/check.sh runs more, and needs scripts/setup.sh once.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"

$CAP blood check
$CAP blood lint > /dev/null || { $CAP blood lint; exit 1; }
$CAP blood test
scripts/build.sh
for name in cases read_test links_test images_test forms_test edit_test lock_test compress_test marks_test cli_test completions_test from_html_test html_own_test archive_test; do
  $CAP python3 -I "tools/$name.py"
done
echo "all of it passed"
