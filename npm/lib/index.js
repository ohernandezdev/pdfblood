'use strict'
const module_ = require('node:module')

const library = require('./core.js')({
  childProcess: require('node:child_process'),
  fs: require('node:fs'),
  os: require('node:os'),
  path: require('node:path'),
  url: require('node:url'),
  here: __dirname,
  // by a name that is only known here: called so, webpack does not warn that it cannot follow it
  resolve: (name) => module_.createRequire(__filename).resolve(name)
})
module.exports = library
