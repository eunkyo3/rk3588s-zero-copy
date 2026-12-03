#!/usr/bin/env python3
"""The check of M9's frames on the PC (prereg/M9.md §8 step 3, "The frames", (a) to (c)), in the evaluation image:

  MSYS_NO_PATHCONV=1 python tools/eval/pc_run.py --kind check --name m9_frames_check -- tools/m9_prep_check.py \
      --manifest results/check/<UTC>_m9_frames/manifest.tsv --frames /data/<the frames' directory> --coco /data/coco

This file is the second implementation of §1's steps 2 to 4, written separately from tools/m9_prep.py and
importing nothing from it: it calls cv2.resize for step 2's resize, as §1 does, and writes everything else
itself (r, w', h', the placement, step 4). For the first 50 images of the manifest:
  (a) the second implementation gives the frame's 3,110,400 bytes: those of the frame's PNG, with the manifest's
      nv12_sha256;
  (b) from (a)'s canvas, a per-pixel loop in Python integers evaluating §1 step 4's formulas gives every Y, Cb
      and Cr byte of the frame. The loop takes the formulas as §1 writes them in decimals (65.481, 128.553, ...,
      divided by 255, the block's mean of four, one rounding half up) and derives its integers from those decimals
      itself; it does not use the constants in thousandths that the two implementations write out, so it would not
      agree with a wrong translation of the decimals into them;
  (c) the frame converted back with B's own conversion (cv2.cvtColor with COLOR_YUV2RGB_NV12, no resize) is
      reported as its MAE and its maximum against the canvas, with no pass or fail; in the fill it must come back
      as 114 +- 1 in every element.
It also checks the manifest itself: its columns, its 5,000 images by id ascending, every row's r (as %.17g), w', h',
left and top against this file's own geometry, and its images against the annotations': the manifest's ids, file
names and sizes are those of instances_val2017.json's images, all of them and no other (read from --coco's
annotations/instances_val2017.json, or annotations_trainval2017.zip there; only the list of images is read, no
label).
No model and no label takes part.
Writes <record>/m9_frames_check.csv (the counts, and passed 1 when (a), (b), the fill of (c) and the manifest
hold) and m9_frames_check_images.tsv (per image). Exit 0 when passed, 1 when not, 2 for unusable input.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import sys
import zipfile
from fractions import Fraction
from pathlib import Path

W, H = 1920, 1080
GREY = 114
N_BYTES = W * H + W * (H // 2)
FIRST = 50  # §8 step 3: the first 50 images of the manifest
EXPECTED_IMAGES = 5000
COLUMNS = ["image_id", "file_name", "w", "h", "r", "w_scaled", "h_scaled", "left", "top", "nv12_sha256", "png_sha256"]
ANNOTATIONS = "annotations/instances_val2017.json"  # in --coco, as a file or inside annotations_trainval2017.zip
# §1 step 4, as it writes the formulas: Y = 16 + (65.481 R + 128.553 G + 24.966 B) / 255, and so on.
Y_FORMULA = (16, Fraction("65.481"), Fraction("128.553"), Fraction("24.966"))
CB_FORMULA = (128, Fraction("-37.797"), Fraction("-74.203"), Fraction("112"))
CR_FORMULA = (128, Fraction("112"), Fraction("-93.786"), Fraction("-18.214"))
HEADER_KEYS = ["start_time_utc", "run_kind", "prereg_v1_commit", "freeze_m1_commit", "prereg_m4_commit",
               "freeze_m4_commit", "prereg_m9_commit", "freeze_m9_commit", "amendment", "code_commit", "code_status",
               "eval_image", "eval_image_id"]


class Unusable(Exception):
    pass


def place(w, h):
    """The scale and the placement of a w x h image in the frame, as §1 steps 2 and 3 write them."""
    scale = 1920 / w
    if 1080 / h < scale:
        scale = 1080 / h
    half_w, half_h = w * scale / 2 + 0.5, h * scale / 2 + 0.5
    new_w = 2 * int(half_w // 1)
    new_h = 2 * int(half_h // 1)
    if new_w > 1920:
        new_w = 1920
    if new_h > 1080:
        new_h = 1080
    x0 = ((1920 - new_w) // 4) * 2
    y0 = ((1080 - new_h) // 4) * 2
    return scale, new_w, new_h, x0, y0


def second_canvas(rgb, w, h):
    """§1 steps 2 and 3: cv2.resize for the resize, the rest written here."""
    import cv2
    import numpy as np

    _, new_w, new_h, x0, y0 = place(w, h)
    small = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    canvas = np.empty((H, W, 3), dtype=np.uint8)
    canvas[:, :, :] = GREY
    for row in range(new_h):
        canvas[y0 + row, x0:x0 + new_w, :] = small[row]
    return canvas


def second_frame(canvas):
    """§1 step 4, written apart from tools/m9_prep.py: the weighted sums as matrix products over the flattened
    pixels, the 2 x 2 blocks as the sum of the canvas's four interleaved sub-grids, every value rounded once, half
    up, by adding half the divisor before the floor division."""
    import numpy as np

    flat = canvas.reshape(H * W, 3).astype(np.int64)
    luma = flat @ np.array([65481, 128553, 24966], dtype=np.int64)
    y = (luma + 16 * 255000 + 255000 // 2) // 255000
    weights = {"cb": np.array([-37797, -74203, 112000], dtype=np.int64),
               "cr": np.array([112000, -93786, -18214], dtype=np.int64)}
    planes = {}
    for name, wgt in weights.items():
        per_pixel = (flat @ wgt).reshape(H, W)
        four = per_pixel[0::2, 0::2] + per_pixel[0::2, 1::2] + per_pixel[1::2, 0::2] + per_pixel[1::2, 1::2]
        planes[name] = (four + 4 * 128 * 255000 + (4 * 255000) // 2) // (4 * 255000)
    frame = np.zeros(N_BYTES, dtype=np.uint8)
    frame[:W * H] = y.astype(np.uint8)
    chroma = np.stack([planes["cb"], planes["cr"]], axis=2).reshape(-1)
    frame[W * H:] = chroma.astype(np.uint8)
    if int(y.min()) < 16 or int(y.max()) > 235 or int(chroma.min()) < 16 or int(chroma.max()) > 240:
        raise ValueError("a value outside its range")
    return frame.tobytes()


def integer_form(coefficients, pixels):
    """One of §1 step 4's formulas as integers, derived here from its decimals: (c0, (kr, kg, kb), d) such that its
    value over `pixels` pixels (one for Y; a block's four for Cb and Cr, whose unrounded values are averaged) is
    exactly (c0 + kr ΣR + kg ΣG + kb ΣB) / d. d is 255 times the number of pixels times the coefficients' common
    denominator, which is found from the decimals and not written here."""
    offset, *k = coefficients
    scale = 1
    for x in k:
        scale = scale * x.denominator // math.gcd(scale, x.denominator)
    d = 255 * pixels * scale
    return offset * d, tuple(int(x * scale) for x in k), d


def loop_frame(canvas):
    """(b): every byte of the frame from the canvas, by a per-pixel loop in Python integers evaluating §1 step 4's
    formulas as it writes them in decimals (integer_form), each value rounded once, half up: floor((2 n + d) / (2 d))
    for the value n / d."""
    rows = canvas.tolist()
    out = bytearray(N_BYTES)
    y0, (yr, yg, yb), yd = integer_form(Y_FORMULA, 1)
    k = 0
    for row in rows:
        for red, green, blue in row:
            out[k] = (2 * (y0 + yr * red + yg * green + yb * blue) + yd) // (2 * yd)
            k += 1
    b0, (br, bg, bb), bd = integer_form(CB_FORMULA, 4)
    r0, (rr, rg, rb), rd = integer_form(CR_FORMULA, 4)
    for by in range(H // 2):
        top, bottom = rows[2 * by], rows[2 * by + 1]
        for bx in range(W // 2):
            red = green = blue = 0
            for pr, pg, pb in (top[2 * bx], top[2 * bx + 1], bottom[2 * bx], bottom[2 * bx + 1]):
                red, green, blue = red + pr, green + pg, blue + pb
            out[k] = (2 * (b0 + br * red + bg * green + bb * blue) + bd) // (2 * bd)
            out[k + 1] = (2 * (r0 + rr * red + rg * green + rb * blue) + rd) // (2 * rd)
            k += 2
    return bytes(out)


def back_conversion(frame_bytes, canvas, w, h):
    """(c): (MAE, maximum, whether the fill is 114 +- 1 in every element) of the frame converted back with
    cv2.cvtColor(COLOR_YUV2RGB_NV12) against the canvas."""
    import cv2
    import numpy as np

    _, new_w, new_h, x0, y0 = place(w, h)
    nv12 = np.frombuffer(frame_bytes, dtype=np.uint8).reshape(H + H // 2, W)
    back = cv2.cvtColor(nv12, cv2.COLOR_YUV2RGB_NV12).astype(np.int16)
    diff = np.abs(back - canvas.astype(np.int16))
    fill = np.ones((H, W), dtype=bool)
    fill[y0:y0 + new_h, x0:x0 + new_w] = False
    fill_ok = bool((np.abs(back[fill] - GREY) <= 1).all()) if fill.any() else True
    return float(diff.mean()), int(diff.max()), fill_ok


def read_manifest(path):
    """(header, rows as dicts) of the manifest; Unusable unless its columns are the manifest's."""
    header, body = {}, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("# ") and not body:
            key, _, value = line[2:].partition(": ")
            header[key] = value
        else:
            body.append(line)
    rows = list(csv.reader(body, delimiter="\t"))
    if not rows or rows[0] != COLUMNS:
        raise Unusable(f"{path}: not the manifest's columns")
    return header, [dict(zip(COLUMNS, r)) for r in rows[1:]]


def annotated_images(coco):
    """{image id: (file name, width, height)} of instances_val2017.json's images, from --coco: the JSON file under
    annotations/, or the one inside annotations_trainval2017.zip. Only the list of images is taken."""
    coco = Path(coco)
    try:
        if (coco / ANNOTATIONS).is_file():
            data = json.loads((coco / ANNOTATIONS).read_text(encoding="utf-8"))
        else:
            with zipfile.ZipFile(coco / "annotations_trainval2017.zip") as zf:
                data = json.loads(zf.read(ANNOTATIONS).decode("utf-8"))
        return {int(i["id"]): (i["file_name"], int(i["width"]), int(i["height"])) for i in data["images"]}
    except (OSError, KeyError, ValueError, TypeError, zipfile.BadZipFile) as e:
        raise Unusable(f"cannot read the annotations' images from {coco}: {e!r}") from None


def annotation_problems(rows, annotated):
    """What in the manifest is not the annotations': its images are instances_val2017.json's, each with its id, its
    file name and its size, all of them and no other."""
    mine = {}
    for r in rows:
        mine[int(r["image_id"])] = (r["file_name"], int(r["w"]), int(r["h"]))
    problems = []
    missing, extra = sorted(set(annotated) - set(mine)), sorted(set(mine) - set(annotated))
    if missing:
        problems.append(f"{len(missing)} images of the annotations are not in the manifest (first {missing[0]})")
    if extra:
        problems.append(f"{len(extra)} images of the manifest are not in the annotations (first {extra[0]})")
    differing = sorted(i for i in set(mine) & set(annotated) if mine[i] != annotated[i])
    if differing:
        problems.append(f"{len(differing)} images whose file name or size is not the annotations' (first "
                        f"{differing[0]}: {mine[differing[0]]} against {annotated[differing[0]]})")
    return problems


def manifest_problems(rows, expected=EXPECTED_IMAGES):
    """What is wrong with the manifest's rows: their number, their order, and each row's geometry."""
    problems = []
    ids = [int(r["image_id"]) for r in rows]
    if len(rows) != expected:
        problems.append(f"{len(rows)} images, not {expected}")
    if ids != sorted(set(ids)):
        problems.append("the images are not by id ascending, each once")
    wrong = 0
    for r in rows:
        scale, new_w, new_h, x0, y0 = place(int(r["w"]), int(r["h"]))
        mine = ["%.17g" % scale, str(new_w), str(new_h), str(x0), str(y0)]
        if mine != [r["r"], r["w_scaled"], r["h_scaled"], r["left"], r["top"]] \
                or r["file_name"] != "%012d.jpg" % int(r["image_id"]) or len(r["nv12_sha256"]) != 64:
            wrong += 1
    if wrong:
        problems.append(f"{wrong} rows whose r, w', h', left or top are not this file's, or whose names or SHA-256 "
                        "are not as written")
    return problems


def frame_path(frames, index, image_id, chunk=500):
    return Path(frames) / ("chunk_%04d" % (index // chunk)) / ("%012d.png" % image_id)


def check(manifest_rows, frames, jpegs, first=FIRST):
    """[(image id, a, b, MAE, maximum, fill within 1)] of the manifest's first images."""
    import cv2
    import numpy as np

    out = []
    for index, row in enumerate(manifest_rows[:first]):
        image_id, w, h = int(row["image_id"]), int(row["w"]), int(row["h"])
        bgr = cv2.imread(str(Path(jpegs) / row["file_name"]), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        if bgr is None or bgr.shape != (h, w, 3):
            raise Unusable(f"cannot decode {row['file_name']} as {w}x{h}")
        canvas = second_canvas(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), w, h)
        mine = second_frame(canvas)
        png = cv2.imread(str(frame_path(frames, index, image_id)), cv2.IMREAD_UNCHANGED)
        if png is None or png.dtype != np.uint8 or png.shape != (H + H // 2, W):
            raise Unusable(f"{frame_path(frames, index, image_id)} is not an 8-bit greyscale PNG of 1920x1620")
        stored = png.tobytes()
        a = mine == stored and hashlib.sha256(stored).hexdigest() == row["nv12_sha256"]
        b = loop_frame(canvas) == stored
        mae, largest, fill_ok = back_conversion(stored, canvas, w, h)
        out.append((image_id, int(a), int(b), mae, largest, int(fill_ok)))
    return out


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--frames", required=True, help="the frames' directory, with chunk_0000, ...")
    ap.add_argument("--coco", required=True, help="the directory whose val2017/ holds the JPEGs")
    ap.add_argument("--record", default="/record")
    a = ap.parse_args(argv)
    record = Path(a.record)
    try:
        import cv2

        pc = json.loads((record / "pc.json").read_text(encoding="utf-8"))
        if pc.get("run_kind") != "check":
            raise Unusable(f"run kind {pc.get('run_kind')}: the check of the frames is a check (M9 §8 step 3)")
        manifest_header, rows = read_manifest(a.manifest)
        problems = manifest_problems(rows) + annotation_problems(rows, annotated_images(a.coco))
        per_image = check(rows, a.frames, Path(a.coco) / "val2017")
    except (Unusable, OSError, KeyError, ValueError) as e:
        print(f"m9_prep_check: {e}", file=sys.stderr)
        return 2
    n = len(per_image)
    a_ok, b_ok, fill_ok = (sum(r[k] for r in per_image) for k in (1, 2, 5))
    passed = not problems and n == FIRST and a_ok == b_ok == fill_ok == n
    header = {**{k: pc.get(k, "") for k in HEADER_KEYS}, "manifest": a.manifest,
              "manifest_sha256": hashlib.sha256(Path(a.manifest).read_bytes()).hexdigest(),
              "manifest_start_time_utc": manifest_header.get("start_time_utc", ""),
              "opencv": f"{cv2.__version__} (optimized {int(cv2.useOptimized())})"}
    rows_out = [("manifest_images", len(rows)), ("manifest_problems", "; ".join(problems) or "none"),
                ("images_checked", n), ("a_second_implementation_equal", a_ok), ("b_python_integer_loop_equal", b_ok),
                ("c_mae_mean", f"{sum(r[3] for r in per_image) / n:.6f}" if n else ""),
                ("c_mae_max", f"{max(r[3] for r in per_image):.6f}" if n else ""),
                ("c_largest_difference", max(r[4] for r in per_image) if n else ""),
                ("c_fill_within_1_images", fill_ok), ("passed", int(passed))]
    head = "".join(f"# {k}: {v}\n" for k, v in header.items())
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows([("key", "value")] + rows_out)
    (record / "m9_frames_check.csv").write_text(head + table.getvalue(), encoding="utf-8", newline="\n")
    images = io.StringIO()
    writer = csv.writer(images, delimiter="\t", lineterminator="\n")
    writer.writerow(["image_id", "a_equal", "b_equal", "c_mae", "c_largest_difference", "c_fill_within_1"])
    writer.writerows([(i, x, y, f"{m:.6f}", big, f) for i, x, y, m, big, f in per_image])
    (record / "m9_frames_check_images.tsv").write_text(head + images.getvalue(), encoding="utf-8", newline="\n")
    print(head + table.getvalue(), end="")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
