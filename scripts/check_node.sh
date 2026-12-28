#!/usr/bin/env bash
# Checks the library of the npm package with ./pdfblood: its types, its tests, the examples of docs/node.md, and that it gives what
# the command and the Python package give on files of corpus/ and tests/cases. Run scripts/setup.sh once first. Needs Node.js 22.
#
#   scripts/check_node.sh                          with the `node` in PATH
#   scripts/check_node.sh node18 bun "deno run -A" runs the tests with the packed package in these too, which need scripts/package.sh
#                                                  first, and looks at the package with publint and arethetypeswrong
set -euo pipefail
cd "$(dirname "$0")/.."
CAP=${PDFBLOOD_RUN_PREFIX:-}
export PDFBLOOD_BINARY=${PDFBLOOD_BINARY:-$PWD/pdfblood}
tools=$PWD/build/node
# without their install scripts; the lock is that of the exact versions in the file
if ! cmp -s npm/tests/packages.json "$tools/installed.json"; then
  rm -rf "$tools"
  mkdir -p "$tools"
  cp npm/tests/packages.json "$tools/package.json"
  (cd "$tools" && $CAP npm install --silent --no-audit --no-fund --no-package-lock --ignore-scripts)
  ln -s "$PWD/npm" "$tools/node_modules/pdfblood"
  cp npm/tests/packages.json "$tools/installed.json"
fi
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-node.XXXXXX")
trap 'rm -rf "$work"' EXIT

running=()
start() { # NAME COMMAND...
  local name=$1
  shift
  "$@" > "$work/$name.log" 2>&1 &
  running+=("$name:$!")
}

types() { "$tools/node_modules/.bin/tsc" -p npm/tests/tsconfig.json && echo "the library is what its types say"; }

compare() {
  local parts=4 failed=0 jobs=()
  for part in $(seq $parts); do
    node npm/tests/compare.mjs --part "$part/$parts" --files 300 --python .venv/bin/python --types "$tools/found" corpus tests/cases &
    jobs+=($!)
  done
  for job in "${jobs[@]}"; do wait "$job" || failed=1; done
  [ $failed = 0 ] || return 1
  # what came out, as TypeScript
  cat > "$tools/found/tsconfig.json" <<< '{"extends": "../../../npm/tests/tsconfig.json", "files": [], "include": ["*.ts"]}'
  "$tools/node_modules/.bin/tsc" -p "$tools/found" && echo "the results are those of the command and of Python, and have the types that are written"
}

installed() { # COMMAND...: the tests with the packages that are published
  local home
  home=$(mktemp -d "$work/app.XXXX")
  cp npm/tests/test.mjs npm/tests/files.mjs "$home/"
  echo '{"private":true}' > "$home/package.json"
  (cd "$home" && npm install --silent --no-audit --no-fund --no-package-lock --ignore-scripts "${packages[@]}")
  local cases=$PWD/tests/cases
  (cd "$home" && env -u PDFBLOOD_BINARY PDFBLOOD_MODULE=pdfblood PDFBLOOD_CASES="$cases" "$@" test.mjs)
}

start types types
start tests $CAP node --expose-gc npm/tests/test.mjs
start docs $CAP node npm/tests/docs.mjs "$tools"
export -f compare
export tools
start compare $CAP bash -euo pipefail -c compare
if [ $# -gt 0 ]; then
  version=$(python3 -I scripts/package_files.py versions)
  packages=("$PWD/build/release/npm/pdfblood-$version.tgz" "$PWD/build/release/npm/pdfblood-$(node -p 'process.platform + "-" + process.arch')-$version.tgz")
  start publint npx --yes publint@0.3.25 "${packages[0]}" --strict
  start types-wrong npx --yes @arethetypeswrong/cli@0.18.6 "${packages[0]}"
  for engine in "$@"; do start "installed-${engine%% *}" installed $engine; done
fi

failed=0
for one in "${running[@]}"; do
  if wait "${one##*:}"; then echo "ok    ${one%%:*}: $(grep . "$work/${one%%:*}.log" | tail -n 1)"; else
    failed=1
    echo "FAIL  ${one%%:*}"
    cat "$work/${one%%:*}.log"
  fi
done
exit $failed
