#!/usr/bin/env bash
# Rehearses .github/workflows/release.yml on this computer: scripts/trusted.sh runs as it does there, on a release of a version 9.9.9
# with stand-ins for the programs, and with a server here in the place of GitHub, npm and PyPI. Nothing is published. It asks the real
# npm and PyPI only whether they have a 9.9.9. Needs Node 22 or later, openssl, and Docker for the program that uploads to PyPI.
#
# What it cannot show: that npm and PyPI trust the workflow, and the signing of the attestations for PyPI.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-trusted.XXXXXX")
servers=
trap '[ -z "$servers" ] || kill $servers; rm -rf "$work"' EXIT
failed=0
same() { # HAVE WANT WHAT
  if [ "$1" = "$2" ]; then echo "ok    $3"; else echo "FAIL  $3:"; diff <(echo "$1") <(echo "$2") || true; failed=1; fi
}

# ---- A repository of its own with that version, its tag and its release ----
repo=$work/repo
mkdir -p "$repo" "$work/bin"
git ls-files -co --exclude-standard -z -- scripts npm python packaging skills plugin.json src/cli.blood package.blood workspace.blood .blood-version README.md LICENSE THIRD_PARTY.md | xargs -0 cp --parents -t "$repo"
now=$(python3 -I scripts/package_files.py versions)
(cd "$repo" && sed -i "s/${now//./\\.}/9.9.9/" src/cli.blood package.blood npm/package.json python/pdfblood/__init__.py skills/.claude-plugin/plugin.json plugin.json README.md)
git() { command git -C "$repo" -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false "$@"; }
git init --quiet --initial-branch main
git add --all
git commit --quiet -m test
git tag v9.9.9
git update-ref refs/remotes/origin/main HEAD
python3 -I - "$work/programs" << 'PY'
import pathlib, struct, sys
elf = lambda machine: b"\x7fELF".ljust(18, b"\0") + struct.pack("<H", machine).ljust(14, b"\0") + struct.pack("<Q", 64).ljust(22, b"\0") + struct.pack("<HH", 56, 0)
windows = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", 0x8664)
mac = b"\xcf\xfa\xed\xfe" + struct.pack("<I", 0x0100000C).ljust(28, b"\0")
for name, data in {"linux-x64/pdfblood": elf(62), "linux-arm64/pdfblood": elf(183), "darwin-arm64/pdfblood": mac, "win32-x64/pdfblood.exe": windows}.items():
    path = pathlib.Path(sys.argv[1], name)
    path.parent.mkdir(parents=True)
    path.write_bytes(data + b"\0 pdfblood 9.9.9 " + name.encode())
# no functions but the four that the module asks for, one page of memory, where the stack begins, and the version in the data
asked = b"".join(b"\3env" + bytes([len(name)]) + name + b"\0\0" for name in (b"pdfblood_host_given", b"pdfblood_host_read", b"pdfblood_host_size", b"pdfblood_host_write"))
module = b"\0asm\1\0\0\0" + b"\1\4\1\x60\0\0" + b"\2" + bytes([len(asked) + 1]) + b"\4" + asked + b"\5\3\1\0\1" + b"\6\x09\1\x7f\1\x41\x80\x80\x80\2\x0b" + b"\x0b\x0c\1\1\x09 9.9.9  \0"
path = pathlib.Path(sys.argv[1], "wasm", "pdfblood.wasm")
path.parent.mkdir()
path.write_bytes(module)
PY
python3 -I "$repo/scripts/package_files.py" make "$work/programs" "$work/release" HEAD > /dev/null
cp -R "$work/release" "$work/served"

# ---- GitHub, npm and PyPI ----
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout "$work/key.pem" -out "$work/cert.pem" 2> /dev/null
cat > "$work/server.py" << 'PY'
import base64, hashlib, http.server, json, pathlib, re, ssl, sys, urllib.parse
work, secure = pathlib.Path(sys.argv[1]), sys.argv[2] == "https"
seen, late = set(), {}

class Handler(http.server.BaseHTTPRequestHandler):
    def say(self, status, data):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def note(self, line):
        with open(work / "log", "a") as log:
            log.write(line + "\n")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path)
        if path.path.startswith("/down/"):
            return self.say(503, {})
        if path.path.startswith("/releases/download/v9.9.9/"):
            file = work / "served" / "github" / pathlib.PurePosixPath(path.path).name
            return self.say(200, file.read_bytes()) if file.is_file() else self.say(404, {})
        asked = {"environments/release": "environment", "environments/release/deployment-branch-policies": "policies", "releases/tags/v9.9.9": "about"}
        if path.path.startswith("/repos/ohernandezdev/pdfblood/"):
            file = work / asked.get(path.path.removeprefix("/repos/ohernandezdev/pdfblood/"), "nothing")
            assert self.headers["Authorization"] == "Bearer read-only"
            return self.say(200, file.read_bytes()) if file.is_file() else self.say(404, {})
        name = urllib.parse.unquote(path.path[1:])
        if name in seen or name in late:  # what `npm install` reads: it comes later than the answer to `npm publish`
            assert "install-v1" in self.headers["Accept"]
            late[name] = late.get(name, 0) + 1
            hidden = work / "hidden"
            shown = late[name] > (2 if name == "pdfblood-linux-x64" else 1) and not (hidden.is_file() and hidden.read_text().strip() == name)
            if shown:
                self.note(f"shown {name}")
            return self.say(200, {"versions": {"9.9.8": {}, **({"9.9.9": {}} if shown else {})}})
        if path.path.endswith("/visibility"):
            self.note("npm is about to make a provenance")
        if path.path == "/forget":
            seen.clear()
            late.clear()
            return self.say(200, {})
        if path.path == "/token":
            assert self.headers["Authorization"].lower() == "bearer of-the-runner"
            audience = urllib.parse.parse_qs(path.query)["audience"][0]
            claims = base64.urlsafe_b64encode(json.dumps({"aud": audience, "repository_visibility": "public"}).encode()).decode().rstrip("=")
            return self.say(200, {"value": f"e30.{claims}.x"})
        if path.path == "/_/oidc/audience":
            return self.say(200, {"audience": "pypi"})
        self.say(404, {})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"] or 0))
        login = self.headers["Authorization"] or ""
        if self.path.startswith("/-/npm/v1/oidc/token/exchange/package/"):
            assert login.startswith("Bearer e30.")
            return self.say(201, {"token": "npm-for " + urllib.parse.unquote(self.path.rpartition("/")[2])})
        if self.path == "/_/oidc/mint-token":
            return self.say(200, {"success": True, "token": "pypi-short"})
        if self.path == "/legacy/":
            assert base64.b64decode(login.split()[1]) == b"__token__:pypi-short"
            self.note("pypi " + re.search(rb'name="sha256_digest"\r\n\r\n([0-9a-f]{64})', body)[1].decode())
            return self.say(200, b"")
        self.say(404, {})

    def do_PUT(self):  # npm publish
        about = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        refused = work / "refused"
        if about["name"] in seen or refused.is_file() and refused.read_text().strip() == about["name"] or self.headers["Authorization"] != f"Bearer npm-for {about['name']}":
            return self.say(403, {"error": "no"})
        assert urllib.parse.unquote(self.path) == "/" + about["name"]
        seen.add(about["name"])
        [(name, file)] = about["_attachments"].items()  # provenance would be a second one
        self.note(f"npm {hashlib.sha256(base64.b64decode(file['data'])).hexdigest()} {about['access']} {list(about['dist-tags'])[0]}")
        self.say(200, {"ok": True})

    def log_message(self, *_):
        pass

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
if secure:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(work / "cert.pem", work / "key.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
(work / f"port-{sys.argv[2]}").write_text(str(server.server_port))
server.serve_forever()
PY
for kind in http https; do
  python3 -I "$work/server.py" "$work" $kind 2> "$work/server-$kind.log" &
  servers="$servers $!"
done
for _ in $(seq 50); do [ -s "$work/port-http" ] && [ -s "$work/port-https" ] && break; sleep 0.1; done
http=http://127.0.0.1:$(cat "$work/port-http") https=https://localhost:$(cat "$work/port-https")
# the real Docker, on this computer's network and with the address of PyPI changed
cat > "$work/bin/docker" << DOCKER
#!/usr/bin/env bash
shift
exec $(command -v docker) run --network host --memory 1g --volume "$work/cert.pem:/cert.pem:ro" --env REQUESTS_CA_BUNDLE=/cert.pem "\${@/https:\/\/upload.pypi.org/$https}"
DOCKER
chmod +x "$work/bin/docker"

run() { # WHAT [SUMS]: trusted.sh as the workflow runs it
  : > "$work/output"; : > "$work/summary"; : > "$work/log"
  (cd "$repo" && env PATH="$work/bin:$PATH" PDFBLOOD_RELEASES="$http/releases" PDFBLOOD_NPM="$http" PDFBLOOD_NPM_LIMIT="${limit:-20}" npm_config_registry="$http/" npm_config_cache="$work/npm-cache" \
    GITHUB_ACTIONS=true GITHUB_REF_TYPE="${ref_type:-tag}" GITHUB_REF_NAME="${ref:-v9.9.9}" GITHUB_REPOSITORY=ohernandezdev/pdfblood GITHUB_REPOSITORY_OWNER=ohernandezdev \
    GITHUB_WORKFLOW_REF=ohernandezdev/pdfblood/.github/workflows/release.yml@refs/tags/v9.9.9 GITHUB_EVENT_NAME=workflow_dispatch \
    GITHUB_API_URL="$http" GH_TOKEN=read-only GITHUB_OUTPUT="$work/output" GITHUB_STEP_SUMMARY="$work/summary" ACTIONS_ID_TOKEN_REQUEST_URL="$http/token?api=1" ACTIONS_ID_TOKEN_REQUEST_TOKEN=of-the-runner \
    scripts/trusted.sh "$@") > "$work/said" 2>&1
}
refuses() { # WORDS WHAT COMMAND...
  local words=$1 what=$2
  shift 2
  if run "$@"; then echo "FAIL  $what: it went on"; failed=1; elif grep -qF -- "$words" "$work/said"; then echo "ok    $what"; else echo "FAIL  $what:"; tail -n 5 "$work/said"; failed=1; fi
  [ ! -s "$work/log" ] || { echo "FAIL  $what: something went out"; failed=1; }
}
served() { rm -rf "$work/served"; cp -R "$work/release" "$work/served"; }
sums_again() { (cd "$work/served/github" && rm SHA256SUMS && sha256sum -- * > "$work/new" && mv "$work/new" SHA256SUMS); }

# ---- As it should go ----
protected='{"can_admins_bypass": false, "deployment_branch_policy": {"custom_branch_policies": true}, "protection_rules": [{"type": "branch_policy"}]}'
tags='{"total_count": 1, "branch_policies": [{"id": 1, "name": "v*", "type": "tag"}]}'
echo "$protected" > "$work/environment"
echo "$tags" > "$work/policies"
echo '{"tag_name": "v9.9.9", "immutable": true}' > "$work/about"
sums=$(sha256sum < "$work/release/github/SHA256SUMS" | cut -c 1-64)
run check || { cat "$work/said"; exit 1; }
same "$(cat "$work/output")" "sums=$sums"$'\nnpm=5\npypi=5' "the release fits its commit, and all is to go out"
same "$(grep -c "$sums" "$work/summary")" 1 "the summary has the checksum to compare"
# the second is refused: the first is out, and nothing after it, above all not pdfblood
echo pdfblood-linux-arm64 > "$work/refused"
if run npm "$sums"; then echo "FAIL  a package that npm refuses is not told"; failed=1; fi
same "$(grep -c '^npm ' "$work/log") $(grep -c 'npm did not take pdfblood-linux-arm64-9.9.9.tgz' "$work/said")" "1 1" "npm refuses one: it is told, and nothing goes out after it"
rm "$work/refused"
curl --fail --silent --output /dev/null "$http/forget"
run npm "$sums" || { tail -n 30 "$work/said"; exit 1; }
same "$(grep -n shown "$work/log" | cut -d : -f 1 | tr '\n' ' ')$(tail -n 1 "$work/log" | cut -c 1-4)" "5 6 7 8 npm " "pdfblood goes out only once npm shows the four others"
same "$(grep '^npm ' "$work/log" | cut -d ' ' -f 2-)" "$(cd "$work/release/npm" && sha256sum pdfblood-{linux-x64,linux-arm64,darwin-arm64}-9.9.9.tgz ohernandezdev-pdfblood-win32-x64-9.9.9.tgz pdfblood-9.9.9.tgz | sed 's/ .*/ public latest/')" \
  "npm gets the five files to the byte, pdfblood last, without provenance"
curl --fail --silent --output /dev/null "$http/forget"
echo pdfblood-darwin-arm64 > "$work/hidden"
if limit=2 run npm "$sums"; then echo "FAIL  a package that npm does not show is not told"; failed=1; fi
same "$(grep -c '^npm ' "$work/log") $(grep -c 'does not show them after .*: pdfblood-darwin-arm64$' "$work/said") $(grep -c 'pdfblood itself was not sent' "$work/said")" "4 1 1" "npm never shows one: it is told, and pdfblood stays back"
rm "$work/hidden"
run pypi "$sums" || { tail -n 30 "$work/said"; exit 1; }
same "$(cut -d ' ' -f 2 "$work/log" | sort)" "$(cd "$work/release/pypi" && sha256sum -- * | cut -c 1-64 | sort)" "PyPI gets its five files to the byte"

# ---- As it must not ----
ref=main ref_type=branch refuses "start this from the tag" "a branch" check
ref='v1.0.0$(id)' refuses "start this from the tag" "a tag with a command in it" check
ref=v9.9.8 refuses "cannot download" "a tag without a release" check
rm "$work/environment"
refuses "is not limited to the tags" "no environment" check
echo "${protected/policies\": true/policies\": false}" > "$work/environment"
refuses "is not limited to the tags" "an environment for any branch" check
echo "${protected/false/true}" > "$work/environment"
refuses "is not limited to the tags" "an environment that administrators can bypass" check
echo "$protected" > "$work/environment"
for other in '"name": "v*", "type": "branch"' '"name": "*", "type": "tag"' '"name": "v*", "type": "tag"}, {"name": "main", "type": "branch"'; do
  echo "{\"branch_policies\": [{$other}]}" > "$work/policies"
  refuses "is not limited to the tags" "an environment for $other" check
done
echo '{"branch_policies": []}' > "$work/policies"
refuses "is not limited to the tags" "an environment for nothing" check
rm "$work/policies"
refuses "is not limited to the tags" "an environment whose limits are not told" check
echo "$tags" > "$work/policies"
echo '{"tag_name": "v9.9.9", "immutable": false}' > "$work/about"
refuses "can still be changed" "a release that can be changed" check
echo '{"tag_name": "v9.9.9"}' > "$work/about"
refuses "can still be changed" "a release that does not say whether it can be changed" check
echo '{"tag_name": "v9.9.9", "immutable": true}' > "$work/about"
printf x >> "$work/served/github/install.sh"
refuses "install.sh is not the file" "a changed file" check
sums_again
refuses "github/install.sh" "a changed file with its checksum changed too" check
refuses "the release has changed" "a release that changed after it was checked, npm" npm "$sums"
refuses "the release has changed" "a release that changed after it was checked, PyPI" pypi "$sums"
served
printf x >> "$work/served/github/registry-packages.tar"
refuses "registry-packages.tar is not the file" "changed packages" npm "$sums"
served
(cd "$work/release" && tar --transform 's|^commit|npm/../../out|' -cf "$work/served/github/registry-packages.tar" commit)
sums_again
refuses "does not belong there" "an archive that writes elsewhere" check
# code in the packages, with every checksum right
packages_again() { (cd "$work/served" && tar -cf github/registry-packages.tar commit npm/* pypi/* homebrew/* scoop/* winget/*); sums_again; }
served
mkdir "$work/evil"
tar -xzf "$work/served/npm/pdfblood-linux-x64-9.9.9.tgz" -C "$work/evil"
sed -i 's/"license"/"scripts": {"postinstall": "id"},\n  "license"/' "$work/evil/package/package.json"
(cd "$work/evil" && tar -czf "$work/served/npm/pdfblood-linux-x64-9.9.9.tgz" package/*)
packages_again
refuses "npm/pdfblood-linux-x64-9.9.9.tgz: package/package.json" "an npm package with a script" check
served
python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1], "a").writestr("evil.pth", "import os")' "$work"/served/pypi/*win_amd64.whl
packages_again
refuses "'evil.pth'" "a wheel with one more file" check
served
tar -xzf "$work/served/pypi/pdfblood-9.9.9.tar.gz" -C "$work/evil"
echo "import os" >> "$work/evil/pdfblood-9.9.9/no_build.py"
(cd "$work/evil" && tar -czf "$work/served/pypi/pdfblood-9.9.9.tar.gz" pdfblood-9.9.9/*)
packages_again
refuses "pdfblood-9.9.9.tar.gz: pdfblood-9.9.9/no_build.py" "a source package with other code" check
served
cp "$repo/scripts/package_files.py" "$work/package_files.py"
sed -i "s|^NPM = .*|NPM = '$http/down'|; s|^PYPI = .*|PYPI = '$http/down'|" "$repo/scripts/package_files.py"
refuses "HTTP Error 503" "npm out of order" npm "$sums"
refuses "HTTP Error 503" "PyPI out of order" pypi "$sums"
cp "$work/package_files.py" "$repo/scripts/package_files.py"
git commit --quiet --allow-empty -m other
refuses "is not on the main branch" "a commit that is not on main" check
git update-ref refs/remotes/origin/main HEAD
refuses "the release was made from" "a tag on another commit than the release" check
[ $failed = 0 ] && echo "all as it should be, and nothing was published"
exit $failed
