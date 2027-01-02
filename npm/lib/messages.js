// What the program says on standard error, as errors and messages; and its names in JSON as JavaScript writes them.
'use strict'

class PdfbloodError extends Error {
  /** @param {string} message @param {ErrorCode} [code] @param {number | null} [page] @param {{ cause?: unknown }} [options] */
  constructor (message, code = 'internal_error', page = null, options) {
    super(page === null ? message : `page ${page}: ${message}`, options)
    this.code = code
    this.page = page
  }
}

class PasswordError extends PdfbloodError {}
class UsageError extends PdfbloodError {}
class OutputExistsError extends PdfbloodError {}

class PartialError extends PdfbloodError {
  /** @param {import('./index').Message[]} messages */
  constructor (messages) {
    super(messages.map((m) => m.text).join('; '), messages[0]?.code ?? 'partial')
    this.messages = messages
  }
}

/** @param {number} n @param {string} one @param {string} many */
const counted = (n, one, many) => `${n} ${n === 1 ? one : many}`

/** `1`, `1 and 2`, `1, 2, 5 and 7 more`. @param {number[]} pages */
function pagesIn (pages) {
  const shown = pages.length > 9 ? [...pages.slice(0, 8), `${pages.length - 8} more`] : pages
  return shown.length > 1 ? `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}` : `${shown[0]}`
}

/** Why there is no file with something taken out. @param {any} result */
function whyNotRedacted (result) {
  const left = result.look.filter((/** @type {any} */ one) => one.kind === 'error')
  const places = left.reduce((/** @type {number} */ sum, /** @type {any} */ one) => sum + (one.count || one.boxes?.length || 1), 0)
  const pages = /** @type {number[]} */ ([...new Set(left.map((/** @type {any} */ one) => one.page).filter((/** @type {any} */ page) => page !== null))].sort((a, b) => a - b))
  const outside = left.some((/** @type {any} */ one) => one.page === null)
  const where = pages.length === 0 ? '' : ` on page${pages.length === 1 ? '' : 's'} ${pagesIn(pages)}${outside ? ' and beside the pages' : ''}`
  const reasons = [...new Set(left.map((/** @type {any} */ one) => one.text))].slice(0, 3).join('; ')
  return `${counted(places, 'place', 'places')}${where} may still have what was to go, so there is no new file. Look at them, and add what has to go to \`texts\`: ${reasons}`
}

/** Why there is no file with tags: what is open, and what is in doubt. No word of it is from the file. @param {any} result */
function whyNotTagged (result) {
  const left = result.look.filter((/** @type {any} */ one) => one.kind === 'error')
  const open = left.filter((/** @type {any} */ one) => QUESTIONS.includes(one.why))
  const others = [...new Set(left.filter((/** @type {any} */ one) => !QUESTIONS.includes(one.why)).map((/** @type {any} */ one) => one.why))]
  const reasons = [...new Set(left.map((/** @type {any} */ one) => one.text))].slice(0, 3).join('; ')
  if (result.copied) return `the file has tags already, and a person has to look at this first, so there is no new file: ${reasons}. \`replace: true\` makes new tags`
  const said = [open.length > 0 ? `${counted(open.length, 'question is', 'questions are')} open` : '', others.length > 0 ? `a person has to look at this first: ${others.join(', ')}` : ''].filter(Boolean).join(', and ')
  const missing = others.some((why) => MISSING.includes(why))
  const ways = [
    open.length > 0 ? 'Answer with `alt`, `title` and `lang`' : '',
    others.some((why) => !MISSING.includes(why) && why !== 'unused') ? 'name in `accept` the doubts that somebody has looked at' : '',
    others.includes('unused') ? 'leave out the answers that were not taken' : '',
    missing ? 'no answer brings back what is missing or damaged, so only a draft has the rest' : ''
  ].filter(Boolean).join('; ')
  return `${said}; so there is no new file. ${ways[0]?.toUpperCase()}${ways.slice(1)}: ${reasons}`
}

/** An entry of `look` without any word of the document, for what is printed or logged by itself. @param {any} one */
function unnamed ({ name, suggestion, quotes, ...one }) {
  return { ...one, text: withoutFigures(one) }
}

/** What is said of an invoice, without what stands in it. @param {any} one an entry of `look` @returns {string} */
function withoutFigures ({ why, text }) {
  // behind the first colon stand the figures
  return why === 'differs' || why === 'broken' || why === 'unsure' ? text.split(': ')[0] : text
}

/** Why there is no PDF with an invoice: how much is wrong, and which rules. No word of it is from the page or the XML. @param {any} result */
function whyNotInvoiced ({ invoice: { broken, differs } }) {
  const rules = [...new Set(broken.map((/** @type {any} */ one) => one.rule))]
  const said = [differs.length > 0 ? `the page and the XML of the invoice do not agree in ${counted(differs.length, 'place', 'places')}` : '',
    rules.length > 0 ? `the XML breaks ${counted(rules.length, 'rule', 'rules')}: ${rules.slice(0, 8).join(', ')}${rules.length > 8 ? ` and ${rules.length - 8} more` : ''}` : ''].filter(Boolean).join(', and ')
  return `${said}; so there is no new file. Mend the page or the XML`
}

/** What `tag` asks, as `why` has it. */
const MISSING = ['other', 'untagged']
const QUESTIONS = ['title', 'language', 'picture', 'drawing', 'field', 'note']

class NeedsReviewError extends PdfbloodError {
  /** `older`: a file is at the output that this call has not made. @param {any} result @param {boolean} [older] @param {'redact' | 'tag' | 'from-html'} [command] */
  constructor (result, older = false, command = 'redact') {
    super(`${command === 'tag' ? whyNotTagged(result) : command === 'from-html' ? whyNotInvoiced(result) : whyNotRedacted(result)}. \`look\` of this error has the places.${
      older ? ' The file that is at `output` is an older one, and not of this call.' : ''} A draft (\`draft\`, \`draftOutput\`) is only for a person who looks at it, and is not to be sent`, 'needs_review')
    // only `redact` takes something out, and has texts to miss
    const { inputSum = null, invoice = null, look, marks = 0, notes, notFound = [] } = result
    this.#told = { command, inputSum, invoice, look, marks, notes, notFound }
    // Node.js prints this with the error, also one that nobody caught, and of an error that is sent to another thread nothing else is kept: so no word of the document is in it
    const plain = new Map(look.map((/** @type {any} */ one) => [one.text, withoutFigures(one)]))
    const cause = { code: 'needs_review', command, inputSum, look: look.map(unnamed), marks, notes: notes.map((/** @type {string} */ one) => plain.get(one) ?? one), notFound }
    Object.defineProperty(this, 'cause', { value: cause, enumerable: false, configurable: true, writable: true })
  }

  /** @type {any} */
  #told

  /** Which function it is of. */
  get command () { return this.#told.command }
  /** By what the file of `tag` is known again. */
  get inputSum () { return this.#told.inputSum }
  /** What was found in the invoice of `fromHtml`. */
  get invoice () { return this.#told.invoice }
  get look () { return this.#told.look }
  get marks () { return this.#told.marks }
  get notes () { return this.#told.notes }
  get notFound () { return this.#told.notFound }
  toJSON () {
    return { name: this.name, message: this.message, .../** @type {any} */ (this.cause) }
  }
}

// on the prototype, as those of the language are: a name among the fields would be printed twice
for (const [name, type] of Object.entries({ PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError })) {
  Object.defineProperty(type.prototype, 'name', { value: name, configurable: true, writable: true })
}

// the program writes one line for each, and nothing from a file can start one
const LINE = /^pdfblood: (error|warning|note)(?:\[([a-z0-9_]+)\])?: (.*)$/
const ABOUT_PAGES = /^pages? [0-9][^:]*: /

/** @typedef {import('./index').ErrorCode} ErrorCode */
/** @typedef {{ kind: string, code: ErrorCode | null, text: string }} Said one line of the program */

// options of the command, as they are called here; what stands in quotes comes from a file
const OPTION = /"[^"]*"|(?<![^ (])--(crop|max-memory|max-bytes|find|pages|by|keep|drop|every|ranges|bookmarks|links|min-size|font|flatten|paper|margin|pdf-a|pdf-ua|invoice|attach-name|attach-type|attach-relation|attach|base|allow|force|for|max-size|decrypt|break-signatures|profile|types|sure|everywhere|area|under-boxes|mark|keep-last|keep-places|dry-run|draft|strict|text-file|text|from|show)(?![\w-])/g
// an area as the command takes it
const PLACE = /(?<![^ ])--area (\d+):([\d.,-]+)/g
/** Those that are switched on @type {Record<string, string>} */
const SWITCHES = { 'attach-name': 'name', 'attach-type': 'type', 'attach-relation': 'relation', draft: 'draftOutput', force: 'overwrite: true', strict: 'unexplained', 'text-file': 'texts', text: 'texts', from: 'finds', area: 'areas', decrypt: 'decrypt: true', 'break-signatures': 'breakSignatures: true' }

/** @param {string} text */
const inOurWords = (text) => text.replace('the file with answers accepts', '`accept` has').replace('the language in the file with answers is none', '`lang` is no language').replace('--draft and -o go to two places, and these are one', 'draftOutput and output are one place, and have to be two').replace('--text, --text-file', '--text-file').replace('pdfblood form FILE lists them', 'readForm lists them').replace('--allow DIR lets', '`allow` lets').replace("'--pdf-a 3", "'pdfA: 3").replace(/'--(pdf-u?a)'/g, (_, name) => `'${camel(name)}'`)
  .replace('add it to the list', 'add it to the texts').replace('add what has to go to the list', 'add what has to go to the texts').replace('make it anew with pii --json', 'make it anew with `pii`')
  .replace('pdfblood pii --sure low shows them, and redact --sure low removes', '`pii` with sure: \'low\' shows them, and `redact` with sure: \'low\' removes').replace('; --sure low ', '; sure: \'low\' ')
  .replace('which --json lists', 'which `covers` lists').replace('look_few in --json says', '`lookFew` says').replace('pdfblood pii --strict says what, and with --json where', '`pii` with unexplained says what and where')
  .replace('--area takes PAGE:X0,TOP,X1,BOTTOM in points from the upper left corner, such as 1:72,90,300,110', 'an area takes a page and a box, [x0, top, x1, bottom], in points from the upper left corner')
  .replace(PLACE, 'page $1 at $2').replace(/(page \d+ at [\d.,-]+)(?= page \d+ at )/g, '$1,')
  .replace('opens without one. pdfblood encrypt gives it one', 'opens without one. `encrypt` gives it one').replace(OPTION, (all, name) => name === undefined ? all : SWITCHES[name] ?? camel(name))

/** @param {string} name */
const camel = (name) => name.replace(/[-_]([a-z])/g, (_, letter) => letter.toUpperCase())

/** @param {string} errors @returns {Said[]} */
function parse (errors) {
  const found = []
  if (errors.length > 0) {
    for (const line of errors.split(/\r?\n/)) {
      const match = LINE.exec(line)
      if (match) found.push({ kind: /** @type {string} */ (match[1]), code: /** @type {ErrorCode | undefined} */ (match[2]) ?? null, text: inOurWords(/** @type {string} */ (match[3])) })
    }
  }
  return found
}

/** @param {{ text: string }} said */
const isAboutPages = (said) => ABOUT_PAGES.test(said.text)

/** @param {ErrorCode} code @param {string} text @param {number | null} [page] */
function errorOf (code, text, page = null) {
  if (code === 'encrypted') {
    text = text.replace('the document needs a password (set PDFBLOOD_PASSWORD)', 'the document needs a password')
      .replace('the password in PDFBLOOD_PASSWORD does not open the document', 'the password does not open the document')
      .replace('the document needs a password: put it into a file for --password-file, or into the environment variable PDFBLOOD_PASSWORD', 'the document needs a password')
      .replace('the password that was given does not open the document', 'the password does not open the document')
    return new PasswordError(text, code, page)
  }
  text = inOurWords(text)
  if (code === 'output_exists') return new OutputExistsError(text, code, page)
  if (code === 'usage' || code === 'bad_page_range' || code === 'bad_crop' || code === 'bad_value') return new UsageError(text, code, page)
  return new PdfbloodError(text, code, page)
}

/** One error for a run that gave nothing, with all its reasons, such as each value of a form that was not accepted.
 * @param {Said[]} said @param {number | null} status @param {string | null} signal */
function errorOfAll (said, status, signal) {
  // whatever it had said by then is not why; 128 and more is how the program tells that its second process was ended
  if (signal || (status ?? 0) >= 128) return new PdfbloodError(`pdfblood was ended by ${signal ? `the signal ${signal}` : `signal ${(status ?? 0) - 128}`} before it was done`)
  const errors = said.filter((m) => m.kind === 'error')
  if (errors[0]) return errorOf(errors[0].code ?? 'internal_error', errors.map((m) => m.text).join('; '))
  return new PdfbloodError(`pdfblood ended with ${signal ? `signal ${signal}` : `status ${status}`} and did not say why`)
}

/** The error for a file that was not read to its end since it takes more memory than it may: what came before is no result, however whole it looks. None when it was
 * read, whatever else is missing. @param {Said[]} said */
function cutOff (said) {
  const why = said.find((m) => m.kind === 'error' && m.code === 'limit_exceeded' && m.text.startsWith('reading this file takes more than '))
  return why === undefined ? null : errorOf('limit_exceeded', why.text)
}

/** What is not whole, or no JSON at all, is a fault of the program and never a result. @param {string} text @returns {any} */
function jsonOf (text) {
  try {
    return JSON.parse(text)
  } catch {
    // without the cause: its message has a piece of the text
    throw new PdfbloodError('what pdfblood gave is not whole', 'internal_error')
  }
}

/** `has_text` is `hasText` here. All keys come from the program, none from a file.
 * @param {any} value @returns {any} */
function camelled (value) {
  if (Array.isArray(value)) return value.map(camelled)
  if (value === null || typeof value !== 'object') return value
  // the names in `types` are kinds of data, as they stand in `type` too
  return Object.fromEntries(Object.entries(value).map(([name, one]) => [camel(name), name === 'types' ? one : camelled(one)]))
}

/** The other way round, for what the program gave and gets back. @param {any} value @returns {any} */
function snaked (value) {
  if (Array.isArray(value)) return value.map(snaked)
  if (value === null || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([name, one]) => [name.replace(/[A-Z]/g, (letter) => `_${letter.toLowerCase()}`), name === 'types' ? one : snaked(one)]))
}

/** @param {string} text */
const fromJson = (text) => camelled(jsonOf(text))

/** `512M` as a number of bytes; null for what the command refuses, or takes for no limit. @param {string | number | undefined} text */
function sizeOf (text) {
  const match = /^([0-9]{1,13})([kKmMgG]?)$/.exec(String(text ?? ''))
  if (match === null) return null
  const size = Number(match[1]) * ({ k: 1024, m: 1 << 20, g: 1 << 30 }[(match[2] ?? '').toLowerCase()] ?? 1)
  return size === 0 ? null : size
}

const UNSAID = 'something is missing, and pdfblood did not say what'

/** Each thing once. `lost` is the kind of line that says that something is missing; and when the status says so and no line does, that is said.
 * @param {Said[]} said @param {number | null} status @param {string} [lost] @returns {import('./index').Message[]} */
function messagesOf (said, status, lost = 'error') {
  const seen = new Map()
  for (const { kind, code, text } of said) seen.set(`${kind} ${text}`, { partial: kind === 'error' || kind === lost, code, text })
  const all = [...seen.values()]
  if (status === 6 && !all.some((m) => m.partial)) all.push({ partial: true, code: null, text: UNSAID })
  return all
}

/** Bytes that a caller gives, where they are; null for anything else. Also those of another realm, as in tests that run in a sandbox.
 * @param {unknown} source @returns {Uint8Array | null} */
function viewOf (source) {
  if (ArrayBuffer.isView(source)) return new Uint8Array(source.buffer, source.byteOffset, source.byteLength)
  if (Object.prototype.toString.call(source) === '[object ArrayBuffer]') return new Uint8Array(/** @type {ArrayBuffer} */ (source))
  return null
}

/** Bytes that the caller gives away: they are ours without a copy, and the memory of the caller is empty. Where only a part of a buffer is given,
 * such as a small `Buffer` of Node.js, the rest is somebody else's, and it is a copy. @param {Uint8Array} view @returns {Uint8Array} */
function takenOver (view) {
  const { buffer } = view
  if (!(buffer instanceof ArrayBuffer) || view.byteLength !== buffer.byteLength || /** @type {any} */ (buffer).resizable) return new Uint8Array(view)
  try {
    return new Uint8Array(structuredClone(buffer, { transfer: [buffer] }))
  } catch {
    // memory that cannot be given away, such as that of WebAssembly
    return new Uint8Array(view)
  }
}

const UNWRITTEN = 'something is missing, so nothing was written'

module.exports = { UNSAID, UNWRITTEN, withoutFigures, pagesIn, takenOver, snaked, inOurWords, PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError, parse, isAboutPages, errorOf, errorOfAll, cutOff, messagesOf, jsonOf, camelled, fromJson, sizeOf, viewOf }
