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
  the tests            "and the whole test suite passes": run here with --run-tests (python3 -m pytest tests -q);
                       without it the item fails, since nothing then shows that the suite passes.
  m9_image_tests       tools/m9_image_tests.py on the PC, in the evaluation image: the tests of the frame tools
                       and of the evaluation that need OpenCV or pycocotools, which the suite skips elsewhere, run
                       there with none of M9's skipped and no failure, from tools/ and tests/ equal to the checkout's.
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
  m9_inject            the board's `m9_accuracy inject`: "The injection" on 10 decoded frames, judged as §5 says,
                       (i) and (ii) over the 10 frames as §5 (ii)'s means are. Its heap is system-uncached-dma32
                       (§1), or one further down §5's order with, for each heap before it, an earlier m9_inject
                       record in that heap that did not complete (RGA refused its buffer).
  m9_trial_yolov8n, m9_trial_yolov8s
                       "The tool's trial": one run of the pass tool on the first 50 frames with each model and all
                       three arms, valid, with the guard's limit of 10; its dump.sha256 is what the passes'
                       determinism check compares with.
  m9_guard_yolov8n     the guard's exercise, added in stage 2 (§4's guard would otherwise first run inside a pass,
                       C's MAE against B being far below 10): the trial's run with YOLOv8n and --guard-mae 0, valid:
                       every image whose C tensor differs from B's shows the second prepare and, from the second
                       image on, the comparison with the previous image's B tensor, and is listed; no read is stale.
                       It shows that the guard's path runs on the board and what it records; it cannot show that a
                       stale read would be caught, and it decides nothing about a pass.
  m9_trial2_yolov8n, m9_trial2_yolov8s
                       the trial repeated with --compare-dump <trial>/dump, added in stage 2: valid, the tool
                       accepted the trial as its own, and it compared 50 images per arm. How many differ is reported
                       with no pass or fail: it is §1's determinism count (M4 §2.5) before the freeze, and the first
                       run of the comparison's own code on the board.
  p_cap_s              the latest results/calibration/<UTC>_p_cap_s with the protocol's settings (tools/m9_calib.sh):
                       P_cap,s, the median inferences per second of its valid --with-post runs, or that it is
                       missing; n_30 and the saturation labels from it.
  the dry run          made here from the session tool's schedule (stream_session.m9_dry_run) with that P_cap,s:
                       m9_s's runs are §4's, H1's point first, B->C, C->B, B->C in each block, each with the YOLOv8s
                       model and run kind m9.
What M9 §5 answers is an outcome, reported and not a failure of the checks: no YOLOv8s model, when the amendment
says so and why (stream_session.M9_NO_MODEL: the conversion failed, the runtime refused the model, its ONNX file was
not available, or its outputs are not the nine of YOLOv8n's export; its checks, its trials and P_cap,s are then not
asked for), a 10 s run of an arm invalid twice, P_cap,s missing, an RGA3 that is not the same from run to run with
the injection's fallback criterion met (the passes then run C twice per image). A defect is a failure: an unchanged
arm changed, M8's tables not reproduced, a test failing, the two implementations of the rule differing, the frames'
checks failing, the injection failing for B, or for C with C equal to itself. A model whose SHA-256 is not fixed
while M9_NO_MODEL says nothing is a failure too: the conversion comes first.
The values the amendment of §8 step 4 fixes (tools/m9_fixed.py) are compared with the records once they are set:
P_cap,s and its session, the manifest's SHA-256, the heap and the descriptor of the injected frame, whether C runs
twice, and each trial's dump. "fixed_values_unset" lists those not set yet, and "ready_for_the_freeze" is 1 when
every check passed and none is unset.
No detection from an M9 frame is evaluated against labels before freeze-m9: a results/check record with an
m9_eval.csv or m9_bootstrap.csv of a model's detections is a failure, and every run of the accuracy tool with a model
is listed: a record with a pass.csv, and one with a pass_started.csv and none, a run that started and did not end.
Every record must name prereg-m9 (prereg_m9_commit, prereg-m9's commit) and be of its run kind (check; calibration for
P_cap,s). The board's records must come from one build. The build is what the board compiled and ran: the sources of
CMakeLists.txt's targets, the session tool with the modules it imports, and the checks' scripts. So each board record
names the same commit, a full commit and not "-dirty", and at that commit src/, tools/, tests/ and CMakeLists.txt
equal those of the checkout this tool runs in, as its files are now, with no untracked file among them, apart from
the files that no board record runs: tools/m9_fixed.py, which holds only the amendment's values (tests/test_m9.py
checks that it holds nothing else), and PC_ONLY below, the PC's tools (this judge, the report, the rule, the
evaluation, the frame tools, the model check, the tests in the image, the order check, tools/eval/) and the Python
tests; tests/test_m9_checks.py checks that nothing the board runs for M9 imports or calls one of them. A later fix to
one of those changes no board record. M9 §9 has the measurements that a change affects redone, and §5 has P_cap,s
measured once, and again only if a change affects it: a judge that asked for every board record again after a fix
to itself would ask for what §5 rules out. The row pc_only_files_changed_since_the_records lists the files of PC_ONLY
that differ between the records' commit and the checkout, for the amendment to name. So the C++ objects, the session
tool and the checks' scripts are those of the records, and the judge can be run again, as it must be, after the
amendment has put its values in tools/m9_fixed.py. P_cap,s is measured with that build, last. The PC's records name
their own commits and must come from a clean tree (code_status clean: a run with tools/eval/pc_run.py's
--allow-dirty is not one of the checks); their frame tools must equal the checkout's (for the tests in the
evaluation image: all of tools/ and tests/, tools/m9_fixed.py apart). Git is asked in this file's repository,
whatever the working directory. The order of §8 step 3 is checked on the records' start times.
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
import m9_report as m9r  # noqa: E402  (the NPU's load of a run of calib_npu, as the report prints it)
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
PC_TEST_PATHS = ("tools", "tests")  # what the tests in the evaluation image ran
# The files under the registered paths that no board record runs (the module's docstring, "one build"): the PC's
# tools and the Python tests. Each is a file, a directory with everything under it, or a glob of one directory's
# files. tests/test_m9_checks.py checks that nothing the board runs for M9 imports or calls one of them.
PC_ONLY = ("tools/m9_checks.py", "tools/m9_report.py", "tools/m9_rules.py", "tools/m9_coco.py", "tools/m9_prep.py",
           "tools/m9_prep_check.py", "tools/m9_model_check.py", "tools/m9_image_tests.py",
           "tools/check_prereg_order.py", "tools/eval", "tests/*.py")
HEAPS = ("system-uncached-dma32", "system-dma32", "cma")  # M9 §1, §5: the injected frame's heap, in §5's order
TRIALS = ss.M9_MODELS
GUARD_MAE = "10"  # §4: the guard's limit, as the accuracy tool's header writes it (%.17g)
IMAGE_TEST_MODULES = ("test_m9_prep", "test_m9_coco", "test_m4_prep", "test_m4_coco")  # tools/m9_image_tests.py
IMAGE_TEST_NO_SKIP = ("test_m9_prep", "test_m9_coco")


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


def pc_clean(header, where):
    """Why a record of tools/eval/pc_run.py is not from a clean tree ([] if it is): its code_status must be clean. A
    run with --allow-dirty, from tracked files that differ from the commit the record names or with untracked files
    under tools/ or tests/, is for development and is not one of the checks."""
    status = header.get("code_status")
    return [] if status == "clean" else [f"{where}: the PC's code was {status!r}, not clean (a run from a tree that "
                                         "differs from its commit is not one of the checks)"]


def heap_problems(check_dir, record, heap):
    """M9 §1, §5: why the injection check's heap is not the one §5 gives; [] if it is. It is system-uncached-dma32,
    or one further down §5's order (HEAPS) when, for each heap before it, an m9_inject record earlier than this one
    was made in that heap and did not complete (complete 0: the tool writes its record before the first prepare,
    and RGA refusing the buffer ends it there)."""
    if heap not in HEAPS:
        return [f"the injected frame's heap is {heap!r}, not one of §5's ({', '.join(HEAPS)})"]
    tried = {}
    for d in sorted(Path(check_dir).glob("*_m9_inject")):
        if d.is_dir() and re.fullmatch(ss.SESSION_NAME + "m9_inject", d.name) and d.name < Path(record).name:
            try:
                head, values = keyed_csv(d / "inject.csv")
            except (Missing, OSError, ValueError, KeyError):
                continue
            if values.get("complete") == "0":
                tried.setdefault(head.get("frame_heap"), d.name)
    return [f"the injected frame's heap is {heap}, and no earlier m9_inject record shows that {h} did not work "
            f"(complete 0): §1's heap is {HEAPS[0]} unless §5 moves it, in the order {', '.join(HEAPS)}"
            for h in HEAPS[:HEAPS.index(heap)] if h not in tried]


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
    if head.get("guard_mae") != GUARD_MAE:
        problems.append(f"the trial's guard limit is {head.get('guard_mae')!r}, not §4's {GUARD_MAE}")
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


def tensor_rows(path):
    """The rows of a pass's tensors.tsv as dicts."""
    try:
        with open(path, encoding="utf-8") as f:
            return list(csv.DictReader((line for line in f if not line.startswith("# ")), delimiter="\t"))
    except OSError as e:
        raise Missing(f"cannot read {path}: {e!r}") from None


def guard_problems(d, manifest_sha, c_twice, rows):
    """Why a record is not the guard's exercise (the module's docstring): the trial's run with YOLOv8n and
    --guard-mae 0. tensors.tsv has, per image, C's MAE against B (mae_c), what the guard did (guard: none, or listed),
    the MAE of C's second prepare (mae_c_again) and that of C's first tensor against the previous image's B tensor
    (mae_c_prev_b), and the same for C's second run when the pass ran C twice (§5 (iii)). A stale read would have
    made the pass invalid (§4)."""
    head, values = keyed_csv(d / "pass.csv")
    problems = named(head, f"{d.name}'s pass.csv")
    if head.get("model") != "yolov8n" or head.get("model_sha256") != ss.YOLOV8N_SHA256:
        problems.append(f"the exercise's model is {head.get('model')} {head.get('model_sha256')}, not YOLOv8n")
    if head.get("guard_mae") != "0":
        problems.append(f"the exercise's guard limit is {head.get('guard_mae')!r}, not 0 (--guard-mae 0)")
    if values.get("valid") != "1" or values.get("images") != str(FIRST) or head.get("images_planned") != str(FIRST):
        problems.append(f"not a valid pass over the first {FIRST} frames (valid {values.get('valid')}, images "
                        f"{values.get('images')}): {values.get('reason')}")
    if manifest_sha and head.get("manifest_sha256") != manifest_sha:
        problems.append("the exercise's manifest is not the frames' record's")
    if head.get("c_twice") != ("yes" if c_twice else "no"):
        problems.append(f"the exercise ran with c_twice {head.get('c_twice')!r}, and the passes' is "
                        f"{'yes' if c_twice else 'no'}")
    table = tensor_rows(d / "tensors.tsv")
    if len(table) != FIRST:
        problems.append(f"tensors.tsv has {len(table)} rows, not {FIRST}")
    lanes = [("c", "mae_c", "guard", "mae_c_again", "mae_c_prev_b")]
    if c_twice:
        lanes.append(("c2", "mae_c2", "guard_c2", "mae_c2_again", "mae_c2_prev_b"))
    for lane, mae, guard, again, previous in lanes:
        through = 0
        for i, r in enumerate(table):
            image = r.get("image_id", f"row {i}")
            try:
                differs = float(r[mae]) > 0
                if differs:
                    float(r[again])  # the second prepare's MAE is there, as a number
                    if i > 0:
                        float(r[previous])
            except (KeyError, TypeError, ValueError):
                problems.append(f"image {image}, {lane}: C's tensor differs from B's, and the row lacks the second "
                                "prepare's MAE" + (" or the previous image's" if i > 0 else ""))
                continue
            if not differs:
                if r.get(guard) != "none":
                    problems.append(f"image {image}, {lane}: the tensors are equal, and the guard says {r.get(guard)!r}")
                continue
            through += 1
            if r.get(guard) != "listed":
                problems.append(f"image {image}, {lane}: C's tensor differs from B's, and the guard says "
                                f"{r.get(guard)!r}, not listed")
            if i == 0 and r.get(previous):
                problems.append(f"image {image}, {lane}: the first image has a comparison with a previous one")
        rows.append((f"guard_exercise_images_through_the_guard_{lane}", f"{through} of {len(table)}"))
        if not through:
            problems.append(f"{lane}: no image's tensor differs from B's, so nothing went through the guard")
        if values.get(f"images_above_guard_{lane}") != str(through):
            problems.append(f"{lane}: pass.csv lists {values.get(f'images_above_guard_{lane}')} images, and tensors.tsv "
                            f"has {through} that went through the guard")
    return problems, head


def trial2_problems(d, model, trial, trial_values, arms, rows):
    """Why a record is not the trial repeated with --compare-dump <trial>/dump (the module's docstring). trial: the
    trial's record directory; trial_values: its pass.csv's rows; arms: the trial's arms."""
    head, values = keyed_csv(d / "pass.csv")
    problems = named(head, f"{d.name}'s pass.csv")
    if values.get("valid") != "1" or values.get("images") != str(FIRST) or head.get("images_planned") != str(FIRST):
        problems.append(f"not a valid pass over the first {FIRST} frames (valid {values.get('valid')}, images "
                        f"{values.get('images')}): {values.get('reason')}")
    compared = values.get("dump_compared_with", "none")
    if compared == "none" or Path(compared.replace("\\", "/")).parent.name != trial.name:
        problems.append(f"the dump compared with is {compared!r}, not {trial.name}'s")
    if head.get("compare_dump_sha256") != trial_values.get("sha256_dump_sha256") \
            or not trial_values.get("sha256_dump_sha256"):
        problems.append("the header's compare_dump_sha256 is not the SHA-256 of the trial's dump.sha256")
    if head.get("guard_mae") != GUARD_MAE:
        problems.append(f"its guard limit is {head.get('guard_mae')!r}, not §4's {GUARD_MAE}")
    for arm in arms:
        if values.get(f"dump_images_compared_{arm}") != str(FIRST):
            problems.append(f"arm {arm}: {values.get(f'dump_images_compared_{arm}')} images compared, not {FIRST}")
    rows.append((f"trial2_{model}_dump_images_differing",
                 ", ".join(f"{arm} {values.get(f'dump_images_differing_{arm}')}" for arm in arms)
                 + f" of {FIRST} (no pass or fail: §1's determinism count before the freeze)"))
    return problems, head


def image_tests_problems(d, rows):
    """Why a record is not tools/m9_image_tests.py's with every test passed and none of M9's skipped."""
    head, values = keyed_csv(d / "m9_image_tests.csv")
    problems = named(head, f"{d.name}'s m9_image_tests.csv")
    for module in IMAGE_TEST_MODULES:
        run, failed = values.get(f"tests_{module}", "0"), (values.get(f"failures_{module}"), values.get(f"errors_{module}"))
        skipped = values.get(f"skipped_{module}")
        if not run.isdigit() or int(run) == 0 or failed != ("0", "0"):
            problems.append(f"{module}: {run} tests, {failed[0]} failures, {failed[1]} errors")
        if module in IMAGE_TEST_NO_SKIP and skipped != "0":
            problems.append(f"{module}: {skipped} tests skipped in the evaluation image "
                            f"({values.get(f'skipped_names_{module}')})")
    if values.get("passed") != "1":
        problems.append(f"the record does not say passed,1: {values.get('problems')}")
    exit_text = (d / "exit.txt").read_text(encoding="utf-8") if (d / "exit.txt").exists() else ""
    if ss.keyed(exit_text).get("exit_code") != "0":
        problems.append(f"the tool's exit code is {ss.keyed(exit_text).get('exit_code')!r}, not 0 (exit.txt)")
    rows.append(("tests_in_the_evaluation_image_result",
                 "; ".join(f"{m}: {values.get(f'tests_{m}')} run, {values.get(f'skipped_{m}')} skipped"
                           for m in IMAGE_TEST_MODULES)))
    return problems, head


def fixed_values(found, model_checks):
    """The amendment's values (tools/m9_fixed.py, through stream_session) against the checks' records: (why a value
    that is set is not the records', the names of those not set yet). found: {"manifest", "heap", "descriptor",
    "c_twice", "dump": {model: SHA-256}} as the records give them. P_cap,s's constant is compared where its session
    is judged; here only whether it is set. With no YOLOv8s model, its values are not asked for."""
    problems, unset = [], []
    pairs = [("M9_MANIFEST_SHA256", ss.M9_MANIFEST_SHA256, found["manifest"]),
             ("M9_FRAME_HEAP", ss.M9_FRAME_HEAP, found["heap"]),
             ("M9_FRAME_DESCRIPTOR", ss.M9_FRAME_DESCRIPTOR, found["descriptor"]),
             ("M9_C_TWICE", ss.M9_C_TWICE, found["c_twice"])]
    pairs += [(f"M9_DUMP_SHA256[{m!r}]", ss.M9_DUMP_SHA256.get(m), found["dump"].get(m)) for m in TRIALS
              if m == "yolov8n" or model_checks]
    for name, fixed, record in pairs:
        if fixed is None:
            unset.append(name)
        elif fixed != record:
            problems.append(f"{name} is {fixed!r}, and the checks' records give {record!r}")
    if model_checks and ss.M9_P_CAP_S is None:
        unset.append("M9_P_CAP_S")
    return problems, unset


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
        times = [f"{label} {v[k]} ms" for label, k in (("rknn_run", "run_ms_mean"), ("post", "post_ms_mean"),
                                                        ("bind", "bind_ms_mean")) if v.get(k)]  # a raw run has no post
        loads = m9r.calib_loads(session / a["dir"], a["cores"])  # from samples.csv: summary.csv has no mean of three
        rows.append((f"p_cap_s_run_{a['dir']}", ", ".join(
            [f"{v.get('inferences_per_s', 'no rate')} inferences per second", *times,
             f"NPU load of cores 0 / 1 / 2 {loads} %" if loads else "NPU load not sampled"])))
        if a["measurement"] == "npu_raw" and a["cores"] == "1":  # the raw rate on 1 core (M9 §3)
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
    """The results/check records that hold an evaluation against labels of detections that are not synthetic
    (m9_eval.csv or m9_bootstrap.csv whose header's model_sha256 is not the word none, which is what tools/m9_coco.py
    writes for synthetic detections and for nothing else): none may exist before freeze-m9 (M9 §8 step 3)."""
    out = []
    for name in ("m9_eval.csv", "m9_bootstrap.csv"):
        for f in sorted(Path(check_dir).glob(f"*/{name}")):
            if ss.read_header(f).get("model_sha256") != "none":
                out.append(f"{f.parent.name}/{name}")
    return out


def tool_runs(check_dir):
    """Every run of the accuracy tool with a model in results/check: [(record, model, images, valid, ended)]. A
    record with a pass.csv is a run that ended: its images and whether it was valid. A record with a
    pass_started.csv and no pass.csv is a run that started and did not end (the tool was killed, a backend died,
    the board reset): images is then the number it planned, valid "0". M9 §8 step 3 has the amendment list every
    such run."""
    out = []
    for d in sorted(p for p in Path(check_dir).iterdir() if p.is_dir()):
        if (d / "pass.csv").exists():
            head, values = keyed_csv(d / "pass.csv")
            run = (d.name, head.get("model", ""), values.get("images", ""), values.get("valid", ""), True)
        elif (d / ss.M9_PASS_STARTED).exists():
            head, _ = keyed_csv(d / ss.M9_PASS_STARTED)
            run = (d.name, head.get("model", ""), head.get("images_planned", ""), "0", False)
        else:
            continue
        if head.get("prereg_m9_commit"):
            out.append(run)
    return out


def check(results, repo=REPO, m1_default=None, same_code=None, same_pc_tools=None, tests=None, same_pc_tests=None,
          pc_only=None):
    """([(key, value)], passed) over the records under results (check/, calibration/, comparison/). same_code,
    same_pc_tools, same_pc_tests: whether a commit's code equals the checkout's (code_same, pc_tools_same,
    pc_tests_same in repo unless a test gives others); pc_only: the files of PC_ONLY that differ between a commit
    and the checkout (pc_only_changed unless a test gives another); tests: run_tests, or None when the suite is not
    run here, which fails."""
    results = Path(results)
    same_code = same_code or (lambda commit: code_same(commit, repo))
    same_pc_tools = same_pc_tools or (lambda commit: pc_tools_same(commit, repo))
    same_pc_tests = same_pc_tests or (lambda commit: pc_tests_same(commit, repo))
    pc_only = pc_only or (lambda commit: pc_only_changed(commit, repo))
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
    rows += [("yolov8s_sha256_fixed", fixed or "none"), ("M9_NO_MODEL", repr(ss.M9_NO_MODEL))]
    no_model = ss.M9_NO_MODEL is not None  # §5: the amendment says that there is none, and why
    model_checks = not no_model and fixed is not None  # the model's checks, its trials and P_cap,s are asked for
    if no_model:
        outcomes.append(f"no YOLOv8s model (M9 §5; M9_NO_MODEL: {ss.M9_NO_MODEL}): m9_s and the YOLOv8s pass are not "
                        "run, and M9-H1's verdicts and M9-H2's secondary ones are indeterminate (no model)")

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
    if tests is None:  # §8 step 3: "and the whole test suite passes"; unshown, it is not a pass
        judge("tests", ["the whole test suite was not run here (--run-tests): nothing shows that it passes"])
    else:
        ok, line = tests()
        rows.append(("tests_result", line))
        judge("tests", [] if ok else ["the test suite does not pass"])
    d = need("m9_image_tests")
    problems, tests_head = image_tests_problems(d, rows)
    rows.append(("pc_code_commit_m9_image_tests", tests_head.get("code_commit", "")))
    problems += pc_clean(tests_head, "m9_image_tests.csv")
    if not same_pc_tests(tests_head.get("code_commit", "")):
        problems.append(f"the tests ran from tools/ and tests/ ({tests_head.get('code_commit')}) that differ from the "
                        "checkout's")
    judge("tests_in_the_evaluation_image", problems)

    # ---- the model ----
    if no_model:
        rows.append(("model", "not asked for: no YOLOv8s model (M9 §5)"))
        d = m6_checks.latest(check_dir, "m9_model_rgb")  # what a check of the model showed, if one was made
        if d is not None and (d / "outputs.csv").exists():
            rows += [("record_m9_model_rgb", d.name),
                     ("yolov8s_output_dims", " ".join(o["dims"] for o in ss.read_csv(d / "outputs.csv")[1]))]
    elif fixed is None:
        judge("model", [f"the YOLOv8s model's SHA-256 is not fixed in src/core/report.h, and M9_NO_MODEL "
                        f"({ss.M9_FIXED_FILE}) does not say that there is no model: the conversion of §8 step 2 comes "
                        "first, or the amendment's value with the reason (M9 §5)"])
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
    judge("pc_tools", pc_clean(frames_head, "m9_frames.csv") + pc_clean(check_head, "m9_frames_check.csv")
          + [f"{k}'s frame tools ({v}) differ from the checkout's" for k, v in pc_commits.items()
             if not same_pc_tools(v)])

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
    problems += heap_problems(check_dir, d, inject_head.get("frame_heap", ""))
    rows += [("frame_heap", inject_head.get("frame_heap", "")),
             ("frame_descriptor", inject_head.get("frame_descriptor", "")),
             ("decoder_descriptor", injected.get("decoder_descriptor", "")),
             ("inject_b_equal_frames", injected.get("b_equal_frames", "")),
             ("inject_c_equal_frames", injected.get("c_equal_frames", "")),
             ("inject_c_two_runs_equal_frames", injected.get("c_two_runs_equal_frames", "")),
             ("c_runs_twice_per_image", "yes" if c_twice else "no")]
    judge("injection", problems)
    starts["m9_inject"] = header_start(inject_head)
    dumps = {}

    def same_frame(head, what):
        if head.get("frame_heap") != inject_head.get("frame_heap") \
                or head.get("frame_descriptor") != inject_head.get("frame_descriptor"):
            return [f"{what}'s heap or descriptor is not the injection check's"]
        return []

    for model in TRIALS:
        if model == "yolov8s" and not model_checks:
            rows += [("trial_yolov8s", "not asked for: no YOLOv8s model (M9 §5)"),
                     ("trial2_yolov8s", "not asked for: no YOLOv8s model (M9 §5)")]
            continue
        d = need(f"m9_trial_{model}")
        problems, head = trial_problems(d, model, ss.YOLOV8N_SHA256 if model == "yolov8n" else fixed, manifest_sha,
                                        c_twice, rows)
        commits[f"m9_trial_{model}"] = head.get("code_commit", "")
        judge(f"trial_{model}", problems + same_frame(head, "the trial"))
        starts[f"m9_trial_{model}"] = header_start(head)
        trial_values = keyed_csv(d / "pass.csv")[1]
        dumps[model] = trial_values.get("sha256_dump_sha256", "")
        again = need(f"m9_trial2_{model}")
        problems, head2 = trial2_problems(again, model, d, trial_values, (head.get("arms") or "").split(), rows)
        commits[f"m9_trial2_{model}"] = head2.get("code_commit", "")
        for key in ("model_sha256", "manifest_sha256", "arms", "c_twice"):
            if head2.get(key) != head.get(key):
                problems.append(f"its {key} is not the trial's")
        if header_start(head2) is not None and header_start(head) is not None and header_start(head2) <= header_start(head):
            problems.append("it does not start after the trial")
        judge(f"trial2_{model}", problems + same_frame(head2, "the second trial"))
        starts[f"m9_trial2_{model}"] = header_start(head2)
    d = need("m9_guard_yolov8n")
    problems, head = guard_problems(d, manifest_sha, c_twice, rows)
    commits["m9_guard_yolov8n"] = head.get("code_commit", "")
    judge("guard_exercise", problems + same_frame(head, "the exercise"))
    starts["m9_guard_yolov8n"] = header_start(head)
    before = evaluations(check_dir)
    judge("no_evaluation_before_the_freeze", [f"evaluated against labels before freeze-m9: {', '.join(before)}"]
          if before else [])
    runs = tool_runs(check_dir)
    rows.append(("accuracy_tool_runs_with_a_model",
                 "; ".join(f"{r} ({m}, {n} images, valid {v})" if ended else
                           f"{r} ({m}, started and did not end, {n} images planned)" for r, m, n, v, ended in runs)
                 or "none"))
    judge("accuracy_tool_runs", [f"{r} ran {n} images, more than the first {FIRST}" if ended else
                                 f"{r} planned {n} images, more than the first {FIRST}" for r, _, n, _, ended in runs
                                 if not n.isdigit() or int(n) > FIRST])

    # ---- P_cap,s, last, and the dry run ----
    value = "missing"
    if not model_checks:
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
              ("m9_frames", "m9_frames_check", "m9_decode"),
              ("m9_inject", "m9_trial_yolov8n", "m9_trial_yolov8s", "m9_guard_yolov8n", "m9_trial2_yolov8n",
               "m9_trial2_yolov8s"),
              ("p_cap_s",)]
    spans = [(g, [starts[n] for n in g if starts.get(n) is not None]) for g in groups]
    spans = [(g, min(t), max(t)) for g, t in spans if t]
    judge("order", [f"{' and '.join(b)} do not start after {' and '.join(a)}" for (a, _, last), (b, first, _)
                    in zip(spans, spans[1:]) if first <= last])
    judge("one_build", m6_checks.commit_problems(commits, same_code))
    changed = pc_only(head_m9.get("code_commit", ""))
    rows += [("one_build_compares", f"the board records' commit against this checkout's files in "
                                    f"{', '.join(ss.M9_CODE_PATHS)}, apart from {ss.M9_FIXED_FILE} and the files no "
                                    f"board record runs ({', '.join(PC_ONLY)})"),
             ("pc_only_files_changed_since_the_records", "git cannot say" if changed is None else
              " ".join(changed) or "none")]

    # ---- the amendment's values against the records ----
    problems, unset = fixed_values({"manifest": manifest_sha, "heap": inject_head.get("frame_heap"),
                                    "descriptor": inject_head.get("frame_descriptor"), "c_twice": c_twice,
                                    "dump": dumps}, model_checks)
    judge("fixed_values", problems)
    rows += [("fixed_values_unset", " ".join(unset) or "none"), ("outcomes", " | ".join(outcomes) or "none"),
             ("passed", "0" if failed else "1"), ("ready_for_the_freeze", "0" if failed or unset else "1")]
    return rows, not failed


def git(repo, *args):
    """(exit code, output) of git in a repository, whatever the working directory; (None, the error) when git
    cannot be run."""
    top = Path(repo).resolve().as_posix()
    try:
        r = subprocess.run(["git", "-C", top, "-c", f"safe.directory={top}", *args], capture_output=True, text=True)
    except OSError as e:
        return None, repr(e)
    return r.returncode, r.stdout


def pathspecs(paths, apart=()):
    """Git pathspecs for paths without those of apart, both from the repository's top, so that they mean the same
    from any working directory; a path with a "*" is a glob of one directory's files."""
    def spec(path, *magic):
        return f":({','.join(magic + (('glob',) if '*' in path else ()))}){path}"
    return [spec(p, "top") for p in paths] + [spec(p, "top", "exclude") for p in apart]


def git_same(commit, paths, repo=REPO, apart=(ss.M9_FIXED_FILE,)):
    """Whether the files under paths at a commit equal the checkout's as they are now (the working tree), with no
    untracked file among them, those of apart left out: tools/m9_fixed.py (the module's docstring) unless given."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        return False
    specs = pathspecs(paths, apart)
    code, _ = git(repo, "diff", "--quiet", commit, "--", *specs)
    if code != 0:
        return False
    code, status = git(repo, "status", "--porcelain", "--untracked-files=all", "--", *specs)
    return code == 0 and not any(line.startswith("??") for line in status.splitlines())


def code_same(commit, repo=REPO):
    """One build (the module's docstring): whether the code the board compiled and ran at the records' commit is the
    checkout's: the registered paths without tools/m9_fixed.py and without PC_ONLY."""
    return git_same(commit, ss.M9_CODE_PATHS, repo, (ss.M9_FIXED_FILE, *PC_ONLY))


def pc_only_changed(commit, repo=REPO):
    """The files of PC_ONLY that differ between a commit and the checkout as its files are now, untracked ones among
    them, sorted; None when git cannot say."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        return None
    specs = pathspecs(PC_ONLY)
    code, changed = git(repo, "diff", "--name-only", commit, "--", *specs)
    if code != 0:
        return None
    code, status = git(repo, "status", "--porcelain", "--untracked-files=all", "--", *specs)
    if code != 0:
        return None
    untracked = [line[3:].strip().strip('"') for line in status.splitlines() if line.startswith("??")]
    return sorted({line.strip() for line in changed.splitlines() if line.strip()} | set(untracked))


def pc_tests_same(commit, repo=REPO):
    """Whether tools/ and tests/ at the commit of the tests' record in the evaluation image are the checkout's."""
    return git_same(commit, PC_TEST_PATHS, repo)


def pc_tools_same(commit, repo=REPO):
    """Whether the frame tools at a PC record's commit equal the checkout's (git)."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        return False
    code, _ = git(repo, "diff", "--quiet", commit, "HEAD", "--", *pathspecs(PC_TOOLS))
    return code == 0


def run_tests():
    """(passed, pytest's last line) of the whole test suite."""
    r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"], capture_output=True, text=True)
    lines = [line for line in r.stdout.splitlines() if line.strip()]
    return r.returncode == 0, lines[-1] if lines else f"exit {r.returncode}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", default="results")
    ap.add_argument("--out")
    ap.add_argument("--run-tests", action="store_true",
                    help="run the whole test suite (python3 -m pytest tests -q): without it the tests' item fails")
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
