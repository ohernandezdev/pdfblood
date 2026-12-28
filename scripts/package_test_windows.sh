#!/usr/bin/env bash
# Tests what is packed for Windows as far as that goes without Windows: a program that does nothing stands in for pdfblood.exe,
# and install.ps1 runs in PowerShell on Linux with a shell script in its place. Needs clang, lld and Docker.
# What only Windows can show is listed in docs/releasing.md.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(python3 -I scripts/package_files.py versions)
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-windows.XXXXXX")
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
server=
trap '[ -z "$server" ] || kill $server; rm -rf "$work"' EXIT

same() { # HAVE WANT WHAT
  if [ "$1" = "$2" ]; then echo "ok    $3"; else echo "FAIL  $3: $1"; exit 1; fi
}

# ---- The packages, with a real but empty program ----
mkdir -p "$work/native/win32-x64" "$work/native/linux-x64"
echo "__declspec(dllexport) const char version[] = \"pdfblood $version\"; int start(void) { return 0; }" > "$work/stand-in.c"
clang --target=x86_64-pc-windows-msvc -nostdlib -fuse-ld=lld -Wl,-entry:start -Wl,-subsystem:console -o "$work/native/win32-x64/pdfblood.exe" "$work/stand-in.c"
cp npm/native/linux-x64/pdfblood "$work/native/linux-x64/"
python3 -I scripts/package_files.py make "$work/native" "$work/release" HEAD
python3 -I tools/addresses.py "$work"/release/npm/* "$work"/release/pypi/* "$work"/release/github/pdfblood-*

python3 - "$work/release" "$version" << 'PY'
import hashlib, json, pathlib, re, sys, zipfile
release, version = pathlib.Path(sys.argv[1]), sys.argv[2]
archive = release / "github" / "pdfblood-windows-x64.zip"
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
names = zipfile.ZipFile(archive).namelist()
scoop = json.loads((release / "scoop" / "pdfblood.json").read_text())
one = scoop["architecture"]["64bit"]
assert (scoop["version"], one["hash"]) == (version, digest)
assert f"{one['extract_dir']}/{scoop['bin']}" in names, names
installer = (release / "winget" / "ohernandezdev.pdfblood.installer.yaml").read_text()
assert digest in installer
assert re.search(r"RelativeFilePath: (.*)", installer)[1].replace("\\", "/") in names
for file in (release / "winget").iterdir():
    text = file.read_text()
    assert f"PackageVersion: {version}\n" in text and "@" not in text.replace("https://", ""), file
wheel = zipfile.ZipFile(next((release / "pypi").glob("*win_amd64.whl")))
assert f"pdfblood-{version}.data/scripts/pdfblood.exe" in wheel.namelist()
print("ok    the zip, the wheel, and the files for Scoop and winget fit together")
PY

python3 -I scripts/package_server.py "$work/release" "$port" &
server=$!
sleep 0.5
python3 -m venv "$work/venv"
"$work/venv/bin/pip" --disable-pip-version-check --quiet --no-cache-dir download --index-url "http://127.0.0.1:$port/simple/" --platform win_amd64 --only-binary :all: --dest "$work/got" pdfblood
same "$(ls "$work/got")" "pdfblood-$version-py3-none-win_amd64.whl" "pip on Windows takes the wheel"
mkdir "$work/project"
(cd "$work/project" && echo '{"private":true}' > package.json && npm install --silent --cache "$work/npm-cache" --registry "http://127.0.0.1:$port/npm/" --os win32 --cpu x64 pdfblood)
same "$(ls "$work/project/node_modules")" $'pdfblood\npdfblood-win32-x64' "npm on Windows takes the package for it, and no other"

# ---- install.ps1 ----
kill $server
python3 - "$work" "$version" << 'PY'
import hashlib, pathlib, sys, zipfile
work, version = pathlib.Path(sys.argv[1]), sys.argv[2]
folder = work / "release" / "github"
info = zipfile.ZipInfo("pdfblood-windows-x64/pdfblood.exe")
info.create_system, info.external_attr = 3, 0o100755 << 16
with zipfile.ZipFile(folder / "pdfblood-windows-x64.zip", "w") as archive:
    archive.writestr(info, f"#!/bin/sh\necho 'pdfblood {version}'\n")
lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()) if p.name != "SHA256SUMS"]
(folder / "SHA256SUMS").write_text("".join(lines))
PY
cp scripts/package_test_inside.ps1 "$work/"
python3 -I scripts/package_server.py "$work/release" "$port" &
server=$!
sleep 0.5
chmod -R a+rX "$work"
docker run --rm --memory 2g --cpus 2 --network host -e LOCALAPPDATA=/home/local -e PROCESSOR_ARCHITECTURE=AMD64 -v "$work/package_test_inside.ps1:/test.ps1:ro" \
  mcr.microsoft.com/powershell:latest pwsh -NoProfile -File /test.ps1 "http://127.0.0.1:$port" "$version"
