// Whether options are those of a function. A name that nobody knows would otherwise be passed over, and with `redact` what it was to take out
// would go out into the world: so there a wrong name, or a value of the wrong kind, ends the call. No value stands in a message.
'use strict'

/** @typedef {'string' | 'text or number' | 'number' | 'boolean' | 'function' | 'signal' | 'path' | 'words' | 'texts' | 'pages' | 'finds' | 'areas'} Kind */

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
  areas: ['an array of { page, box }', isList]
}

/** @type {Record<string, Kind>} */
const RUN = { password: 'string', signal: 'signal', maxMemory: 'text or number', onWarning: 'function', strict: 'boolean' }
/** @type {Record<string, Kind>} */
const SEARCH = { ...RUN, texts: 'texts', profile: 'string', types: 'words', sure: 'string', unexplained: 'boolean' }
/** @type {Record<string, Record<string, Kind>>} */
const OPTIONS = {
  pii: { ...SEARCH, show: 'boolean', pages: 'pages' },
  redact: {
    ...SEARCH, finds: 'finds', areas: 'areas', everywhere: 'boolean', underBoxes: 'boolean', mark: 'string', keepLast: 'number', keepPlaces: 'boolean', dryRun: 'boolean',
    output: 'path', overwrite: 'boolean', draft: 'boolean', draftOutput: 'path'
  },
  'an area': { page: 'pages', box: 'texts' }
}
/** What people write who have the command or another library in mind. */
const MEANT = { list: 'texts', names: 'texts', from: 'finds', force: 'overwrite', path: 'output', file: 'output', out: 'output', review: 'draft' }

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

/** Throws a TypeError for a name that `what` does not know, and for a value of the wrong kind. @param {string} what @param {any} options */
function checked (what, options) {
  if (options === undefined) return
  if (!isObject(options) || isList(options)) throw new TypeError(`${what} takes its options as an object, such as { texts: [...] }`)
  const known = OPTIONS[what] ?? {}
  for (const [name, value] of Object.entries(options)) {
    const kind = Object.hasOwn(known, name) ? known[name] : undefined
    if (kind === undefined) {
      const meant = nearest(name.slice(0, 40), Object.keys(known))
      throw new TypeError(`${what} has no option '${name.slice(0, 40)}'${meant === null ? `; it has ${Object.keys(known).join(', ')}` : `: did you mean '${meant}'?`}`)
    }
    if (value !== undefined && !KINDS[kind][1](value)) throw new TypeError(`${name} is ${KINDS[kind][0]}`)
  }
}

module.exports = { checked }
