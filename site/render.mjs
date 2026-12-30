// PDF.js uses its in-process parser inside this dedicated worker. No URL input,
// scripts, external fonts, font fetching or document-supplied links.
import './viewer/pdf.worker.min.mjs'
import { getDocument } from './viewer/pdf.min.mjs'

class CanvasFactory {
  getNoAlphaContext(canvas) { return canvas.getContext("2d", { alpha: false }) }
  create(width, height) {
    if (width * height > 16000000) throw RangeError()
    const canvas = new OffscreenCanvas(width, height)
    return { canvas, context: canvas.getContext('2d') }
  }
  reset(pair, width, height) {
    if (width * height > 16000000) throw RangeError()
    pair.canvas.width = width
    pair.canvas.height = height
  }
  destroy(pair) { this.reset(pair, 0, 0) }
}

self.onmessage = async ({ data: { sources } }) => {
  let task
  try {
    task = getDocument({
      data: await sources[0].arrayBuffer(), useWorkerFetch: false, useWasm: false,
      useSystemFonts: false, disableFontFace: true, isEvalSupported: false,
      CanvasFactory, stopAtErrors: true, enableXfa: false
    })
    const pdf = await task.promise
    if (pdf.numPages > 20) return postMessage({ error: 'tooMany' })
    const outputs = []
    for (let i = 1; i <= pdf.numPages; i++) {
      postMessage({ step: 'working', current: i, total: pdf.numPages })
      const page = await pdf.getPage(i)
      const size = page.getViewport({ scale: 1 })
      const viewport = page.getViewport({ scale: 1800 / Math.max(size.width, size.height) })
      const canvas = new OffscreenCanvas(Math.round(viewport.width), Math.round(viewport.height))
      await page.render({ canvas, viewport }).promise
      const blob = await canvas.convertToBlob({ type: 'image/jpeg', quality: .91 })
      if (blob.type !== 'image/jpeg') throw Error()
      outputs.push({ name: 'page-' + i + '.jpg', data: new Uint8Array(await blob.arrayBuffer()) })
      page.cleanup()
      canvas.width = canvas.height = 0
    }
    postMessage({ outputs, notes: [] }, outputs.map(file => file.data.buffer))
  } catch (e) {
    postMessage({ error: e.name === 'PasswordException' ? 'encrypted' : e instanceof RangeError ? 'limit_exceeded' : 'invalid' })
  } finally { await task?.destroy() }
}
postMessage({ ready: true })
