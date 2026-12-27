"""Does one task on one file with one Python engine and prints the seconds it took, start-up left out.

worker.py ENGINE TASK FILE SMALL_FILE

The engine is imported and used once on a small file first, so that loading code and models is not counted.
opendataloader starts a Java process for every call: the time of the call for the small file is taken off.
"""

import json
import logging
import sys
import tempfile
import time


def pymupdf_text():
    import pymupdf

    def work(path):
        with pymupdf.open(path) as pdf:
            return sum(len(page.get_text()) for page in pdf)

    return work


def pdfplumber_pages(task):
    import pdfplumber

    def work(path):
        size = 0
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                size += len(page.extract_text()) if task == "text" else sum(len(t) for t in page.extract_tables())
                page.close()
        return size

    return work


def pymupdf4llm_markdown():
    import pymupdf4llm

    return lambda path: len(pymupdf4llm.to_markdown(path, use_ocr=False, show_progress=False))


def markitdown_markdown():
    from markitdown import MarkItDown

    converter = MarkItDown()
    return lambda path: len(converter.convert(path).text_content)


def opendataloader_markdown():
    import pathlib

    import opendataloader_pdf

    def work(path):
        with tempfile.TemporaryDirectory() as out:
            opendataloader_pdf.convert(path, output_dir=out, format="markdown", image_output="off", quiet=True)
            return sum(len(p.read_text()) for p in pathlib.Path(out).rglob("*.md"))

    return work


def main() -> None:
    engine, task, path, small = sys.argv[1:]
    logging.disable(logging.CRITICAL)
    work = {
        "PyMuPDF": pymupdf_text,
        "pdfplumber": lambda: pdfplumber_pages(task),
        "PyMuPDF4LLM": pymupdf4llm_markdown,
        "MarkItDown": markitdown_markdown,
        "opendataloader": opendataloader_markdown,
    }[engine]()
    work(small)
    start = time.perf_counter()
    work(small)
    call = time.perf_counter() - start
    start = time.perf_counter()
    size = work(path)
    seconds = time.perf_counter() - start
    if engine == "opendataloader":
        seconds = max(0.0, seconds - call)
    print("\n" + json.dumps({"seconds": seconds, "size": size}))


if __name__ == "__main__":
    main()
