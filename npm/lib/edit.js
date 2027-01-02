// New files from old ones: merge, split, rotate, select pages, take out images and the files inside, read and fill forms, compress, encrypt, decrypt, redact, tag; from HTML; and `read`.
// Each function is one run of the program. A source is never changed.
'use strict'
const { PdfbloodError, UsageError, NeedsReviewError, PartialError, UNSAID, UNWRITTEN, withoutFigures, sizeOf, errorOfAll, cutOff, messagesOf, fromJson, snaked, inOurWords, pagesIn } = require('./messages.js')
const { alone, checked, noticing } = require('./options.js')
const { waitsForScripts } = require('./scripts.js')

const FINISH_FIRST = 'the page has scripts and almost nothing else, and scripts are not run: what they would show is missing. Finish the HTML first, ' +
  'as in https://github.com/ohernandezdev/pdfblood/blob/main/docs/node.md#pages-that-need-javascript'

/** The commands that write nothing when something is missing, if they are asked to. */
const WHOLE = ['compress', 'encrypt', 'decrypt', 'from-html']

/** @typedef {import('./index').Source} Source */
/** @typedef {import('./index').RunOptions} RunOptions */
/** @typedef {import('./index').PageSpec} PageSpec */
/** @typedef {{ output?: string | URL | undefined, overwrite?: boolean | undefined }} Output */

/**
 * @param {import('./core').Builtins} node
 * @param {ReturnType<typeof import('./run.js')>} runs
 * @param {(pages: PageSpec) => string} pagesOf
 */
module.exports = ({ fs, os, path }, { Run, onAbort, take, keep, letGo, folders, pathOf, readSource, memory, tell, textOf, bytesFrom, nowhere, linesOf, outside }, pagesOf) => {
  let spares = 0

  /** One call: its sources as arguments, and a private folder, made when needed and gone afterwards. */
  class Call {
    /** @param {RunOptions} options @param {import('./core').Read[]} sources @param {() => void} release gives back its place among the programs */
    constructor (options, sources, release) {
      this.options = options
      this.sources = sources
      this.release = release
      /** @type {Uint8Array | null} */
      this.input = null
      /** @type {string | null} */
      this.folder = null
      /** @type {string | null} the folder with the fonts that the caller gave */
      this.fonts = null
      /** @type {((text: string) => string) | null} puts a message into the words of this library */
      this.explain = null
      /** Whether the warnings of a run that gave nothing are its reasons. */
      this.reasons = false
      /** @type {Uint8Array | null} lines with passwords, for standard input */
      this.secret = null
      /** @type {Uint8Array[]} lists that go through standard input before the file */
      this.before = []
    }

    /** A path in the folder, which nobody else can look into. @param {string} name */
    async place (name) {
      if (this.folder === null) {
        this.folder = await fs.promises.mkdtemp(path.join(os.tmpdir(), 'pdfblood-'))
        keep(folders, this.folder)
      }
      return path.join(this.folder, name)
    }

    async over () {
      this.release()
      if (this.folder === null) return
      await fs.promises.rm(this.folder, { recursive: true, force: true, maxRetries: 3 })
      letGo(folders, this.folder)
    }

    /** @param {Uint8Array} data @param {string} name */
    async hold (data, name) {
      const file = await this.place(name)
      await fs.promises.mkdir(path.dirname(file), { recursive: true })
      await fs.promises.writeFile(file, data)
      return file
    }

    /** Files that the caller gives as bytes, in a folder of their own; its path.
     * @param {string} folder @param {Iterable<[string, unknown]>} files @param {string} what */
    async holdAll (folder, files, what) {
      for (const [name, data] of files) {
        const parts = name.split('/')
        if (name.includes('\0') || name.includes('\\') || parts.some((part) => part === '' || part === '.' || part === '..' || part.includes(':'))) {
          throw new UsageError(`${what}: '${name}' is no name inside a folder, such as 'images/logo.png'`, 'usage')
        }
        try {
          await this.hold(bytesOf(data, `${what}: '${name}'`), path.join(folder, ...parts))
        } catch (error) {
          const { code } = /** @type {{ code?: string }} */ (error)
          if (!['ENAMETOOLONG', 'EEXIST', 'ENOTDIR', 'EISDIR', 'EINVAL', 'ENOENT'].includes(code ?? '')) throw error
          // such as `a` beside `a/b`; the error of the system names a folder that the caller does not know
          throw new UsageError(`${what}: '${name.length > 100 ? `${name.slice(0, 100)}...` : name}' cannot be a file here, beside the others (${code})`, 'usage')
        }
      }
      return await this.place(folder)
    }

    /** A list as an argument: beside the file in standard input, where nobody else can see it. The program reads texts first, then finds, then the
     * file. @param {Uint8Array} data @param {string} name */
    async list (data, name) {
      // no other process, and no disk
      if (!outside) return await this.hold(data, name)
      this.before.push(data)
      return '-'
    }

    /** A source as an argument. @param {number} [number] */
    async source (number = 0) {
      const { path: file, data } = /** @type {import('./core').Read} */ (this.sources[number])
      if (data === null) return file
      // standard input can be named once; what comes after goes through a file
      if (this.input === null) {
        this.input = data
        return '-'
      }
      return await this.hold(data, `bytes-${number + 1}.pdf`)
    }

    /** Runs it once. `lost` is the kind of line with which the program says that something is missing; `into`: the folder for what it makes;
     * `told` gets what it printed, also when the call was given up; `each` takes the output as it comes.
     * @param {string[]} args @param {{ lost?: string | undefined, writes?: boolean, into?: string | undefined, told?: (report: Uint8Array | null) => void, each?: (run: any) => Promise<void> }} [how] */
    async run (args, { lost, writes = false, into, told, each } = {}) {
      const { signal, password, maxMemory } = this.options
      signal?.throwIfAborted()
      const run = new Run([...args, ...memory(this.options)], { input: this.input, password, writes, fonts: this.fonts, into: into ?? null, most: maxMemory, release: this.release, secret: this.secret, before: this.before, tells: told !== undefined })
      const forget = onAbort(signal, () => { run.stop() })
      let done
      try {
        await each?.(run)
        done = await run.finish()
      } catch (error) {
        await run.stop()
        signal?.throwIfAborted()
        throw error
      } finally {
        forget()
        told?.(run.report)
      }
      signal?.throwIfAborted()
      if (this.folder !== null) {
        const inside = this.folder + path.sep
        for (const one of done.said) one.text = one.text.replaceAll(inside, '')
      }
      if (this.explain !== null) for (const one of done.said) one.text = this.explain(one.text)
      const cut = cutOff(done.said)
      if (cut !== null) throw cut
      // with `strict` nothing takes the place of an older file when something is missing
      if (done.said.some((m) => m.kind === 'error' && m.text.startsWith(UNWRITTEN))) {
        const missing = messagesOf(done.said.filter((m) => !m.text.startsWith(UNWRITTEN)), null, lost)
        tell(missing, missing, this.options)
        throw new PartialError(missing)
      }
      // 6: something is missing, and the messages say what
      if ((done.status !== 0 && done.status !== 6) || (done.out.length === 0 && each === undefined)) throw errorOfAll(this.reasons ? withReasons(done.said) : args[0] === 'redact' || args[0] === 'tag' ? lastReason(done.said) : done.said, done.status, done.signal)
      return { out: done.out, errors: done.errors, status: done.status, messages: messagesOf(done.said, done.status, lost) }
    }
  }

  /** Why a page was refused, inside the error and not beside it. @param {import('./messages').Said[]} said */
  function withReasons (said) {
    const reasons = said.filter((m) => m.kind === 'warning').map((m) => m.text).join('; ')
    return said.map((m) => m.kind === 'error' && reasons !== '' ? { ...m, text: m.text.replace('; nothing was written', (all) => `: ${reasons}${all}`).replace("'--tagged'", "'tagged'") } : m)
  }

  /** What a file holds, given as bytes or as text. @param {unknown} data @param {string} what @returns {Uint8Array} */
  function bytesOf (data, what) {
    if (typeof data === 'string') return bytesFrom(data)
    if (ArrayBuffer.isView(data)) return new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
    if (Object.prototype.toString.call(data) === '[object ArrayBuffer]') return new Uint8Array(/** @type {ArrayBuffer} */ (data))
    throw new TypeError(`${what} is given as bytes, or as text`)
  }

  /** Why `redact` or `tag` made no file is said last; before that stands what it had found by then. @param {import('./messages').Said[]} said */
  const lastReason = (said) => said.filter((m) => m.kind === 'error').slice(-1)

  /** @param {unknown} value */
  const isPath = (value) => typeof value === 'string' || value instanceof URL

  /** @template T @param {RunOptions} options @param {unknown[]} sources @param {(call: Call) => Promise<{ value: T, messages: import('./index').Message[], loud?: string[], command?: string }>} work */
  async function calling (options, sources, work) {
    const { signal } = options
    signal?.throwIfAborted()
    // before it has a place: a pipe may keep it waiting for another call
    const read = []
    for (const source of sources) read.push(await readSource(source, options))
    const call = new Call(options, read, await take(signal))
    let done
    try {
      done = await work(call)
    } finally {
      await call.over()
    }
    signal?.throwIfAborted()
    tell(done.messages, done.messages, options, done.loud, done.command)
    return done.value
  }

  /** A command that makes one PDF: as bytes, or as a file whose path comes back.
   * @param {RunOptions & Output} options @param {unknown[]} sources @param {(call: Call) => Promise<string[]>} args @param {string} [lost]
   * @param {import('./index').Message[]} [more] what this library has to say itself @returns {Promise<any>} */
  async function write (options, sources, args, lost, more = []) {
    const { output, overwrite, strict } = options
    const file = output === undefined ? null : pathOf(output, 'output')
    const to = file === null ? ['-o', '-'] : ['-o', path.resolve(file), '--json', ...(overwrite ? ['--force'] : [])]
    return await calling(options, sources, async (call) => {
      const own = await args(call)
      if (file !== null && strict && WHOLE.includes(String(own[0]))) to.push('--whole')
      const { out, messages } = await call.run([...own, ...to], { lost, writes: file !== null })
      return { value: file ?? out, messages: [...more, ...messages] }
    })
  }

  /** A command that makes several files: in a folder, or as bytes. @param {RunOptions & { directory?: string | URL | undefined, overwrite?: boolean | undefined }} options
   * @param {string} command @param {Source} source @param {string[]} args @param {string} list the name of the list in the JSON @param {string} key and of the path in it */
  async function several (options, command, source, args, list, key) {
    const { directory, overwrite } = options
    const folder = directory === undefined ? null : pathOf(directory, 'directory')
    const full = folder === null ? null : path.resolve(folder)
    return await calling(options, [source], async (call) => {
      const file = await call.source()
      const into = full ?? await call.place('new')
      const { out, messages } = await call.run([command, file, ...args, '-o', into, '--json', ...(overwrite ? ['--force'] : [])], { writes: full !== null, into })
      const value = fromJson(textOf(out))[list]
      // what is given back as bytes is in no file that others can open
      const fit = folder === null && command === 'attachments' ? messages.filter((m) => !m.text.startsWith('the file is encrypted and needs a password; the files that')) : messages
      for (const one of value) {
        // in the JSON, odd characters of the caller's own folder are written as escapes; the name of a file has none
        const name = one[key] === null ? null : path.basename(one[key])
        delete one[key]
        if (folder === null) one.data = name === null ? null : await fs.promises.readFile(path.join(into, name))
        else one.path = name === null ? null : path.join(folder, name)
      }
      return { value, messages: fit }
    })
  }

  /** @param {Iterable<Source | { source: Source, pages?: PageSpec }>} sources @param {RunOptions & Output} [options] */
  async function merge (sources, options = {}) {
    if (typeof sources === 'string' || sources instanceof Uint8Array || typeof sources?.[Symbol.iterator] !== 'function') throw new TypeError('merge takes a list of files')
    const list = [...sources].map((one) => typeof one === 'object' && one !== null && 'source' in one ? one : { source: one, pages: undefined })
    return await write(options, list.map(({ source }) => source), async (call) => {
      const args = ['merge']
      for (const [i, { pages }] of list.entries()) {
        args.push(await call.source(i))
        if (pages !== undefined) args.push('--pages', pagesOf(pages))
      }
      return args
    })
  }

  /** @param {Source} source @param {number} by @param {RunOptions & Output & { pages?: PageSpec }} [options] */
  async function rotate (source, by, options = {}) {
    const chosen = options.pages === undefined ? [] : ['--pages', pagesOf(options.pages)]
    return await write(options, [source], async (call) => ['rotate', await call.source(), '--by', String(by), ...chosen])
  }

  /** @param {Source} source @param {RunOptions & Output & { keep?: PageSpec, drop?: PageSpec }} options */
  async function selectPages (source, options) {
    const { keep, drop } = options ?? {}
    if ((keep === undefined) === (drop === undefined)) throw new UsageError('selectPages takes one of keep and drop', 'usage')
    const chosen = keep !== undefined ? ['--keep', pagesOf(keep)] : ['--drop', pagesOf(/** @type {PageSpec} */ (drop))]
    return await write(options, [source], async (call) => ['pages', await call.source(), ...chosen])
  }

  /** @param {Source} source @param {any} [options] */
  async function split (source, options = {}) {
    const { every, ranges, bookmarks, pages } = options
    /** @type {string[]} */
    const args = []
    if (every !== undefined) args.push('--every', String(every))
    if (ranges !== undefined) {
      const items = typeof ranges === 'string' ? [ranges] : [...ranges]
      args.push('--ranges', items.map((one) => typeof one === 'string' ? one : `${one[0]}-${one[1]}`).join(','))
    }
    if (bookmarks) args.push('--bookmarks')
    if (pages !== undefined) args.push('--pages', pagesOf(pages))
    return await several(options, 'split', source, args, 'files', 'output')
  }

  /** @param {Source} source @param {any} [options] */
  async function extractImages (source, options = {}) {
    const { pages, minSize } = options
    /** @type {string[]} */
    const args = []
    if (pages !== undefined) args.push('--pages', pagesOf(pages))
    if (minSize !== undefined) args.push('--min-size', typeof minSize === 'number' ? String(minSize) : `${minSize[0]}x${minSize[1]}`)
    return await several(options, 'images', source, args, 'images', 'path')
  }

  /** @param {Source} source @param {any} [options] */
  async function attachments (source, options = {}) {
    // no other process, and no disk
    if (options.directory !== undefined || !outside) return await several(options, 'attachments', source, [], 'attachments', 'path')
    const most = sizeOf(options.maxMemory) ?? Infinity
    return await calling(options, [source], async (call) => {
      /** @type {any[]} */
      const value = []
      let size = 0
      let broken = false
      // each as a line that says what it is, and its bytes behind it: they are in no file, and here once
      const { out, messages } = await call.run(['attachments', await call.source(), '-o', '-', '--json'], { async each (run) {
        for (let line = await run.line(); line !== null; line = await run.line()) {
          // why it breaks off is said at its end, and `run` throws that
          broken = !line.endsWith('}') || !line.startsWith('{')
          if (broken) return
          const { path: _, ...one } = fromJson(line)
          size += one.bytes
          if (size > most) throw new PdfbloodError(`the files inside take more than ${Math.floor(most / 1048576)} MB (maxMemory allows more, and directory needs none)`, 'limit_exceeded')
          const data = await run.take(one.bytes)
          broken = data === null
          if (broken) return
          value.push({ ...one, data: one.whole || one.bytes > 0 ? data : null })
        }
      } })
      if (broken || out.length > 0) throw new PdfbloodError('what pdfblood gave is not whole')
      return { value, messages }
    })
  }

  // ---- Whole files anew ----

  /** Whether a file is the one that the program made, by what it told of it: another one can stand there by now. The time counts in
   * milliseconds, as not every place knows more. @param {string} name @param {{ bytes: number, outputMark: string }} report */
  async function isMade (name, { bytes, outputMark }) {
    const stat = await fs.promises.lstat(name, { bigint: true })
    const [number, time] = outputMark.split('-').map(BigInt)
    return stat.isFile() && stat.size === BigInt(bytes) && BigInt.asUintN(64, stat.ino) === number && stat.mtimeNs / 1_000_000n === /** @type {bigint} */ (time) / 1_000_000n
  }

  /** Removes the new file of a call that did not end well, unless it took the place of an older one: a whole file is better than none.
   * @param {string} file its full path @param {any} report */
  async function takeBack (file, report) {
    if (report.replaced || !report.outputMark) return
    /** Windows does not move or remove what another program looks into. @param {() => Promise<void>} work */
    const patiently = async (work) => {
      for (let tries = 1; ; tries++) {
        try {
          return await work()
        } catch (error) {
          const { code } = /** @type {{ code?: string }} */ (error)
          if (code === 'ENOENT') return
          if (tries === 10) return tell([{ partial: true, code: 'io_error', text: `the new file '${file}' could not be removed (${code})` }], [], {})
          await new Promise((resolve) => { setTimeout(resolve, 10 * tries) })
        }
      }
    }
    // Between a look and a removal another file could come to stand there. So it loses its name first, and is looked at again.
    const spare = path.join(path.dirname(file), `.pdfblood-${process.pid}-${Date.now()}-${++spares}.tmp`)
    let moved = false
    await patiently(async () => {
      if (!moved && !await isMade(file, report)) return
      if (!moved) await fs.promises.rename(file, spare)
      moved = true
      if (!await isMade(spare, report)) {
        // it is that of somebody else, and goes back, but not over one that is newer still
        await fs.promises.link(spare, file).catch(async (error) => {
          if (error.code !== 'EEXIST') await fs.promises.copyFile(spare, file, fs.constants.COPYFILE_EXCL)
        })
      }
      await fs.promises.unlink(spare)
    })
  }

  /** @typedef {{ data: any, report: any, status: number, messages: import('./index').Message[] }} Made */

  /** compress, encrypt or decrypt: the bytes, or null for a file that has its place, and what the program tells of it. When the call fails or is
   * given up, no matter when, there is no new file where there was none before.
   * @param {string} command @param {Source} source @param {RunOptions & Output} options without passwords @param {[words: unknown, what: string, option: string, isNew: boolean][]} passwords
   * @param {string[] | ((call: Call, file: string) => Promise<string[]>)} args or what gives them, with the source as an argument
   * @param {{ lists?: Lists, draft?: string | null, lost?: string, judge?: (made: Made) => any }} [more] `draft`: where a file goes that a person has to look at first, `-` for
   * bytes; `judge` gives what comes of the call, or ends it, before anything is told @returns {Promise<any>} */
  async function anew (command, source, options, passwords, args, { lists = [], draft = null, lost, judge = (made) => ({ value: made }) } = {}) {
    const { output, overwrite } = options
    const file = output === undefined ? null : pathOf(output, 'output')
    const full = file === null ? null : path.resolve(file)
    const aside = draft === null || draft === '-' ? null : path.resolve(draft)
    const secret = linesOf === null ? null : linesOf(passwords.map(([words, what, , isNew]) => [words, what, isNew]))
    const names = passwords.filter(([words]) => words !== undefined && words !== '').flatMap(([, , option]) => [option, '-'])
    const dry = Array.isArray(args) && args.includes('--dry-run')
    /** @type {any} */
    let report = null
    const told = (/** @type {Uint8Array | null} */ text) => {
      // one line, and whole only with its end
      if (text === null || text[0] !== 123 || text.at(-1) !== 10) return
      try {
        report = fromJson(textOf(text))
      } catch { /* said below, unless something else is wrong */ }
    }
    try {
      return await calling(options, [source], async (call) => {
        call.secret = secret
        // the command would make a file of its own name in there
        if (full !== null && (await fs.promises.stat(full).catch(() => null))?.isDirectory()) throw new UsageError(`output takes the name of a file; ${file} is a directory`, 'usage')
        const given = []
        for (const [option, data, name] of lists) given.push(option, await call.list(data, name))
        const own = await call.source()
        const whole = options.strict && full !== null && WHOLE.includes(command) ? ['--whole'] : []
        const all = [command, own, ...whole, ...given, ...names, ...(Array.isArray(args) ? args : await args(call, own)), '--json']
        const to = dry ? [] : ['-o', full ?? '-', ...(aside !== null ? ['--draft', aside] : full !== null && draft !== null ? ['--draft', '-'] : [])]
        const { out, errors, status, messages } = await call.run([...all, ...to, ...(overwrite ? ['--force'] : [])], { lost, writes: full !== null || aside !== null, told })
        // a PDF takes standard output for itself, and what the program tells is a line beside its messages
        const data = out[0] === 123 ? null : out
        report ??= fromJson(data === null ? textOf(out) : errors.split('\n').findLast((line) => line.startsWith('{')) ?? '')
        return { messages, command, .../** @type {{ value: any, loud?: string[], messages?: import('./index').Message[] }} */ (await judge({ data, report, status, messages })) }
      })
    } catch (error) {
      const made = report?.draft ? aside : full
      if (made !== null && report !== null) await takeBack(made, report)
      throw error
    } finally {
      secret?.fill(0)
      for (const [, data] of lists) data.fill(0)
    }
  }

  // ---- Personal data ----

  /** @typedef {[option: string, data: Uint8Array, name: string][]} Lists what goes in as a file, in the order in which the program reads it */

  /** Texts as the lines of a list. No message ever holds one: they are what must not be seen. `at` gives the place in a text as it was given, for
   * the program counts whole characters behind the blanks at the beginning. @param {unknown} texts
   * @returns {{ data: Uint8Array, at: (number: number, place: number) => number }} */
  function listOf (texts) {
    if (typeof texts === 'string' || typeof /** @type {any} */ (texts)?.[Symbol.iterator] !== 'function') throw new TypeError('texts is an array of strings')
    const all = [.../** @type {Iterable<unknown>} */ (texts)]
    if (all.length === 0) throw new UsageError('texts is empty: there is nothing to look for', 'usage')
    let out = ''
    /** @type {string[]} */
    const lines = []
    for (const [i, text] of all.entries()) {
      if (typeof text !== 'string') throw new TypeError(`texts[${i}] is a string`)
      // half a letter would become another one on the way, and the program would look for that
      if (/\p{Surrogate}/u.test(text)) throw new UsageError(`texts[${i}] has half a letter`, 'usage')
      let line = ''
      // what the program takes for the end of a line is a blank in a text
      for (const one of text) line += '\n\r\v\f\u0085\u2028\u2029'.includes(one) ? ' ' : one
      // else the texts behind it would have other numbers in what is said
      if (line.trim() === '') throw new UsageError(`texts[${i}] is empty`, 'usage')
      lines.push(line)
      out += `${line.trim()}\n`
    }
    const at = (/** @type {number} */ number, /** @type {number} */ place) => {
      const line = lines[number - 1]
      if (line === undefined) return place
      const rest = line.trimStart()
      return line.length - rest.length + [...rest].slice(0, place).join('').length
    }
    return { data: bytesFrom(out), at }
  }

  /** The options that `pii` and `redact` share, and their lists. @param {any} options
   * @returns {{ args: string[], lists: Lists, at: (number: number, place: number) => number }} */
  function searchOf ({ profile, types, sure, unexplained, texts }) {
    /** @type {string[]} */
    const args = []
    if (profile !== undefined) args.push('--profile', String(profile))
    if (types !== undefined) args.push('--types', typeof types === 'string' ? types : [...types].join())
    if (sure !== undefined) args.push('--sure', String(sure))
    if (unexplained) args.push('--strict')
    // a list in a file can begin with what its columns hold; an array never does
    if (texts !== undefined) args.push('--no-heading')
    if (texts === undefined) return { args, lists: [], at: (number, place) => place }
    const { data, at } = listOf(texts)
    return { args, lists: [['--text-file', data, 'texts.txt']], at }
  }

  /** @param {Source} source @param {any} [options] @param {unknown[]} more @returns {Promise<any>} */
  async function pii (source, options = {}, ...more) {
    alone('pii', more)
    checked('pii', options)
    const { args, lists } = searchOf(options)
    if (options.show) args.push('--show')
    if (options.pages !== undefined) args.push('--pages', pagesOf(options.pages))
    try {
      return await calling(options, [source], async (call) => {
        for (const [option, data, name] of lists) args.push(option, await call.list(data, name))
        const { out, messages } = await call.run(['pii', await call.source(), ...args, '--json'])
        return { value: fromJson(textOf(out)), messages }
      })
    } finally {
      for (const [, data] of lists) data.fill(0)
    }
  }

  /** @param {Source} source @param {any} options @param {unknown[]} more @returns {Promise<any>} */
  async function redact (source, options, ...more) {
    alone('redact', more)
    checked('redact', options)
    const { profile, types, sure, unexplained, texts, finds, everywhere, areas, underBoxes, mark, keepLast, keepPlaces, dryRun, draft, draftOutput, ...rest } = options ?? {}
    if (dryRun && (rest.output !== undefined || draftOutput !== undefined || draft)) throw new UsageError('dryRun writes nothing: leave out output, draft and draftOutput', 'usage')
    if (draft && draftOutput !== undefined) throw new UsageError('draft gives the bytes back, and draftOutput writes them: take one of them', 'usage')
    const places = [...areas ?? []]
    // an empty list asks for nothing
    if (finds?.findings.length === 0 && places.length === 0 && ![texts, types].some((one) => one !== undefined && [...one].length > 0) && !underBoxes && !profile && !unexplained) {
      throw new UsageError('finds has no findings, so there is nothing to remove: the paper would come out as it is', 'usage')
    }
    const { args, lists, at } = searchOf({ profile, types, sure, unexplained, texts })
    if (finds !== undefined) lists.push(['--from', bytesFrom(JSON.stringify(snaked(finds))), 'finds.json'])
    if (everywhere) args.push('--everywhere')
    for (const area of places) {
      checked('an area', area)
      const { page, box } = area
      if (page === undefined || box === undefined) throw new TypeError('an area has a page and a box')
      const sides = [...box]
      if (sides.length !== 4 || !sides.every(Number.isFinite)) throw new UsageError('the box of an area is [x0, top, x1, bottom]', 'usage')
      args.push('--area', `${pagesOf(page)}:${sides.join()}`)
    }
    if (underBoxes) args.push('--under-boxes')
    if (mark !== undefined) args.push('--mark', String(mark))
    if (keepLast !== undefined) args.push('--keep-last', String(keepLast))
    if (keepPlaces) args.push('--keep-places')
    if (dryRun) args.push('--dry-run')
    const file = rest.output === undefined ? null : pathOf(rest.output, 'output')
    const aside = draftOutput === undefined ? null : pathOf(draftOutput, 'draftOutput')
    return await anew('redact', source, rest, [], args, {
      lists,
      // with `strict` there is no draft either
      draft: dryRun ? null : aside !== null && !rest.strict ? aside : '-',
      async judge ({ data, report: { input, output, outputMark, replaced, draft: isDraft, look, ...report }, status, messages }) {
        const missing = messages.filter((m) => m.partial)
        // the status is the judge, whatever is explained
        report.needsReview = status !== 0 || missing.length > 0
        report.notes = report.notes.map(inOurWords)
        report.look = look.map((/** @type {any} */ one) => ({
          ...one,
          text: inOurWords(one.text),
          ...(one.words && { words: one.words.map((/** @type {any} */ word) => ({ text: word.text, from: at(word.text, word.from), to: at(word.text, word.to) })) })
        }))
        // what the program said and has no entry for: no review without its reason
        for (const { code, text } of missing) if (!report.look.some((/** @type {any} */ one) => one.text === text)) report.look.push({ why: 'other', kind: 'error', code, page: null, in: 'file', text })
        // of a text with several names one can be missing by itself, and then the text is there
        const nowhere = report.look.filter((/** @type {any} */ one) => one.why === 'missing' && (texts === undefined || !one.text.includes('that pii was given')))
        report.notFound = [...new Set(nowhere.flatMap((/** @type {any} */ one) => one.names ? [] : one.texts ?? []))].sort((a, b) => a - b)
        if (report.needsReview && !dryRun && (rest.strict || !(draft || aside !== null))) {
          throw new NeedsReviewError(report, file !== null && await fs.promises.lstat(path.resolve(file)).then(() => true, () => false))
        }
        // only the finished file is searched, so without one nobody knows whether something would be left
        if (dryRun) delete report.needsReview
        else if (report.needsReview) Object.assign(report, aside === null ? { draft: data } : { draftPath: aside })
        else Object.assign(report, file === null ? { data } : { path: file })
        // such as texts that are nowhere, or a file that has no password any more: said to whoever does not listen, too
        return { value: report, loud: report.look.filter((/** @type {any} */ one) => one.kind === 'warning').map((/** @type {any} */ one) => one.text) }
      }
    })
  }

  /** @param {string} what */
  function needsLocks (what) {
    if (linesOf === null) throw new PdfbloodError(`${what} is not part of the WebAssembly version: it takes the pdfblood program, in Node.js, Bun or Deno`, 'unsupported_feature')
  }

  /** The answers for `tag`, as the program reads them. Nobody else sees them on the way. @param {any} options @returns {Lists} */
  function answersOf ({ lang, title, alt, accept, inputSum }) {
    if ([lang, title, alt, accept].every((one) => one === undefined)) return []
    /** @type {Record<string, string>} */
    const words = {}
    for (const [number, text] of alt instanceof Map ? alt : Object.entries(alt ?? {})) {
      if (!/^[1-9][0-9]{0,8}$/.test(String(number))) throw new UsageError('alt has its texts by the numbers of the questions, from 1', 'usage')
      if (typeof text !== 'string') throw new TypeError(`alt[${number}] is a string; an empty one says that it is only decoration`)
      words[number] = text
    }
    const kinds = [...accept ?? []]
    if (!kinds.every((one) => typeof one === 'string')) throw new TypeError('accept is an array of strings')
    // half a letter would become another one on the way
    if ([lang, title, inputSum, ...Object.values(words), ...kinds].some((one) => one != null && /\p{Surrogate}/u.test(one))) throw new UsageError('an answer has half a letter', 'usage')
    const all = JSON.stringify({ input_sum: inputSum ?? null, ...(lang !== undefined && { lang }), ...(title !== undefined && { title }), alt: words, accept: kinds })
    return [['--answers', bytesFrom(all), 'answers.json']]
  }

  /** @param {Source} source @param {any} [options] @param {unknown[]} more @returns {Promise<any>} */
  async function tag (source, options = {}, ...more) {
    alone('tag', more)
    checked('tag', options)
    const { lang, title, alt, accept, inputSum, replace, breakSignatures, dryRun, draft, draftOutput, ...rest } = options
    // a file that is locked stays so, which takes random numbers of the system
    if (rest.password !== undefined && rest.password !== '') needsLocks('tag with a password')
    if (dryRun && (rest.output !== undefined || draftOutput !== undefined || draft)) throw new UsageError('dryRun writes nothing: leave out output, draft and draftOutput', 'usage')
    if (draft && draftOutput !== undefined) throw new UsageError('draft gives the bytes back, and draftOutput writes them: take one of them', 'usage')
    const lists = answersOf({ lang, title, alt, accept, inputSum })
    /** @type {string[]} */
    const args = []
    if (replace) args.push('--replace')
    if (breakSignatures) args.push('--break-signatures')
    if (dryRun) args.push('--dry-run')
    const file = rest.output === undefined ? null : pathOf(rest.output, 'output')
    const aside = draftOutput === undefined ? null : pathOf(draftOutput, 'draftOutput')
    return await anew('tag', source, rest, [], args, {
      lists,
      draft: dryRun ? null : aside !== null && !rest.strict ? aside : '-',
      async judge ({ data, report: made, messages: said }) {
        // That a checker refuses it is told by the status too, and is no reason for a person to look. Whether there is one only the program says, for it
        // has put the file to its place by that.
        const messages = said.filter((m) => m.text !== UNSAID)
        const copied = made.tagged === true
        const { needsReview, pages, inputSum: sum = null, title, titleFrom = null, lang, langFrom = null, tags, look, taken = [], refused = [], leftOut = [], checker = null, borders = { inLine: 0, lineEnd: 0, pages: [] }, doubts = [], accepted = [], textsLost = 0, descriptionsKept = 0, descriptionsLost = 0, notes } = made
        /** @type {any} */
        const report = { needsReview, checker, refused, look, pages, inputSum: sum, title, titleFrom, lang, langFrom, tags, copied, taken, leftOut, borders, doubts, accepted, textsLost, descriptionsKept, descriptionsLost, notes: notes.map(inOurWords) }
        if (made.encrypted) report.encrypted = true
        if (report.needsReview && !dryRun && (rest.strict || !(draft || aside !== null))) {
          throw new NeedsReviewError(report, file !== null && await fs.promises.lstat(path.resolve(file)).then(() => true, () => false), 'tag')
        }
        if (dryRun) return { value: report, messages }
        report.bytes = made.bytes
        if (report.needsReview) Object.assign(report, aside === null ? { draft: data } : { draftPath: aside })
        else Object.assign(report, file === null ? { data } : { path: file })
        // the file is there, so whoever does not look at the result has to hear of it
        const loud = refused.length === 0 ? [] : [refusalOf(refused)]
        return { value: report, messages: [...messages, ...loud.map((text) => ({ partial: false, code: null, text }))], loud }
      }
    }).catch((/** @type {any} */ error) => {
      if (error.code === 'encrypted') needsLocks('the file needs a password, and tag with a password')
      throw error
    })
  }

  /** That a new file does not pass, why and where. @param {{ reason: string, pages: number[] }[]} refused */
  function refusalOf (refused) {
    const reasons = refused.slice(0, 3).map(({ reason, pages }) => `${reason}${pages.length === 0 ? '' : ` (page${pages.length === 1 ? '' : 's'} ${pagesIn(pages)})`}`)
    return `the new file does not pass PDF/UA: ${reasons.join('; ')}${refused.length > 3 ? `; and ${refused.length - 3} more in \`refused\`` : ''}`
  }

  /** @param {Source} source @param {any} [options] @param {unknown[]} more @returns {Promise<any>} */
  async function compress (source, options = {}, ...more) {
    alone('compress', more)
    checked('compress', options)
    const { password, for: purpose, maxSize, decrypt: unlocks, breakSignatures, dryRun, ...rest } = options
    if (password !== undefined && password !== '') needsLocks('compress with a password')
    if (dryRun && rest.output !== undefined) throw new UsageError('dryRun writes nothing: leave out output', 'usage')
    if (purpose === 'archive' && maxSize !== undefined) throw new UsageError("for: 'archive' changes no picture, so it cannot promise a size: leave out for or maxSize", 'usage')
    /** @type {string[]} */
    const args = []
    if (purpose !== undefined) args.push('--for', String(purpose))
    if (maxSize !== undefined) args.push('--max-size', String(maxSize))
    if (unlocks) args.push('--decrypt')
    if (breakSignatures) args.push('--break-signatures')
    if (dryRun) args.push('--dry-run')
    const { data, report: { input, output, outputMark, replaced, ...report } } = await anew('compress', source, rest, [[password, 'the password', '--password-file', false]], args).catch((error) => {
      if (error.code === 'encrypted') needsLocks('the file needs a password, and compress with a password')
      throw error
    })
    if (data !== null) report.data = data
    else if (!dryRun) report.path = pathOf(rest.output, 'output')
    return report
  }

  /** @param {Source} source @param {any} options @param {unknown[]} more @returns {Promise<any>} */
  async function encrypt (source, options, ...more) {
    needsLocks('encrypt')
    alone('encrypt', more)
    checked('encrypt', options)
    const { password, ownerPassword, allow, breakSignatures, ...rest } = options ?? {}
    if (password === undefined) throw new UsageError('encrypt takes a password', 'usage')
    /** @type {string[]} */
    const args = []
    if (allow !== undefined) args.push('--allow', typeof allow === 'string' ? allow : [...allow].join(',') || 'none')
    if (breakSignatures) args.push('--break-signatures')
    const { data } = await anew('encrypt', source, rest, [[password, 'the password', '--password-file', true], [ownerPassword, 'ownerPassword', '--owner-password-file', true]], args)
    return data ?? pathOf(rest.output, 'output')
  }

  /** @param {Source} source @param {any} [options] @returns {Promise<any>} */
  async function decrypt (source, options = {}) {
    needsLocks('decrypt')
    const { password, breakSignatures, ...rest } = options
    const { data } = await anew('decrypt', source, rest, [[password, 'the password', '--password-file', false]], breakSignatures ? ['--break-signatures'] : [])
    return data ?? pathOf(rest.output, 'output')
  }

  /** @param {Source} source @param {RunOptions} [options] */
  async function readForm (source, options = {}) {
    return await calling(options, [source], async (call) => {
      const { out, messages } = await call.run(['form', await call.source(), '--json'])
      return { value: fromJson(textOf(out)), messages }
    })
  }

  /** @param {Source} source @param {object | null | undefined} values @param {RunOptions & Output & { font?: string | URL | Uint8Array | ArrayBuffer | undefined, flatten?: boolean | undefined }} [options] */
  async function fillForm (source, values, options = {}) {
    const args = options.flatten ? ['--flatten'] : []
    const { font } = options
    if (isPath(font)) args.push('--font', path.resolve(pathOf(font, 'font')))
    // not as arguments, which every user of the computer can read
    const data = values === undefined || values === null ? null : bytesFrom(JSON.stringify(values))
    return await write(options, [source], async (call) => {
      const file = await call.source()
      if (font !== undefined && !isPath(font)) args.push('--font', await call.hold(bytesOf(font, 'font'), 'font.ttf'))
      if (data === null) return ['form', file, ...args]
      if (call.input === null) {
        call.input = data
        return ['form', file, ...args, '--fill', '-']
      }
      return ['form', file, ...args, '--fill', await call.hold(data, 'values.json')]
    })
  }

  /** A collection of fonts is known by its first letters, and looked for by the ending of its name. @param {unknown} font */
  function fontEnding (font) {
    return textOf(bytesOf(font, 'fonts').subarray(0, 4)) === 'ttcf' ? 'ttc' : 'ttf'
  }

  /** A file that goes into the PDF: text or bytes, or an object that has them in `data` or names a file in `file`.
   * @param {any} one @param {string} what @returns {{ data?: unknown, file?: string, name?: string, type?: string, relation?: string }} */
  function enclosed (one, what) {
    if (typeof one === 'string' || ArrayBuffer.isView(one) || Object.prototype.toString.call(one) === '[object ArrayBuffer]') return { data: one }
    if (typeof one !== 'object' || one === null || (one.data === undefined) === (one.file === undefined)) throw new TypeError(`${what} is given as an object with one of data and file`)
    for (const key of ['name', 'type', 'relation']) if (one[key] !== undefined && typeof one[key] !== 'string') throw new TypeError(`the ${key} of ${what} is a string`)
    return one.file === undefined ? one : { ...one, file: path.resolve(pathOf(one.file, `the file of ${what}`)) }
  }

  /** @param {string | Uint8Array | { file: string | URL }} page @param {any} [options] @returns {Promise<any>} */
  async function fromHtml (page, options = {}) {
    if (typeof page === 'string' && !page.includes('<')) throw new TypeError("fromHtml takes the page itself, and this has no tag in it; a file is given as { file: 'page.html' }")
    const { paper, landscape, margin, scale, header, footer, tagged, pdfUa, pdfA, invoice, attach, draft, draftOutput, base, allow, files, fonts } = options
    /** @type {Source} */
    const source = typeof page === 'string' ? bytesFrom(page) : 'file' in page ? page.file : page
    if (files !== undefined && base !== undefined) throw new UsageError('fromHtml takes one of base and files', 'usage')
    /** @type {string[]} */
    const args = []
    if (paper !== undefined) args.push('--paper', paper)
    if (landscape) args.push('--landscape')
    if (margin !== undefined) args.push('--margin', margin)
    if (scale !== undefined) args.push('--scale', String(scale))
    if (tagged) args.push('--tagged')
    if (pdfUa) args.push('--pdf-ua')
    if (pdfA !== undefined) {
      if (typeof pdfA !== 'string') throw new TypeError("pdfA is one of '2b', '2u', '2a', '3b', '3u' and '3a'")
      args.push('--pdf-a', pdfA)
    }
    if (typeof invoice === 'string' && !invoice.includes('<')) throw new TypeError("invoice takes the XML itself, and this has no tag in it; a file is given as { file: 'invoice.xml' }")
    const xml = invoice === undefined ? null : enclosed(invoice, 'the invoice')
    if (attach !== undefined && (typeof attach !== 'object' || attach === null || ArrayBuffer.isView(attach) || typeof attach[Symbol.iterator] !== 'function')) throw new TypeError('attach is a list of files, each as { name, data } or { file }')
    const inside = [...attach ?? []].map((one, i) => {
      const file = enclosed(one, `attach[${i}]`)
      if (file.file === undefined && file.name === undefined) throw new UsageError(`attach[${i}] needs a name, for it is no file that has one`, 'usage')
      return file
    })
    // half a letter would become another one on the way
    if ([xml?.data, ...inside.flatMap(({ name, type }) => [name, type])].some((one) => typeof one === 'string' && /\p{Surrogate}/u.test(one))) throw new UsageError('the invoice, or the name of a file, has half a letter', 'usage')
    // `'no'` counts as true in JavaScript
    if (draft !== undefined && typeof draft !== 'boolean') throw new TypeError('draft is true or false')
    if (xml === null && (draft || draftOutput !== undefined)) throw new UsageError('draft and draftOutput go with invoice: nothing else of a page waits for a person', 'usage')
    if (draft && draftOutput !== undefined) throw new UsageError('draft gives the bytes back, and draftOutput writes them: take one of them', 'usage')
    // A page that is not a file has no folder. Without one that the caller names it gets none, not the one this process
    // happens to be in.
    const lost = base === undefined && files === undefined && !(typeof page === 'object' && 'file' in page)
    if (base !== undefined) args.push('--base', path.resolve(pathOf(base, 'base')))
    else if (lost) args.push('--base', nowhere)
    for (const folder of allow === undefined ? [] : typeof allow === 'string' || allow instanceof URL ? [allow] : allow) args.push('--allow', path.resolve(pathOf(folder, 'allow')))
    /** @type {import('./index').Message[]} */
    const more = []
    const argsFor = async (/** @type {Call} */ call, /** @type {string} */ file) => {
      call.reasons = Boolean(pdfUa) || pdfA !== undefined || xml !== null
      // a page is a hundred times smaller than what it takes to print it, so to look at it costs nothing
      const text = call.input ?? await fs.promises.readFile(file)
      if (waitsForScripts(textOf(text))) {
        more.push({ partial: true, code: null, text: FINISH_FIRST })
        // before anything takes the place of a file
        if (options.strict) tell(more, more, options)
      }
      if (header !== undefined) args.push('--header', await call.hold(bytesFrom(header), 'header.html'))
      if (footer !== undefined) args.push('--footer', await call.hold(bytesFrom(footer), 'footer.html'))
      if (files !== undefined) args.push('--base', await call.holdAll('page', Object.entries(files), 'files'))
      if (fonts !== undefined) call.fonts = await call.holdAll('fonts', [...fonts].map((font, i) => [`${i}.${fontEnding(font)}`, font]), 'fonts')
      if (lost) call.explain = (text) => text.replace(/ was not loaded: no such file/, '$&: the page has no folder; `base` names one')
      // the error for a file that is not there is that of Node.js
      for (const { file: name } of xml === null ? inside : [xml, ...inside]) if (name !== undefined) await fs.promises.access(name)
      if (xml !== null) args.push('--invoice', xml.file ?? await call.hold(bytesOf(xml.data, 'the invoice'), 'invoice.xml'), ...(xml.relation === undefined ? [] : ['--attach-relation', xml.relation]))
      for (const [i, { file: name, data, ...about }] of inside.entries()) {
        args.push('--attach', name ?? await call.hold(bytesOf(data, `attach[${i}]`), `attach-${i}`))
        for (const key of /** @type {const} */ (['name', 'type', 'relation'])) if (about[key] !== undefined) args.push(`--attach-${key}`, about[key])
      }
      return args
    }
    if (xml === null) {
      return await write(options, [source], async (call) => {
        const file = await call.source()
        return ['from-html', file, ...await argsFor(call, file)]
      }, 'warning', more)
    }
    const { output, overwrite, signal, maxMemory, strict, onWarning } = options
    const place = output === undefined ? null : pathOf(output, 'output')
    const aside = draftOutput === undefined ? null : pathOf(draftOutput, 'draftOutput')
    return await anew('from-html', source, { output, overwrite, signal, maxMemory, strict, onWarning }, [], argsFor, {
      lost: 'warning',
      // with `strict` there is no draft either
      draft: aside !== null && !strict ? aside : '-',
      async judge ({ data, report: made, messages }) {
        const { needsReview, look: found, invoice: told, pages, bytes, notes } = made
        const look = found.map((/** @type {any} */ one) => ({ ...one, text: inOurWords(one.text) }))
        // what the XML does not have is nothing, and no empty text
        const seen = { ...told, number: told.number || null, date: told.date || null, currency: told.currency || null, broken: told.broken.map((/** @type {any} */ one) => ({ ...one, line: one.line || null })) }
        /** @type {any} */
        const report = { needsReview, look, invoice: seen, pages, bytes, notes: notes.map(inOurWords) }
        if (needsReview && (strict || !(draft || aside !== null))) {
          throw new NeedsReviewError(report, place !== null && await fs.promises.lstat(path.resolve(place)).then(() => true, () => false), 'from-html')
        }
        if (needsReview) Object.assign(report, aside === null ? { draft: data } : { draftPath: aside })
        else Object.assign(report, place === null ? { data } : { path: place })
        // Nothing of the page is missing: it is that the two say different things. What they say is in `look`, and in no message, for that can come into a log
        const words = new Map(look.map((/** @type {any} */ one) => [one.text, withoutFigures(one)]))
        const said = new Map([...more, ...messages.map((m) => words.has(m.text) ? { ...m, partial: false, text: String(words.get(m.text)) } : m)].map((m) => [m.text, m]))
        return { value: report, messages: [...said.values()], loud: look.filter((/** @type {any} */ one) => one.kind === 'error').map(withoutFigures) }
      }
    })
  }

  /** @param {Source} source @param {import('./index').ReadOptions} [options] */
  async function read (source, options = {}) {
    const { pages, find, maxBytes, links, emphasis } = options
    /** @type {string[]} */
    const args = []
    if (pages !== undefined) args.push('--pages', pagesOf(pages))
    if (find !== undefined) args.push('--find', find)
    if (maxBytes !== undefined) args.push('--max-bytes', String(maxBytes))
    if (links !== undefined) args.push('--links', links)
    if (emphasis === false) args.push('--no-emphasis')
    return await calling(options, [source], async (call) => {
      const { out, messages } = await call.run(['read', await call.source(), ...args])
      return { value: textOf(out), messages }
    })
  }

  return {
    compress, encrypt, pii, redact, tag,
    merge: noticing('merge', 1, merge, tell),
    rotate: noticing('rotate', 2, rotate, tell),
    selectPages: noticing('selectPages', 1, selectPages, tell),
    split: noticing('split', 1, split, tell),
    extractImages: noticing('extractImages', 1, extractImages, tell),
    attachments: noticing('attachments', 1, attachments, tell),
    decrypt: noticing('decrypt', 1, decrypt, tell),
    readForm: noticing('readForm', 1, readForm, tell),
    fillForm: noticing('fillForm', 2, fillForm, tell),
    fromHtml: noticing('fromHtml', 1, fromHtml, tell),
    read: noticing('read', 1, read, tell)
  }
}
