#!/usr/bin/env python3
"""The checks before freeze-m9 (prereg/M9.md §8 step 3), judged from their records.

Records, each the latest of its name (<UTC>_<name>) in results/check/ unless said otherwise, in §8 step 3's order:
  m9_unchanged         tools/m9_unchanged.sh. "Unchanged arms": the 17 objects of M9 §8 step 2 have the SHA-256 of
                       freeze-m8's build's, compiled with the same compiler and flags; for B and C with YOLOv8n the
                       input tensors, the NPU's outputs and the detections on 100 frames of video ① equal those of
                       freeze-m8's build.
  m9_check_default     tools/stream_session.py m9-check --part default. The default path: the run of C at 2 channels
                       has the threads, affinities and queues of M1's 32_main_C_2ch_r1.
  M8's tables          made here: tools/m8_report.py over M8's records gives docs/report/M8_tables.md byte for byte.
                       With --run-tests the whole test suite is run too (python3 -m pytest tests -q).
  m9_model_rgb         the board's `m9_accuracy rgb` on the 21 images of tools/m9_model_check.py, with that tool's
                       m9_model_check.json in it. "The model": models/yolov8s.sha256 gives the file whose SHA-256
                       src/core/report.h fixes, from the ONNX file pinned at its first download; its nine outputs
                       have YOLOv8n's shapes; the two implementations of M4 §2.3's rule are equal on the 21 images.
                       The comparison with ONNX FP32 is reported with no pass or fail.
  m9_check_arms        m9-check --part arms. "The arms with YOLOv8s": one run of B and one of C at 8 channels with
                       windows of 10 s, each valid by rules 1, 2 and 4, with the model's SHA-256 in its header.
  m9_frames            tools/m9_prep.py on the PC: the manifest and its 5,000 frames, every check passed.
  m9_frames_check      tools/m9_prep_check.py on the PC: (a), (b) and the fill of (c) on the first 50 images.
  m9_decode            the board's `m9_accuracy decode`: all 5,000 PNGs decode to the manifest's bytes.
  m9_inject            the board's `m9_accuracy inject`: "The injection" on 10 decoded frames, judged as §5 says.
  m9_trial_yolov8n, m9_trial_yolov8s
                       "The tool's trial": one run of the pass tool on the first 50 frames with each model and all
                       three arms, valid; its dump.sha256 is what the passes' determinism check compares with.
  p_cap_s              the latest results/calibration/<UTC>_p_cap_s with the protocol's settings (tools/m9_calib.sh):
                       P_cap,s, the median inferences per second of its valid --with-post runs, or that it is
                       missing; n_30 and the saturation labels from it.
  the dry run          made here from the session tool's schedule (stream_session.m9_dry_run) with that P_cap,s:
                       m9_s's runs are §4's, H1's point first, B->C, C->B, B->C in each block, each with the YOLOv8s
                       model and run kind m9.
What M9 §5 answers is an outcome, reported and not a failure of the checks: no YOLOv8s model (its checks, its
trial and P_cap,s are then not asked for), a 10 s run of an arm invalid twice, P_cap,s missing, an RGA3 that is
not the same from run to run with the injection's fallback criterion met (the passes then run C twice per image). A
defect is a failure: an unchanged arm changed, M8's tables not reproduced, the two implementations of the rule
differing, the frames' checks failing, the injection failing for B, or for C with C equal to itself.
No detection from an M9 frame is evaluated against labels before freeze-m9: a results/check record with an
m9_eval.csv or m9_bootstrap.csv of a model's detections is a failure, and every run of the accuracy tool with a model
is listed.
Every record must name prereg-m9 (prereg_m9_commit, prereg-m9's commit) and be of its run kind (check; calibration for
P_cap,s). The board's records must come from one build: the same commit in each, a full commit and not "-dirty",
whose code (src, tools, tests, CMakeLists.txt) equals the checkout's that this tool runs in; P_cap,s is measured with
it, last. The PC's records name their own commits, whose frame tools must equal the checkout's. The order of §8 step
3 is checked on the records' start times.
It runs where tools/m8_checks.py runs (numpy for the default path's comparison).

Usage, from the repository: python3 tools/m9_checks.py [--results DIR] [--out FILE] [--run-tests]
Prints key,value rows. Exit 0 when every check passed, 1 when one did not, 2 when a record is missing or cannot be read.
"""
import argparse
import csv
import datetime as dt
import io
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m2_checks  # noqa: E402  (the default path's comparison with M1's run)
import m6_checks  # noqa: E402  (latest, keyed_csv, commit_problems)
import m8_report as m8r  # noqa: E402  (M8's tables)
import stream_session as ss  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FRAMES = 100  # M9 §8 step 3: the first 100 frames of video ①
ARMS = ("b", "c")  # tools/m6_arms_dump's file stems for B and C
UNCHANGED_SOURCES = (  # M9 §8 step 2, "Not changed"
    "src/preprocess/cpu_common.cpp", "src/preprocess/cpu_copy.cpp", "src/preprocess/cpu_direct.cpp",
    "src/preprocess/cpu_sw.cpp", "src/preprocess/rga_copy.cpp", "src/preprocess/zero_copy_rga.cpp",
    "src/preprocess/cpu_yuv.cpp", "src/core/npu.cpp", "src/core/video_source.cpp", "src/core/slot_pool.cpp",
    "src/core/metrics.cpp", "src/core/pipeline.cpp", "src/core/pipeline_post.cpp", "src/core/yolov8_post.cpp",
    "src/core/yolov8_post_neon.cpp", "src/core/yolov10_post.cpp", "src/m4/map_rules.cpp")
TENSORS_SHA256 = "051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67"  # A7's tensor set
YOLOV8_OUTPUT_DIMS = [f"1x{c}x{g}x{g}" for g in (80, 40, 20) for c in (64, 80, 1)]  # YOLOv8n's nine outputs (§5)
MODEL_IMAGES = 21  # bus.jpg and the 20 quantization images
IMAGES = 5000
FIRST = 50  # the frames the checks before the freeze may use with a model
INJECT_FRAMES = 10
P_CAP_RUNS = 3
SCHEDULE = (("B", 1), ("C", 1), ("C", 2), ("B", 2), ("B", 3), ("C", 3))  # M9 §4: B->C, C->B, B->C, as M9.md writes it
PC_TOOLS = ("tools/m9_prep.py", "tools/m9_prep_check.py", "tools/m4_prep.py")  # what the frames' PC records ran
TRIALS = ("yolov8n", "yolov8s")


class Missing(Exception):
    pass


def keyed_csv(path):
    try:
        return m6_checks.keyed_csv(path)
    except m6_checks.Missing as e:
        raise Missing(str(e)) from None


def named(header, where, kind="check"):
    """Why a record's header does not name prereg-m9, or is not of its run kind; [] if it does and is."""
    problems = []
    if header.get("prereg_m9_commit") != ss.PREREG_M9_COMMIT:
        problems.append(f"{where} does not name prereg-m9 ({header.get('prereg_m9_commit')!r})")
    if header.get("run_kind") != kind:
        problems.append(f"{where} is of run kind {header.get('run_kind')!r}, not {kind}")
    return problems


def unchanged_problems(objects, flags_m9, flags_ref, dump_m9, dump_ref, reference):
    """Why the arms are not shown unchanged; [] if they are. objects: rows of objects.csv (source, sha256_m9,
    sha256_freeze_m8); flags_*: the two builds' flags, with their own directory replaced; dump_*: tools/m6_arms_dump's
    rows from each build; reference: reference.txt's keys (the compilers, the sources git says changed)."""
    problems = []
    listed = sorted(o["source"] for o in objects)
    if listed != sorted(UNCHANGED_SOURCES):
        problems.append(f"the objects compared are not the {len(UNCHANGED_SOURCES)} of M9 §8 step 2: {listed}")
    problems += [f"object of {o['source']} differs from freeze-m8's build's" for o in objects
                 if o["sha256_m9"] != o["sha256_freeze_m8"] or len(o["sha256_m9"]) != 64]
    if reference.get("changed_sources", "none") != "none":
        problems.append(f"sources on the list differ from freeze-m8's: {reference.get('changed_sources')}")
    if not reference.get("compiler") or reference.get("compiler") != reference.get("reference_compiler"):
        problems.append(f"the two builds' compilers differ: {reference.get('compiler')!r} and "
                        f"{reference.get('reference_compiler')!r}")
    if flags_m9 != flags_ref or not flags_m9.strip():
        problems.append("the two builds' compile flags, defines or include paths differ")
    for name, d in (("this build", dump_m9), ("freeze-m8's build", dump_ref)):
        if d.get("frames") != str(FRAMES):
            problems.append(f"{name}'s dump has {d.get('frames')} frames, not {FRAMES}")
    for arm in ARMS:
        for ext, what in ((".u8", "input tensors"), (".i8", "outputs"), (".detections", "detections")):
            a, b = dump_m9.get(f"sha256_{arm}{ext}"), dump_ref.get(f"sha256_{arm}{ext}")
            if not a or a != b:
                problems.append(f"{arm}: the {what} differ from freeze-m8's build's")
    return problems


def run_dir(d, result, phase, arm, channels):
    """The directory of the valid run of a phase, arm and channel count in an m9-check session, or None."""
    name = result.get(f"{phase}_{arm}_{channels}ch_run", "")
    run = d / name if name and name != "invalid_x2" else None
    return run if run is not None and (run / "summary.csv").exists() else None


def session_problems(head, result, part, where):
    """Why an m9-check session is not a completed one of its part with m9-check's settings."""
    problems = [] if result.get("session_status") == "completed" else ["the session did not complete"]
    if result.get("part") != part:
        problems.append(f"the session's part is {result.get('part')!r}, not {part}")
    if result.get("protocol_settings") != "yes":
        problems.append(f"the session's settings are not m9-check's: {result.get('protocol_settings')}")
    return problems + named(head, where)


def first_start(d):
    """A session's first attempt's start, from started.tsv (the session tool writes it before each run)."""
    with open(d / "started.tsv", encoding="utf-8") as f:
        starts = [r["start_utc"] for r in csv.DictReader(f, delimiter="\t")]
    return ss.parse_utc(min(starts)) if starts else None


def header_start(header):
    return ss.parse_utc(header["start_time_utc"]) if header.get("start_time_utc") else None


def m8_tables_problems(repo):
    """Why tools/m8_report.py over M8's records does not give docs/report/M8_tables.md byte for byte; [] if it does."""
    repo = Path(repo)
    try:
        reads = m8r.read_pc_reads(repo / "docs" / "report" / "M8_pc_reads.txt")
        made = m8r.report(m8r.m8_sessions(repo), repo, False, reads)
        kept = (repo / "docs" / "report" / "M8_tables.md").read_bytes()
    except (m8r.Unreadable, OSError, ValueError, ss.Stop) as e:
        return [f"M8's tables cannot be made or read: {e!r}"]
    return [] if made.encode("utf-8") == kept else ["tools/m8_report.py does not give docs/report/M8_tables.md"]


def sha256_lines(text):
    """{name: SHA-256} of sha256sum lines; other lines are left out."""
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", line.strip())
        if m:
            out[m.group(2)] = m.group(1)
    return out


def model_file_problems(repo, fixed):
    """Why models/yolov8s.sha256 does not give the model whose SHA-256 src/core/report.h fixes, from the ONNX file
    pinned at its first download; [] if it does."""
    repo = Path(repo)
    try:
        record = sha256_lines((repo / "models" / "yolov8s.sha256").read_text(encoding="utf-8"))
        pin = sha256_lines((repo / "models" / "yolov8s.onnx.sha256").read_text(encoding="utf-8"))
    except OSError as e:
        return [f"the conversion's record cannot be read: {e!r}"]
    problems = []
    if record.get("yolov8s_i8.rknn") != fixed:
        problems.append(f"models/yolov8s.sha256 gives the model as {record.get('yolov8s_i8.rknn')}, and "
                        f"src/core/report.h fixes {fixed}")
    if not pin.get("yolov8s.onnx") or record.get("yolov8s.onnx") != pin.get("yolov8s.onnx"):
        problems.append("the converted ONNX file is not the one pinned in models/yolov8s.onnx.sha256")
    return problems


def model_record_problems(d, fixed, rows):
    """Why the board's rgb record and tools/m9_model_check.py's result in it do not pass "The model"."""
    head, values = keyed_csv(d / "pass.csv")
    problems = named(head, f"{d.name}'s pass.csv")
    if values.get("valid") != "1" or values.get("images") != str(MODEL_IMAGES):
        problems.append(f"the run is not a valid one of {MODEL_IMAGES} images (valid {values.get('valid')}, images "
                        f"{values.get('images')})")
    if head.get("model_sha256") != fixed:
        problems.append(f"the run's model is {head.get('model_sha256')}, not the fixed {fixed}")
    _, outputs = ss.read_csv(d / "outputs.csv")
    dims = [o["dims"] for o in outputs]
    rows.append(("yolov8s_output_dims", " ".join(dims)))
    if dims != YOLOV8_OUTPUT_DIMS:
        problems.append("the model's outputs are not the nine of YOLOv8n's export with its shapes (M9 §5)")
    try:
        check = json.loads((d / "m9_model_check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return problems + [f"no result of tools/m9_model_check.py compare in {d.name}: {e!r}"], head
    two, at_025 = check.get("two_implementations_of_the_map_rule", {}), check.get("detections_conf_0.25", {})
    rows += [("yolov8s_int8_vs_fp32_conf_0.25",
              f"FP32 {at_025.get('fp32')}, INT8 {at_025.get('int8')}, matched {at_025.get('matched')}, only FP32 "
              f"{at_025.get('only_fp32')}, only INT8 {at_025.get('only_int8')} (no pass or fail)"),
             ("yolov8s_rule_lists", f"equal {two.get('lists_equal')}, excepted {two.get('lists_excepted_near_0.7')}, "
                                    f"differing {two.get('lists_differing')}")]
    if check.get("images") != MODEL_IMAGES or check.get("model_sha256") != fixed or check.get("board_record") != d.name:
        problems.append("m9_model_check.json is not of this record's 21 images and model")
    if two.get("valid") is not True or two.get("lists_differing") != 0:
        problems.append("the two implementations of M4 §2.3's rule differ on YOLOv8s's outputs: "
                        + "; ".join(two.get("problems", [])[:5]))
    return problems, head


def inject_verdict(values, frames):
    """M9 §5's judgement of the injection check: (problems, outcome, whether the passes run C twice per image).
    values: inject.csv's key,value rows; frames: the rows of inject_frames.csv."""
    problems, outcome = [], None
    n = int(values.get("frames", "0"))
    if values.get("complete") != "1" or n != INJECT_FRAMES:
        return [f"the check is not complete on {INJECT_FRAMES} frames: {values.get('reason')}"], None, False
    if values.get("decoded_tensors_all_differ") != "1":
        problems.append("the decoded tensors of the frames do not all differ from one another")
    if not values.get("decoder_descriptor") or not frames or len(frames) != 2 * n:
        problems.append("the record lacks the decoder's descriptor or a row per frame and arm")
    b_equal, c_equal = int(values.get("b_equal_frames", "0")), int(values.get("c_equal_frames", "0"))
    c_self = int(values.get("c_two_runs_equal_frames", "0"))
    if b_equal != n:
        problems.append(f"B's injected tensor differs from its decoded one on {n - b_equal} frames: the frame's "
                        "layout in the tool has a defect (M9 §5)")
        return problems, None, False
    if c_equal == n:
        return problems, None, False
    if c_self == n:  # (i)
        problems.append(f"C's injected tensor differs on {n - c_equal} frames while its two runs on the decoded frame "
                        "are equal: the tool's frame has a defect (M9 §5 (i))")
        return problems, None, False
    injected = float(values["mean_mae_c_injected_vs_decoded"])
    own = float(values["mean_mae_c_two_runs"])
    if injected <= 2 * own:  # (ii), then (iii)
        outcome = (f"RGA3's output is not the same from run to run (C's two runs differ on {n - c_self} of {n} frames); "
                   f"the mean MAE of the injected path against the decoded frame's first run is {injected:.6f}, at "
                   f"most twice the mean MAE between C's two runs, {own:.6f}: each pass runs C twice on every image "
                   "(M9 §5 (ii), (iii))")
        return problems, outcome, True
    problems.append(f"RGA3's output is not the same from run to run, and the mean MAE of the injected path, "
                    f"{injected:.6f}, is above twice that between C's two runs, {own:.6f}: the tool's frame has a "
                    "defect (M9 §5 (ii))")
    return problems, None, False


def trial_problems(d, model, model_sha, manifest_sha, c_twice, rows):
    """Why a record is not the tool's trial with a model: a valid check pass on the manifest's first 50 frames."""
    head, values = keyed_csv(d / "pass.csv")
    problems = named(head, f"{d.name}'s pass.csv")
    if head.get("model") != model or head.get("model_sha256") != model_sha:
        problems.append(f"the trial's model is {head.get('model')} {head.get('model_sha256')}, not {model} {model_sha}")
    if values.get("valid") != "1" or values.get("images") != str(FIRST) or head.get("images_planned") != str(FIRST):
        problems.append(f"not a valid pass over the first {FIRST} frames (valid {values.get('valid')}, images "
                        f"{values.get('images')}): {values.get('reason')}")
    if manifest_sha and head.get("manifest_sha256") != manifest_sha:
        problems.append("the trial's manifest is not the frames' record's")
    want_arms = "b c r c2" if c_twice else "b c r"
    if head.get("arms") != want_arms:
        problems.append(f"the trial's arms are {head.get('arms')!r}, not {want_arms!r}")
    if values.get("dumped_images") != str(FIRST):
        problems.append(f"the trial dumped {values.get('dumped_images')} images, not {FIRST}")
    for arm in want_arms.split():
        if values.get(f"reference_checks_{arm}") in (None, "0"):
            problems.append(f"arm {arm}: no check of the bound outputs")
    rows += [(f"trial_{model}_dump_sha256", values.get("sha256_dump_sha256", "")),
             (f"trial_{model}_frame_heap", head.get("frame_heap", "")),
             (f"trial_{model}_frame_descriptor", head.get("frame_descriptor", "")),
             (f"trial_{model}_images_above_guard", values.get("images_above_guard_list", ""))]
    return problems, head


def p_cap_problems(session, rows):
    """P_cap,s's session (tools/m9_calib.sh, M9 §8 step 3): (problems, value, outcome). problems: the session is not
    complete or its tensor set is not A7's; value: P_cap,s as a Fraction, or "missing"; outcome: that it is missing
    (no valid run, M9 §5), or None."""
    value, runs = ss.p_cap_s_of(session)
    problems = []
    tensors = (session / "tensors.sha256").read_text(encoding="utf-8").split()[:1] \
        if (session / "tensors.sha256").exists() else []
    if tensors != [TENSORS_SHA256]:
        problems.append(f"the tensor set is not A7's: {tensors}")
    with open(session / "runs.tsv", encoding="utf-8") as f:
        attempts = list(csv.DictReader(f, delimiter="\t"))
    for measurement, cores in (("p_cap", "3"), ("npu_raw", "1")):
        for r in range(1, P_CAP_RUNS + 1):
            mine = [a for a in attempts if a["repetition"] == str(r) and a["measurement"] == measurement
                    and a["cores"] == cores]
            if not mine or not (mine[-1]["exit"] == "0" or mine[-1]["attempt"] == "2"):
                problems.append(f"{measurement} on {cores} cores, repetition {r}, is not final: the session did not "
                                "complete")
    raw = []
    for a in attempts:
        summary = session / a["dir"] / "summary.csv"
        if a["exit"] != "0" or not summary.exists():
            continue
        header, v = keyed_csv(summary)
        problems += named(header, f"{a['dir']}'s summary.csv", "calibration")
        rows.append((f"p_cap_s_run_{a['dir']}", f"{v.get('inferences_per_s')} inferences per second, rknn_run "
                                               f"{v.get('run_ms_mean')} ms, post {v.get('post_ms_mean')} ms, bind "
                                               f"{v.get('bind_ms_mean')} ms, NPU load {v.get('npu_load_mean')}%"))
        if a["measurement"] == "npu_raw":
            raw.append(Fraction(v["inferences_per_s"]))
    raw.sort()
    rows += [("P_cap_s", "missing" if value == "missing" else f"{float(value):.4f}"),
             ("p_cap_s_valid_runs", " ".join(name for name, _ in runs) or "none"),
             ("npu_raw_s_1c_median", f"{float(raw[len(raw) // 2] if len(raw) % 2 else (raw[len(raw) // 2 - 1] + raw[len(raw) // 2]) / 2):.4f}"
              if raw else "missing"),
             ("n_30", str(ss.m9_n30(value))),
             ("saturation_8ch_main", ss.m9_saturation(*ss.M9_H1_POINT, value))]
    outcome = None if value != "missing" else "P_cap,s is missing: no run of its session is valid (M9 §5)"
    return problems, value, outcome


def dry_run_problems(value, rows):
    """Why the session tool's schedule with this P_cap,s is not §4's; [] if it is."""
    runs = ss.m9_dry_run(value)
    n30 = ss.m9_n30(value)
    blocks = [ss.M9_H1_POINT] + ([(n30, "aux")] if n30 else [])
    want = [(arm, channels, condition, rep) for channels, condition in blocks for arm, rep in SCHEDULE]
    got = [(r[0], r[2], r[3], r[4]) for r in runs]
    rows += [("dry_run_runs", str(len(runs))),
             ("dry_run_order", " ".join(f"{a}{c}{'m' if cond == 'main' else 'a'}r{rep}" for a, c, cond, rep in got))]
    problems = []
    if got != want or len(runs) not in (6, 12):
        problems.append(f"the schedule is not §4's: {got}")
    for arm, phase, _, _, _, options, kind, _ in runs:
        if options != ["--variant", arm, "--model", ss.M9_MODEL] or kind != "m9" or phase != "m9_s":
            problems.append(f"a run of {arm} has the options {options}, run kind {kind}")
            break
    return problems


def evaluations(check_dir):
    """The results/check records that hold an evaluation of a model's detections against labels (m9_eval.csv or
    m9_bootstrap.csv whose header names a model's SHA-256): none may exist before freeze-m9 (M9 §8 step 3)."""
    out = []
    for name in ("m9_eval.csv", "m9_bootstrap.csv"):
        for f in sorted(Path(check_dir).glob(f"*/{name}")):
            if ss.read_header(f).get("model_sha256"):
                out.append(f"{f.parent.name}/{name}")
    return out


def tool_runs(check_dir):
    """Every run of the accuracy tool with a model in results/check: [(record, model, images, valid)]."""
    out = []
    for f in sorted(Path(check_dir).glob("*/pass.csv")):
        head, values = keyed_csv(f)
        if head.get("prereg_m9_commit"):
            out.append((f.parent.name, head.get("model", ""), values.get("images", ""), values.get("valid", "")))
    return out


def check(results, repo=REPO, m1_default=None, same_code=None, same_pc_tools=None, tests=None):
    """([(key, value)], passed) over the records under results (check/, calibration/, comparison/)."""
    results = Path(results)
    check_dir, calibration = results / "check", results / "calibration"
    rows, failed, commits, outcomes, starts = [], [], {}, [], {}

    def judge(key, problems):
        rows.append((key, "pass" if not problems else "FAIL: " + "; ".join(problems)))
        if problems:
            failed.append(key)

    def need(name):
        d = m6_checks.latest(check_dir, name)
        if d is None:
            raise Missing(f"no record in {check_dir} for {name}")
        rows.append((f"record_{name}", d.name))
        return d

    fixed = ss.m9_model_sha256(repo)
    model_file = Path(repo) / ss.M9_MODEL
    rows.append(("yolov8s_sha256_fixed", fixed or "none"))
    no_model = fixed is None
    if no_model:
        outcomes.append("no YOLOv8s model: its SHA-256 is not fixed in src/core/report.h; m9_s and the YOLOv8s pass "
                        "are not run (M9 §5, if the conversion failed, the runtime refused the model or its ONNX "
                        "file was not available)")

    # ---- unchanged arms ----
    d = need("m9_unchanged")
    try:
        with open(d / "objects.csv", encoding="utf-8") as f:
            lines = f.readlines()
        objects = list(csv.DictReader(line for line in lines if not line.startswith("#")))
        flags = [(d / f"flags_{b}.txt").read_text() for b in ("m9", "freeze_m8")]
        reference = ss.keyed((d / "reference.txt").read_text(encoding="utf-8"))
    except OSError as e:
        raise Missing(f"cannot read {d}: {e!r}") from None
    head_m9, dump_m9 = keyed_csv(d / "m9" / "dump.csv")
    _, dump_ref = keyed_csv(d / "freeze_m8" / "dump.csv")
    objects_head = {k: v for k, _, v in (line[2:].rstrip("\n").partition(": ") for line in lines
                                         if line.startswith("# "))}
    rows += [("code_commit", head_m9.get("code_commit", "")), ("objects_compared", str(len(objects)))]
    rows += [(f"object_{o['source']}", f"{o['sha256_m9']} (freeze-m8's build: {o['sha256_freeze_m8']})")
             for o in objects]
    commits["m9_unchanged dump"] = head_m9.get("code_commit", "")
    commits["m9_unchanged objects"] = objects_head.get("code_commit", "")
    judge("unchanged_arms", unchanged_problems(objects, flags[0], flags[1], dump_m9, dump_ref, reference)
          + named(objects_head, "m9_unchanged's objects.csv"))
    starts["m9_unchanged"] = ss.parse_utc(reference["start_time_utc"])

    d = need("m9_check_default")
    head, result = keyed_csv(d / "result.csv")
    commits["m9_check_default session"] = head.get("code_commit", "")
    problems = session_problems(head, result, "default", "m9_check_default's result.csv")
    default = run_dir(d, result, "m9_default", "C", 2)
    if default is None:
        problems.append("no valid default run")
    else:
        try:
            header, _ = keyed_csv(default / "summary.csv")
            commits[f"m9_check_default {default.name}"] = header.get("code_commit", "")
            problems += named(header, f"{default.name}'s summary.csv")
            env = json.loads((default / "env.json").read_text(encoding="utf-8"))
            m1_env = json.loads((Path(m1_default or Path(repo) / m2_checks.M1_DEFAULT_RUN) / "env.json")
                                .read_text(encoding="utf-8"))
            problems += m2_checks.default_problems(env, m1_env)
        except (OSError, ValueError) as e:
            problems.append(f"cannot read the default run or M1's: {e!r}")
    judge("default_path", problems)
    starts["m9_check_default"] = first_start(d)

    # ---- M8's tables, and the tests ----
    judge("m8_tables", m8_tables_problems(repo))
    if tests is None:
        rows.append(("tests", "not run here: python3 -m pytest tests -q, or --run-tests"))
    else:
        ok, line = tests()
        rows.append(("tests_result", line))
        judge("tests", [] if ok else ["the test suite does not pass"])

    # ---- the model ----
    if no_model:
        rows.append(("model", "not asked for: no YOLOv8s model"))
    else:
        problems = model_file_problems(repo, fixed)
        if model_file.exists() and ss.file_sha256(model_file) != fixed:
            problems.append(f"{ss.M9_MODEL} here does not have the fixed SHA-256")
        d = need("m9_model_rgb")
        more, head = model_record_problems(d, fixed, rows)
        commits["m9_model_rgb"] = head.get("code_commit", "")
        judge("model", problems + more)
        starts["m9_model_rgb"] = header_start(head)

        # ---- the arms with YOLOv8s ----
        d = need("m9_check_arms")
        head, result = keyed_csv(d / "result.csv")
        commits["m9_check_arms session"] = head.get("code_commit", "")
        problems = session_problems(head, result, "arms", "m9_check_arms's result.csv")
        with open(d / "runs.tsv", encoding="utf-8") as f:
            attempts = list(csv.DictReader(f, delimiter="\t"))
        rows.append(("m9_check_arms_invalid_attempts", " ".join(r["name"] for r in attempts if r["valid"] != "1") or "none"))
        for arm in ss.M9_ARMS:
            run = run_dir(d, result, "m9_check", arm, ss.M9_H1_POINT[0])
            if run is None:  # M9 §5: made once more by the session; invalid twice is recorded, and nothing changes
                outcomes.append(f"the 10 s run of {arm} with YOLOv8s at 8 channels was invalid twice (M9 §5): "
                                + "; ".join(r["reasons"] for r in attempts if r["variant"] == arm))
                continue
            header, _ = keyed_csv(run / "summary.csv")
            commits[f"m9_check_arms {run.name}"] = header.get("code_commit", "")
            problems += named(header, f"{run.name}'s summary.csv")
            if header.get("model_sha256") != fixed or header.get("variant") != arm:
                problems.append(f"{run.name}: its header has model {header.get('model_sha256')} and variant "
                                f"{header.get('variant')}")
        judge("arms_with_yolov8s", problems)
        starts["m9_check_arms"] = first_start(d)

    # ---- the frames ----
    d = need("m9_frames")
    frames_head, frames = keyed_csv(d / "m9_frames.csv")
    manifest_sha = frames.get("manifest_sha256", "")
    problems = named(frames_head, "m9_frames.csv")
    if frames.get("passed") != "1" or frames.get("manifest_images") != str(IMAGES):
        problems.append(f"the preparation did not pass on {IMAGES} images: {frames.get('problems')}")
    if not (d / "manifest.tsv").exists() or ss.file_sha256(d / "manifest.tsv") != manifest_sha:
        problems.append("manifest.tsv is not the file whose SHA-256 the record gives")
    rows += [("manifest_record", d.name), ("manifest_sha256", manifest_sha),
             ("manifest_rows_sha256", frames.get("manifest_rows_sha256", "")),
             ("frames_png_bytes_total", frames.get("png_bytes_total", ""))]
    pc_commits = {"m9_frames": frames_head.get("code_commit", "")}
    starts["m9_frames"] = header_start(frames_head)
    d = need("m9_frames_check")
    check_head, checked = keyed_csv(d / "m9_frames_check.csv")
    problems += named(check_head, "m9_frames_check.csv")
    if checked.get("passed") != "1" or checked.get("images_checked") != str(FIRST):
        problems.append(f"(a), (b) or the fill of (c) did not pass on the first {FIRST} images: (a) "
                        f"{checked.get('a_second_implementation_equal')}, (b) {checked.get('b_python_integer_loop_equal')}, "
                        f"fill {checked.get('c_fill_within_1_images')}, manifest {checked.get('manifest_problems')}")
    if check_head.get("manifest_sha256") != manifest_sha:
        problems.append("the check read another manifest than the frames' record's")
    rows += [("frames_back_conversion_mae_mean", checked.get("c_mae_mean", "")),
             ("frames_back_conversion_largest_difference", checked.get("c_largest_difference", ""))]
    pc_commits["m9_frames_check"] = check_head.get("code_commit", "")
    starts["m9_frames_check"] = header_start(check_head)
    d = need("m9_decode")
    decode_head, decoded = keyed_csv(d / "decode.csv")
    commits["m9_decode"] = decode_head.get("code_commit", "")
    problems += named(decode_head, "decode.csv")
    if decoded.get("valid") != "1" or decoded.get("images") != str(IMAGES) or decode_head.get("manifest_sha256") != manifest_sha:
        problems.append(f"the board did not decode all {IMAGES} PNGs of this manifest to its bytes: images "
                        f"{decoded.get('images')}, not the manifest's {decoded.get('images_not_the_manifests')}, "
                        f"{decoded.get('first_problem')}")
    judge("frames", problems)
    starts["m9_decode"] = header_start(decode_head)
    rows += [(f"pc_code_commit_{k}", v) for k, v in pc_commits.items()]
    judge("pc_tools", [f"{k}'s frame tools ({v}) differ from the checkout's" for k, v in pc_commits.items()
                       if not (same_pc_tools or pc_tools_same)(v)])

    # ---- the injection, and the tool's trial ----
    d = need("m9_inject")
    inject_head, injected = keyed_csv(d / "inject.csv")
    commits["m9_inject"] = inject_head.get("code_commit", "")
    with open(d / "inject_frames.csv", encoding="utf-8") as f:
        frame_rows = list(csv.DictReader(line for line in f if not line.startswith("#")))
    problems, outcome, c_twice = inject_verdict(injected, frame_rows)
    problems += named(inject_head, "inject.csv")
    if not inject_head.get("frame_descriptor", "").startswith(injected.get("decoder_descriptor", "?") + ";"):
        problems.append("the injected frame's descriptor is not the decoder's: "
                        f"{inject_head.get('frame_descriptor')!r} against {injected.get('decoder_descriptor')!r}")
    if outcome:
        outcomes.append(outcome)
    rows += [("frame_heap", inject_head.get("frame_heap", "")),
             ("frame_descriptor", inject_head.get("frame_descriptor", "")),
             ("decoder_descriptor", injected.get("decoder_descriptor", "")),
             ("inject_b_equal_frames", injected.get("b_equal_frames", "")),
             ("inject_c_equal_frames", injected.get("c_equal_frames", "")),
             ("inject_c_two_runs_equal_frames", injected.get("c_two_runs_equal_frames", "")),
             ("c_runs_twice_per_image", "yes" if c_twice else "no")]
    judge("injection", problems)
    starts["m9_inject"] = header_start(inject_head)
    for model in TRIALS:
        if model == "yolov8s" and no_model:
            rows.append(("trial_yolov8s", "not asked for: no YOLOv8s model (M9 §5)"))
            continue
        d = need(f"m9_trial_{model}")
        problems, head = trial_problems(d, model, ss.YOLOV8N_SHA256 if model == "yolov8n" else fixed, manifest_sha,
                                        c_twice, rows)
        commits[f"m9_trial_{model}"] = head.get("code_commit", "")
        if head.get("frame_heap") != inject_head.get("frame_heap") \
                or head.get("frame_descriptor") != inject_head.get("frame_descriptor"):
            problems.append("the trial's heap or descriptor is not the injection check's")
        judge(f"trial_{model}", problems)
        starts[f"m9_trial_{model}"] = header_start(head)
    before = evaluations(check_dir)
    judge("no_evaluation_before_the_freeze", [f"evaluated against labels before freeze-m9: {', '.join(before)}"]
          if before else [])
    runs = tool_runs(check_dir)
    rows.append(("accuracy_tool_runs_with_a_model", "; ".join(f"{r} ({m}, {n} images, valid {v})" for r, m, n, v in runs)
                 or "none"))
    judge("accuracy_tool_runs", [f"{r} ran {n} images, more than the first {FIRST}" for r, _, n, _ in runs
                                 if not n.isdigit() or int(n) > FIRST])

    # ---- P_cap,s, last, and the dry run ----
    value = "missing"
    if no_model:
        rows.append(("p_cap_s", "not asked for: no YOLOv8s model; P_cap,s is missing (M9 §5)"))
    else:
        sessions = sorted(s for s in calibration.glob(f"*_{ss.P_CAP_S}")
                          if s.is_dir() and re.fullmatch(ss.SESSION_NAME + ss.P_CAP_S, s.name))
        if not sessions:
            raise Missing(f"no session of P_cap,s in {calibration} (<UTC>_{ss.P_CAP_S})")
        session = sessions[-1]
        rows += [("record_p_cap_s", session.name), ("p_cap_s_sessions", " ".join(s.name for s in sessions))]
        problems, value, outcome = p_cap_problems(session, rows)
        model_line = (session / "model.sha256").read_text(encoding="utf-8").split()[:1] \
            if (session / "model.sha256").exists() else []
        if model_line != [fixed]:
            problems.append(f"the session's model is {model_line}, not the fixed {fixed}")
        if ss.M9_P_CAP_S is not None:  # once the amendment has put it in the session tool: the same session and value
            try:
                fixed_value, fixed_session = ss.m9_p_cap_s(root=calibration)
                if (fixed_value, fixed_session) != (value, session.name):
                    problems.append(f"M9_P_CAP_S names {fixed_session} with {fixed_value}, and the latest session is "
                                    f"{session.name} with {value}")
            except ss.Stop as e:
                problems.append(str(e))
        rows.append(("M9_P_CAP_S", repr(ss.M9_P_CAP_S)))
        for run in session.glob("*/summary.csv"):
            commits[f"p_cap_s {run.parent.name}"] = keyed_csv(run)[0].get("code_commit", "")
        if outcome:
            outcomes.append(outcome)
        judge("p_cap_s", problems)
        with open(session / "runs.tsv", encoding="utf-8") as f:
            times = [r["start_utc"] for r in csv.DictReader(f, delimiter="\t")]
        starts["p_cap_s"] = ss.parse_utc(min(times)) if times else None
        judge("dry_run", dry_run_problems(value, rows))

    # ---- the order of M9 §8 step 3, and one build ----
    rows += [(f"start_{n}", f"{t:%Y-%m-%dT%H:%M:%SZ}" if t else "none") for n, t in starts.items()]
    groups = [("m9_unchanged", "m9_check_default"), ("m9_model_rgb",), ("m9_check_arms",),
              ("m9_frames", "m9_frames_check", "m9_decode"), ("m9_inject", "m9_trial_yolov8n", "m9_trial_yolov8s"),
              ("p_cap_s",)]
    spans = [(g, [starts[n] for n in g if starts.get(n) is not None]) for g in groups]
    spans = [(g, min(t), max(t)) for g, t in spans if t]
    judge("order", [f"{' and '.join(b)} do not start after {' and '.join(a)}" for (a, _, last), (b, first, _)
                    in zip(spans, spans[1:]) if first <= last])
    judge("one_build", m6_checks.commit_problems(commits, same_code))
    rows.append(("outcomes", " | ".join(outcomes) or "none"))
    rows.append(("passed", "0" if failed else "1"))
    return rows, not failed


def pc_tools_same(commit):
    """Whether the frame tools at a PC record's commit equal the checkout's (git)."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        return False
    r = subprocess.run(["git", "-c", f"safe.directory={Path.cwd()}", "diff", "--quiet", commit, "HEAD", "--",
                        *PC_TOOLS], capture_output=True)
    return r.returncode == 0


def run_tests():
    """(passed, pytest's last line) of the whole test suite."""
    r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"], capture_output=True, text=True)
    lines = [line for line in r.stdout.splitlines() if line.strip()]
    return r.returncode == 0, lines[-1] if lines else f"exit {r.returncode}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", default="results")
    ap.add_argument("--out")
    ap.add_argument("--run-tests", action="store_true", help="also run the whole test suite (python3 -m pytest tests -q)")
    args = ap.parse_args(argv)
    try:
        rows, passed = check(args.results, tests=run_tests if args.run_tests else None)
    except (Missing, m6_checks.Missing, m8r.Unreadable, ss.Stop, KeyError, OSError, ValueError) as e:
        print(f"m9_checks: {e}", file=sys.stderr)
        return 2
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows([("key", "value")] + rows)  # quotes a value with a comma
    table = text.getvalue()
    print(table, end="")
    if args.out:
        now = dt.datetime.now(dt.timezone.utc)
        commit = dict(rows).get("code_commit", "")
        header = {"start_time_utc": f"{now:%Y-%m-%dT%H:%M:%SZ}", "prereg_v1_commit": ss.PREREG_V1_COMMIT,
                  "prereg_m9_commit": ss.PREREG_M9_COMMIT, "run_kind": "check", "code_commit": commit,
                  "measurement": "the checks of prereg/M9.md §8 step 3, judged from their records; not a run"}
        Path(args.out).write_text("".join(f"# {k}: {v}\n" for k, v in header.items()) + table, encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
