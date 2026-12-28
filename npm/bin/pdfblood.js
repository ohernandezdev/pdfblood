#!/usr/bin/env node
// The command: starts the program for this computer, with the arguments, input and output of this process.
'use strict'
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const { programs, kinds } = require('../lib/program.js')

const { find, missing } = programs(fs, path, __dirname, require.resolve)
const program = find()
if (program === null) {
  const [first, ...rest] = missing(kinds(require('../package.json')))
  console.error([`pdfblood: ${first}`, ...rest].join('\n'))
  process.exit(1)
}

const env = { ...process.env }
// pdfblood offers commands to run next: they must start it the way this one did
if (!env.PDFBLOOD_COMMAND && __dirname.includes(`${path.sep}_npx${path.sep}`)) {
  env.PDFBLOOD_COMMAND = 'npx -y pdfblood'
}

const child = spawn(program, process.argv.slice(2), { stdio: 'inherit', env })
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
  process.on(signal, () => child.kill(signal))
}
child.on('error', (error) => {
  console.error(`pdfblood: cannot start ${program}: ${error.message}`)
  process.exit(1)
})
child.on('exit', (code, signal) => {
  process.exit(signal ? 128 + (require('node:os').constants.signals[signal] || 0) : code)
})
