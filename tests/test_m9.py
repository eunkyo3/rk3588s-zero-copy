#!/usr/bin/env python3
"""Tests for M9's parts (prereg/M9.md) in tools/stream_session.py and tools/check_prereg_order.py: the sweep m9_s and
m9-check (§1, §4, §8 steps 2 and 3); the YOLOv8s model's SHA-256 from src/core/report.h; P_cap,s from its session's
records and from the amendment's constant, n_30 and the saturation labels (§1, §5); rule 3 by P_cap,s (§4); the check
that a run shows its arm's options, its model and its run kind (§4); the schedule and the dry run (§4, §8 step 3);
the sessions' gates (§8, §9); and the order check (§8).

Usage: python3 tests/test_m9.py
"""
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import stream_session as ss  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_check_prereg_order import AFTER, Case  # noqa: E402
from test_m8 import RUNS_COLUMNS, InTmp, close, session, write_tsv  # noqa: E402

UTC = dt.timezone.utc
F9 = "f9" * 20
V8S = "5" * 64  # a SHA-256 standing for the YOLOv8s model's
# M9 §4's order as M9.md writes it: "B→C, C→B, B→C"
ORDER_TEXT = "B→C, C→B, B→C"
P_CAP_NAME = "20261205T000000Z_p_cap_s"


def report_h(root, sha):
    d = Path(root) / "src" / "core"
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.h").write_text('// a header\nconstexpr const char* kYolov8nSha256 = "04a7";\n'
                                f'constexpr const char* kYolov8sSha256 = "{sha}";\n', encoding="utf-8")


def calib_samples(run, loads, warmup=2, window=3):
    """A run's samples.csv as tools/calib_npu writes it: the header's warmup_s and duration_s, and one row per second
    with the three cores' loads, which are loads inside the window and 0 outside (rows warmup − 1 to warmup + window
    − 1 are the window's, tools/m8_report.py's window_samples)."""
    rows = [f"{t}.000," + ",".join(str(v if warmup - 1 <= t - 1 < warmup + window else 0) for v in loads)
            for t in range(1, warmup + window + 3)]
    (Path(run) / "samples.csv").write_text(f"# warmup_s: {warmup}\n# duration_s: {window}\n"
                                           "t_s,npu_load0,npu_load1,npu_load2\n" + "\n".join(rows) + "\n",
                                           encoding="utf-8")


def p_cap_session(root, values, name=P_CAP_NAME, settings=None, repeats=()):
    """A session of tools/m9_calib.sh under root (results/calibration): values: per repetition, the inferences per
    second of its --with-post run as text, or None for a run invalid twice; repeats: the repetitions whose first
    attempt failed and whose repeat is the valid run."""
    d = Path(root) / name
    d.mkdir(parents=True)
    s = {"run_kind": "calibration", "model": "yolov8s", "cpus": "a76", "idle_s": "600", "warmup_s": "20",
         "duration_s": "120", **(settings or {})}
    (d / "session.txt").write_text("".join(f"{k}: {v}\n" for k, v in s.items()), encoding="utf-8")
    rows = []
    for rep, value in enumerate(values, 1):
        attempts = [(1, 1), (2, 0)] if rep in repeats else [(1, 0)] if value is not None else [(1, 1), (2, 1)]
        for attempt, code in attempts:
            run = f"p_cap_s_3c_r{rep}" + ("_repeat" if attempt == 2 else "")
            rows.append(dict(repetition=rep, measurement="p_cap", cores=3, cpus="a76", attempt=attempt, dir=run,
                             exit=code, gate_soc_mc=40000, start_utc=f"2026-12-05T00:{10 + rep}:00Z",
                             end_utc=f"2026-12-05T00:{10 + rep}:30Z"))
            if code == 0:
                (d / run).mkdir()
                (d / run / "summary.csv").write_text(
                    f"# start_time_utc: 2026-12-05T00:{10 + rep}:00Z\n# run_kind: calibration\nkey,value\n"
                    f"inferences_per_s,{value}\n", encoding="utf-8")
                calib_samples(d / run, (80, 81, 82))
        raw = f"npu_raw_s_1c_r{rep}"
        rows.append(dict(repetition=rep, measurement="npu_raw", cores=1, cpus="a76", attempt=1, dir=raw, exit=0,
                         gate_soc_mc=40000, start_utc=f"2026-12-05T00:{10 + rep}:40Z",
                         end_utc=f"2026-12-05T00:{10 + rep}:50Z"))
        (d / raw).mkdir()
        (d / raw / "summary.csv").write_text("# run_kind: calibration\nkey,value\ninferences_per_s,36.6000\n",
                                             encoding="utf-8")
        calib_samples(d / raw, (94, 0, 0))
    write_tsv(d / "runs.tsv", rows, ("repetition", "measurement", "cores", "cpus", "attempt", "dir", "exit",
                                     "gate_soc_mc", "start_utc", "end_utc"))
    return d


class Model(unittest.TestCase):
    def test_the_fixed_sha256(self):
        with tempfile.TemporaryDirectory() as t:
            report_h(t, "")
            self.assertIsNone(ss.m9_model_sha256(t))  # before the conversion is recorded
            report_h(t, V8S)
            self.assertEqual(ss.m9_model_sha256(t), V8S)
            for bad in ("abc", "g" * 64, V8S + "0"):
                report_h(t, bad)
                with self.assertRaises(ss.Stop):
                    ss.m9_model_sha256(t)
            (Path(t) / "src/core/report.h").write_text("nothing\n", encoding="utf-8")
            with self.assertRaises(ss.Stop):
                ss.m9_model_sha256(t)
        with self.assertRaises(ss.Stop):
            ss.m9_model_sha256(Path(t) / "gone")

    def test_the_repository_s_header_is_readable(self):
        value = ss.m9_model_sha256(Path(__file__).resolve().parent.parent)
        self.assertTrue(value is None or len(value) == 64)

    def test_the_model_file(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(ss, "M9_NO_MODEL", None):
            report_h(t, "")
            self.assertIn("is not fixed in src/core/report.h", ss.m9_model_problem(t))
            (Path(t) / "models").mkdir()
            model = Path(t) / ss.M9_MODEL
            model.write_bytes(b"a model")
            report_h(t, ss.file_sha256(model))
            self.assertIsNone(ss.m9_model_problem(t))
            report_h(t, V8S)
            self.assertIn("not the fixed", ss.m9_model_problem(t))
            model.unlink()
            self.assertEqual(ss.m9_model_problem(t), f"no {ss.M9_MODEL}")


class Points(unittest.TestCase):
    def test_n_30(self):
        # n_30 = min(5, floor(0.8 × P_cap,s / 30)): its steps are at multiples of 37.5
        for p, n in (("37.4999", 0), ("37.5", 1), ("74.9999", 1), ("75", 2), ("100.0000", 2), ("112.5", 3), ("150", 4),
                     ("187.4999", 4), ("187.5", 5), ("194.2083", 5), ("1000", 5), ("0.0001", 0)):
            self.assertEqual(ss.m9_n30(Fraction(p)), n, p)
        self.assertEqual(ss.m9_n30("missing"), 0)
        self.assertEqual(ss.M9_AUX_MAX, 5)

    def test_saturation(self):
        # H1's point needs P_cap,s >= 50: 40 <= 0.8 × P_cap,s, met exactly at 50
        self.assertEqual(ss.m9_saturation(8, "main", Fraction(50)), "unsaturated")
        self.assertEqual(ss.m9_saturation(8, "main", Fraction("49.9999")), "saturated")
        self.assertEqual(ss.m9_saturation(2, "aux", Fraction(75)), "unsaturated")
        self.assertEqual(ss.m9_saturation(3, "aux", Fraction(75)), "saturated")
        self.assertEqual(ss.m9_saturation(8, "main", "missing"), "saturation unknown")

    def test_rule_3(self):
        self.assertTrue(ss.m9_rule3("m9_s", 8, "main", Fraction(100)))
        self.assertFalse(ss.m9_rule3("m9_s", 8, "main", Fraction(40)))  # saturated: run all the same, without rule 3
        self.assertFalse(ss.m9_rule3("m9_s", 8, "main", "missing"))  # "saturation unknown", without rule 3
        self.assertFalse(ss.m9_rule3("m9_s", 8, "main", None))
        self.assertFalse(ss.m9_rule3("m9_check", 8, "main", Fraction(100)))  # §8 step 3: rules 1, 2 and 4
        self.assertFalse(ss.m9_rule3("m8_lat", 8, "main", Fraction(100)))
        # the generic rule leaves the runs with YOLOv8s to m9_rule3, and judges m9-check's default run by §6.2
        self.assertFalse(ss.rule3_applies("m9_s", "B", 8, "main", ss.LIMIT, {}))
        self.assertFalse(ss.rule3_applies("m9_check", "B", 8, "main", ss.LIMIT, {}))
        self.assertTrue(ss.rule3_applies("m9_default", "C", 2, "main", ss.LIMIT, {}))

    def test_the_plan(self):
        plan = ss.m9_plan(Fraction(100))
        written = [tuple(pair.split("→")) for pair in ORDER_TEXT.split(", ")]
        self.assertEqual([order for _, _, _, order in plan], written * 2)
        self.assertEqual([(c, cond, r) for c, cond, r, _ in plan],
                         [(8, "main", 1), (8, "main", 2), (8, "main", 3), (2, "aux", 1), (2, "aux", 2), (2, "aux", 3)])
        self.assertEqual(len(ss.m9_plan(Fraction(30))), 3)  # n_30 = 0: the 30 fps point is not run
        self.assertEqual(len(ss.m9_plan("missing")), 3)
        self.assertEqual([p[0] for p in ss.m9_plan(Fraction(200), counts=[5])], [5, 5, 5])
        self.assertEqual([p[0] for p in ss.m9_plan(Fraction(200), counts=[8])], [8, 8, 8])

    def test_the_dry_run(self):
        runs = ss.m9_dry_run("100.5")
        self.assertEqual(len(runs), 12)
        self.assertEqual([(r[0], r[2], r[3], r[4]) for r in runs[:6]],
                         [("B", 8, "main", 1), ("C", 8, "main", 1), ("C", 8, "main", 2), ("B", 8, "main", 2),
                          ("B", 8, "main", 3), ("C", 8, "main", 3)])
        self.assertEqual({(r[2], r[3]) for r in runs[6:]}, {(2, "aux")})
        for arm, phase, _, _, _, options, kind, label in runs:
            self.assertEqual((options, kind, phase, label),
                             (["--variant", arm, "--model", "models/yolov8s_i8.rknn"], "m9", "m9_s", "unsaturated"))
        self.assertEqual(len(ss.m9_dry_run("missing")), 6)
        self.assertEqual({r[7] for r in ss.m9_dry_run("missing")}, {"saturation unknown"})
        self.assertEqual({r[7] for r in ss.m9_dry_run("45")[:6]}, {"saturated"})

    def test_the_sweep_and_the_options(self):
        self.assertEqual(ss.SWEEPS["m9_s"][2:], (("B", "C"), "m9"))
        self.assertTrue(ss.is_m9("m9_s"))
        self.assertFalse(ss.is_m9("m8_lat") or ss.is_m8("m9_s"))
        self.assertEqual(ss.session_kind("m9_s"), "m9")
        self.assertNotIn("m9_s", ss.ORDER)  # outside the others' order, as M8's sweeps
        self.assertEqual(ss.bench_args("C", "m9_s"), ["--variant", "C", "--model", "models/yolov8s_i8.rknn"])
        self.assertEqual(ss.bench_args("B", "m9_check"), ["--variant", "B", "--model", "models/yolov8s_i8.rknn"])
        self.assertEqual(ss.bench_args("C", "m9_default"), ["--variant", "C"])
        self.assertEqual(ss.m9_check_plan("default"), [("m9_default", "C", 2)])
        self.assertEqual(ss.m9_check_plan("arms"), [("m9_check", "B", 8), ("m9_check", "C", 8)])
        self.assertEqual((ss.M9_CODE_PATHS, ss.M9_CODE_TAG, ss.M9_SUPERSEDED, ss.M9_CHECK_DURATION),
                         (("src", "tools", "tests", "CMakeLists.txt"), "freeze-m9", (), 10))
        self.assertEqual(ss.PREREG_M9_COMMIT, "8c8adc4afcdcaaddf5eb0e8ca14fc7820da56f4d")
        self.assertEqual((ss.M9_MODELS, ss.M9_PASS_SUPERSEDED, ss.M9_PASS_STARTED, ss.M9_FIXED_FILE),
                         (("yolov8n", "yolov8s"), (), "pass_started.csv", "tools/m9_fixed.py"))

    def test_the_session_predicates(self):
        args = types.SimpleNamespace
        self.assertTrue(ss.m9_session(args(command="sweep", sweep="m9_s")))
        self.assertTrue(ss.m9_session(args(command="m9-check", sweep=None)))
        self.assertFalse(ss.m9_session(args(command="sweep", sweep="m8_lat")))
        self.assertFalse(ss.m9_session(args(command="m8-check", sweep=None)))
        self.assertFalse(ss.m8_session(args(command="sweep", sweep="m9_s")))


class PCapS(InTmp):
    """P_cap,s from its session's records, and as the amendment fixes it."""

    def test_the_median_of_the_valid_runs(self):
        d = p_cap_session("results/calibration", ["100.1000", "99.9000", "100.5000"])
        value, runs = ss.p_cap_s_of(d)
        self.assertEqual(value, Fraction("100.1"))
        self.assertEqual(runs, [("p_cap_s_3c_r1", "100.1000"), ("p_cap_s_3c_r2", "99.9000"),
                                ("p_cap_s_3c_r3", "100.5000")])

    def test_a_repeat_and_a_run_invalid_twice(self):
        d = p_cap_session("results/calibration", ["100.0000", None, "101.0000"], repeats=(1,))
        value, runs = ss.p_cap_s_of(d)
        self.assertEqual(value, Fraction("100.5"))  # two valid runs: their mean
        self.assertEqual([name for name, _ in runs], ["p_cap_s_3c_r1_repeat", "p_cap_s_3c_r3"])

    def test_missing(self):
        d = p_cap_session("results/calibration", [None, None, None])
        self.assertEqual(ss.p_cap_s_of(d), ("missing", []))

    def test_other_settings_are_not_the_session_s(self):
        for settings in ({"idle_s": "60"}, {"run_kind": "check"}, {"duration_s": "10"}, {"model": "yolov8n"}):
            with tempfile.TemporaryDirectory(dir=".") as t:
                d = p_cap_session(t, ["100.0000"] * 3, settings=settings)
                with self.assertRaises(ss.Stop):
                    ss.p_cap_s_of(d)

    def test_the_amendment_s_constant(self):
        root = Path("results/calibration")
        p_cap_session(root, ["100.1000", "99.9000", "100.5000"])
        self.assertEqual(ss.m9_p_cap_s(None, root), (None, None))  # before it is fixed
        self.assertEqual(ss.m9_p_cap_s((P_CAP_NAME, "100.1000"), root), (Fraction("100.1"), P_CAP_NAME))
        self.assertEqual(ss.m9_p_cap_s((P_CAP_NAME, "100.1"), root), (Fraction("100.1"), P_CAP_NAME))
        for bad in ((P_CAP_NAME, "100.2"), (P_CAP_NAME, "missing"), ("20261206T000000Z_p_cap_s", "100.1"),
                    (P_CAP_NAME, "abc"), (P_CAP_NAME, "-1"), ("p_cap_s", "100.1"), "100.1", (P_CAP_NAME,)):
            with self.assertRaises(ss.Stop, msg=bad):
                ss.m9_p_cap_s(bad, root)

    def test_the_constant_for_a_missing_value(self):
        root = Path("results/calibration")
        p_cap_session(root, [None, None, None])
        self.assertEqual(ss.m9_p_cap_s((P_CAP_NAME, "missing"), root), ("missing", P_CAP_NAME))
        with self.assertRaises(ss.Stop):
            ss.m9_p_cap_s((P_CAP_NAME, "100"), root)

    def test_before_the_amendment(self):
        with mock.patch.object(ss, "M9_P_CAP_S", None):  # the amendment of M9 §8 step 4 fixes it; no sweep before
            self.assertEqual(ss.m9_p_cap_s(), (None, None))


FIXED_NAMES = ("M9_P_CAP_S", "M9_NO_INJECTION", "M9_NO_MODEL", "M9_MANIFEST_SHA256", "M9_FRAME_HEAP",
               "M9_FRAME_DESCRIPTOR", "M9_C_TWICE", "M9_DUMP_SHA256")
FIXED = {"M9_MANIFEST_SHA256": "a" * 64, "M9_FRAME_HEAP": "system-uncached-dma32", "M9_FRAME_DESCRIPTOR": "a frame",
         "M9_C_TWICE": False, "M9_DUMP_SHA256": {"yolov8n": "d" * 64, "yolov8s": "e" * 64}}


class Fixed(unittest.TestCase):
    """tools/m9_fixed.py: the values the amendment of M9 §8 step 4 fixes, and what a pass must show of them."""

    def test_the_file_holds_only_the_amendment_s_values(self):
        # tools/m9_checks.py leaves this one file out when it asks whether the board's records are of one build
        # with the checkout. That is sound only while the file can hold no code: a docstring, and literals assigned
        # to these names.
        import ast

        tree = ast.parse((Path(__file__).resolve().parent.parent / ss.M9_FIXED_FILE).read_text(encoding="utf-8"))
        self.assertIsInstance(tree.body[0], ast.Expr)
        self.assertIsInstance(tree.body[0].value, ast.Constant)  # the docstring
        names = []
        for node in tree.body[1:]:
            self.assertIsInstance(node, ast.Assign, ast.dump(node)[:80])
            self.assertEqual(len(node.targets), 1)
            self.assertIsInstance(node.targets[0], ast.Name)
            ast.literal_eval(node.value)  # raises unless the value is a literal
            names.append(node.targets[0].id)
        self.assertEqual(tuple(names), FIXED_NAMES)

    def test_the_session_tool_gives_them_under_the_same_names(self):
        import m9_fixed

        for name in FIXED_NAMES:
            self.assertEqual(getattr(ss, name), getattr(m9_fixed, name), name)
        self.assertEqual(set(m9_fixed.M9_DUMP_SHA256), set(ss.M9_MODELS))

    def test_the_values_have_their_forms(self):
        # whatever the amendment has put there by now: each is unset, or of the form the tools read
        self.assertIn(type(ss.M9_NO_INJECTION), (bool,))
        self.assertIn(type(ss.M9_C_TWICE), (bool, type(None)))
        self.assertTrue(ss.M9_NO_MODEL is None or (isinstance(ss.M9_NO_MODEL, str) and ss.M9_NO_MODEL.strip()))
        for value in (ss.M9_MANIFEST_SHA256, *ss.M9_DUMP_SHA256.values()):
            self.assertTrue(value is None or ss.re.fullmatch(r"[0-9a-f]{64}", value), value)
        self.assertTrue(ss.M9_P_CAP_S is None or (len(ss.M9_P_CAP_S) == 2
                                                  and ss.re.fullmatch(ss.SESSION_NAME + ss.P_CAP_S, ss.M9_P_CAP_S[0])))

    def test_what_a_pass_must_show(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.multiple(ss, **FIXED):
            report_h(t, V8S)
            self.assertEqual(ss.m9_models_sha256(t), {"yolov8n": ss.YOLOV8N_SHA256, "yolov8s": V8S})
            self.assertEqual(ss.m9_fixed_values("yolov8s", t),
                             {"model_sha256": V8S, "manifest_sha256": "a" * 64, "frame_heap": "system-uncached-dma32",
                              "frame_descriptor": "a frame", "c_twice": "no", "compare_dump_sha256": "e" * 64})
            good = dict(ss.m9_fixed_values("yolov8n", t))
            self.assertEqual(ss.m9_pass_identity(good, "yolov8n", t), ([], []))
            self.assertEqual(good["model_sha256"], "04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee")
            for field in good:
                unset, wrong = ss.m9_pass_identity({**good, field: "x"}, "yolov8n", t)
                self.assertEqual((unset, len(wrong)), ([], 1), field)
                self.assertIn(f"its {field} is 'x'", wrong[0])
            self.assertEqual(len(ss.m9_pass_identity({}, "yolov8n", t)[1]), 6)  # a header that shows none of them
            self.assertTrue(ss.m9_pass_identity(good, "yolov8s", t)[1][0].startswith("its model_sha256 is "))
            with mock.patch.object(ss, "M9_C_TWICE", True):
                self.assertEqual(ss.m9_fixed_values("yolov8n", t)["c_twice"], "yes")
            # before the amendment, or without a model: not fixed, which is not the same as wrong
            with mock.patch.multiple(ss, M9_C_TWICE=None, M9_FRAME_HEAP=None):
                self.assertEqual(ss.m9_pass_identity(good, "yolov8n", t), (["frame_heap", "c_twice"], []))
            report_h(t, "")
            self.assertEqual(ss.m9_pass_identity(good, "yolov8s", t)[0], ["model_sha256"])

    def env_md(self, root, rows):
        path = Path(root) / ss.ENV_MD
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("## Registration\n\n| Stage | Commit | created_at |\n|---|---|---|\n" + "".join(
            f"| `{tag}` | `{commit}` | 2026-12-05T00:00:00Z |\n" for tag, commit in rows), encoding="utf-8")

    def test_a_pass_s_code_is_the_frozen_code(self):
        # §8 step 2, §9: the board's build, by its commit, against freeze-m9's code; what cannot be shown is refused
        built, asked = "b" * 40, []

        def git(code, said=""):
            def run(args):
                asked.append(args)
                return code, said
            return run

        with tempfile.TemporaryDirectory() as t:
            self.assertIn("cannot read docs/notes/env.md", ss.m9_pass_code_problem({"code_commit": built}, t, git(0)))
            self.env_md(t, [("freeze-m8", "8" * 40)])
            self.assertIn("has no row for freeze-m9", ss.m9_pass_code_problem({"code_commit": built}, t, git(0)))
            self.assertEqual(asked, [])  # nothing to compare with yet
            self.env_md(t, [("freeze-m9", F9), ("amend-A21", "a" * 40)])
            self.assertIsNone(ss.m9_pass_code_problem({"code_commit": built}, t, git(0)))
            self.assertEqual(asked, [["diff", "--quiet", built, F9, "--", ":(top)src", ":(top)tools", ":(top)tests",
                                      ":(top)CMakeLists.txt"]])
            self.assertIsNone(ss.m9_pass_code_problem({"code_commit": F9}, t, git(0)))  # the tag's own commit
            problem = ss.m9_pass_code_problem({"code_commit": built}, t, git(1))
            self.assertIn(f"its code ({built}) differs from freeze-m9's ({F9}) in src, tools, tests, CMakeLists.txt",
                          problem)
            for code, said in ((128, "fatal: bad object " + built), (None, "FileNotFoundError(2, 'git')"), (129, "")):
                problem = ss.m9_pass_code_problem({"code_commit": built}, t, git(code, said))
                self.assertIn("git cannot compare its code", problem, code)  # unknown commit, no git: never a pass
                self.assertIn(said.splitlines()[-1] if said else "no output", problem)
            asked.clear()
            for commit in (built[:12], built + "-dirty", "unknown", "", None):
                header = {} if commit is None else {"code_commit": commit}
                self.assertIn("not a full commit", ss.m9_pass_code_problem(header, t, git(0)), commit)
            self.assertEqual(asked, [])  # git is not asked about what is not a commit
            with mock.patch.object(ss, "M9_CODE_TAG", "amend-A21"):  # after an amendment that changes the code
                self.assertIsNone(ss.m9_pass_code_problem({"code_commit": built}, t, git(0)))
                self.assertEqual(asked[-1][2:4], [built, "a" * 40])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_a_pass_s_code_by_git(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as elsewhere:
            root = Path(t)

            def git(*args):
                return subprocess.run(["git", "-C", t, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                                      capture_output=True, text=True, check=True).stdout.strip()

            def commit(rel, text):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8")
                git("add", "-A")
                git("commit", "-q", "-m", rel)
                return git("rev-parse", "HEAD")

            git("init", "-q")
            for rel in ("tools/a.py", "tests/test_a.py", "CMakeLists.txt"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x\n", encoding="utf-8")
            frozen = commit("src/core/a.cpp", "int a;\n")
            self.env_md(t, [("freeze-m9", frozen)])
            later = commit(ss.ENV_MD, (root / ss.ENV_MD).read_text(encoding="utf-8") + "\nits row\n")  # the env row
            changed = commit("src/core/a.cpp", "int b;\n")
            cwd = Path.cwd()
            os.chdir(elsewhere)  # whatever the working directory
            try:
                self.assertIsNone(ss.m9_pass_code_problem({"code_commit": frozen}, t))
                self.assertIsNone(ss.m9_pass_code_problem({"code_commit": later}, t))  # the same code, a later commit
                self.assertIn("differs from freeze-m9's", ss.m9_pass_code_problem({"code_commit": changed}, t))
                self.assertIn("git cannot compare", ss.m9_pass_code_problem({"code_commit": "0" * 40}, t))
            finally:
                os.chdir(cwd)

    def test_a_pass_s_record_name(self):
        self.assertEqual(ss.m9_pass_model("20261207T010000Z_m9_pass_yolov8n"), "yolov8n")
        self.assertEqual(ss.m9_pass_model("20261207T010000Z_m9_pass_yolov8s"), "yolov8s")
        for name in ("m9_pass_yolov8n", "20261207T010000Z_m9_pass_yolov8m", "20261207T010000Z_m9_pass_yolov8n_2",
                     "20261207T010000Z_m9_trial_yolov8n", ""):
            self.assertIsNone(ss.m9_pass_model(name), name)

    def test_no_model(self):
        # §5: when the amendment says that there is no YOLOv8s model, nothing with it starts
        with tempfile.TemporaryDirectory() as t, mock.patch.object(ss, "M9_NO_MODEL", "the runtime refused it"):
            report_h(t, V8S)
            problem = ss.m9_model_problem(t)
            self.assertIn("there is no YOLOv8s model (M9 §5; M9_NO_MODEL of tools/m9_fixed.py: the runtime refused it)",
                          problem)


def env(model_k=2, stagger=False, pipeline="cpu4-7", metrics="cpu0"):
    return {"cores": {"pipeline": pipeline, "metrics_thread": metrics}, "sampler": {"stride": 6, "stagger": stagger},
            "queues": {"K": model_k, "Q1": 16, "Q2": 3, "N": 6},
            "threads_at_window_start": [{"comm": "dec-1", "affinity": "4-7"}, {"comm": "metrics", "affinity": "0"}]}


def header(arm="B", kind="m9", model=V8S, **more):
    return {"variant": arm, "stagger": "off", "post": "m1", "model_sha256": model, "run_kind": kind, **more}


class RunOptions(unittest.TestCase):
    def test_runs_that_show_their_options(self):
        self.assertEqual(ss.m9_run_problems("m9_s", "B", "m9", header(), env(), V8S), ([], None))
        self.assertEqual(ss.m9_run_problems("m9_default", "C", "check", header("C", "check", ss.YOLOV8N_SHA256), env(),
                                            ss.YOLOV8N_SHA256), ([], None))

    def test_a_run_that_does_not_show_them_stops_the_session(self):
        for h, e, what in ((header(model=ss.YOLOV8N_SHA256), env(), "model_sha256"),
                           (header("C"), env(), "variant"), (header(kind="check"), env(), "run_kind"),
                           (header(stagger="on"), env(), "stagger"), (header(post="neon"), env(), "post"),
                           (header(), env(pipeline="cpu0-3", metrics="cpu4"), "cpu4-7 and cpu0"),
                           (header(), env(stagger=True), "sampler's stagger"), (header(), env(model_k=4), "K 4"),
                           (header(), None, "env.json cannot be read")):
            reasons, external = ss.m9_run_problems("m9_s", "B", "m9", h, e, V8S)
            self.assertEqual(external, "a run's options are not its arm's", what)
            self.assertIn(what, reasons[0])
            self.assertIn("(M9 §1, §4)", reasons[0])


class Judge(InTmp):
    """Session.judge on a finished M9 run, with its files."""

    def judged(self, phase="m9_s", arm="B", channels=8, condition="main", code=0, made=True, head=None, env_=None,
               drops=0, run_kind="m9", p_cap=Fraction(100)):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d, m9_p_cap=p_cap, m9_model=V8S, freeze_m9=F9)
        s.clock_offset = lambda: (0.0, 0.001)
        s.pc = lambda command, **kw: ""
        s.trips, s.fixed = {"soc-thermal": 85000}, dict.fromkeys(ss.DOMAINS, 0)
        run_dir = d / "run"
        start, end = dt.datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC), dt.datetime(2026, 12, 6, 0, 2, 31, tzinfo=UTC)
        o = ss.Outcome()
        o.code = code
        if made:
            run_dir.mkdir()
            model = ss.YOLOV8N_SHA256 if phase == "m9_default" else V8S
            h = header(arm, run_kind, model) if head is None else head
            (run_dir / "summary.csv").write_text(
                "".join(f"# {k}: {v}\n" for k, v in h.items()) + "key,value\n"
                + "".join(f"freq_min_{k},1\n" for k in ss.DOMAINS)
                + "warmup_start_utc,2026-12-06T00:00:10Z\nwindow_end_utc,2026-12-06T00:02:30Z\n", encoding="utf-8")
            (run_dir / "channels.csv").write_text(f"channel,decoder_drops,ended_early\n1,{drops},0\n", encoding="utf-8")
            (run_dir / "samples.csv").write_text("t_s,temp_mc_soc-thermal\n1,40000\n", encoding="utf-8")
            (run_dir / "env.json").write_text(json.dumps(env() if env_ is None else env_), encoding="utf-8")
        s.judge(o, run_dir, phase, arm, channels, condition, start, end, 0, run_kind)
        close(s)
        return o

    def test_a_valid_run(self):
        for phase, arm, kind in (("m9_s", "B", "m9"), ("m9_s", "C", "m9"), ("m9_check", "C", "check"),
                                 ("m9_default", "C", "check")):
            o = self.judged(phase, arm, run_kind=kind)
            self.assertEqual((o.reasons, o.external), ([], None), phase)

    def test_a_run_that_does_not_show_its_model_stops_the_session(self):
        o = self.judged(head=header(model=ss.YOLOV8N_SHA256))
        self.assertEqual(o.external, "a run's options are not its arm's")
        o = self.judged(phase="m9_default", arm="C", run_kind="check", head=header("C", "check", V8S))
        self.assertEqual(o.external, "a run's options are not its arm's")

    def test_a_refused_run_stops_the_session(self):
        o = self.judged(code=1, made=False)
        self.assertEqual(o.external, "bench_main refused an M9 run's options")
        o = self.judged(code=1)  # it failed later: an invalid run, repeated
        self.assertEqual((o.reasons, o.external), (["bench exit 1"], None))

    def test_rule_3_by_p_cap_s(self):
        o = self.judged(drops=2)
        self.assertEqual(o.reasons, ["2 decoder drops at an unsaturated condition (rule 3)"])
        self.assertEqual(self.judged(drops=2, p_cap=Fraction(45)).reasons, [])  # saturated for YOLOv8s
        self.assertEqual(self.judged(drops=2, p_cap="missing").reasons, [])  # saturation unknown
        self.assertEqual(self.judged(channels=2, condition="aux", drops=2).reasons,
                         ["2 decoder drops at an unsaturated condition (rule 3)"])
        self.assertEqual(self.judged(channels=4, condition="aux", drops=2).reasons, [])  # 120 > 0.8 × 100
        self.assertEqual(self.judged(phase="m9_check", run_kind="check", drops=2).reasons, [])  # rules 1, 2 and 4
        self.assertEqual(self.judged(phase="m9_default", arm="C", channels=2, run_kind="check", drops=2).reasons,
                         ["2 decoder drops at an unsaturated condition (rule 3)"])


class Commands(InTmp):
    """bench_main's command line for M9's runs (Session.attempt, Session.run)."""

    def bench_command(self, phase, arm, channels, condition, run_kind, repetition=1, freeze=F9):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d, freeze_m9=freeze)
        cmds = []

        def sh(cmd, out_file, timeout=120):
            cmds.append(cmd)
            if cmd[0] == "./build/bench_main":
                raise ss.Interrupted("signal SIGTERM")
            return 0

        s.sh = sh
        with redirect_stdout(io.StringIO()), self.assertRaises(ss.Stop):
            s.run(phase, arm, channels, condition, run_kind, repetition)
        close(s)
        return [c for c in cmds if c[0] == "./build/bench_main"][0], d

    def test_the_commands(self):
        source = ["--source", "rtsp://10.88.0.1:8554/ch{n}"]
        times = ["--warmup", "1", "--duration", "1"]
        cmd, d = self.bench_command("m9_s", "B", 8, "main", "m9", repetition=2)
        self.assertEqual(cmd, ["./build/bench_main", "--variant", "B", "--model", "models/yolov8s_i8.rknn",
                               "--channels", "8", *source, "--condition", "main", *times, "--run-kind", "m9",
                               "--repetition", "2", "--freeze-commit", ss.FREEZE_M1_COMMIT, "--freeze-m9-commit", F9,
                               "--out", str(d / "01_m9_s_B_8ch_r2")])
        cmd, d = self.bench_command("m9_s", "C", 2, "aux", "m9", repetition=3)
        self.assertEqual(cmd[1:5], ["--variant", "C", "--model", "models/yolov8s_i8.rknn"])
        self.assertEqual(cmd[cmd.index("--condition") + 1], "aux")
        self.assertEqual(cmd[-4:], ["--freeze-m9-commit", F9, "--out", str(d / "01_m9_s_C_2ch_r3")])
        cmd, d = self.bench_command("m9_check", "B", 8, "main", "check", freeze="none")
        self.assertEqual(cmd[1:5], ["--variant", "B", "--model", "models/yolov8s_i8.rknn"])
        self.assertEqual(cmd[-4:], ["--freeze-m9-commit", "none", "--out", str(d / "01_m9_check_B_8ch")])
        cmd, d = self.bench_command("m9_default", "C", 2, "main", "check", freeze="none")
        self.assertEqual(cmd, ["./build/bench_main", "--variant", "C", "--channels", "2", *source, "--condition",
                               "main", *times, "--run-kind", "check", "--repetition", "1", "--freeze-commit",
                               ss.FREEZE_M1_COMMIT, "--freeze-m9-commit", "none", "--out",
                               str(d / "01_m9_default_C_2ch")])
        self.assertNotIn("--freeze-m8-commit", cmd)  # bench_main refuses another milestone's freeze commit
        for phase, arm, ch in (("m8_lat", "C", 8), ("m7_main", "C", 8), ("h3_search", "B", 8)):
            cmd, _ = self.bench_command(phase, arm, ch, "main", "check")
            self.assertNotIn("--freeze-m9-commit", cmd)  # the earlier phases as before
            self.assertNotIn("--model", cmd)


def records(d, runs):
    """A session's runs.tsv and started.tsv of m9_s. runs: (arm, channels, condition, repetition, attempt, valid)."""
    rows = []
    for seq, (arm, channels, condition, rep, attempt, valid) in enumerate(runs, 1):
        rows.append(dict(seq=seq, name=f"{seq:02d}_m9_s_{arm}_{channels}ch_r{rep}" + ("_repeat" if attempt == 2 else ""),
                         phase="m9_s", variant=arm, channels=channels, condition=condition, repetition=rep,
                         attempt=attempt, exit=0, valid=int(valid), start_utc="2026-12-06T01:00:00Z",
                         end_utc="2026-12-06T01:02:00Z"))
    d.mkdir(parents=True, exist_ok=True)
    write_tsv(d / "runs.tsv", rows)
    write_tsv(d / "started.tsv", rows, RUNS_COLUMNS[:8] + ("start_utc",))
    return d


class SweepCommand(InTmp):
    """cmd_m9_s: the two blocks in §4's order, a split repetition rerun whole first."""

    def run_sweep(self, d, p_cap=Fraction(100), counts=None, smoke=False):
        s = session(d, m9_p_cap=p_cap, m9_p_cap_session=P_CAP_NAME, m9_model=V8S, freeze_m9=F9)
        s.args = types.SimpleNamespace(command="sweep", sweep="m9_s", counts=counts, **ss.PROTOCOL)
        s.smoke, s.run_kind = smoke, "check" if smoke else "m9"
        ran, rows = [], {}

        def run(phase, variant, channels, condition, run_kind, repetition=1, first_attempt=1, replaces=""):
            ran.append((variant, channels, condition, repetition, first_attempt, replaces, phase, run_kind))
            return True, d

        s.run = run
        s.write_result = lambda r, kind: rows.update(dict(r))
        with mock.patch.object(ss, "write_idle_baseline", lambda *a: None), redirect_stdout(io.StringIO()):
            ss.cmd_m9_s(s)
        close(s)
        return ran, rows

    def test_the_two_blocks(self):
        d = Path("results/m9/20261206T000000Z_m9_s")
        d.mkdir(parents=True)
        ran, rows = self.run_sweep(d)
        self.assertEqual([x[:4] for x in ran],
                         [("B", 8, "main", 1), ("C", 8, "main", 1), ("C", 8, "main", 2), ("B", 8, "main", 2),
                          ("B", 8, "main", 3), ("C", 8, "main", 3), ("B", 2, "aux", 1), ("C", 2, "aux", 1),
                          ("C", 2, "aux", 2), ("B", 2, "aux", 2), ("B", 2, "aux", 3), ("C", 2, "aux", 3)])
        self.assertTrue(all(x[4:] == (1, "", "m9_s", "m9") for x in ran))
        self.assertEqual((rows["session_status"], rows["n_30"], rows["p_cap_s"], rows["p_cap_s_session"]),
                         ("completed", 2, "100.0000", P_CAP_NAME))
        self.assertEqual((rows["saturation_8ch_main"], rows["saturation_2ch_aux"]), ("unsaturated", "unsaturated"))
        self.assertEqual(rows["repetitions_run_here"], "8ch_r1 8ch_r2 8ch_r3 2ch_r1 2ch_r2 2ch_r3")
        self.assertEqual(rows["arm_orders"], "r1:BC r2:CB r3:BC")
        self.assertEqual(rows["model_sha256_fixed"], V8S)

    def test_without_the_30_fps_point(self):
        for p_cap, label in ((Fraction(30), "saturated"), ("missing", "saturation unknown")):
            d = Path(tempfile.mkdtemp(dir="."))
            ran, rows = self.run_sweep(d, p_cap=p_cap, smoke=True)
            self.assertEqual(len(ran), 6)
            self.assertEqual({x[1:3] for x in ran}, {(8, "main")})  # H1's point is run all the same (§1, §5)
            self.assertEqual((rows["n_30"], rows["saturation_8ch_main"]), (0, label))
            self.assertEqual(rows["p_cap_s"], "missing" if p_cap == "missing" else "30.0000")

    def test_a_split_repetition_comes_first_and_whole(self):
        records(Path("results/m9/20261206T000000Z_m9_s"),
                [("B", 8, "main", 1, 1, True), ("C", 8, "main", 1, 1, True), ("C", 8, "main", 2, 1, True)])
        d = Path("results/m9/20261206T010000Z_m9_s")
        d.mkdir(parents=True)
        ran, rows = self.run_sweep(d)
        self.assertEqual([x[:4] for x in ran[:4]],
                         [("C", 8, "main", 2), ("B", 8, "main", 2), ("B", 8, "main", 3), ("C", 8, "main", 3)])
        self.assertEqual(len(ran), 10)
        self.assertEqual(ran[0][5], "20261206T000000Z_m9_s/03_m9_s_C_8ch_r2")  # the finished run is kept and flagged
        self.assertEqual(ran[2][5], "")
        self.assertEqual(rows["earlier_sessions"], "20261206T000000Z_m9_s")

    def test_an_invalid_first_attempt_continues_with_its_repeat(self):
        records(Path("results/m9/20261206T000000Z_m9_s"), [("B", 8, "main", 1, 1, False)])
        d = Path("results/m9/20261206T010000Z_m9_s")
        d.mkdir(parents=True)
        ran, _ = self.run_sweep(d)
        self.assertEqual(ran[0][:5], ("B", 8, "main", 1, 2))
        self.assertEqual(ran[1][:5], ("C", 8, "main", 1, 1))

    def test_progress(self):
        done = [(a, 8, "main", r, 1, True) for r in (1, 2, 3) for a in ss.M9_ORDER[r]]
        aux = [(a, 2, "aux", r, 1, True) for r in (1, 2, 3) for a in ss.M9_ORDER[r]]
        with mock.patch.object(ss, "m9_p_cap_s", lambda: (Fraction(100), P_CAP_NAME)):
            self.assertEqual(ss.progress("m9_s"), "new")
            records(Path("results/m9/20261206T000000Z_m9_s"), done)
            self.assertEqual(ss.progress("m9_s"), "started")  # the 30 fps point is left
            records(Path("results/m9/20261206T010000Z_m9_s"), aux)
            self.assertEqual(ss.progress("m9_s"), "complete")
        with mock.patch.object(ss, "m9_p_cap_s", lambda: ("missing", P_CAP_NAME)):
            self.assertEqual(ss.progress("m9_s"), "complete")  # no 30 fps point
        with mock.patch.object(ss, "M9_SUPERSEDED", ("20261206T000000Z_m9_s",)), \
                mock.patch.object(ss, "m9_p_cap_s", lambda: ("missing", P_CAP_NAME)):
            self.assertEqual(ss.progress("m9_s"), "started")  # a superseded session does not count

    def test_a_smoke_test_with_counts(self):
        d = Path("results/check/20261206T000000Z_m9_s_smoke")
        d.mkdir(parents=True)
        ran, _ = self.run_sweep(d, counts=[2], smoke=True)
        self.assertEqual({x[1:3] for x in ran}, {(2, "aux")})
        self.assertTrue(all(x[7] == "check" for x in ran))


class CheckCommand(InTmp):
    def test_the_parts(self):
        for part, want in (("default", ["m9_default_C_2ch_run"]), ("arms", ["m9_check_B_8ch_run", "m9_check_C_8ch_run"])):
            d = Path(tempfile.mkdtemp(dir="."))
            s = session(d, m9_model=V8S)
            s.args = types.SimpleNamespace(command="m9-check", sweep=None, part=part, **ss.PROTOCOL)
            ran, rows = [], {}

            def run(phase, variant, channels, condition, run_kind, **kw):
                ran.append((phase, variant, channels, condition, run_kind))
                return True, d / f"{phase}_{variant}"

            s.run = run
            s.write_result = lambda r, kind: rows.update(dict(r), kind=kind)
            with mock.patch.object(ss, "write_idle_baseline", lambda *a: None):
                ss.cmd_m9_check(s)
            close(s)
            self.assertEqual([k for k in rows if k.endswith("_run")], want)
            self.assertEqual((rows["part"], rows["session_status"], rows["kind"]), (part, "completed", "check"))
            self.assertTrue(all(x[3:] == ("main", "check") for x in ran))


class Gates(InTmp):
    def test_the_order_s_gates(self):
        unset = mock.patch.multiple(ss, M9_P_CAP_S=None, M9_NO_MODEL=None)  # whatever tools/m9_fixed.py holds by now
        unset.start()
        self.addCleanup(unset.stop)
        with mock.patch.object(ss, "registered_commit", lambda tag: "none"):
            self.assertIn("freeze-m9 comes before M9's runs", ss.m9_order_problem("m9_s"))
            self.assertIn("(M9 §8)", ss.m9_order_problem("m9_s"))
        ok = mock.patch.object(ss, "registered_commit", lambda tag: F9)
        with ok, mock.patch.object(ss, "m9_code_problem", lambda commit: f"code {commit}"):
            self.assertEqual(ss.m9_order_problem("m9_s"), f"code {F9}")
        code = mock.patch.object(ss, "m9_code_problem", lambda commit: None)
        with ok, code:
            self.assertIn("P_cap,s is not fixed", ss.m9_order_problem("m9_s"))
        fixed = mock.patch.object(ss, "m9_p_cap_s", lambda: (Fraction(100), P_CAP_NAME))
        with ok, code, fixed, mock.patch.object(ss, "m9_model_problem", lambda: "no model"):
            self.assertEqual(ss.m9_order_problem("m9_s"), "no model")
        model = mock.patch.object(ss, "m9_model_problem", lambda: None)
        with ok, code, mock.patch.object(ss, "M9_NO_MODEL", "the conversion failed"):  # §5: before all else
            self.assertIn("there is no YOLOv8s model", ss.m9_order_problem("m9_s"))
        with ok, code, fixed, model:
            self.assertIsNone(ss.m9_order_problem("m9_s"))
            with mock.patch.object(ss, "progress", lambda name: "complete"):
                self.assertEqual(ss.m9_order_problem("m9_s"), "m9_s is complete")
        with ok, mock.patch.object(ss, "M9_CODE_TAG", "amend-A99"), \
                mock.patch.object(ss, "registered_commit", lambda tag: "none" if tag == "amend-A99" else F9):
            self.assertIn("no row for amend-A99, whose code M9's runs use (M9 §9)", ss.m9_order_problem("m9_s"))

    def test_the_code_problem_names_m9(self):
        def git(args):
            return (0, "abc") if args[0] == "rev-parse" else (1, "")
        with mock.patch.object(ss, "build_commit", lambda: "abc"):
            self.assertIn("differ from freeze-m9's", ss.m9_code_problem(F9, git))
            self.assertIn("(M9 §9)", ss.m9_code_problem(F9, git))


class Main(InTmp):
    """main()'s arguments and gates for M9's commands."""

    def main_with(self, argv, err, **patches):
        made = mock.MagicMock()
        made.out = Path(tempfile.mkdtemp(dir="."))
        with ExitStack() as stack:
            for cm in (mock.patch.object(ss.signal, "signal"), mock.patch.object(ss.signal, "SIGHUP", 1, create=True),
                       redirect_stderr(err), *(mock.patch.object(ss, k, v) for k, v in patches.items())):
                stack.enter_context(cm)
            session_ = stack.enter_context(mock.patch.object(ss, "Session", return_value=made))
            commands = {name: stack.enter_context(mock.patch.object(ss, name))
                        for name in ("cmd_m9_check", "cmd_sweep")}
            code = ss.main(argv)
        return code, session_, commands

    def test_the_parts(self):
        for argv in (["m9-check"], ["m9-check", "--part", "rest"], ["m9-check", "--part", "stagger_again"],
                     ["m8-check", "--part", "default"], ["sweep", "m9_s", "--part", "arms"],
                     ["sweep", "m9_s", "--counts", "6"], ["m9-check", "--part", "arms", "--cores", "a55"]):
            with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
                ss.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)

    def test_m9_checks_records(self):
        err = io.StringIO()
        code, session_, commands = self.main_with(["m9-check", "--part", "default"], err,
                                                  redo_pending=lambda: ["main"])  # outside the others' order
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/check/\d{8}T\d{6}Z_m9_check_default$")
        self.assertEqual(session_.call_args[0][0].duration, 10)
        self.assertEqual((session_.return_value.run_kind, session_.return_value.m9_model), ("check", None))
        commands["cmd_m9_check"].assert_called_once()

    def test_the_arms_need_the_model(self):
        err = io.StringIO()
        code, session_, _ = self.main_with(["m9-check", "--part", "arms"], err, m9_model_problem=lambda: "no model yet")
        self.assertEqual(code, 2)
        session_.assert_not_called()
        self.assertIn("not starting: no model yet", err.getvalue())
        code, session_, _ = self.main_with(["m9-check", "--part", "arms"], err, m9_model_problem=lambda: None,
                                           m9_model_sha256=lambda: V8S)
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/check/\d{8}T\d{6}Z_m9_check_arms$")
        self.assertEqual(session_.return_value.m9_model, V8S)

    def test_nothing_with_the_model_starts_when_there_is_none(self):
        err = io.StringIO()
        with mock.patch.object(ss, "M9_NO_MODEL", "its outputs are not the nine"):
            for argv in (["m9-check", "--part", "arms"], ["sweep", "m9_s", "--counts", "8"]):
                code, session_, _ = self.main_with(argv, err)
                self.assertEqual(code, 2, argv)
                session_.assert_not_called()
            self.assertIn("not starting: there is no YOLOv8s model (M9 §5", err.getvalue())
            # the unchanged arms' default run uses YOLOv8n, and is made
            code, session_, _ = self.main_with(["m9-check", "--part", "default"], err)
            self.assertEqual(code, 0, err.getvalue())

    def test_a_sweep_waits_for_its_gates(self):
        err = io.StringIO()
        code, session_, _ = self.main_with(["sweep", "m9_s"], err, redo_pending=lambda: ["main"],
                                           m9_order_problem=lambda name: "P_cap,s is not fixed")
        self.assertEqual(code, 2)
        session_.assert_not_called()
        self.assertIn("not starting: P_cap,s is not fixed", err.getvalue())
        self.assertNotIn("has a repetition to redo", err.getvalue())

    def test_a_protocol_sweep_and_a_smoke_test(self):
        err = io.StringIO()
        ready = dict(m9_order_problem=lambda name: None, m9_model_problem=lambda: None, m9_model_sha256=lambda: V8S)
        code, session_, commands = self.main_with(["sweep", "m9_s"], err, **ready,
                                                  m9_p_cap_s=lambda: (Fraction(100), P_CAP_NAME))
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/m9/\d{8}T\d{6}Z_m9_s$")
        made = session_.return_value
        self.assertEqual((made.run_kind, made.smoke, made.m9_p_cap, made.m9_p_cap_session, made.m9_model),
                         ("m9", False, Fraction(100), P_CAP_NAME, V8S))
        commands["cmd_sweep"].assert_called_once()
        # a smoke test before the amendment: no P_cap,s, so no rule 3 and no 30 fps point
        code, session_, _ = self.main_with(["sweep", "m9_s", "--counts", "8"], err, **ready,
                                           m9_p_cap_s=lambda: (None, None))
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/check/\d{8}T\d{6}Z_m9_s_smoke$")
        self.assertEqual((session_.return_value.run_kind, session_.return_value.m9_p_cap), ("check", "missing"))
        # a protocol sweep whose order check was passed by mistake still stops without P_cap,s
        code, session_, _ = self.main_with(["sweep", "m9_s"], err, **ready, m9_p_cap_s=lambda: (None, None))
        self.assertEqual(code, 2)
        self.assertIn("P_cap,s is not fixed", err.getvalue())


PREREG_M9, BETWEEN, FREEZE_M9, LATER = ("2026-12-02T05:48:40Z", "2026-12-03T00:00:00Z", "2026-12-06T00:00:00Z",
                                        "2026-12-06T03:00:00Z")
M9_ROWS = [f"| `prereg-m9` | `8c8a` | {PREREG_M9} |", f"| `freeze-m9` | `f9f9` | {FREEZE_M9} |"]


class Order(unittest.TestCase):
    """tools/check_prereg_order.py with run kind m9 and M9's two stages (M9 §8 step 2, "Order check")."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = Case(Path(self.tmp.name), freeze=AFTER, extra_rows=M9_ROWS)
        unset = mock.patch.multiple(ss, M9_NO_MODEL=None, M9_SUPERSEDED=(), M9_PASS_SUPERSEDED=())  # as before any
        unset.start()                                                                              # amendment
        self.addCleanup(unset.stop)

    def tearDown(self):
        self.tmp.cleanup()

    M9 = {"prereg_m9_commit": "8c8a", "freeze_m9_commit": "f9f9"}

    def session(self, name="20261206T030000Z_m9_s", start=LATER, end="2026-12-06T03:55:00Z"):
        self.c.csv(f"m9/{name}/01_m9_s_B_8ch_r1/summary.csv", start, kind="m9", **self.M9)
        self.c.csv(f"m9/{name}/result.csv", start, kind="m9", **self.M9)
        self.c.write(f"m9/{name}/runs.tsv", f"seq\tname\tstart_utc\tend_utc\n1\t01_m9_s_B_8ch_r1\t{start}\t{end}\n")

    def a_pass(self, model, start, seconds=1800, ended=True, started=True):
        """A pass's record: with pass.csv (ended), or pass_started.csv alone, or neither (the run did not start)."""
        stamp = start.replace("-", "").replace(":", "")
        d = f"m9/{stamp}_m9_pass_{model}"
        self.c.csv(f"{d}/outputs.csv", start, kind="m9", **self.M9)
        if started:
            self.c.csv(f"{d}/pass_started.csv", start, kind="m9", **self.M9)
        if ended:
            self.c.csv(f"{d}/pass.csv", start, kind="m9", **self.M9)
            path = self.c.d / "results" / d / "pass.csv"
            path.write_text(path.read_text(encoding="utf-8") + f"seconds,{seconds}\nvalid,1\n", encoding="utf-8")
        return d

    def test_m9_s_runs_and_passes_after_freeze_m9(self):
        self.session()
        d = self.a_pass("yolov8n", "2026-12-06T04:00:00Z")
        self.c.write(f"{d}/dump.sha256", "0  x\n")  # takes its record's header
        self.a_pass("yolov8s", "2026-12-06T05:00:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 0, out)
        self.assertIn("10 files, 0 problems", out)

    def test_a_pass_before_m9_s_ended(self):
        # §4: "Order overall: m9_s first"; the session's last run ends at 03:55
        self.session()
        self.a_pass("yolov8n", "2026-12-06T03:30:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("a pass of m9_acc that starts 2026-12-06T03:30:00Z, not after the last record of the m9_s session "
                      "20261206T030000Z_m9_s, 2026-12-06T03:55:00Z (M9 §4: m9_s first)", out)

    def test_m9_s_continued_after_a_pass(self):
        self.session()
        self.a_pass("yolov8n", "2026-12-06T04:00:00Z")
        self.session("20261206T060000Z_m9_s", "2026-12-06T06:00:00Z", "2026-12-06T06:30:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("not after the last record of the m9_s session 20261206T060000Z_m9_s", out)

    def test_the_yolov8s_pass_before_the_yolov8n_pass_ended(self):
        self.session()
        self.a_pass("yolov8n", "2026-12-06T04:00:00Z", seconds=3600)  # ends at 05:00
        self.a_pass("yolov8s", "2026-12-06T04:30:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("a YOLOv8s pass that starts 2026-12-06T04:30:00Z, not after the YOLOv8n pass "
                      "20261206T040000Z_m9_pass_yolov8n had ended, 2026-12-06T05:00:00Z (M9 §4)", out)

    def test_a_yolov8n_attempt_after_the_yolov8s_pass(self):
        # an invalid YOLOv8n pass repeated after the YOLOv8s pass began
        self.session()
        self.a_pass("yolov8n", "2026-12-06T04:00:00Z", ended=False)  # ended abnormally: its end is not known
        self.a_pass("yolov8s", "2026-12-06T05:00:00Z")
        self.assertEqual(self.c.run()[0], 0)
        self.a_pass("yolov8n", "2026-12-06T06:00:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("not after the YOLOv8n pass 20261206T060000Z_m9_pass_yolov8n had ended", out)

    def test_a_pass_and_no_session_of_m9_s(self):
        self.a_pass("yolov8n", "2026-12-06T04:00:00Z")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("a pass of m9_acc, and no session of m9_s is before it", out)
        with mock.patch.object(ss, "M9_NO_MODEL", "the conversion failed"):  # §5: m9_s is then not run
            self.assertEqual(self.c.run()[0], 0)

    def test_a_run_that_did_not_start_is_no_pass(self):
        self.a_pass("yolov8n", "2026-12-06T04:00:00Z", ended=False, started=False)
        self.assertEqual(self.c.run()[0], 0)

    def test_superseded_sessions_and_passes_are_left_out(self):
        self.session()
        early = self.a_pass("yolov8n", "2026-12-06T03:30:00Z")
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", (Path(early).name,)):
            self.assertEqual(self.c.run()[0], 0)
        with mock.patch.object(ss, "M9_SUPERSEDED", ("20261206T030000Z_m9_s",)), \
                mock.patch.object(ss, "M9_NO_MODEL", "x"):
            self.assertEqual(self.c.run()[0], 0)

    def test_an_m9_run_before_freeze_m9(self):
        self.c.csv("m9/s/summary.csv", BETWEEN, kind="m9", prereg_m9_commit="8c8a", freeze_m9_commit="f9f9")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("a m9 run that starts 2026-12-03T00:00:00Z, not after freeze-m9", out)
        self.assertIn("names freeze-m9 but starts", out)

    def test_a_check_that_names_prereg_m9(self):
        self.c.csv("check/20261203T000000Z_m9_inject/inject.csv", BETWEEN, kind="check", prereg_m9_commit="8c8a",
                   freeze_m9_commit="none")
        self.c.csv("calibration/20261203T010000Z_p_cap_s/p_cap_s_3c_r1/summary.csv", BETWEEN, kind="calibration",
                   prereg_m9_commit="8c8a")
        code, out = self.c.run()
        self.assertEqual(code, 0, out)
        self.c.csv("check/early/pass.csv", "2026-12-02T05:00:00Z", kind="check", prereg_m9_commit="8c8a")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("names prereg-m9 but starts 2026-12-02T05:00:00Z, not after prereg-m9", out)

    def test_a_wrong_stage_commit(self):
        self.c.csv("check/x/pass.csv", BETWEEN, kind="check", prereg_m9_commit="beef")
        code, out = self.c.run()
        self.assertEqual(code, 1)
        self.assertIn("gives beef as prereg-m9's commit, the table has 8c8a", out)

    def test_an_m9_record_without_freeze_m9(self):
        (Path(self.tmp.name) / "other").mkdir()
        c = Case(Path(self.tmp.name) / "other", freeze=AFTER, extra_rows=M9_ROWS[:1])
        c.csv("m9/s/summary.csv", LATER, kind="m9", prereg_m9_commit="8c8a")
        code, out = c.run()
        self.assertEqual(code, 1)
        self.assertIn("a m9 run, and freeze-m9 has no reference time", out)


if __name__ == "__main__":
    unittest.main()
