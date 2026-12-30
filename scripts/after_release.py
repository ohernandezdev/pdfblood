"""Writes the newest release into the files that take its programs from GitHub: flake.nix for Nix, and packaging/aur for Arch Linux.
They name checksums, so they can only follow a release. Publishes nothing: commit what it changed, and docs/releasing.md says the rest.

  after_release.py VERSION     takes SHA256SUMS of that release from GitHub
  after_release.py --check     that these files agree on the version and the checksums; needs no network
"""

import pathlib
import re
import sys
import urllib.request
from typing import Dict

ROOT = pathlib.Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/ohernandezdev/pdfblood/releases/download"
FLAKE = ROOT / "flake.nix"
PKGBUILD = ROOT / "packaging" / "aur" / "PKGBUILD"
SRCINFO = ROOT / "packaging" / "aur" / ".SRCINFO"
# by the names that pacman has for the processors
ARCH = {"x86_64": "pdfblood-linux-x64", "aarch64": "pdfblood-linux-arm64"}
SUM = "[0-9a-f]{64}"


def put(text: str, pattern: str, value: str) -> str:
    """`text` with the one group of `pattern` replaced; it has to be there exactly once."""
    found = list(re.finditer(pattern, text, flags=re.M))
    if len(found) != 1:
        sys.exit(f"{pattern} is there {len(found)} times, not once")
    return text[: found[0].start(1)] + value + text[found[0].end(1) :]


def flake(text: str, version: str, sums: Dict[str, str]) -> str:
    text = put(text, r'^      version = "(.*)";$', version)
    for name in re.findall(r'^ +name = "(.*)";$', text, flags=re.M):
        text = put(text, rf'^ +name = "{name}";\n +sha256 = "({SUM})";$', sums[f"{name}.tar.gz"])
    return text


def pkgbuild(text: str, version: str, sums: Dict[str, str]) -> str:
    if f"\npkgver={version}\n" not in text:
        text = put(put(text, r"^pkgver=(.*)$", version), r"^pkgrel=(.*)$", "1")
    for arch, name in ARCH.items():
        text = put(text, rf"^sha256sums_{arch}=\('({SUM})'\)$", sums[f"{name}.tar.gz"])
    return text


def srcinfo(text: str) -> str:
    """What `makepkg --printsrcinfo` prints for the PKGBUILD, for which it takes an Arch Linux."""

    def one(name: str) -> str:
        return re.findall(rf"^{name}=[(\"']*(.*?)[)\"']*$", text, flags=re.M)[0]

    version, url = one("pkgver"), one("url")
    lines = [f"pkgbase = {one('pkgname')}", f"\tpkgdesc = {one('pkgdesc')}", f"\tpkgver = {version}", f"\tpkgrel = {one('pkgrel')}", f"\turl = {url}"]
    lines += [f"\tarch = {arch}" for arch in ARCH]
    lines += [f"\t{key} = {word}" for key in ("license", "provides", "conflicts", "options") for word in one(key).replace("'", "").split()]
    for arch, name in ARCH.items():
        file = name.removeprefix("pdfblood-")
        lines += [f"\tsource_{arch} = pdfblood-{version}-{file}.tar.gz::{url}/releases/download/v{version}/{name}.tar.gz"]
        lines += [f"\tsha256sums_{arch} = {one(f'sha256sums_{arch}')}"]
    return "\n".join([*lines, "", f"pkgname = {one('pkgname')}", ""])


def check() -> None:
    nix, arch = FLAKE.read_text(encoding="utf-8"), PKGBUILD.read_text(encoding="utf-8")
    version = re.findall(r'^      version = "(.*)";$', nix, flags=re.M)[0]
    sums = {f"{name}.tar.gz": digest for name, digest in re.findall(rf'name = "(.*)";\n +sha256 = "({SUM})";', nix)}
    if pkgbuild(arch, version, sums) != arch:
        sys.exit("flake.nix and packaging/aur/PKGBUILD name different releases: run scripts/after_release.py VERSION")
    if srcinfo(arch) != SRCINFO.read_text(encoding="utf-8"):
        sys.exit("packaging/aur/.SRCINFO is not that of its PKGBUILD: run scripts/after_release.py VERSION")
    print(f"flake.nix and packaging/aur have version {version}")


def write(version: str) -> None:
    with urllib.request.urlopen(f"{RELEASES}/v{version}/SHA256SUMS", timeout=30) as answer:
        listed = answer.read().decode()
    sums = {name: digest for digest, name in re.findall(rf"^({SUM})  (\S+)$", listed, flags=re.M)}
    changed = {
        FLAKE: flake(FLAKE.read_text(encoding="utf-8"), version, sums),
        PKGBUILD: (package := pkgbuild(PKGBUILD.read_text(encoding="utf-8"), version, sums)),
        SRCINFO: srcinfo(package),
    }
    for path, text in changed.items():
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check()
    elif len(sys.argv) == 2 and re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        write(sys.argv[1])
        check()
    else:
        sys.exit(__doc__)
