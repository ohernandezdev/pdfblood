"""Headless Chromium driven over its debugging pipe, for the tools that compare with it."""
import base64
import json
import os
import select
import subprocess
import tempfile


class Browser:
    """Headless Chromium over its debugging pipe."""

    def __init__(self, program):
        to_read, self.out = os.pipe()
        self.into, to_write = os.pipe()
        self.folder = tempfile.TemporaryDirectory()
        # the browser reads from descriptor 3 and writes to 4
        script = f"exec {program} --headless --no-sandbox --disable-gpu --font-render-hinting=none --remote-debugging-pipe --allow-file-access-from-files --user-data-dir={self.folder.name} " \
                 f"'--host-resolver-rules=MAP * ~NOTFOUND' 3<&{to_read} 4>&{to_write}"
        self.process = subprocess.Popen(["bash", "-c", script], pass_fds=(to_read, to_write), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(to_read)
        os.close(to_write)
        self.rest, self.number, self.events = b"", 0, []
        target = self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = None
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.call("Page.enable")
        # the names as Chrome on Linux has them; the headless shell alone takes Courier New for `monospace`
        self.call("Page.setFontFamilies", fontFamilies={"standard": "Times New Roman", "fixed": "Monospace", "serif": "Times New Roman", "sansSerif": "Arial",
                                                        "cursive": "Comic Sans MS", "fantasy": "Impact"})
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

    def print(self, address, width, height):
        """The page as PDF on paper of this size in points; its own `@page` wins. Media queries see the same paper."""
        self.open(address)
        answer = self.call("Page.printToPDF", preferCSSPageSize=True, printBackground=True, generateDocumentOutline=True,
                           paperWidth=width / 72, paperHeight=height / 72)
        return base64.b64decode(answer["data"])

    def close(self):
        self.process.kill()
        self.process.wait()
        self.folder.cleanup()
