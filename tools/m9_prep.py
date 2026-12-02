#!/usr/bin/env python3
"""M9's frames (prereg/M9.md §1, "Frames, prepared once on the PC in the evaluation image") and their manifest.

Runs in the evaluation image (tools/eval/Dockerfile) through tools/eval/pc_run.py, which records the PC's
clock, CPU, image, run kind and the stages' commits in <record>/pc.json first:

  MSYS_NO_PATHCONV=1 python tools/eval/pc_run.py --kind check --name m9_frames -- tools/m9_prep.py \
      --coco /data/coco --out /data/<new directory>

Steps:
  1. val2017.zip and annotations_trainval2017.zip in --coco must be the files tools/eval/coco.sha256
     fixes (A14): otherwise nothing else is read (exit 2).
  2. instances_val2017.json is read from the annotations zip: 5,000 images, each id once, each named
     <id, 12 digits>.jpg. Each JPEG of val2017.zip must be one of them, and each of them must have one
     JPEG; the JPEGs are written to <coco>/val2017/, as tools/m4_prep.py writes them.
  3. Each image, by image id ascending (§1):
       1. decoded as M4 §2.2 step 1 (cv2.imread with IMREAD_COLOR | IMREAD_IGNORE_ORIENTATION, 8-bit BGR; its
          size must equal the annotations' width and height), then cv2.cvtColor with COLOR_BGR2RGB;
       2. r = min(1920 / w, 1080 / h) in float64; w' = min(1920, 2 * floor(w*r / 2 + 0.5)) and
          h' = min(1080, 2 * floor(h*r / 2 + 0.5)); the uint8 image is resized to (w', h') by cv2.resize with
          INTER_LINEAR, uint8 out;
       3. placed on a 1920 x 1080 RGB canvas of uint8 filled with 114, at left = 2 * ((1920 - w') // 4) and
          top = 2 * ((1080 - h') // 4);
       4. converted to NV12, BT.601 limited range, exactly, in integers (nv12_from_canvas): the 1920 x 1080 Y
          plane, then the 960 x 540 interleaved CbCr plane, 3,110,400 bytes;
       5. stored as a lossless 8-bit greyscale PNG, 1920 wide and 1620 high (the Y rows, then the 540 chroma
          rows), <out>/chunk_<k, 4 digits>/<image id, 12 digits>.png with k the image's index in the manifest
          // 500, as tools/m9_accuracy reads them; then read back: its pixels must be the frame's bytes.
Writes to the record directory:
  - manifest.tsv: per image, by id: image_id, file_name, w, h, r (17 significant digits, %.17g), w_scaled,
    h_scaled, left, top, nv12_sha256 (the SHA-256 of the frame's 3,110,400 bytes), png_sha256;
  - m9_frames.csv: the checks and counts, the SHA-256 of manifest.tsv and of its rows alone (the column line
    and the data, without the header, so a run with the same pixels gives the same value), and passed 1
    when every check holds.
Both have a header of "# key: value" lines: pc.json's start time, run kind, the stages' commits, code, image,
CPU and clocks, and OpenCV's version and optimization state.
No model and no label takes part: the annotations give each image's id, file name and size only.
Exit code 0 when every check passes, 1 when one does not, 2 when the inputs cannot be used. With exit 2,
--out may hold the PNGs written so far.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import sys
import time
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO / "tools"))
import m4_prep as mp  # noqa: E402  (the data's checks, which M9 §1 takes from M4 §2.1)

FRAME_W, FRAME_H = 1920, 1080  # §1: the frame
FILL = 114  # §1 step 3: the canvas's fill
FRAME_BYTES = FRAME_W * FRAME_H * 3 // 2  # 3,110,400: the Y plane and the interleaved CbCr plane
PNG_H = FRAME_H + FRAME_H // 2  # 1620: the Y rows, then the 540 chroma rows
IMAGES = 5000  # §1: all of val2017
CHUNK = 500  # tools/m9_accuracy's --chunk: the frames of 500 consecutive manifest rows per directory
MANIFEST_COLUMNS = ["image_id", "file_name", "w", "h", "r", "w_scaled", "h_scaled", "left", "top", "nv12_sha256",
                    "png_sha256"]
PC_FIELDS = mp.PC_FIELDS + ["prereg_m9_commit", "freeze_m9_commit"]  # M9 §8: the tools' headers carry both
# §1 step 4, the coefficients in thousandths: Y, Cb and Cr from R, G, B.
Y_COEF = (65481, 128553, 24966)
CB_COEF = (-37797, -74203, 112000)
CR_COEF = (112000, -93786, -18214)


class InputError(Exception):
    """The inputs cannot be used."""


def geometry(w, h):
    """§1 steps 2 and 3 of a w x h image: (r, w', h', left, top), r in float64, the rest even integers."""
    r = min(FRAME_W / w, FRAME_H / h)
    ws = min(FRAME_W, 2 * math.floor(w * r / 2 + 0.5))
    hs = min(FRAME_H, 2 * math.floor(h * r / 2 + 0.5))
    return r, ws, hs, 2 * ((FRAME_W - ws) // 4), 2 * ((FRAME_H - hs) // 4)


def r_text(r):
    """§1 step 5: r as the manifest writes it, with 17 significant digits."""
    return f"{r:.17g}"


def nv12_from_canvas(canvas):
    """§1 step 4: the frame's 3,110,400 bytes from a 1080 x 1920 x 3 uint8 RGB canvas, exactly, in integers:
    per pixel Y = (4,080,000 + 65481 R + 128553 G + 24966 B + 127,500) // 255,000; per 2 x 2 block, with the sum
    over its four pixels, Cb = (130,560,000 + sum(-37797 R - 74203 G + 112000 B) + 510,000) // 1,020,000 and
    Cr = (130,560,000 + sum(112000 R - 93786 G - 18214 B) + 510,000) // 1,020,000. Y must lie in 16 to 235 and Cb
    and Cr in 16 to 240; a value outside is an error of the tool."""
    import numpy as np

    if canvas.shape != (FRAME_H, FRAME_W, 3) or canvas.dtype != np.uint8:
        raise ValueError(f"the canvas is {canvas.shape} {canvas.dtype}, not 1080x1920x3 uint8")
    rgb = canvas.astype(np.int64)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    y = (4_080_000 + Y_COEF[0] * r + Y_COEF[1] * g + Y_COEF[2] * b + 127_500) // 255_000

    def chroma(coef):
        per_pixel = coef[0] * r + coef[1] * g + coef[2] * b
        blocks = per_pixel.reshape(FRAME_H // 2, 2, FRAME_W // 2, 2).sum(axis=(1, 3))
        return (130_560_000 + blocks + 510_000) // 1_020_000

    cb, cr = chroma(CB_COEF), chroma(CR_COEF)
    if y.min() < 16 or y.max() > 235 or min(cb.min(), cr.min()) < 16 or max(cb.max(), cr.max()) > 240:
        raise ValueError("a Y, Cb or Cr value is outside its range: an error of the tool (M9 §1 step 4)")
    out = np.empty((PNG_H, FRAME_W), dtype=np.uint8)
    out[:FRAME_H] = y
    out[FRAME_H:, 0::2] = cb
    out[FRAME_H:, 1::2] = cr
    return out


def canvas_of(rgb, w, h):
    """§1 steps 2 and 3 on a decoded RGB image of w x h: the 1080 x 1920 x 3 canvas. ValueError for an image so
    narrow that §1's w' or h' is 0 (val2017 has none)."""
    _, ws, hs, left, top = geometry(w, h)
    if ws < 2 or hs < 2:
        raise ValueError(f"a {w}x{h} image has no size in the frame ({ws}x{hs})")
    import cv2
    import numpy as np

    resized = cv2.resize(rgb, (ws, hs), interpolation=cv2.INTER_LINEAR)
    if resized.dtype != np.uint8 or resized.shape != (hs, ws, 3):
        raise ValueError(f"cv2.resize gave {resized.shape} {resized.dtype}")
    canvas = np.full((FRAME_H, FRAME_W, 3), FILL, dtype=np.uint8)
    canvas[top:top + hs, left:left + ws] = resized
    return canvas


def decode_rgb(path, w, h):
    """§1 step 1: the image as 8-bit RGB, or None if it cannot be decoded; ValueError if its size is not w x h."""
    import cv2

    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if bgr is None:
        return None
    if bgr.shape != (h, w, 3):
        raise ValueError(f"{path} decodes to {bgr.shape}, not {h}x{w}x3")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def chunk_dir(out, index):
    """The directory of the manifest's index-th frame (from 0): <out>/chunk_<index // 500, 4 digits>."""
    return Path(out) / f"chunk_{index // CHUNK:04d}"


def header(pc, opencv):
    """The record's header from pc.json (PROTOCOL §1.4, M9 §8) and OpenCV's version and state."""
    host = pc["host"]
    return {**{k: pc.get(k, "") for k in PC_FIELDS}, "cpu_model": host["cpu_model"],
            "ntp_offset_s": host["ntp_offset_s"], "ntp_samples": host["ntp_samples"],
            "w32tm_status": host["w32tm_status"], "container_clock_offset_s": pc["container_clock_offset_s"],
            "opencv": opencv}


def prepare(coco, out, record, h, coco_sha256=REPO / "tools/eval/coco.sha256", images_expected=IMAGES):
    """Steps 1 to 3, with the header h. Returns the rows of m9_frames.csv."""
    import cv2
    import numpy as np

    try:
        rows = mp.check_zips(coco, coco_sha256)
        with zipfile.ZipFile(coco / mp.ANN_ZIP) as zf:
            images = mp.annotation_images(json.loads(zf.read(mp.ANNOTATIONS)))
    except mp.InputError as e:
        raise InputError(str(e)) from None
    problems = []
    with zipfile.ZipFile(coco / mp.VAL_ZIP) as zf:
        try:
            members = mp.jpeg_members(zf)
        except mp.InputError as e:
            raise InputError(str(e)) from None
        missing, extra = sorted(set(images) - set(members)), sorted(set(members) - set(images))
        rows += [("annotation_images", len(images)), ("zip_images", len(members)), ("missing_jpegs", len(missing)),
                 ("jpegs_without_annotation", len(extra))]
        if len(images) != images_expected or missing or extra:
            problems.append(f"{len(images)} annotated images; {len(missing)} without a JPEG; {len(extra)} JPEGs "
                            "without an annotation")
        jpegs = coco / "val2017"
        jpegs.mkdir(exist_ok=True)
        for name, info in members.items():
            with zf.open(info) as src:
                (jpegs / name).write_bytes(src.read(mp.MAX_JPEG_BYTES + 1))

    out.mkdir(parents=True)
    counts = {"size_mismatches": 0, "png_mismatches": 0, "unreadable": 0}
    lines, png_bytes = [], 0
    for name, (image_id, w, h_) in sorted(images.items(), key=lambda kv: kv[1][0]):
        if name not in members:
            continue
        try:
            rgb = decode_rgb(jpegs / name, w, h_)
        except ValueError:
            counts["size_mismatches"] += 1
            continue
        if rgb is None:
            counts["unreadable"] += 1
            continue
        frame = nv12_from_canvas(canvas_of(rgb, w, h_))
        directory = chunk_dir(out, len(lines))
        directory.mkdir(exist_ok=True)
        png = directory / f"{image_id:012d}.png"
        if not cv2.imwrite(str(png), frame):
            raise InputError(f"cannot write {png}")
        back = cv2.imread(str(png), cv2.IMREAD_UNCHANGED)
        if back is None or back.dtype != np.uint8 or back.shape != frame.shape or not np.array_equal(back, frame):
            counts["png_mismatches"] += 1
        png_bytes += png.stat().st_size
        r, ws, hs, left, top = geometry(w, h_)
        lines.append([image_id, name, w, h_, r_text(r), ws, hs, left, top,
                      hashlib.sha256(frame.tobytes()).hexdigest(), mp.file_sha256(png)])
    rows += list(counts.items())
    if any(counts.values()):
        problems.append("; ".join(f"{v} {k}" for k, v in counts.items() if v))

    text = io.StringIO()
    text.write(mp.header_text(h))
    writer = csv.writer(text, delimiter="\t", lineterminator="\n")
    writer.writerow(MANIFEST_COLUMNS)
    writer.writerows(lines)
    (record / "manifest.tsv").write_text(text.getvalue(), encoding="utf-8", newline="\n")
    rows += [("manifest_images", len(lines)), ("frame_bytes", FRAME_BYTES), ("png_bytes_total", png_bytes),
             ("chunk", CHUNK), ("manifest_sha256", mp.file_sha256(record / "manifest.tsv")),
             ("manifest_rows_sha256", mp.rows_sha256(text.getvalue())), ("problems", "; ".join(problems) or "none"),
             ("passed", int(not problems and len(lines) == images_expected))]
    return rows


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--coco", required=True, help="the directory of val2017.zip and annotations_trainval2017.zip")
    ap.add_argument("--out", required=True, help="a new directory for the 5,000 frames")
    ap.add_argument("--record", default="/record", help="the record directory, with pc_run.py's pc.json")
    a = ap.parse_args(argv)
    coco, out, record = Path(a.coco), Path(a.out), Path(a.record)
    try:
        import cv2

        if out.exists():
            raise InputError(f"{out} exists: the frames are prepared once, into a new directory")
        pc = json.loads((record / "pc.json").read_text(encoding="utf-8"))
        if pc.get("run_kind") != "check":
            raise InputError(f"run kind {pc.get('run_kind')}: the frames and their data checks are a check "
                             "(M9 §8 step 3)")
        h = header(pc, f"{cv2.__version__} (optimized {int(cv2.useOptimized())})")  # first: nothing ends late
        started = time.time()
        rows = prepare(coco, out, record, h)
    except (InputError, OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        print(f"m9_prep: {e}", file=sys.stderr)
        return 2
    rows.insert(0, ("seconds", f"{time.time() - started:.0f}"))
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows([("key", "value")] + rows)  # quotes a value with a comma
    text = mp.header_text(h) + table.getvalue()
    (record / "m9_frames.csv").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0 if dict(rows)["passed"] == 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
