// The library as in `../core.js`, over the engine inside this process.
'use strict'
const { PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError } = require('../messages.js')

/** @param {import('./run').Place} place */
module.exports = (place) => {
  const { runs, node } = require('./run.js')(place)
  const { open, pagesOf } = require('../document.js')(/** @type {any} */ (runs))
  const { merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, read } = require('../edit.js')(/** @type {any} */ (node), /** @type {any} */ (runs), pagesOf)
  return {
    open, read, merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, findProgram: runs.findProgram, setConcurrency: runs.setConcurrency,
    PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError
  }
}
