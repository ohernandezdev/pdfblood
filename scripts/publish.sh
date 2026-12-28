#!/usr/bin/env bash
# Publishes build/release, made by scripts/package.sh from the commit that is checked out. It asks once, for the version.
#
#   scripts/publish.sh --dry-run     says what it would do, and does nothing
#   scripts/publish.sh
#
# It can be run again after a failure: what is out already is left as it is. It uses the accounts that `gh`, `npm` and the
# prompt of twine have; it reads no token itself. docs/releasing.md has the rest.
set -euo pipefail
cd "$(dirname "$0")/.."
dry=
[ "${1:-}" != --dry-run ] || dry=1
release=build/release
version=$(python3 -I scripts/package_files.py versions)
commit=$(git rev-parse HEAD)
repository=ohernandezdev/pdfblood
stop() { echo "$1" >&2; exit 1; }
run() { if [ -n "$dry" ]; then echo "would run: $*"; else "$@"; fi; }

# ---- What has to be true before anything goes out ----
[ -f "$release/github/SHA256SUMS" ] || stop "run scripts/package.sh first"
[ -z "$(git status --porcelain)" ] || stop "there are changes that are not in a commit"
[ "$(cat "$release/commit")" = "$commit" ] || stop "$release was made from $(cat "$release/commit"), not from $commit"
(cd "$release/github" && sha256sum --check --quiet SHA256SUMS)
kinds="linux-x64 linux-arm64 darwin-arm64 win32-x64"
for kind in $kinds; do [ -f "$release/npm/pdfblood-$kind-$version.tgz" ] || stop "there is nothing for $kind in $release"; done
git fetch --quiet origin
[ -n "$(git branch --remotes --contains "$commit" --list origin/main)" ] || stop "$commit is not on GitHub's main branch"
if [ -z "$dry" ]; then
  gh auth status > /dev/null || stop "log in first: gh auth login"
  npm whoami > /dev/null || stop "log in first: npm login"
  printf 'This publishes version %s on GitHub, npm, PyPI and the Homebrew tap. Type the version to go on: ' "$version"
  read -r answer
  [ "$answer" = "$version" ] || stop "nothing was published"
fi

# ---- GitHub first: the installers, Homebrew, Scoop and winget take their archives from there ----
if gh release view "v$version" --repo $repository > /dev/null 2>&1; then
  echo "the release v$version is there already"
else
  run gh release create "v$version" --repo $repository --target "$commit" --title "$version" --generate-notes "$release"/github/*
fi

# ---- npm: the packages with the programs before the one that asks for them ----
for name in $(printf 'pdfblood-%s ' $kinds) pdfblood; do
  if [ -n "$(npm view "$name@$version" version 2> /dev/null)" ]; then
    echo "$name $version is on npm already"
  else
    run npm publish "$release/npm/$name-$version.tgz" --access public
  fi
done

# ---- PyPI: it asks for an API token ----
run uvx twine upload --skip-existing "$release"/pypi/*

# ---- The Homebrew tap ----
if [ -n "$dry" ]; then
  echo "would put $release/homebrew/pdfblood.rb in Formula/ of ohernandezdev/homebrew-tap and push it"
else
  tap=$(mktemp -d)
  trap 'rm -rf "$tap"' EXIT
  gh repo clone ohernandezdev/homebrew-tap "$tap" -- --quiet --depth 1
  cp "$release/homebrew/pdfblood.rb" "$tap/Formula/"
  git -C "$tap" add Formula/pdfblood.rb
  git -C "$tap" diff --cached --quiet || { git -C "$tap" commit --quiet -m "pdfblood $version" && git -C "$tap" push --quiet; }
fi
echo "Scoop and winget: see docs/releasing.md"
