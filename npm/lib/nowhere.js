// What browsers and edge runtimes get: they cannot start programs, and this says so when something is asked for.
'use strict'
const { PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError } = require('./messages.js')

function refuse () {
  return new PdfbloodError('pdfblood runs a program beside your code, and this place cannot start one: it is a browser or an edge runtime. ' +
    "Call it on a server with Node.js, Bun or Deno; in a route of Next.js, write: export const runtime = 'nodejs'", 'cannot_start')
}
const later = async () => { throw refuse() }
const now = () => { throw refuse() }

module.exports = {
  open: later, read: later, merge: later, rotate: later, selectPages: later, split: later, extractImages: later, readForm: later,
  fillForm: later, fromHtml: later, findProgram: now, setConcurrency: now,
  PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError
}
