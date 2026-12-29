import childProcess from 'node:child_process'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import url from 'node:url'
import core from './core.js'

// a bundle in the older format has no address of its own, but a folder
const here = import.meta.url ? path.dirname(url.fileURLToPath(import.meta.url)) : __dirname

export const {
  open, read, merge, rotate, selectPages, split, extractImages, readForm, fillForm, fromHtml, findProgram, setConcurrency,
  PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError
} = core({ childProcess, fs, os, path, url, here, resolve: (name) => createRequire(path.join(here, 'x.js')).resolve(name) })
