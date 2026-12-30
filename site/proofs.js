'use strict'
const proofs = (() => {
  // The conversion has already finished. The link never waits for the proof.
  function showProof(outputs) {
    const panel = get('proof')
    if (tool === 'compress') {
      const from = sources[0].size
      const to = outputs[0].data.length
      const readout = document.createElement('span')
      const measure = document.createElement('i')
      measure.className = 'measure'
      panel.append(readout, measure)
      readout.setAttribute('aria-hidden', 'true')
      measure.setAttribute('aria-hidden', 'true')
      const ratio = Math.min(1, to / from)
      measure.style.transform = 'scaleX(' + ratio + ')'
      readout.textContent = bytes(to)
      if (!calm.matches && to < from) {
        measure.animate([{ transform: 'scaleX(1)' }, { transform: 'scaleX(' + ratio + ')' }],
          { duration: 540, easing: 'ease-out' })
        const begin = performance.now()
        const draw = now => {
          if (!readout.isConnected) return
          const part = Math.min(1, Math.max(0, 1 - (now - begin) / 540))
          readout.textContent = bytes(to + Math.round((from - to) * part * part))
          if (part > 0) requestAnimationFrame(draw)
        }
        requestAnimationFrame(draw)
      }
    } else if (tool === 'render') {
      // Only decode the bounded JPEG produced by our renderer. Never ask the
      // main thread to decode a visitor's embedded or uploaded image.
      const sample = document.createElement('canvas')
      sample.setAttribute('role', 'img')
      sample.setAttribute('aria-label', tr('First JPEG page', 'Primera página en JPEG'))
      sample.hidden = true
      panel.append(sample)
      createImageBitmap(new Blob([outputs[0].data], { type: 'image/jpeg' })).then(image => {
        if (sample.isConnected) {
          const scale = 480 / Math.max(image.width, image.height)
          sample.width = Math.max(1, Math.round(image.width * scale))
          sample.height = Math.max(1, Math.round(image.height * scale))
          sample.getContext('2d').drawImage(image, 0, 0, sample.width, sample.height)
          sample.hidden = false
        }
        image.close()
      }).catch(() => sample.remove())
    } else if (tool === 'markdown' || tool === 'tables') {
      const preview = document.createElement('pre')
      preview.tabIndex = 0
      preview.setAttribute('aria-label', tool === 'tables' ? tr('Start of your CSV', 'Inicio del CSV')
        : tr('Start of your Markdown', 'Inicio del Markdown'))
      const text = new TextDecoder().decode(outputs[0].data.subarray(0, 2400), { stream: true })
      for (const [i, line] of text.split('\n').slice(0, 18).entries()) {
        const row = document.createElement('span')
        row.dir = 'auto'
        row.textContent = line + '\n'
        preview.append(row)
        if (!calm.matches) row.animate([{ transform: 'translateY(4px)', opacity: 0 }, { transform: 'none', opacity: 1 }],
          { delay: i * 22, duration: 180, fill: 'backwards' })
      }
      panel.append(preview)
    }
  }

  // Each file keeps its first page when the queue is reordered. Render
  // serially so a long queue never opens dozens of PDFs simultaneously.
  const covers = new WeakMap()
  let painting = false
  window.addEventListener('pagehide', () => { painting = false })
  function cover(file) {
    if (!covers.has(file)) {
      const canvas = document.createElement('canvas')
      canvas.setAttribute('aria-hidden', 'true')
      covers.set(file, canvas)
    }
    return covers.get(file)
  }
  async function nextCover() {
    if (painting || !sources.length) return
    const ready = await prepare()
    const renderer = ready?.preview
    // The visitor may already have pressed Join. Finish painting the
    // visible cover, leaving the hidden remainder of a long queue alone.
    const file = sources.find(item => {
      const sheet = covers.get(item)
      return sheet?.isConnected && !sheet.dataset.tried && !sheet.closest('[hidden]')
    })
    if (painting || !renderer || !file) return
    const canvas = covers.get(file)
    painting = true
    canvas.dataset.tried = 'true'
    renderer.onmessage = ({ data }) => {
      if (data.step) return
      renderer.onmessage = null
      if (data.image) {
        canvas.width = data.image.width
        canvas.height = data.image.height
        canvas.getContext('2d').drawImage(data.image, 0, 0)
        data.image.close()
        canvas.dataset.printed = ''
      }
      painting = false
      nextCover()
    }
    renderer.postMessage({ sources: [file], preview: 'cover' })
  }

  // Move the actual canvases into the finished volume. The first file
  // becomes the cover even if it is scrolled out of view.
  function gather() {
    const bounds = stack.getBoundingClientRect()
    const sheets = [...stack.querySelectorAll('canvas')].map(canvas =>
      ({ canvas, box: canvas.getBoundingClientRect() })).filter(({ box }, i) =>
      i === 0 || (box.bottom > bounds.top && box.top < bounds.bottom)).slice(0, 6)
    return () => {
      const book = document.createElement('div')
      book.id = 'binding'
      get('input').after(book)
      for (const [i, { canvas }] of sheets.entries()) {
        canvas.style.left = i * 1.5 + 'px'
        canvas.style.top = i * 2 + 'px'
        book.prepend(canvas)
      }
      if (calm.matches) return
      for (const [i, { canvas, box }] of sheets.entries()) {
        const to = canvas.getBoundingClientRect()
        const x = box.left - to.left
        const y = Math.max(bounds.top, Math.min(box.top, bounds.bottom)) - to.top
        canvas.animate([
          { transform: 'translate(' + x + 'px,' + y + 'px) scale(' + box.width / to.width + ')' },
          { transform: 'translate(' + (-6 * i) + 'px,0) rotate(' + (i * 3 - 3) + 'deg)', offset: .62 },
          { transform: 'none' }
        ], { duration: 410, easing: 'cubic-bezier(.22,.7,.25,1)' })
      }
    }
  }

  // Detached previews run in the same local renderer used for JPEG export.
  // No input document becomes an iframe or executable browser content.
  let revision = 0
  let draft, draftTimer, deadline, drawing
  function replaceDraft(...nodes) {
    const proof = get('draft')
    // Dropping the element alone leaves its backing store alive in WebKit.
    const old = proof.querySelector('canvas')
    if (old) old.width = old.height = 0
    proof.replaceChildren(...nodes)
  }
  function cancelDraft() {
    revision++
    clearTimeout(draftTimer)
    clearTimeout(deadline)
    release(draft)
    draft = null
    get('draft')?.removeAttribute('aria-busy')
    if (drawing) {
      drawing.onmessage = null
      drawing = null
    }
  }
  function scheduleDraft() {
    cancelDraft()
    const token = revision
    const proof = get('draft')
    // Keep the editor at the same width while preparing the next proof. Long
    // documents can still be printed without copying them on each keystroke.
    if (editor.hidden || editor.value.length > 200000 || !editor.value.trim()) return replaceDraft()
    proof.setAttribute('aria-busy', 'true')
    function discard() {
      if (token !== revision) return
      cancelDraft()
      replaceDraft()
    }
    draftTimer = setTimeout(async () => {
      const ready = await prepare()
      if (token !== revision || !ready?.preview) return discard()
      const task = draft = new Worker(ready.url)
      task.onerror = discard
      deadline = setTimeout(discard, 10000)
      task.onmessage = ({ data }) => {
        if (token !== revision || data.step) return
        release(task)
        draft = null
        if (!data.outputs) return discard()
        const renderer = drawing = ready.preview
        renderer.onmessage = ({ data }) => {
          if (token !== revision || data.token !== token) {
            data.image?.close()
            return
          }
          if (data.error) return discard()
          if (!data.image) return
          clearTimeout(deadline)
          proof.removeAttribute('aria-busy')
          const caption = document.createElement('figcaption')
          caption.textContent = tr('First page', 'Primera página') + ' · 1 / ' + data.count
          const picture = document.createElement('canvas')
          picture.width = data.image.width
          picture.height = data.image.height
          picture.setAttribute('aria-hidden', 'true')
          picture.getContext('2d').drawImage(data.image, 0, 0)
          data.image.close()
          replaceDraft(picture, caption)
        }
        const pdf = data.outputs[0].data
        renderer.postMessage({ sources: [pdf], preview: 'html', token }, [pdf.buffer])
      }
      task.postMessage({ wasm: ready.wasm, sources: [], html: editor.value, tool, memory: 256 * 2 ** 20 })
    }, 350)
  }

  // A thumbnail represents one original page. Edits change only the order or
  // selection until the visitor starts the command.

  function thumbnails(ready) {
    if (!ready?.preview) return
    const panel = get('proof')
    const pages = get('pages')
    if (pages.value || sources[0].size > 25_000_000) return
    const token = ++revision
    const history = []
    const undo = document.createElement('button')
    undo.textContent = tr('Undo', 'Deshacer')
    undo.disabled = true
    const strip = document.createElement('div')
    strip.className = 'thumbnails'
    const original = []
    let current = []
    function apply(next) {
      history.push([...current])
      if (history.length > 50) history.shift()
      current = next
      paint()
    }
    function paint() {
      undo.disabled = !history.length
      pages.value = current.join(',')
      const order = tool === 'keep' ? current : original
      const before = new Map()
      if (tool === 'keep' && !calm.matches) {
        for (const card of strip.children) before.set(card, card.getBoundingClientRect())
      }
      for (const id of order) {
        const card = get('page-' + id)
        if (!card) continue
        strip.append(card)
        if (tool === 'keep') {
          card.setAttribute('aria-label', tr('Page ', 'Página ') + id + tr(', position ', ', posición ') + (current.indexOf(id) + 1))
        } else card.setAttribute('aria-pressed', String(current.includes(id)))
        if (tool === 'rotate') card.querySelector('canvas').style.transform =
          'rotate(' + (!current.length || current.includes(id) ? parseInt(get('angle').value, 10) : 0) + 'deg)'
      }
      for (const [card, old] of before) {
        const box = card.getBoundingClientRect()
        const x = old.left - box.left, y = old.top - box.top
        if (x || y) card.animate([{ transform: 'translate(' + x + 'px,' + y + 'px)' }, { transform: 'none' }],
          { duration: 180, easing: 'ease-out' })
      }
    }
    undo.onclick = () => {
      if (!history.length) return
      current = history.pop()
      paint()
    }
    pages.oninput = () => {
      // A hand-written range can repeat or omit sheets. Let the command
      // parse it instead of silently replacing it with a thumbnail selection.
      panel.replaceChildren()
      if (tool === 'rotate') get('angle').onchange = null
      revision++
    }
    if (tool === 'rotate') get('angle').onchange = () => { if (revision === token) paint() }
    const renderer = drawing = ready.preview
    renderer.onmessage = ({ data }) => {
      if (data.token !== token || !data.image || revision !== token) return
      const id = data.current
      original.push(id)
      const card = document.createElement('button')
      card.type = 'button'
      card.id = 'page-' + id
      card.setAttribute('aria-label', tr('Page ', 'Página ') + id)
      if (tool !== 'keep') card.setAttribute('aria-pressed', 'false')
      const canvas = document.createElement('canvas')
      canvas.width = data.image.width
      canvas.height = data.image.height
      canvas.getContext('2d').drawImage(data.image, 0, 0)
      data.image.close()
      card.append(canvas, String(id))
      strip.append(card)
      if (tool === 'keep') {
        function moveTo(index) {
          const from = current.indexOf(id)
          if (index < 0 || index >= current.length || from === index) return
          const next = current.slice()
          next.splice(index, 0, ...next.splice(from, 1))
          apply(next)
          card.focus({ preventScroll: true })
          card.scrollIntoView({ block: 'nearest' })
        }
        let dragged = false
        card.setAttribute('aria-keyshortcuts', 'ArrowLeft ArrowRight')
        card.onkeydown = event => {
          dragged = false
          if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
          event.preventDefault()
          moveTo(current.indexOf(id) + (event.key === 'ArrowRight' ? 1 : -1))
        }
        card.onpointerdown = event => {
          if (!event.isPrimary || event.button !== 0) return
          dragged = false
          card.setPointerCapture(event.pointerId)
          let target
          card.onpointermove = move => {
            const x = move.clientX - event.clientX
            const y = move.clientY - event.clientY
            if (Math.abs(x) + Math.abs(y) < 6 && !dragged) return
            dragged = true
            card.classList.add('lift')
            card.style.transform = 'translate(' + x + 'px,' + y + 'px)'
            target?.classList.remove('insert')
            target = document.elementFromPoint(move.clientX, move.clientY)?.closest('.thumbnails button')
            target?.classList.add('insert')
          }
          function release(commit) {
            card.onpointerup = card.onlostpointercapture = card.onpointermove = null
            card.classList.remove('lift')
            card.style.transform = ''
            target?.classList.remove('insert')
            if (commit && target) moveTo([...strip.children].indexOf(target))
          }
          card.onpointerup = () => release(true)
          card.onlostpointercapture = () => release(false)
        }
        card.onclick = () => { if (!dragged) moveTo(current.length - 1) }
      } else {
        card.onclick = () => {
          apply(current.includes(id) ? current.filter(n => n !== id) : [...current, id])
          card.focus({ preventScroll: true })
        }
      }
      if (id !== data.count) return
      if (tool === 'keep') current = [...original]
      const note = document.createElement('p')
      note.textContent = tool === 'keep' ? tr('Drag pages, use ← → or tap to move to the end.', 'Arrastra las páginas, usa ← → o toca para llevar al final.')
        : tool === 'drop' ? tr('Select pages to remove.', 'Selecciona qué páginas quitar.')
          : tr('Turn all or select pages.', 'Gira todas o selecciona páginas.')
      panel.replaceChildren(note, strip, undo)
      paint()
    }
    renderer.postMessage({ sources, preview: 'pages', token })
  }
  return { showProof, scheduleDraft, cancelDraft, replaceDraft, thumbnails, cover, nextCover, gather }
})()
