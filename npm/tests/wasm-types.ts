// What the types of `pdfblood/wasm` promise and refuse, with those of a browser and none of Node.js. Only compiled, never run.
import { attachments, compress, extractImages, fromHtml, merge, open, pii, redact, split, tag } from 'pdfblood/wasm'
import type { Bytes, Table } from 'pdfblood/wasm'

export async function browser (file: File): Promise<void> {
  const pdf = await open(await file.arrayBuffer())
  const tables: Table[] = await pdf.page(1).extractTables()
  const made: Uint8Array = await fromHtml('<p>', { files: { 'a.css': '', 'a.png': new Uint8Array(1) }, fonts: [await file.arrayBuffer()] })
  const body: Bytes = await merge([made, { source: made, pages: 1 }])
  void [new Response(body), new Blob([body]), tables]
  for (const part of await split(made)) part.data.byteLength.toFixed()
  for (const inside of await attachments(made)) inside.data?.byteLength.toFixed()
  void (await fromHtml('<p>', { invoice: '<x/>', pdfA: '3u' })).data.byteLength
  for (const image of await extractImages(made)) image.data?.byteLength.toFixed()
  const small: Bytes = (await compress(made, { for: 'screen' })).data
  const tagged = await tag(await file.arrayBuffer(), { lang: 'en', draft: true })
  void (tagged.needsReview ? tagged.draft : tagged.data)
  const clean = await redact(await file.arrayBuffer(), { texts: ['Jane Roe'] })
  void [small, new Blob([clean.data]), (await pii(made)).findings, await open(await file.arrayBuffer(), { transfer: true })]
  // @ts-expect-error there are no files here
  await open('a.pdf')
  // @ts-expect-error a page has no such setting
  await fromHtml('<p>', { font: [] })
}
