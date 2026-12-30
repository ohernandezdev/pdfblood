#!/usr/bin/env bash
# Puts the site together in build/site: the files of site/, and in engine/ the WebAssembly module of the npm package that it uses. That one is
# compiled code, so it is not in this repository: it is taken from npm and compared with the checksum below. Publishes nothing.
#
#   scripts/site.sh && python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site
#
# To move the site to a newer engine change both lines; `sha256sum` of the file from npm gives the second.
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.5.2
sha256=81db4f31a756f0e97ca5829f370e81ff25ce13d93bad7d31eda0bbfa7d4ba567
out=build/site
rm -rf "$out"
mkdir -p build
cp -r site "$out"
rm -f "$out"/{deploy.sh,wrangler.jsonc,README.md,FONTS.md}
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
