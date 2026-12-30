// Run against the local build only. Needs playwright-core and installed browsers.
'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const pw = require('playwright-core')
const browserName = process.argv[2] || 'chromium'
const origin = 'http://127.0.0.1:' + (process.env.PORT || 8000)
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
assert(routes.length >= 8)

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

async function exercise(context, width) {
  const page = await context.newPage()
  page.setDefaultTimeout(6000)
  const errors = []
  const requests = []
  // WebKit's protocol emulation blocks blob: workers and responses from
  // CacheStorage as well. Deny only HTTP and HTTPS in this engine.
  let blocked = false
  async function offline(value) {
    if (browserName !== 'webkit') return context.setOffline(value)
    blocked = value
  }
  if (browserName === 'webkit') {
    await context.route(/^https?:/, route => blocked ? route.abort('internetdisconnected') : route.continue())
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
  for (const route of routes) {
    await page.goto(origin + route)
    await page.waitForSelector('#offline[data-ready]', { timeout: 18000 })
    await page.evaluate(() => document.fonts.ready)
    if (route === routes[0]) {
      const cached = await page.evaluate(() => Boolean(navigator.serviceWorker?.controller))
      if (cached) {
        await offline(true)
        await page.reload()
        await page.waitForSelector('#offline[data-ready]')
        await page.evaluate(() => document.fonts.ready)
        console.log(width, 'offline reload OK')
      } else console.log(width, 'open tab only')
    }
    const tool = await page.locator('body').getAttribute('data-tool')
    const label = width + '-' + route.split('/').at(-2)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, label)
    assert.equal(await page.getByRole('heading', { level: 1 }).count(), 1)
    assert(await page.locator('#choose').innerText())
    if (browserName === 'chromium') {
      await page.screenshot({ path: path.join(out, label + '.png'), fullPage: true })
      fs.writeFileSync(path.join(out, label + '.txt'), await page.locator('body').ariaSnapshot())
    }
    await offline(true)
    if (browserName === 'chromium') await page.waitForSelector('#offline[data-network=off]')
    requests.length = 0
    const file = page.locator('#file')
    const run = page.locator('#run')
    if (tool === 'html') {
      await file.setInputFiles(path.join(out, 'a.html'))
      await page.waitForFunction(source => document.querySelector('#html').value === source, html)
      await run.press('Enter')
    } else if (tool === 'merge') {
      await file.setInputFiles([{ name: 'b.pdf', mimeType: 'application/pdf', buffer: fs.readFileSync(b) }, { name: '<img src=x>.pdf', mimeType: 'application/pdf', buffer: fs.readFileSync(a) }])
      assert.equal(await page.locator('#queue img').count(), 0)
      await page.locator('#queue button').first().press('Enter')
      await run.press('Enter')
    } else {
      await file.setInputFiles(samples[tool] || a)
      if (tool === 'forms') await page.locator('#options input').fill('Ivory')
      if (tool === 'keep') await page.fill('#pages', '2,1')
      if (tool === 'drop') await page.fill('#pages', '2')
      if (['forms', 'keep', 'drop', 'rotate'].includes(tool)) await run.press('Enter')
    }
    await page.waitForSelector('#terminal:not([hidden])')
    const status = await page.locator('#status').innerText()
    const result = page.locator('#result a').first()
    assert(await result.isVisible(), label + ' ' + status)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, label)
    const [download] = await Promise.all([page.waitForEvent('download'), result.press('Enter')])
    const target = path.join(out, label + '-' + download.suggestedFilename())
    await download.saveAs(target)
    assert.deepEqual(requests, [], label)
    if (tool === 'markdown') assert.deepEqual(fs.readFileSync(target), pdfblood('markdown', a))
    else if (tool === 'tables') assert.deepEqual(fs.readFileSync(target), pdfblood('tables', '--csv', table))
    else if (tool === 'images') assert.deepEqual(fs.readFileSync(target), fs.readFileSync(path.join(out, 'pictures', fs.readdirSync(path.join(out, 'pictures'))[0])))
    else if (tool === 'render') {
      assert.equal(fs.readFileSync(target).readUInt16BE(), 0xffd8)
      assert.equal(await page.evaluate(async bytes => {
        const image = await createImageBitmap(new Blob([new Uint8Array(bytes)], { type: 'image/jpeg' }))
        return Math.max(image.width, image.height)
      }, [...fs.readFileSync(target)]), 1800)
    } else {
      qpdf('--check', target)
      const reference = tool === 'split' ? path.join('parts', fs.readdirSync(path.join(out, 'parts')).sort()[0])
        : tool === 'html' ? a : tool + '.pdf'
      if (tool === 'split') assert.equal(await page.locator('#result a').count(), 2)
      assert.deepEqual(fs.readFileSync(target), fs.readFileSync(path.resolve(out, reference)))
      assert.deepEqual(pdfblood('text', target), pdfblood('text', reference))
      assert.deepEqual(qpdf('--show-npages', target), qpdf('--show-npages', reference))
    }
    if (tool === 'markdown') {
      await page.locator('#reset').click()
      await file.setInputFiles({ name: 'broken.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.6 broken') })
      await page.waitForSelector('#terminal:not([hidden])')
      assert.equal(await result.count(), 0)
      assert(await page.locator('#status').innerText())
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
  assert.deepEqual(errors, [])
  await page.close()
}

async function test() {
  const browser = await pw[browserName].launch({
    executablePath: process.env.BROWSER_PATH,
    args: browserName === 'chromium' ? ['--disable-gpu', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : [],
    firefoxUserPrefs: { 'layers.acceleration.disabled': true, 'gfx.webrender.software': true }
  })
  try {
    for (const width of [1280, 360]) {
      const context = await browser.newContext({
        viewport: { width, height: width === 360 ? 800 : 840 },
        hasTouch: width === 360, isMobile: width === 360 && browserName !== 'firefox',
        reducedMotion: 'reduce', acceptDownloads: true
      })
      try { await exercise(context, width) } finally { await context.close() }
    }
  } finally { await browser.close() }
}
test().catch(error => { console.error(error); process.exitCode = 1 })
