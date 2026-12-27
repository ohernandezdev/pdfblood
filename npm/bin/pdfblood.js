#!/usr/bin/env node
// Starts the pdfblood binary for this computer. The binaries are in the package: nothing is
// downloaded and no install script runs.
'use strict'
const { spawn } = require('node:child_process')
const { accessSync, chmodSync, constants, existsSync, readdirSync } = require('node:fs')
const { constants: { signals } } = require('node:os')
const path = require('node:path')

const native = path.join(__dirname, '..', 'native')
const platform = `${process.platform}-${process.arch}`
const binary = path.join(native, platform, 'pdfblood')

if (!existsSync(binary)) {
  const have = existsSync(native) ? readdirSync(native).sort().join(', ') : 'none'
  console.error(`pdfblood: there is no binary for ${platform} in this package (it has: ${have})`)
  console.error('next: use a computer or container of one of those kinds, or build pdfblood from source')
  process.exit(1)
}
try {
  accessSync(binary, constants.X_OK)
} catch {
  // some unpackers drop the executable bit
  try { chmodSync(binary, 0o755) } catch { /* starting it says what is wrong */ }
}

const env = { ...process.env }
// pdfblood offers commands to run next: they must start it the way this one did
if (!env.PDFBLOOD_COMMAND && __dirname.includes(`${path.sep}_npx${path.sep}`)) {
  env.PDFBLOOD_COMMAND = 'npx -y pdfblood'
}

const child = spawn(binary, process.argv.slice(2), { stdio: 'inherit', env })
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
  process.on(signal, () => child.kill(signal))
}
child.on('error', (error) => {
  console.error(`pdfblood: cannot start ${binary}: ${error.message}`)
  process.exit(1)
})
child.on('exit', (code, signal) => {
  process.exit(signal ? 128 + (signals[signal] || 0) : code)
})
