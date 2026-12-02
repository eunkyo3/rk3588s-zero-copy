#!/usr/bin/env python3
"""M9's detections, their COCO conversion and their evaluation (prereg/M9.md §1 "To COCO", §2 "Folds", §3), in the
evaluation image.

A pass of tools/m9_accuracy (the board) writes, per arm (b, c, r, and c2 when C ran twice, §5) and rule (map: M4
§2.3's; pipeline: the pipeline's settings), <pass>/<arm>/<rule>/detections.tsv and images.tsv, as tools/m4_coco.py
describes them.

Conversion (one function for every arm, §1): a box in model input coordinates is moved by -140 rows, multiplied by
3, moved by -left and -top, divided by r, clipped to [0, w] x [0, h], and written as [x, y, width, height]; r,
left and top are the manifest's (r as it is written there, %.17g). It is computed in float64 from the printed
values and written as float32 with 9 significant digits, as the score is; classes and order as M4 §2.3 (class k is
the k-th smallest category id of instances_val2017.json).

Evaluation: pycocotools' COCOeval, iouType bbox, default parameters, over all 5,000 images, and over each of the
five folds (fold k holds the images whose index in the manifest, counted from 0, is k mod 5; params.imgIds).
Writes <record>/m9_eval.csv: per arm, rule and subset the 12 stats of COCOeval, unrounded (%.17g), and the
differences of every arm against b in percentage points, also unrounded: D of §2 is diff_c_map_all_ap. A
difference is computed exactly from the two unrounded values and written as the nearest double
(tools/m9_rules.py's points), the bootstrap's D and its resamples' too.

With --bootstrap it computes §3's descriptive interval of D instead (map rule, c against b): a paired bootstrap
over images, 2,000 resamples, each numpy.random.default_rng(20261202).integers(0, 5000, 5000) in order. The k-th
draw of a resample is image id k + 1 with its labels and both arms' detections; it is computed by running
evaluate once per arm and, per resample, accumulating over the drawn images' records in draw order, duplicates
repeated (resample_ap), which gives the same values. Before the resamples the same function over the images in
their own order must give COCOeval's own AP of each arm, bit for bit. If it does not, this tool has a defect: it
says so, writes no record of an interval and exits 2. That is not §5's "cannot be computed", which is the tool
failing for want of memory or by an error, since §3 defines the interval by the literal procedure and only permits
this way of computing it. Writes <record>/m9_bootstrap.csv (the interval: numpy.percentile's 2.5th and 97.5th,
linear) and m9_bootstrap_values.tsv (the 2,000 values).

What it evaluates (§8 step 3: no detection from an M9 frame is evaluated against labels before freeze-m9):
  - nothing whose detections.tsv has no model_sha256 line in its header: the board's tool always writes one, and
    a file without it cannot be told from a pass's with the line removed;
  - a model's detections (model_sha256 is a SHA-256) only in a run of kind m9, which tools/eval/pc_run.py starts
    only after freeze-m9 and from freeze-m9's code, and only a pass of kind m9
      - whose header and whose run's pc.json both give freeze-m9's commit as docs/notes/env.md has it,
      - whose code is the frozen code: the commit its header names as the board's build's (code_commit) is a full
        commit whose src/, tools/, tests/ and CMakeLists.txt equal those of freeze-m9's commit, by git in the
        repository (stream_session.m9_pass_code_problem; the evaluation image has git, and tools/eval/pc_run.py
        mounts the repository with its .git); what git cannot compare is refused,
      - whose record is named <UTC>_m9_pass_<model> and is not one an amendment superseded
        (stream_session.M9_PASS_SUPERSEDED), with that model's SHA-256 and with every value the
        amendment of §8 step 4 fixed (tools/m9_fixed.py: the manifest, the heap and the descriptor of the injected
        frame, whether C runs twice, the trial's dump it compared with); while one of them is not fixed, no pass
        is evaluated, and a pass that differs from one is not the registered pass (a defect, §5),
      - that its own record (results/m9/<record>/pass.csv) calls valid, whose detections.tsv and images.tsv have
        the SHA-256 that record gives, over the manifest's 5,000 images in its order;
  - synthetic detections, for checks of the tool (model_sha256 is the word none), only in a run of kind check.

Usage, in the evaluation image (tools/eval/pc_run.py):
  python3 -I tools/m9_coco.py --pass-dir /data/m9/<pass> --manifest <manifest.tsv> \
      --annotations /data/coco/annotations_trainval2017.zip [--record /record] [--bootstrap]
Exit 0, or 2 for unusable input, for detections that may not be evaluated, and for the defect above.
"""
import argparse
import csv
import gc
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO / "tools"))
import m4_coco as mc  # noqa: E402  (the tables, pycocotools' calls and the stats' names)
import m4_prep as mp  # noqa: E402
import m4_rules as mr  # noqa: E402  (g9: float32 with 9 significant digits)
import m9_prep as m9p  # noqa: E402  (the manifest's columns)
import m9_rules  # noqa: E402  (M9-H2's rule, which tools/m9_report.py calls too)
import stream_session as ss  # noqa: E402  (the amendment's values, the models' SHA-256, env.md's table)

ARMS = ("b", "c", "r")  # §1; c2 is C's second run (§5 (iii))
RULES = ("map", "pipeline")  # M4 §2.3's rule, and the pipeline's settings
FOLDS = 5  # §2
IMAGES = 5000
BAND_TOP, SCALE = 140, 3  # §1: the band's first row in the model input, and the frame's scale into it
SEED, RESAMPLES = 20261202, 2000  # §3
COCO_SHA256 = REPO / "tools/eval/coco.sha256"
SYNTHETIC = "none"  # a detections header's model_sha256 for detections that no model made (checks of the tool)
h2_verdicts = m9_rules.h2_verdicts  # §2: M9-H2's verdicts; the rule's one home is tools/m9_rules.py


class InputError(Exception):
    pass


def read_manifest(path):
    """{image id: manifest row as a dict} of tools/m9_prep.py's manifest.tsv, in its order, which is by image id
    ascending, each once (§1 step 5): the folds and the bootstrap's draws go by the manifest's order and COCOeval by
    the ids', and the two are the same order only then. InputError for another order."""
    try:
        _, rows = mc.read_table(path, m9p.MANIFEST_COLUMNS)
        ids = [int(r[0]) for r in rows]
    except (mc.InputError, ValueError) as e:
        raise InputError(str(e)) from None
    if any(b <= a for a, b in zip(ids, ids[1:])):
        raise InputError(f"{path}: the manifest's images are not by image id ascending, each once (M9 §1 step 5)")
    return {i: dict(zip(m9p.MANIFEST_COLUMNS, r)) for i, r in zip(ids, rows)}


def to_coco(dets, manifest, category_ids):
    """§1's conversion of detections.tsv's rows to COCO results, as the JSON text of a list. InputError for a class
    out of range or a value that is not finite."""
    out = []
    for image_id, _, k, score, x1, y1, x2, y2 in dets:
        m = manifest[int(image_id)]
        k, score, x1, y1, x2, y2 = int(k), float(score), float(x1), float(y1), float(x2), float(y2)
        if not 0 <= k < len(category_ids) or not all(map(math.isfinite, (score, x1, y1, x2, y2))):
            raise InputError(f"image {image_id}: class {k} or a value is out of range")
        r, left, top, w, h = float(m["r"]), int(m["left"]), int(m["top"]), int(m["w"]), int(m["h"])
        bx1 = min(max((x1 * SCALE - left) / r, 0.0), w)
        by1 = min(max(((y1 - BAND_TOP) * SCALE - top) / r, 0.0), h)
        bx2 = min(max((x2 * SCALE - left) / r, 0.0), w)
        by2 = min(max(((y2 - BAND_TOP) * SCALE - top) / r, 0.0), h)
        box = ",".join(mr.g9(v) for v in (bx1, by1, bx2 - bx1, by2 - by1))
        out.append(f'{{"image_id":{int(image_id)},"category_id":{category_ids[k]},"bbox":[{box}],'
                   f'"score":{mr.g9(score)}}}')
    return "[" + ",\n".join(out) + "]\n"


def folds(ids):
    """§2: the five folds of the manifest's image ids: fold k holds those whose index, from 0, is k mod 5."""
    return [[i for n, i in enumerate(ids) if n % FOLDS == k] for k in range(FOLDS)]


def subsets(ids):
    """[(name, image ids)] of what is evaluated: all the images, then each fold."""
    return [("all", list(ids))] + [(f"fold{k}", f) for k, f in enumerate(folds(ids))]


def pass_record(det_header):
    """The key,value rows of the pass's own record, results/<run kind>/<record>/pass.csv, or {} without one."""
    kind, name = det_header.get("run_kind", ""), det_header.get("record", "")
    path = REPO / "results" / kind / name / "pass.csv"
    if kind not in ("check", "m9") or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not path.is_file():
        return {}
    rows = csv.reader(l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("# "))
    return {r[0]: r[1] for r in rows if len(r) == 2}


def registered_freeze_m9(repo=None):
    """freeze-m9's commit from the Registration table of docs/notes/env.md, or None before it has a row there."""
    try:
        text = (Path(repo or REPO) / ss.ENV_MD).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {ss.ENV_MD}: {e!r}") from None
    return ss.registration_rows(text).get("freeze-m9", (None, None))[0]


def what_may_run(pc, det_header, arm, rule, ids, manifest, gt_ids, record, files_sha256, repo=None):
    """InputError unless this run may evaluate these detections (the module's docstring). record is pass_record's;
    files_sha256 the SHA-256 of the detections.tsv and images.tsv to evaluate; repo: the repository whose
    docs/notes/env.md and src/core/report.h are read (this one)."""
    model_sha = det_header.get("model_sha256")
    if model_sha is None:
        raise InputError("the detections' header has no model_sha256 line: the board's tool always writes one, and "
                         f"synthetic detections say {SYNTHETIC} (M9 §8 step 3)")
    if model_sha == SYNTHETIC:
        if pc["run_kind"] != "check":
            raise InputError("a run of kind m9 evaluates a model's pass, whose header names its model_sha256")
        return
    if not re.fullmatch(r"[0-9a-f]{64}", model_sha):
        raise InputError(f"the detections' model_sha256 is {model_sha!r}, neither a SHA-256 nor {SYNTHETIC}")
    if pc["run_kind"] != "m9" or det_header.get("run_kind") != "m9":
        raise InputError("a model's detections on M9's frames are evaluated in a run of kind m9 only, of a pass of "
                         "kind m9, after freeze-m9 (M9 §8 step 3)")
    freeze = registered_freeze_m9(repo)
    if freeze is None or pc.get("freeze_m9_commit") != freeze or det_header.get("freeze_m9_commit") != freeze:
        raise InputError(f"the run's freeze_m9_commit ({pc.get('freeze_m9_commit')}) and the pass's "
                         f"({det_header.get('freeze_m9_commit')}) are not both freeze-m9's commit in {ss.ENV_MD} "
                         f"({freeze}) (M9 §8)")
    name = det_header.get("record", "")
    model = ss.m9_pass_model(name)
    if model is None:
        raise InputError(f"the pass's record {name!r} is not named <UTC>_m9_pass_<model>")
    if name in ss.M9_PASS_SUPERSEDED:
        raise InputError(f"{name} is superseded (stream_session.M9_PASS_SUPERSEDED; M9 §5, §9): it gives no result")
    try:
        unset, wrong = ss.m9_pass_identity(det_header, model, repo or REPO)
    except ss.Stop as e:
        raise InputError(str(e)) from None
    if unset:
        raise InputError(f"not fixed yet in {ss.M9_FIXED_FILE} (the amendment of M9 §8 step 4), or in "
                         f"src/core/report.h: {', '.join(unset)}; no pass is evaluated before they are")
    if wrong:
        raise InputError(f"{name} is not the pass with {model} as the amendment of M9 §8 step 4 fixed it, a defect "
                         f"(M9 §5): {'; '.join(wrong)}")
    code = ss.m9_pass_code_problem(det_header, repo or REPO)
    if code:
        raise InputError(f"{name} is not a pass of the frozen code (M9 §8 step 2, §9): {code}")
    if record.get("valid") != "1":
        raise InputError(f"the pass's record results/m9/{det_header.get('record')}/pass.csv does not say valid,1")
    keys = (f"sha256_{arm}_{rule}_detections_tsv", f"sha256_{arm}_{rule}_images_tsv")
    if tuple(record.get(k) for k in keys) != tuple(files_sha256):
        raise InputError(f"arm {arm}, {rule}: the detections are not the files whose SHA-256 the pass's record gives")
    if ids != list(manifest) or len(ids) != IMAGES or len(gt_ids) != IMAGES:
        raise InputError(f"a pass covers the manifest's {IMAGES} images, in its order")


def arms_of(pass_dir):
    """The arms a pass's directory holds: b, c and r, and c2 when C ran twice."""
    arms = [a for a in ARMS + ("c2",) if (Path(pass_dir) / a / "map" / "detections.tsv").is_file()]
    if arms[:3] != list(ARMS):
        raise InputError(f"{pass_dir} does not hold the arms b, c and r")
    return arms


def load_arm(pass_dir, arm, rule, manifest, manifest_rows_sha256, pc, gt, category_ids):
    """One arm's detections under one rule, checked and converted: (detections' header, image ids, COCO json path,
    number of detections, SHA-256 of the two tables)."""
    d = Path(pass_dir) / arm / rule
    try:
        det_header, dets = mc.read_table(d / "detections.tsv", mc.DET_COLUMNS)
        _, images = mc.read_table(d / "images.tsv", mc.IMAGE_COLUMNS)
    except mc.InputError as e:
        raise InputError(str(e)) from None
    if det_header.get("manifest_rows_sha256") != manifest_rows_sha256:
        raise InputError(f"arm {arm}, {rule}: the manifest is not the pass's (its manifest_rows_sha256)")
    if det_header.get("arm", arm) != arm:
        raise InputError(f"{d} holds arm {det_header.get('arm')}'s detections")
    ids = [int(r[0]) for r in images]
    if not ids or ids != list(manifest)[:len(ids)] or {int(x[0]) for x in dets} - set(ids):
        raise InputError(f"arm {arm}, {rule}: the pass's images are not the manifest's first images in its order")
    if not dets:
        raise InputError(f"arm {arm}, {rule}: no detections")
    sha = (mp.file_sha256(d / "detections.tsv"), mp.file_sha256(d / "images.tsv"))
    what_may_run(pc, det_header, arm, rule, ids, manifest, gt.getImgIds(), pass_record(det_header), sha)
    results = d / "coco_results.json"
    results.write_text(to_coco(dets, manifest, category_ids), encoding="utf-8", newline="\n")
    return det_header, ids, results, len(dets), sha


# ---------------------------------------------------------------- the bootstrap (§3)

def cat_records(e):
    """From a COCOeval after evaluate(): per category, what accumulate() reads of each image at the area range
    "all" and maxDets 100, flattened over the images in params.imgIds' order: (scores, matches [T x n], ignored
    [T x n], per image its first position and its number of detections, per image its number of ground truths that
    are not ignored)."""
    p = e.params
    n_img, n_area = len(p.imgIds), len(p.areaRng)
    max_det = p.maxDets[-1]
    n_iou = len(p.iouThrs)
    out = []
    for k in range(len(p.catIds)):
        scores, matches, ignored = [], [], []
        starts, lengths, npig = np.zeros(n_img, np.int64), np.zeros(n_img, np.int64), np.zeros(n_img, np.int64)
        at = 0
        for i in range(n_img):
            ev = e.evalImgs[k * n_area * n_img + i]  # area range 0 is "all"
            starts[i] = at
            if ev is None:
                continue
            s = np.asarray(ev["dtScores"][0:max_det], dtype=np.float64)
            scores.append(s)
            matches.append(np.asarray(ev["dtMatches"])[:, 0:max_det] != 0)
            ignored.append(np.asarray(ev["dtIgnore"])[:, 0:max_det] != 0)
            lengths[i] = len(s)
            npig[i] = np.count_nonzero(np.asarray(ev["gtIgnore"]) == 0)
            at += len(s)
        out.append((np.concatenate(scores) if scores else np.zeros(0),
                    np.concatenate(matches, axis=1) if matches else np.zeros((n_iou, 0), bool),
                    np.concatenate(ignored, axis=1) if ignored else np.zeros((n_iou, 0), bool),
                    starts, lengths, npig))
    return out


def positions(starts, lengths, idx):
    """The flat positions of the drawn images' detections, in draw order, duplicates repeated."""
    n = lengths[idx]
    total = int(n.sum())
    if total == 0:
        return np.zeros(0, np.int64)
    first = np.repeat(starts[idx] - (np.cumsum(n) - n), n)  # each draw's shift from its place in the output
    return first + np.arange(total, dtype=np.int64)


def resample_ap(cats, idx, rec_thrs):
    """AP@[.5:.95], all areas, maxDets 100, over the images drawn (idx: indices into params.imgIds, in draw order,
    duplicates repeated), as COCOeval's accumulate() and summarize() compute it from the same records: the
    detections of the drawn images concatenated in draw order, sorted by score with a stable sort."""
    n_iou, n_rec = cats[0][1].shape[0], len(rec_thrs)
    precision = -np.ones((n_iou, n_rec, len(cats)))
    for k, (scores, matches, ignored, starts, lengths, npig_per_image) in enumerate(cats):
        npig = int(npig_per_image[idx].sum())
        if npig == 0:
            continue
        pos = positions(starts, lengths, idx)
        order = np.argsort(-scores[pos], kind="mergesort")
        dtm, dt_ig = matches[:, pos][:, order], ignored[:, pos][:, order]
        tp_sum = np.cumsum(np.logical_and(dtm, np.logical_not(dt_ig)), axis=1).astype(dtype=float)
        fp_sum = np.cumsum(np.logical_and(np.logical_not(dtm), np.logical_not(dt_ig)), axis=1).astype(dtype=float)
        for t in range(n_iou):
            tp, fp = tp_sum[t], fp_sum[t]
            nd = len(tp)
            rc = tp / npig
            pr = tp / (fp + tp + np.spacing(1))
            q = np.zeros(n_rec)
            if nd:
                pr = np.maximum.accumulate(pr[::-1])[::-1]  # accumulate()'s loop from the last detection down
                inds = np.searchsorted(rc, rec_thrs, side="left")
                reached = int(np.count_nonzero(inds < nd))  # inds rises: accumulate() stops at the first past the end
                q[:reached] = pr[inds[:reached]]
            precision[t, :, k] = q
    filled = precision[precision > -1]
    return float(np.mean(filled)) if filled.size else -1.0


def bootstrap(aps, cats_b, cats_c, rec_thrs, n_images, resamples=None, seed=None):
    """§3: (identity check passed, the resamples' values of D in percentage points). aps: COCOeval's own AP of b
    and of c; the identity check is that resample_ap over the images in their own order gives both, bit for bit:
    without it this way of computing the interval is not §3's, and no value is made (a defect of this tool).
    resamples and seed are §3's (RESAMPLES, SEED, read when this is called) unless a test gives others."""
    resamples = RESAMPLES if resamples is None else resamples
    seed = SEED if seed is None else seed
    own = np.arange(n_images, dtype=np.int64)
    if (resample_ap(cats_b, own, rec_thrs), resample_ap(cats_c, own, rec_thrs)) != tuple(aps):
        return False, []
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(resamples):
        idx = rng.integers(0, n_images, n_images)
        values.append(m9_rules.points(resample_ap(cats_c, idx, rec_thrs), resample_ap(cats_b, idx, rec_thrs)))
    return True, values


def evaluated_records(gt, results_json, image_ids):
    """(COCOeval's AP, cat_records, recThrs) of one arm's results over image_ids."""
    from contextlib import redirect_stdout

    from pycocotools.cocoeval import COCOeval

    with redirect_stdout(io.StringIO()):
        dt = gt.loadRes(str(results_json))
        e = COCOeval(gt, dt, "bbox")
        e.params.imgIds = sorted(image_ids)
        e.evaluate()
        cats = cat_records(e)
        rec_thrs = np.array(e.params.recThrs)
        e.accumulate()
        e.summarize()
        ap = float(e.stats[0])
    del e, dt
    gc.collect()
    return ap, cats, rec_thrs


# ---------------------------------------------------------------- the tool

def write_csv(path, header, rows):
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows([("key", "value")] + rows)
    text = "".join(f"# {k}: {v}\n" for k, v in header.items()) + table.getvalue()
    Path(path).write_text(text, encoding="utf-8", newline="\n")
    return text


def g17(v):
    return f"{v:.17g}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pass-dir", required=True, help="a pass's directory: <arm>/<rule>/detections.tsv and images.tsv")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--annotations", required=True, help="annotations_trainval2017.zip")
    ap.add_argument("--record", default="/record")
    ap.add_argument("--bootstrap", action="store_true", help="§3's interval of D instead of the evaluation")
    a = ap.parse_args(argv)
    pass_dir, record = Path(a.pass_dir), Path(a.record)
    try:
        pc = json.loads((record / "pc.json").read_text(encoding="utf-8"))
        expected = mp.read_sha256_file(COCO_SHA256.read_text(encoding="utf-8"))
        if mp.file_sha256(a.annotations) != expected[mp.ANN_ZIP]:
            raise InputError(f"{a.annotations} is not the file tools/eval/coco.sha256 fixes")
        manifest = read_manifest(a.manifest)
        rows_sha = mp.rows_sha256(Path(a.manifest).read_text(encoding="utf-8"))
        gt = mc.load_gt(a.annotations)
        category_ids = sorted(gt.getCatIds())
        arms = arms_of(pass_dir)
        loaded = {}
        for arm in (("b", "c") if a.bootstrap else arms):
            for rule in (("map",) if a.bootstrap else RULES):
                loaded[arm, rule] = load_arm(pass_dir, arm, rule, manifest, rows_sha, pc, gt, category_ids)
        ids = loaded["b", "map"][1]
        if any(v[1] != ids for v in loaded.values()):
            raise InputError("the arms' tables do not cover the same images")
    except (InputError, mp.InputError, OSError, KeyError, ValueError, IndexError, zipfile.BadZipFile) as e:
        print(f"m9_coco: {e}", file=sys.stderr)
        return 2
    det_header = loaded["b", "map"][0]
    header = {k: pc.get(k, "") for k in m9p.PC_FIELDS}
    header["pass_record"] = det_header.get("record", "")
    header.update({k: det_header.get(k, "") for k in ("model", "model_sha256", "precision", "manifest_sha256",
                                                       "manifest_rows_sha256", "c_twice", "frame_heap",
                                                       "compare_dump_sha256")})
    header["pass_dir"] = str(pass_dir)
    gc.collect()

    if a.bootstrap:
        ap_b, cats_b, rec_thrs = evaluated_records(gt, loaded["b", "map"][2], ids)
        ap_c, cats_c, _ = evaluated_records(gt, loaded["c", "map"][2], ids)
        ok, values = bootstrap((ap_b, ap_c), cats_b, cats_c, rec_thrs, len(ids))
        if not ok:  # not §5's "cannot be computed": §3's literal procedure stands, and this tool does not follow it
            print("m9_coco: defect: the shortcut does not reproduce COCOeval (re-accumulating the images in their "
                  "own order does not give its AP of b and of c, bit for bit): no interval is written (M9 §3)",
                  file=sys.stderr)
            return 2
        lo, hi = np.percentile(np.array(values), [2.5, 97.5])
        rows = [("images", len(ids)), ("ap_b", g17(ap_b)), ("ap_c", g17(ap_c)), ("d", g17(m9_rules.points(ap_c, ap_b))),
                ("seed", SEED), ("resamples", RESAMPLES), ("identity_check", 1),
                ("d_interval_low", g17(float(lo))), ("d_interval_high", g17(float(hi))),
                ("d_resamples_mean", g17(float(np.mean(values)))),
                ("d_resamples_min", g17(min(values))), ("d_resamples_max", g17(max(values)))]
        with open(record / "m9_bootstrap_values.tsv", "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(f"# {k}: {v}\n" for k, v in header.items()) + "resample\td\n")
            f.writelines(f"{k}\t{g17(v)}\n" for k, v in enumerate(values))
        rows.append(("sha256_m9_bootstrap_values_tsv", mp.file_sha256(record / "m9_bootstrap_values.tsv")))
        print(write_csv(record / "m9_bootstrap.csv", header, rows), end="")
        return 0

    rows = [("pass_valid", pass_record(det_header).get("valid") or "no record"), ("images", len(ids)),
            ("arms", " ".join(arms))]
    stats = {}
    named = subsets(ids)
    for (arm, rule), (_, _, results, n_dets, sha) in loaded.items():
        rows += [(f"detections_{arm}_{rule}", n_dets), (f"sha256_{arm}_{rule}_detections_tsv", sha[0]),
                 (f"sha256_{arm}_{rule}_images_tsv", sha[1]),
                 (f"sha256_{arm}_{rule}_coco_results_json", mp.file_sha256(results))]
        for (name, _), values in zip(named, mc.evaluate(gt, results, [s for _, s in named])):
            stats[arm, rule, name] = values
            rows += [(f"{arm}_{rule}_{name}_{k}", g17(v)) for k, v in zip(mc.STATS, values)]
    for arm in arms[1:]:  # every arm against b, in percentage points (§3)
        for rule in RULES:
            for name, _ in named:
                rows += [(f"diff_{arm}_{rule}_{name}_{k}", g17(m9_rules.points(x, y))) for k, x, y in
                         zip(mc.STATS, stats[arm, rule, name], stats["b", rule, name])]
    print(write_csv(record / "m9_eval.csv", header, rows), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
