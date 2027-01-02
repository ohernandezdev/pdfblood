# Node.js, TypeScript and JavaScript

`npm install pdfblood` gives the command `pdfblood` and a library with types, for Node.js 18 or later, Bun and Deno. It works with `import` and
`require`, and has no dependencies. In browsers, Cloudflare Workers and other edge runtimes the same import gives the same functions
[as WebAssembly](#in-browsers-and-on-the-edge). The types need TypeScript 5.0 or later; `await using` came with 5.2.

```ts
import { open } from 'pdfblood'

const pdf = await open('inbox/invoice.pdf')
const [table] = await pdf.page(1).extractTables()
await pdf.close()

const [, ...rows] = table ?? []
const items = rows.filter(([item]) => item).map(([item, quantity, price]) => ({ item, quantity: Number(quantity), price: Number(price) }))
console.log(JSON.stringify(items.slice(0, 2), null, 1))
```

```text
[
 {
  "item": "1 Super Kite",
  "quantity": 2,
  "price": 20
 },
 {
  "item": "2 Turbo Flyer",
  "quantity": 5,
  "price": 40
 }
]
```

- [Opening](#opening), [pages](#pages) and large files
- [Text, tables and Markdown](#text-tables-and-markdown), [links](#links), [what needs OCR](#what-needs-ocr), [for agents](#for-agents)
- [New files](#new-files): merge, split, rotate, select pages, images
- [Smaller files](#smaller-files), [files with a password](#files-with-a-password)
- [Personal data](#personal-data): find it, and take it out
- [Tags for screen readers](#tags-for-screen-readers)
- [Forms](#forms)
- [HTML to PDF](#html-to-pdf), [pages that need JavaScript](#pages-that-need-javascript), [coming from Puppeteer](#coming-from-puppeteer)
- [Errors and warnings](#errors-and-warnings)
- [On a server](#on-a-server): routes, many files at once
- [Where it runs](#where-it-runs): Next.js, AWS Lambda, Docker, bundles, Electron, Deno
- [In browsers and on the edge](#in-browsers-and-on-the-edge): Cloudflare Workers, Vite, webpack
- [Speed](#speed), beside other packages
- [How it works](#how-it-works)

What each result holds, and how pdfblood decides, is in the [reference](reference.md): the library gives what the command gives, with names such as
`needsOcr` for `needs_ocr`.

## Opening

`open` takes a path, a `file:` URL, a `Buffer`, a `Uint8Array` or an `ArrayBuffer`.

```ts
import { readFile } from 'node:fs/promises'
import { open } from 'pdfblood'

const pdf = await open(await readFile('server-energy.pdf'))
console.log(pdf.pageCount, pdf.encrypted)
await pdf.close()
```

```text
1 false
```

| Option | |
|---|---|
| `pages: [1, 5]` | only these pages, numbered from 1 |
| `password` | for an encrypted file; the command's `PDFBLOOD_PASSWORD` is not looked at |
| `signal` | an `AbortSignal`: stops the work, and what waits for it is rejected with its reason |
| `maxMemory: '512M'` | the most memory that reading this file may take |
| `jobs: 1` | how many threads may read text and Markdown of a long file |
| `strict`, `onWarning` | see [errors and warnings](#errors-and-warnings) |
| `compat: 'pdfplumber'` | what pdfplumber gives, where pdfblood by default gives [something better](reference.md#behaviour-and---compat-pdfplumber) |

All functions below take `password`, `signal`, `maxMemory`, `strict` and `onWarning` too. Call `close()` when you are done, or write
`await using pdf = await open(...)`. A program that forgets it ends all the same.

- `open` copies the bytes that it is given before it returns, so the memory is yours again in the next statement, also without `await`. The other functions read them where they are: leave them as they are
  until the call is over.
- A path is read again when more is asked for. When there is another file by then, that is an error with the code `io_error`, and never a mixture of both.
- A named pipe or a device is read once, up to `maxMemory` and at most 1 GB. A pipe waits until somebody writes, so give a path from a stranger a `signal`.
- A long file, from 8 pages on, is read by up to 3 threads when its text or Markdown is asked for and it is given as a path: that is two to three times as fast and takes 1.6 to 1.7 times the memory.
  `jobs: 1` keeps it to one thread. A file given as bytes, and a named pipe, are always read by one.

## Pages

```ts
import { open } from 'pdfblood'

const pdf = await open('warn-report.pdf')
let words = 0
for await (const page of pdf) {
  words += (await page.extractWords()).length
}
console.log(pdf.pageCount, 'pages,', words, 'words')
```

```text
16 pages, 7240 words
```

A page is only a number until something is asked of it. `for await` goes through a file of any length in order, with one run of the program for each kind
of result, or a few when [others wait](#on-a-server). It reads some 256 KB of results ahead of you and not more, and leaves nothing running when you
`break`, `return` or throw.

```ts
import { open } from 'pdfblood'

const pdf = await open('warn-report.pdf')
const first = pdf.page(1)
const { width, height, rotation } = await first.size()
console.log(width, height, rotation)
console.log(await first.crop([0, 0, width, 50]).extractText())
await pdf.close()
```

```text
792 612 0
WARN Report*
Summary by Received Date
```

`pdf.pages` is an array of all pages, and `Promise.all(pdf.pages.map((page) => page.extractText()))` works: that takes one or two runs of the program.
`crop` takes `[x0, top, x1, bottom]`, in points from the top left corner. One that is not inside the page is refused when text or tables are asked of it.

## Text, tables and Markdown

| Of a page | |
|---|---|
| `extractText({ layout: true })` | the text in reading order; with `layout`, laid out as on the page |
| `extractWords()`, `extractChars()` | with their boxes: `{ text, x0, x1, top, bottom }` |
| `extractTables()` | each a list of rows, each a list of cells; a cell is a string, or `null` where there is none, as under a heading over several columns |
| `extractTable()` | the largest table, or `null` |
| `continuesPage()` | the page before, when the first table goes on from there; nothing is joined for you. An error when the tables of the page cannot be read, and a warning when those of the page before cannot |
| `extractMarkdown()` | headings, paragraphs, lists, tables and links to the web; `pdf.extractMarkdown()` gives the whole file |
| `links()` | where its links and buttons lead, see [links](#links) |

pdfplumber's settings are options here: `extractWords({ xTolerance: 2 })`, `extractTables({ verticalStrategy: 'lines' })`.

```ts
import { open, type Table } from 'pdfblood'

const pdf = await open('warn-report.pdf')
const joined: Table[] = []
for await (const page of pdf) {
  const tables = await page.extractTables()
  if (tables[0] && await page.continuesPage()) joined.at(-1)?.push(...tables.shift() ?? [])
  joined.push(...tables)
}
await pdf.close()
console.log(joined.length, 'tables, the first with', joined[0]?.length, 'rows')
```

```text
2 tables, the first with 634 rows
```

## Links

`page.links()` lists where the links and buttons of a page lead, with the text under them and their boxes; `pdf.links()` has all pages and the
bookmarks. Nothing is opened, and a target is what somebody wrote into the file: look at it before you use it.

```ts
import { open } from 'pdfblood'

const pdf = await open('bert-paper.pdf', { pages: [5, 6] })
for await (const page of pdf) {
  for (const link of await page.links()) if (link.kind === 'web') console.log(link.text, '->', link.target)
}
await pdf.close()
```

```text
https://gluebenchmark.com/faq -> https://gluebenchmark.com/faq
https://gluebenchmark.com/leaderboard -> https://gluebenchmark.com/leaderboard
```

In Markdown, links to the web, mail addresses and telephones are `[text](target)`. `extractMarkdown({ links: 'all' })` adds those to pages of the file, and
`links: 'none'` leaves all out; `read` takes the same option. `emphasis: false` writes bold and italic text without stars, in both. The fields and kinds are in the [reference](reference.md#links), here with names such as `toPage`.

## What needs OCR

pdfblood does no OCR; it says which pages need it. `pdf.inspect()` looks at every page, `page.inspect()` at one, and with `{ look: true }` also
inside the pictures.

```ts
import { open } from 'pdfblood'

for (const name of ['inbox/invoice.pdf', 'inbox/annual-report-scan.pdf']) {
  const pdf = await open(name)
  for (const page of (await pdf.inspect()).pages) {
    console.log(name, page.page, page.kind, page.ocrAreas?.map((area) => area.reason))
  }
  await pdf.close()
}
```

```text
inbox/invoice.pdf 1 text []
inbox/annual-report-scan.pdf 1 scan [ 'unread_picture' ]
```

## For agents

`read` gives a file as Markdown of at most 25,000 bytes: what does not fit is an outline, and `pages` or `find` give the rest. It is the body of a
tool for a language model. Text of the file never looks like a message of pdfblood.

```ts
import { read } from 'pdfblood'

const found = await read('attention-paper.pdf', { find: 'label smoothing', maxBytes: 4000 })
console.log(found.split('\n').slice(0, 2).join('\n'))
```

```text
<!-- attention-paper.pdf, 15 pages -->
<!-- page 8, lines with matches -->
```

## New files

With `output` the file is written and its path comes back; without it the PDF comes back as a `Buffer`. A file that is there already is
replaced only with `overwrite: true`. Pages are a number, a list of numbers, or what the command takes: `'1-3,8-'`, and `'z-1'` for all of them
backwards.

```ts
import { extractImages, merge, open, rotate, selectPages, split } from 'pdfblood'

const both = await merge(['server-energy.pdf', { source: 'warn-report.pdf', pages: '1-2' }])
const turned = await rotate(both, 90, { pages: 1 })
console.log(await selectPages(turned, { keep: [3, 1], output: 'short.pdf' }))
const pdf = await open('short.pdf')
console.log(await Promise.all(pdf.pages.map(async (page) => (await page.size()).rotation)))
await pdf.close()

const parts = await split('attention-paper.pdf', { bookmarks: true, directory: 'chapters' })
console.log(parts[1])

for (const image of await extractImages('attention-paper.pdf', { pages: '1-3' })) {
  if (image.data) console.log(image.format, image.width, image.height, 'on page', image.places[0]?.page, image.data.length === image.bytes)
}
```

```text
short.pdf
[ 0, 90 ]
{
  firstPage: 2,
  lastPage: 5,
  bytes: 396932,
  title: 'Introduction',
  path: 'chapters/attention-paper-02-05.pdf'
}
png 1520 2239 on page 3 true
```

| Function | Options |
|---|---|
| `merge(sources)` | a source with only some of its pages is `{ source, pages }` |
| `rotate(source, 90 \| 180 \| 270)` | `pages` |
| `selectPages(source, { keep })` | these pages, in this order; or `drop`, all but these |
| `split(source)` | one PDF for each page; `every: 4`, `ranges: ['1-3', [4, 9]]` or `bookmarks: true` for other parts |
| `extractImages(source)` | `pages`, `minSize: 100` or `[200, 50]` |
| `attachments(source)` | the [files inside](#archives-electronic-invoices-and-files-inside-a-pdf) |

`split` and `extractImages` take a `directory` instead of `output`, and give a list with the `path` of each file, or its `data`. When a `signal` ends them, the files that
were complete by then stay in the directory; an `output` is there whole or not at all. What is left out of a new file, such as links to pages that are not in it, is said to `onWarning`.

## Smaller files

```ts
import { compress, PdfbloodError } from 'pdfblood'

const small = await compress('attention-paper.pdf', { output: 'small.pdf' })
console.log(small.path, `${Math.round(100 * small.bytes / small.bytesBefore)} %`, small.picturesWithLessDetail)

const { data, picturesWithLessDetail } = await compress('bert-paper.pdf', { for: 'screen' })
console.log(data.subarray(0, 5).toString(), picturesWithLessDetail !== undefined)

try {
  await compress('attention-paper.pdf', { maxSize: '100KB', output: 'tiny.pdf' })
} catch (error) {
  if (error instanceof PdfbloodError) console.log(error.code)
}
```

```text
small.pdf 72 % undefined
%PDF- true
limit_exceeded
```

Without `for` and `maxSize` nothing that is seen or read is lost, and the new file is never larger than the old one. The result says what was done: `bytesBefore` and `bytes`, the same by kind
(`pictures`, `fonts`, `content`, `other`), `notes` on what was left out, and `picturesWithLessDetail` with their number, pixels an inch and JPEG quality. The file is in `path`, or its bytes in `data`.

| Option | |
|---|---|
| `for` | `'screen'` brings pictures to about 150 pixels an inch, `'print'` to 300; print in them keeps the pixels that it needs. `'archive'` changes no picture, takes longer and saves a little more |
| `maxSize` | `'5MB'`, `'800KB'` or bytes: the best pictures with which the file is not larger. When it cannot be had safely, nothing is written and the error says how small the file gets |
| `dryRun` | `true` writes nothing and only tells what would come of it |
| `password` | that of an encrypted file, which the new one keeps |
| `decrypt` | `true` writes an encrypted file without its encryption |
| `breakSignatures` | `true` goes on with a signed file, whose signatures do not hold afterwards; else it is refused |

What makes a file smaller, and what is never touched, is in the [reference](reference.md#compress).

## Files with a password

```ts
import { decrypt, encrypt, open, PasswordError } from 'pdfblood'

const password = 'correct horse battery staple'
console.log(await encrypt('inbox/invoice.pdf', { password, output: 'locked.pdf' }))

await open('locked.pdf').catch((error) => console.log(error instanceof PasswordError, error.message))
const pdf = await open('locked.pdf', { password })
console.log(pdf.encrypted, (await pdf.page(1).extractText()).split('\n')[0])
await pdf.close()

const plain = await decrypt('locked.pdf', { password })
console.log(plain.subarray(0, 5).toString())
```

```text
locked.pdf
true the document needs a password
true Kraxi Systems, Inc.
%PDF-
```

`encrypt` writes AES-256 as PDF 2.0 has it. Without the password the file does not open, in pdfblood either. A password has 1 to 127 bytes of UTF-8 and no line break or other control
character. What is good to know, such as that a password is easy to guess, goes to `onWarning`. A file that needs a password already is refused: `decrypt` it first. Signed files are refused too, unless you say `breakSignatures: true`.

- `allow` is what readers are asked to let people do: `'none'`, `'all'`, or some of `['print', 'copy', 'change', 'notes', 'forms', 'pages']`. **This is a request and no protection**: who can
  open the file can do everything with it.
- `ownerPassword` is a second password, for who may change that. It opens the file as well.
- What encryption hides and what it does not is in the [reference](reference.md#encrypt-decrypt).

**Where the password goes.** These functions, and `compress`, hand it to the program through its standard input: it is not among the arguments or in the environment of the process, where others could see it,
and in no message or error. The memory in which it was sent is overwritten when the call ends; the string is yours, and JavaScript cannot overwrite it. When you give the PDF as
bytes, both go the same way, and nothing of either is written to a disk but the `output`. The functions that read, `merge` and the others above take
`password` too, and hand it over in the environment of the program, which other programs of the same user can read as long as it runs.

**No new file after an error.** When one of these three functions rejects, whatever the reason, there is nothing at `output` that was not there before: also when a `signal` comes at the last
moment, `strict` finds something missing, or your `onWarning` throws. With `overwrite: true` the old file stays when `strict` finds something missing. After a `signal` or an `onWarning` that throws either the old file is there or, when the new one had taken its place, that one, whole:
after an error from `decrypt` this can be the file without its password. A file that somebody else has put there meanwhile is never removed.

## Personal data

```ts
import { redact } from 'pdfblood'

const { path, marks, notFound } = await redact('inbox/invoice.pdf', { texts: ['John Q. Doe', 'Lucy Irwin'], mark: 'label', output: 'clean.pdf' })
console.log(path, marks, notFound)
```

```text
clean.pdf 2 []
```

`redact` writes a new file without what you name: the text itself goes, not only its look. The new file is read again and searched before you get it. **When something may be left in it, the call fails**, with a
`NeedsReviewError`, and nothing is written: neither at `output` nor anywhere else. That is so when a surname still stands alone, for example, since only a person can tell whether it is the same one:

```ts
import { NeedsReviewError, redact } from 'pdfblood'

try {
  await redact('inbox/invoice.pdf', { texts: ['Peter Kraxi'], output: 'clean-2.pdf' })
} catch (error) {
  if (!(error instanceof NeedsReviewError)) throw error
  for (const one of error.look) console.log(one.kind, one.why, 'on page', one.page, one.count)
}
```

```text
error alone on page 1 3
warning words on page 1 2
warning missing on page null 1
```

`look` says at what a person has to look, for each page: the reason (`why`, a word from a [list](reference.md#redact)), the boxes, the numbers of the texts, and which of their `words` still stand there,
`texts[word.text - 1].slice(word.from, word.to)`. What has the `kind` `error` made the call fail; a `warning` is good to know. Name what has to go as well, and call again.

- **For whoever looks**, ask for the file as a draft. `draftOutput: 'drafts/clean-2.pdf'` writes it there, best into a folder of its own, and `draft: true` gives its bytes back as `draft`. Then the call does not
  fail when something may be left: `needsReview` is `true` in the result, which has neither `path` nor `data`, and TypeScript does not let you take these before you have asked.
- **An older file at `output` is yours and stays** when the call fails, also with `overwrite: true`. So take the `path` that the result gives, and a new name for each paper.
- **Texts that are found nowhere** are no failure, since one list can be for many papers. They are a warning, and `notFound` has their numbers, from 1. With a list for one paper add a line:
  `if (notFound.length > 0) throw new Error(`not found: ${notFound}`)`.
- **A result is no promise** that nothing personal is left. `notes` says more, such as on which pages there are pictures, whose text cannot be read.
- Without `output` the new file is in `data`. The error has no bytes, no path and no text of the paper, so it can go into a log, all of it. Another thread gets an error without its own fields, as JavaScript has it;
  `error.cause` has them there, but in Bun.
- The command `pdfblood redact` differs on purpose: it writes the file that needs a look at `-o`, with the status 6, unless `--draft` names another place.

| Option of `redact` | |
|---|---|
| `texts` | names and other texts, in all the [forms](reference.md#redact) in which papers write them |
| `finds` | what `pii` gave for the same file, whole or with only some of its `findings` |
| `areas` | `[{ page: 1, box: [72, 90, 300, 110] }]`: all in a box, in points from the upper left corner, the pixels of pictures too |
| `profile`, `types`, `sure`, `unexplained` | what `pii` would find with them. `unexplained` takes everything of which nothing says that it is harmless, as `--strict` of the command does |
| `underBoxes` | all that lies under something opaque, in files that were blacked out by drawing |
| `everywhere` | also places where a value may mean something else, and longer words that hold a text |
| `mark` | `'black'`, `'label'` for the kind, such as `[SSN]`, or a word of your own |
| `keepLast`, `keepPlaces`, `dryRun` | 1 to 4 letters at the end stay; nothing else on the page moves; nothing is written and you only hear what would go. Whether something would be left is not known then, for that takes the finished file |
| `draftOutput`, `draft` | where a file goes that a person has to look at first; see above |

An option that `redact` or `pii` does not know, and a value of the wrong kind, is a `TypeError`, and nothing is done; so it is with `tag`, `encrypt` and `compress`. All other functions go on, with a warning that names the
option; in 0.8 that will be an error too.

**To find what there is** in a paper, take `pii`:

```ts
import { pii } from 'pdfblood'

const found = await pii('inbox/invoice.pdf')
for (const one of found.findings.slice(1, 3)) console.log(one.type, one.value, 'on page', one.page, one.sure)
```

```text
name J*** Q***. D*** on page 1 medium
address *** C*** L*** S*** B*** on page 1 medium
```

It lists what it takes for personal data, for a person who checks it. It misses things, and takes some for what they are not; its rules are made for papers of the United States in English. `pii` takes `texts`,
`profile`, `types`, `sure`, `unexplained` and `pages`, and with `show: true` gives the values whole. The [reference](reference.md#pii) says what each find holds. What is left of the list after you have gone through it
goes to `redact` as `finds`.

**Where the texts go.** They are handed to the program through its standard input, and stand in no argument, no environment, no message and no error: what is said of one gives its number in your list, from 1. `mark` is an argument, which other users of the computer can see: put no initials into it.

## Tags for screen readers

`tag` puts a structure into a PDF that has none, so that a screen reader finds headings, lists, tables and the order. **It does not make a PDF accessible.** Listen to the new file, and compare it with the original, before you give it to
somebody: a file can be heard worse than before. What it finds, and what it does not, is in the [reference](reference.md#tag).

What a program cannot know it asks, and what it is not certain of it says. While a question is open or a doubt not accepted, **the call fails**, with a `NeedsReviewError`, and nothing is written:

```ts
import { NeedsReviewError, tag } from 'pdfblood'

try {
  await tag('server-energy.pdf', { output: 'tagged.pdf' })
} catch (error) {
  if (!(error instanceof NeedsReviewError)) throw error
  for (const one of error.look) if (one.kind === 'error') console.log(one.why, 'on page', one.page)
}
```

```text
title on page null
merged on page 1
```

Here the file has no title, and a table has cells over several columns, of which a person has to see whether they are read with the right heads. Answer, name what you have looked at, and call again, with the `inputSum` of the error, which says for which file the answers are:

```ts
import { NeedsReviewError, tag } from 'pdfblood'

const error = await tag('server-energy.pdf').catch((error: unknown) => error)
if (!(error instanceof NeedsReviewError)) throw error

// a person sees `error.look`, and answers
const done = await tag('server-energy.pdf', { title: 'Projected energy use of servers', accept: ['merged'], inputSum: error.inputSum, output: 'tagged.pdf' })
console.log(done.path, done.checker, done.tags.tables)
```

```text
tagged.pdf passes 2
```

- **A question about a picture, a field or a note has a `number`**, a page and `boxes` in `look`. `alt: { 1: 'The harbour in 1911', 2: '' }` answers by it; an empty text says that a picture is only decoration. The numbers stay the same as long as the file does. Give `inputSum` back with the
  answers: then none is taken for another file. Without it they go by their numbers, also to other pictures when the file has changed. `dryRun: true` gives the questions and `inputSum` too; it writes nothing and does not fail.
- **`accept` is for doubts that somebody has looked at in this file.** A program that accepts all of them for all files throws away what they are for.
- **A file that a checker refuses comes back all the same**, when that is all: a font is not in the file, for example, and nobody can answer that. **It does not pass PDF/UA.** Then `checker` is `'refused'`, `refused` says what and on which pages, and there is a warning, or a call of `onWarning`. `strict: true` lets it pass too, as nothing is missing. Where PDF/UA has to hold,
  look at `checker`: only `'passes'` is good, and a checker has the last word.
- `draft: true` and `draftOutput` give the file to whoever looks or listens, as with [`redact`](#personal-data): `needsReview` is then `true` in the result. An older file at `output` stays when the call fails or the file is a draft. When something is damaged or missing (`why` is `other` or `untagged`), no answer mends that, and only a draft gives the rest.
- **A file that has tags** is copied, and `copied` says so; when something is wrong with them the call fails. It does so too with answers that say something else than the file, as none is taken: `look` has them as `unused`. `replace: true` takes them out and makes new ones.
- The error has no word of the file in its message, nor in what `console.error(error)`, an error that nobody catches, or `JSON.stringify(error)` print, so it can go into a log. `error.look` can have some: in `name`, `suggestion` and `quotes`. `command` of the error is `'tag'` here and `'redact'` there; `marks` and `notFound` are for `redact`, and 0 and empty here.
- The command `pdfblood tag` differs on purpose: it writes the file with its questions and doubts to `-o`, unless `--draft` names another place, and ends with the status 6, also when only a checker refuses the file.

## Forms

```ts
import { fillForm, readForm } from 'pdfblood'

const { fields } = await readForm('medicare-forms.pdf')
for (const field of fields.slice(8, 11)) console.log(field.name, '|', field.type, '|', field.value, '|', field.label)

const filled = await fillForm('medicare-forms.pdf', { RadioButton6: 'Off', RadioButton7: 'Female', 'City 1': 'Bergen' })
console.log((await readForm(filled)).fields.slice(8, 11).map((field) => field.value))

try {
  await fillForm('medicare-forms.pdf', { City: 'Bergen' })
} catch (error) {
  console.log(String(error))
}
```

```text
RadioButton7 | radio | Off | Female
Street Address 1 | text | null | Street address (or P.O. Box - include apartment number)
City 1 | text | null | City
[ 'Female', null, 'Bergen' ]
UsageError: there is no field "City"; did you mean "City 1" or "City 2" or "City 3"?; nothing was written: a value was not accepted
```

A checkbox takes `true` and `false` too, a list of several values an array. What `readForm` gave, with other values in it, is taken as well.
All values are accepted, or nothing is written and the error names each field whose value was not. A value that was refused is not in it, as it can be something about a person; a letter that no font has is, by itself. `flatten: true` makes the fields part of the page, and
`font: 'font.ttf'`, or its bytes, helps where the fonts of the form do not have a letter. Values never stand among the arguments of a process.

## HTML to PDF

`fromHtml` makes a PDF from a page of HTML and CSS, without a browser: an invoice, a report, a letter.

```ts
import { fromHtml, open } from 'pdfblood'

const escape = (text: string) => text.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`)
const items: [string, number][] = [['Oak shelf <large>', 129.5], ['Brackets', 12]]

const invoice = await fromHtml(`<!doctype html><title>Invoice 17</title>
  <style>
    @page { size: A5; margin: 20mm 15mm; @bottom-right { content: counter(page) " / " counter(pages) } }
    td { border: 1px solid; padding: 4px }
  </style>
  <h1>Invoice 17</h1>
  <table>${items.map(([name, price]) => `<tr><td>${escape(name)}<td>${price.toFixed(2)}`).join('')}</table>`)

const pdf = await open(invoice)
console.log(await pdf.page(1).extractTable())
await pdf.close()
```

```text
[ [ 'Oak shelf <large>', '129.50' ], [ 'Brackets', '12.00' ] ]
```

- A string is the page itself. A file is `fromHtml({ file: 'invoice.html' })`.
- `paper: 'letter'`, `landscape: true` and `margin: '20mm'` win over the `@page` rules of the page.
- `scale: 0.8` prints the content smaller, from 0.1 to 2. `header` and `footer` are pieces of HTML for the top and the foot of every page:
  `footer: '<div style="font-size: 9px; width: 100%; text-align: center"><span class="pageNumber"></span> / <span class="totalPages"></span></div>'`. They stand over the margins, so
  leave room for them with `margin`.
- Media queries see the whole sheet, 794 pixels for A4, as with Puppeteer and Playwright, less a `margin` that you name.
- `tagged: true` writes the structure of the page into the PDF, for screen readers: headings, lists, tables, links and the `alt` of pictures. `pdfUa: true` also keeps to
  PDF/UA-1, the standard that laws on accessibility ask for. A page that lacks what this needs, such as a `<title>`, is refused, and the error says what.
- `pdfA: '3b'` makes a file for archives, `attach` puts files into it, and `invoice` the XML of an electronic invoice: [see below](#archives-electronic-invoices-and-files-inside-a-pdf).
- Pictures, fonts and style sheets are read from the folder of the file and below it. A string has no folder: name one with `base`, and more with
  `allow`. So a page that somebody else wrote reaches none of your files unless you say so.
- What you have as bytes or as text needs no folder: `files: { 'style.css': css, 'images/logo.png': logo }` takes the place of `base`, with the names
  that the page uses.
- Nothing comes from the network. Fetch what the page needs first, and give it as `files`.
- The fonts installed on the computer decide how a page without `@font-face` looks. Servers have few: `fonts: [bytes]` takes the place of those of
  the computer, so that a page looks the same everywhere. The page names them by their families; `fonts: []` leaves the one that is built in.

What CSS is supported is in the [reference](reference.md#from-html).

### Pages that need JavaScript

Scripts do not run. A page that a script would build is blank, and `fromHtml` warns of it. Finish the HTML first, which is what the frameworks do
for servers anyway:

**React**

```tsx
import { renderToStaticMarkup } from 'react-dom/server'
import { fromHtml } from 'pdfblood'

function Invoice({ number, items }: { number: number, items: string[] }) {
  return <html><body><h1>Invoice {number}</h1><ul>{items.map((item) => <li key={item}>{item}</li>)}</ul></body></html>
}

await fromHtml('<!doctype html>' + renderToStaticMarkup(<Invoice number={17} items={['Oak shelf']} />), { output: 'react.pdf' })
```

**Vue**

```ts
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { fromHtml } from 'pdfblood'

const app = createSSRApp({ data: () => ({ items: ['Oak shelf'] }), template: '<h1>Invoice 17</h1><ul><li v-for="item in items">{{ item }}</li></ul>' })
await fromHtml(await renderToString(app), { output: 'vue.pdf' })
```

The styles of a `.vue` file are not in that string: add the style sheet that your build wrote.

**Svelte**, with `css: 'injected'` in the options of the compiler, so that `head` holds the styles

```ts
import { render } from 'svelte/server'
import { fromHtml } from 'pdfblood'
import Invoice from './Invoice.svelte'

const { head, body } = render(Invoice, { props: { items: ['Oak shelf'] } })
await fromHtml(`<!doctype html><head>${head}</head><body>${body}</body>`, { output: 'svelte.pdf' })
```

**Charts** as SVG stay sharp, and their text can be searched. ECharts and Vega write it without a browser:

```ts
import * as echarts from 'echarts'
import { fromHtml } from 'pdfblood'

const chart = echarts.init(null, null, { renderer: 'svg', ssr: true, width: 600, height: 300 })
chart.setOption({ xAxis: { data: ['Jan', 'Feb', 'Mar'] }, yAxis: {}, series: [{ type: 'bar', data: [120, 200, 150] }] })
const svg = chart.renderToSVGString()
chart.dispose() // or its timers keep the process alive

await fromHtml(`<h1>Sales</h1>${svg}`, { output: 'echarts.pdf' })
```

```ts
import * as vega from 'vega'
import { compile } from 'vega-lite'
import { fromHtml } from 'pdfblood'

const { spec } = compile({
  data: { values: [{ month: 'Jan', sales: 120 }, { month: 'Feb', sales: 200 }] },
  mark: 'bar',
  encoding: { x: { field: 'month', type: 'ordinal', sort: null }, y: { field: 'sales', type: 'quantitative' } }
})
const svg = await new vega.View(vega.parse(spec), { renderer: 'none' }).toSVG()
await fromHtml(`<h1>Sales</h1>${svg}`, { output: 'vega.pdf' })
```

D3 needs a document to draw in, and a small one is enough:

```ts
import * as d3 from 'd3'
import { parseHTML } from 'linkedom'
import { fromHtml } from 'pdfblood'

const { document } = parseHTML('<!doctype html><body></body>')
const data = [120, 200, 150]
const height = d3.scaleLinear([0, 200], [0, 100])
d3.select(document.body).append('svg').attr('width', 300).attr('height', 100)
  .selectAll('rect').data(data).join('rect')
  .attr('x', (_, i) => i * 100).attr('y', (d) => 100 - height(d)).attr('width', 90).attr('height', height).attr('fill', 'steelblue')
await fromHtml(document.body.innerHTML, { output: 'd3.pdf' })
```

Chart.js draws only on a canvas, so it gives a picture. Make it twice as large as it is shown:

```ts
import { createCanvas } from '@napi-rs/canvas'
import { Chart, registerables } from 'chart.js'
import { fromHtml } from 'pdfblood'

Chart.register(...registerables)
const canvas = createCanvas(1200, 600)
const chart = new Chart(canvas as unknown as HTMLCanvasElement, {
  type: 'bar',
  data: { labels: ['Jan', 'Feb'], datasets: [{ label: 'Sales', data: [120, 200] }] },
  options: { animation: false, responsive: false, font: { size: 24 } }
})
const picture = canvas.toDataURL('image/png')
chart.destroy()
await fromHtml(`<h1>Sales</h1><img src="${picture}" width="600">`, { output: 'chartjs.pdf' })
```

**Tailwind:** build the style sheet first, `npx @tailwindcss/cli -i in.css -o out.css`, and put it into a `<style>` of the page. The script from
Tailwind's CDN does nothing here.

**What does not work:** pages that load their data in the browser, web components that draw themselves, `<canvas>`, maps, and anything behind
`useEffect` or `onMounted`. When you cannot get at the finished HTML, a browser is the right tool.

### Coming from Puppeteer

There is no browser to start, no page to open and nothing to close: `setContent` and `pdf` are one call.

| Puppeteer | Here |
|---|---|
| `page.setContent(html)`, then `page.pdf()` | `await fromHtml(html)` |
| `page.goto('file:///...')` | `fromHtml({ file })` |
| `page.goto('https://...')` | get the HTML yourself, `await (await fetch(url)).text()`, and its style sheets and pictures; or keep Puppeteer |
| `path: 'a.pdf'` | `output: 'a.pdf'`, and `overwrite: true` for a file that is there |
| `format: 'A4'`; Letter without it | `paper: 'A4'`, which it is without it; `paper: 'letter'` |
| `width`, `height` | `paper: '210mmx297mm'` |
| `landscape: true` | the same |
| `margin: { top, right, bottom, left }`; none without it | `margin: '20mm 15mm 20mm 15mm'`; about a centimetre without it, `margin: '0'` for none |
| `preferCSSPageSize: true` | always so, unless you give `paper` |
| `printBackground: true` | always so |
| `displayHeaderFooter`, `headerTemplate`, `footerTemplate` | `header` and `footer`, with the same classes but `url`; `date` is written as 2027-01-31. Or CSS: `@page { @top-center { content: "Acme" } @bottom-right { content: counter(page) " / " counter(pages) } }` |
| `scale: 0.8` | the same |
| `pageRanges: '1-3'` | `selectPages(pdf, { keep: '1-3' })` |
| `outline: true` | always so: the headings are the bookmarks |
| `timeout: 5000` | `signal: AbortSignal.timeout(5000)` |
| `page.addStyleTag({ content })` | a `<style>` in the page |
| `page.emulateMediaType('screen')` | not there: `@media print` holds |
| `tagged: true`, which it is without it | `tagged: true`; not without it |
| `omitBackground` | not there |
| `page.evaluate`, `waitForSelector`, `click`, `screenshot` | not there: [finish the HTML first](#pages-that-need-javascript) |

## Archives, electronic invoices and files inside a PDF

**For archives.** `fromHtml(page, { pdfA: '3b' })` makes a PDF/A, which holds all that it needs to look the same later: `'2b'`, `'2u'`, `'2a'`, `'3b'`, `'3u'` or `'3a'`, as the [reference](reference.md#from-html) says. A page that has what this forbids,
such as a character that no font has, is refused with a `PdfbloodError` whose message says what and where. Ask the archive or the office which kind it takes.

**Files go in** with `attach`, a list: `{ file: 'items.csv' }`, or `{ name: 'items.csv', data }` with text or bytes. `type` (`'text/csv'`) is taken from the ending of the name without one, and `relation` says what the file is to the page: `'data'`, `'source'`, `'alternative'`, `'supplement'` or `'unspecified'`.

```ts
import { attachments, fromHtml } from 'pdfblood'

const page = '<!doctype html><html lang=en><title>Orders</title><h1>Orders of May</h1><p>Two shelves, 120.00'
await fromHtml(page, { pdfA: '3b', attach: [{ name: 'orders.csv', data: 'item,amount\nshelf,120.00\n' }], output: 'orders.pdf' })
for (const file of await attachments('orders.pdf')) console.log(file.fileName, file.type, file.bytes, 'bytes')
```

```text
orders.csv text/csv 25 bytes
```

**An electronic invoice** is the page for people and the same invoice as XML for programs, in one PDF, for Factur-X and ZUGFeRD, also with the XRechnung profile. The XML comes from the program that writes your invoices, in the syntax CII; pdfblood does not make it.
`invoice` takes it as a string, as bytes or as `{ file: 'invoice.xml' }`:

```ts
import { attachments, fromHtml, NeedsReviewError } from 'pdfblood'

const xml = `<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
    xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
    xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter>
    <ram:ID>urn:factur-x.eu:1p0:minimum</ram:ID>
  </ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument><ram:ID>17</ram:ID><ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">20270105</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Oak and Sons</ram:Name>
        <ram:PostalTradeAddress><ram:CountryID>FR</ram:CountryID></ram:PostalTradeAddress>
        <ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">FR11123456782</ram:ID></ram:SpecifiedTaxRegistration>
      </ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Ada Lovelace</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery/>
    <ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:TaxBasisTotalAmount>120.00</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">24.00</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>144.00</ram:GrandTotalAmount><ram:DuePayableAmount>144.00</ram:DuePayableAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>`
const page = `<!doctype html><html lang="en"><title>Invoice 17</title><h1>Invoice 17</h1><p>5 January 2027, Oak and Sons, FR11123456782
<table><tr><td>Oak shelf<td>120.00<tr><td>Tax<td>24.00<tr><td>To pay<td>144.00 EUR</table>`

const done = await fromHtml(page, { invoice: xml, output: 'invoice-17.pdf' })
console.log(done.path, done.invoice.profile, done.invoice.rules, 'rules looked at,', done.invoice.broken.length, 'broken')

for (const file of await attachments('invoice-17.pdf')) console.log(file.fileName, file.bytes, 'bytes,', file.invoice)

// somebody has changed the page, and not the XML
try {
  await fromHtml(page.replace('144.00', '141.00'), { invoice: xml, output: 'invoice-18.pdf' })
} catch (error) {
  if (!(error instanceof NeedsReviewError)) throw error
  console.log(error.message.split('. ')[0])
  for (const one of error.look) console.log(one.why, '|', one.text)
}
```

```text
invoice-17.pdf MINIMUM 18 rules looked at, 0 broken
factur-x.xml 1850 bytes, MINIMUM
the page and the XML of the invoice do not agree in 1 place; so there is no new file
differs | the page and the invoice do not agree: the total with tax is 144.00 in the XML, and does not stand on the page
```

- **The result is an object** when there is an `invoice`: the PDF in `data`, or its `path`, and what was found beside it. `invoice` of it has the `profile`, the `number`, `date`, `currency`, `total` and `due` of the XML, how many `rules` were looked at, those that are `broken` (`rule`, `text`, `line`), and
  in `differs` what the XML says and the page does not show.
- **When the page and the XML do not agree, or the XML breaks a rule, the call fails** with a `NeedsReviewError`, and nothing is written; an older file at `output` stays. `look` and `invoice` of the error say what it is. Its message has the names of the rules and no figure of the invoice, and neither has what `console.error(error)`, an error that nobody catches, or `JSON.stringify(error)` print: so it can go into a log. `error.look` and `error.invoice` cannot.
  XML that is no invoice, or of an unknown profile, is a `PdfbloodError`, whose message can name an element or the profile.
- **`draft: true` and `draftOutput`** give the PDF all the same, as with [`redact`](#personal-data), for whoever looks at it: `needsReview` is then `true`, and there is a warning, which has no figure either: `look` of the result has all. What may be right is there with the `kind` `warning`, such as a date that can be read both ways. Words in pictures and drawings are not read, for example, so a page can be right that seems to lack a total.
- **This is no full check.** The standards have more rules, lists of codes and an order of the elements that are not looked at, and nothing that comes back says that an invoice is valid. A validator of the network or the office that takes it has the last word.

**Files come out** with `attachments(source)`: each with its bytes in `data`, its `type`, `relation` and `description`, the `page` that it is pinned to (`null` for the whole document), and the profile under `invoice` when it is one. Nothing is opened or run, and nothing is written to a disk.

- **`name` is what a stranger wrote**, and can be `../../.bashrc`: never make a path of it. `fileName` is a name that every system takes, made of letters, figures, `-`, `_` and `.` of it, without a folder, and another one for each file.
- `attachments(source, { directory: 'files' })` writes them there, under their `fileName`, and gives their `path` in the place of `data`.
- **A small PDF can hold gigabytes**, and without a `directory` they are all in your memory at once. On a server name the most that they may have together: `maxMemory: '200M'`. Else what one PDF may unpack is the limit, some two gigabytes.
- A file that is damaged or missing has `whole: false`, and what can be read of it in `data`, or `null`; there is a warning, and an error with `strict`.

## Errors and warnings

| Error | When |
|---|---|
| `PdfbloodError` | the file is not a PDF, too damaged or too big; `code` says which, `page` where |
| `PasswordError` | it is encrypted, and the password is missing or wrong |
| `UsageError` | a setting, a page number, a box or the value of a field does not fit |
| `OutputExistsError` | there is a file already where the output is to go |
| `PartialError` | something is missing, and you asked for `strict` |
| `NeedsReviewError` | `redact`, `tag` or `fromHtml` with an `invoice` made no file: something may be left in it, is open or in doubt, or does not agree, and a person has to look first. `command` says which of them |

All are `PdfbloodError`. A file that is not there gives the error of Node.js, with the code `ENOENT`; one that goes away after `open` is `io_error`.

A call gives its whole result or an error, never a part as if that were all. After a signal the error is the reason of the signal, and after `close()` one with the
code `closed`, also when the result was nearly there.

What can be read of a damaged file is given, and what is missing is never passed over in silence: it is a warning of the process
(`process.on('warning')`), or yours with `onWarning`. That also gets what is only good to know, with `partial: false`; the program says this after its last
page, so a loop can miss some of it. With `strict: true` something missing is an error. Then too a file named by `output` is there, but for
[`compress`, `encrypt`, `decrypt`](#files-with-a-password), [`redact`](#personal-data), [`tag`](#tags-for-screen-readers) and `fromHtml`; and an older file stays there, which `overwrite` would have replaced.

```ts
import { fromHtml, open, PdfbloodError } from 'pdfblood'

try {
  await open(Buffer.from('this is not a PDF'))
} catch (error) {
  if (error instanceof PdfbloodError) console.log(error.code, '-', error.message)
}

await fromHtml('<h1>Hello</h1><img src="logo.png">', { onWarning: ({ partial, text }) => console.log(partial, '-', text) })
```

```text
invalid_pdf - not a PDF: it has no objects
true - 'logo.png' was not loaded: no such file: the page has no folder; `base` names one (line 1)
```

## On a server

A PDF is the body of a `Response` as it is. With [Hono](https://hono.dev), Next.js and everything else that speaks `Request` and `Response`:

<!-- then:
const is = async (response: Response | Promise<Response>, words: string) => { const got = Buffer.from(await (await response).arrayBuffer()).toString('latin1'); if (!got.startsWith(words)) throw new Error(got.slice(0, 300)) }
await is(app.request('/invoices/17'), '%PDF-')
await is(app.request('/membership', { method: 'POST', body: '{"city":"Bergen"}' }), '%PDF-')
const { readFile } = await import('node:fs/promises')
await is(app.request('/tables', { method: 'POST', body: await readFile('inbox/invoice.pdf') }), '[[["ITEM DESCRIPTION"')
await is(app.request('/tables', { method: 'POST', body: 'x' }), '{"error":"not a PDF')
-->
```ts
import { fillForm, fromHtml, open, PdfbloodError } from 'pdfblood'
import { Hono } from 'hono'

const app = new Hono()
const type = { 'Content-Type': 'application/pdf' }

// an invoice from HTML
app.get('/invoices/:id', async (c) => {
  const pdf = await fromHtml(`<h1>Invoice ${Number(c.req.param('id'))}</h1>`, { signal: c.req.raw.signal })
  return new Response(pdf, { headers: type })
})

// a filled form
app.post('/membership', async (c) => {
  const { city } = await c.req.json<{ city: string }>()
  return new Response(await fillForm('medicare-forms.pdf', { 'City 1': city }, { flatten: true }), { headers: type })
})

// the tables of a file that somebody sends
app.post('/tables', async (c) => {
  try {
    const pdf = await open(await c.req.arrayBuffer(), { signal: AbortSignal.timeout(10_000), maxMemory: '512M' })
    const tables = []
    for await (const page of pdf) tables.push(...await page.extractTables())
    await pdf.close()
    return c.json(tables)
  } catch (error) {
    if (error instanceof PdfbloodError) return c.json({ error: error.message }, 422)
    throw error
  }
})

export default app
```

With Express:

<!-- then:
const server = app.listen(0, '127.0.0.1', async () => {
  const { port } = server.address() as { port: number }
  const response = await fetch(`http://127.0.0.1:${port}/invoices/17`)
  if (response.headers.get('content-type') !== 'application/pdf' || (await response.arrayBuffer()).byteLength < 500) throw new Error('no PDF')
  server.close()
})
-->
```ts
import express from 'express'
import { fromHtml } from 'pdfblood'

const app = express()
app.get('/invoices/:id', async (request, response) => {
  const pdf = await fromHtml(`<h1>Invoice ${Number(request.params.id)}</h1>`)
  response.type('application/pdf').send(pdf)
})
```

**Many at once.** Ask for as much as you like. At most as many programs run at the same time as there are processors, or 2 when there is one; the other calls wait
for their turn, and a `signal` ends the wait too. `setConcurrency(2)` changes the number. Each may read a long file with up to 3 threads: on a server that is busy anyway, `jobs: 1` saves memory and loses little. The memory to plan for is `maxMemory` times that number, and what your own process
holds: the files that you give as bytes, the results, and up to 256 KB for each kind of result in a loop. A program takes about 10 MB for a common file, and up to 2 GB for
a very bad one unless `maxMemory` says less.

In a `for await` loop the program is at work while you are. Of most files it has read everything within milliseconds and is gone. In a long file it waits for you; when
others wait for its place, it ends 20 ms after your last request, and starts again when you go on. So loops may take as long as they like, and may wait for one another.

In a container that may use one processor of a large computer, set the number yourself. For files from strangers, give each call a `signal` with a time limit, limit the
size of the upload, and do not let a queue grow without end.

A folder of files, two at a time:

```ts
import { readdir } from 'node:fs/promises'
import path from 'node:path'
import { open, setConcurrency } from 'pdfblood'

setConcurrency(2)
const names = (await readdir('inbox')).filter((name) => name.endsWith('.pdf')).sort()
const results = await Promise.allSettled(names.map(async (name) => {
  const pdf = await open(path.join('inbox', name))
  try {
    return (await pdf.extractMarkdown()).length
  } finally {
    await pdf.close()
  }
}))
results.forEach((result, i) => console.log(names[i], result.status === 'fulfilled' ? `${result.value} characters` : result.reason.message))
```

```text
annual-report-scan.pdf 1 characters
invoice.pdf 1001 characters
```

## Where it runs

On Linux (any distribution, x86-64 and arm64), macOS 15 on Apple silicon, and Windows on x86-64, wherever a program can be started. npm installs the
program for the computer as a package of its own, `pdfblood-linux-x64` for instance. What packs your code for somewhere else has to take that along.

**Next.js.** Nothing to set for `next dev` and `next start`. With `output: 'standalone'`, and on hosts that pack the server themselves such as Vercel,
name the program in `next.config.mjs`:

<!-- see: scripts/package_test_places.sh -->
```js
export default {
  outputFileTracingIncludes: { '/**': ['./node_modules/pdfblood-*/**'] }
}
```

With pnpm also `pnpm add --save-optional pdfblood-linux-x64`, so that the program stands there. Call pdfblood in route handlers, server actions and
server components. A route with `runtime = 'edge'` gets [WebAssembly](#in-browsers-and-on-the-edge) by itself.

**AWS Lambda.** Works on both processors and with the read-only disk. Install for the processor of the function, whatever computer you are on:

```sh
npm install --os linux --cpu arm64 pdfblood     # or x64
```

Pack `node_modules` with a tool that keeps the executable bit, such as `zip` on Linux and macOS, and give the function 512 MB or more. An API Gateway
wants the PDF as `{ isBase64Encoded: true, body: pdf.toString('base64') }`. Lambda has no fonts: ship yours beside the page.

**Docker.** Any image with Node.js, `node:22-alpine` too, as any user, also with `--read-only --tmpfs /tmp`. Run `npm ci` inside the image, or the
program is that of your computer.

**esbuild and other bundlers.** Leave the package out of the bundle (`--external:pdfblood`) and take `node_modules` along. Or bundle it and copy the program beside the
bundle, where it is found:

```sh
esbuild server.mjs --bundle --platform=node --format=esm --outfile=dist/server.mjs
cp node_modules/pdfblood-linux-x64/pdfblood dist/
```

**Electron.** In the main process. Programs cannot be started from inside the `app.asar`: with electron-builder, set `asarUnpack: '**/pdfblood-*/**'`.

**Jest** with `testEnvironment: 'jsdom'` takes the files for browsers, which it cannot load. Add `testEnvironmentOptions: { customExportConditions: ['node'] }`.

**Bun** works as Node.js does. **Deno** too, with `import { open } from 'npm:pdfblood'` and the permissions
`--allow-run --allow-read --allow-env`, and `--allow-write` where a [temporary folder](#how-it-works) is needed.

**Where no program can be started** there is [WebAssembly](#in-browsers-and-on-the-edge).

| `error.code` | |
|---|---|
| `missing_program` | the package with the program, or in browsers the module, was not installed or not taken along; the message says what to do |
| `cannot_start` | the place does not start programs, or not this one: no executable bit, a disk without programs, a missing permission. `pdfblood/wasm` needs none |

## In browsers and on the edge

`import { open } from 'pdfblood'` gives the same functions there, with the same results, from a WebAssembly module of 9.9 MB, 4.5 MB with gzip. Bundlers choose it by the
conditions `browser`, `workerd` and `edge-light` of the package. `import { open } from 'pdfblood/wasm'` asks for it anywhere, also in Node.js, Bun and Deno, and with `require`.

**Cloudflare Workers.** Nothing to set for `wrangler dev` and `wrangler deploy`, and no `nodejs_compat`:

<!-- see: scripts/package_test_places.sh -->
```ts
import { fromHtml, open } from 'pdfblood'

export default {
  async fetch(request: Request): Promise<Response> {
    if (request.method === 'GET') return new Response(await fromHtml('<h1>Invoice 17</h1>'), { headers: { 'Content-Type': 'application/pdf' } })
    const pdf = await open(await request.arrayBuffer())
    return Response.json(await pdf.page(1).extractTables())
  }
}
```

**Next.js** needs nothing either, in a route with `runtime = 'edge'`, nor do **webpack** and **Vite 8**. The development server of older versions of Vite needs
`optimizeDeps: { exclude: ['pdfblood'] }` in `vite.config.js`. **esbuild** for browsers does not take the module along: copy `pdfblood.wasm` from the folder `wasm` of the package beside the bundle.

What is different there:

- **Bytes in, bytes out.** There are no files: sources, pictures and fonts are given as bytes, results come back as a `Uint8Array`, and a path is a `UsageError`.
  `split`, `extractImages` and `attachments` give the `data` of each part.
- **No `encrypt` and `decrypt`**, and no `compress` or `tag` with a `password`: they are refused with a `PdfbloodError` with the code `unsupported_feature`. `open` and the others take a `password` as everywhere.
- **Fonts are yours to give.** The one that is built in has Latin, Greek and Cyrillic letters. For others, or for the look of your page, give `fonts` to
  `fromHtml`: `fonts: [await (await fetch('/fonts/inter.ttf')).arrayBuffer()]`. Letters that no font has are said to `onWarning`.
  In a Worker the size of the font counts: a line of Japanese was printed with Noto Sans CJK of 19 MB, while Noto Serif CJK of 26 MB ended in `limit_exceeded`. A font of 4 to 10 MB
  leaves room for the page.
- **It works in your thread**, and nothing else does meanwhile; `jobs` changes nothing there. Between two calls, and between every 32 pages of `for await`, others get their turn; only there does a
  `signal` stop it. A warning about many pages comes in as many parts. In a browser, put large files into a Web Worker, which you can also end.
- **Files stay outside the module**, which asks for their bytes as it needs them: to join or turn 100 MB it takes 107 MB of its own, to `compress` them 223, and to `redact` them 277. `open` makes a copy of what you give it, so that you can go
  on using your bytes. `open(await file.arrayBuffer(), { transfer: true })` makes none: it takes the memory over, and your `ArrayBuffer` is empty afterwards.
- **Personal data never leaves the device**: `pii` and `redact` work here as everywhere, and nothing is sent. The new file is searched before you get it here, too.
- **Memory has a limit:** 1 GB in browsers and 2 GB in Node.js. In Workers and on the edge everything together may take 128 MB, and Cloudflare ends a Worker that takes more. So
  the module gets 100 MB there, and less when the file is large, for its bytes count as well. That is enough to read common files of up to 24 MB, to edit those of up to 29 MB, to `compress` 10 MB without `for`
  and 2 MB with `for: 'screen'` (which can take seconds of processor time), to search 6 MB with `pii` and clean 4 MB with `redact`, and to print 100 pages of HTML, one at a time: requests that come at the same moment
  share the 128 MB. `maxMemory` sets another limit.
  A file that needs more ends in a `PdfbloodError` with the code `limit_exceeded`, and the next call works as before. That holds for every fault: the
  instance is thrown away, and a new one takes a millisecond or two. A page with more than 256 boxes inside one another may end so too, as the stack of the place is small.
- **For files from strangers** the program is the better wall: it is a process of its own, which can be stopped at any time.
- **Processor time in Workers:** the first request after a start compiles the module and takes more than the 10 ms that the free plan allows; see [speed](#speed).

## Speed

Each tool in a process that is warm, on one computer with 16 threads; the median of three rounds, in milliseconds, and the most memory that its processes
held.

| Task | pdfblood | Others |
|---|---|---|
| Text of 17 files, 364 pages | **228 ms**, 43 MB; all at once **94 ms**, 106 MB | pdfsheaf 0.1.1: 231 ms, 172 MB; pdf-parse 2.4.5: 1,046 ms, 298 MB; unpdf 3.1.0: 1,571 ms, 330 MB |
| Merge them | **70 ms**, 80 MB | pdfsheaf: 105 ms, 216 MB; pdf-lib 1.17.1: 966 ms, 289 MB |
| Fill three fields of a form | **7 ms**, 24 MB | pdfsheaf: 12 ms, 52 MB; pdf-lib: 68 ms, 86 MB |
| 29 pages of HTML, each to a PDF | **127 ms**, 29 MB | @pdfs/blood-pdf 0.2.13: 20 ms, 32 MB; Puppeteer 26.3.0 with a browser that is open already: 301 ms, 321 MB, and 66 ms to start it |

Measured on 1 January 2027 with pdfblood 0.8.0 on an AMD Ryzen 7 9800X3D. Other programs ran on it at the same time, so the rounds lie apart: from 62 to 104 ms for all files at once.

Starting a program costs two or three milliseconds each time, which shows with many small files. On Windows it costs some 25: there `pdfblood/wasm` took
1 ms for the tables of a one-page file, where `pdfblood` took 57. pdfsheaf and @pdfs/blood-pdf are WebAssembly and run inside your
process: @pdfs/blood-pdf is faster there, and both are smaller to install (3 and 1 MB; pdfblood is 23 MB, 10 of them for WebAssembly; Chromium 261 MB). pdfsheaf gives text and words but no tables or Markdown; @pdfs/blood-pdf only makes PDFs.
`npm/tests/rivals.mjs` repeats this, and says how.

[As WebAssembly](#in-browsers-and-on-the-edge) in Node.js, pdfblood takes 1.8 times as long for the text, 1.6 times as long to merge, and three quarters of the time for the
HTML, since no program is started; its first call takes some 30 ms more. In `workerd`, the engine of Cloudflare Workers, on a busy computer, the first request after a
start took 30 to 80 ms for an invoice from HTML and 15 to 30 ms for the tables of a page, and later ones 4 to 9 ms and 1 to 3 ms.

The import takes 7 ms, and the tables of a one-page file 3 ms after that (`npm/tests/speed.mjs`, measured with 0.3.0).

## How it works

The package holds the pdfblood program and runs it for each file, never through a shell. That costs two or three milliseconds, and what a file does to the program
stays there: memory, time and faults are its own, and your process gets an error. Bytes go through a pipe, and the program is told how many will come: when your process is ended while it sends them, nothing is written,
and an older file at the `output` stays. Only `merge` with several of
them, `fillForm` with bytes, `fromHtml` with what you give as text or bytes beside the page (`files`, `fonts`, `header`, `footer`, `attach`, `invoice`), and `split` and `extractImages` without a `directory` use a private folder for temporary files, which only your user can open. It is gone
when they return, and when your process ends by `process.exit` or an error. When a signal ends it, such as that of Ctrl+C, or a worker thread is terminated, in the middle of such a call, a folder
`pdfblood-...` stays among the temporary files of the system. When your process ends, however it does, the programs that it has started notice it at once, end too, and take away what they were writing. [In browsers and on the edge](#in-browsers-and-on-the-edge) the same code runs as WebAssembly, inside your process.

`findProgram()` gives the path of the program, and the environment variable `PDFBLOOD_BINARY` names another one to use.
