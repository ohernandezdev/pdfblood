// Whether a page of HTML waits for its scripts to put something into it. They do not run, so its PDF would be blank.
'use strict'

/** So much text is what stands there until the scripts have run, such as "Loading, please wait...". */
const LITTLE = 40

/** What is not seen, or is there for those without scripts: `<noscript>` often only says that they are needed. */
const UNSEEN = new Set(['script', 'style', 'template', 'noscript', 'title', 'textarea'])
const PICTURE = new Set(['img', 'svg', 'picture', 'object', 'embed', 'math', 'hr', 'meter', 'progress'])
const NAME = /^[a-z][a-z0-9-]*/

/** Goes over the page once, and only until it has seen enough. @param {string} html */
function waitsForScripts (html) {
  const small = html.toLowerCase()
  let scripts = false
  let seen = 0
  let at = 0
  while (at < html.length) {
    const open = html.indexOf('<', at)
    const text = html.slice(at, open < 0 ? undefined : Math.min(open, at + 10 * LITTLE)).replace(/&nbsp;|\s+/g, '')
    seen += text.length
    if (seen >= LITTLE) return false
    if (open < 0) break
    if (html.startsWith('<!--', open)) {
      const end = html.indexOf('-->', open + 4)
      if (end < 0) break
      at = end + 3
      continue
    }
    // on a short piece: up to Node.js 22 an expression that starts inside a long text takes time for all of it
    const name = NAME.exec(small.slice(open + 1, open + 20))?.[0] ?? ''
    if (PICTURE.has(name)) return false
    let end = html.indexOf('>', open)
    if (end < 0) break
    if (UNSEEN.has(name)) {
      // data, such as that for search engines, is no program
      if (name === 'script' && !/\stype\s*=\s*["']?(?!module|text\/javascript|application\/javascript)[a-z]/.test(small.slice(open, Math.min(end, open + 2000)))) scripts = true
      const close = small.indexOf(`</${name}`, end)
      end = close < 0 ? -1 : html.indexOf('>', close)
      if (end < 0) break
    }
    at = end + 1
  }
  return scripts
}

module.exports = { waitsForScripts }
