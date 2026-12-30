// Run against the local build only. Needs playwright-core and installed browsers.
'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const pw = require('playwright-core')
const browserName = process.argv[2] || 'chromium'
const local = 'http://127.0.0.1:' + (process.env.PORT || 8000)
let origin = local
// WebKit's protocol offline mode blocks even Blob workers. Intercepting the
// navigation also prevents a CacheStorage hit. Stop our own HTTP origin
// instead, including keep-alive sockets, while using the page offline.
const http = require('node:http')
const relay = http.createServer((request, response) => {
  if (request.method !== 'GET' || !request.url.startsWith('/') || request.url.includes('?')) {
    response.writeHead(400).end()
    return
  }
  http.get(local + request.url, result => {
    response.writeHead(result.statusCode, result.headers)
    result.pipe(response)
  }).on('error', () => response.writeHead(502).end())
})
async function connect() {
  const port = origin === local ? 0 : Number(new URL(origin).port)
  await new Promise(resolve => relay.listen(port, '127.0.0.1', resolve))
  origin = 'http://127.0.0.1:' + relay.address().port
}
async function disconnect() {
  if (!relay.listening) return
  await new Promise(resolve => {
    relay.close(resolve)
    relay.closeAllConnections()
  })
}
const out = path.resolve(process.env.OUTPUT || 'build/site-check', browserName)
fs.mkdirSync(out, { recursive: true })
const fonts = path.join(out, 'empty-fonts')
fs.mkdirSync(fonts, { recursive: true })
process.env.PDFBLOOD_FONTS = fonts
const pdfblood = (...args) => execFileSync(process.env.PDFBLOOD_BIN || 'pdfblood', args, { cwd: out })
const qpdf = (...args) => execFileSync('qpdf', args, { cwd: out })
const html = '<h1>Ink test 17</h1><p>Blue on ivory</p>'
const a = path.join(out, 'a.pdf')
const b = path.join(out, 'b.pdf')
for (const [name, text] of [['a', html], ['b', '<h1>Second sheet</h1><p>Ochre</p>']]) {
  fs.writeFileSync(path.join(out, name + '.html'), text)
  pdfblood('from-html', name + '.html', '-o', name + '.pdf', '--force')
}
pdfblood('merge', a, b, '-o', 'merge.pdf', '--force')
pdfblood('compress', a, '-o', 'compress.pdf', '--force')
const joined = path.join(out, 'merge.pdf')
const photo = path.join(out, 'photo.jpg')
const form = path.join(out, 'form.pdf')
const table = path.join(out, 'table.pdf')
const picture = path.join(out, 'photo.pdf')
const referenceJpg = path.join(out, 'page.jpg')
execFileSync('pdftoppm', ['-singlefile', '-jpeg', '-scale-to', '1800', a, 'page'], { cwd: out })
const locked = path.join(out, 'locked.pdf')
execFileSync(process.env.PDFBLOOD_BIN || 'pdfblood',
  ['encrypt', a, '-o', locked, '--force', '--password-file', '-'],
  { cwd: out, input: require('node:crypto').randomBytes(32).toString('hex') + '\n' })
const over = path.join(out, 'oversize.pdf')
fs.writeFileSync(over, '')
execFileSync('pdftoppm', ['-singlefile', '-jpeg', '-scale-to', '300', a, 'photo'], { cwd: out })
fs.writeFileSync(path.join(out, 'photo.html'), '<img src="photo.jpg" style="max-width:100%;max-height:250mm">')
fs.writeFileSync(path.join(out, 'table.html'), '<style>td{border:1px solid;padding:8px}</style><table><tr><td>Paper<td>Count<tr><td>Ivory<td>14<tr><td>White<td>7</table>')
for (const name of ['table', 'photo']) pdfblood('from-html', name + '.html', '-o', name + '.pdf', '--force')
pdfblood('split', joined, '-o', 'parts', '--force')
pdfblood('images', picture, '-o', 'pictures', '--force')
pdfblood('rotate', joined, '--by', '90', '-o', 'rotate.pdf', '--force')
pdfblood('pages', joined, '--keep', '2,1', '-o', 'keep.pdf', '--force')
pdfblood('pages', joined, '--drop', '2', '-o', 'drop.pdf', '--force')

function tinyForm() {
  let pdf = '%PDF-1.6\n'
  const offsets = ['0000000000 65535 f ']
  for (const body of [
    '/Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] /DA (/Helv 12 Tf 0 g) /DR << /Font << /Helv 5 0 R >> >> >>',
    '/Type /Pages /Kids [3 0 R] /Count 1',
    '/Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Annots [4 0 R] /Resources << >>',
    '/Type /Annot /Subtype /Widget /FT /Tx /T (Paper) /Rect [20 20 240 60] /P 3 0 R',
    '/Type /Font /Subtype /Type1 /BaseFont /Helvetica'
  ]) {
    offsets.push(String(pdf.length).padStart(10, '0') + ' 00000 n ')
    pdf += (offsets.length - 1) + ' 0 obj\n<< ' + body + ' >>\nendobj\n'
  }
  return pdf + 'xref\n0 6\n' + offsets.join('\n') + '\ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + pdf.length + '\n%%EOF\n'
}
fs.writeFileSync(form, tinyForm())
pdfblood('form', form, '--set', 'Paper=Ivory', '-o', 'forms.pdf', '--force')
const samples = { photo, tables: table, forms: form, images: picture, split: joined, keep: joined, drop: joined, rotate: joined }
const routes = [...fs.readFileSync('build/site/sitemap.xml', 'utf8').matchAll(/<loc>https:\/\/pdfblood\.com(.*?)<\/loc>/g)]
  .map(match => match[1]).filter(page => !['/', '/tools/', '/es/herramientas/'].includes(page) && !page.startsWith('/docs/'))
assert(routes.length >= 26)

async function checkRace(page) {
  await page.goto(origin + '/#proof')
  await page.evaluate(() => document.fonts.ready)
  const times = [.40, 7.8, 15, 51]
  const clocks = page.locator('#rail small')
  assert.deepEqual(await clocks.allTextContents(), times.map(t => (t === .4 ? '0.40' : t) + ' s'))
  assert(await page.locator('#restart').isHidden())
  assert.deepEqual(await page.locator('.lane em').allTextContents(), ['1×', '19×', '37×', '130×'])
  for (const t of [0, .399, .40, 1, 7.799, 7.8, 15, 28, 51, 60, .2]) {
    await page.evaluate(seconds => drawRace(seconds, true), t)
    const stamps = times.map(end => (t >= end ? (end === .4 ? '0.40' : end) : (Math.floor(t * 100) / 100).toFixed(2)) + ' s')
    assert.deepEqual(await clocks.allTextContents(), stamps)
    assert.deepEqual(await page.locator('.lane small').allTextContents(), stamps)
    assert.deepEqual(await page.locator('#rail b').allTextContents(),
      times.map(end => String(Math.floor(364 * Math.min(1, t / end)))))
  }
}

async function exercise(context, width, cases) {
  const page = await context.newPage()
  page.setDefaultTimeout(6000)
  const errors = []
  const requests = []
  async function offline(value) {
    if (browserName !== 'webkit') return context.setOffline(value)
    if (value) await disconnect()
    else if (!relay.listening) await connect()
  }
  context.on('request', request => {
    if (request.url().startsWith('blob:')) return
    requests.push(request.url())
    if (request.method() !== 'GET' || !request.url().startsWith(origin + '/') || request.postDataBuffer()) errors.push('Unexpected request')
  })
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', message => {
    if (message.type() === 'error') console.error(message.text().slice(0, 200))
  })
  await checkRace(page)
  for (const route of cases) {
    await page.goto(origin + route)
    await page.waitForSelector('#offline[data-ready]', { timeout: 18000 })
    await page.evaluate(() => document.fonts.ready)
    if (route === cases[0]) {
      // The open-tab fallback is useful with storage disabled. In these fresh,
      // storage-enabled profiles a failed cache installation must fail the test.
      await page.waitForFunction(() => !!navigator.serviceWorker.controller, null, { timeout: 20000 })
      await offline(true)
      await page.reload()
      await page.waitForSelector('#offline[data-ready]')
      await page.evaluate(() => document.fonts.ready)
      console.log(width, 'offline reload OK')
    }
    const tool = await page.locator('body').getAttribute('data-tool')
    const label = width + '-' + route.split('/').at(-2)
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), 'rgb(234, 230, 220)')
    const { hint, touch } = await page.evaluate(() => ({ hint: navigator.deviceMemory, touch: matchMedia('(pointer: coarse)').matches }))
    const expectedMB = browserName === 'webkit' ? 25
      : browserName === 'firefox' && tool === 'markdown' ? 50
      : hint <= 2 || (touch && !(hint >= 4)) ? 50 : 100
    assert.equal(parseInt(await page.locator('#limit').innerText(), 10), expectedMB, label)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, label)
    assert.equal(await page.getByRole('heading', { level: 1 }).count(), 1)
    assert(await page.locator('#choose').innerText())
    if (browserName === 'chromium') {
      if (tool === 'html') await page.waitForSelector('#draft canvas')
      await page.screenshot({ path: path.join(out, label + '.png'), fullPage: true })
      fs.writeFileSync(path.join(out, label + '.txt'), await page.locator('body').ariaSnapshot())
    }
    await offline(true)
    if (browserName === 'chromium') await page.waitForSelector('#offline[data-network=off]')
    requests.length = 0
    const file = page.locator('#file')
    const run = page.locator('#run')
    let cover
    if (tool === 'html') {
      assert.match(await page.inputValue('#html'), /(?:Invoice|Factura) 2026-017/)
      await page.waitForSelector('#draft:not([aria-busy]) canvas')
      await file.setInputFiles(path.join(out, 'a.html'))
      await page.waitForFunction(source => document.querySelector('#html').value === source, html)
      await page.waitForSelector('#draft canvas')
      // Editing must not move the caret by collapsing the preview column.
      const oldProof = await page.locator('#draft canvas').elementHandle()
      await page.fill('#html', html + ' ')
      assert(await oldProof.evaluate(canvas => canvas.isConnected))
      await page.waitForFunction(canvas => !canvas.isConnected, oldProof)
      assert(await oldProof.evaluate(canvas => !canvas.width && !canvas.height), 'Discarded draft still owns its pixels')
      assert(await page.locator('#draft canvas').evaluate(canvas => {
        const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data
        return pixels.some((channel, i) => i % 4 === 0 && channel < 128 && pixels[i + 3] > 0)
      }), 'Blank draft after editing')
      await page.fill('#html', html)
      await page.waitForSelector('#draft:not([aria-busy]) canvas')
      await run.press('Enter')
    } else if (tool === 'merge') {
      await file.setInputFiles([{ name: 'b.pdf', mimeType: 'application/pdf', buffer: fs.readFileSync(b) }, { name: '<img src=x>.pdf', mimeType: 'application/pdf', buffer: fs.readFileSync(a) }])
      assert.equal(await page.locator('#queue img').count(), 0)
      await page.waitForFunction(() => document.querySelectorAll('#queue canvas[data-printed]').length === 2)
      cover = await page.locator('#queue canvas').last().elementHandle()
      await page.locator('#queue .grip').last().press('ArrowUp')
      // On phones the number follows the grip without a gutter. Keep the
      // focus ring visible and entirely inside the button after a move.
      const ring = await page.locator('#queue .grip').first().evaluate(grip => {
        const style = getComputedStyle(grip)
        return { focused: document.activeElement === grip,
          width: parseFloat(style.outlineWidth), offset: parseFloat(style.outlineOffset) }
      })
      assert(ring.focused && ring.width > 0 && ring.offset <= -ring.width,
        label + ' grip focus ring ' + JSON.stringify(ring))
      await run.press('Enter')
    } else {
      await file.setInputFiles(samples[tool] || a)
      if (tool === 'forms') await page.locator('#options input').fill('Ivory')
      if (['keep', 'drop', 'rotate'].includes(tool)) {
        await page.waitForSelector('#page-2 canvas')
        const item = page.locator(tool === 'keep' ? '#page-1' : '#page-2')
        await item.press('Enter')
        const undo = page.locator('#proof > button')
        assert(await undo.isEnabled(), label)
        await undo.press('Enter')
        assert.equal(await page.inputValue('#pages'), tool === 'keep' ? '1,2' : '')
        if (tool === 'keep') await item.press('ArrowRight')
        if (tool === 'drop') await item.press('Enter')
      }
      if (['forms', 'keep', 'drop', 'rotate'].includes(tool)) await run.press('Enter')
    }
    await page.waitForSelector('#terminal:not([hidden])')
    const status = await page.locator('#status').innerText()
    const result = page.locator('#result a').first()
    assert(await result.isVisible(), label + ' ' + status)
    if (tool === 'merge') {
      assert.equal(await page.locator('#binding canvas').count(), 2)
      assert(await cover.evaluate(node => node === document.querySelector('#binding canvas:last-child')))
      assert.equal(await page.locator('#binding').evaluate(book => book.getAnimations({ subtree: true }).length), 0)
    }
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, label)
    const [download] = await Promise.all([page.waitForEvent('download'), result.press('Enter')])
    const target = path.join(out, label + '-' + download.suggestedFilename())
    await download.saveAs(target)
    assert.deepEqual(requests, [], label)
    if (tool === 'markdown') {
      assert.deepEqual(fs.readFileSync(target), pdfblood('markdown', a))
      assert.match(await page.locator('#proof pre').innerText(), /Ink test 17/)
    }
    else if (tool === 'tables') {
      assert.deepEqual(fs.readFileSync(target), pdfblood('tables', '--csv', table))
      assert.match(await page.locator('#proof pre').innerText(), /Ivory,14/)
    }
    else if (tool === 'images') assert.deepEqual(fs.readFileSync(target), fs.readFileSync(path.join(out, 'pictures', fs.readdirSync(path.join(out, 'pictures'))[0])))
    else if (tool === 'render') {
      assert.equal(fs.readFileSync(target).readUInt16BE(), 0xffd8)
      await page.waitForSelector('#proof canvas')
      // Two renderers and JPEG encoders need not emit identical bytes.
      // Compare ink in cells, so a blank page fails despite all the margins.
      const distance = await page.evaluate(async pair => {
        async function density(bytes) {
          const image = await createImageBitmap(new Blob([new Uint8Array(bytes)], { type: 'image/jpeg' }))
          if (Math.max(image.width, image.height) !== 1800) throw Error('Wrong page size')
          const canvas = document.createElement('canvas')
          canvas.width = image.width
          canvas.height = image.height
          const c = canvas.getContext('2d')
          c.drawImage(image, 0, 0)
          const data = c.getImageData(0, 0, image.width, image.height).data
          const cells = new Float64Array(32 * 32)
          for (let y = 0, n = 0; y < image.height; y++) {
            for (let x = 0; x < image.width; x++, n += 4) {
              cells[(y >> 6) * 32 + (x >> 6)] += 255 - data[n]
            }
          }
          image.close()
          return cells
        }
        const [left, right] = await Promise.all(pair.map(density))
        return left.reduce((n, v, i) => n + Math.abs(v - right[i]), 0) / right.reduce((a, b) => a + b, 0)
      }, [target, referenceJpg].map(file => [...fs.readFileSync(file)]))
      // Allow antialiasing and the different default JPEG quality, not missing text.
      assert(distance < .2, 'Relative ink difference ' + distance)
    } else {
      qpdf('--check', target)
      const reference = tool === 'split' ? path.join('parts', fs.readdirSync(path.join(out, 'parts')).sort()[0])
        : tool === 'html' ? a : tool + '.pdf'
      if (tool === 'split') {
        assert.equal(await page.locator('#result a').count(), 2)
        const [second] = await Promise.all([page.waitForEvent('download'), page.locator('#result a').last().press('Enter')])
        const part = path.join(out, label + '-' + second.suggestedFilename())
        await second.saveAs(part)
        qpdf('--check', part)
        const parts = path.join(out, 'parts')
        assert.deepEqual(fs.readFileSync(part), fs.readFileSync(path.join(parts, fs.readdirSync(parts).sort()[1])))
      }
      assert.deepEqual(fs.readFileSync(target), fs.readFileSync(path.resolve(out, reference)))
      assert.deepEqual(pdfblood('text', target), pdfblood('text', reference))
      assert.deepEqual(qpdf('--show-npages', target), qpdf('--show-npages', reference))
    }
    if (tool === 'compress') {
      const kb = new Intl.NumberFormat(route.startsWith('/es/') ? 'es' : 'en', { maximumFractionDigits: 2 })
      assert.equal(await page.locator('#proof span').textContent(), kb.format(fs.statSync(target).size / 1000) + ' KB')
      assert.match(status, /already compact|ya ocupa poco/)
      assert.match(await page.locator('#screen').innerText(), /photo detail|detalle de las fotos/)
      assert.match(await page.locator('#screen code').innerText(), /--for screen/)
      await page.locator('#reset').click()
      assert(await page.locator('#screen').isHidden())
    }
    if (tool === 'markdown') {
      await page.locator('#reset').click()
      await file.setInputFiles({ name: 'broken.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.6 broken') })
      await page.waitForSelector('#terminal:not([hidden])')
      assert.equal(await result.count(), 0)
      assert(await page.locator('#status').innerText())
      fs.truncateSync(over, expectedMB * 1_000_000 + 1)
      for (const [source, hint] of [[locked, /locked|protegido/], [over, new RegExp(expectedMB + ' MB')], [picture, /OCR/]]) {
        await page.locator('#reset').click()
        await file.setInputFiles(source)
        await page.waitForSelector('#terminal:not([hidden])')
        assert.equal(await result.count(), 0)
        assert.match(await page.locator('#status').innerText(), hint)
        assert.match(await page.locator('#terminal code').innerText(), /pdfblood markdown/)
      }
    }
    if (tool === 'html') {
      await page.evaluate(() => {
        document.querySelector('#run').click()
        document.querySelector('#stop').click()
      })
      assert.equal(await result.count(), 0)
      await page.fill('#html', '<img src="https://invalid.invalid/a"><h1>Ink</h1>')
      await run.press('Enter')
      await result.waitFor()
    }
    assert.deepEqual(requests, [], label)
    console.log(label, status, 'offline, no requests, output OK')
    await offline(false)
  }
  // Going back must not restore a processed file or a filled form.
  await page.goto(origin + '/tools/')
  await page.goBack()
  await page.waitForSelector('#offline[data-ready]')
  assert.equal(await page.locator('#result a, #queue li, #options input').count(), 0)
  assert.deepEqual(errors, [])
  await page.close()
}

async function test() {
  if (browserName === 'webkit') await connect()
  const browser = await pw[browserName].launch({
    executablePath: process.env.BROWSER_PATH,
    args: browserName === 'chromium' ? ['--disable-gpu', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : [],
    firefoxUserPrefs: { 'layers.acceleration.disabled': true, 'gfx.webrender.software': true }
  })
  try {
    // Give each WebKit edition its own history and offline installation.
    // Linux WebKit can exhaust its address space retaining a long history.
    const groups = browserName === 'webkit'
      ? [routes.filter(path => !path.startsWith('/es/')), routes.filter(path => path.startsWith('/es/'))]
      : [routes]
    assert.deepEqual(groups.flat().sort(), [...routes].sort())
    for (const width of [1280, 360]) {
      for (const cases of groups) {
        const context = await browser.newContext({
          viewport: { width, height: width === 360 ? 800 : 840 },
          hasTouch: width === 360, isMobile: width === 360 && browserName !== 'firefox',
          reducedMotion: 'reduce', acceptDownloads: true
        })
        try { await exercise(context, width, cases) } finally { await context.close() }
      }
    }
  } finally { await browser.close() }
}
test().finally(disconnect).catch(error => { console.error(error); process.exitCode = 1 })
