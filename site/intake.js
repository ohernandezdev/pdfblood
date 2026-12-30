// The file lives in this tab until the selected tool is ready in its own tab.
// Never put a document into the URL, web storage or the service worker.
;(() => {
  const input = document.getElementById('paper')
  const box = document.getElementById('handover')
  const label = box.querySelector('p')
  const es = document.documentElement.lang === 'es'
  let selected, child
  // Prime the public tools while idle, before the visitor turns off the network.
  function prepare() {
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
  }
  if (window.requestIdleCallback) requestIdleCallback(prepare, { timeout: 1500 })
  else setTimeout(prepare, 0)
  function clear() {
    child = selected = null
    label.textContent = ''
    box.hidden = true
    input.value = ''
  }
  function take(file) {
    clear()
    if (!file) return
    selected = file
    label.textContent = file.name
    box.hidden = false
    box.querySelector('button').focus()
    box.scrollIntoView({ block: 'center' })
  }
  for (const button of document.querySelectorAll('.pick')) button.onclick = () => input.click()
  input.onchange = () => take(input.files[0])
  for (const event of ['dragover', 'drop']) {
    document.addEventListener(event, e => {
      if (e.target.closest('#drop')) return
      e.preventDefault()
      document.getElementById('sheet').classList.toggle('over', event === 'dragover')
      if (event === 'drop') take(e.dataTransfer.files[0])
    })
  }
  document.addEventListener('dragleave', e => {
    if (!e.relatedTarget) document.getElementById('sheet').classList.remove('over')
  })
  for (const button of box.querySelectorAll('[data-go]')) button.onclick = () => {
    child = window.open(button.dataset.go, '_blank')
    if (!child) label.textContent = es ? 'Permite abrir la herramienta en otra pestaña.' : 'Allow the tool to open in another tab.'
  }
  window.addEventListener('message', e => {
    if (selected && child && e.source === child && e.origin === location.origin && e.data === 'ready-for-pdf') {
      child.postMessage(selected, location.origin)
      clear()
    }
  })
  document.getElementById('forget').onclick = () => {
    clear()
    document.querySelector('.intake .pick').focus()
  }
  window.addEventListener('pagehide', clear)
})()
