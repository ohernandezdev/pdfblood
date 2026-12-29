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

// on the prototype, as those of the language are: a name among the fields would be printed twice
for (const [name, type] of Object.entries({ PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError })) {
  Object.defineProperty(type.prototype, 'name', { value: name, configurable: true, writable: true })
}

// the program writes one line for each, and nothing from a file can start one
const LINE = /^pdfblood: (error|warning|note)(?:\[([a-z0-9_]+)\])?: (.*)$/
const ABOUT_PAGES = /^pages? [0-9][^:]*: /

/** @typedef {import('./index').ErrorCode} ErrorCode */
/** @typedef {{ kind: string, code: ErrorCode | null, text: string }} Said one line of the program */

// options of the command, as they are called here; what stands in quotes comes from a file
const OPTION = /"[^"]*"|(?<![^ (])--(crop|max-memory|max-bytes|find|pages|by|keep|drop|every|ranges|bookmarks|links|min-size|font|flatten|paper|margin|base|allow|force|for|max-size|decrypt|break-signatures)(?![\w-])/g
/** Those that are switched on @type {Record<string, string>} */
const SWITCHES = { force: 'overwrite: true', decrypt: 'decrypt: true', 'break-signatures': 'breakSignatures: true' }

/** @param {string} text */
const inOurWords = (text) => text.replace('pdfblood form FILE lists them', 'readForm lists them').replace('--allow DIR lets', '`allow` lets')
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
  const errors = said.filter((m) => m.kind === 'error')
  if (errors[0]) return errorOf(errors[0].code ?? 'internal_error', errors.map((m) => m.text).join('; '))
  return new PdfbloodError(`pdfblood ended with ${signal ? `signal ${signal}` : `status ${status}`} and did not say why`)
}

/** What is not whole, or no JSON at all, is a fault of the program and never a result. @param {string} text @returns {any} */
function jsonOf (text) {
  try {
    return JSON.parse(text)
  } catch (cause) {
    throw new PdfbloodError('what pdfblood gave is not whole', 'internal_error', null, { cause })
  }
}

/** `has_text` is `hasText` here. All keys come from the program, none from a file.
 * @param {any} value @returns {any} */
function camelled (value) {
  if (Array.isArray(value)) return value.map(camelled)
  if (value === null || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([name, one]) => [camel(name), camelled(one)]))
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

/** Each thing once. `lost` is the kind of line that says that something is missing; and when the status says so and no line does, that is said.
 * @param {Said[]} said @param {number | null} status @param {string} [lost] @returns {import('./index').Message[]} */
function messagesOf (said, status, lost = 'error') {
  const seen = new Map()
  for (const { kind, code, text } of said) seen.set(`${kind} ${text}`, { partial: kind === 'error' || kind === lost, code, text })
  const all = [...seen.values()]
  if (status === 6 && !all.some((m) => m.partial)) all.push({ partial: true, code: null, text: 'something is missing, and pdfblood did not say what' })
  return all
}

/** Bytes that a caller gives, where they are; null for anything else. Also those of another realm, as in tests that run in a sandbox.
 * @param {unknown} source @returns {Uint8Array | null} */
function viewOf (source) {
  if (ArrayBuffer.isView(source)) return new Uint8Array(source.buffer, source.byteOffset, source.byteLength)
  if (Object.prototype.toString.call(source) === '[object ArrayBuffer]') return new Uint8Array(/** @type {ArrayBuffer} */ (source))
  return null
}

module.exports = { PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, parse, isAboutPages, errorOf, errorOfAll, messagesOf, jsonOf, camelled, fromJson, sizeOf, viewOf }
