// The library itself. index.js and index.mjs hand it the modules of Node.js, so that it is the same one for `require` and
// `import`, with the same classes, and so that a bundle of either kind works.
'use strict'
const { PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError } = require('./messages.js')

/** @typedef {{
 *   childProcess: typeof import('node:child_process'), fs: typeof import('node:fs'), os: typeof import('node:os'),
 *   path: typeof import('node:path'), url: typeof import('node:url'), here: string, resolve: (name: string) => string
 * }} Builtins */

/** Who waits for a place among the programs. @typedef {{ start: () => void, fail: (error: unknown) => void, owner: Owner | null }} Waiter */
/** An open PDF, by those of its calls that wait. @typedef {{ waiting: Set<Waiter> }} Owner */
/** @typedef {{ signal?: AbortSignal | undefined, maxMemory?: string | number | undefined }} Reading */
/** A source: a file, and what tells it from another one that takes its place; or bytes.
 * @typedef {{ path: string, data: null, mark: string } | { path: null, data: Uint8Array, mark: null }} Read */

/** @param {Builtins} node */
function make (node) {
  const runs = require('./run.js')(node)
  const { open, pagesOf } = require('./document.js')(runs)
  const { merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, read } = require('./edit.js')(node, runs, pagesOf)
  const { findProgram, setConcurrency } = runs
  return {
    open, read, merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, findProgram, setConcurrency,
    PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError
  }
}

/** @type {ReturnType<typeof make> | undefined} */
let made

/** @param {Builtins} node */
module.exports = (node) => (made ??= make(node))
