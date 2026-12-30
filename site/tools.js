'use strict'
const get = id => document.getElementById(id)
const tr = (en, es) => document.documentElement.lang === 'es' ? es : en
const { tool } = document.body.dataset
const merge = tool === 'merge'
const editor = get('html')
const input = get('file')
const choose = get('choose')
const start = get('run')
const reset = get('reset')
const stopButton = get('stop')
const statusLine = get('status')
const root = new URL('engine/', document.currentScript.src)
// Decimal units match the file limit. Keep the formatter off the frame loop.
const mb = new Intl.NumberFormat(document.documentElement.lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const kb = new Intl.NumberFormat(document.documentElement.lang, { maximumFractionDigits: 2 })
const bytes = n => n >= 1e6 ? mb.format(n / 1e6) + ' MB' : n >= 1000 ? kb.format(n / 1000) + ' KB' : n + ' B'
const messages = {
  reading: tr('Reading files…', 'Leyendo archivos…'),
  working: tr('Processing…', 'Procesando…'),
  writing: tr('Writing the result…', 'Escribiendo el resultado…'),
  loading: tr('Loading pdfblood…', 'Cargando pdfblood…'),
  network: tr('Connect and reload to prepare the tool.', 'Conéctate y recarga para preparar la herramienta.'),
  timeout: tr('This took over 30 seconds. Try the command below.', 'Han pasado más de 30 segundos. Prueba el comando de abajo.'),
  stopped: tr('Stopped. You can try again.', 'Proceso detenido. Puedes volver a intentarlo.'),
  invalid: tr('Could not read this file. Check its format or save a fresh copy.', 'No se pudo leer el archivo. Comprueba el formato o guarda una copia nueva.'),
  encrypted: tr('This PDF is locked. Choose an unlocked copy.', 'El PDF está protegido. Elige una copia desbloqueada.'),
  limit_exceeded: tr('This file needs more memory. Try a smaller one or use the command below.', 'El archivo necesita más memoria. Prueba con uno más pequeño o usa el comando de abajo.'),
  count: merge ? tr('Choose between 2 and 50 PDFs.', 'Elige entre 2 y 50 PDF.') : tr('Choose one file.', 'Elige un archivo.'),
  empty: tr('No text found. Try a document with selectable text.', 'No se encontró texto. Prueba un documento con texto seleccionable.'),
  ocr: tr('Scanned pages need OCR to recover their text.', 'Las páginas escaneadas necesitan OCR para recuperar el texto.'),
  partial: tr('Some content is missing. Compare with the original and run the command below for details.', 'Falta contenido. Compara con el original y ejecuta el comando de abajo para ver los detalles.'),
  note: tr('Check the result against the original. The command below gives details.', 'Revisa el resultado con el original. El comando de abajo da más detalles.'),
  tooMany: tr('Too many pages, pictures or fields for this tool. Try a smaller document or use the command below.', 'Hay demasiadas páginas, imágenes o campos. Prueba con un documento más pequeño o usa el comando de abajo.'),
  noTables: tr('No tables found. Check for selectable text and aligned columns.', 'No se encontraron tablas. Comprueba que el texto se pueda seleccionar y las columnas estén alineadas.'),
  noImages: tr('No separate pictures found. Use PDF to JPG for a whole page.', 'No se encontraron imágenes independientes. Usa PDF a JPG para obtener una página completa.'),
  noFields: tr('No editable fields found. Ask for the fillable PDF.', 'No hay campos editables. Pide la versión rellenable.'),
  badField: tr('Check the values and try again. No fields were changed.', 'Revisa los valores e inténtalo de nuevo. No se ha modificado ningún campo.'),
  bad_page_range: tr('Check the page numbers. Count from 1 and keep at least one page.', 'Revisa los números. Cuenta desde 1 y conserva al menos una página.'),
  escaped: tr('An apostrophe protects formula-like cells. Import as text.', 'Se añadió un apóstrofo a las posibles fórmulas. Importa como texto.'),
  done: tr('Ready.', 'Listo.')
}
let engine, worker, timer, job = 0
let sources = []
const downloads = []
// A worker can grow on demand up to the wasm32 address space. Leave room
// for the browser, source and download on phones and low-memory computers.
const compact = navigator.deviceMemory <= 2 || matchMedia('(pointer: coarse)').matches
const memory = (compact ? 1 : 4) * 2 ** 30
// The browser exposes no reliable remaining memory budget. In the 0.5.1
// probes Firefox ran out of memory converting 100 MB to Markdown. Linux
// WebKit rejected some 50 MB inputs. Keep its cap conservative until we
// can measure Safari. Blink also includes AppleWebKit in its user agent.
const agent = navigator.userAgent
const webkit = agent.includes('AppleWebKit/') && !/Chrom(e|ium)\//.test(agent)
const deviceMB = compact && !(navigator.deviceMemory >= 4) ? 50 : 100
const maxMB = webkit ? 25 : tool === 'markdown' && agent.includes('Firefox/') ? 50 : deviceMB
const maxBytes = maxMB * 1_000_000
messages.large = tr('Over ' + maxMB + ' MB. Choose less data or use the command below.', 'Más de ' + maxMB + ' MB. Elige archivos más pequeños o usa el comando de abajo.')
get('limit').textContent = maxMB + ' MB' + (merge ? tr(' total', ' en total') : '')

async function asset(name) {
  const response = await fetch(new URL(name, root), { credentials: 'omit', redirect: 'error' })
  if (!response.ok || response.headers.get('content-type')?.startsWith('text/html')) throw Error()
  return response
}
async function offlinePages() {
  if (!('serviceWorker' in navigator)) return false
  try {
    await navigator.serviceWorker.register('/sw.js')
    const registration = await navigator.serviceWorker.ready
    if (!navigator.serviceWorker.controller) {
      await new Promise(resolve => {
        navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true })
        registration.active.postMessage('claim')
      })
    }
    return true
  } catch { return false }
}
function prepareRenderer() {
  return new Promise((resolve, reject) => {
    const renderer = new Worker(new URL('../render.mjs', root), { type: 'module' })
    renderer.onerror = () => { renderer.terminate(); reject(Error()) }
    renderer.onmessage = event => {
      if (event.data.ready) resolve({ renderer })
    }
  })
}
async function loadEngine() {
  // A browser may disable persistent storage or reject installation.
  const cached = await Promise.race([offlinePages(), new Promise(resolve => setTimeout(() => resolve(false), 10000))])
  const prepared = tool === 'render' ? await prepareRenderer() : await prepareWasm()
  if (editor || pageTool || merge) {
    // Preload the same local renderer used for JPEG export. If the browser
    // lacks OffscreenCanvas, keep the command and page ranges usable.
    try { prepared.preview = (await prepareRenderer()).renderer } catch {}
  }
  const indicator = get('offline')
  const ready = cached
    ? tr('Ready offline. Turn off your network and try it.', 'Listo sin conexión. Desconecta la red y pruébalo.')
    : tr('Keep this tab open. Turn off your network and try it.', 'Mantén la pestaña abierta. Desconecta la red y pruébalo.')
  function update() {
    indicator.dataset.network = navigator.onLine ? 'on' : 'off'
    indicator.textContent = navigator.onLine ? ready : tr('Network off. You can still use this tool.', 'Sin red. Puedes seguir usando esta herramienta.')
  }
  update()
  window.ononline = window.onoffline = update
  indicator.dataset.ready = 'true'
  return prepared
}
async function prepareWasm() {
  const [script, wasm] = await Promise.all([
    asset('tools.js').then(r => r.blob()),
    asset('pdfblood.wasm').then(r => r.blob())
  ])
  const url = URL.createObjectURL(new Blob([script], { type: 'text/javascript' }))
  return { url, wasm }
}
function prepare() {
  // Only immutable site assets survive a job. Terminating the worker releases its module and heap.
  return engine ??= loadEngine().catch(() => {
    get('offline').textContent = messages.network
    return null
  })
}
if (window.requestIdleCallback) requestIdleCallback(prepare, { timeout: 1200 })
else setTimeout(prepare, 0)

const options = get('options')
const pageTool = ['rotate', 'keep', 'drop'].includes(tool)
let formInputs = []
function field(label, values, multiline) {
  const wrapper = document.createElement('label')
  const control = document.createElement(values ? 'select' : multiline ? 'textarea' : 'input')
  control.autocomplete = 'off'
  control.spellcheck = false
  control.setAttribute('autocorrect', 'off')
  wrapper.textContent = label
  if (values) for (const v of values) control.add(new Option(v, v))
  wrapper.append(control)
  options.append(wrapper)
  return control
}
function pageControls() {
  const angle = tool === 'rotate'
  if (angle) field(tr('Clockwise', 'Sentido horario'), ['90°', '180°', '270°']).id = 'angle'
  const label = angle ? tr('Pages (blank for all)', 'Páginas (en blanco para todas)')
    : tool === 'keep' ? tr('Pages to keep, in order', 'Páginas que conservar, en orden') : tr('Pages to remove', 'Páginas que quitar')
  const pages = field(label)
  pages.id = 'pages'
  pages.placeholder = tool === 'keep' ? '3,1-2' : '2,5-7'
  pages.maxLength = 500
  options.querySelector('input,select').focus()
}
function showFields({ fields, notes }) {
  end()
  get('terminal').hidden = true
  statusLine.textContent = notes.map(k => messages[k]).join(' ')
  formInputs = fields.map(f => {
    const choices = f.otherValues ? null : f.allowed
    const input = field(f.label && f.label !== f.name ? f.name + ' · ' + f.label : f.name,
      choices ? ['', ...choices] : null, f.multiline)
    if (f.maxLength > 0) input.maxLength = f.maxLength
    if (Array.isArray(f.value)) {
      input.multiple = true
      for (const option of input.options) option.selected = f.value.includes(option.value)
    } else input.value = f.value ?? ''
    const read = () => input.multiple ? [...input.selectedOptions].map(o => o.value).filter(Boolean) : input.value
    return { name: f.name, input, read, initial: JSON.stringify(read()) }
  })
  start.hidden = false
  formInputs[0].input.focus()
}
function settings() {
  if (pageTool) return { pages: get('pages').value.replace(/\s/g, ''), angle: parseInt(get('angle')?.value, 10) }
  if (formInputs.length) {
    const changed = formInputs.filter(f => JSON.stringify(f.read()) !== f.initial)
    return { values: Object.fromEntries(changed.map(f => [f.name, f.read()])) }
  }
  return {}
}

function clearResult() {
  get('binding')?.remove()
  if (get('screen')) get('screen').hidden = true
  for (const button of document.querySelectorAll('#terminal button')) button.textContent = tr('Copy', 'Copiar')
  for (const url of downloads.splice(0)) URL.revokeObjectURL(url)
  get('proof').replaceChildren()
  get('result').replaceChildren()
  get('sheet').classList.remove('finished')
  get('terminal').hidden = true
  statusLine.textContent = ''
}
function release(task) {
  if (!task) return
  task.onmessage = task.onerror = null
  task.terminate()
}
function end(keepRenderer = false) {
  job++
  clearTimeout(timer)
  if (worker && !(tool === 'render' && keepRenderer)) {
    release(worker)
    if (tool === 'render') engine = null
  }
  worker = null
  stopButton.hidden = true
  get('input').hidden = false
  get('sheet').classList.remove('busy')
  reset.hidden = false
  get('terminal').hidden = false
}
function error(code) {
  end()
  if (get('binding')) queue()
  statusLine.textContent = messages[code] || messages.invalid
  if (start.hidden) choose.focus({ preventScroll: true })
  else start.focus({ preventScroll: true })
}
function finish({ outputs, notes }) {
  end(true)
  get('sheet').classList.add('finished')
  const report = [merge ? tr(sources.length + ' PDFs joined.', sources.length + ' PDF unidos.') : messages.done]
  if (tool === 'compress') {
    const before = sources[0].size
    const after = outputs[0].data.length
    report.push(bytes(before) + ' → ' + bytes(after) + '.')
    // A saving below one percent rounds away in many file pickers.
    if (after > before * .99) {
      get('screen').hidden = false
      report.push(after >= before
        ? tr('Keep the original. It is already as small or smaller.', 'Conserva el original. Ya ocupa lo mismo o menos.')
        : tr('This PDF is already compact. You saved less than 1%.', 'Este PDF ya ocupa poco. El ahorro es inferior al 1 %.'))
    }
  }
  for (const note of notes) report.push(messages[note])
  statusLine.textContent = report.join(' ')
  for (const { data, name } of outputs) {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([data], { type: name.endsWith('.pdf') ? 'application/pdf' : 'application/octet-stream' }))
    downloads.push(link.href)
    link.download = name
    link.textContent = tr('Download ', 'Descargar ') + name
    link.className = 'print'
    get('result').append(link)
  }
  proofs.showProof(outputs)
  get('input').hidden = !editor
  get('result').firstChild.focus({ preventScroll: true })
}
async function run() {
  if (editor && get('draft').hasAttribute('aria-busy')) get('draft').replaceChildren()
  proofs.cancelDraft()
  clearResult()
  if (editor && !sources.length) {
    if (!editor.value.trim()) return error('empty')
    if (new Blob([editor.value]).size > maxBytes) return error('large')
  } else if (sources.length < (merge ? 2 : 1)) return error('count')
  const config = settings()
  const bind = merge ? proofs.gather() : null
  if (config.values && !Object.keys(config.values).length) return error('badField')
  const id = ++job
  get('input').hidden = reset.hidden = true
  get('sheet').classList.add('busy')
  stopButton.hidden = false
  stopButton.focus({ preventScroll: true })
  statusLine.textContent = messages.loading
  bind?.()
  timer = setTimeout(() => error('timeout'), 30000)
  const ready = await prepare()
  if (id !== job) return
  if (!ready) return error('network')
  try {
    worker = ready.renderer || new Worker(ready.url)
    worker.onerror = () => { if (id === job) error('invalid') }
    worker.onmessage = ({ data }) => {
      if (id !== job) return
      if (data.step) statusLine.textContent = messages[data.step] + (data.total ? ' ' + data.current + ' / ' + data.total : '')
      else if (data.fields) showFields(data)
      else if (data.error) error(data.error)
      else finish(data)
    }
    worker.postMessage({ wasm: ready.wasm, sources, tool, memory, settings: config, html: sources.length ? undefined : editor?.value })
  } catch { error('network') }
}

const calm = matchMedia('(prefers-reduced-motion: reduce)')
const stack = get('queue')

// Compare actual row positions. Long file names and a scrolled list must
// behave like short names. Only the handle captures a touch, never the list.
function arrange(from, to) {
  const starts = [...stack.children].map(row => row.getBoundingClientRect().top)
  starts.splice(to, 0, ...starts.splice(from, 1))
  const scroll = stack.scrollTop
  sources.splice(to, 0, ...sources.splice(from, 1))
  queue()
  stack.scrollTop = scroll
  if (!calm.matches) {
    const rows = [...stack.children]
    const shifts = rows.map((row, i) => starts[i] - row.getBoundingClientRect().top)
    rows.forEach((row, i) => {
      if (shifts[i]) row.animate([{ transform: 'translateY(' + shifts[i] + 'px)' }, { transform: 'none' }],
        { duration: 200, easing: 'cubic-bezier(.15,.75,.3,1)' })
    })
  }
  stack.children[to].querySelector('.grip').focus({ preventScroll: true })
  stack.children[to].scrollIntoView({ block: 'nearest' })
  statusLine.textContent = tr('Moved to position ', 'Movido a la posición ') + (to + 1) + '.'
}

function handle(row, i) {
  const grip = document.createElement('button')
  grip.className = 'grip'
  grip.type = 'button'
  grip.onclick = event => {
    if (!event.detail) row.querySelector('button:not(.grip)').focus()
  }
  grip.setAttribute('aria-label', tr('Move file with up and down arrows, position ', 'Mover con las flechas arriba y abajo, posición ') + (i + 1))
  grip.setAttribute('aria-keyshortcuts', 'ArrowUp ArrowDown')
  grip.onkeydown = event => {
    const step = event.key === 'ArrowUp' ? -1 : event.key === 'ArrowDown' ? 1 : 0
    if (!step) return
    event.preventDefault()
    if (sources[i + step]) arrange(i, i + step)
  }
  grip.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0) return
    event.preventDefault()
    grip.setPointerCapture(event.pointerId)
    const start = event.clientY
    const scroll = stack.scrollTop
    let at = i
    row.classList.add('lift')
    const rows = [...stack.children]
    const mid = rows.map(item => {
      const box = item.getBoundingClientRect()
      return (box.top + box.bottom) / 2
    })
    const bounds = stack.getBoundingClientRect()
    grip.onpointermove = move => {
      if (move.clientY < bounds.top + 16) stack.scrollTop -= 12
      if (move.clientY > bounds.bottom - 16) stack.scrollTop += 12
      const delta = move.clientY - start + stack.scrollTop - scroll
      row.style.transform = 'translateY(' + delta + 'px) rotate(-1deg)'
      const next = mid.reduce((best, y, j) => Math.abs(mid[i] + delta - y) < Math.abs(mid[i] + delta - mid[best]) ? j : best, i)
      if (next === at) return
      rows[at].classList.remove('before', 'after')
      at = next
      if (at !== i) rows[at].classList.add(at < i ? 'before' : 'after')
    }
    function finishDrag(commit) {
      grip.onpointermove = grip.onpointerup = grip.onlostpointercapture = null
      rows[at].classList.remove('before', 'after')
      row.classList.remove('lift')
      if (commit && at !== i) arrange(i, at)
      else row.style.transform = ''
    }
    grip.onpointerup = () => finishDrag(true)
    grip.onlostpointercapture = () => finishDrag(false)
  }
  row.prepend(grip)
}

function queue() {
  clearResult()
  get('sheet').classList.toggle('stacked', merge && sources.length > 0)
  if (merge) choose.textContent = sources.length ? tr('Add PDFs', 'Añadir PDF') : tr('Choose PDFs', 'Elegir archivos PDF')
  get('queue').replaceChildren()
  options.replaceChildren()
  formInputs = []
  for (const [i, file] of sources.entries()) {
    const row = document.createElement('li')
    const name = document.createElement('bdi')
    name.textContent = file.name
    row.append(name)
    if (merge) {
      row.prepend(proofs.cover(file))
      function control(text, label, action) {
        const button = document.createElement('button')
        button.textContent = text
        button.setAttribute('aria-label', label + ' ' + (i + 1))
        button.onclick = action
        row.append(button)
      }
      const size = document.createElement('small')
      size.textContent = bytes(file.size)
      name.append(size)
      if (sources.length > 1) handle(row, i)
      const move = j => arrange(i, j)
      if (i) control('↑', tr('Move up file', 'Subir archivo'), () => move(i - 1))
      if (i + 1 < sources.length) control('↓', tr('Move down file', 'Bajar archivo'), () => move(i + 1))
      control('×', tr('Remove file', 'Quitar archivo'), () => {
        sources.splice(i, 1)
        queue()
        choose.focus()
      })
    }
    get('queue').append(row)
  }
  start.hidden = !editor && sources.length < (merge ? 2 : 1)
  reset.hidden = !sources.length && !editor
  if (merge) {
    proofs.nextCover()
    if (sources.length === 1) statusLine.textContent = tr('Add another PDF to join them.', 'Añade otro PDF para unirlos.')
    if (sources.length > 1) statusLine.textContent = tr('Drag by the handle or use the arrows.', 'Arrastra por el asa o usa las flechas.')
  }
}

async function selectFiles(list) {
  if (!stopButton.hidden || !list.length) return
  proofs.cancelDraft()
  clearResult()
  get('input').hidden = false
  const next = merge ? sources.concat(list) : list
  // Bound both the number of DOM controls and the combined input before reading.
  if (next.length > (merge ? 50 : 1)) return error('count')
  if (next.reduce((n, file) => n + file.size, 0) > maxBytes) return error('large')
  prepare()
  if (editor) {
    // Large source files go straight to the worker. Loading them in a text
    // area would allocate a second copy and block the browser on layout.
    sources = []
    get('draft').replaceChildren()
    editor.hidden = next[0].size > 1_000_000
    if (editor.hidden) {
      sources = next
      queue()
      start.focus()
      return
    }
    queue()
    const id = ++job
    try {
      const text = await next[0].text()
      if (id !== job) return
      if (text.startsWith('%PDF-') || text.includes('\0')) return error('invalid')
      editor.value = text
      reset.hidden = false
      editor.focus()
      proofs.scheduleDraft()
    } catch { error('invalid') }
  } else {
    sources = next
    queue()
    if (pageTool) {
      pageControls()
      const current = job
      prepare().then(ready => {
        if (job === current && get('pages')) proofs.thumbnails(ready)
      })
    }
    else if (!merge) {
      start.hidden = tool === 'forms'
      run()
    }
  }
}
start.onclick = run
choose.onclick = () => input.click()
input.onchange = () => {
  selectFiles([...input.files])
  input.value = ''
}
if (editor) {
  editor.oninput = () => { job++; clearResult(); reset.hidden = false; proofs.scheduleDraft() }
  proofs.scheduleDraft()
}
reset.onclick = () => {
  job++
  sources = []
  proofs.cancelDraft()
  if (editor) {
    editor.hidden = false
    editor.value = editor.defaultValue
    get('draft').replaceChildren()
    proofs.scheduleDraft()
  }
  get('input').hidden = false
  queue()
  reset.hidden = true
  choose.focus()
}
stopButton.onclick = () => error('stopped')
for (const name of ['dragover', 'drop']) {
  document.addEventListener(name, event => {
    event.preventDefault()
    get('sheet').classList.toggle('over', name === 'dragover')
    if (name === 'drop') selectFiles([...event.dataTransfer.files])
  })
}
document.addEventListener('dragleave', event => {
  if (!event.relatedTarget) get('sheet').classList.remove('over')
})
for (const button of document.querySelectorAll('#terminal button')) button.onclick = async () => {
  const code = button.previousElementSibling
  try {
    await navigator.clipboard.writeText(code.textContent)
    button.textContent = tr('Copied', 'Copiado')
  } catch {
    const range = document.createRange()
    range.selectNodeContents(code)
    getSelection().removeAllRanges()
    getSelection().addRange(range)
    button.textContent = tr('Selected', 'Seleccionado')
  }
}

if (window.opener) {
  function receive(event) {
    if (event.source !== window.opener || event.origin !== location.origin || !(event.data instanceof File)) return
    window.removeEventListener('message', receive)
    window.opener = null
    selectFiles([event.data])
    if (!calm.matches) get('sheet').animate([{ transform: 'translateY(16px) scale(.93)' }, { transform: 'none' }],
      { duration: 300, easing: 'ease-out' })
  }
  window.addEventListener('message', receive)
  window.opener.postMessage('ready-for-pdf', location.origin)
}

// A history entry can retain the page long after the tab has moved on. Do
// not leave a PDF, a renderer or a form in that entry. A restored tab can
// start afresh from the public offline assets.
window.addEventListener('pagehide', () => {
  end()
  proofs.cancelDraft()
  sources = []
  queue()
  reset.hidden = true
  if (editor) {
    editor.hidden = false
    editor.value = editor.defaultValue
    get('draft').replaceChildren()
  }
  engine?.then(assets => {
    release(assets?.preview)
    release(assets?.renderer)
    if (assets?.url) URL.revokeObjectURL(assets.url)
  })
  engine = null
  delete get('offline').dataset.ready
})
window.addEventListener('pageshow', event => {
  if (!event.persisted) return
  prepare()
  if (editor) proofs.scheduleDraft()
})
