#!/usr/bin/env python3
"""Tests for tools/m8_checks.py (prereg/M8.md §8 step 3): the unchanged arms with M8's 18 objects and pipeline.h; the
default path; B's stagger at 8 channels with §5's second pair, and the stagger at 32 channels; the A55 cores with rule
5 a defect and rules 1, 2 and 4 an outcome; L_A55 and P_cap,A55, missing or not; the dry run of the schedules against
M1's H3 session; that every record names prereg-m8, the order of §8 step 3, and one build. Fixtures are written to a
temporary directory.

Usage: python3 tests/test_m8_checks.py
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m8_checks as m8c  # noqa: E402
import stream_session as ss  # noqa: E402
from test_m6_report import keyed  # noqa: E402
from test_m8_report import COMMIT, limit_session, p_cap_session, staggered, write_session  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
THREADS = [{"tid": 1, "comm": "dec-1", "affinity": "4-7"}, {"tid": 2, "comm": "metrics", "affinity": "0"}]
QUEUES = {"K": 2, "Q1": 4, "Q2": 3, "N": 5}
SHA = "a" * 64


def dump(stems=("b", "bd", "rc", "c", "cp"), frames=100, **changed):
    return {"frames": frames, **{f"sha256_{s}{ext}": changed.get(f"{s}{ext}", SHA) for s in stems
                                 for ext in (".u8", ".i8", ".detections")}}


def write_unchanged(d, sources=m8c.UNCHANGED_SOURCES, differ=(), pipeline_h="no", dump_m8=None,
                    start="2026-12-01T01:00:00Z", commit=COMMIT, named=True):
    """A record of tools/m8_unchanged.sh."""
    d.mkdir(parents=True)
    m8 = f"# prereg_m8_commit: {ss.PREREG_M8_COMMIT}\n" if named else ""
    (d / "objects.csv").write_text(
        f"# start_time_utc: {start}\n# run_kind: check\n{m8}# code_commit: {commit}\n# reference_commit: x\n"
        "source,sha256_m8,sha256_freeze_m7\n"
        + "".join(f"{s},{SHA},{'b' * 64 if s in differ else SHA}\n" for s in sources), encoding="utf-8")
    for b in ("m8", "freeze_m7"):
        (d / f"flags_{b}.txt").write_text("== core\nflags: -O2\n", encoding="utf-8")
    (d / "reference.txt").write_text(f"start_time_utc: {start}\nrun_kind: check\nprereg_m8_commit: "
                                     f"{ss.PREREG_M8_COMMIT}\ncode_commit: {commit}\npipeline_h_differs: "
                                     f"{pipeline_h}\n", encoding="utf-8")
    for b, rows in (("m8", dump_m8 or dump()), ("freeze_m7", dump())):
        (d / b).mkdir()
        keyed(d / b / "dump.csv", {"start_time_utc": start, "code_commit": commit if b == "m8" else "ref"}, rows)


def default_env(d, queues=QUEUES):
    """The default run's env.json, with its header and M1's threads (default_problems compares them)."""
    (d / "env.json").write_text(json.dumps({
        "header_variant": "C", "header_run_kind": "check", "header_condition": "main", "header_post": "m1",
        "header_channels": "2", "header_stagger": "off", "threads_at_window_start": THREADS, "queues": queues,
        "cores": {"pipeline": "cpu4-7", "metrics_thread": "cpu0"}, "sampler": {"stagger": False}}), encoding="utf-8")


def write_arms(d, part="arms", runs=None, hour=2, status="completed", settings="yes", named=True, queues=QUEUES):
    """An m8-check session on 2026-12-01 from hour: its plan's runs, valid, with write_run's options per (phase, arm,
    channels), or its attempts: runs {(phase, arm, channels): options or [(valid, reasons), ...]}."""
    runs = runs or {}
    plan, rows, result = ss.m8_check_plan(part), [], {"part": part}
    for phase, arm, ch in plan:
        o = runs.get((phase, arm, ch), {})
        if isinstance(o, list):
            rows += [(phase, arm, ch, 1, k + 1, valid, {"reasons": reasons, "p99": 40.0}) for k, (valid, reasons) in
                     enumerate(o)]
        else:
            rows.append((phase, arm, ch, 1, 1, True, o))
    d = write_session(d, rows, kind="check")
    seq, last = 0, None
    for p, a, c, r, at, v, o in rows:
        seq += not (at == 2 and last == (p, a, c))
        last = (p, a, c)
        name = f"{seq:02d}_{p}_{a}_{c}ch" + ("_repeat" if at == 2 else "")
        result[f"{p}_{a}_{c}ch_run"] = name if v else "invalid_x2"
    if part == "arms":
        default_env(d / result["m8_default_C_2ch_run"], queues)
    header = {"start_time_utc": f"2026-12-01T{hour:02d}:00:00Z", "run_kind": "check",
              "code_commit": COMMIT, **({"prereg_m8_commit": ss.PREREG_M8_COMMIT} if named else {})}
    keyed(d / "result.csv", header, {**result, "session_status": status, "protocol_settings": settings})
    for name in ("started.tsv", "runs.tsv"):  # write_session's times are on 2026-12-05 from 04:00
        text = (d / name).read_text(encoding="utf-8")
        (d / name).write_text(text.replace("2026-12-05T04:", f"2026-12-01T{hour:02d}:"), encoding="utf-8")
    return d


def world(root, **kw):
    """Every record of §8 step 3, all passing, in its order; kw changes one part."""
    check = root / "results" / "check"
    write_unchanged(check / "20261201T010000Z_m8_unchanged", **kw.get("unchanged", {}))
    write_arms(check / "20261201T020000Z_m8_check_arms", **kw.get("arms", {}))
    if "again" in kw:
        write_arms(check / "20261201T030000Z_m8_check_stagger_again", part="stagger_again",
                   **{"hour": 3, **kw["again"]})
    if kw.get("limit", True):
        limit_session(root, "20261202T000000Z_limit_a55", kw.get("l_a55", 20))
        run = root / "results" / "calibration" / "20261202T000000Z_limit_a55" / "01_a55_search_none_8ch"
        run.mkdir()
        keyed(run / "summary.csv", {"run_kind": "calibration", "prereg_m8_commit": ss.PREREG_M8_COMMIT,
                                    "code_commit": COMMIT}, {"window_s": 120})
    if kw.get("p_cap", True):
        p_cap_session(root, **kw.get("p_cap_options", {}))
    h3 = root / "results" / m8c.H3_SESSION
    h3.mkdir(parents=True)
    shutil.copy(ROOT / "results" / m8c.H3_SESSION / "runs.tsv", h3 / "runs.tsv")
    m1 = root / "m1_default"
    m1.mkdir()
    (m1 / "env.json").write_text(json.dumps({"threads_at_window_start": THREADS, "queues": QUEUES}), encoding="utf-8")
    return root


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, **kw):
        world(self.root, **kw)
        rows, passed = m8c.check(self.root / "results", m1_default=self.root / "m1_default",
                                 same_code=lambda commit: True)
        return dict(rows), passed

    def failing(self, rows):
        return sorted(k for k, v in rows.items() if v.startswith("FAIL"))

    def test_every_check_passes(self):
        rows, passed = self.check()
        self.assertTrue(passed, {k: v for k, v in rows.items() if v.startswith("FAIL")})
        self.assertEqual((rows["passed"], rows["outcomes"], rows["L_A55"]), ("1", "none", "20"))
        self.assertEqual(rows["objects_compared"], "18")
        self.assertEqual(rows["P_cap_A55"], "151.0000")
        self.assertEqual(rows["dry_run_h3"], "56 runs; 20261103T120210Z_h3 has 56")
        self.assertTrue(rows["dry_run_l_a55"].startswith("stop 20: "))
        self.assertIn("n_B 17, n_C 20", rows["dry_run_l_a55"])
        self.assertEqual(rows["dry_run_m8_lat"], "B 8, C 8, C 16, B 16, B 32, C 32 | C 32, B 32, B 16, C 16, C 8, B 8 "
                                                 "| B 32, C 32, C 16, B 16, B 8, C 8")
        self.assertIn("sampler rule held, spread 166.1667 ms", rows["stagger8_B"])
        for k in ("unchanged_arms", "default_path", "stagger_b", "stagger_32", "a55_cores", "l_a55", "p_cap_a55",
                  "dry_run", "order", "one_build", "m8_check_arms_session"):
            self.assertEqual(rows[k], "pass", k)

    def test_the_unchanged_arms(self):
        for unchanged, why in (({"differ": ("src/core/pipeline.cpp",)}, "object of src/core/pipeline.cpp differs"),
                               ({"pipeline_h": "yes"}, "src/core/pipeline.h differs"),
                               ({"sources": m8c.UNCHANGED_SOURCES[:15]}, "are not the 18 of M8 §8 step 2"),
                               ({"dump_m8": dump(**{"c.detections": "c" * 64})}, "c: the detections differ"),
                               ({"named": False}, "does not name prereg-m8")):
            with self.subTest(why=why):
                self.tearDown()
                self.setUp()
                rows, passed = self.check(unchanged=unchanged)
                self.assertFalse(passed)
                self.assertIn(why, rows["unchanged_arms"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(unchanged={"dump_m8": dump(**{"bd.u8": "d" * 64})})  # Bd is not M8's to compare
        self.assertTrue(passed)

    def test_the_default_path(self):
        rows, passed = self.check(arms={"queues": {**QUEUES, "Q2": 4}})
        self.assertEqual((passed, rows["default_path"]), (False, "FAIL: queues differ from M1's"))

    def test_the_sampler_rule_broken_is_a_defect(self):
        for key, check in ((("m8_check_lat", "B", 8), "stagger_b"), (("m8_check_lat", "C", 32), "stagger_32")):
            with self.subTest(check=check):
                self.tearDown()
                self.setUp()
                rows, passed = self.check(arms={"runs": {key: {"broken": 2}}})
                self.assertFalse(passed)
                self.assertIn("the sampler rule does not hold", rows[check])
                self.assertIn("a defect (M8 §5)", rows[check])

    def test_a_spread_below_at_8_channels(self):
        low = {"phases": [10.0 * k for k in range(8)]}  # spread 70 ms
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 8): low}})
        self.assertFalse(passed)
        self.assertIn("the two runs are made once more (M8 §5): m8-check --part stagger_again", rows["stagger_b"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 8): low}}, again={})
        self.assertTrue(passed, self.failing(rows))  # shown at the second pair
        self.assertEqual(rows["outcomes"], "none")
        self.tearDown()
        self.setUp()
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 8): low}},
                                  again={"runs": {("m8_check_lat", "B", 8): low}})
        self.assertTrue(passed, self.failing(rows))  # below again: recorded, nothing changes
        self.assertIn("below 133.3 ms again (B)", rows["outcomes"])

    def test_spreads_at_32_channels_decide_nothing(self):
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "B", 32): {"phases": [1.0] * 32}}})
        self.assertTrue(passed, self.failing(rows))
        self.assertIn("spread 0.0000 ms", rows["stagger32_B"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 32): {"empty_channel": True}}})
        self.assertTrue(passed, self.failing(rows))  # recorded as missing, with no pass or fail
        self.assertIn("spread missing (a channel has no frame in the window)", rows["stagger32_C"])
        self.assertEqual(rows["stagger_32"], "pass")

    def test_no_spread_at_8_channels(self):
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 8): {"empty_channel": True}}})
        self.assertFalse(passed)
        self.assertIn("C at 8 channels: a channel has no frame in the window, no spread", rows["stagger_b"])

    def test_the_a55_cores(self):
        five = "pipeline threads allowed a CPU other than cpu0-3 at the window's end: dec-1 (0-7) (rule 5, M8 §4)"
        rows, passed = self.check(arms={"runs": {("m8_check_cap", "B", 8): [(False, five), (True, "")]}})
        self.assertFalse(passed)  # rule 5 failing is a defect, even when the repeat was valid
        self.assertIn("rule 5 failed, a defect (M8 §5)", rows["a55_cores"])
        self.tearDown()
        self.setUp()
        clock = "clock below fixed: policy0_khz"
        rows, passed = self.check(arms={"runs": {("m8_check_cap", "C", 8): [(False, clock), (False, clock)]}})
        self.assertTrue(passed, self.failing(rows))  # rule 1 twice: recorded, nothing changes
        self.assertIn("C was invalid ×2 by rule 1, 2 or 4", rows["outcomes"])
        self.assertEqual(rows["a55_C"], "invalid x2")

    def test_l_a55(self):
        rows, passed = self.check(limit=False)
        self.assertFalse(passed)
        self.assertIn("L_A55 is not fixed", rows["l_a55"])
        self.assertIn("not made: L_A55 is not fixed", rows["dry_run_l_a55"])
        self.tearDown()
        self.setUp()
        world(self.root, limit=False)
        for name in ("20261202T000000Z_limit_a55", "20261202T010000Z_limit_a55"):
            limit_session(self.root, name, "none", status="stopped")
        rows, passed = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        rows = dict(rows)
        self.assertTrue(passed, self.failing(rows))
        self.assertEqual(rows["L_A55"], "missing")
        self.assertIn("L_A55 is missing", rows["outcomes"])
        self.assertTrue(rows["dry_run_l_a55"].startswith("stop 32: "))  # 32 if it is missing
        self.tearDown()
        self.setUp()
        rows, passed = self.check(l_a55=0)
        self.assertTrue(passed, self.failing(rows))
        self.assertEqual(rows["dry_run_l_a55"], "none: L_A55 = 0, and m8_cap is not run (M8 §2)")

    def test_p_cap_a55(self):
        rows, passed = self.check(p_cap_options={"valid": (False, False, False), "attempt": 2})
        self.assertTrue(passed, self.failing(rows))
        self.assertEqual(rows["P_cap_A55"], "missing")
        self.assertIn("P_cap,A55 is missing", rows["outcomes"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(p_cap=False)
        self.assertFalse(passed)
        self.assertIn("no session of tools/m8_calib.sh", rows["p_cap_a55"])
        self.tearDown()
        self.setUp()
        world(self.root)
        d = next((self.root / "results" / "calibration").glob("*_p_cap_a55"))
        (d / "tensors.sha256").write_text(f"{'0' * 64}  t.u8\n", encoding="utf-8")
        lines = (d / "runs.tsv").read_text(encoding="utf-8").splitlines()
        (d / "runs.tsv").write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")  # repetition 3 never ran
        env = json.loads((d / "p_cap_a55_3c_r1" / "env.json").read_text(encoding="utf-8"))
        env["args"] = ["--with-post"]
        (d / "p_cap_a55_3c_r1" / "env.json").write_text(json.dumps(env), encoding="utf-8")
        rows, passed = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        rows = dict(rows)
        self.assertFalse(passed)
        for why in ("the tensor set is not A7's", "repetition 3 is not final", "not run with --cpus a55"):
            self.assertIn(why, rows["p_cap_a55"])

    def test_the_dry_run_against_m1s_h3_session(self):
        world(self.root)
        h3 = self.root / "results" / m8c.H3_SESSION / "runs.tsv"
        lines = h3.read_text(encoding="utf-8").splitlines()
        lines[3] = lines[3].replace("\t1\t1\t\t", "\t1\t0\t\t", 1)  # C at 9 channels did not sustain
        h3.write_text("\n".join(lines) + "\n", encoding="utf-8")
        rows, passed = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        self.assertFalse(passed)  # the schedule then goes another way, and the record's runs do not
        self.assertIn("with the stop at 32, the runs differ from 20261103T120210Z_h3's from run", dict(rows)["dry_run"])
        shutil.copy(ROOT / "results" / m8c.H3_SESSION / "runs.tsv", h3)
        with mock.patch.dict(ss.SWEEP_OPTIONS, {"m8_cap_confirm": []}):
            rows, passed = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        self.assertIn("with the stop at 32: 6 runs without --cores a55 or run kind m8", dict(rows)["dry_run"])
        with mock.patch.object(ss, "M8_LAT_ORDERS", {**ss.M8_LAT_ORDERS, 3: ss.M8_LAT_ORDERS[1]}):
            rows, _ = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        self.assertIn("m8_lat's runs are not M8 §4's table", dict(rows)["dry_run"])
        with mock.patch.dict(ss.SWEEP_OPTIONS, {"m8_lat": ["--stagger", "off"]}):
            rows, _ = m8c.check(self.root / "results", self.root / "m1_default", lambda c: True)
        self.assertIn("m8_lat: 18 runs without --stagger on or run kind m8", dict(rows)["dry_run"])

    def test_the_order(self):
        rows, passed = self.check(unchanged={"start": "2026-12-01T03:00:00Z"})
        self.assertFalse(passed)
        self.assertEqual(rows["order"], "FAIL: m8_check_arms does not start after m8_unchanged")
        self.tearDown()
        self.setUp()
        rows, passed = self.check(arms={"runs": {("m8_check_lat", "C", 8): {"phases": [10.0 * k for k in range(8)]}}},
                                  again={"hour": 1})
        self.assertFalse(passed)
        self.assertIn("the two runs are made once more", rows["stagger_b"])  # an earlier record is not the second

    def test_every_record_names_prereg_m8_and_one_build(self):
        rows, passed = self.check(arms={"named": False})
        self.assertFalse(passed)
        self.assertIn("m8_check_arms's result.csv does not name prereg-m8", rows["m8_check_arms_session"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(unchanged={"commit": "d0" * 20})
        self.assertFalse(passed)
        self.assertIn("the records name more than one build", rows["one_build"])
        self.tearDown()
        self.setUp()
        rows, passed = self.check(arms={"status": "stopped", "settings": "no: duration 120 (protocol 10)"})
        self.assertIn("the session did not complete", rows["m8_check_arms_session"])
        self.assertIn("not m8-check's", rows["m8_check_arms_session"])

    def test_missing_records_and_main(self):
        self.assertEqual(self.run_main([]), 2)
        world(self.root)
        out = self.root / "checks.csv"
        with mock.patch.object(m8c.m6_checks, "commit_problems", lambda commits, same: []), \
                mock.patch.object(m8c.m2_checks, "M1_DEFAULT_RUN", str(self.root / "m1_default")):
            self.assertEqual(self.run_main(["--out", str(out)]), 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn(f"# prereg_m8_commit: {ss.PREREG_M8_COMMIT}\n# run_kind: check\n# code_commit: {COMMIT}",
                          text)
            self.assertIn("passed,1\n", text)
            shutil.rmtree(next((self.root / "results" / "calibration").glob("*_p_cap_a55")))
            self.assertEqual(self.run_main([]), 1)

    def run_main(self, extra):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return m8c.main(["--results", str(self.root / "results"), *extra])


class Pure(unittest.TestCase):
    def test_the_sources(self):
        self.assertEqual(len(m8c.UNCHANGED_SOURCES), 18)
        self.assertEqual(m8c.UNCHANGED_SOURCES[-3:], ("src/core/pipeline.cpp", "src/core/snapshot.cpp",
                                                       "src/core/perf_counters.cpp"))
        self.assertTrue(all(f":{s}" in (ROOT / "tools/m8_unchanged.sh").read_text(encoding="utf-8")
                            for s in m8c.UNCHANGED_SOURCES))
        self.assertNotIn("src/core/pipeline.h", m8c.UNCHANGED_SOURCES)

    def test_the_staggered_phases_of_the_fixtures(self):
        self.assertEqual(len(staggered(8)), 8)


if __name__ == "__main__":
    unittest.main()
