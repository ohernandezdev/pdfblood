// The build supplies make and initialPages from the pinned browser adapter.
// Only data crosses the boundary. Never send engine diagnostics or HTML to the UI.
const fail = code => { throw { code } }
const stage = (step, current, total) => postMessage({ step, current, total })

async function convert({ module, tool, sources, html, settings }) {
  const api = make({ pages: initialPages, most: 100 << 20, compile: () => module })
  const notes = new Set()
  const options = {
    maxMemory: '100M',
    onWarning: message => notes.add(message.partial ? 'partial' : 'note')
  }
  const bytes = []
  stage('reading')
  for (const source of sources) {
    const data = new Uint8Array(await source.arrayBuffer())
    if (!new TextDecoder().decode(data.subarray(0, 1024)).includes('%PDF-')) fail('invalid')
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
      return result(await api.fromHtml(html, options))
    case 'merge':
      return result(await api.merge(bytes, options), 'joined.pdf')
    case 'compress': {
      const { data } = await api.compress(first, options)
      return result(data, 'compressed.pdf')
    }
    case 'markdown': {
      const pdf = await api.open(first, options)
      try {
        const { pages } = await pdf.inspect()
        if (pages.some(p => p.needsOcr || p.kind === 'scan')) notes.add('ocr')
        if (!pages.some(p => p.hasText)) fail(notes.has('ocr') ? 'ocr' : 'empty')
        stage('writing')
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
    : error instanceof WebAssembly.RuntimeError ? 'limit_exceeded' : error.code
  postMessage({ error: code || 'invalid' })
})
