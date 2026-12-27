# Sourced by the other scripts: the pinned toolchain.
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
BLOOD_VERSION=$(cat "$root/.blood-version")
export PATH="$HOME/.blood/bin:$PATH" BLOOD_TOOLCHAIN=local
# Optional: PDFBLOOD_RUN_PREFIX is put in front of every heavy command (a memory or CPU limiter, for example `nice -n 19`).
CAP=${PDFBLOOD_RUN_PREFIX:-}
if ! blood --version 2>/dev/null | grep -q "^blood $BLOOD_VERSION "; then
  echo "blood $BLOOD_VERSION is required (found: $(blood --version 2>/dev/null || echo none)); see README.md" >&2
  exit 1
fi
