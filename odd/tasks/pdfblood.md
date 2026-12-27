# pdfblood: engine and pipelines

Goal: one native Linux x86-64 command that inspects PDFs and extracts text, words and tables, written from a behaviour
specification and public standards only.

Acceptance: pdfplumber 0.11.11 parity under `--compat pdfplumber`; every default difference falls under a named rule;
all case PDFs pass; damaged and mutated input never crashes; speed and memory measured; `scripts/check.sh` passes from a
clean clone.

## State
- [x] data tables (scripts/gen_data.py, src/data/)
- [x] objects, filters, encryption
- [x] text and words
- [x] tables
- [x] inspect and markdown
- [x] pipelines (several files, --jobs, --jsonl, directories, standard input)
- [x] robustness (hostile inputs), measurements, README, setup and check scripts

`scripts/setup.sh` and `scripts/check.sh` pass from a clean clone.

Parity with `--compat pdfplumber` on the local corpus (pages with content, identical): text 5900/5932, words 5901/5933,
tables 2041/2042, tables by words 4067/4096. Public test files: all identical.

Speed, one job, 40 largest local files: with `--compat pdfplumber` no slower and smaller than the previous binary;
default `tables` the same, `text` about 18 % and `words` about 13 % slower (the extra rules).

## Next
- Review the README.
- Open: page-level parallelism, settings parity (`tools/settings_parity.py`) and crop parity not measured.
