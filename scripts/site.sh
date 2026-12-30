#!/usr/bin/env bash
# Puts the site together in build/site: the files of site/, and in engine/ the WebAssembly module of the npm package that it uses. That one is
# compiled code, so it is not in this repository: it is taken from npm and compared with the checksum below. Publishes nothing.
#
#   scripts/site.sh && python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site
#
# To move the site to a newer engine change both lines; `sha256sum` of the file from npm gives the second.
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.3.0
sha256=63b0ac0fb320f40b4bf7ef5c2194fb937447fa5f34bf73ae94173494718f7bef
out=build/site
rm -rf "$out"
mkdir -p build
cp -r site "$out"
mkdir -p "$out/engine"
archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
curl --fail --silent --show-error --location --output "$archive" "https://registry.npmjs.org/pdfblood/-/pdfblood-$version.tgz"
echo "$sha256  $archive" | sha256sum --check --quiet
tar -xzf "$archive" -C "$out/engine" --strip-components=2 package/wasm/{browser.mjs,core.mjs,pdfblood.wasm}
tar -xzf "$archive" -C "$out/engine" --strip-components=1 package/{LICENSE,THIRD_PARTY.md}
touch "$out/.nojekyll"
echo "the site is in $out, with the engine of pdfblood $version"
