// Runs pdfblood inside this process, as WebAssembly: where no program can be started, such as in a browser or an edge runtime. It takes
// the place of `../run.js`; a run is a call of one function here, over at once, and there are no files but those in memory.
'use strict'
const { PdfbloodError, UsageError, PartialError, parse, errorOf, sizeOf, viewOf } = require('../messages.js')

/** @typedef {import('../messages').Said} Said */
/** @typedef {import('../index').Message} Message */
/** @typedef {import('../index').RunOptions} RunOptions */
/** @typedef {{ memory: WebAssembly.Memory, blood_alloc: (size: number, align: number) => number, blood_free: (at: number, size: number) => void,
 *   pdfblood_run: (at: number, size: number) => bigint, pdfblood_size: (answer: bigint) => number, pdfblood_take: (answer: bigint, at: number, size: number) => number, __blood_last_trap_ptr?: () => number, __wasm_call_ctors?: () => void }} Engine */
/** @typedef {{ compile: () => Promise<WebAssembly.Module> | WebAssembly.Module, pages: number, most: number, whole?: number }} Place `pages`: what the module
 *   begins with, of 64 KiB; `most`: how many bytes it may grow to when the caller does not say; `whole`: how many it and the files that go in may
 *   take together, where the place ends a program that takes more */

const PAGE = 65536
/** An instance that has grown beyond this is let go: memory of WebAssembly never gets smaller. */
const LARGE = 64 << 20

/** How long, in milliseconds, calls may follow one another before others in this thread get their turn: three pictures of a screen. */
const BUSY = 50
/** How many pages are read ahead at most. A run is over at once here, and what it gives is held until it is asked for. */
const AHEAD = 32

/** The number with which Blood says that there was no more memory. */
const OUT_OF_MEMORY = 7
class NoMemory extends Error {}

const encoder = new TextEncoder()
// a byte order mark stays, as it does with the Buffer of Node.js
const decoder = new TextDecoder('utf-8', { ignoreBOM: true })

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

/** The number that the module has for standard output. */
const OUTPUT = 0xfffffffd

/** What comes out for one file. Pieces lie together in blocks; the second one has room for as much as went in, since most files come out no larger. */
class Pieces {
  /** @param {number} expected */
  constructor (expected = 0) {
    this.expected = expected
    /** @type {Uint8Array[]} */
    this.blocks = []
    this.used = 0
    this.size = 0
  }

  /** @param {Uint8Array} piece in the memory of the module */
  push (piece) {
    this.size += piece.length
    const last = this.blocks.at(-1)
    if (last !== undefined && this.used + piece.length <= last.length) {
      last.set(piece, this.used)
      this.used += piece.length
      return
    }
    // what stays free of a block is cut off
    if (last !== undefined && this.used < last.length) this.blocks[this.blocks.length - 1] = last.subarray(0, this.used)
    // The first blocks are small, for most answers are. Memory that nothing is written into costs nothing yet.
    const block = new Uint8Array(Math.max(piece.length, this.size < BLOCK ? Math.min(BLOCK, 4 * this.size) : this.expected - this.size + BLOCK, BLOCK / 16))
    block.set(piece)
    this.blocks.push(block)
    this.used = piece.length
  }

  /** What was written, to be read again. @returns {Uint8Array} */
  whole () {
    const all = this.joined()
    this.blocks = [all]
    this.used = all.length
    return all
  }

  /** All of it, in memory of its own. Each block goes when it was copied. */
  joined () {
    const { blocks, size } = this
    this.blocks = []
    const last = blocks.at(-1)
    if (last === undefined) return new Uint8Array(0)
    // what is there before the largest one is moved to its front, where there is room for it
    const before = size - this.used
    if (before + this.used <= last.length && 'transfer' in last.buffer) {
      if (before > 0) {
        last.copyWithin(before, 0, this.used)
        let at = 0
        for (const block of blocks.slice(0, -1)) {
          last.set(block, at)
          at += block.length
        }
      }
      // cut to its size where it is, and not copied
      return new Uint8Array(/** @type {any} */ (last.buffer).transfer(size))
    }
    const all = new Uint8Array(size)
    let at = 0
    for (const block of blocks) {
      const part = block.subarray(0, size - at)
      all.set(part, at)
      at += part.length
    }
    return all
  }
}
const BLOCK = 1 << 20

/** The command refuses less. */
const LEAST = 64 << 20

/** @param {Place} place */
module.exports = (place) => {
  const files = new Files()
  /** @type {Promise<WebAssembly.Module> | null} */
  let compiling = null
  /** how long the engine has worked since others had their turn */
  let busy = 0
  /** the end of the last call that was asked for @type {Promise<unknown>} */
  let last = Promise.resolve()
  /** @type {{ engine: Engine, most: number } | null} */
  let ready = null
  /** Memory of an instance that was let go, wiped, for the next one: so many calls that fail do not each ask the place for more.
   * @type {{ memory: WebAssembly.Memory, most: number } | null} */
  let spare = null
  /** The files of the call that runs, by the numbers that the module gives them. They stay here: it asks for what it reads, and hands out
   * what it writes, so that it never holds more than the document that it works on.
   * @type {{ given: Uint8Array[], files: Map<number, Uint8Array>, made: Map<number, Pieces> }} */
  let host = { given: [], files: new Map(), made: new Map() }

  /** One for all calls; when it could not be had, the next call tries again. */
  function compiled () {
    compiling ??= (async () => await place.compile())().catch((error) => {
      compiling = null
      throw new PdfbloodError(`pdfblood.wasm cannot be loaded: ${error instanceof Error ? error.message : error}`, 'missing_program', null, { cause: error })
    })
    return compiling
  }

  /** This instance is not used again, and nothing of what it worked on stays in its memory: papers of two people can follow each other. */
  function letGo () {
    if (ready === null) return
    const { engine: { memory }, most } = ready
    ready = null
    new Uint8Array(memory.buffer).fill(0)
    if (memory.buffer.byteLength <= LARGE) spare = { memory, most }
  }

  /** What `work` gives, when all that was asked for before is done: each call has the engine for itself, also while it is made.
   * @template T @param {() => Promise<T>} work @returns {Promise<T>} */
  function inTurn (work) {
    const mine = last.then(work)
    last = mine.catch(() => {})
    return mine
  }

  /** The instance for a call that may take so many bytes. @param {WebAssembly.Module} module @param {number} bytes */
  async function engineFor (module, bytes) {
    // four gigabytes are the most that there can be
    const most = Math.min(65536, Math.max(place.pages, Math.floor(bytes / PAGE)))
    if (ready !== null && ready.most === most) return ready.engine
    letGo()
    for (let wait = 10; ; wait *= 3) {
      try {
        const memory = spare?.most === most ? spare.memory : new WebAssembly.Memory({ initial: place.pages, maximum: most })
        spare = null
        const engine = await engineIn(module, memory)
        ready = { engine, most }
        return engine
      } catch (cause) {
        if (!(cause instanceof RangeError)) throw new PdfbloodError(`pdfblood.wasm cannot be started: ${cause instanceof Error ? cause.message : cause}`, 'cannot_start', null, { cause })
        if (wait > 1000) throw new PdfbloodError(`there is no room for pdfblood.wasm here: ${cause.message}`, 'limit_exceeded', null, { cause })
      }
      // memory that nobody uses any more is taken back while nothing else goes on
      await new Promise((resolve) => { setTimeout(resolve, wait) })
    }
  }

  /** A new instance. Never by `new WebAssembly.Instance`: in the thread of a page Chromium refuses that for a module of more than 8 MB.
   * @param {WebAssembly.Module} module @param {WebAssembly.Memory} memory @returns {Promise<Engine>} */
  async function engineIn (module, memory) {
    const env = {
      memory,
      /** @param {number} index @param {number} file */
      pdfblood_host_given (index, file) { host.files.set(file >>> 0, /** @type {Uint8Array} */ (host.given[index])) },
      /** @param {number} file */
      pdfblood_host_size: (file) => host.files.get(file >>> 0)?.length ?? host.made.get(file >>> 0)?.size ?? -1,
      /** @param {number} file @param {number} at @param {number} into @param {number} n */
      pdfblood_host_read (file, at, into, n) {
        const data = host.files.get(file >>> 0) ?? /** @type {Pieces} */ (host.made.get(file >>> 0)).whole()
        new Uint8Array(memory.buffer).set(data.subarray(at >>> 0, (at >>> 0) + (n >>> 0)), into >>> 0)
      },
      /** @param {number} file @param {number} from @param {number} n */
      pdfblood_host_write (file, from, n) {
        const one = file >>> 0
        let pieces = host.made.get(one)
        if (pieces === undefined) host.made.set(one, pieces = new Pieces(host.given.reduce((sum, data) => sum + data.length, 0)))
        pieces.push(new Uint8Array(memory.buffer, from >>> 0, n >>> 0))
      }
    }
    const { exports } = await WebAssembly.instantiate(module, { env })
    const engine = /** @type {Engine} */ (/** @type {unknown} */ ({ ...exports, memory }))
    engine.__wasm_call_ctors?.()
    return engine
  }

  /** Why the engine has stopped: the number that it leaves behind, or 0. @param {Engine} engine */
  function lastFault (engine) {
    const at = (engine.__blood_last_trap_ptr?.() ?? 0) >>> 0
    return at === 0 ? 0 : new DataView(engine.memory.buffer).getUint8(at) & 127
  }

  /** How many bytes the module may take for a call. @param {[string, Uint8Array][]} given @param {string | number | undefined} most */
  function limitOf (given, most) {
    const wanted = sizeOf(most)
    let limit = wanted === null || wanted < LEAST ? place.most : wanted
    if (wanted === null && place.whole !== undefined) {
      // twice: the bytes of the caller, and the copy that `open` makes or the result
      const files = 2 * given.reduce((sum, [, data]) => sum + data.length, 0)
      limit = Math.min(limit, place.whole - files)
      if (limit < files / 2 + place.pages * PAGE) {
        throw new PdfbloodError(`a file of ${Math.floor(files / 2 / 1048576)} MB is too large for the memory that there is here`, 'limit_exceeded')
      }
    }
    return limit
  }

  /** One command over files in memory.
   * @param {Engine} engine @param {number} limit @param {string[]} args @param {string} password @param {[string, Uint8Array][]} given */
  function command (engine, limit, args, password, given) {
    const request = new Writer()
    request.number(args.length)
    for (const arg of args) request.bytes(arg)
    request.bytes(password)
    request.number(given.length)
    for (const [name] of given) request.bytes(name)
    host = { given: given.map(([, data]) => data), files: new Map(), made: new Map() }
    /** @type {Uint8Array[]} */
    const answers = []
    /** @type {[string, Uint8Array][]} */
    const made = []
    try {
      const start = engine.blood_alloc(request.size, 16) >>> 0
      if (start === 0) throw new NoMemory()
      let end = start
      const memory = new Uint8Array(engine.memory.buffer)
      for (const part of request.parts) {
        memory.set(part, end)
        end += part.length
      }
      const answer = engine.pdfblood_run(start, request.size)
      engine.blood_free(start, request.size)
      const size = engine.pdfblood_size(answer) >>> 0
      const room = engine.blood_alloc(size, 16) >>> 0
      if (room === 0 || engine.pdfblood_take(answer, room, size) === 0) throw new NoMemory()
      const view = new DataView(engine.memory.buffer)
      let from = room
      const next = () => {
        const length = view.getUint32(from, true)
        // a piece of memory of its own: that of the engine goes on to the next call
        const bytes = new Uint8Array(engine.memory.buffer, from + 4, length).slice()
        from += 4 + length
        return bytes
      }
      answers.push(next(), next())
      while (from < room + size) {
        const name = decoder.decode(next())
        made.push([name, (host.made.get(view.getUint32(from, true)) ?? new Pieces()).joined()])
        from += 4
      }
      engine.blood_free(room, size)
    } catch (cause) {
      // Whatever went wrong inside, this instance is not used again: the next call gets one that is as new.
      const fault = lastFault(engine)
      letGo()
      if (cause instanceof NoMemory || (fault === OUT_OF_MEMORY && (cause instanceof WebAssembly.RuntimeError || cause instanceof RangeError))) {
        throw new PdfbloodError(`this takes more than ${Math.floor(limit / 1048576)} MB of memory (maxMemory allows more)`, 'limit_exceeded', null, { cause })
      }
      // Every place has a stack of its own beside that of the module, and nobody can widen it. Firefox has a name of its own for this.
      if (cause instanceof RangeError || (cause instanceof Error && cause.name === 'InternalError')) {
        throw new PdfbloodError('this is nested too deeply for the stack that there is here', 'limit_exceeded', null, { cause })
      }
      if (cause instanceof WebAssembly.RuntimeError) {
        throw new PdfbloodError(`pdfblood itself failed on this. Please report it (${cause.message}, ${fault})`, 'internal_error', null, { cause })
      }
      throw cause
    } finally {
      // nothing of a call stays
      const { made: pieces } = host
      host = { given: [], files: new Map(), made: new Map() }
      const out = pieces.get(OUTPUT)
      if (out !== undefined) host.made.set(OUTPUT, out)
    }
    // of names and passwords nothing waits for the next call; other papers go when their memory is large, for it never gets smaller
    if (args[0] === 'redact' || args[0] === 'pii' || password !== '' || engine.memory.buffer.byteLength > LARGE) letGo()
    const out = host.made.get(OUTPUT)?.joined() ?? new Uint8Array(0)
    host.made.clear()
    return { status: /** @type {Uint8Array} */ (answers[0])[0] ?? 1, out, errors: /** @type {Uint8Array} */ (answers[1]), made }
  }

  class Run {
    /** `into`: the folder for new files, which stands behind the last `-o`; `most`: the most memory that the caller allows.
     * @param {string[]} args @param {{ input?: Uint8Array | null, password?: string | undefined, writes?: boolean, fonts?: string | null, release?: () => void, owner?: any,
     *   among?: Set<any>, into?: string | null, most?: string | number | undefined }} [options] */
    constructor (args, { input = null, password = '', fonts = null, among = new Set(), into = null, most } = {}) {
      if (password.includes('\0')) throw errorOf('encrypted', 'the password does not open the document')
      if (args.some((one) => one.includes('\0'))) throw errorOf('usage', 'an option or a name holds a character with the code 0')
      this.args = args
      this.password = password
      this.input = input
      this.fonts = fonts
      this.into = into
      this.most = most
      this.among = among
      among.add(this)
      this.gaveWay = false
      this.stopped = false
      /** @type {Uint8Array | null} what it printed when it was given up: here it is over by then, or never began */
      this.report = null
      /** @type {{ out: Uint8Array, said: Said[], errors: string, status: number } | null} */
      this.done = null
      this.at = 0
    }

    async work () {
      if (this.stopped) throw new PdfbloodError('stopped', 'closed')
      if (this.done !== null) return this.done
      const module = await compiled()
      if (this.stopped) throw new PdfbloodError('stopped', 'closed')
      // the folder for new files has one name inside
      const args = [...this.args]
      const folder = this.into
      const to = args.lastIndexOf('-o') + 1
      if (folder !== null) args[to] = '/out'
      // a PDF for standard output would be held back in the module until it is whole; as a file it leaves piece by piece
      const alone = folder === null && to > 0 && args[to] === '-'
      if (alone) args[to] = '/out/-'
      const given = files.of(args)
      if (this.input !== null) given.push(['-', this.input])
      if (this.fonts !== null) {
        const inside = `${this.fonts}/`
        for (const [name, data] of files.held) if (name.startsWith(inside)) given.push([`/fonts/${name.slice(inside.length)}`, data])
      }
      const answers = await inTurn(async () => {
        // many calls can be asked for at once: others get their turn between them too
        await take(undefined)
        if (this.stopped) throw new PdfbloodError('stopped', 'closed')
        const limit = limitOf(given, this.most)
        const engine = await engineFor(module, limit)
        if (this.stopped) throw new PdfbloodError('stopped', 'closed')
        const start = performance.now()
        try {
          return command(engine, limit, args, this.password, given)
        } finally {
          busy += performance.now() - start
        }
      })
      let { status, out, errors, made } = answers
      let words = decoder.decode(errors)
      if (alone) {
        // what it tells of the PDF comes beside its messages, as with the program
        const told = decoder.decode(out)
        if (told.startsWith('{')) words += told
        out = made.find(([name]) => name === '-')?.[1] ?? new Uint8Array(0)
      } else for (const [name, data] of made) files.held.set(`${folder}/${name}`, data)
      this.done = { out, said: parse(words), errors: words, status }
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
      const { out, said, errors, status } = await this.work()
      this.among.delete(this)
      return { out: this.at === 0 ? out : out.slice(this.at), said, errors, status, signal: null }
    }

    ask () {}

    async stop () {
      this.stopped = true
      this.among.delete(this)
      this.done = null
      this.input = null
    }
  }

  /** @param {AbortSignal | undefined} signal @param {() => void} stop */
  function onAbort (signal, stop) {
    signal?.addEventListener('abort', stop, { once: true })
    return () => { signal?.removeEventListener('abort', stop) }
  }

  /** One after another, for each has the whole of this thread. Others get their turn when that has lasted, such as the timer of a signal.
   * @param {AbortSignal | undefined} signal */
  async function take (signal) {
    if (busy > BUSY) {
      busy = 0
      await new Promise((resolve) => { setTimeout(resolve, 0) })
    }
    signal?.throwIfAborted()
    return () => {}
  }

  /** @param {number} count */
  function setConcurrency (count) {
    if (!Number.isInteger(count) || count < 1) throw new UsageError('setConcurrency takes a whole number from 1', 'usage')
  }

  /** @returns {string} */
  function findProgram () {
    throw new PdfbloodError('there is no program here: pdfblood runs as WebAssembly', 'cannot_start')
  }

  /** @param {unknown} _ @param {string} what @returns {never} */
  function pathOf (_, what) {
    throw new UsageError(`${what} is a path, and there are no files here: give bytes, and take the bytes that come back`, 'usage')
  }

  /** @param {unknown} source @returns {Promise<{ path: null, data: Uint8Array, mark: null }>} */
  async function readSource (source) {
    const data = viewOf(source)
    if (data !== null) return { path: null, data, mark: null }
    if (typeof source === 'string' || source instanceof URL) return pathOf(source, 'the source')
    throw new TypeError('a PDF is given as a Uint8Array or an ArrayBuffer')
  }

  /** @param {{ maxMemory?: string | number | undefined }} options */
  const memory = ({ maxMemory }) => maxMemory === undefined ? [] : ['--max-memory', String(maxMemory)]

  /** Passes messages on; what is missing is never passed over in silence.
   * @param {Message[]} fresh those that were not said yet @param {Message[]} all @param {Pick<RunOptions, 'strict' | 'onWarning'>} options
   * @param {string[]} [loud] what is said without a listener too, though nothing is missing */
  function tell (fresh, all, { strict, onWarning }, loud = []) {
    for (const message of fresh) {
      if (onWarning) onWarning(message)
      else if (message.partial && !strict) console.warn(`pdfblood: ${message.text}`)
    }
    // one for each call
    const quiet = onWarning ? [] : fresh.filter((m) => !m.partial && loud.includes(m.text)).map((m) => m.text)
    if (quiet.length > 0) console.warn(`pdfblood: ${quiet.join('; ')}`)
    const missing = all.filter((m) => m.partial)
    if (strict && missing.length > 0) throw new PartialError(missing)
  }

  // passwords have no place here
  const runs = { linesOf: null, outside: false, Run, findProgram, setConcurrency, onAbort, take, keep () {}, letGo () {}, folders: new Set(), pathOf, readSource, async sameFile () {}, memory, tell, textOf: (/** @type {Uint8Array} */ bytes) => decoder.decode(bytes), bytesFrom: (/** @type {string} */ text) => encoder.encode(text), nowhere: '/none', atOnce: AHEAD }
  return { runs, node: { fs: files, os: { tmpdir: () => '' }, path } }
}
