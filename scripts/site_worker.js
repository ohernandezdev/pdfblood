// The build supplies make and initialPages from the pinned browser adapter.
// Only data crosses the boundary. Never send engine diagnostics or HTML to the UI.
const fail = code => { throw { code } }
const stage = (step, current, total) => postMessage({ step, current, total })

async function convert({ wasm, tool, sources, html, settings, memory }) {
  const module = await WebAssembly.compile(await wasm.arrayBuffer())
  const api = make({ pages: initialPages, most: memory, compile: () => module })
  const notes = new Set()
  const options = {
    onWarning: message => notes.add(message.partial ? 'partial' : 'note')
  }
  const bytes = []
  stage('reading')
  for (const source of sources) {
    const data = new Uint8Array(await source.arrayBuffer())
    const head = new TextDecoder().decode(data.subarray(0, 1024))
    if (tool === 'html') {
      if (head.startsWith('%PDF-') || data.includes(0)) fail('invalid')
    } else if (tool !== 'photo' && !head.includes('%PDF-')) fail('invalid')
    bytes.push(data)
  }
  const [first] = bytes
  const result = (data, name = 'document.pdf') => {
    if (!data?.length) fail('empty')
    postMessage({ outputs: [{ data, name }], notes: [...notes] }, [data.buffer])
  }
  stage('working')
  switch (tool) {
    case 'html':
      return result(await api.fromHtml(first ?? html, options))
    case 'merge':
      return result(await api.merge(bytes, options), 'joined.pdf')
    case 'compress': {
      const { data } = await api.compress(first, options)
      return result(data, 'compressed.pdf')
    }
    case 'photo': {
      if (first[0] !== 255 || first[1] !== 216 || first[2] !== 255) fail('invalid')
      const html = '<img src="photo.jpg" style="max-width:100%;max-height:250mm">'
      return result(await api.fromHtml(html, { ...options, files: { 'photo.jpg': first } }), 'photo.pdf')
    }
    case 'split':
    case 'images': {
      if (tool === 'split') {
        const pdf = await api.open(first, options)
        const count = pdf.pageCount
        await pdf.close()
        if (count > 100) fail('tooMany')
      }
      const parts = tool === 'split' ? await api.split(first, options) : await api.extractImages(first, options)
      const outputs = []
      const suffix = { png: 'png', jpeg: 'jpg', jpeg2000: 'jp2' }
      for (const [i, part] of parts.entries()) {
        if (!part.data) { notes.add('partial'); continue }
        const name = tool === 'split' ? 'page-' + (i + 1) + '.pdf' : 'image-' + (i + 1) + '.' + suffix[part.format]
        outputs.push({ data: part.data, name })
      }
      if (!outputs.length) fail('noImages')
      if (outputs.length > 100) fail('tooMany')
      postMessage({ outputs, notes: [...notes] }, outputs.map(file => file.data.buffer))
      return
    }
    case 'rotate':
    case 'keep':
    case 'drop': {
      const { pages, angle } = settings
      if (pages && !/^\d+(?:-\d*)?(?:,\d+(?:-\d*)?)*$/.test(pages)) fail('bad_page_range')
      if (tool === 'rotate') {
        return result(await api.rotate(first, angle, { ...options, pages: pages || undefined }), 'turned.pdf')
      }
      if (!pages) fail('bad_page_range')
      return result(await api.selectPages(first, { ...options, [tool]: pages }), 'pages.pdf')
    }
    case 'forms': {
      if (settings.values) {
        try {
          return result(await api.fillForm(first, settings.values, options), 'filled.pdf')
        } catch (e) {
          if (e instanceof api.UsageError) fail('badField')
          throw e
        }
      }
      const form = await api.readForm(first, options)
      const fields = form.fields.filter(f => !f.readOnly && !f.hidden && !['button', 'signature'].includes(f.type))
      if (!fields.length) fail('noFields')
      if (fields.length > 100 || fields.reduce((n, f) => n + (f.allowed?.length || 0), 0) > 500) fail('tooMany')
      if (form.xfa || form.signed || fields.some(f => f.scripts)) notes.add('note')
      return postMessage({ fields, notes: [...notes] })
    }
    case 'tables':
    case 'markdown': {
      const pdf = await api.open(first, options)
      try {
        const { pages } = await pdf.inspect()
        if (pages.some(p => p.needsOcr || p.kind === 'scan')) notes.add('ocr')
        if (!pages.some(p => p.hasText)) fail(notes.has('ocr') ? 'ocr' : 'empty')
        stage('writing')
        if (tool === 'tables') {
          const chunks = []
          const cell = value => {
            let text = (value || '').replace(/ *[\r\n]+ */g, ' ')
            // Keep spreadsheet importers from interpreting document text as formulas.
            if (/^\s*[=+@\-＝＋＠－]/u.test(text)) {
              text = "'" + text
              notes.add('escaped')
            }
            return /[",]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text
          }
          let size = 0
          for await (const page of pdf) {
            stage('writing', page.pageNumber, pdf.pageCount)
            for (const table of await page.extractTables()) {
              const rows = table.map(row => row.map(cell).join(',') || '""').join('\n')
              size += rows.length
              if (size > 8 * 1024 ** 2) fail('limit_exceeded')
              chunks.push(rows)
            }
          }
          if (!chunks.length) fail('noTables')
          return result(new TextEncoder().encode(chunks.join('\n\n') + '\n'), 'tables.csv')
        }
        const text = await pdf.extractMarkdown()
        if (!text.trim()) fail('empty')
        return result(new TextEncoder().encode(text), 'notes.md')
      } finally {
        await pdf.close()
      }
    }
    default: fail('invalid')
  }
}

self.onmessage = ({ data }) => convert(data).catch(error => {
  const code = error.code === 'unsupported_feature' && /password/i.test(error.message) ? 'encrypted'
    : error instanceof WebAssembly.RuntimeError || error instanceof RangeError ? 'limit_exceeded' : error.code
  postMessage({ error: code || 'invalid' })
}).finally(() => self.close())
