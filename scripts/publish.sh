#!/usr/bin/env bash
# Publishes a finished release, made by scripts/package.sh: on GitHub, npm, PyPI, in the Homebrew tap and the Scoop bucket, in this order.
#
#   scripts/publish.sh --trusted [RELEASE]     GitHub, the tap and the bucket only; .github/workflows/release.yml does npm and PyPI after that
#   scripts/publish.sh [RELEASE]               all of it from here. RELEASE is build/release when it is not given
#
# With --dry-run it checks everything, says what it would do, and changes nothing.
#
# It asks for the version, once, before anything goes out. Where there is no terminal the version has to come through standard input;
# without it, and with an option that it does not know, it ends before it asks anybody for anything. After that only npm (the second factor, in the browser or as a code) and
# twine (the PyPI token, which is typed at its prompt, is not shown, and goes into no file, argument or log) ask for something.
#
# When it stops halfway, run it again: it looks at what is out, compares that with the files of the release, and goes on from
# there. It never replaces anything: when something else is out under one of our names it stops. docs/releasing.md has the rest.
set -euo pipefail
cd "$(dirname "$0")/.."
usage() { printf '%s\n' "publish.sh: $1" "usage: scripts/publish.sh [--dry-run] [--trusted] [RELEASE]" "nothing was published" >&2; exit 2; }
dry=
trusted=
release=
for word in "$@"; do
  case $word in
    --dry-run) dry=1 ;;
    --trusted) trusted=1 ;;
    -* | "") usage "it does not know '$word'" ;;
    *) [ -z "$release" ] || usage "one release at a time, not '$release' and '$word'"; release=$word ;;
  esac
done
release=${release:-build/release}
[ -f "$release/commit" ] || usage "there is no release in $release"
release=$(cd "$release" && pwd)
answer=
if [ -z "$dry" ] && [ ! -t 0 ]; then
  read -r -t 5 answer || true
  [ -n "$answer" ] || usage "there is no terminal to ask for the version, and standard input does not give it"
fi
repository=ohernandezdev/pdfblood
twine=twine==7.0.0
stop() { printf '%s\n' "$@" >&2; exit 1; }
run() { if [ -n "$dry" ]; then echo "would run: $*"; else "$@"; fi; }
step() { printf '\n== %s\n' "$1"; }

# ---- What has to be true before anything goes out ----
step "Checks"
git fetch --quiet origin
version=$(python3 -I scripts/package_files.py check "$release")
commit=$(cat "$release/commit")
echo "the release in $release is version $version from $commit, and complete"
if [ -z "$(git branch --remotes --contains "$commit" --list origin/main)" ]; then
  [ -n "$dry" ] || stop "$commit is not on GitHub's main branch: push it first"
  echo "NOT YET: $commit is not on GitHub's main branch; push it first"
fi
# The commit in the tap is signed as the commits of this repository are, whatever git is set to on this computer
name_of_owner=$(git show -s --format=%an "$commit")
address=$(git show -s --format=%ae "$commit")
case $address in *@users.noreply.github.com) ;; *) stop "the author of $commit has no address of GitHub's (noreply): the tap would show a private one" ;; esac
# GitHub would take a tag that is there, whatever it stands for
tagged=$(git ls-remote --tags origin "v$version" "v$version^{}" | tail -n 1 | cut -f 1)
[ -z "$tagged" ] || [ "$tagged" = "$commit" ] || stop "the tag v$version is there already, on another commit: $tagged"
gh auth status > /dev/null 2>&1 || stop "log in first: gh auth login"
# The workflow runs what the tag holds, so nobody may move it. A token that may not ask gets no answer; the release is looked at below
if [ -n "$trusted" ] && [ "$(gh api "repos/$repository/immutable-releases" --jq .enabled 2> /dev/null || true)" = false ]; then
  [ -n "$dry" ] || stop "releases can still be changed: enable release immutability first, as docs/releasing.md says"
  echo "NOT YET: releases can still be changed; enable release immutability first"
fi
if [ -z "$trusted" ] && ! npm whoami > /dev/null 2>&1; then
  [ -n "$dry" ] || stop "log in first: npm login"
  echo "NOT YET: npm is not logged in; run npm login first"
fi

# What npm and PyPI do not have. These stop when something else is out under one of our names
npm_files=$(python3 -I scripts/package_files.py npm "$release")
echo "npm: $(grep -c . <<< "$npm_files" || true) of $(find "$release/npm" -type f | wc -l) packages are to go out"
pypi_files=$(python3 -I scripts/package_files.py pypi "$release")
echo "PyPI: $(grep -c . <<< "$pypi_files" || true) of $(find "$release/pypi" -type f | wc -l) files are to go out"
where="on GitHub, npm, PyPI, in the Homebrew tap and the Scoop bucket"
[ -z "$trusted" ] || where="on GitHub, in the Homebrew tap and the Scoop bucket"

if [ -z "$dry" ]; then
  printf '\nThis publishes version %s %s. A version cannot be taken back.\n' "$version" "$where"
  [ -n "$answer" ] || { printf 'Type the version to go on: '; read -r answer; }
  [ "$answer" = "$version" ] || stop "nothing was published"
fi

# ---- GitHub first: the installers, Homebrew, Scoop and winget take their archives from there ----
# As a draft, which nobody else sees, until all files are there
step "GitHub"
state=$(gh release view "v$version" --repo $repository --json isDraft --jq .isDraft 2> /dev/null || true)
if [ -z "$state" ]; then
  run gh release create "v$version" --repo $repository --draft --target "$commit" --title "$version" --generate-notes
  state=true
fi
if [ "$state" = true ]; then
  # what a run before this one left half there is sent again
  run gh release upload "v$version" --repo $repository --clobber "$release"/github/*
fi
if [ -z "$dry" ]; then
  gh release view "v$version" --repo $repository --json assets --jq '.assets[] | "\(.digest | ltrimstr("sha256:"))  \(.name)"' | sort > "${TMPDIR:-/tmp}/pdfblood-assets.$$"
  (cd "$release/github" && sha256sum -- *) | sort | cmp - "${TMPDIR:-/tmp}/pdfblood-assets.$$" || { rm -f "${TMPDIR:-/tmp}/pdfblood-assets.$$"; stop "the files on GitHub are not those of this release"; }
  rm -f "${TMPDIR:-/tmp}/pdfblood-assets.$$"
fi
if [ "$state" = true ]; then run gh release edit "v$version" --repo $repository --draft=false --latest; else echo "the release v$version is out already, with these files"; fi
if [ -n "$trusted" ] && [ -z "$dry" ]; then
  [ "$(gh release view "v$version" --repo $repository --json isImmutable --jq .isImmutable)" = true ] || stop "the release v$version can still be changed: do not start the workflow, and run this without --trusted"
  [ "$(git ls-remote --tags origin "v$version" "v$version^{}" | tail -n 1 | cut -f 1)" = "$commit" ] || stop "the tag v$version is not on $commit: do not start the workflow"
fi

if [ -z "$trusted" ]; then
  # ---- npm: the packages with the programs before the one that asks for them ----
  step "npm"
  [ -n "$npm_files" ] || echo "all packages are out already"
  # npm waits for xdg-open, and that for a browser that was not running yet, until it is closed. This one starts it and leaves it alone
  if opens=$(command -v xdg-open); then
    opener=$(mktemp -d)
    trap 'rm -rf "$opener"' EXIT
    printf '#!/bin/sh\nsetsid "%s" "$@" < /dev/null > /dev/null 2>&1 &\n' "$opens" > "$opener/xdg-open"
    chmod +x "$opener/xdg-open"
    PATH=$opener:$PATH
  fi
  mapfile -t files < <(printf '%s' "$npm_files")
  for file in ${files[@]+"${files[@]}"}; do
    [ -n "$dry" ] || [[ $file != */npm/pdfblood-[0-9]* ]] || python3 -I scripts/package_files.py wait "$release" 1200 || stop "Run this again to go on from here"
    run npm publish "$file" --access public || stop "npm did not take ${file##*/}. Run this again to go on from here"
  done

  # ---- PyPI ----
  step "PyPI"
  if [ -z "$pypi_files" ]; then echo "all files are out already"; else
    echo "twine asks for a password or an API token now: paste the token of PyPI. It is not shown, and is not kept"
    mapfile -t files <<< "$pypi_files"
    # no settings from files, the keyring or the environment: the token comes from the prompt and from nowhere else
    run env -u TWINE_PASSWORD -u TWINE_USERNAME -u TWINE_REPOSITORY -u TWINE_REPOSITORY_URL PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring \
      uvx --quiet "$twine" upload --config-file /dev/null --username __token__ "${files[@]}" || stop "PyPI did not take all files. Run this again to go on from here"
  fi
fi

# ---- The Homebrew tap and the Scoop bucket ----
# put_in REPOSITORY FOLDER FILE: a commit with the file, when it is not there already
put_in() {
  local name=${3##*/} place
  if [ -n "$dry" ]; then echo "would put $3 in $2/ of $1 and push it"; return; fi
  place=$(mktemp -d)
  gh repo clone "$1" "$place" -- --quiet --depth 1
  cp "$3" "$place/$2/"
  git -C "$place" add "$2/$name"
  if git -C "$place" diff --cached --quiet; then echo "$1 has this file already"; else
    GIT_AUTHOR_NAME=$name_of_owner GIT_AUTHOR_EMAIL=$address GIT_COMMITTER_NAME=$name_of_owner GIT_COMMITTER_EMAIL=$address \
      git -C "$place" commit --quiet -m "pdfblood $version"
    git -C "$place" push --quiet
    echo "$1 has $name of $version"
  fi
  rm -rf "$place"
}
step "Homebrew"
put_in ohernandezdev/homebrew-tap Formula "$release/homebrew/pdfblood.rb"
step "Scoop"
put_in ohernandezdev/scoop-bucket bucket "$release/scoop/pdfblood.json"

if [ -n "$trusted" ]; then
  step "npm and PyPI: now the workflow"
  echo "It publishes at once and asks nobody again. Without the last two words it only checks:"
  echo "  gh workflow run release.yml --repo $repository --ref v$version -f publish=true"
  echo "Its summary shows this checksum:"
  sha256sum < "$release/github/SHA256SUMS" | cut -c 1-64
  echo "Afterwards scripts/publish.sh --dry-run --trusted has to say \"0 of 5\" for both"
fi

step "winget, by hand"
echo "a pull request to microsoft/winget-pkgs with the files of $release/winget in manifests/o/ohernandezdev/pdfblood/$version/"
