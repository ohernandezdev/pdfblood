#!/usr/bin/env python3
"""PDF/A, files inside a PDF and electronic invoices: what `from-html --pdf-a`, `--attach` and `--invoice` write and refuse, and what
`attachments` takes out again. Pages and invoices are made here.

  python3 -I tools/archive_test.py [--binary ./pdfblood] [--verapdf PATH]     with veraPDF, every file is checked for the kind that it claims
"""

import argparse
import base64
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
KINDS = ("2b", "2u", "2a", "3b", "3u", "3a")
FAILED = []
COUNT = 0


def check(name: str, good: bool, seen: object = "") -> None:
    global COUNT
    COUNT += 1
    if not good:
        FAILED.append(name)
        print(f"FAILED {name}: {str(seen)[:600]}")


def picture(channels: int, kind: int) -> str:
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    rows = b"".join(b"\0" + bytes((40 * x + 9 * y + 70 * c) % 256 for x in range(6) for c in range(channels)) for y in range(6))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 6, 6, 8, kind, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


# a filter that only dots can show, and one that changes colours alone
OUTLINE = "<svg aria-hidden=true width=0 height=0><filter id=o><feMorphology in=SourceAlpha operator=dilate radius=2 /><feMerge><feMergeNode /><feMergeNode in=SourceGraphic /></feMerge></filter><filter id=g><feColorMatrix type=saturate values=0 /></filter></svg>"

PAGES = {
    "text": "<h1>One</h1><p>Text, <b>bold</b>, <a href='https://example.org/ñ'>a link</a>, <a href='#x'>and inside</a></p><h2 id=x>Two</h2><ul><li>a<li>b</ul>",
    "pictures": f"<img alt=a src='{picture(3, 2)}'><img alt=b src='{picture(4, 6)}'><img alt=c src='{picture(1, 0)}'>",
    "shadows": "<div style='width:9em;box-shadow:0 4px 12px #0008;border-radius:9px'>x</div><p style='text-shadow:1px 1px 3px red'>y</p>",
    "clear": "<div style='opacity:.5'>a<p style='opacity:.5'>b</p></div><div style='mix-blend-mode:multiply;background:linear-gradient(red,#00f4)'>c</div>",
    "drawing": "<svg width=90 height=50 role=img aria-label=d><rect width=40 height=40 fill=red opacity=.4 /><text y=20>t</text></svg>",
    "table": "<table border=1><thead><tr><th>A<th>B</thead>" + "<tr><td>1<td>2" * 90 + "</table>",
    "signs": "<p>zero\u200bwidth \ufeffmark soft\u00adhyphen, e\u0301, ﬁ</p>",
}


def page(body: str, title: str = "A page &amp; more", head: str = "") -> bytes:
    return f"<!DOCTYPE html><html lang=en><meta charset=utf-8><title>{title}</title><meta name=author content='Ana Muñoz'>{head}{body}".encode()


# two lines of 7 and 19 per cent, an allowance and something paid before; everybody in it is made up
INVOICE = """<?xml version="1.0" encoding="UTF-8"?>
<c:CrossIndustryInvoice xmlns:c="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:r="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" xmlns:u="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
<c:ExchangedDocumentContext><r:GuidelineSpecifiedDocumentContextParameter><r:ID>urn:cen.eu:en16931:2017</r:ID></r:GuidelineSpecifiedDocumentContextParameter></c:ExchangedDocumentContext>
<c:ExchangedDocument><r:ID>R-2026/0042</r:ID><r:TypeCode>380</r:TypeCode><r:IssueDateTime><u:DateTimeString format="102">20260305</u:DateTimeString></r:IssueDateTime></c:ExchangedDocument>
<c:SupplyChainTradeTransaction>
<r:IncludedSupplyChainTradeLineItem><r:AssociatedDocumentLineDocument><r:LineID>1</r:LineID></r:AssociatedDocumentLineDocument><r:SpecifiedTradeProduct><r:Name>Tea</r:Name></r:SpecifiedTradeProduct>
<r:SpecifiedLineTradeAgreement><r:NetPriceProductTradePrice><r:ChargeAmount>10.00</r:ChargeAmount></r:NetPriceProductTradePrice></r:SpecifiedLineTradeAgreement><r:SpecifiedLineTradeDelivery><r:BilledQuantity unitCode="C62">10</r:BilledQuantity></r:SpecifiedLineTradeDelivery>
<r:SpecifiedLineTradeSettlement><r:ApplicableTradeTax><r:TypeCode>VAT</r:TypeCode><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>7</r:RateApplicablePercent></r:ApplicableTradeTax><r:SpecifiedTradeSettlementLineMonetarySummation><r:LineTotalAmount>100.00</r:LineTotalAmount></r:SpecifiedTradeSettlementLineMonetarySummation></r:SpecifiedLineTradeSettlement></r:IncludedSupplyChainTradeLineItem>
<r:IncludedSupplyChainTradeLineItem><r:AssociatedDocumentLineDocument><r:LineID>2</r:LineID></r:AssociatedDocumentLineDocument><r:SpecifiedTradeProduct><r:Name>Work</r:Name></r:SpecifiedTradeProduct>
<r:SpecifiedLineTradeAgreement><r:NetPriceProductTradePrice><r:ChargeAmount>600.00</r:ChargeAmount></r:NetPriceProductTradePrice></r:SpecifiedLineTradeAgreement><r:SpecifiedLineTradeDelivery><r:BilledQuantity unitCode="HUR">2</r:BilledQuantity></r:SpecifiedLineTradeDelivery>
<r:SpecifiedLineTradeSettlement><r:ApplicableTradeTax><r:TypeCode>VAT</r:TypeCode><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>19</r:RateApplicablePercent></r:ApplicableTradeTax><r:SpecifiedTradeSettlementLineMonetarySummation><r:LineTotalAmount>1200.00</r:LineTotalAmount></r:SpecifiedTradeSettlementLineMonetarySummation></r:SpecifiedLineTradeSettlement></r:IncludedSupplyChainTradeLineItem>
<r:ApplicableHeaderTradeAgreement><r:BuyerReference>04011000-12345-03</r:BuyerReference>
<r:SellerTradeParty><r:Name>Lindenhof &amp; Co</r:Name><r:PostalTradeAddress><r:PostcodeCode>12345</r:PostcodeCode><r:LineOne>Weg 1</r:LineOne><r:CityName>Musterstadt</r:CityName><r:CountryID>DE</r:CountryID></r:PostalTradeAddress><r:SpecifiedTaxRegistration><r:ID schemeID="VA">DE123456789</r:ID></r:SpecifiedTaxRegistration></r:SellerTradeParty>
<r:BuyerTradeParty><r:Name>Kiosk Nord</r:Name><r:PostalTradeAddress><r:PostcodeCode>54321</r:PostcodeCode><r:CityName>Beispielheim</r:CityName><r:CountryID>DE</r:CountryID></r:PostalTradeAddress></r:BuyerTradeParty></r:ApplicableHeaderTradeAgreement>
<r:ApplicableHeaderTradeDelivery><r:ActualDeliverySupplyChainEvent><r:OccurrenceDateTime><u:DateTimeString format="102">20260301</u:DateTimeString></r:OccurrenceDateTime></r:ActualDeliverySupplyChainEvent></r:ApplicableHeaderTradeDelivery>
<r:ApplicableHeaderTradeSettlement><r:InvoiceCurrencyCode>EUR</r:InvoiceCurrencyCode>
<r:ApplicableTradeTax><r:CalculatedAmount>7.00</r:CalculatedAmount><r:TypeCode>VAT</r:TypeCode><r:BasisAmount>100.00</r:BasisAmount><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>7</r:RateApplicablePercent></r:ApplicableTradeTax>
<r:ApplicableTradeTax><r:CalculatedAmount>209.00</r:CalculatedAmount><r:TypeCode>VAT</r:TypeCode><r:BasisAmount>1100.00</r:BasisAmount><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>19</r:RateApplicablePercent></r:ApplicableTradeTax>
<r:SpecifiedTradeAllowanceCharge><r:ChargeIndicator><u:Indicator>false</u:Indicator></r:ChargeIndicator><r:ActualAmount>100.00</r:ActualAmount><r:Reason>Friends</r:Reason><r:CategoryTradeTax><r:TypeCode>VAT</r:TypeCode><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>19</r:RateApplicablePercent></r:CategoryTradeTax></r:SpecifiedTradeAllowanceCharge>
<r:SpecifiedTradePaymentTerms><r:Description>14 days</r:Description></r:SpecifiedTradePaymentTerms>
<r:SpecifiedTradeSettlementHeaderMonetarySummation><r:LineTotalAmount>1300.00</r:LineTotalAmount><r:AllowanceTotalAmount>100.00</r:AllowanceTotalAmount><r:TaxBasisTotalAmount>1200.00</r:TaxBasisTotalAmount><r:TaxTotalAmount currencyID="EUR">216.00</r:TaxTotalAmount><r:GrandTotalAmount>1416.00</r:GrandTotalAmount><r:TotalPrepaidAmount>16.00</r:TotalPrepaidAmount><r:DuePayableAmount>1400.00</r:DuePayableAmount></r:SpecifiedTradeSettlementHeaderMonetarySummation>
</r:ApplicableHeaderTradeSettlement></c:SupplyChainTradeTransaction></c:CrossIndustryInvoice>
"""
SHEET = "<h1>Rechnung R-2026/0042</h1><p>5. März 2026<table><tr><td>Tee<td>7 %<td>100,00<tr><td>Arbeit<td>19 %<td>1.200,00<tr><td>Netto<td><td>1.200,00<tr><td>USt<td><td>216,00<tr><td>Brutto<td><td>1.416,00 €<tr><td>Zu zahlen<td><td>1.400,00 €</table>"
BASIC = "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic"
MINIMUM = "urn:factur-x.eu:1p0:minimum"
XRECHNUNG = "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"

# what is changed in the invoice, and the rules that this breaks
BROKEN = [
    ("<r:ID>R-2026/0042</r:ID>", "", {"BR-02"}),
    ("20260305", "20260231", {"BR-03"}),
    ('format="102">20260305', 'format="610">202603', {"BR-03"}),
    ("<r:TypeCode>380</r:TypeCode>", "", {"BR-04"}),
    ("<r:InvoiceCurrencyCode>EUR</r:InvoiceCurrencyCode>", "", {"BR-05", "BR-CO-15"}),
    ("<r:Name>Lindenhof &amp; Co</r:Name>", "<r:Name> </r:Name>", {"BR-06"}),
    ("<r:Name>Kiosk Nord</r:Name>", "", {"BR-07"}),
    ("<r:CityName>Beispielheim</r:CityName><r:CountryID>DE</r:CountryID>", "<r:CityName>Beispielheim</r:CityName>", {"BR-11"}),
    ("<r:LineTotalAmount>1300.00</r:LineTotalAmount>", "<r:LineTotalAmount>1300.01</r:LineTotalAmount>", {"BR-CO-10", "BR-CO-13"}),
    ("<r:AllowanceTotalAmount>100.00</r:AllowanceTotalAmount>", "", {"BR-CO-11", "BR-CO-13"}),
    ("<r:TaxBasisTotalAmount>1200.00", "<r:TaxBasisTotalAmount>1200.10", {"BR-CO-13", "BR-CO-15"}),
    ('currencyID="EUR">216.00', 'currencyID="EUR">216.10', {"BR-CO-14", "BR-CO-15"}),
    ("<r:GrandTotalAmount>1416.00", "<r:GrandTotalAmount>1416.001", {"BR-DEC-14", "BR-CO-15", "BR-CO-16"}),
    ("<r:DuePayableAmount>1400.00", "<r:DuePayableAmount>1416.00", {"BR-CO-16"}),
    ("<r:DuePayableAmount>1400.00</r:DuePayableAmount>", "", {"BR-15"}),
    ("<r:CalculatedAmount>209.00", "<r:CalculatedAmount>220.00", {"BR-CO-14", "BR-CO-17"}),
    (' unitCode="HUR"', "", {"BR-23"}),
    ("<r:Name>Work</r:Name>", "", {"BR-25"}),
    ("<r:Reason>Friends</r:Reason>", "", {"BR-33"}),
    ('<r:SpecifiedTaxRegistration><r:ID schemeID="VA">DE123456789</r:ID></r:SpecifiedTaxRegistration>', "", {"BR-CO-26", "BR-S-02"}),
]

# what is changed on the page, and a word of the line that says so
UNLIKE = [
    ("R-2026/0042", "R-2026/0043", "number"),
    ("5. März 2026", "6. März 2026", "date"),
    ("5. März 2026", "05.03.2025", "date"),
    ("1.416,00", "1.461,00", "total with tax is 1416.00"),
    ("216,00", "261,00", "the tax is 216.00"),
    ("1.400,00", "1.4000,00", "amount to be paid is 1400.00"),
    ("19 %", "16 %", "tax rate of 19 %"),
    ("€", "$", "page shows USD"),
]
ALIKE = [
    ("5. März 2026", "05.03.2026"),
    ("5. März 2026", "2026-03-05"),
    ("5. März 2026", "March 5th, 2026"),
    ("1.416,00 €", "EUR 1,416.00"),
    ("1.416,00", "1\u202f416,00"),
    ("1.416,00", "1416"),
    ("1.416,00", "1.<b>416</b>,00"),
    ("R-2026/0042", "<i>R-2026</i>/0042"),
    # the sign or the code right beside the figures
    ("1.416,00 €", "1.416,00€"),
    ("1.416,00 €", "€1,416.00"),
    ("1.416,00 €", "EUR1,416.00"),
    ("<h1>", "<p>Versand nach Libanon<h1>"),
    ("<h1>", "<p>IBAN DE89-3704-0044-0532-0130-00<h1>"),
    ("<h1>", "<p>IBAN DE89.3704.0044.0532.0130.00<h1>"),
]
UNLIKE += [
    ("5. März 2026", "03.05.2026", "day and month exchanged"),
    ("1.416,00 €<tr><td>Zu zahlen<td><td>1.400,00 €", "£1,416.00<tr><td>Zu zahlen<td><td>£1,400.00", "page shows GBP"),
    ("<h1>", "<p>IBAN GB82 WEST 1234 5698 7654 32<h1>", "account to pay to is 'DE89370400440532013000'"),
]
MEANS = "<r:SpecifiedTradeSettlementPaymentMeans><r:TypeCode>58</r:TypeCode><r:PayeePartyCreditorFinancialAccount><r:IBANID>DE89370400440532013000</r:IBANID></r:PayeePartyCreditorFinancialAccount></r:SpecifiedTradeSettlementPaymentMeans>"
INVOICE = INVOICE.replace("</r:InvoiceCurrencyCode>\n", f"</r:InvoiceCurrencyCode>{MEANS}\n", 1)

# what pages of settled invoices say, as real firms could write it: whoever has a list of such words stops the next one
SETTLED = [
    "Bitte nicht überweisen, die Rechnung ist bereits bezahlt.", "Der Betrag wurde von Ihrem Konto abgebucht.", "Facture réglée par carte.", "Montant prélevé le 10/03/2026.", "Pagamento con carta di credito, addebitato il 05/03/2026.",
    "Importo rimborsato sulla carta.", "Cobrado con tarjeta.", "Charged to Visa ending in 4242.", "Collected by Direct Debit. No payment is due.", "Balance due: nil", "Zahlbetrag: 0,00 €", "Paid in full",
]
# with an allowance that leaves nothing
FREE = (INVOICE.replace("<r:ActualAmount>100.00", "<r:ActualAmount>1200.00").replace("</r:SpecifiedTradeAllowanceCharge>\n", "</r:SpecifiedTradeAllowanceCharge><r:SpecifiedTradeAllowanceCharge><r:ChargeIndicator><u:Indicator>false</u:Indicator></r:ChargeIndicator><r:ActualAmount>100.00</r:ActualAmount><r:Reason>Friends</r:Reason><r:CategoryTradeTax><r:TypeCode>VAT</r:TypeCode><r:CategoryCode>S</r:CategoryCode><r:RateApplicablePercent>7</r:RateApplicablePercent></r:CategoryTradeTax></r:SpecifiedTradeAllowanceCharge>\n")
    .replace("<r:CalculatedAmount>7.00", "<r:CalculatedAmount>0.00").replace("<r:CalculatedAmount>209.00", "<r:CalculatedAmount>0.00").replace("<r:BasisAmount>100.00", "<r:BasisAmount>0.00").replace("<r:BasisAmount>1100.00", "<r:BasisAmount>0.00")
    .replace("<r:AllowanceTotalAmount>100.00", "<r:AllowanceTotalAmount>1300.00").replace("<r:TaxBasisTotalAmount>1200.00", "<r:TaxBasisTotalAmount>0.00").replace(">216.00<", ">0.00<").replace("<r:GrandTotalAmount>1416.00", "<r:GrandTotalAmount>0.00")
    .replace("<r:TotalPrepaidAmount>16.00", "<r:TotalPrepaidAmount>0.00").replace("<r:DuePayableAmount>1400.00", "<r:DuePayableAmount>0.00"))

# XML that no other program reads, each with what is changed
NOT_XML = [
    ("an empty line first", "<?xml", "\n<?xml"),
    ("a prefix without a name space", "<c:CrossIndustryInvoice ", '<c:CrossIndustryInvoice xsi:schemaLocation="x" '),
    ("a prefix named twice", ' xmlns:u="', ' xmlns:u="x" xmlns:u="'),
    ("the end of a CDATA section", "<r:Name>Tea", "<r:Name>Tea ]]>"),
    ("two dashes in a comment", "<c:ExchangedDocument>", "<!-- a -- b --><c:ExchangedDocument>"),
    ("a control character", "<r:Name>Tea", "<r:Name><![CDATA[\x02]]>Tea"),
    ("no version", '<?xml version="1.0" ', "<?xml "),
    ("the name space of the parts", 'ReusableAggregateBusinessInformationEntity:100"', 'ReusableAggregateBusinessInformationEntity:101"'),
    ("the name space of a value", 'UnqualifiedDataType:100"', 'UnqualifiedDataType:1"'),
    ("the other name space of values, for all", 'UnqualifiedDataType:100"', 'QualifiedDataType:100"'),
    ("the other name space of values, for one", '<u:DateTimeString format="102">20260305</u:DateTimeString>', '<q:DateTimeString xmlns:q="urn:un:unece:uncefact:data:standard:QualifiedDataType:100" format="102">20260305</q:DateTimeString>'),
    ("the one date that is in that space", "<r:SpecifiedTradeSettlementPaymentMeans>", '<r:InvoiceReferencedDocument><r:FormattedIssueDateTime><u:DateTimeString format="102">20260301</u:DateTimeString></r:FormattedIssueDateTime></r:InvoiceReferencedDocument><r:SpecifiedTradeSettlementPaymentMeans>'),
    ("one element elsewhere", "<r:TypeCode>380</r:TypeCode>", "<c:TypeCode>380</c:TypeCode>"),
]


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--binary", default=os.environ.get("PDFBLOOD_BIN", str(ROOT / "pdfblood")))
    args.add_argument("--verapdf")
    a = args.parse_args()
    binary = str(pathlib.Path(a.binary).resolve())
    claims: "list[tuple[str, pathlib.Path]]" = []

    with tempfile.TemporaryDirectory() as place:
        folder = pathlib.Path(place)

        def run(*words: object, data: bytes = b"") -> "subprocess.CompletedProcess[bytes]":
            return subprocess.run([binary, *map(str, words)], input=data, capture_output=True, timeout=120)

        def plain(pdf: bytes) -> bytes:
            out = [pdf]
            for m in re.finditer(rb"stream\r?\n", pdf):
                try:
                    out.append(zlib.decompressobj().decompress(pdf[m.end():pdf.find(b"endstream", m.end())]))
                except zlib.error:
                    pass
            return b"\n".join(out)

        # every kind says what it is, and holds what this needs
        for name, body in PAGES.items():
            for kind in KINDS:
                out = folder / f"{name}-{kind}.pdf"
                done = run("from-html", "-", "-o", out, "--pdf-a", kind, data=page(body))
                if not out.exists():
                    check(f"{name} as {kind}", False, done.stderr.decode())
                    continue
                claims.append((kind, out))
                pdf = plain(out.read_bytes())
                claim = f"<pdfaid:part>{kind[0]}</pdfaid:part><pdfaid:conformance>{kind[1].upper()}</pdfaid:conformance>".encode()
                check(f"{name} as {kind}", done.returncode == 0 and claim in pdf and b"/GTS_PDFA1" in pdf and b"acsp" in pdf and b"/Interpolate true" not in pdf, done.stderr.decode())
                check(f"{name} as {kind}: tags", (b"/StructTreeRoot" in pdf) == (kind[1] == "a"))
        for name in ("text", "table"):
            out = folder / f"{name}-ua.pdf"
            done = run("from-html", "-", "-o", out, "--pdf-a", "3a", "--pdf-ua", data=page(PAGES[name]))
            check(f"{name}: PDF/A and PDF/UA in one", done.returncode == 0 and b"pdfuaid:part>1<" in out.read_bytes() and b"<pdfaSchema:prefix>pdfuaid<" in out.read_bytes(), done.stderr.decode())
            claims += [("3a", out), ("ua1", out)]
        again = folder / "again.pdf"
        run("from-html", "-", "-o", again, "--pdf-a", "3b", data=page(PAGES["shadows"]))
        check("the same bytes each time", again.read_bytes() == (folder / "shadows-3b.pdf").read_bytes())
        run("from-html", "-", "-o", again, "--force", data=page(PAGES["text"]))
        check("nothing of it unless asked for", not any(w in plain(again.read_bytes()) for w in (b"pdfaid", b"OutputIntent", b"/Metadata")))
        run("from-html", "-", "-o", again, "--force", "--pdf-a", "2b", data=page("x", title="a\x01b &lt;c&gt;"))
        check("title in both places", b"<rdf:li xml:lang=\"x-default\">ab &lt;c&gt;<" in again.read_bytes() and b"/Title(ab <c>)" in plain(again.read_bytes()), plain(again.read_bytes())[-900:])

        # what the standard forbids is said with its place, and nothing is written
        for name, body, head, words in (
            ("nested boxes", "<div style='overflow:hidden'>" * 40 + "x", "", ("28 deep", "page 1")),
            ("a long address", "\n\n<a href='https://e.org/" + "a" * 40000 + "'>x</a>", "", ("address of a link", "(line 3)")),
            ("large paper", "x", "<style>@page{size:6000mm}</style>", ("5.08 m",)),
            ("a sign without a font", "<p>\U0010fffd", "", ("no font has", "U+10FFFD")),
        ):
            out = folder / "none.pdf"
            done = run("from-html", "-", "-o", out, "--pdf-a", "3b", data=page(body, head=head))
            said = done.stderr.decode()
            check(f"refused: {name}", done.returncode == 4 and not out.exists() and all(w in said for w in (*words, "PDF/A-3b", "nothing was written")), said)
            done = run("from-html", "-", "-o", out, data=page(body, head=head))
            check(f"a plain PDF all the same: {name}", out.exists(), done.stderr.decode())
            out.unlink(missing_ok=True)
        done = run("from-html", "-", "-o", folder / "wish.pdf", "--pdf-a", "2a", data=b"<title>t</title><p>x<img src='" + picture(3, 2).encode() + b"'>")
        check("what a tagged PDF/A would like to have", done.returncode == 0 and "language" in done.stderr.decode() and "no words" in done.stderr.decode(), done.stderr.decode())
        claims.append(("2a", folder / "wish.pdf"))

        # found with broken pages: nothing to see, and numbers that no paper has
        for name, body, words in (("empty", "<style>html{display:none}</style>x", b"/StructTreeRoot"), ("far", "<table style='width:9em'><tr><td style='letter-spacing:1e8px'>abc</table><div style='width:4e9px;height:9px;background:red'></div>", b"0.0")):
            out = folder / f"{name}.pdf"
            done = run("from-html", "-", "-o", out, "--pdf-a", "3a", "--pdf-ua", data=page(body))
            pdf = plain(out.read_bytes()) if out.exists() else b""
            check(f"{name}: keeps what it claims", words in pdf and not re.search(rb"(?<![\d.])\d{11,}(?![\d.])", b"\n".join(pdf.split(b"\n")[1:]) if name == "far" else b""), done.stderr.decode())
            claims += [("3a", out), ("ua1", out)] if out.exists() else []

        # files inside
        (folder / "one.csv").write_bytes(b"a;b\n1;2\n")
        (folder / "zwei ä.bin").write_bytes(bytes(range(256)) * 40)
        out = folder / "with.pdf"
        done = run("from-html", "-", "-o", out, "--pdf-a", "3u", "--attach", folder / "zwei ä.bin", "--attach-relation", "source", "--attach", folder / "one.csv", "--attach-name", "data 1.csv", "--attach-relation=data", data=page("x"))
        pdf = plain(out.read_bytes()) if out.exists() else b""
        check("files inside", done.returncode == 0 and b"/Subtype/text#2Fcsv" in pdf and b"/AFRelationship/Data" in pdf and b"/AFRelationship/Source" in pdf and pdf.count(b"/Type/Filespec") == 2 and b"/AF[" in pdf, done.stderr.decode())
        claims.append(("3u", out))
        listed = json.loads(run("attachments", out, "--json").stdout)["attachments"]
        check("they are listed", sorted((x["name"], x["type"], x["relation"], x["bytes"], x["path"]) for x in listed) == [("data 1.csv", "text/csv", "Data", 8, None), ("zwei ä.bin", "application/octet-stream", "Source", 10240, None)], listed)
        done = run("attachments", out, "-o", folder / "files")
        check("they come out", done.returncode == 0 and (folder / "files" / "data_1.csv").read_bytes() == b"a;b\n1;2\n" and (folder / "files" / "zwei_.bin").read_bytes() == bytes(range(256)) * 40, (done.stderr, os.listdir(folder / "files") if (folder / "files").exists() else ""))
        check("and replace nothing", run("attachments", out, "-o", folder / "files").returncode == 1 and run("attachments", out, "-o", folder / "files", "--force").returncode == 0)
        done = run("attachments", folder / "text-2b.pdf")
        check("no files inside", done.returncode == 0 and not done.stdout and b"no files inside" in done.stderr, done)
        for name, words in (
            ("PDF/A-2 holds none", ("--pdf-a", "2b", "--attach", folder / "one.csv")), ("no such kind", ("--pdf-a", "1b")), ("a name before its file", ("--attach-name", "x")),
            ("a folder in a name", ("--attach", folder / "one.csv", "--attach-name", "../x")), ("no type", ("--attach", folder / "one.csv", "--attach-type", "csv")),
            ("no relation", ("--attach", folder / "one.csv", "--attach-relation", "none")), ("twice the same", ("--attach", folder / "one.csv", "--attach", folder / "one.csv")),
        ):
            done = run("from-html", "-", "-o", folder / "none.pdf", *words, data=page("x"))
            check(f"usage: {name}", done.returncode == 2 and not (folder / "none.pdf").exists(), done.stderr.decode())

        # the files inside for a program: each as a line that says what it is, and its bytes behind it
        given = {"a.txt": b"one", "b.json": b'{"name":"x","bytes":3}\n' * 500000, "c": b"", "-rf": b"\n"}
        words: "list[object]" = []
        for number, (name, data) in enumerate(given.items()):
            (folder / f"in-{number}").write_bytes(data)
            words += ["--attach", folder / f"in-{number}", "--attach-name", name]
        several = folder / "several.pdf"
        run("from-html", "-", "-o", several, *words, data=page("x"))
        left, got = run("attachments", several, "-o", "-", "--json").stdout, {}
        while left:
            line, left = left.split(b"\n", 1)
            one = json.loads(line)
            got[one["name"]], left = left[: one["bytes"]], left[one["bytes"] :]
            check(f"{one['name']} as it is told", one["path"] is None and one["whole"] and one["file_name"] == one["name"].lstrip("-"), one)
        check("the files inside on standard output", got == given, {k: len(v) for k, v in got.items()})
        for name, more in {"without --json": ["-o", "-"], "two files": [several, "-o", "-", "--json"], "--force": ["-o", "-", "--json", "--force"]}.items():
            check(f"attachments on standard output, {name}", run("attachments", several, *more).returncode == 2)

        # nothing where something is missing, if that is asked for
        old, half = folder / "old.pdf", folder / "half.pdf"
        half.write_bytes(several.read_bytes()[:-60])
        (folder / "word.txt").write_text("open sesame\n")
        row = "<tr><td>1<td>2"
        for name, source, more in (("from-html", page("<img src=none.png>"), ["from-html", "-"]), ("a long table", page(f"<table>{row * 3000}</table><img src=none.png>"), ["from-html", "-"]), ("compress", None, ["compress", half]),
                                   ("encrypt", None, ["encrypt", half, "--password-file", folder / "word.txt"]), ("decrypt", None, ["decrypt", half])):  # fmt: skip
            old.write_bytes(b"older")
            done = run(*more, "-o", old, "--force", "--whole", data=source)
            check(f"--whole: {name}", done.returncode == 4 and old.read_bytes() == b"older" and b"so nothing was written" in done.stderr and done.stderr.count(b"\n") > 1 and not [p for p in folder.iterdir() if p.name.startswith(".")], (done.returncode, done.stderr))
            check(f"and without it: {name}", run(*more, "-o", old, "--force", data=source).returncode == 6 and old.read_bytes()[:5] == b"%PDF-")
        check("--whole of what is whole", run("from-html", "-", "-o", old, "--force", "--whole", data=page("x")).returncode == 0 and run("compress", old, "-o", folder / "less.pdf", "--whole").returncode == 0)

        # invoices
        xml, out = folder / "invoice.xml", folder / "invoice.pdf"

        def bill(data: str, sheet: str = SHEET, *more: object) -> "tuple[int, dict, str]":
            xml.write_bytes(data.encode())  # as text it would get the line ends of Windows there
            out.unlink(missing_ok=True)
            done = run("from-html", "-", "-o", out, "--invoice", xml, "--json", *more, data=page(sheet))
            return done.returncode, json.loads(done.stdout)["invoice"] if done.stdout else {}, done.stderr.decode()

        code, seen, said = bill(INVOICE)
        check("an invoice", code == 0 and not said and seen["profile"] == "EN 16931" and seen["broken"] == [] and seen["differs"] == [] and seen["rules"] > 40 and (seen["number"], seen["date"], seen["total"], seen["due"]) == ("R-2026/0042", "2026-03-05", "1416.00", "1400.00"), (code, seen, said))
        # where it goes when a person has to look
        aside, other = folder / "aside.pdf", SHEET.replace("1.416,00", "1.461,00")
        for name, data, sheet, whys in (("another total", INVOICE, other, {"differs"}), ("a broken rule", INVOICE.replace("<r:ID>R-2026/0042</r:ID>", ""), SHEET, {"broken"}), ("nothing wrong", INVOICE, SHEET, set())):
            xml.write_bytes(data.encode())
            for to, draft in ((out, aside), ("-", aside), (out, "-")):
                out.write_bytes(b"older")
                aside.write_bytes(b"older")
                done = run("from-html", "-", "-o", to, "--draft", draft, "--force", "--invoice", xml, "--json", data=page(sheet))
                chosen, left = (draft, to) if whys else (to, draft)
                piped = chosen == "-"
                told = json.loads((done.stderr if piped else done.stdout).decode().strip().split("\n")[-1])
                pdf = done.stdout if piped else chosen.read_bytes()
                check(f"{name}: a draft of an invoice, {to} {draft}", done.returncode == (6 if whys else 0) and pdf[:5] == b"%PDF-" and len(pdf) == told["bytes"] and (left == "-" or left.read_bytes() == b"older") and told.get("draft", False) == bool(whys) == told["needs_review"]
                      and {one["why"] for one in told["look"]} == whys and (piped or told["replaced"] and re.fullmatch(r"\d+-\d+", told["output_mark"])) and told["output"] == (str(chosen) if not piped else told["output"]), (done, told))
        xml.write_bytes(INVOICE.encode())
        for name, more in {"without an invoice": ["-o", "no.pdf", "--draft", aside], "one place": ["-o", aside, "--draft", aside, "--force", "--invoice", xml], "two drafts": ["-o", "no.pdf", "--draft", aside, "--draft", out, "--invoice", xml], "both to standard output": ["-o", "-", "--draft", "-", "--invoice", xml]}.items():
            check(f"--draft {name}", run("from-html", "-", *more, data=page(SHEET)).returncode == 2)
        check("--draft is not the invoice", run("from-html", "-", "-o", out, "--draft", xml, "--force", "--invoice", xml, data=page(other)).returncode == 2 and xml.read_bytes() == INVOICE.encode())
        aside.unlink()
        out.unlink()
        code, seen, said = bill(INVOICE)
        pdf = out.read_bytes()
        check("its metadata", b"<fx:ConformanceLevel>EN 16931<" in pdf and b"<fx:DocumentFileName>factur-x.xml<" in pdf and b"<pdfaid:part>3<" in pdf and b"/AFRelationship/Alternative" in plain(pdf))
        (folder / "kept.pdf").write_bytes(pdf)
        claims.append(("3b", folder / "kept.pdf"))
        run("attachments", out, "-o", folder / "bill")
        check("the XML comes out as it went in", (folder / "bill" / "factur-x.xml").read_bytes() == INVOICE.encode())
        # a table so long that from-html would lay it out piece by piece, with the sums at its end
        # one of them has the number 1416, which is not the total
        rows = "".join(f"<tr><td>Teil {n} aus dem Lager, wie besprochen<td>Stück<td>{n}" for n in range(9000))
        for name, last, same in (("a long invoice", SHEET, True), ("a long invoice with another total", SHEET.replace("1.416,00", "1.461,00"), False)):
            code, seen, said = bill(INVOICE, last.replace("<tr><td>Netto", rows + "<tr><td>Netto"))
            run("attachments", out, "-o", folder / "long")
            check(name, code == (0 if same else 6) and (seen["differs"] == []) == same and (folder / "long" / "factur-x.xml").read_bytes() == INVOICE.encode(), (code, seen.get("differs"), said[-300:]))
            (folder / "long" / "factur-x.xml").unlink()
        ends = INVOICE.replace("\n", "\r\n")
        code, _, said = bill(ends)
        run("attachments", out, "-o", folder / "ends")
        check("and one with the line ends of Windows", code == 0 and (folder / "ends" / "factur-x.xml").read_bytes() == ends.encode() != INVOICE.encode(), said)
        check("it is known for an invoice", json.loads(run("attachments", out, "--json").stdout)["attachments"][0]["invoice"] == "EN 16931")
        for old, new, rules in BROKEN:
            assert INVOICE.count(old) >= 1, old
            code, seen, said = bill(INVOICE.replace(old, new, 1))
            check(f"broken: {sorted(rules)}", code == 6 and out.exists() and {b["rule"] for b in seen["broken"]} == rules and all(r in said for r in rules), (seen.get("broken"), said))
        for old, new, words in UNLIKE:
            assert old in SHEET
            code, seen, said = bill(INVOICE, SHEET.replace(old, new))
            check(f"unlike: {new}", code == 6 and len(seen["differs"]) == 1 and words in seen["differs"][0] and "do not agree" in said, (seen.get("differs"), said))
        for old, new in ALIKE:
            code, seen, said = bill(INVOICE, SHEET.replace(old, new))
            check(f"alike: {new}", code == 0 and seen["differs"] == [], (seen.get("differs"), said))
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", BASIC), SHEET, "--pdf-a", "3a")
        check("BASIC", code == 0 and seen["profile"] == "BASIC" and b"<pdfaid:conformance>A<" in out.read_bytes(), (seen, said))
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", MINIMUM))
        check("MINIMUM within Germany", code == 6 and {b["rule"] for b in seen["broken"]} == {"BR-HYBRID-DE-01"} and b"/AFRelationship/Data" in plain(out.read_bytes()), (seen, said))
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", XRECHNUNG))
        check("XRECHNUNG", code == 6 and {b["rule"] for b in seen["broken"]} == {"BR-DE-2", "PEPPOL-EN16931-R001", "PEPPOL-EN16931-R010", "PEPPOL-EN16931-R020"} and b"<fx:Version>3.0<" in out.read_bytes() and b"<fx:DocumentFileName>xrechnung.xml<" in out.read_bytes(), (seen, said))
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", "urn:cen.eu:en16931:2017#compliant#urn:example.org:trade"))
        check("rules of somebody else", code == 0 and seen["profile"] == "EN 16931" and "not known here" in said, (seen, said))
        for name, data, words in (
            ("no XML", "hello", "no XML"), ("cut off", INVOICE[:3000], "no XML"), ("another encoding", INVOICE.replace("UTF-8", "ISO-8859-1"), "encoding"), ("a DOCTYPE", INVOICE.replace("?>", "?><!DOCTYPE x>", 1), "DOCTYPE"),
            ("UBL", '<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>', "UBL"), ("some other XML", "<a/>", "Cross Industry Invoice"),
            ("no profile", INVOICE.replace("urn:cen.eu:en16931:2017", ""), "BT-24"), ("a profile of a draft", INVOICE.replace("urn:cen.eu:en16931:2017", "urn:cen.eu:en16931:2017:compliant:factur-x.eu:1p0:basic"), "'urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic'"), ("a profile that nobody knows", INVOICE.replace("urn:cen.eu:en16931:2017", "x\nerror: y"), "not known here"),
        ):
            code, seen, said = bill(data)
            check(f"no invoice: {name}", code == 4 and not out.exists() and words in said and "nothing was written" in said and said.count("\n") == 1, (code, said))
        code, seen, said = bill(INVOICE, SHEET, "--attach", folder / "one.csv", "--attach-relation", "supplement")
        check("an invoice with another file", code == 0 and plain(out.read_bytes()).count(b"/Type/Filespec") == 2, said)
        check("an output that is the invoice", run("from-html", "-", "-o", xml, "--invoice", xml, "--force", data=page("x")).returncode == 2 and xml.read_text("utf-8") == INVOICE)

        for name, old, new in NOT_XML:
            assert old in INVOICE, old
            code, seen, said = bill(INVOICE.replace(old, new, 1))
            check(f"XML that others refuse: {name}", code == 4 and not out.exists() and "nothing was written" in said, (code, said))

        code, seen, said = bill(INVOICE.replace("<r:SpecifiedTradeSettlementPaymentMeans>", '<r:InvoiceReferencedDocument><r:IssuerAssignedID>1</r:IssuerAssignedID><r:FormattedIssueDateTime><q:DateTimeString xmlns:q="urn:un:unece:uncefact:data:standard:QualifiedDataType:100" format="102">20260301</q:DateTimeString></r:FormattedIssueDateTime></r:InvoiceReferencedDocument><r:SpecifiedTradeSettlementPaymentMeans>', 1))
        check("the date of another invoice where it belongs", code == 0, said)

        # what the page says and what the XML says, more closely
        code, seen, said = bill(INVOICE, SHEET.replace("5. März 2026", "03/05/2026"))
        check("a date with the month first", code == 0 and seen["differs"] == [] and "the month first" in said, (code, said))
        for currency, sign in (("CAD", "$"), ("AUD", "A$"), ("BRL", "R$ ")):
            code, seen, said = bill(INVOICE.replace(">EUR<", f">{currency}<").replace('"EUR"', f'"{currency}"'), SHEET.replace("€", sign))
            check(f"{sign} for {currency}", code == 0, said)
        code, seen, said = bill(INVOICE, SHEET.replace("R-2026/0042", "x"))
        check("the number as it is", "'R-2026/0042'" in said, said)
        paid = INVOICE.replace("<r:TotalPrepaidAmount>16.00", "<r:TotalPrepaidAmount>1416.00").replace("<r:DuePayableAmount>1400.00", "<r:DuePayableAmount>0.00")
        code, seen, said = bill(paid)
        # the page may be settled or the XML wrong: nobody can tell, so it is a note and stops nobody
        note = "note: the page or the invoice can mean something else: the XML says that nothing is left to pay, and the page shows 1416.00 and no 0.00: see that both are meant"
        check("nothing to pay, and the page wants money", code == 0 and seen["differs"] == [] and note in said and "warning" not in said, (code, said))
        for words in SETTLED:
            code, seen, said = bill(paid, SHEET.replace("<tr><td>Zu zahlen<td><td>1.400,00 €", "").replace("</table>", f"</table><p>{words}"))
            check(f"settled: {words}", code == 0 and seen["differs"] == [] and (note in said) == ("0,00" not in words) and "warning" not in said, (code, said))
        code, seen, said = bill(paid, SHEET.replace("1.416,00", "1.461,00"))
        check("settled, with another total", code == 6 and len(seen["differs"]) == 1 and "total with tax is 1416.00" in seen["differs"][0] and "the page shows no 0.00" in said, (code, said))
        code, seen, said = bill(FREE, "<h1>Rechnung R-2026/0042</h1><p>5. März 2026<p>Tee 7 % 100,00 €, Arbeit 19 % 1.200,00 €, Rabatt -1.300,00 €<p>Diese Rechnung ist für Sie kostenlos.")
        check("nothing at all to pay", code == 0 and seen["differs"] == [] and "nothing is left to pay, and the page shows no 0.00" in said, (code, seen, said))
        code, seen, said = bill(paid, SHEET.replace("5. März 2026", "03/05/2026"))
        check("two notes", code == 0 and note in said and "the month first" in said, said)
        code, seen, said = bill(INVOICE.replace("<r:BasisAmount>1100.00", "<r:BasisAmount>1105.00"))
        check("the amount under a rate", code == 6 and "BR-S-08" in said and "make 1100.00" in said, said)
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended").replace("<r:LineTotalAmount>1300.00", "<r:LineTotalAmount>9300.00"))
        check("EXTENDED: that sums are not looked at", code == 0 and "sums" in said and "not looked at" in said, said)
        code, seen, said = bill(INVOICE.replace("urn:cen.eu:en16931:2017", XRECHNUNG.replace("3.0", "9.9")))
        check("an XRechnung that nobody knows", code == 6 and "BR-DE-21" in said, said)
        (folder / "foot.html").write_text("<p style='font-size:9px'>R-2026/0042", "utf-8")
        code, seen, said = bill(INVOICE, SHEET.replace("R-2026/0042", ""), "--footer", folder / "foot.html")
        check("the number in the footer", code == 0, said)
        claims.append(("3b", out.rename(folder / "foot.pdf")))
        code, seen, said = bill(INVOICE, SHEET.replace("216,00", "261,00") + "".join(f"<img alt='' src=lost{i}.png>" for i in range(300)))
        check("the invoice before all else", code == 6 and "the tax is 216.00" in said.split("\n")[0] and "is not listed" in said, said[:300])

        # texts for readers: the length counts as they are written into the file
        for name, body, good in (("alt", "<img alt='{}' src='" + picture(3, 2) + "'>", 16382), ("aria-label", "<p>x <a href='https://e.org/' aria-label='{}'>y</a>", 16382)):
            for count in (good, good + 1):
                done = run("from-html", "-", "-o", folder / f"{name}-{count}.pdf", "--pdf-a", "2a", data=page(body.format("ä" * count)))
                check(f"{name} of {count}", done.returncode == (0 if count == good else 4) and (count == good or "longer than PDF/A allows" in done.stderr.decode()), done.stderr.decode())
            claims.append(("2a", folder / f"{name}-{good}.pdf"))

        # rights of a font
        font = (ROOT / "tests" / "fonts" / "axis.ttf").read_bytes()
        table = next(12 + 16 * i for i in range(struct.unpack(">H", font[4:6])[0]) if font[12 + 16 * i:16 + 16 * i] == b"OS/2")
        rights = struct.unpack(">L", font[table + 8:table + 12])[0] + 8
        for value, words in ((0, ""), (4, ""), (2, "must not be put into files"), (0x100, "must not hold a part"), (0x200, "only pictures")):
            made = font[:rights] + struct.pack(">H", value) + font[rights + 2:]
            face = f"<style>@font-face{{font-family:F;src:url(data:font/ttf;base64,{base64.b64encode(made).decode()})}}p{{font-family:F}}</style>"
            for kind in ("3b", ""):
                done = run("from-html", "-", "-o", folder / "font.pdf", "--force", *(("--pdf-a", kind) if kind else ()), data=page("<p>Hello", head=face))
                check(f"a font with the rights {value:#x} {kind}", done.returncode == (4 if words and kind else 0) and words in done.stderr.decode() if kind else done.returncode == 0, done.stderr.decode())

        # names in order, whatever has to be escaped in them
        (folder / "b").write_bytes(b"b")
        names = ["Anhang 2", "Anhang", "Anhang (1)", "Anhang\u00e9", "Anhang)"]
        run("from-html", "-", "-o", folder / "order.pdf", "--pdf-a", "3b", *(w for n in names for w in ("--attach", folder / "b", "--attach-name", n)), data=page("x"))
        pdf = plain((folder / "order.pdf").read_bytes())
        found = [re.sub(rb"\\(.)", rb"\1", n) for n in re.findall(rb"\(((?:\\.|[^\\()])*)\)\s*\d+ 0 R", pdf[pdf.index(b"/EmbeddedFiles"):], re.S)]
        check("names of files in order", len(found) == 5 and found == sorted(found), found)
        claims.append(("3b", folder / "order.pdf"))

        # files that are named and not there, and more than anybody lists
        def hand(name: str, listed: bytes) -> pathlib.Path:
            parts = [b"<</Type/Catalog/Pages 2 0 R/Names<</EmbeddedFiles<</Names[" + listed + b"]>>>>>>", b"<</Type/Pages/Count 1/Kids[3 0 R]>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>", b"<</Length 1>>stream\nx\nendstream"]
            path = folder / name
            path.write_bytes(b"%PDF-1.7\n" + b"".join(b"%d 0 obj\n%s\nendobj\n" % (i + 1, p) for i, p in enumerate(parts)) + b"trailer<</Root 1 0 R/Size 5>>")
            return path

        done = run("attachments", hand("lost.pdf", b"(a)<</F(lost.xml)/EF<</F 9 0 R>>>>(b)<</F(good.txt)/EF<</F 4 0 R>>>>"), "--json")
        check("a file that is lost", done.returncode == 6 and b"lost.xml" in done.stderr and [(x["name"], x["whole"]) for x in json.loads(done.stdout)["attachments"]] == [("lost.xml", False), ("good.txt", True)], done)
        done = run("attachments", hand("many.pdf", b"(a)<</F(a)/EF<<>>>>" * 100_001))
        check("more files than are listed", done.returncode == 6 and b"more than 100000 files" in done.stderr, done.stderr[-300:])

        # other commands: what stays true stays, and what is known to be false goes
        def said_of(name: str, *words: object) -> "tuple[bytes, str]":
            done = run(*words, "-o", folder / name)
            return (plain((folder / name).read_bytes()) if (folder / name).exists() else b""), done.stderr.decode()

        second = "<div style='break-before:page'>2</div>"
        bill(INVOICE, SHEET + second)
        out.rename(folder / "first.pdf")
        bill(INVOICE.replace("0042", "0043"), SHEET.replace("0042", "0043"))
        out.rename(folder / "other.pdf")
        for kind in ("2b", "3a"):
            run("from-html", "-", "-o", folder / f"two-{kind}.pdf", "--pdf-a", kind, *(("--pdf-ua",) if kind == "3a" else ()), data=page("<h1>1</h1>" + second))
        pdf, said = said_of("merged.pdf", "merge", folder / "first.pdf", folder / "other.pdf")
        check("two invoices in one", re.search(rb"/AF\s*\[\s*\d+ 0 R\s+\d+ 0 R\s*\]", pdf) and b"<pdfaid:part>3<" in pdf and b"<fx:" not in pdf and "one electronic invoice" in said, (said, pdf[-900:]))
        pdf, said = said_of("annex.pdf", "merge", folder / "first.pdf", folder / "two-2b.pdf")
        check("an invoice and more pages", b"/AF" in pdf and b"<fx:DocumentFileName>factur-x.xml<" in pdf and b"<pdfaid:part>3<" in pdf and "claim" not in said, said)
        check("no advice where the invoice is first", "put the invoice first" not in said, said)
        pdf, said = said_of("cover.pdf", "merge", folder / "two-3a.pdf", folder / "first.pdf")
        check("an invoice behind a cover", b"factur-x.xml" in pdf and "put the invoice first" in said, said)
        said_of("plain.pdf", "from-html", ROOT / "tests" / "html" / "exam-paper.html")
        pdf, said = said_of("cover2.pdf", "merge", folder / "plain.pdf", folder / "first.pdf")
        check("an invoice behind a cover that claims nothing", "put the invoice first" in said, said)
        # the older kind names its properties in another way
        for name in ("first", "other"):
            (folder / f"zf-{name}.pdf").write_bytes((folder / f"{name}.pdf").read_bytes().replace(b"fx:", b"zf:"))
        pdf, said = said_of("zf.pdf", "merge", folder / "zf-first.pdf", folder / "zf-other.pdf")
        check("two of ZUGFeRD 1", b"<zf:" not in pdf and "one electronic invoice" in said, said)
        pdf, said = said_of("dropped.pdf", "pages", folder / "first.pdf", "--drop", "2")
        check("an invoice without its last page", b"/AF" in pdf and b"<fx:DocumentFileName>factur-x.xml<" in pdf and "claim" not in said, said)
        pdf, said = said_of("second.pdf", "merge", folder / "two-2b.pdf", folder / "first.pdf")
        check("a PDF/A-2 that gets files", b"/AF" in pdf and b"<pdfaid:" not in pdf and "claimed PDF/A" in said, said)
        pdf, said = said_of("loose.pdf", "merge", folder / "first.pdf", hand("loose-in.pdf", b"(b)<</F(good.txt)/EF<</F 4 0 R>>>>"))
        check("a file inside that belongs to nothing", b"/AF" in pdf and b"<pdfaid:" not in pdf and b"<fx:DocumentFileName>" in pdf and "claimed PDF/A" in said, said)
        pdf, said = said_of("part.pdf", "pages", folder / "two-3a.pdf", "--keep", "1")
        check("a page of a tagged PDF/A", b"<pdfaid:conformance>U<" in pdf and b"<pdfuaid:" not in pdf and "PDF/A-3a" in said and "PDF/A-3u now" in said and "claimed PDF/UA" in said, said)
        done = run("split", folder / "first.pdf", "-o", folder / "parts")
        parts = sorted((folder / "parts").glob("*.pdf"))
        check("an invoice in parts", len(parts) == 2 and all(b"<fx:" not in plain(p.read_bytes()) and b"<pdfaid:part>3<" in plain(p.read_bytes()) for p in parts) and b"one electronic invoice" in done.stderr, done.stderr)
        claims += [("3b", folder / n) for n in ("merged.pdf", "annex.pdf", "dropped.pdf", "zf.pdf")] + [("3b", folder / "cover.pdf")] + [("3u", folder / "part.pdf")] + [("3b", p) for p in parts]

        # pictures under a filter get colours with names of their own, and shadows are masks
        body = "".join(f"<p style='filter:{f}'><img alt=x src='{picture(n, 2 if n == 3 else 0)}'> word" for n in (3, 1) for f in ("grayscale(1)", "invert(1) sepia(.5)", "drop-shadow(1px 2px 2px #0008)"))
        for kind in ("2b", "3a"):
            done = run("from-html", "-", "-o", folder / f"filters-{kind}.pdf", "--pdf-a", kind, data=page("<h1>1</h1>" + body))
            pdf = plain((folder / f"filters-{kind}.pdf").read_bytes()) if done.returncode == 0 else b""
            check(f"filters in PDF/A-{kind}", pdf.count(b"/DeviceN[") == 4 == pdf.count(b"/Colorants<<") and b"/SMask" in pdf, (done.returncode, done.stderr, pdf.count(b"/DeviceN[")))
            claims.append((kind, folder / f"filters-{kind}.pdf"))

        # a shadow is no content, soft or hard, of a box or of letters, in one thing or in another one
        for name, body in (("card", "<div style='background:#fff;filter:drop-shadow(0 2px 3px #000)'><p>card</p></div>"), ("letters", "<p style='filter:drop-shadow(1px 1px red) drop-shadow(0 0 4px #000)'>words <b style='filter:drop-shadow(0 0 2px red)'>more</b>"),
                           ("faded", "<div style='opacity:.5;filter:drop-shadow(1px 1px 2px red)'><p>half</div>"), ("inline", "<p>a <a href='https://e.org/' style='filter:invert(1)'>link</a>"),
                           # a picture of words that can be read, with these over it, and pictures of some that cannot
                           ("outlined", OUTLINE + f"<div style='filter:url(#o)'><h2>two</h2><p>words <a href='https://e.org/'>link</a><ul><li>item</ul><table border=1><tr><th>a<th>b<tr><td>1<td>2</table><img alt=c src='{picture(3, 2)}'></div>"),
                           ("blurred", "<h2 style='filter:blur(3px)'>two <a href='https://e.org/'>link</a></h2><p>a <span style='filter:blur(2px)'>b</span> c<ul style='filter:blur(2px)'><li>d</ul><ul><li>e<li style='filter:blur(2px)'>f</ul><table border=1><tr><th>a<th style='filter:blur(2px)'>b<tr style='filter:blur(2px)'><td>1<td>2</table><svg width=90 height=30><text y=20 style='filter:blur(2px)'>g</text></svg>"),
                           ("grey", OUTLINE + "<p style='filter:url(#g)'>words</p>")):
            done = run("from-html", "-", "-o", folder / f"shadow-{name}.pdf", "--pdf-ua", data=page("<h1>1</h1>" + body))
            check(f"PDF/UA with filters: {name}", done.returncode == 0, done.stderr)
            claims.append(("ua1", folder / f"shadow-{name}.pdf"))

        if a.verapdf:
            for kind in sorted({k for k, _ in claims}):
                files = [str(f) for k, f in claims if k == kind]
                done = subprocess.run([a.verapdf, "--flavour", kind, "--format", "text", *files], capture_output=True, text=True)
                for line in done.stdout.splitlines():
                    check(f"veraPDF {kind}", line.startswith("PASS"), line)
                check(f"veraPDF {kind}: all files", done.stdout.count("PASS") == len(files), done.stdout + done.stderr)

    print(f"{COUNT - len(FAILED)} of {COUNT} passed")
    sys.exit(1 if FAILED else 0)


main()
