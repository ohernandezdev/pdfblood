/// <reference types="node" />

/** A PDF: the path of a file, a `file:` URL, or its bytes. Text is always a path. */
export type Source = string | URL | Uint8Array | ArrayBuffer
/** One page, numbers of pages from 1, or what the command takes: `'1-3,8-'`, and `'z-1'` for all of them backwards. */
export type PageSpec = number | string | Iterable<number>
/** x0, top, x1, bottom, in points from the top left corner of the page. */
export type Box = [x0: number, top: number, x1: number, bottom: number]
/** A Buffer with memory of its own, so that it can be the body of a `Response`. */
export type Bytes = ReturnType<typeof Buffer.alloc>

// ---- Options ----

export interface RunOptions {
  /** For encrypted files. It is never among the arguments of a process, and `PDFBLOOD_PASSWORD` is not looked at. `compress`, `encrypt` and
   * `decrypt` send it through a pipe; for the others it is in the environment of the program. */
  password?: string | undefined
  /** Stops the program, and what waits for it is rejected with the reason of the signal. */
  signal?: AbortSignal | undefined
  /** The most memory that the program may use for this file, such as `'512M'`, or bytes. */
  maxMemory?: string | number | undefined
  /** Gets all that is said about the file, each thing once. Without it, what is missing is a warning of the process. */
  onWarning?: ((message: Message) => void) | undefined
  /** Rejects with a `PartialError` when something is missing, instead of giving what could be read. */
  strict?: boolean | undefined
}

export interface OpenOptions extends RunOptions {
  /** Only these pages, numbered from 1. */
  pages?: Iterable<number> | undefined
  /** `'pdfplumber'` gives what pdfplumber gives; or names of rules, with commas. */
  compat?: string | undefined
  /** How many threads may read text and Markdown of a long file, from 1 to 256; never more than 3 do. `jobs: 1` takes the least memory. */
  jobs?: number | undefined
  /** Gives the bytes away instead of having them copied, which saves the memory of a copy: the `ArrayBuffer` of the caller is empty afterwards. A
   * part of a buffer is copied all the same. */
  transfer?: boolean | undefined
}

export interface ToFile {
  /** The path of the new file. */
  output: string | URL
  /** Replaces a file that is there. */
  overwrite?: boolean | undefined
}

export interface ToBytes {
  output?: undefined
  overwrite?: undefined
}

export interface ToDirectory {
  /** Where the new files go. It is made when it is not there. */
  directory: string | URL
  /** Replaces files that are there. */
  overwrite?: boolean | undefined
}

export interface ToMemory {
  directory?: undefined
  overwrite?: undefined
}

/** pdfplumber's settings for words. */
export interface WordOptions {
  xTolerance?: number | undefined
  yTolerance?: number | undefined
  xToleranceRatio?: number | undefined
  keepBlankChars?: boolean | undefined
  useTextFlow?: boolean | undefined
  splitAtPunctuation?: boolean | string | undefined
  expandLigatures?: boolean | undefined
}

export interface TextOptions extends WordOptions {
  /** Keeps the places of the words on the page. */
  layout?: boolean | undefined
  xDensity?: number | undefined
  yDensity?: number | undefined
}

export type TableStrategy = 'auto' | 'lines' | 'lines_strict' | 'text' | 'explicit'

/** pdfplumber's settings for tables. The strategy is `auto` unless another one is given. */
export interface TableSettings {
  verticalStrategy?: TableStrategy | undefined
  horizontalStrategy?: TableStrategy | undefined
  explicitVerticalLines?: readonly number[] | undefined
  explicitHorizontalLines?: readonly number[] | undefined
  snapTolerance?: number | undefined
  snapXTolerance?: number | undefined
  snapYTolerance?: number | undefined
  joinTolerance?: number | undefined
  joinXTolerance?: number | undefined
  joinYTolerance?: number | undefined
  edgeMinLength?: number | undefined
  edgeMinLengthPrefilter?: number | undefined
  minWordsVertical?: number | undefined
  minWordsHorizontal?: number | undefined
  intersectionTolerance?: number | undefined
  intersectionXTolerance?: number | undefined
  intersectionYTolerance?: number | undefined
  textTolerance?: number | undefined
  textXTolerance?: number | undefined
  textYTolerance?: number | undefined
  textXToleranceRatio?: number | undefined
  textKeepBlankChars?: boolean | undefined
  textUseTextFlow?: boolean | undefined
  textSplitAtPunctuation?: boolean | string | undefined
  textExpandLigatures?: boolean | undefined
}

/** Which links Markdown has as `[text](target)`: those to the web, mail addresses and telephones, also those to pages of the file, or none. */
export type LinkMode = 'web' | 'all' | 'none'

export interface MarkdownOptions extends TableSettings {
  /** `'web'` unless something else is given. */
  links?: LinkMode | undefined
  /** `false` leaves out the stars of bold and italic text. */
  emphasis?: boolean | undefined
}

export interface InspectOptions {
  /** Looks into the pictures too, for writing that the text does not have. Slower. */
  look?: boolean | undefined
}

// ---- What comes out ----

/** Rows of cells. `null` is a cell that is not there, such as those that a heading over several columns covers. */
export type Table = (string | null)[][]

export interface Word {
  text: string
  x0: number
  x1: number
  top: number
  bottom: number
}

export interface Char extends Word {
  size: number
  upright: boolean
}

export interface PageSize {
  width: number
  height: number
  rotation: 0 | 90 | 180 | 270
}

/** Why a page, a file or a picture is not complete. */
export interface Problem {
  code: ErrorCode
  message: string
}

/** A page of which nothing could be read, in place of a `T`. */
export type LostPage<T> = { page: number, error: Problem } & { [K in Exclude<keyof T, 'page' | 'error'>]?: undefined }

export interface PageInfo extends PageSize {
  page: number
  hasText: boolean
  error?: Problem
}

export interface Info {
  encrypted: boolean
  pageCount: number
  pages: (PageInfo | LostPage<PageInfo>)[]
  error?: Problem
}

export interface OcrArea {
  reason: 'undecodable' | 'poor_layer' | 'drawn_text' | 'annotation_text' | 'damaged' | 'unread_picture' | 'picture_text'
  box: Box
}

export interface LargeImage {
  /** The part of the page that it covers, from 0 to 1. */
  coverage: number
  /** Readable characters over it. */
  characters: number
  type: 'bilevel' | 'grey' | 'colour' | 'unknown'
}

export interface PageInspection {
  page: number
  width: number
  height: number
  kind: 'text' | 'mixed' | 'scan' | 'empty'
  hasText: boolean
  needsOcr: boolean
  ocrAreas: OcrArea[]
  /** Of a scan with hidden text; else `null`. */
  textLayer: 'usable' | 'poor' | null
  characters: number
  unreadableCharacters: number
  images: number
  /** Pictures that a pattern paints, and those on layers that are off. */
  imagesNotCounted: number
  /** The part of the page that images cover, from 0 to 1. */
  imageCoverage: number
  largeImages: LargeImage[]
  error?: Problem
}

export interface Inspection {
  encrypted: boolean
  pageCount: number
  /** In bytes. */
  fileSize: number
  /** The program that made the file; empty when it does not say. */
  producer: string
  pages: (PageInspection | LostPage<PageInspection>)[]
  error?: Problem
}

interface LinkBase {
  /** The words under it, whole; the title of a bookmark. */
  text: string
  /** The place on the page that it leads to, as far as the file says. */
  toX?: number
  toTop?: number
  /** Its destination by name. */
  name?: string
  /** The target was longer than 8,192 bytes. */
  targetCut?: true
  /** There is more text under it. */
  textCut?: true
}

/** A page of the same file, or `null` for a link that leads nowhere. */
interface ToPage {
  kind: 'page'
  target: `#page=${number}` | null
  toPage: number | null
}

/** What stands in the file, whoever wrote it: look at it before you open it. */
interface ToElsewhere {
  kind: 'web' | 'mail' | 'phone' | 'file' | 'program' | 'script' | 'data' | 'action' | 'other'
  target: string
  /** The page of another file. */
  toPage?: number
}

/** Where a link of a page leads. Nothing of it was opened. */
export type Link = LinkBase & (ToPage | ToElsewhere) & {
  /** A link, a field of a form that does something when it is pressed, or another annotation with an action. */
  from: 'link' | 'button' | 'note'
  over: 'text' | 'picture' | 'nothing'
  box: Box | null
  /** One for each line, when there are several. */
  areas?: Box[]
  /** Viewers do not show it. */
  hidden?: true
}

export type Bookmark = LinkBase & (ToPage | ToElsewhere) & {
  from: 'bookmark'
  /** How deep it stands, from 1. */
  level: number
}

export interface PageLinks {
  page: number
  links: Link[]
  error?: Problem
}

export interface Links {
  pages: (PageLinks | LostPage<PageLinks>)[]
  /** There when all pages of the file were asked for. */
  bookmarks?: Bookmark[]
  error?: Problem
}

export interface Part {
  firstPage: number
  lastPage: number
  bytes: number
  /** That of its bookmark, with `bookmarks`. */
  title?: string
}

export interface PartFile extends Part {
  path: string
}

export interface PartData extends Part {
  data: Bytes
}

export interface ImagePlace {
  page: number
  box: Box
  /** Across and down. */
  dpi: [x: number, y: number]
  tiled?: true
  mask?: true
}

interface Drawn {
  /** How many times the pages draw it. */
  drawn: number
  places: ImagePlace[]
}

export interface Image extends Drawn {
  format: 'png' | 'jpeg' | 'jpeg2000'
  width: number
  height: number
  bytes: number
  color: 'gray' | 'rgb' | 'cmyk'
  /** The bytes are those in the PDF. */
  original: boolean
  /** Colours for printing were brought to RGB by formula. */
  approximate: boolean
  /** What is damaged in it. */
  error: Problem | null
}

/** A picture that could not be read. */
export interface LostImage extends Drawn {
  error: Problem
  format?: undefined
  width?: undefined
  height?: undefined
  bytes?: undefined
  color?: undefined
  original?: undefined
  approximate?: undefined
}

export type ImageFile = (Image & { path: string }) | (LostImage & { path: null })
export type ImageData = (Image & { data: Bytes }) | (LostImage & { data: null })

export interface FieldPlace {
  /** `null` when no page has it. */
  page: number | null
  box: Box
}

/** One of several buttons: the value that it stands for, and what the page says beside it. */
export interface ButtonPlace extends FieldPlace {
  value?: string
  words?: string
}

interface FieldBase {
  name: string
  required: boolean
  readOnly: boolean
  /** What the file, or else the page, calls the field. */
  label: string | null
  /** The label was taken from the words nearest to the field. */
  labelGuessed?: true
  default?: string
  hidden?: true
  /** It has scripts that check, format or calculate its value; they are not run. */
  scripts?: true
}

export interface TextField extends FieldBase {
  type: 'text'
  value: string | null
  multiline: boolean
  maxLength?: number
  places: FieldPlace[]
}

export interface ButtonField extends FieldBase {
  type: 'checkbox' | 'radio'
  value: string | null
  allowed: string[]
  places: ButtonPlace[]
}

export interface ChoiceField extends FieldBase {
  type: 'combo' | 'list'
  /** An array when the field takes several values. */
  value: string | string[] | null
  allowed: string[]
  /** The words for `allowed` that the reader sees, where they are others. */
  shownAs?: string[]
  /** It takes other values than those of `allowed` too. */
  otherValues?: true
  places: FieldPlace[]
}

/** A button to press, or a place for a signature: neither can be filled. */
export interface ValuelessField extends FieldBase {
  type: 'button' | 'signature'
  value: null
  places: FieldPlace[]
}

export type Field = TextField | ButtonField | ChoiceField | ValuelessField

export interface Form {
  fields: Field[]
  /** There is a second description of the form, which was not read. */
  xfa: boolean
  signed: boolean
}

export type FieldValue = string | number | boolean | readonly string[] | null | undefined

/** One thing that was said about a file. */
export interface Message {
  /** Something is missing from the result. Else it is only good to know. */
  partial: boolean
  code: ErrorCode | null
  text: string
}

// ---- An open PDF ----

/** What `await using` asks for, where the types of the language know it. */
type Disposable = SymbolConstructor extends { readonly asyncDispose: infer S extends symbol } ? { [K in S]: () => Promise<void> } : {}

/** One page. It holds no content: each call reads what it gives, and the last result of each kind is kept. */
export interface Page {
  readonly pageNumber: number
  /** The part of the page inside a box. Characters on its edge belong to it. */
  crop(box: Readonly<Box>): Page
  /** The size of the page, or of the part that `crop` gave, and how the page is turned. */
  size(): Promise<PageSize>
  /** The text in reading order. */
  extractText(options?: TextOptions): Promise<string>
  extractWords(options?: WordOptions): Promise<Word[]>
  extractChars(): Promise<Char[]>
  extractTables(settings?: TableSettings): Promise<Table[]>
  /** The table with the most cells, or `null` when there is none. */
  extractTable(settings?: TableSettings): Promise<Table | null>
  /** The number of the page before, when the first table of this one goes on from its last; else `null`. */
  continuesPage(): Promise<number | null>
  extractMarkdown(options?: MarkdownOptions): Promise<string>
  /** Where the links and buttons of the page lead, and the text under them. */
  links(): Promise<Link[]>
  /** What the page holds, and what needs OCR. It is about the whole page, also after `crop`. */
  inspect(options?: InspectOptions): Promise<PageInspection>
}

/** An open PDF. `for await (const page of pdf)` goes through its pages with one run of the program for each kind of result, and
 * leaves nothing running however the loop ends. */
export interface PDF extends AsyncIterable<Page>, Disposable {
  /** The pages of the file, whatever `open` was asked for. */
  readonly pageCount: number
  readonly encrypted: boolean
  /** All pages, or those that `open` was asked for. */
  readonly pages: readonly Page[]
  /** All that was said about the file so far. */
  readonly messages: Message[]
  /** A page by its number, from 1. */
  page(number: number): Page
  /** The size and rotation of every page, and whether it has text. */
  info(): Promise<Info>
  /** What every page holds, and which need OCR. */
  inspect(options?: InspectOptions): Promise<Inspection>
  /** All pages as one text, with a line `<!-- page 2 -->` before each page after the first. */
  extractMarkdown(options?: MarkdownOptions): Promise<string>
  /** The links of every page, and the bookmarks. */
  links(): Promise<Links>
  /** Stops what reads on in the background. */
  close(): Promise<void>
}

/** Opens a PDF. */
export function open(source: Source, options?: OpenOptions): Promise<PDF>

export interface ReadOptions extends RunOptions {
  pages?: PageSpec | undefined
  /** Gives the lines with these words and the pages that say most about them; `'a|b'` finds either. */
  find?: string | undefined
  /** 25,000 unless another number is given; 0 is no limit. */
  maxBytes?: number | undefined
  /** `'web'` unless something else is given. */
  links?: LinkMode | undefined
  /** `false` leaves out the stars of bold and italic text. */
  emphasis?: boolean | undefined
}

/** A file as Markdown for a reader with little room, such as a coding agent: as much as fits, an outline of the rest, and the
 * commands that print more. */
export function read(source: Source, options?: ReadOptions): Promise<string>

// ---- New files ----

/** One PDF of several. A source with only some of its pages is `{ source, pages }`. */
export function merge(sources: Iterable<Source | { source: Source, pages?: PageSpec | undefined }>, options: RunOptions & ToFile): Promise<string>
export function merge(sources: Iterable<Source | { source: Source, pages?: PageSpec | undefined }>, options?: RunOptions & ToBytes): Promise<Bytes>

export interface RotateOptions extends RunOptions {
  /** These pages only. */
  pages?: PageSpec | undefined
}

/** Turns pages clockwise, on top of the turn they have. */
export function rotate(source: Source, by: 90 | 180 | 270, options: RotateOptions & ToFile): Promise<string>
export function rotate(source: Source, by: 90 | 180 | 270, options?: RotateOptions & ToBytes): Promise<Bytes>

/** The pages of `keep`, in that order, or all but those of `drop`. */
export type Selection = { keep: PageSpec, drop?: undefined } | { drop: PageSpec, keep?: undefined }

/** A PDF with some of the pages. */
export function selectPages(source: Source, options: RunOptions & Selection & ToFile): Promise<string>
export function selectPages(source: Source, options: RunOptions & Selection & ToBytes): Promise<Bytes>

export interface SplitOptions extends RunOptions {
  /** So many pages in each file; one unless something else is asked for. */
  every?: number | undefined
  /** `['1-3', [4, 9]]` */
  ranges?: Iterable<string | readonly [first: number, last: number]> | undefined
  /** One file for each bookmark at the top. */
  bookmarks?: boolean | undefined
  /** These pages only. */
  pages?: PageSpec | undefined
}

/** Several PDFs of one. */
export function split(source: Source, options: SplitOptions & ToDirectory): Promise<PartFile[]>
export function split(source: Source, options?: SplitOptions & ToMemory): Promise<PartData[]>

export interface ImageOptions extends RunOptions {
  pages?: PageSpec | undefined
  /** In pixels, for both sides, or across and down. Smaller ones are left out. */
  minSize?: number | readonly [width: number, height: number] | undefined
}

/** The pictures that the pages draw, each once, as PNG, JPEG or JPEG 2000. */
export function extractImages(source: Source, options: ImageOptions & ToDirectory): Promise<ImageFile[]>
export function extractImages(source: Source, options?: ImageOptions & ToMemory): Promise<ImageData[]>

/** A file inside a PDF. `name`, `type`, `relation` and `description` are what whoever made the PDF wrote: a name can be `../../x`, and is no place to write to. */
export interface Attachment {
  name: string
  type: string | null
  relation: string | null
  description: string | null
  /** The profile, when it is an electronic invoice that pdfblood reads. That says nothing of whether the invoice is right. */
  invoice: InvoiceProfile | null
  /** The page that it is pinned to, from 1; `null` for the whole document. */
  page: number | null
  bytes: number
  /** `false` when it is damaged, or when the PDF names it and its data is missing. */
  whole: boolean
  /** A name for it outside, made of `name`: letters, figures, `-`, `_` and `.`, without a folder, and another one for each file. */
  fileName: string
}
export type AttachmentData = Attachment & { data: Bytes | null }
export type AttachmentFile = Attachment & { path: string | null }

/** The files inside a PDF, with their bytes, or in a directory under their `fileName` when you name one. Nothing is opened or run, and without a directory
 * nothing is written to a disk. A small PDF can hold gigabytes: `maxMemory` is also the most that the files may have together when they are given back. */
export function attachments(source: Source, options: RunOptions & ToDirectory): Promise<AttachmentFile[]>
export function attachments(source: Source, options?: RunOptions & ToMemory): Promise<AttachmentData[]>

export interface CompressOptions extends RunOptions {
  /** Lets pictures lose detail: `'screen'` for about 150 pixels an inch, `'print'` for 300. `'archive'` changes no picture and packs everything as
   * well as it can, which takes longer. Without it nothing that is seen or read is lost. */
  for?: 'screen' | 'print' | 'archive' | undefined
  /** The best pictures with which the file is not larger: `'5MB'`, `'800KB'`, or bytes. When it cannot be had safely the error says how small the file gets. */
  maxSize?: string | number | undefined
  /** Writes an encrypted file without its encryption. Else it stays encrypted, with the password that was given. */
  decrypt?: boolean | undefined
  /** Goes on with a signed file, whose signatures do not hold afterwards. */
  breakSignatures?: boolean | undefined
}

export interface BytesByKind {
  pictures: number
  fonts: number
  /** Of the pages. */
  content: number
  /** All else. */
  other: number
}

/** What was done. */
export interface Compressed {
  pages: number
  bytesBefore: number
  bytes: number
  bytesBeforeByKind: BytesByKind
  bytesByKind: BytesByKind
  /** The new file needs the password, as the old one does. */
  encrypted?: true
  /** Missing when no picture lost anything. */
  picturesWithLessDetail?: {
    count: number
    pixelsPerInch: [least: number, most: number]
    /** Of JPEG. */
    quality?: [least: number, most: number]
  }
  /** What was left out, or is different otherwise. */
  notes: string[]
}

export interface CompressedFile extends Compressed {
  path: string
}

export interface CompressedData extends Compressed {
  data: Bytes
}

/** A smaller PDF, never a larger one. `dryRun` writes nothing and tells what would come of it. */
export function compress(source: Source, options: CompressOptions & ToFile & { dryRun?: false | undefined }): Promise<CompressedFile>
export function compress(source: Source, options: CompressOptions & ToBytes & { dryRun: true }): Promise<Compressed>
export function compress(source: Source, options?: CompressOptions & ToBytes & { dryRun?: false | undefined }): Promise<CompressedData>

export type Permission = 'print' | 'copy' | 'change' | 'notes' | 'forms' | 'pages'

export interface EncryptOptions extends RunOptions {
  /** Opens the new file, and nobody gets in without it. At most 127 bytes of UTF-8. */
  password: string
  /** A second one, for who may change the permissions. */
  ownerPassword?: string | undefined
  /** What readers are asked to allow. This is a request and no protection: who can open the file can do everything with it. */
  allow?: 'all' | 'none' | Iterable<Permission> | undefined
  /** Goes on with a signed file, whose signatures do not hold afterwards. */
  breakSignatures?: boolean | undefined
}

/** A PDF that opens only with a password, encrypted with AES-256. A file that needs a password already has to go through `decrypt` first. */
export function encrypt(source: Source, options: EncryptOptions & ToFile): Promise<string>
export function encrypt(source: Source, options: EncryptOptions & ToBytes): Promise<Bytes>

export interface DecryptOptions extends RunOptions {
  /** Goes on with a signed file, whose signatures do not hold afterwards. */
  breakSignatures?: boolean | undefined
}

/** A PDF that opens without a password, of one whose password you have. */
export function decrypt(source: Source, options: DecryptOptions & ToFile): Promise<string>
export function decrypt(source: Source, options?: DecryptOptions & ToBytes): Promise<Bytes>

// ---- Personal data ----

/** What `pii` finds. `text` is one that was given, `unknown` a number of which nothing says what it is. */
export type PiiType = 'ssn' | 'itin' | 'atin' | 'ein' | 'card' | 'account' | 'routing' | 'iban' | 'medicare' | 'medicaid' | 'health_plan' | 'mrn' | 'npi' | 'dea' | 'license' |
  'driver_license' | 'passport' | 'green_card' | 'visa' | 'mrz' | 'vin' | 'plate' | 'device' | 'birth_date' | 'date' | 'age' | 'name' | 'minor' | 'address' | 'phone' | 'fax' |
  'email' | 'url' | 'ip' | 'mac' | 'text' | 'id' | 'unknown' | 'national_id'

/** Where something stands. */
export type Place = 'page' | 'field' | 'note' | 'bookmark' | 'metadata' | 'attachment' | 'tags' | 'link' | 'script' | 'other'

export interface SearchOptions extends RunOptions {
  /** Which types, and what of them may stay: `'all'`, `'hipaa'` or `'court'`. The rules are made for papers of the United States in English. */
  profile?: 'all' | 'hipaa' | 'court' | undefined
  /** Only these types. */
  types?: Iterable<PiiType> | undefined
  /** The least that counts; `'medium'` unless something else is given. */
  sure?: 'low' | 'medium' | 'high' | undefined
  /** Also everything of which nothing says that it is harmless: `--strict` of the command. */
  unexplained?: boolean | undefined
  /** Names and other texts, each found in all the forms in which papers write it. They are in no message, no error and no argument of a process. */
  texts?: Iterable<string> | undefined
}

export interface PiiOptions extends SearchOptions {
  /** Values whole, and not half hidden. */
  show?: boolean | undefined
  /** These pages only. */
  pages?: PageSpec | undefined
}

/** One find. */
export interface Finding {
  /** Its number in the list, from 1. */
  id: number
  type: PiiType
  /** Half hidden, unless `show` was asked for. */
  value: string
  sure: 'low' | 'medium' | 'high'
  /** What speaks for it, in words of pdfblood. */
  why: string
  in: Place
  /** `null` for what is on no page. */
  page: number | null
  /** All of the value, a box for each line. */
  boxes?: Box[]
  /** What the profile wants gone: boxes on a page, else from and to in the characters of the text. */
  remove?: number[][] | number[]
  object?: number
  path?: string
  /** What the profile lets stand. */
  keeps?: string
  /** The find whose name this repeats. */
  sameAs?: number
  repeats?: true
  incomplete?: true
  unseen?: true
  mayBeAskedFor?: true
}

/** A place with numbers and words that are in no find. */
export interface Unexplained {
  page: number
  numbers: number
  words: number
  boxes: Box[]
  /** The rules do not reach this page: it is in another language, or has too much that is in no find. */
  beyondRules?: 'language' | 'many'
}

/** A given name that may be meant at a place, which only a person can judge. `text` is its number among the texts, from 1. */
export interface Doubt {
  text: number
  page: number | null
  kind: 'middle' | 'initial' | 'surname' | 'near' | 'ending' | 'title' | 'halves' | 'alone' | 'part' | 'second'
}

/** What `pii` found. It can be given to `redact` as `finds`, whole or with fewer `findings`; it knows by its digest of which file it is. */
export interface PersonalData {
  profile: 'all' | 'hipaa' | 'court'
  sha256: string
  /** Only for a damaged file that was read by scanning it, as damage was found on the way: `redact` then reads the same. */
  scanned?: true
  values: 'hidden' | 'shown'
  findings: Finding[]
  /** What cannot be read here, such as a scan, a picture or an attached file: a person has to look. */
  unread: { page: number | null, in: Place, why: string, boxes?: Box[], object?: number }[]
  /** Where a person has to look on pages that were read. */
  look: Unexplained[]
  lookFew: Unexplained[]
  columns: { page: number, head: string, values: number }[]
  /** How many finds were left out as less sure than asked for. */
  lessSure: number
  /** With `unexplained`: what stays on each page, and why. */
  kept?: { page: number, groups: { numbers?: number, words?: number, keptAs: string, boxes: Box[] }[] }[]
  /** The numbers of the texts that are nowhere, from 1. */
  notFound?: number[]
  further?: { text: number, page: number | null }[]
  doubts?: Doubt[]
  /** Something was not searched: the list is not complete. */
  error?: Problem
  errors?: Problem[]
}

/** Lists the personal data in a file, for a person who checks it: it misses things, and takes some for what they are not. */
export function pii(source: Source, options?: PiiOptions): Promise<PersonalData>

export interface RedactOptions extends SearchOptions {
  /** What `pii` gave for the same file, or what you left of its `findings`. */
  finds?: Pick<PersonalData, 'findings'> & Partial<PersonalData> | undefined
  /** All that lies in a box goes, the pixels of pictures too. */
  areas?: Iterable<{ page: PageSpec, box: Readonly<Box> }> | undefined
  /** All that lies under something opaque goes: for files that were blacked out by drawing. */
  underBoxes?: boolean | undefined
  /** Also places where a value may mean something else, and longer words that hold a text. */
  everywhere?: boolean | undefined
  /** `'black'` unless something else is given; `'label'` for the kind, such as `[SSN]`; or your word in all marks. */
  mark?: 'black' | 'label' | (string & {}) | undefined
  /** So many figures or letters at the end of each text stay. */
  keepLast?: 1 | 2 | 3 | 4 | undefined
  /** Nothing else on the page moves; the marks then show how wide the texts were. */
  keepPlaces?: boolean | undefined
}

/** Something for a person to look at, on one page or in one part of the file. */
export interface Look {
  /** What it is; the reference says what each of them means. */
  why: 'alone' | 'middle' | 'initial' | 'surname' | 'near' | 'ending' | 'title' | 'halves' | 'part' | 'second' | 'date' | 'still' | 'cut_name' | 'net' | 'columns' |
    'guessed' | 'line' | 'amount' | 'form' | 'further' | 'spelling' | 'words' | 'longer_words' | 'names_of_parts' | 'drawing' | 'missing' | 'few_found' | 'heading' |
    'other_parts' | 'beyond_rules' | 'no_finds' | 'finds' | 'search' | 'no_letter' | 'no_cover' | 'file' | 'unlocked' | 'file_name' | 'other' | 'cut' | 'cut_amount' |
    'letters_unknown' | 'signs_unknown' | 'unread' | 'limit' | 'picture' | 'picture_kept' | 'picture_unseen' | 'shapes' | 'thin_text' | 'covered' | 'covered_picture' | 'field_emptied' | 'field_part' | 'field_grazed' | 'field_beyond' |
    'partly_hidden' | 'mixture' | 'ground_colour' | 'paper_colour' | 'pattern' | 'proposed' | 'addresses' | 'width' | 'repeated' | 'same_page' |
    TagQuestion | TagDoubt | 'unused' | 'wrong' | 'untagged' | 'headings' | 'reading' | 'descriptions' | 'kept' | 'decoration' | 'told_language' |
    'differs' | 'broken' | 'unsure' | 'unchecked'
  /** With an `error` the file needs a review; a `warning` is good to know. */
  kind: 'error' | 'warning'
  code: ErrorCode | null
  /** From 1; `null` when it is on no page. */
  page: number | null
  /** `other`: titles, attachments, metadata and the like. */
  in: 'page' | 'bookmark' | 'note' | 'field' | 'other' | 'file'
  /** Of which texts, by their numbers from 1. The texts themselves are in nothing that comes back. */
  texts?: number[]
  /** Of a text with several names, such as `Jane Roe; Ann Vexmoor`, those that are meant, from 1. */
  names?: number[]
  /** The words of a text that still stand there: `texts[text - 1].slice(from, to)`, with the array that you gave. */
  words?: { text: number, from: number, to: number }[]
  /** Which bookmarks, notes or fields, from 1; the reference says how they are counted. */
  places?: number[]
  /** On a page, where the places are known, 200 at most. */
  boxes?: Box[]
  /** How many places there are. */
  count?: number
  /** Of `tag`: by which `alt` answers it. */
  number?: number
  /** Of `tag`, from the file itself: what a field or a note is called, what could be the answer, and the words that it is about. */
  name?: string
  suggestion?: string
  quotes?: string[]
  /** The sentence, the same for all the pages that it names. */
  text: string
}

export interface Redaction {
  pages: number
  marks: number
  markedPages: { page: number, marks: number }[]
  /** How many finds of each type went. */
  types: Partial<Record<PiiType, number>>
  /** What lay under something opaque. */
  covers: { page: number, box: Box, letters: number, picture: boolean, colour?: 'paper' | 'ground' }[]
  notes: string[]
  /** The numbers of the texts that were found nowhere, from 1. */
  notFound: number[]
  look: Look[]
}

/** Nothing of what was asked for was found in the new file. */
export interface Redacted extends Redaction {
  needsReview: false
}

/** A person has to look at the new file first. */
export interface RedactedDraft extends Redaction {
  needsReview: true
  look: [Look, ...Look[]]
}

/** `bytes`: the size of the new file. */
export type RedactedData = Redacted & { bytes: number, data: Bytes, draft?: undefined, draftPath?: undefined }
export type RedactedFile = Redacted & { bytes: number, path: string, draft?: undefined, draftPath?: undefined }
export type DraftData = RedactedDraft & { bytes: number, draft: Bytes, data?: undefined, path?: undefined }
export type DraftFile = RedactedDraft & { bytes: number, draftPath: string, data?: undefined, path?: undefined }

/** Without one of these a file that a person has to look at first is a `NeedsReviewError`. */
export interface NoDraft {
  draft?: false | undefined
  draftOutput?: undefined
}
export interface DraftBack {
  /** `true`: when a person has to look first, the call does not fail, and the bytes come back as `draft`. */
  draft: boolean
  draftOutput?: undefined
}
export interface DraftAside {
  /** When a person has to look first, the call does not fail, and the file goes to this path: another one than `output`, best in a folder for drafts. */
  draftOutput: string | URL
  draft?: false | undefined
}

/** A PDF without the texts, areas and personal data that are named: the text itself goes, not only its look. The new file is read again and searched
 * before it is given back. When something may be left and a person has to look first, the call is rejected with a `NeedsReviewError`, nothing is written,
 * and `look` of the error says at what; `draft` or `draftOutput` ask for the file all the same, and then `needsReview` is `true` in the result. */
export function redact(source: Source, options: RedactOptions & ToBytes & { dryRun: true, draft?: false | undefined, draftOutput?: undefined }): Promise<Redaction>
export function redact(source: Source, options: RedactOptions & ToFile & NoDraft & { dryRun?: false | undefined }): Promise<RedactedFile>
export function redact(source: Source, options: RedactOptions & ToFile & DraftBack & { dryRun?: false | undefined }): Promise<RedactedFile | DraftData>
export function redact(source: Source, options: RedactOptions & ToFile & DraftAside & { dryRun?: false | undefined }): Promise<RedactedFile | DraftFile>
export function redact(source: Source, options: RedactOptions & ToBytes & NoDraft & { dryRun?: false | undefined }): Promise<RedactedData>
export function redact(source: Source, options: RedactOptions & ToBytes & DraftBack & { dryRun?: false | undefined }): Promise<RedactedData | DraftData>
export function redact(source: Source, options: RedactOptions & DraftAside & { output?: undefined, overwrite?: boolean | undefined, dryRun?: false | undefined }): Promise<RedactedData | DraftFile>

/** What only somebody who knows the file can say. */
export type TagQuestion = 'title' | 'language' | 'picture' | 'drawing' | 'field' | 'note'
/** What pdfblood is not certain of; the reference says what each of them means. */
export type TagDoubt = 'signs' | 'cut' | 'raised' | 'right_to_left' | 'table' | 'fields' | 'heads' | 'merged' | 'rows' | 'joined' | 'place' | 'order' | 'words' | 'borders' |
  'numbers' | 'unread' | 'shapes' | 'lost'

export interface TagOptions extends RunOptions {
  /** Such as `'en'`, `'es'` or `'pt-BR'`. */
  lang?: string | undefined
  title?: string | undefined
  /** What is read out for a picture, a field or a note, by the numbers in `look`. An empty text says that a picture is only decoration. */
  alt?: Readonly<Record<number, string>> | ReadonlyMap<number, string> | undefined
  /** The doubts that somebody has looked at in this file and takes as they are. */
  accept?: Iterable<TagDoubt> | undefined
  /** That of the result with the questions. Then no answer is taken for another file, whose numbers would be those of something else. */
  inputSum?: string | null | undefined
  /** Takes out tags that are there already, and makes new ones. Else such a file is copied, or a `NeedsReviewError` says what is wrong with them. */
  replace?: boolean | undefined
  /** Goes on with a signed file, whose signatures do not hold afterwards. */
  breakSignatures?: boolean | undefined
}

/** What a checker for PDF/UA refuses. */
export interface Refusal {
  /** The clause of ISO 14289-1; `null` when a checker lets it pass and a listener would not. */
  rule: string | null
  reason: string
  /** Empty when it is about the whole file. */
  pages: number[]
}

export interface Tagging {
  /** What a checker for PDF/UA will say. With `'refused'` the file does not pass, and `refused` has what and where; no answer mends that. `'open'`: it passes once
   * the questions are answered. `'unread'`: it may pass, but some of its text cannot be read out. `null` for a file that had tags and was copied. */
  checker: 'passes' | 'refused' | 'open' | 'unread' | null
  refused: Refusal[]
  look: Look[]
  pages: number
  /** By what the file is known again: give it back with the answers. */
  inputSum: string | null
  title: string | null
  titleFrom: 'answer' | 'file' | null
  lang: string | null
  langFrom: 'answer' | 'file' | 'text' | null
  /** How many of each there are now. */
  tags: { headings: number, paragraphs: number, lists: number, tables: number, figures: number, links: number, fields: number, notes: number }
  /** The file had tags, and is given back as it was. */
  copied: boolean
  /** Fields that are described by the words beside them. */
  taken: { number: number, page: number, box: Box, sum: string, name: string, words: string }[]
  /** What is not read out, such as the numbers of the pages. */
  leftOut: { kind: 'page_number' | 'again' | 'picture_again' | 'shape' | 'artifact' | 'unseen' | 'layer' | 'twice' | 'sign', pages: number[], text?: string, texts?: string[], places?: { page: number, box: Box }[] }[]
  /** Where some programs can read two words as one. */
  borders: { inLine: number, lineEnd: number, pages: number[] }
  doubts: TagDoubt[]
  accepted: TagDoubt[]
  textsLost: number
  descriptionsKept: number
  descriptionsLost: number
  /** The new file needs the password, as the old one does. */
  encrypted?: true
  notes: string[]
}

/** Nothing is open or in doubt. Whether a checker lets it pass is another question: see `checker`. */
export type Tagged = Tagging & { needsReview: false, bytes: number }
export type TaggedDraft = Tagging & { needsReview: true, look: [Look, ...Look[]], bytes: number }
export type TaggedData = Tagged & { data: Bytes, draft?: undefined, draftPath?: undefined }
export type TaggedFile = Tagged & { path: string, draft?: undefined, draftPath?: undefined }
export type TaggedDraftData = TaggedDraft & { draft: Bytes, data?: undefined, path?: undefined }
export type TaggedDraftFile = TaggedDraft & { draftPath: string, data?: undefined, path?: undefined }

/** Puts tags into a PDF that has none, so that a screen reader finds headings, lists, tables and the order. It does not make a PDF accessible: listen to it, and compare
 * it with the original. While a question is open or a doubt not accepted, the call is rejected with a `NeedsReviewError`, nothing is written, and `look` of the error
 * has what it is; `draft` or `draftOutput` ask for the file all the same. A file that only a checker refuses is given back, with `checker: 'refused'` and a warning.
 * `dryRun` writes nothing, does not fail, and gives the questions. */
export function tag(source: Source, options: TagOptions & ToBytes & { dryRun: true, draft?: false | undefined, draftOutput?: undefined }): Promise<Tagging & { needsReview: boolean }>
export function tag(source: Source, options: TagOptions & ToFile & NoDraft & { dryRun?: false | undefined }): Promise<TaggedFile>
export function tag(source: Source, options: TagOptions & ToFile & DraftBack & { dryRun?: false | undefined }): Promise<TaggedFile | TaggedDraftData>
export function tag(source: Source, options: TagOptions & ToFile & DraftAside & { dryRun?: false | undefined }): Promise<TaggedFile | TaggedDraftFile>
export function tag(source: Source, options?: TagOptions & ToBytes & NoDraft & { dryRun?: false | undefined }): Promise<TaggedData>
export function tag(source: Source, options: TagOptions & ToBytes & DraftBack & { dryRun?: false | undefined }): Promise<TaggedData | TaggedDraftData>
export function tag(source: Source, options: TagOptions & DraftAside & { output?: undefined, overwrite?: boolean | undefined, dryRun?: false | undefined }): Promise<TaggedData | TaggedDraftFile>

/** The fields of a form with their values and what they take. */
export function readForm(source: Source, options?: RunOptions): Promise<Form>

export interface FillOptions extends RunOptions {
  /** A TrueType file for letters that the fonts of the form do not have. */
  font?: string | URL | Uint8Array | ArrayBuffer | undefined
  /** Makes the fields part of the page. */
  flatten?: boolean | undefined
}

/** Fills the fields of a form: `{ name: 'Ada', agree: true, days: ['Mon', 'Wed'] }`, or what `readForm` gave with other values in
 * it. All values are accepted or nothing is written. */
export function fillForm(source: Source, values: Record<string, FieldValue> | Form | null, options: FillOptions & ToFile): Promise<string>
export function fillForm(source: Source, values: Record<string, FieldValue> | Form | null, options?: FillOptions & ToBytes): Promise<Bytes>

export interface HtmlOptions {
  /** `'A4'`, `'letter'` or `'210mmx297mm'`; wins over the `@page` rules of the page. */
  paper?: string | undefined
  landscape?: boolean | undefined
  /** One to four lengths as in CSS: `'20mm 15mm'`. */
  margin?: string | undefined
  /** Prints the content larger or smaller, from 0.1 to 2; the margins stay. */
  scale?: number | undefined
  /** A piece of HTML for the top of every page, over its margin. Elements with the class `pageNumber`, `totalPages`, `title` or `date` are
   * filled in. Each text needs a `font-size`: without one it has a single pixel, as in Puppeteer. */
  header?: string | undefined
  /** The same for the foot of every page. */
  footer?: string | undefined
  /** Writes the structure of the page into the PDF, for screen readers: headings, lists, tables, links, words of pictures. */
  tagged?: boolean | undefined
  /** The same, and the file keeps to the standard PDF/UA-1. A page that lacks what this needs, such as a title, is refused, and the error says why. */
  pdfUa?: boolean | undefined
  /** A file for archives, PDF/A-2 or -3. A page that has what this forbids is refused, and the error says why. */
  pdfA?: '2b' | '2u' | '2a' | '3b' | '3u' | '3a' | undefined
  /** Files that go into the PDF. A PDF/A-2 takes none. */
  attach?: Iterable<FileInside> | undefined
  /** The folder where relative addresses begin. Files in it and below it can be read. A page that is not a file has none without this. */
  base?: string | URL | undefined
  /** More folders that the page may read files from. */
  allow?: string | URL | Iterable<string | URL> | undefined
  /** Files of the page by their names, as bytes or as text: `{ 'style.css': css, 'images/logo.png': bytes }`. They take the place of `base`. */
  files?: Record<string, string | Uint8Array | ArrayBuffer> | undefined
  /** Fonts as bytes, instead of those of the computer: the page names them by their families. */
  fonts?: Iterable<Uint8Array | ArrayBuffer> | undefined
}

/** What a file is to the page: data that it shows, its source, an alternative to it, or a supplement. */
export type FileRelation = 'data' | 'source' | 'alternative' | 'supplement' | 'unspecified'
/** A file that goes into a PDF: what is in it, text or bytes, or where it is. `type` is such as `text/csv`; without it the ending of the name says it. */
export type FileInside =
  | { data: string | Uint8Array | ArrayBuffer, name: string, type?: string | undefined, relation?: FileRelation | undefined, file?: undefined }
  | { file: string | URL, name?: string | undefined, type?: string | undefined, relation?: FileRelation | undefined, data?: undefined }

export type InvoiceProfile = 'MINIMUM' | 'BASIC WL' | 'BASIC' | 'EN 16931' | 'EXTENDED' | 'XRECHNUNG'
/** The XML of an invoice in the syntax CII: itself, as text or bytes, or where it is. */
export type InvoiceXml = string | Uint8Array | ArrayBuffer
  | { data: string | Uint8Array | ArrayBuffer, relation?: FileRelation | undefined, file?: undefined }
  | { file: string | URL, relation?: FileRelation | undefined, data?: undefined }

/** What the XML says, and what was found in it. This is no full check: nothing here says that an invoice is right. */
export interface InvoiceFindings {
  profile: InvoiceProfile
  /** Its name in the PDF. */
  file: 'factur-x.xml' | 'xrechnung.xml'
  number: string | null
  /** As `2026-03-05`. */
  date: string | null
  currency: string | null
  /** Amounts as text, such as `'1416.00'`. */
  total: string | null
  due: string | null
  /** How many rules were looked at. The standards have more. */
  rules: number
  /** The rules that it breaks. `line` is that of the XML. */
  broken: { rule: string, text: string, line: number | null, count: number }[]
  /** What the XML says and the page does not show. */
  differs: string[]
}

export interface InvoiceOptions extends HtmlOptions {
  /** Puts an electronic invoice into the PDF, for Factur-X and ZUGFeRD, also with the XRechnung profile. The PDF is a PDF/A-3b, unless `pdfA` says `3u` or `3a`. */
  invoice: InvoiceXml
}
interface InvoicePdf {
  invoice: InvoiceFindings
  look: Look[]
  pages: number
  bytes: number
  notes: string[]
}
/** Nothing was found wrong, among what was looked at. */
export type Invoiced = InvoicePdf & { needsReview: false }
export type InvoiceDraft = InvoicePdf & { needsReview: true, look: [Look, ...Look[]] }
export type InvoicedData = Invoiced & { data: Bytes, draft?: undefined, draftPath?: undefined }
export type InvoicedFile = Invoiced & { path: string, draft?: undefined, draftPath?: undefined }
export type InvoiceDraftData = InvoiceDraft & { draft: Bytes, data?: undefined, path?: undefined }
export type InvoiceDraftFile = InvoiceDraft & { draftPath: string, data?: undefined, path?: undefined }

/** What `fromHtml` prints: the page itself, or `{ file: 'invoice.html' }`. */
export type HtmlPage = string | Uint8Array | { file: string | URL }

/** A PDF from a page of HTML and CSS. Scripts do not run, and nothing comes from the network.
 *
 * With `invoice` the result is an object, which has what was found beside the PDF. When the page and the XML do not agree, or the XML breaks a rule, the call is rejected
 * with a `NeedsReviewError` and nothing is written; `draft` or `draftOutput` ask for the file all the same. */
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & ToFile & NoDraft): Promise<InvoicedFile>
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & ToFile & DraftBack): Promise<InvoicedFile | InvoiceDraftData>
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & ToFile & DraftAside): Promise<InvoicedFile | InvoiceDraftFile>
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & ToBytes & NoDraft): Promise<InvoicedData>
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & ToBytes & DraftBack): Promise<InvoicedData | InvoiceDraftData>
export function fromHtml(page: HtmlPage, options: RunOptions & InvoiceOptions & DraftAside & { output?: undefined, overwrite?: boolean | undefined }): Promise<InvoicedData | InvoiceDraftFile>
export function fromHtml(page: HtmlPage, options: RunOptions & HtmlOptions & ToFile & { invoice?: undefined }): Promise<string>
export function fromHtml(page: HtmlPage, options?: RunOptions & HtmlOptions & ToBytes & { invoice?: undefined }): Promise<Bytes>

// ---- The program ----

/** The path of the program. `PDFBLOOD_BINARY` in the environment names another one. */
export function findProgram(): string

/** How many programs may work at the same time, over all calls; more wait for their turn. As many as there are processors, and at
 * least 2, unless this says something else. */
export function setConcurrency(count: number): void

// ---- Errors ----

export type ErrorCode =
  /** Not a PDF, or too damaged. */
  | 'invalid_pdf'
  /** Too big, or it takes more memory than allowed. */
  | 'limit_exceeded'
  | 'unsupported_feature'
  | 'damaged_stream'
  /** Something of the file could not be read, and is not in the new one. */
  | 'damaged_file'
  | 'io_error'
  /** `PasswordError` */
  | 'encrypted'
  /** `UsageError` */
  | 'usage' | 'bad_page_range' | 'bad_crop' | 'bad_value'
  /** `OutputExistsError` */
  | 'output_exists'
  /** The package with the program for this computer is not installed. */
  | 'missing_program'
  /** This place does not start programs, or not this one. */
  | 'cannot_start'
  /** The PDF was closed. */
  | 'closed'
  /** A `PartialError` whose messages have no code. */
  | 'partial'
  /** `NeedsReviewError` */
  | 'needs_review'
  /** A fault of pdfblood itself. */
  | 'internal_error'

/** Something that cannot be read or made. A file that is not there gives the error of Node.js, with the code `ENOENT`. */
export class PdfbloodError extends Error {
  constructor(message: string, code?: ErrorCode, page?: number | null, options?: { cause?: unknown })
  readonly code: ErrorCode
  /** The number of the page, or `null` when it is about the whole file. */
  readonly page: number | null
}

/** The file is encrypted, and there is no password or not the right one. */
export class PasswordError extends PdfbloodError {}

/** A setting, a page number, a box or the value of a field that does not fit. */
export class UsageError extends PdfbloodError {}

/** There is a file already where the output is to go; `overwrite: true` replaces it. */
export class OutputExistsError extends PdfbloodError {}

/** `redact`, `tag` or `fromHtml` with an invoice has made no file, since a person has to look first: `command` says which. Of `redact` it holds nothing of the paper. Of `tag` the message
 * does not either, but `look` can: in `name`, `suggestion` and `quotes`. Of an invoice the message has the names of the rules, and `look` and `invoice` its figures.
 * What is printed by itself has none of these, also when nobody caught the error, and neither has `JSON.stringify(error)`: `cause` has `look` without them. Nothing else is kept of an error that is
 * sent to another thread or cloned. */
export class NeedsReviewError extends PdfbloodError {
  /** `'from-html'` is `fromHtml`. */
  readonly command: 'redact' | 'tag' | 'from-html'
  /** Of `tag`: by what the file is known again. Give it back with the answers; `null` for the others. */
  readonly inputSum: string | null
  /** Of `fromHtml`: what was found in the invoice; `null` for the others. */
  readonly invoice: InvoiceFindings | null
  readonly look: [Look, ...Look[]]
  /** 0 but for `redact`, which takes something out. */
  readonly marks: number
  readonly notes: string[]
  /** The numbers of the texts that were found nowhere, from 1; empty but for `redact`. */
  readonly notFound: number[]
  readonly cause: { code: 'needs_review', command: 'redact' | 'tag' | 'from-html', inputSum: string | null, look: [Look, ...Look[]], marks: number, notes: string[], notFound: number[] }
}

/** Something is missing, and `strict` was asked for. */
export class PartialError extends PdfbloodError {
  constructor(messages: Message[])
  readonly messages: Message[]
}
