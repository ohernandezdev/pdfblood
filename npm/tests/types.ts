// What the types promise and what they refuse. Only compiled, never run.
import { attachments, compress, decrypt, encrypt, extractImages, fillForm, fromHtml, merge, NeedsReviewError, open, PartialError, PasswordError, PdfbloodError, pii, readForm, redact, rotate, selectPages, split, tag } from 'pdfblood'
import type { Bytes, Message, PDF, Table } from 'pdfblood'

type Same<A, B> = (<T>() => T extends A ? 1 : 2) extends (<T>() => T extends B ? 1 : 2) ? true : false
const is = <T extends true>(): T | void => {}

export async function results (pdf: PDF): Promise<void> {
  is<Same<Awaited<ReturnType<PDF['pages'][number]['extractTables']>>, (string | null)[][][]>>()
  const page = pdf.page(1)
  const table: Table | null = await page.extractTable()
  // @ts-expect-error there may be no table
  table.length
  const cell = table?.[0]?.[0]
  // @ts-expect-error a cell may be missing
  cell.trim()
  const before: number | null = await page.continuesPage()
  // @ts-expect-error these are not numbers yet
  page.size().width
  // @ts-expect-error nobody changes the pages
  pdf.pages.push(page)
  // @ts-expect-error nor their number
  page.pageNumber = 3
  void before
  for (const one of (await pdf.info()).pages) {
    // @ts-expect-error of a page that could not be read there is no width
    one.width.toFixed()
    if (one.width !== undefined) one.height.toFixed()
    else one.error.message.trim()
  }
  for (const link of await page.links()) {
    if (link.kind === 'page') is<Same<typeof link.toPage, number | null>>()
    else link.target.trim()
    // @ts-expect-error a link that leads nowhere has no target
    link.target.trim()
    // @ts-expect-error only bookmarks have a level
    link.level
  }
  const { pages, bookmarks } = await pdf.links()
  for (const one of pages) {
    if (one.links) one.links.length.toFixed()
    else one.error.message.trim()
  }
  bookmarks?.[0]?.level.toFixed()
  // @ts-expect-error there are web, all and none
  await page.extractMarkdown({ links: 'some' })
  await using again = await open('a.pdf')
  await using alone = await open('a.pdf', { jobs: 1 })
  // @ts-expect-error a number
  await open('a.pdf', { jobs: '1' })
  void again
}

export async function files (): Promise<void> {
  const path: string = await merge(['a.pdf', { source: new Uint8Array(1), pages: [1, 2] }, new URL('file:///a.pdf')], { output: 'b.pdf' })
  const data: Buffer = await merge(['a.pdf'])
  void new Response(await rotate('a.pdf', 90))
  void new Response(await fromHtml('<p>'))
  // @ts-expect-error a path is no data
  const wrong: Buffer = await merge(['a.pdf'], { output: 'b.pdf' })
  // @ts-expect-error without an output there is nothing to overwrite
  await merge(['a.pdf'], { overwrite: true })
  // @ts-expect-error 45 degrees
  await rotate('a.pdf', 45)
  // @ts-expect-error one of keep and drop
  await selectPages('a.pdf', {})
  // @ts-expect-error not both
  await selectPages('a.pdf', { keep: 1, drop: 2 })
  void [path, data, wrong]
  for (const part of await split('a.pdf', { ranges: ['1-3', [4, 9]] })) is<Same<typeof part.data, Bytes>>()
  for (const part of await split('a.pdf', { directory: 'x' })) part.path.trim()
  for (const image of await extractImages('a.pdf')) {
    // @ts-expect-error it may be one that could not be read
    image.data.length
    if (image.data !== null) image.width.toFixed()
    else image.error.message.trim()
  }
}

export async function anew (): Promise<void> {
  const small = await compress('a.pdf', { for: 'screen', maxSize: '5MB' })
  is<Same<typeof small.data, Bytes>>()
  // @ts-expect-error there was no output
  small.path
  // @ts-expect-error it is missing when no picture lost anything
  small.picturesWithLessDetail.count
  const [least, most]: [number, number] = small.picturesWithLessDetail?.pixelsPerInch ?? [0, 0]
  void [least, most, small.bytesBefore - small.bytes, small.bytesByKind.fonts, small.notes.join()]
  const path: string = (await compress('a.pdf', { output: 'b.pdf', password: 'x', decrypt: true })).path
  const dry = await compress('a.pdf', { dryRun: true })
  // @ts-expect-error nothing was written
  dry.data
  // @ts-expect-error nothing is written, so there is no output
  await compress('a.pdf', { dryRun: true, output: 'b.pdf' })
  // @ts-expect-error there are screen, print and archive
  await compress('a.pdf', { for: 'web' })
  const locked: Bytes = await encrypt('a.pdf', { password: 'x', ownerPassword: 'y', allow: ['print', 'copy'] })
  const file: string = await encrypt(locked, { password: 'x', allow: 'none', output: new URL('file:///b.pdf'), overwrite: true })
  // @ts-expect-error it takes a password
  await encrypt('a.pdf')
  // @ts-expect-error also here
  await encrypt('a.pdf', { output: 'b.pdf' })
  // @ts-expect-error no such permission
  await encrypt('a.pdf', { password: 'x', allow: ['read'] })
  const open: Bytes = await decrypt(locked, { password: 'x' })
  const same: string = await decrypt('a.pdf', { output: 'b.pdf' })
  void [path, file, open, same, await decrypt('a.pdf')]
}

export async function tags (): Promise<void> {
  const done = await tag('a.pdf')
  void [done.data.length, done.needsReview === false, done.checker === 'refused' && done.refused[0]?.pages[0]?.toFixed(), done.refused[0]?.rule?.trim(), done.tags.headings.toFixed()]
  const asked = await tag('a.pdf', { dryRun: true })
  if (asked.needsReview) for (const one of asked.look) if (one.why === 'picture' && one.number !== undefined) void [one.number.toFixed(), one.suggestion?.trim(), one.quotes?.[0]]
  // @ts-expect-error nothing was made
  void asked.data
  const path: string = (await tag('a.pdf', { lang: 'en', title: 'A', alt: { 1: 'A harbour', 2: '' }, accept: ['order'], inputSum: asked.inputSum, output: 'b.pdf', overwrite: true })).path
  const draft = await tag('a.pdf', { alt: new Map([[1, 'A harbour']]), draft: true })
  // @ts-expect-error it may be a draft
  void draft.data.length
  void (draft.needsReview ? draft.draft.length : draft.data.length)
  const aside = await tag('a.pdf', { output: 'b.pdf', draftOutput: 'drafts/b.pdf' })
  void [path, aside.needsReview ? aside.draftPath : aside.path]
  // @ts-expect-error one of them
  await tag('a.pdf', { draft: true, draftOutput: 'b.pdf' })
  // @ts-expect-error no such doubt
  await tag('a.pdf', { accept: ['everything'] })
  // @ts-expect-error a text for each number
  await tag('a.pdf', { alt: { 1: 5 } })
  await tag('a.pdf').catch((error: unknown) => {
    if (error instanceof NeedsReviewError) void [error.command === 'tag', error.marks.toFixed(), error.notFound.length, error.cause.command, error.inputSum?.length, error.invoice?.profile]
  })
}

export async function personal (): Promise<void> {
  const found = await pii('a.pdf', { profile: 'hipaa', texts: new Set(['Jane Roe']), sure: 'low', show: true, pages: 1 })
  for (const one of found.findings) void [one.type === 'ssn', one.page?.toFixed(), one.boxes?.[0]?.[3].toFixed(), one.value.trim()]
  const clean = await redact('a.pdf', { texts: ['Jane Roe'], areas: [{ page: 1, box: [0, 0, 9, 9] }], mark: 'label', keepLast: 4 })
  is<Same<typeof clean.data, Bytes>>()
  is<Same<typeof clean.needsReview, false>>()
  const path: string = (await redact('a.pdf', { finds: { ...found, findings: found.findings.filter((one) => one.type !== 'url') }, output: 'b.pdf', overwrite: true })).path
  const draft = await redact('a.pdf', { texts: ['Jane Roe'], draft: true })
  // @ts-expect-error a person may have to look first: then there is no data
  draft.data.length
  if (draft.needsReview) {
    is<Same<typeof draft.data, undefined>>()
    void [draft.draft.length, draft.look[0].text.trim(), draft.look[0].page?.toFixed()]
  } else {
    is<Same<typeof draft.data, Bytes>>()
    // @ts-expect-error there is no draft of what is done
    draft.draft.length
  }
  const aside = await redact('a.pdf', { texts: ['Jane Roe'], output: 'b.pdf', draftOutput: new URL('file:///drafts/b.pdf'), overwrite: true })
  const where: string = aside.needsReview ? aside.draftPath : aside.path
  // @ts-expect-error it can be at draftPath
  const only: string = aside.path
  const bytes = await redact('a.pdf', { texts: ['Jane Roe'], draftOutput: 'drafts/b.pdf' })
  void [where, only, bytes.needsReview ? bytes.draftPath : bytes.data.length, clean.notFound[0]?.toFixed()]
  // @ts-expect-error one of the two
  await redact('a.pdf', { texts: ['Jane Roe'], draft: true, draftOutput: 'b.pdf' })
  // @ts-expect-error there is no such option
  await redact('a.pdf', { texts: ['Jane Roe'], type: ['ssn'] })
  await redact('a.pdf', { texts: ['Jane Roe'] }).catch((error: unknown) => {
    if (error instanceof NeedsReviewError) void [error.look[0].why === 'alone', error.marks.toFixed(), error.notFound.length, error.cause.code === 'needs_review']
    // @ts-expect-error it has no bytes
    if (error instanceof NeedsReviewError) error.draft
  })
  const dry = await redact('a.pdf', { profile: 'court', dryRun: true })
  // @ts-expect-error nothing was written
  dry.data
  // @ts-expect-error nothing is written, so there is no output
  await redact('a.pdf', { profile: 'court', dryRun: true, output: 'b.pdf' })
  // @ts-expect-error no such profile
  await pii('a.pdf', { profile: 'gdpr' })
  // @ts-expect-error no such type
  await redact('a.pdf', { types: ['names'] })
  // @ts-expect-error a box has four sides
  await redact('a.pdf', { areas: [{ page: 1, box: [0, 0, 9] }] })
  // @ts-expect-error it says what has to go
  await redact('a.pdf')
  void [path, dry.marks]
}

export async function forms (): Promise<void> {
  const form = await readForm('a.pdf')
  for (const field of form.fields) {
    if (field.type === 'text') field.multiline.valueOf()
    else if (field.type === 'radio' || field.type === 'checkbox') field.allowed.join()
    else if (field.type === 'signature') is<Same<typeof field.value, null>>()
    // @ts-expect-error a list takes several values, a combo one
    else if (field.type === 'list') field.value.trim()
  }
  await fillForm('a.pdf', form)
  await fillForm('a.pdf', { name: 'Ada', agree: true, count: 3, days: ['Mon'], none: null })
  // @ts-expect-error a value of a value
  await fillForm('a.pdf', { name: { first: 'Ada' } })
  await fromHtml({ file: 'a.html' }, { allow: ['x', new URL('file:///y')], margin: '1cm' })
  const archived: Uint8Array = await fromHtml('<p>', { pdfA: '3b', attach: [{ name: 'a.csv', data: '', type: 'text/csv', relation: 'data' }, { file: new URL('file:///b') }] })
  for (const file of await attachments(archived)) void [file.name.length, file.fileName?.length, file.data?.byteLength, file.invoice === 'EN 16931']
  for (const file of await attachments('a.pdf', { directory: 'files' })) void file.path?.length
  const sent = await fromHtml('<p>', { invoice: { file: 'invoice.xml' }, output: 'a.pdf' })
  void [sent.path.length, sent.needsReview === false, sent.invoice.broken[0]?.rule, sent.invoice.differs[0]?.length, sent.invoice.rules.toFixed()]
  const looked = await fromHtml('<p>', { invoice: '<x/>', draft: true })
  if (looked.needsReview) void [looked.draft.byteLength, looked.look[0].text]
  else void looked.data.byteLength
  const beside = await fromHtml('<p>', { invoice: new Uint8Array(), output: 'a.pdf', draftOutput: 'b.pdf' })
  void (beside.needsReview ? beside.draftPath : beside.path)
  // @ts-expect-error PDF/A-1 is not there
  await fromHtml('<p>', { pdfA: '1b' })
  // @ts-expect-error bytes have no name
  await fromHtml('<p>', { attach: [{ data: '' }] })
  // @ts-expect-error without an invoice nothing waits for a person
  await fromHtml('<p>', { draft: true })
  // @ts-expect-error only what is asked for with `draft` can be one
  void sent.draft.byteLength
  await fromHtml('<p>', { scale: 0.8, header: '<b class="title"></b>', footer: '<b class="pageNumber"></b>' })
  // @ts-expect-error a number
  await fromHtml('<p>', { scale: '80%' })
  // @ts-expect-error there is no such option
  await fromHtml('<p>', { zoom: 2 })
}

export function errors (error: unknown): Message[] {
  if (error instanceof PartialError) return error.messages
  if (error instanceof PasswordError) is<Same<typeof error.page, number | null>>()
  if (error instanceof PdfbloodError) {
    // @ts-expect-error not one of the codes
    if (error.code === 'no such code') return []
  }
  return []
}
