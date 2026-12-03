#!/usr/bin/env python3
"""The tests that need the evaluation image, run in it (prereg/M9.md §8 step 3: "the whole test suite passes").

On the PC and on the board the tests of the frame preparation and of the evaluation that need OpenCV or pycocotools
are skipped, and a suite with skipped tests still passes. This tool runs those tests' modules where nothing of
theirs is skipped, and records the counts, so that tools/m9_checks.py can require them:

  MSYS_NO_PATHCONV=1 python tools/eval/pc_run.py --kind check --name m9_image_tests -- tools/m9_image_tests.py

The modules: tests/test_m9_prep.py and tests/test_m9_coco.py (M9's: no test of theirs may be skipped here), and
tests/test_m4_prep.py and tests/test_m4_coco.py (M4's, whose tools M9's reuse). Each is run whole with unittest.
No model, no frame of M9 and no label of COCO takes part: the tests use synthetic images, detections and labels.
Writes <record>/m9_image_tests.csv: per module the tests run, the failures, the errors and the skipped tests with
their names; passed 1 when no module has a failure or an error and M9's modules have no skipped test. Run kind
check. Exit 0 when passed, 1 when not, 2 for an unusable record directory.
"""
import argparse
import csv
import io
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MODULES = ("test_m9_prep", "test_m9_coco", "test_m4_prep", "test_m4_coco")
NO_SKIP = ("test_m9_prep", "test_m9_coco")  # M9's: every test of theirs runs in the evaluation image
HEADER_KEYS = ["start_time_utc", "run_kind", "prereg_v1_commit", "freeze_m1_commit", "prereg_m4_commit",
               "freeze_m4_commit", "prereg_m9_commit", "freeze_m9_commit", "amendment", "code_commit", "code_status",
               "eval_image", "eval_image_id"]


def run_module(name, stream=None):
    """(tests run, failures, errors, the skipped tests' ids) of one test module, run whole."""
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    result = unittest.TextTestRunner(stream=stream or sys.stdout, verbosity=1).run(suite)
    return (result.testsRun, len(result.failures) + len(result.unexpectedSuccesses), len(result.errors),
            [test.id() for test, _ in result.skipped])


def judge(results):
    """Whether the modules' results pass: {module: (run, failures, errors, skipped ids)} -> (passed, problems)."""
    problems = []
    for name in MODULES:
        if name not in results:
            problems.append(f"{name} was not run")
            continue
        run, failures, errors, skipped = results[name]
        if run == 0:
            problems.append(f"{name} ran no test")
        if failures or errors:
            problems.append(f"{name}: {failures} failures, {errors} errors")
        if name in NO_SKIP and skipped:
            problems.append(f"{name}: {len(skipped)} tests skipped in the evaluation image")
    return not problems, problems


def rows_of(results):
    passed, problems = judge(results)
    rows = []
    for name in MODULES:
        run, failures, errors, skipped = results.get(name, (0, 0, 0, []))
        rows += [(f"tests_{name}", run), (f"failures_{name}", failures), (f"errors_{name}", errors),
                 (f"skipped_{name}", len(skipped)), (f"skipped_names_{name}", " ".join(skipped) or "none")]
    return rows + [("problems", "; ".join(problems) or "none"), ("passed", int(passed))], passed


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--record", default="/record")
    a = ap.parse_args(argv)
    record = Path(a.record)
    try:
        pc = json.loads((record / "pc.json").read_text(encoding="utf-8"))
        if pc.get("run_kind") != "check":
            raise ValueError(f"run kind {pc.get('run_kind')}: the tests are a check (M9 §8 step 3)")
    except (OSError, ValueError) as e:
        print(f"m9_image_tests: {e}", file=sys.stderr)
        return 2
    for d in (REPO / "tools", REPO / "tests"):  # python3 -I leaves the script's directory off the path
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    results = {}
    for name in MODULES:
        print(f"== {name}", flush=True)
        try:
            results[name] = run_module(name)
        except Exception as e:  # a module that cannot be imported: an error of that module, not of this tool
            print(f"m9_image_tests: {name}: {type(e).__name__}: {e}", flush=True)
            results[name] = (0, 0, 1, [])
    rows, passed = rows_of(results)
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows([("key", "value")] + rows)
    text = "".join(f"# {k}: {pc.get(k, '')}\n" for k in HEADER_KEYS) + table.getvalue()
    (record / "m9_image_tests.csv").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
