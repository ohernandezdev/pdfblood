# Robustness

What pdfblood does with damaged and hostile files, and how that is tested.

Input is treated as hostile: time, memory and recursion are bounded, a limit that leaves content out is reported, and a
file that changes while it is read gives a clean error. Files are read whole, up to 1 GiB. The work a file may take is
counted (512 MiB of content, or 100 times the file if that is more; a character counts as 16 bytes): one that asks for more
is read up to that point and each further page says it was not read. Putting text in the order of reading and looking for
tables have a budget apart (3 million words and shapes, and one more for each byte of the file): beyond it pages are given
line by line, which is said on standard error. The check allows each
hostile input of `tools/hostile.py` 20 seconds of the processor, and more on a computer that a fixed piece of work shows to be slower. Looking into pictures has a budget of its own, so it never costs the file any text: a file whose pictures
use it up has the rest of them judged by their size.

Memory: what is kept of one file is bounded by its size, 128 MB for a small one; the check fails if a hostile input takes
400 MB beyond the file itself. Should that ever not hold, the program has a ceiling of its own: 2 GB (more for files over
340 MB, never over three quarters of the machine's memory), or what `--max-memory` says. The file that reaches it ends
with an error and status 6, what was written of it stands and its JSON is closed, and the other files are read as usual.

The process that reads looks at its own memory every 5 ms, in a thread. Where the program may use one processor only (`docker run --cpuset-cpus 0`, a small server), that thread gets no turn while a page is
read. There the first process, which waits for the output, looks at the other one every 10 ms and ends it when it is above the ceiling twice in a row. It does so on every Linux and macOS computer. A share of the time
on several processors (`docker run --cpus 0.5`) is not the same as one processor: threads take turns there. When reading without `--max-memory`, the first process does not know the size of the file and goes by the
largest, so on one processor the usual ceiling is 4 GB, or three quarters of the machine's memory. On Windows with one processor only the second limit below holds.

The files are read by a second process whose output goes through the first. So a fault of pdfblood that ends it (status
7) costs the file that caused it and no other, and no line is lost or written twice. With `--json` and `--jsonl` a page
is written once it is complete, so the JSON is valid whenever that process ends; the first one holds one page at most.
Standard input and other pipes, which cannot be read twice, are read by themselves. With `--jobs N` the files share one limit: each has a
small part of it, a file that needs more waits for its turn and is then read alone, and at most 16 are worked on at
once. All the hostile inputs together take under 500 MB with 8 or with 16 jobs, and the check fails above 1 GB. On
macOS, whose memory functions give less back to the system, one takes up to 700 MB and all together 1.3 GB, and the
check allows 800 MB and 1.5 GB. On Windows a job object holds the second process: it ends with the first, however that
ends, and has a second limit of twice the ceiling and 256 MB on what it asks for, used or not. The cryptography used to open encrypted files is unaudited.

`tools/fuzz.py` builds PDFs from their objects, damages the objects and writes them out well formed; `tools/mutants.py`
damages bytes of good files and lists every run that loses text without saying so. `fuzz.py --drawn` makes pages crowded
with rules, shades and words, `fuzz.py --numbers` puts numbers of any size into content, matrices, boxes and fonts, and
`fuzz.py --pictures` damages pictures.

The picture decoders are tested sample by sample: `tests/pictures` holds small pictures in every codec beside the samples
they must give, which are the picture that went in or what libjpeg-turbo and OpenJPEG make of the file.
`tools/gen_decoder_cases.py` writes them, and with `--check` compares them with pdfium.

## Redaction

`redact` writes only after it has read its own output again and found nothing of what was removed. The proof has no list of places where a text may hide. It goes through all that is written, whatever it belongs to: every name, string, number and remark,
every stream after its filters, runs of numbers and of strings that spell something together, and the bytes between. It looks for the text as it is, backwards, as hexadecimal figures, in base64 and in UTF-16. What it lets pass, it lets pass by value: a word of the PDF
format, or codes that count up. When something is found the status is 4 and there is no file. Content that cannot be read is left out, not copied, and status 6 says so.

`tools/redact_proof_test.py` puts a text into an object chosen at random, under keys and in kinds of objects that no reader knows too, in all these ways of writing, and fails when the proof does not see it. With `--redact` it does so before `redact`, and fails when the text is still there after it.
`tools/redact_fuzz.py` damages files that say a name in every known place. It fails on a crash, on a
file that is not whole, when the name is still in it, and when a message says it. With `--far` it makes whole files whose
letters, boxes, pictures, patterns, fields, matrices and pages stand immensely far out, are immensely large or next to nothing,
and gives them to `pii` too: a sum that no number holds, or a walk that never ends, fails. Some get an area that reaches far beyond
the page, over a pattern with the name in it. With `--nested` the name stands in patterns within patterns and in forms, and the tool works out by itself
where a tile shows it: under an area it may not be left, and a word that no tile has under the area may not go without a note. With `--rows` it makes registers, invoices, statements and price
lists, in which the end of one row and the number of the next make somebody's birth day: a number that belongs to nobody may not go.

## Making files smaller, and passwords

`compress`, `encrypt` and `decrypt` run in a second process under the same ceiling. What `compress` unpacks for one file is bounded by 8 GB and 400 times the size of
the file, in bytes and samples; beyond that data stays as it was, which is said. A file whose streams lie over each other, so that together they are more than twice as long as the file, is refused. A JPEG picture with anything odd in it, and a stream that is damaged, stay as they are. Two
objects are only written as one after their bytes have been compared, so a file that is made to have equal digests gains nothing by it.

What `encrypt` writes is made of random numbers of the system: the key of the file, the salts, and a key of its own for the first block of each string and stream.
AES runs without tables that are looked up by secret bytes, so that its time does not depend on the key, and keys and passwords are overwritten when they are no longer
needed. As long as a password is held the program writes no core dump, and on Linux other programs of the same user cannot look into its memory. On Windows, which writes such a dump only where somebody has set that up, nothing is done against it. Copies that the compiler or the system
keep in registers and buffers are out of reach, and so is `PDFBLOOD_PASSWORD`, which stays in the environment of the process. How long the hash of a password takes depends on the password, as the standard has it. The cryptography is unaudited.

`tools/lock_test.py` opens what `encrypt` writes with a decryption that was written for the test by the standard alone, and `tests/locked` holds files that six
other programs have locked. `tools/compress_test.py` compares what `compress` writes with what went in, and `tools/compress_fuzz.py` damages files and runs all three commands over them.

## Pages of HTML

`from-html` treats a page, its style sheets, fonts and pictures as hostile too. No script runs and the network is never used. Files
come only from the folder of the page, below it, and from folders that `--allow` names, also when a link leads elsewhere.

The page is made into a PDF by a second process, with a ceiling for its memory as above. When it fails, the first one says so and leaves no file.
What a page can ask for is bounded. Elements are kept 512 deep, as in browsers, and nothing of what is deeper is lost. Selectors get 200 million
tests, about two seconds; then the rest of the rules does not count. Columns more than three deep become one. There are at most 100,000
pages and 100,000 files. What is painted is bounded by the size of the page: 500,000 pieces, and more for a longer one, up to five million.
Only what comes again on every sheet, such as the edges of boxes around a line that is as high as a tower, makes more of a short page; the
rest is left out then. All but the first are said when they happen, and a page that asks for more pages or memory than there is
ends with status 4. So does one that takes more than ten minutes, the last resort against work without an end.

`tools/html_fuzz.py` makes pages of random elements, rules and values, some of them thousands deep, breaks bytes in them, and breaks the fonts and
pictures that they use. It fails on a crash, on more than 1 GB, and on what takes more than 20 seconds. `tools/html_short.py` runs very short pages,
about 3,000 a second, where the text ends in the middle of things, and `tools/html_made.py` random selectors on pages with markers, `::before` and first letters.

Not implemented: rendering, OCR, the structure tree, certificate encryption.

