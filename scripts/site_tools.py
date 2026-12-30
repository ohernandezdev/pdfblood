"""Build the bilingual, static tool pages and their offline worker."""
from html import escape
import hashlib
import json
from pathlib import Path
import re
from string import Template

ROOT = 'https://pdfblood.com/'
OUT = Path('build/site')
# slug, title, lead, action and two questions for each edition.
TOOLS = {
    'merge': ('merge A.pdf B.pdf -o joined.pdf', 10,
        ('merge-pdf', 'Merge PDFs', 'Turn a cover, a report and its appendix into one PDF. Put them in the order you want before you join them.', 'Merge PDFs',
         'Can I change the order?', 'Add files together or one at a time. Move a file up or down in the list. Its pages stay together.',
         'What happens to signatures?', 'The new PDF is a different document. Keep the signed originals as proof and use the joined copy for reading.'),
        ('unir-pdf', 'Unir PDF', 'Junta la portada, el informe y el anexo en un solo PDF. Decide en qué orden van antes de unirlos.', 'Unir PDF',
         '¿Puedo cambiar el orden?', 'Añade los archivos juntos o de uno en uno. Sube o baja cada archivo en la lista. Sus páginas se mantienen juntas.',
         '¿Se conservan las firmas?', 'El PDF nuevo es otro documento. Guarda los originales firmados como justificante y usa la copia para leer.')),
    'compress': ('compress input.pdf -o small.pdf', 5,
        ('compress-pdf', 'Compress PDF', 'Make a smaller attachment without lowering photo quality. Compare the sizes before you save a copy.', 'Compress PDF',
         'Will my photos lose detail?', 'This pass keeps image detail. It looks for repeated data and more compact ways to store the same page.',
         'Why is the size almost the same?', 'Photos may already be compressed. For email, try the command below with --for screen if you can trade some detail for space.'),
        ('comprimir-pdf', 'Comprimir PDF', 'Reduce el peso de un adjunto sin bajar la calidad de las fotos. Compara los tamaños antes de guardar una copia.', 'Comprimir PDF',
         '¿Pierden detalle las fotos?', 'Se conserva el detalle. El programa busca datos repetidos y formas más compactas de guardar la misma página.',
         '¿Por qué apenas cambia el tamaño?', 'Puede que las fotos ya estén comprimidas. Para el correo, añade --for screen al comando si puedes sacrificar algo de detalle.')),
    'markdown': ('markdown input.pdf > notes.md', 14,
        ('pdf-to-markdown', 'PDF to Markdown', 'Take the text, headings and tables out of a PDF. Save an editable Markdown file for your notes.', 'Convert to Markdown',
         'Can I use a scanned document?', 'Try selecting a word in the PDF. If the page is a photo, run optical character recognition (OCR) first.',
         'Will the page look the same?', 'Markdown keeps the reading order it can find. Check columns and tables against the original before quoting figures.'),
        ('pdf-a-markdown', 'PDF a Markdown', 'Extrae texto, títulos y tablas de un PDF. Guarda un archivo Markdown que puedas editar en tus notas.', 'Convertir a Markdown',
         '¿Sirve para un escaneo?', 'Intenta seleccionar una palabra en el PDF. Si la página es una foto, aplica primero reconocimiento óptico de caracteres (OCR).',
         '¿Queda igual que la página?', 'Markdown conserva el orden de lectura que detecta. Compara las columnas y las tablas con el original antes de citar cifras.')),
    'html': ('from-html page.html -o page.pdf', 1,
        ('html-to-pdf', 'HTML to PDF', 'Print a page of HTML and CSS to PDF. Edit the example, paste your own code or drop an HTML file.', 'Make PDF',
         'Can I print a URL?', 'Save the HTML first. Scripts stay off and external links are never fetched. Put CSS inside a style tag and use data URLs for pictures.',
         'How do I set the margins?', 'Use @page { size: A4; margin: 20mm } inside a style tag. Try break-before: page on a heading to start a new sheet.'),
        ('html-a-pdf', 'HTML a PDF', 'Imprime una página de HTML y CSS en PDF. Edita el ejemplo, pega tu código o arrastra un archivo HTML.', 'Crear PDF',
         '¿Puedo imprimir una URL?', 'Guarda primero el HTML. Los scripts no se ejecutan y los enlaces externos no se descargan. Incluye el CSS en una etiqueta style y las imágenes como URL de datos.',
         '¿Cómo ajusto los márgenes?', 'Escribe @page { size: A4; margin: 20mm } en una etiqueta style. Usa break-before: page en un título para empezar otra hoja.')),
}


def path(tool, es):
    return ('es/' if es else '') + TOOLS[tool][2 + es][0] + '/'


def page(tool, es, template):
    def tr(en, spanish):
        return spanish if es else en

    cmd, limit, en, spanish = TOOLS[tool]
    slug, title, lead, action, q1, a1, q2, a2 = tr(en, spanish)
    base = '../../' if es else '../'
    url = ROOT + path(tool, es)
    other = path(tool, not es)
    links = ' '.join(f'<a href="{base}{path(key, es)}">{spec[2+es][1]}</a>'
                     for key, spec in TOOLS.items() if key != tool)
    schema = {'@context': 'https://schema.org', '@type': 'WebApplication', 'name': title + ' · pdfblood',
              'url': url, 'description': lead, 'applicationCategory': 'UtilitiesApplication',
              'browserRequirements': 'WebAssembly', 'operatingSystem': 'Any',
              'inLanguage': tr('en', 'es'), 'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'EUR'}}
    choose = tr('Choose PDF', 'Elegir PDF')
    drop = tr('or drop a PDF here', 'o arrastra aquí un PDF')
    accept = '.pdf,application/pdf'
    editor = ''
    if tool == 'merge':
        choose = tr('Choose PDFs', 'Elegir archivos PDF')
        drop = tr('or drop two or more here', 'o arrastra dos o más aquí')
    if tool == 'html':
        choose = tr('Open HTML file', 'Abrir archivo HTML')
        drop = tr('or drop it here', 'o arrástralo aquí')
        accept = '.html,.htm,text/html'
        sample = ('<style>\n  @page { margin: 20mm }\n  h1 { color: #b80f14 }\n</style>\n'
                  + tr('<h1>Print order 17</h1>\n<p>40 copies on cream paper.</p>',
                       '<h1>Pedido 17</h1>\n<p>40 copias en papel crema.</p>'))
        editor = f'<textarea id="html" aria-label="HTML" spellcheck="false" autocorrect="off" autocomplete="off">{escape(sample)}</textarea>'
    return template.substitute(
        lang=tr('en', 'es'), title=title, lead=escape(lead), tool=tool, base=base, url=url,
        en=ROOT + path(tool, False), es=ROOT + path(tool, True), schema=json.dumps(schema, ensure_ascii=False),
        other=base + other, language=tr('Español', 'English'), alternate=tr('es', 'en'),
        more=tr('More tools', 'Más herramientas'), free=tr('Free PDF tools', 'Herramientas PDF gratis'),
        number=f'{list(TOOLS).index(tool)+1:02}', limit=limit, links=links,
        promise=tr('Free. No account. No watermark.', 'Gratis. Sin cuenta. Sin marca de agua.'),
        privacy=tr('Your files stay on this device.', 'Tus archivos se quedan en este dispositivo.'),
        loading=tr('Preparing offline mode…', 'Preparando el modo sin conexión…'),
        total=tr(' total', ' en total') if tool == 'merge' else '',
        choose=choose, drop=drop, accept=accept, multiple='multiple' if tool == 'merge' else '',
        editor=editor, action=action, stop=tr('Stop', 'Detener'), reset=tr('Start over', 'Empezar de nuevo'),
        batch=tr('Many files? Run pdfblood on your computer.', '¿Muchos archivos? Usa pdfblood en tu ordenador.'),
        command=escape('pdfblood ' + cmd), copy=tr('Copy', 'Copiar'), q1=q1, a1=a1, q2=q2, a2=a2,
        install=tr('Install', 'Instalar'), ready='' if editor else 'hidden')


def build():
    template = Template(Path('scripts/site_tool.html').read_text())
    urls = [ROOT]
    for es in (False, True):
        for tool in TOOLS:
            folder = OUT / path(tool, es)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'index.html').write_text(page(tool, es, template))
            urls.append(ROOT + path(tool, es))
    sitemap = (OUT / 'sitemap.xml').read_text()
    if re.findall(r'<loc>(.*?)</loc>', sitemap) != urls:
        raise ValueError('Update site/sitemap.xml for the current tool list')

    # A self-contained worker can restart after Stop with no further requests.
    # Take the initial memory size from this exact release's browser adapter.
    engine = OUT / 'engine'
    pages = re.search(r'make\(\{ pages: (\d+),', (engine / 'browser.mjs').read_text())
    core = (engine / 'core.mjs').read_text()
    if not pages or core.count('export default ') != 1:
        raise ValueError('Check the browser adapter of this release')
    worker = Path('scripts/site_worker.js').read_text()
    (engine / 'tools.js').write_text(
        "'use strict'\n" + core.replace('export default ', 'const make = ')
        + f'\nconst initialPages = {pages[1]}\n' + worker)


    # Cache only the site itself. The landing page's optional viewer and sample
    # are still lazy. Update the cache even when only the headers have changed.
    static = ['style.css', 'tools.css', 'tools.js', 'bleed.svg', 'mark.svg', 'b.svg',
              'page.js', 'ink.js', 'press.js', 'motion.js', 'invoice.png',
              'engine/tools.js', 'engine/pdfblood.wasm']
    static.extend('fonts/' + f.name for f in sorted((OUT / 'fonts').glob('*.woff2')))
    paths = [url[len(ROOT)-1:] for url in urls] + ['/' + f for f in static]
    sw = Path('scripts/site_sw.js').read_text()
    digest = hashlib.sha256((sw + json.dumps(paths)).encode())
    for name in paths + ['/_headers']:
        file = OUT / name.lstrip('/')
        digest.update((file / 'index.html' if file.is_dir() else file).read_bytes())
    (OUT / 'sw.js').write_text(f'const version = "{digest.hexdigest()}"\nconst paths = {json.dumps(paths)}\n' + sw)


if __name__ == '__main__':
    build()
