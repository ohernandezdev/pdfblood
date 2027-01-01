# Development

Needs the Blood compiler named in `.blood-version` and Clang 16 or later (18 on Linux arm64, Apple Clang 17 on macOS).

```sh
scripts/build.sh          # writes ./pdfblood
scripts/test.sh           # what a pull request has to pass: needs nothing but Python 3, takes a minute or two
scripts/setup.sh          # Python packages for comparison and the public test files (pinned digests)
scripts/check.sh          # types, lints, tests, damaged input, parity with pdfplumber, and the examples in the README: what a release needs
scripts/check.sh --changed    # of that, what the files ask for that differ from origin/main; --plan says which that is, and why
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

`scripts/gen_data.py` rewrites the tables under `pdfdata/src/` from their publishers' files. The tables are a package of their own, `pdfdata`, that may do nothing: no files, no
network, no programs. The two are the workspace that `workspace.blood` names, with the version of the compiler.

## Which command when

| When | Command | Takes |
|---|---|---|
| while you work on one thing | its test, and of that the group: `python3 tools/redact_test.py same_name`, `python3 tools/cli_test.py usage`. A name that is wrong lists those there are | seconds |
| before each commit | `scripts/check.sh --changed` | one to three minutes for one area, six when everything is asked for |
| to see what that would be | `scripts/check.sh --changed --plan` | nothing runs |
| on a branch that stands on another one | `scripts/check.sh --changed OTHER` | |
| a step failed | read `build/check/last/STEP.log`; when it is mended, `scripts/check.sh --only STEP`, and then `--changed` again | |
| before a pull request, without the public test files | `scripts/test.sh` | a minute or two |
| before a release, on its commit, in a clean clone after `scripts/setup.sh` | `scripts/check.sh --full` | six minutes on ten threads with nothing else running |
| and what goes out, once the programs for the Mac and Windows are there (see [releasing.md](releasing.md)) | `scripts/check.sh --packages`, or `--release` for both as one run | |

Only `all 66 checks passed: COMMIT` is a release's answer; the number is that of the table. A choice of steps says `14 of 66 checks passed`, however good it is.

Where time or threads are limited, `scripts/check.sh --full --share NAME --seconds 285 --threads 5` begins only what ends in time. The same call again, also from several terminals at once, goes on with the
rest. Its status is 0 when all is good, 1 when something failed, and 75 while steps are missing.

What you add has to be entered once, and the check fails until it is: a test in `tools/` as a row in `STEPS`, a function of a test among its groups, a source that an area uses in the row of `SOURCES`.

## The check

`tools/check.py` runs the steps of `scripts/check.sh` beside each other, as many as `--threads` and `--memory` allow, each with a folder of its own for what it writes. Two tables in it say all there is to
know: `STEPS` has every step, what it needs and what it takes; `SOURCES` has which of them a changed file asks for. A file that no row names asks for all of them, and so does what every command shares. The
first step compares the second table with the sources, and fails when one uses what another has and the row does not say so.

What a step gave stands in `build/check/last`: its log, and its status with the commit. The verdict is made from those files alone. A step that failed, one without a result and one that ran on other
sources are all failures, and a choice of steps is never called the whole; `tools/check_test.py` tries each of these. `--share NAME` lets several calls work on one run, `--verdict NAME` says what came of it.

## Help and completions

The texts of `--help` are also the table from which `pdfblood completions` makes its scripts. A new option needs a row in the help and, where the row does not say it, a mark in braces behind it: which commands
have the option, and which values it takes. The start of `src/help_table.blood` explains the marks; they are not printed. `tools/completions_test.py` compares help, scripts and parser for every
command and option, and fails when one of them is behind.

## WebAssembly

`src/wasm.blood` is the entry: one function that takes the arguments of a command and the names of its files, and gives back its status, its messages and the names of the new files. A command or an option that its
list `KNOWN_HERE` does not name is refused. The files themselves stay in JavaScript: `src/wasm_host.blood` asks for their bytes piece by piece, and hands over what is written in the same way, so that the module holds
only the document that it works on. The environment and all else are services in Blood, and have a form in memory. The answer stays in the module until `pdfblood_take` copies it to where the caller has made room. The second process, the watch on memory, threads and signals of the program are not in it.

`scripts/wasm.sh` builds the module for size and writes `npm/wasm`. `scripts/wasm_files.py` gives it `env.memory` as an import beside the four functions for files, so that the caller sets the limit, checks that it asks for nothing else, and
puts `npm/lib` into one file for places without `require`. `npm/lib/wasm/run.js` stands where `npm/lib/run.js` starts programs; all else of the library is
the same code. A fault is an exception of JavaScript: the instance is dropped, and the next call gets a new one.

## Windows

`scripts/windows.sh` builds `pdfblood.exe` in `build/windows-x64`, on Linux or macOS, from the libraries that `xwin splat` lays out (the
script says where it looks for them). What differs from system to system is in `src/system.blood`.

The tests run on Windows with Python 3.12 or later, from a copy of the repository with `pdfblood.exe` and `build\probes.exe` in it, each with its `.commit` file. Use an account without administrator rights:

```powershell
# built with: scripts/windows.sh; scripts/windows.sh build/windows-x64/probes.exe pdfblood.probes.main
python -X utf8 tools\windows_all.py            # all of them beside each other, with one answer; --list names them
python -X utf8 tools\windows_all.py redact     # one
python -X utf8 tools\windows_test.py shells    # and of what is particular to Windows one part: paths, patterns, devices, held files, shells, memory
```

Starting a program takes some fifty milliseconds there, and these tests start it thousands of times. `cases.py` and `redact_test.py`, which ask only what comes out, ask one process for all of it instead
(`PDFBLOOD_CALLS=1`, `src/calls.blood`). The others, about the command line, processes, memory, passwords and damaged files, always start `pdfblood.exe`. `hostile.py` and `fuzz.py` run there too, by hand.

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

## Words

A drawn string must not come apart in the words: two glyphs that a page draws one behind the other stand side by side in what is read. After a change to `src/words.blood` compare the build with the last release over
all the files there are; the check fails if a string is torn that was whole.

```sh
blood build pdfblood.stringorder.main -o build/string_order    # once in a checkout of the release, once here
python3 tools/string_order.py OLD/build/string_order build/string_order LIST   # LIST: a file with the path of a PDF on each line
```

## Personal data

`src/pii.blood` names the files of the search for personal data and what each does. New labels go into `src/pii_labels.blood`, words that are no names into
`src/pii_words.blood`; the first names and surnames of `pdfdata/src/person_names.blood` are written by `scripts/gen_name_data.py` from files of the US census. No real person's data goes into tests or messages: every name and number is made up.

```sh
python3 tools/pii_test.py                            # files built for each case, with exact places
python3 tools/pii_make.py --documents 200 --show 20  # made documents: how much is found, type by type, and what is missed; --seed N for others
python3 tools/pii_fuzz.py --cases 3000               # labels, numbers and signs put together by chance
python3 tools/pii_long.py                            # titles, suffixes and labels with a sign, again and again to 100,000 letters, and in tables
blood build pdfblood.piidump.main -o build/pii_dump && build/pii_dump FILE 1   # how page 1 is parted into cells: look here first when a value under a head is missed
blood build pdfblood.probes.main -o build/probes && build/probes trace FILE [hipaa]   # which step of the search added, dropped or lowered each find, which columns were refused and why, and what no rule knows. It prints the values
```

A page is searched twice: by its lines, and by its cells (`src/pii_text.blood`). Most of what is missed in tables is missed because two cells were taken for one, or one for two. A new rule has to hold for papers in
general: count also what it adds in public documents, where next to nothing should be found.

`src/redact.blood` does the same for `redact`. Whatever it writes anew it writes key by key: what is not known does not come along.

```sh
python3 tools/redact_test.py                         # a name in every place that is known, and twins: another name has to give the same bytes
python3 tools/redact_attacks.py                      # the known ways to get a text back from under a mark, and how much a mark tells of who was under it, in bits
python3 tools/redact_fuzz.py --cases 1500            # damaged files; --qpdf PATH checks the results with qpdf too
python3 tools/redact_fuzz.py --far --cases 1500      # whole files with letters, boxes, fields and matrices at immensely far places
python3 tools/redact_fuzz.py --nested --cases 2000   # patterns within patterns and forms, with areas where a tile shows a name
python3 tools/redact_fuzz.py --rows --cases 1500     # registers, invoices and statements: no number of a row may go as a part of a value
blood build pdfblood.probes.main -o build/probes
python3 tools/redact_proof_test.py build/probes --cases 4000                        # a text put into any object at random: the proof has to see it
python3 tools/redact_proof_test.py build/probes --cases 1500 --redact ./pdfblood    # the same before redact: it has to be gone
```

## JPEG 2000 in redact

A picture that loses pixels, or that reaches over its page and loses what nobody sees of it, is unpacked and packed again without loss when it is JPEG 2000: the program reads that format and does not write it. On fifteen scans that reach over their page 4.0 MB became 31.3 MB. A note of `redact` says what it cost. Only where all that is hidden has exactly one colour does the picture stay as it is.

What does not help:

- A crop by the header: the hidden part stays in the data.
- Leaving out tiles: many scans have one, and in the others the tiles at the edge hold visible pixels too.
- Leaving out precincts: none of the fifteen had any of its own.
- Leaving out code-blocks: they have 32 or 64 coefficients a side, which is 64 or 128 pixels at the finest level, and more at the others. The strip beside a page is often narrower than that, so visible pixels would go with it.
- JPEG instead: 15.0 MB at quality 95 and 10.6 MB at 90, and every visible pixel changes a little, which `redact` promises not to do.

What should work, and is not written: fill the hidden part, transform the picture again with the quantisation steps of the file, and code only those blocks anew that the part touches. All others keep their bytes. It needs the forward transforms (5/3 and 9/7), the coder of the blocks, and new packet headers. The size should then stay about the same; nobody has measured it.

## HTML and CSS

```sh
blood build pdfblood.probes.main -o build/probes      # src/probes.blood says what else it has
python3 tools/html_tree_test.py build/probes build/html-tree     # the parser against the tests that browsers use
python3 tools/style_test.py build/probes CHROMIUM PAGE...       # the style of every element beside that in Chromium
python3 tools/html_compare.py pdfblood CHROMIUM PAGE...             # both prints: how far words are apart, and pictures side by side
python3 tools/html_own_test.py                                      # the pages of tests/html and the messages, without a browser
python3 tools/archive_test.py --verapdf verapdf                     # PDF/A, files inside a PDF and invoices; with veraPDF, each file is checked for the kind that it claims
python3 tools/html_fuzz.py --cases 2000                             # hostile pages
blood build pdfblood.probe.main -o build/type_probe
python3 tools/encoding_test.py --indexes build/data-cache --chromium CHROMIUM    # every character of every encoding, and damaged text beside a browser
python3 tools/html_made.py build/probes --cases 20000            # selectors choose the same elements with and without ::before, markers and the like
python3 tools/html_short.py build/probes --cases 100000         # very short ones, where the text ends in the middle of things
```

The names of elements, attributes, properties and words have fixed numbers in `src/html_atoms.blood`, which `scripts/gen_html_data.py` writes.

## PDF/A and electronic invoices

`src/archive.blood` has what PDF/A adds to a file: the profile for sRGB, which is made from the numbers of the standard, the metadata, the files inside, and the limits that a page can break.
What the painter finds against the standard goes into `Painter.lacks` with its page and line, and then nothing is written: no file claims what it does not keep.
`src/edit_claims.blood` sees to the same when `merge`, `pages` and `split` make a new file of such ones.

`src/xml.blood` reads XML, `src/invoice.blood` an invoice with the rules that it is held to, and `src/invoice_page.blood` looks for its figures on the page. A rule goes in when it is published and sure, under its own name.
Try a new one beside the validation files of EN 16931 that the European Commission publishes, on good invoices and on ones made wrong by chance: where only one of the two speaks, look why.

## Layout of HTML

The start of `src/layout_html.blood` names the files of the layout engine and what each does. Two suites check it, both without
a browser and without fonts, as they set text in squares:

```sh
blood build pdfblood.probes.main -o build/probes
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
