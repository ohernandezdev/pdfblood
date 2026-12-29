// New files from old ones: merge, split, rotate, select pages, take out images, read and fill forms, compress, encrypt, decrypt; from HTML; and `read`.
// Each function is one run of the program. A source is never changed.
'use strict'
const { PdfbloodError, UsageError, errorOfAll, messagesOf, fromJson } = require('./messages.js')
const { waitsForScripts } = require('./scripts.js')

const FINISH_FIRST = 'the page has scripts and almost nothing else, and scripts are not run: what they would show is missing. Finish the HTML first, ' +
  'as in https://github.com/ohernandezdev/pdfblood/blob/main/docs/node.md#pages-that-need-javascript'

/** @typedef {import('./index').Source} Source */
/** @typedef {import('./index').RunOptions} RunOptions */
/** @typedef {import('./index').PageSpec} PageSpec */
/** @typedef {{ output?: string | URL | undefined, overwrite?: boolean | undefined }} Output */

/**
 * @param {import('./core').Builtins} node
 * @param {ReturnType<typeof import('./run.js')>} runs
 * @param {(pages: PageSpec) => string} pagesOf
 */
module.exports = ({ fs, os, path }, { Run, onAbort, take, keep, letGo, folders, pathOf, readSource, memory, tell, textOf, bytesFrom, nowhere, linesOf }, pagesOf) => {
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

    /** A source as an argument. `apart`: bytes go through a file. @param {number} [number] @param {(data: Uint8Array) => boolean} [apart] */
    async source (number = 0, apart = () => false) {
      const { path: file, data } = /** @type {import('./core').Read} */ (this.sources[number])
      if (data === null) return file
      if (apart(data)) return await this.hold(data, `bytes-${number + 1}.pdf`)
      // standard input can be named once; what comes after goes through a file
      if (this.input === null) {
        this.input = data
        return '-'
      }
      return await this.hold(data, `bytes-${number + 1}.pdf`)
    }

    /** Runs it once. `lost` is the kind of line with which the program says that something is missing; `into`: the folder for what it makes;
     * `told` gets what it printed, also when the call was given up.
     * @param {string[]} args @param {{ lost?: string | undefined, writes?: boolean, into?: string | undefined, told?: (report: Uint8Array | null) => void }} [how] */
    async run (args, { lost, writes = false, into, told } = {}) {
      const { signal, password, maxMemory } = this.options
      signal?.throwIfAborted()
      const run = new Run([...args, ...memory(this.options)], { input: this.input, password, writes, fonts: this.fonts, into: into ?? null, most: maxMemory, release: this.release, secret: this.secret, tells: told !== undefined })
      const forget = onAbort(signal, () => { run.stop() })
      let done
      try {
        done = await run.finish()
      } catch (error) {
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
      // 6: something is missing, and the messages say what
      if ((done.status !== 0 && done.status !== 6) || done.out.length === 0) throw errorOfAll(this.reasons ? withReasons(done.said) : done.said, done.status, done.signal)
      return { out: done.out, messages: messagesOf(done.said, done.status, lost) }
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

  /** @param {unknown} value */
  const isPath = (value) => typeof value === 'string' || value instanceof URL

  /** @template T @param {RunOptions} options @param {unknown[]} sources @param {(call: Call) => Promise<{ value: T, messages: import('./index').Message[] }>} work */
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
    tell(done.messages, done.messages, options)
    return done.value
  }

  /** A command that makes one PDF: as bytes, or as a file whose path comes back.
   * @param {RunOptions & Output} options @param {unknown[]} sources @param {(call: Call) => Promise<string[]>} args @param {string} [lost]
   * @param {import('./index').Message[]} [more] what this library has to say itself @returns {Promise<any>} */
  async function write (options, sources, args, lost, more = []) {
    const { output, overwrite } = options
    const file = output === undefined ? null : pathOf(output, 'output')
    const to = file === null ? ['-o', '-'] : ['-o', path.resolve(file), '--json', ...(overwrite ? ['--force'] : [])]
    return await calling(options, sources, async (call) => {
      const { out, messages } = await call.run([...await args(call), ...to], { lost, writes: file !== null })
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
      for (const one of value) {
        // in the JSON, odd characters of the caller's own folder are written as escapes; the name of a file has none
        const name = one[key] === null ? null : path.basename(one[key])
        delete one[key]
        if (folder === null) one.data = name === null ? null : await fs.promises.readFile(path.join(into, name))
        else one.path = name === null ? null : path.join(folder, name)
      }
      return { value, messages }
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

  /** compress, encrypt or decrypt: the bytes, or null for a file that has its place, and what the program tells of it. When the call fails or is
   * given up, no matter when, there is no new file where there was none before.
   * @param {string} command @param {Source} source @param {RunOptions & Output} options without passwords @param {[words: unknown, what: string, option: string, isNew: boolean][]} passwords
   * @param {string[]} args @param {boolean} [reports] whether what it tells is wanted beside bytes @returns {Promise<{ data: any, report: any }>} */
  async function anew (command, source, options, passwords, args, reports = false) {
    const { output, overwrite } = options
    const file = output === undefined ? null : pathOf(output, 'output')
    const full = file === null ? null : path.resolve(file)
    const secret = linesOf === null ? null : linesOf(passwords.map(([words, what, , isNew]) => [words, what, isNew]))
    const names = passwords.filter(([words]) => words !== undefined && words !== '').flatMap(([, , option]) => [option, '-'])
    const dry = args.includes('--dry-run')
    /** @type {any} */
    let report = null
    const told = (/** @type {Uint8Array | null} */ text) => {
      // one line, and whole only with its end
      if (text === null || text.at(-1) !== 10) return
      try {
        report = fromJson(textOf(text))
      } catch { /* said below, unless something else is wrong */ }
    }
    try {
      return await calling(options, [source], async (call) => {
        call.secret = secret
        // the command would make a file of its own name in there
        if (full !== null && (await fs.promises.stat(full).catch(() => null))?.isDirectory()) throw new UsageError(`output takes the name of a file; ${file} is a directory`, 'usage')
        // The program takes a line that begins as a PDF does, or a PDF that does not, for a password that was forgotten
        const all = [command, await call.source(0, (data) => names.length > 0 && (textOf(data.subarray(0, 5)) !== '%PDF-' || passwords.some(([words]) => typeof words === 'string' && words.includes('%PDF-')))), ...names, ...args]
        if (full === null && !reports) {
          const { out, messages } = await call.run([...all, '-o', '-'])
          return { value: { data: out, report }, messages }
        }
        const into = full === null && !dry ? await call.place('new') : undefined
        if (into !== undefined) await fs.promises.mkdir(into, { recursive: true })
        const to = dry ? [] : ['-o', full ?? path.join(/** @type {string} */ (into), 'new.pdf')]
        const { out, messages } = await call.run([...all, ...to, '--json', ...(overwrite ? ['--force'] : [])], { writes: full !== null, into, told })
        report ??= fromJson(textOf(out))
        return { value: { data: into === undefined ? null : await fs.promises.readFile(path.join(into, 'new.pdf')), report }, messages }
      })
    } catch (error) {
      if (full !== null && report !== null) await takeBack(full, report)
      throw error
    } finally {
      secret?.fill(0)
    }
  }

  /** @param {string} what */
  function needsLocks (what) {
    if (linesOf === null) throw new PdfbloodError(`${what} is not part of the WebAssembly version: it takes the pdfblood program, in Node.js, Bun or Deno`, 'unsupported_feature')
  }

  /** @param {Source} source @param {any} [options] @returns {Promise<any>} */
  async function compress (source, options = {}) {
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
    const { data, report: { input, output, outputMark, replaced, ...report } } = await anew('compress', source, rest, [[password, 'the password', '--password-file', false]], args, true)
    if (data !== null) report.data = data
    else if (!dryRun) report.path = pathOf(rest.output, 'output')
    return report
  }

  /** @param {Source} source @param {any} options @returns {Promise<any>} */
  async function encrypt (source, options) {
    needsLocks('encrypt')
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

  /** @param {string | Uint8Array | { file: string | URL }} page @param {RunOptions & Output & import('./index').HtmlOptions} [options] */
  async function fromHtml (page, options = {}) {
    if (typeof page === 'string' && !page.includes('<')) throw new TypeError("fromHtml takes the page itself, and this has no tag in it; a file is given as { file: 'page.html' }")
    const { paper, landscape, margin, tagged, pdfUa, base, allow, files, fonts } = options
    /** @type {Source} */
    const source = typeof page === 'string' ? bytesFrom(page) : 'file' in page ? page.file : page
    if (files !== undefined && base !== undefined) throw new UsageError('fromHtml takes one of base and files', 'usage')
    /** @type {string[]} */
    const args = []
    if (paper !== undefined) args.push('--paper', paper)
    if (landscape) args.push('--landscape')
    if (margin !== undefined) args.push('--margin', margin)
    if (tagged) args.push('--tagged')
    if (pdfUa) args.push('--pdf-ua')
    // A page that is not a file has no folder. Without one that the caller names it gets none, not the one this process
    // happens to be in.
    const lost = base === undefined && files === undefined && !(typeof page === 'object' && 'file' in page)
    if (base !== undefined) args.push('--base', path.resolve(pathOf(base, 'base')))
    else if (lost) args.push('--base', nowhere)
    for (const folder of allow === undefined ? [] : typeof allow === 'string' || allow instanceof URL ? [allow] : allow) args.push('--allow', path.resolve(pathOf(folder, 'allow')))
    /** @type {import('./index').Message[]} */
    const more = []
    return await write(options, [source], async (call) => {
      const file = await call.source()
      call.reasons = Boolean(pdfUa)
      // a page is a hundred times smaller than what it takes to print it, so to look at it costs nothing
      const text = call.input ?? await fs.promises.readFile(file)
      if (waitsForScripts(textOf(text))) more.push({ partial: true, code: null, text: FINISH_FIRST })
      if (files !== undefined) args.push('--base', await call.holdAll('page', Object.entries(files), 'files'))
      if (fonts !== undefined) call.fonts = await call.holdAll('fonts', [...fonts].map((font, i) => [`${i}.${fontEnding(font)}`, font]), 'fonts')
      if (lost) call.explain = (text) => text.replace(/ was not loaded: no such file/, '$&: the page has no folder; `base` names one')
      return ['from-html', file, ...args]
    }, 'warning', more)
  }

  /** @param {Source} source @param {import('./index').ReadOptions} [options] */
  async function read (source, options = {}) {
    const { pages, find, maxBytes, links } = options
    /** @type {string[]} */
    const args = []
    if (pages !== undefined) args.push('--pages', pagesOf(pages))
    if (find !== undefined) args.push('--find', find)
    if (maxBytes !== undefined) args.push('--max-bytes', String(maxBytes))
    if (links !== undefined) args.push('--links', links)
    return await calling(options, [source], async (call) => {
      const { out, messages } = await call.run(['read', await call.source(), ...args])
      return { value: textOf(out), messages }
    })
  }

  return { merge, rotate, selectPages, split, extractImages, compress, encrypt, decrypt, readForm, fillForm, fromHtml, read }
}
