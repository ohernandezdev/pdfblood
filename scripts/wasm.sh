#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and what the npm package needs beside it, in npm/wasm. The module as it was
# built goes to npm/native/wasm, for scripts/package_files.py. Needs the pinned Blood and lld.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
rm -rf npm/wasm
mkdir -p build npm/wasm
# for size, which counts where it is downloaded; some work takes up to a tenth longer than built for speed
$CAP blood build pdfblood.pdfblood_run --target wasm32-unknown-unknown --emit cdylib --opt s -o build/pdfblood.wasm
mkdir -p npm/native/wasm
cp build/pdfblood.wasm npm/native/wasm/pdfblood.wasm
python3 -I scripts/wasm_files.py build/pdfblood.wasm npm/lib npm/wasm
