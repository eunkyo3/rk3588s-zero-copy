#!/usr/bin/env python3
"""The check of M9's YOLOv8s model against ONNX FP32 and of the two implementations of M4 §2.3's rule on its
outputs (prereg/M9.md §8 step 3, "The model"), as M4's exploration was made (tools/m4_explore.py).

Runs in the converter image (tools/model/Dockerfile; the evaluation image is the same plus pycocotools), with
rknn_model_zoo cloned at v2.3.2 into a directory named rknn_model_zoo:

  reference ZOO ONNX WORK
      The zoo's bus.jpg and its 20 calibration images (datasets/COCO/coco_subset_20.txt), letterboxed to
      640x640 with pad 0 as the zoo's yolov8.py does (M4's exploration inputs), are written as
      WORK/inputs/chunk_0000/<n, 12 digits>.png, n = 1 for bus.jpg and 2 to 21 for the 20 images in the list's
      order, with WORK/manifest.tsv (image_id, file_name, rgb_sha256: what tools/m9_accuracy's rgb mode reads).
      ONNX FP32 runs on RGB/255 of the same pixels; its outputs go to WORK/<n, 12 digits>.npz.
      ONNX must be the file pinned in models/yolov8s.onnx.sha256.
  compare ZOO WORK BOARD
      Against BOARD, the record of `m9_accuracy rgb` on the board with WORK's manifest and inputs (pass.csv,
      outputs.csv, dump/*.i8, dets/map/):
        1. tensors: the largest |INT8 - FP32| per output, and the INT8 values at +127 (saturated);
        2. detections at conf 0.25, the zoo's post_process on the dequantized INT8 outputs against the same on
           FP32, counted as M4's exploration counted them: matched (same class, IoU >= 0.5), only in one, IoU
           and score differences. No pass or fail (M9 §5);
        3. the two implementations of M4 §2.3's rule on the board's outputs of the 21 images: the Python rule
           (tools/m4_rules.py's yolov8_rule) against the C++ rule's lists (src/m4/map_rules, in dets/map/),
           equal as M4 §2.3 asks (tools/m4_rules_check.py's judge: the same count, order and class, the score
           within 1e-6 and the box within 1e-3 px, the candidates' count and the tie flag; an IoU within 1e-6 of
           0.7 excepted and reported).
      Writes BOARD/m9_model_check.json and prints it. Exit 0 when the two implementations are equal on every
      image, 1 when not, 2 for unusable input.
The model's nine outputs and their shapes are checked on the board (m9_accuracy refuses another layout) and are
in BOARD/outputs.csv.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO / "tools"))

ZOO_COMMIT = "bad6c7334531becaf90a561988519b7bec34d0ab"  # v2.3.2
PIN = REPO / "models" / "yolov8s.onnx.sha256"  # written at the first download (tools/model/convert_yolov8s.sh)
IMAGES = 21  # bus.jpg and the 20 quantization images
OUTPUTS = 9  # the zoo's YOLOv8 export: 3 branches of {box, class scores, score sum}
MANIFEST_COLUMNS = ["image_id", "file_name", "rgb_sha256"]


class InputError(Exception):
    pass


def pinned_onnx_sha256(pin=PIN):
    """The ONNX file's SHA-256 as the first download pinned it."""
    try:
        line = Path(pin).read_text(encoding="utf-8").split()
    except OSError:
        raise InputError(f"no {pin}: the conversion pins the ONNX file at its first download") from None
    if len(line) != 2 or len(line[0]) != 64 or line[1].lstrip("*") != "yolov8s.onnx":
        raise InputError(f"{pin} is not one sha256sum line of yolov8s.onnx")
    return line[0]


def images(zoo):
    zoo = Path(zoo)
    names = (zoo / "datasets/COCO/coco_subset_20.txt").read_text().split()
    return [zoo / "examples/yolov8/model/bus.jpg"] + [zoo / "datasets/COCO" / n for n in names]


def name_of(n):
    return f"{n:012d}"


def reference(zoo, onnx_path, work):
    import subprocess

    import cv2
    import onnxruntime as ort

    head = subprocess.run(["git", "-C", zoo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != ZOO_COMMIT:
        raise InputError(f"rknn_model_zoo is at {head}, not v2.3.2 ({ZOO_COMMIT})")
    sha = hashlib.sha256(Path(onnx_path).read_bytes()).hexdigest()
    if sha != pinned_onnx_sha256():
        raise InputError(f"{onnx_path} has SHA-256 {sha}, not the one pinned in {PIN.name}")
    sys.path.insert(0, str(Path(zoo) / "py_utils"))
    from coco_utils import COCO_test_helper  # noqa: E402

    work = Path(work)
    inputs = work / "inputs" / "chunk_0000"
    inputs.mkdir(parents=True, exist_ok=False)
    sess = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
    rows = []
    paths = images(zoo)
    if len(paths) != IMAGES:
        raise InputError(f"{len(paths)} images, not {IMAGES}")
    for n, p in enumerate(paths, 1):
        img = COCO_test_helper(enable_letter_box=True).letter_box(
            im=cv2.imread(str(p)), new_shape=(640, 640), pad_color=(0, 0, 0))
        if img.shape != (640, 640, 3):
            raise InputError(f"{p.name}: the letterbox gave {img.shape}")
        if not cv2.imwrite(str(inputs / f"{name_of(n)}.png"), img):
            raise InputError(f"cannot write {inputs / name_of(n)}.png")
        rgb = np.ascontiguousarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        rows.append([n, p.name, hashlib.sha256(rgb.tobytes()).hexdigest()])
        x = rgb.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        outs = sess.run(None, {sess.get_inputs()[0].name: x})
        if len(outs) != OUTPUTS:
            raise InputError(f"ONNX gives {len(outs)} outputs, not {OUTPUTS}")
        np.savez(work / f"{name_of(n)}.npz", *outs)
    with open(work / "manifest.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# zoo_commit: {head}\n# onnx_sha256: {sha}\n")
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(MANIFEST_COLUMNS)
        w.writerows(rows)
    print(f"{len(rows)} inputs, a manifest and ONNX outputs in {work}")


def iou(a, b):
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = w * h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match(fp32, int8):
    """M4's exploration's count of two detection lists [(box, class, score)]: (matched, only in FP32, only in
    INT8, the matched pairs' IoUs, their score differences INT8 - FP32, the unmatched scores). A detection of FP32
    takes the unused INT8 detection of its class with the highest IoU, if that is at least 0.5."""
    used, ious, score_diff, one_side = set(), [], [], []
    matched = only_fp32 = 0
    for fb, fc, fs in fp32:
        best, bj = 0.0, -1
        for j, (ib, ic, _) in enumerate(int8):
            if j not in used and ic == fc:
                v = iou(fb, ib)
                if v > best:
                    best, bj = v, j
        if bj >= 0 and best >= 0.5:
            used.add(bj)
            matched += 1
            ious.append(best)
            score_diff.append(float(int8[bj][2] - fs))
        else:
            only_fp32 += 1
            one_side.append(float(fs))
    one_side += [float(s) for j, (_, _, s) in enumerate(int8) if j not in used]
    return matched, only_fp32, len(int8) - len(used), ious, score_diff, one_side


def as_list(result):
    """The zoo's post_process result (boxes, classes, scores), or (None, None, None), as [(box, class, score)]."""
    boxes, classes, scores = result
    if boxes is None:
        return []
    return [(list(map(float, b)), int(c), float(s)) for b, c, s in zip(boxes, classes, scores)]


def compare(zoo, work, board):
    import m4_coco as mc  # noqa: E402
    import m4_rules as mr  # noqa: E402
    import m4_rules_check as rc  # noqa: E402

    work, board = Path(work), Path(board)
    sys.path.insert(0, str(Path(zoo) / "examples/yolov8/python"))
    import yolov8 as zy  # noqa: E402

    zy.OBJ_THRESH = 0.25
    try:
        pass_header, pass_rows = rc.read_csv(board / "pass.csv")
        if {r["key"]: r["value"] for r in pass_rows}.get("valid") != "1":
            raise InputError(f"{board.name}'s pass.csv does not say valid,1")
        _, attrs = rc.read_csv(board / "outputs.csv")
        if len(attrs) != OUTPUTS:
            raise InputError(f"the board's model has {len(attrs)} outputs, not {OUTPUTS} (M9 §5)")
        det_header, dets = mc.read_table(board / "dets/map/detections.tsv", mc.DET_COLUMNS)
        _, per_image_rows = mc.read_table(board / "dets/map/images.tsv", mc.IMAGE_COLUMNS)
        manifest_text = (work / "manifest.tsv").read_text(encoding="utf-8")
        import m4_prep as mp  # noqa: E402

        if det_header.get("manifest_rows_sha256") != mp.rows_sha256(manifest_text):
            raise InputError("the board's run used another manifest")
        ids = [int(r[0]) for r in per_image_rows]
        if ids != list(range(1, IMAGES + 1)):
            raise InputError(f"the board's run has the images {ids}, not 1 to {IMAGES}")
    except (rc.InputError, mc.InputError, OSError, KeyError, ValueError) as e:
        raise InputError(str(e)) from None
    by_image = {}
    for r in dets:
        by_image.setdefault(int(r[0]), []).append(r)
    per_image = {int(r[0]): r for r in per_image_rows}

    worst, saturated = [0.0] * OUTPUTS, [0] * OUTPUTS
    matched = only_fp32 = only_int8 = total_fp32 = total_int8 = 0
    ious, score_diff, one_side = [], [], []
    counts = {"equal": 0, "excepted": 0, "differ": 0}
    problems, near_all = [], []
    worst_score = worst_box = 0.0
    for n in ids:
        fp32 = [np.load(work / f"{name_of(n)}.npz")[f"arr_{k}"] for k in range(OUTPUTS)]
        int8 = rc.outputs_of(board / "dump", n, attrs)
        for k, a in enumerate(attrs):
            q = np.fromfile(board / "dump" / f"{name_of(n)}_out{k}.i8", dtype=np.int8)
            saturated[k] += int((q == 127).sum())
            worst[k] = max(worst[k], float(np.abs(int8[k] - fp32[k].reshape(int8[k].shape)).max()))
        res_fp32, res_int8 = as_list(zy.post_process(fp32)), as_list(zy.post_process(int8))
        total_fp32 += len(res_fp32)
        total_int8 += len(res_int8)
        m, f_only, i_only, i_, s_, o_ = match(res_fp32, res_int8)
        matched, only_fp32, only_int8 = matched + m, only_fp32 + f_only, only_int8 + i_only
        ious, score_diff, one_side = ious + i_, score_diff + s_, one_side + o_
        cpp = per_image[n]
        verdict, what, s, b, _, _, near = rc.judge(mr.yolov8_rule, int8, by_image.get(n, []), int(cpp[1]),
                                                    cpp[3] == "1", True)
        counts[verdict] += 1
        if verdict != "equal":
            problems.append(f"{name_of(n)}: {what} differ" + (" (excepted: M4 §2.3)" if verdict == "excepted" else ""))
        near_all += [(n, k, v) for k, v in near]
        worst_score, worst_box = max(worst_score, s), max(worst_box, b)

    out = {
        "images": len(ids),
        "model_sha256": det_header.get("model_sha256", ""),
        "board_record": board.name,
        "board_code_commit": pass_header.get("code_commit", ""),
        "outputs": [{"name": a["name"], "dims": a["dims"], "zp": int(a["zp"]), "scale": float(a["scale"])} for a in attrs],
        "tensors": {"max_abs_int8_minus_fp32": [round(v, 4) for v in worst], "values_at_127": saturated},
        "detections_conf_0.25": {
            "fp32": total_fp32, "int8": total_int8, "matched": matched, "only_fp32": only_fp32, "only_int8": only_int8,
            "iou_min": round(min(ious), 3) if ious else None,
            "iou_median": round(float(np.median(ious)), 3) if ious else None,
            "score_diff_median": round(float(np.median(score_diff)), 4) if score_diff else None,
            "score_diff_min": round(min(score_diff), 4) if score_diff else None,
            "score_diff_max": round(max(score_diff), 4) if score_diff else None,
            "one_side_scores": sorted(round(v, 3) for v in one_side)},
        "two_implementations_of_the_map_rule": {
            "lists_equal": counts["equal"], "lists_differing": counts["differ"],
            "lists_excepted_near_0.7": counts["excepted"], "largest_score_difference": float(f"{worst_score:.3g}"),
            "largest_box_difference_px": float(f"{worst_box:.3g}"),
            "ious_within_1e-6_of_0.7": [f"{name_of(i)} rank {k} IoU {v:.9g}" for i, k, v in near_all],
            "problems": problems, "valid": counts["differ"] == 0},
    }
    (board / "m9_model_check.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))
    return 0 if counts["differ"] == 0 else 1


def main(argv):
    try:
        if len(argv) == 4 and argv[0] == "reference":
            reference(*argv[1:])
            return 0
        if len(argv) == 4 and argv[0] == "compare":
            return compare(*argv[1:])
    except (InputError, OSError) as e:
        print(f"m9_model_check: {e}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
