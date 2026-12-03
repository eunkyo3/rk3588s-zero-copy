#!/usr/bin/env python3
"""Tests for tools/m9_checks.py (prereg/M9.md §8 step 3, §5): the checks before freeze-m9 judged from their
records: a full set that passes; what is a defect (an unchanged arm changed, a test suite that is not shown to pass,
the two implementations of the rule differing, the frames' checks, the injection failing for B, or for C with C equal
to itself, an evaluation against labels before the freeze) and what is an outcome (no YOLOv8s model, when the
amendment says so, a run of an arm invalid twice, P_cap,s missing, an RGA3 that is not the same from run to run);
the guard's exercise and the trial repeated against its own dump; the amendment's values against the records; the
order, the one build and what it compares, and the dry run. Fixtures are written to a temporary directory.

Usage: python3 tests/test_m9_checks.py
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import m9_checks as chk  # noqa: E402
import stream_session as ss  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_m9 import calib_samples  # noqa: E402  (a run's samples.csv, as tools/calib_npu writes it)

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "c9" * 20
PC_COMMIT = "9c" * 20
V8S = "5" * 64
ONNX = "0" * 64
MANIFEST_SHA = None  # set by Records
THREADS = [{"comm": "dec-1", "affinity": "4-7"}, {"comm": "metrics", "affinity": "0"}]
QUEUES = {"K": 2, "Q1": 4, "Q2": 3, "N": 6}
DESCRIPTOR = "1 object(s) of 4177920 bytes modifier 0; 1 layer(s) NV12 with 2 planes [object 0 offset 0 pitch 1920] " \
             "[object 0 offset 2088960 pitch 1920]; frame 1920x1080"
FRAME_DESCRIPTOR = DESCRIPTOR + "; AVFrame format AV_PIX_FMT_DRM_PRIME, no hw_frames_ctx; rows 1080 to 1087 of the " \
                                "luma plane 0, the bytes after the chroma rows 0"
HEAP = "system-uncached-dma32"
DUMP = {"yolov8n": "d" * 64, "yolov8s": "e" * 64}  # the SHA-256 of each trial's dump.sha256
TESTS_PASS = lambda: (True, "989 passed, 23 skipped")  # noqa: E731  (the suite, as --run-tests gives it)
UNSET = {"M9_P_CAP_S": None, "M9_NO_INJECTION": False, "M9_NO_MODEL": None, "M9_MANIFEST_SHA256": None,
         "M9_FRAME_HEAP": None, "M9_FRAME_DESCRIPTOR": None, "M9_C_TWICE": None,
         "M9_DUMP_SHA256": {"yolov8n": None, "yolov8s": None}}  # tools/m9_fixed.py before the amendment


def csv_text(header, rows, columns="key,value"):
    return "".join(f"# {k}: {v}\n" for k, v in header.items()) + columns + "\n" + "".join(
        ",".join(map(str, r)) + "\n" for r in rows)


def head(start, kind="check", **more):
    return {"start_time_utc": start, "run_kind": kind, "prereg_m9_commit": ss.PREREG_M9_COMMIT,
            "code_commit": COMMIT, **more}


class Records:
    """A full set of the checks' records under a temporary repository, which the tests then change."""

    def __init__(self, root, c_twice=False, model=True):
        self.root, self.results = Path(root), Path(root) / "results"
        self.check, self.calibration = self.results / "check", self.results / "calibration"
        (self.root / "src/core").mkdir(parents=True)
        (self.root / "src/core/report.h").write_text(
            f'constexpr const char* kYolov8sSha256 = "{V8S if model else ""}";\n', encoding="utf-8")
        (self.root / "models").mkdir()
        (self.root / "models/yolov8s.sha256").write_text(f"{ONNX}  yolov8s.onnx\n{V8S}  yolov8s_i8.rknn\n"
                                                         "rknn-toolkit2 2.3.2\n", encoding="utf-8")
        (self.root / "models/yolov8s.onnx.sha256").write_text(f"{ONNX}  yolov8s.onnx\n", encoding="utf-8")
        self.m1 = self.root / "m1_default"
        self.m1.mkdir()
        (self.m1 / "env.json").write_text(json.dumps({"threads_at_window_start": THREADS, "queues": QUEUES}),
                                          encoding="utf-8")
        self.unchanged()
        self.default()
        if model:
            self.model_rgb()
            self.arms()
        self.frames()
        self.inject(c_twice=c_twice)
        self.trial("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:10:00Z", c_twice)
        if model:
            self.trial("yolov8s", V8S, "2026-12-04T05:20:00Z", c_twice)
        self.trial2("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:30:00Z", c_twice)
        if model:
            self.trial2("yolov8s", V8S, "2026-12-04T05:35:00Z", c_twice)
        self.guard(c_twice=c_twice)
        self.image_tests()
        if model:
            self.p_cap()

    def write(self, rel, text):
        p = self.results / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def unchanged(self, differing=None, changed="none", compiler="/usr/bin/c++", frames=100, dump_differs=None):
        d = "check/20261204T000000Z_m9_unchanged"
        rows = [(s, "a" * 64, ("b" if s == differing else "a") * 64) for s in chk.UNCHANGED_SOURCES]
        self.write(f"{d}/objects.csv", csv_text(head("2026-12-04T00:00:00Z"), rows,
                                                "source,sha256_m9,sha256_freeze_m8"))
        for b in ("m9", "freeze_m8"):
            self.write(f"{d}/flags_{b}.txt", "== core\nflags: -O3\n")
            dump = [("frames", frames)] + [(f"sha256_{arm}{ext}", ("d" if (arm, ext, b) == dump_differs else "e") * 64)
                                           for arm in ("b", "c") for ext in (".u8", ".i8", ".detections")]
            self.write(f"{d}/{b}/dump.csv", csv_text(head("2026-12-04T00:00:30Z"), dump))
        self.write(f"{d}/reference.txt", f"start_time_utc: 2026-12-04T00:00:00Z\nrun_kind: check\n"
                                         f"changed_sources: {changed}\ncompiler: /usr/bin/c++\n"
                                         f"reference_compiler: {compiler}\n")

    def default(self, queues=QUEUES):
        d = "check/20261204T010000Z_m9_check_default"
        self.write(f"{d}/result.csv", csv_text(head("2026-12-04T01:10:00Z"), [
            ("part", "default"), ("session_status", "completed"), ("m9_default_C_2ch_run", "01_m9_default_C_2ch"),
            ("protocol_settings", "yes")]))
        self.write(f"{d}/started.tsv", "seq\tname\tstart_utc\n1\t01_m9_default_C_2ch\t2026-12-04T01:10:00Z\n")
        self.write(f"{d}/01_m9_default_C_2ch/summary.csv", csv_text(head("2026-12-04T01:10:00Z"), []))
        self.write(f"{d}/01_m9_default_C_2ch/env.json", json.dumps({
            "header_variant": "C", "header_run_kind": "check", "header_condition": "main", "header_post": "m1",
            "header_channels": "2", "header_stagger": "off", "threads_at_window_start": THREADS, "queues": queues}))

    def model_rgb(self, valid=True, dims=None, lists_differing=0, model=V8S):
        d = "check/20261204T020000Z_m9_model_rgb"
        self.write(f"{d}/pass.csv", csv_text(head("2026-12-04T02:00:00Z", model_sha256=model, model="yolov8s"),
                                             [("images", 21), ("valid", int(valid))]))
        dims = dims or chk.YOLOV8_OUTPUT_DIMS
        self.write(f"{d}/outputs.csv", csv_text(head("2026-12-04T02:00:00Z"),
                                                [(k, f"out{k}", x, 0, 0.1) for k, x in enumerate(dims)],
                                                "output,name,dims,zp,scale"))
        self.write(f"{d}/m9_model_check.json", json.dumps({
            "images": 21, "model_sha256": model, "board_record": "20261204T020000Z_m9_model_rgb",
            "detections_conf_0.25": {"fp32": 100, "int8": 98, "matched": 95, "only_fp32": 5, "only_int8": 3},
            "two_implementations_of_the_map_rule": {
                "lists_equal": 21 - lists_differing, "lists_differing": lists_differing, "lists_excepted_near_0.7": 0,
                "problems": ["000000000003: the lists differ"] * lists_differing, "valid": lists_differing == 0}}))

    def arms(self, invalid=()):
        d = "check/20261204T030000Z_m9_check_arms"
        rows = [("part", "arms"), ("session_status", "completed"), ("protocol_settings", "yes")]
        runs = ["seq\tname\tphase\tvariant\tchannels\tvalid\treasons"]
        started = ["seq\tname\tstart_utc"]
        for seq, arm in enumerate(("B", "C"), 1):
            name = f"{seq:02d}_m9_check_{arm}_8ch"
            if arm in invalid:
                rows.append((f"m9_check_{arm}_8ch_run", "invalid_x2"))
                runs += [f"{seq}\t{name}\tm9_check\t{arm}\t8\t0\tbench exit 1",
                         f"{seq}\t{name}_repeat\tm9_check\t{arm}\t8\t0\tbench exit 1"]
            else:
                rows.append((f"m9_check_{arm}_8ch_run", name))
                runs.append(f"{seq}\t{name}\tm9_check\t{arm}\t8\t1\t")
                self.write(f"{d}/{name}/summary.csv",
                           csv_text(head("2026-12-04T03:10:00Z", model_sha256=V8S, variant=arm), []))
            started.append(f"{seq}\t{name}\t2026-12-04T03:1{seq}:00Z")
        self.write(f"{d}/result.csv", csv_text(head("2026-12-04T03:10:00Z"), rows))
        self.write(f"{d}/runs.tsv", "\n".join(runs) + "\n")
        self.write(f"{d}/started.tsv", "\n".join(started) + "\n")

    def frames(self, passed=1, check_passed=1, decoded=5000, status="clean", check_status="clean"):
        global MANIFEST_SHA
        d = "check/20261204T040000Z_m9_frames"
        manifest = self.write(f"{d}/manifest.tsv", "# start_time_utc: 2026-12-04T04:00:00Z\nimage_id\n139\n")
        MANIFEST_SHA = ss.file_sha256(manifest)
        pc = {"start_time_utc": "2026-12-04T04:00:00Z", "run_kind": "check", "prereg_m9_commit": ss.PREREG_M9_COMMIT,
              "code_commit": PC_COMMIT, "code_status": status}
        self.write(f"{d}/m9_frames.csv", csv_text(pc, [("manifest_images", 5000), ("png_bytes_total", 5 * 10**9),
                                                       ("manifest_sha256", MANIFEST_SHA),
                                                       ("manifest_rows_sha256", "r" * 64), ("problems", "none"),
                                                       ("passed", passed)]))
        self.write("check/20261204T043000Z_m9_frames_check/m9_frames_check.csv", csv_text(
            {**pc, "start_time_utc": "2026-12-04T04:30:00Z", "manifest_sha256": MANIFEST_SHA,
             "code_status": check_status},
            [("manifest_problems", "none"), ("images_checked", 50), ("a_second_implementation_equal", 50),
             ("b_python_integer_loop_equal", 50 if check_passed else 49), ("c_mae_mean", "3.1"),
             ("c_largest_difference", 60), ("c_fill_within_1_images", 50), ("passed", check_passed)]))
        self.write("check/20261204T044000Z_m9_decode/decode.csv", csv_text(
            head("2026-12-04T04:40:00Z", manifest_sha256=MANIFEST_SHA),
            [("images", decoded), ("images_not_the_manifests", 5000 - decoded), ("first_problem", "none"),
             ("valid", int(decoded == 5000))]))

    def inject(self, b_equal=10, c_equal=10, c_self=10, mae_injected=0.0, mae_self=0.0, distinct=1, c_twice=False,
               descriptor=FRAME_DESCRIPTOR, frames=10):
        if c_twice:
            c_equal, c_self, mae_injected, mae_self = 4, 3, 0.02, 0.015
        d = "check/20261204T050000Z_m9_inject"
        self.write(f"{d}/inject.csv", csv_text(
            head("2026-12-04T05:00:00Z", frame_heap=HEAP, frame_descriptor=descriptor),
            [("frames", frames), ("b_equal_frames", b_equal), ("c_equal_frames", c_equal),
             ("c_two_runs_equal_frames", c_self), ("mean_mae_c_injected_vs_decoded", f"{mae_injected:.6f}"),
             ("mean_mae_c_two_runs", f"{mae_self:.6f}"), ("decoded_tensors_all_differ", distinct),
             ("decoder_descriptor", DESCRIPTOR), ("complete", 1), ("reason", "none")]))
        self.write(f"{d}/inject_frames.csv", csv_text(head("2026-12-04T05:00:00Z"),
                                                      [(k, 30 * k, 0, arm, 1) for k in range(frames) for arm in "bc"],
                                                      "frame,video_frame,pts,arm,equal"))

    def trial(self, model, sha, start, c_twice=False, images=50, valid=1, heap=HEAP, arms=None, kind="check",
              name=None, guard_mae="10", compared="none", compare_sha="none", compared_images=0, differing=0,
              dump_sha=None):
        d = f"check/{start.replace('-', '').replace(':', '')}_{name or 'm9_trial_' + model}"
        arms = arms or ("b c r c2" if c_twice else "b c r")
        self.write(f"{d}/pass.csv", csv_text(
            head(start, kind, model=model, model_sha256=sha, images_planned=images, manifest_sha256=MANIFEST_SHA,
                 arms=arms, frame_heap=heap, frame_descriptor=FRAME_DESCRIPTOR, c_twice="yes" if c_twice else "no",
                 guard_mae=guard_mae, compare_dump_sha256=compare_sha),
            [("images", images), ("dumped_images", min(images, 50)), ("dump_compared_with", compared),
             *((f"reference_checks_{a}", 1) for a in arms.split()),
             *((f"dump_images_compared_{a}", compared_images) for a in arms.split()),
             *((f"dump_images_differing_{a}", differing) for a in arms.split()), ("images_above_guard_list", "none"),
             ("sha256_dump_sha256", dump_sha or DUMP[model]), ("valid", valid), ("reason", "none")]))
        return d

    def trial2(self, model, sha, start, c_twice=False, **kw):
        """The trial repeated with --compare-dump <trial>/dump."""
        trial = "20261204T051000Z_m9_trial_yolov8n" if model == "yolov8n" else "20261204T052000Z_m9_trial_yolov8s"
        options = {"compared": f"results/check/{trial}/dump", "compare_sha": DUMP[model], "compared_images": 50,
                   "dump_sha": "2" * 64, **kw}
        return self.trial(model, sha, start, c_twice, name=f"m9_trial2_{model}", **options)

    def guard(self, start="2026-12-04T05:40:00Z", c_twice=False, guard_mae="0", valid=1, equal=(), unlisted=(),
              no_second=(), no_previous=(), listed=None, images=50):
        """The guard's exercise: the trial with YOLOv8n and --guard-mae 0. equal: the rows (from 0) whose C tensor
        equals B's; unlisted, no_second, no_previous: rows the guard handled wrongly."""
        d = f"check/{start.replace('-', '').replace(':', '')}_m9_guard_yolov8n"
        arms = "b c r c2" if c_twice else "b c r"
        lines, through = [], 0
        for i in range(images):
            if i in equal:
                mae, what, again, previous = "0", "none", "", ""
            else:
                through += 1
                mae, what = "2.5", "none" if i in unlisted else "listed"
                again = "" if i in no_second else "2.5"
                previous = "" if i == 0 or i in no_previous else "40.25"
            second = [mae, "1", what, again, previous] if c_twice else [""] * 5
            lines.append("\t".join([str(139 + i), mae, "4.5", "1", "1", "1", what, again, previous, *second]))
        columns = ("image_id\tmae_c\tmae_r\tborder_b\tborder_c\tborder_r\tguard\tmae_c_again\tmae_c_prev_b\tmae_c2"
                   "\tborder_c2\tguard_c2\tmae_c2_again\tmae_c2_prev_b")
        self.write(f"{d}/tensors.tsv", "# run_kind: check\n" + columns + "\n" + "\n".join(lines) + "\n")
        count = through if listed is None else listed
        self.write(f"{d}/pass.csv", csv_text(
            head(start, "check", model="yolov8n", model_sha256=ss.YOLOV8N_SHA256, images_planned=images,
                 manifest_sha256=MANIFEST_SHA, arms=arms, frame_heap=HEAP, frame_descriptor=FRAME_DESCRIPTOR,
                 c_twice="yes" if c_twice else "no", guard_mae=guard_mae, compare_dump_sha256="none"),
            [("images", images), ("images_above_guard_c", count), ("images_above_guard_c2", count if c_twice else "n/a"),
             ("valid", valid), ("reason", "none")]))

    def image_tests(self, start="2026-12-04T05:50:00Z", skipped=0, failures=0, exit_code=0, missing=None, commit=None,
                    status="clean"):
        d = f"check/{start.replace('-', '').replace(':', '')}_m9_image_tests"
        rows = []
        for module in chk.IMAGE_TEST_MODULES:
            if module == missing:
                continue
            m9 = module in chk.IMAGE_TEST_NO_SKIP
            rows += [(f"tests_{module}", 20), (f"failures_{module}", failures if m9 else 0), (f"errors_{module}", 0),
                     (f"skipped_{module}", skipped if m9 else 2),
                     (f"skipped_names_{module}", "a.test" if (skipped if m9 else 2) else "none")]
        rows += [("problems", "none"), ("passed", int(not (skipped or failures or missing)))]
        self.write(f"{d}/m9_image_tests.csv", csv_text(
            {"start_time_utc": start, "run_kind": "check", "prereg_m9_commit": ss.PREREG_M9_COMMIT,
             "code_commit": commit or PC_COMMIT, **({} if status is None else {"code_status": status})}, rows))
        self.write(f"{d}/exit.txt", f"exit_code: {exit_code}\nend_time_utc: {start}\n")

    def p_cap(self, values=("100.1000", "99.9000", "100.5000"), model=V8S, name="20261204T060000Z_p_cap_s",
              tensors=chk.TENSORS_SHA256, samples=True):
        d = self.calibration / name
        d.mkdir(parents=True)
        (d / "session.txt").write_text("run_kind: calibration\nmodel: yolov8s\ncpus: a76\nidle_s: 600\nwarmup_s: 20\n"
                                       "duration_s: 120\n", encoding="utf-8")
        (d / "tensors.sha256").write_text(f"{tensors}  tensors_c.u8\n", encoding="utf-8")
        (d / "model.sha256").write_text(f"{model}  models/yolov8s_i8.rknn\n", encoding="utf-8")
        rows = ["repetition\tmeasurement\tcores\tcpus\tattempt\tdir\texit\tgate_soc_mc\tstart_utc\tend_utc"]
        for rep, value in enumerate(values, 1):
            for measurement, cores, v in (("p_cap", 3, value), ("npu_raw", 1, "36.6000")):
                run = f"{measurement}_s_{cores}c_r{rep}"
                attempts = [(1, 0)] if v is not None else [(1, 1), (2, 1)]
                for attempt, code in attempts:
                    rows.append(f"{rep}\t{measurement}\t{cores}\ta76\t{attempt}\t{run}{'_repeat' if attempt == 2 else ''}"
                                f"\t{code}\t40000\t2026-12-04T06:1{rep}:00Z\t2026-12-04T06:1{rep}:30Z")
                if v is not None:  # as tools/calib_npu writes a run: a raw run has no post, none a mean of three
                    loads = (80, 81, 82) if cores == 3 else (94, 0, 0)
                    (d / run).mkdir()
                    (d / run / "summary.csv").write_text(csv_text(
                        head(f"2026-12-04T06:1{rep}:00Z", "calibration"),
                        [("inferences_per_s", v), ("bind_ms_mean", "0.07"), ("run_ms_mean", "29.9"),
                         *([("post_ms_mean", "1.7")] if measurement == "p_cap" else []),
                         *((f"npu_load_mean_core{c}", f"{x}.0") for c, x in enumerate(loads))]), encoding="utf-8")
                    if samples:
                        calib_samples(d / run, loads)
        (d / "runs.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Records(self.tmp.name)
        self.unset = mock.patch.multiple(ss, **UNSET)  # whatever tools/m9_fixed.py holds by now
        self.unset.start()

    def tearDown(self):
        self.unset.stop()
        self.tmp.cleanup()

    def run_checks(self, records=None, tests=TESTS_PASS, same_code=lambda c: c == COMMIT,
                   same_pc_tools=lambda c: c == PC_COMMIT, same_pc_tests=lambda c: c == PC_COMMIT,
                   pc_only=lambda c: []):
        r = records or self.r
        with mock.patch.object(chk, "m8_tables_problems", lambda repo: []):
            rows, passed = chk.check(r.results, repo=r.root, m1_default=r.m1, same_code=same_code,
                                     same_pc_tools=same_pc_tools, tests=tests, same_pc_tests=same_pc_tests,
                                     pc_only=pc_only)
        return dict(rows), passed

    def failed(self, rows):
        return sorted(k for k, v in rows.items() if str(v).startswith("FAIL"))

    def test_a_full_set_passes(self):
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertEqual(rows["passed"], "1")
        self.assertEqual((rows["P_cap_s"], rows["n_30"], rows["saturation_8ch_main"]), ("100.1000", "2", "unsaturated"))
        self.assertEqual((rows["dry_run_runs"], rows["c_runs_twice_per_image"], rows["outcomes"]), ("12", "no", "none"))
        self.assertEqual(rows["dry_run_order"], "B8mr1 C8mr1 C8mr2 B8mr2 B8mr3 C8mr3 B2ar1 C2ar1 C2ar2 B2ar2 B2ar3 C2ar3")
        self.assertEqual((rows["frame_heap"], rows["yolov8s_sha256_fixed"]), (HEAP, V8S))
        self.assertEqual(rows["objects_compared"], "17")
        self.assertIn("m9_trial_yolov8n", rows["accuracy_tool_runs_with_a_model"])
        self.assertIn("m9_guard_yolov8n", rows["accuracy_tool_runs_with_a_model"])
        for key in ("unchanged_arms", "default_path", "m8_tables", "tests", "tests_in_the_evaluation_image", "model",
                    "arms_with_yolov8s", "frames", "pc_tools", "injection", "trial_yolov8n", "trial_yolov8s",
                    "trial2_yolov8n", "trial2_yolov8s", "guard_exercise", "no_evaluation_before_the_freeze",
                    "accuracy_tool_runs", "p_cap_s", "dry_run", "order", "one_build", "fixed_values"):
            self.assertEqual(rows[key], "pass", key)
        # before the amendment has put its values in tools/m9_fixed.py: the checks pass, and the freeze waits
        self.assertEqual(rows["fixed_values_unset"], "M9_MANIFEST_SHA256 M9_FRAME_HEAP M9_FRAME_DESCRIPTOR M9_C_TWICE "
                                                     "M9_DUMP_SHA256['yolov8n'] M9_DUMP_SHA256['yolov8s'] M9_P_CAP_S")
        self.assertEqual(rows["ready_for_the_freeze"], "0")
        self.assertEqual(rows["trial2_yolov8n_dump_images_differing"],
                         "b 0, c 0, r 0 of 50 (no pass or fail: §1's determinism count before the freeze)")
        self.assertEqual(rows["guard_exercise_images_through_the_guard_c"], "50 of 50")
        self.assertEqual(rows["pc_only_files_changed_since_the_records"], "none")
        # P_cap,s's runs as they are recorded: the loads from samples.csv, and nothing that is not there
        self.assertEqual(rows["p_cap_s_run_p_cap_s_3c_r1"], "100.1000 inferences per second, rknn_run 29.9 ms, post "
                         "1.7 ms, bind 0.07 ms, NPU load of cores 0 / 1 / 2 80.0 / 81.0 / 82.0 (mean 81.00) %")
        self.assertEqual(rows["p_cap_s_run_npu_raw_s_1c_r1"], "36.6000 inferences per second, rknn_run 29.9 ms, bind "
                         "0.07 ms, NPU load of cores 0 / 1 / 2 94.0 / 0.0 / 0.0 %")
        self.assertEqual(rows["npu_raw_s_1c_median"], "36.6000")
        self.assertFalse([k for k, v in rows.items() if "None" in str(v) and k not in ("M9_NO_MODEL", "M9_P_CAP_S")])

    def test_the_tests(self):
        rows, passed = self.run_checks(tests=lambda: (True, "900 passed, 23 skipped"))
        self.assertTrue(passed)
        self.assertEqual((rows["tests"], rows["tests_result"]), ("pass", "900 passed, 23 skipped"))
        rows, passed = self.run_checks(tests=lambda: (False, "1 failed"))
        self.assertFalse(passed)
        self.assertEqual(self.failed(rows), ["tests"])

    def test_a_suite_that_was_not_run_does_not_pass(self):
        # §8 step 3: "and the whole test suite passes"; §5: a test fails, and freeze-m9 waits
        rows, passed = self.run_checks(tests=None)
        self.assertFalse(passed)
        self.assertEqual(self.failed(rows), ["tests"])
        self.assertIn("was not run here (--run-tests)", rows["tests"])
        self.assertEqual((rows["passed"], rows["ready_for_the_freeze"]), ("0", "0"))

    def test_the_tests_in_the_evaluation_image(self):
        # the tests that need OpenCV or pycocotools are skipped elsewhere, and a suite with skips still passes
        for kw, what in (({"skipped": 3}, "test_m9_prep: 3 tests skipped in the evaluation image"),
                         ({"failures": 1}, "test_m9_prep: 20 tests, 1 failures, 0 errors"),
                         ({"exit_code": 1}, "exit code is '1', not 0"),
                         ({"missing": "test_m9_coco"}, "test_m9_coco: 0 tests"),
                         ({"commit": "d" * 40}, "that differ from the checkout's"),
                         # tools/eval/pc_run.py --allow-dirty: the commit is the checkout's, and the files were not
                         ({"status": "differs: M tests/test_m9_prep.py"},
                          "the PC's code was 'differs: M tests/test_m9_prep.py', not clean"),
                         ({"status": None}, "the PC's code was None, not clean")):
            self.r.image_tests(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["tests_in_the_evaluation_image"])
        self.r.image_tests()
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))  # M4's modules may skip; M9's may not
        self.assertIn("test_m4_prep: 20 run, 2 skipped", rows["tests_in_the_evaluation_image_result"])
        shutil.rmtree(self.r.check / "20261204T055000Z_m9_image_tests")
        with self.assertRaises(chk.Missing):
            self.run_checks()

    def test_a_missing_record(self):
        shutil.rmtree(self.r.check / "20261204T050000Z_m9_inject")
        with self.assertRaises(chk.Missing) as cm:
            self.run_checks()
        self.assertIn("m9_inject", str(cm.exception))

    def test_an_unchanged_arm_changed(self):
        for kw, what in (({"differing": "src/core/npu.cpp"}, "object of src/core/npu.cpp differs"),
                         ({"changed": "src/m4/map_rules.cpp "}, "sources on the list differ"),
                         ({"compiler": "/usr/bin/clang++"}, "compilers differ"),
                         ({"frames": 10}, "dump has 10 frames"),
                         ({"dump_differs": ("c", ".u8", "m9")}, "c: the input tensors differ")):
            self.r.unchanged(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed)
            self.assertIn(what, rows["unchanged_arms"])
        self.assertEqual(len(chk.UNCHANGED_SOURCES), 17)
        self.assertIn("src/m4/map_rules.cpp", chk.UNCHANGED_SOURCES)

    def test_the_default_path(self):
        self.r.default(queues={**QUEUES, "Q1": 16})
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("queues differ from M1's", rows["default_path"])

    def test_the_model(self):
        for kw, what in (({"lists_differing": 2}, "two implementations of M4 §2.3's rule differ"),
                         ({"valid": False}, "not a valid one of 21 images"),
                         ({"dims": ["1x64x80x80"] * 6}, "not the nine of YOLOv8n's export"),
                         ({"model": "6" * 64}, "not the fixed")):
            self.r.model_rgb(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["model"])
        self.r.model_rgb()
        (self.r.root / "models/yolov8s.sha256").write_text(f"{ONNX}  yolov8s.onnx\n{'7' * 64}  yolov8s_i8.rknn\n",
                                                           encoding="utf-8")
        self.assertIn("src/core/report.h fixes", self.run_checks()[0]["model"])
        (self.r.root / "models/yolov8s.sha256").write_text(f"{'1' * 64}  yolov8s.onnx\n{V8S}  yolov8s_i8.rknn\n",
                                                           encoding="utf-8")
        self.assertIn("not the one pinned", self.run_checks()[0]["model"])
        self.assertEqual(chk.YOLOV8_OUTPUT_DIMS, ["1x64x80x80", "1x80x80x80", "1x1x80x80", "1x64x40x40", "1x80x40x40",
                                                  "1x1x40x40", "1x64x20x20", "1x80x20x20", "1x1x20x20"])

    def test_a_run_of_an_arm_invalid_twice_is_an_outcome(self):
        self.r.arms(invalid=("C",))
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))  # §5: recorded in the amendment, and nothing changes
        self.assertIn("the 10 s run of C with YOLOv8s at 8 channels was invalid twice", rows["outcomes"])
        self.assertIn("02_m9_check_C_8ch_repeat", rows["m9_check_arms_invalid_attempts"])

    def test_the_frames(self):
        for kw, what in (({"passed": 0}, "did not pass on 5000 images"), ({"check_passed": 0}, "(a), (b) or the fill"),
                         ({"decoded": 4999}, "did not decode all 5000 PNGs")):
            self.r.frames(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed)
            self.assertIn(what, rows["frames"])
        self.r.frames()
        rows, passed = self.run_checks(same_pc_tools=lambda c: False)
        self.assertFalse(passed)
        self.assertEqual(self.failed(rows), ["pc_tools"])
        # a PC record from a tree that differed from its commit (pc_run.py --allow-dirty) is not one of the checks
        for kw, record in (({"status": "differs: M tools/m9_prep.py"}, "m9_frames.csv"),
                           ({"check_status": "differs: ?? tools/new.py"}, "m9_frames_check.csv")):
            self.r.frames(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertEqual(self.failed(rows), ["pc_tools"])
            self.assertIn(f"{record}: the PC's code was 'differs: ", rows["pc_tools"])
        self.r.frames()
        self.assertTrue(self.run_checks()[1])
        self.assertEqual(chk.pc_clean({"code_status": "clean"}, "x"), [])
        self.assertEqual(len(chk.pc_clean({}, "x")), 1)

    def test_the_injection(self):
        # §5: it fails for B: a defect
        self.r.inject(b_equal=9)
        self.assertIn("layout in the tool has a defect", self.run_checks()[0]["injection"])
        # (i): C differs while its two runs on the decoded frame are equal: a defect
        self.r.inject(c_equal=7)
        self.assertIn("(M9 §5 (i))", self.run_checks()[0]["injection"])
        # (ii): RGA3 not the same from run to run, and the injected path further than twice that: a defect
        self.r.inject(c_equal=4, c_self=3, mae_injected=0.05, mae_self=0.02)
        self.assertIn("(M9 §5 (ii))", self.run_checks()[0]["injection"])
        # the decoded frames must differ, and the check is on 10 frames with the decoder's descriptor
        self.r.inject(distinct=0)
        self.assertIn("do not all differ", self.run_checks()[0]["injection"])
        self.r.inject(frames=9)
        self.assertIn("not complete on 10 frames", self.run_checks()[0]["injection"])
        self.r.inject(descriptor=FRAME_DESCRIPTOR.replace("2088960", "2073600"))
        self.assertIn("descriptor is not the decoder's", self.run_checks()[0]["injection"])

    def test_the_fallback_for_c_is_an_outcome_and_c_then_runs_twice(self):
        # (ii) with the criterion met at the limit: the mean MAE exactly twice that between C's two runs
        self.assertEqual(chk.inject_verdict(
            {"frames": "10", "complete": "1", "decoded_tensors_all_differ": "1", "decoder_descriptor": "x",
             "b_equal_frames": "10", "c_equal_frames": "0", "c_two_runs_equal_frames": "0",
             "mean_mae_c_injected_vs_decoded": "0.030000", "mean_mae_c_two_runs": "0.015000"}, [{}] * 20)[2], True)
        with tempfile.TemporaryDirectory() as t:
            r = Records(t, c_twice=True)
            rows, passed = self.run_checks(r)
            self.assertTrue(passed, self.failed(rows))
            self.assertEqual(rows["c_runs_twice_per_image"], "yes")
            self.assertIn("each pass runs C twice on every image", rows["outcomes"])
            self.assertEqual(rows["guard_exercise_images_through_the_guard_c2"], "50 of 50")
            self.assertIn("c2 0", rows["trial2_yolov8n_dump_images_differing"])
            with mock.patch.object(ss, "M9_C_TWICE", False):  # the amendment's value against the injection's verdict
                rows, passed = self.run_checks(r)
                self.assertIn("M9_C_TWICE is False, and the checks' records give True", rows["fixed_values"])
            r.guard(c_twice=False)  # the exercise without C's second run
            self.assertIn("ran with c_twice 'no', and the passes' is yes", self.run_checks(r)[0]["guard_exercise"])
            r.guard(c_twice=True)
            r.trial("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:10:00Z", c_twice=False)  # a trial without c2
            rows, passed = self.run_checks(r)
            self.assertIn("the trial's arms are 'b c r', not 'b c r c2'", rows["trial_yolov8n"])

    def test_the_trial(self):
        for kw, what in (({"images": 49}, "not a valid pass over the first 50 frames"),
                         ({"valid": 0}, "not a valid pass over the first 50 frames"),
                         ({"heap": "cma"}, "heap or descriptor is not the injection check's"),
                         ({"kind": "m9"}, "is of run kind 'm9', not check"),
                         ({"guard_mae": "0"}, "the trial's guard limit is '0', not §4's 10")):
            self.r.trial("yolov8s", V8S, "2026-12-04T05:20:00Z", **kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["trial_yolov8s"])

    def test_the_trial_repeated_against_its_own_dump(self):
        for kw, what in (({"valid": 0}, "not a valid pass over the first 50 frames"),
                         ({"compared": "none"}, "the dump compared with is 'none'"),
                         ({"compared": "results/check/20261204T052000Z_m9_trial_yolov8s/dump"},
                          "not 20261204T051000Z_m9_trial_yolov8n's"),  # the other model's trial
                         ({"compare_sha": "9" * 64}, "compare_dump_sha256 is not the SHA-256 of the trial's dump.sha256"),
                         ({"compared_images": 49}, "arm b: 49 images compared, not 50"),
                         ({"guard_mae": "0"}, "its guard limit is '0'"),
                         ({"heap": "cma"}, "the second trial's heap or descriptor is not the injection check's")):
            self.r.trial2("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:30:00Z", **kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["trial2_yolov8n"])
        # how many images differ is §1's determinism count: reported, with no pass or fail
        self.r.trial2("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:30:00Z", differing=7)
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertIn("b 7, c 7, r 7 of 50", rows["trial2_yolov8n_dump_images_differing"])
        # it comes after its trial
        shutil.rmtree(self.r.check / "20261204T053000Z_m9_trial2_yolov8n")
        self.r.trial2("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:05:00Z")
        self.assertIn("it does not start after the trial", self.run_checks()[0]["trial2_yolov8n"])

    def test_the_guard_s_exercise(self):
        for kw, what in (({"guard_mae": "10"}, "guard limit is '10', not 0"),
                         ({"valid": 0}, "not a valid pass over the first 50 frames"),
                         ({"unlisted": (7,)}, "image 146, c: C's tensor differs from B's, and the guard says 'none'"),
                         ({"no_second": (3,)}, "image 142, c: C's tensor differs from B's, and the row lacks the second"),
                         ({"no_previous": (9,)}, "image 148, c: C's tensor differs from B's, and the row lacks"),
                         ({"equal": tuple(range(50))}, "no image's tensor differs from B's"),
                         ({"listed": 49}, "pass.csv lists 49 images, and tensors.tsv has 50"),
                         ({"images": 49}, "not a valid pass over the first 50 frames")):
            self.r.guard(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["guard_exercise"])
        # an image whose C tensor equals B's does not go through the guard, and need not
        self.r.guard(equal=(4, 5))
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertEqual(rows["guard_exercise_images_through_the_guard_c"], "48 of 50")
        shutil.rmtree(self.r.check / "20261204T054000Z_m9_guard_yolov8n")
        with self.assertRaises(chk.Missing):
            self.run_checks()

    def test_the_amendment_s_values_against_the_records(self):
        name = "20261204T060000Z_p_cap_s"
        good = {"M9_MANIFEST_SHA256": MANIFEST_SHA, "M9_FRAME_HEAP": HEAP, "M9_FRAME_DESCRIPTOR": FRAME_DESCRIPTOR,
                "M9_C_TWICE": False, "M9_DUMP_SHA256": dict(DUMP), "M9_P_CAP_S": (name, "100.1000")}
        with mock.patch.multiple(ss, **good):
            rows, passed = self.run_checks()
            self.assertTrue(passed, self.failed(rows))
            self.assertEqual((rows["fixed_values"], rows["fixed_values_unset"], rows["ready_for_the_freeze"]),
                             ("pass", "none", "1"))
        for key, value, what in (("M9_MANIFEST_SHA256", "0" * 64, "M9_MANIFEST_SHA256 is"),
                                 ("M9_FRAME_HEAP", "cma", "M9_FRAME_HEAP is 'cma'"),
                                 ("M9_FRAME_DESCRIPTOR", "another", "M9_FRAME_DESCRIPTOR is 'another'"),
                                 ("M9_C_TWICE", True, "M9_C_TWICE is True, and the checks' records give False"),
                                 ("M9_DUMP_SHA256", {**DUMP, "yolov8s": "0" * 64}, "M9_DUMP_SHA256['yolov8s'] is")):
            with mock.patch.multiple(ss, **{**good, key: value}):
                rows, passed = self.run_checks()
                self.assertFalse(passed, key)
                self.assertIn(what, rows["fixed_values"])
                self.assertEqual(rows["ready_for_the_freeze"], "0")
        with mock.patch.multiple(ss, **{**good, "M9_C_TWICE": None}):  # one still unset: the checks pass, no freeze
            rows, passed = self.run_checks()
            self.assertTrue(passed)
            self.assertEqual((rows["fixed_values_unset"], rows["ready_for_the_freeze"]), ("M9_C_TWICE", "0"))

    def test_no_evaluation_and_no_long_run_before_the_freeze(self):
        for model_sha in (V8S, "", None):  # a model's, and what a pass's header with the line emptied or removed gives
            header = {"start_time_utc": "2026-12-04T05:50:00Z", **({} if model_sha is None else {"model_sha256": model_sha})}
            self.r.write("check/20261204T055000Z_m9_eval_yolov8n/m9_eval.csv", csv_text(header, [("images", 50)]))
            rows, passed = self.run_checks()
            self.assertFalse(passed, model_sha)
            self.assertIn("20261204T055000Z_m9_eval_yolov8n/m9_eval.csv", rows["no_evaluation_before_the_freeze"])
        # a tool's check on synthetic detections says none, as tools/m9_coco.py writes it: allowed
        self.r.write("check/20261204T055000Z_m9_eval_yolov8n/m9_eval.csv",
                     csv_text({"start_time_utc": "2026-12-04T05:50:00Z", "model_sha256": "none"}, [("images", 50)]))
        self.assertTrue(self.run_checks()[1])
        self.r.trial("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:30:00Z", images=5000, name="m9_long")
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("ran 5000 images, more than the first 50", rows["accuracy_tool_runs"])

    def test_a_run_that_started_and_did_not_end_is_listed(self):
        # §8 step 3: "the amendment of step 4 lists every such run"; a run that crashed has no pass.csv
        started = csv_text(head("2026-12-04T05:45:00Z", model="yolov8s", model_sha256=V8S, images_planned=50),
                           [("started", 1), ("first_image", "000000000139"), ("images_planned", 50)])
        self.r.write("check/20261204T054500Z_m9_dev_crash/pass_started.csv", started)
        self.r.write("check/20261204T054600Z_not_a_run/notes.txt", "no pass here\n")
        self.r.write("check/20261118T000000Z_m4_pass/pass_started.csv", csv_text({"run_kind": "check"}, []))  # not M9's
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        runs = rows["accuracy_tool_runs_with_a_model"]
        self.assertIn("20261204T054500Z_m9_dev_crash (yolov8s, started and did not end, 50 images planned)", runs)
        self.assertIn("20261204T051000Z_m9_trial_yolov8n (yolov8n, 50 images, valid 1)", runs)
        self.assertNotIn("not_a_run", runs)
        self.assertNotIn("m4_pass", runs)
        self.assertEqual(runs.count("m9_dev_crash"), 1)
        # with a pass.csv too, it is a run that ended, listed once
        self.r.trial("yolov8s", V8S, "2026-12-04T05:45:00Z", name="m9_dev_crash", valid=0, images=30)
        runs = self.run_checks()[0]["accuracy_tool_runs_with_a_model"]
        self.assertIn("20261204T054500Z_m9_dev_crash (yolov8s, 30 images, valid 0)", runs)
        self.assertEqual(runs.count("m9_dev_crash"), 1)
        # one that planned more than the first 50 frames could not be a check
        self.r.write("check/20261204T054700Z_m9_dev_long/pass_started.csv",
                     csv_text(head("2026-12-04T05:47:00Z", model="yolov8n", images_planned=5000), [("started", 1)]))
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("20261204T054700Z_m9_dev_long planned 5000 images, more than the first 50",
                      rows["accuracy_tool_runs"])

    def test_the_heap_of_the_injected_frame(self):
        # §1: "the heap is system-uncached-dma32 ... unless §5 moves it", and §5's order when RGA refuses one
        self.assertEqual(chk.HEAPS, ("system-uncached-dma32", "system-dma32", "cma"))
        latest = self.r.check / "20261204T050000Z_m9_inject"

        def refused(name, heap, complete=0):
            self.r.write(f"check/{name}_m9_inject/inject.csv", csv_text(
                head(name[:4] + "-" + name[4:6] + "-" + name[6:11] + ":" + name[11:13] + ":" + name[13:16],
                     frame_heap=heap, frame_descriptor=FRAME_DESCRIPTOR),
                [("frames", 0), ("complete", complete), ("reason", "RGA refused the buffer")]))

        self.assertEqual(chk.heap_problems(self.r.check, latest, HEAP), [])
        self.assertIn("not one of §5's", chk.heap_problems(self.r.check, latest, "system")[0])
        self.assertEqual(len(chk.heap_problems(self.r.check, latest, "system-dma32")), 1)
        self.assertEqual(len(chk.heap_problems(self.r.check, latest, "cma")), 2)
        refused("20261204T045000Z", HEAP)
        self.assertEqual(chk.heap_problems(self.r.check, latest, "system-dma32"), [])
        problems = chk.heap_problems(self.r.check, latest, "cma")
        self.assertEqual(len(problems), 1)
        self.assertIn("no earlier m9_inject record shows that system-dma32 did not work", problems[0])
        refused("20261204T045500Z", "system-dma32")
        self.assertEqual(chk.heap_problems(self.r.check, latest, "cma"), [])
        # a record of the first heap that completed, or one made after the check, shows no refusal
        shutil.rmtree(self.r.check / "20261204T045000Z_m9_inject")
        refused("20261204T045000Z", HEAP, complete=1)
        self.assertEqual(len(chk.heap_problems(self.r.check, latest, "system-dma32")), 1)
        shutil.rmtree(self.r.check / "20261204T045000Z_m9_inject")
        shutil.rmtree(self.r.check / "20261204T045500Z_m9_inject")
        self.assertEqual(len(chk.heap_problems(self.r.check, latest, "system-dma32")), 1)
        # in the judge: the check made in another heap with nothing before it fails the injection
        self.r.inject()
        inject = latest / "inject.csv"
        inject.write_text(inject.read_text(encoding="utf-8").replace(f"frame_heap: {HEAP}", "frame_heap: system-dma32"),
                          encoding="utf-8")
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("injection", self.failed(rows))
        self.assertIn("no earlier m9_inject record shows that system-uncached-dma32 did not work", rows["injection"])
        refused("20261204T045000Z", HEAP)  # with the first heap's refusal on record, the injection item passes
        rows, passed = self.run_checks()
        self.assertEqual(rows["injection"], "pass")
        self.assertEqual(rows["frame_heap"], "system-dma32")

    def test_p_cap_s_runs_without_samples(self):
        name = "20261204T060000Z_p_cap_s"
        shutil.rmtree(self.r.calibration / name)
        self.r.p_cap(samples=False)
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertEqual(rows["p_cap_s_run_p_cap_s_3c_r1"], "100.1000 inferences per second, rknn_run 29.9 ms, post "
                                                            "1.7 ms, bind 0.07 ms, NPU load not sampled")
        # the raw rate is that of the runs on 1 core
        with open(self.r.calibration / name / "runs.tsv", "a", encoding="utf-8") as f:
            f.write("3\tnpu_raw\t2\ta76\t1\tnpu_raw_s_2c_r3\t0\t40000\t2026-12-04T06:14:00Z\t2026-12-04T06:14:30Z\n")
        (self.r.calibration / name / "npu_raw_s_2c_r3").mkdir()
        (self.r.calibration / name / "npu_raw_s_2c_r3/summary.csv").write_text(
            csv_text(head("2026-12-04T06:14:00Z", "calibration"), [("inferences_per_s", "70.0000")]), encoding="utf-8")
        self.assertEqual(self.run_checks()[0]["npu_raw_s_1c_median"], "36.6000")

    def test_p_cap_s(self):
        name = "20261204T060000Z_p_cap_s"
        shutil.rmtree(self.r.calibration / name)
        self.r.p_cap(values=(None, None, None))
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))  # §5: missing is an outcome
        self.assertEqual((rows["P_cap_s"], rows["n_30"], rows["saturation_8ch_main"], rows["dry_run_runs"]),
                         ("missing", "0", "saturation unknown", "6"))
        self.assertIn("P_cap,s is missing", rows["outcomes"])
        for kw, what in (({"model": "6" * 64}, "the session's model"), ({"tensors": "1" * 64}, "tensor set is not A7's")):
            shutil.rmtree(self.r.calibration / name)
            self.r.p_cap(**kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed)
            self.assertIn(what, rows["p_cap_s"])
        shutil.rmtree(self.r.calibration / name)
        self.r.p_cap(values=("45.0000", "45.1000", "44.9000"))
        rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertEqual((rows["n_30"], rows["saturation_8ch_main"], rows["dry_run_runs"]), ("1", "saturated", "12"))

    def test_the_amendment_s_constant_must_be_the_latest_session_s(self):
        name = "20261204T060000Z_p_cap_s"
        with mock.patch.object(ss, "M9_P_CAP_S", (name, "100.1000")):
            rows, passed = self.run_checks()
            self.assertTrue(passed, self.failed(rows))
        with mock.patch.object(ss, "M9_P_CAP_S", (name, "100.2")):
            rows, passed = self.run_checks()
            self.assertIn("M9_P_CAP_S gives P_cap,s as 100.2", rows["p_cap_s"])
        self.r.p_cap(values=("90.0000",) * 3, name="20261204T070000Z_p_cap_s")
        with mock.patch.object(ss, "M9_P_CAP_S", (name, "100.1000")):
            rows, passed = self.run_checks()
            self.assertIn("the latest session is 20261204T070000Z_p_cap_s", rows["p_cap_s"])
            self.assertEqual(rows["p_cap_s_sessions"], f"{name} 20261204T070000Z_p_cap_s")

    def test_the_order(self):
        self.r.trial("yolov8s", V8S, "2026-12-04T06:30:00Z")  # after P_cap,s, which comes last
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("p_cap_s do not start after", rows["order"])

    def test_one_build(self):
        rows, passed = self.run_checks(same_code=lambda c: False)
        self.assertFalse(passed)
        self.assertEqual(self.failed(rows), ["one_build"])
        self.assertEqual(rows["one_build_compares"],
                         "the board records' commit against this checkout's files in src, tools, tests, CMakeLists.txt, "
                         "apart from tools/m9_fixed.py and the files no board record runs (tools/m9_checks.py, "
                         "tools/m9_report.py, tools/m9_rules.py, tools/m9_coco.py, tools/m9_prep.py, "
                         "tools/m9_prep_check.py, tools/m9_model_check.py, tools/m9_image_tests.py, "
                         "tools/check_prereg_order.py, tools/eval, tests/*.py)")
        # the files of the PC's tools that changed since the records, for the amendment: listed, and no failure
        rows, passed = self.run_checks(pc_only=lambda c: ["tests/test_m9_checks.py", "tools/m9_checks.py"] if c == COMMIT
                                       else None)
        self.assertTrue(passed, self.failed(rows))
        self.assertEqual(rows["pc_only_files_changed_since_the_records"], "tests/test_m9_checks.py tools/m9_checks.py")
        self.assertEqual(self.run_checks(pc_only=lambda c: None)[0]["pc_only_files_changed_since_the_records"],
                         "git cannot say")
        d = self.r.check / "20261204T044000Z_m9_decode/decode.csv"
        d.write_text(d.read_text(encoding="utf-8").replace(COMMIT, "d" * 40), encoding="utf-8")
        rows, passed = self.run_checks()
        self.assertIn("more than one build", rows["one_build"])
        # the guard's exercise and the second trials are of the build too
        self.r.frames()
        for name in ("20261204T054000Z_m9_guard_yolov8n/pass.csv", "20261204T053000Z_m9_trial2_yolov8n/pass.csv"):
            f = self.r.check / name
            text = f.read_text(encoding="utf-8")
            f.write_text(text.replace(COMMIT, "d" * 40), encoding="utf-8")
            self.assertIn("more than one build", self.run_checks()[0]["one_build"])
            f.write_text(text, encoding="utf-8")

    def test_no_yolov8s_model(self):
        # §5: the conversion failed, and the amendment says so
        with tempfile.TemporaryDirectory() as t, mock.patch.object(ss, "M9_NO_MODEL", "the conversion failed"):
            r = Records(t, model=False)
            rows, passed = self.run_checks(r)
            self.assertTrue(passed, self.failed(rows))
            self.assertIn("no YOLOv8s model (M9 §5; M9_NO_MODEL: the conversion failed)", rows["outcomes"])
            self.assertEqual(rows["yolov8s_sha256_fixed"], "none")
            self.assertIn("not asked for", rows["model"])
            self.assertIn("not asked for", rows["trial_yolov8s"])
            self.assertIn("not asked for", rows["trial2_yolov8s"])
            self.assertIn("P_cap,s is missing (M9 §5)", rows["p_cap_s"])
            self.assertNotIn("dry_run", rows)
            self.assertEqual(rows["trial_yolov8n"], "pass")  # the YOLOv8n pass and M9-H2 are not affected
            self.assertEqual(rows["guard_exercise"], "pass")
            # YOLOv8s's values are not asked for, nor P_cap,s
            self.assertNotIn("yolov8s", rows["fixed_values_unset"])
            self.assertNotIn("M9_P_CAP_S", rows["fixed_values_unset"])

    def test_no_model_after_the_conversion(self):
        # §5: the runtime refuses the model, or its outputs are not the nine: the SHA-256 is fixed, and there is no
        # model. It is an outcome once the amendment says so, and a failure of the model's check before that.
        self.r.model_rgb(dims=["1x64x80x80"] * 6)
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("not the nine of YOLOv8n's export", rows["model"])
        for name in ("20261204T030000Z_m9_check_arms", "20261204T052000Z_m9_trial_yolov8s",
                     "20261204T053500Z_m9_trial2_yolov8s"):
            shutil.rmtree(self.r.check / name)  # none of these can be made without a model
        shutil.rmtree(self.r.calibration / "20261204T060000Z_p_cap_s")
        with mock.patch.object(ss, "M9_NO_MODEL", "its outputs are not the nine of YOLOv8n's export"):
            rows, passed = self.run_checks()
        self.assertTrue(passed, self.failed(rows))
        self.assertIn("M9_NO_MODEL: its outputs are not the nine of YOLOv8n's export", rows["outcomes"])
        self.assertEqual(rows["yolov8s_output_dims"], " ".join(["1x64x80x80"] * 6))  # what the check showed
        self.assertEqual(rows["yolov8s_sha256_fixed"], V8S)
        self.assertIn("not asked for", rows["trial_yolov8s"])

    def test_a_model_that_is_not_fixed_and_no_word_of_the_amendment(self):
        # an empty SHA-256 alone is "not yet": the conversion comes first, or M9_NO_MODEL with the reason
        with tempfile.TemporaryDirectory() as t:
            r = Records(t, model=False)
            rows, passed = self.run_checks(r)
            self.assertFalse(passed)
            self.assertEqual(self.failed(rows), ["model"])
            self.assertIn("does not say that there is no model", rows["model"])

    def test_a_record_that_does_not_name_prereg_m9(self):
        d = self.r.check / "20261204T050000Z_m9_inject/inject.csv"
        d.write_text(d.read_text(encoding="utf-8").replace(ss.PREREG_M9_COMMIT, "0" * 40), encoding="utf-8")
        rows, passed = self.run_checks()
        self.assertIn("does not name prereg-m9", rows["injection"])


@unittest.skipUnless(shutil.which("git"), "needs git")
class OneBuild(unittest.TestCase):
    """What "one build" compares (the module's docstring): the board records' commit against the checkout's files in
    the registered paths, apart from tools/m9_fixed.py, which holds only the amendment's values, and from the files
    that no board record runs (PC_ONLY); and that git is asked in the repository, whatever the working directory."""

    BOARD = ("src/core/a.cpp", "tools/stream_session.py", "tools/m9_calib.sh", "tools/m9_accuracy.cpp",
             "tools/m4_order.py", "tests/test_core.cpp", "CMakeLists.txt")
    PC = ("tools/m9_checks.py", "tools/m9_report.py", "tools/m9_rules.py", "tools/m9_coco.py", "tools/m9_prep.py",
          "tools/m9_prep_check.py", "tools/m9_model_check.py", "tools/m9_image_tests.py", "tools/check_prereg_order.py",
          "tools/eval/pc_run.py", "tools/eval/image_id.txt", "tests/test_x.py")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.elsewhere = Path(self.tmp.name) / "elsewhere"
        self.elsewhere.mkdir()
        for rel in (*self.BOARD, *self.PC, "tools/m9_fixed.py", "docs/a.md", "tests/data/fixture.py"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("x = 1\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.cwd = Path.cwd()

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout

    def same(self):
        """(one build, the tests' record, the frame tools' records, the PC's files that changed) for the records'
        commit, the same from the repository, from a directory inside it and from outside it."""
        answers = []
        for cwd in (self.root, self.root / "tools", self.elsewhere):
            os.chdir(cwd)
            answers.append((chk.code_same(self.commit, self.root), chk.pc_tests_same(self.commit, self.root),
                            chk.pc_tools_same(self.commit, self.root), chk.pc_only_changed(self.commit, self.root)))
        os.chdir(self.cwd)
        self.assertEqual(answers[1:], answers[:1] * 2)
        return answers[0]

    def change(self, rel):
        before = (self.root / rel).read_text(encoding="utf-8")
        (self.root / rel).write_text(before + "# changed\n", encoding="utf-8")
        return before

    def test_the_checkout_at_the_records_commit(self):
        self.assertEqual(self.same(), (True, True, True, []))

    def test_the_amendment_s_values_do_not_make_another_build(self):
        (self.root / "tools/m9_fixed.py").write_text('M9_P_CAP_S = ("20261204T060000Z_p_cap_s", "100.1")\n',
                                                     encoding="utf-8")
        (self.root / "docs/a.md").write_text("an amendment\n", encoding="utf-8")  # not a registered path
        self.assertEqual(self.same(), (True, True, True, []))  # as the files are now, committed or not
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-am", "the amendment")
        self.assertEqual(self.same(), (True, True, True, []))

    def test_a_change_to_what_the_board_runs_does(self):
        for rel in self.BOARD:
            before = self.change(rel)
            code, tests, _, pc = self.same()
            self.assertFalse(code, rel)
            self.assertEqual(tests, not rel.startswith(("tools", "tests")), rel)  # the tests' record: tools/ and tests/
            self.assertEqual(pc, [], rel)
            (self.root / rel).write_text(before, encoding="utf-8")
        self.assertEqual(self.same(), (True, True, True, []))
        # a file under tests/ that is not a Python test of that directory is not one of the PC's
        self.change("tests/data/fixture.py")
        self.assertFalse(self.same()[0])

    def test_a_change_to_a_pc_only_file_does_not(self):
        # §5: P_cap,s is measured once; §9: what a change affects is redone. A fix to the judge affects no board record
        for rel in self.PC:
            before = self.change(rel)
            code, tests, _, pc = self.same()
            self.assertTrue(code, rel)
            self.assertFalse(tests, rel)  # the tests in the evaluation image are run again from the new files
            self.assertEqual(pc, [rel], rel)
            (self.root / rel).write_text(before, encoding="utf-8")
        for rel in ("tools/m9_checks.py", "tests/test_x.py"):
            self.change(rel)
        self.assertEqual(self.same(), (True, False, True, ["tests/test_x.py", "tools/m9_checks.py"]))
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-am", "a fix to the judge")
        self.assertEqual(self.same(), (True, False, True, ["tests/test_x.py", "tools/m9_checks.py"]))  # committed or not
        self.change("tools/m9_prep.py")  # a frame tool: its PC records are of other tools once it is committed
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-am", "a frame tool")
        self.assertEqual(self.same()[:3], (True, False, False))

    def test_an_untracked_file_among_the_code(self):
        (self.root / "tools/new_tool.py").write_text("pass\n", encoding="utf-8")
        self.assertEqual(self.same(), (False, False, True, []))
        (self.root / "tools/new_tool.py").unlink()
        (self.root / "tests/test_new.py").write_text("pass\n", encoding="utf-8")  # a new Python test: the PC's
        self.assertEqual(self.same(), (True, False, True, ["tests/test_new.py"]))
        (self.root / "tests/test_new.py").unlink()
        (self.root / "tools/eval/new.py").write_text("pass\n", encoding="utf-8")
        self.assertEqual(self.same(), (True, False, True, ["tools/eval/new.py"]))

    def test_not_a_full_commit(self):
        for commit in (self.commit[:12], self.commit + "-dirty", "", None):
            self.assertFalse(chk.code_same(commit, self.root))
            self.assertFalse(chk.pc_tests_same(commit, self.root))
            self.assertFalse(chk.pc_tools_same(commit, self.root))
            self.assertIsNone(chk.pc_only_changed(commit, self.root))
        self.assertFalse(chk.code_same("0" * 40, self.root))  # a commit the repository does not have
        self.assertIsNone(chk.pc_only_changed("0" * 40, self.root))
        self.assertFalse(chk.code_same(self.commit, self.elsewhere))  # not a repository

    def test_the_pathspecs(self):
        self.assertEqual(chk.pathspecs(("src", "CMakeLists.txt"), ("tools/m9_fixed.py", "tools/eval", "tests/*.py")),
                         [":(top)src", ":(top)CMakeLists.txt", ":(top,exclude)tools/m9_fixed.py",
                          ":(top,exclude)tools/eval", ":(top,exclude,glob)tests/*.py"])


class PcOnly(unittest.TestCase):
    """PC_ONLY (the module's docstring, "one build"): the files that no board record runs. Nothing the board runs for
    M9 imports or calls one of them: the session tool with every module it imports, the scripts of the checks, and
    CMakeLists.txt with the sources of its targets."""

    def listed(self, rel):
        """Whether a path from the repository's top is one of PC_ONLY's."""
        rel = rel.replace("\\", "/").lstrip("./")
        for entry in chk.PC_ONLY:
            if "*" in entry:
                if re.fullmatch(re.escape(entry).replace(r"\*", "[^/]*"), rel):
                    return True
            elif rel == entry or rel.startswith(entry + "/"):
                return True
        return False

    def session_modules(self):
        """tools/stream_session.py and every module of tools/ it imports, directly or not, as paths."""
        seen, pending = {}, ["stream_session"]
        while pending:
            name = pending.pop()
            path = ROOT / "tools" / f"{name}.py"
            if name in seen or not path.exists():
                continue
            seen[name] = path
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    pending += [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    pending.append(node.module.split(".")[0])
        return seen

    def test_the_list(self):
        self.assertEqual(chk.PC_ONLY, ("tools/m9_checks.py", "tools/m9_report.py", "tools/m9_rules.py",
                                       "tools/m9_coco.py", "tools/m9_prep.py", "tools/m9_prep_check.py",
                                       "tools/m9_model_check.py", "tools/m9_image_tests.py",
                                       "tools/check_prereg_order.py", "tools/eval", "tests/*.py"))
        for entry in chk.PC_ONLY:  # each names something that is there
            self.assertTrue(list(ROOT.glob(entry)), entry)
        for rel in ("tools/m9_checks.py", "tools/eval/pc_run.py", "tools/eval/image_id.txt", "tests/test_m9.py"):
            self.assertTrue(self.listed(rel), rel)
        for rel in ("tools/stream_session.py", "tools/m9_fixed.py", "tools/m9_calib.sh", "tools/m9_unchanged.sh",
                    "tools/m9_accuracy.cpp", "tools/m4_order.py", "tools/evaluate.py", "tests/test_core.cpp",
                    "tests/data/x.py", "src/core/report.h", "CMakeLists.txt"):
            self.assertFalse(self.listed(rel), rel)

    def test_the_session_tool_imports_none_of_them(self):
        modules = self.session_modules()
        self.assertIn("m9_fixed", modules)  # the walk follows the imports
        self.assertIn("m4_order", modules)
        for name, path in modules.items():
            self.assertFalse(self.listed(path.relative_to(ROOT).as_posix()), name)

    def test_the_session_tool_calls_none_of_them(self):
        # a call is a path in the code: a string that is one, alone or as an argument. Docstrings and messages name
        # the PC's tools ("tools/m9_checks.py judges them"); those are sentences, with spaces
        files = [e.rsplit("/", 1)[-1] for e in chk.PC_ONLY if e.endswith(".py") and "*" not in e]
        names = files + [f[:-3] for f in files] + ["tools/eval", "pc_run"]  # as a file, as a module, the directory
        for name, path in self.session_modules().items():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and not re.search(r"\s", node.value):
                    value = node.value
                    self.assertFalse(self.listed(value), (name, value))
                    self.assertFalse(value.startswith("tests/") and value.endswith(".py"), (name, value))
                    self.assertFalse([n for n in names if n in value], (name, value))

    def test_the_checks_scripts_call_none_of_them(self):
        # the lines that run something: comments, and the lines that only print, are left out
        names = [e.rsplit("/", 1)[-1][:-3] for e in chk.PC_ONLY if e.endswith(".py") and "*" not in e]
        names += ["tools/eval", "pc_run", "tests/"]
        for script in ("tools/m9_calib.sh", "tools/m9_unchanged.sh", "tools/collect_env.sh", "tools/set_perf_mode.sh"):
            ran = 0
            for line in (ROOT / script).read_text(encoding="utf-8").splitlines():
                code = re.sub(r"(^|\s)#.*", "", line).strip()
                if not code or re.match(r"(echo|printf|fail)\b", code):
                    continue
                ran += 1
                self.assertFalse([n for n in names if n in code], (script, line))
            self.assertGreater(ran, 5, script)
        # and they do run the session tool, which the first test covers
        self.assertIn("python3 tools/stream_session.py", (ROOT / "tools/m9_calib.sh").read_text(encoding="utf-8"))

    def test_cmake_builds_none_of_them(self):
        text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        sources = re.findall(r"[\w./-]+\.(?:cpp|cc|c|h|hpp|py|sh|txt|cmake)\b",
                             "\n".join(re.sub(r"#.*", "", line) for line in text.splitlines()))
        self.assertIn("tests/test_core.cpp", sources)  # the one file of tests/ that the board builds
        self.assertIn("tools/m9_accuracy.cpp", sources)
        for rel in sources:
            self.assertFalse(self.listed(rel), rel)
            self.assertFalse(rel.endswith(".py"), rel)  # no Python among the build's inputs


class DryRun(unittest.TestCase):
    def test_the_schedule_is_m9_s(self):
        rows = []
        self.assertEqual(chk.dry_run_problems(Fraction(100), rows), [])
        self.assertEqual(chk.dry_run_problems("missing", []), [])
        with mock.patch.object(ss, "M9_ORDER", {1: ("B", "C"), 2: ("B", "C"), 3: ("B", "C")}):
            self.assertIn("the schedule is not §4's", chk.dry_run_problems(Fraction(100), [])[0])
        with mock.patch.object(ss, "M9_MODEL", "models/yolov8n_i8.rknn"), \
                mock.patch.dict(ss.SWEEP_OPTIONS, {"m9_s": ["--model", "models/yolov8n_i8.rknn"]}):
            self.assertEqual(chk.dry_run_problems(Fraction(100), []), [])  # the tool's own constant, consistently
        with mock.patch.dict(ss.SWEEP_OPTIONS, {"m9_s": []}):
            self.assertIn("has the options", chk.dry_run_problems(Fraction(100), [])[0])
        self.assertEqual(chk.SCHEDULE, (("B", 1), ("C", 1), ("C", 2), ("B", 2), ("B", 3), ("C", 3)))


class M8Tables(unittest.TestCase):
    @unittest.skipUnless((ROOT / "results/m8").is_dir() and (ROOT / "docs/report/M8_tables.md").exists(),
                         "needs M8's committed records")
    def test_m8_s_tables_are_reproduced_byte_for_byte(self):
        self.assertEqual(chk.m8_tables_problems(ROOT), [])

    def test_a_table_that_differs(self):
        with mock.patch.object(chk.m8r, "report", lambda *a: "another table\n"), \
                mock.patch.object(chk.m8r, "m8_sessions", lambda root: {}), \
                mock.patch.object(chk.m8r, "read_pc_reads", lambda path: []):
            self.assertEqual(chk.m8_tables_problems(ROOT),
                             ["tools/m8_report.py does not give docs/report/M8_tables.md"])


if __name__ == "__main__":
    unittest.main()
