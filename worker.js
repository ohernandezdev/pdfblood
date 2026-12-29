import { open, extractImages, PasswordError, fromHtml } from './engine/browser.mjs'

// Load the sample once, before the engine. Switching documents then works offline.
const sample = fetch('./print.pdf')
  .then(response => response.ok ? response.arrayBuffer() : null)
  .catch(() => null)

// Build a small first-page proof from the same words and images as the CLI.
// Keep optional graphics separate from the text conversion and its timing.
async function firstPage(pdf, bytes) {
  const page = pdf.page(1)
  const { width, height } = await page.size()
  if (!(width > 0 && height > 0)) return null
  const canvas = new OffscreenCanvas(640, Math.round(Math.max(200, Math.min(1400, 640 * height / width))))
  const c = canvas.getContext('2d')
  c.scale(canvas.width / width, canvas.height / height)
  c.fillStyle = '#f5f2ea'
  c.fillRect(0,0,width,height)
  const words = await page.extractWords()
  try {
    const images = await extractImages(bytes, { pages: 1, maxMemory: '128M' })
    for (const image of images.slice(0,16)) {
      if (!image.data || image.width * image.height > 12000000) continue
      const bitmap = await createImageBitmap(new Blob([image.data], { type: 'image/' + image.format }))
      for (const { box: [x,y,right,bottom] } of image.places.slice(0,32)) {
        c.drawImage(bitmap,x,y,right-x,bottom-y)
      }
      bitmap.close()
    }
  } catch {
    // Words are still useful even if the browser lacks a decoder.
  }
  c.fillStyle = '#1a0d0d'
  for (const word of words.slice(0,2000)) {
    const size = word.bottom - word.top
    c.font = (size > width/25 ? 'bold ' : '') + size + 'px sans-serif'
    c.fillText(word.text,word.x0,word.bottom,word.x1-word.x0)
  }
  return canvas.transferToImageBitmap()
}

async function convert(file) {
  const example = await sample
  if (!file && !example) return { error: 'The sample could not load. Choose a PDF from your device.' }
  const bytes = file ? await file.arrayBuffer() : example
  if (!new TextDecoder().decode(bytes.slice(0, 1024)).includes('%PDF-')) {
    return { error: 'This doesn’t look like a PDF. Choose a PDF file.' }
  }

  const start = performance.now()
  const pdf = await open(bytes, { maxMemory: '256M' })
  try {
    const markdown = await pdf.extractMarkdown()
    const tables = []
    const text = []
    for await (const page of pdf) {
      text.push(await page.extractText())
      for (const table of await page.extractTables()) {
        tables.push(table.map(row => row.join('\t')).join('\n'))
      }
    }
    const ms = (performance.now() - start).toFixed(1)
    const preview = await firstPage(pdf, bytes).catch(() => null)
    const excerpt = await pdf.page(1).extractMarkdown().catch(() => '')
    const empty = 'No text found. Scanned pages may need OCR.'
    return {
      preview, ms, excerpt: excerpt.trim().slice(0,500),
      markdown: markdown.trim() || empty,
      tables: tables.join('\n\n') || 'No tables found.',
      text: text.join('\n\n').trim() || empty
    }
  } finally {
    await pdf.close()
  }
}

self.onmessage = async ({ data }) => {
  try {
    if (data.html !== undefined) {
      const start = performance.now()
      const warnings = new Set()
      const bytes = await fromHtml(data.html, {
        maxMemory: '256M',
        onWarning: ({ text }) => { if (warnings.size < 3) warnings.add(text.slice(0,200)) }
      })
      const ms = (performance.now() - start).toFixed(1)
      self.postMessage({ bytes, ms, warning: [...warnings].join(' ') }, [bytes.buffer])
      return
    }
    const result = await convert(data.file)
    self.postMessage(result, result.preview ? [result.preview] : [])
  } catch (error) {
    let message = data.html !== undefined ? 'Couldn’t print this page. Check the HTML or reset the invoice.' : 'Couldn’t read this PDF. Try saving a fresh copy.'
    if (error instanceof PasswordError) message = 'Unlock this PDF first, then try again.'
    else if (error.code === 'limit_exceeded') message = 'This document needs too much memory. Try a smaller one.'
    else if (error instanceof TypeError || error instanceof WebAssembly.CompileError || / gives |module has/.test(error.message)) {
      message = 'Couldn’t load pdfblood. Check your connection and try again.'
    }
    self.postMessage({ error: message })
  }
}
