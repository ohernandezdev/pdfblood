# A PDF from HTML

```sh
pdfblood from-html page.html -o OUT.pdf              # --paper letter, --landscape, --margin 20mm; - reads standard input
```

- Write HTML and CSS for print: `@page { size: A4; margin: 20mm; @bottom-center { content: counter(page) } }`, `break-before: page`,
  tables with `<thead>`, which is repeated on each page. Flex, grid, SVG and `@font-face` work.
- Scripts do not run and nothing comes from the network: put style sheets, pictures and fonts beside the page, or in `data:` addresses.
- Read what standard error says. A `warning` names something that is missing from the PDF (status 6), a `note` something that looks different.
  Then check the result with `pdfblood read OUT.pdf`, and look at it if you can.

Only when it is asked for:

- For the public or an authority: `--tagged` for screen readers, or `--pdf-ua`, which refuses a page without a title, a language or an `alt` and says so.
- For an archive or an office that asks for PDF/A: `--pdf-a 3b`, or the kind that they name. A page that cannot be one is refused, with the reason.
- An electronic invoice (Factur-X, ZUGFeRD, also with the XRechnung profile): `--invoice invoice.xml`, the same invoice as XML in the syntax CII, from the user's own program.
  Do not write that XML from the page yourself. Status 6 says that the page and the XML do not agree, or that a rule is broken: tell the user what. Status 0 does not mean that an office will take it.
