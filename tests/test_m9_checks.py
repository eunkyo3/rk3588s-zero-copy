#!/usr/bin/env python3
"""Tests for tools/m9_checks.py (prereg/M9.md §8 step 3, §5): the checks before freeze-m9 judged from their
records: a full set that passes; what is a defect (an unchanged arm changed, the two implementations of the rule
differing, the frames' checks, the injection failing for B, or for C with C equal to itself, an evaluation against
labels before the freeze) and what is an outcome (no YOLOv8s model, a run of an arm invalid twice, P_cap,s missing,
an RGA3 that is not the same from run to run); the order, the one build, and the dry run. Fixtures are written to a
temporary directory.

Usage: python3 tests/test_m9_checks.py
"""
import json
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import m9_checks as chk  # noqa: E402
import stream_session as ss  # noqa: E402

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

    def frames(self, passed=1, check_passed=1, decoded=5000):
        global MANIFEST_SHA
        d = "check/20261204T040000Z_m9_frames"
        manifest = self.write(f"{d}/manifest.tsv", "# start_time_utc: 2026-12-04T04:00:00Z\nimage_id\n139\n")
        MANIFEST_SHA = ss.file_sha256(manifest)
        pc = {"start_time_utc": "2026-12-04T04:00:00Z", "run_kind": "check", "prereg_m9_commit": ss.PREREG_M9_COMMIT,
              "code_commit": PC_COMMIT}
        self.write(f"{d}/m9_frames.csv", csv_text(pc, [("manifest_images", 5000), ("png_bytes_total", 5 * 10**9),
                                                       ("manifest_sha256", MANIFEST_SHA),
                                                       ("manifest_rows_sha256", "r" * 64), ("problems", "none"),
                                                       ("passed", passed)]))
        self.write("check/20261204T043000Z_m9_frames_check/m9_frames_check.csv", csv_text(
            {**pc, "start_time_utc": "2026-12-04T04:30:00Z", "manifest_sha256": MANIFEST_SHA},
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
              name=None):
        d = f"check/{start.replace('-', '').replace(':', '')}_{name or 'm9_trial_' + model}"
        arms = arms or ("b c r c2" if c_twice else "b c r")
        self.write(f"{d}/pass.csv", csv_text(
            head(start, kind, model=model, model_sha256=sha, images_planned=images, manifest_sha256=MANIFEST_SHA,
                 arms=arms, frame_heap=heap, frame_descriptor=FRAME_DESCRIPTOR, c_twice="yes" if c_twice else "no"),
            [("images", images), ("dumped_images", min(images, 50)),
             *((f"reference_checks_{a}", 1) for a in arms.split()), ("images_above_guard_list", "none"),
             ("sha256_dump_sha256", "d" * 64), ("valid", valid), ("reason", "none")]))

    def p_cap(self, values=("100.1000", "99.9000", "100.5000"), model=V8S, name="20261204T060000Z_p_cap_s",
              tensors=chk.TENSORS_SHA256):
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
                if v is not None:
                    (d / run).mkdir()
                    (d / run / "summary.csv").write_text(csv_text(
                        head(f"2026-12-04T06:1{rep}:00Z", "calibration"),
                        [("inferences_per_s", v), ("run_ms_mean", "29.9"), ("post_ms_mean", "1.7"),
                         ("bind_ms_mean", "0.07"), ("npu_load_mean", "80.00")]), encoding="utf-8")
        (d / "runs.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Records(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_checks(self, records=None, tests=None, same_code=lambda c: c == COMMIT,
                   same_pc_tools=lambda c: c == PC_COMMIT):
        r = records or self.r
        with mock.patch.object(chk, "m8_tables_problems", lambda repo: []):
            rows, passed = chk.check(r.results, repo=r.root, m1_default=r.m1, same_code=same_code,
                                     same_pc_tools=same_pc_tools, tests=tests)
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
        self.assertIn("not run here", rows["tests"])
        for key in ("unchanged_arms", "default_path", "m8_tables", "model", "arms_with_yolov8s", "frames", "pc_tools",
                    "injection", "trial_yolov8n", "trial_yolov8s", "no_evaluation_before_the_freeze",
                    "accuracy_tool_runs", "p_cap_s", "dry_run", "order", "one_build"):
            self.assertEqual(rows[key], "pass", key)

    def test_the_tests(self):
        rows, passed = self.run_checks(tests=lambda: (True, "900 passed, 23 skipped"))
        self.assertTrue(passed)
        self.assertEqual((rows["tests"], rows["tests_result"]), ("pass", "900 passed, 23 skipped"))
        rows, passed = self.run_checks(tests=lambda: (False, "1 failed"))
        self.assertFalse(passed)
        self.assertEqual(self.failed(rows), ["tests"])

    def test_a_missing_record(self):
        import shutil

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
            r.trial("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:10:00Z", c_twice=False)  # a trial without c2
            rows, passed = self.run_checks(r)
            self.assertIn("the trial's arms are 'b c r', not 'b c r c2'", rows["trial_yolov8n"])

    def test_the_trial(self):
        for kw, what in (({"images": 49}, "not a valid pass over the first 50 frames"),
                         ({"valid": 0}, "not a valid pass over the first 50 frames"),
                         ({"heap": "cma"}, "heap or descriptor is not the injection check's"),
                         ({"kind": "m9"}, "is of run kind 'm9', not check")):
            self.r.trial("yolov8s", V8S, "2026-12-04T05:20:00Z", **kw)
            rows, passed = self.run_checks()
            self.assertFalse(passed, kw)
            self.assertIn(what, rows["trial_yolov8s"])

    def test_no_evaluation_and_no_long_run_before_the_freeze(self):
        self.r.write("check/20261204T055000Z_m9_eval_yolov8n/m9_eval.csv",
                     csv_text({"start_time_utc": "2026-12-04T05:50:00Z", "model_sha256": V8S}, [("images", 50)]))
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("20261204T055000Z_m9_eval_yolov8n/m9_eval.csv", rows["no_evaluation_before_the_freeze"])
        # a tool's check on synthetic detections names no model: allowed
        self.r.write("check/20261204T055000Z_m9_eval_yolov8n/m9_eval.csv",
                     csv_text({"start_time_utc": "2026-12-04T05:50:00Z", "model_sha256": ""}, [("images", 50)]))
        self.assertTrue(self.run_checks()[1])
        self.r.trial("yolov8n", ss.YOLOV8N_SHA256, "2026-12-04T05:30:00Z", images=5000, name="m9_long")
        rows, passed = self.run_checks()
        self.assertFalse(passed)
        self.assertIn("ran 5000 images, more than the first 50", rows["accuracy_tool_runs"])

    def test_p_cap_s(self):
        import shutil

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
        d = self.r.check / "20261204T044000Z_m9_decode/decode.csv"
        d.write_text(d.read_text(encoding="utf-8").replace(COMMIT, "d" * 40), encoding="utf-8")
        rows, passed = self.run_checks()
        self.assertIn("more than one build", rows["one_build"])

    def test_no_yolov8s_model(self):
        with tempfile.TemporaryDirectory() as t:
            r = Records(t, model=False)
            rows, passed = self.run_checks(r)
            self.assertTrue(passed, self.failed(rows))
            self.assertIn("no YOLOv8s model", rows["outcomes"])
            self.assertEqual(rows["yolov8s_sha256_fixed"], "none")
            self.assertIn("not asked for", rows["model"])
            self.assertIn("not asked for", rows["trial_yolov8s"])
            self.assertIn("P_cap,s is missing (M9 §5)", rows["p_cap_s"])
            self.assertNotIn("dry_run", rows)
            self.assertEqual(rows["trial_yolov8n"], "pass")  # the YOLOv8n pass and M9-H2 are not affected

    def test_a_record_that_does_not_name_prereg_m9(self):
        d = self.r.check / "20261204T050000Z_m9_inject/inject.csv"
        d.write_text(d.read_text(encoding="utf-8").replace(ss.PREREG_M9_COMMIT, "0" * 40), encoding="utf-8")
        rows, passed = self.run_checks()
        self.assertIn("does not name prereg-m9", rows["injection"])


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
