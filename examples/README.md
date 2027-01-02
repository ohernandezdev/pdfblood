# Examples

Ten documents made with pdfblood 0.8.1, each with the HTML and CSS that it was made from, and its command, size and time in `about.json`. The PDFs, and a picture of each page, are on [pdfblood.com/examples](https://pdfblood.com/examples/); run the command in the folder of a document to make its PDF yourself. All names, firms, places and figures are invented, except in the magazine, which tells of a real river. Every command ends with status 0. Two of them say something: `tables --csv`, that figures with a comma stand in quotes, and `redact`, what a person has to look at.

| Document | PDF | Pages | Size | Time |
|---|---|---|---|---|
| [Annual report](annual-report) | [report.pdf](https://pdfblood.com/examples/annual-report/report.pdf) | 12 | 400 KB | 37 ms |
| [Electronic invoice in two languages](invoice) | [invoice.pdf](https://pdfblood.com/examples/invoice/invoice.pdf) | 2 | 38 KB | 9 ms |
| [Catalogue of enamelware](catalogue) | [catalogue.pdf](https://pdfblood.com/examples/catalogue/catalogue.pdf) | 8 | 101 KB | 13 ms |
| [Magazine feature](magazine) | [magazine.pdf](https://pdfblood.com/examples/magazine/magazine.pdf) | 5 | 1.1 MB | 36 ms |
| [Certificate](certificate) | [certificate.pdf](https://pdfblood.com/examples/certificate/certificate.pdf) | 1 | 596 KB | 38 ms |
| [Boarding pass to fold](boarding-pass) | [boarding-pass.pdf](https://pdfblood.com/examples/boarding-pass/boarding-pass.pdf) | 1 | 21 KB | 6 ms |
| [CV of a sound recordist, in Spanish](cv) | [cv.pdf](https://pdfblood.com/examples/cv/cv.pdf) | 2 | 32 KB | 8 ms |
| [Data sheet of a wind sensor](data-sheet) | [data-sheet.pdf](https://pdfblood.com/examples/data-sheet/data-sheet.pdf) | 4 | 54 KB | 11 ms |
| [Quarterly statement, read back](quarterly-statement) | [statement.pdf](https://pdfblood.com/examples/quarterly-statement/statement.pdf) | 1 | 26 KB | 8 ms |
| [Letter, and the same letter redacted](letter) | [letter.pdf](https://pdfblood.com/examples/letter/letter.pdf), [letter-redacted.pdf](https://pdfblood.com/examples/letter/letter-redacted.pdf) | 1 | 13 KB | 5 ms |

Times are the median of nine runs, with the start of the program, on a desktop computer with Linux, an AMD Ryzen 7 9800X3D, on 2 January 2027.

## What each one shows

- **Annual report**: a sea chart to the edge of the cover, charts as SVG, accounts that add up, contents that link, PDF/UA-1. The page numbers in the contents are typed: `target-counter()` is not supported in 0.8.1.
- **Invoice**: German and English side by side, the head of the table again on page 2, and the invoice as XML inside. pdfblood compares the page with the XML and looks at 55 rules of EN 16931; that is no full check. The marks at the yellow edge are true millimetres.
- **Catalogue**: colour to the edge of each page, and every pot an SVG file of its own.
- **Magazine**: text in columns, an initial, a quotation over all columns, and a satellite picture under type. See [its notes](magazine/NOTES.md) for the source of the picture.
- **Certificate**: some 63,000 pieces of curve, text on a circle, PDF/A-2u.
- **Boarding pass**: fold the lower half to the back, then the left half. The bar code is Aztec, drawn as one path.
- **CV**, in Spanish: a grid with a line for each year. Screen readers get the jobs one after the other, newest first. PDF/UA-1.
- **Data sheet**: print it without scaling and lay a ruler on the drawing. The title block at the foot is made of margin boxes. PDF/UA-1.
- **Quarterly statement**: a page that is hard to read for a program. The PDF has no tags, so nothing in it says where a table, a row or a column begins. All 288 figures come out in their row and column.
- **Letter**: `private.txt` lists what has to go. In `letter-redacted.pdf`, which the second command makes, it is no longer there. The word that is left is "Street", in the address of the sender.

## Fonts

All are under the SIL Open Font License 1.1 and come from [Google Fonts](https://fonts.google.com). The WOFF2 files are made from those fonts and hold only Latin letters, figures and signs. The licences are in `fonts`.

| Document | Fonts |
|---|---|
| Annual report | [Newsreader](fonts/newsreader.txt), [Archivo](fonts/archivo.txt) |
| Invoice | [Schibsted Grotesk](fonts/schibsted-grotesk.txt) |
| Catalogue | [Jost](fonts/jost.txt) |
| Magazine | [Gloock](fonts/gloock.txt), [Spectral](fonts/spectral.txt) |
| Certificate | [Cormorant Garamond and Cormorant SC](fonts/cormorant.txt), [Pinyon Script](fonts/pinyon-script.txt) |
| Boarding pass | [B612](fonts/b612.txt) |
| CV | [Hanken Grotesk](fonts/hanken-grotesk.txt), [Martian Mono](fonts/martian-mono.txt) |
| Data sheet | [Barlow Semi Condensed](fonts/barlow.txt) |
| Quarterly statement | [STIX Two Text](fonts/stix-two-text.txt) |
| Letter | [Courier Prime](fonts/courier-prime.txt) |

All drawings are made for these documents.
