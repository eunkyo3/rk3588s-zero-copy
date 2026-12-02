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
      and Cr byte of the frame;
  (c) the frame converted back with B's own conversion (cv2.cvtColor with COLOR_YUV2RGB_NV12, no resize) is
      reported as its MAE and its maximum against the canvas, with no pass or fail; in the fill it must come back
      as 114 +- 1 in every element.
It also checks the manifest itself: its columns, its 5,000 images by id ascending, and every row's r (as %.17g),
w', h', left and top against this file's own geometry.
No model and no label takes part.
Writes <record>/m9_frames_check.csv (the counts, and passed 1 when (a), (b), the fill of (c) and the manifest
hold) and m9_frames_check_images.tsv (per image). Exit 0 when passed, 1 when not, 2 for unusable input.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

W, H = 1920, 1080
GREY = 114
N_BYTES = W * H + W * (H // 2)
FIRST = 50  # §8 step 3: the first 50 images of the manifest
EXPECTED_IMAGES = 5000
COLUMNS = ["image_id", "file_name", "w", "h", "r", "w_scaled", "h_scaled", "left", "top", "nv12_sha256", "png_sha256"]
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


def loop_frame(canvas):
    """(b): every byte of the frame from the canvas, by a per-pixel loop in Python integers."""
    rows = canvas.tolist()
    out = bytearray(N_BYTES)
    k = 0
    for row in rows:
        for red, green, blue in row:
            out[k] = (4080000 + 65481 * red + 128553 * green + 24966 * blue + 127500) // 255000
            k += 1
    for by in range(H // 2):
        top, bottom = rows[2 * by], rows[2 * by + 1]
        for bx in range(W // 2):
            cb = cr = 0
            for red, green, blue in (top[2 * bx], top[2 * bx + 1], bottom[2 * bx], bottom[2 * bx + 1]):
                cb += -37797 * red - 74203 * green + 112000 * blue
                cr += 112000 * red - 93786 * green - 18214 * blue
            out[k] = (130560000 + cb + 510000) // 1020000
            out[k + 1] = (130560000 + cr + 510000) // 1020000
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
        problems = manifest_problems(rows)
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
