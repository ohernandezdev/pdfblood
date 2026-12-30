"""Runs the groups of a test beside each other, each in a process and a folder of its own, and counts what they check.

A test that is run so is a module with `check`, which counts in `checks` and puts what is wrong into `failures`, with WORK, the folder it
writes to, and with its groups as functions. `prepare`, when it has one, makes the files that every group expects; `finish` looks at what the group has
made."""

import argparse
import ast
import concurrent.futures
import contextlib
import importlib
import io
import multiprocessing
import os
import pathlib
import shutil
import sys
import time
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


class NotHere(Exception):
    """What a group raises that is not for this system, with the reason: it is no failure, and is told as NOT TRIED."""


def one(job: tuple[str, str, str]) -> tuple[str, int, int, str, float, bool]:
    """The name of a group, how much it checked and how much of that failed, what it printed, its seconds, and whether it is for this system."""
    module, group, folder = job
    test = importlib.import_module(module)
    test.WORK = pathlib.Path(folder) / group
    test.WORK.mkdir(parents=True)
    printed, began, failed, here = io.StringIO(), time.monotonic(), 0, True
    with contextlib.redirect_stdout(printed):
        try:
            if hasattr(test, "prepare"):
                test.prepare()
            getattr(test, group)()
            if hasattr(test, "finish"):
                test.finish()
        except NotHere as e:
            here = False
            print(f"NOT TRIED: {group.removeprefix('group_')}: {e}")
        except (Exception, SystemExit) as e:
            failed = 1
            print(f"FAIL {group}: " + (str(e) if isinstance(e, SystemExit) else traceback.format_exc()))
    failed += len(test.failures)
    if not test.checks and not failed and here:
        # it may have nothing to do on this system, but then it has to say so
        failed = 1
        print(f"FAIL {group}: it checked nothing")
    if not failed:
        shutil.rmtree(test.WORK, ignore_errors=True)
    # the compiler refuses a directory that holds links or pipes
    for f in list(test.WORK.rglob("*")):
        if f.is_symlink() or f.is_fifo():
            f.unlink()
    return group, test.checks, failed, printed.getvalue(), time.monotonic() - began, here


def forgotten(source: str, groups: list[str]) -> list[str]:
    """Functions without arguments that are in no group and that nothing in the file names: tests that would never run."""
    tree = ast.parse(source)
    named = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    a = [f for f in tree.body if isinstance(f, ast.FunctionDef) and not (f.args.args or f.args.posonlyargs or f.args.kwonlyargs)]
    return [f.name for f in a if f.name not in {*groups, *named, "prepare", "finish"}]


def main(module: str, title: str, groups: list[str], prefix: str = "") -> int:
    """`groups` are the names of functions, the longest first; words of the command line choose among them, without `prefix`."""
    p = argparse.ArgumentParser(description=sys.modules["__main__"].__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("groups", nargs="*", help="only these; without any, all")
    p.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    p.add_argument("--slowest", action="store_true", help="say how long each took")
    a = p.parse_args()
    if unknown := [g for g in a.groups if prefix + g not in groups]:
        p.error(f"no group {' '.join(unknown)}; there are {' '.join(g.removeprefix(prefix) for g in groups)}")
    test = importlib.import_module(module)
    chosen = [g for g in groups if not a.groups or g.removeprefix(prefix) in a.groups]
    # two calls with other groups can run beside each other
    folder = test.WORK.with_name("-".join([test.WORK.name, *a.groups[:1]]))
    shutil.rmtree(folder, ignore_errors=True)
    checks, failed, took, elsewhere = 0, 0, [], []
    # a process that dies ends all of it here, where a Pool would wait for its answer
    way = multiprocessing.get_context("forkserver" if "forkserver" in multiprocessing.get_all_start_methods() else "spawn")
    with concurrent.futures.ProcessPoolExecutor(min(a.jobs, len(chosen)), way, max_tasks_per_child=1) as pool:
        for done in concurrent.futures.as_completed([pool.submit(one, (module, g, str(folder))) for g in chosen]):
            group, n, bad, lines, seconds, here = done.result()
            print(lines, end="", flush=True)
            checks, failed = checks + n, failed + bad
            took.append((seconds, n, group))
            elsewhere += [] if here else [group.removeprefix(prefix)]
    if a.slowest:
        for seconds, n, group in sorted(took, reverse=True):
            print(f"{seconds:6.2f} s {n:5} checks  {group.removeprefix(prefix)}")
    for name in forgotten(pathlib.Path(test.__file__).read_text(encoding="utf-8"), groups):
        failed += 1
        print(f"FAIL {name}: no group runs it")
    if len(took) != len(chosen):
        failed += 1
        print(f"FAIL {len(chosen) - len(took)} groups gave no answer")
    print(f"{title}: {checks} checks in {len(took)} groups, {failed} failed" + (f"; NOT TRIED here: {', '.join(sorted(elsewhere))}" if elsewhere else ""))
    return 1 if failed else 0
