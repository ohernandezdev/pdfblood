#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and what the npm package needs beside it, in npm/wasm. The module as it was
# built goes to npm/native/wasm, for scripts/package_files.py. Built once for the same sources (built.py). Needs the pinned Blood and lld.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
mkdir -p build
# For size, which counts where it is downloaded; some work takes up to a tenth longer than built for speed. The stack has room for the calls
# that follow the nesting of a page: the deepest that were found, boxes of every kind 512 deep inside one another, need between one and two
# megabytes, and the usual one is not enough.
python3 -I scripts/built.py build/pdfblood.wasm blood build pdfblood.pdfblood_run --target wasm32-unknown-unknown --emit cdylib --opt s --wasm-stack-size $((4 << 20)) -o build/pdfblood.wasm
mkdir -p npm/native/wasm
cp build/pdfblood.wasm npm/native/wasm/pdfblood.wasm
rm -rf npm/wasm
mkdir -p npm/wasm
python3 -I scripts/wasm_files.py build/pdfblood.wasm npm/lib npm/wasm
