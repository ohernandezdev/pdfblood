"""Tests of the functions that make new files, against the command. Only the standard library; run as test_pdfblood.py is."""

import hashlib
import io
import json
import os
import pathlib
import pickle
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
import unittest
import unittest.mock
import warnings
import zlib

import pdfblood
from test_pdfblood import case, many_pages


def holds(pdf: bytes, words: bytes) -> bool:
    """Whether a PDF has these words in its objects, which are packed."""
    for part in pdf.split(b"stream\n")[1:]:
        try:
            if words in zlib.decompressobj().decompress(part):
                return True
        except zlib.error:
            pass  # it is not packed this way
    return words in pdf


def form() -> bytes:
    """A form with a text field, a checkbox, a list of several values, and a field that cannot be written."""
    helvetica = b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"
    on = b"<</Type/XObject/Subtype/Form/BBox[0 0 10 10]/Length 14>>stream\n0 0 10 10 re f\nendstream"

    def widget(body: bytes, box: bytes) -> bytes:
        return b"<</Type/Annot/Subtype/Widget/P 3 0 R/F 4/Rect[%s]%s>>" % (box, body)

    objects = [
        b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R 5 0 R 6 0 R 7 0 R]/DA(/Helv 0 Tf 0 g)/DR<</Font<</Helv 8 0 R>>>>>>>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 300]/Annots[4 0 R 5 0 R 6 0 R 7 0 R]>>",
        widget(b"/FT/Tx/T(name)/TU(Your name)/MaxLen 20", b"10 270 150 290"),
        widget(b"/FT/Btn/T(agree)/AS/Off/AP<</N<</On 9 0 R>>>>", b"10 110 20 120"),
        widget(b"/FT/Ch/Ff 2097152/T(days)/Opt[(Mon)(Tue)(Wed)]", b"10 30 110 75"),
        widget(b"/FT/Tx/T(fixed)/Ff 1/V(as it is)", b"10 140 110 160"),
        helvetica,
        on,
    ]
    out = bytearray(b"%PDF-1.7\n")
    places = []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % p for p in places)
    return bytes(out + b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start))


def texts(source: pdfblood.Source) -> "list[str]":
    with pdfblood.open(source) as pdf:
        return [page.extract_text() for page in pdf.pages]


# letters outside ASCII, but none that macOS takes apart: a warning is an exception here
SECRET = "geheim ß und 文 lang genug"
OWNER = "the owner of it all"


def permissions(pdf: bytes) -> bytes:
    found = re.search(rb"/P (-?\d+)", pdf)
    assert found
    return found[1]


def line(n: int) -> str:
    return f"page {n} of the file"


class Test(unittest.TestCase):
    def setUp(self) -> None:
        catcher = warnings.catch_warnings()
        catcher.__enter__()
        self.addCleanup(catcher.__exit__, None, None, None)
        warnings.simplefilter("error")
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        # what the functions put in the folder for temporary files has to be gone too
        self.temporary = self.folder / "temporary"
        self.temporary.mkdir()
        old, tempfile.tempdir = tempfile.tempdir, str(self.temporary)
        self.addCleanup(setattr, tempfile, "tempdir", old)
        self.ten = self.folder / "ten.pdf"
        self.ten.write_bytes(many_pages(10))
        self.before = hashlib.sha256(self.ten.read_bytes()).digest()

    def tearDown(self) -> None:
        self.assertEqual(hashlib.sha256(self.ten.read_bytes()).digest(), self.before, "a source was changed")
        self.assertEqual(os.listdir(self.temporary), [])

    def command(self, *arguments: str, **more: str) -> bytes:
        run = subprocess.run([pdfblood.find_program(), *arguments], capture_output=True, cwd=self.folder, env={**os.environ, **more}, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    # ---- One PDF ----

    def test_same_as_the_command(self) -> None:
        two = case("A8-two-pages.pdf")
        ten = str(self.ten)
        for arguments, call in (
            (["merge", ten, "--pages", "2-4", two], lambda out: pdfblood.merge([(ten, [2, 3, 4]), two], out)),
            (["rotate", ten, "--by", "90", "--pages", "1,3"], lambda out: pdfblood.rotate(ten, 90, out, pages=[1, 3])),
            (["pages", ten, "--keep", "3,1-2"], lambda out: pdfblood.select_pages(ten, out, keep=[3, 1, 2])),
            (["pages", ten, "--drop", "4-"], lambda out: pdfblood.select_pages(ten, out, drop="4-")),
        ):
            with self.subTest(arguments[0]):
                self.command(*arguments, "-o", "want.pdf", "--force")
                want = (self.folder / "want.pdf").read_bytes()
                self.assertEqual(call(None), want)
                path = self.folder / f"{arguments[0]}{arguments[3]}.pdf"
                self.assertEqual(call(path), path)
                self.assertEqual(path.read_bytes(), want)

    def test_merge(self) -> None:
        ten = self.ten.read_bytes()
        with self.ten.open("rb") as file:
            out = pdfblood.merge([(ten, 1), (io.BytesIO(ten), "3"), (self.ten, [5, 4]), (file, range(7, 9))])
        self.assertEqual(texts(out), [line(n) for n in (1, 3, 5, 4, 7, 8)])
        for wrong in (str(self.ten), ten, self.ten):
            with self.assertRaises(TypeError):
                pdfblood.merge(wrong)  # type: ignore[arg-type]
        with self.assertRaises(pdfblood.UsageError):
            pdfblood.merge([])

    def test_rotate(self) -> None:
        with pdfblood.open(pdfblood.rotate(pdfblood.rotate(self.ten, 90, pages=2), 180)) as pdf:
            self.assertEqual([page.rotation for page in pdf.pages[:3]], [180, 270, 180])
        with self.assertRaises(ValueError):
            pdfblood.rotate(self.ten, 45)

    def test_select(self) -> None:
        self.assertEqual(texts(pdfblood.select_pages(self.ten, keep=[9, 2, 2])), [line(n) for n in (9, 2, 2)])
        self.assertEqual(texts(pdfblood.select_pages(self.ten, keep="z-8")), [line(n) for n in (10, 9, 8)])
        for wrong in ({}, {"keep": 1, "drop": 2}, {"keep": []}, {"keep": 11}, {"keep": 0}, {"keep": -1}):
            with self.subTest(wrong), self.assertRaises(pdfblood.UsageError):
                pdfblood.select_pages(self.ten, **wrong)

    def test_outputs(self) -> None:
        out = self.folder / "out.pdf"
        pdfblood.rotate(self.ten, 90, out)
        first = out.read_bytes()
        with self.assertRaises(FileExistsError) as caught:
            pdfblood.rotate(self.ten, 180, out)
        self.assertIsInstance(caught.exception, pdfblood.OutputExistsError)
        self.assertIn("overwrite=True", str(caught.exception))
        self.assertEqual(out.read_bytes(), first)
        pdfblood.rotate(self.ten, 180, str(out), overwrite=True)
        self.assertNotEqual(out.read_bytes(), first)
        with self.assertRaises(pdfblood.UsageError):
            pdfblood.rotate(self.ten, 90, self.ten, overwrite=True)
        with self.assertRaises(pdfblood.PdfbloodError):
            pdfblood.rotate(self.ten, 90, self.folder / "no" / "such" / "folder.pdf")
        here = os.getcwd()
        os.chdir(self.folder)
        try:
            self.assertEqual(pdfblood.rotate("ten.pdf", 90, "-"), pathlib.Path("-"))
            self.assertEqual(pathlib.Path("-").read_bytes(), first)
        finally:
            os.chdir(here)

    # ---- Several files ----

    def test_split(self) -> None:
        parts = pdfblood.split(self.ten, self.folder / "parts", every=4)
        self.assertEqual([(p["first_page"], p["last_page"]) for p in parts], [(1, 4), (5, 8), (9, 10)])
        self.assertEqual([p["output"].parent for p in parts], [self.folder / "parts"] * 3)
        self.assertEqual([p["output"].stat().st_size for p in parts], [p["bytes"] for p in parts])
        want = json.loads(self.command("split", "ten.pdf", "--every", "4", "-o", "want", "--json"))["files"]
        self.assertEqual([p["output"].name for p in parts], [os.path.basename(p["output"]) for p in want])
        held = pdfblood.split(self.ten.read_bytes(), ranges=["1-2", (9, 10)])
        self.assertEqual([texts(p["data"]) for p in held], [[line(1), line(2)], [line(9), line(10)]])
        self.assertEqual(len(pdfblood.split(self.ten, pages="3-5")), 3)
        with self.assertRaises(FileExistsError):
            pdfblood.split(self.ten, self.folder / "parts", every=4)
        with self.assertRaises(pdfblood.UsageError):
            pdfblood.split(self.ten, bookmarks=True)

    def test_odd_directory(self) -> None:
        directory = self.folder / "ñ 文\\ '\""
        if os.name == "nt":
            directory = self.folder / "ñ 文 '"
        for part in pdfblood.split(self.ten, directory, pages=[1, 2]):
            self.assertTrue(part["output"].is_file())
        for image in pdfblood.extract_images(case("E1-inline-grey.pdf"), directory):
            assert image["path"] is not None
            self.assertTrue(image["path"].is_file())

    def test_images(self) -> None:
        name = case("E1-inline-grey.pdf")
        want = json.loads(self.command("images", name, "-o", "want", "--json"))["images"]
        self.assertTrue(want)
        written = pdfblood.extract_images(name, self.folder / "images")
        held = pdfblood.extract_images(pathlib.Path(name).read_bytes())
        for one, two, three in zip(want, written, held):
            data = (self.folder / one.pop("path")).read_bytes()
            path = two.pop("path")  # type: ignore[misc]
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(three.pop("data"), data)  # type: ignore[misc]
            self.assertEqual((one, one), (two, three))
        self.assertEqual((len(written), len(held)), (len(want), len(want)))
        with self.assertRaises(FileExistsError):
            pdfblood.extract_images(name, self.folder / "images")
        with self.assertWarns(pdfblood.PdfbloodWarning):
            self.assertEqual(pdfblood.extract_images(name, min_size=(1000, 1000)), [])

    # ---- Forms ----

    def test_forms(self) -> None:
        path = self.folder / "form.pdf"
        path.write_bytes(form())
        found = pdfblood.read_form(path)
        self.assertEqual(found, json.loads(self.command("form", "form.pdf", "--json")))
        self.assertEqual([f["name"] for f in found["fields"]], ["name", "agree", "days", "fixed"])
        values = {"name": "José (1)", "agree": True, "days": ["Mon", "Wed"]}
        (self.folder / "values.json").write_text(json.dumps(values))
        want = self.command("form", "form.pdf", "--fill", "values.json", "-o", "-")
        self.assertEqual(pdfblood.fill_form(path, values), want)
        self.assertEqual(pdfblood.fill_form(form(), values), want)
        out = pdfblood.fill_form(path, values, self.folder / "filled.pdf")
        self.assertEqual(out.read_bytes(), want)

        def value_of(source: pdfblood.Source) -> dict:
            return {f["name"]: f["value"] for f in pdfblood.read_form(source)["fields"]}

        self.assertEqual(value_of(out), {"name": "José (1)", "agree": "On", "days": ["Mon", "Wed"], "fixed": "as it is"})
        # what was read can be changed and given back
        again = pdfblood.read_form(out)
        again["fields"][0]["value"] = "Ada"
        self.assertEqual(value_of(pdfblood.fill_form(out, again))["name"], "Ada")
        flat = pdfblood.fill_form(out, flatten=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(pdfblood.read_form(flat)["fields"], [])
            self.assertIn("José (1)", texts(flat)[0])

    def test_values_that_do_not_fit(self) -> None:
        out = self.folder / "out.pdf"
        with self.assertRaises(ValueError) as caught:
            pdfblood.fill_form(form(), {"name": "x" * 21, "nam": 1, "fixed": "other", "days": "Sun"}, out)
        self.assertEqual(caught.exception.code, "bad_value")
        for words in ("at most 20", 'no field "nam"', "fixed", "days"):
            self.assertIn(words, str(caught.exception))
        self.assertFalse(out.exists())

    # ---- Whole files anew ----

    def test_compress(self) -> None:
        ten, picture = str(self.ten), case("E1-inline-grey.pdf")
        for n, (name, options, arguments) in enumerate([
            (ten, {}, []), (ten, {"for_": "archive"}, ["--for", "archive"]), (picture, {"for_": "screen"}, ["--for", "screen"]),
            (ten, {"max_size": "5MB", "for_": "print"}, ["--max-size", "5MB", "--for", "print"]), (ten, {"max_size": 100_000}, ["--max-size", "100000"]),
        ]):  # fmt: skip
            with self.subTest(options):
                want = json.loads(self.command("compress", name, *arguments, "-o", f"want{n}.pdf", "--json"))
                del want["input"], want["output"], want["output_mark"]
                data = (self.folder / f"want{n}.pdf").read_bytes()
                self.assertEqual(pdfblood.compress(name, **options), {**want, "data": data})
                self.assertEqual(pdfblood.compress(pathlib.Path(name).read_bytes(), **options), {**want, "data": data})
                to = self.folder / f"got{n}.pdf"
                self.assertEqual(pdfblood.compress(name, to, **options), {**want, "output": to})
                self.assertEqual(to.read_bytes(), data)
                self.assertEqual(pdfblood.compress(name, dry_run=True, **options), want)
        with self.assertRaises(pdfblood.OutputExistsError):
            pdfblood.compress(ten, to)
        pdfblood.compress(ten, str(to), overwrite=True)
        # the command would put a file into it
        inside = self.folder / "folder"
        inside.mkdir()
        for call in (pdfblood.compress, pdfblood.decrypt, pdfblood.encrypt):
            with self.assertRaisesRegex(pdfblood.UsageError, "is a directory"):
                call(ten, inside, password=SECRET, overwrite=True)
        self.assertEqual(os.listdir(inside), [])
        with self.assertRaisesRegex(pdfblood.PdfbloodError, r"it still has \d+") as caught:
            pdfblood.compress(ten, max_size=300)
        self.assertEqual(caught.exception.code, "limit_exceeded")
        for wrong in ({"for_": "web"}, {"max_size": "big"}, {"max_size": 0}, {"max_size": 10, "for_": "archive"}, {"dry_run": True, "output": "x.pdf"}):
            with self.subTest(wrong), self.assertRaises(pdfblood.UsageError) as refused:
                pdfblood.compress(ten, **wrong)
            self.assertNotIn("--", str(refused.exception))
        # a file with a password keeps it
        locked = pdfblood.encrypt(ten, password=SECRET)
        with self.assertRaisesRegex(pdfblood.PasswordError, "^the document needs a password$"):
            pdfblood.compress(locked)
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "opens with the password that was given"):
            still = pdfblood.compress(locked, password=SECRET)
        self.assertIs(still["encrypted"], True)
        with self.assertRaises(pdfblood.PasswordError):
            pdfblood.open(still["data"])
        opened = pdfblood.compress(locked, password=SECRET, decrypt=True)
        self.assertNotIn("encrypted", opened)
        self.assertEqual(len(texts(opened["data"])), 10)

    def test_encrypt_and_decrypt(self) -> None:
        two = pathlib.Path(case("A8-two-pages.pdf"))
        want = texts(two)
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "was not encrypted"):
            self.assertEqual(pdfblood.decrypt(two), self.command("decrypt", str(two), "-o", "-"))
        n = 0
        for source in (str(two), two, two.read_bytes(), io.BytesIO(two.read_bytes())):
            for owner in (None, OWNER):
                n += 1
                file = self.folder / f"locked{n}.pdf"
                self.assertEqual(pdfblood.encrypt(source, file, password=SECRET, owner_password=owner), file)
                for locked in (file, file.read_bytes(), pdfblood.encrypt(source, password=SECRET, owner_password=owner)):
                    with self.assertRaises(pdfblood.PasswordError):
                        pdfblood.open(locked)
                    for password in (SECRET, owner) if owner else (SECRET,):
                        self.assertEqual(texts(pdfblood.decrypt(locked, password=password)), want)
                        n += 1
                        to = self.folder / f"open{n}.pdf"
                        self.assertEqual(pdfblood.decrypt(locked, str(to), password=password), to)
                        self.assertEqual(texts(to), want)
                    with self.assertRaisesRegex(pdfblood.PasswordError, "^the password does not open the document$"):
                        pdfblood.decrypt(locked, password="other")
                    with self.assertRaisesRegex(pdfblood.PasswordError, "^the document needs a password$"):
                        pdfblood.decrypt(locked)
                    with self.assertRaises(pdfblood.PasswordError):
                        pdfblood.encrypt(locked, password="another one that is long")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for password in (" blanks ", "-", "--force", "\"quoted\" \\ $HOME %PATH% `x`", "文書 пароль", "\U0001f511" * 8, "x" * 127, "#1"):
                self.assertEqual(texts(pdfblood.decrypt(pdfblood.encrypt(two, password=password), password=password)), want, password)
        # what the program would take for a password that was forgotten
        plain = two.read_bytes()
        for data, password in ((plain, "%PDF-1.7"), (b"junk\nand more\n" + plain, SECRET), (b"\n" + plain, " %PDF- x")):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                odd = pdfblood.encrypt(data, password=password, owner_password=OWNER)
                self.assertEqual(texts(pdfblood.decrypt(odd, password=password)), want)
                self.assertEqual(texts(pdfblood.compress(b"junk\n" + odd, password=password, decrypt=True)["data"]), want)
        for allow, option in (("none", "none"), ("all", "all"), (["print", "copy"], "print,copy"), ({"forms"}, "forms"), ([], "none")):
            like = self.command("encrypt", str(two), "--allow", option, "-o", "-", PDFBLOOD_PASSWORD=SECRET)
            self.assertEqual(permissions(pdfblood.encrypt(two, password=SECRET, allow=allow)), permissions(like), option)
        for wrong in ({"password": ""}, {"password": None}, {"password": "a\nb"}, {"password": "a\rb"}, {"password": "half \ud83d"}, {"password": SECRET, "owner_password": ""}, {"password": SECRET, "allow": ["prnt"]},
                      {"password": SECRET, "owner_password": SECRET, "allow": "none"}):  # fmt: skip
            with self.subTest(wrong), self.assertRaises(pdfblood.UsageError):
                pdfblood.encrypt(two, **wrong)
        for wrong in (5, b"x"):
            with self.assertRaises(TypeError):
                pdfblood.encrypt(two, password=wrong)  # type: ignore[call-overload]
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "easy to guess") as told:
            pdfblood.encrypt(two, password="1234")
        self.assertEqual(os.path.basename(told.filename), os.path.basename(__file__))
        # one password opens the file in both forms of its letters; with a second one there is no room for that, which is said
        word = "contraseña muy larga"
        locked = pdfblood.encrypt(two, password=word)
        for typed in (word, unicodedata.normalize("NFD", word)):
            self.assertEqual(texts(pdfblood.decrypt(locked, password=typed)), want)
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "Preview and Safari may not open it"):
            locked = pdfblood.encrypt(two, password=word, owner_password=OWNER)
        self.assertEqual(texts(pdfblood.decrypt(locked, password=word)), want)
        # that of the environment is not ours
        os.environ["PDFBLOOD_PASSWORD"] = SECRET
        self.addCleanup(os.environ.pop, "PDFBLOOD_PASSWORD", None)
        with self.assertRaises(pdfblood.PasswordError):
            pdfblood.decrypt(self.folder / "locked1.pdf")

    def test_a_password_is_seen_by_nobody(self) -> None:
        two, file = case("A8-two-pages.pdf"), self.folder / "locked.pdf"
        seen: "list[str]" = []
        real = subprocess.Popen.__init__

        def begin(process, arguments, **options):  # type: ignore[no-untyped-def]
            seen.append(repr((arguments, options)))
            real(process, arguments, **options)
            if sys.platform == "linux":
                for name in ("cmdline", "environ"):
                    seen.append(pathlib.Path(f"/proc/{process.pid}/{name}").read_bytes().decode("latin-1"))

        subprocess.Popen.__init__ = begin  # type: ignore[method-assign]
        self.addCleanup(setattr, subprocess.Popen, "__init__", real)
        both = {"password": SECRET, "owner_password": OWNER + " geheim"}
        pdfblood.encrypt(two, file, **both)
        locked = pdfblood.encrypt(pathlib.Path(two).read_bytes(), **both)
        self.assertNotIn(b"geheim", locked)
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter("always")
            seen.append(repr(pdfblood.compress(locked, password=SECRET)))
        seen += [str(n.message) for n in notes]
        for call in (
            lambda: pdfblood.encrypt(two, file, **both), lambda: pdfblood.encrypt(locked, **both), lambda: pdfblood.encrypt("none.pdf", **both), lambda: pdfblood.encrypt(b"no PDF", **both),
            lambda: pdfblood.encrypt(two, password=SECRET + "\n"), lambda: pdfblood.encrypt(two, password=SECRET + "\ud800"), lambda: pdfblood.encrypt(two, password=SECRET + "\t"),
            lambda: pdfblood.encrypt(two, password=SECRET * 9), lambda: pdfblood.encrypt(two, allow="x", **both), lambda: pdfblood.encrypt(two, self.folder / "no" / "folder.pdf", **both),
            lambda: pdfblood.decrypt(locked, password=SECRET + "!"), lambda: pdfblood.compress(locked, password=SECRET + "!"), lambda: pdfblood.compress(locked, password=SECRET, max_size=9),
            lambda: pdfblood.compress(locked, password=SECRET, max_size=9, for_="archive"),
        ):  # fmt: skip
            try:
                call()
            except (pdfblood.PdfbloodError, OSError) as error:
                # also with the variables of the frames, which some programs write into their logs
                said = traceback.TracebackException.from_exception(error, capture_locals=True)
                inside = [frame for frame in said.stack if os.path.dirname(frame.filename).endswith("pdfblood")]
                seen += [str(said), repr(error)] + [repr(frame.locals) for frame in inside]
                self.assertTrue(inside)
                self.assertIsNone(error.__context__)
            else:
                self.fail("no exception")
        self.assertGreater(len(seen), 60)
        for text in seen:
            self.assertNotIn("geheim", text)

    def test_personal_data_is_that_of_the_command(self) -> None:
        names = self.folder / "names.txt"
        names.write_text("Cable\nAnn\n")
        found = 0

        def command(*arguments: object) -> bytes:
            return subprocess.run([pdfblood.find_program(), *map(str, arguments)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout

        warnings.simplefilter("ignore")
        for name in ("A26-accounts.pdf", "A3-invoice.pdf", "A1-statement.pdf", "A8-two-pages.pdf"):
            file = case(name)
            data = pathlib.Path(file).read_bytes()
            searches = [
                ({}, []), ({"profile": "court", "sure": "low"}, ["--profile", "court", "--sure", "low"]), ({"texts": ["Cable", "Ann"], "unexplained": True}, ["--text-file", names, "--strict"]),
                ({"types": ["name", "date"], "show": True, "pages": 1}, ["--types", "name,date", "--show", "--pages", "1"]),
            ]  # fmt: skip
            for options, arguments in searches:
                want = json.loads(command("pii", file, *arguments, "--json"))
                want.pop("input", None)
                for source in (file, data, io.BytesIO(data)):
                    got = pdfblood.pii(source, **options)
                    got.pop("input", None)  # type: ignore[typeddict-item]
                    self.assertEqual(got, want)
                    found += len(got["findings"])
            removals = [
                ({"texts": ["Cable", "Ann"]}, ["--text-file", names]), ({"profile": "all", "sure": "low", "mark": "label"}, ["--profile", "all", "--sure", "low", "--mark", "label"]),
                ({"areas": [(1, (0, 0, 200, 200))], "under_boxes": True, "mark": "GONE"}, ["--area", "1:0,0,200,200", "--under-boxes", "--mark", "GONE"]),
            ]  # fmt: skip
            for options, arguments in removals:
                whole = command("redact", file, *arguments, "-o", "-")
                self.assertGreater(len(whole), 500)
                for source in (file, data, io.BytesIO(data)):
                    new = pdfblood.redact(source, draft=True, **options)
                    self.assertEqual(new["draft"] if new["needs_review"] else new["data"], whole)
        self.assertGreater(found, 5)

    def test_tag(self) -> None:
        doubts = "signs cut raised right_to_left table fields heads merged rows joined place order words borders numbers unread shapes lost".split()
        picture = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNgaGA48B8ABIUCQKUi1hUAAAAASUVORK5CYII="
        text = "The harbour of the old town was built in the year in which the river changed its course, and boats lay on the open beach before that time."

        def make(more: str) -> bytes:
            return pdfblood.from_html(f'<!DOCTYPE html><html lang="en"><title>The harbour</title><h1>The harbour</h1><p>{text}</p>{more}</html>'.encode())

        plain, asks = make(""), make(f'<p><img src="{picture}" width="90" height="90"></p><p>{text}</p>')
        output, aside = self.folder / "tagged.pdf", self.folder / "look.pdf"
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            done = pdfblood.tag(plain)
            self.assertEqual((done["needs_review"], done["checker"], done["refused"], done["copied"], done["bytes"]), (False, "passes", [], False, len(done["data"])))
            self.assertTrue(not {"draft", "output", "open", "look_at", "input"} & set(done))
            again = pdfblood.tag(done["data"])
            self.assertEqual((again["copied"], again["checker"], again["data"]), (True, None, done["data"]))
            for to, options in ((None, {}), (output, {}), (None, {"draft": False})):
                with self.assertRaises(pdfblood.NeedsReviewError) as raised:
                    pdfblood.tag(asks, to, **options)  # type: ignore[call-overload]
                error = raised.exception
                self.assertEqual((error.code, error.command, error.marks, error.not_found), ("needs_review", "tag", 0, []))
                for word in ("1 question is open", "no new file", "`alt`", "draft", "not to be sent"):
                    self.assertIn(word, str(error))
                self.assertNotRegex(str(error), r"harbour|\.pdf|removed")
                first = error.look[0]
                self.assertEqual((first["why"], first["number"], first["page"], first["kind"], len(first["boxes"])), ("picture", 1, 1, "error", 1))
                other = pickle.loads(pickle.dumps(error))
                self.assertEqual((other.command, other.look, other.input_sum, str(other)), ("tag", error.look, error.input_sum, str(error)))
                self.assertRegex(error.input_sum or "", "^[0-9a-f]{16}$")
                # and the way from the error to the answers is as safe as that from a result
                self.assertFalse(pdfblood.tag(asks, alt={1: "A square"}, input_sum=error.input_sum)["needs_review"])
                self.assertFalse(output.exists())
        output.write_bytes(b"older")
        with self.assertRaisesRegex(pdfblood.NeedsReviewError, "is an older one"):
            pdfblood.tag(asks, output, overwrite=True)
        dry = pdfblood.tag(asks, dry_run=True)
        self.assertTrue(dry["needs_review"] and dry["look"][0]["number"] == 1 and not {"data", "draft", "bytes"} & set(dry))
        kept = pdfblood.tag(pdfblood.tag(asks, alt={1: "A square"}, input_sum=dry["input_sum"])["data"], replace=True, dry_run=True)
        self.assertEqual(kept["descriptions_kept"], 1)
        with self.assertRaises(pdfblood.NeedsReviewError) as raised:
            pdfblood.tag(plain, alt={1: "A square"}, input_sum=dry["input_sum"])
        self.assertTrue(any(one["why"] == "unused" for one in raised.exception.look) and "A square" not in repr(raised.exception.look))
        self.assertFalse(pdfblood.tag(asks, alt={1: ""})["needs_review"])
        for words in ('Ein \\ud800 "Haus" \U0001f3e0 港\\', "a\nb"):
            self.assertEqual(" ".join((pdfblood.tag(plain, title=words)["title"] or "").split()), " ".join(words.split()))
        got = pdfblood.tag(asks, output, overwrite=True, draft=True)
        self.assertTrue(got["needs_review"] and "output" not in got and got["bytes"] == len(got["draft"]) and output.read_bytes() == b"older")  # type: ignore[typeddict-item]
        put = pdfblood.tag(asks, output, overwrite=True, draft_output=aside)
        self.assertTrue(put["draft_output"] == aside and aside.read_bytes() == got["draft"] and output.read_bytes() == b"older")  # type: ignore[typeddict-item]
        with self.assertRaises(pdfblood.OutputExistsError):
            pdfblood.tag(asks, draft_output=aside)
        # a file that is cut at its end, and has nothing else to look at: only the program knows that, and the older file stays all the same
        cut, second = plain[:-60], self.folder / "look2.pdf"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with self.assertRaisesRegex(pdfblood.NeedsReviewError, "only a draft.* is an older one") as raised:
                pdfblood.tag(cut, output, overwrite=True)
            first = raised.exception.look[0]
            self.assertTrue((first["why"], first["kind"]) == ("other", "error") and isinstance(first["code"], str))
            self.assertNotRegex(str(raised.exception), "`(alt|accept)`")
            part = pdfblood.tag(cut, output, overwrite=True, draft=True)
            put = pdfblood.tag(cut, output, overwrite=True, draft_output=second)
            self.assertTrue(part["needs_review"] and put["needs_review"] and "output" not in part and "output" not in put)
            self.assertEqual(part["draft"], second.read_bytes())  # type: ignore[typeddict-item]
            # why nothing was made is said by itself, whatever is damaged
            with self.assertRaises(pdfblood.OutputExistsError):
                pdfblood.tag(cut, draft_output=second)
        # answers for a file that has tags are not passed over, and its sum can be given back
        sound = pdfblood.tag(plain)["data"]
        with self.assertRaisesRegex(pdfblood.NeedsReviewError, "has tags already.*`replace=True`") as raised:
            pdfblood.tag(sound, output, overwrite=True, title="Another", alt={7: "x"})
        self.assertEqual([one["why"] for one in raised.exception.look], ["unused", "unused"])
        self.assertEqual(output.read_bytes(), b"older")
        known = pdfblood.tag(sound, dry_run=True)["input_sum"]
        self.assertRegex(known or "", "^[0-9a-f]{16}$")
        self.assertTrue(pdfblood.tag(sound, input_sum=known, accept=None)["copied"])
        # a font that is not in the file: nobody can answer that, so there is a file, and it cannot be overlooked
        paper = case("A3-invoice.pdf")
        for _ in range(2):
            with self.assertWarnsRegex(pdfblood.PdfbloodWarning, r"does not pass PDF/UA: .*is not in the file \(page 1\)"):
                done = pdfblood.tag(paper, lang="en", title="T", accept=doubts)
            self.assertEqual((done["needs_review"], done["checker"]), (False, "refused"))
            self.assertTrue(any(one["pages"] == [1] and one["reason"] for one in done["refused"]))
        gone = self.folder / "gone.pdf"
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with self.assertRaises(pdfblood.PdfbloodWarning):
                pdfblood.tag(paper, gone, lang="en", title="T", accept=doubts)
        self.assertFalse(gone.exists())
        for wrong, kind in (({"alt": {1: 5}}, TypeError), ({"alt": ["x"]}, TypeError), ({"accept": 5}, TypeError), ({"alt": {"1": "x"}}, pdfblood.UsageError), ({"alt": {9: "x"}}, pdfblood.UsageError), ({"lang": "no such"}, pdfblood.UsageError), ({"lang": 5}, TypeError), ({"accept": ["nope"]}, pdfblood.UsageError),
                            ({"accept": "order"}, TypeError), ({"title": "x\ud800"}, pdfblood.UsageError), ({"replace": "no"}, TypeError), ({"dry_run": True, "draft": True}, pdfblood.UsageError), ({"draft": True, "draft_output": aside}, pdfblood.UsageError),
                            ({"output": output, "dry_run": True}, pdfblood.UsageError), ({"output": output, "draft_output": output, "overwrite": True}, pdfblood.UsageError)):  # fmt: skip
            with self.subTest(wrong=wrong), self.assertRaises(kind) as failed:
                pdfblood.tag(asks, **wrong)  # type: ignore[call-overload]
            self.assertNotRegex(str(failed.exception), "--|file with answers")
        locked = pdfblood.encrypt(plain, password=SECRET)
        with self.assertRaises(pdfblood.PasswordError):
            pdfblood.tag(locked)
        self.assertTrue(pdfblood.tag(locked, password=SECRET)["encrypted"])

    def test_redact(self) -> None:
        file, out = case("A3-invoice.pdf"), self.folder / "out.pdf"

        def text(source: object) -> str:
            with pdfblood.open(source) as pdf:  # type: ignore[arg-type]
                return "".join(page.extract_text() for page in pdf.pages)

        self.assertIn("Cable", text(file))
        done = pdfblood.redact(file, out, texts=["Cable"])
        self.assertEqual((done["output"], done["needs_review"], done["marks"], done["look"]), (out, False, 1, []))
        self.assertNotIn("data", done)
        self.assertNotIn("Cable", text(out))
        with self.assertRaises(pdfblood.OutputExistsError):
            pdfblood.redact(file, out, texts=["Cable"])
        self.assertEqual(pdfblood.redact(file, out, texts=iter(["Cable"]), overwrite=True)["output"], out)
        out.unlink()
        accounts = case("A26-accounts.pdf")
        finds = pdfblood.pii(accounts, sure="low")
        self.assertTrue(finds["findings"])
        self.assertGreater(pdfblood.redact(accounts, finds=finds)["marks"], 0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(pdfblood.redact(accounts, finds={**finds, "findings": []}, areas=[(1, (0, 0, 9, 9))], dry_run=True)["marks"], 1)
        # a filter that leaves nothing is no order to give the paper back as it is
        with self.assertRaisesRegex(pdfblood.UsageError, "finds has no findings"):
            pdfblood.redact(accounts, finds={**finds, "findings": []})
        with self.assertRaisesRegex(pdfblood.UsageError, "of another file; make it anew with `pii`"):
            pdfblood.redact(file, finds=finds)
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "number 2 in the order given"):
            pdfblood.redact(file, texts=["Cable", "Nobody\nAtall", "Cable"])
        # a list in a file can begin with a heading, and one of Python never does
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for word, count in (("Item", 2), ("Name", 1), ("Last name, First name", 1)):
                self.assertEqual(pdfblood.pii(file, texts=[word, "Cable"]).get("not_found", []), [] if count == 2 else [1])
                self.assertEqual(pdfblood.redact(file, texts=[word, "Cable"], dry_run=True)["marks"], count)
        locked = pdfblood.encrypt(file, password=SECRET)
        for call in (pdfblood.redact, pdfblood.pii):
            with self.assertRaises(pdfblood.PasswordError):
                call(locked, texts=["Cable"])  # type: ignore[operator]
            for texts in ("Cable", b"Cable", [5], [None], {"patient": "Cable"}):
                with self.assertRaises(TypeError):
                    call(file, texts=texts)  # type: ignore[operator]
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "the output is not"):
            opened = pdfblood.redact(locked, texts=["Cable"], password=SECRET)["data"]
        self.assertNotIn("Cable", text(opened))
        wrong = [
            {}, {"texts": []}, {"texts": ["Cable", " "]}, {"texts": ["x\ud800"]}, {"types": ["nope"]}, {"profile": "nope"}, {"texts": ["Cable"], "keep_last": 9},
            {"areas": [(1, (1, 2))]}, {"areas": [(9, (1, 2, 3, 4))]}, {"texts": ["Cable"], "dry_run": True, "output": out},
        ]  # fmt: skip
        for options in wrong:
            with self.assertRaises(pdfblood.UsageError, msg=str(options)):
                pdfblood.redact(file, **options)  # type: ignore[call-overload]
        with self.assertRaises(TypeError):
            pdfblood.redact(file, finds={"findings": [object()]})
        self.assertFalse(out.exists())

    def test_a_file_that_a_person_has_to_look_at_first_is_no_result(self) -> None:
        file, out, drafts = case("A8-two-pages.pdf"), self.folder / "new.pdf", self.folder / "drafts"
        texts = ["Ann Members"]
        drafts.mkdir()

        def fails(*words: str, source: object = file, **options: object) -> None:
            with warnings.catch_warnings(record=True) as told:
                warnings.simplefilter("always")
                with self.assertRaises(pdfblood.NeedsReviewError) as caught:
                    pdfblood.redact(source, texts=texts, **options)  # type: ignore[call-overload]
            # the exception says it all
            self.assertEqual(told, [])
            error = caught.exception
            self.assertIsInstance(error, pdfblood.PdfbloodError)
            self.assertEqual(error.code, "needs_review")
            self.assertRegex(str(error), "^[1-9][0-9]* places? on pages 1 and 2 ")
            for word in ("draft", "no new file", *words):
                self.assertIn(word, str(error))
            # names of files can be names of people
            self.assertNotIn(".pdf", str(error))
            self.assertIn("alone", [one["why"] for one in error.look])
            self.assertEqual((error.marks, error.not_found), (0, [1]))
            self.assertTrue(error.notes)
            # whole for another process, and with nothing of the paper
            again = pickle.loads(pickle.dumps(error))
            self.assertEqual((type(again), str(again), again.code, again.look, again.marks, again.notes, again.not_found), (type(error), str(error), error.code, error.look, 0, error.notes, [1]))
            said = traceback.TracebackException.from_exception(error, capture_locals=True)
            inside = [frame for frame in said.stack if os.path.dirname(frame.filename).endswith("pdfblood")]
            for text in [str(said), repr(vars(error))] + [repr(frame.locals) for frame in inside]:
                self.assertNotRegex(text, r"%PDF|Members|Ann\b")

        data = pathlib.Path(file).read_bytes()
        for source in (file, data):
            fails(source=source)
        fails("add what has to go", "not to be sent", output=out)
        self.assertEqual([one.name for one in self.folder.rglob("*.pdf")], ["ten.pdf"])
        # an older file is the caller's, and stays
        out.write_bytes(b"older")
        fails("is an older one", output=out, overwrite=True)
        self.assertEqual(out.read_bytes(), b"older")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with self.assertRaises(pdfblood.NeedsReviewError):
                pdfblood.redact(file, out, texts=texts, overwrite=True)

        # who asks for a draft gets one, under a name of its own
        warnings.simplefilter("ignore")
        want = subprocess.run([pdfblood.find_program(), "redact", file, "--text", texts[0], "-o", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
        for number, to in enumerate((None, out)):
            got = pdfblood.redact(file, to, texts=texts, draft=True, overwrite=to is not None)
            self.assertEqual((got["needs_review"], got["draft"], got["bytes"]), (True, want, len(want)))  # type: ignore[typeddict-item]
            self.assertFalse({"data", "output", "draft_output"} & set(got))
            aside = drafts / f"{number}.pdf"
            put = pdfblood.redact(file, to, texts=texts, draft_output=aside, overwrite=to is not None)
            self.assertEqual((put["needs_review"], put["draft_output"], aside.read_bytes()), (True, aside, want))  # type: ignore[typeddict-item]
            self.assertFalse({"data", "output", "draft"} & set(put))
            with self.assertRaises(pdfblood.OutputExistsError):
                pdfblood.redact(file, texts=texts, draft_output=aside)
            # one that comes to nothing after all leaves none
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                with self.assertRaises(pdfblood.PartialWarning):
                    pdfblood.redact(file, texts=texts, draft_output=drafts / "gone.pdf")
                with self.assertRaises(pdfblood.PartialWarning):
                    pdfblood.redact(file, texts=texts, draft=True)
            self.assertFalse((drafts / "gone.pdf").exists())
        self.assertEqual(out.read_bytes(), b"older")
        # a file with nothing to look at goes to where it was to go, whatever was said of drafts
        invoice = case("A3-invoice.pdf")
        for more in ({"draft": True}, {"draft_output": drafts / "none.pdf"}):
            done = pdfblood.redact(invoice, out, texts=["Cable"], overwrite=True, **more)  # type: ignore[call-overload]
            self.assertEqual((done["needs_review"], done["output"], "draft" in done or "draft_output" in done), (False, out, False))
            self.assertEqual(pdfblood.redact(invoice, texts=["Cable"], **more)["data"], out.read_bytes())  # type: ignore[call-overload]
        self.assertFalse((drafts / "none.pdf").exists())
        # drafts have a place of their own
        out.unlink()
        copy = self.folder / "paper.pdf"
        copy.write_bytes(data)
        same = [out, f"{self.folder}{os.sep}.{os.sep}new.pdf", drafts / ".." / "new.pdf", copy]
        if os.name != "nt":
            (self.folder / "link").symlink_to(self.folder)
            (self.folder / "other.pdf").symlink_to(copy)
            same += [self.folder / "link" / "new.pdf", self.folder / "other.pdf"]
        for place in same:
            with self.assertRaises(pdfblood.UsageError, msg=str(place)) as refused:
                pdfblood.redact(copy, out, texts=texts, draft_output=place, overwrite=True)
            self.assertNotRegex(str(refused.exception), "--draft|-o ")
        self.assertEqual((out.exists(), copy.read_bytes()), (False, data))
        for wrong in ({"draft": True, "draft_output": "x.pdf"}, {"dry_run": True, "draft": True}, {"dry_run": True, "draft_output": "x.pdf"}):
            with self.assertRaises(pdfblood.UsageError):
                pdfblood.redact(file, texts=texts, **wrong)  # type: ignore[call-overload]
        # the reason that counts is the one for which there is no file
        with self.assertRaises(pdfblood.PdfbloodError) as caught:
            pdfblood.redact(file, texts=texts, draft_output=self.folder / "no" / "folder.pdf")
        self.assertNotEqual(caught.exception.code, "unsupported_feature")
        self.assertNotIn("surname", str(caught.exception))
        for wrong in ("1M", "x"):
            for call in (pdfblood.redact, pdfblood.pii):
                with self.assertRaises(pdfblood.UsageError):
                    call(file, texts=texts, max_memory=wrong)  # type: ignore[operator]
        dry = pdfblood.redact(file, texts=texts, dry_run=True, max_memory="512M")
        # whether something is left is known only of a finished file
        self.assertTrue(dry["look"])
        self.assertFalse({"needs_review", "data", "draft", "bytes"} & set(dry))

    @unittest.skipIf(os.name == "nt", "it is a script for a shell")
    def test_a_program_that_was_ended_says_so(self) -> None:
        old = os.environ.get("PDFBLOOD_BINARY")
        self.addCleanup(lambda: os.environ.pop("PDFBLOOD_BINARY") if old is None else os.environ.__setitem__("PDFBLOOD_BINARY", old))
        for end in ("kill -KILL $$", "exit 137"):
            program = self.folder / "ended"
            program.write_text(f"#!/bin/sh\ncat > /dev/null\necho 'pdfblood: error[unsupported_feature]: the surname of a name still stands alone' >&2\n{end}\n")
            program.chmod(0o755)
            os.environ["PDFBLOOD_BINARY"] = str(program)
            for call in (lambda: pdfblood.redact(many_pages(1), texts=["x"]), lambda: pdfblood.pii(many_pages(1)), lambda: pdfblood.rotate(many_pages(1), 90)):
                with self.assertRaisesRegex(pdfblood.PdfbloodError, "ended by signal 9") as caught:
                    call()
                self.assertEqual((caught.exception.code, "surname" in str(caught.exception)), ("internal_error", False))

    def test_texts_that_are_found_nowhere_are_told_for_each_call(self) -> None:
        file = case("A3-invoice.pdf")
        with warnings.catch_warnings(record=True) as told:
            # as Python begins: once for each line of code
            warnings.simplefilter("default")
            for _ in range(3):
                got = pdfblood.redact(file, texts=["Cable", "Nobody Atall", "Cable", "Noone Atall"])
                self.assertEqual((got["not_found"], got["needs_review"]), ([2, 4], False))
        self.assertEqual(len([one for one in told if "found nowhere" in str(one.message)]), 3)
        self.assertEqual({one.filename for one in told}, {__file__})
        self.assertEqual(pdfblood.redact(file, texts=["Cable"])["not_found"], [])

    def test_values_of_the_wrong_kind(self) -> None:
        file = case("A3-invoice.pdf")
        for name in ("unexplained", "everywhere", "under_boxes", "keep_places", "dry_run", "draft", "overwrite"):
            for value in ("no", 1, None):
                with self.assertRaisesRegex(TypeError, f"{name} is True or False"):
                    pdfblood.redact(file, texts=["Cable"], **{name: value})  # type: ignore[call-overload]
        with self.assertRaisesRegex(TypeError, "show is True or False"):
            pdfblood.pii(file, show="no")  # type: ignore[arg-type]
        for name in ("type", "find", "area", "underBoxes", "strict"):
            for call in (pdfblood.redact, pdfblood.pii):
                with self.assertRaisesRegex(TypeError, name):
                    call(file, texts=["Cable"], **{name: 1})  # type: ignore[operator]

    def test_which_word_it_is_as_a_place_in_the_text_that_was_given(self) -> None:
        file = case("A8-two-pages.pdf")
        warnings.simplefilter("ignore")
        # blanks at the beginning, letters beyond the first 65,536, and the end of a line
        for before in ("", "  ", "\t\u00a0", "\n", "\ufeff", " \ufeff ", "\x1c", "\U0001f511 ", " \U0001f511\U00020000 "):
            texts = ["Nobody Atall", before + "Ann Members "]
            words = [word for one in pdfblood.redact(file, texts=texts, draft=True)["look"] for word in one.get("words", []) if word["text"] == 2]
            self.assertTrue(words)
            for word in words:
                self.assertIn(texts[word["text"] - 1][word["from"] : word["to"]], ("Ann", "Members", "Ann Members"))

    @unittest.skipIf(os.name == "nt", "it is a script for a shell")
    def test_the_status_is_the_judge_of_a_review(self) -> None:
        # programs that end with 6 and explain it badly or not at all
        warning = '{"why":"width","kind":"warning","code":null,"page":1,"in":"page","text":"w"}'
        old = os.environ.get("PDFBLOOD_BINARY")
        self.addCleanup(lambda: os.environ.pop("PDFBLOOD_BINARY") if old is None else os.environ.__setitem__("PDFBLOOD_BINARY", old))
        warnings.simplefilter("ignore")
        cases = [
            ("[]", "", 6, True, ["other"]), ("[]", "error[unsupported_feature]: another language", 6, True, ["other"]),
            (f"[{warning}]", "warning: w", 6, True, ["width", "other"]), (f"[{warning}]", "warning: w", 0, False, ["width"]),
        ]  # fmt: skip
        for number, (look, said, status, review, whys) in enumerate(cases):
            program = self.folder / f"says{number}"
            report = '{"bytes":13,"pages":1,"marks":1,"marked_pages":[],"types":{},"covers":[],"notes":["n"],"look":%s}' % look
            program.write_text("#!/bin/sh\ncat > /dev/null\nprintf '%s' '%PDF-made up.'\n" + (f"echo 'pdfblood: {said}' >&2\n" if said else "") + f"echo '{report}' >&2\nexit {status}\n")
            program.chmod(0o755)
            os.environ["PDFBLOOD_BINARY"] = str(program)
            got = pdfblood.redact(many_pages(1), texts=["x"], draft=True)
            self.assertEqual((got["needs_review"], "draft" in got, "data" in got), (review, review, not review))
            self.assertEqual([one["why"] for one in got["look"]], whys)
            self.assertTrue(all(one["text"] for one in got["look"]))
            if review:
                with self.assertRaises(pdfblood.NeedsReviewError):
                    pdfblood.redact(many_pages(1), texts=["x"])

    def test_a_text_to_remove_is_seen_by_nobody(self) -> None:
        file = case("A3-invoice.pdf")
        texts = ["Cable", "Zyxw Vutsr"]
        seen: "list[str]" = []
        real = subprocess.Popen.__init__

        def begin(process, arguments, **options):  # type: ignore[no-untyped-def]
            seen.append(repr((arguments, options)))
            real(process, arguments, **options)
            if sys.platform == "linux":
                for name in ("cmdline", "environ"):
                    seen.append(pathlib.Path(f"/proc/{process.pid}/{name}").read_bytes().decode("latin-1"))

        subprocess.Popen.__init__ = begin  # type: ignore[method-assign]
        self.addCleanup(setattr, subprocess.Popen, "__init__", real)
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter("always")
            for source in (file, pathlib.Path(file).read_bytes()):
                seen.append(repr(pdfblood.redact(source, texts=texts)))
                seen.append(repr(pdfblood.pii(source, texts=texts)))
        self.assertTrue(notes)
        seen += [str(n.message) for n in notes]
        warnings.simplefilter("error")
        calls = [
            lambda: pdfblood.redact(file, texts=[*texts, " "]), lambda: pdfblood.redact(file, texts=[*texts, 5]), lambda: pdfblood.redact(file, texts="Zyxw"), lambda: pdfblood.redact(file, texts=["Zyxw\ud800"]),
            lambda: pdfblood.redact(file, texts=texts, keep_last=9), lambda: pdfblood.redact(file, self.folder / "no" / "folder.pdf", texts=texts), lambda: pdfblood.redact(file, self.folder, texts=texts),
            lambda: pdfblood.redact(file, texts=texts), lambda: pdfblood.pii(file, texts=texts), lambda: pdfblood.redact(b"no PDF", texts=texts), lambda: pdfblood.pii("none.pdf", texts=texts),
            lambda: pdfblood.redact(file, texts=["Last name, First name", *texts]), lambda: pdfblood.pii(file, texts=[*texts, 5]), lambda: pdfblood.redact(file, finds={"findings": ["Zyxw", object()]}),
        ]  # fmt: skip
        for call in calls:
            try:
                call()
            except (pdfblood.PdfbloodError, pdfblood.PdfbloodWarning, OSError, TypeError) as error:
                said = traceback.TracebackException.from_exception(error, capture_locals=True)
                inside = [frame for frame in said.stack if os.path.dirname(frame.filename).endswith("pdfblood")]
                seen += [str(said), repr(error)] + [repr(frame.locals) for frame in inside]
                self.assertTrue(inside)
            else:
                self.fail("no exception")
        self.assertGreater(len(seen), 40)
        for text in seen:
            self.assertNotRegex(text, "Zyxw|Vutsr")

    def test_a_call_that_fails_leaves_no_new_file(self) -> None:
        two, out = case("A8-two-pages.pdf"), self.folder / "out.pdf"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            locked = pdfblood.encrypt(many_pages(3, damaged=2), password=SECRET)
        # warnings are exceptions here, and come when the file is complete
        for there in (False, True):
            for damaged, call in (
                (True, lambda: pdfblood.decrypt(locked, out, password=SECRET, overwrite=True)),
                (False, lambda: pdfblood.encrypt(two, out, password="1234", overwrite=True)),
                (False, lambda: pdfblood.compress(locked, out, password=SECRET, overwrite=True)),
                (False, lambda: pdfblood.redact(two, texts=["Ann Members"], draft_output=out, overwrite=True)),
            ):
                if there:
                    out.write_bytes(b"what was there")
                with self.assertRaises(pdfblood.PdfbloodWarning):
                    call()
                if there:
                    # where something is missing it stays (`compress` leaves the damaged data as they were, so nothing is); else it is gone when the warning comes, and then a whole file is better than none
                    self.assertEqual(out.read_bytes()[:5], b"what " if damaged else b"%PDF-")
                    out.unlink()
                self.assertFalse(out.exists())

        # another file has its name by the time that the call fails
        def other(*_: object, **__: object) -> None:
            new = self.folder / "other"
            new.write_bytes(b"x" * out.stat().st_size)
            new.replace(out)
            raise KeyboardInterrupt

        with warnings.catch_warnings(), self.assertRaises(KeyboardInterrupt):
            warnings.simplefilter("always")
            warnings.showwarning = other
            pdfblood.encrypt(two, out, password="1234")
        self.assertEqual(set(out.read_bytes()), {ord("x")})
        out.unlink()
        self.assertEqual([name for name in os.listdir(self.folder) if name.startswith(".")], [])
        with self.assertWarns(pdfblood.PartialWarning):
            pdfblood.decrypt(locked, out, password=SECRET)
        before = out.read_bytes()
        for call, why in ((lambda: pdfblood.decrypt(locked, out, password=SECRET), pdfblood.OutputExistsError), (lambda: pdfblood.decrypt(locked, out, password="other", overwrite=True), pdfblood.PasswordError)):
            with self.assertRaises(why):
                call()
            self.assertEqual(out.read_bytes(), before)

    @unittest.skipUnless(hasattr(signal, "setitimer"), "there are no such signals")
    def test_a_call_that_is_interrupted_leaves_no_new_file(self) -> None:
        class Enough(Exception):
            pass

        def enough(*_: object) -> None:
            raise Enough

        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, enough))
        source = many_pages(30)
        locked = pdfblood.encrypt(source, password=SECRET)
        file = self.folder / "locked.pdf"
        file.write_bytes(locked)
        calls = [
            lambda out, over: pdfblood.encrypt(source, out, password=SECRET, owner_password=OWNER, overwrite=over),
            lambda out, over: pdfblood.encrypt(self.ten, out, password=SECRET, overwrite=over),
            lambda out, over: pdfblood.decrypt(file, out, password=SECRET, overwrite=over),
            lambda out, over: pdfblood.compress(locked, out, password=SECRET, decrypt=True, overwrite=over)["output"],
            lambda out, over: pdfblood.redact(source, out, areas=[(1, (0, 0, 9, 9))], overwrite=over)["output"],
        ]
        # how long a call takes here and now, so that about half of them are over before
        took = []
        for n, call in enumerate(3 * calls):
            begun = time.perf_counter()
            call(self.folder / f"out{n}.pdf", False)
            took.append(time.perf_counter() - begun)
            (self.folder / f"out{n}.pdf").unlink()
        usual = sorted(took)[len(took) // 2]
        done = stopped = 0
        chance = random.Random(1)
        for n in range(300):
            out = self.folder / f"out{n}.pdf"
            if n // 5 % 2:
                out.write_bytes(b"old")
            finished = False
            try:
                signal.setitimer(signal.ITIMER_REAL, 0.001 + 2 * usual * chance.random())
                calls[n % 5](out, bool(n // 5 % 2))
                finished = True
                signal.setitimer(signal.ITIMER_REAL, 0)
            except (Enough, RuntimeError) as e:
                # one that comes while a thread takes back its lock ends as an error of that lock, with ours behind it
                if not isinstance(e, Enough) and not isinstance(e.__context__, Enough):
                    raise
                stopped += not finished
            signal.setitimer(signal.ITIMER_REAL, 0)
            if finished:
                done += 1
                self.assertEqual(out.read_bytes()[:5], b"%PDF-")
            elif n // 5 % 2:
                self.assertIn(out.read_bytes()[:5], (b"old", b"%PDF-"), n)
            else:
                self.assertFalse(out.exists(), n)
            if out.exists():
                out.unlink()
        self.assertGreater(stopped, 40)
        self.assertGreater(done, 10)
        self.assertEqual([name for name in os.listdir(self.folder) if name not in ("locked.pdf", "ten.pdf", "temporary")], [])

    @unittest.skipIf(os.name == "nt", "there are no such signals")
    def test_a_sender_that_is_ended_in_the_middle(self) -> None:
        pages = 20000
        # what comes behind the last page only takes time to send
        (self.folder / "large.pdf").write_bytes(many_pages(pages) + b"%" + b"x" * 40_000_000)
        script = self.folder / "send.py"
        script.write_text(
            "import sys, warnings, pdfblood\n"
            "warnings.simplefilter('ignore')\n"
            "call, output = sys.argv[1:]\n"
            "pdf = open('large.pdf', 'rb').read()\n"
            "print('go', flush=True)\n"
            "{'rotate': lambda: pdfblood.rotate(pdf, 90, output, overwrite=True), 'encrypt': lambda: pdfblood.encrypt(pdf, output, password='geheim', overwrite=True), 'compress': lambda: pdfblood.compress(pdf, output, overwrite=True), 'redact': lambda: pdfblood.redact(pdf, output, texts=['Nobody Atall'], overwrite=True)}[call]()\n"
        )
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(os.path.abspath(p) for p in sys.path if p), "PDFBLOOD_BINARY": os.path.abspath(pdfblood.find_program())}
        outputs = []
        for n in range(24):
            out = self.folder / f"sent{n}.pdf"
            out.write_bytes(b"old")
            with subprocess.Popen([sys.executable, str(script), ("rotate", "encrypt", "compress", "redact")[n // 2 % 4], str(out)], cwd=self.folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as sender:
                assert sender.stdout is not None
                sender.stdout.readline()
                time.sleep(n * 7 % 24 / 24 * 0.03)
                sender.send_signal(signal.SIGKILL if n % 2 else signal.SIGTERM)
            outputs.append(out)
        # until the programs, which nobody waits for, have ended
        end = time.monotonic() + 20
        while time.monotonic() < end and any(name.startswith(".pdfblood") for name in os.listdir(self.folder)):
            time.sleep(0.05)
        time.sleep(1)
        ended = 0
        for out in outputs:
            if out.read_bytes()[:3] == b"old":
                ended += 1
                continue
            with pdfblood.open(out, password="geheim") as pdf:
                self.assertEqual(len(pdf.pages), pages)
        self.assertGreater(ended, 5)

    def test_a_program_does_not_outlive_who_has_started_it(self) -> None:
        (self.folder / "long.pdf").write_bytes(many_pages(20000))
        script = self.folder / "ends.py"
        script.write_text(
            "import subprocess, sys, warnings, pdfblood\n"
            "warnings.simplefilter('ignore')\n"
            "call, output = sys.argv[1:]\n"
            "real = subprocess.Popen.__init__\n"
            "def begin(*arguments, **options):\n"
            "    real(*arguments, **options)\n"
            "    print('started', flush=True)\n"
            "subprocess.Popen.__init__ = begin\n"
            "{'redact': lambda: pdfblood.redact('long.pdf', output, texts=['Nobody Atall']), 'compress': lambda: pdfblood.compress('long.pdf', output, for_='archive')}[call]()\n"
        )
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(os.path.abspath(p) for p in sys.path if p), "PDFBLOOD_BINARY": os.path.abspath(pdfblood.find_program())}
        early = 0
        for call in ("redact", "compress"):
            begun = time.monotonic()
            subprocess.run([sys.executable, str(script), call, f"{call}.pdf"], cwd=self.folder, env=env, stdout=subprocess.DEVNULL, check=True)
            usual = time.monotonic() - begun
            self.assertTrue((self.folder / f"{call}.pdf").exists())
            out = self.folder / f"{call}-ended.pdf"
            with subprocess.Popen([sys.executable, str(script), call, out.name], cwd=self.folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as caller:
                assert caller.stdout is not None
                caller.stdout.readline()
                time.sleep(0.02)
                done = out.exists()
                caller.kill()
            early += not done
            time.sleep(3 * usual + 0.5)
            self.assertTrue(done or not out.exists(), f"{call} wrote its file for nobody")
        self.assertGreater(early, 0)
        self.assertEqual([name for name in os.listdir(self.folder) if name.startswith(".")], [])

    @unittest.skipIf(os.name == "nt", "it is a script for a shell")
    def test_a_program_of_another_version(self) -> None:
        program = self.folder / "pdfblood"
        program.write_text('#!/bin/sh\necho "pdfblood: error[usage]: unknown command $1" >&2\nexit 2\n')
        program.chmod(0o755)
        old = os.environ.get("PDFBLOOD_BINARY")
        os.environ["PDFBLOOD_BINARY"] = str(program)
        try:
            for call in (lambda: pdfblood.rotate(b"%PDF-", 90), lambda: pdfblood.open(b"%PDF-"), lambda: pdfblood.encrypt(b"%PDF-", password=SECRET), lambda: pdfblood.encrypt(program, password=SECRET), lambda: pdfblood.compress(program)):
                with self.assertRaisesRegex(pdfblood.PdfbloodError, "older than this package"):
                    call()
        finally:
            if old is None:
                del os.environ["PDFBLOOD_BINARY"]
            else:
                os.environ["PDFBLOOD_BINARY"] = old

    def test_nothing_lies_in_the_folder_for_temporary_files(self) -> None:
        two = pathlib.Path(case("A8-two-pages.pdf")).read_bytes()
        # there is none
        old, tempfile.tempdir = tempfile.tempdir, str(self.folder / "no such folder")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                for data, password in ((two, SECRET), (two, "%PDF-1.7"), (b"junk\nmore\n" + two, SECRET)):
                    locked = pdfblood.encrypt(data, password=password)
                    pdfblood.decrypt(locked, password=password)
                    pdfblood.compress(locked, password=password, decrypt=True)
        finally:
            tempfile.tempdir = old

    # ---- What the caller hears ----

    def test_archives_and_attachments(self) -> None:
        page = b'<!doctype html><html lang="en"><title>Sales</title><h1>Sales</h1>'
        html, csv, made = (self.folder / name for name in ("page.html", "a b.csv", "by-command.pdf"))
        html.write_bytes(page)
        csv.write_bytes(b"a;b")

        def by(*arguments: str) -> bytes:
            subprocess.run([pdfblood.find_program(), "from-html", str(html), "-o", str(made), "--force", *arguments], check=True, capture_output=True)
            return made.read_bytes()

        for kind in ("2b", "2u", "2a", "3b", "3u", "3a"):
            self.assertEqual(pdfblood.from_html(html, pdf_a=kind), by("--pdf-a", kind))
        given = pdfblood.from_html(html, pdf_a="3b", attach=[csv, {"file": str(csv), "name": "again.csv", "relation": "data"}, {"name": "ñ.bin", "data": b"\0\xff", "type": "application/x-own"}, {"name": "note.txt", "data": "Zoë"}])
        (self.folder / "held").write_bytes(b"\0\xff")
        (self.folder / "held2").write_text("Zoë", encoding="utf-8")
        self.assertEqual(given, by("--pdf-a", "3b", "--attach", str(csv), "--attach", str(csv), "--attach-name", "again.csv", "--attach-relation", "data", "--attach", str(self.folder / "held"), "--attach-name", "ñ.bin", "--attach-type", "application/x-own", "--attach", str(self.folder / "held2"), "--attach-name", "note.txt"))
        found = {one["name"]: one for one in pdfblood.attachments(given)}
        self.assertEqual({name: one["data"] for name, one in found.items()}, {"a b.csv": b"a;b", "again.csv": b"a;b", "ñ.bin": b"\0\xff", "note.txt": "Zoë".encode()})
        self.assertEqual(found["ñ.bin"]["file_name"], "file.bin")
        self.assertEqual(found["a b.csv"], {"name": "a b.csv", "type": "text/csv", "relation": "Unspecified", "description": None, "invoice": None, "page": None, "bytes": 3, "whole": True, "file_name": "a_b.csv", "data": b"a;b"})
        with self.assertRaisesRegex(pdfblood.PdfbloodError, "PDF/A-2b file as it is: .*no font has.*nothing was written.*'pdf_a'") as raised:
            pdfblood.from_html(page + "<p>\U000f0000".encode(), self.folder / "refused.pdf", pdf_a="2b")
        self.assertNotIn("--", str(raised.exception))
        self.assertFalse((self.folder / "refused.pdf").exists())
        for wrong, kind_of, words in (
            ({"pdf_a": "4"}, pdfblood.UsageError, "^pdf_a takes"), ({"pdf_a": True}, TypeError, "^pdf_a is one of"), ({"attach": "a.csv"}, TypeError, "list"), ({"attach": [b"a"]}, pdfblood.UsageError, "needs a name"),
            ({"attach": [{"name": "a"}]}, TypeError, "one of file and data"), ({"attach": [{"data": 5, "name": "a"}]}, TypeError, "as bytes, as text or as a path"), ({"attach": [{"data": b"", "name": "a", "mime": "x"}]}, TypeError, "has no 'mime'"),
            ({"attach": [{"data": b"", "name": "../a"}]}, pdfblood.UsageError, "^name takes"), ({"attach": [{"data": b"", "name": "a\ud800"}]}, pdfblood.UsageError, "half a letter"), ({"attach": [{"data": b"", "name": "a\0"}]}, pdfblood.UsageError, "code 0"), ({"invoice": {"data": b"<a/>", "name": "x"}}, TypeError, "has no 'name'"), ({"attach": [{"data": b"", "name": "a", "relation": "friend"}]}, pdfblood.UsageError, "^relation takes"), ({"attach": [{"data": b"", "name": "a", "type": "x"}]}, pdfblood.UsageError, "^type takes"),
            ({"pdf_a": "2b", "attach": [csv]}, pdfblood.UsageError, "PDF/A-2 takes no files"), ({"draft": True}, pdfblood.UsageError, "go with invoice"),
        ):  # fmt: skip
            with self.subTest(wrong=wrong), self.assertRaisesRegex(kind_of, words) as failed:  # type: ignore[arg-type]
                pdfblood.from_html(page, **wrong)  # type: ignore[call-overload]
            self.assertNotIn("--", str(failed.exception))

        # names are those of a stranger, and no path is made of them
        names = ["../../../evil.sh", "/etc/passwd", "a.txt", "A.TXT", ".bashrc"]
        pairs = "".join(f"({i}){4 + 2 * i} 0 R" for i in range(len(names)))
        objects = [f"<</Type/Catalog/Pages 2 0 R/Names<</EmbeddedFiles<</Names[{pairs}(lost)<</Type/Filespec/F(lost.bin)/EF<</F 99 0 R>>>>]>>>>>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>", "<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]>>"]
        for i, name in enumerate(names):
            objects += [f"<</Type/Filespec/F({name})/EF<</F {5 + 2 * i} 0 R>>>>", f"<</Type/EmbeddedFile/Length 6>>stream\nfile {i}\nendstream"]
        pdf = ("%PDF-1.7\n" + "".join(f"{n} 0 obj\n{one}\nendobj\n" for n, one in enumerate(objects, 1)) + f"trailer\n<</Size {len(objects) + 1}/Root 1 0 R>>\n%%EOF\n").encode()
        with warnings.catch_warnings(record=True) as heard:
            warnings.simplefilter("always")
            got = pdfblood.attachments(pdf)
        self.assertEqual([one.category for one in heard if re.search("lost.bin.*missing", str(one.message))], [pdfblood.PartialWarning])
        self.assertEqual([(one["name"], one["file_name"], one["data"], one["whole"]) for one in got], [*((name, safe, f"file {i}".encode(), True) for i, (name, safe) in enumerate(zip(names, ("evil.sh", "passwd", "a.txt", "A-2.TXT", "bashrc")))), ("lost.bin", "lost.bin", None, False)])
        self.assertEqual(pdfblood.from_html(page, attach=None), pdfblood.from_html(page))
        # nothing of them is on a disk on the way, and bytes that look like a line of the program are bytes
        odd = {"0": b'{"name":"x","bytes":3}\n' * 300000, "1": b"", "2": b"\n"}
        many = pdfblood.from_html(page, attach=[{"name": name, "data": data} for name, data in odd.items()])
        with unittest.mock.patch("tempfile.mkdtemp", side_effect=AssertionError):
            self.assertEqual({one["name"]: one["data"] for one in pdfblood.attachments(many)}, odd)
        large = pdfblood.from_html(page, attach=[{"name": name, "data": bytes(40 << 20)} for name in "ab"])
        with self.assertRaisesRegex(pdfblood.PdfbloodError, "max_memory") as raised:
            pdfblood.attachments(large, max_memory="70M")
        self.assertEqual(raised.exception.code, "limit_exceeded")
        into, before = self.folder / "deep", {one.name for one in self.folder.iterdir()}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            written = pdfblood.attachments(pdf, into)
            self.assertEqual({one["path"] for one in written}, {None, *into.iterdir()})
            self.assertEqual({one.name for one in self.folder.iterdir()} - before, {"deep"})
            with self.assertRaises(pdfblood.OutputExistsError):
                pdfblood.attachments(pdf, into)
            self.assertEqual(len(pdfblood.attachments(pdf, into, overwrite=True)), 6)
        locked = pdfblood.encrypt(pdfblood.from_html(page, attach=[csv]), password=SECRET)
        with self.assertRaises(pdfblood.PasswordError):
            pdfblood.attachments(locked)
        with warnings.catch_warnings():
            warnings.simplefilter("error", pdfblood.PartialWarning)
            self.assertEqual(pdfblood.attachments(locked, password=SECRET)[0]["data"], b"a;b")

    def test_more_memory_than_allowed(self) -> None:
        """An error, and never an empty or a shorter result."""
        for sizes in ([56], [1, 70, 1], [33, 33]):
            paper = pdfblood.from_html(b"<h1>x", attach=[{"name": str(i), "data": bytes(n << 20)} for i, n in enumerate(sizes)])
            with self.subTest(sizes=sizes):
                with self.assertRaisesRegex(pdfblood.PdfbloodError, "max_memory allows more") as raised:
                    pdfblood.attachments(paper, max_memory="64M")
                self.assertEqual(raised.exception.code, "limit_exceeded")
            self.assertEqual([one["bytes"] for one in pdfblood.attachments(paper)], [n << 20 for n in sizes])
        # a small page, and one that holds far more: what is known of the first is not the answer
        def stream(data: bytes) -> bytes:
            packed = zlib.compress(data)
            return b"<</Filter/FlateDecode/Length %d>>stream\n%s\nendstream" % (len(packed), packed)

        page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F 3 0 R>>>>/Contents %d 0 R>>"
        objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[6 0 R 7 0 R]/Count 2>>", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", stream(b"BT /F 9 Tf 9 9 Td (small) Tj ET"),
                   stream(b"BT /F 1 Tf " + b"1 0 0 1 9 9 Tm (word) Tj " * 400_000 + b" ET"), page % 4, page % 5]  # fmt: skip
        large = b"%PDF-1.7\n" + b"".join(b"%d 0 obj\n%s\nendobj\n" % (n, one) for n, one in enumerate(objects, 1)) + b"trailer\n<</Size 8/Root 1 0 R>>\n%%EOF\n"
        with warnings.catch_warnings():
            warnings.simplefilter("error", pdfblood.PartialWarning)
            warnings.simplefilter("ignore", pdfblood.PdfbloodWarning)
            with pdfblood.open(large, max_memory="64M") as pdf:
                for work in (pdf.info, pdf.inspect, pdf.extract_markdown, pdf.pages[1].extract_text):
                    with self.assertRaisesRegex(pdfblood.PdfbloodError, "max_memory allows more") as raised:
                        work()
                    self.assertEqual(raised.exception.code, "limit_exceeded")

    def test_invoice(self) -> None:
        xml, html = (pathlib.Path(case(name)) for name in ("invoice.xml", "invoice.html"))
        made, output, aside = (self.folder / name for name in ("by-command.pdf", "invoiced.pdf", "look.pdf"))
        text, bill = xml.read_bytes(), html.read_bytes()
        said = subprocess.run([pdfblood.find_program(), "from-html", str(html), "-o", str(made), "--invoice", str(xml), "--json"], check=True, capture_output=True).stdout
        told = json.loads(said)["invoice"]
        self.assertTrue(told["rules"] > 40 and told["broken"] == told["differs"] == [] and told["total"] == "1416.00")
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            for invoice in (xml, str(xml), text, text.decode(), io.BytesIO(text), {"file": xml}, {"data": text}):
                got = pdfblood.from_html(bill, invoice=invoice)
                self.assertEqual(got, {"needs_review": False, "look": [], "invoice": told, "pages": 1, "bytes": len(got["data"]), "notes": [], "data": made.read_bytes()})
            put = pdfblood.from_html(bill, output, invoice=xml, draft=True)
            self.assertTrue(put["output"] == output and "draft" not in put and output.read_bytes() == made.read_bytes())  # type: ignore[typeddict-item]
            with self.assertRaises(pdfblood.OutputExistsError):
                pdfblood.from_html(bill, output, invoice=xml)
            inside = pdfblood.attachments(output)[0]
            self.assertEqual((inside["name"], inside["invoice"], inside["relation"], inside["data"]), ("factur-x.xml", "EN 16931", "Alternative", text))
        # another total on the page, and a rule that is broken
        other, broken = bill.replace(b"1.416,00", b"1.461,00"), text.replace(b"<r:ID>R-2026/0042</r:ID>", b"")
        output.write_bytes(b"older")
        for page, invoice, whys, words in ((other, text, {"differs"}, "do not agree in 1 place; so"), (bill, broken, {"broken"}, "the XML breaks 1 rule: BR-02; so"), (other, broken, {"broken", "differs"}, "in 1 place, and the XML breaks 1 rule: BR-02; so")):
            for to in (None, output):
                with self.assertRaisesRegex(pdfblood.NeedsReviewError, words) as raised:
                    pdfblood.from_html(page, to, invoice=invoice, overwrite=True)
                error = raised.exception
                self.assertEqual((error.code, error.command, error.marks, error.input_sum, {one["why"] for one in error.look}), ("needs_review", "from-html", 0, None, whys))
                # no figure of it can come into a log with the message
                self.assertNotRegex(str(error), "1416|1461|0042|2026|valid|--")
                self.assertEqual("an older one" in str(error), to is not None)
                again = pickle.loads(pickle.dumps(error))
                self.assertEqual((again.invoice, again.look, str(again)), (error.invoice, error.look, str(error)))
                assert error.invoice is not None
                self.assertEqual(len(error.invoice["broken"]) + len(error.invoice["differs"]), len(error.look))
                self.assertEqual(output.read_bytes(), b"older")
        for _ in range(2):
            # each time, and not as something that is missing
            with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "^the page and the invoice do not agree$") as heard:
                back = pdfblood.from_html(other, output, invoice=text, overwrite=True, draft=True)
            self.assertFalse(issubclass(heard.warnings[0].category, pdfblood.PartialWarning))  # type: ignore[arg-type]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            put_aside = pdfblood.from_html(other, output, invoice=text, overwrite=True, draft_output=aside)
        self.assertTrue(back["needs_review"] and "output" not in back and put_aside["draft_output"] == aside and aside.read_bytes() == back["draft"] and output.read_bytes() == b"older")  # type: ignore[typeddict-item]
        # a warning that is an exception takes the file away
        gone = self.folder / "gone.pdf"
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with self.assertRaises(pdfblood.PdfbloodWarning):
                pdfblood.from_html(other, invoice=text, draft_output=gone)
            with self.assertRaises(pdfblood.PartialWarning):
                pdfblood.from_html(bill + b'<img src="none.png">', gone, invoice=text)
            # an older file stays when something is missing, and not only for an invoice
            for work in (lambda: pdfblood.from_html(bill + b'<img src="none.png">', output, invoice=text, overwrite=True), lambda: pdfblood.from_html(b'<h1>x</h1><img src="none.png">', output, overwrite=True),
                         lambda: pdfblood.compress(back["draft"][:-60], output, overwrite=True), lambda: pdfblood.encrypt(back["draft"][:-60], output, password=SECRET, overwrite=True)):  # type: ignore[typeddict-item]  # fmt: skip
                with self.assertRaises(pdfblood.PdfbloodWarning):
                    work()
                self.assertEqual(output.read_bytes(), b"older")
        self.assertFalse(gone.exists())
        # what Python prints of an exception that nobody caught has no figure
        with self.assertRaises(pdfblood.NeedsReviewError) as raised:
            pdfblood.from_html(other, invoice=text)
        printed = "".join(traceback.format_exception(type(raised.exception), raised.exception, raised.exception.__traceback__)) + repr(raised.exception)
        self.assertNotRegex(printed, "1416|1461|0042|2026")
        for wrong, kind, words in ((b"<a/>", pdfblood.PdfbloodError, "^invoice.xml cannot be the invoice of a PDF"), (text.replace(b"UTF-8", b"ISO-8859-1"), pdfblood.PdfbloodError, "another encoding than UTF-8"), (5, TypeError, "as bytes, as text or as a path"), ("none.xml", FileNotFoundError, "")):  # type: ignore[assignment]
            with self.subTest(wrong=str(wrong)[:20]), self.assertRaisesRegex(kind, words):
                pdfblood.from_html(bill, invoice=wrong)  # type: ignore[call-overload]
        with self.assertRaisesRegex(pdfblood.UsageError, "one place"):
            pdfblood.from_html(bill, output, invoice=text, draft_output=output, overwrite=True)

    def test_from_html(self) -> None:
        folder = pathlib.Path(self.folder)
        (folder / "site").mkdir()
        page = "<!doctype html><title>t</title><style>@page{size:300pt 200pt}</style><p>Zoë € <b>17</b><p style='break-before:page'>two"
        (folder / "site" / "page.html").write_bytes(page.encode())
        made = pdfblood.from_html(folder / "site" / "page.html", folder / "made.pdf")
        self.assertEqual((made, texts(made)), (folder / "made.pdf", ["Zoë € 17", "two"]))
        self.assertEqual(pdfblood.from_html(page.encode()), made.read_bytes())
        self.assertEqual(pdfblood.from_html(io.BytesIO(page.encode())), made.read_bytes())
        with self.assertRaises(pdfblood.OutputExistsError):
            pdfblood.from_html(page.encode(), made)
        self.assertEqual(pdfblood.from_html(page.encode(), str(made), overwrite=True), made)
        with pdfblood.open(pdfblood.from_html(page.encode(), paper="A5", landscape=True, margin="10mm 20mm")) as pdf:
            self.assertEqual([round(x) for x in (pdf.pages[0].width, pdf.pages[0].height)], [595, 420])
        # pieces of HTML at the top and the foot of each page, and everything half as large
        foot = "<p style='font-size:9px'>é <i class=pageNumber></i>/<i class=totalPages></i></p>"
        framed = pdfblood.from_html(page.encode(), margin="50pt", scale=0.5, header="<b style='font-size:9px' class=title></b>", footer=foot)
        self.assertEqual([one.split() for one in texts(framed)], [["t", "Zoë", "€", "17", "é", "1/2"], ["t", "two", "é", "2/2"]])
        with self.assertRaises(pdfblood.UsageError):
            pdfblood.from_html(page.encode(), scale=3)
        # for screen readers; a page that lacks what the standard asks for is refused, with the reasons in the exception
        self.assertEqual([holds(one, b"/StructTreeRoot") for one in (made.read_bytes(), pdfblood.from_html(page.encode(), tagged=True))], [False, True])
        self.assertIn(b"pdfuaid", pdfblood.from_html(page.replace("<!doctype html>", "<!doctype html><html lang=en>").encode(), pdf_ua=True))
        with self.assertRaisesRegex(pdfblood.PdfbloodError, r"^this page cannot be a PDF/UA file as it is: .*title.*; .*language.*; nothing was written\. 'tagged' writes") as refused:
            pdfblood.from_html(b"<p>x", folder / "refused.pdf", pdf_ua=True)
        self.assertEqual(refused.exception.code, "unsupported_feature")
        self.assertFalse((folder / "refused.pdf").exists())
        # a string is a path, and never the page by mistake
        with self.assertRaises(TypeError):
            pdfblood.from_html(page)
        with self.assertRaises(FileNotFoundError):
            pdfblood.from_html("no such page.html")
        for wrong in ({"paper": "huge"}, {"margin": "9in"}):
            with self.assertRaises(pdfblood.UsageError):
                pdfblood.from_html(page.encode(), **wrong)
        # files: beside the page, below `base`, in a folder that is let in; what is missing is told as that
        (folder / "other").mkdir()
        (folder / "other" / "a.css").write_text("p::before{content:'styled '}")
        linked = b"<link rel=stylesheet href=a.css><p>x"
        self.assertEqual(texts(pdfblood.from_html(linked, base=folder / "other")), ["styled x"])
        outside = f"<link rel=stylesheet href='{(folder / 'other' / 'a.css').as_uri()}'><p>x".encode()
        for allow in (folder / "other", [str(folder / "other")]):
            self.assertEqual(texts(pdfblood.from_html(outside, base=folder / "site", allow=allow)), ["styled x"])
        with self.assertWarns(pdfblood.PartialWarning) as told:
            self.assertEqual(texts(pdfblood.from_html(outside, base=folder / "site")), ["x"])
        self.assertIn("outside the folder", str(told.warning))
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter("always")
            pdfblood.from_html(b"<p style='colour:red'>x")
        self.assertEqual([n.category for n in notes], [pdfblood.PdfbloodWarning])

    def test_encrypted(self) -> None:
        name = case("D7-password-latin1.pdf")
        with self.assertRaises(pdfblood.PasswordError) as caught:
            pdfblood.merge([name, self.ten])
        self.assertNotIn("PDFBLOOD_PASSWORD", str(caught.exception))
        with self.assertWarnsRegex(pdfblood.PdfbloodWarning, "the output is not") as seen:
            out = pdfblood.rotate(name, 90, password="contraseña")
        self.assertEqual(os.path.basename(seen.filename), os.path.basename(__file__))
        with pdfblood.open(out) as pdf:
            self.assertFalse(pdf.encrypted)

    def test_what_is_damaged(self) -> None:
        cut = self.ten.read_bytes()
        cut = cut[: cut.index(b"page 7 of")]
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            out = pdfblood.merge([self.ten, (cut, "1-2"), (cut, "1")])
        self.assertIn(pdfblood.PartialWarning, [w.category for w in seen])
        self.assertFalse([w for w in seen if str(self.temporary) in str(w.message)], "a message names a temporary file")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(texts(out)[10:], [line(1), line(2), line(1)])
        with self.assertRaises(pdfblood.PdfbloodError) as caught:
            pdfblood.merge([self.ten, b"no PDF"])
        self.assertEqual(caught.exception.code, "invalid_pdf")
        with self.assertRaises(FileNotFoundError):
            pdfblood.rotate(self.folder / "nothing.pdf", 90)


if __name__ == "__main__":
    unittest.main()
