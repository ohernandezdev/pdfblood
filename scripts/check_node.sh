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
# outside the repository: the compiler refuses a package directory that holds links
tools=${PDFBLOOD_BUILD_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/pdfblood-build}/node
# without their install scripts; the lock is that of the exact versions in the file
if ! cmp -s npm/tests/packages.json "$tools/installed.json"; then
  rm -rf "$tools"
  mkdir -p "$tools"
  cp npm/tests/packages.json "$tools/package.json"
  (cd "$tools" && $CAP npm install --silent --no-audit --no-fund --no-package-lock --ignore-scripts)
  cp npm/tests/packages.json "$tools/installed.json"
fi
# this checkout, whichever used the folder last
ln -sfn "$PWD/npm" "$tools/node_modules/pdfblood"
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-node.XXXXXX")
# each part in a group of its own, so that none goes on without this script
set -m
end() {
  for job in $(jobs -p); do kill -- "-$job" 2> /dev/null || true; done
  rm -rf "$work"
}
trap end EXIT
trap 'exit 143' TERM INT

running=()
start() { # NAME COMMAND...
  local name=$1
  shift
  "$@" > "$work/$name.log" 2>&1 &
  running+=("$name:$!")
}

tsc() { "$tools/node_modules/.bin/tsc" --typeRoots "$tools/node_modules/@types" "$@"; }
types() {
  tsc -p npm/tests/tsconfig.json
  # as somebody who uses it: the package is found where the others are
  cp npm/tests/types.ts "$tools/types.ts"
  tsc --noEmit --strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --module nodenext --target es2023 --lib es2023,esnext.disposable,dom,dom.iterable --types node "$tools/types.ts"
  echo "the library is what its types say, and they refuse what is wrong"
}

compare() {
  local parts=4 failed=0 jobs=()
  rm -rf build/node-found
  for part in $(seq $parts); do
    node npm/tests/compare.mjs --part "$part/$parts" --files 300 --python .venv/bin/python --types build/node-found corpus tests/cases &
    jobs+=($!)
  done
  for job in "${jobs[@]}"; do wait "$job" || failed=1; done
  [ $failed = 0 ] || return 1
  # what came out, as TypeScript
  echo '{"extends": "../../npm/tests/tsconfig.json", "files": [], "include": ["*.ts"]}' > build/node-found/tsconfig.json
  tsc -p build/node-found && echo "the results are those of the command and of Python, and have the types that are written"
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

export -f tsc types
export tools
start types bash -euo pipefail -c types
start tests $CAP node --expose-gc npm/tests/test.mjs
start docs $CAP node npm/tests/docs.mjs "$tools"
export -f compare
start compare $CAP bash -euo pipefail -c compare
if [ $# -gt 0 ]; then
  version=$(python3 -I scripts/package_files.py versions)
  packages=("$PWD/build/release/npm/pdfblood-$version.tgz" "$PWD/build/release/npm/pdfblood-$(node -p 'process.platform + "-" + process.arch')-$version.tgz")
  start publint npx --yes publint@0.3.25 "${packages[0]}" --strict
  # but for the module itself, a file which every bundler gives another type
  start types-wrong npx --yes @arethetypeswrong/cli@0.18.6 "${packages[0]}" --exclude-entrypoints pdfblood.wasm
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
