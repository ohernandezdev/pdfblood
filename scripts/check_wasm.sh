#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and checks that its library is what its types say and gives what ./pdfblood gives.
#
#   scripts/check_wasm.sh                                             in Node.js
#   scripts/check_wasm.sh node bun=PATH deno=PATH workerd=PATH chromium=PATH firefox=PATH
#
# Needs what scripts/check_node.sh has installed. scripts/package_test_places.sh tries the package with wrangler and bundlers.
set -euo pipefail
cd "$(dirname "$0")/.."
CAP=${PDFBLOOD_RUN_PREFIX:-}
export PDFBLOOD_BINARY=${PDFBLOOD_BINARY:-$PWD/pdfblood}
tools=${PDFBLOOD_BUILD_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/pdfblood-build}/node
[ -d "$tools/node_modules" ] || { echo "run scripts/check_node.sh first" >&2; exit 1; }
scripts/wasm.sh
tsc() { "$tools/node_modules/.bin/tsc" --typeRoots "$tools/node_modules/@types" "$@"; }
tsc -p npm/tests/tsconfig.wasm.json
ln -sfn "$PWD/npm" "$tools/node_modules/pdfblood"
cp npm/tests/wasm-types.ts "$tools/wasm-types.ts"
tsc --noEmit --strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --module esnext --moduleResolution bundler --target es2023 --lib es2023,esnext.disposable,dom,dom.iterable --types '' "$tools/wasm-types.ts"
# and in a project that has not heard of `await using`
tsc --noEmit --strict --module esnext --moduleResolution bundler --customConditions browser --target es2022 --lib es2022,dom,dom.iterable --types '' "$tools/wasm-types.ts"
echo "the library for WebAssembly is what its types say"
$CAP node npm/tests/wasm.mjs "$@"
