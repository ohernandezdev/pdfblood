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
    const code = button.closest('#agents,#result,[data-method]').querySelector('code')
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
function failed() {
  worker?.terminate()
  worker = null
  finish({ error: 'Couldn’t start the reader. Reload this page and try again.' })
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
  try {
    if (!worker) {
      worker = new Worker('worker.js', { type: 'module' })
      worker.onmessage = event => finish(event.data)
      worker.onerror = failed
    }
    worker.postMessage(pdf || null)
  } catch {
    failed()
  }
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
