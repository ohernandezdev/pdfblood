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
- [ ] inspect and markdown
- [ ] pipelines (several files, --jobs, --jsonl, directories, standard input)
- [ ] robustness (hostile inputs), measurements, README, setup and check scripts

Parity with `--compat pdfplumber` on the local corpus (pages with content, identical): text 5900/5932, words 5901/5933,
tables 2041/2042, tables by words 4067/4096. The pages behind are listed in the final report.
