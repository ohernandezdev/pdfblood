#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and checks that its library is what its types say and gives what ./pdfblood gives.
#
#   scripts/check_wasm.sh                                             in Node.js
#   scripts/check_wasm.sh node bun=PATH deno=PATH workerd=PATH chromium=PATH firefox=PATH
#   scripts/check_wasm.sh --given                                     in those that BUN, DENO, WORKERD, CHROMIUM and FIREFOX name; says which are missing
#
# scripts/package_test_places.sh tries the package with wrangler and bundlers.
set -euo pipefail
cd "$(dirname "$0")/.."
CAP=${PDFBLOOD_RUN_PREFIX:-}
export PDFBLOOD_BINARY=${PDFBLOOD_BINARY:-$PWD/pdfblood}
if [ "${1:-}" = --given ]; then
  set -- node
  for name in BUN DENO WORKERD CHROMIUM FIREFOX; do
    if [ -n "${!name:-}" ]; then set -- "$@" "${name,,}=${!name}"; else echo "--    WebAssembly in ${name,,}: $name does not name it, so it is not tried"; fi
  done
fi
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-wasm.XXXXXX")
trap 'rm -rf "$work"' EXIT
source scripts/node_tools.sh
scripts/wasm.sh
tsc -p npm/tests/tsconfig.wasm.json
cp npm/tests/wasm-types.ts "$tools/wasm-types.ts"
tsc --noEmit --strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --module esnext --moduleResolution bundler --target es2023 --lib es2023,esnext.disposable,dom,dom.iterable --types '' "$tools/wasm-types.ts"
# and in a project that has not heard of `await using`
tsc --noEmit --strict --module esnext --moduleResolution bundler --customConditions browser --target es2022 --lib es2022,dom,dom.iterable --types '' "$tools/wasm-types.ts"
echo "the library for WebAssembly is what its types say"
$CAP node npm/tests/wasm.mjs "$@"
