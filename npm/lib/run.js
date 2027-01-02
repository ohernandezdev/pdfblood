// Runs the program, beside this process and never through a shell, and reads what it gives.
'use strict'
const { PdfbloodError, UsageError, PartialError, parse, errorOf, sizeOf, viewOf } = require('./messages.js')
const { programs: programsOf, kinds } = require('./program.js')

/** @typedef {import('./core').Builtins} Builtins */
/** @typedef {import('./index').Message} Message */
/** @typedef {import('./index').RunOptions} RunOptions */
/** @typedef {import('./core').Waiter} Waiter */
/** @typedef {import('./core').Owner} Owner */
/** @typedef {import('./core').Reading} Reading */
/** @typedef {import('./core').Read} Read */

/** How long a program that was asked to end may take to remove what it had begun to write, in milliseconds. */
const PATIENCE = 5000
/** How far a program may be ahead of the caller, in bytes of its output. Most files are read to their end within this, and their program is
 * gone; and one that has to give way to others has done enough by then that it is worth its start. */
const AHEAD = 256 * 1024
/** How long a program that is ahead keeps its place while others wait for one, in milliseconds. To start it again takes three, and
 * 25 on Windows: about as long, so that a caller who comes back soon finds it at work and one who does not holds up nobody. */
const GRACE = 20
/** The largest file that the program takes. */
const LARGEST = 1 << 30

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

/** Text of more than half a gigabyte is more than a string holds. @param {Uint8Array} bytes */
function textOf (bytes) {
  try {
    return Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength).toString('utf8')
  } catch (cause) {
    throw new PdfbloodError('this is more text than a string can hold: ask for it page by page', 'limit_exceeded', null, { cause })
  }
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
    if (code === 'E2BIG' || code === 'ENAMETOOLONG') return errorOf('usage', 'the options, the password and the names of files are longer together than this computer allows for a program')
    const hint = code === 'EACCES'
      ? ': it has to be executable (chmod +x), on a disk that allows programs'
      : code === 'ENOENT' && program.includes('.asar.unpacked') ? ": it is inside the archive of Electron, and has to stay outside (asarUnpack: '**/pdfblood-*/**')" : ''
    return new PdfbloodError(`the pdfblood program cannot be started${hint} (${why})`, 'cannot_start', null, { cause })
  }

  // ---- What has to go when this process ends ----

  /** @type {Set<Run>} */
  const working = new Set()
  /** @type {Set<string>} those with files of calls that are not over */
  const folders = new Set()

  function leave () {
    for (const run of working) run.kill()
    // the programs were told to end, and on a busy computer it takes them a moment: meanwhile they may still put a file there
    const end = performance.now() + PATIENCE
    for (const folder of folders) {
      for (;;) {
        try {
          fs.rmSync(folder, { recursive: true, force: true })
        } catch { /* as below */ }
        // From Node.js 24 on it stops without an error when a file gets another name meanwhile
        if (!fs.existsSync(folder) || performance.now() > end) break
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 5)
      }
    }
  }

  /** @template T @param {Set<T>} among @param {T} one */
  function keep (among, one) {
    if (working.size + folders.size === 0) process.on('exit', leave)
    among.add(one)
  }

  /** @template T @param {Set<T>} among @param {T} one */
  function letGo (among, one) {
    if (among.delete(one) && working.size + folders.size === 0) process.removeListener('exit', leave)
  }

  // ---- One program ----

  /** Its result is only what `finish` gives, or a whole line. Whatever else ends it, `finish` throws: it was stopped, its output broke off, or
   * it did not get all of its input. */
  class Run {
    /**
     * @param {string[]} args
     * @param {{ input?: Uint8Array | null, password?: string | undefined, writes?: boolean, fonts?: string | null, release?: () => void,
     *   owner?: Owner | null, among?: Set<any>, into?: string | null, most?: string | number | undefined, secret?: Uint8Array | null, tells?: boolean, before?: Uint8Array[] }} [options]
     *   `writes`: it makes files where the caller wants them, and is asked to end instead of being killed, so that it can take back what it
     *   has begun; `fonts`: a folder that takes the place of the fonts of the computer; `release`: gives back its place among the programs;
     *   `owner`: the PDF that it belongs to; `among`: a set that it is in while it runs; `secret`: lines with passwords, which go in before
     *   `input`; `before`: lists that go in before it, one behind the other; `tells`: what it says at the end is read also when it was given up, and `report` has it
     */
    constructor (args, { input = null, password, writes = false, fonts = null, release = () => {}, owner = null, among = new Set(), secret = null, tells = false, before = [] } = {}) {
      this.tells = tells
      /** @type {Buffer | null} */
      this.report = null
      this.writes = writes
      this.owner = owner
      this.among = among
      this.release = release
      /** it is gone, and so are its pipes */
      this.ended = false
      /** all that it wrote was read */
      this.whole = false
      /** somebody has given it up */
      this.stopped = false
      /** it was ended because others waited; its whole lines are still good */
      this.gaveWay = false
      /** it did not take all of its input */
      this.cut = false
      this.leaving = false
      this.asked = true
      this.since = 0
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
      this.size = 0
      /** @type {(() => void)[]} */
      this.waiting = []
      try {
        this.child = this.start(args, input, password, fonts, secret, before)
      } catch (error) {
        release()
        throw error
      }
    }

    /** @param {string[]} args @param {Uint8Array | null} input @param {string | undefined} password @param {string | null} fonts @param {Uint8Array | null} secret @param {Uint8Array[]} before */
    start (args, input, password, fonts, secret, before) {
      // The password goes through the environment: the arguments of a process can be read by every user. That of the command is not ours.
      // that somebody waits: else it would go on, and write its file, after this process has been ended
      /** @type {Record<string, string | undefined>} */
      const env = { ...process.env, PDFBLOOD_ATTENDED: '1' }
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
      // A pipe ends in the same way when all of the bytes were sent and when this process was ended in the middle. The program is to know the
      // difference: it must not take a part for the whole, and put that in the place of a file.
      const parts = input === null ? before : [...before, input]
      const words = parts.length === 0 ? args : ['--stdin-bytes', parts.map((part) => part.byteLength).join(), ...args]
      /** @type {import('node:child_process').ChildProcess} */
      let child
      try {
        child = childProcess.spawn(program, words, { stdio: [parts.length === 0 && secret === null ? 'ignore' : 'pipe', 'pipe', 'pipe'], env, windowsHide: true })
      } catch (cause) {
        throw cannotStart(program, cause)
      }
      keep(working, this)
      this.among.add(this)

      child.on('error', (cause) => {
        // also a signal that could not be sent; then it is running all the same
        if (child.pid !== undefined) return
        this.failure ??= cannotStart(program, cause)
        this.over()
      })
      child.on('exit', () => {
        // One that ended by itself is gone with all that belongs to it. Of one that was killed a second process is left for a moment.
        if (!this.leaving) this.makeRoom()
      })
      child.on('close', (status, signal) => {
        this.status = status
        this.signal = signal
        this.over()
      })
      // there are no pipes when it did not start for want of them
      child.stderr?.on('data', (part) => this.errors.push(part))
      child.stderr?.on('error', () => {})
      child.stdout?.on('readable', () => this.pull())
      child.stdout?.on('end', () => { this.whole = true })
      // then the end never comes
      child.stdout?.on('error', () => {})
      if (parts.length > 0 || secret !== null) {
        // it may end early, and says why; but it cannot have done its work then
        child.stdin?.on('error', () => { this.cut = true })
        try {
          if (secret !== null) child.stdin?.write(secret)
          for (const part of parts) child.stdin?.write(part)
          child.stdin?.end()
        } catch (cause) {
          // memory that was given to another thread meanwhile
          this.failure = new PdfbloodError('the bytes are not there any more', 'usage', null, { cause })
          this.leaving = true
          this.writes = false
          child.stdin?.destroy()
          child.kill('SIGKILL')
          leaving++
        }
      }
      return child
    }

    makeRoom () {
      if (this.leaving) leaving--
      this.leaving = false
      ahead.delete(this)
      this.release()
    }

    over () {
      if (this.ended) return
      this.ended = true
      letGo(working, this)
      this.among.delete(this)
      this.makeRoom()
      this.stir()
    }

    stir () {
      for (const go of this.waiting.splice(0)) go()
    }

    /** Until something has changed. */
    async news () {
      await new Promise((resolve) => this.waiting.push(() => resolve(undefined)))
    }

    /** Takes what has come. When nobody asks, what goes beyond `AHEAD` stays in the pipe, and the program waits. */
    pull () {
      const pipe = this.child.stdout
      while (pipe && (!this.stopped || this.tells) && (this.asked || this.size < AHEAD)) {
        const part = pipe.read()
        if (part === null) break
        this.parts.push(part)
        this.size += part.length
      }
      this.stir()
    }

    /** One line without its end, or null when there is no more whole one. @returns {Promise<string | null>} */
    async line () {
      const { parts } = this
      let i = 0
      for (;;) {
        for (; i < parts.length; i++) {
          const last = /** @type {Buffer} */ (parts[i])
          const end = last.indexOf(10)
          if (end < 0) continue
          const line = parts.splice(0, i + 1)
          this.size -= line.reduce((sum, part) => sum + part.length, 0)
          if (end + 1 < last.length) {
            parts.unshift(last.subarray(end + 1))
            this.size += last.length - end - 1
          }
          line[i] = last.subarray(0, end)
          return textOf(line.length === 1 ? /** @type {Buffer} */ (line[0]) : Buffer.concat(line))
        }
        if (this.ended || this.stopped || this.gaveWay) return null
        this.pull()
        if (i === parts.length) await this.news()
      }
    }

    /** So many bytes, in memory of their own; null when it ended before. @param {number} count */
    async take (count) {
      const all = Buffer.allocUnsafeSlow(count)
      let at = 0
      for (;;) {
        while (at < count && this.parts.length > 0) {
          const part = /** @type {Buffer} */ (this.parts.shift())
          const own = part.subarray(0, count - at)
          all.set(own, at)
          at += own.length
          this.size -= own.length
          if (own.length < part.length) this.parts.unshift(part.subarray(own.length))
        }
        if (at === count) return all
        if (this.ended || this.stopped || this.gaveWay) return null
        this.pull()
        if (this.parts.length === 0) await this.news()
      }
    }

    /** The rest of the output, once it has ended, and how. */
    async finish () {
      this.pull()
      while (!this.ended) await this.news()
      if (this.tells) this.report = joined(this.parts)
      if (this.failure) throw this.failure
      if (this.stopped || this.gaveWay) throw new PdfbloodError('the program was stopped', 'closed')
      const { status, signal } = this
      const errors = textOf(Buffer.concat(this.errors))
      if (status === 2 && /^pdfblood: error\[usage\]: unknown command /m.test(errors)) {
        throw new PdfbloodError('the pdfblood program is older than this library: install both in the same version, or look at PDFBLOOD_BINARY', 'cannot_start')
      }
      const well = status === 0 || status === 6
      if (well && this.cut) throw new PdfbloodError('pdfblood did not take all of the bytes', 'io_error')
      if (well && !this.whole) throw new PdfbloodError('the output of pdfblood broke off', 'io_error')
      return { out: joined(this.parts.splice(0)), said: parse(errors), errors, status, signal }
    }

    /** Whether somebody waits for it. When nobody does it may work ahead; but it does not keep this process alive, and gives way to others.
     * @param {boolean} asked */
    ask (asked) {
      if (asked === this.asked) return
      this.asked = asked
      // somebody always waits for one that is about to go: its place, if nothing else
      if (this.ended || (!asked && this.leaving)) return
      const { child } = this
      for (const one of /** @type {{ ref?: () => void, unref?: () => void, destroyed?: boolean }[]} */ ([child, child.stdout, child.stderr, child.stdin])) {
        // a pipe that is closed would remember each of these until it is opened, which it never is
        if (!one || one.destroyed) continue
        try {
          if (asked) one.ref?.()
          else one.unref?.()
        } catch { /* Deno does not take this for a program that has just ended */ }
      }
      if (asked) ahead.delete(this)
      else {
        this.since = performance.now()
        // unless it has ended already, and only its output is still here
        if (child.exitCode === null && child.signalCode === null && !this.leaving) ahead.add(this)
        this.pull()
        if (queue.size > 0) next()
      }
    }

    kill () {
      this.child.kill(this.writes ? 'SIGTERM' : 'SIGKILL')
    }

    end () {
      if (!this.leaving && this.child.exitCode === null && this.child.signalCode === null) {
        this.leaving = true
        leaving++
      }
      ahead.delete(this)
      this.kill()
      this.child.stdin?.destroy()
      if (!this.tells) this.child.stdout?.destroy()
      this.stir()
    }

    /** Ends it because others wait. */
    giveWay () {
      this.gaveWay = true
      // somebody waits until it is gone
      this.ask(true)
      this.end()
    }

    /** Ends it, whatever it is doing, and waits until it is gone. */
    async stop () {
      if (this.ended) return
      this.stopped = true
      this.ask(true)
      this.end()
      const timer = this.writes ? setTimeout(() => this.child.kill('SIGKILL'), PATIENCE) : undefined
      while (!this.ended) await this.news()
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

  // Every program has a place from its start until it is gone, whoever started it. Nobody who has a place waits for another one, but for those that
  // read ahead of their callers, and these give way: so everybody gets one in the end, also loops that wait for one another.

  let most = Math.max(2, os.availableParallelism?.() ?? os.cpus().length)
  let used = 0
  /** how many of those are about to end */
  let leaving = 0
  /** @type {Set<Waiter>} in the order they came */
  const queue = new Set()
  /** @type {Set<Run>} those that nobody waits for right now, the one first that has been so the longest */
  const ahead = new Set()
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer

  function next () {
    for (const waiter of queue) {
      if (used >= most) break
      queue.delete(waiter)
      used++
      waiter.start()
    }
    clearTimeout(timer)
    timer = undefined
    let needed = queue.size + Math.max(0, used - most) - leaving
    let soonest = Infinity
    for (const run of ahead) {
      if (needed <= 0) break
      // who waits for a place for the same PDF does not come back to this one before
      const left = queue.size === 0 || (run.owner?.waiting.size ?? 0) > 0 ? 0 : run.since + GRACE - performance.now()
      if (left > 0) soonest = Math.min(soonest, left)
      else {
        needed--
        run.giveWay()
      }
    }
    if (needed > 0 && soonest < Infinity) timer = setTimeout(next, Math.ceil(soonest))
  }

  /** Waits for a place, and gives what gives it back.
   * @param {AbortSignal | undefined} signal @param {Owner | null} [owner] @returns {Promise<() => void>} */
  async function take (signal, owner = null) {
    signal?.throwIfAborted()
    if (used < most) used++
    else {
      await new Promise((resolve, reject) => {
        const gone = () => {
          forget()
          queue.delete(waiter)
          owner?.waiting.delete(waiter)
        }
        /** @type {Waiter} */
        const waiter = {
          owner,
          start () {
            gone()
            resolve(undefined)
          },
          fail (error) {
            gone()
            reject(error)
          }
        }
        const forget = onAbort(signal, () => waiter.fail(signal?.reason))
        queue.add(waiter)
        owner?.waiting.add(waiter)
        next()
      })
    }
    let held = true
    return () => {
      if (!held) return
      held = false
      used--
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

  /** What comes out of a pipe or a device, which has no size and perhaps no end. It is opened so that nothing waits for it inside the system,
   * where neither a signal nor the end of this process could reach it.
   * @param {import('node:fs/promises').FileHandle} file @param {boolean} pipe @param {Reading} options */
  async function drained (file, pipe, { signal, maxMemory }) {
    const limit = Math.min(sizeOf(maxMemory) ?? LARGEST, LARGEST)
    const piece = Buffer.allocUnsafeSlow(1 << 16)
    /** @type {Buffer[]} */
    const parts = []
    let size = 0
    // a pipe is at its end, too, before somebody has opened it to write
    let begun = !pipe
    let pause = 1
    for (;;) {
      signal?.throwIfAborted()
      let count = 0
      try {
        count = (await file.read(piece, 0, piece.length, null)).bytesRead
        if (count === 0 && begun) return joined(parts)
      } catch (error) {
        if (/** @type {{ code?: unknown }} */ (error).code !== 'EAGAIN') throw error
        begun = true
      }
      if (count > 0) {
        begun = true
        pause = 1
        size += count
        if (size > limit) throw errorOf('limit_exceeded', `more than ${Math.floor(limit / 1048576)} MB came from a pipe or a device`)
        parts.push(Buffer.from(piece.subarray(0, count)))
      } else {
        await new Promise((resolve) => { setTimeout(resolve, pause) })
        pause = Math.min(2 * pause, 20)
      }
    }
  }

  /** What tells a file from another one that takes its place. @param {{ size: number, mtimeMs: number, ino: number }} stat */
  const markOf = ({ size, mtimeMs, ino }) => `${size} ${mtimeMs} ${ino}`

  /** The full path of a file that can be read, or the bytes: those of the caller, not a copy.
   * @param {unknown} source @param {Reading} options @returns {Promise<Read>} */
  async function readSource (source, options) {
    const data = viewOf(source)
    if (data !== null) return { path: null, data, mark: null }
    if (typeof source !== 'string' && !(source instanceof URL)) throw new TypeError('a PDF is given as a path, a file: URL, a Buffer, a Uint8Array or an ArrayBuffer')
    // later calls read the file again, wherever the process has gone meanwhile
    const full = path.resolve(pathOf(source, 'the source'))
    const file = await fs.promises.open(full, fs.constants.O_RDONLY | (fs.constants.O_NONBLOCK ?? 0))
    try {
      const stat = await file.stat()
      if (stat.isFile()) return { path: full, data: null, mark: markOf(stat) }
      // reading a folder says what is wrong
      return { path: null, data: stat.isDirectory() ? await file.readFile() : await drained(file, stat.isFIFO(), options), mark: null }
    } finally {
      await file.close()
    }
  }

  /** Throws when there is another file now where the one was that was opened. Asked after a program has read it, so that it was the right one.
   * @param {Read} source */
  async function sameFile ({ path: name, mark }) {
    if (mark === null) return
    let now
    try {
      now = markOf(await fs.promises.stat(name))
    } catch {
      // it is gone, and the program had it before
      return
    }
    if (now !== mark) throw new PdfbloodError('the file has changed since it was opened; open it again', 'io_error')
  }

  // ---- Passwords ----

  /** Passwords as lines for standard input, where nobody else can see them; null when there are none. The memory is of its own, and the caller
   * overwrites it. Messages never hold them, nor does a regular expression see them: JavaScript keeps the last text that matched.
   * @param {[words: unknown, what: string, isNew: boolean][]} passwords */
  function linesOf (passwords) {
    /** @type {string[]} */
    const lines = []
    for (const [words, what, isNew] of passwords) {
      if (words === undefined || (words === '' && !isNew)) continue
      if (typeof words !== 'string') throw new TypeError(`${what} is a string`)
      if (words === '') throw new UsageError(`${what} is empty`, 'usage')
      if (words.includes('\n') || words.includes('\r')) throw new UsageError(`${what} has a line break, which no password can have here`, 'usage')
      if (isNew) {
        for (const one of words) {
          const code = /** @type {number} */ (one.codePointAt(0))
          if (code >= 0xd800 && code < 0xe000) throw new UsageError(`${what} has half of a character, which would become another one`, 'usage')
        }
      }
      lines.push(words)
    }
    if (lines.length === 0) return null
    // Small buffers from a string would lie in memory that others get, and a string with more in it would be one more copy. In front of each line
    // stands the mark that the program takes off, so that it takes off no other.
    const bytes = Buffer.alloc(lines.reduce((sum, line) => sum + 4 + Buffer.byteLength(line), 0))
    let at = 0
    for (const line of lines) {
      at = bytes.writeUIntBE(0xefbbbf, at, 3)
      at += bytes.write(line, at)
      at = bytes.writeUInt8(10, at)
    }
    return bytes
  }

  /** @param {{ maxMemory?: string | number | undefined }} options */
  const memory = ({ maxMemory }) => maxMemory === undefined ? [] : ['--max-memory', String(maxMemory)]

  // ---- What there is to say ----

  /** Passes messages on; what is missing is never passed over in silence.
   * @param {Message[]} fresh those that were not said yet @param {Message[]} all @param {Pick<RunOptions, 'strict' | 'onWarning'>} options
   * @param {string[]} [loud] what is said without a listener too, though nothing is missing @param {string} [command] by which function */
  function tell (fresh, all, { strict, onWarning }, loud = [], command = 'redact') {
    for (const message of fresh) {
      if (onWarning) onWarning(message)
      else if (message.partial && !strict) process.emitWarning(message.text, { type: 'PdfbloodWarning', code: message.code ?? 'partial' })
    }
    // one for each call
    const quiet = onWarning ? [] : fresh.filter((m) => !m.partial && loud.includes(m.text)).map((m) => m.text)
    if (quiet.length > 0) process.emitWarning(quiet.join('; '), { type: 'PdfbloodWarning', code: command })
    const missing = all.filter((m) => m.partial)
    if (strict && missing.length > 0) throw new PartialError(missing)
  }

  /** A folder that is not there and never will be: nothing can lie below something that is a file itself. */
  const nowhere = path.join(process.execPath, 'none')

  return { Run, findProgram, setConcurrency, onAbort, take, keep, letGo, folders, pathOf, readSource, sameFile, memory, tell, textOf, bytesFrom: (/** @type {string} */ text) => Buffer.from(text), nowhere, atOnce: Infinity, linesOf, outside: true }
}
