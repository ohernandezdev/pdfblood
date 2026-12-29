const select = selector => document.querySelector(selector)
const windows = /Win/.test(navigator.platform)
const methods = select('#methods')
methods.prepend(select(windows ? '[data-method="PowerShell"]' : '[data-method="curl"]'))

function switcher(selector, onChange) {
  const buttons = [...select(selector).children]
  buttons.forEach((button, index) => {
    button.onclick = () => {
      for (const other of buttons) other.setAttribute('aria-pressed', other === button)
      onChange(button.textContent.toLowerCase(), index)
    }
  })
}

let timer
for (const button of document.querySelectorAll('.copy')) {
  button.onclick = async () => {
    const code = button.closest('#agents,#result,#typescript,[data-method]').querySelector('code')
    const notice = select('#notice')
    try {
      await navigator.clipboard.writeText(code.textContent)
      notice.textContent = 'Copied'
      button.classList.add('copied')
      if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
        button.animate([{ transform: 'scale(1)' }, { transform: 'scale(.9)' }, { transform: 'scale(1.05)' }, { transform: 'scale(1)' }], 310)
      }
      setTimeout(() => button.classList.remove('copied'), 650)
    } catch {
      const range = document.createRange()
      range.selectNodeContents(code)
      getSelection().removeAllRanges()
      getSelection().addRange(range)
      notice.textContent = 'Text selected. Copy it with your keyboard or menu.'
    }
    clearTimeout(timer)
    timer = setTimeout(() => { notice.textContent = '' }, 2200)
  }
}

const file = select('#file')
const drop = select('#drop')
const result = select('#result')
const output = result.querySelector('code')
const statusText = select('#status')
let worker
let current
let format = 'markdown'
function show() {
  output.textContent = current[format]
  output.parentElement.scrollTo(0, 0)
}
switcher('#formats', name => {
  format = name
  show()
})
function finish(data) {
  select('#browse').disabled = select('#sample').disabled = false
  drop.removeAttribute('aria-busy')
  statusText.classList.toggle('error', !!data.error)
  statusText.textContent = data.error || current.name + ' · ' + data.ms + ' ms to read on this device'
  if (!data.error) {
    current = data
    select('.reading').hidden = false
    document.dispatchEvent(new CustomEvent('document-read', { detail: data }))
    show()
    result.hidden = false
  }
}
function read(pdf) {
  if (drop.hasAttribute('aria-busy')) return
  document.dispatchEvent(new Event('clear-document'))
  result.hidden = true
  select('.reading').hidden = true
  output.textContent = ''
  current = { name: pdf ? pdf.name : 'print.pdf' }
  if (pdf && pdf.size > 64 * 1024 * 1024) {
    finish({ error: 'This PDF is too large for the demo. Try a smaller file or install pdfblood.' })
    return
  }
  statusText.classList.remove('error')
  statusText.textContent = 'Reading ' + current.name + '…'
  drop.setAttribute('aria-busy', 'true')
  select('#browse').disabled = select('#sample').disabled = true
  run({ file: pdf || null }, finish)
}
select('#sample').onclick = () => read(null)
select('#browse').onclick = () => file.click()
file.onchange = () => {
  if (file.files.length) read(file.files[0])
  file.value = ''
}
drop.ondragover = event => {
  event.preventDefault()
  drop.classList.add('over')
}
drop.ondragleave = () => drop.classList.remove('over')
drop.ondrop = event => {
  event.preventDefault()
  drop.classList.remove('over')
  if (event.dataTransfer.files.length) read(event.dataTransfer.files[0])
}

// Both directions share one engine. Start the PDF viewer alongside it
// so switching directions after the first result works offline as well.
let viewer
async function loadViewer() {
  const lib = await import('./viewer/pdf.min.mjs')
  lib.GlobalWorkerOptions.workerSrc = new URL('viewer/pdf.worker.min.mjs', document.baseURI).href
  const parser = new lib.PDFWorker()
  await parser.promise
  return data => lib.getDocument({
    data, worker: parser, useSystemFonts: false, useWorkerFetch: false, useWasm: false
  })
}
let queue = Promise.resolve()
function run(request, done) {
  viewer ??= loadViewer().catch(() => null)
  queue = queue.then(() => new Promise(resolve => {
    function fail(message) {
      worker?.terminate()
      worker = null
      resolve({ error: message })
    }
    const timer = setTimeout(() => fail('This took too long. Try a smaller document.'), 30000)
    function failed() {
      clearTimeout(timer)
      fail('Couldn’t start pdfblood. Reload this page and try again.')
    }
    try {
      worker ??= new Worker('worker.js', { type: 'module' })
      worker.onerror = failed
      worker.onmessage = event => {
        clearTimeout(timer)
        resolve(event.data)
      }
      worker.postMessage(request)
    } catch {
      failed()
    }
  })).then(async data => {
    await viewer
    done(data)
  })
}

const html = select('#html')
const download = select('#download')
const printed = select('#printed')
const preview = select('#pdf')
const back = select('#back')
const next = select('#next')
let revision = 0
let delay
let pdfTask
let pageNumber = 1
let printing = false
let pending = false

function clearPreview() {
  if (download.href) URL.revokeObjectURL(download.href)
  download.removeAttribute('href')
  download.hidden = true
  // Keep the last sheet in place during a burst of keystrokes. The
  // previous download is revoked immediately, before the next print.
  preview.setAttribute('aria-busy','true')
  back.disabled = next.disabled = true
  select('#number').textContent = ''
  pdfTask?.destroy()
  pdfTask = null
}

function previewFailed() {
  preview.hidden = true
  printed.textContent += ' Preview unavailable. Download to view the PDF.'
}

async function drawPage(number, task = pdfTask) {
  back.disabled = next.disabled = true
  try {
    const doc = await task.promise
    const page = await doc.getPage(number)
    if (task !== pdfTask) return
    const size = page.getViewport({ scale: 1 })
    const scale = Math.min(1152 / size.width, 1600 / size.height)
    const viewport = page.getViewport({ scale })
    const canvas = document.createElement('canvas')
    canvas.width = Math.ceil(viewport.width)
    canvas.height = Math.ceil(viewport.height)
    await page.render({ canvas, viewport }).promise
    if (task !== pdfTask) return
    preview.width = canvas.width
    preview.height = canvas.height
    preview.getContext('2d').drawImage(canvas,0,0)
    preview.removeAttribute('aria-busy')
    preview.hidden = false
    pageNumber = number
    select('#number').textContent = number + ' / ' + doc.numPages
    back.disabled = number === 1
    next.disabled = number === doc.numPages
  } catch {
    if (task === pdfTask) previewFailed()
  }
}
back.onclick = () => drawPage(pageNumber - 1)
next.onclick = () => drawPage(pageNumber + 1)

function printLatest() {
  if (printing) {
    pending = true
    return
  }
  const id = revision
  pending = false
  printing = true
  run({ html: html.value }, async data => {
    printing = false
    if (pending) return printLatest()
    if (id !== revision) return
    if (data.error) {
      preview.hidden = true
      printed.textContent = data.error
      return
    }
    download.href = URL.createObjectURL(new Blob([data.bytes], { type: 'application/pdf' }))
    download.hidden = false
    printed.textContent = data.ms + ' ms to print on this device. ' + data.warning
    try {
      const openPreview = await viewer
      if (id !== revision) return
      pdfTask = openPreview(data.bytes)
      drawPage(1)
    } catch {
      previewFailed()
    }
  })
}
function update(delayMs) {
  revision++
  clearTimeout(delay)
  pending = false
  clearPreview()
  if (!html.value.includes('<')) {
    preview.hidden = true
    printed.textContent = 'Start with an HTML tag like <h1>Invoice</h1>.'
  } else if (html.value.length > 500000) {
    preview.hidden = true
    printed.textContent = 'This HTML is too large for the demo. Try a shorter page.'
  } else {
    printed.textContent = 'Making a PDF…'
    delay = setTimeout(printLatest,delayMs)
  }
}
html.oninput = () => update(140)
function resetInvoice() {
  html.value = html.defaultValue
  html.scrollTop = html.scrollHeight
  update(0)
}
select('#reset').onclick = resetInvoice
switcher('#directions', (_,index) => {
  select('#reader').hidden = index === 1
  select('#writer').hidden = index === 0
  if (index && !revision) resetInvoice()
  document.dispatchEvent(new Event('direction-change'))
})
