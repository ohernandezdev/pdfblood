#!/usr/bin/env bash
# Installs what is in build/release on this computer, reads a PDF and uninstalls: install.sh, pip, uv and npm, all in a
# temporary home, so that nothing of yours is touched. For systems without containers, such as macOS.
#
#   scripts/package_test_here.sh [--brew] [RELEASE]
#
# --brew tests the formula too, in your Homebrew: it adds a tap `ohernandezdev/tap`, and removes it and pdfblood afterwards.
# It does nothing when one of the two is there already.
set -euo pipefail
cd "$(dirname "$0")/.."
brew=
[ "${1:-}" != --brew ] || { brew=1; shift; }
release=$(cd "${1:-build/release}" && pwd)
version=$(python3 -I scripts/package_files.py versions)
pdf=$PWD/tests/cases/A3-invoice.pdf
# the temporary folder of macOS is a link, and npm writes the real name
work=$(cd "$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-here.XXXXXX")" && pwd -P)
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python3 -I scripts/package_server.py "$release" "$port" &
server=$!
tapped=
cleanup() {
  kill "$server" 2>/dev/null || true
  if [ -n "$tapped" ]; then
    brew uninstall --formula pdfblood > /dev/null 2>&1 || true
    brew untap ohernandezdev/tap > /dev/null 2>&1 || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT
sleep 1
at=http://127.0.0.1:$port
failed=0

check() { # WHAT COMMAND...
  local what=$1
  shift
  if "$@" > "$work/out" 2>&1; then echo "ok    $what"; else
    echo "FAIL  $what"
    sed 's/^/      /' "$work/out"
    failed=1
  fi
}
reads() { # COMMAND
  [ "$("$1" --version)" = "pdfblood $version" ] && [ "$("$1" tables --csv "$pdf" | sed -n 3p)" = "Cable,10,1.50,15.00" ]
}
empty() { [ ! -e "$1" ] || [ -z "$(find "$1" -type f)" ]; }
in_home() { env HOME="$work/home" XDG_CACHE_HOME="$work/cache" "$@"; }

mkdir "$work/home"
installer() { curl -fsSL "$at/releases/latest/download/install.sh" | in_home env PDFBLOOD_RELEASES="$1" sh; }
check "install.sh" installer "$at/releases"
check "install.sh: reads a table" reads "$work/home/.local/bin/pdfblood"
if installer "$at/bad/releases" > "$work/refused" 2>&1; then echo "FAIL  install.sh takes a changed archive"; failed=1; fi
check "install.sh: refuses a changed archive" grep -q "checksum of .* is wrong" "$work/refused"
check "install.sh: which leaves the old one" reads "$work/home/.local/bin/pdfblood"
rm "$work/home/.local/bin/pdfblood"
check "install.sh: nothing is left" empty "$work/home"

python3 -m venv "$work/venv"
check "pip" in_home "$work/venv/bin/python" -m pip install --quiet --disable-pip-version-check --index-url "$at/simple/" pdfblood
check "pip: reads a table" reads "$work/venv/bin/pdfblood"
check "pip: the tests of the package" env -u PYTHONPATH -u PDFBLOOD_BINARY PDFBLOOD_CASES="$PWD/tests/cases" "$work/venv/bin/python" python/tests/test_pdfblood.py
check "pip: uninstalls" "$work/venv/bin/python" -m pip uninstall --quiet --yes pdfblood
check "pip: nothing is left" test -z "$(find "$work/venv" -name '*pdfblood*')"

if command -v uvx > /dev/null; then
  uvx_reads() { [ "$(in_home env UV_CACHE_DIR="$work/uv" uvx --default-index "$at/simple/" pdfblood --version)" = "pdfblood $version" ]; }
  check "uvx" uvx_reads
else echo "--    uvx is not here"; fi

if command -v npm > /dev/null; then
  in_npm() { in_home env npm_config_registry="$at/npm/" npm_config_prefix="$work/npm" npm_config_cache="$work/npm-cache" npm_config_update_notifier=false npm "$@"; }
  mkdir -p "$work/npm/lib"
  check "npm" in_npm install --global --silent pdfblood
  check "npm: reads a table" reads "$work/npm/bin/pdfblood"
  check "npm: uninstalls" in_npm uninstall --global --silent pdfblood
  check "npm: nothing is left" empty "$work/npm"
else echo "--    npm is not here"; fi

if [ -n "$brew" ]; then
  export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ENV_HINTS=1 HOMEBREW_NO_INSTALL_CLEANUP=1
  if brew list --formula 2>/dev/null | grep -qx pdfblood || brew tap | grep -qx ohernandezdev/tap; then
    echo "--    brew: pdfblood or the tap is here already; not tested"
  else
    tapped=1
    brew tap-new --no-git ohernandezdev/tap > /dev/null
    sed "s|https://github.com/ohernandezdev/pdfblood/releases|$at/releases|" "$release/homebrew/pdfblood.rb" > "$(brew --repository ohernandezdev/tap)/Formula/pdfblood.rb"
    check "brew" brew install ohernandezdev/tap/pdfblood
    check "brew: reads a table" reads "$(brew --prefix)/bin/pdfblood"
    check "brew: its test" brew test ohernandezdev/tap/pdfblood
    check "brew: uninstalls" brew uninstall pdfblood
  fi
fi
exit $failed
