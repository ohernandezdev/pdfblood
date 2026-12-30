#!/usr/bin/env bash
# The steps of .github/workflows/release.yml, which publishes a finished release on npm and PyPI without any token of ours: both
# trust that workflow. It builds nothing. It takes the files of the GitHub release that scripts/publish.sh made, and runs at the tag.
#
#   scripts/trusted.sh check         compares the release with the commit of the tag and with what npm and PyPI have; changes nothing
#   scripts/trusted.sh npm SUMS      publishes what npm does not have: the packages with the programs, and pdfblood once npm shows them
#   scripts/trusted.sh pypi SUMS     uploads what PyPI does not have
#
# SUMS is the checksum of the release's SHA256SUMS that `check` gave, so that what goes out is what was checked, also
# when somebody changes the release in between. Run any of them again after a stop: what is out already is left alone.
set -euo pipefail
cd "$(dirname "$0")/.."
stop() { printf '%s\n' "$@" >&2; exit 1; }

# Node with an npm that shows npm's registry which workflow it is (11.5.1 or later), from nodejs.org. A new version needs the checksum of its SHASUMS256.txt
node="node-v24.24.0-linux-x64"
node_sha256=e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17
# The program of PyPI's own action, pypa/gh-action-pypi-publish v1.14.3 (7245906fb61fa33a13554f9d5fb856fe61758086). The action takes
# this image by a tag, which can be moved; the checksum cannot
pypi_image=ghcr.io/pypa/gh-action-pypi-publish@sha256:411241df99067c98b6d08fd8e26d14e86740a22460599c2af571e6dc26e27ffc

[ "${GITHUB_REF_TYPE:-}" = tag ] && [[ ${GITHUB_REF_NAME:-} =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || stop "start this from the tag of a release, such as v1.2.3, not from ${GITHUB_REF_NAME:-nothing}"
tag=$GITHUB_REF_NAME
from=${PDFBLOOD_RELEASES:-https://github.com/ohernandezdev/pdfblood/releases}/download/$tag
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
release=$work/release
mkdir -p "$release/github"

fetch() { curl --fail --silent --show-error --location --retry 3 --output "$2" "$1" || stop "cannot download $1"; }
# get NAME...: files of the release, compared with its SHA256SUMS
get() {
  local name
  for name in "$@"; do
    fetch "$from/$name" "$release/github/$name"
    (cd "$release/github" && grep -E "^[0-9a-f]{64}  ${name//./\\.}\$" SHA256SUMS | sha256sum --check --strict --quiet) || stop "$name is not the file that SHA256SUMS names"
  done
}
# checked SUMS: the packages of the release that was checked
checked() {
  [ "$(sha256sum < "$release/github/SHA256SUMS")" = "$1  -" ] || stop "the release has changed since it was checked: do not go on"
  get registry-packages.tar
  python3 -I scripts/package_files.py unpack "$release"
}

fetch "$from/SHA256SUMS" "$release/github/SHA256SUMS"
case ${1:-} in
check)
  commit=$(git rev-parse HEAD)
  git merge-base --is-ancestor "$commit" origin/main || stop "$commit is not on the main branch"
  ask() { curl --fail --silent --show-error --retry 3 --header "Authorization: Bearer ${GH_TOKEN:?}" "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/$1"; }
  # GitHub makes an environment that is not there, without any limit. npm and PyPI trust this file in the environment `release` only,
  # and with these two answers no branch gets into it, whatever its own copy of this file says
  ask environments/release | jq --exit-status '.can_admins_bypass == false and .deployment_branch_policy.custom_branch_policies == true' > /dev/null &&
    ask environments/release/deployment-branch-policies | jq --exit-status '[.branch_policies[] | [.type, .name]] == [["tag", "v*"]]' > /dev/null ||
    stop "the environment release is not limited to the tags v*: set it up as docs/releasing.md says"
  # nobody approves a run by hand, so nobody would see that a file was changed after scripts/publish.sh had compared it
  ask "releases/tags/$tag" | jq --exit-status '.immutable == true' > /dev/null || stop "the release $tag can still be changed: enable release immutability, as docs/releasing.md says, and make the release after that"
  mapfile -t names < <(cut -c 67- "$release/github/SHA256SUMS")
  for name in "${names[@]}"; do [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || stop "SHA256SUMS names something that is no file of a release"; done
  get "${names[@]}"
  python3 -I scripts/package_files.py unpack "$release"
  [ "$(cat "$release/commit")" = "$commit" ] || stop "the release was made from $(cat "$release/commit"), and $tag is $commit"
  version=$(python3 -I scripts/package_files.py check "$release" 2> "$work/programs") || stop "$(cat "$work/programs")"
  [ "v$version" = "$tag" ] || stop "the release at $tag is version $version"
  npm=$(python3 -I scripts/package_files.py npm "$release")
  pypi=$(python3 -I scripts/package_files.py pypi "$release")
  sums=$(sha256sum < "$release/github/SHA256SUMS" | cut -c 1-64)
  { echo "sums=$sums"; echo "npm=$(grep -c . <<< "$npm")"; echo "pypi=$(grep -c . <<< "$pypi")"; } >> "${GITHUB_OUTPUT:-/dev/null}" || true
  {
    printf '## pdfblood %s\n\nThe checksum of `SHA256SUMS`, which `scripts/publish.sh` printed as well:\n\n    %s\n\n' "$version" "$sums"
    printf 'The packages are what commit %s makes of these programs. Nobody but the owner can say that the programs were built from it.\n' "$commit"
    for place in npm pypi; do
      printf '\nTo go out on %s:\n\n' "$place"
      if [ -z "${!place}" ]; then echo "    nothing"; else (cd "$release/$place" && sed 's|.*/||' <<< "${!place}" | xargs sha256sum | sed 's/^/    /'); fi
    done
    printf '\nThe programs in them:\n\n'
    sed 's/^/    /' "$work/programs"
  } | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  ;;
npm)
  checked "${2:?}"
  list=$(python3 -I scripts/package_files.py npm "$release")
  mapfile -t files < <(printf '%s' "$list")
  fetch "https://nodejs.org/dist/$(cut -d - -f 2 <<< "$node")/$node.tar.xz" "$work/node.tar.xz"
  echo "$node_sha256  $work/node.tar.xz" | sha256sum --check --strict --quiet
  tar -xJf "$work/node.tar.xz" -C "$work"
  PATH=$work/$node/bin:$PATH
  # Provenance would say that GitHub built these files. It did not.
  # npm says why it was not trusted at this level of its log only. It stops at the first that fails: `pdfblood` is the last, and asks for the others
  for file in ${files[@]+"${files[@]}"}; do
    [[ $file != */npm/pdfblood-[0-9]* ]] || python3 -I scripts/package_files.py wait "$release" "${PDFBLOOD_NPM_LIMIT:-1200}"
    npm publish "$file" --access public --provenance=false --loglevel verbose || stop "npm did not take ${file##*/}. Run this job again to go on from here"
  done
  echo "published on npm: ${#files[@]}" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  ;;
pypi)
  checked "${2:?}"
  list=$(python3 -I scripts/package_files.py pypi "$release")
  mapfile -t files < <(printf '%s' "$list")
  [ ${#files[@]} -gt 0 ] || { echo "PyPI has all files"; exit; }
  mkdir "$work/dist"
  cp "${files[@]}" "$work/dist/"
  # what the action gives its program. The attestations say that this workflow uploaded the files, and nothing of who built them
  docker run --rm --volume "$work/dist:/dist" --volume "$GITHUB_STEP_SUMMARY:/summary" --env GITHUB_STEP_SUMMARY=/summary \
    --env GITHUB_ACTIONS --env GITHUB_REPOSITORY --env GITHUB_REPOSITORY_OWNER --env GITHUB_WORKFLOW_REF --env GITHUB_EVENT_NAME \
    --env ACTIONS_ID_TOKEN_REQUEST_URL --env ACTIONS_ID_TOKEN_REQUEST_TOKEN \
    --env INPUT_USER=__token__ --env INPUT_PASSWORD= --env INPUT_REPOSITORY_URL=https://upload.pypi.org/legacy/ --env INPUT_PACKAGES_DIR=/dist \
    --env INPUT_VERIFY_METADATA=true --env INPUT_SKIP_EXISTING=false --env INPUT_VERBOSE=true --env INPUT_PRINT_HASH=true --env INPUT_ATTESTATIONS=true \
    "$pypi_image"
  ;;
*) stop "one of check, npm and pypi" ;;
esac
