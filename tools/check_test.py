"""Whether tools/check.py ever calls good what is not: with a small table and repository of its own, a step that fails, one that gives no
result, one from another commit, and the rest that could hide a failure. Also which steps some files ask for, with the real table."""

import ast
import contextlib
import dataclasses
import io
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(1, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import built
import check
import groups
import windows_all

checks, failed = 0, []


def expect(name: str, good: bool, why: object = "") -> None:
    global checks
    checks += 1
    if not good:
        failed.append(name)
        print(f"FAIL {name}: {why}")


def git(*args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *args], cwd=check.ROOT, check=True, capture_output=True)


def call(*args: str) -> tuple[int, str]:
    out, sys.argv = io.StringIO(), ["check.py", *args]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = check.main()
    return code, out.getvalue()


def table(*steps: tuple) -> None:
    """Steps from a name, a command of the shell, and what they need."""
    check.STEPS[:] = [check.Step(name, f"bash -c {check.shlex.quote(command)}", "every", 0.1, 1, 0.1, needs, *more) for name, command, needs, *more in steps]


def with_own_table() -> None:
    files = check.ROOT / "a.txt"
    files.write_text("one")
    (check.ROOT / ".gitignore").write_text("build/\npdfblood\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "one")
    good = [("build", "echo program > pdfblood", ""), ("a", "echo fine", "build"), ("b", "echo fine; echo two", "a")]

    table(*good)
    code, out = call("--full")
    expect("all good", code == 0 and "all 3 checks passed" in out, out)
    expect("the last line of each is told", "two" in out, out)

    # what is published is a run of its own, or part of a release, and never missing in silence
    table(*good, ("pack", "echo packed", "a"), ("try", "echo '--    a browser: not here'; echo 'x; NOT TRIED: y'; echo tried", "pack"))
    check.STEPS[-2:] = [dataclasses.replace(s, areas=check.PACKAGES) for s in check.STEPS[-2:]]
    code, out = call("--full")
    expect("a whole run is without the packages", code == 0 and "all 3 checks passed" in out and "pack" not in out, out)
    code, out = call("--only", "b")
    expect("a choice is told as a part of the whole run", code == 0 and out.startswith("3 of 3 steps") and "3 of 3 checks passed" in out, out)
    expect("also in a plan", "2 of 3 steps" in (got := call("--plan", "--only", "a")[1]), got)
    code, out = call("--packages")
    expect("the packages with what they need", code == 0 and "all 4 checks of the packages passed" in out and "ok    b " not in out, out)
    expect("what could not be tried is told", "note  try: --    a browser: not here" in out and "note  try: x; NOT TRIED: y" in out, out)
    code, out = call("--release")
    expect("a release has both", code == 0 and "all 5 checks of the program and the packages passed" in out, out)
    check.STEPS[-1] = dataclasses.replace(check.STEPS[-1], command="false")
    code, out = call("--release")
    expect("and fails with one of them", code == 1 and "try: status 1" in out, out)
    # only the whole run has every test of Blood run anew
    table(*good, ("c", "echo anew=$BLOOD_NO_VERDICT_CACHE", "build"))
    expect("the whole run takes no kept verdicts", "anew=1" in call("--full")[1])
    expect("a choice may", "anew=1" not in (got := call("--only", "c")[1]) and "anew=" in got, got)

    # each of these has to be told, and to be the status
    table(*good, ("c", "echo wrong >&2; exit 3", "build"))
    code, out = call("--full")
    expect("a step that fails", code == 1 and "c: status 3: wrong" in out and "passed" not in out, out)
    table(*good, ("c", "false | cat; exit ${PIPESTATUS[0]}", ""), ("d", "echo never", "c"))
    code, out = call("--full")
    expect("what needs a step that failed has no result", code == 1 and "c: status 1" in out and "d: no result" in out, out)
    expect("and the last line names what did not run", "of 5 steps 3 are good, and 1 have NOT RUN: d;" in out, out)
    table(*good, ("c", "kill -SEGV $$", ""))
    code, out = call("--full")
    expect("a step that dies by a signal", code == 1 and "c: status -11" in out, out)
    table(*good, ("c", "touch not-in-a-commit", ""))
    code, out = call("--full")
    expect("sources that change while the steps run", code == 1 and "the sources are others" in out, out)
    (check.ROOT / "not-in-a-commit").unlink()
    table(*good, ("c", "echo other > pdfblood", "b"), ("d", "true", "build c"))
    code, out = call("--full")
    expect("a program that is built anew meanwhile", code == 1 and "built anew" in out, out)

    # what another run has left does not stand in for what a step needs and does not say
    makers, check.products = check.products, lambda: {"build": "pdfblood"}
    table(("build", "sleep 1; echo program > pdfblood", ""), ("a", "echo fine", "build"), ("c", "test -e pdfblood", ""))
    code, out = call("--full")
    expect("a step that uses what it does not ask for", code == 1 and "c: status 1" in out, out)
    check.products = makers
    # what others wait for gets its room before the long ones that nobody waits for
    table(("build", "true", ""), ("n", "true", "build"), ("z", "true", "n"))
    check.STEPS[1] = check.Step("n", "true", "every", 1, 2, 0.1, "build")
    check.STEPS += [check.Step(f"long{k}", "sleep 0.4", "every", 50, 1, 0.1, "") for k in range(4)]
    code, out = call("--full", "--threads", "2")
    ended = [line.split()[1] for line in out.splitlines() if line.startswith("ok ")]
    expect("what others wait for goes before the long ones", code == 0 and ended.index("n") < ended.index("long2"), out)

    table(*good)
    expect("again good", call("--full")[0] == 0)
    last = check.RUNS / "last"
    there = (last / "a.json").read_text()
    (last / "a.json").unlink()
    code, out = call("--verdict", "last")
    expect("a result that is missing", code == 1 and "a: no result" in out, out)
    (last / "a.json").write_text(there[: len(there) // 2])
    expect("half a result", call("--verdict", "last")[0] == 1)
    (last / "a.json").write_text(json.dumps(json.loads(there) | {"commit": "0" * 40}))
    code, out = call("--verdict", "last")
    expect("a result from another commit", code == 1 and "a: from other sources" in out, out)
    # another compiler: at the start, in what is kept, and between two that share a run
    pin, plan, real = check.ROOT / ".blood-version", (last / "plan.json").read_text(), check.compiler_now
    noted = lambda v: json.dumps(json.loads(plan) | {"sources": json.loads(plan)["sources"] | {"compiler": v}})  # noqa: E731
    (check.ROOT / ".git/info/exclude").write_text(".blood-version\n")
    pin.write_text("0.0.28\n")
    check.compiler_now = lambda: "blood 0.0.27 (#1)"
    code, out = call("--full")
    expect("a compiler that is not the pinned one", code == 1 and "0.0.27" in out and "ok" not in out, out)
    for version in ("blood 0.0.27 (#1)", "blood 0.0.280 (#1)", ""):
        (last / "plan.json").write_text(noted(version))
        (last / "a.json").write_text(json.dumps(json.loads(there) | {"compiler": version}))
        code, out = call("--verdict", "last")
        expect(f"a run with {version or 'nobody knows which'} is no verdict", code == 1 and "run with" in out, out)
    (last / "plan.json").write_text(noted("blood 0.0.28 (#2)"))
    code, out = call("--verdict", "last")
    expect("nor a step that was run with another", code == 1 and "a: from other sources" in out, out)
    check.compiler_now = lambda: "blood 0.0.28 (#2)"
    expect("the pinned one is good, and told", (got := call("--full", "--share", "pinned"))[0] == 0 and "blood 0.0.28" in got[1], got)
    check.compiler_now = lambda: "blood 0.0.28 (#3)"
    expect("another build of it does not go on with that run", call("--full", "--share", "pinned")[0] == 1)
    check.compiler_now = real
    pin.unlink()
    (last / "plan.json").write_text(plan)
    (last / "a.json").write_text(json.dumps(json.loads(there) | {"step": "b"}))
    expect("the result of another step", call("--verdict", "last")[0] == 1)
    (last / "a.json").write_text(there)
    expect("and with the right one it is good", call("--verdict", "last")[0] == 0)
    table(*good, ("new", "true", ""))
    code, out = call("--verdict", "last")
    expect("a plan that lacks a step of the table", code == 1 and "not that of the table" in out, out)
    table(*good)
    files.write_text("two")
    expect("a file that was changed since", call("--verdict", "last")[0] == 1)
    code, out = call("--full")
    expect("what is in no commit is good, and no release", code == 0 and "A release needs them on a commit" in out, out)
    git("commit", "-qam", "two")
    expect("another commit since", call("--verdict", "last")[0] == 1)
    expect("no such run", call("--verdict", "nobody")[0] == 1)
    code, out = call("--only", "a")
    expect("a choice is never called all", code == 0 and "2 of 3 checks passed" in out and "all" not in out.replace("shall", ""), out)
    table(*good, ("c", "exit 3", "build"), ("long", "sleep 30", "build"))
    check.STEPS[-1] = check.Step("long", "sleep 30", "every", 30, 1, 0.1, "build")
    began = time.monotonic()
    code, out = call("--full", "--stop")
    expect("with --stop it ends with the first that fails", code == 1 and "c: status 3" in out and "long: no result" in out and time.monotonic() - began < 15, out)
    # nothing begins that would not end in time, and that is no success; another goes on
    table(*good, ("slow", "true", "build"))
    check.STEPS[-1] = check.Step("slow", "bash -c true", "every", 900, 1, 0.1, "build")
    code, out = call("--full", "--share", "part", "--seconds", "60")
    expect("not finished", code == 75 and "NOT FINISHED" in out and "slow" in out and "passed" not in out, (code, out))
    expect("not finished, asked again", call("--verdict", "part")[0] == 1)
    code, out = call("--full", "--share", "part")
    expect("another goes on, and does nothing twice", code == 0 and out.count("ok ") == 1, out)
    table(*good)
    code, out = call("--full", "--share", "part")
    expect("a run of another plan is not joined", code == 1 and "is of" in out, out)


def beside_each_other() -> None:
    """Two processes with one run: each step once, none that may not run beside another does, and one that is killed leaves no gap."""
    program = f"import sys; sys.path.insert(0, {str(pathlib.Path(__file__).parent)!r}); import pathlib, check\ncheck.ROOT = pathlib.Path({str(check.ROOT)!r}); check.RUNS = check.ROOT / 'build' / 'check'\n"
    log, hold = check.ROOT / "build" / "log", check.ROOT / "build" / "hold"
    # a step goes on for as long as there is a file `hold`, at most a minute
    program += f"check.STEPS[:] = [check.Step(f's{{i}}', f\"bash -c 'echo +{{i}} >> {log}; sleep 0.3; for k in {{{{1..600}}}}; do [ -e {hold} ] || break; sleep 0.1; done; echo -{{i}} >> {log}'\", 'every', 0.3, 1, 0.1, '', 'one' if i < 3 else '') for i in range(8)]\nsys.exit(check.main())"
    start = lambda name: subprocess.Popen([sys.executable, "-I", "-c", program, "--share", name, "--threads", "3"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log.unlink(missing_ok=True)
    two = [start("both"), start("both")]
    said = [p.communicate(timeout=60)[0] for p in two]
    lines = log.read_text().split()
    expect("each step once", sorted(lines) == sorted([f"{s}{i}" for i in range(8) for s in "+-"]), lines)
    expect("both worked", all("ok " in s for s in said), said)
    expect("the last one gives the verdict", sorted(p.returncode for p in two) in ([0, 0], [0, 75]), said)
    alone = [line for line in lines if line[1] in "012"]
    expect("steps that may not run together do not", all(a[1] == b[1] for a, b in zip(alone[::2], alone[1::2])), alone)

    log.unlink()
    first = start("killed")
    until = time.monotonic() + 20
    while not log.exists() and time.monotonic() < until:
        time.sleep(0.01)
    first.send_signal(signal.SIGKILL)
    first.wait()
    sys.argv = ["check.py"]
    second = start("killed")
    said = second.communicate(timeout=60)[0]
    expect("another takes over from one that was killed", second.returncode == 0 and "all 8 checks passed" in said, said)
    # it is at work when the signal comes, however late that is on a busy computer
    log.unlink()
    hold.touch()
    third = start("ended")
    until = time.monotonic() + 40
    while not log.exists() and time.monotonic() < until:
        time.sleep(0.01)
    third.send_signal(signal.SIGTERM)
    said = third.communicate(timeout=60)[0]
    hold.unlink()
    expect("one that is ended says what it leaves", third.returncode == 128 + signal.SIGTERM and "left without a result" in said, said)


def shared_folders(texts: dict[str, str]) -> list[str]:
    """Tests, by name, that write into the folder of another one: two with the same WORK, or one that uses functions of another which write there
    and does not give that one a folder of its own first."""
    trees = {name: ast.parse(text) for name, text in texts.items()}
    folder, writers, wrong = {}, {}, []
    for name, tree in trees.items():
        for n in tree.body:
            if isinstance(n, ast.Assign) and any(isinstance(x, ast.Name) and x.id == "WORK" for x in n.targets):
                folder[name] = ast.unparse(n.value)
        uses = {f.name: {n.id for n in ast.walk(f) if isinstance(n, ast.Name)} for f in tree.body if isinstance(f, ast.FunctionDef | ast.ClassDef)}
        found = {"WORK"} if name in folder else set()
        while more := {f for f, names in uses.items() if names & found and f not in found}:
            found |= more
        writers[name] = found
    wrong += [f"{a} and {b} have one folder" for a in folder for b in folder if a < b and folder[a] == folder[b]]
    for name, tree in trees.items():
        nodes = list(ast.walk(tree))
        called = {a.asname or a.name: a.name for n in nodes if isinstance(n, ast.Import) for a in n.names if a.name in writers}
        # `other.WORK = ...` anywhere
        given = {called.get(x.value.id) for n in nodes if isinstance(n, ast.Assign) for x in n.targets if isinstance(x, ast.Attribute) and x.attr == "WORK" and isinstance(x.value, ast.Name)}
        used = {(n.module, a.name) for n in nodes if isinstance(n, ast.ImportFrom) and n.module in writers for a in n.names}
        used |= {(called[n.value.id], n.attr) for n in nodes if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in called and isinstance(n.ctx, ast.Load)}
        wrong += [f"{name} uses {what} of {other}, which writes to the folder of that" for other, what in sorted(used) if what in writers[other] and other not in given and other != name]
    return wrong


def groups_on_this_system() -> None:
    """A group that is not for this system says so, and is told; one that says nothing and checks nothing is a failure."""
    with tempfile.TemporaryDirectory(prefix="groups-") as place:
        (pathlib.Path(place) / "three_groups.py").write_text("from groups import NotHere\nchecks, failures = 0, []\ndef away():\n    raise NotHere('no such thing')\ndef silent():\n    pass\n"
                                                              "def late():\n    failures.append('x')\n    raise NotHere('the rest')\n")
        sys.path.insert(0, place)
        got = {}
        for group in ("away", "silent", "late"):
            sys.modules.pop("three_groups", None)
            with contextlib.redirect_stdout(io.StringIO()) as more:
                _, _, failed, printed, _, here = groups.one(("three_groups", group, str(pathlib.Path(place) / "work")))
            got[group] = failed, here, printed.strip() + more.getvalue()
        sys.path.remove(place)
    expect("one that is not for this system", got["away"] == (0, False, "NOT TRIED: away: no such thing"), got)
    expect("one that checks nothing and does not say why", got["silent"][:2] == (1, True) and "checked nothing" in got["silent"][2], got)
    expect("a failure before that stays one", got["late"][0] == 1, got)


def with_the_real_table() -> None:
    texts = {p.stem: p.read_text(encoding="utf-8") for p in pathlib.Path(__file__).parent.glob("*.py")}
    expect("no two tests write into one folder", not (got := shared_folders(texts)), got)
    small = {"one": "WORK = 1\ndef write():\n    WORK\ndef far():\n    write()\ndef other(): pass\n", "two": "WORK = 1\n", "three": "from one import other\n", "four": "from one import far\n", "five": "import one\none.write()\n", "six": "import one\none.WORK = 3\none.write()\n"}
    expect("and those that do are found", len(got := shared_folders(small)) == 3 and "two" in got[0] and "four uses far" in got[1] and "five uses write" in got[2], got)
    every = set(check.every_step())
    asks = lambda *files: set(check.chosen(list(files))[0])
    for file in ("src/document.blood", "src/keeper.blood", "src/a_new_one.blood", "package.blood", ".blood-version", "scripts/env.sh", "scripts/check.sh", "tools/check.py", "tools/processes_of_mine/x", "requirements.txt", "a_new_folder/file", "blood-lint.json"):
        expect(f"{file} asks for everything", asks(file) == every, every - asks(file))
    for file, some, none in (("src/pii_find.blood", "build test pii redact pfuzz long1 long6", "lock compress edit"), ("src/redact_cells.blood", "redact attacks proof screen", "lock layout long1"), ("src/layout_html_grid.blood", "layout own", "redact lock"),
                             ("src/lock.blood", "lock compress", "layout redact"), ("README.md", "readme addresses render", "redact lock"), ("docs/releasing.md", "addresses", "build readme"), ("tools/redact_test.py", "redact attacks proof", "lock pii"), ("tools/pdf_reader.py", "redact lock edit compress", "pii")):
        got = asks(file)
        expect(f"{file} asks for {some}", set(some.split()) & every <= got and not set(none.split()) & got, sorted(got))
    expect("one that asks for all, among others", asks("README.md", "src/document.blood") == every)
    expect("nothing changed", asks() == {s.name for s in check.STEPS if "every" in s.areas.split()}, asks())
    expect("every step is asked for by some source or by all files", all(set(s.areas.split()) & ({"every", "code", check.PACKAGES} | {a for _, areas in check.SOURCES for a in areas.split()}) for s in check.STEPS))
    expect("needs are asked for too", all(set(s.needs.split()) <= set(check.with_needs({s.name: ""})) for s in check.STEPS))
    text = "def a():\n    pass\ndef b():\n    pass\ndef c(x):\n    pass\ndef d():\n    pass\nd()\n"
    expect("a group that nothing runs is found", groups.forgotten(text, ["a"]) == ["b"], groups.forgotten(text, ["a"]))
    tracked = subprocess.run(["git", "ls-files", "*.blood"], cwd=check.ROOT, capture_output=True, text=True).stdout.split()
    loose = [f for f in tracked if not any(f == s or f.startswith(f"{s}/") for s in built.sources())]
    expect("a build that is kept is known by every source", tracked and not loose, loose)
    # a change of the tables alone asks for the steps that are new or others, and for all when anything else differs or a file asks for less
    text = pathlib.Path(check.__file__).read_text(encoding="utf-8")
    row, forms = '    Step("read", "tools/read_test.py", "reading", 2),\n', '    ("src/forms*.blood", "forms edit pii redact images links tag"),\n'
    alter = lambda a, b: check.of_tables(text, text.replace(a, b, 1), tracked) if text.count(a) else "not in the table"  # noqa: E731
    tracked = subprocess.run(["git", "ls-files"], cwd=check.ROOT, capture_output=True, text=True).stdout.split("\n")
    for name, got, wanted in (
        ("a new step", alter(row, row + row.replace('"read"', '"new"', 1)), ["new"]), ("a step with another command", alter(row, row.replace("read_test.py", "read_test.py --more")), ["read"]), ("nothing", alter(row, row), []),
        ("a step that is gone", alter(row, ""), None), ("a row for a new source", alter(forms, forms + '    ("src/brand_new.blood", "forms"),\n'), []), ("a source that asks for more", alter(forms, forms.replace("links", "links html")), []),
        ("a source that asks for less", alter(forms, forms.replace(" links", "")), None), ("a row that hides another", alter(forms, '    ("src/forms_*.blood", "forms"),\n' + forms), None), ("one that no longer asks for all", alter('"cli *"', '"cli"'), None),
        ("the runner itself", alter("time.sleep(0.05)", "time.sleep(0.06)"), None), ("another table", alter('"pii": "pii"', '"pii": "text"'), None), ("a comment", alter("# ---- running ----", "# ---- at work ----"), []),
    ):
        expect(f"tables: {name}", got == wanted, got)
    here = pathlib.Path(__file__).parent
    parts = set(re.findall(r'"(\w+)": \1\b', re.search(r"^    parts = \{.*\}$", (here / "windows_test.py").read_text(encoding="utf-8"), re.M)[0]))
    asked = {w for _, command, *_ in windows_all.TESTS if command.startswith("windows_test.py") for w in command.split()[1:]}
    expect("every part of the test for Windows is in the list", parts and parts == asked, parts ^ asked)
    expect("and every script of it is there", all((here / command.split()[0]).is_file() for _, command, *_ in windows_all.TESTS))
    kept = check.STEPS[:]
    check.STEPS[:] = [dataclasses.replace(s, needs="build") if s.name == "proof2" else s for s in kept]
    with contextlib.redirect_stdout(io.StringIO()) as said:
        code = check.look()
    check.STEPS[:] = kept
    expect("the look finds a need that is not said", code == 1 and "proof2 uses build/probes" in said.getvalue(), said.getvalue())
    code, out = call("--plan", "--only", "attacks")
    expect("a plan runs nothing", code == 0 and "attacks" in out and "build" in out, out)


def main() -> int:
    with_the_real_table()
    groups_on_this_system()
    kept = check.STEPS[:], check.ROOT, check.RUNS
    with tempfile.TemporaryDirectory(prefix="check-") as folder:
        os.environ["PDFBLOOD_BUILD_CACHE"] = str(pathlib.Path(folder) / "cache")
        # A whole run gives this to its steps, and this test is one of them. It is set here also when the test runs by itself, so that
        # the next line is missed at once and not first in a whole run: the runs below begin without it
        os.environ["BLOOD_NO_VERDICT_CACHE"] = "1"
        del os.environ["BLOOD_NO_VERDICT_CACHE"]
        check.ROOT = pathlib.Path(folder) / "repository"
        check.RUNS = check.ROOT / "build" / "check"
        check.ROOT.mkdir()
        with_own_table()
        beside_each_other()
    check.STEPS[:], check.ROOT, check.RUNS = kept
    print(f"check: {checks} checks, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
