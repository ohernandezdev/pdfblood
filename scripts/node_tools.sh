# Sourced by check_node.sh and check_wasm.sh, in the root of the repository, with a folder of their own in `work`: puts the packages of
# npm/tests/packages.json into `$installed`, once for all checkouts, and makes `$tools`, where they are found together with this pdfblood.
# Outside the repository: the compiler refuses a package directory that holds links.
installed=${PDFBLOOD_BUILD_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/pdfblood-build}/node
mkdir -p "$installed"
exec 9> "$installed.lock"
flock 9 2> /dev/null || true # macOS has none
# without their install scripts; the lock is that of the exact versions in the file
if ! cmp -s npm/tests/packages.json "$installed/installed.json"; then
  rm -rf "$installed"
  mkdir -p "$installed"
  cp npm/tests/packages.json "$installed/package.json"
  (cd "$installed" && $CAP npm install --silent --no-audit --no-fund --no-package-lock --ignore-scripts)
  cp npm/tests/packages.json "$installed/installed.json"
fi
exec 9>&-
tools=$work/node
mkdir -p "$tools/node_modules"
for package in "$installed"/node_modules/*; do
  [ "${package##*/}" = pdfblood ] || ln -s "$package" "$tools/node_modules/"
done
ln -s "$PWD/npm" "$tools/node_modules/pdfblood"
tsc() { "$installed/node_modules/.bin/tsc" --typeRoots "$installed/node_modules/@types" "$@"; }
