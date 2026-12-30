"""Turn this checkout's release manuals into static pages."""
from html import escape
from pathlib import Path
import re
from urllib.parse import urljoin

from markdown_it import MarkdownIt

MANUALS = {
    'reference': ('Command reference', 'Commands, arguments, formats and exit codes.'),
    'node': ('JavaScript and TypeScript', 'Node.js, browsers and WebAssembly.'),
    'benchmark': ('Benchmarks', 'The documents, measurements and results.'),
}


def manual(name):
    source = (Path('docs') / (name + '.md')).read_text()
    parser = MarkdownIt('commonmark', {'html': False}).enable('table')
    tokens = parser.parse(re.sub(r'<!--.*?-->', '', source, flags=re.S))
    seen = set()
    for i, block in enumerate(tokens):
        if block.type == 'heading_open':
            base = re.sub(r'[^\w -]', '', tokens[i+1].content.lower()).replace(' ', '-')
            slug = base
            n = 0
            while slug in seen:
                n += 1
                slug = f'{base}-{n}'
            block.attrSet('id', slug)
            seen.add(slug)
        for token in block.children or []:
            if token.type == 'image':
                # Never contact a remote host to illustrate a manual.
                token.type = 'text'
                continue
            if token.type != 'link_open':
                continue
            href = token.attrGet('href')
            file, separator, fragment = href.partition('#')
            if not file:
                continue
            if file.removesuffix('.md') in MANUALS:
                target = '/docs/' + file.removesuffix('.md') + '/' + separator + fragment
            elif file == '../README.md' and not fragment:
                target = '/'
            else:
                target = urljoin('https://github.com/ohernandezdev/pdfblood/blob/main/docs/', href)
            token.attrSet('href', target)
    rendered = parser.renderer.render(tokens, parser.options, {})
    # The reference also links to four named paragraphs. Accept only the
    # empty anchors with a plain fragment name, never arbitrary raw HTML.
    return re.sub(r'&lt;a id=&quot;([a-z0-9-]+)&quot;&gt;&lt;/a&gt;', r'<a id="\1"></a>', rendered)


def build_docs(out, root):
    links = ''.join(f'<a href="/docs/{key}/">{title}</a>' for key, (title, _) in MANUALS.items())
    start = """<h1>Use pdfblood.</h1>
<p>Install with npm or <a href="/#install">choose another installer</a>.</p>
<pre><code>npm install -g pdfblood</code></pre>
<h2>First five commands</h2>
<pre><code>pdfblood read report.pdf
pdfblood tables --csv report.pdf &gt; tables.csv
pdfblood merge cover.pdf report.pdf -o book.pdf
pdfblood compress book.pdf -o small.pdf
pdfblood from-html invoice.html -o invoice.pdf</code></pre>
<h2>From code</h2>
<p>Run <code>npm install pdfblood</code> in your project. The <a href="/docs/node/">library guide</a> covers file bytes, errors and WebAssembly.</p>
<pre><code>import { open } from 'pdfblood'
const pdf = await open('report.pdf')
try { console.log(await pdf.extractMarkdown()) }
finally { await pdf.close() }</code></pre>
<h2>With an agent</h2>
<p><a href="/#agents">Copy the setup instructions</a>. Ask your agent to read the PDF and report which pages need OCR before summarising them.</p>"""
    urls = []
    for key, (title, lead) in {'': ('Docs', 'Install pdfblood and use it in a terminal, from code or with an agent.'), **MANUALS}.items():
        folder = out / 'docs' / key
        folder.mkdir(parents=True, exist_ok=True)
        url = root + 'docs/' + (key + '/' if key else '')
        urls.append(url)
        body = manual(key) if key else start
        (folder / 'index.html').write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · pdfblood</title><meta name="description" content="{escape(lead)}">
<link rel="canonical" href="{url}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{root}share.png">
<link rel="stylesheet" href="/style.css"><link rel="icon" href="/b.svg">
</head><body class="paper manual"><header><a class="brand" href="/"><img alt="" src="/mark.svg" width="27" height="38">pdfblood</a>
<nav><a href="/tools/">Online tools</a><a href="/docs/">Docs</a><a href="/#install">Install</a></nav></header>
<nav class="contents">{links}</nav><main>{body}</main></body></html>""")
    return urls
