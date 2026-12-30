#!/usr/bin/env bash
# Runs and installs pdfblood with the flake of this repository, in the container of Nix. Needs Docker. The program comes from the
# release on GitHub that flake.nix names; nixpkgs and what the build needs come from the servers of Nix.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-nix.XXXXXX")
trap 'rm -rf "$work"' EXIT
cp flake.nix flake.lock tests/cases/A3-invoice.pdf "$work/"
chmod -R a+rX "$work"
version=$(sed -n 's/^      version = "\(.*\)";$/\1/p' flake.nix)
docker run --rm --memory 4g --cpus 4 -e "version=$version" -v "$work:/test:ro" nixos/nix:latest bash -ec '
  export NIX_CONFIG="experimental-features = nix-command flakes"
  # in a repository, as from GitHub, and the lock may not be changed
  mkdir /flake && cp /test/flake.* /flake && cd /flake
  git init --quiet && git add . && git -c user.name=test -c user.email=test@localhost commit --quiet -m test
  cd /
  nix flake check --all-systems --no-build --no-update-lock-file /flake
  nix run --no-update-lock-file /flake -- tables --csv /test/A3-invoice.pdf | head -3
  nix profile install --no-update-lock-file /flake 2> /dev/null || nix profile add --no-update-lock-file /flake
  [ "$(pdfblood --version)" = "pdfblood $version" ]
  place=$(dirname "$(dirname "$(readlink -f "$(command -v pdfblood)")")")
  find "$place" -type f
  [ "$(nix-store --query --references "$place")" = "" ] && echo "needs nothing else"
  nix profile remove flake
  ! command -v pdfblood && echo "removed"
'
