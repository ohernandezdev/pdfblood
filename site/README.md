# Static site

From the repository root, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory site`
and open http://127.0.0.1:8000/. Serve .mjs as JavaScript and .wasm as
application/wasm. No build step or custom response headers are needed.

Engine files come from pdfblood-0.3 at 1f7135cf6a9ed08f1f2c42ca56665c55791caa9f.
Run scripts/wasm.sh there with the pinned Blood compiler and wasm-ld.
Copy npm/wasm/{browser.mjs,core.mjs,pdfblood.wasm}, LICENSE and THIRD_PARTY.md
into engine/. Keep these five files together.

To check the reader, start with an empty browser cache and watch Network.
No worker, sample or engine should load until a PDF is selected or dropped,
or the sample button is pressed. After the first result, go offline.
Switch formats, drop a non-PDF, then drop a PDF and try the sample again.
Expect a readable error for the non-PDF and local results for both PDFs.

The browser demo limits the input to 64 MiB and the engine to 256 MiB.
Results stay in the page as text. The command examples use the native
pdfblood 0.2.2 executable. The sample print order is the same PDF used
for the Read, Tables, Links and Pictures examples.

The canonical and social URLs use https://ohernandezdev.github.io/pdfblood/.
All page assets, the worker and its engine resolve relative to the site.

## Motion and measurements

The ink shader, animation clock and canvas drawings are local code.
See FONTS.md for the display subset and font licenses. b.svg is the
original mark. mark.svg removes only the background and extra space.

- The race is a replay of the published 364-page benchmark. Each lane
  advances linearly from the navigation start to the measured finish.
  The four speed measurements do not come from the visitor's device.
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
