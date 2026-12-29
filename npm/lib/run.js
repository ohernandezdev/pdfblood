// Runs the program, beside this process and never through a shell, and reads what it gives.
'use strict'
const { PdfbloodError, UsageError, PartialError, parse, errorOf, errorOfAll } = require('./messages.js')
const { programs: programsOf, kinds } = require('./program.js')

/** @typedef {import('./core').Builtins} Builtins */
/** @typedef {import('./messages').Said} Said */
/** @typedef {import('./index').Message} Message */
/** @typedef {import('./index').RunOptions} RunOptions */

/** How long a program that was asked to end may take to remove what it had begun to write, in milliseconds. */
const PATIENCE = 5000

/** One piece of memory that belongs to the caller alone; small buffers of Node.js share theirs.
 * @param {Uint8Array[]} parts */
function joined (parts) {
  const all = Buffer.allocUnsafeSlow(parts.reduce((sum, part) => sum + part.length, 0))
  let at = 0
  for (const part of parts) {
    all.set(part, at)
    at += part.length
  }
  return all
}

/** @param {Builtins} node */
module.exports = (node) => {
  const { childProcess, fs, os, path, url } = node
  const programs = programsOf(fs, path, node.here, node.resolve)

  // ---- The program ----

  /** @type {string | null} */
  let known = null

  function findProgram () {
    if (process.env.PDFBLOOD_BINARY) return process.env.PDFBLOOD_BINARY
    known ??= programs.find()
    if (known === null) {
      throw new PdfbloodError(programs.missing(kinds(require('../package.json'))).join('\n') +
        '\nin a bundle: leave pdfblood out of it, or put the program beside it, or name it in PDFBLOOD_BINARY', 'missing_program')
    }
    return known
  }

  /** @param {string} program @param {unknown} cause */
  function cannotStart (program, cause) {
    const why = cause instanceof Error ? cause.message : String(cause)
    const code = /** @type {{ code?: unknown }} */ (cause)?.code
    const hint = code === 'EACCES'
      ? ': it has to be executable (chmod +x), on a disk that allows programs'
      : code === 'ENOENT' && program.includes('.asar.unpacked') ? ": it is inside the archive of Electron, and has to stay outside (asarUnpack: '**/pdfblood-*/**')" : ''
    return new PdfbloodError(`the pdfblood program cannot be started${hint} (${why})`, 'cannot_start', null, { cause })
  }

  // ---- Those at work ----

  /** @type {Set<Run>} */
  const working = new Set()
  const leave = () => { for (const run of working) run.kill() }

  class Run {
    /**
     * @param {string[]} args
     * @param {{ input?: Uint8Array | null, password?: string | undefined, writes?: boolean, fonts?: string | null }} [options] `writes`:
     *   it makes files, and is asked to end instead of being killed, so that it can take back what it has begun; `fonts`: a folder that
     *   takes the place of the fonts of the computer
     */
    constructor (args, { input = null, password, writes = false, fonts = null } = {}) {
      this.writes = writes
      this.ended = false
      this.held = true
      /** @type {number | null} */
      this.status = null
      /** @type {string | null} */
      this.signal = null
      /** @type {Error | null} */
      this.failure = null
      /** @type {Buffer[]} */
      this.errors = []
      /** @type {Buffer[]} what was read and not asked for yet */
      this.parts = []
      /** @type {(() => void) | null} */
      this.wake = null
      /** @type {(() => void)[]} */
      this.waiting = []

      // The password goes through the environment: the arguments of a process can be read by every user. That of the command is not ours.
      const env = { ...process.env }
      // Windows takes a name in small letters for the same one
      for (const name of Object.keys(env)) if (name.toUpperCase() === 'PDFBLOOD_PASSWORD') delete env[name]
      if (password) {
        // Node.js would refuse it with an error that holds it
        if (password.includes('\0')) throw errorOf('encrypted', 'the password does not open the document')
        env.PDFBLOOD_PASSWORD = password
      }
      if (fonts !== null) env.PDFBLOOD_FONTS = fonts
      if (args.some((one) => one.includes('\0'))) throw errorOf('usage', 'an option or a name holds a character with the code 0')
      const program = findProgram()
      try {
        this.child = childProcess.spawn(program, args, { stdio: [input === null ? 'ignore' : 'pipe', 'pipe', 'pipe'], env, windowsHide: true })
      } catch (cause) {
        throw cannotStart(program, cause)
      }
      const { child } = this
      if (working.size === 0) process.on('exit', leave)
      working.add(this)

      child.on('error', (cause) => {
        // also a signal that could not be sent; then it is running all the same
        if (child.pid !== undefined) return
        this.failure = cannotStart(program, cause)
        this.over()
      })
      child.on('close', (status, signal) => {
        this.status = status
        this.signal = signal
        this.over()
      })
      // there are no pipes when it did not start for want of them
      child.stderr?.on('data', (part) => this.errors.push(part))
      child.stdout?.on('readable', () => this.stir())
      if (input !== null) {
        // it may end early, and says why
        child.stdin?.on('error', () => {})
        child.stdin?.end(input)
      }
    }

    over () {
      if (this.ended) return
      this.ended = true
      working.delete(this)
      if (working.size === 0) process.removeListener('exit', leave)
      this.stir()
      for (const done of this.waiting.splice(0)) done()
    }

    stir () {
      const { wake } = this
      this.wake = null
      wake?.()
    }

    /** More of the output, or null at its end. What nobody asks for stays in the pipe, and the program waits.
     * @returns {Promise<Buffer | null>} */
    async more () {
      for (;;) {
        const part = this.child.stdout?.read()
        if (part) return part
        if (this.ended) return null
        await new Promise((resolve) => { this.wake = () => resolve(undefined) })
      }
    }

    /** One line without its end, or null when there is no whole one. @returns {Promise<string | null>} */
    async line () {
      const parts = this.parts
      this.parts = []
      let part = parts.pop() ?? await this.more()
      while (part !== null) {
        const end = part.indexOf(10)
        if (end >= 0) {
          if (end + 1 < part.length) this.parts = [part.subarray(end + 1)]
          parts.push(part.subarray(0, end))
          return Buffer.concat(parts).toString('utf8')
        }
        parts.push(part)
        part = await this.more()
      }
      return null
    }

    /** The rest of the output, once it has ended. */
    async finish () {
      const parts = this.parts
      this.parts = []
      for (let part = await this.more(); part !== null; part = await this.more()) parts.push(part)
      if (this.failure) throw this.failure
      return { out: joined(parts), said: parse(Buffer.concat(this.errors).toString('utf8')), status: this.status, signal: this.signal }
    }

    /** Whether this process waits for it. One that has read ahead must not keep a process alive that is done.
     * @param {boolean} wanted */
    hold (wanted) {
      const { child } = this
      if (wanted === this.held) return
      this.held = wanted
      for (const one of /** @type {{ ref?: () => void, unref?: () => void, destroyed?: boolean }[]} */ ([child, child.stdout, child.stderr, child.stdin])) {
        // a pipe that is closed would remember each of these until it is opened, which it never is
        if (!one || one.destroyed) continue
        if (wanted) one.ref?.()
        else one.unref?.()
      }
    }

    kill () {
      this.child.kill(this.writes ? 'SIGTERM' : 'SIGKILL')
    }

    /** Ends it, whatever it is doing, and waits until it is gone. */
    async stop () {
      if (this.ended) return
      this.hold(true)
      this.kill()
      this.child.stdin?.destroy()
      this.child.stdout?.destroy()
      const timer = this.writes ? setTimeout(() => this.child.kill('SIGKILL'), PATIENCE) : undefined
      await new Promise((resolve) => this.waiting.push(() => resolve(undefined)))
      clearTimeout(timer)
    }
  }

  // ---- Giving up ----

  /** @type {WeakMap<AbortSignal, Set<() => void>>} */
  const waitingFor = new WeakMap()

  /** Calls `stop` when the signal comes, until what this gives is called. One listener serves all: a signal can be that of a whole
   * server, and Node.js warns of more than ten. @param {AbortSignal | undefined} signal @param {() => void} stop */
  function onAbort (signal, stop) {
    if (signal === undefined) return () => {}
    let all = waitingFor.get(signal)
    if (all === undefined) {
      const fresh = all = new Set()
      waitingFor.set(signal, fresh)
      signal.addEventListener('abort', () => { for (const one of [...fresh]) one() }, { once: true })
    }
    all.add(stop)
    return () => { all.delete(stop) }
  }

  // ---- How many at once ----

  let most = Math.max(2, os.availableParallelism?.() ?? os.cpus().length)
  let busy = 0
  /** @type {Set<() => void>} in the order they came */
  const queue = new Set()

  function next () {
    for (const start of queue) {
      if (busy >= most) return
      queue.delete(start)
      busy++
      start()
    }
  }

  /** Does something when it is its turn. Nothing that has a turn waits for another one.
   * @template T @param {AbortSignal | undefined} signal @param {() => Promise<T>} work @returns {Promise<T>} */
  async function turn (signal, work) {
    signal?.throwIfAborted()
    if (busy < most) busy++
    else {
      await new Promise((resolve, reject) => {
        const start = () => {
          forget()
          resolve(undefined)
        }
        const forget = onAbort(signal, () => {
          queue.delete(start)
          reject(signal?.reason)
        })
        queue.add(start)
      })
    }
    try {
      return await work()
    } finally {
      busy--
      next()
    }
  }

  /** @param {number} count */
  function setConcurrency (count) {
    if (!Number.isInteger(count) || count < 1) throw new UsageError('setConcurrency takes a whole number from 1', 'usage')
    most = count
    next()
  }

  // ---- What goes in ----

  /** @param {unknown} value @param {string} what @returns {string} */
  function pathOf (value, what) {
    if (value instanceof URL) return url.fileURLToPath(value)
    if (typeof value !== 'string') throw new TypeError(`${what} is a path or a file: URL`)
    if (value === '') throw new UsageError(`${what} is empty`, 'usage')
    return value
  }

  /** The full path of a file that can be read, or the bytes.
   * @param {unknown} source @returns {Promise<{ path: string, data: null } | { path: null, data: Uint8Array }>} */
  async function readSource (source) {
    if (source instanceof Uint8Array) return { path: null, data: source }
    // also one of another realm, as in tests that run in a sandbox
    if (ArrayBuffer.isView(source)) return { path: null, data: new Uint8Array(source.buffer, source.byteOffset, source.byteLength) }
    if (source instanceof ArrayBuffer || Object.prototype.toString.call(source) === '[object ArrayBuffer]') return { path: null, data: new Uint8Array(/** @type {ArrayBuffer} */ (source)) }
    if (typeof source !== 'string' && !(source instanceof URL)) throw new TypeError('a PDF is given as a path, a file: URL, a Buffer, a Uint8Array or an ArrayBuffer')
    // later calls read the file again, wherever the process has gone meanwhile
    const full = path.resolve(pathOf(source, 'the source'))
    const file = await fs.promises.open(full, 'r')
    try {
      // a pipe can be read only once; reading a folder says what is wrong
      return (await file.stat()).isFile() ? { path: full, data: null } : { path: null, data: await file.readFile() }
    } finally {
      await file.close()
    }
  }

  /** @param {{ maxMemory?: string | number | undefined }} options */
  const memory = ({ maxMemory }) => maxMemory === undefined ? [] : ['--max-memory', String(maxMemory)]

  // ---- What there is to say ----

  /** Passes messages on; what is missing is never passed over in silence.
   * @param {Message[]} fresh those that were not said yet @param {Message[]} all @param {Pick<RunOptions, 'strict' | 'onWarning'>} options */
  function tell (fresh, all, { strict, onWarning }) {
    for (const message of fresh) {
      if (onWarning) onWarning(message)
      else if (message.partial && !strict) process.emitWarning(message.text, { type: 'PdfbloodWarning', code: message.code ?? 'partial' })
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

  /** @param {Uint8Array} bytes */
  const textOf = (bytes) => Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength).toString('utf8')
  /** A folder that is not there and never will be: nothing can lie below something that is a file itself. */
  const nowhere = path.join(process.execPath, 'none')

  return { Run, findProgram, setConcurrency, onAbort, turn, pathOf, readSource, memory, tell, messagesOf, errorOfAll, textOf, nowhere, ahead: Infinity }
}
