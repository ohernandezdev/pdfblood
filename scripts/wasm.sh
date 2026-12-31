#!/usr/bin/env bash
# Builds pdfblood as WebAssembly, and what the npm package needs beside it, in npm/wasm. The module as it was
# built goes to npm/native/wasm, for scripts/package_files.py. Built once for the same sources (built.py). Needs the pinned Blood and lld.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
mkdir -p build
# The module asks for the functions of src/wasm_host.blood. In package.blood the option for that would be for all programs, and other linkers
# do not know it
printf '#!/bin/sh\nexec "%s" "$@" --allow-undefined\n' "${BLOOD_WASM_LD:-wasm-ld}" > build/wasm-ld
chmod +x build/wasm-ld
export BLOOD_WASM_LD=$root/build/wasm-ld
# For size, which counts where it is downloaded; some work takes up to a tenth longer than built for speed. The stack has room for the calls
# that follow the nesting of a page: the deepest that were found, boxes of every kind 512 deep inside one another, need between one and two
# megabytes, and the usual one is not enough.
python3 -I scripts/built.py build/pdfblood.wasm blood build pdfblood.pdfblood_run --target wasm32-unknown-unknown --emit cdylib --opt s --wasm-stack-size $((4 << 20)) -o build/pdfblood.wasm
mkdir -p npm/native/wasm
cp build/pdfblood.wasm npm/native/wasm/pdfblood.wasm
rm -rf npm/wasm
mkdir -p npm/wasm
python3 -I scripts/wasm_files.py build/pdfblood.wasm npm/lib npm/wasm

# In the thread of a page Chromium makes no instance at once, by `new WebAssembly.Instance`, of a module with more bytes than this: every
# function of the package would fail there. Made by and by, by `WebAssembly.instantiate`, it may be larger.
most=$((8 << 20))
size=$(wc -c < npm/wasm/pdfblood.wasm)
if [ "$size" -le "$most" ]; then
  echo "pdfblood.wasm: $size bytes, $((most - size)) below the $most that Chromium takes at once in a page"
else
  echo "pdfblood.wasm: $size bytes, $((size - most)) ABOVE the $most that Chromium takes at once in a page: only WebAssembly.instantiate makes it there"
fi
# whatever its size is today: neither the package nor the site nor what we tell others to write makes it at once
if at_once=$(grep -rnE 'new WebAssembly\.(Instance|Module)\(' npm/lib scripts/site* scripts/wasm_files.py docs README.md); then
  echo "this makes an instance of the module at once, which Chromium refuses in a page beyond $most bytes; use WebAssembly.instantiate:" >&2
  echo "$at_once" >&2
  exit 1
fi
