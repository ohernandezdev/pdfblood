// Runs pdfblood inside this process, as WebAssembly: where no program can be started, such as in a browser or an edge runtime. It takes
// the place of `../run.js`; a run is a call of one function here, over at once, and there are no files but those in memory.
'use strict'
const { PdfbloodError, UsageError, PartialError, parse, errorOf, errorOfAll } = require('../messages.js')

/** @typedef {import('../messages').Said} Said */
/** @typedef {import('../index').Message} Message */
/** @typedef {import('../index').RunOptions} RunOptions */
/** @typedef {{ memory: WebAssembly.Memory, blood_alloc: (size: number, align: number) => number, blood_free: (at: number, size: number) => void,
 *   pdfblood_run: (at: number, size: number) => number, __blood_last_trap_ptr?: () => number, __wasm_call_ctors?: () => void }} Engine */
/** @typedef {{ compile: () => Promise<WebAssembly.Module> | WebAssembly.Module, pages: number, most: number }} Place `pages`: what the module begins
 *   with, of 64 KiB; `most`: how many bytes it may grow to when the caller does not say */

const PAGE = 65536
/** An instance that has grown beyond this is let go: memory of WebAssembly never gets smaller. */
const LARGE = 64 << 20

const encoder = new TextEncoder()
const decoder = new TextDecoder()

/** Files that a call has put together. They are here from `writeFile` until `rm`. */
class Files {
  constructor () {
    /** @type {Map<string, Uint8Array>} */
    this.held = new Map()
    this.folders = 0
    this.promises = {
      mkdtemp: async (/** @type {string} */ start) => `${start}${++this.folders}`,
      mkdir: async () => {},
      writeFile: async (/** @type {string} */ name, /** @type {Uint8Array} */ data) => { this.held.set(name, data) },
      readFile: async (/** @type {string} */ name) => {
        const data = this.held.get(name)
        if (data === undefined) throw new PdfbloodError(`no such file "${name}"`, 'io_error')
        return data
      },
      rm: async (/** @type {string} */ folder) => { for (const name of [...this.held.keys()]) if (name.startsWith(`${folder}/`)) this.held.delete(name) }
    }
  }

  /** Those that the arguments name, or that lie in a folder which they name. @param {string[]} args @returns {[string, Uint8Array][]} */
  of (args) {
    return [...this.held].filter(([name]) => args.some((arg) => name === arg || name.startsWith(`${arg}/`)))
  }
}

/** As much of `node:path` as the library uses, for names that begin with a slash. */
const path = {
  sep: '/',
  join: (/** @type {string[]} */ ...parts) => parts.join('/'),
  resolve: (/** @type {string} */ name) => name,
  dirname: (/** @type {string} */ name) => name.slice(0, name.lastIndexOf('/')),
  basename: (/** @type {string} */ name) => name.slice(name.lastIndexOf('/') + 1)
}

/** What a list of byte strings takes, each behind its length. */
class Writer {
  constructor () {
    /** @type {Uint8Array[]} */
    this.parts = []
    this.size = 0
  }

  /** @param {number} value */
  number (value) {
    const four = new Uint8Array(4)
    new DataView(four.buffer).setUint32(0, value, true)
    this.parts.push(four)
    this.size += 4
  }

  /** @param {string | Uint8Array} value */
  bytes (value) {
    const data = typeof value === 'string' ? encoder.encode(value) : value
    this.number(data.length)
    this.parts.push(data)
    this.size += data.length
  }
}

/** `512M` as a number of bytes; null for what the command refuses, or takes for no limit. @param {string | undefined} text */
function sizeOf (text) {
  const match = /^([0-9]{1,13})([kKmMgG]?)$/.exec(text ?? '')
  if (match === null) return null
  const size = Number(match[1]) * ({ k: 1024, m: 1048576, g: 1073741824 }[/** @type {string} */ (match[2]).toLowerCase()] ?? 1)
  return size >= 64 << 20 ? size : null
}

/** @param {Place} place */
module.exports = (place) => {
  const files = new Files()
  /** @type {WebAssembly.Module | null} */
  let module = null
  /** @type {{ engine: Engine, most: number } | null} */
  let ready = null

  /** The instance for a call that may take so many bytes. @param {number} bytes */
  function engineFor (bytes) {
    // four gigabytes are the most that there can be
    const most = Math.min(65536, Math.max(place.pages, Math.floor(bytes / PAGE)))
    if (ready === null || ready.most !== most) {
      const memory = new WebAssembly.Memory({ initial: place.pages, maximum: most })
      const { exports } = new WebAssembly.Instance(/** @type {WebAssembly.Module} */ (module), { env: { memory } })
      const engine = /** @type {Engine} */ (/** @type {unknown} */ ({ ...exports, memory }))
      engine.__wasm_call_ctors?.()
      ready = { engine, most }
    }
    return ready.engine
  }

  /** What the engine says of its own end, such as that there was no more memory. @param {Engine} engine */
  function lastWords (engine) {
    try {
      const at = (engine.__blood_last_trap_ptr?.() ?? 0) >>> 0
      if (at === 0) return ''
      const all = new Uint8Array(engine.memory.buffer, at, Math.min(300, engine.memory.buffer.byteLength - at))
      return decoder.decode(all.slice(0, Math.max(0, all.indexOf(0))))
    } catch {
      return ''
    }
  }

  /** One command over files in memory.
   * @param {string[]} args @param {string} password @param {[string, Uint8Array][]} given */
  function command (args, password, given) {
    const at = args.indexOf('--max-memory')
    const limit = (at < 0 ? null : sizeOf(args[at + 1])) ?? place.most
    const engine = engineFor(limit)
    const request = new Writer()
    request.number(args.length)
    for (const arg of args) request.bytes(arg)
    request.bytes(password)
    request.number(given.length)
    for (const [name, data] of given) {
      request.bytes(name)
      request.bytes(data)
    }
    /** @type {Uint8Array[]} */
    const answers = []
    try {
      const start = engine.blood_alloc(request.size, 16) >>> 0
      if (start === 0) throw new RangeError('no memory for what is read')
      let end = start
      const memory = new Uint8Array(engine.memory.buffer)
      for (const part of request.parts) {
        memory.set(part, end)
        end += part.length
      }
      const answer = engine.pdfblood_run(start, request.size) >>> 0
      if (answer === 0) throw new RangeError('no memory for the answer')
      const view = new DataView(engine.memory.buffer)
      const size = view.getUint32(answer, true)
      for (let from = answer + 4; from < answer + 4 + size;) {
        const length = view.getUint32(from, true)
        // a piece of memory of its own: that of the engine goes on to the next call
        answers.push(new Uint8Array(engine.memory.buffer, from + 4, length).slice())
        from += 4 + length
      }
      engine.blood_free(answer, size + 4)
      engine.blood_free(start, request.size)
    } catch (cause) {
      // Whatever went wrong inside, this instance is not used again: the next call gets one that is as new.
      const words = lastWords(engine)
      const full = engine.memory.buffer.byteLength + (LARGE >> 2) > limit || /memory/i.test(words)
      ready = null
      if (cause instanceof WebAssembly.RuntimeError || cause instanceof RangeError) {
        throw full
          ? new PdfbloodError(`this takes more than ${Math.floor(limit / 1048576)} MB of memory (maxMemory allows more)`, 'limit_exceeded', null, { cause })
          : new PdfbloodError(`pdfblood itself failed on this. Please report it${words === '' ? '' : ` (${words})`}`, 'internal_error', null, { cause })
      }
      throw cause
    }
    if (engine.memory.buffer.byteLength > LARGE) ready = null
    return answers
  }

  class Run {
    /** @param {string[]} args @param {{ input?: Uint8Array | null, password?: string | undefined, writes?: boolean, fonts?: string | null }} [options] */
    constructor (args, { input = null, password = '', fonts = null } = {}) {
      if (password.includes('\0')) throw errorOf('encrypted', 'the password does not open the document')
      if (args.some((one) => one.includes('\0'))) throw errorOf('usage', 'an option or a name holds a character with the code 0')
      this.args = args
      this.password = password
      this.input = input
      this.fonts = fonts
      this.ended = false
      /** @type {{ out: Uint8Array, said: Said[], status: number } | null} */
      this.done = null
      this.at = 0
    }

    async work () {
      if (this.done !== null) return this.done
      module ??= await place.compile()
      if (this.ended) throw new PdfbloodError('stopped', 'closed')
      // the folder for new files has one name inside
      const args = [...this.args]
      const to = args.indexOf('-o') + 1
      const folder = to > 0 && args[to] !== '-' ? args[to] : undefined
      if (folder !== undefined) args[to] = '/out'
      const given = files.of(args)
      if (this.input !== null) given.push(['-', this.input])
      if (this.fonts !== null) {
        const inside = `${this.fonts}/`
        for (const [name, data] of files.held) if (name.startsWith(inside)) given.push([`/fonts/${name.slice(inside.length)}`, data])
      }
      const [status, out, errors, ...made] = command(args, this.password, given)
      for (let i = 0; i + 1 < made.length; i += 2) files.held.set(`${folder}/${decoder.decode(made[i])}`, /** @type {Uint8Array} */ (made[i + 1]))
      this.done = { out: /** @type {Uint8Array} */ (out), said: parse(decoder.decode(errors)), status: /** @type {Uint8Array} */ (status)[0] ?? 1 }
      return this.done
    }

    /** One line without its end, or null when there is no whole one. @returns {Promise<string | null>} */
    async line () {
      const { out } = await this.work()
      const end = out.indexOf(10, this.at)
      if (end < 0) return null
      const line = decoder.decode(out.subarray(this.at, end))
      this.at = end + 1
      return line
    }

    /** The rest of the output. */
    async finish () {
      const { out, said, status } = await this.work()
      this.ended = true
      return { out: this.at === 0 ? out : out.slice(this.at), said, status, signal: null }
    }

    hold () {}

    async stop () {
      this.ended = true
      this.done = null
      this.input = null
    }
  }

  /** @param {AbortSignal | undefined} signal @param {() => void} stop */
  function onAbort (signal, stop) {
    signal?.addEventListener('abort', stop, { once: true })
    return () => { signal?.removeEventListener('abort', stop) }
  }

  /** One after another, for each has the whole of this thread. Between two of them others get their turn.
   * @template T @param {AbortSignal | undefined} signal @param {() => Promise<T>} work @returns {Promise<T>} */
  async function turn (signal, work) {
    signal?.throwIfAborted()
    return await work()
  }

  /** @param {number} count */
  function setConcurrency (count) {
    if (!Number.isInteger(count) || count < 1) throw new UsageError('setConcurrency takes a whole number from 1', 'usage')
  }

  /** @returns {string} */
  function findProgram () {
    throw new PdfbloodError('there is no program here: pdfblood runs as WebAssembly', 'cannot_start')
  }

  /** @param {unknown} _ @param {string} what @returns {string} */
  function pathOf (_, what) {
    throw new UsageError(`${what} is a path, and there are no files here: give bytes, and take the bytes that come back`, 'usage')
  }

  /** @param {unknown} source @returns {Promise<{ path: string, data: null } | { path: null, data: Uint8Array }>} */
  async function readSource (source) {
    if (ArrayBuffer.isView(source)) return { path: null, data: new Uint8Array(source.buffer, source.byteOffset, source.byteLength) }
    if (Object.prototype.toString.call(source) === '[object ArrayBuffer]') return { path: null, data: new Uint8Array(/** @type {ArrayBuffer} */ (source)) }
    if (typeof source === 'string' || source instanceof URL) return pathOf(source, 'the source')
    throw new TypeError('a PDF is given as a Uint8Array or an ArrayBuffer')
  }

  /** @param {{ maxMemory?: string | number | undefined }} options */
  const memory = ({ maxMemory }) => maxMemory === undefined ? [] : ['--max-memory', String(maxMemory)]

  /** Passes messages on; what is missing is never passed over in silence.
   * @param {Message[]} fresh those that were not said yet @param {Message[]} all @param {Pick<RunOptions, 'strict' | 'onWarning'>} options */
  function tell (fresh, all, { strict, onWarning }) {
    for (const message of fresh) {
      if (onWarning) onWarning(message)
      else if (message.partial && !strict) console.warn(`pdfblood: ${message.text}`)
    }
    const missing = all.filter((m) => m.partial)
    if (strict && missing.length > 0) throw new PartialError(missing)
  }

  /** @param {Said[]} said @param {string} [lost] the kind of line that says that something is missing @returns {Message[]} each once */
  function messagesOf (said, lost = 'error') {
    const seen = new Map()
    for (const { kind, code, text } of said) seen.set(`${kind} ${text}`, { partial: kind === 'error' || kind === lost, code, text })
    return [...seen.values()]
  }

  const runs = { Run, findProgram, setConcurrency, onAbort, turn, pathOf, readSource, memory, tell, messagesOf, errorOfAll, textOf: (/** @type {Uint8Array} */ bytes) => decoder.decode(bytes), nowhere: '/none' }
  return { runs, node: { fs: files, os: { tmpdir: () => '' }, path } }
}
