// Whether options are those of a function. A name that nobody knows would otherwise be passed over: with `redact` what it was to take out would go
// out into the world, and with `encrypt` everybody would have the rights of the owner. So there, and for `compress`, `pii` and `tag`, a wrong name or a value
// of the wrong kind ends the call. The other functions go on with a warning, which is to be an error in 0.8. No value stands in a message.
'use strict'

/** @typedef {'string' | 'text or number' | 'number' | 'boolean' | 'function' | 'signal' | 'path' | 'words' | 'texts' | 'pages' | 'finds' | 'areas' | 'answers' | 'sum'} Kind */

const isObject = (/** @type {any} */ value) => typeof value === 'object' && value !== null
const isList = (/** @type {any} */ value) => typeof value !== 'string' && typeof value?.[Symbol.iterator] === 'function'

/** What each kind is called, and whether a value is of it @type {Record<Kind, [string, (value: any) => boolean]>} */
const KINDS = {
  string: ['a string', (value) => typeof value === 'string'],
  'text or number': ['a string or a number', (value) => typeof value === 'string' || typeof value === 'number'],
  number: ['a number', (value) => typeof value === 'number'],
  // `'no'` counts as true in JavaScript
  boolean: ['true or false', (value) => typeof value === 'boolean'],
  function: ['a function', (value) => typeof value === 'function'],
  signal: ['an AbortSignal', (value) => isObject(value) && typeof value.aborted === 'boolean' && typeof value.addEventListener === 'function'],
  path: ['a path: a string or a file: URL', (value) => typeof value === 'string' || value instanceof URL],
  words: ['an array of strings', (value) => typeof value === 'string' || isList(value)],
  texts: ['an array of strings', isList],
  pages: ['a page, a list of pages, or such as \'1-3,8\'', (value) => typeof value === 'string' || typeof value === 'number' || isList(value)],
  finds: ['what `pii` gave', (value) => isObject(value) && Array.isArray(value.findings)],
  areas: ['an array of { page, box }', isList],
  answers: ['an object with a text for each number, such as { 1: \'The harbour\' }', (value) => isObject(value) && (value instanceof Map || !isList(value))],
  // that of a result can be null
  sum: ['a string', (value) => typeof value === 'string' || value === null]
}

/** @type {Record<string, Kind>} */
const RUN = { password: 'string', signal: 'signal', maxMemory: 'text or number', onWarning: 'function', strict: 'boolean' }
/** @type {Record<string, Kind>} */
const FILE = { output: 'path', overwrite: 'boolean' }
/** @type {Record<string, Kind>} */
const SEARCH = { ...RUN, texts: 'texts', profile: 'string', types: 'words', sure: 'string', unexplained: 'boolean' }
/** @type {Record<string, Record<string, Kind>>} */
const OPTIONS = {
  pii: { ...SEARCH, show: 'boolean', pages: 'pages' },
  redact: {
    ...SEARCH, finds: 'finds', areas: 'areas', everywhere: 'boolean', underBoxes: 'boolean', mark: 'string', keepLast: 'number', keepPlaces: 'boolean', dryRun: 'boolean',
    ...FILE, draft: 'boolean', draftOutput: 'path'
  },
  'an area': { page: 'pages', box: 'texts' },
  compress: { ...RUN, ...FILE, for: 'string', maxSize: 'text or number', decrypt: 'boolean', breakSignatures: 'boolean', dryRun: 'boolean' },
  tag: {
    ...RUN, ...FILE, lang: 'string', title: 'string', alt: 'answers', accept: 'texts', inputSum: 'sum', replace: 'boolean', breakSignatures: 'boolean', dryRun: 'boolean',
    draft: 'boolean', draftOutput: 'path'
  },
  encrypt: { ...RUN, ...FILE, ownerPassword: 'string', allow: 'words', breakSignatures: 'boolean' }
}
const names = (/** @type {string} */ own, /** @type {Record<string, Kind>[]} */ ...more) => [...Object.keys(Object.assign({}, RUN, ...more)), ...own.split(' ').filter(Boolean)]
/** Those of the functions that go on, by their names alone @type {Record<string, string[]>} */
const NAMES = {
  open: names('pages compat transfer jobs'),
  read: names('pages find maxBytes links emphasis'),
  merge: names('', FILE),
  'a source of merge': ['source', 'pages'],
  rotate: names('pages', FILE),
  selectPages: names('keep drop', FILE),
  split: names('every ranges bookmarks pages directory overwrite'),
  extractImages: names('pages minSize directory overwrite'),
  attachments: names('directory overwrite'),
  decrypt: names('breakSignatures', FILE),
  readForm: names(''),
  fillForm: names('font flatten', FILE),
  fromHtml: names('paper landscape margin scale header footer tagged pdfUa pdfA invoice attach draft draftOutput base allow files fonts', FILE),
  'a file of attach': ['data', 'file', 'name', 'type', 'relation'],
  'an invoice': ['data', 'file', 'relation']
}
/** What people write who have the command or another library in mind. */
const MEANT = { list: 'texts', names: 'texts', from: 'finds', force: 'overwrite', path: 'output', file: 'output', out: 'output', review: 'draft', language: 'lang', alts: 'alt', descriptions: 'alt', accepted: 'accept', input_sum: 'inputSum' }

const plain = (/** @type {string} */ name) => name.toLowerCase().replace(/[_-]/g, '')

/** How many letters have to change for one word to become the other. @param {string} a @param {string} b */
function distance (a, b) {
  let row = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    const next = [i]
    for (let j = 1; j <= b.length; j++) next.push(Math.min(Number(row[j]) + 1, Number(next[j - 1]) + 1, Number(row[j - 1]) + (a[i - 1] === b[j - 1] ? 0 : 1)))
    row = next
  }
  return Number(row[b.length])
}

/** The name that was meant, if one is near. @param {string} name @param {string[]} known */
function nearest (name, known) {
  const own = plain(name)
  const meant = /** @type {Record<string, string>} */ (MEANT)[own]
  if (meant !== undefined && known.includes(meant)) return meant
  const [best] = known.map((one) => ({ one, far: distance(own, plain(one)) })).sort((a, b) => a.far - b.far)
  return best !== undefined && best.far <= Math.max(1, Math.floor(own.length / 3)) ? best.one : null
}

/** What is wrong with a name that `what` does not know. @param {string} what @param {string} name @param {string[]} known */
function unknown (what, name, known) {
  const shown = name.slice(0, 40)
  const meant = nearest(shown, known)
  return `${what} has no option '${shown}'${meant === null ? `; it has ${known.join(', ')}` : `: did you mean '${meant}'?`}`
}

/** Throws a TypeError for a name that `what` does not know, and for a value of the wrong kind. @param {string} what @param {any} options */
function checked (what, options) {
  if (options === undefined) return
  if (!isObject(options) || isList(options)) throw new TypeError(`${what} takes its options as an object, and this is none`)
  const known = OPTIONS[what] ?? {}
  for (const [name, value] of Object.entries(options)) {
    const kind = Object.hasOwn(known, name) ? known[name] : undefined
    if (kind === undefined) throw new TypeError(unknown(what, name, Object.keys(known)))
    if (value !== undefined && !KINDS[kind][1](value)) throw new TypeError(`${name} is ${KINDS[kind][0]}`)
  }
}

/** All options stand in one object: what is behind it would be passed over. @param {string} what @param {unknown[]} more */
function alone (what, more) {
  if (more.length > 0) throw new TypeError(`${what} takes all its options in one object, and there is something behind it`)
}

/** The same function, which says what options it does not know: the one at the place `at`. @template {(...args: any[]) => Promise<any>} F
 * @param {string} what @param {number} at @param {F} work @param {(messages: any[], all: any[], options: any, loud: string[]) => void} tell @returns {F} */
function noticing (what, at, work, tell) {
  return /** @type {F} */ (async (...args) => {
    const options = args[at]
    const said = []
    if (isObject(options)) for (const name of Object.keys(options)) if (!NAMES[what]?.includes(name)) said.push(unknown(what, name, NAMES[what] ?? []))
    if (what === 'merge' && isList(args[0])) {
      // looked at only where it can be done twice
      for (const one of Array.isArray(args[0]) ? args[0] : []) if (isObject(one) && Object.hasOwn(one, 'source')) for (const name of Object.keys(one)) if (!NAMES['a source of merge']?.includes(name)) said.push(unknown('a source of merge', name, ['source', 'pages']))
    }
    if (what === 'fromHtml' && isObject(options)) {
      for (const [kind, one] of [['an invoice', options.invoice], ...(Array.isArray(options.attach) ? options.attach : []).map((/** @type {any} */ file) => ['a file of attach', file])]) {
        // bytes have their places for names
        if (isObject(one) && (Object.hasOwn(one, 'data') || Object.hasOwn(one, 'file'))) for (const name of Object.keys(one)) if (!NAMES[kind]?.includes(name)) said.push(unknown(kind, name, NAMES[kind] ?? []))
      }
    }
    if (said.length > 0) tell(said.map((text) => ({ partial: false, code: null, text })), [], { onWarning: options?.onWarning }, said)
    return await work(...args)
  })
}

module.exports = { alone, checked, noticing }
