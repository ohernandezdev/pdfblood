"""Makes what the npm package holds for WebAssembly: wasm_files.py MODULE LIB OUT

  OUT/pdfblood.wasm   the module, with its memory handed in by the caller, who so sets the most that it may take
  OUT/core.mjs        the library of LIB in one file, for places that know no `require`
  OUT/node.mjs, browser.mjs, workerd.mjs, edge.mjs     how each of them gets at the module
  OUT/index.js        the same as node.mjs for `require`, from the files of LIB themselves
  OUT/index.d.mts, index.d.ts
"""

import pathlib
import re
import sys

EXPORTS = """open, read, merge, rotate, selectPages, split, extractImages, attachments, compress, encrypt, decrypt, pii, redact, tag, readForm, fillForm, fromHtml, findProgram, setConcurrency,
  PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError, NeedsReviewError"""
MODULES = ["messages.js", "options.js", "scripts.js", "document.js", "edit.js", "wasm/run.js", "wasm/core.js"]
HOST = ["env.pdfblood_host_given", "env.pdfblood_host_read", "env.pdfblood_host_size", "env.pdfblood_host_write"]
# what scripts/wasm.sh asks the linker for
STACK = 4 << 20
# Workers have 128 MB for everything; elsewhere as much as the command takes on a small computer
MOST = {"node": 1 << 31, "browser": 1 << 30, "workerd": 100 << 20, "edge": 100 << 20}
# the module and the files that go in; the rest is for the module as code and for what else the Worker does
WHOLE = {"workerd": 118 << 20, "edge": 118 << 20}


def number(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            return value, at


def leb(value: int) -> bytes:
    out = bytearray()
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def section(kind: int, body: bytes) -> bytes:
    return bytes([kind]) + leb(len(body)) + body


def with_memory(module: bytes) -> tuple[bytes, int]:
    """The module with `env.memory` handed in instead of a memory of its own, without names; and how many pages it needs. Beside it the module asks
    for the four functions of `src/wasm_host.blood`, through which it reads and writes files."""
    parts, at = [], 8
    while at < len(module):
        kind = module[at]
        size, at = number(module, at + 1)
        parts.append((kind, module[at:at + size]))
        at += size
    bodies = dict(parts)
    wanted, begins = number(bodies[2], 0)
    asked, at = [], begins
    for _ in range(wanted):
        names = []
        for _ in range(2):
            size, at = number(bodies[2], at)
            names.append(bodies[2][at:at + size].decode())
            at += size
        if bodies[2][at] != 0:
            sys.exit(f"{names} is no function")
        _, at = number(bodies[2], at + 1)
        asked.append(".".join(names))
    if sorted(asked) != HOST:
        sys.exit(f"the module asks for {sorted(asked)}: only {HOST} are there")
    count, at = number(bodies[5], 0)
    if count != 1 or bodies[5][at] != 0:
        sys.exit("one memory without a maximum was expected")
    pages, _ = number(bodies[5], at + 1)
    # The first global is where the stack begins, and it goes down from there to 0: what is too deep is a fault, and cannot reach the data
    if bodies[6][1:4] != b"\x7f\x01\x41" or number(bodies[6], 4)[0] != STACK:
        sys.exit(f"the module has no stack of {STACK} bytes at its beginning")
    # a maximum has to be there for one to be handed in; WebAssembly allows no more than this
    memory = leb(wanted + 1) + bodies[2][begins:] + b"\x03env" + b"\x06memory" + b"\x02\x01" + leb(pages) + leb(65536)
    # nothing calls the memory by its number but the exports, and the only one is still 0
    kept = [(kind, body) for kind, body in parts if kind not in (0, 2, 5)]
    first = [(1, bodies[1]), (2, memory)]
    return module[:8] + b"".join(section(*p) for p in first + [p for p in kept if p[0] != 1]), pages


def main() -> None:
    source, lib, out = map(pathlib.Path, sys.argv[1:4])
    module, pages = with_memory(source.read_bytes())
    (out / "pdfblood.wasm").write_bytes(module)
    head = "// Made by scripts/wasm_files.py from the files of ../lib.\n"
    text = head + "const files = {\n"
    for name in MODULES:
        code = (lib / name).read_text()
        if "require('node:" in code or "Buffer" in re.sub(r"ArrayBuffer|/\*\*.*?\*/|//[^\n]*", "", code, flags=re.S):
            sys.exit(f"{name} needs Node.js")
        text += f"  '{name}' (module, require) {{\n{code}\n  }},\n"
    text += """}
const made = {}
const load = (name) => {
  if (!(name in made)) {
    const module = { exports: {} }
    made[name] = module
    const folder = name.slice(0, name.lastIndexOf('/') + 1)
    files[name](module, (wanted) => load(wanted.startsWith('../') ? wanted.slice(3) : folder + wanted.slice(2)))
  }
  return made[name].exports
}
export default load('wasm/core.js')
"""
    (out / "core.mjs").write_text(text)
    ways = {
        "workerd": "import module from './pdfblood.wasm'\n", "edge": "import module from './pdfblood.wasm?module'\n", "node": "import { readFile } from 'node:fs/promises'\n", "browser": "",
    }
    compiled = {
        "workerd": "() => module", "edge": "() => module",
        "node": "async () => await WebAssembly.compile(await readFile(new URL('./pdfblood.wasm', import.meta.url)))",
        "browser": """async () => {
  const response = await fetch(new URL('./pdfblood.wasm', import.meta.url))
  if (!response.ok) throw new Error(`${response.url} gives ${response.status}`)
  // what some servers give for everything that they do not have
  if (response.headers.get('content-type')?.startsWith('text/html')) throw new Error(`${response.url} is a page: the module has to lie beside the bundle`)
  // a server that does not know the kind of the file
  return response.headers.get('content-type')?.startsWith('application/wasm') ? await WebAssembly.compileStreaming(response) : await WebAssembly.compile(await response.arrayBuffer())
}""",
    }
    for name in ways:
        (out / f"{name}.mjs").write_text(f"{head}{ways[name]}import make from './core.mjs'\n\nexport const {{\n  {EXPORTS}\n}} = make({{ pages: {pages}, most: {MOST[name]}, {f"whole: {WHOLE[name]}, " if name in WHOLE else ""}compile: {compiled[name]} }})\n")
    # `import` of a module is not there for `require` in Node.js 18, and TypeScript refuses it
    (out / "index.js").write_text(f"""{head}'use strict'
const {{ readFile }} = require('node:fs/promises')
const path = require('node:path')
const make = require('../lib/wasm/core.js')

module.exports = make({{ pages: {pages}, most: {MOST["node"]}, compile: async () => await WebAssembly.compile(await readFile(path.join(__dirname, 'pdfblood.wasm'))) }})
""")
    types = (lib / "index.d.ts").read_text()
    for old, new in (('/// <reference types="node" />\n\n', ""), ("export type Source = string | URL | Uint8Array | ArrayBuffer", "export type Source = Uint8Array | ArrayBuffer"),
                     ("/** A PDF: the path of a file, a `file:` URL, or its bytes. Text is always a path. */", "/** The bytes of a PDF. There are no files here. */"),
                     ("/** A Buffer with memory of its own, so that it can be the body of a `Response`. */\nexport type Bytes = ReturnType<typeof Buffer.alloc>", "/** Has memory of its own, so that it can be the body of a `Response`. */\nexport type Bytes = ReturnType<Uint8Array['slice']>")):
        if types.count(old) != 1:
            sys.exit(f"index.d.ts has no {old!r}")
        types = types.replace(old, new)
    (out / "index.d.ts").write_text(types)
    (out / "index.d.mts").write_text("export * from './index.js'\n")
    print(f"npm/wasm: {len(module)} bytes, {pages} pages of memory at the start")


if __name__ == "__main__":
    main()
