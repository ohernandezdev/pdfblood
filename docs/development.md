# Development

Needs the Blood compiler named in `.blood-version` and Clang 16 or later.

```sh
scripts/build.sh          # writes ./pdfblood
scripts/test.sh           # what a pull request has to pass: needs nothing but Python 3, takes a minute or two
scripts/setup.sh          # Python packages for comparison and the public test files (pinned digests)
scripts/check.sh          # types, lints, tests, damaged input, parity with pdfplumber, and the examples in the README
scripts/bench.sh          # speed and peak memory, file by file, against pdfplumber on its own test files
scripts/check_python.sh   # the Python package: types, tests, the examples of docs/python.md; check.sh runs it too
scripts/check_node.sh     # the library of the npm package: types, tests, the examples of docs/node.md; needs Node.js 22. check.sh runs it too
scripts/check_wasm.sh     # builds pdfblood as WebAssembly, and compares its library with that of the program; other places than Node.js are named as arguments. check.sh runs it too
python3 tools/completions_test.py --shells   # presses Tab in bash 5 and 3.2, zsh, fish and PowerShell, each in a container; needs Docker
scripts/package.sh        # everything that is published, in build/release (see the script for what it needs)
scripts/package_test.sh   # installs that in clean containers, in every way; see releasing.md
scripts/package_test_places.sh   # and the npm packages in Next.js, Cloudflare Workers, browsers, AWS Lambda, Alpine, Electron, Deno and bundles
```

The scripts use the compiler in `PDFBLOOD_BLOOD_HOME` when that is set, and put `PDFBLOOD_RUN_PREFIX` (a memory or CPU
limiter) in front of heavy commands.

`scripts/gen_data.py` rewrites the tables under `src/data/` from their publishers' files.

## Help and completions

The texts of `--help` are also the table from which `pdfblood completions` makes its scripts. A new option needs a row in the help and, where the row does not say it, a mark in braces behind it: which commands
have the option, and which values it takes. The start of `src/help_table.blood` explains the marks; they are not printed. `tools/completions_test.py` compares help, scripts and parser for every
command and option, and fails when one of them is behind.

## WebAssembly

`src/wasm.blood` is the entry: one function that takes the arguments and files of a command as bytes, and gives back its status, output, messages and new files. Files, output and
environment are services in Blood, and have a form in memory. The second process, the watch on memory, threads and signals of the program are not in it.

`scripts/wasm.sh` builds the module for size and writes `npm/wasm`. `scripts/wasm_files.py` gives it `env.memory` as its only import, so that the caller sets the limit, and
puts `npm/lib` into one file for places without `require`. `npm/lib/wasm/run.js` stands where `npm/lib/run.js` starts programs; all else of the library is
the same code. A fault is an exception of JavaScript: the instance is dropped, and the next call gets a new one.

## Windows

`scripts/windows.sh` builds `pdfblood.exe` in `build/windows-x64`, on Linux or macOS, from the libraries that `xwin splat` lays out (the
script says where it looks for them). What differs from system to system is in `src/system.blood`.

The tests run on Windows with Python 3.12 or later, from a copy of the repository with `pdfblood.exe` in its root or named by
`PDFBLOOD_BIN`. Use an account without administrator rights:

```powershell
python -X utf8 tools\windows_test.py    # paths, patterns, devices, held files, shells, memory
python -X utf8 tools\cases.py           # likewise cli_test.py, read_test.py, marks_test.py, links_test.py, hostile.py and fuzz.py
```

The unit tests, the parity with pdfplumber and the examples of the README run on Linux and macOS only.

## Numbers and examples in the README

No measured number in the README is typed by hand. They come from two files:

- `benchmark/results.json`: speed, memory and size, written by `benchmark/run.py`;
- `benchmark/quality.json`: the results of the quality test, typed in once from its report; `null` for one that is still to come,
  which is shown as `??`.

`benchmark/render.py` puts them in the README, in [benchmark.md](benchmark.md) and in the chart. To refresh them:

```sh
TARGETS=x64 scripts/package.sh   # the binary that users get
python3 benchmark/run.py         # on a quiet computer; --engines pdfblood measures only ours again, --tasks edit only editing
python3 benchmark/render.py
python3 tools/readme_test.py     # runs every example of the README and compares its output
```

The examples of the README are run by `tools/readme_test.py`, which `scripts/check.sh` calls: if the output changes, the
check fails until the README says what the program prints.

## HTML and CSS

```sh
blood build pdfblood.htmltree.main -o build/html_dump
python3 tools/html_tree_test.py build/html_dump build/html-tree     # the parser against the tests that browsers use
blood build pdfblood.htmlstyle.main -o build/style_dump
python3 tools/style_test.py build/style_dump CHROMIUM PAGE...       # the style of every element beside that in Chromium
python3 tools/html_compare.py pdfblood CHROMIUM PAGE...             # both prints: how far words are apart, and pictures side by side
python3 tools/html_own_test.py                                      # the pages of tests/html and the messages, without a browser
python3 tools/html_fuzz.py --cases 2000                             # hostile pages
blood build pdfblood.probe.main -o build/type_probe
python3 tools/encoding_test.py --indexes build/data-cache --chromium CHROMIUM    # every character of every encoding, and damaged text beside a browser
blood build pdfblood.htmlshort.main -o build/html_short
python3 tools/html_made.py build/style_dump --cases 20000            # selectors choose the same elements with and without ::before, markers and the like
python3 tools/html_short.py build/html_short --cases 100000         # very short ones, where the text ends in the middle of things
```

The names of elements, attributes, properties and words have fixed numbers in `src/html_atoms.blood`, which `scripts/gen_html_data.py` writes.

## Layout of HTML

The start of `src/layout_html.blood` names the files of the layout engine and what each does. Two suites check it, both without
a browser and without fonts, as they set text in squares:

```sh
blood build pdfblood.layoutdump.main -o build/layout_dump
python3 tools/html_net.py --cases 20000    # random pages: text that is seen without page breaks has to be on some page
python3 tools/html_layout.py               # every box and word of the cases in tests/html_layout, as Chromium places them
python3 tools/html_widths.py PLACES.json AHEM.TTF    # 36,400 combinations of content, widths and containers; `--record` first
python3 tools/html_wpt.py WPT              # reference tests of a checkout of the web-platform tests; needs numpy and Pillow
blood build pdfblood.layoutprobe.main -o build/layout_probe
build/layout_probe table 50000             # time and memory of documents made on the spot
```

A new case goes into one of the files of `tests/html_layout`; `tools/html_layout.py --record` asks Chromium for its places. Where
we differ on purpose the reason stands in `KNOWN` in that tool. `tests/html_layout/wpt.txt` lists the web-platform tests, chosen by the
rules in `tools/html_wpt.py --choose`.
