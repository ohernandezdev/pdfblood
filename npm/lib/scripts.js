// Whether a page of HTML waits for its scripts to put something into it. They do not run, so its PDF would be blank.
'use strict'

/** So much text is what stands there until the scripts have run, such as "Loading, please wait...". */
const LITTLE = 40
/** A page that has more tags than this before that much text holds something, if only boxes. */
const MOST_TAGS = 5000

/** What is not seen, or is there for those without scripts: `<noscript>` often only says that they are needed. */
const UNSEEN = new Set(['script', 'style', 'template', 'noscript', 'title', 'textarea'])
const PICTURE = new Set(['img', 'svg', 'picture', 'object', 'embed', 'math', 'hr', 'meter', 'progress'])
const NAME = /^[a-z][a-z0-9-]*/

/** Where the element ends that begins before `from`, or -1. @param {string} html @param {string} name @param {number} from */
function closing (html, name, from) {
  for (let at = html.indexOf('</', from); at >= 0; at = html.indexOf('</', at + 2)) {
    if (html.slice(at + 2, at + 2 + name.length).toLowerCase() === name) return html.indexOf('>', at)
  }
  return -1
}

// Small letters are made of short pieces only. A copy of the whole page in small letters, made once before the loop, is made again
// in every round by the optimizer of Node.js 18 to 22: that took minutes for a page of a megabyte.
/** Goes over the page once, and only until it has seen enough. @param {string} html */
function waitsForScripts (html) {
  let scripts = false
  let seen = 0
  let at = 0
  for (let tags = 0; at < html.length; tags++) {
    if (tags === MOST_TAGS) return false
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
    const name = NAME.exec(html.slice(open + 1, open + 20).toLowerCase())?.[0] ?? ''
    if (PICTURE.has(name)) return false
    let end = html.indexOf('>', open)
    if (end < 0) break
    if (UNSEEN.has(name)) {
      // data, such as that for search engines, is no program
      if (name === 'script' && !/\stype\s*=\s*["']?(?!module|text\/javascript|application\/javascript)[a-z]/.test(html.slice(open, Math.min(end, open + 2000)).toLowerCase())) scripts = true
      end = closing(html, name, end)
      if (end < 0) break
    }
    at = end + 1
  }
  return scripts
}

module.exports = { waitsForScripts }
