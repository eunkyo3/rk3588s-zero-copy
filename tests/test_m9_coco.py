#!/usr/bin/env python3
"""Tests for tools/m9_coco.py (prereg/M9.md §1 "To COCO", §2, §3): the mapping of a box from the model's input to the
original image, the folds, M9-H2's verdicts with thresholds met exactly and with C run twice, what may be evaluated
before and after freeze-m9, and the bootstrap's re-accumulation against a literal transcription of COCOeval's
accumulate() on synthetic records. The tests that evaluate need pycocotools and run in the evaluation image;
elsewhere they are skipped.

Usage: python3 tests/test_m9_coco.py
  In the evaluation image:
  MSYS_NO_PATHCONV=1 python tools/eval/pc_run.py --kind check --name m9_coco_tests -- tests/test_m9_coco.py
"""
import io
import json
import sys
import tempfile
import types
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "tools"))
import m4_coco as mc  # noqa: E402
import m4_prep as mp  # noqa: E402
import m9_coco as m9c  # noqa: E402
import m9_prep as m9p  # noqa: E402
import m9_report as m9r  # noqa: E402
import m9_rules  # noqa: E402
import stream_session as ss  # noqa: E402

try:
    import pycocotools  # noqa: F401
except ImportError:
    pycocotools = None

PC = {"start_time_utc": "2026-12-07T00:00:00Z", "run_kind": "check", "prereg_v1_commit": "p" * 40,
      "freeze_m1_commit": "f" * 40, "prereg_m4_commit": "8" * 40, "freeze_m4_commit": "4" * 40,
      "prereg_m9_commit": "9" * 40, "freeze_m9_commit": "none", "amendment": "A20", "code_commit": "c" * 40,
      "code_status": "clean", "eval_image": "rk3588s-zero-copy/m4-eval:1", "eval_image_id": "sha256:" + "e" * 64}
F9 = "f9" * 20  # freeze-m9's commit, as docs/notes/env.md would have it
# what the amendment of §8 step 4 fixes (tools/m9_fixed.py), for the tests of what may be evaluated
FIXED = {"M9_MANIFEST_SHA256": "a" * 64, "M9_FRAME_HEAP": "system-uncached-dma32", "M9_FRAME_DESCRIPTOR": "a frame",
         "M9_C_TWICE": False, "M9_DUMP_SHA256": {"yolov8n": "d" * 64, "yolov8s": "e" * 64}}


def manifest_of(sizes):
    """{image id: manifest row} for images of sizes {id: (w, h)}, as tools/m9_prep.py writes them."""
    out = {}
    for image_id, (w, h) in sorted(sizes.items()):
        r, ws, hs, left, top = m9p.geometry(w, h)
        out[image_id] = dict(zip(m9p.MANIFEST_COLUMNS, map(str, [image_id, f"{image_id:012d}.jpg", w, h,
                                                                 m9p.r_text(r), ws, hs, left, top, "0" * 64, "1" * 64])))
    return out


def to_model(box, w, h):
    """An original image's box [x1, y1, x2, y2] in the model's input, by §1's steps forward: scaled by r, placed at
    (left, top) in the frame, scaled by 1/3 into the band, which starts at row 140."""
    r, _, _, left, top = m9p.geometry(w, h)
    x1, y1, x2, y2 = box
    return [(x1 * r + left) / 3, (y1 * r + top) / 3 + 140, (x2 * r + left) / 3, (y2 * r + top) / 3 + 140]


class Mapping(unittest.TestCase):
    def test_a_box_goes_back_where_it_came_from(self):
        sizes = {139: (640, 426), 285: (586, 640), 632: (640, 483), 724: (375, 500), 776: (428, 640)}
        manifest = manifest_of(sizes)
        dets, want = [], []
        for image_id, (w, h) in sizes.items():
            box = [w * 0.1, h * 0.2, w * 0.6, h * 0.9]
            dets.append([str(image_id), "0", "3", "0.5"] + [repr(v) for v in to_model(box, w, h)])
            want.append(box)
        out = json.loads(m9c.to_coco(dets, manifest, list(range(1, 91))))
        for d, box in zip(out, want):
            x, y, bw, bh = d["bbox"]
            np.testing.assert_allclose([x, y, x + bw, y + bh], box, rtol=0, atol=1e-3)
            self.assertEqual((d["category_id"], d["score"]), (4, 0.5))

    def test_the_steps_as_written(self):
        # 640 × 480: r 2.25, the image at left 240, top 0 of the frame; the band at rows 140 to 499
        manifest = manifest_of({1: (640, 480)})
        det = [["1", "0", "0", "0.9", "80", "140", "560", "500"]]  # the whole image, in the model's input
        box = json.loads(m9c.to_coco(det, manifest, [7]))[0]["bbox"]
        self.assertEqual(box, [0.0, 0.0, 640.0, 480.0])
        det = [["1", "0", "0", "0.9", "100", "200", "300", "320"]]
        box = json.loads(m9c.to_coco(det, manifest, [7]))[0]["bbox"]
        # x: (100 × 3 − 240) / 2.25 = 26.667; y: ((200 − 140) × 3 − 0) / 2.25 = 80; x2 = 293.333; y2 = 240
        np.testing.assert_allclose(box, [26.6666667, 80.0, 266.666667, 160.0], rtol=1e-7)

    def test_clipping_and_the_fill(self):
        manifest = manifest_of({1: (640, 480)})
        det = [["1", "0", "0", "0.9", "0", "0", "640", "640"]]  # into the fill and the border on every side
        self.assertEqual(json.loads(m9c.to_coco(det, manifest, [7]))[0]["bbox"], [0.0, 0.0, 640.0, 480.0])
        det = [["1", "0", "0", "0.9", "0", "0", "40", "100"]]  # wholly left of the image and above the band
        self.assertEqual(json.loads(m9c.to_coco(det, manifest, [7]))[0]["bbox"], [0.0, 0.0, 0.0, 0.0])

    def test_r_is_read_as_the_manifest_writes_it(self):
        manifest = manifest_of({1: (427, 640)})
        self.assertEqual(manifest[1]["r"], "1.6875")
        manifest[1]["r"] = "2.0"  # the mapping reads the manifest, and does not compute r again
        det = [["1", "0", "0", "0.9", "200", "140", "300", "340"]]
        left = int(manifest[1]["left"])
        box = json.loads(m9c.to_coco(det, manifest, [7]))[0]["bbox"]
        np.testing.assert_allclose(box[0], (600 - left) / 2.0)

    def test_values_out_of_range(self):
        manifest = manifest_of({1: (640, 480)})
        for det in (["1", "0", "80", "0.9", "1", "1", "2", "2"], ["1", "0", "-1", "0.9", "1", "1", "2", "2"],
                    ["1", "0", "0", "nan", "1", "1", "2", "2"], ["1", "0", "0", "0.9", "inf", "1", "2", "2"]):
            with self.assertRaises(m9c.InputError):
                m9c.to_coco([det], manifest, list(range(80)))

    def test_the_manifest_s_columns(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "manifest.tsv"
            rows = manifest_of({139: (640, 426), 285: (586, 640)})
            mc.write_table(path, {"start_time_utc": "x"}, m9p.MANIFEST_COLUMNS,
                           [[r[k] for k in m9p.MANIFEST_COLUMNS] for r in rows.values()])
            self.assertEqual(m9c.read_manifest(path), rows)
            mc.write_table(path, {}, mp.MANIFEST_COLUMNS, [])  # M4's manifest is another one
            with self.assertRaises(m9c.InputError):
                m9c.read_manifest(path)

    def test_the_manifest_is_by_image_id_ascending(self):
        # §1 step 5; the folds and the bootstrap go by the manifest's order, COCOeval by the ids'
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "manifest.tsv"
            rows = list(manifest_of({139: (640, 426), 285: (586, 640), 632: (640, 483)}).values())
            for order in ([rows[1], rows[0], rows[2]], [rows[0], rows[0], rows[1]]):  # out of order; one twice
                mc.write_table(path, {}, m9p.MANIFEST_COLUMNS, [[r[k] for k in m9p.MANIFEST_COLUMNS] for r in order])
                with self.assertRaises(m9c.InputError) as cm:
                    m9c.read_manifest(path)
                self.assertIn("not by image id ascending, each once", str(cm.exception))


class Folds(unittest.TestCase):
    def test_by_the_index_in_the_manifest(self):
        ids = list(range(1000, 1023))
        folds = m9c.folds(ids)
        self.assertEqual(folds[0], [1000, 1005, 1010, 1015, 1020])
        self.assertEqual(folds[4], [1004, 1009, 1014, 1019])
        self.assertEqual(sorted(sum(folds, [])), ids)
        self.assertEqual([len(f) for f in m9c.folds(list(range(5000)))], [1000] * 5)
        self.assertEqual([n for n, _ in m9c.subsets(ids)], ["all", "fold0", "fold1", "fold2", "fold3", "fold4"])


class Verdicts(unittest.TestCase):
    OK = [0.0] * 5

    def test_the_margin_met_exactly(self):
        self.assertEqual(m9c.h2_verdicts(-0.5, -0.5, [-1.0] * 5), ("adopted", "adopted"))  # A17's reading
        self.assertEqual(m9c.h2_verdicts(-0.5000001, 0.0, self.OK), ("rejected", "rejected"))
        self.assertEqual(m9c.h2_verdicts(0.3, 0.1, self.OK), ("adopted", "adopted"))  # one-sided: no guard above
        self.assertEqual(m9c.h2_verdicts(5.0, 5.0, [5.0] * 5), ("adopted", "adopted"))

    def test_the_two_conditions_beyond_the_margin(self):
        self.assertEqual(m9c.h2_verdicts(-0.2, -0.5000001, self.OK), ("adopted", "indeterminate"))
        self.assertEqual(m9c.h2_verdicts(-0.2, 0.0, [0.0, 0.0, -1.0000001, 0.0, 0.0]), ("adopted", "indeterminate"))
        self.assertEqual(m9c.h2_verdicts(-0.2, 0.0, [0.0, 0.0, -1.0, 0.0, 0.0]), ("adopted", "adopted"))
        self.assertEqual(m9c.h2_verdicts(-0.6, -2.0, [-3.0] * 5), ("rejected", "rejected"))

    def test_c_run_twice(self):
        good, bad = (0.0, 0.0, self.OK), (-0.6, 0.0, self.OK)
        self.assertEqual(m9c.h2_verdicts(0.0, 0.0, self.OK, good), ("adopted", "adopted"))
        self.assertEqual(m9c.h2_verdicts(0.0, 0.0, self.OK, bad), ("adopted", "indeterminate"))
        self.assertEqual(m9c.h2_verdicts(0.0, 0.0, self.OK, (0.0, -0.6, self.OK)), ("adopted", "indeterminate"))
        self.assertEqual(m9c.h2_verdicts(0.0, 0.0, self.OK, (0.0, 0.0, [-1.1] + [0.0] * 4)), ("adopted", "indeterminate"))
        # the spec-literal verdict is D's; the practical rejection needs both D and D₂ below the margin
        self.assertEqual(m9c.h2_verdicts(-0.6, 0.0, self.OK, bad), ("rejected", "rejected"))
        self.assertEqual(m9c.h2_verdicts(-0.6, 0.0, self.OK, good), ("rejected", "indeterminate"))

    def test_a_difference_in_points_is_exact(self):
        # §2: "each AP ... × 100, unrounded". In floating point the two orders of the arithmetic give two values on
        # either side of the margin for the doubles nearest 0.3 and 0.305; the exact difference of the two has one
        self.assertEqual(((0.3 - 0.305) * 100, 0.3 * 100 - 0.305 * 100), (-0.5000000000000004, -0.5))
        d = m9_rules.points(0.3, 0.305)
        self.assertEqual(d, float((Fraction(0.3) - Fraction(0.305)) * 100))
        self.assertLess(Fraction(0.3) - Fraction(0.305), Fraction(-1, 200))  # exactly: below −0.5 points
        self.assertLess(d, -0.5)
        self.assertEqual(m9c.h2_verdicts(d, 0.0, self.OK), ("rejected", "rejected"))
        self.assertEqual(m9_rules.points(0.25, 0.255), float((Fraction(0.25) - Fraction(0.255)) * 100))
        self.assertEqual(m9_rules.points(0.5, 0.25), 25.0)  # exact values stay exact
        self.assertEqual(m9_rules.points(0.2, 0.2), 0.0)
        self.assertEqual(m9_rules.points(np.float64(0.3), np.float64(0.305)), d)  # COCOeval's values are numpy's
        for x, y in ((0.3712345678901234, 0.3698765432109876), (0.1, 0.3), (1.0, 0.0), (0.0, 1.0)):
            got = m9_rules.points(x, y)
            self.assertEqual(got, float((Fraction(x) - Fraction(y)) * 100), (x, y))
            self.assertAlmostEqual(got, (x - y) * 100, places=12)

    def test_the_rule_has_one_home(self):
        # tools/m9_rules.py: the evaluation's name for it is that function, and the report calls it
        self.assertIs(m9c.h2_verdicts, m9_rules.h2_verdicts)
        self.assertIs(m9r.m9_rules, m9_rules)

    def test_the_rule_as_section_2_writes_it(self):
        """§2, written out here from the text: rejected if D < −0.5 and, if C ran twice, D₂ < −0.5; adopted if D ≥
        −0.5, the pipeline's difference ≥ −0.5 and every fold ≥ −1.0, and the same three for C's second run;
        indeterminate otherwise."""
        rng = np.random.default_rng(3)
        for _ in range(3000):
            d, pipeline = (float(x) for x in rng.choice([-1.2, -0.6, -0.5, -0.4, 0.0, 0.7], 2))
            folds = [float(x) for x in rng.choice([-1.5, -1.0, -0.9, 0.0, 0.4], 5)]
            second = None if rng.random() < 0.5 else (float(rng.choice([-0.6, -0.5, 0.0])),
                                                      float(rng.choice([-0.6, 0.0])),
                                                      [float(x) for x in rng.choice([-1.1, -1.0, 0.0], 5)])
            runs = [(d, pipeline, folds)] + ([second] if second else [])
            if all(x < -0.5 for x, _, _ in runs):
                want = "rejected"
            elif all(x >= -0.5 and y >= -0.5 and min(z) >= -1.0 for x, y, z in runs):
                want = "adopted"
            else:
                want = "indeterminate"
            self.assertEqual(m9c.h2_verdicts(d, pipeline, folds, second),
                             ("adopted" if d >= -0.5 else "rejected", want), (d, pipeline, folds, second))
            unmet = m9_rules.h2_unmet(d, pipeline, folds)
            self.assertEqual(not unmet, d >= -0.5 and pipeline >= -0.5 and min(folds) >= -1.0)


class WhatMayRun(unittest.TestCase):
    """§8 step 3: no detection from an M9 frame is evaluated against labels before freeze-m9."""

    def setUp(self):
        self.manifest = {i: {} for i in range(1, m9c.IMAGES + 1)}
        self.ids = list(self.manifest)
        self.sha = ("a" * 64, "b" * 64)
        self.record = {"valid": "1", "sha256_c_map_detections_tsv": "a" * 64, "sha256_c_map_images_tsv": "b" * 64}
        self.head = {"model_sha256": ss.YOLOV8N_SHA256, "run_kind": "m9", "record": "20261207T000000Z_m9_pass_yolov8n",
                     "freeze_m9_commit": F9, "manifest_sha256": "a" * 64, "frame_heap": "system-uncached-dma32",
                     "frame_descriptor": "a frame", "c_twice": "no", "compare_dump_sha256": "d" * 64,
                     "code_commit": "b" * 40}
        self.fixed = mock.patch.multiple(ss, **FIXED)
        self.fixed.start()
        self.freeze = mock.patch.object(m9c, "registered_freeze_m9", lambda repo=None: F9)
        self.freeze.start()
        self.code_asked = []  # the pass's code is the frozen code (stream_session.m9_pass_code_problem), unless a test
        self.code = mock.patch.object(ss, "m9_pass_code_problem",  # gives another answer
                                      lambda header, root=None, git=None: self.code_asked.append((header, root)))
        self.code.start()

    def tearDown(self):
        self.code.stop()
        self.freeze.stop()
        self.fixed.stop()

    def run_it(self, pc_kind="m9", head=None, ids=None, record=None, sha=None, arm="c", rule="map", pc=None):
        m9c.what_may_run({"run_kind": pc_kind, "freeze_m9_commit": F9, **(pc or {})},
                         self.head if head is None else head, arm, rule,
                         self.ids if ids is None else ids, self.manifest, self.ids,
                         self.record if record is None else record, self.sha if sha is None else sha)

    def refused(self, what, **kw):
        with self.assertRaises(m9c.InputError) as cm:
            self.run_it(**kw)
        self.assertIn(what, str(cm.exception))

    def test_a_valid_pass_in_a_run_of_kind_m9(self):
        self.run_it()

    def test_the_freeze_commit_of_the_run_and_of_the_pass(self):
        # a pass made before the freeze with some 40-hex commit, or a run whose pc.json is not pc_run's after it
        self.refused("are not both freeze-m9's commit", head={**self.head, "freeze_m9_commit": "0" * 40})
        self.refused("are not both freeze-m9's commit", pc={"freeze_m9_commit": "none"})
        with mock.patch.object(m9c, "registered_freeze_m9", lambda repo=None: None):  # before freeze-m9 has its row
            self.refused("are not both freeze-m9's commit")

    def test_env_md_s_row(self):
        with tempfile.TemporaryDirectory() as t:
            self.freeze.stop()
            try:
                env = Path(t) / ss.ENV_MD
                env.parent.mkdir(parents=True)
                env.write_text("## Registration\n\n| Stage | Commit | created_at |\n|---|---|---|\n", encoding="utf-8")
                self.assertIsNone(m9c.registered_freeze_m9(t))
                env.write_text("## Registration\n\n| Stage | Commit | created_at |\n|---|---|---|\n"
                               f"| `freeze-m9` | `{F9}` | 2026-12-05T00:00:00Z |\n", encoding="utf-8")
                self.assertEqual(m9c.registered_freeze_m9(t), F9)
                with self.assertRaises(m9c.InputError):
                    m9c.registered_freeze_m9(Path(t) / "gone")
            finally:
                self.freeze.start()

    def test_the_pass_is_the_one_the_amendment_fixed(self):
        # §5: a value that differs from the fixed one is a defect, and the pass is not evaluated
        for field, value in (("model_sha256", "5" * 64), ("manifest_sha256", "b" * 64), ("frame_heap", "cma"),
                             ("frame_descriptor", "another"), ("c_twice", "yes"), ("compare_dump_sha256", "none")):
            self.refused(f"its {field} is {value!r}", head={**self.head, field: value})
        self.refused("is not named <UTC>_m9_pass_<model>", head={**self.head, "record": "20261207T000000Z_m9_pass"})
        # YOLOv8n's pass under YOLOv8s's name: the model is the one in the record's name
        with mock.patch.object(ss, "m9_model_sha256", lambda root=None: "5" * 64):
            self.refused("its model_sha256 is", head={**self.head, "record": "20261207T000000Z_m9_pass_yolov8s"})

    def test_the_pass_s_code_is_the_frozen_code(self):
        # §8 step 2, §9: a pass built from other code than freeze-m9's is not evaluated, whatever commit it was given
        self.run_it()
        self.assertEqual(self.code_asked, [(self.head, m9c.REPO)])  # asked of the pass's header, in the repository
        problem = "its code (bbbb) differs from freeze-m9's (f9f9) in src, tools, tests, CMakeLists.txt"
        with mock.patch.object(ss, "m9_pass_code_problem", lambda header, root=None, git=None: problem):
            self.refused("is not a pass of the frozen code (M9 §8 step 2, §9): " + problem)
        self.code.stop()  # the function itself: a commit that is not one, and env.md without freeze-m9's row
        try:
            self.refused("not a full commit", head={**self.head, "code_commit": "b" * 12})
            self.refused("not a full commit", head={**self.head, "code_commit": "b" * 40 + "-dirty"})
            self.refused("not a full commit", head={k: v for k, v in self.head.items() if k != "code_commit"})
            with tempfile.TemporaryDirectory() as t:
                (Path(t) / "src/core").mkdir(parents=True)
                (Path(t) / "src/core/report.h").write_text('constexpr const char* kYolov8sSha256 = "";\n',
                                                           encoding="utf-8")
                env = Path(t) / ss.ENV_MD
                env.parent.mkdir(parents=True)
                env.write_text("## Registration\n\n| Stage | Commit | created_at |\n|---|---|---|\n", encoding="utf-8")
                with self.assertRaises(m9c.InputError) as cm:
                    m9c.what_may_run({"run_kind": "m9", "freeze_m9_commit": F9}, self.head, "c", "map", self.ids,
                                     self.manifest, self.ids, self.record, self.sha, repo=t)
                self.assertIn("has no row for freeze-m9", str(cm.exception))
        finally:
            self.code.start()

    def test_a_superseded_pass_is_not_evaluated(self):
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", (self.head["record"],)):
            self.refused("is superseded")
        with mock.patch.object(ss, "M9_PASS_SUPERSEDED", ("20261206T000000Z_m9_pass_yolov8n",)):  # another record
            self.run_it()

    def test_no_pass_before_the_values_are_fixed(self):
        with mock.patch.object(ss, "M9_FRAME_HEAP", None):
            self.refused("not fixed yet in tools/m9_fixed.py (the amendment of M9 §8 step 4)")
        with mock.patch.object(ss, "M9_DUMP_SHA256", {"yolov8n": None, "yolov8s": None}):
            self.refused("compare_dump_sha256; no pass is evaluated before they are")
        self.run_it()  # with every value fixed again, the pass may be evaluated

    def test_the_repository_s_values_are_not_fixed_before_the_amendment(self):
        # this repository, before freeze-m9: nothing of kind m9 can be evaluated
        import m9_fixed

        if m9_fixed.M9_MANIFEST_SHA256 is None:
            self.fixed.stop()
            try:
                self.refused("not fixed yet")
            finally:
                self.fixed.start()

    def test_a_header_without_a_model_sha256_line_is_refused_in_every_kind(self):
        # the board's tool always writes one: a file without it could be a pass's with the line removed
        head = {k: v for k, v in self.head.items() if k != "model_sha256"}
        for pc_kind in ("check", "m9"):
            for run_kind in ("check", "m9"):
                self.refused("has no model_sha256 line", pc_kind=pc_kind, head={**head, "run_kind": run_kind},
                             ids=self.ids[:3], record={})
        for value in ("", "5" * 63, "NONE", "none "):
            self.refused("neither a SHA-256 nor none", pc_kind="check", head={"run_kind": "check", "model_sha256": value})

    def test_a_model_s_detections_are_not_evaluated_in_a_check(self):
        for pc_kind, head in (("check", self.head), ("m9", {**self.head, "run_kind": "check"})):
            with self.assertRaises(m9c.InputError) as cm:
                self.run_it(pc_kind, head)
            self.assertIn("after freeze-m9", str(cm.exception))

    def test_only_a_valid_pass_with_its_recorded_files_over_every_image(self):
        for kw, what in (({"record": {**self.record, "valid": "0"}}, "does not say valid,1"),
                         ({"record": {}}, "does not say valid,1"),
                         ({"sha": ("a" * 64, "c" * 64)}, "not the files whose SHA-256"),
                         ({"arm": "r"}, "not the files whose SHA-256"),  # another arm's keys
                         ({"rule": "pipeline"}, "not the files whose SHA-256"),
                         ({"ids": self.ids[:50]}, "5000 images")):
            with self.assertRaises(m9c.InputError) as cm:
                self.run_it(**kw)
            self.assertIn(what, str(cm.exception))

    def test_synthetic_detections_only_in_a_check(self):
        synthetic = {"run_kind": "check", "model_sha256": m9c.SYNTHETIC}
        self.assertEqual(m9c.SYNTHETIC, "none")
        self.run_it("check", synthetic, ids=self.ids[:3], record={})
        with self.assertRaises(m9c.InputError):
            self.run_it("m9", synthetic, record={})

    def test_the_pass_s_record(self):
        self.assertEqual(m9c.pass_record({"run_kind": "m9", "record": "../../etc"}), {})
        self.assertEqual(m9c.pass_record({"run_kind": "m4", "record": "x"}), {})
        self.assertEqual(m9c.pass_record({"run_kind": "m9", "record": "no_such_record"}), {})


# ---------------------------------------------------------------- the bootstrap

T, R = 10, 101
REC_THRS = np.linspace(.0, 1.00, int(np.round((1.00 - .0) / .01)) + 1, endpoint=True)  # pycocotools' Params.recThrs


def synthetic(n_img, n_cat, rng, ties=True):
    """evalImgs-like records, per category and image, as COCOeval.evaluateImg writes them at area "all": None, or
    {"dtScores", "dtMatches" [T x D], "dtIgnore" [T x D], "gtIgnore"}. Scores are drawn from a few values, so that
    they tie across images as INT8 scores do."""
    cats = []
    for _ in range(n_cat):
        images = []
        for _ in range(n_img):
            if rng.random() < 0.25:
                images.append(None)
                continue
            d, g = int(rng.integers(0, 7)), int(rng.integers(0, 4))
            scores = sorted((rng.choice([0.9, 0.75, 0.5, 0.25, 0.1], d) if ties else rng.random(d)).tolist(),
                            reverse=True)
            matches = np.zeros((T, d))
            for t in range(T):  # a detection matches less often at a higher IoU threshold
                matches[t] = np.where(rng.random(d) < 0.8 - 0.06 * t, rng.integers(1, 99, d), 0) if g else 0
            ignore = rng.random((T, d)) < 0.1
            images.append({"dtScores": scores, "dtMatches": matches, "dtIgnore": ignore,
                           "gtIgnore": (rng.random(g) < 0.2).astype(int)})
        cats.append(images)
    return cats


def fake_eval(records, n_img):
    """An object with what cat_records reads of a COCOeval after evaluate(): params and evalImgs, the latter laid
    out as pycocotools lays it out, category by category, area range by area range, image by image."""
    n_area = 4
    eval_imgs = []
    for images in records:
        for a in range(n_area):
            eval_imgs += images if a == 0 else [None] * n_img
    params = types.SimpleNamespace(imgIds=list(range(1, n_img + 1)), areaRng=[[0, 1e10]] * n_area,
                                   catIds=list(range(len(records))), maxDets=[1, 10, 100],
                                   iouThrs=np.linspace(.5, 0.95, T), recThrs=REC_THRS)
    return types.SimpleNamespace(params=params, evalImgs=eval_imgs)


def accumulate_as_written(records, idx):
    """AP over the images drawn, by COCOeval.accumulate()'s own steps, written out from pycocotools 2.0.11 with its
    Python loops (the envelope from the last detection down, and the fill of q that stops at the first IndexError),
    and summarize()'s mean over the precisions above -1."""
    max_det = 100
    precision = -np.ones((T, R, len(records)))
    for k, images in enumerate(records):
        E = [images[i] for i in idx]
        E = [e for e in E if e is not None]
        if len(E) == 0:
            continue
        dt_scores = np.concatenate([e["dtScores"][0:max_det] for e in E])
        inds = np.argsort(-dt_scores, kind="mergesort")
        dtm = np.concatenate([e["dtMatches"][:, 0:max_det] for e in E], axis=1)[:, inds]
        dt_ig = np.concatenate([e["dtIgnore"][:, 0:max_det] for e in E], axis=1)[:, inds]
        gt_ig = np.concatenate([e["gtIgnore"] for e in E])
        npig = np.count_nonzero(gt_ig == 0)
        if npig == 0:
            continue
        tps = np.logical_and(dtm, np.logical_not(dt_ig))
        fps = np.logical_and(np.logical_not(dtm), np.logical_not(dt_ig))
        tp_sum = np.cumsum(tps, axis=1).astype(dtype=float)
        fp_sum = np.cumsum(fps, axis=1).astype(dtype=float)
        for t, (tp, fp) in enumerate(zip(tp_sum, fp_sum)):
            tp, fp = np.array(tp), np.array(fp)
            nd = len(tp)
            rc = tp / npig
            pr = tp / (fp + tp + np.spacing(1))
            q = np.zeros((R,))
            pr, q = pr.tolist(), q.tolist()
            for i in range(nd - 1, 0, -1):
                if pr[i] > pr[i - 1]:
                    pr[i - 1] = pr[i]
            found = np.searchsorted(rc, REC_THRS, side="left")
            try:
                for ri, pi in enumerate(found):
                    q[ri] = pr[pi]
            except IndexError:
                pass
            precision[t, :, k] = np.array(q)
    s = precision[precision > -1]
    return float(np.mean(s)) if len(s) else -1.0


class Resample(unittest.TestCase):
    def test_positions(self):
        starts, lengths = np.array([0, 3, 3, 5]), np.array([3, 0, 2, 4])
        self.assertEqual(m9c.positions(starts, lengths, np.array([2, 0, 2, 1, 3])).tolist(),
                         [3, 4, 0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(m9c.positions(starts, lengths, np.array([1, 1])).tolist(), [])

    def test_the_images_own_order_and_resamples_give_accumulate_s_values_bit_for_bit(self):
        rng = np.random.default_rng(20261202)
        for n_img, n_cat, ties in ((40, 6, True), (60, 3, False), (25, 8, True)):
            records = synthetic(n_img, n_cat, rng, ties)
            cats = m9c.cat_records(fake_eval(records, n_img))
            own = np.arange(n_img)
            self.assertEqual(m9c.resample_ap(cats, own, REC_THRS), accumulate_as_written(records, own))
            for _ in range(40):
                idx = rng.integers(0, n_img, n_img)
                self.assertEqual(m9c.resample_ap(cats, idx, REC_THRS), accumulate_as_written(records, idx))

    def test_an_image_drawn_twice_counts_twice(self):
        rng = np.random.default_rng(5)
        records = synthetic(30, 4, rng)
        cats = m9c.cat_records(fake_eval(records, 30))
        once, twice = np.arange(30), np.concatenate([np.arange(30), np.arange(30)])
        self.assertNotEqual(m9c.resample_ap(cats, np.array([0] * 30), REC_THRS), m9c.resample_ap(cats, once, REC_THRS))
        self.assertEqual(m9c.resample_ap(cats, twice, REC_THRS), accumulate_as_written(records, twice))

    def test_no_ground_truth_at_all(self):
        records = [[None, {"dtScores": [0.5], "dtMatches": np.zeros((T, 1)), "dtIgnore": np.zeros((T, 1), bool),
                           "gtIgnore": np.array([], int)}]]
        cats = m9c.cat_records(fake_eval(records, 2))
        self.assertEqual(m9c.resample_ap(cats, np.array([0, 1]), REC_THRS), -1.0)
        self.assertEqual(accumulate_as_written(records, [0, 1]), -1.0)

    def test_the_bootstrap_s_draws_and_its_identity_check(self):
        rng = np.random.default_rng(11)
        rec_b, rec_c = synthetic(50, 5, rng), synthetic(50, 5, rng)
        cats_b, cats_c = m9c.cat_records(fake_eval(rec_b, 50)), m9c.cat_records(fake_eval(rec_c, 50))
        own = np.arange(50)
        aps = (accumulate_as_written(rec_b, own), accumulate_as_written(rec_c, own))
        ok, values = m9c.bootstrap(aps, cats_b, cats_c, REC_THRS, 50, resamples=20)
        self.assertTrue(ok)
        draws = np.random.default_rng(m9c.SEED)  # §3: one integers(0, n, n) per resample, in order
        for v in values:
            idx = draws.integers(0, 50, 50)
            self.assertEqual(v, m9_rules.points(accumulate_as_written(rec_c, idx), accumulate_as_written(rec_b, idx)))
        # without the identity this way of computing is not §3's, and it makes no value
        self.assertEqual(m9c.bootstrap((aps[0] + 1e-9, aps[1]), cats_b, cats_c, REC_THRS, 50, resamples=3), (False, []))
        self.assertEqual((m9c.SEED, m9c.RESAMPLES), (20261202, 2000))


# ---------------------------------------------------------------- with pycocotools

def write_pass(d, manifest, arms, rows_sha, rng, n_dets=8, kind="check", model=None):
    """Synthetic detections of a pass's arms and rules under d, in the model's input coordinates."""
    for arm in arms:
        for rule in m9c.RULES:
            header = {"run_kind": kind, "arm": arm, "manifest_rows_sha256": rows_sha,
                      "model_sha256": model or m9c.SYNTHETIC}
            dets, images = [], []
            for image_id, m in manifest.items():
                w, h = int(m["w"]), int(m["h"])
                for rank in range(n_dets):
                    x, y = rng.random() * w * 0.6, rng.random() * h * 0.6
                    box = to_model([x, y, x + w * 0.3, y + h * 0.3], w, h)
                    dets.append([image_id, rank, int(rng.integers(0, 3)), mc.mr.g9(float(rng.choice([0.9, 0.6, 0.3]))),
                                 *(mc.mr.g9(v) for v in box)])
                images.append([image_id, n_dets, n_dets, 0])
            (d / arm / rule).mkdir(parents=True)
            mc.write_table(d / arm / rule / "detections.tsv", header, mc.DET_COLUMNS, dets)
            mc.write_table(d / arm / rule / "images.tsv", header, mc.IMAGE_COLUMNS, images)


def write_annotations(path, manifest, rng):
    images, annotations = [], []
    for image_id, m in manifest.items():
        w, h = int(m["w"]), int(m["h"])
        images.append({"id": image_id, "file_name": m["file_name"], "width": w, "height": h})
        for _ in range(4):
            x, y = rng.random() * w * 0.6, rng.random() * h * 0.6
            annotations.append({"id": len(annotations) + 1, "image_id": image_id, "category_id": int(rng.integers(1, 4)),
                                "bbox": [x, y, w * 0.3, h * 0.3], "area": w * 0.3 * h * 0.3, "iscrowd": 0})
    data = {"images": images, "annotations": annotations, "categories": [{"id": k} for k in (1, 2, 3)]}
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(mp.ANNOTATIONS, json.dumps(data))
    return data


@unittest.skipIf(pycocotools is None, "needs pycocotools: run in the evaluation image")
class WithCOCOeval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        rng = np.random.default_rng(9)
        self.manifest = manifest_of({i: (640, 480 - 2 * (i % 7)) for i in range(1, 41)})
        self.manifest_path = t / "manifest.tsv"
        mc.write_table(self.manifest_path, {}, m9p.MANIFEST_COLUMNS,
                       [[r[k] for k in m9p.MANIFEST_COLUMNS] for r in self.manifest.values()])
        self.rows_sha = mp.rows_sha256(self.manifest_path.read_text(encoding="utf-8"))
        self.annotations = t / "annotations_trainval2017.zip"
        self.data = write_annotations(self.annotations, self.manifest, rng)
        self.pass_dir = t / "pass"
        write_pass(self.pass_dir, self.manifest, ("b", "c", "r"), self.rows_sha, rng)
        self.record = t / "record"
        self.record.mkdir()
        (self.record / "pc.json").write_text(json.dumps(PC), encoding="utf-8")
        self.sha = t / "coco.sha256"
        self.sha.write_text(f"{mp.file_sha256(self.annotations)}  annotations_trainval2017.zip\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def main(self, *more):
        with mock.patch.object(m9c, "COCO_SHA256", self.sha), mock.patch.object(m9c, "IMAGES", 40), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            code = m9c.main(["--pass-dir", str(self.pass_dir), "--manifest", str(self.manifest_path),
                             "--annotations", str(self.annotations), "--record", str(self.record), *more])
        return code, err.getvalue()

    def test_the_evaluation(self):
        code, err = self.main()
        self.assertEqual(code, 0, err)
        rows = dict(l.split(",", 1) for l in (self.record / "m9_eval.csv").read_text(encoding="utf-8").splitlines()
                    if not l.startswith("#"))
        self.assertEqual((rows["images"], rows["arms"]), ("40", "b c r"))
        for arm in ("b", "c", "r"):
            for rule in m9c.RULES:
                for subset in ("all", "fold0", "fold4"):
                    self.assertTrue(0.0 <= float(rows[f"{arm}_{rule}_{subset}_ap"]) <= 1.0)
        d = float(rows["diff_c_map_all_ap"])  # exactly from the two unrounded APs, as the nearest double
        self.assertEqual(d, m9_rules.points(float(rows["c_map_all_ap"]), float(rows["b_map_all_ap"])))
        self.assertEqual(Fraction(d), Fraction(float((Fraction(float(rows["c_map_all_ap"]))
                                                      - Fraction(float(rows["b_map_all_ap"]))) * 100)))
        self.assertIn("diff_r_pipeline_fold3_ar100", rows)
        self.assertNotIn("diff_b_map_all_ap", rows)

    def test_a_fold_is_the_evaluation_of_its_images(self):
        gt = mc.load_gt(self.annotations)
        ids = list(self.manifest)
        text = m9c.to_coco(mc.read_table(self.pass_dir / "b/map/detections.tsv", mc.DET_COLUMNS)[1], self.manifest,
                           sorted(gt.getCatIds()))
        results = Path(self.tmp.name) / "r.json"
        results.write_text(text, encoding="utf-8")
        named = m9c.subsets(ids)
        stats = mc.evaluate(gt, results, [s for _, s in named])
        self.assertEqual(len(stats), 6)
        self.assertNotEqual(stats[0][0], stats[1][0])

    def test_the_bootstrap_is_coco_eval_s_own_arithmetic(self):
        from contextlib import redirect_stdout as quiet

        from pycocotools.coco import COCO
        from pycocotools.cocoeval import COCOeval

        gt = mc.load_gt(self.annotations)
        ids = list(self.manifest)
        cats, aps, results = {}, {}, {}
        for arm in ("b", "c"):
            text = m9c.to_coco(mc.read_table(self.pass_dir / arm / "map/detections.tsv", mc.DET_COLUMNS)[1],
                               self.manifest, sorted(gt.getCatIds()))
            results[arm] = Path(self.tmp.name) / f"{arm}.json"
            results[arm].write_text(text, encoding="utf-8")
            aps[arm], cats[arm], rec = m9c.evaluated_records(gt, results[arm], ids)
            self.assertEqual(m9c.resample_ap(cats[arm], np.arange(len(ids)), rec), aps[arm])  # the identity check
        # a resample built literally, as §3 writes it: the k-th draw becomes image id k + 1, with its labels and the
        # detections copied under that id, the annotation ids renumbered in the same order
        rng = np.random.default_rng(m9c.SEED)
        for _ in range(5):
            idx = rng.integers(0, len(ids), len(ids))
            images, annotations = [], []
            by_image = {}
            for ann in self.data["annotations"]:
                by_image.setdefault(ann["image_id"], []).append(ann)
            for k, i in enumerate(idx):
                src = self.data["images"][i]
                images.append({**src, "id": k + 1})
                annotations += [{**ann, "image_id": k + 1, "id": len(annotations) + n + 1}
                                for n, ann in enumerate(by_image.get(src["id"], []))]
            literal = COCO()
            literal.dataset = {"images": images, "annotations": annotations, "categories": self.data["categories"]}
            with quiet(io.StringIO()):
                literal.createIndex()
            for arm in ("b", "c"):
                dets = json.loads(results[arm].read_text(encoding="utf-8"))
                by_id = {}
                for det in dets:
                    by_id.setdefault(det["image_id"], []).append(det)
                copied = [{**det, "image_id": k + 1} for k, i in enumerate(idx) for det in by_id.get(ids[i], [])]
                with quiet(io.StringIO()):
                    e = COCOeval(literal, literal.loadRes(copied), "bbox")
                    e.evaluate()
                    e.accumulate()
                    e.summarize()
                self.assertEqual(m9c.resample_ap(cats[arm], idx, rec), float(e.stats[0]), arm)

    def test_the_tool_s_bootstrap(self):
        with mock.patch.object(m9c, "RESAMPLES", 10):
            code, err = self.main("--bootstrap")
        self.assertEqual(code, 0, err)
        rows = dict(l.split(",", 1) for l in (self.record / "m9_bootstrap.csv").read_text(encoding="utf-8").splitlines()
                    if not l.startswith("#"))
        self.assertEqual((rows["identity_check"], rows["seed"]), ("1", "20261202"))
        self.assertEqual(float(rows["d"]), m9_rules.points(float(rows["ap_c"]), float(rows["ap_b"])))
        self.assertLessEqual(float(rows["d_interval_low"]), float(rows["d_interval_high"]))
        values = [l for l in (self.record / "m9_bootstrap_values.tsv").read_text(encoding="utf-8").splitlines()
                  if l[:1].isdigit()]
        self.assertEqual(len(values), 10)

    def test_a_bootstrap_whose_shortcut_does_not_reproduce_coco_eval_is_a_defect(self):
        # §3 defines the interval by the literal procedure; §5's "cannot be computed" is the tool failing
        with mock.patch.object(m9c, "RESAMPLES", 3), mock.patch.object(m9c, "bootstrap", lambda *a, **k: (False, [])):
            code, err = self.main("--bootstrap")
        self.assertEqual(code, 2)
        self.assertIn("defect: the shortcut does not reproduce COCOeval", err)
        self.assertFalse((self.record / "m9_bootstrap.csv").exists())
        self.assertFalse((self.record / "m9_bootstrap_values.tsv").exists())

    def test_detections_without_a_model_sha256_line_are_refused(self):
        for arm in ("b", "c", "r"):
            for rule in m9c.RULES:
                f = self.pass_dir / arm / rule / "detections.tsv"
                f.write_text("".join(line for line in f.read_text(encoding="utf-8").splitlines(keepends=True)
                                     if not line.startswith("# model_sha256:")), encoding="utf-8")
        code, err = self.main()
        self.assertEqual(code, 2)
        self.assertIn("has no model_sha256 line", err)
        self.assertFalse((self.record / "m9_eval.csv").exists())

    def test_a_model_s_detections_are_refused_in_a_check(self):
        import shutil

        shutil.rmtree(self.pass_dir)
        write_pass(self.pass_dir, self.manifest, ("b", "c", "r"), self.rows_sha, np.random.default_rng(1),
                   kind="check", model="5" * 64)
        code, err = self.main()
        self.assertEqual(code, 2)
        self.assertIn("after freeze-m9", err)
        self.assertFalse((self.record / "m9_eval.csv").exists())


if __name__ == "__main__":
    unittest.main()
