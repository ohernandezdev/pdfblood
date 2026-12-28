// What browsers and edge runtimes get: they cannot start programs, and this says so when something is asked for.
import library from './nowhere.js'

export const {
  open, read, merge, rotate, selectPages, split, extractImages, readForm, fillForm, fromHtml, findProgram, setConcurrency,
  PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError
} = library
