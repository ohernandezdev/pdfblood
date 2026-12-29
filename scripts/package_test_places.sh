#!/usr/bin/env bash
# Tries the npm packages that scripts/package.sh made in the places that docs/node.md names, each as it says there. Linux on x86-64.
#
#   scripts/package_test_places.sh [bundles|jest|next|workers|browser|deno|electron|alpine|lambda]...       all of them without a name, side by side
#
# CHROMIUM names a headless Chromium: without it, what was bundled for browsers is only built.
# Needs Docker for the last two, and for Lambda on arm64 its emulation (qemu). Packages and images come from the network. The images
# stay; the containers and the folder it works in are removed.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
[ $# -gt 0 ] || set -- bundles jest next workers browser deno electron alpine lambda
version=$(python3 -I scripts/package_files.py versions)
# the packages are tested with their own program
unset PDFBLOOD_BINARY
work=$(mktemp -d "${TMPDIR:-/tmp}/pdfblood-places.XXXXXX")
# free ports: for the registry, two of Next.js, one of Workers, one for browsers and two of Lambda
read -r port next1 next2 workers browser lambda1 lambda2 < <(python3 -c '
import socket
held = [socket.create_server(("127.0.0.1", 0)) for _ in range(7)]
print(*(s.getsockname()[1] for s in held))')
python3 -I scripts/package_server.py build/release "$port" > /dev/null 2>&1 &
server=$!
cleanup() {
  kill "$server" 2> /dev/null || true
  if command -v docker > /dev/null; then docker ps -aq --filter "label=pdfblood-places=$port" | xargs -r docker rm -f > /dev/null; fi
  rm -rf "$work"
}
trap cleanup EXIT
export NEXT_TELEMETRY_DISABLED=1 npm_config_audit=false npm_config_fund=false npm_config_loglevel=error npm_config_update_notifier=false
tar=("$root/build/release/npm/pdfblood-$version.tgz" "$root/build/release/npm/pdfblood-linux-x64-$version.tgz")

project() { # FOLDER PACKAGE...
  mkdir -p "$1"
  cd "$1"
  shift
  echo '{"private":true}' > package.json
  npm install --ignore-scripts "$@" "${tar[@]}" > /dev/null
}
is() { # WHAT WANTED GOT
  if [[ $3 == *"$2"* ]]; then echo "ok    $1"; else
    echo "FAIL  $1: $3"
    return 1
  fi
}
use="const pdf = await open(await fromHtml('<h1>Invoice 17</h1>')); console.log(await pdf.page(1).extractText()); await pdf.close()"

try_bundles() {
  project "$work/bundles" esbuild@0.28.2 webpack@5.114.4 webpack-cli@8.0.0
  # esbuild's own program is a package beside it, as ours is
  echo "import { fromHtml, open } from 'pdfblood'; (async () => { $use })()" > server.mjs
  echo "const { fromHtml, open } = require('pdfblood'); (async () => { $use })()" > server.cjs
  local format
  for format in esm cjs; do
    npx esbuild server.mjs --bundle --platform=node --format=$format --log-level=error --outfile="$work/dist-$format/server.${format/esm/mjs}"
    cp node_modules/pdfblood-linux-x64/pdfblood "$work/dist-$format/"
    (cd "$work/dist-$format" && is "esbuild, $format, the program beside the bundle" "Invoice 17" "$(node server.* 2>&1)")
  done
  local kind
  for kind in mjs cjs; do
    npx webpack --mode production --target node --entry ./server.$kind --output-path "$work/webpack-$kind" > webpack.log 2>&1 || { cat webpack.log; return 1; }
    is "webpack for Node.js, $kind, without a warning" "compiled successfully" "$(cat webpack.log)"
    cp node_modules/pdfblood-linux-x64/pdfblood "$work/webpack-$kind/"
    (cd "$work/webpack-$kind" && is "webpack for Node.js, $kind" "Invoice 17" "$(node main.js 2>&1)")
  done
  echo "const { fromHtml, open } = require('pdfblood/wasm'); (async () => { $use })()" > wasm.cjs
  is "WebAssembly with require" "Invoice 17" "$(node wasm.cjs 2>&1)"
  mkdir "$work/dist-alone"
  npx esbuild server.cjs --bundle --platform=node --log-level=error --outfile="$work/dist-alone/server.cjs"
  (cd "$work/dist-alone" && is "esbuild, without the program" "in a bundle: leave pdfblood out of it" "$(node server.cjs 2>&1)")
}

try_jest() {
  project "$work/jest" jest@30 jest-environment-jsdom@30
  echo "test('reads', async () => { const { fromHtml, open } = require('pdfblood'); const pdf = await open(await fromHtml('<h1>Invoice 17</h1>'))
    expect(await pdf.page(1).extractText()).toBe('Invoice 17'); await pdf.close() })" > a.test.js
  is "Jest" "1 passed" "$(npx jest --testEnvironment node 2>&1)"
  # with the setting that the docs have for it
  echo "module.exports = { testEnvironment: 'jsdom', $(grep -o "testEnvironmentOptions: { customExportConditions: \['node'\] }" "$root/docs/node.md") }" > jest.config.js
  is "Jest with jsdom" "1 passed" "$(npx jest 2>&1)"
}

try_next() {
  project "$work/next" next@16.5.3 react@19 react-dom@19 typescript@5 @types/react@19 @types/node@22
  mkdir -p app/pdf app/edge
  echo 'export default function Layout({ children }: { children: React.ReactNode }) { return <html><body>{children}</body></html> }' > app/layout.tsx
  cat > app/pdf/route.ts << 'EOF'
import { fromHtml } from 'pdfblood'
export const dynamic = 'force-dynamic'
export async function GET(request: Request) {
  return new Response(await fromHtml('<h1>Invoice 17</h1>', { signal: request.signal }), { headers: { 'Content-Type': 'application/pdf' } })
}
EOF
  cat > app/edge/route.ts << 'EOF'
import { fromHtml } from 'pdfblood'
export const runtime = 'edge'
export async function GET() { return new Response(await fromHtml('<h1>Invoice 17</h1>').catch(String)) }
EOF
  cp -r "$work/next" "$work/next-webpack"
  # as the docs have it, but with the output that is packed
  sed -n '/^export default {$/,/^}$/{/outputFileTracingIncludes\|^[}e]/p}' "$root/docs/node.md" | sed '/^}$/q' | sed "s/^export default {/&\n  output: 'standalone',/" > next.config.mjs
  grep -q 'outputFileTracingIncludes' next.config.mjs
  npx next build > build.log 2>&1 || { cat build.log; return 1; }
  cp -r .next/standalone "$work/next-alone"
  asks "Next.js, standalone" "$next1" "$work/next-alone" node server.js
  asks "Next.js, next start without settings" "$next2" "$work/next" npx next start
}
asks() { # WHAT PORT FOLDER COMMAND...
  local what=$1 at=http://127.0.0.1:$2 got edge
  (cd "$3" && HOSTNAME=127.0.0.1 PORT=$2 exec timeout 60 "${@:4}" > "$work/log-$2" 2>&1) &
  local process=$!
  curl --silent --retry 20 --retry-connrefused --retry-delay 1 --output /dev/null "$at/edge"
  got=$(curl --silent "$at/pdf" | tr -d '\0' | head -c 5)
  edge=$(curl --silent "$at/edge" | tr -d '\0' | head -c 200)
  kill $process
  is "$what" "%PDF-" "$got$(grep Error: "$work/log-$2" || true)"
  is "$what, an edge route" "%PDF-" "$edge"
}

# starts something with all that it starts, and ends all of it; the page that it serves
serve() { # PORT COMMAND...
  local at=http://127.0.0.1:$1
  setsid "${@:2}" > "$work/log-$1" 2>&1 &
  local group=$!
  curl --silent --max-time 60 --retry 30 --retry-connrefused --retry-delay 1 "$at/" | tr -d '\0' | head -c 300
  kill -- "-$group" 2> /dev/null || true
}

try_workers() {
  project "$work/workers" wrangler@4.177.0
  node node_modules/workerd/install.js > /dev/null
  export WRANGLER_SEND_METRICS=false
  echo "import { fromHtml, open } from 'pdfblood'
    export default { async fetch() { const pdf = await open(await fromHtml('<h1>Invoice 17</h1>')); return new Response(await pdf.page(1).extractText()) } }" > worker.mjs
  echo '{ "name": "x", "main": "worker.mjs", "compatibility_date": "2026-11-01" }' > wrangler.json
  is "Cloudflare Workers, wrangler dev" "Invoice 17" "$(serve "$workers" npx wrangler dev --ip 127.0.0.1 --port "$workers")"
  is "Cloudflare Workers, wrangler deploy --dry-run" "Total Upload" "$(npx wrangler deploy --dry-run --outdir out 2>&1)"
}

try_browser() {
  project "$work/browser" vite@8.4.6 webpack@5.114.4 webpack-cli@8.0.0 esbuild@0.28.2
  echo "import { fromHtml, open } from 'pdfblood'
    ;(async () => { const pdf = await open(await fromHtml('<h1>Invoice 17</h1>')); return await pdf.page(1).extractText() })().catch(String).then((text) => { document.body.textContent = text })" > main.js
  echo '<!doctype html><body><script type="module" src="/main.js"></script>' > index.html
  npx vite build --outDir vite > build.log 2>&1 || { cat build.log; return 1; }
  npx webpack --mode production --entry ./main.js --output-path "$PWD/webpack" > build.log 2>&1 || { cat build.log; return 1; }
  npx esbuild main.js --bundle --format=esm --log-level=error --outfile=esbuild/main.js
  cp node_modules/pdfblood/wasm/pdfblood.wasm esbuild/
  cp index.html esbuild/
  echo '<!doctype html><body><script src="/main.js"></script>' > webpack/index.html
  [ -n "${CHROMIUM:-}" ] || { echo "--    browsers: Vite, webpack and esbuild pack it; without CHROMIUM it is not run"; return; }
  local one
  for one in vite webpack esbuild; do looks "$one" python3 -I -m http.server --bind 127.0.0.1 --directory "$one" "$browser"; done
  looks "Vite while developing" npx vite --host 127.0.0.1 --port "$browser" --strictPort
  # with the setting that the docs have for it
  npm install vite@7 > /dev/null
  echo "export default { $(grep -o "optimizeDeps: { exclude: \['pdfblood'\] }" "$root/docs/node.md") }" > vite.config.mjs
  looks "Vite 7 while developing" npx vite --host 127.0.0.1 --port "$browser" --strictPort
}
looks() { # WHAT COMMAND...
  setsid "${@:2}" > "$work/log-$browser" 2>&1 &
  local group=$! got
  curl --silent --output /dev/null --retry 30 --retry-connrefused --retry-delay 1 "http://127.0.0.1:$browser/"
  got=$(timeout 60 "$CHROMIUM" --headless --no-sandbox --disable-gpu --user-data-dir="$work/profile-$RANDOM" --virtual-time-budget=20000 --dump-dom "http://127.0.0.1:$browser/" 2> /dev/null || true)
  kill -- "-$group"
  wait "$group" 2> /dev/null || true
  is "a browser, $1" "Invoice 17" "$got"
}

try_deno() {
  project "$work/deno"
  (cd "$work" && mkdir deno-tool && cd deno-tool && echo '{"private":true}' > package.json && npm install deno@2.9.10 > /dev/null)
  echo "import { fromHtml, open } from 'npm:pdfblood'; $use" > server.ts
  is "Deno" "Invoice 17" "$("$work/deno-tool/node_modules/.bin/deno" run --no-prompt --allow-run --allow-read --allow-env server.ts 2>&1)"
  is "Deno, without a permission" "cannot be started" "$("$work/deno-tool/node_modules/.bin/deno" run --no-prompt --allow-read --allow-env server.ts 2>&1)"
}

try_electron() {
  project "$work/electron/app"
  echo '{"name":"x","version":"1.0.0","main":"main.mjs"}' > package.json
  echo "import { app } from 'electron'; import { fromHtml, open } from 'pdfblood'
    app.whenReady().then(async () => { $use }).catch((error) => console.log(String(error))).then(() => app.quit())" > main.mjs
  cd ..
  echo '{"private":true}' > package.json
  npm install --ignore-scripts electron@45.8.2 @electron/asar@4 > /dev/null
  node node_modules/electron/install.js > /dev/null
  electron() { timeout 60 node_modules/electron/dist/electron --no-sandbox --headless --ozone-platform=headless --disable-gpu "$1" 2> /dev/null; }
  is "Electron" "Invoice 17" "$(electron app)"
  npx asar pack app packed/app.asar --unpack-dir 'node_modules/pdfblood-*'
  is "Electron, packed with the program outside" "Invoice 17" "$(electron packed/app.asar)"
  npx asar pack app inside/app.asar
  is "Electron, packed with the program inside" "asarUnpack" "$(electron inside/app.asar)"
}

try_alpine() {
  mkdir "$work/alpine"
  cd "$work/alpine"
  echo "import { fromHtml, open } from 'pdfblood'; $use" > server.mjs
  printf '%s\n' 'FROM node:22-alpine' 'WORKDIR /app' "RUN npm install --registry http://127.0.0.1:$port/npm/ pdfblood" 'COPY server.mjs ./' 'USER node' 'CMD ["node", "server.mjs"]' > Dockerfile
  local image
  image=$(docker build --quiet --network host .)
  is "Alpine, a disk that is read-only and no network" "Invoice 17" "$(docker run --rm --label "pdfblood-places=$port" --network none --read-only --tmpfs /tmp --memory 512m "$image" 2>&1)"
  docker rmi --force "$image" > /dev/null
}

try_lambda() {
  mkdir -p "$work/lambda"
  cat > "$work/lambda/index.mjs" << 'EOF'
import { fromHtml, merge, split } from 'pdfblood'
export const handler = async () => {
  const pdf = await fromHtml('<h1>Invoice 17</h1>')
  // with several, a folder for temporary files is needed
  const parts = await split(await merge([pdf, pdf, pdf]))
  return { isBase64Encoded: true, parts: parts.length, on: process.arch, body: pdf.toString('base64') }
}
EOF
  local pair cpu platform at image=public.ecr.aws/lambda/nodejs:22 digest got
  for pair in "x64 amd64 $lambda1" "arm64 arm64 $lambda2"; do
    read -r cpu platform at <<< "$pair"
    [ -f "$root/build/release/npm/pdfblood-linux-$cpu-$version.tgz" ] || { echo "--    Lambda, $cpu: its program was not packed"; continue; }
    cp -r "$work/lambda" "$work/lambda-$cpu"
    cd "$work/lambda-$cpu"
    echo '{"private":true}' > package.json
    npm install --registry "http://127.0.0.1:$port/npm/" --os linux --cpu "$cpu" pdfblood > /dev/null
    is "Lambda, $cpu: only its own program" "pdfblood pdfblood-linux-$cpu" "$(echo $(ls node_modules))"
    # by digest: a tag holds one processor at a time on this computer
    digest=$(docker manifest inspect "$image" | python3 -c 'import json, sys; print(*(m["digest"] for m in json.load(sys.stdin)["manifests"] if m["platform"]["architecture"] == sys.argv[1]))' "$platform")
    chmod -R a+rX .
    docker run --detach --rm --label "pdfblood-places=$port" --platform "linux/$platform" --read-only --tmpfs /tmp --memory 1g --publish "127.0.0.1:$at:8080" --volume "$PWD:/var/task:ro" "$image@$digest" index.handler > /dev/null
    got=$(curl --silent --retry 20 --retry-all-errors --retry-delay 1 --max-time 60 "http://127.0.0.1:$at/2015-03-31/functions/function/invocations" --data '{}')
    is "Lambda, $cpu" "\"parts\":3,\"on\":\"$cpu\",\"body\":\"JVBERi0" "$got"
  done
}

running=()
for place in "$@"; do
  (set -e; "try_$place") > "$work/out-$place" 2>&1 &
  running+=("$place:$!")
done
failed=0
for one in "${running[@]}"; do
  wait "${one##*:}" || failed=1
  cat "$work/out-${one%%:*}"
done
[ $failed = 0 ] && echo "all places work" || echo "something does not work"
exit $failed
