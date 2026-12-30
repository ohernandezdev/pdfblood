"""Build the bilingual, static tool pages and their offline worker."""
from html import escape, unescape
import hashlib
import json
import os
from pathlib import Path
import re
from string import Template
from site_docs import build_docs

ROOT = 'https://pdfblood.com/'
OUT = Path('build/site')
# slug, title, lead, action and two questions for each edition.
TOOLS = {
    'merge': ('merge A.pdf B.pdf -o joined.pdf',
        ('merge-pdf', 'Merge PDFs', 'Turn a cover, a report and its appendix into one PDF. Put them in the order you want before you join them.', 'Merge PDFs',
         'Can I change the order?', 'Add files together or one at a time. Move a file up or down in the list. Its pages stay together.',
         'What happens to signatures?', 'The new PDF is a different document. Keep the signed originals as proof and use the joined copy for reading.'),
        ('unir-pdf', 'Unir PDF', 'Junta la portada, el informe y el anexo en un solo PDF. Decide en qué orden van antes de unirlos.', 'Unir PDF',
         '¿Puedo cambiar el orden?', 'Añade los archivos juntos o de uno en uno. Sube o baja cada archivo en la lista. Sus páginas se mantienen juntas.',
         '¿Se conservan las firmas?', 'El PDF nuevo es otro documento. Guarda los originales firmados como justificante y usa la copia para leer.')),
    'compress': ('compress input.pdf -o small.pdf',
        ('compress-pdf', 'Compress PDF', 'Make a smaller attachment without lowering photo quality. Compare the sizes before you save a copy.', 'Compress PDF',
         'Will my photos lose detail?', 'This pass keeps image detail. It looks for repeated data and more compact ways to store the same page.',
         'Why is the size almost the same?', 'Photos may already be compressed. For a smaller attachment, add --for screen to the desktop command if you can trade some detail for space.'),
        ('comprimir-pdf', 'Comprimir PDF', 'Reduce el peso de un adjunto sin bajar la calidad de las fotos. Compara los tamaños antes de guardar una copia.', 'Comprimir PDF',
         '¿Pierden detalle las fotos?', 'Se conserva el detalle. El programa busca datos repetidos y formas más compactas de guardar la misma página.',
         '¿Por qué apenas cambia el tamaño?', 'Puede que las fotos ya estén comprimidas. Para el correo, añade --for screen al comando si puedes sacrificar algo de detalle.')),
    'markdown': ('markdown input.pdf > notes.md',
        ('pdf-to-markdown', 'PDF to Markdown', 'Take the text, headings and tables out of a PDF. Save an editable Markdown file for your notes.', 'Convert to Markdown',
         'Can I use a scanned document?', 'Try selecting a word in the PDF. If the page is a photo, run optical character recognition (OCR) first.',
         'Will the page look the same?', 'Markdown keeps the reading order it can find. Check columns and tables against the original before quoting figures.'),
        ('pdf-a-markdown', 'PDF a Markdown', 'Extrae texto, títulos y tablas de un PDF. Guarda un archivo Markdown que puedas editar en tus notas.', 'Convertir a Markdown',
         '¿Sirve para un escaneo?', 'Intenta seleccionar una palabra en el PDF. Si la página es una foto, aplica primero reconocimiento óptico de caracteres (OCR).',
         '¿Queda igual que la página?', 'Markdown conserva el orden de lectura que detecta. Compara las columnas y las tablas con el original antes de citar cifras.')),
    'html': ('from-html page.html -o page.pdf',
        ('html-to-pdf', 'HTML to PDF', 'Print a page of HTML and CSS to PDF. Edit the example, paste your own code or drop an HTML file.', 'Make PDF',
         'Can I print a URL?', 'Save the HTML first. Scripts stay off and external links are never fetched. Put CSS inside a style tag and use data URLs for pictures.',
         'How do I set the margins?', 'Use @page { size: A4; margin: 20mm } inside a style tag. Try break-before: page on a heading to start a new sheet.'),
        ('html-a-pdf', 'HTML a PDF', 'Imprime una página de HTML y CSS en PDF. Edita el ejemplo, pega tu código o arrastra un archivo HTML.', 'Crear PDF',
         '¿Puedo imprimir una URL?', 'Guarda primero el HTML. Los scripts no se ejecutan y los enlaces externos no se descargan. Incluye el CSS en una etiqueta style y las imágenes como URL de datos.',
         '¿Cómo ajusto los márgenes?', 'Escribe @page { size: A4; margin: 20mm } en una etiqueta style. Usa break-before: page en un título para empezar otra hoja.')),
    'photo': ('''printf '%s' '<img src="photo.jpg" style="max-width:100%;max-height:250mm">' | pdfblood from-html - -o photo.pdf''',
        ('jpg-to-pdf', 'JPG to PDF', 'Put a JPEG photograph on an A4 sheet. Fit the full picture inside the margins and save it as a PDF.', 'Make PDF',
         'Will my picture be cropped?', 'The image keeps its proportions. A wide photo leaves more blank paper below it.',
         'Can I put several photos together?', 'Make a PDF from each photo, then join them with Merge PDFs. You can decide the order before saving.'),
        ('jpg-a-pdf', 'JPG a PDF', 'Coloca una foto JPEG en una hoja A4. Encaja la imagen completa entre los márgenes y guárdala en PDF.', 'Crear PDF',
         '¿Se recorta la foto?', 'La imagen conserva sus proporciones. Una foto horizontal deja más papel en blanco debajo.',
         '¿Puedo juntar varias fotos?', 'Crea un PDF de cada foto y usa Unir PDF. Puedes decidir el orden antes de guardar.')),
    'render': ('pdftoppm -jpeg -scale-to 1800 input.pdf page',
        ('pdf-to-jpg', 'PDF to JPG', 'Turn each page into a JPEG picture, including its text and drawings. Choose the pages you want to download.', 'Make JPGs',
         'How big is the picture?', 'The long side is 1,800 pixels. The tool draws up to 20 pages at a time. Split a longer document first.',
         'Can I save the original photos?', 'Use Extract images for the actual pictures. A JPG of the page includes everything around them. The desktop command uses Poppler.'),
        ('pdf-a-jpg', 'PDF a JPG', 'Convierte cada página en una imagen JPEG con sus textos y dibujos. Elige las páginas que quieres descargar.', 'Crear JPG',
         '¿Qué tamaño tiene la imagen?', 'El lado largo mide 1800 píxeles. La herramienta dibuja hasta 20 páginas. Divide primero los documentos más largos.',
         '¿Puedo guardar las fotos originales?', 'Usa Extraer imágenes para sacar las fotos. El JPG de la página incluye todo lo que las rodea. El comando de escritorio usa Poppler.')),
    'split': ('split input.pdf -o pages',
        ('split-pdf', 'Split PDF', 'Separate a PDF into individual pages. Download just the sheets you need as independent PDFs.', 'Split PDF',
         'Can I keep a few pages together?', 'Use Reorder pages and enter a range such as 2-4 to save those three pages in a single document.',
         'What happens to my original?', 'It stays intact. Each link downloads a new PDF. For more than 100 pages, use the desktop command.'),
        ('dividir-pdf', 'Dividir PDF', 'Separa un PDF en páginas individuales. Descarga solo las hojas que necesites como PDF independientes.', 'Dividir PDF',
         '¿Puedo conservar varias páginas juntas?', 'Usa Reordenar páginas y escribe un intervalo como 2-4 para guardar las tres páginas en un documento.',
         '¿Qué pasa con el original?', 'Se conserva intacto. Cada enlace descarga un nuevo PDF. Para más de 100 páginas usa el comando de escritorio.')),
    'rotate': ('rotate input.pdf --by 90 -o turned.pdf',
        ('rotate-pdf', 'Rotate PDF', 'Turn a sideways scan upright. Choose a clockwise angle for the whole document or only the pages that need it.', 'Rotate PDF',
         'How do I turn a page left?', 'Choose 270° clockwise for a quarter turn to the left. Choose 180° for an upside-down page.',
         'Where do I start counting?', 'Count the cover as page 1. Leave the page box empty to turn every sheet.'),
        ('girar-pdf', 'Girar PDF', 'Endereza un escaneo. Elige un ángulo en sentido horario para todo el documento o solo las páginas que necesites.', 'Girar PDF',
         '¿Cómo giro una hoja a la izquierda?', 'Elige 270° en sentido horario para girar un cuarto de vuelta a la izquierda. Usa 180° si la hoja está boca abajo.',
         '¿Desde dónde cuento?', 'La portada es la página 1. Deja en blanco la casilla de páginas para girar todas las hojas.')),
    'keep': ('pages input.pdf --keep 3,1-2 -o ordered.pdf',
        ('reorder-pdf', 'Reorder pages', 'Move the last sheet to the front or keep just one chapter. List the pages in the order you want.', 'Save pages',
         'What does 3,1-2 mean?', 'The new file starts with page 3, then pages 1 and 2. Every page you leave out is omitted.',
         'Do the printed page numbers change?', 'Numbers on the paper stay where they were. Count sheets from 1, including covers and blanks.'),
        ('reordenar-pdf', 'Reordenar páginas', 'Pon la última hoja delante o conserva solo un capítulo. Indica las páginas en el orden que prefieras.', 'Guardar páginas',
         '¿Qué significa 3,1-2?', 'El archivo empieza por la página 3, seguida de la 1 y la 2. Se omiten las páginas que no indiques.',
         '¿Cambian los números impresos?', 'Se quedan donde estaban. Cuenta las hojas desde la 1, incluidas las portadas y las páginas en blanco.')),
    'drop': ('pages input.pdf --drop 2 -o shorter.pdf',
        ('remove-pdf-pages', 'Remove pages', 'Leave out a blank sheet or a whole appendix. Keep the remaining pages in their original order.', 'Remove pages',
         'How do I remove several pages?', 'Enter 2,5-7 to omit the second, fifth, sixth and seventh sheets. Keep at least one page.',
         'Is this a way to hide private data?', 'Other pages, attachments or metadata may still contain it. Review the entire file before sharing.'),
        ('eliminar-paginas-pdf', 'Eliminar páginas', 'Quita una hoja en blanco o un anexo entero. Conserva las demás páginas en su orden original.', 'Eliminar páginas',
         '¿Cómo quito varias páginas?', 'Escribe 2,5-7 para omitir la segunda, quinta, sexta y séptima hoja. Conserva al menos una página.',
         '¿Sirve para ocultar datos privados?', 'Pueden quedar en otras páginas, adjuntos o metadatos. Revisa todo el documento antes de compartirlo.')),
    'images': ('images input.pdf -o pictures',
        ('extract-pdf-images', 'Extract images', 'Take the pictures out of a PDF. Save individual images without the text or margins around them.', 'Extract images',
         'Why are some drawings missing?', 'Lines and shapes drawn by the PDF are not embedded pictures. Use PDF to JPG for the whole page.',
         'What format will I get?', 'The engine can keep a JPEG or JPEG 2000, or write a PNG. A repeated picture may appear just once.'),
        ('extraer-imagenes-pdf', 'Extraer imágenes', 'Saca las imágenes de un PDF. Guarda cada una sin el texto ni los márgenes que la rodean.', 'Extraer imágenes',
         '¿Por qué faltan algunos dibujos?', 'Las líneas y formas dibujadas por el PDF no son imágenes incrustadas. Usa PDF a JPG para ver la página completa.',
         '¿En qué formato se guardan?', 'El programa puede conservar un JPEG o JPEG 2000 o crear un PNG. Una imagen repetida puede aparecer una sola vez.')),
    'tables': ('tables --csv input.pdf > tables.csv',
        ('pdf-to-csv', 'PDF to CSV', 'Copy tables from a PDF into a spreadsheet. Each row becomes a line in a CSV file.', 'Extract tables',
         'What if there is more than one table?', 'A blank line separates tables. Check the columns against the PDF before you add up the figures.',
         'How should I open the CSV?', 'Import it as UTF-8 with commas as separators. Treat cells as text. Formula-like values get an apostrophe to keep them as text.'),
        ('pdf-a-csv', 'PDF a CSV', 'Lleva las tablas de un PDF a una hoja de cálculo. Cada fila ocupa una línea en el archivo CSV.', 'Extraer tablas',
         '¿Y si hay varias tablas?', 'Una línea en blanco separa las tablas. Compara las columnas con el PDF antes de sumar las cifras.',
         '¿Cómo abro el CSV?', 'Importa como UTF-8 y separa por comas. Lee las celdas como texto. Se añade un apóstrofo a los valores que parecen fórmulas.')),
    'forms': ('form input.pdf --fill values.json -o filled.pdf',
        ('fill-pdf', 'Fill a PDF form', 'Read the fields in a PDF form, type your answers and save a filled copy. Keep the original for next time.', 'Save filled PDF',
         'Why are there no fields?', 'A printed box or a scan may have no interactive field. Ask for the fillable PDF version.',
         'Are the fields still editable?', 'Yes. Check the saved file before sending it. Calculations and form scripts do not run. The desktop command reads field names and values from JSON.'),
        ('rellenar-pdf', 'Rellenar PDF', 'Lee los campos del formulario, escribe tus respuestas y guarda una copia. Conserva el original para la próxima vez.', 'Guardar PDF',
         '¿Por qué no hay campos?', 'Una casilla dibujada o escaneada puede no ser interactiva. Pide la versión rellenable del PDF.',
         '¿Puedo volver a editarlo?', 'Sí. Revisa el archivo antes de enviarlo. Los cálculos y scripts no se ejecutan. El comando de escritorio lee nombres y valores desde un archivo JSON.')),
}


# Add a tool to this set after checking both languages in all three engines.
# Preview builds exercise the rest without making them public.
CHECKED = {'merge', 'compress', 'markdown', 'html', 'photo', 'render', 'split',
           'rotate', 'keep', 'drop', 'images', 'tables', 'forms'}
if os.environ.get('PDFBLOOD_SITE_PREVIEW') != 'all':
    TOOLS = {key: value for key, value in TOOLS.items() if key in CHECKED}


def path(tool, es):
    return ('es/' if es else '') + TOOLS[tool][1 + es][0] + '/'


GROUPS = [
    ('Join and split', 'Unir y dividir', ['merge', 'split', 'rotate', 'keep', 'drop']),
    ('Make smaller', 'Reducir tamaño', ['compress']),
    ('Convert', 'Convertir', ['markdown', 'html', 'photo', 'render', 'images', 'tables']),
    ('Forms', 'Formularios', ['forms']),
]
LABELS = {
    'merge': ('Join PDFs', 'Unir PDF'), 'compress': ('Make a PDF smaller', 'Reducir el tamaño de un PDF'),
    'split': ('Split into pages', 'Separar en páginas'), 'forms': ('Fill a PDF form', 'Rellenar un formulario'),
    'rotate': ('Rotate pages', 'Girar páginas'), 'tables': ('Tables to CSV', 'Tablas a CSV')
}


def catalog_path(es):
    return 'es/herramientas/' if es else 'tools/'


def main_menu():
    return (f'<nav aria-label="Main"><a href="{catalog_path(False)}">Online tools</a>'
            '<a href="docs/">Docs</a><a href="#install">Install</a><a href="#proof">Benchmarks</a>'
            '<a href="https://github.com/ohernandezdev/pdfblood">GitHub ↗</a></nav>')


def catalog(es, home=False):
    def tr(en, spanish):
        return spanish if es else en

    base = '' if home else '../../' if es else '../'
    title = tr('Free PDF tools.', 'Herramientas PDF gratis.')
    subtitle = tr('Nothing is uploaded.', 'Nada se sube a la red.')
    lead = tr('They run in your browser. Your PDF never leaves this device.',
              'Funcionan en tu navegador. Tu PDF nunca sale de este dispositivo.')
    proof = tr('Once a tool is ready, turn off your network and try it.',
               'Cuando la herramienta esté lista, desconecta la red y pruébala.')
    pick = tr('Choose or drop a PDF', 'Elige o arrastra un PDF')
    actions = ''
    for key in ('merge', 'compress', 'markdown'):
        label = LABELS[key][es] if key in LABELS else TOOLS[key][1+es][1]
        actions += f'<button data-go="{base}{path(key, es)}">{label}</button>'
    question = tr('What would you like to do?', '¿Qué quieres hacer?')
    clear = tr('Clear', 'Quitar')
    prompt = f"""<div class="intake" id="sheet">
      <div class="folio" aria-hidden="true"><span>pdfblood</span><span>№ 00</span></div>
      <input type="file" id="paper" accept="application/pdf,.pdf" hidden>
      <button class="pick">{pick}</button>
      <div id="handover" hidden><p role="status"></p><strong>{question}</strong>{actions}<button id="forget">{clear}</button></div>
    </div>"""
    groups = []
    seen = []
    for en_label, es_label, keys in GROUPS:
        links = []
        for key in keys:
            if key not in TOOLS:
                continue
            label = LABELS[key][es] if key in LABELS else TOOLS[key][1+es][1]
            links.append(f'<a href="{base}{path(key, es)}">{label}</a>')
            seen.append(key)
        if not links:
            continue
        groups.append(f'<div><h3>{tr(en_label, es_label)}</h3>{"".join(links)}</div>')
    if sorted(seen) != sorted(TOOLS):
        raise ValueError('Each tool needs one place in the directory')
    privacy = tr('Privacy', 'Privacidad')
    program = tr('In the program', 'En el programa')
    lock = tr('Add a password', 'Poner contraseña')
    redact = tr('Remove personal data', 'Eliminar datos personales')
    tag = 'h2' if home else 'h1'
    kind = 'scene directory' if home else 'directory'
    return f"""<section class="{kind}" id="tools">
      <div class="headline"><{tag}>{title}<br><span>{subtitle}</span></{tag}>{prompt}</div>
      <p>{lead} <small>{proof}</small></p>
      <nav class="tool-list" aria-label="{title}">{''.join(groups)}</nav>
      <div class="local-only"><h3>{privacy} · {program}</h3>
        <div>{lock}<code>pdfblood encrypt input.pdf -o locked.pdf</code></div>
        <div>{redact}<code>pdfblood redact input.pdf --text-file names.txt -o clean.pdf</code></div>
      </div>
    </section>"""


def directory_page(es):
    title = 'Herramientas PDF gratis' if es else 'Free PDF tools'
    lead = 'Todo en tu navegador, sin subir archivos.' if es else 'Work in your browser without uploading files.'
    lang, other, language = ('es', 'en', 'English') if es else ('en', 'es', 'Español')
    url = ROOT + catalog_path(es)
    install = 'Instalar' if es else 'Install'
    base = '../../' if es else '../'
    return f"""<!doctype html>
<html lang="{lang}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · pdfblood</title><meta name="description" content="{lead}">
<link rel="canonical" href="{url}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{ROOT}share.png">
<link rel="alternate" hreflang="en" href="{ROOT}tools/">
<link rel="alternate" hreflang="es" href="{ROOT}es/herramientas/">
<link rel="stylesheet" href="{base}style.css"><link rel="icon" href="{base}b.svg">
<script defer src="{base}intake.js"></script>
</head><body class="paper">
<header><a class="brand" href="{base}"><img alt="" src="{base}mark.svg" width="27" height="38">pdfblood</a>
<nav><a href="{base}docs/">Docs</a><a href="{base}#install">{install}</a>
<a href="{base}{catalog_path(not es)}" lang="{other}">{language}</a></nav></header>
<main>{catalog(es)}</main></body></html>"""


def page(tool, es, template):
    def tr(en, spanish):
        return spanish if es else en

    cmd, en, spanish = TOOLS[tool]
    _, title, lead, action, q1, a1, q2, a2 = tr(en, spanish)
    base = '../../' if es else '../'
    url = ROOT + path(tool, es)
    other = path(tool, not es)
    links = ' '.join(f'<a href="{base}{path(key, es)}">{spec[1+es][1]}</a>'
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
    if tool == 'photo':
        choose = tr('Choose JPG', 'Elegir JPG')
        drop = tr('or drop a JPEG here', 'o arrastra aquí una imagen JPEG')
        accept = '.jpg,.jpeg,image/jpeg'
    if tool == 'html':
        choose = tr('Open HTML file', 'Abrir archivo HTML')
        drop = tr('or drop it here', 'o arrástralo aquí')
        accept = '.html,.htm,text/html'
        # Share the actual editable invoice with the press on the home page.
        source = (OUT / 'index.html').read_text()
        sample = unescape(re.search(r'<textarea id="html"[^>]*>(.*?)</textarea>', source, re.S)[1]).strip()
        if es:
            for word, translation in [
                ('lang="en"', 'lang="es"'), ('Invoice', 'Factura'), ('"Page "', '"Página "'), ('" of "', '" de "'),
                ('For:', 'Para:'), ('29 December 2026', '29 de diciembre de 2026'), ('Item', 'Concepto'),
                ('Quantity', 'Cantidad'), ('Price', 'Precio'), ('Amount', 'Importe'),
                ('Oak shelf', 'Estante de roble'), ('Brackets, black steel', 'Soportes de acero negro'),
                ('Fitting, by the hour', 'Montaje por horas'),
            ]:
                sample = sample.replace(word, translation)
        editor = f'<div class="drafting"><textarea id="html" aria-label="HTML" spellcheck="false" autocorrect="off" autocomplete="off">{escape(sample)}</textarea><figure id="draft"></figure></div>'
    desktop = 'Poppler' if tool == 'render' else 'pdfblood'
    command = cmd if tool in ('render', 'photo') else 'pdfblood ' + cmd
    screen = ''
    if tool == 'compress':
        tradeoff = tr('Need a smaller attachment? This desktop command can reduce photo detail.',
                      '¿Necesitas un archivo más pequeño? Este comando puede reducir el detalle de las fotos.')
        screen = (f'<aside id="screen" hidden><p>{tradeoff}</p>'
                  f'<div><code>pdfblood compress input.pdf --for screen -o screen.pdf</code>'
                  f'<button>{tr("Copy", "Copiar")}</button></div></aside>')
    return template.substitute(
        screen=screen,
        directory=base + catalog_path(es), lang=tr('en', 'es'), title=title, lead=escape(lead), tool=tool, base=base, url=url,
        en=ROOT + path(tool, False), es=ROOT + path(tool, True), schema=json.dumps(schema, ensure_ascii=False),
        other=base + other, language=tr('Español', 'English'), alternate=tr('es', 'en'),
        more=tr('All tools', 'Herramientas'), free=tr('Free PDF tools', 'Herramientas PDF gratis'),
        number=f'{list(TOOLS).index(tool)+1:02}', links=links,
        promise=tr('Free. No account. No watermark.', 'Gratis. Sin cuenta. Sin marca de agua.'),
        privacy=tr('Your files stay on this device.', 'Tus archivos se quedan en este dispositivo.'),
        loading=tr('Preparing offline mode…', 'Preparando el modo sin conexión…'),
        choose=choose, drop=drop, accept=accept, multiple='multiple' if tool == 'merge' else '',
        editor=editor, action=action, stop=tr('Stop', 'Detener'), reset=tr('Start over', 'Empezar de nuevo'),
        batch=tr(f'Many files? Run {desktop} on your computer.', f'¿Muchos archivos? Usa {desktop} en tu ordenador.'),
        command=escape(command), copy=tr('Copy', 'Copiar'), q1=q1, a1=a1, q2=q2, a2=a2,
        install=tr('Install pdfblood', 'Instalar pdfblood') if tool != 'render' else '', ready='' if editor else 'hidden')


def build():
    template = Template(Path('scripts/site_tool.html').read_text())
    urls = [ROOT]
    for es in (False, True):
        for tool in TOOLS:
            folder = OUT / path(tool, es)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'index.html').write_text(page(tool, es, template))
            urls.append(ROOT + path(tool, es))
    for es in (False, True):
        directory = catalog_path(es)
        folder = OUT / directory
        folder.mkdir(parents=True, exist_ok=True)
        urls.append(ROOT + directory)
        (folder / 'index.html').write_text(directory_page(es))
    home = OUT / 'index.html'
    markup = home.read_text().replace('<!-- tool index -->', catalog(False, True))
    home.write_text(markup.replace('<!-- main menu -->', main_menu()).replace('$directory', catalog_path(False)))
    sitemap = (OUT / 'sitemap.xml').read_text()
    urls += build_docs(OUT, ROOT)
    entries = '\n'.join(f'  <url><loc>{url}</loc></url>' for url in urls[1:])
    (OUT / 'sitemap.xml').write_text(sitemap.replace('  <!-- generated -->', entries))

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
    static = ['style.css', 'tools.css', 'tools.js', 'proofs.js', 'grain.svg', 'mark.svg', 'b.svg',
              'page.js', 'intake.js', 'ink.js', 'press.js', 'motion.js', 'invoice.png',
              'engine/tools.js', 'engine/pdfblood.wasm']
    # Only JPEG export and tools with a page preview need the renderer.
    optional = ['/render.mjs', '/viewer/pdf.min.mjs', '/viewer/pdf.worker.min.mjs']
    static.extend('fonts/' + f.name for f in sorted((OUT / 'fonts').glob('*.woff2')))
    paths = [url[len(ROOT)-1:] for url in urls] + ['/' + f for f in static]
    sw = Path('scripts/site_sw.js').read_text()
    digest = hashlib.sha256((sw + json.dumps(paths)).encode())
    for name in paths + optional + ['/_headers']:
        file = OUT / name.lstrip('/')
        digest.update((file / 'index.html' if file.is_dir() else file).read_bytes())
    (OUT / 'sw.js').write_text(f'const version = "{digest.hexdigest()}"\nconst paths = {json.dumps(paths)}\n'
                               f'const optional = {json.dumps(optional)}\n' + sw)


if __name__ == '__main__':
    build()
