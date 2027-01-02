// An open PDF and its pages.
'use strict'
const { PdfbloodError, PasswordError, UsageError, isAboutPages, errorOf, errorOfAll, cutOff, messagesOf, jsonOf, camelled, fromJson, viewOf, takenOver } = require('./messages.js')
const { noticing } = require('./options.js')

/** @typedef {import('./index').Message} Message */
/** @typedef {import('./index').Box} Box */
/** @typedef {import('./index').Page} PageShape */
/** @typedef {import('./index').PDF} PDFShape */
/** @typedef {InstanceType<ReturnType<typeof import('./run.js')>['Run']>} Run */
/** @typedef {{ page: number | null, result: any, error: import('./index').Problem | null, continues_page?: number }} Line */

// A program that reads on ahead of the caller is stopped by its full pipe after some pages, and holds some 10 MB. Text,
// tables, words and one more side by side are usual; more are not worth keeping.
const MOST_STREAMS = 4
const MOST_KEPT = 16
// Windows allows 32767 characters for all arguments, and a range takes at most 16: two numbers up to 2000000 and two marks.
const MOST_RANGES = 1500

// Node.js 18 has it from 18.18 on
/** @type {typeof Symbol.asyncDispose} */
const asyncDispose = Symbol.asyncDispose ?? Symbol.for('nodejs.asyncDispose')

/** What the program gave for one page. `afterPrevious`: the page before was read in the same run, so that a table that goes on
 * from there was noticed; `trouble`: what was missing from that page.
 * @typedef {{ number: number, line: string, value: Line | null, afterPrevious: boolean, problems: Message[], trouble: Message[] }} Entry */

/** The program going through pages in order. @typedef {{ run: Run, pending: number[], at: number, before: number, trouble: Message[] }} Stream */

/** The last page asked for with one command and its options, and the program that reads on from there.
 * @typedef {{ last: number, entry: Entry | null, stream: Stream | null, asked: number, turn: Promise<unknown> }} Slot */

/** `1-3,7` and how many numbers it holds: all of them, or as many as fit in one argument.
 * @param {Iterable<number>} numbers */
function specOf (numbers) {
  /** @type {[number, number][]} */
  const ranges = []
  let count = 0
  let last
  for (const n of numbers) {
    if (last && last[1] === n - 1) last[1] = n
    else if (ranges.length === MOST_RANGES) break
    else {
      last = /** @type {[number, number]} */ ([n, n])
      ranges.push(last)
    }
    count++
  }
  return { spec: ranges.map(([a, b]) => a === b ? `${a}` : `${a}-${b}`).join(','), count }
}

/** @param {import('./index').PageSpec} pages */
function pagesOf (pages) {
  if (typeof pages === 'string') return pages
  const numbers = typeof pages === 'number' ? [pages] : [...pages]
  if (numbers.length === 0) throw new UsageError('pages takes the numbers of one or more pages, from 1', 'bad_page_range')
  const { spec, count } = specOf(numbers)
  if (count !== numbers.length) throw new UsageError(`more than ${MOST_RANGES} separate ranges of pages in one call`, 'bad_page_range')
  return spec
}

/** `{ xTolerance: 3 }` as `--set x_tolerance=3`. @param {object | undefined} settings */
function settingsOf (settings) {
  const out = []
  for (const [name, value] of Object.entries(settings ?? {})) {
    if (value !== undefined && value !== null) out.push('--set', `${name.replace(/[A-Z]/g, (letter) => `_${letter.toLowerCase()}`)}=${value}`)
  }
  return out
}

/** The options of Markdown. @param {import('./index').MarkdownOptions} [options] */
function markdownOf ({ links, emphasis, ...settings } = {}) {
  return ['markdown', ...(links === undefined ? [] : ['--links', links]), ...(emphasis === false ? ['--no-emphasis'] : []), ...settingsOf(settings)]
}

/** @param {ReturnType<typeof import('./run.js')>} runs */
module.exports = (runs) => {
  const { Run, onAbort, take, readSource, sameFile, memory, tell, textOf, atOnce } = runs

  /** Runs the program on one file, and keeps what is needed to do that seldom. */
  class File {
    /** @param {import('./core').Read} source @param {import('./index').OpenOptions} options */
    constructor (source, options) {
      this.source = source
      this.options = options
      this.args = [...(options.compat === undefined ? [] : ['--compat', options.compat]), ...memory(options)]
      /** @type {number[] | null} the pages that were asked for; null for all of them */
      this.numbers = null
      this.count = 0
      this.closed = false
      /** how many go through the pages in order right now */
      this.going = 0
      /** @type {Message[]} */
      this.messages = []
      this.known = new Set()
      /** @type {Map<string, Slot>} the last used at the end */
      this.slots = new Map()
      /** @type {Set<Run>} */
      this.live = new Set()
      /** @type {import('./core').Owner} */
      this.owner = { waiting: new Set() }
      const { live } = this
      // these must not know this object: it could never be forgotten
      const stop = () => { for (const run of live) run.stop() }
      this.forget = onAbort(options.signal, stop)
      forgotten.register(this, { stop, forget: this.forget }, this)
    }

    check () {
      this.options.signal?.throwIfAborted()
      if (this.closed) throw new PdfbloodError('the PDF is closed', 'closed')
    }

    /** What to throw when something went wrong: that the caller gave up explains the rest, or that there is another file now. @param {unknown} error */
    async why (error) {
      if (this.options.signal?.aborted) return this.options.signal.reason
      if (this.closed) return new PdfbloodError('the PDF was closed', 'closed')
      return await sameFile(this.source).then(() => error, (changed) => changed)
    }

    /** @param {string[]} command */
    async start (command) {
      // only these read the pages of one file with several threads
      const jobs = this.options.jobs === undefined || !['text', 'markdown'].includes(command[0] ?? '') ? [] : ['--jobs', String(this.options.jobs)]
      this.check()
      const release = await take(this.options.signal, this.owner)
      try {
        this.check()
      } catch (error) {
        release()
        throw error
      }
      return new Run([...command, ...jobs, ...this.args, '--', this.source.path ?? '-'], {
        input: this.source.data, password: this.options.password, most: this.options.maxMemory, release, owner: this.owner, among: this.live
      })
    }

    /** Passes on what is new; but with `strict` nobody gets what is not whole, however often it is asked for.
     * @param {Message[]} messages */
    tell (messages) {
      const fresh = messages.filter((message) => {
        const key = `${message.partial} ${message.text}`
        if (this.known.has(key)) return false
        this.known.add(key)
        this.messages.push(message)
        return true
      })
      tell(fresh, messages, this.options)
    }

    /** The output for the pages of this file in one piece. @param {string[]} command */
    async whole (command) {
      try {
        const run = await this.start(command)
        const { out, said, status, signal } = await run.finish()
        const cut = cutOff(said)
        if (cut !== null) throw cut
        // 6: something is missing, and the messages say what. Every command writes something, if only a line end
        if ((status !== 0 && status !== 6) || out.length === 0) throw errorOfAll(said, status, signal)
        await sameFile(this.source)
        const text = textOf(out)
        // who has given up meanwhile gets the same answer as a moment earlier
        this.check()
        this.tell(messagesOf(said, status))
        return text
      } catch (error) {
        throw await this.why(error)
      }
    }

    /** What the program gave for one page. With `afterPrevious`, by one that knows how the page before ended.
     * @param {string[]} command @param {number} number @returns {Promise<Line>} */
    async page (command, number, afterPrevious = false) {
      this.check()
      const key = command.join('\0')
      const slot = this.slots.get(key) ?? { last: 0, entry: null, stream: null, asked: 0, turn: Promise.resolve() }
      this.slots.delete(key)
      this.slots.set(key, slot)
      slot.asked++
      // one after another, in the order they were asked for
      const mine = slot.turn.then(async () => {
        const { entry } = slot
        if (entry !== null && entry.number === number && (entry.afterPrevious || !afterPrevious)) return entry
        try {
          slot.entry = await this.read(slot, command, number, afterPrevious)
          slot.last = number
          this.check()
          return slot.entry
        } catch (error) {
          await this.drop(slot)
          throw await this.why(error)
        }
      }).finally(() => {
        slot.asked--
        this.trim()
      })
      slot.turn = mine.catch(() => {})
      const entry = await mine
      this.tell(afterPrevious ? [...entry.trouble, ...entry.problems] : entry.problems)
      // a new one each time: callers may change what they get
      const value = entry.value ?? JSON.parse(entry.line)
      entry.value = null
      return value
    }

    /** @param {Slot} slot @param {string[]} command @param {number} number @param {boolean} afterPrevious @returns {Promise<Entry>} */
    async read (slot, command, number, afterPrevious) {
      // again when the program has given way to others: each time it gives at least the page that it was asked for
      for (;;) {
        this.check()
        let { stream } = slot
        let back = false
        if (stream === null || stream.pending[stream.at] !== number || (afterPrevious && stream.before !== number - 1)) {
          await this.drop(slot)
          // One page is read by itself. Whoever asks for the next one too gets a program that reads on; so does everyone
          // for Markdown, which looks over the whole file for its headings before the first page.
          const on = command[0] === 'markdown' || this.going > 0 || slot.asked > 1 || (slot.last > 0 && this.follows(slot.last, number))
          // a table that goes on from the page before is only noticed by who has read that one
          back = number > 1 && (afterPrevious || (command[0] === 'tables' && on && this.follows(number - 1, number)))
          stream = slot.stream = await this.stream(command, number, on, back)
        }
        const { run } = stream
        run.ask(true)
        try {
          // what is wrong with that page was said when it was asked for, or will be
          if (back) await this.next(slot, stream)
          const entry = await this.next(slot, stream)
          if (entry !== null) return entry
        } finally {
          run.ask(false)
        }
      }
    }

    /** Starts the program on a page and, with `on`, those after it; with `back` also on the one before.
     * @param {string[]} command @param {number} number @param {boolean} on @param {boolean} back @returns {Promise<Stream>} */
    async stream (command, number, on, back) {
      /** @type {number[]} */
      const wanted = back ? [number - 1] : []
      if (on) {
        // Markdown looks over the whole file each time, so it is not asked for in parts
        const most = command[0] === 'markdown' ? Infinity : wanted.length + atOnce
        for (const n of this.from(number)) {
          if (wanted.length === most) break
          wanted.push(n)
        }
      } else wanted.push(number)
      const { spec, count } = specOf(wanted)
      wanted.length = count
      const [name, ...options] = /** @type {[string, ...string[]]} */ (command)
      return { run: await this.start([name, '--jsonl', ...options, '--pages', spec]), pending: wanted, at: 0, before: 0, trouble: [] }
    }

    /** The next page of a program; null when it had to give way before that. @param {Slot} slot @param {Stream} stream @returns {Promise<Entry | null>} */
    async next (slot, stream) {
      const { run } = stream
      const number = /** @type {number} */ (stream.pending[stream.at])
      const last = stream.at === stream.pending.length - 1
      const line = await run.line()
      // with the last page comes what there is to say about the file, and that was not said
      if (run.gaveWay && (line === null || last)) {
        slot.stream = null
        return null
      }
      /** @type {Line | null} */
      const value = line === null ? null : jsonOf(line)
      if (line === null || value === null || value.page !== number) {
        slot.stream = null
        const { said, status, signal } = await run.finish()
        throw value?.error ? errorOf(value.error.code, value.error.message) : errorOfAll(said, status, signal)
      }
      if (stream.at === 0) await sameFile(this.source)
      /** @type {Message[]} */
      const problems = []
      const problem = value.error && { partial: true, code: value.error.code, text: `page ${number}: ${value.error.message}` }
      // without a result there is an error to say it
      if (problem && value.result !== null) problems.push(problem)
      const entry = { number, line, value, afterPrevious: number === 1 || stream.before === number - 1, problems, trouble: stream.trouble }
      stream.before = number
      stream.trouble = problem ? [problem] : []
      stream.at++
      if (last) {
        slot.stream = null
        const { said, status, signal } = await run.finish()
        if (status !== 0 && status !== 6 && value.result !== null) throw errorOfAll(said, status, signal)
        // the troubles of single pages came with their lines
        problems.push(...messagesOf(said, status).filter((m) => !m.partial || !isAboutPages(m)))
      }
      return entry
    }

    /** Where a number stands among the pages that were asked for, or where it would. @param {number} number */
    place (number) {
      if (this.numbers === null) return number - 1
      let low = 0
      let high = this.numbers.length
      while (low < high) {
        const middle = (low + high) >> 1
        if (/** @type {number} */ (this.numbers[middle]) < number) low = middle + 1
        else high = middle
      }
      return low
    }

    /** The number at a place. @param {number} index @returns {number | undefined} */
    at (index) {
      if (this.numbers !== null) return this.numbers[index]
      return index >= 0 && index < this.count ? index + 1 : undefined
    }

    get length () {
      return this.numbers?.length ?? this.count
    }

    /** Whether `b` comes right after `a` among the pages. @param {number} a @param {number} b */
    follows (a, b) {
      const index = this.place(a)
      return this.at(index) === a && this.at(index + 1) === b
    }

    /** @param {number} number */
    * from (number) {
      for (let i = this.place(number); i < this.length; i++) yield /** @type {number} */ (this.at(i))
    }

    /** @param {Slot} slot */
    async drop (slot) {
      if (slot.stream === null) return
      const { run } = slot.stream
      slot.stream = null
      await run.stop()
    }

    /** Lets go of what is not in use. */
    trim () {
      let reading = 0
      for (const slot of this.slots.values()) if (slot.stream !== null) reading++
      for (const [key, slot] of this.slots) {
        if (reading <= MOST_STREAMS && this.slots.size <= MOST_KEPT) return
        if (slot.asked > 0) continue
        if (slot.stream !== null) {
          this.drop(slot)
          reading--
        }
        if (this.slots.size > MOST_KEPT) this.slots.delete(key)
      }
    }

    /** Stops what reads ahead. */
    async rest () {
      await Promise.all([...this.slots.values()].map((slot) => slot.asked > 0 ? undefined : this.drop(slot)))
    }

    async close () {
      this.closed = true
      forgotten.unregister(this)
      this.forget()
      for (const one of [...this.owner.waiting]) one.fail(new PdfbloodError('the PDF was closed', 'closed'))
      await Promise.all([...this.live].map((run) => run.stop()))
      this.slots.clear()
      this.source = { path: null, data: new Uint8Array(0), mark: null }
    }
  }

  /** @type {FinalizationRegistry<{ stop: () => void, forget: () => void }>} for those that nobody closed */
  const forgotten = new FinalizationRegistry(({ stop, forget }) => {
    forget()
    stop()
  })

  /** @implements {PageShape} */
  class Page {
    /** @type {File} */
    #file
    /** @type {Box | null} */
    #box

    /** @param {File} file @param {number} number @param {Box | null} box */
    constructor (file, number, box) {
      this.#file = file
      this.#box = box
      this.pageNumber = number
    }

    /** @param {string[]} command */
    async #get (...command) {
      return this.#result(await this.#file.page(this.#box === null ? command : [...command, '--crop', String(this.#box)], this.pageNumber))
    }

    /** @param {Line} line */
    #result (line) {
      if (line.result === null) throw errorOf(line.error?.code ?? 'internal_error', line.error?.message ?? 'nothing was read', this.pageNumber)
      return line.result
    }

    /** @param {Box} box */
    crop (box) {
      const [x0, top, x1, bottom] = box
      if (![x0, top, x1, bottom].every(Number.isFinite) || x0 >= x1 || top >= bottom) throw new UsageError('a box is [x0, top, x1, bottom], from its left upper corner to its right lower one', 'bad_crop')
      return new Page(this.#file, this.pageNumber, [x0, top, x1, bottom])
    }

    async size () {
      const { width, height, rotation } = this.#result(await this.#file.page(['info'], this.pageNumber))
      const box = this.#box
      return box === null ? { width, height, rotation } : { width: box[2] - box[0], height: box[3] - box[1], rotation }
    }

    /** @param {import('./index').TextOptions} [options] */
    async extractText ({ layout, ...settings } = {}) {
      return await this.#get('text', ...(layout ? ['--layout'] : []), ...settingsOf(settings))
    }

    /** @param {import('./index').WordOptions} [options] */
    async extractWords (options) {
      return await this.#get('words', ...settingsOf(options))
    }

    async extractChars () {
      return await this.#get('chars')
    }

    /** @param {import('./index').TableSettings} [settings] @returns {Promise<import('./index').Table[]>} */
    async extractTables (settings) {
      return await this.#get('tables', ...settingsOf(settings))
    }

    /** @param {import('./index').TableSettings} [settings] */
    async extractTable (settings) {
      let best = null
      let most = -1
      for (const table of await this.extractTables(settings)) {
        const cells = table.reduce((sum, row) => sum + row.filter((cell) => cell !== null).length, 0)
        if (cells > most) [best, most] = [table, cells]
      }
      return best
    }

    async continuesPage () {
      const line = await this.#file.page(['tables'], this.pageNumber, true)
      // when its tables cannot be read, nobody knows
      this.#result(line)
      return line.continues_page ?? null
    }

    /** @param {import('./index').MarkdownOptions} [options] */
    async extractMarkdown (options) {
      return await this.#get(...markdownOf(options))
    }

    /** @returns {Promise<import('./index').Link[]>} */
    async links () {
      return camelled(await this.#get('links'))
    }

    /** @param {{ look?: boolean | undefined }} [options] */
    async inspect ({ look = false } = {}) {
      const line = await this.#file.page(look ? ['inspect', '--look'] : ['inspect'], this.pageNumber)
      return camelled({ page: this.pageNumber, ...this.#result(line), ...(line.error ? { error: line.error } : {}) })
    }
  }

  /** @implements {PDFShape} */
  class PDF {
    /** @type {File} */
    #file
    /** @type {Page[] | null} */
    #pages = null

    /** @param {File} file @param {boolean} encrypted */
    constructor (file, encrypted) {
      this.#file = file
      this.pageCount = file.count
      this.encrypted = encrypted
    }

    get pages () {
      this.#pages ??= Array.from({ length: this.#file.length }, (_, i) => this.#at(i))
      return this.#pages
    }

    /** @param {number} index */
    #at (index) {
      return new Page(this.#file, /** @type {number} */ (this.#file.at(index)), null)
    }

    /** @param {number} number */
    page (number) {
      const file = this.#file
      if (!Number.isInteger(number) || file.at(file.place(number)) !== number) throw new UsageError(`there is no page ${number}: ${file.numbers === null ? `the document has ${file.count} pages` : 'it is not one of those the PDF was opened with'}`, 'bad_page_range')
      return new Page(file, number, null)
    }

    async * [Symbol.asyncIterator] () {
      const file = this.#file
      file.going++
      try {
        for (let i = 0; i < file.length; i++) {
          file.check()
          yield this.#at(i)
        }
      } finally {
        // also when the caller leaves the loop halfway
        if (--file.going === 0) await file.rest()
      }
    }

    get messages () {
      return [...this.#file.messages]
    }

    /** @param {string[]} command */
    async #command (...command) {
      const file = this.#file
      if (file.numbers !== null) command.push('--pages', pagesOf(file.numbers))
      return await file.whole(command)
    }

    async info () {
      return fromJson(await this.#command('info', '--json'))
    }

    /** @param {{ look?: boolean | undefined }} [options] */
    async inspect ({ look = false } = {}) {
      return fromJson(await this.#command('inspect', '--json', ...(look ? ['--look'] : [])))
    }

    /** @param {import('./index').MarkdownOptions} [options] */
    async extractMarkdown (options) {
      return await this.#command(...markdownOf(options))
    }

    async links () {
      return fromJson(await this.#command('links', '--json'))
    }

    async close () {
      await this.#file.close()
    }

    async [asyncDispose] () {
      await this.close()
    }
  }

  /** @param {import('./index').Source} source @param {import('./index').OpenOptions} [options] */
  async function open (source, options = {}) {
    options = { ...options }
    options.signal?.throwIfAborted()
    const { jobs } = options
    if (jobs !== undefined && !(Number.isInteger(jobs) && jobs >= 1 && jobs <= 256)) throw new UsageError('jobs takes a whole number from 1 to 256', 'usage')
    // A copy, for these bytes are read again with every run of the program, and the caller may have other plans for the memory: as soon as
    // the call returns, so nothing may wait before this
    const view = viewOf(source)
    if (view !== null) source = options.transfer ? takenOver(view) : new Uint8Array(view)
    /** @type {number[] | null} */
    let wanted = null
    if (options.pages !== undefined) {
      wanted = [...new Set(options.pages)].sort((a, b) => a - b)
      if (wanted.length === 0 || !wanted.every((n) => Number.isInteger(n) && n > 0)) throw new UsageError('pages takes the numbers of one or more pages, from 1', 'bad_page_range')
    }
    const file = new File(await readSource(source, options), options)
    try {
      const first = wanted?.[0] ?? 1
      const info = jsonOf(await file.whole(['info', '--json', '--pages', String(first)]))
      if (info.page_count === null) {
        // `info` only says that it is encrypted; the others say why they cannot open it
        await file.page(['text'], first)
        throw new PasswordError('the document cannot be opened', 'encrypted')
      }
      if (info.pages.length === 0) throw info.error ? errorOf(info.error.code, info.error.message) : new PdfbloodError('no page could be read')
      const last = wanted?.at(-1) ?? 1
      if (last > info.page_count) throw new UsageError(`there is no page ${last}: the document has ${info.page_count} pages`, 'bad_page_range')
      file.count = info.page_count
      file.numbers = wanted
      // the first page is known now
      const { page, error = null, ...result } = info.pages[0]
      const line = JSON.stringify({ page, result: Object.keys(result).length > 0 ? result : null, error })
      file.slots.set('info', { last: first, entry: { number: first, line, value: null, afterPrevious: false, problems: [], trouble: [] }, stream: null, asked: 0, turn: Promise.resolve() })
      return new PDF(file, info.encrypted)
    } catch (error) {
      await file.close()
      throw error
    }
  }

  return { open: noticing('open', 1, open, tell), pagesOf }
}
