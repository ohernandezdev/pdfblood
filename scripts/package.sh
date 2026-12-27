#!/usr/bin/env bash
# Builds the npm package with its binaries: build/pdfblood-VERSION.tgz. Publishes nothing.
#
# The Linux binaries are static (musl) and for any x86-64 or arm64 CPU, so they run on every
# distribution. Needs, besides the pinned Blood: clang, lld, llvm-ar, curl, npm, and for arm64 the
# libgcc of gcc-aarch64-linux-gnu. TARGETS="x64" leaves arm64 out. A macOS binary is built on a Mac
# (scripts/build.sh there, with BLOOD_CPU=generic) and named by PDFBLOOD_DARWIN_ARM64.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"

musl=musl-1.2.6
musl_sha256=d585fd3b613c66151fc3249e8ed44f77020cb5e6c1e635a616d3f9f82460512a
# outside the repository: the compiler refuses a package directory that holds links
cache=${PDFBLOOD_BUILD_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/pdfblood-build}
mkdir -p "$cache"

version=$(sed -n 's/^pub const VERSION: str = "\(.*\)"$/\1/p' src/cli.blood)
for file in package.blood npm/package.json; do
  grep -Eq "\"?version\"?: \"$version\"" "$file" || { echo "$file does not have version $version" >&2; exit 1; }
done

# sysroot MACHINE NODE_ARCH: a static musl for one machine, as Blood looks for it
sysroot() {
  local machine=$1 dir=$cache/$musl-$1
  local lib=$dir/usr/lib/$machine-linux-musl
  [ -f "$lib/complete" ] && return
  local tar=$cache/$musl.tar.gz
  [ -f "$tar" ] || curl --fail --silent --show-error --output "$tar" "https://musl.libc.org/releases/$musl.tar.gz"
  echo "$musl_sha256  $tar" | sha256sum --check --quiet
  rm -rf "$dir" "$cache/build-$machine"
  mkdir -p "$cache/build-$machine" "$lib"
  tar -xzf "$tar" -C "$cache/build-$machine" --strip-components=1
  (
    cd "$cache/build-$machine"
    CC="clang --target=$machine-linux-musl" AR=${LLVM_AR:-llvm-ar} RANLIB=true CROSS_COMPILE= \
      ./configure --target="$machine-linux-musl" --disable-shared --prefix="$dir/usr" --libdir="$lib" > configure.log
    $CAP make -j4 install-libs install-headers > make.log
  )
  # the compiler's own start files and helpers
  local gcc
  if [ "$machine" = "$(uname -m)" ]; then gcc=gcc; else gcc=$machine-linux-gnu-gcc; fi
  for file in crtbeginT.o crtend.o libgcc.a libgcc_eh.a; do
    cp "$($gcc -print-file-name=$file)" "$lib/"
  done
  touch "$lib/complete"
}

build_target() {
  local target=$1 machine
  case $target in
    x64) machine=x86_64 ;;
    arm64) machine=aarch64 ;;
    *) echo "unknown target $target" >&2; return 1 ;;
  esac
  sysroot $machine
  mkdir -p "npm/native/linux-$target"
  BLOOD_CPU=generic BLOOD_MUSL_SYSROOT=$cache/$musl-$machine \
    $CAP blood build --target "$machine-unknown-linux-musl" -o "npm/native/linux-$target/pdfblood"
}

rm -rf npm/native
# side by side; a failure of any stops the script
running=()
for target in ${TARGETS:-x64 arm64}; do
  build_target "$target" &
  running+=($!)
done
for job in "${running[@]}"; do wait "$job"; done
if [ -n "${PDFBLOOD_DARWIN_ARM64:-}" ]; then
  mkdir -p npm/native/darwin-arm64
  install -m 755 "$PDFBLOOD_DARWIN_ARM64" npm/native/darwin-arm64/pdfblood
fi

cp LICENSE THIRD_PARTY.md README.md npm/
mkdir -p build
npm pack ./npm --pack-destination build --silent
python3 -I tools/addresses.py "build/pdfblood-$version.tgz"
ls -l "build/pdfblood-$version.tgz"
