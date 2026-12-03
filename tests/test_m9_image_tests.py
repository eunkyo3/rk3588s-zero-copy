#!/usr/bin/env python3
"""Tests for tools/m9_image_tests.py (prereg/M9.md §8 step 3: "the whole test suite passes"): the tool that runs,
in the evaluation image, the tests the suite skips elsewhere, and records that none of M9's was skipped there. What
passes and what does not, the record it writes, and a module run whole.

Usage: python3 tests/test_m9_image_tests.py
"""
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import m9_image_tests as it  # noqa: E402

ALL = {name: (20, 0, 0, []) for name in it.MODULES}


class Judge(unittest.TestCase):
    def test_every_module_run_and_none_of_m9_s_skipped(self):
        self.assertEqual(it.judge(ALL), (True, []))
        self.assertEqual(it.MODULES, ("test_m9_prep", "test_m9_coco", "test_m4_prep", "test_m4_coco"))
        self.assertEqual(it.NO_SKIP, ("test_m9_prep", "test_m9_coco"))

    def test_a_skipped_test_of_m9_s_does_not_pass(self):
        # what the suite hides outside the image: a skipped test is not a passed one
        passed, problems = it.judge({**ALL, "test_m9_coco": (36, 0, 0, ["WithCOCOeval.test_the_evaluation"])})
        self.assertFalse(passed)
        self.assertEqual(problems, ["test_m9_coco: 1 tests skipped in the evaluation image"])
        # M4's modules are not M9's subject: their skips are recorded, and do not fail this check
        self.assertEqual(it.judge({**ALL, "test_m4_coco": (11, 0, 0, ["x"])}), (True, []))

    def test_failures_errors_and_modules_that_did_not_run(self):
        for results, what in (({**ALL, "test_m4_prep": (13, 1, 0, [])}, "test_m4_prep: 1 failures, 0 errors"),
                              ({**ALL, "test_m9_prep": (20, 0, 2, [])}, "test_m9_prep: 0 failures, 2 errors"),
                              ({**ALL, "test_m9_prep": (0, 0, 0, [])}, "test_m9_prep ran no test"),
                              ({k: v for k, v in ALL.items() if k != "test_m9_coco"}, "test_m9_coco was not run")):
            passed, problems = it.judge(results)
            self.assertFalse(passed)
            self.assertIn(what, problems)

    def test_the_rows(self):
        rows, passed = it.rows_of({**ALL, "test_m4_prep": (13, 0, 0, ["a.b", "c.d"])})
        rows = dict(rows)
        self.assertTrue(passed)
        self.assertEqual((rows["tests_test_m4_prep"], rows["skipped_test_m4_prep"], rows["skipped_names_test_m4_prep"]),
                         (13, 2, "a.b c.d"))
        self.assertEqual((rows["skipped_names_test_m9_prep"], rows["problems"], rows["passed"]), ("none", "none", 1))
        rows, passed = it.rows_of({})
        self.assertFalse(passed)
        self.assertEqual(dict(rows)["passed"], 0)


class Run(unittest.TestCase):
    def module(self):
        class Some(unittest.TestCase):
            def test_passes(self):
                pass

            @unittest.skip("needs the image")
            def test_skipped(self):
                pass

            def test_fails(self):
                self.fail("on purpose")

        module = types.ModuleType("fake_m9_tests")
        module.Some = Some
        return module

    def test_a_module_is_run_whole_and_counted(self):
        with mock.patch.dict(sys.modules, {"fake_m9_tests": self.module()}):
            run, failures, errors, skipped = it.run_module("fake_m9_tests", stream=io.StringIO())
        self.assertEqual((run, failures, errors), (3, 1, 0))
        self.assertEqual(len(skipped), 1)
        self.assertIn("test_skipped", skipped[0])

    def test_the_record(self):
        with tempfile.TemporaryDirectory() as t:
            record = Path(t)
            (record / "pc.json").write_text(json.dumps({"run_kind": "check", "start_time_utc": "2026-12-04T05:50:00Z",
                                                        "code_commit": "c" * 40, "prereg_m9_commit": "9" * 40}),
                                            encoding="utf-8")
            with mock.patch.object(it, "run_module", lambda name: ALL[name]), redirect_stdout(io.StringIO()):
                self.assertEqual(it.main(["--record", str(record)]), 0)
            text = (record / "m9_image_tests.csv").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# start_time_utc: 2026-12-04T05:50:00Z\n# run_kind: check\n"))
            self.assertIn(f"# prereg_m9_commit: {'9' * 40}\n", text)
            self.assertIn("tests_test_m9_coco,20\n", text)
            self.assertTrue(text.endswith("problems,none\npassed,1\n"))
            skipped = {**ALL, "test_m9_prep": (20, 0, 0, ["Frames.test_the_frames_and_their_check"])}
            with mock.patch.object(it, "run_module", lambda name: skipped[name]), redirect_stdout(io.StringIO()):
                self.assertEqual(it.main(["--record", str(record)]), 1)
            self.assertIn("passed,0\n", (record / "m9_image_tests.csv").read_text(encoding="utf-8"))

            def broken(name):
                raise ImportError(f"no {name}")

            with mock.patch.object(it, "run_module", broken), redirect_stdout(io.StringIO()):
                self.assertEqual(it.main(["--record", str(record)]), 1)  # a module that cannot be imported: an error
            self.assertIn("errors_test_m9_prep,1\n", (record / "m9_image_tests.csv").read_text(encoding="utf-8"))

    def test_it_is_a_check(self):
        with tempfile.TemporaryDirectory() as t:
            record = Path(t)
            (record / "pc.json").write_text(json.dumps({"run_kind": "m9"}), encoding="utf-8")
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(it.main(["--record", str(record)]), 2)
            self.assertIn("the tests are a check", err.getvalue())
            with redirect_stderr(io.StringIO()):
                self.assertEqual(it.main(["--record", str(record / "none")]), 2)


if __name__ == "__main__":
    unittest.main()
