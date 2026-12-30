# Static site

From the repository root, run `scripts/site.sh`, then
`python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site`,
and open http://127.0.0.1:8000/. Serve .mjs as JavaScript and .wasm as
application/wasm. Use the rules in _headers to test the production CSP.

The engine is the browser export of pdfblood/wasm from pdfblood@0.5.2.
It is compiled code, so it is not kept here: `scripts/site.sh` takes it
from npm, compares it with its checksum and puts it into engine/ with
its licence.

To check the reader, start with an empty browser cache and watch Network.
The offline cache starts on idle. The sample loads with the demo.
JPEG export, HTML proofs and page thumbnails also load the local viewer.
After the first result, go offline.
Switch formats, drop a non-PDF, then drop a PDF and try the sample again.
Expect a readable error for the non-PDF and local results for both PDFs.

The browser demo limits the input to 64 × 2²⁰ bytes and the engine to 256 × 2²⁰ bytes.
Results stay in the page as text. The command examples use the native
pdfblood 0.3.0 executable, those of compress and encrypt 0.4.0, that of redact 0.5.0. The sample print order is the same PDF used
for the Read, Tables, Links and Pictures examples.

The canonical and social URLs use https://pdfblood.com/.
All page assets, the worker and its engine resolve relative to the site.

## Tool pages and publishing

Run `site/deploy.sh --dry-run` with Python 3.10+ and markdown-it-py 3, Node.js and Wrangler on PATH.
This builds the static files, checks the domain, page links, CSP, translations,
sitemap and size limits, then runs Wrangler without uploading. With no flags
it does the same. Only `site/deploy.sh --publish` targets the live Worker.
Set `PDFBLOOD_SITE_ARCHIVE` to a local npm tarball for an offline build.
The checksum is mandatory either way. The Cloudflare asset directory is
`build/site`. Keep the credentials, deployment script and config outside it.

`scripts/site_tools.py` generates both languages, directory, home links,
navigation, tool pages and sitemap. `scripts/site_docs.py` renders the three
Markdown manuals from the same release checkout. Build new tools with
`PDFBLOOD_SITE_PREVIEW=all scripts/site.sh` for local tests. Add a tool to
`CHECKED` only after all engines pass. The deploy script ignores the preview
flag even for dry runs.

The home page, directories and tools install a service worker on idle.
Its version covers the public asset manifest, its contents and headers.
Only fixed URLs from the build are cached. Three viewer assets are cached
when a rendering tool first requests them. A document passed from the home page
travels as a File to the selected same-origin window. No visitor-supplied
path, query or document is saved. An open tab can still work without
persistent storage. Use the root origin on localhost for testing.

The page keeps the trusted worker source and WebAssembly binary as Blobs.
Each WebAssembly task compiles inside a fresh worker. Stop, timeout (30 seconds) and
completion release that worker, module and heap. The module grows on demand
up to the wasm32 address space, with 1 GiB for touch or low-memory devices.
In a 100 MB merge test the WASM heap grew to 601 MB. The complete job
peaked at about 950 MB in Chromium and 1,400 MB in Firefox. WebKit under
a virtual address space limit could reject much smaller inputs.
Limit combined input to 100 MB, or 50 MB on small devices without
a memory hint of at least 4 GiB. Firefox uses 50 MB for Markdown.
WebKit uses 25 MB until Safari can be measured on hardware.
Input size alone cannot predict the cost
of decoding a file. HTML files over 1 MB bypass the editor to avoid layout
on the main thread. Merge takes up to 50 files to keep keyboard reordering
manageable.

Run `python3 scripts/check_site.py` against the built tree. For a live check
serve it at the root on 127.0.0.1 and run `node scripts/check_site.cjs chromium`
(or firefox or webkit). Use playwright-core and its browser builds, qpdf,
pdftoppm and the same pdfblood version as the page. PORT defaults to 8000.
BROWSER_PATH and OUTPUT override the executable and evidence directory.
The test generates the documents and compares offline downloads with native
output. Chromium and Firefox simulate offline at the context level. WebKit
uses a loopback HTTP relay which shuts down completely because protocol
offline mode also blocks local Blob workers. HTML uses the built-in font on both sides. PDF to JPG uses the
bundled PDF.js in an isolated worker. The test compares ink coverage with
pdftoppm across the page, allowing for antialiasing and JPEG quality.
The 1,800 pixel long edge keeps the output canvas below 13 MB. Up to 20
JPGs or 100 page or picture links keep the download list manageable.
The table exporter limits the accumulated text to 8 million code units
and escapes formula prefixes for spreadsheet import. Form controls are
limited to 100 fields with 500 choices in total to bound the DOM.

## Motion and measurements

The ink shader, animation clock and canvas drawings are local code.
See FONTS.md for the display subset and font licenses. b.svg is the
original mark. mark.svg removes only the background and extra space.

- The race is a replay of the published 364-page benchmark. Each lane
  advances linearly from the navigation start to the measured finish.
  The four speed measurements do not come from the visitor's device.
  As in benchmark/render.py, divide the unrounded medians (7.849,
  14.617 and 51.426 seconds) by 0.395 and round the ratios down.
  The clocks display the published times in docs/benchmark.md.
- Tank diameters scale with the square root of peak memory. A tank's
  counter follows the area below the liquid surface.
- The second measure in ../benchmark/quality.json gives 59% and 41%
  on 97 pages. The only possible whole counts rounding to these values
  are 57 and 40. The walls group the successes first.
- Each pair of editing demonstrations starts together, then repeats
  with the same durations multiplied by ten. The labels show the
  original milliseconds in both runs.
- The local demo times opening and extracting Markdown, text and
  tables. File reading, module transfer and first-use compilation can
  affect perceived latency. The timer starts after the file bytes are
  available but before the first call to open. The canvas reconstructs
  the first page from words and decodable pictures after the timer stops.
  Font metrics, vector graphics and complex layouts can differ. The
  animated excerpt is limited in length. Copy uses the full output.

Check both motion preferences and the WebGL fallback. In still mode
the race is already complete and the time table is open. The copy,
file, command and format controls work in either mode.

## Printing

The editor passes plain text to fromHtml in the same worker as the
reader. It never inserts that HTML into the DOM. Only the fonts supplied
by the module and the input are available. The demo accepts 500,000
UTF-16 code units and stops the worker after 30 seconds per request.

The preview renders the bytes of the download. It uses Mozilla PDF.js
under Apache-2.0, also used to draw thumbnails and export JPEGs.
Copy build/pdf.min.mjs, build/pdf.worker.min.mjs and LICENSE unmodified
from pdfjs-dist@6.5.438 into viewer/. Load it with the first demo request
to keep both directions available offline. No external fonts or services.

Change the invoice, try a document with a page break, visit both pages
and download. Read that file in the other direction and compare the text.
An empty input should clear the download. Reset should restore the invoice.

## The press

The animated sheet slows down the layout for the eye. The source lines come
from the same invoice as the editor, and the print is docs/invoice.png.
Keep the row boundaries in press.js in sync when replacing that image.

The replay uses the cold starts in docs/benchmark.md. The invoice clocks
stop at 8, 69 and 280 ms. Ledger page counts interpolate linearly over
118, 3500 and 18200 ms, with final times rounded as in the README.
Peak memory is for the ledger alone. The comparison below the piles is
a separate test of 44 HTML documents against Chromium.

## Local proofs

The merge queue takes touch, pointer and keyboard input. Its position numbers
and controls use the same order as the merge request. The local renderer opens
one PDF at a time and draws only the first page at up to 256 pixels. The
finished stack reuses the visible canvases, capped at six layers to keep a
long queue cheap to animate. The first file always supplies the cover.
The home page stays dark. The directory, tools and manuals use light paper.
Where supported, same-origin view transitions carry the sheet between pages.
Reduced motion skips the transition and shows the finished stack directly.

Size and text proofs use returned bytes and never delay the download.
Only the first 18 lines or
2,400 UTF-8 bytes of Markdown or CSV are shown to keep the live DOM small.

A draft of at most 200,000 HTML characters is reprinted in a short-lived
worker 350 ms after the last edit. This gives rapid typing one print job,
with a 10-second budget and a 256 MB heap. The draft uses only page one.
The actual download uses the complete document. For page controls, files
up to 25 MB and 20 pages can get thumbnails. This leaves room for both
the optional viewer and the full operation on small devices. Numeric ranges
remain available if there is no preview. The renderer returns bitmaps. It
never inserts a PDF or HTML source into the browser as a live document.
