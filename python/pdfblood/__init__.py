"""Read PDFs: text, words, tables, Markdown, and what needs OCR.

    import pdfblood

    with pdfblood.open("report.pdf") as pdf:
        for page in pdf.pages:
            print(page.extract_text())
            for table in page.extract_tables():
                print(table)

Every file is read by the pdfblood program that comes with this package, in a process of its own: a damaged or hostile
file can cost an exception, never the program that asked. What could not be read completely gives a `PartialWarning`.
"""

from ._document import PDF, Page, Pages, open
from ._messages import Message, PartialWarning, PasswordError, PdfbloodError, PdfbloodWarning, UsageError
from ._program import find_program
from ._types import Char, Info, Inspection, LargeImage, OcrArea, PageInfo, PageInspection, Problem, Table, TableSettings, Word

__version__ = "0.1.1"

__all__ = [
    "PDF",
    "Char",
    "Info",
    "Inspection",
    "LargeImage",
    "Message",
    "OcrArea",
    "Page",
    "PageInfo",
    "PageInspection",
    "Pages",
    "PartialWarning",
    "PasswordError",
    "PdfbloodError",
    "PdfbloodWarning",
    "Problem",
    "Table",
    "TableSettings",
    "UsageError",
    "Word",
    "__version__",
    "find_program",
    "open",
]
