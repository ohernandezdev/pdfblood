"""What the Python package gives for each file named on standard input, one line of JSON for each. compare.mjs starts it."""

import hashlib
import json
import sys
import warnings

import pdfblood


def get(call):
    try:
        return call()
    except pdfblood.PdfbloodError as error:
        return f"{type(error).__name__} {error.code}"


def digest(data):
    return data if isinstance(data, str) else hashlib.sha256(data).hexdigest()


def report(path):
    pdf = get(lambda: pdfblood.open(path))
    if isinstance(pdf, str):
        return {"open": pdf}
    with pdf:
        pages = [
            {
                "text": get(page.extract_text),
                "words": get(page.extract_words),
                "tables": get(page.extract_tables),
                "continues": get(lambda: page.continues_page),
                "markdown": get(page.extract_markdown),
                "size": get(lambda: [page.width, page.height, page.rotation]),
                "inspect": get(page.inspect),
            }
            for page in pdf.pages
        ]
        for page, one in zip(pdf.pages, pages):
            one["links"] = get(lambda: page.links)
        found = {"count": pdf.page_count, "encrypted": pdf.encrypted, "pages": pages, "info": get(pdf.info), "inspect": get(pdf.inspect), "links": get(pdf.links), "markdown": get(pdf.extract_markdown)}
        found["messages"] = sorted([m.kind == "error", m.code or None, m.text] for m in pdf.messages)

    def images():
        return [{**{k: v for k, v in one.items() if k != "data"}, "data": one["data"] and digest(one["data"])} for one in pdfblood.extract_images(path)]

    def parts():
        return [{**{k: v for k, v in one.items() if k != "data"}, "data": digest(one["data"])} for one in pdfblood.split(path, every=5)]

    return {
        **found,
        "rotate": digest(get(lambda: pdfblood.rotate(path, 90))),
        "select": digest(get(lambda: pdfblood.select_pages(path, keep=1))),
        "merge": digest(get(lambda: pdfblood.merge([path, (path, 1)]))),
        "form": get(lambda: pdfblood.read_form(path)),
        "flat": digest(get(lambda: pdfblood.fill_form(path, flatten=True))),
        "images": get(images),
        "split": get(parts),
    }


warnings.simplefilter("ignore")
for line in sys.stdin:
    print(json.dumps(report(json.loads(line))), flush=True)
