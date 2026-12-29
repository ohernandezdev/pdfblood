// PDFs made on the spot for the tests.

/** @param {(string | Buffer)[]} objects the first is the catalog */
function pdf (objects) {
  const parts = [Buffer.from('%PDF-1.7\n')]
  let length = parts[0].length
  const places = []
  const add = (part) => {
    parts.push(part)
    length += part.length
  }
  objects.forEach((body, i) => {
    places.push(length)
    add(Buffer.concat([Buffer.from(`${i + 1} 0 obj\n`), Buffer.from(body), Buffer.from('\nendobj\n')]))
  })
  const start = length
  add(Buffer.from(`xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${places.map((p) => `${String(p).padStart(10, '0')} 00000 n \n`).join('')}` +
    `trailer\n<</Size ${objects.length + 1}/Root 1 0 R>>\nstartxref\n${start}\n%%EOF\n`))
  return Buffer.concat(parts)
}

export const line = (n) => `page ${n} of the file`

/** `count` pages of one line; the compressed content of page `damaged` breaks off. */
export function manyPages (count, damaged = 0) {
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', '', '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
  const kids = []
  for (let n = 1; n <= count; n++) {
    kids.push(`${objects.length + 1} 0 R`)
    objects.push(`<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents ${objects.length + 2} 0 R>>`)
    const content = `BT /F1 12 Tf 72 700 Td (${line(n)}) Tj ET`
    objects.push(n === damaged ? '<</Length 4/Filter/FlateDecode>>stream\nxxxx\nendstream' : `<</Length ${content.length}>>stream\n${content}\nendstream`)
  }
  objects[1] = `<</Type/Pages/Count ${count}/Kids[${kids.join(' ')}]>>`
  return pdf(objects)
}

/** Two pages: links to an address, to the second page, to nowhere, and one that starts a program and has nothing under it; and two bookmarks. */
export function links () {
  const link = (box, action) => `<</Type/Annot/Subtype/Link/Rect[${box}]/A<<${action}>>>>`
  const content = 'BT /F1 12 Tf 20 270 Td (See the report) Tj 0 -40 Td (next) Tj 0 -40 Td (dead) Tj ET'
  return pdf([
    '<</Type/Catalog/Pages 2 0 R/Outlines 11 0 R>>',
    '<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2/MediaBox[0 0 200 300]/Resources<</Font<</F1 5 0 R>>>>>>',
    '<</Type/Page/Parent 2 0 R/Contents 6 0 R/Annots[7 0 R 8 0 R 9 0 R 10 0 R]>>',
    '<</Type/Page/Parent 2 0 R>>',
    '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>',
    `<</Length ${content.length}>>stream\n${content}\nendstream`,
    link('65 266 98 282', '/S/URI/URI(https://example.com/a_b)'),
    link('18 226 45 242', '/S/GoTo/D[4 0 R/XYZ 10 250 0]'),
    link('18 186 45 202', '/S/GoTo/D(missing)'),
    link('100 10 150 20', '/S/Launch/F(setup.exe)'),
    '<</Type/Outlines/First 12 0 R/Last 12 0 R/Count 2>>',
    '<</Title(One)/Parent 11 0 R/Dest[4 0 R/Fit]/First 13 0 R/Last 13 0 R/Count 1>>',
    '<</Title(Below)/Parent 12 0 R/A<</S/URI/URI(https://example.com/below)>>>>'
  ])
}

/** A form with a text field, a checkbox, a list of several values, and a field that cannot be written. */
export function form () {
  const widget = (body, box) => `<</Type/Annot/Subtype/Widget/P 3 0 R/F 4/Rect[${box}]${body}>>`
  return pdf([
    '<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R 5 0 R 6 0 R 7 0 R]/DA(/Helv 0 Tf 0 g)/DR<</Font<</Helv 8 0 R>>>>>>>>',
    '<</Type/Pages/Kids[3 0 R]/Count 1>>',
    '<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 300]/Annots[4 0 R 5 0 R 6 0 R 7 0 R]>>',
    widget('/FT/Tx/T(name)/TU(Your name)/MaxLen 20', '10 270 150 290'),
    widget('/FT/Btn/T(agree)/AS/Off/AP<</N<</On 9 0 R>>>>', '10 110 20 120'),
    widget('/FT/Ch/Ff 2097152/T(days)/Opt[(Mon)(Tue)(Wed)]', '10 30 110 75'),
    widget('/FT/Tx/T(fixed)/Ff 1/V(as it is)', '10 140 110 160'),
    '<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>',
    '<</Type/XObject/Subtype/Form/BBox[0 0 10 10]/Length 14>>stream\n0 0 10 10 re f\nendstream'
  ])
}

/** Two pages, of which the search for tables refuses number `bad`. */
export function tooManyRules (bad) {
  const stream = (s) => `<</Length ${s.length}>>stream\n${s}\nendstream`
  const page = (n) => `<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]/Contents ${n === bad ? 5 : 6} 0 R>>`
  return pdf(['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Count 2/Kids[3 0 R 4 0 R]>>', page(1), page(2), stream('0 0 1 1 re S '.repeat(4e6)), stream('BT ET')])
}
