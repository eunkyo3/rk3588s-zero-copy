#!/usr/bin/env python3
"""Tests for tools/m9_prep.py and tools/m9_prep_check.py (prereg/M9.md §1, §8 step 3 "The frames"): the scaling and
placement, the integer NV12 conversion against exact rational arithmetic, the ranges, the fill, the second
implementation and the per-pixel loop, and the manifest's checks. The tests that decode or write images need OpenCV
and run in the evaluation image; elsewhere they are skipped.

Usage: python3 tests/test_m9_prep.py
  In the evaluation image, with a record (pc.json and the log):
  MSYS_NO_PATHCONV=1 python tools/eval/pc_run.py --kind check --name m9_prep_tests -- tests/test_m9_prep.py
"""
import hashlib
import io
import json
import math
import random
import re
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "tools"))
import m9_prep as p  # noqa: E402
import m9_prep_check as c  # noqa: E402

try:
    import cv2
except ImportError:
    cv2 = None

PC = {"start_time_utc": "2026-12-03T00:00:00Z", "run_kind": "check", "prereg_v1_commit": "p" * 40,
      "freeze_m1_commit": "f" * 40, "prereg_m4_commit": "8" * 40, "freeze_m4_commit": "4" * 40,
      "prereg_m9_commit": "9" * 40, "freeze_m9_commit": "none", "amendment": "A19", "code_commit": "c" * 40,
      "code_status": "clean", "eval_image": "rk3588s-zero-copy/m4-eval:1", "eval_image_id": "sha256:" + "e" * 64,
      "host": {"cpu_model": "a CPU", "ntp_offset_s": "+0.1000", "ntp_samples": "3 answered, 0 did not",
               "w32tm_status": "ok"},
      "container_clock_offset_s": "+0.0012"}


def half_up(x):
    return math.floor(x + Fraction(1, 2))


def exact_pixel(r, g, b):
    """§1 step 4's Y of one pixel, in exact rational arithmetic, rounded once, half up."""
    return half_up(16 + (Fraction(65481, 1000) * r + Fraction(128553, 1000) * g + Fraction(24966, 1000) * b) / 255)


def exact_block(pixels):
    """§1 step 4's (Cb, Cr) of one 2 x 2 block: the unrounded values averaged, then rounded once, half up."""
    cb = sum(128 + (Fraction(-37797, 1000) * r + Fraction(-74203, 1000) * g + 112 * b) / 255 for r, g, b in pixels) / 4
    cr = sum(128 + (112 * r + Fraction(-93786, 1000) * g + Fraction(-18214, 1000) * b) / 255 for r, g, b in pixels) / 4
    return half_up(cb), half_up(cr)


class Geometry(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(p.geometry(640, 480), (2.25, 1440, 1080, 240, 0))  # 0.75 of M4's size in the band
        self.assertEqual(p.geometry(640, 640), (1.6875, 1080, 1080, 420, 0))  # 0.5625
        self.assertEqual(p.geometry(500, 375), (2.88, 1440, 1080, 240, 0))
        self.assertEqual(p.geometry(427, 640), (1.6875, 720, 1080, 600, 0))  # 720.5625 -> 2 × floor(360.78) = 720
        self.assertEqual(p.geometry(640, 359)[:3], (3.0, 1920, 1078))  # 1077 -> 2 × floor(539.0) = 1078
        self.assertEqual(p.geometry(640, 359)[3:], (0, 0))  # top = 2 × ((1080 − 1078) // 4) = 0
        self.assertEqual(p.geometry(640, 356)[3:], (0, 6))  # h' 1068: top = 2 × (12 // 4)
        self.assertEqual(p.geometry(1920, 1080), (1.0, 1920, 1080, 0, 0))

    def test_the_image_fills_one_direction_and_every_number_is_even(self):
        rng = random.Random(20261202)
        for _ in range(20000):
            w, h = rng.randint(32, 4000), rng.randint(32, 4000)  # val2017's sides are 51 to 640
            if max(w, h) > 30 * min(w, h):
                continue  # a side that would round to nothing: test_a_degenerate_image
            r, ws, hs, left, top = p.geometry(w, h)
            self.assertEqual(r, min(1920 / w, 1080 / h))
            self.assertTrue(ws % 2 == hs % 2 == left % 2 == top % 2 == 0, (w, h))
            self.assertTrue(0 < ws <= 1920 and 0 < hs <= 1080 and left + ws <= 1920 and top + hs <= 1080, (w, h))
            self.assertTrue(ws >= 1918 or hs >= 1078, (w, h))  # as large as 1080p allows, to the even size
            self.assertEqual((left, top), (2 * ((1920 - ws) // 4), 2 * ((1080 - hs) // 4)))

    def test_a_degenerate_image(self):
        # the formula as written gives a width of 0 for an image 1,000 times as high as wide; val2017 has none
        self.assertEqual(p.geometry(2, 2514)[1], 0)
        with self.assertRaises(ValueError):
            p.canvas_of(np.zeros((2514, 2, 3), np.uint8), 2, 2514)

    def test_the_two_implementations_agree(self):
        rng = random.Random(7)
        for _ in range(20000):
            w, h = rng.randint(1, 5000), rng.randint(1, 5000)
            self.assertEqual(p.geometry(w, h), c.place(w, h), (w, h))

    def test_r_is_written_with_17_significant_digits(self):
        self.assertEqual(p.r_text(2.25), "2.25")
        self.assertEqual(p.r_text(1080 / 427), "2.5292740046838409")
        for w, h in ((333, 500), (427, 640), (640, 427), (612, 612)):
            r = p.geometry(w, h)[0]
            self.assertEqual(float(p.r_text(r)), r)  # it reads back as the same float64
            self.assertEqual(p.r_text(r), "%.17g" % r)


class Conversion(unittest.TestCase):
    def test_the_fill(self):
        frame = p.nv12_from_canvas(np.full((1080, 1920, 3), 114, np.uint8))
        self.assertEqual(frame.shape, (1620, 1920))
        self.assertEqual((set(frame[:1080].ravel().tolist()), set(frame[1080:].ravel().tolist())), ({114}, {128}))
        self.assertEqual(frame.tobytes().__len__(), p.FRAME_BYTES)
        self.assertEqual(p.FRAME_BYTES, 3110400)

    def test_the_formulas_in_integers_are_the_exact_ones(self):
        # the integer form of §1 step 4 against the rational form of the same formulas, on every kind of value
        rng = random.Random(1)
        for _ in range(20000):
            r, g, b = (rng.randint(0, 255) for _ in range(3))
            y = (4_080_000 + 65481 * r + 128553 * g + 24966 * b + 127_500) // 255_000
            self.assertEqual(y, exact_pixel(r, g, b), (r, g, b))
        for _ in range(20000):
            px = [tuple(rng.randint(0, 255) for _ in range(3)) for _ in range(4)]
            cb = (130_560_000 + sum(-37797 * r - 74203 * g + 112000 * b for r, g, b in px) + 510_000) // 1_020_000
            cr = (130_560_000 + sum(112000 * r - 93786 * g - 18214 * b for r, g, b in px) + 510_000) // 1_020_000
            self.assertEqual((cb, cr), exact_block(px), px)

    def test_the_ranges(self):
        for colour, want in (((255, 255, 255), (235, 128, 128)), ((0, 0, 0), (16, 128, 128)),
                             ((0, 0, 255), (41, 240, 110)), ((255, 0, 0), (81, 90, 240)),
                             ((0, 255, 0), (145, 54, 34)), ((255, 255, 0), (210, 16, 146)),
                             ((0, 255, 255), (170, 166, 16))):
            canvas = np.empty((1080, 1920, 3), np.uint8)
            canvas[:] = colour
            frame = p.nv12_from_canvas(canvas)
            self.assertEqual((int(frame[0, 0]), int(frame[1080, 0]), int(frame[1080, 1])), want, colour)
            self.assertEqual(want, (exact_pixel(*colour),) + exact_block([colour] * 4))
            self.assertTrue(16 <= want[0] <= 235 and 16 <= want[1] <= 240 and 16 <= want[2] <= 240)

    def test_a_random_canvas_against_the_exact_values_and_the_other_implementations(self):
        rng = np.random.default_rng(20261202)
        canvas = rng.integers(0, 256, (1080, 1920, 3), dtype=np.uint8)
        frame = p.nv12_from_canvas(canvas)
        for y, x in ((0, 0), (1079, 1919), (540, 961), (7, 1000), (1000, 3)):
            self.assertEqual(int(frame[y, x]), exact_pixel(*(int(v) for v in canvas[y, x])))
        for by, bx in ((0, 0), (539, 959), (100, 200), (1, 958)):
            block = [tuple(int(v) for v in px) for px in canvas[2 * by:2 * by + 2, 2 * bx:2 * bx + 2].reshape(4, 3)]
            self.assertEqual((int(frame[1080 + by, 2 * bx]), int(frame[1080 + by, 2 * bx + 1])), exact_block(block))
        data = frame.tobytes()
        self.assertEqual(c.second_frame(canvas), data)  # (a): the second implementation
        self.assertEqual(c.loop_frame(canvas), data)  # (b): the per-pixel loop in Python integers

    def test_the_loop_s_integers_come_from_the_decimals_of_section_1(self):
        # (b) evaluates "§1 step 4's formulas": the check's coefficients are the decimals the registered text writes,
        # read here from prereg/M9.md itself
        text = (Path(__file__).resolve().parent.parent / "prereg" / "M9.md").read_text(encoding="utf-8")
        number = r"([−+]?\s*[0-9.]+)"
        found = {}
        for name, offset in (("Y", 16), ("Cb", 128), ("Cr", 128)):
            m = re.search(rf"`{name} = {offset} \+ \({number} R {number} G {number} B\) / 255`", text)
            self.assertIsNotNone(m, name)
            found[name] = (offset, *(Fraction(g.replace("−", "-").replace("+", "").replace(" ", "")) for g in m.groups()))
        self.assertEqual((found["Y"], found["Cb"], found["Cr"]), (c.Y_FORMULA, c.CB_FORMULA, c.CR_FORMULA))
        # derived from them, the integers are those §1 gives in thousandths: 4,080,000 over 255,000 per pixel, and
        # 130,560,000 over 1,020,000 per block
        self.assertEqual(c.integer_form(c.Y_FORMULA, 1), (4_080_000, (65481, 128553, 24966), 255_000))
        self.assertEqual(c.integer_form(c.CB_FORMULA, 4), (130_560_000, (-37797, -74203, 112000), 1_020_000))
        # Cr's decimals have the common denominator 500, so its integers are half of §1's: the same fractions
        c0, k, d = c.integer_form(c.CR_FORMULA, 4)
        self.assertEqual((c0, k, d), (65_280_000, (56000, -46893, -9107), 510_000))
        self.assertEqual([Fraction(x, d) for x in (c0, *k)],
                         [Fraction(x, 1_020_000) for x in (130_560_000, 112000, -93786, -18214)])
        # and exact for other decimals too: a value n / d, rounded half up, against the rational form
        rng = random.Random(7)
        for _ in range(2000):
            coefficients = (rng.randint(0, 200), *(Fraction(rng.randint(-200000, 200000), 10 ** rng.randint(0, 4))
                                                   for _ in range(3)))
            pixels = rng.choice((1, 4))
            sums = [rng.randint(0, 255 * pixels) for _ in range(3)]
            c0, k, d = c.integer_form(coefficients, pixels)
            exact = coefficients[0] + sum(x * s for x, s in zip(coefficients[1:], sums)) / 255 / pixels
            self.assertEqual(Fraction(c0 + sum(x * s for x, s in zip(k, sums)), d), exact)
            self.assertEqual((2 * (c0 + sum(x * s for x, s in zip(k, sums))) + d) // (2 * d), half_up(exact))

    def test_the_loop_does_not_share_the_implementations_constants(self):
        # a wrong translation of a decimal into thousandths in both implementations would not pass (b): the loop
        # with another decimal gives other bytes
        canvas = np.random.default_rng(3).integers(0, 256, (1080, 1920, 3), dtype=np.uint8)
        frame = p.nv12_from_canvas(canvas).tobytes()
        self.assertEqual(c.loop_frame(canvas), frame)
        wrong = (16, Fraction("65.418"), *c.Y_FORMULA[2:])  # two digits exchanged
        original = c.Y_FORMULA
        c.Y_FORMULA = wrong
        try:
            self.assertNotEqual(c.loop_frame(canvas), frame)
        finally:
            c.Y_FORMULA = original

    def test_the_layout_of_the_chroma_plane(self):
        canvas = np.full((1080, 1920, 3), 114, np.uint8)
        canvas[2:4, 6:8] = (255, 0, 0)  # one block of red: Cb 90, Cr 240
        frame = p.nv12_from_canvas(canvas)
        self.assertEqual((int(frame[1080 + 1, 6]), int(frame[1080 + 1, 7])), (90, 240))  # CbCr interleaved, Cb first
        self.assertEqual(int((frame[1080:] != 128).sum()), 2)
        self.assertEqual(int((frame[:1080] != 114).sum()), 4)

    def test_a_wrong_canvas_is_refused(self):
        for bad in (np.zeros((1080, 1920, 4), np.uint8), np.zeros((1080, 1920, 3), np.int32),
                    np.zeros((1920, 1080, 3), np.uint8)):
            with self.assertRaises(ValueError):
                p.nv12_from_canvas(bad)

    def test_the_chunks(self):
        self.assertEqual(p.chunk_dir("out", 0).name, "chunk_0000")
        self.assertEqual(p.chunk_dir("out", 499).name, "chunk_0000")
        self.assertEqual(p.chunk_dir("out", 500).name, "chunk_0001")
        self.assertEqual(p.chunk_dir("out", 4999).name, "chunk_0009")
        self.assertEqual(c.frame_path("out", 4999, 581781).as_posix(), "out/chunk_0009/000000581781.png")


def manifest_rows(sizes):
    rows = []
    for image_id, (w, h) in sorted(sizes.items()):
        r, ws, hs, left, top = p.geometry(w, h)
        rows.append(dict(zip(c.COLUMNS, map(str, [image_id, f"{image_id:012d}.jpg", w, h, p.r_text(r), ws, hs, left,
                                                  top, "0" * 64, "1" * 64]))))
    return rows


class Manifest(unittest.TestCase):
    def test_the_columns_are_the_same_in_both_tools(self):
        self.assertEqual(p.MANIFEST_COLUMNS, c.COLUMNS)
        self.assertEqual(p.MANIFEST_COLUMNS[-2:], ["nv12_sha256", "png_sha256"])

    def test_a_good_manifest(self):
        rows = manifest_rows({139: (640, 426), 285: (586, 640), 632: (640, 483)})
        self.assertEqual(c.manifest_problems(rows, expected=3), [])

    def test_the_manifest_against_the_annotations(self):
        sizes = {139: (640, 426), 285: (586, 640), 632: (640, 483)}
        rows = manifest_rows(sizes)
        annotated = {i: (f"{i:012d}.jpg", w, h) for i, (w, h) in sizes.items()}
        self.assertEqual(c.annotation_problems(rows, annotated), [])
        self.assertIn("1 images of the annotations are not in the manifest (first 724)",
                      c.annotation_problems(rows, {**annotated, 724: ("000000000724.jpg", 375, 500)})[0])
        self.assertIn("1 images of the manifest are not in the annotations (first 285)",
                      c.annotation_problems(rows, {k: v for k, v in annotated.items() if k != 285})[0])
        for bad in (("000000000139.jpg", 640, 427), ("000000000139.jpg", 426, 640), ("139.jpg", 640, 426)):
            problems = c.annotation_problems(rows, {**annotated, 139: bad})
            self.assertEqual(len(problems), 1)
            self.assertIn("1 images whose file name or size is not the annotations' (first 139", problems[0])

    def test_the_annotations_images(self):
        images = [{"id": 139, "file_name": "000000000139.jpg", "width": 640, "height": 426, "license": 1}]
        data = json.dumps({"images": images, "annotations": [{"id": 1, "image_id": 139}], "categories": []})
        with tempfile.TemporaryDirectory() as t:
            coco = Path(t)
            with zipfile.ZipFile(coco / "annotations_trainval2017.zip", "w") as zf:
                zf.writestr("annotations/instances_val2017.json", data)
            self.assertEqual(c.annotated_images(coco), {139: ("000000000139.jpg", 640, 426)})
            (coco / "annotations").mkdir()
            (coco / "annotations/instances_val2017.json").write_text(
                data.replace('"width": 640', '"width": 320'), encoding="utf-8")
            self.assertEqual(c.annotated_images(coco)[139][1], 320)  # the file, when it is there
            with self.assertRaises(c.Unusable):
                c.annotated_images(coco / "nothing")
            (coco / "annotations/instances_val2017.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(c.Unusable):
                c.annotated_images(coco)

    def test_its_problems(self):
        rows = manifest_rows({139: (640, 426), 285: (586, 640), 632: (640, 483)})
        self.assertIn("3 images, not 5000", c.manifest_problems(rows)[0])
        self.assertIn("not by id ascending", c.manifest_problems(rows[::-1], expected=3)[0])
        for key, value in (("r", "2.9999999999999996"), ("w_scaled", "1918"), ("left", "2"), ("top", "1"),
                           ("file_name", "x.jpg"), ("nv12_sha256", "abc")):
            bad = [dict(r) for r in rows]
            bad[1][key] = value
            self.assertIn("1 rows whose", c.manifest_problems(bad, expected=3)[0], key)

    def test_reading_it(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "manifest.tsv"
            rows = manifest_rows({139: (640, 426)})
            path.write_text("# start_time_utc: 2026-12-03T00:00:00Z\n" + "\t".join(c.COLUMNS) + "\n"
                            + "\t".join(rows[0][k] for k in c.COLUMNS) + "\n", encoding="utf-8")
            header, got = c.read_manifest(path)
            self.assertEqual((header["start_time_utc"], got), ("2026-12-03T00:00:00Z", rows))
            path.write_text("image_id\tw\n1\t2\n", encoding="utf-8")
            with self.assertRaises(c.Unusable):
                c.read_manifest(path)

    def test_the_header(self):
        h = p.header(PC, "4.11.0 (optimized 1)")
        self.assertEqual((h["prereg_m9_commit"], h["freeze_m9_commit"], h["run_kind"]), ("9" * 40, "none", "check"))
        self.assertEqual(list(h)[:3], ["start_time_utc", "run_kind", "prereg_v1_commit"])
        old = {k: v for k, v in PC.items() if not k.endswith("m9_commit")}
        self.assertEqual(p.header(old, "x")["prereg_m9_commit"], "")  # a pc.json from before M9's fields


def write_coco(t, sizes):
    """A small COCO in t/coco: JPEGs of sizes {id: (w, h)} with seeded content, the two zips, and their SHA-256
    file. Returns (coco directory, the SHA-256 file)."""
    coco = Path(t) / "coco"
    coco.mkdir()
    rng = np.random.default_rng(5)
    images = []
    with zipfile.ZipFile(coco / "val2017.zip", "w") as zf:
        zf.writestr("val2017/", "")
        for image_id, (w, h) in sizes.items():
            base = rng.integers(0, 256, (max(h // 8, 1), max(w // 8, 1), 3), dtype=np.uint8)
            ok, jpeg = cv2.imencode(".jpg", cv2.resize(base, (w, h), interpolation=cv2.INTER_CUBIC))
            zf.writestr(f"val2017/{image_id:012d}.jpg", jpeg.tobytes())
            images.append({"id": image_id, "file_name": f"{image_id:012d}.jpg", "width": w, "height": h})
    with zipfile.ZipFile(coco / "annotations_trainval2017.zip", "w") as zf:
        zf.writestr("annotations/instances_val2017.json", json.dumps({"images": images, "annotations": [],
                                                                       "categories": []}))
    sha = Path(t) / "coco.sha256"
    sha.write_text("".join(f"{hashlib.sha256((coco / n).read_bytes()).hexdigest()}  {n}\n"
                           for n in ("val2017.zip", "annotations_trainval2017.zip")), encoding="utf-8")
    return coco, sha


@unittest.skipIf(cv2 is None, "needs OpenCV: run in the evaluation image")
class Frames(unittest.TestCase):
    SIZES = {139: (640, 426), 285: (586, 640), 632: (640, 483), 724: (375, 500)}

    def test_the_frames_and_their_check(self):
        with tempfile.TemporaryDirectory() as t:
            coco, sha = write_coco(t, self.SIZES)
            record, out = Path(t) / "record", Path(t) / "frames"
            record.mkdir()
            rows = dict(p.prepare(coco, out, record, p.header(PC, "x"), coco_sha256=sha, images_expected=4))
            self.assertEqual((rows["passed"], rows["manifest_images"], rows["png_mismatches"]), (1, 4, 0))
            header, manifest = c.read_manifest(record / "manifest.tsv")
            self.assertEqual([int(r["image_id"]) for r in manifest], sorted(self.SIZES))
            self.assertEqual(c.manifest_problems(manifest, expected=4), [])
            self.assertEqual(c.annotation_problems(manifest, c.annotated_images(coco)), [])  # the images are COCO's
            self.assertEqual(rows["manifest_sha256"], hashlib.sha256((record / "manifest.tsv").read_bytes()).hexdigest())
            for index, row in enumerate(manifest):
                png = cv2.imread(str(c.frame_path(out, index, int(row["image_id"]))), cv2.IMREAD_UNCHANGED)
                self.assertEqual((png.shape, png.dtype), ((1620, 1920), np.uint8))
                self.assertEqual(hashlib.sha256(png.tobytes()).hexdigest(), row["nv12_sha256"])
            checked = c.check(manifest, out, coco / "val2017", first=4)
            self.assertEqual([(a, b, fill) for _, a, b, _, _, fill in checked], [(1, 1, 1)] * 4)
            self.assertTrue(all(0 < mae < 20 and 2 < largest for _, _, _, mae, largest, _ in checked))

    def test_the_check_sees_a_frame_that_is_not_the_formulas(self):
        with tempfile.TemporaryDirectory() as t:
            coco, sha = write_coco(t, self.SIZES)
            record, out = Path(t) / "record", Path(t) / "frames"
            record.mkdir()
            p.prepare(coco, out, record, p.header(PC, "x"), coco_sha256=sha, images_expected=4)
            _, manifest = c.read_manifest(record / "manifest.tsv")
            path = c.frame_path(out, 1, int(manifest[1]["image_id"]))
            frame = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            frame[500, 900] ^= 1  # one luma value, one step off
            cv2.imwrite(str(path), frame)
            checked = c.check(manifest, out, coco / "val2017", first=4)
            self.assertEqual([(a, b) for _, a, b, _, _, _ in checked], [(1, 1), (0, 0), (1, 1), (1, 1)])

    def test_the_tools_entry_points(self):
        with tempfile.TemporaryDirectory() as t:
            coco, _ = write_coco(t, self.SIZES)
            record = Path(t) / "record"
            record.mkdir()
            (record / "pc.json").write_text(json.dumps(PC), encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                # the zips are not the files tools/eval/coco.sha256 fixes: nothing else is read
                self.assertEqual(p.main(["--coco", str(coco), "--out", str(Path(t) / "f"), "--record", str(record)]), 2)
            self.assertIn("nothing else is read", err.getvalue())
            (record / "pc.json").write_text(json.dumps({**PC, "run_kind": "m9"}), encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(p.main(["--coco", str(coco), "--out", str(Path(t) / "g"), "--record", str(record)]), 2)
                self.assertEqual(c.main(["--manifest", "x", "--frames", "y", "--coco", str(coco), "--record",
                                         str(record)]), 2)
            self.assertIn("are a check", err.getvalue())


if __name__ == "__main__":
    unittest.main()
