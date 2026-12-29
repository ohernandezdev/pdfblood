// Finds the pdfblood program for this computer. It is in a package of its own, one for each kind of computer, of which npm
// installs the one that fits: nothing else is downloaded and no install script runs. The command uses this too.
'use strict'

/**
 * @param {Pick<typeof import('node:fs'), 'accessSync' | 'chmodSync' | 'constants' | 'existsSync'>} fs
 * @param {typeof import('node:path')} path
 * @param {string} here the folder of a file that is one level below that of this package, or of the bundle it was put into
 * @param {(name: string) => string} resolve `require.resolve`
 */
function programs (fs, path, here, resolve) {
  const kind = `${process.platform}-${process.arch}`
  // npm takes no package with the plain name for Windows, so that one is in the scope of the owner
  const name = (kind === 'win32-x64' ? '@ohernandezdev/' : '') + `pdfblood-${kind}`
  const program = process.platform === 'win32' ? 'pdfblood.exe' : 'pdfblood'

  /** Electron shows what is in its archive as files, but only those that were left outside can be started. @param {string} file */
  const outside = (file) => file.replace(/([\\/][^\\/]+\.asar)(?=[\\/])/, '$1.unpacked')

  /** @param {string} file */
  function runs (file) {
    try {
      fs.accessSync(file, fs.constants.X_OK)
      return true
    } catch {
      return false
    }
  }

  /** The path of the program, or null. */
  function find () {
    // Where npm puts it: beside this package, or inside it. To look there first costs less than to resolve a name.
    // The last one is for bundles: the program copied beside them.
    const places = [path.join(here, '..', '..', name, program), path.join(here, '..', 'node_modules', name, program), path.join(here, program)]
    for (const file of places) {
      if (runs(outside(file))) return outside(file)
    }
    let found
    try {
      found = outside(resolve(`${name}/${program}`))
    } catch {
      found = places.find((file) => fs.existsSync(file))
      if (found === undefined) return null
    }
    // some unpackers drop the executable bit
    try { fs.chmodSync(found, 0o755) } catch { /* starting it says what is wrong */ }
    return found
  }

  /** Why there is none, in lines. @param {string[]} kinds the kinds of computers that there are packages for */
  function missing (kinds) {
    if (kinds.length === 0 || kinds.includes(kind)) {
      return [
        `the package ${name}, which holds the program for this computer, is not installed`,
        'npm leaves it out with --omit=optional or --no-optional, and with a lock file or a node_modules folder made on another kind of computer',
        'next: npm install --include=optional pdfblood'
      ]
    }
    return [
      `there is no pdfblood for ${kind} (there is one for ${kinds.join(', ')})`,
      kind === 'darwin-x64'
        ? 'on a Mac with Apple silicon, use a Node.js built for arm64: this one is built for Intel'
        : kind === 'win32-ia32'
          ? 'next: install the Node.js of 64 bits from https://nodejs.org: this one has 32, which pdfblood does not run with'
          : 'next: use a computer or container of one of those kinds, or build pdfblood from source'
    ]
  }

  return { find, missing }
}

/** The kinds that our package.json names once it is packed. @param {object} about */
const kinds = (about) => Object.keys('optionalDependencies' in about ? /** @type {object} */ (about.optionalDependencies) : {}).map((n) => n.replace(/^.*pdfblood-/, ''))

module.exports = { programs, kinds }
