'use strict'
const get = id => document.getElementById(id)
const tr = (en, es) => document.documentElement.lang === 'es' ? es : en
const { tool, limit } = document.body.dataset
const merge = tool === 'merge'
const editor = get('html')
const input = get('file')
const choose = get('choose')
const start = get('run')
const reset = get('reset')
const stopButton = get('stop')
const statusLine = get('status')
const root = new URL('engine/', document.currentScript.src)
const bytes = n => new Intl.NumberFormat(document.documentElement.lang).format(n) + ' B'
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
  large: tr('Over the size limit. Choose less data or use the command below.', 'Supera el límite. Elige archivos más pequeños o usa el comando de abajo.'),
  limit_exceeded: tr('This file needs more memory. Try a smaller one or use the command below.', 'El archivo necesita más memoria. Prueba con uno más pequeño o usa el comando de abajo.'),
  count: merge ? tr('Choose between 2 and 50 PDFs.', 'Elige entre 2 y 50 PDF.') : tr('Choose one file.', 'Elige un archivo.'),
  empty: tr('No text found. Try a document with selectable text.', 'No se encontró texto. Prueba un documento con texto seleccionable.'),
  ocr: tr('Scanned pages need OCR to recover their text.', 'Las páginas escaneadas necesitan OCR para recuperar el texto.'),
  partial: tr('Some content is missing. Compare with the original and run the command below for details.', 'Falta contenido. Compara con el original y ejecuta el comando de abajo para ver los detalles.'),
  note: tr('Check the result against the original. The command below gives details.', 'Revisa el resultado con el original. El comando de abajo da más detalles.'),
  done: tr('Ready.', 'Listo.')
}
let engine, worker, timer, job = 0
let sources = []
const downloads = []
const maxBytes = Number(limit) * 1024 ** 2

async function asset(name) {
  const response = await fetch(new URL(name, root), { credentials: 'omit', redirect: 'error' })
  if (!response.ok || response.headers.get('content-type')?.startsWith('text/html')) throw Error()
  return response
}
async function offlinePages() {
  if (!('serviceWorker' in navigator)) return false
  try {
    await navigator.serviceWorker.register('/sw.js')
    await navigator.serviceWorker.ready
    if (!navigator.serviceWorker.controller) {
      await new Promise(resolve => navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true }))
    }
    return true
  } catch { return false }
}
async function loadEngine() {
  // A browser may disable persistent storage or reject installation.
  const cached = await Promise.race([offlinePages(), new Promise(resolve => setTimeout(() => resolve(false), 10000))])
  const [script, module] = await Promise.all([
    asset('tools.js').then(r => r.blob()),
    asset('pdfblood.wasm').then(async r => WebAssembly.compile(await r.arrayBuffer()))
  ])
  const url = URL.createObjectURL(new Blob([script], { type: 'text/javascript' }))
  get('offline').textContent = cached
    ? tr('Ready offline. Turn off your network and try it.', 'Listo sin conexión. Desconecta la red y pruébalo.')
    : tr('Keep this tab open. Turn off your network and try it.', 'Mantén la pestaña abierta. Desconecta la red y pruébalo.')
  get('offline').dataset.ready = 'true'
  return { url, module }
}
function prepare() {
  // Retain the compiled module and trusted worker only. Stop and retry work offline.
  return engine ??= loadEngine().catch(() => {
    get('offline').textContent = messages.network
    return null
  })
}
if (window.requestIdleCallback) requestIdleCallback(prepare, { timeout: 1200 })
else setTimeout(prepare, 0)

function clearResult() {
  for (const url of downloads.splice(0)) URL.revokeObjectURL(url)
  get('result').replaceChildren()
  get('terminal').hidden = true
  statusLine.textContent = ''
}
function end() {
  job++
  clearTimeout(timer)
  worker?.terminate()
  worker = null
  stopButton.hidden = true
  get('input').hidden = false
  get('sheet').classList.remove('busy')
  reset.hidden = false
  get('terminal').hidden = false
}
function error(code) {
  end()
  statusLine.textContent = messages[code] || messages.invalid
  if (start.hidden) choose.focus({ preventScroll: true })
  else start.focus({ preventScroll: true })
}
function finish({ outputs, notes }) {
  end()
  const report = [messages.done]
  if (tool === 'compress') {
    const before = sources[0].size
    const after = outputs[0].data.length
    report.push(bytes(before) + ' → ' + bytes(after))
    if (after >= before) report.push(tr('Keep the original. It is already as small or smaller.', 'Conserva el original. Ya ocupa lo mismo o menos.'))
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
  get('input').hidden = !editor
  get('result').firstChild.focus({ preventScroll: true })
}
async function run() {
  clearResult()
  if (editor) {
    if (!editor.value.trim()) return error('empty')
    if (new Blob([editor.value]).size > maxBytes) return error('large')
  } else if (sources.length < (merge ? 2 : 1)) return error('count')
  const id = ++job
  get('input').hidden = reset.hidden = true
  get('sheet').classList.add('busy')
  stopButton.hidden = false
  stopButton.focus({ preventScroll: true })
  statusLine.textContent = messages.loading
  timer = setTimeout(() => error('timeout'), 30000)
  const ready = await prepare()
  if (id !== job) return
  if (!ready) return error('network')
  try {
    worker = new Worker(ready.url)
    worker.onerror = () => { if (id === job) error('invalid') }
    worker.onmessage = ({ data }) => {
      if (id !== job) return
      if (data.step) statusLine.textContent = messages[data.step]
      else if (data.error) error(data.error)
      else finish(data)
    }
    worker.postMessage({ module: ready.module, sources, tool, html: editor?.value })
  } catch { error('network') }
}

function queue() {
  clearResult()
  get('queue').replaceChildren()
  for (const [i, file] of sources.entries()) {
    const row = document.createElement('li')
    const name = document.createElement('bdi')
    name.textContent = file.name
    row.append(name)
    if (merge) {
      function control(text, label, action) {
        const button = document.createElement('button')
        button.textContent = text
        button.setAttribute('aria-label', label + ' ' + (i + 1))
        button.onclick = action
        row.append(button)
      }
      const move = j => {
        sources.splice(j, 0, ...sources.splice(i, 1))
        queue()
        get('queue').children[j].querySelector('button').focus()
      }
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
  if (merge && sources.length === 1) statusLine.textContent = messages.count
}

async function selectFiles(list) {
  if (!stopButton.hidden || !list.length) return
  clearResult()
  get('input').hidden = false
  const next = merge ? sources.concat(list) : list
  // Bound both the number of DOM controls and the combined input before reading.
  if (next.length > (merge ? 50 : 1)) return error('count')
  if (next.reduce((n, file) => n + file.size, 0) > maxBytes) return error('large')
  prepare()
  if (editor) {
    const id = ++job
    try {
      const text = await next[0].text()
      if (id !== job) return
      if (text.startsWith('%PDF-') || text.includes('\0')) return error('invalid')
      editor.value = text
      reset.hidden = false
      editor.focus()
    } catch { error('invalid') }
  } else {
    sources = next
    queue()
    if (!merge) run()
  }
}
start.onclick = run
choose.onclick = () => input.click()
input.onchange = () => {
  selectFiles([...input.files])
  input.value = ''
}
if (editor) editor.oninput = () => { job++; clearResult(); reset.hidden = false }
reset.onclick = () => {
  job++
  sources = []
  if (editor) editor.value = editor.defaultValue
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
get('copy').onclick = async () => {
  const code = document.querySelector('#terminal code')
  try {
    await navigator.clipboard.writeText(code.textContent)
    get('copy').textContent = tr('Copied', 'Copiado')
  } catch {
    const range = document.createRange()
    range.selectNodeContents(code)
    getSelection().removeAllRanges()
    getSelection().addRange(range)
    get('copy').textContent = tr('Selected', 'Seleccionado')
  }
}
