'use strict'
const library = require('./core.js')({
  childProcess: require('node:child_process'),
  fs: require('node:fs'),
  os: require('node:os'),
  path: require('node:path'),
  url: require('node:url'),
  here: __dirname,
  resolve: (name) => require.resolve(name)
})
module.exports = library
