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
const routes = [...fs.readFileSync('site/sitemap.xml', 'utf8').matchAll(/<loc>https:\/\/pdfblood\.com(.*?)<\/loc>/g)]
  .map(match => match[1]).filter(page => page !== '/')

async function exercise(context, width) {
  const page = await context.newPage()
  page.setDefaultTimeout(6000)
  const errors = []
  const requests = []
  context.on('request', request => {
    if (request.url().startsWith('blob:')) return
    requests.push(request.url())
    if (request.method() !== 'GET' || !request.url().startsWith(origin + '/') || request.postDataBuffer()) errors.push('Unexpected request')
  })
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', message => {
    if (message.type() === 'error') console.error(message.text().slice(0, 200))
  })
  for (const route of routes) {
    await page.goto(origin + route)
    await page.waitForSelector('#offline[data-ready]', { timeout: 18000 })
    await page.evaluate(() => document.fonts.ready)
    if (route === routes[0]) {
      const cached = await page.evaluate(() => Boolean(navigator.serviceWorker?.controller))
      if (cached) {
        await context.setOffline(true)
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
    await context.setOffline(true)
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
      await file.setInputFiles(a)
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
    else {
      qpdf('--check', target)
      const reference = tool === 'html' ? a : tool + '.pdf'
      assert.deepEqual(fs.readFileSync(target), fs.readFileSync(path.resolve(out, reference)))
      assert.deepEqual(pdfblood('text', target), pdfblood('text', reference))
      assert.deepEqual(qpdf('--show-npages', target), qpdf('--show-npages', reference))
    }
    console.log(label, status, 'offline, no requests, CLI OK')
    await context.setOffline(false)
  }
  assert.deepEqual(errors, [])
  await page.close()
}

async function test() {
  const browser = await pw[browserName].launch({
    executablePath: process.env.BROWSER_PATH,
    args: browserName === 'chromium' ? ['--disable-gpu', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : ['--disable-gpu'],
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
