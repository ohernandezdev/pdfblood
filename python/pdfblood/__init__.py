"""Read PDFs: text, words, tables, Markdown, and what needs OCR. Make new ones: merge, split, rotate, compress, encrypt, fill forms, print HTML.

    import pdfblood

    with pdfblood.open("report.pdf") as pdf:
        for page in pdf.pages:
            print(page.extract_text())
            for table in page.extract_tables():
                print(table)

Every file is read by the pdfblood program that comes with this package, in a process of its own: a damaged or hostile
file can cost an exception, never the program that asked. What could not be read completely gives a `PartialWarning`.
"""

from ._document import PDF, Page, Pages, Source, open
from ._edit import FileInside, InvoiceXml, attachments, compress, decrypt, encrypt, extract_images, fill_form, from_html, merge, pii, read_form, redact, rotate, select_pages, split, tag
from ._messages import Message, NeedsReviewError, OutputExistsError, PartialWarning, PasswordError, PdfbloodError, PdfbloodWarning, UsageError
from ._program import find_program
from ._types import AttachmentData, AttachmentFile, BrokenRule, BytesByKind, Char, Compressed, CompressedData, CompressedFile, Doubt, DraftData, DraftFile, Field, FieldPlace, Finding, Form, ImageData, ImageFile, ImagePlace, Info, Inspection, InvoicedData, InvoicedFile, InvoiceDraftData, InvoiceDraftFile, InvoiceFindings, LargeImage, LessDetail, Link, Links, Look, OcrArea, PageInfo, PageInspection, PartData, PartFile, PersonalData, Problem, RedactedData, RedactedFile, Redaction, Refusal, Table, TableSettings, TaggedData, TaggedDraftData, TaggedDraftFile, TaggedFile, Tagging, Unexplained, Word

__version__ = "0.8.2"

__all__ = [
    "PDF",
    "AttachmentData",
    "AttachmentFile",
    "BrokenRule",
    "BytesByKind",
    "Char",
    "Compressed",
    "CompressedData",
    "CompressedFile",
    "Doubt",
    "DraftData",
    "DraftFile",
    "Field",
    "FieldPlace",
    "FileInside",
    "Finding",
    "Form",
    "ImageData",
    "ImageFile",
    "ImagePlace",
    "Info",
    "Inspection",
    "InvoiceDraftData",
    "InvoiceDraftFile",
    "InvoiceFindings",
    "InvoiceXml",
    "InvoicedData",
    "InvoicedFile",
    "LargeImage",
    "LessDetail",
    "Link",
    "Links",
    "Look",
    "Message",
    "NeedsReviewError",
    "OcrArea",
    "OutputExistsError",
    "Page",
    "PageInfo",
    "PageInspection",
    "Pages",
    "PartData",
    "PartFile",
    "PartialWarning",
    "PasswordError",
    "PdfbloodError",
    "PdfbloodWarning",
    "PersonalData",
    "Problem",
    "RedactedData",
    "RedactedFile",
    "Redaction",
    "Refusal",
    "Source",
    "Table",
    "TableSettings",
    "TaggedData",
    "TaggedDraftData",
    "TaggedDraftFile",
    "TaggedFile",
    "Tagging",
    "Unexplained",
    "UsageError",
    "Word",
    "__version__",
    "attachments",
    "compress",
    "decrypt",
    "encrypt",
    "extract_images",
    "fill_form",
    "find_program",
    "from_html",
    "merge",
    "open",
    "pii",
    "read_form",
    "redact",
    "rotate",
    "select_pages",
    "split",
    "tag",
]
