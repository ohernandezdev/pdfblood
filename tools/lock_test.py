#!/usr/bin/env python3
"""End-to-end tests of encrypt and decrypt. What encrypt writes is opened here by the standard alone (ISO 32000-2, §7.6),
with a decryption written for this test, and files locked by six other programs (tests/locked) are opened. Run from the root of
the repository after building ./pdfblood; words choose groups, such as `prompt refused`."""

import ctypes
import ctypes.util
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import struct
import subprocess
import sys
import time
import unicodedata
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from groups import NotHere, main  # noqa: E402
from pdf_reader import Name, Parser, Pdf, Ref  # noqa: E402
from processes import BIN, MADE, ROOT, WINDOWS, named_check, second_process  # noqa: E402

WORK = MADE / "lock"
LOCKED = ROOT / "tests" / "locked"
WORD = "una clave ñ larga"
STRONG = "correct horse battery staple"
failures = []
checks = 0
LONG = ()


def check(name, good, why=""):
    global checks
    checks += 1
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {why}")


def run(*args, stdin=b"", **env):
    r = subprocess.run([BIN, *map(str, args)], capture_output=True, cwd=WORK, input=stdin, timeout=60,
                       env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | env)
    for secret in (WORD, STRONG, "the owner of it"):
        said = r.stdout + r.stderr if "-" not in args else r.stderr
        check(f"no password in what {args[0]} says", secret.encode() not in said, said)
    return r


# ---- AES by FIPS 197, as plainly as it goes. OpenSSL does the work where there is one; this says whether it does it right ----

def times(a, b):
    out = 0
    while b:
        out ^= a if b & 1 else 0
        a = a << 1 ^ (0x11B if a & 0x80 else 0)
        b >>= 1
    return out


def make_box():
    box = []
    for v in range(256):
        inverse = next((x for x in range(256) if times(v, x) == 1), 0)
        out = 0x63
        for turn in range(5):
            out ^= (inverse << turn | inverse >> 8 - turn) & 255
        box.append(out)
    return box


BOX = make_box()
BACK = [BOX.index(v) for v in range(256)]
TIMES = {m: [times(v, m) for v in range(256)] for m in (2, 3, 9, 11, 13, 14)}


def spread(key):
    n, words = len(key) // 4, [list(key[i:i + 4]) for i in range(0, len(key), 4)]
    constant = 1
    for i in range(n, 4 * (n + 7)):
        w = words[-1]
        if i % n == 0:
            w = [BOX[b] for b in w[1:] + w[:1]]
            w[0] ^= constant
            constant = times(constant, 2)
        elif n > 6 and i % n == 4:
            w = [BOX[b] for b in w]
        words.append([a ^ b for a, b in zip(words[i - n], w)])
    return [sum(words[i:i + 4], []) for i in range(0, len(words), 4)]


def opened_block(keys, block):
    s = [a ^ b for a, b in zip(block, keys[-1])]
    for k in reversed(keys[:-1]):
        s = [BACK[s[(i - 4 * (i % 4)) % 16]] for i in range(16)]
        s = [a ^ b for a, b in zip(s, k)]
        if k is not keys[0]:
            s = [TIMES[14][s[i]] ^ TIMES[11][s[i // 4 * 4 + (i + 1) % 4]] ^ TIMES[13][s[i // 4 * 4 + (i + 2) % 4]] ^ TIMES[9][s[i // 4 * 4 + (i + 3) % 4]] for i in range(16)]
    return bytes(s)


# all four bytes that one byte of a column adds to the next round, for each place in the column
MIXED = [[int.from_bytes(bytes([[TIMES[2][v], v, v, TIMES[3][v]], [TIMES[3][v], TIMES[2][v], v, v], [v, TIMES[3][v], TIMES[2][v], v], [v, v, TIMES[3][v], TIMES[2][v]]][r]), "big") for v in BOX] for r in range(4)]


def closed_block(keys, block):
    """`keys` are numbers of 32 bits here, and `block` is four of them."""
    m0, m1, m2, m3 = MIXED
    a, b, c, d = (x ^ y for x, y in zip(block, keys[0]))
    for k0, k1, k2, k3 in keys[1:-1]:
        a, b, c, d = (m0[a >> 24] ^ m1[b >> 16 & 255] ^ m2[c >> 8 & 255] ^ m3[d & 255] ^ k0, m0[b >> 24] ^ m1[c >> 16 & 255] ^ m2[d >> 8 & 255] ^ m3[a & 255] ^ k1,
                      m0[c >> 24] ^ m1[d >> 16 & 255] ^ m2[a >> 8 & 255] ^ m3[b & 255] ^ k2, m0[d >> 24] ^ m1[a >> 16 & 255] ^ m2[b >> 8 & 255] ^ m3[c & 255] ^ k3)
    s = (a, b, c, d)
    return tuple((BOX[s[i] >> 24] << 24 | BOX[s[(i + 1) % 4] >> 16 & 255] << 16 | BOX[s[(i + 2) % 4] >> 8 & 255] << 8 | BOX[s[(i + 3) % 4] & 255]) ^ keys[-1][i] for i in range(4))


def plainly_opened(key, start, data):
    keys, out = spread(key), b""
    for i in range(0, len(data), 16):
        out += bytes(a ^ b for a, b in zip(opened_block(keys, data[i:i + 16]), start))
        start = data[i:i + 16]
    return out


def plainly_closed(key, start, data):
    keys, out = [struct.unpack(">4I", bytes(k)) for k in spread(key)], []
    last = struct.unpack(">4I", start)
    for block in struct.iter_unpack(">4I", data):
        last = closed_block(keys, tuple(a ^ b for a, b in zip(block, last)))
        out += last
    return struct.pack(f">{len(out)}I", *out)


def openssl():
    """The library that Python's own hashes come from, or nothing. That of macOS ends a program that loads it."""
    if sys.platform == "darwin":
        return None
    names = [str(p) for p in pathlib.Path(sys.base_prefix, "DLLs").glob("libcrypto-*.dll")] if WINDOWS else ["libcrypto.so.3", ctypes.util.find_library("crypto")]
    for name in filter(None, names):
        try:
            lib = ctypes.CDLL(name)
            for made in ("EVP_CIPHER_CTX_new", "EVP_aes_128_cbc", "EVP_aes_256_cbc"):
                getattr(lib, made).restype = ctypes.c_void_p
            lib.EVP_CipherInit_ex.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_char_p] * 2 + [ctypes.c_int]
            lib.EVP_CIPHER_CTX_set_padding.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.EVP_CipherUpdate.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
            lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
            return lib
        except (OSError, AttributeError):
            continue
    return None


LIBRARY = openssl()


def chain(key, start, data, close):
    if not LIBRARY or len(key) not in (16, 32):
        return (plainly_closed if close else plainly_opened)(key, start, data)
    assert len(start) == 16 and len(data) % 16 == 0
    context, out, done = LIBRARY.EVP_CIPHER_CTX_new(), ctypes.create_string_buffer(len(data) + 16), ctypes.c_int()
    kind = LIBRARY.EVP_aes_128_cbc() if len(key) == 16 else LIBRARY.EVP_aes_256_cbc()
    good = LIBRARY.EVP_CipherInit_ex(context, kind, None, bytes(key), bytes(start), close) and LIBRARY.EVP_CIPHER_CTX_set_padding(context, 0) \
        and LIBRARY.EVP_CipherUpdate(context, out, ctypes.byref(done), bytes(data), len(data))
    LIBRARY.EVP_CIPHER_CTX_free(context)
    assert good and done.value == len(data), (good, done.value, len(data))
    return out.raw[:len(data)]


def open_chain(key, start, data):
    return chain(key, start, data, 0)


def close_chain(key, start, data):
    return chain(key, start, data, 1)


def unsealed(key, data):
    assert len(data) >= 32 and len(data) % 16 == 0, len(data)
    out = open_chain(key, data[:16], data[16:])
    assert 1 <= out[-1] <= 16 and out.endswith(out[-1:] * out[-1]), out[-16:]
    return out[:-out[-1]]


# ---- Algorithms 2.A and 2.B ----

def hash_of(word, salt, user=b""):
    k = hashlib.sha256(word + salt + user).digest()
    i = 0
    while True:
        e = close_chain(k[:16], k[16:32], (word + k + user) * 64)
        k = (hashlib.sha256, hashlib.sha384, hashlib.sha512)[int.from_bytes(e[:16], "big") % 3](e).digest()
        i += 1
        if i >= 64 and e[-1] <= i - 32:
            return k[:32]


def file_key(e, word):
    """The key of the file, and which of the two passwords `word` is."""
    if (word, e["U"]) not in KEYS:
        KEYS[word, e["U"]] = find_key(e, word if isinstance(word, bytes) else word.encode())
    return KEYS[word, e["U"]]


KEYS = {}


def find_key(e, word):
    if hash_of(word, e["U"][32:40]) == e["U"][:32]:
        return open_chain(hash_of(word, e["U"][40:]), bytes(16), e["UE"]), "user"
    if hash_of(word, e["O"][32:40], e["U"]) == e["O"][:32]:
        return open_chain(hash_of(word, e["O"][40:], e["U"]), bytes(16), e["OE"]), "owner"
    return None, None


def opened(path, word):
    """The objects of a file that encrypt has written: values and data in the open, and what its dictionary says."""
    data = pathlib.Path(path).read_bytes()
    at = int(re.search(rb"startxref\n(\d+)\n%%EOF\n$", data)[1])
    head = Parser(data, data.index(b"obj\n", at) + 4)
    trailer = head.value()
    raw = zlib.decompress(data[data.index(b"stream\n", head.at) + 7:][:trailer["Length"]])
    wide = trailer["W"]
    row, above, places = sum(wide), bytes(sum(wide)), []
    for i in range(0, len(raw), row + 1):
        above = bytes(a + b & 255 for a, b in zip(raw[i + 1:], above))
        places.append((above[0], int.from_bytes(above[1:1 + wide[1]], "big"), int.from_bytes(above[1 + wide[1]:], "big")))

    def stand(num):
        p = Parser(data, data.index(b"obj\n", places[num][1]) + 4)
        assert data[places[num][1]:].startswith(b"%d 0 obj\n" % num)
        return p.value(), p.at

    lock = stand(trailer["Encrypt"])[0]
    key, which = file_key(lock, word)
    if key is None:
        return None
    starts, objects = [], {}

    def strings(v):
        if isinstance(v, bytes):
            starts.append(v[:16])
            return unsealed(key, v)
        if isinstance(v, list):
            return [strings(x) for x in v]
        return {k: strings(x) for k, x in v.items()} if isinstance(v, dict) else v

    for num, (kind, _, _) in enumerate(places):
        if kind == 1 and num != trailer["Encrypt"] and places[num][1] != at:
            entries, end = stand(num)
            if not data[end:].lstrip().startswith(b"stream"):
                objects[num] = (strings(entries), None)
                continue
            begin = data.index(b"stream\n", end) + 7
            body = data[begin:begin + entries["Length"]]
            starts.append(body[:16])
            body = unsealed(key, body)
            objects[num] = (strings(entries), zlib.decompress(body) if entries.get("Filter") == "FlateDecode" else body)
    for num, (kind, container, index) in enumerate(places):
        if kind == 2:
            entries, body = objects[container]
            where = list(map(int, body[:entries["First"]].split()))
            assert where[2 * index] == num
            objects[num] = (Parser(body, entries["First"] + where[2 * index + 1]).value(), None)
    # programs look at the catalog before they ask for the password, and those of Apple open no file where it is packed
    check(f"{path}: the catalog stands by itself", places[trailer["Root"]][0] == 1, places[trailer["Root"]])
    check(f"{path}: every chain starts differently", len(set(starts)) == len(starts) > 0, len(starts))
    return {"objects": objects, "lock": lock, "which": which, "key": key, "trailer": trailer, "bytes": data}


def allowed(o):
    block = open_chain(o["key"], bytes(16), o["lock"]["Perms"])
    assert block[4:8] == b"\xff" * 4 and block[8:12] == b"Tadb", block
    p = int.from_bytes(block[:4], "little")
    assert p == o["lock"]["P"] & 0xFFFFFFFF, (p, o["lock"]["P"])
    return p


def document(objects, trailer=b""):
    out, places = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % p for p in places)
    return bytes(out + b"trailer\n<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, trailer, at))


def stream(entries, data):
    return b"<<%s/Length %d>>\nstream\n%s\nendstream" % (entries, len(data), data)


WORDS = b"BT /F1 24 Tf 72 700 Td (a secret line) Tj ET"
FONT = b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"


def sample(catalog=b"", more=()):
    """A page with text, a title, metadata, an attachment with strings in the dictionary of its stream, and a palette."""
    return document([
        b"<</Type/Catalog/Pages 2 0 R/Metadata 7 0 R/Names<</EmbeddedFiles<</Names[(plan)8 0 R]>>>>%s>>" % catalog,
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>/XObject<</I 10 0 R>>>>>>",
        stream(b"", WORDS), FONT, b"<</Title(hidden \\(title\\))/Author<FEFF00E9>>>",
        stream(b"/Type/Metadata/Subtype/XML", b"<x:xmpmeta>hidden metadata</x:xmpmeta>"),
        b"<</Type/Filespec/F(plan.txt)/EF<</F 9 0 R>>>>",
        stream(b"/Type/EmbeddedFile/Params<</CheckSum<00112233445566778899AABBCCDDEEFF>/ModDate(D:2026)>>", b"hidden plan"),
        stream(b"/Type/XObject/Subtype/Image/Width 2/Height 1/BitsPerComponent 8/ColorSpace[/Indexed/DeviceRGB 1 (\\000\\001\\002\\\\\\(\\))]", b"\x00\x01"),
        *more], b"/Info 6 0 R")


def group_encrypt():
    (WORK / "a.pdf").write_bytes(sample())
    r = run("encrypt", "a.pdf", "-o", "e.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("encrypt", r.returncode == 0 and re.fullmatch(rb"e\.pdf: 1 page, \d+ bytes\n", r.stdout) and not r.stderr, r)
    o = opened(WORK / "e.pdf", STRONG)
    check("either password is the same one", o and o["which"] == "user" and opened(WORK / "e.pdf", STRONG + " ") is None, o)
    lock = o["lock"]
    check("the dictionary", (lock["Filter"], lock["V"], lock["R"], lock["Length"], lock["StmF"], lock["StrF"]) == ("Standard", 5, 6, 256, "StdCF", "StdCF") and lock["CF"]["StdCF"]["CFM"] == "AESV3" and "EncryptMetadata" not in lock, lock)
    check("lengths", [len(lock[k]) for k in ("U", "O", "UE", "OE", "Perms")] == [48, 48, 32, 32, 16], lock)
    check("all is allowed", allowed(o) == 0xFFFFFFFC, hex(allowed(o)))
    everything = b"".join(repr(v).encode() + (d or b"") for v, d in o["objects"].values())
    for words in (WORDS, b"hidden (title)", b"\\xfe\\xff\\x00\\xe9", b"hidden metadata", b"hidden plan", b"plan.txt", b"D:2026", b"\\x00\\x01\\x02\\\\()"):
        check(f"{words[:20]} is in it", words in everything, everything[:3000])
    for words in (b"secret", b"hidden", b"plan", b"Title", b"Helvetica", b"MediaBox", STRONG.encode()):
        check(f"{words} is not in the open", words not in o["bytes"])
    root = o["objects"][o["trailer"]["Root"]][0]
    check("Adobe's extension", root["Extensions"] == {"ADBE": {"BaseVersion": "1.7", "ExtensionLevel": 8}} and o["bytes"].startswith(b"%PDF-1.7"), root)
    r = run("text", "e.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("it reads", r.returncode == 0 and b"a secret line" in r.stdout, r)
    run("encrypt", "a.pdf", "-o", "e2.pdf", PDFBLOOD_PASSWORD=STRONG)
    again = opened(WORK / "e2.pdf", STRONG)
    check("another key and other salts every time", again["key"] != o["key"] and all(again["lock"][k] != lock[k] for k in ("U", "O", "UE", "OE", "Perms")))
    r = run("encrypt", "a.pdf", "-o", "-", PDFBLOOD_PASSWORD=STRONG)
    (WORK / "out.pdf").write_bytes(r.stdout)
    check("standard output", r.returncode == 0 and opened(WORK / "out.pdf", STRONG), r.stderr)
    r = run("encrypt", "-", "-o", "in.pdf", stdin=sample(), PDFBLOOD_PASSWORD=STRONG)
    check("standard input", r.returncode == 0 and opened(WORK / "in.pdf", STRONG), r.stderr)
    (WORK / "two.pdf").write_bytes(sample(b"/Version/2.0"))
    run("encrypt", "two.pdf", "-o", "two-e.pdf", PDFBLOOD_PASSWORD=STRONG)
    o = opened(WORK / "two-e.pdf", STRONG)
    check("PDF 2.0 needs no extension", "Extensions" not in o["objects"][o["trailer"]["Root"]][0])
    (WORK / "ext.pdf").write_bytes(sample(b"/Extensions<</ISO_<</BaseVersion/2.0/ExtensionLevel 32001>>/ADBE<</BaseVersion/1.7/ExtensionLevel 3>>>>"))
    run("encrypt", "ext.pdf", "-o", "ext-e.pdf", PDFBLOOD_PASSWORD=STRONG)
    o = opened(WORK / "ext-e.pdf", STRONG)
    check("other extensions stay", o["objects"][o["trailer"]["Root"]][0]["Extensions"] == {"ISO_": {"BaseVersion": "2.0", "ExtensionLevel": 32001}, "ADBE": {"BaseVersion": "1.7", "ExtensionLevel": 8}}, o["objects"][o["trailer"]["Root"]])


def group_allow():
    (WORK / "a.pdf").write_bytes(sample())
    (WORK / "word.txt").write_text(STRONG + "\n")
    (WORK / "owner.txt").write_text("the owner of it\n")
    base = 0xFFFFF2C0
    for i, (words, bits) in enumerate({"none": 0, "print": 0x804, "copy": 0x10, "change": 8, "notes": 0x20, "forms": 0x100, "pages": 0x400, "print,copy": 0x814, "all": 0xD3C}.items()):
        r = run("encrypt", "a.pdf", "-o", f"p{i}.pdf", "--allow", words, "--password-file", "word.txt", "--owner-password-file=owner.txt")
        o = opened(WORK / f"p{i}.pdf", STRONG)
        check(f"--allow {words}", r.returncode == 0 and o["which"] == "user" and allowed(o) == base | bits, (r, hex(allowed(o))))
        check("the owner opens it too", opened(WORK / f"p{i}.pdf", "the owner of it")["which"] == "owner")
    run("encrypt", "a.pdf", "-o", "lone.pdf", "--allow", "print", "--password-file", "word.txt")
    check("without an owner password there is none", opened(WORK / "lone.pdf", STRONG)["which"] == "user")
    r = run("encrypt", "a.pdf", "-o", "x.pdf", "--allow", "print", "--password-file", "word.txt", "--owner-password-file", "word.txt")
    check("the same password twice", r.returncode == 2 and b"the same" in r.stderr and not (WORK / "x.pdf").exists(), r)


def group_others():
    """Files that other programs have locked."""
    for f in sorted(LOCKED.glob("*.pdf")):
        user = "clave" if f.stem == "ghostscript" else WORD
        for word in (user, unicodedata.normalize("NFD", user), "owner"):
            r = run("text", f, PDFBLOOD_PASSWORD=word)
            check(f"{f.name} is read", r.returncode == 0 and b"opened with the password" in r.stdout, r)
            r = run("decrypt", f, "-o", "plain.pdf", "--force", PDFBLOOD_PASSWORD=word)
            check(f"{f.name} is decrypted", r.returncode == 0 and not r.stderr, r)
            d = Pdf((WORK / "plain.pdf").read_bytes())
            check(f"{f.name}: nothing of the lock is left", "Encrypt" not in d.trailer and b"/Standard" not in d.everything(), d.trailer)
            check(f"{f.name}: the title", b"(a title \\(locked\\))" in d.everything())
        r = run("decrypt", f, "-o", "no.pdf", PDFBLOOD_PASSWORD="wrong")
        check(f"{f.name}: a wrong password", r.returncode == 5 and b"does not open" in r.stderr and not (WORK / "no.pdf").exists(), r)


def group_decrypt():
    (WORK / "a.pdf").write_bytes(sample())
    run("encrypt", "a.pdf", "-o", "e.pdf", PDFBLOOD_PASSWORD=STRONG)
    r = run("decrypt", "e.pdf", "-o", "d.pdf", PDFBLOOD_PASSWORD=STRONG)
    d = Pdf((WORK / "d.pdf").read_bytes())
    check("decrypt", r.returncode == 0 and "Encrypt" not in d.trailer and WORDS in d.everything() and b"hidden metadata" in d.everything(), r)
    check("the strings are back", d[d.trailer["Info"]] == {"Title": b"hidden (title)", "Author": b"\xfe\xff\x00\xe9"}, d[d.trailer["Info"]])
    r = run("decrypt", "a.pdf", "-o", "same.pdf")
    check("not encrypted", r.returncode == 0 and b"was not encrypted" in r.stderr, r)
    r = run("decrypt", "e.pdf", "-o", "no.pdf")
    check("a password is needed", r.returncode == 5 and b"needs a password" in r.stderr and b"--password-file" in r.stderr and not (WORK / "no.pdf").exists(), r)
    r = run("encrypt", "e.pdf", "-o", "no.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("encrypted already", r.returncode == 5 and b"decrypt it first" in r.stderr and not (WORK / "no.pdf").exists(), r)
    r = run("decrypt", "e.pdf", "-o", "j.pdf", "--json", PDFBLOOD_PASSWORD=STRONG)
    j = json.loads(r.stdout)
    check("--json", j["input"] == "e.pdf" and j["output"] == "j.pdf" and j["pages"] == 1 and j["bytes"] == (WORK / "j.pdf").stat().st_size and j["bytes_before"] == (WORK / "e.pdf").stat().st_size and j["notes"] == [], j)


def group_kept():
    """What becomes of encryption when a file is made smaller or edited."""
    for f in sorted(LOCKED.glob("*.pdf")):
        user = "clave" if f.stem == "ghostscript" else WORD
        for word in (user, "owner"):
            r = run("compress", f, "-o", "small.pdf", "--force", PDFBLOOD_PASSWORD=word)
            data = (WORK / "small.pdf").read_bytes()
            check(f"{f.name}: compress keeps the password", r.returncode == 0 and b"/Encrypt" in data and run("text", "small.pdf").returncode == 5, r)
            check(f"{f.name}: and it opens with it", b"opened with the password" in run("text", "small.pdf", PDFBLOOD_PASSWORD=word).stdout)
            if data != f.read_bytes():
                check(f"{f.name}: AES-256", opened(WORK / "small.pdf", word) and b"AES-256" in r.stderr, r)
        r = run("compress", f, "-o", "open.pdf", "--force", "--decrypt", PDFBLOOD_PASSWORD=user)
        check(f"{f.name}: --decrypt", r.returncode == 0 and b"/Encrypt" not in (WORK / "open.pdf").read_bytes() and not r.stderr, r)
    # the hashes in objects of their own: they are not encrypted, and must not be opened like other strings when they are looked at again
    for name in ("qpdf-r4", "qpdf-r6"):
        data, apart = (LOCKED / f"{name}.pdf").read_bytes(), b""
        for number, key in ((900, b"O"), (901, b"U")):
            value = re.search(rb"/%s *(<[0-9a-f]+>)" % key, data)[1]
            data = data.replace(value, b"%d 0 R" % number)
            apart += b"%d 0 obj\n%s\nendobj\n" % (number, value)
        end = data.rindex(b"xref", 0, data.rindex(b"startxref"))
        (WORK / "apart.pdf").write_bytes(data[:end] + apart + data[end:])
        for word in (WORD, "owner"):
            # the cross-reference data does not know them, so that the file is read by scanning
            r = run("rotate", "apart.pdf", "--by", "90", "-o", "small.pdf", "--force", PDFBLOOD_PASSWORD=word)
            check(f"{name} with its hashes apart: rotate", r.returncode in (0, 6) and Pdf((WORK / "small.pdf").read_bytes()).pages, r)
            r = run("compress", "apart.pdf", "-o", "small.pdf", "--force", PDFBLOOD_PASSWORD=word)
            check(f"{name} with its hashes apart: compress", r.returncode in (0, 6) and run("text", "small.pdf", PDFBLOOD_PASSWORD=word).stdout == run("text", LOCKED / f"{name}.pdf", PDFBLOOD_PASSWORD=word).stdout, r)
    (WORK / "a.pdf").write_bytes(sample(more=[stream(b"", b"0 0 m 1 1 l S\n" * 400)] * 3))
    (WORK / "word.txt").write_text(STRONG)
    (WORK / "owner.txt").write_text("the owner of it")
    run("encrypt", "a.pdf", "-o", "e.pdf", "--allow", "print,notes", "--password-file", "word.txt", "--owner-password-file", "owner.txt")
    run("encrypt", "a.pdf", "-o", "plain.pdf", "--password-file", "word.txt")
    # longer, so that something can be saved
    for name in ("e.pdf", "plain.pdf"):
        (WORK / name).write_bytes((WORK / name).read_bytes() + b"%" + b" " * 3000 + b"\n" + (WORK / name).read_bytes()[-40:].split(b"startxref")[-1].join([b"startxref", b""]))
    r = run("compress", "e.pdf", "-o", "c.pdf", "--password-file", "word.txt", "--json")
    o = opened(WORK / "c.pdf", STRONG)
    check("the permissions stay as well", o["which"] == "user" and allowed(o) == 0xFFFFF2C0 | 0x824 and opened(WORK / "c.pdf", "the owner of it") is None, (r, hex(allowed(o))))
    check("--json says it", json.loads(r.stdout)["encrypted"] is True and len(json.loads(r.stdout)["notes"]) == 1, r)
    r = run("compress", "e.pdf", "-o", "c2.pdf", "--password-file", "owner.txt")
    o = opened(WORK / "c2.pdf", "the owner of it")
    check("the owner keeps every right", allowed(o) == 0xFFFFFFFC, r)
    root = o["objects"][o["trailer"]["Root"]][0]
    check("Adobe's extension", root["Extensions"]["ADBE"]["ExtensionLevel"] == 8, root)
    most = (WORK / "c.pdf").stat().st_size + 1500
    r = run("compress", "e.pdf", "-o", "c3.pdf", "--max-size", str(most), "--password-file", "word.txt")
    check("--max-size counts the encryption", r.returncode == 0 and (WORK / "c3.pdf").stat().st_size <= most and opened(WORK / "c3.pdf", STRONG), r)
    for args in (["merge", "plain.pdf", "-o"], ["rotate", "plain.pdf", "--by", "90", "-o"], ["pages", "plain.pdf", "--keep", "1", "-o"], ["split", "plain.pdf", "-o"], ["images", "plain.pdf", "-o"]):
        r = run(*args, "out-" + args[0] + ("" if args[0] in ("split", "images") else ".pdf"), PDFBLOOD_PASSWORD=STRONG)
        check(f"{args[0]} warns", r.returncode == 0 and b"warning: the file is encrypted and needs a password" in r.stderr, r)
    form = sample(b"/AcroForm<</Fields[11 0 R]/DA(/F1 9 Tf)/DR<</Font<</F1 5 0 R>>>>>>", [b"<</Type/Annot/Subtype/Widget/FT/Tx/T(name)/Rect[10 10 90 30]/P 3 0 R/DA(/F1 9 Tf)>>"])
    (WORK / "f.pdf").write_bytes(form)
    run("encrypt", "f.pdf", "-o", "fe.pdf", PDFBLOOD_PASSWORD=STRONG)
    r = run("form", "fe.pdf", "--set", "name=x", "-o", "ff.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("form warns", r.returncode == 0 and b"warning: the file is encrypted and needs a password" in r.stderr, r)


def group_files():
    """Several files and directories."""
    for folder in ("in", "in/deep"):
        (WORK / folder).mkdir(parents=True)
        (WORK / folder / "one.pdf").write_bytes(sample())
    (WORK / "in" / "Año 2.PDF").write_bytes(sample())
    (WORK / "in" / "bad.pdf").write_bytes(b"no pdf at all, only words")
    r = run("encrypt", "in", "-o", "out", "--recursive", "--json", PDFBLOOD_PASSWORD=STRONG)
    j = json.loads(r.stdout)["files"]
    names = sorted(os.listdir(WORK / "out"))
    check("a directory", r.returncode == 6 and len(names) == 3 and {"one.pdf", "one-2.pdf"} < set(names), (r, names))
    check("each file is told", len(j) == 4 and [f["error"]["code"] for f in j if "error" in f] == ["invalid_pdf"] and all(f["notes"] == [] for f in j if "error" not in f), j)
    check("all are locked", all(opened(WORK / "out" / n, STRONG) for n in names))
    r = run("decrypt", "out", "-o", "back", PDFBLOOD_PASSWORD=STRONG)
    check("and opened", r.returncode == 0 and len(os.listdir(WORK / "back")) == 3 and r.stdout.count(b"\n") == 3, r)
    r = run("decrypt", "out", "-o", "back", PDFBLOOD_PASSWORD=STRONG)
    check("nothing is replaced", r.returncode != 0 and r.stderr.count(b"--force") == 3, r)
    r = run("decrypt", "out", "-o", "-", PDFBLOOD_PASSWORD=STRONG)
    check("several do not fit into standard output", r.returncode == 2 and not r.stdout, r)
    r = run("encrypt", "in/one.pdf", "-o", "in/one.pdf", "--force", PDFBLOOD_PASSWORD=STRONG)
    check("the input is never changed", r.returncode == 2 and (WORK / "in" / "one.pdf").read_bytes() == sample(), r)


def group_words():
    """Where passwords come from, and what they may be."""
    (WORK / "a.pdf").write_bytes(sample())
    for i, (data, word) in enumerate({(STRONG + "\r\nmore\n").encode(): STRONG, b"\xef\xbb\xbf" + WORD.encode(): WORD, WORD.encode("utf-16"): WORD, "ｗｉｄｅ password for it".encode(): "wide password for it"}.items()):
        (WORK / "w.txt").write_bytes(data)
        r = run("encrypt", "a.pdf", "-o", f"w{i}.pdf", "--password-file", "w.txt")
        check(f"the file with the password, {i}", r.returncode == 0 and opened(WORK / f"w{i}.pdf", word), r)
        r = run("decrypt", f"w{i}.pdf", "-o", f"d{i}.pdf", "--password-file", "-", stdin=data)
        check(f"the same from standard input, {i}", r.returncode == 0, r)
    r = run("encrypt", "a.pdf", "-o", "both.pdf", "--password-file", "-", stdin=STRONG.encode(), PDFBLOOD_PASSWORD=WORD)
    check("the file goes before the environment", opened(WORK / "both.pdf", STRONG), r)
    for name, data, why in (("empty", b"\n", b"no password"), ("long", b"x" * 128, b"127 bytes"), ("control", b"a\x07b", b"does not allow"), ("bytes", b"\xff\x00\xfe", b"not UTF-8")):
        r = run("encrypt", "a.pdf", "-o", "no.pdf", "--password-file", "-", stdin=data)
        check(f"a password that is {name}", r.returncode in (2, 5) and why in r.stderr and not (WORK / "no.pdf").exists(), r)
    r = run("encrypt", "a.pdf", "-o", "weak.pdf", "--password-file", "-", stdin=b"1234")
    check("a weak password gets one line", r.returncode == 0 and r.stderr.count(b"\n") == 1 and b"easy to guess" in r.stderr and b"1234" not in r.stderr, r)
    for option in ("--password=" + STRONG, "--password", "-p", "--user-password=" + WORD, "--owner-password=" + WORD):
        r = run("encrypt", "a.pdf", "-o", "no.pdf", option)
        check(f"{option[:12]} is refused", r.returncode == 2 and b"not taken from the command line" in r.stderr, r)
    for command in ("encrypt", "decrypt", "compress"):
        r = run(command, "--help")
        check(f"{command} --help", r.returncode == 0 and r.stdout.startswith(b"usage: pdfblood " + command.encode()) and not r.stderr, r)


def group_stream():
    """Passwords and the file, one behind the other in standard input."""
    plain, owner = sample(), "the owner of it"
    (WORK / "a.pdf").write_bytes(plain)
    for name, end in (("lines", b"\n"), ("Windows lines", b"\r\n")):
        r = run("encrypt", "-", "-o", "s.pdf", "--force", "--password-file", "-", stdin=WORD.encode() + end + plain)
        check(f"{name}: a password and the file", r.returncode == 0 and opened(WORK / "s.pdf", WORD), r)
        r = run("encrypt", "-", "-o", "s.pdf", "--force", "--owner-password-file", "-", "--password-file", "-", stdin=WORD.encode() + end + owner.encode() + end + plain)
        check(f"{name}: two passwords and the file", r.returncode == 0 and opened(WORK / "s.pdf", WORD), r)
        for word in (WORD, owner):
            r = run("decrypt", "s.pdf", "-o", "-", "--password-file", "-", stdin=word.encode())
            back = run("decrypt", "-", "-o", "-", "--password-file", "-", stdin=word.encode() + end + (WORK / "s.pdf").read_bytes())
            check(f"{name}: and opened, {len(word)}", r.returncode == back.returncode == 0 and r.stdout == back.stdout and r.stdout.startswith(b"%PDF"), (r.returncode, back.stderr))
        r = run("compress", "-", "-o", "c.pdf", "--force", "--password-file", "-", stdin=WORD.encode() + end + (WORK / "s.pdf").read_bytes())
        check(f"{name}: compress", r.returncode == 0 and opened(WORK / "c.pdf", WORD), r)
    r = run("encrypt", "a.pdf", "-o", "two.pdf", "--password-file", "-", "--owner-password-file", "-", stdin=f"{WORD}\n{owner}".encode())
    check("two passwords, the last without an end", r.returncode == 0 and opened(WORK / "two.pdf", WORD), r)
    (WORK / "w.txt").write_bytes(WORD.encode())
    r = run("encrypt", "-", "-o", "three.pdf", "--password-file", "w.txt", "--owner-password-file", "-", stdin=owner.encode() + b"\n" + plain)
    check("one from a file and one before the PDF", r.returncode == 0 and opened(WORK / "three.pdf", WORD), r)
    # a large file does not come in one piece, and a password can come in several
    large = plain + b"\n%" + b"x" * 3_000_000
    r = run("encrypt", "-", "-o", "-", "--password-file", "-", stdin=WORD.encode() + b"\n" + large)
    check("a large file", r.returncode == 0 and r.stdout.startswith(b"%PDF"), r.stderr)
    p = subprocess.Popen([BIN, "encrypt", "-", "-o", "slow.pdf", "--password-file", "-"], cwd=WORK, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for piece in (WORD.encode()[:5], WORD.encode()[5:], b"\n", plain[:9], plain[9:]):
        p.stdin.write(piece)
        p.stdin.flush()
        time.sleep(0.02)
    p.communicate(timeout=30)
    check("in pieces", p.returncode == 0 and opened(WORK / "slow.pdf", WORD))
    for name, args, data, why in (
        ("no password", ["-", "--password-file", "-"], b"\n" + plain, b"no password in line 1"), ("no second one", ["a.pdf", "--password-file", "-", "--owner-password-file", "-"], WORD.encode() + b"\n\n", b"no password in line 2"),
        ("nothing at all", ["-", "--password-file", "-"], b"", b"no password in line 1"), ("no file", ["-", "--password-file", "-"], WORD.encode() + b"\n", b"does not begin as a PDF"),
        ("no line", ["-", "--password-file", "-"], b"x" * 1_000_000, b"no line with a password"), ("two files", ["-", "-", "--password-file", "-"], b"", b"one file only"),
        ("UTF-16", ["-", "--password-file", "-"], (WORD + "\n").encode("utf-16") + plain, b"not UTF-8"), ("UTF-16 without a mark", ["-", "--password-file", "-"], (WORD + "\n").encode("utf-16-le") + plain, b"not UTF-8"),
        ("a return inside", ["-", "--password-file", "-"], b"abc\rdef\n" + plain, b"carriage return"), ("a return inside, alone", ["a.pdf", "--password-file", "-"], b"abc\rdef\n", b"carriage return"),
        ("a zero", ["-", "--password-file", "-"], b"abc\x00def\n" + plain, b"with the code 0"), ("two in UTF-16", ["a.pdf", "--password-file", "-", "--owner-password-file", "-"], f"{WORD}\n{owner}\n".encode("utf-16"), b"not UTF-8"),
    ):
        r = run("encrypt", *args, "-o", "no.pdf", stdin=data)
        check(f"{name}", r.returncode in (2, 4, 5) and why in r.stderr and not (WORK / "no.pdf").exists(), r)
    # whoever forgets a password must not get a file that is locked with a line of the PDF
    (WORK / "locked.pdf").write_bytes(run("encrypt", "a.pdf", "-o", "-", PDFBLOOD_PASSWORD=STRONG).stdout)
    both = ["--password-file", "-", "--owner-password-file", "-"]
    word, missing, odd = WORD.encode() + b"\n", b"it is missing", b"does not begin as a PDF"
    for name, command, args, data, why in (
        ("the only one", "encrypt", ["--password-file", "-"], plain, missing), ("to compress", "compress", ["--password-file", "-"], plain, missing), ("to decrypt", "decrypt", ["--password-file", "-"], (WORK / "locked.pdf").read_bytes(), missing),
        ("both", "encrypt", both, plain, missing), ("that of the owner", "encrypt", both, word + plain, missing), ("beside one in a file", "encrypt", ["--password-file", "w.txt", "--owner-password-file", "-"], plain, missing),
        ("behind a mark", "encrypt", ["--password-file", "-"], b"\xef\xbb\xbf" + plain, missing), ("behind blanks", "encrypt", ["--password-file", "-"], b" \t" + plain, missing), ("a line that ends the old way", "encrypt", ["--password-file", "-"], plain.replace(b"\n", b"\r", 1), missing),
        ("before junk", "encrypt", ["--password-file", "-"], b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\n\r\n" + plain, odd), ("one of two before junk", "encrypt", both, b"junk\nmore\nand more\n" + plain, odd),
        ("a PDF without a header", "encrypt", ["--password-file", "-"], word + plain[9:], odd),
    ):
        r = run(command, "-", "-o", "no.pdf", *args, stdin=data)
        check(f"a password that is forgotten: {name}", r.returncode == 5 and why in r.stderr and not r.stdout and not (WORK / "no.pdf").exists(), r)
    # blanks before the PDF do no harm, and what cannot go this way goes through files
    r = run("encrypt", "-", "-o", "blank.pdf", "--password-file", "-", stdin=word + b"\n" + plain)
    check("a blank line behind the password", r.returncode == 0 and opened(WORK / "blank.pdf", WORD), r)
    (WORK / "odd.txt").write_bytes(b"%PDF- is my password\n")
    (WORK / "junk.pdf").write_bytes(b"junk\n" + plain)
    for args, data in ((["-", "--password-file", "odd.txt"], plain), (["junk.pdf", "--password-file", "-"], b"%PDF- is my password")):
        r = run("encrypt", *args, "-o", "odd.pdf", "--force", stdin=data)
        check("an odd password and an odd file", r.returncode == 0 and opened(WORK / "odd.pdf", "%PDF- is my password"), r)


def group_due():
    """A sender that is ended in the middle: a part is never taken for the whole, by any command."""
    plain = sample()
    (WORK / "a.pdf").write_bytes(plain)
    page = "<!doctype html><title>t</title><p>one<p>two".encode()
    form = document([b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R]>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 300]/Annots[4 0 R]>>", b"<</Type/Annot/Subtype/Widget/FT/Btn/T(x)/Rect[0 0 9 9]/P 3 0 R>>"])
    locked = run("encrypt", "a.pdf", "-o", "-", PDFBLOOD_PASSWORD=STRONG).stdout
    word = STRONG.encode() + b"\n"
    writes = {
        "rotate": (["-", "--by", "90"], plain), "pages": (["-", "--keep", "1"], plain), "merge": (["-", "a.pdf"], plain), "form": (["-", "--flatten"], form), "from-html": (["-"], page),
        "compress": (["-"], plain), "encrypt": (["-", "--password-file", "-"], plain), "decrypt": (["-", "--password-file", "-"], locked),
    }
    for command, (args, data) in writes.items():
        before = word if "--password-file" in args else b""
        for name, due, sent, whole in (
            ("all of it", ["--stdin-bytes", len(data)], data, True), ("half of it", ["--stdin-bytes", len(data)], data[:len(data) // 2], False), ("all but one byte", ["--stdin-bytes", len(data)], data[:-1], False),
            ("nothing", ["--stdin-bytes", len(data)], b"", False), ("too much", ["--stdin-bytes", len(data)], data + b"x", False),
            ("the last word", ["--stdin-end", "all-of-it"], data + b"all-of-it", True), ("the last word on a line", ["--stdin-end", "all-of-it"], data + b"all-of-it\r\n", True), ("no last word", ["--stdin-end", "all-of-it"], data[:-9], False), ("a part of the last word", ["--stdin-end", "all-of-it"], data + b"all-of", False),
        ):
            (WORK / "out.pdf").write_bytes(b"old")
            r = run(*due, command, *args, "-o", "out.pdf", "--force", stdin=before + sent)
            there = (WORK / "out.pdf").read_bytes()
            check(f"{command}, {name}", r.returncode in (0, 6) and there.startswith(b"%PDF") if whole else r.returncode == 3 and there == b"old" and b"standard input" in r.stderr, (r, there[:9]))
    for command in (["text"], ["info"], ["read"], ["tables", "--json"], ["markdown"], ["inspect"], ["images", "-o", "pictures"], ["split", "-o", "parts"]):
        good = run("--stdin-bytes", len(plain), command[0], "-", *command[1:], stdin=plain)
        want = run(command[0], "-", *command[1:], *(["--force"] if "-o" in command else []), stdin=plain)
        check(f"{command[0]}: all of it", good.returncode == want.returncode == 0 and good.stdout == want.stdout, (good, want))
        r = run("--stdin-bytes", len(plain), command[0], "-", *command[1:], stdin=plain[:-60])
        check(f"{command[0]}: a part", r.returncode == 3 and b"is not taken for the whole" in r.stderr, r)
    # values of a form are such a file too
    r = run("--stdin-bytes", 10, "form", "a.pdf", "--fill", "-", "-o", "out.pdf", "--force", stdin=b"{}")
    check("values", r.returncode == 3, r)
    # with the length there is no doubt what is a password, and lines that were taken from the file are missing
    for data, words in ((plain, "%PDF-1.7"), (b"junk\nmore\n" + plain, STRONG)):
        r = run("--stdin-bytes", len(data), "encrypt", "-", "-o", "odd.pdf", "--force", "--password-file", "-", stdin=words.encode() + b"\n" + data)
        check(f"no doubt: {words[:5]}", r.returncode in (0, 6) and opened(WORK / "odd.pdf", words), r)
    for data in (plain, b"junk\n" + plain):
        r = run("--stdin-bytes", len(data), "encrypt", "-", "-o", "no.pdf", "--password-file", "-", stdin=data)
        check("a password that is forgotten", r.returncode == 3 and not (WORK / "no.pdf").exists(), r)
    for args, why in ((["--stdin-bytes"], b"takes a number"), (["--stdin-bytes", "ten", "text", "-"], b"number of bytes"), (["--stdin-bytes", "10", "text", "a.pdf"], b"through standard input"), (["--stdin-bytes", "10", "encrypt", "a.pdf", "-o", "no.pdf", "--password-file", "-"], b"through standard input"),
                      (["--stdin-bytes", "10", "from-html", "a.html", "-o", "no.pdf"], b"through standard input"), (["--stdin-bytes", "1", "--stdin-end", "x", "text", "-"], b"one of them"), (["text", "--stdin-bytes", "10", "-"], b"unknown option")):
        r = run(*args, stdin=word)
        check(f"usage {args}", r.returncode == 2 and why in r.stderr and not r.stdout, r)
    # several things behind each other, each with its length: a list that ends too early would let names stand
    names, more = b"Nobody Atall\nNoone Atall\n", b'{"findings":[],"sha256":"%s"}' % hashlib.sha256(plain).hexdigest().encode()
    (WORK / "names.txt").write_bytes(names)
    (WORK / "finds.json").write_bytes(more)
    parts = {
        "a list and the file": (["redact", "-", "--text-file", "-"], ["redact", "a.pdf", "--text-file", "names.txt"], [names, plain]),
        "finds and the file": (["redact", "-", "--from", "-"], ["redact", "a.pdf", "--from", "finds.json"], [more, plain]),
        "a list, finds and the file": (["redact", "-", "--from", "-", "--text-file", "-"], ["redact", "a.pdf", "--from", "finds.json", "--text-file", "names.txt"], [names, more, plain]),
        "a list alone": (["redact", "a.pdf", "--text-file", "-"], ["redact", "a.pdf", "--text-file", "names.txt"], [names]),
    }
    for name, (piped, by_files, sent) in parts.items():
        lengths, whole = ",".join(str(len(one)) for one in sent), b"".join(sent)
        want = run(*by_files, "-o", "-")
        good = run("--stdin-bytes", lengths, *piped, "-o", "-", stdin=whole)
        check(f"{name}: as from files", good.returncode == want.returncode in (0, 6) and good.stdout == want.stdout and good.stdout.startswith(b"%PDF"), (good.stderr, want.stderr))
        for what, data in (("a byte less", whole[:-1]), ("a byte more", whole + b"x"), ("the first alone", sent[0] if len(sent) > 1 else b""), ("half of the first", sent[0][:len(sent[0]) // 2])):
            (WORK / "out.pdf").write_bytes(b"old")
            r = run("--stdin-bytes", lengths, *piped, "-o", "out.pdf", "--force", stdin=data)
            check(f"{name}: {what}", r.returncode == 3 and (WORK / "out.pdf").read_bytes() == b"old" and b"standard input" in r.stderr and b"Atall" not in r.stderr, r)
    want = run("pii", "a.pdf", "--text-file", "names.txt", "--json")
    good = run("--stdin-bytes", f"{len(names)},{len(plain)}", "pii", "-", "--text-file", "-", "--json", stdin=names + plain)
    check("pii: a list and the file", good.returncode == want.returncode and json.loads(good.stdout)["not_found"] == json.loads(want.stdout)["not_found"] == [1, 2], (good, want))
    r = run("--stdin-bytes", f"{len(names)},{len(plain)}", "pii", "-", "--text-file", "-", stdin=names[:9])
    check("pii: a part of a list", r.returncode == 3 and not r.stdout, r)
    for args in (["redact", "-", "--text-file", "-", "-o", "no.pdf"], ["--stdin-bytes", "5", "redact", "-", "--text-file", "-", "-o", "no.pdf"], ["--stdin-bytes", "5,5,5", "redact", "-", "--text-file", "-", "-o", "no.pdf"], ["--stdin-bytes", "5,", "text", "-"], ["--stdin-bytes", "5,5", "text", "-"]):
        r = run(*args, stdin=names + plain)
        check(f"usage {args}", r.returncode in (2, 3) and not r.stdout and not (WORK / "no.pdf").exists(), r)
    # a file that a person has to look at first goes to a place of its own
    two = (ROOT / "tests" / "cases" / "A8-two-pages.pdf").read_bytes()
    (WORK / "two.pdf").write_bytes(two)
    (WORK / "drafts").mkdir(exist_ok=True)
    left, good = ["redact", "two.pdf", "--text", "Ann Members"], ["redact", "a.pdf", "--text", "Nobody Atall"]
    want, clean = run(*left, "-o", "-"), run(*good, "-o", "-")
    check("a draft: the files to try it with", want.returncode == 6 and clean.returncode == 0, (want.stderr, clean.stderr))
    for old in (None, b"old"):
        for place in ("drafts/d.pdf", "-"):
            for name in ("out.pdf", "drafts/d.pdf"):
                (WORK / name).unlink(missing_ok=True)
            if old:
                (WORK / "out.pdf").write_bytes(old)
            r = run(*left, "-o", "out.pdf", "--draft", place, "--json", *(["--force"] if old else []))
            j = json.loads(r.stderr.split(b"\n")[-2] if place == "-" else r.stdout)
            made = r.stdout if place == "-" else (WORK / place).read_bytes()
            there = (WORK / "out.pdf").read_bytes() if (WORK / "out.pdf").exists() else None
            check(f"a draft to {place}, before {old}", r.returncode == 6 and made == want.stdout and there == old and j["output"] == place and j["draft"] is True and j["bytes"] == len(made), (r.stderr, there))
            r = run(*good, "-o", "out.pdf", "--draft", place, "--json", "--force")
            check(f"no draft to {place}", r.returncode == 0 and (WORK / "out.pdf").read_bytes() == clean.stdout and "draft" not in json.loads(r.stdout), r)
    check("no other file is left by drafts", not list((WORK / "drafts").iterdir()) and not list(WORK.glob(".pdfblood*")), list(WORK.glob(".pdfblood*")))
    (WORK / "drafts/d.pdf").write_bytes(b"old")
    r = run(*left, "-o", "-", "--draft", "drafts/d.pdf")
    check("a draft that is there already", r.returncode == 1 and b"exists" in r.stderr and not r.stdout, r)
    r = run(*left, "-o", "-", "--draft", "drafts/d.pdf", "--force")
    check("a draft beside standard output", r.returncode == 6 and b"%PDF" not in r.stdout and b"a draft" in r.stdout and (WORK / "drafts/d.pdf").read_bytes() == want.stdout, r)
    (WORK / "out.pdf").unlink(missing_ok=True)
    same = ["out.pdf", "./out.pdf", "drafts/../out.pdf", "two.pdf"]
    if os.name != "nt":
        for link, to in (("here", "."), ("paper.pdf", "two.pdf")):
            (WORK / link).unlink(missing_ok=True)
            (WORK / link).symlink_to(to)
        same += ["here/out.pdf", "paper.pdf"]
    for place in same:
        r = run(*left, "-o", "out.pdf", "--draft", place, "--force")
        check(f"a draft to the same place: {place}", r.returncode == 2 and not (WORK / "out.pdf").exists() and (WORK / "two.pdf").read_bytes() == two, r)
    for args in (["-o", "-", "--draft", "-"], ["--dry-run", "--draft", "d.pdf"], ["-o", "x.pdf", "--draft"], ["-o", "x.pdf", "--draft", "a", "--draft", "b"], ["-o", "x.pdf", "--draft", "drafts"]):
        r = run(*left, *args)
        check(f"usage {args}", r.returncode == 2 and not r.stdout and not (WORK / "x.pdf").exists(), r)
    # a library says that it waits: when it is gone, so is what it has started, and there is no file. Without the word a file is wanted whoever listens
    # some seconds of work: a page with much text
    words = b"BT /F 9 Tf " + b"".join(b"1 0 0 1 %d %d Tm (word %d) Tj " % (i % 500, i % 700, i * 7919) for i in range(900_000)) + b"ET"
    many = document([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R>>", b"<</Length %d>>stream\n%s\nendstream" % (len(words), words)])
    (WORK / "many.pdf").write_bytes(many)
    for word, there in (({"PDFBLOOD_ATTENDED": "1"}, False), ({}, True)):
        (WORK / "out.pdf").unlink(missing_ok=True)
        p = subprocess.Popen([BIN, "compress", "many.pdf", "--for", "archive", "-o", "out.pdf", "--json"], cwd=WORK, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, **word})
        p.stdout.close()
        p.wait(60)
        check(f"nobody listens any more, {word}", (WORK / "out.pdf").exists() == there and not list(WORK.glob(".pdfblood*")), p.returncode)
    # the report beside a PDF that goes to standard output
    r = run("compress", "a.pdf", "-o", "-", "--json")
    j = json.loads(r.stderr)
    check("the report of standard output", r.returncode == 0 and r.stdout.startswith(b"%PDF") and j["bytes"] == len(r.stdout) and "output_mark" not in j, r.stderr)


def group_cut():
    """Files that were damaged before: who locks one often throws the old one away, so it is told as `rotate` tells it."""
    plain = sample()
    (WORK / "half.pdf").write_bytes(b"%PDF-1.7\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 1/Kids[3 0 R]>>\nendobj\n3 0 obj\n<</Type/Page/MediaBox[0 0 99 99]/Parent 2 0 R/Contents[4 0 R]>>\nendobj\n4 0 obj\n<</Length 82>>\nstrea")
    stream = plain.index(WORDS)
    (WORK / "stream.pdf").write_bytes(plain[:stream + 4])
    for n in range(40, len(plain), 41):
        (WORK / f"cut{n}.pdf").write_bytes(plain[:n])
    seen = 0
    for path in sorted(WORK.glob("*.pdf")):
        want = run("rotate", path.name, "--by", "90", "-o", "-")
        for command in ("encrypt", "compress", "decrypt"):
            r = run(command, path.name, "-o", "-", PDFBLOOD_PASSWORD=STRONG)
            check(f"{command}: {path.name}", r.returncode == want.returncode or want.returncode == 0, (r.returncode, r.stderr, want.returncode, want.stderr))
        seen += want.returncode == 6
    check("some were damaged", seen >= 3, seen)


def group_large():
    """A page whose content is larger than one that is read comes out whole, and nothing is said to be missing: it is only looked at."""
    content = zlib.compress(b"BT /F1 12 Tf 20 100 Td (large) Tj ET" + b" " * 70_000_000, 9)
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Count 1/Kids[3 0 R]>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>", stream(b"/Filter/FlateDecode", content), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    (WORK / "large.pdf").write_bytes(document(objects))
    r = run("encrypt", "large.pdf", "-o", "large.locked.pdf", "--force", PDFBLOOD_PASSWORD=STRONG)
    check("a large page is encrypted", r.returncode == 0 and not r.stderr, (r.returncode, r.stderr))
    r = run("decrypt", "large.locked.pdf", "-o", "large.open.pdf", "--force", PDFBLOOD_PASSWORD=STRONG)
    check("a large page is decrypted", r.returncode == 0 and b"missing" not in r.stderr and content in (WORK / "large.open.pdf").read_bytes(), (r.returncode, r.stderr))


def group_ended():
    """Ended at any moment, the new file is there exactly when it was told: whoever gives up a call can remove what it hears of."""
    if WINDOWS:
        raise NotHere("windows_test.py anew ends programs at any moment there")
    from concurrent.futures import ThreadPoolExecutor
    (WORK / "a.pdf").write_bytes(sample())
    run("encrypt", "a.pdf", "-o", "locked.pdf", PDFBLOOD_PASSWORD=STRONG)
    # as long as one takes here, with four at a time
    began = time.time()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: run("decrypt", "locked.pdf", "-o", f"time{n}.pdf", PDFBLOOD_PASSWORD=STRONG), range(40)))
    whole_run = (time.time() - began) / 10
    for n in range(40):
        (WORK / f"time{n}.pdf").unlink()

    def one(n):
        command, out, old = ("encrypt", "decrypt", "compress")[n % 3], WORK / f"o{n}.pdf", n % 2 == 0
        if old:
            out.write_bytes(b"old")
        p = subprocess.Popen([BIN, command, "a.pdf" if command == "encrypt" else "locked.pdf", "-o", out, "--json", "--password-file", "-", *(["--force"] if old else [])], cwd=WORK, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        p.stdin.write(STRONG.encode())
        p.stdin.close()
        # at six hundred moments from the start of a run to half as long again
        time.sleep(n * 7919 % 600 / 600 * 1.5 * whole_run)
        p.send_signal(signal.SIGKILL if n % 5 == 0 else signal.SIGTERM)
        told = p.stdout.read()
        p.wait()
        there = out.read_bytes() if out.exists() else b""
        out.unlink(missing_ok=True)
        whole = there.startswith(b"%PDF") and there.rstrip().endswith(b"%%EOF")
        # one that took the place of an older file stays, told or not
        good = whole if told.endswith(b"}\n") else told == b"" and (there == b"old" or whole if old else there == b"")
        return told.endswith(b"}\n"), good, (command, told, there[:20])

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, range(600)))
    wrong = [r[2] for r in results if not r[1]]
    check("the new file is there when it was told", not wrong, wrong[:3])
    check("some were ended and some were not", 0 < sum(r[0] for r in results) < 600, (sum(r[0] for r in results), whole_run))
    left = sorted(set(os.listdir(WORK)) - {"a.pdf", "locked.pdf"})
    check("nothing is left", not left, left[:3])


def group_between():
    """Ended exactly between the moment when the new file has its name and the one when somebody is told of it: there the program waits for
    ever when it has a note and nobody reads standard error."""
    if WINDOWS:
        raise NotHere("windows_test.py named ends programs in the instant before it there")
    (WORK / "a.pdf").write_bytes(sample())
    for old in (False, True):
        for number, whom in ((signal.SIGTERM, "first"), (signal.SIGTERM, "second"), (signal.SIGKILL, "first"), (signal.SIGKILL, "second"), (None, "nobody")):
            name = f"{'in the place of a file' if old else 'a new file'}, {number and signal.Signals(number).name} to {whom}"
            out = WORK / "out.pdf"
            if old:
                out.write_bytes(b"old")
            read, write = os.pipe()
            os.set_blocking(write, False)
            try:
                while True:
                    os.write(write, b"x" * 512)
            except BlockingIOError:
                pass
            os.set_blocking(write, True)
            p = subprocess.Popen([BIN, "decrypt", "a.pdf", "-o", "out.pdf", "--json", *(["--force"] if old else [])], cwd=WORK, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=write)
            os.close(write)
            end = time.time() + 20
            while (out.read_bytes() if out.exists() else b"old") == b"old" and time.time() < end:
                time.sleep(0.002)
            time.sleep(0.05)
            second = second_process(p.pid, 0)
            if number:
                os.kill(p.pid if whom == "first" else second, number)
                time.sleep(0.3)
            said = b""
            while part := os.read(read, 65536):
                said += part
            os.close(read)
            told = p.stdout.read()
            p.wait(20)
            said = said.lstrip(b"x")
            there = out.read_bytes() if out.exists() else b""
            whole = there.startswith(b"%PDF") and there.rstrip().endswith(b"%%EOF")
            if number is None:
                j = json.loads(told)
                mark = out.stat()
                check(f"{name}: told", whole and ("replaced" in j) == old and j["output_mark"] == f"{mark.st_ino}-{mark.st_mtime_ns}", (told, mark))
            else:
                check(f"{name}: the file", whole if old else there == b"", (there[:20], told, said))
                check(f"{name}: not told", told == b"", told)
            if (number, whom) == (signal.SIGKILL, "second"):
                check(f"{name}: what is said is true", (b"has taken the place of the older one" if old else b"nothing was written") in said, said)
            out.unlink(missing_ok=True)
            check(f"{name}: nothing else is left", os.listdir(WORK) == ["a.pdf"], os.listdir(WORK))


def group_named():
    """Ended by force in the very instant in which the new file gets its name: what is said of it then is true."""
    (WORK / "a.pdf").write_bytes(sample())
    run("decrypt", "a.pdf", "-o", "whole.pdf")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD_")}
    # On Linux the instant is too short to be hit: strace has the program wait behind it. tools/windows_test.py hits it without help
    slow = [shutil.which("strace") or "", "-f", "-qq", "-o", os.devnull, "-e", "trace=link,linkat,rename,renameat,renameat2", "-e", "inject=link,linkat,rename,renameat,renameat2:delay_exit=300000"]
    if not slow[0] or subprocess.run([*slow, str(BIN), "decrypt", "a.pdf", "-o", "tried.pdf"], cwd=WORK, env=env, capture_output=True).returncode != 0:
        raise NotHere("a program that is ended in the instant in which its file gets the name, which needs strace")
    (WORK / "tried.pdf").unlink()
    wrong, seen, hit = [], {}, 0
    # on a PC with much to do the end can come late: then there are more turns, until as many as ever have hit
    for _ in range(5):
        bad, went = named_check(WORK, [([*slow, str(BIN), "decrypt", "a.pdf"], (WORK / "whole.pdf").read_bytes())], env, 10)
        wrong += bad
        for state, n in went.items():
            seen[state] = seen.get(state, 0) + n
            hit += n * (state != "done before")
        if hit >= 15:
            break
    check("it is whole or not there, and what is said is true", not wrong, (len(wrong), wrong[:3]))
    check("many were ended in that instant", hit >= 15, seen)
    check("nothing else is left", sorted(os.listdir(WORK)) == ["a.pdf", "whole.pdf"], (os.listdir(WORK), seen))


def group_apart():
    """Letters that can be taken apart. The standard hashes them together, macOS in parts: with one password alone either form opens the file."""
    (WORK / "a.pdf").write_bytes(sample())
    (WORK / "owner.txt").write_bytes(STRONG.encode())
    for n, word in enumerate((WORD, "пароль й Ё в две", "한국어 비밀번호 를", "がぎ and ώ with ệ", "ñ" * 42)):
        apart = unicodedata.normalize("NFD", word)
        for typed in (word, apart):
            r = run("encrypt", "a.pdf", "-o", f"n{n}.pdf", "--force", PDFBLOOD_PASSWORD=typed)
            check(f"{word[:9]}: no warning of macOS", r.returncode == 0 and b"macOS" not in r.stderr, r)
            for form, who in ((word, "user"), (apart, "owner")):
                e = opened(WORK / f"n{n}.pdf", form)
                check(f"{word[:9]}: opened as {who}", e and e["which"] == who and allowed(e) == 0xFFFFFFFC, e and e["which"])
        for typed in (word, apart):
            r = run("decrypt", f"n{n}.pdf", "-o", "d.pdf", "--force", PDFBLOOD_PASSWORD=typed)
            check(f"{word[:9]}: decrypted", r.returncode == 0 and WORDS in (WORK / "d.pdf").read_bytes() or b"a secret line" in run("text", "d.pdf").stdout, r)
        r = run("compress", f"n{n}.pdf", "-o", "c.pdf", "--force", "--for", "archive", PDFBLOOD_PASSWORD=word)
        check(f"{word[:9]}: compress keeps both", r.returncode == 0 and b"macOS" not in r.stderr and [opened(WORK / "c.pdf", form)["which"] for form in (word, apart)] == ["user", "owner"], r)
    # what cannot have both is told; what has no such letters is not
    for name, word, more, told in (
        ("its own owner", WORD, ["--owner-password-file", "owner.txt"], True), ("permissions", WORD, ["--allow", "print"], True), ("an emoji", "four words and a \U0001f511", [], True), ("a vowel sign", "four words and \u0b95\u0bca", [], True),
        ("plain letters", STRONG, ["--allow", "print"], False), ("letters without parts", "straße für 5 € — 文 п œ ø".replace("ü", "u"), ["--allow", "print"], False),
    ):
        r = run("encrypt", "a.pdf", "-o", "w.pdf", "--force", *more, PDFBLOOD_PASSWORD=word)
        check(f"{name}: {'told' if told else 'nothing to tell'}", r.returncode == 0 and (r.stderr.count(b"that macOS changes") == 1 if told else not r.stderr), r)
        check(f"{name}: the form of the standard", opened(WORK / "w.pdf", word)["which"] == "user")
        if told and more:
            check(f"{name}: no second way in", opened(WORK / "w.pdf", unicodedata.normalize("NFD", word)) is None)
            r = run("compress", "w.pdf", "-o", "wc.pdf", "--force", "--for", "archive", "--json", PDFBLOOD_PASSWORD=word)
            j = json.loads(r.stdout)
            check(f"{name}: compress", ("macOS" in str(j["notes"])) == (name == "permissions" and "copied" not in str(j["notes"])), j)
            check(f"{name}: compress gives no second way in", (opened(WORK / "wc.pdf", unicodedata.normalize("NFD", word)) is None) == (name == "permissions"))
    # one that is too long in parts: all of it counts
    for word, other in (("ñ" * 43, "ñ" * 42 + "é"), ("각" * 15, "각" * 14 + "한")):
        r = run("encrypt", "a.pdf", "-o", "long.pdf", "--force", PDFBLOOD_PASSWORD=word)
        check("a long one: told", r.returncode == 0 and r.stderr.count(b"that macOS changes") == 1, r)
        check("a long one: opens", run("text", "long.pdf", PDFBLOOD_PASSWORD=word).returncode == 0 and opened(WORK / "long.pdf", word))
        check("a long one with another end does not", run("text", "long.pdf", PDFBLOOD_PASSWORD=other).returncode == 5 and opened(WORK / "long.pdf", unicodedata.normalize("NFD", word).encode()[:127]) is None)
    r = run("encrypt", "a.pdf", "-o", "bad.pdf", "--password-file", "-", stdin=b"contrase\xf1a larga")
    check("not UTF-8: one reason and no notes", r.returncode == 2 and r.stderr.count(b"\n") == 1 and b"not UTF-8" in r.stderr, r)


def group_signatures():
    """A signature is not encrypted (ISO 32000-2, 7.6.2), wherever it stands; nor is it decrypted in files that others have locked."""
    mark = "00112233445566778899aabbccddeeff" * 3
    sign = b"<</Type/Sig/Filter/Adobe.PPKLite/Contents<%s>/ByteRange[0 1 2 3]/Reason(hidden reason)>>" % mark.encode()
    (WORK / "a.pdf").write_bytes(sample(b"/Perms<</UR3 %s>>/AcroForm<</SigFlags 3/Fields[11 0 R]>>" % sign, [b"<</FT/Sig/T(s)/V 12 0 R>>", sign]))
    for command, more in (("encrypt", []), ("compress", ["--for", "archive"])):
        source = "a.pdf" if command == "encrypt" else "encrypt.pdf"
        r = run(command, source, "-o", f"{command}.pdf", "--break-signatures", *more, PDFBLOOD_PASSWORD=STRONG)
        o = raw_in_catalog(WORK / f"{command}.pdf")
        check(f"{command}: the signature in the catalog is in the open", r.returncode == 0 and o == mark, (r, o))
        check(f"{command}: its reason is not", b"hidden reason" not in (WORK / f"{command}.pdf").read_bytes())
    for name, source, word in (("ours", WORK / "encrypt.pdf", STRONG), ("compressed", WORK / "compress.pdf", STRONG), ("qpdf", LOCKED / "signed" / "qpdf-r6.pdf", WORD), ("qpdf, revision 4", LOCKED / "signed" / "qpdf-r4.pdf", WORD)):
        r = run("decrypt", source, "-o", "plain.pdf", "--force", "--break-signatures", PDFBLOOD_PASSWORD=word)
        d = Pdf((WORK / "plain.pdf").read_bytes())
        catalog = d[d.trailer["Root"]]
        both = [d.get(catalog, "Perms", "UR3"), d.get(d[d.get(catalog, "AcroForm", "Fields")[0]], "V")]
        check(f"{name}: decrypt leaves both signatures as they were", [(s["Contents"], s["Reason"]) for s in both] == [(bytes.fromhex(mark), b"hidden reason")] * 2, (r.stderr, both))


def is_whole(data):
    """Whether deflated data is all there, by zlib and the standard: what is left of its checksum has to be how the right one begins."""
    unpack = zlib.decompressobj(-15)
    try:
        plain = unpack.decompress(data[2:])
    except zlib.error:
        return False
    return unpack.eof and zlib.adler32(plain).to_bytes(4, "big").startswith(unpack.unused_data[:4])


def group_ends():
    """Damage at each of the last bytes of a page: changed, cut off, and with the end of the data too early, so that only a part of a
    checksum is left, and not the right one. What encrypt locks here comes out of the lock as it went in, so nothing hangs on chance."""
    content = zlib.compress(WORDS * 40)
    cases = {"whole": content}
    for n in range(1, 17):
        cases[f"byte {n} from the end"] = content[:-n] + bytes([content[-n] ^ 1]) + content[len(content) - n + 1:]
    for n in range(1, 7):
        cases[f"{n} bytes cut off"] = content[:-n]
    for n in range(1, 4):
        cases[f"{n} wrong bytes for the checksum"] = content[:-4] + bytes(b ^ 0x55 for b in content[-4:])[:n]
        cases[f"the last of {n} is wrong"] = content[:-4] + content[-4:][:n - 1] + bytes([content[-5 + n] ^ 1])
    seen = set()
    for name, data in cases.items():
        whole = is_whole(data)
        seen.add(whole)
        (WORK / "a.pdf").write_bytes(sample().replace(b"<</Length %d>>\nstream\n%s" % (len(WORDS), WORDS), b"<</Filter/FlateDecode/Length %d>>\nstream\n%s" % (len(data), data)))
        run("encrypt", "a.pdf", "-o", "e.pdf", "--force", PDFBLOOD_PASSWORD=STRONG)
        r = run("decrypt", "e.pdf", "-o", "d.pdf", "--force", PDFBLOOD_PASSWORD=STRONG)
        check(f"{name}: decrypt", r.returncode == (0 if whole else 6) and (b"page 1: part of the page" in r.stderr) != whole, r)
        kept = Pdf((WORK / "d.pdf").read_bytes())
        check(f"{name}: decrypt keeps the bytes", kept.get(kept.trailer["Root"], "Pages", "Kids")[0] is not None and data in kept.bytes, len(data))
        for source, more in (("a.pdf", {}), ("e.pdf", {"PDFBLOOD_PASSWORD": STRONG})):
            r = run("compress", source, "-o", "c.pdf", "--force", "--for", "archive", **more)
            check(f"{name}: compress of {source}", r.returncode == 0 and (b"is damaged, and stays as it was" in r.stderr) != whole, r)
            if more:
                r = run("decrypt", "c.pdf", "-o", "c-open.pdf", "--force", **more)
                check(f"{name}: compress does not make it look whole", r.returncode == (0 if whole else 6), r)
            else:
                check(f"{name}: compress does not make it look whole", whole or data in (WORK / "c.pdf").read_bytes(), len(data))
    check("some are whole and some are not", seen == {True, False})


def group_missing():
    """A page whose content is not in the file, as when the end of a file is cut off: all commands that write it say so."""
    (WORK / "a.pdf").write_bytes(sample().replace(b"/Contents 4 0 R", b"/Contents 94 0 R"))
    for command, more in (("rotate", ["--by", "90"]), ("encrypt", []), ("compress", [])):
        r = run(command, "a.pdf", "-o", f"{command}.pdf", *more, **({"PDFBLOOD_PASSWORD": STRONG} if command == "encrypt" else {}))
        check(f"{command}: content that is not there", r.returncode == 6 and re.search(rb"1 object (of the file )?could not be read and is missing", r.stderr), r)


def group_many_signatures():
    """The work grows with the number of signatures in one object and not with its square. The catalog is packed, so that a small file has them."""
    if WINDOWS:
        raise NotHere("Windows does not tell the time of the processor in this way")
    import resource

    def work(command, source, out):
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        r = run(command, source, "-o", out, "--break-signatures", PDFBLOOD_PASSWORD=STRONG)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        check(f"many signatures: {command}", r.returncode == 0, (r.returncode, r.stderr[:300]))
        return after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime

    took = {}
    for n in (80_000, 320_000):
        catalog = b"<</Type/Catalog/Pages 2 0 R/X[" + b"<</ByteRange[0 1]/Contents<00>/R(a)>>" * n + b"]>>"
        packed = zlib.compress(b"1 0 " + catalog, 9)
        out = bytearray(b"%PDF-1.7\n")
        places = {}
        for num, body in ((2, b"<</Type/Pages/Kids[3 0 R]/Count 1>>"), (3, b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]>>"), (4, stream(b"/Type/ObjStm/N 1/First 4/Filter/FlateDecode", packed))):
            places[num] = len(out)
            out += b"%d 0 obj\n%s\nendobj\n" % (num, body)
        rows = b"\0\0\0\0\0\0" + b"\2" + (4).to_bytes(4, "big") + b"\0" + b"".join(b"\1" + places[k].to_bytes(4, "big") + b"\0" for k in (2, 3, 4)) + b"\1" + len(out).to_bytes(4, "big") + b"\0"
        at = len(out)
        out += b"5 0 obj\n%s\nendobj\nstartxref\n%d\n%%%%EOF\n" % (stream(b"/Type/XRef/Size 6/W[1 4 1]/Root 1 0 R", rows), at)
        (WORK / f"s{n}.pdf").write_bytes(out)
        check("many signatures: a small file", n < 100_000 or len(out) < 40_000, len(out))
        took[n] = [work(c, a, b) for c, a, b in (("encrypt", f"s{n}.pdf", f"e{n}.pdf"), ("decrypt", f"e{n}.pdf", f"d{n}.pdf"))]
        data = (WORK / f"e{n}.pdf").read_bytes()
        check("many signatures: all in the open", data.count(b"/Contents(\0)/R<") == n and b"/R(a)" not in data, (data.count(b"/Contents(\0)/R<"), data[data.index(b"ByteRange"):][:120]))
    # four times as many take 3 times the work on a quick computer; with a search for each it was 10 to 16 times
    for k, command in enumerate(("encrypt", "decrypt")):
        check(f"many signatures: {command} does not take the square", took[320_000][k] < 7 * took[80_000][k], took)


def raw_in_catalog(path):
    """What stands in the file itself as /Contents in the catalog."""
    data = path.read_bytes()
    at = data.rindex(b" obj\n", 0, data.index(b"/UR3"))
    return Parser(data, at + 5).value()["Perms"]["UR3"]["Contents"].hex()


def group_told():
    """What somebody has to know about a password or a file."""
    (WORK / "a.pdf").write_bytes(sample())
    for name, word, stored in (("wide", "ｆｏｕｒ wide words here", "four wide words here"), ("apart", "cafe\u0301 with accents apart", "café with accents apart"), ("blank", "words with\u00a0another blank", "words with another blank")):
        r = run("encrypt", "a.pdf", "-o", f"{name}.pdf", PDFBLOOD_PASSWORD=word)
        check(f"{name}: stored in another form", r.returncode == 0 and opened(WORK / f"{name}.pdf", stored) and b"as it was typed" in r.stderr and r.stderr.count(b"\n") == 1, r)
        check(f"{name}: opens as it was typed", b"a secret line" in run("text", f"{name}.pdf", PDFBLOOD_PASSWORD=word).stdout)
    check("nothing to tell", not run("encrypt", "a.pdf", "-o", "plain.pdf", PDFBLOOD_PASSWORD=WORD).stderr)
    # one bit of the content of the page, which has no checksum of its own
    data = bytearray((WORK / "a.pdf").read_bytes().replace(WORDS, zlib.compress(WORDS * 40)).replace(b"<</Length %d>>" % len(WORDS), b"<</Filter/FlateDecode/Length %d>>" % len(zlib.compress(WORDS * 40))))
    (WORK / "z.pdf").write_bytes(data)
    run("encrypt", "z.pdf", "-o", "ze.pdf", PDFBLOOD_PASSWORD=STRONG)
    data = bytearray((WORK / "ze.pdf").read_bytes())
    hit = next(m.end() for m in re.finditer(rb"/FlateDecode/Length \d+>>\nstream\n", data))
    # in the 16 bytes before the data proper: that changes this one bit of the page and no more. Elsewhere it would make 16 bytes of it random
    data[hit + 9] ^= 1
    page = bytearray(zlib.compress(WORDS * 40))
    page[9] ^= 1
    check("that bit does damage", not is_whole(page))
    (WORK / "hurt.pdf").write_bytes(data)
    good = run("decrypt", "ze.pdf", "-o", "good.pdf", PDFBLOOD_PASSWORD=STRONG)
    r = run("decrypt", "hurt.pdf", "-o", "hurt-d.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("a page that was changed", good.returncode == 0 and not good.stderr and r.returncode == 6 and b"page 1: part of the page" in r.stderr, (good, r))
    (WORK / "rights.pdf").write_bytes(sample(b"/Perms<</UR3 11 0 R>>", [b"<</Type/Sig/Filter/Adobe.PPKLite/ByteRange[0 1 2 3]/Contents<00>>>"]))
    for command in ("encrypt", "compress"):
        r = run(command, "rights.pdf", "-o", f"r-{command}.pdf", PDFBLOOD_PASSWORD=STRONG)
        check(f"{command}: usage rights", r.returncode == 0 and b"usage rights" in r.stderr, r)
    if not WINDOWS:
        run("encrypt", "a.pdf", "-o", "own.pdf", PDFBLOOD_PASSWORD=STRONG)
        for mode in (0o600, 0o640, 0o444):
            os.chmod(WORK / "own.pdf", mode)
            run("decrypt", "own.pdf", "-o", "mine.pdf", PDFBLOOD_PASSWORD=STRONG)
            got = (WORK / "mine.pdf").stat().st_mode & 0o777
            check(f"no more open than {mode:o}", got & ~(mode | 0o200) == 0 and got & 0o600 == 0o600, oct(got))
            os.remove(WORK / "mine.pdf")


def group_refused():
    """What is not written, and what is said about it."""
    form = b"/AcroForm<</SigFlags 3/Fields[11 0 R]>>"
    signed = sample(form, [b"<</FT/Sig/T(s)/V 12 0 R>>", b"<</Type/Sig/Filter/Adobe.PPKLite/ByteRange[0 1 2 3]/Contents<00112233>>>"])
    (WORK / "signed.pdf").write_bytes(signed)
    for command in ("encrypt", "decrypt", "compress"):
        r = run(command, "signed.pdf", "-o", "s.pdf", PDFBLOOD_PASSWORD=STRONG)
        check(f"{command}: a signed file", r.returncode == 2 and b"--break-signatures" in r.stderr and not (WORK / "s.pdf").exists(), r)
    r = run("encrypt", "signed.pdf", "-o", "s.pdf", "--break-signatures", PDFBLOOD_PASSWORD=STRONG)
    check("told to", r.returncode == 0 and b"signatures do not hold" in r.stderr and opened(WORK / "s.pdf", STRONG), r)
    (WORK / "field.pdf").write_bytes(sample(form, [b"<</FT/Sig/T(s)>>"]))
    r = run("encrypt", "field.pdf", "-o", "field-e.pdf", PDFBLOOD_PASSWORD=STRONG)
    check("a field that nobody has signed", r.returncode == 0 and not r.stderr, r)


def group_prompt():
    """What is typed on a terminal."""
    if WINDOWS:
        raise NotHere("windows_test.py prompt types in a console there")
    import pty
    import select

    def typed(args, answers):
        """What is on the terminal while the program asks and `answers` are typed."""
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(WORK)
            os.environ.pop("PDFBLOOD_PASSWORD", None)
            os.execv(BIN, [BIN, *args])
        shown, sent, end = b"", 0, time.time() + 30
        while time.time() < end:
            if select.select([fd], [], [], 0.1)[0]:
                try:
                    shown += os.read(fd, 4096)
                except OSError:
                    break
            if sent < len(answers) and shown.count(b": ") > sent:
                time.sleep(0.05)
                try:
                    os.write(fd, answers[sent])
                except OSError:  # macOS: nobody listens any more
                    pass
                sent += 1
        else:
            os.kill(pid, signal.SIGKILL)
        os.close(fd)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), shown

    (WORK / "a.pdf").write_bytes(sample())
    word = STRONG.encode()
    code, shown = typed(["encrypt", "a.pdf", "-o", "t.pdf"], [word + b"\r", word + b"\r"])
    check("asked for twice", code == 0 and shown.count(b"password") + shown.count(b"again") == 2 and word not in shown and opened(WORK / "t.pdf", STRONG), (code, shown))
    code, shown = typed(["encrypt", "a.pdf", "-o", "t2.pdf"], [b"one\r", b"other\r", word + b"\r", word + b"\r"])
    check("not the same", code == 0 and b"not the same" in shown and b"other" not in shown and opened(WORK / "t2.pdf", STRONG), (code, shown))
    code, shown = typed(["encrypt", "a.pdf", "-o", "t3.pdf"], [b"\x03"])
    check("given up", code == 5 and b"no password was given" in shown and not (WORK / "t3.pdf").exists(), (code, shown))
    code, shown = typed(["decrypt", "t.pdf", "-o", "t4.pdf"], [b"wrong\r", word + b"\r"])
    check("asked again", code == 0 and b"does not open" in shown and b"wrong" not in shown and (WORK / "t4.pdf").exists(), (code, shown))
    import termios

    def mode(terminal):
        """The settings of a terminal, without the note that macOS keeps among them: what was typed waits to be read again."""
        now = termios.tcgetattr(terminal)
        now[3] &= ~getattr(termios, "PENDIN", 0x20000000 if sys.platform == "darwin" else 0)
        return now

    # a shell has what it starts with `&` ignore the first, and `nohup` the second, and so would the program
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT, signal.SIGKILL):
        for whom in ("the first process", "the second", "both"):
            # nobody is left to do it
            if number == signal.SIGKILL and whom == "both":
                continue
            main, side = pty.openpty()
            before = mode(side)
            p = subprocess.Popen([BIN, "encrypt", "a.pdf", "-o", "t6.pdf"], cwd=WORK, stdin=side, stdout=side, stderr=side, start_new_session=True,
                                 env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")})
            shown, end = b"", time.time() + 10
            while b"password: " not in shown and time.time() < end:
                shown += os.read(main, 100)
            quiet = not mode(side)[3] & termios.ECHO
            if whom == "the second":
                os.kill(second_process(p.pid, 0), number)
            else:
                (os.killpg if whom == "both" else os.kill)(p.pid, number)
            p.wait(10)
            while mode(side) != before and time.time() < end:
                time.sleep(0.01)
            after = mode(side)
            check(f"the terminal after signal {number} to {whom}", quiet and after == before and (p.returncode in (-number, 128 + number) or number == signal.SIGKILL and p.returncode == 7), (quiet, p.returncode, after[3], before[3]))
            os.close(main)
            os.close(side)
    code, shown = typed(["decrypt", "t.pdf", "-o", "t5.pdf"], [b"a\r", b"b\r", b"c\r", b"d\r", b"e\r"])
    check("three tries", code == 5 and not (WORK / "t5.pdf").exists(), (code, shown))


def group_cipher():
    """The cipher of this test itself: FIPS 197, appendix C, and OpenSSL beside the plain one."""
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")
    for size, want in ((16, "69c4e0d86a7b0430d8cdb78070b4c55a"), (32, "8ea2b7ca516745bfeafc49904b496089")):
        key = bytes(range(size))
        for name, close, open_ in (("plainly", plainly_closed, plainly_opened), ("as used", close_chain, open_chain)):
            check(f"AES-{8 * size}, {name}", close(key, bytes(16), plain).hex() == want and open_(key, bytes(16), bytes.fromhex(want)) == plain)
        for n in (1, 2, 40):
            start, data = os.urandom(16), os.urandom(16 * n)
            closed = plainly_closed(key, start, data)
            check(f"AES-{8 * size}, {n} blocks, both", close_chain(key, start, data) == closed and open_chain(key, start, closed) == plainly_opened(key, start, closed) == data)
    print("lock tests: AES of " + ("OpenSSL, compared with the one written here" if LIBRARY else "this test"))


if __name__ == "__main__":
    groups = [k for k in globals() if k.startswith("group_")]
    # the longest first
    groups.sort(key=lambda g: g[6:] not in LONG)
    sys.exit(main("lock_test", "lock tests", groups, "group_"))
