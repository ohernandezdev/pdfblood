#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and what the npm package needs beside it, in npm/wasm. Needs the pinned Blood and lld.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
mkdir -p build npm/wasm
# for size, which counts where it is downloaded; some work takes up to a tenth longer than built for speed
$CAP blood build pdfblood.pdfblood_run --target wasm32-unknown-unknown --emit cdylib --opt s -o build/pdfblood.wasm
python3 -I scripts/wasm_files.py build/pdfblood.wasm npm/lib npm/wasm
