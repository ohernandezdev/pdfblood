#!/usr/bin/env python3
"""Compares computed styles with those of Chromium, element by element.

  python3 -I tools/style_test.py DUMP CHROMIUM PAGE.html... [--show N]

DUMP is the program of `blood build pdfblood.htmlstyle.main`, CHROMIUM a headless shell.
"""
import argparse
import collections
import json
import os
import pathlib
import re
import select
import subprocess
import tempfile

WORDS = {"FlowRoot": "flow-root", "RowGroup": "table-row-group", "HeaderGroup": "table-header-group", "FooterGroup": "table-footer-group",
         "Row": "table-row", "Cell": "table-cell", "Column": "table-column", "ColumnGroup": "table-column-group", "Caption": "table-caption",
         "PreWrap": "pre-wrap", "PreLine": "pre-line", "NoWrap": "nowrap", "BreakSpaces": "break-spaces", "TextTop": "text-top",
         "TextBottom": "text-bottom", "BlockLeft": "-webkit-left", "BlockRight": "-webkit-right", "BlockCenter": "-webkit-center",
         "Between": "space-between", "Around": "space-around", "Evenly": "space-evenly"}

COLLECT = """(P=>{const o=[];for(const e of document.querySelectorAll('*')){const s=getComputedStyle(e),r={tag:e.localName};
for(const p of P)r[p]=s.getPropertyValue(p);o.push(r)}return JSON.stringify(o)})(%s)"""


class Browser:
    """Headless Chromium over its debugging pipe."""

    def __init__(self, program):
        to_read, self.out = os.pipe()
        self.into, to_write = os.pipe()
        self.folder = tempfile.TemporaryDirectory()
        # the browser reads from descriptor 3 and writes to 4
        script = f"exec {program} --headless --no-sandbox --disable-gpu --remote-debugging-pipe --allow-file-access-from-files --user-data-dir={self.folder.name} " \
                 f"'--host-resolver-rules=MAP * ~NOTFOUND' 3<&{to_read} 4>&{to_write}"
        self.process = subprocess.Popen(["bash", "-c", script], pass_fds=(to_read, to_write), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(to_read)
        os.close(to_write)
        self.rest, self.number, self.events = b"", 0, []
        target = self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = None
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.call("Page.enable")
        self.call("Emulation.setEmulatedMedia", media="print")
        self.call("Emulation.setScriptExecutionDisabled", value=True)

    def message(self):
        while b"\0" not in self.rest:
            if not select.select([self.into], [], [], 30)[0]:
                raise TimeoutError("the browser does not answer")
            data = os.read(self.into, 1 << 20)
            if not data:
                raise EOFError("the browser ended")
            self.rest += data
        one, self.rest = self.rest.split(b"\0", 1)
        return json.loads(one)

    def call(self, method, **params):
        self.number += 1
        request = {"id": self.number, "method": method, "params": params}
        if getattr(self, "session", None):
            request["sessionId"] = self.session
        os.write(self.out, json.dumps(request).encode() + b"\0")
        while True:
            answer = self.message()
            if answer.get("id") == self.number:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]
            self.events.append(answer.get("method"))

    def open(self, address):
        self.events.clear()
        self.call("Page.navigate", url=address)
        while "Page.loadEventFired" not in self.events:
            self.events.append(self.message().get("method"))

    def close(self):
        self.process.kill()
        self.process.wait()
        self.folder.cleanup()


def word(value):
    value = re.sub(r"^[A-Z][A-Za-z]*\.(?=[A-Z])", "", value)
    if value in WORDS:
        return WORDS[value]
    if re.fullmatch(r"[A-Z][A-Za-z]*", value):
        return re.sub(r"(?<!^)([A-Z])", r"-\1", value).lower()
    return value


def close(a, b):
    """Numbers may differ by rounding."""
    na, nb = (re.findall(r"-?\d+\.?\d*(?:e-?\d+)?", x) for x in (a, b))
    if re.sub(r"-?\d+\.?\d*(?:e-?\d+)?", "#", a) != re.sub(r"-?\d+\.?\d*(?:e-?\d+)?", "#", b):
        return False
    return all(abs(float(x) - float(y)) <= max(0.02, abs(float(y)) * 0.0005) for x, y in zip(na, nb))


def same(name, ours, theirs, element):
    ours, theirs = word(ours), theirs.replace('"', "")
    if ours == theirs or close(ours, theirs):
        return True
    if name == "border-spacing" and ours.split()[0] == theirs:
        return True
    if name == "break-inside" and element["tag"] == "tr":
        return True  # rows are kept whole by our default sheet
    if name.startswith(("margin", "padding", "text-indent", "max-width")) and ("%" in ours or ours == "auto" or "math" in ours):
        return True  # a browser gives the used value
    if name == "display" and theirs in ("block", "inline-block") and element["tag"] in ("summary", "button", "input", "select", "textarea"):
        return True
    if name == "text-align" and {ours, theirs} <= {"start", "left"}:
        return True
    if name == "font-family" and (theirs == "Times New Roman" and ours == "" or ours.lower() == theirs.lower()):
        return True
    if name == "justify-content" and ours == "normal":
        return theirs == "normal"
    if name in ("break-before",) and ours == "page" and theirs in ("page", "always"):
        return True
    return ours == "math"


def one(dump, browser, path):
    path = pathlib.Path(path).resolve()
    done = subprocess.run([dump, path], capture_output=True, timeout=60)
    if done.returncode:
        return path, None, done.stderr.decode(errors="replace")
    ours = [json.loads(line) for line in done.stdout.decode("utf-8", "replace").splitlines()]
    properties = [k for k in ours[0] if k not in ("tag", "line")]
    # the room on A4 with the usual margins
    browser.call("Emulation.setDeviceMetricsOverride", width=720, height=1049, deviceScaleFactor=3.125, mobile=False)
    browser.open(f"file://{path}")
    answer = browser.call("Runtime.evaluate", expression=COLLECT % json.dumps(properties), returnByValue=True)
    return path, compare(ours, json.loads(answer["result"]["value"])), ""


def compare(ours, theirs):
    differences, i = [], 0
    counted = 0
    for t in theirs:
        while i < len(ours) and ours[i]["tag"].startswith("::"):
            i += 1
        if i >= len(ours) or ours[i]["tag"].lower() != t["tag"].lower():
            continue
        o = ours[i]
        i += 1
        if o["display"] == "None" and t["display"] == "none":
            continue
        for name, value in t.items():
            if name == "tag":
                continue
            counted += 1
            side = re.fullmatch(r"border-(\w+)-color", name)
            if side and o[f"border-{side[1]}-width"] == "0px":
                continue
            if not same(name, o[name], value, o):
                differences.append((name, o["tag"], o["line"], word(o[name]), value))
    return counted, differences


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dump")
    parser.add_argument("chromium")
    parser.add_argument("pages", nargs="+")
    parser.add_argument("--show", type=int, default=12)
    parser.add_argument("--part", default="1/1", help="one of several independent parts, such as 2/3")
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    args.pages = args.pages[part - 1 :: parts]
    browser = Browser(args.chromium)
    try:
        results = [one(args.dump, browser, p) for p in args.pages]
    finally:
        browser.close()
    total = wrong = 0
    kinds = collections.Counter()
    samples = {}
    for path, result, error in results:
        if result is None:
            print(f"{path.parent.name}: {error}")
            continue
        total += result[0]
        wrong += len(result[1])
        for name, tag, line, a, b in result[1]:
            kinds[name, tag] += 1
            samples.setdefault((name, tag), f"{path.parent.name}:{line} ours {a!r}, browser {b!r}")
    for key, n in kinds.most_common(args.show):
        print(f"{n:6} {key[0]} of <{key[1]}>: {samples[key]}")
    print(f"{total - wrong} of {total} values equal ({100 * (total - wrong) / max(total, 1):.3f} %) on {len(results)} pages")


if __name__ == "__main__":
    main()
