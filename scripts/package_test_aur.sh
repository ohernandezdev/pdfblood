#!/usr/bin/env bash
# Builds packaging/aur in a clean Arch Linux as a user without rights, looks at it with namcap, installs, tries and removes it.
# Needs Docker. The program comes from the release on GitHub that the PKGBUILD names. PDFBLOOD_AUR_ARCHIVE=FILE.tar.gz takes the
# archive for x86-64 from here instead, for one that is not out yet; then the checksum is not compared.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-aur.XXXXXX")
trap 'rm -rf "$work"' EXIT
cp packaging/aur/PKGBUILD packaging/aur/.SRCINFO tests/cases/A3-invoice.pdf "$work/"
[ -z "${PDFBLOOD_AUR_ARCHIVE:-}" ] || cp "$PDFBLOOD_AUR_ARCHIVE" "$work/given.tar.gz"
chmod -R a+rX "$work"
docker run --rm --memory 3g --cpus 4 -v "$work:/test:ro" archlinux:base-devel bash -ec '
  pacman -Syu --noconfirm --needed namcap > /tmp/pacman.log 2>&1 || { tail /tmp/pacman.log; exit 1; }
  useradd --create-home builder
  install -d -o builder /build
  cat > /tmp/build.sh <<"END"
set -e
cd /build
cp /test/PKGBUILD .
. ./PKGBUILD
if [ -f /test/given.tar.gz ]; then
  cp /test/given.tar.gz "${source_x86_64%%::*}"
  makepkg --skipinteg
else
  makepkg --printsrcinfo | diff - /test/.SRCINFO && echo ".SRCINFO is that of the PKGBUILD"
  makepkg
  # the archive for arm64 has the checksum that is named, and holds the same files
  curl -fsSL -o arm64.tar.gz "${source_aarch64#*::}"
  echo "$sha256sums_aarch64  arm64.tar.gz" | sha256sum --check
  tar -tzf arm64.tar.gz
fi
echo "== namcap"
namcap PKGBUILD
namcap *.pkg.tar.zst
END
  su builder -c "bash /tmp/build.sh"
  echo "== installed"
  pacman -U --noconfirm /build/*.pkg.tar.zst > /dev/null
  pacman -Qlq pdfblood-bin | grep -v "/$"
  pacman -Qkk pdfblood-bin
  su builder -c "pdfblood --version && pdfblood tables --csv /test/A3-invoice.pdf | head -3"
  pacman -R --noconfirm pdfblood-bin > /dev/null
  ! command -v pdfblood && echo "removed"
'
