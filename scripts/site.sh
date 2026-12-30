#!/usr/bin/env bash
# Puts the site together in build/site: the files of site/, and in engine/ the WebAssembly module of the npm package that it uses. That one is
# compiled code, so it is not in this repository: it is taken from npm and compared with the checksum below. Publishes nothing.
#
#   scripts/site.sh && python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site
#
# To move the site to a newer engine change both lines; `sha256sum` of the file from npm gives the second.
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.5.1
sha256=4ca765d0169f3d0632826ded05ec47cb91c6d87225b92ea53247bac3fd9ada19
out=build/site
rm -rf "$out"
mkdir -p build
cp -r site "$out"
rm -f "$out/deploy.sh" "$out/wrangler.jsonc"
mkdir -p "$out/engine"
archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
if [[ -n ${PDFBLOOD_SITE_ARCHIVE:-} ]]; then
  cp "$PDFBLOOD_SITE_ARCHIVE" "$archive"
else
  curl --fail --silent --show-error --location --output "$archive" "https://registry.npmjs.org/pdfblood/-/pdfblood-$version.tgz"
fi
echo "$sha256  $archive" | sha256sum --check --quiet
tar -xzf "$archive" -C "$out/engine" --strip-components=2 package/wasm/{browser.mjs,core.mjs,pdfblood.wasm}
tar -xzf "$archive" -C "$out/engine" --strip-components=1 package/{LICENSE,THIRD_PARTY.md}
python3 scripts/site_tools.py
touch "$out/.nojekyll"
echo "the site is in $out, with the engine of pdfblood $version"
