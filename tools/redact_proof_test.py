#!/usr/bin/env python3
"""Does the proof of `redact` see a text wherever it stands? Puts one into finished files at random and asks it.

    blood build pdfblood.probes.main -o build/probes
    python3 -I tools/redact_proof_test.py build/probes [--cases 3000] [--seed 1] [--jobs 4] [--keep DIR]

A case takes a redacted file apart into its objects and puts a name or a number into one of them, or between them: as a value under
a key that the standard has or one that nobody knows, as the key itself, into a list, a stream, a new object that nothing leads to,
the trailer, a remark. It is written in one of the ways in which programs write text. Then the file is put together again, some of
it packed into object streams. The proof has to find it, or to refuse the file. Untouched files have to pass.

With --redact BINARY the same files are given to `redact` with the text to remove: what it writes is searched here, by other means."""

import argparse
import base64
import collections
import concurrent.futures
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made  # noqa: E402
from pdf_reader import Pdf, Ref  # noqa: E402

VALUES = ["Jane Roe", "123-45-6789", "Quintessa Marlowe", "4417 1234 5678 9113", "Núñez Ibarra", "jane.roe@example.com", "(212) 555-0147"]
KEYS = ["Title", "Contents", "V", "BaseFont", "FontName", "FontFamily", "Name", "Producer", "Registry", "Type", "Subtype", "Differences", "Encoding", "ID", "Lang", "Private", "Xyzzy", "PieceInfo", "Alt", "T", "TU", "DA", "OCGs", "P", "Metadata", "Nums", "Widths", "MCID", "Filter2", "F", "a.b", "MarkInfo"]




def text_form(v, rng):
    """One of the ways to write a value as an object of PDF."""
    plain = v.encode("latin1")
    digits = "".join(c for c in v if c.isdigit())
    lit = lambda b: b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"
    ways = {
        "string": lambda: lit(plain), "hex string": lambda: b"<" + plain.hex().encode() + b">", "HEX string": lambda: b"< " + " ".join(f"{b:02X}" for b in plain).encode() + b" >",
        "octal": lambda: b"(" + b"".join(b"\\%03o" % b for b in plain) + b")", "broken line": lambda: lit(plain[:3])[:-1] + b"\\\n" + lit(plain[3:])[1:],
        "UTF-16BE": lambda: b"<" + (b"\xfe\xff" + v.encode("utf-16-be")).hex().encode() + b">", "UTF-16LE": lambda: b"<" + (b"\xff\xfe" + v.encode("utf-16-le")).hex().encode() + b">",
        "UTF-8": lambda: b"<" + (b"\xef\xbb\xbf" + v.encode()).hex().encode() + b">", "backwards": lambda: lit(plain[::-1]), "figures": lambda: lit(plain.hex().encode()),
        "base 64": lambda: lit(base64.b64encode(b"x" * rng.randrange(3) + v.encode() + b"y" * rng.randrange(3))), "address": lambda: lit(b"http://x.org/?q=" + v.replace(" ", "%20").encode()),
        "capitals": lambda: lit(v.upper().encode("latin1")), "in a sentence": lambda: lit(b"Seen by " + plain + b", and gone."), "odd blanks": lambda: lit(plain.replace(b" ", b" \xa0 ")),
        "name": lambda: b"/" + b"".join(bytes([b]) if chr(b).isalnum() and b < 128 else b"#%02x" % b for b in plain), "escaped name": lambda: b"/" + b"".join(b"#%02X" % b for b in plain),
        "joined name": lambda: b"/ABCDEF+" + b"".join(b"" if not chr(b).isalnum() else bytes([b]) if b < 128 else b"#%02x" % b for b in plain) + b"-Bold",
        "far in": lambda: lit(b"Lorem ipsum dolor. " * 400 + plain),
    }
    if not any(c.isalpha() for c in v):
        ways["number"] = lambda: digits.encode()
        ways["groups"] = lambda: b"[" + b" ".join(str(int(g)).encode() for g in "".join(c if c.isdigit() else " " for c in v).split()) + b"]"
        ways["groups of strings"] = lambda: b"[" + b" ".join(b"(" + g.encode() + b")" for g in "".join(c if c.isdigit() else " " for c in v).split()) + b"]"
    way = rng.choice(list(ways))
    body = ways[way]()
    for _ in range(rng.choice((0, 0, 1, 2, 5))):
        body = rng.choice((b"[0 " + body + b" null]", b"<</Zz " + body + b">>", b"[" + body + b"]"))
    return way, body


def dump(value):
    if isinstance(value, bytes) and not hasattr(value, "data"):
        return b"<" + value.hex().encode() + b">"
    if isinstance(value, Raw):
        return value.body
    if isinstance(value, bool):
        return b"true" if value else b"false"
    if value is None:
        return b"null"
    if isinstance(value, Ref):
        return b"%d 0 R" % value
    if isinstance(value, (int, float)):
        return f"{value:.5f}".rstrip("0").rstrip(".").encode() if isinstance(value, float) else str(value).encode()
    if isinstance(value, str):
        return b"/" + "".join(c if c.isalnum() or c in "+-._" else "".join(f"#{b:02x}" for b in c.encode("latin1", "replace")) for c in value).encode("latin1", "replace")
    if isinstance(value, list):
        return b"[" + b" ".join(dump(v) for v in value) + b"]"
    return b"<<" + b"".join((k.body if isinstance(k, Raw) else dump(k)) + b" " + dump(v) for k, v in value.items()) + b">>"


class Raw:
    """A value or key as it is written."""

    def __init__(self, body):
        self.body = body


def containers(value, out):
    if isinstance(value, dict):
        out.append(value)
        for v in value.values():
            containers(v, out)
    elif isinstance(value, list):
        out.append(value)
        for v in value:
            containers(v, out)
    return out


def put_into(data, v, way_body, rng):
    """A value inside the data of a stream."""
    written = sum(32 <= b < 127 or b in (9, 10, 13) for b in data[:2000]) >= 0.9 * min(len(data), 2000)
    if not written:
        at = rng.randrange(len(data) + 1)
        raw = rng.choice((v.encode("latin1"), v.encode("utf-16-be"), b" made for " + v.encode("latin1") + b" "))
        return "bytes", data[:at] + raw + data[at:]
    lines = data.split(b"\n")
    at = rng.randrange(len(lines) + 1)
    way, body = way_body
    plain = v.encode("latin1")
    shown = body if body[:1] in b"([<" and body[:2] != b"<<" else b"(" + plain.replace(b"(", b"\\(").replace(b")", b"\\)") + b")"
    new = rng.choice((b"% " + plain, shown + b" pop", b"/Tag " + b"<</Q " + body + b">> BDC EMC", b"/" + plain.replace(b" ", b"").replace(b"(", b"").replace(b")", b"") + b" gs"))
    return "text", b"\n".join(lines[:at] + [new] + lines[at:])


def case(pdf, source, rng):
    """A changed file, and what was done to it."""
    v = rng.choice(VALUES)
    way, body = text_form(v, rng)
    objects = {}
    for num in pdf.where:
        value = pdf[Ref(num)]
        if hasattr(value, "data"):
            kind = value.get("Type")
            if kind in ("ObjStm", "XRef"):
                continue
            encoded = value.get("Filter") not in (None, "FlateDecode")
            objects[num] = ({k: x for k, x in value.items() if k not in ("Length", "Filter", "DecodeParms") or encoded and k != "Length"}, value.raw if encoded and hasattr(value, "raw") else value.data(), encoded)
        else:
            objects[num] = (value, None, False)
    trailer, before, after, between = {"Root": pdf.trailer["Root"]}, b"", b"", b""
    where = rng.choice(["key", "key", "value", "value", "value", "value", "list", "stream", "stream", "stream", "new object", "new stream", "trailer", "remark", "behind"])
    num = rng.choice(list(objects))
    if where in ("key", "value", "list"):
        spots = [c for n in objects for c in containers(objects[n][0], [])]
        spots = [c for c in spots if isinstance(c, list) == (where == "list")] or [c for c in spots if isinstance(c, dict)]
        spot = rng.choice(spots)
        if isinstance(spot, list):
            spot.insert(rng.randrange(len(spot) + 1), Raw(body))
        elif where == "key":
            way = "name"
            spot[Raw(b"/" + b"".join(b"#%02x" % b if not chr(b).isalnum() or b > 127 else bytes([b]) for b in v.encode("latin1")))] = rng.choice((None, 1, "Yes"))
        else:
            key = rng.choice(KEYS)
            spot[Raw(b"/" + key.encode())] = Raw(body)
            where += " " + key
    elif where == "stream":
        num = rng.choice([n for n in objects if objects[n][1] is not None and not objects[n][2]])
        kind, data = put_into(objects[num][1], v, (way, body), rng)
        way = kind if kind == "bytes" else way
        objects[num] = (objects[num][0], data, False)
    elif where == "new object":
        objects[max(objects) + 1] = (Raw(rng.choice((body, b"<</Type/Unheard " + b"/Of " + body + b">>"))), None, False)
    elif where == "new stream":
        way, data = rng.choice((("text", v.encode()), ("json", b'{"who": "' + v.encode() + b'"}'), ("bytes", bytes(rng.randrange(256) for _ in range(400)) + v.encode("latin1") + bytes(400)), ("packed twice", None)))
        if data is None:
            objects[max(objects) + 1] = ({"Kind": "Unheard", "Filter": ["FlateDecode", "FlateDecode"]}, zlib.compress(zlib.compress(v.encode())), True)
        else:
            objects[max(objects) + 1] = ({"Kind": "Unheard"}, data, False)
    elif where == "trailer":
        trailer[rng.choice(KEYS)] = Raw(body)
    elif where == "remark":
        way, between = "remark", b"% " + v.encode("latin1") + b"\n"
    else:
        way, after = "remark", rng.choice((b"\n% " + v.encode("latin1"), b"\n" + v.encode("latin1") + b"\n"))
    return v, where, way, assemble(objects, trailer, between, after, rng)


def assemble(objects, trailer, between, after, rng):
    out, places, packed = bytearray(b"%PDF-1.7\n"), {}, {}
    plain = [n for n, (value, data, _) in objects.items() if data is None]
    if rng.random() < 0.6 and plain:
        number = max(objects) + 1
        inside = rng.sample(plain, rng.randrange(1, len(plain) + 1))
        head, body = b"", b""
        for k, n in enumerate(inside):
            head += b"%d %d " % (n, len(body))
            body += dump(objects[n][0]) + b"\n"
            packed[n] = (number, k)
        data = zlib.compress(head + body)
        objects = {n: o for n, o in objects.items() if n not in packed}
        objects[number] = ({"Type": "ObjStm", "N": len(inside), "First": len(head), "Filter": "FlateDecode"}, data, True)
    turn = rng.randrange(len(objects))
    for k, (n, (value, data, encoded)) in enumerate(objects.items()):
        if k == turn:
            out += between
        places[n] = len(out)
        if data is None:
            out += b"%d 0 obj\n" % n + dump(value) + b"\nendobj\n"
            continue
        value = dict(value)
        if not encoded and rng.random() < 0.7:
            data, value["Filter"] = zlib.compress(data), "FlateDecode"
        value["Length"] = len(data)
        out += b"%d 0 obj\n" % n + dump(value) + b"\nstream\n" + data + b"\nendstream\nendobj\n"
    size = max([*places, *packed]) + 2
    places[size - 1] = start = len(out)
    rows = b"".join((b"\1" + places[n].to_bytes(4, "big") + b"\0\0") if n in places else (b"\2" + packed[n][0].to_bytes(4, "big") + packed[n][1].to_bytes(2, "big")) if n in packed else b"\0" * 7 for n in range(size))
    data = zlib.compress(rows)
    out += b"%d 0 obj\n" % (size - 1) + dump({"Type": "XRef", "Size": size, "W": [1, 4, 2], "Filter": "FlateDecode", "Length": len(data), **trailer}) + b"\nstream\n" + data + b"\nendstream\nendobj\n"
    return bytes(out) + b"startxref\n%d\n%%%%EOF\n" % start + after


def redacted(binary, job):
    """Lets `redact` take the text out of a changed file; what is left of it in the new one, or what went wrong."""
    f, source, v, where, way = job
    out = f.with_suffix(".out")
    r = subprocess.run([binary, "redact", f, "--text-file", "-", "-o", out, "--force"], input=v.encode(), capture_output=True, timeout=60)
    if r.returncode not in (0, 6):
        return "refused" if r.returncode == 4 and not out.exists() else f"status {r.returncode}: {r.stderr[-200:]}"
    data = made.bytes_of(out.name)
    small = v.lower()
    letters = "".join(c for c in small if c.isalnum())
    ways = {small, letters, small.replace(" ", "%20"), small.replace(" ", "_")}
    for t in list(ways):
        for raw in (t.encode("latin1"), t.encode(), t.encode("utf-16-be"), t.encode("utf-16-le")):
            for one in (raw, raw[::-1], raw.hex().encode(), raw[::-1].hex().encode()):
                if one in data:
                    return f"left as {one[:40]!r}"
    if base64.b64encode(v.encode())[:-4].lower() in data:
        return "left in base 64"
    return "found"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("probe")
    p.add_argument("--cases", type=int, default=3000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--keep")
    p.add_argument("--redact", metavar="BINARY")
    o = p.parse_args()
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-proof-"))
    made.WORK = folder
    sources = []
    for name, build in made.DOCUMENTS.items():
        build(*made.A).write(f"{name}.pdf")
        r = made.run("redact", f"{name}.pdf", "--text", made.A[0], "--text", made.A[1], "-o", f"{name}.out.pdf")
        assert r.returncode == 0, r.stderr
        sources.append(folder / f"{name}.out.pdf")
    (folder / "texts").write_text("\n".join(VALUES))
    probe = str(pathlib.Path(o.probe).resolve())
    ask = lambda files: subprocess.run([probe, "proof", folder / "texts", *files], capture_output=True, timeout=300).stdout.decode().split("\n")
    rng = random.Random(o.seed)
    pdfs = [Pdf(s.read_bytes()) for s in sources]
    bad = [f"untouched {s.name}: {a}" for s, a in zip(sources, ask(sources)) if a != "nothing"]
    # a file that the proof has to scan on the way is none that it can speak for: other programs read something else
    for moved in (99, 4, 6, 8, 12, 13):
        made.scanned_file("nothing", "", moved)
        said = ask([folder / "late.pdf"])[0]
        if said != "nothing" if moved == 99 else not said.startswith("refused: "):
            bad.append(f"object {moved} at a wrong place: {said}")
    work, answers = [], []
    for i in range(o.cases):
        k = rng.randrange(len(pdfs))
        v, where, way, data = case(Pdf(sources[k].read_bytes()), sources[k], rng)
        f = folder / f"{i}.pdf"
        f.write_bytes(data)
        work.append((f, sources[k].name, v, where, way))
    parts = [work[i:i + 100] for i in range(0, len(work), 100)]
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        if o.redact:
            binary = str(pathlib.Path(o.redact).resolve())
            answers = list(zip(work, pool.map(lambda job: redacted(binary, job), work)))
        else:
            for part, said in zip(parts, pool.map(lambda part: ask([w[0] for w in part]), parts)):
                answers += list(zip(part, said + ["no answer"] * (len(part) - len(said))))
    counts, ways = collections.Counter(), collections.defaultdict(collections.Counter)
    for (f, source, v, where, way), said in answers:
        kind = said.split(":")[0] or "no answer"
        counts[kind] += 1
        ways[way][kind] += 1
        if kind not in ("found", "refused"):
            bad.append(f"{f.stem} {source}: {v!r} as {way}, {where}: {said}")
            if o.keep:
                pathlib.Path(o.keep).mkdir(parents=True, exist_ok=True)
                shutil.copy(f, o.keep)
    shutil.rmtree(folder, ignore_errors=True)
    for line in bad[:40]:
        print(line)
    print(f"{'redact' if o.redact else 'proof'}: {o.cases} files with a text put in: {dict(counts)}; {len(bad)} in trouble")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
