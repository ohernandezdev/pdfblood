import childProcess from 'node:child_process'
import fs from 'node:fs'
import module from 'node:module'
import os from 'node:os'
import path from 'node:path'
import url from 'node:url'
import core from './core.js'

// a bundle in the older format has no address of its own, but a folder
const here = import.meta.url ? path.dirname(url.fileURLToPath(import.meta.url)) : __dirname

/** By a name that is only known here: called so, webpack does not warn that it cannot follow it. @param {string} name */
const resolve = (name) => module.createRequire(path.join(here, 'x.js')).resolve(name)

export const {
  open, read, merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, findProgram, setConcurrency,
  PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError
} = core({ childProcess, fs, os, path, url, here, resolve })
