#!/usr/bin/env bash
# What a change has to pass: types, lints, unit tests, the build, and the tests that need nothing but Python 3 and the program.
# Takes a minute or two. scripts/check.sh runs more, and needs scripts/setup.sh once.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
mkdir -p build
exec $CAP python3 -I tools/check.py --only types,lint,test,build,cases,read,links,emphasis,images,forms,edit,lock,compress,tag,marks,cli,completions,fromhtml,own,archive,pii,redact "$@"
