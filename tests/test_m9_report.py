#!/usr/bin/env python3
"""Tests for tools/m9_report.py (prereg/M9.md §2, §3, §4, §5 and §6): M9-H1's verdicts in exact arithmetic, the
threshold met exactly, missing runs, the 4.75 fps rule, the saturation label and its precedence, no model, the mixed
label, and the rule each verdict that is neither adopted nor rejected names; M9-H2's verdicts from the evaluation's
records, with C run twice, a pass invalid twice, no injection and no model; the passes' attempts (one that ended
without pass.csv, a run that did not start, what comes after the pass is decided, superseded records, a pass that
is not the registered one); §5's check that results trigger, at its limits; §4's order overall; the runs that count
across sessions; and the report from fixtures written to a temporary directory.

Usage: python3 tests/test_m9_report.py
"""
import json
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m9_report as m9r  # noqa: E402
import m9_rules  # noqa: E402
import stream_session as ss  # noqa: E402
from test_m6_report import IDLE, keyed  # noqa: E402
from test_m8_report import COMMIT, RUNS_COLUMNS, write_run  # noqa: E402
from test_m9 import P_CAP_NAME, p_cap_session, report_h  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
V8S = "5" * 64
PASS_N = "20261207T010000Z_m9_pass_yolov8n"
PASS_S = "20261207T040000Z_m9_pass_yolov8s"
MANIFEST = "a" * 64
HEAP = "system-uncached-dma32"
DESCRIPTOR = "1 object(s) of 4177920 bytes; frame 1920x1080"
DUMPS = {"yolov8n": "d" * 64, "yolov8s": "e" * 64}
FIXED = {"M9_MANIFEST_SHA256": MANIFEST, "M9_FRAME_HEAP": HEAP, "M9_FRAME_DESCRIPTOR": DESCRIPTOR,
         "M9_C_TWICE": False, "M9_DUMP_SHA256": DUMPS}  # what the amendment of §8 step 4 fixes (tools/m9_fixed.py)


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
        h = m9r.h1_verdicts(by_run([60, 60, 60], [30, 30, 30]), self.P, no_model="the runtime refused the model")
        self.assertEqual(h["practical"], "indeterminate (no model)")  # §5: whatever runs there are
        self.assertIn("the runtime refused the model", h["decided_by"])

    def test_the_rule_that_decided(self):
        ok = by_run([60, 60, 60], [30, 30, 30])
        self.assertIsNone(m9r.h1_verdicts(ok, self.P)["decided_by"])
        self.assertEqual(m9r.h1_verdicts(ok, Fraction(40))["decided_by"], "§2: 40 > 0.8 × P_cap,s")
        self.assertEqual(m9r.h1_verdicts(ok, "missing")["decided_by"], "§2: P_cap,s is missing")
        slow = by_run([60, 60, 60], [30, 30, 30], B={"fps": 3})
        self.assertEqual(m9r.h1_verdicts(slow, self.P)["decided_by"], "H1's rule (§2): a channel below 4.75 fps")
        both = m9r.h1_verdicts(slow, Fraction(40))["decided_by"]
        self.assertIn("§2: 40 > 0.8 × P_cap,s (also: H1's rule (§2)", both)
        self.assertIn("the saturation label has precedence", both)
        short = m9r.h1_verdicts(by_run([60, None, None], [30, 30, 30]), self.P)["decided_by"]
        self.assertIn("fewer than 3 runs that count of B", short)
        none = m9r.h1_verdicts(by_run([None] * 3, [30, 30, 30]), self.P)["decided_by"]
        self.assertIn("no run that counts of B", none)
        # no run at all and no P_cap,s: the label is the saturation one, and the report says which rule gave it
        none = m9r.h1_verdicts(by_run([None] * 3, [30, 30, 30]), "missing")
        self.assertEqual(none["practical"], "indeterminate (saturated)")
        self.assertIn("practical: §2: P_cap,s is missing, which this tool puts before the rule for missing runs",
                      none["decided_by"])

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
        runs = by_run([40, 60, 80], [30, 30, 30])
        self.assertIsNone(m9r.cv_flag(by_run([40], [30]), "B"))
        self.assertAlmostEqual(m9r.cv_flag(runs, "B"), 1 / 3)
        # one wording, once per point and arm, H1's point among them
        self.assertEqual(m9r.cv_notes({(8, "main"): runs, (2, "aux"): by_run([40, 40, 40], [30, 31, 30])}),
                         ["8 ch main: CV of B's process CPU 33.33%, above 10% (PROTOCOL §9.3, M9 §4)"])
        self.assertFalse(any("CV" in f for f in m9r.h1_verdicts(runs, self.P)["flags"]))


def eval_rows(d=-0.1, pipeline=0.0, folds=(0.0,) * 5, second=None, ap_b=0.2):
    rows = {"arms": "b c r" + (" c2" if second else ""), "b_map_all_ap": repr(ap_b),
            "c_map_all_ap": repr(ap_b + d / 100), "diff_c_map_all_ap": repr(d), "diff_c_pipeline_all_ap": repr(pipeline),
            "diff_r_map_all_ap": "-0.3", **{f"diff_c_map_fold{k}_ap": repr(f) for k, f in enumerate(folds)}}
    if second:
        rows.update({"diff_c2_map_all_ap": repr(second[0]), "diff_c2_pipeline_all_ap": repr(second[1]),
                     **{f"diff_c2_map_fold{k}_ap": repr(f) for k, f in enumerate(second[2])}})
    return rows


def acc(status="valid", rows=None, c_twice=False, blocked=None):
    valid = {"dir": Path(PASS_N), "header": {"c_twice": "yes" if c_twice else "no", "run_kind": "m9"},
             "rows": {"valid": "1"}}
    return {"status": status, "valid": valid if status == "valid" else None, "attempts": [], "blocked": blocked,
            "eval": ({}, rows, Path("20261207T020000Z_m9_eval_yolov8n")) if rows is not None else None,
            "bootstrap": None, "bootstrap_failed": [], "tensors": None}


class H2(unittest.TestCase):
    def test_from_the_evaluation(self):
        h = m9r.h2_verdicts(acc(rows=eval_rows()))
        self.assertEqual((h["spec"], h["practical"], h["d"], h["second"]), ("adopted", "adopted", -0.1, None))
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(d=-0.5)))["practical"], "adopted")  # met exactly
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(d=-0.51)))["practical"], "rejected")
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(pipeline=-0.6)))["practical"], "indeterminate")
        self.assertEqual(m9r.h2_verdicts(acc(rows=eval_rows(folds=(0, 0, 0, 0, -1.01))))["practical"], "indeterminate")

    def test_the_rule_is_the_evaluation_s(self):
        # one home for M9-H2's rule: tools/m9_rules.py, which the evaluation and the report both call
        import inspect

        self.assertIn("m9_rules.h2_verdicts(d, d_pipeline, folds, second)", inspect.getsource(m9r.h2_verdicts))
        self.assertFalse(hasattr(m9r, "_h2"))
        self.assertEqual((m9_rules.MARGIN, m9_rules.FOLD_LIMIT), (-0.5, -1.0))

    def test_what_decided_an_indeterminate_verdict(self):
        h = m9r.h2_verdicts(acc(rows=eval_rows(pipeline=-0.6, folds=(0, -1.5, 0, 0, 0))))
        self.assertEqual(h["practical"], "indeterminate")
        self.assertIn("the difference at the pipeline's settings, -0.6, is below -0.5", h["rule"])
        self.assertIn("fold 1's difference, -1.5, is below -1.0", h["rule"])
        self.assertIsNone(m9r.h2_verdicts(acc(rows=eval_rows()))["rule"])
        h = m9r.h2_verdicts(acc(rows=eval_rows(second=(-0.7, 0.0, (0.0,) * 5)), c_twice=True))
        self.assertIn("C's second run: D -0.7 is below -0.5", h["rule"])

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
        self.assertIn("invalid ×2", m9r.h2_verdicts(acc("invalid ×2"))["rule"])
        blocked = {"label": "no verdict: not the registered pass (a defect, §5)", "text": "`x` is not the pass"}
        h = m9r.h2_verdicts(acc("not the registered pass", blocked=blocked))
        self.assertEqual(both(h), (blocked["label"],) * 2)
        self.assertEqual(h["rule"], "§5: `x` is not the pass")
        self.assertEqual(both(m9r.h2_verdicts(acc(rows=eval_rows()), no_injection=True)),
                         ("indeterminate (no injection)",) * 2)
        self.assertEqual(both(m9r.h2_verdicts(acc("not run"), no_model=True)), ("indeterminate (no model)",) * 2)
        # §5: no model whatever the records hold
        self.assertEqual(both(m9r.h2_verdicts(acc(rows=eval_rows()), no_model="its outputs are not the nine")),
                         ("indeterminate (no model)",) * 2)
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
        self.fixed = mock.patch.multiple(ss, M9_P_CAP_S=(P_CAP_NAME, "100.1000"), M9_NO_INJECTION=False,
                                         M9_NO_MODEL=None, **FIXED)  # whatever tools/m9_fixed.py holds by now
        self.fixed.start()
        self.not_frozen = {}  # {code_commit: why a pass built at it is not of the frozen code}; any other one is
        self.code = mock.patch.object(ss, "m9_pass_code_problem",
                                      lambda header, root=None, git=None: self.not_frozen.get(header.get("code_commit")))
        self.code.start()
        (self.root / "results/m9").mkdir(parents=True)

    def tearDown(self):
        self.code.stop()
        self.fixed.stop()
        self.tmp.cleanup()

    def report(self, reads=()):
        return m9r.report(self.root, reads)

    def write_pass(self, model, name, valid=True, kind="m9", c_twice=False, listed=(), ended=True, started=True,
                   **header):
        """A pass's record. ended False: no pass.csv (the tool was killed, the board reset); started False: no
        pass_started.csv either (the run could not start). header: fields that differ from the fixed values."""
        d = self.root / "results/m9" / name
        d.mkdir(parents=True)
        stamp = name[:16]
        head = {"start_time_utc": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}Z",
                "run_kind": kind, "model": model, "c_twice": "yes" if c_twice else "no", "code_commit": COMMIT,
                "model_sha256": ss.YOLOV8N_SHA256 if model == "yolov8n" else V8S, "manifest_sha256": MANIFEST,
                "frame_heap": HEAP, "frame_descriptor": DESCRIPTOR, "compare_dump_sha256": DUMPS[model], **header}
        keyed(d / "outputs.csv", head, {})
        if started:
            keyed(d / "pass_started.csv", head, {"started": 1, "first_image": "000000000139"})
        if not ended:
            return d
        keyed(d / "pass.csv", head,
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
        full.setdefault("images", "5000")
        for arm in rows["arms"].split():
            full.setdefault(f"detections_{arm}_map", "1500000")
            full.setdefault(f"detections_{arm}_pipeline", "30000")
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
        # the NPU's load from each run's samples.csv over its window, per core, and the mean for a run on 3 cores
        self.assertIn("| `p_cap_s_3c_r1` | p_cap | 3 | 1 | 0 | 100.1000 | – | – | – | 80.0 / 81.0 / 82.0 (mean 81.00) |",
                      text)
        self.assertIn("| `npu_raw_s_1c_r1` | npu_raw | 1 | 1 | 0 | 36.6000 | – | – | – | 94.0 / 0.0 / 0.0 |", text)
        self.assertNotIn("None", text)

    def test_the_npu_s_load_of_a_calibration_run(self):
        run = self.root / "results/calibration" / P_CAP_NAME / "p_cap_s_3c_r1"
        self.assertEqual(m9r.calib_loads(run, "3"), "80.0 / 81.0 / 82.0 (mean 81.00)")
        self.assertEqual(m9r.calib_loads(run, 1), "80.0 / 81.0 / 82.0")  # the mean only for a run on all three
        (run / "samples.csv").unlink()
        self.assertEqual(m9r.calib_loads(run, "3"), "")  # no samples: nothing, and no "None"
        (run / "samples.csv").write_text("# warmup_s: 2\n# duration_s: 3\nt_s,npu_load0,npu_load1,npu_load2\n",
                                         encoding="utf-8")
        self.assertEqual(m9r.calib_loads(run, "3"), "")  # no sample in the window
        self.assertIn("| `p_cap_s_3c_r1` | p_cap | 3 | 1 | 0 | 100.1000 | – | – | – |  |", self.report())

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
        self.write_pass("yolov8s", PASS_S)
        self.write_eval("yolov8s", PASS_S, eval_rows(d=-0.8))
        text = self.report()
        self.assertIn("| M9-H2 | AP_B 20.000, AP_C 19.880, D -0.120; at the pipeline's settings +0.030; folds -0.900, "
                      "+0.100, +0.000, +0.200, -0.300; AP_R − AP_B -0.300; bootstrap interval of D -0.310 to +0.070; "
                      "images above the guard's limit: 1 | adopted | adopted |", text)
        self.assertIn("| M9-H2, secondary (YOLOv8s) |", text)
        self.assertIn("| rejected | rejected |", text)
        self.assertIn("| yolov8n | `20261207T000000Z_m9_pass_yolov8n` | m9 | 2026-12-07T00:00:00Z | "
                      "2026-12-07T00:33:20Z | invalid, the first of at most two | no | 1234 | a reason |", text)
        self.assertIn(f"| yolov8n | `{PASS_N}` | m9 | 2026-12-07T01:00:00Z | 2026-12-07T01:33:20Z | the valid pass | "
                      "yes | 5000 | none | 2000 | 400000 | 55000 | no | 0 / 0 / 0 / – | 000000000141 |", text)
        self.assertIn("| B | 1500000 (300.000 per image) | 30000 (6.000 per image) |", text)  # §3: kept per image
        self.assertIn("Bootstrap of D (§3, M4 §2.3's rule, a paired bootstrap over images, 2,000 resamples, seed "
                      "20261202): -0.310 to +0.070", text)
        self.assertIn("YOLOv8n: `20261207T000000Z_m9_pass_yolov8n` 2026-12-07T00:00:00Z to 2026-12-07T00:33:20Z; "
                      f"`{PASS_N}` 2026-12-07T01:00:00Z to 2026-12-07T01:33:20Z; YOLOv8s: `{PASS_S}` "
                      "2026-12-07T04:00:00Z to 2026-12-07T04:33:20Z. In that order.", text)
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
        self.assertEqual((a["status"], len(a["attempts"])), ("invalid ×2", 2))
        self.write_pass("yolov8n", "20261207T050000Z_m9_pass_yolov8n", kind="check")  # not a pass of kind m9
        a = m9r.acc_collect(self.root, "yolov8n")
        self.assertEqual((a["valid"], a["status"]), (None, "invalid ×2"))
        self.assertEqual(a["attempts"][2]["role"], "run kind check, not m9: does not count")

    def roles(self, model="yolov8n"):
        a = m9r.acc_collect(self.root, model)
        return a["status"], [x["role"] for x in a["attempts"]]

    def test_a_pass_that_ended_without_pass_csv_is_an_invalid_attempt(self):
        # §4: "it is invalid if the tool exits abnormally or the board resets"
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", ended=False)
        status, roles = self.roles()
        self.assertEqual((status, roles), ("invalid", ["invalid, the first of at most two"]))
        text = self.report()
        self.assertIn("| M9-H2 | pass: invalid | not yet: the pass is invalid |", text)
        self.assertIn("ended without pass.csv: the tool exited abnormally or the board reset (§4)", text)
        self.write_pass("yolov8n", PASS_N, ended=False)  # twice: missing
        self.assertEqual(self.roles()[0], "invalid ×2")
        self.assertIn("| M9-H2 | pass: invalid ×2 | indeterminate | indeterminate |", self.report())

    def test_one_crash_and_one_invalid_pass_are_invalid_twice(self):
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", ended=False)
        self.write_pass("yolov8n", PASS_N, valid=False)
        self.assertEqual(self.roles(), ("invalid ×2", ["invalid, the first of at most two",
                                                       "invalid, the second of at most two"]))

    def test_a_run_that_did_not_start_is_no_attempt(self):
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", ended=False, started=False)
        self.write_pass("yolov8n", "20261207T003000Z_m9_pass_yolov8n", ended=False, started=False)
        status, roles = self.roles()
        self.assertEqual((status, roles), ("not run", ["did not start: no attempt"] * 2))
        text = self.report()
        self.assertIn("| M9-H2 | pass: not run | not yet: the pass is not run |", text)
        self.assertIn("| yolov8n | `20261207T000000Z_m9_pass_yolov8n` |  | – | – | did not start: no attempt | – |", text)

    def test_what_comes_after_the_pass_is_decided_does_not_count(self):
        self.write_pass("yolov8n", "20261207T000000Z_m9_pass_yolov8n", valid=False)
        self.write_pass("yolov8n", "20261207T003000Z_m9_pass_yolov8n", valid=False)
        self.write_pass("yolov8n", PASS_N)  # a third attempt, valid: the pass is already missing (§4)
        status, roles = self.roles()
        self.assertEqual((status, roles[2]), ("invalid ×2", "after the pass was invalid ×2: does not count"))
        self.assertIsNone(m9r.acc_collect(self.root, "yolov8n")["valid"])

    def test_the_first_valid_attempt_is_the_valid_pass(self):
        self.write_pass("yolov8n", PASS_N)
        self.write_pass("yolov8n", "20261207T050000Z_m9_pass_yolov8n")
        a = m9r.acc_collect(self.root, "yolov8n")
        self.assertEqual((a["valid"]["dir"].name, a["attempts"][1]["role"]),
                         (PASS_N, "after the pass was valid: does not count"))

    def test_superseded_passes_do_not_count(self):
        # §4: an invalid pass whose cause is a departure of the tool is a defect and does not count toward ×2
        first, second = "20261207T000000Z_m9_pass_yolov8n", "20261207T003000Z_m9_pass_yolov8n"
        self.write_pass("yolov8n", first, valid=False)
        self.write_pass("yolov8n", second, valid=False)
        self.write_pass("yolov8n", PASS_N)
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", (first,)):
            status, roles = self.roles()
            self.assertEqual((status, roles), ("valid", ["superseded (§5, §9): does not count",
                                                         "invalid, the first of at most two", "the valid pass"]))
            text = self.report()
        section = text[text.index("## Superseded passes"):text.index("## Every run of m9_s")]
        self.assertIn(first, section)
        self.assertNotIn(second, section)
        every = text[text.index("## Every pass"):text.index("## Superseded passes")]
        self.assertNotIn(first, every)
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", (PASS_N,)):  # a valid pass superseded after a defect
            self.assertEqual(self.roles()[0], "invalid ×2")

    def test_a_pass_that_is_not_the_registered_one_gives_no_verdict(self):
        # §5: "a frame or file whose SHA-256 differs from the values fixed" is a defect
        for field, value in (("model_sha256", V8S), ("manifest_sha256", "b" * 64), ("frame_heap", "cma"),
                             ("frame_descriptor", "another"), ("compare_dump_sha256", "none"), ("c_twice", "yes")):
            with tempfile.TemporaryDirectory() as t:
                self.root, old = Path(t), self.root
                report_h(self.root, V8S)
                p_cap_session(self.root / "results/calibration", ["100.1000", "99.9000", "100.5000"])
                self.write_pass("yolov8n", PASS_N, **{field: value})
                self.write_eval("yolov8n", PASS_N, eval_rows())
                a = m9r.acc_collect(self.root, "yolov8n")
                self.assertEqual((a["status"], a["valid"]), ("not the registered pass", None), field)
                self.assertIn(f"its {field} is {value!r}", a["blocked"]["text"])
                text = self.report()
                self.assertIn("| M9-H2 | pass: not the registered pass | no verdict: not the registered pass (a "
                              "defect, §5) | no verdict: not the registered pass (a defect, §5) |", text)
                self.root = old

    def test_a_pass_that_is_not_of_the_frozen_code_gives_no_verdict(self):
        # §8 step 2, §9: the board's build must be freeze-m9's code, whatever commit the operator passed to the tool
        other = "0d" * 20
        why = f"its code ({other}) differs from freeze-m9's ({'f9' * 20}) in src, tools, tests, CMakeLists.txt"
        self.not_frozen[other] = why
        self.write_pass("yolov8n", PASS_N, code_commit=other)
        self.write_eval("yolov8n", PASS_N, eval_rows())
        a = m9r.acc_collect(self.root, "yolov8n")
        self.assertEqual((a["status"], a["valid"]), ("not the registered pass", None))  # and not an invalid pass
        self.assertEqual(a["attempts"][0]["role"], "not the registered pass: a defect (§5)")
        self.assertEqual(a["blocked"]["text"], f"`{PASS_N}` is not a pass of the frozen code (§8 step 2, §9): {why}")
        text = self.report()
        self.assertIn("| M9-H2 | pass: not the registered pass | no verdict: not the registered pass (a defect, §5) | "
                      "no verdict: not the registered pass (a defect, §5) |", text)
        self.assertIn(why, text[text.index("## Every pass"):])  # the pass's row says why
        # a later pass of the frozen code does not count until an amendment supersedes the first
        later = "20261207T050000Z_m9_pass_yolov8n"
        self.write_pass("yolov8n", later)
        self.assertEqual(self.roles(), ("not the registered pass", [
            "not the registered pass: a defect (§5)", "after the pass was not the registered pass: does not count"]))
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", (PASS_N,)):
            self.assertEqual(self.roles(), ("valid", ["superseded (§5, §9): does not count", "the valid pass"]))

    def test_a_pass_with_another_value_and_other_code_names_both(self):
        other = "0d" * 20
        self.not_frozen[other] = "git cannot compare its code"
        self.write_pass("yolov8n", PASS_N, code_commit=other, frame_heap="cma")
        a = m9r.acc_collect(self.root, "yolov8n")
        self.assertIn("its frame_heap is 'cma'", a["blocked"]["text"])
        self.assertIn("is not a pass of the frozen code (§8 step 2, §9): git cannot compare its code",
                      a["blocked"]["text"])

    def test_the_code_is_asked_of_git_in_the_repository(self):
        # the function itself (tests/test_m9.py has its cases): a fixture's commit is not one git knows, and the
        # repository's env.md has no row here, so nothing shows the pass's code to be the frozen one
        self.code.stop()
        try:
            self.write_pass("yolov8n", PASS_N)
            a = m9r.acc_collect(self.root, "yolov8n")
            self.assertEqual(a["status"], "not the registered pass")
            self.assertIn("cannot read docs/notes/env.md", a["blocked"]["text"])
            self.write_pass("yolov8n", "20261207T050000Z_m9_pass_yolov8n", kind="check")  # not asked of a check
            self.assertIsNone(m9r.acc_collect(self.root, "yolov8n")["attempts"][1]["code"])
        finally:
            self.code.start()

    def test_a_pass_named_for_another_model(self):
        # the model is the one in the record's name: YOLOv8s's pass under YOLOv8n's name gives no verdict of M9-H2
        self.write_pass("yolov8n", PASS_N, model_sha256=V8S, compare_dump_sha256=DUMPS["yolov8s"])
        self.assertEqual(self.roles()[0], "not the registered pass")

    def test_c_twice_as_the_amendment_fixed_it(self):
        # §5 (iii) applies and a pass ran C once: not the registered pass, so the D₂ conditions cannot be dropped
        with mock.patch.object(ss, "M9_C_TWICE", True):
            self.write_pass("yolov8n", PASS_N)
            self.write_eval("yolov8n", PASS_N, eval_rows())
            self.assertEqual(self.roles()[0], "not the registered pass")
            self.assertIn("no verdict", self.report())

    def test_a_pass_before_the_values_are_fixed(self):
        with mock.patch.object(ss, "M9_DUMP_SHA256", {"yolov8n": None, "yolov8s": None}):
            self.write_pass("yolov8n", PASS_N)
            a = m9r.acc_collect(self.root, "yolov8n")
            self.assertEqual(a["status"], "not the registered pass")
            self.assertEqual(a["blocked"]["label"], "no verdict: the values a pass must show are not fixed")
            self.assertIn("compare_dump_sha256", a["blocked"]["text"])

    def test_the_audit_trigger(self):
        # §5: AP_B below 15.0 or |AP_C − AP_B| above 5, strictly; exact on the records' decimals
        for ap_b, d, fired in (("0.14999", "0.1", True), ("0.15", "0.1", False), ("0.15000000000000002", "-5", False),
                               ("0.2", "5.0", False), ("0.2", "-5.001", True), ("0.2", "5.0000000000000009", True),
                               ("0.1", "9", True)):
            self.assertEqual(m9_rules.audit_trigger(ap_b, d)[0], fired, (ap_b, d))
        # what the evaluation can write at the boundary: it writes doubles with %.17g, and no double is 0.15. The
        # nearest one is below it and is written 0.14999999999999999, which is below 15.0 and fires; the next one up
        # is written 0.15000000000000002 and does not. The decimal "0.15" above is exact and unreachable.
        self.assertEqual("%.17g" % 0.15, "0.14999999999999999")
        self.assertLess(Fraction(0.15), Fraction(15, 100))
        self.assertEqual(m9_rules.audit_trigger("%.17g" % 0.15, "0.1")[:2], (True, Fraction("14.999999999999999")))
        self.assertEqual("%.17g" % 0.15000000000000002, "0.15000000000000002")
        self.assertFalse(m9_rules.audit_trigger("%.17g" % 0.15000000000000002, "0.1")[0])
        self.assertEqual("%.17g" % 5.000000000000001, "5.0000000000000009")  # the first double above 5
        self.assertTrue(m9_rules.audit_trigger("0.2", "%.17g" % -5.000000000000001)[0])
        self.assertFalse(m9_rules.audit_trigger("0.2", "%.17g" % 5.0)[0])
        self.assertEqual(m9_rules.audit_trigger("0.2", "-3.5")[1:], (Fraction(20), Fraction(7, 2)))
        self.write_pass("yolov8n", PASS_N)
        self.write_eval("yolov8n", PASS_N, {**eval_rows(d=-0.12), "b_map_all_ap": "0.14999", "c_map_all_ap": "0.14879"})
        text = self.report()
        self.assertIn("Audit trigger (§5: with YOLOv8n, AP_B below 15.0 or |AP_C − AP_B| above 5; triggered by results, "
                      "reported whatever it finds, and it cannot by itself void a pass): FIRED; AP_B 14.99900, "
                      "|AP_C − AP_B| 0.12 (unrounded, from C's first run)", text)
        self.assertIn("| adopted | adopted |", text)  # it cannot by itself void a pass, nor change a verdict

    def test_the_audit_trigger_before_the_evaluation(self):
        self.assertIn("Audit trigger (§5", self.report())
        self.assertIn("not computed, the YOLOv8n pass is not evaluated", self.report())

    def test_the_bootstrap_that_failed(self):
        self.write_pass("yolov8n", PASS_N)
        self.write_eval("yolov8n", PASS_N, eval_rows())
        self.assertIn("Bootstrap of D (§3, M4 §2.3's rule, a paired bootstrap over images, 2,000 resamples): no record "
                      "yet. It is computed whatever D is", self.report())
        b = self.root / "results/m9/20261207T030000Z_m9_bootstrap_yolov8n"
        b.mkdir()
        (b / "pc.json").write_text(json.dumps({"tool": ["tools/m9_coco.py", "--pass-dir", f"/data/m9/{PASS_N}",
                                                         "--bootstrap"]}), encoding="utf-8")
        (b / "exit.txt").write_text("exit_code: 137\nend_time_utc: 2026-12-07T03:30:00Z\n", encoding="utf-8")
        (b / "m9_coco.log").write_text("loading annotations\nKilled\n", encoding="utf-8")
        text = self.report()
        self.assertIn("not computed. Record `20261207T030000Z_m9_bootstrap_yolov8n` (pass directory "
                      f"/data/m9/{PASS_N}): the tool ended with exit code 137; the last line of its log: \"Killed\". Its "
                      "log is kept in the record (§5). No verdict depends on it.", text)
        self.assertIn("bootstrap interval of D: not computed (see m9_acc)", text)
        (b / "m9_coco.log").write_text("m9_coco: defect: the shortcut does not reproduce COCOeval\n", encoding="utf-8")
        self.assertIn("this is a defect of the tool, to be fixed by an amendment, and not §5's \"cannot be computed\"",
                      self.report())
        # a record made before the pass is not its bootstrap
        early = self.root / "results/m9/20261206T230000Z_m9_bootstrap_yolov8n"
        early.mkdir()
        self.assertEqual(len(m9r.bootstrap_failures(self.root, "yolov8n", PASS_N)), 1)

    def test_the_order_overall(self):
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs(Fraction("100.1")))
        self.write_pass("yolov8n", PASS_N)
        self.write_pass("yolov8s", PASS_S)
        text = self.report()
        self.assertIn("m9_s's last run ended 2026-12-06T04:35:30Z", text)
        self.assertIn("In that order.", text)
        self.write_pass("yolov8s", "20261207T011000Z_m9_pass_yolov8s")  # while the YOLOv8n pass ran
        self.assertIn("NOT in that order: `20261207T011000Z_m9_pass_yolov8s` starts before the YOLOv8n pass's last "
                      "attempt ended", self.report())

    def test_a_pass_before_m9_s_ended(self):
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs(Fraction("100.1")))
        self.write_pass("yolov8n", "20261206T041000Z_m9_pass_yolov8n")  # m9_s's runs end at 04:35:30Z
        self.assertIn("NOT in that order: `20261206T041000Z_m9_pass_yolov8n` starts before m9_s's last run ended",
                      self.report())

    def test_no_injection_and_no_model(self):
        with mock.patch.object(ss, "M9_NO_INJECTION", True):
            text = self.report()
        self.assertIn("| M9-H2 | pass: not run | indeterminate (no injection) | indeterminate (no injection) |", text)
        self.assertIn("M9-H2: indeterminate (no injection) is decided by §5: C's prepare could read the tool's buffer "
                      "in none of the heaps", text)
        # §5: the conversion failed, and the amendment says so; the model's SHA-256 is not fixed then
        report_h(self.root, "")
        with mock.patch.multiple(ss, M9_P_CAP_S=None, M9_NO_MODEL="the conversion failed"):
            text = self.report()
        self.assertIn("| M9-H1 | B – s, C – s, (B − C) / B –; runs that count: ; P_cap,s not fixed, H1's point – | "
                      "indeterminate (no model) | indeterminate (no model) |", text)
        self.assertIn("| M9-H2, secondary (YOLOv8s) | pass: not run | indeterminate (no model) | indeterminate (no "
                      "model) |", text)
        self.assertIn("decided by §5: there is no YOLOv8s model (the conversion failed)", text)
        self.assertIn("P_cap,s is not fixed yet", text)
        # §5's other causes arise with the SHA-256 fixed: the runtime refuses the model, or its outputs differ
        report_h(self.root, V8S)
        with mock.patch.object(ss, "M9_NO_MODEL", "the outputs are not the nine of YOLOv8n's export"):
            text = self.report()
        self.assertIn("| indeterminate (no model) | indeterminate (no model) |", text)
        self.assertNotIn("indeterminate (saturated)", text)
        # without the amendment's word there is no such verdict: an empty SHA-256 alone says only "not yet"
        report_h(self.root, "")
        with mock.patch.object(ss, "M9_P_CAP_S", None):
            self.assertNotIn("(no model)", self.report())

    def test_no_model_and_sessions_of_m9_s(self):
        write_m9_session(self.root / "results/m9/20261206T040000Z_m9_s", plan_runs(Fraction("100.1")))
        with mock.patch.object(ss, "M9_NO_MODEL", "the runtime refused the model"):
            text = self.report()
        self.assertIn("| indeterminate (no model) | indeterminate (no model) |", text)
        self.assertIn("M9_NO_MODEL says that there is no YOLOv8s model, and m9_s has sessions", text)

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

    @unittest.skipUnless((ROOT / "results/comparison/20261103T101109Z_aux").is_dir()
                         and (ROOT / "results/m7").is_dir(), "needs M1's and M7's committed records")
    def test_the_earlier_milestones_at_the_same_points(self):
        # §6: M1's, M6's and M7's B and C at the same points; M7's at 5 channels × 30 fps only if n_30 = 5
        labels = lambda ch, cond: [label.split(",")[0] for label, _ in m9r.reference_values(ROOT, ch, cond)]  # noqa: E731
        self.assertEqual(labels(8, "main"), ["M1", "M6", "M7"])
        self.assertEqual(labels(5, "aux"), ["M1", "M7"])
        for n_30 in (1, 2, 3, 4):
            refs = m9r.reference_values(ROOT, n_30, "aux")
            self.assertEqual([label for label, _ in refs], ["M1, YOLOv8n (another session)"], n_30)
            self.assertEqual({arm: len(v) for arm, v in refs[0][1].items()}, {"B": 3, "C": 3})

    def test_the_main_entry(self):
        out = self.root / "M9_tables.md"
        with mock.patch.object(m9r, "ROOT", self.root):
            self.assertEqual(m9r.main(["--out", str(out)]), 0)
            self.assertIn("# M9 tables", out.read_text(encoding="utf-8"))
            self.assertEqual(m9r.main(["--pc-reads", str(self.root / "none.txt")]), 2)


if __name__ == "__main__":
    unittest.main()
