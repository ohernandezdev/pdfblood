#!/usr/bin/env bash
# The whole check: repository addresses in the docs and the package, the README's numbers and examples,
# types, lints, unit tests, the build, the cases, the command line, damaged input and parity with pdfplumber. Run scripts/setup.sh once first.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
[ -x .venv/bin/python ] && [ -d corpus ] || { echo "run scripts/setup.sh first" >&2; exit 1; }

python3 -I tools/addresses.py
python3 -I scripts/after_release.py --check
python3 -I benchmark/render.py --check
$CAP blood check
$CAP blood lint
$CAP blood test
$CAP blood build -o pdfblood
$CAP python3 -I tools/cases.py
$CAP python3 -I tools/cli_test.py
$CAP python3 -I tools/completions_test.py
$CAP python3 -I tools/read_test.py
$CAP python3 -I tools/marks_test.py
$CAP python3 -I tools/links_test.py
$CAP python3 -I tools/emphasis_test.py
$CAP blood build pdfblood.cmapdump.main -o build/cmap_dump
$CAP python3 -I tools/cmap_test.py build/cmap_dump
$CAP blood build pdfblood.layoutdump.main -o build/layout_dump
$CAP python3 -I tools/html_layout.py
$CAP python3 -I tools/from_html_test.py
$CAP python3 -I tools/html_own_test.py
$CAP blood build pdfblood.htmltree.main -o build/html_dump
$CAP python3 -I tools/html_tree_test.py build/html_dump build/html-tree --show 3
$CAP python3 -I tools/html_fuzz.py --cases 1500
$CAP blood build pdfblood.htmlshort.main -o build/html_short
$CAP python3 -I tools/html_short.py build/html_short --cases 40000
$CAP blood build pdfblood.htmlstyle.main -o build/style_dump
$CAP python3 -I tools/html_made.py build/style_dump --cases 5000
$CAP python3 -I tools/edit_test.py
$CAP python3 -I tools/images_test.py
$CAP python3 -I tools/forms_test.py
$CAP python3 -I tools/pii_test.py
$CAP python3 -I tools/pii_make.py --documents 150 --least 0.94
$CAP python3 -I tools/pii_ledger.py
$CAP blood build pdfblood.piitrace.main -o build/pii_trace
$CAP python3 -I tools/pii_fuzz.py --cases 1500
$CAP python3 -I tools/pii_long.py
$CAP python3 -I tools/redact_test.py
$CAP python3 -I tools/redact_attacks.py --people 40
$CAP python3 -I tools/redact_pages.py --cases 600
$CAP python3 -I tools/redact_papers.py --papers 1500
$CAP python3 -I tools/redact_fuzz.py --cases 1500
$CAP blood build pdfblood.redactprobe.main -o build/redact_proof
$CAP python3 -I tools/redact_proof_test.py build/redact_proof --cases 4000
$CAP python3 -I tools/redact_proof_test.py build/redact_proof --cases 1500 --redact ./pdfblood
$CAP python3 -I tools/lock_test.py
$CAP python3 -I tools/compress_test.py
$CAP python3 -I tools/tag_test.py
$CAP python3 -I tools/readme_test.py
scripts/check_python.sh
scripts/check_node.sh
scripts/check_wasm.sh
$CAP python3 -I tools/hostile.py --mutants 2
$CAP python3 -I tools/fuzz.py --cases 8000
$CAP python3 -I tools/fuzz.py --links --cases 2000
$CAP python3 -I tools/images_forms_fuzz.py --cases 2000
$CAP python3 -I tools/edit_fuzz.py --only tag --cases 2000
$CAP .venv/bin/python -I tools/oracle.py --jobs 4 | { grep -v ' ok$' || true; }
$CAP .venv/bin/python -I tools/parity.py --expect tools/expected.json > build/parity.log
sed -n '3,12p' build/parity.log
echo "all checks passed"
