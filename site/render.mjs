// PDF.js uses its in-process parser inside this dedicated worker. No URL input,
// scripts, external fonts, font fetching or document-supplied links.
import './viewer/pdf.worker.min.mjs'
import { getDocument } from './viewer/pdf.min.mjs'

class CanvasFactory {
  getNoAlphaContext(canvas) { return canvas.getContext('2d', { alpha: false }) }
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

self.onmessage = async ({ data: { sources, preview, token } }) => {
  let task
  try {
    task = getDocument({
      data: preview === 'html' ? sources[0] : await sources[0].arrayBuffer(),
      useWorkerFetch: false, useWasm: false,
      useSystemFonts: false, disableFontFace: true, isEvalSupported: false,
      CanvasFactory, stopAtErrors: true, enableXfa: false
    })
    const pdf = await task.promise
    const count = preview === 'html' || preview === 'cover' ? 1 : pdf.numPages
    const resolution = preview === 'html' ? 560 : preview === 'cover' ? 256 : preview ? 160 : 1800
    if (count > 20) return postMessage({ error: 'tooMany' })
    const outputs = []
    for (let i = 1; i <= count; i++) {
      postMessage({ step: 'working', current: i, total: pdf.numPages })
      const page = await pdf.getPage(i)
      const size = page.getViewport({ scale: 1 })
      const viewport = page.getViewport({ scale: resolution / Math.max(size.width, size.height) })
      const canvas = new OffscreenCanvas(Math.round(viewport.width), Math.round(viewport.height))
      await page.render({ canvas, viewport }).promise
      if (preview) {
        const image = canvas.transferToImageBitmap()
        canvas.width = canvas.height = 0
        postMessage({ image, current: i, count: pdf.numPages, token }, [image])
        page.cleanup()
        continue
      }
      const blob = await canvas.convertToBlob({ type: 'image/jpeg', quality: .91 })
      if (blob.type !== 'image/jpeg') throw Error()
      outputs.push({ name: 'page-' + i + '.jpg', data: new Uint8Array(await blob.arrayBuffer()) })
      page.cleanup()
      canvas.width = canvas.height = 0
    }
    if (!preview) postMessage({ outputs, notes: [] }, outputs.map(file => file.data.buffer))
  } catch (e) {
    postMessage({ token, error: e.name === 'PasswordException' ? 'encrypted' : e instanceof RangeError ? 'limit_exceeded' : 'invalid' })
  } finally { await task?.destroy() }
}
postMessage({ ready: true })
