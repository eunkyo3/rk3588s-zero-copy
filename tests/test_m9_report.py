#!/usr/bin/env python3
"""Tests for tools/m9_report.py (prereg/M9.md §2, §3, §4 and §6): M9-H1's verdicts in exact arithmetic, the threshold
met exactly, missing runs, the 4.75 fps rule, the saturation label and its precedence, no model, and the mixed
label; M9-H2's verdicts from the evaluation's records, with C run twice, a pass invalid twice, no injection and no
model; the runs that count across sessions; and the report from fixtures written to a temporary directory.

Usage: python3 tests/test_m9_report.py
"""
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m9_report as m9r  # noqa: E402
import stream_session as ss  # noqa: E402
from test_m6_report import IDLE, keyed  # noqa: E402
from test_m8_report import COMMIT, RUNS_COLUMNS, write_run  # noqa: E402
from test_m9 import P_CAP_NAME, p_cap_session, report_h  # noqa: E402

V8S = "5" * 64
PASS_N = "20261207T010000Z_m9_pass_yolov8n"


def values(cpu, fps=5, system=None, sched=None, run="s/run"):
    return {"process_cpu_s": Fraction(str(cpu)), "inference_fps_min": Fraction(str(fps)), "run": run,
            "system_total_s": None if system is None else Fraction(str(system)),
            "schedstat_total_s": None if sched is None else Fraction(str(sched))}


def by_run(b, c, **kw):
    """{(repetition, arm): values} from the arms' process CPU per repetition; None for a run invalid twice."""
    out = {}
    for arm, cpus in (("B", b), ("C", c)):
        for rep, cpu in enumerate(cpus, 1):
            out[(rep, arm)] = None if cpu is None else values(cpu, **kw.get(arm, {}))
    return out


class H1(unittest.TestCase):
    P = Fraction(100)

    def test_adopted_and_rejected(self):
        h = m9r.h1_verdicts(by_run([60, 61, 62], [30, 31, 32]), self.P)
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "adopted"))
        self.assertEqual((h["b"], h["c"], h["ratio"]), (61, 31, Fraction(30, 61)))
        self.assertEqual(h["n"], {"B": 3, "C": 3})
        h = m9r.h1_verdicts(by_run([40, 40, 40], [31, 31, 31]), self.P)
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))

    def test_the_threshold_met_exactly(self):
        h = m9r.h1_verdicts(by_run([40, 40, 40], [30, 30, 30]), self.P)  # (40 − 30) / 40 = 0.25 exactly
        self.assertEqual((h["ratio"], h["spec"], h["practical"]), (Fraction(1, 4), "adopted", "adopted"))
        h = m9r.h1_verdicts(by_run([40, 40, 40], ["30.001", 30, 30]), self.P)
        self.assertEqual(h["spec"], "rejected")
        # in exact arithmetic on the records' decimals, where a float would not decide
        h = m9r.h1_verdicts(by_run(["0.4", "0.4", "0.4"], ["0.3", "0.3", "0.3"]), self.P)
        self.assertEqual(h["spec"], "adopted")

    def test_missing_runs(self):
        h = m9r.h1_verdicts(by_run([60, 60, None], [30, 30, 30]), self.P)
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate"))  # HYPOTHESES.md's "Verdicts"
        self.assertIn("fewer than 3 runs that count of B", h["flags"][0])
        h = m9r.h1_verdicts(by_run([None, None, None], [30, 30, 30]), self.P)
        self.assertEqual((h["spec"], h["practical"]), ("indeterminate", "indeterminate"))
        h = m9r.h1_verdicts({}, self.P)
        self.assertEqual((h["spec"], h["practical"]), ("indeterminate", "indeterminate"))

    def test_the_rate_rule(self):
        h = m9r.h1_verdicts(by_run([60, 60, 60], [30, 30, 30], C={"fps": "4.749"}), self.P)
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate"))
        h = m9r.h1_verdicts(by_run([60, 60, 60], [30, 30, 30], B={"fps": "4.75"}), self.P)
        self.assertEqual(h["practical"], "adopted")  # 4.75 is not below 4.75

    def test_saturation_and_its_precedence(self):
        ok = by_run([60, 60, 60], [30, 30, 30])
        self.assertEqual(m9r.h1_verdicts(ok, Fraction(50))["practical"], "adopted")  # 40 > 0.8 × 50 is false
        for p in (Fraction("49.9999"), "missing", None):
            h = m9r.h1_verdicts(ok, p)
            self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate (saturated)"), p)
        slow = by_run([60, 60, 60], [30, 30, 30], B={"fps": 3})
        self.assertEqual(m9r.h1_verdicts(slow, Fraction(40))["practical"], "indeterminate (saturated)")  # both apply
        self.assertEqual(m9r.h1_verdicts(slow, Fraction(100))["practical"], "indeterminate")
        short = by_run([60, None, None], [30, 30, 30])
        self.assertEqual(m9r.h1_verdicts(short, "missing")["practical"], "indeterminate (saturated)")

    def test_no_model(self):
        h = m9r.h1_verdicts({}, None, no_model=True)
        self.assertEqual((h["spec"], h["practical"]), ("indeterminate (no model)", "indeterminate (no model)"))

    def test_mixed(self):
        same = by_run([60, 60, 60], [30, 30, 30], B={"system": 70, "sched": 71}, C={"system": 40, "sched": 41})
        self.assertEqual(m9r.h1_verdicts(same, self.P)["mixed"], [])
        stat = by_run([60, 60, 60], [30, 30, 30], B={"system": 40, "sched": 71}, C={"system": 41, "sched": 41})
        self.assertEqual(m9r.h1_verdicts(stat, self.P)["mixed"], ["/proc/stat"])
        both = by_run([60, 60, 60], [30, 30, 30], B={"system": 40, "sched": 40}, C={"system": 41, "sched": 41})
        self.assertEqual(m9r.h1_verdicts(both, self.P)["mixed"], ["/proc/stat", "/proc/schedstat"])
        none = by_run([60, 60, 60], [30, 30, 30])
        self.assertEqual(m9r.h1_verdicts(none, self.P)["mixed"], [])  # no value of system CPU: no opposite sign shown

    def test_the_cv_flag(self):
        h = m9r.h1_verdicts(by_run([40, 60, 80], [30, 30, 30]), self.P)
        self.assertTrue(any("CV of B's process CPU" in f for f in h["flags"]))
        self.assertIsNone(m9r.cv_flag(by_run([40], [30]), "B"))
        self.assertAlmostEqual(m9r.cv_flag(by_run([40, 60, 80], [30, 30, 30]), "B"), 1 / 3)


def eval_rows(d=-0.1, pipeline=0.0, folds=(0.0,) * 5, second=None, ap_b=0.2):
    rows = {"arms": "b c r" + (" c2" if second else ""), "b_map_all_ap": repr(ap_b),
            "c_map_all_ap": repr(ap_b + d / 100), "diff_c_map_all_ap": repr(d), "diff_c_pipeline_all_ap": repr(pipeline),
            "diff_r_map_all_ap": "-0.3", **{f"diff_c_map_fold{k}_ap": repr(f) for k, f in enumerate(folds)}}
    if second:
        rows.update({"diff_c2_map_all_ap": repr(second[0]), "diff_c2_pipeline_all_ap": repr(second[1]),
                     **{f"diff_c2_map_fold{k}_ap": repr(f) for k, f in enumerate(second[2])}})
    return rows


def acc(status="valid", rows=None, c_twice=False):
    valid = (Path(PASS_N), {"c_twice": "yes" if c_twice else "no", "run_kind": "m9"}, {"valid": "1"})
    return {"status": status, "valid": valid if status == "valid" else None, "passes": [],
            "eval": ({}, rows, Path("20261207T020000Z_m9_eval_yolov8n")) if rows is not None else None,
            "bootstrap": None, "tensors": None}


class H2(unittest.TestCase):
    def test_from_the_evaluation(self):
        h = m9r.h2_verdicts(acc(rows=eval_rows()))
        self.assertEqual((h["spec"], h["practical"], h["d"], h["second"]), ("adopted", "adopted", -0.1, None))
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(d=-0.5)))["practical"], "adopted")  # met exactly
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(d=-0.51)))["practical"], "rejected")
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(pipeline=-0.6)))["practical"], "indeterminate")
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(folds=(0, 0, 0, 0, -1.01))))["practical"], "indeterminate")

    def test_c_run_twice(self):
        second = (-0.7, 0.0, (0.0,) * 5)
        h = m9r.h2_verdicts(acc(rows=eval_rows(second=second), c_twice=True))
        self.assertEqual((h["spec"], h["practical"], h["second"][0]), ("adopted", "indeterminate", -0.7))
        h = m9r.h2_verdicts(acc(rows=eval_rows(d=-0.6, second=second), c_twice=True))
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))
        with self.assertRaises(m9r.Unreadable):  # the pass ran C twice, and the evaluation lacks its second run
            m9r.h2_verdicts(acc(rows=eval_rows(), c_twice=True))

    def test_what_is_missing(self):
        both = lambda h: (h["spec"], h["practical"])  # noqa: E731
        self.assertEqual(both(m9r.h2_verdicts(acc("invalid ×2"))), ("indeterminate", "indeterminate"))
        self.assertEqual(both(m9r.h2_verdicts(acc(rows=eval_rows()), no_injection=True)),
                         ("indeterminate (no injection)",) * 2)
        self.assertEqual(both(m9r.h2_verdicts(acc("not run"), no_model=True)), ("indeterminate (no model)",) * 2)
        self.assertTrue(m9r.h2_verdicts(acc("not run"))["spec"].startswith("not yet"))
        self.assertTrue(m9r.h2_verdicts(acc("invalid"))["spec"].startswith("not yet"))
        self.assertTrue(m9r.h2_verdicts(acc("valid"))["spec"].startswith("not yet: the pass is not evaluated"))
        with self.assertRaises(m9r.Unreadable):
            m9r.h2_verdicts(acc(rows={"diff_c_map_all_ap": "0.1"}))


def write_m9_session(d, runs, status="completed", sshd="", log=""):
    """A session of m9_s. runs: [(arm, channels, condition, repetition, attempt, valid, write_run's options)]."""
    d.mkdir(parents=True)
    keyed(d / "idle_baseline.csv", {"run_kind": "m9"}, IDLE)
    keyed(d / "result.csv", {"run_kind": "m9", "ambient_c": "24", "code_commit": COMMIT}, {"session_status": status})
    lines = ["\t".join(RUNS_COLUMNS)]
    started = ["\t".join(RUNS_COLUMNS[:8] + ("start_utc",))]
    seq, last = 0, None
    for k, (arm, ch, condition, rep, attempt, valid, options) in enumerate(runs):
        seq += not (attempt == 2 and last == (arm, ch, rep))
        last = (arm, ch, rep)
        name = f"{seq:02d}_m9_s_{arm}_{ch}ch_r{rep}" + ("_repeat" if attempt == 2 else "")
        start, end = f"2026-12-06T04:{3 * k:02d}:00Z", f"2026-12-06T04:{3 * k + 2:02d}:30Z"
        started.append("\t".join(map(str, [seq, name, "m9_s", arm, ch, condition, rep, attempt, start])))
        write_run(d / name, arm, ch, "m9_s", rep, kind="m9", **options)
        lines.append("\t".join(map(str, [seq, name, "m9_s", arm, ch, condition, rep, attempt, 0, int(valid), "",
                                         "" if valid else "clock below fixed: npu_hz", "", 0, 40000, 0.5, start, end,
                                         ""])))
    (d / "runs.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "started.tsv").write_text("\n".join(started) + "\n", encoding="utf-8")
    (d / "sshd.txt").write_text("# command: journalctl\n# since_utc: x\n# until_utc: y\n" + sshd, encoding="utf-8")
    if log:
        (d / "session.log").write_text(log, encoding="utf-8")
    return d


def plan_runs(p_cap, cpu=None, skip=()):
    cpu = cpu or {"B": 60.0, "C": 30.0}
    return [(arm, ch, cond, rep, 1, True, {"cpu": cpu[arm] + rep})
            for ch, cond, rep, order in ss.m9_plan(p_cap) for arm in order if (arm, ch, rep) not in skip]


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        report_h(self.root, V8S)
        p_cap_session(self.root / "results/calibration", ["100.1000", "99.9000", "100.5000"])
        self.fixed = mock.patch.object(ss, "M9_P_CAP_S", (P_CAP_NAME, "100.1000"))
        self.fixed.start()
        (self.root / "results/m9").mkdir(parents=True)

    def tearDown(self):
        self.fixed.stop()
        self.tmp.cleanup()

    def report(self, reads=()):
        return m9r.report(self.root, reads)

    def write_pass(self, model, name, valid=True, kind="m9", c_twice=False, listed=()):
        d = self.root / "results/m9" / name
        d.mkdir(parents=True)
        keyed(d / "pass.csv", {"run_kind": kind, "model": model, "c_twice": "yes" if c_twice else "no"},
              {"images": 5000 if valid else 1234, "valid": int(valid), "reason": "none" if valid else "a reason",
               "seconds": 2000, "vm_hwm_kb": 400000, "temp_max_mc": 55000, "dump_images_differing_b": 0,
               "dump_images_differing_c": 0, "dump_images_differing_r": 0,
               "images_above_guard_list": " ".join(listed) or "none"})
        rows = ["# run_kind: m9", "image_id\tmae_c\tmae_r\tborder_b\tborder_c\tborder_r\tguard\tmae_c_again\t"
                "mae_c_prev_b\tmae_c2\tborder_c2\tguard_c2\tmae_c2_again\tmae_c2_prev_b"]
        for k in range(10):
            image = f"{139 + k:012d}"
            guard = "listed\t11.000000\t40.000000" if image in listed else "none\t\t"
            rows.append(f"{139 + k}\t{2.0 + k / 10:.6f}\t{4.0 + k / 10:.6f}\t1\t1\t1\t{guard}\t\t\t\t\t")
        (d / "tensors.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        return d

    def write_eval(self, model, pass_name, rows, name=None, bootstrap=None):
        d = self.root / "results/m9" / (name or f"20261207T020000Z_m9_eval_{model}")
        d.mkdir(parents=True)
        full = dict(rows)
        for arm in rows["arms"].split():
            for rule in ("map", "pipeline"):
                for subset in ["all"] + [f"fold{k}" for k in range(5)]:
                    for stat, _ in m9r.STATS:
                        full.setdefault(f"{arm}_{rule}_{subset}_{stat}", "0.2")
                        if arm != "b":
                            full.setdefault(f"diff_{arm}_{rule}_{subset}_{stat}", "0.05")
        keyed(d / "m9_eval.csv", {"run_kind": "m9", "pass_record": pass_name}, full)
        if bootstrap is not None:
            b = self.root / "results/m9" / f"20261207T030000Z_m9_bootstrap_{model}"
            b.mkdir(parents=True)
            keyed(b / "m9_bootstrap.csv", {"run_kind": "m9", "pass_record": pass_name}, bootstrap)

    def test_before_any_record(self):
        text = self.report()
        self.assertIn("# M9 tables", text)
        self.assertIn("| M9-H1 | B – s, C – s", text)
        self.assertIn("| indeterminate | indeterminate |", text)  # no run that counts at H1's point
        self.assertIn("| M9-H2 | pass: not run | not yet: the pass is not run |", text)
        self.assertIn("P_cap,s = 100.1000 inferences per second", text)
        self.assertIn("n_30 = 2", text)
        self.assertIn("| `p_cap_s_3c_r1` | p_cap | 3 | 1 | 0 | 100.1000 |", text)

    def test_the_sweep_and_m9_h1(self):
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs(Fraction("100.1")),
                         sshd="2026-12-06T04:01:00+0000 board sshd[1]: Accepted password for pi\n",
                         log="2026-12-06T03:50:00Z idle for 600 s\n2026-12-06T04:00:00Z soc-thermal baseline 40000 m°C\n")
        text = self.report([(m9r.m8r.utc("2026-12-06T04:10:00Z"), "20261206T040000Z_m9_s", "a note")])
        # B 61, 62, 63 and C 31, 32, 33: (62 − 32) / 62
        self.assertIn("| M9-H1 | B 62.000 s, C 32.000 s, (B − C) / B 0.4839; runs that count: B 3, C 3; P_cap,s "
                      "100.1000, H1's point unsaturated | adopted | adopted |", text)
        self.assertIn("8 ch main: 3 of 3 repetitions complete; 2 ch aux: 3 of 3 repetitions complete", text)
        self.assertIn("### 8 channels, main condition", text)
        self.assertIn("### 2 channels, aux condition", text)
        self.assertIn("| Process CPU (s) | 62.000 ± 1.000 (3) | 32.000 ± 1.000 (3) |", text)
        self.assertIn("| Process CPU (s) | -30.000 | -30.000 | -30.000 | -30.000 | -30.000 to -30.000 s |", text)  # C − B
        self.assertIn("| `20261206T040000Z_m9_s/01_m9_s_B_8ch_r1` | B | 8 | main | 1 | 1 | 1 | 1 | yes | yes |", text)
        self.assertIn("| `20261206T040000Z_m9_s/12_m9_s_C_2ch_r3` | C | 2 | aux | 3 | 1 | 12 | 2 | yes | yes |", text)
        self.assertIn("| `20261206T040000Z_m9_s` | 2026-12-06T04:01:00Z | 01_m9_s_B_8ch_r1 | sshd:", text)
        self.assertIn("| `20261206T040000Z_m9_s` | 2026-12-06T04:10:00Z | 04_m9_s_B_8ch_r2 | a read on the stream PC",
                      text)
        self.assertIn(f"| `{P_CAP_NAME}` | | | no sshd.txt |", text)
        self.assertIn("M9-H1 is not mixed", text)

    def test_an_invalid_run_and_a_repetition_redone_in_another_session(self):
        runs = plan_runs(Fraction("100.1"))
        first = [r for r in runs if (r[1], r[3]) == (8, 1)]
        bad = (first[1][0], 8, "main", 1, 1, False, {"cpu": 99.0})
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", [first[0], bad], status="stopped")
        write_m9_session(self.root / "results/m9/20261206T050000Z_m9_s",
                         [(first[0][0], 8, "main", 1, 1, True, {"cpu": 61.0}),
                          (first[1][0], 8, "main", 1, 2, True, {"cpu": 31.0})] + runs[2:])
        text = self.report()
        self.assertIn("runs that count: B 3, C 3", text)
        self.assertIn("| `20261206T040000Z_m9_s/02_m9_s_C_8ch_r1` | C | 8 | main | 1 | 1 | 2 | 2 | no | no |", text)
        self.assertIn("| `20261206T040000Z_m9_s/01_m9_s_B_8ch_r1` | B | 8 | main | 1 | 1 | 1 | 1 | yes | no |", text)
        self.assertIn("| `20261206T050000Z_m9_s/02_m9_s_C_8ch_r1_repeat` | C | 8 | main | 1 | 2 | 2 | 2 | yes | yes |",
                      text)
        self.assertIn("clock below fixed: npu_hz", text)

    def test_a_superseded_session(self):
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs(Fraction("100.1")))
        with mock.patch.object(ss, "M9_SUPERSEDED", ("20261206T040000Z_m9_s",)):
            text = self.report()
        self.assertIn("runs that count: B 0, C 0", text)
        self.assertIn("| `20261206T040000Z_m9_s` | 12 | completed | 24 | yes | yes | yes |", text)
        section = text[text.index("## Superseded runs"):]
        self.assertIn("01_m9_s_B_8ch_r1", section)

    def test_the_passes_and_m9_h2(self):
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", valid=False)
        self.write_pass("yolov8n", PASS_N, listed=("000000000141",))
        self.write_eval("yolov8n", PASS_N, eval_rows(d=-0.12, pipeline=0.03, folds=(-0.9, 0.1, 0.0, 0.2, -0.3)),
                        bootstrap={"identity_check": "1", "seed": "20261202", "d_interval_low": "-0.31",
                                   "d_interval_high": "0.07"})
        self.write_pass("yolov8s", "20261207T040000Z_m9_pass_yolov8s")
        self.write_eval("yolov8s", "20261207T040000Z_m9_pass_yolov8s", eval_rows(d=-0.8))
        text = self.report()
        self.assertIn("| M9-H2 | AP_B 20.000, AP_C 19.880, D -0.120; at the pipeline's settings +0.030; folds -0.900, "
                      "+0.100, +0.000, +0.200, -0.300; AP_R − AP_B -0.300; bootstrap interval of D -0.310 to +0.070; "
                      "images above the guard's limit: 1 | adopted | adopted |", text)
        self.assertIn("| M9-H2, secondary (YOLOv8s) |", text)
        self.assertIn("| rejected | rejected |", text)
        self.assertIn("| yolov8n | `20261207T000000Z_m9_pass_yolov8n` | m9 | attempt 1 | no | 1234 | a reason |", text)
        self.assertIn(f"| yolov8n | `{PASS_N}` | m9 | attempt 2 | yes | 5000 | none | 2000 | 400000 | 55000 | no | "
                      "0 / 0 / 0 | 000000000141 |", text)
        self.assertIn("| C | 2.4500 | 2.4500 | 2.9000 | 2.41 |", text)
        self.assertIn("Images above the guard's limit of 10 (§4): 1: 141.", text)
        self.assertIn("| C − B | fold0 |", text)
        self.assertIn("M4's YOLOv8n INT8 on PC-prepared inputs, AP 36.8", text)

    def test_an_evaluation_of_another_pass_does_not_count(self):
        self.write_pass("yolov8n", PASS_N)
        self.write_eval("yolov8n", "20261207T000000Z_m9_pass_yolov8n", eval_rows())
        self.assertIn("| M9-H2 | pass: valid | not yet: the pass is not evaluated |", self.report())

    def test_a_pass_invalid_twice_and_a_check_pass(self):
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", valid=False)
        self.write_pass("yolov8n", PASS_N, valid=False)
        self.assertIn("| M9-H2 | pass: invalid ×2 | indeterminate | indeterminate |", self.report())
        a = m9r.acc_collect(self.root, "yolov8n")
        self.assertEqual((a["status"], len(a["passes"])), ("invalid ×2", 2))
        self.write_pass("yolov8n", "20261207T050000Z_m9_pass_yolov8n", kind="check")  # not a pass of kind m9
        self.assertEqual(m9r.acc_collect(self.root, "yolov8n")["valid"], None)

    def test_no_injection_and_no_model(self):
        with mock.patch.object(ss, "M9_NO_INJECTION", True):
            text = self.report()
        self.assertIn("| M9-H2 | pass: not run | indeterminate (no injection) | indeterminate (no injection) |", text)
        report_h(self.root, "")
        with mock.patch.object(ss, "M9_P_CAP_S", None):
            text = self.report()
        self.assertIn("| indeterminate (no model) | indeterminate (no model) |", text)
        self.assertIn("P_cap,s is not fixed yet", text)

    def test_p_cap_s_missing(self):
        import shutil

        shutil.rmtree(self.root / "results/calibration" / P_CAP_NAME)
        p_cap_session(self.root / "results/calibration", [None, None, None])
        with mock.patch.object(ss, "M9_P_CAP_S", (P_CAP_NAME, "missing")):
            write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs("missing"))
            text = self.report()
        self.assertIn("P_cap,s missing, H1's point saturation unknown | adopted | indeterminate (saturated) |", text)
        self.assertIn("P_cap,s = missing (no run is valid, §5); n_30 = 0", text)
        self.assertNotIn("aux condition", text)

    def test_the_main_entry(self):
        out = self.root / "M9_tables.md"
        with mock.patch.object(m9r, "ROOT", self.root):
            self.assertEqual(m9r.main(["--out", str(out)]), 0)
            self.assertIn("# M9 tables", out.read_text(encoding="utf-8"))
            self.assertEqual(m9r.main(["--pc-reads", str(self.root / "none.txt")]), 2)


if __name__ == "__main__":
    unittest.main()
