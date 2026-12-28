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
const OPTION = /"[^"]*"|(?<![^ (])--(crop|max-memory|max-bytes|find|pages|by|keep|drop|every|ranges|bookmarks|min-size|font|flatten|paper|margin|base|allow|force)(?![\w-])/g

/** @param {string} text */
const inOurWords = (text) => text.replace(OPTION, (all, name) => name === undefined ? all : name === 'force' ? 'overwrite: true' : camel(name))

/** @param {string} name */
const camel = (name) => name.replace(/[-_]([a-z])/g, (_, letter) => letter.toUpperCase())

/** @param {Buffer} errors @returns {Said[]} */
function parse (errors) {
  const found = []
  if (errors.length > 0) {
    for (const line of errors.toString('utf8').split(/\r?\n/)) {
      const match = LINE.exec(line)
      if (match) found.push({ kind: /** @type {string} */ (match[1]), code: /** @type {ErrorCode | undefined} */ (match[2]) ?? null, text: inOurWords(/** @type {string} */ (match[3])) })
    }
  }
  return found
}

/** @param {Said} said */
const isAboutPages = (said) => ABOUT_PAGES.test(said.text)

/** @param {ErrorCode} code @param {string} text @param {number | null} [page] */
function errorOf (code, text, page = null) {
  if (code === 'encrypted') {
    text = text.replace('the document needs a password (set PDFBLOOD_PASSWORD)', 'the document needs a password')
      .replace('the password in PDFBLOOD_PASSWORD does not open the document', 'the password does not open the document')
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

/** `has_text` is `hasText` here. All keys come from the program, none from a file.
 * @param {string} text */
function fromJson (text) {
  return JSON.parse(text, function (key, value) {
    if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
      for (const name of Object.keys(value)) {
        if (name.includes('_')) {
          value[camel(name)] = value[name]
          delete value[name]
        }
      }
    }
    return value
  })
}

module.exports = { PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, parse, isAboutPages, errorOf, errorOfAll, fromJson }
