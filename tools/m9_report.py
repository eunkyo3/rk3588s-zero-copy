#!/usr/bin/env python3
"""M9's tables and verdicts (prereg/M9.md §2, §3 and §6) from the records of its sweep m9_s (B and C with the YOLOv8s
model at H1's point and at the 30 fps point), of P_cap,s's session, and of the accuracy passes of m9_acc with their
evaluation on the PC.

The runs that count (§4): in m9_s, per repetition, point and arm, the valid run of the session that completed the
repetition (an invalid ×2 run counts as missing); in m9_acc, per model, the valid pass. A session that
stream_session.M9_SUPERSEDED names (§5, §9) never counts: its runs are listed in a section of their own. P_cap,s is
stream_session.m9_p_cap_s's: the amendment's value (M9_P_CAP_S), which its session's records must give.
  - M9-H1 (§2): B and C are the means of process CPU over the runs that count at 8 channels main, in exact arithmetic
    on the records' decimal values. Spec-literal: adopted if (B − C) / B ≥ 0.25, else rejected. Practical: the same,
    except indeterminate if some channel's inference rate is below 4.75 fps in a run that counts of either arm, and
    indeterminate (saturated) if 40 > 0.8 × P_cap,s or P_cap,s is missing, the latter label when both apply. Fewer
    than 3 runs that count of an arm: the spec-literal verdict uses those that exist and is flagged, and the practical
    one is indeterminate; none at all: both are indeterminate (HYPOTHESES.md's "Verdicts"). No YOLOv8s model (§5,
    stream_session.M9_NO_MODEL, which the amendment sets with the reason): both are indeterminate (no model). Mixed:
    B − C has the opposite sign on system CPU with the idle baseline subtracted, from /proc/stat or from
    /proc/schedstat. The report names the rule that decided each verdict that is neither adopted nor rejected.
  - M9-H2 (§2), from the YOLOv8n pass, and the same rules on the YOLOv8s pass as secondary verdicts: D and the other
    differences are tools/m9_coco.py's, in percentage points, unrounded, and the rule is tools/m9_rules.py's, the
    one the evaluation calls. The pass invalid ×2: both verdicts indeterminate; no injection (§5,
    stream_session.M9_NO_INJECTION): indeterminate (no injection); for YOLOv8s, no model: indeterminate (no model).
  - The passes (§4): every record results/m9/<UTC>_m9_pass_<model> in which a pass started is an attempt, in the
    order of their names. A pass started when its record has pass_started.csv, which the board's tool writes and
    flushes to the disk just before the first image (or a pass.csv); a record without either is of a run that could
    not start and is no attempt. An attempt without pass.csv ended abnormally (the tool was killed, a backend died,
    the board reset): it is invalid. The first valid attempt is the valid pass; two invalid attempts before one is
    valid make the pass invalid ×2, which is missing; what comes after either does not count. Not counted at all:
    a record that stream_session.M9_PASS_SUPERSEDED names (a pass superseded after a defect, or an invalid pass
    whose cause was a departure of the tool from §1 or §4, which is a defect and does not count toward ×2; the
    amendment names them), listed in a section of their own, and a pass of another run kind.
  - The registered pass (§1, §5, §8 step 4): an attempt's header must show its model's SHA-256 (the model is the
    one in the record's name) and every value the amendment fixed (stream_session.m9_fixed_values: the manifest's
    SHA-256, the heap and descriptor of the injected frame, whether C runs twice, the trial's dump it compared with),
    and its code must be the frozen code (§8 step 2, §9; stream_session.m9_pass_code_problem): the commit the
    board's tool was built at, a full commit, with src/, tools/, tests/ and CMakeLists.txt equal to those of
    freeze-m9's commit, by git in this repository; a comparison git cannot make counts as a difference.
    An attempt that differs, or one made while a value is not fixed, is not the registered pass: a defect (§5),
    reported as such, not counted as an invalid pass, and the model's verdicts are "no verdict" until an amendment
    supersedes it.
  - §5's check that results trigger: with YOLOv8n, AP_B below 15.0 or |AP_C − AP_B| above 5 (tools/m9_rules.py);
    whether it fired is reported with the unrounded values, as triggered by results; it voids nothing.
  - §4's order overall: m9_s, then the YOLOv8n pass, then the YOLOv8s pass, shown with the times;
    tools/check_prereg_order.py checks it.
  - §6's tables: m9_s per point and arm with §3's values; the paired differences C − B (a descriptive 95% t interval,
    df = pairs − 1, none below 2 pairs); next to them, across sessions and labelled so, M1's, M6's and M7's B and C with
    YOLOv8n at the same points (M7's at 5 channels × 30 fps only if n_30 = 5; M1's at every n_30); P_cap,s and every
    run of its session; m9_acc's tables per model, arm and rule, with the folds, the differences, the detections
    kept per image, the bootstrap interval (or that it is not computed, with the reason and the log), the tensors'
    MAE and the images above the guard's limit; next to them, labelled as obtained under other inputs, M4's INT8
    values; every run and pass, valid or not; the connections of §4 from each session's sshd.txt and the operator's
    notes of the reads on the stream PC (--pc-reads).
Records, under results/: m9/<UTC>_m9_s (the sweep's sessions); calibration/<UTC>_p_cap_s; m9/<UTC>_m9_pass_<model>
(a pass's record: pass_started.csv, pass.csv, tensors.tsv, outputs.csv), m9/<UTC>_m9_eval_<model> (tools/m9_coco.py's
m9_eval.csv) and m9/<UTC>_m9_bootstrap_<model> (its m9_bootstrap.csv; without one, tools/eval/pc_run.py's pc.json,
exit.txt and log say how the tool failed), <model> being yolov8n or yolov8s.
Standard library only, so that it also runs on the board.
Usage, from the repository:
  python3 tools/m9_report.py [--pc-reads FILE] [--out FILE]
  --pc-reads  the operator's notes of the reads made on the stream PC (§4): one per line, "<UTC time> <session>"
Exit 0, or 2 when a session, or a run or pass that counts, cannot be read.
"""
import argparse
import csv
import datetime as dt
import decimal
import json
import re
import statistics
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m3_report as m3r  # noqa: E402  (counting_runs)
import m6_report as m6r  # noqa: E402  (run values, paired, the tables' helpers)
import m7_report as m7r  # noqa: E402  (the arrival phases at a condition's period, the earlier sweeps' values)
import m8_report as m8r  # noqa: E402  (the NPU's load, the connections)
import m9_rules  # noqa: E402  (M9-H2's rule and §5's results-triggered check, which tools/m9_coco.py calls too)
import stream_session as ss  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KIND = "m9"
REPETITIONS = 3  # M9 §4
THRESHOLD = Fraction(1, 4)  # M9-H1: (B − C) / B ≥ 0.25
MIN_FPS = Fraction(475, 100)  # H1's rule (PROTOCOL §7.4)
H1_RATE = 40  # 8 channels × 5 inferences per second (§2)
CV_LIMIT = Fraction(1, 10)  # PROTOCOL §9.3's CV flag, on process CPU of B and of C at each point (§4)
MODELS = ss.M9_MODELS
ARM_NAMES = {"b": "B", "c": "C", "r": "R", "c2": "C, second run"}
RULE_NAMES = {"map": "M4 §2.3's rule", "pipeline": "the pipeline's settings"}
STATS = (("ap", "AP@[.5:.95]"), ("ap50", "AP50"), ("ap75", "AP75"), ("ap_small", "AP small"),
         ("ap_medium", "AP medium"), ("ap_large", "AP large"), ("ar100", "AR@100"))  # §3
FOLDS = 5
M4_INT8 = {"ap": "36.8", "ap50": "51.9", "pipeline_ap": "30.6"}  # docs/report/M4.md: YOLOv8n INT8, PC-prepared inputs
A5_MAE = {"c": "2.41", "r": "4.54"}  # A5: the tensors' MAE against B's on 1,000 frames of video ①
# §6, across sessions, YOLOv8n: (label, results/<kind>/<session glob>, phase, channels, condition). channels None:
# at whatever count the point has (M1's auxiliary sweep ran 1 to 5 channels, so it has every n_30); M7's auxiliary
# sweep ran 5 channels only (§6: "M7's at 5 channels × 30 fps only if n_30 = 5").
REFERENCES = (
    ("M1", "comparison/20261103T073439Z_main", "main", 8, "main"),
    ("M6", "m6/*_m6", "m6", 8, "main"),
    ("M7", "m7/*_m7_main", "m7_main", 8, "main"),
    ("M1", "comparison/20261103T101109Z_aux", "aux", None, "aux"),
    ("M7", "m7/*_m7_aux", "m7_aux", 5, "aux"),
)
POINT_ROWS = (  # (key, label, digits): §3, m9_s per point and arm
    (("process_cpu_s", "Process CPU (s)", 3), ("p50_exact", "Latency p50 (ms)", 3), ("p99_exact", "Latency p99 (ms)", 3))
    + tuple((f"stage_{k}_{p}_ms", f"Stage {name}, {p} (ms)", 3) for k, name, _, _ in m6r.STAGES for p in ("p50", "p99"))
    + (("arrival_spread_ms", "Arrival phases, spread (ms)", 1), ("arrival_drift_ms", "Arrival phases, drift (ms)", 1),
       ("drop_rate", "Drop rate", 5), ("inference_fps_min", "Inference rate, lowest channel (fps)", 3),
       ("inference_fps_mean", "Inference rate, channel mean (fps)", 3))
    + tuple((f"threads_{g}_s", f"CPU of {label} (s)", 3) for g, label in m6r.GROUPS)
    + (("npu_load_core0", "NPU load, core 0 (%)", 1), ("npu_load_core1", "NPU load, core 1 (%)", 1),
       ("npu_load_core2", "NPU load, core 2 (%)", 1), ("npu_load_mean", "NPU load, mean of the three (%)", 1))
    + m6r.SYSTEM_ROWS
    + (("temp_max_mc", "Highest temperature (m°C)", 0), ("rss_window_max_kb", "VmRSS, highest (kB)", 0)))
PAIRED_METRICS = (("process_cpu_s", "Process CPU", "s"), ("p50_exact", "Latency p50", "ms"),
                  ("p99_exact", "Latency p99", "ms"), ("schedstat_total_s", "/proc/schedstat less idle", "s"),
                  ("system_total_s", "/proc/stat less idle", "s"))
LATENCY_NOTE = ("Latency in an unstaggered run depends on the channels' arrival phases, which are not controlled "
                "(M1.1).")
NOT_ENDED = "ended without pass.csv: the tool exited abnormally or the board reset (§4)"
NOT_REGISTERED = "not the registered pass"
fmt, text, cell = m6r.fmt, m6r.text, m6r.cell


class Unreadable(ValueError):
    """A session, or a run or pass that counts, cannot be read."""


def yes(b):
    return "yes" if b else "no"


# ---------------------------------------------------------------- m9_s

def run_values(run_dir, idle, condition):
    """{key: value} of one bench_main run of M9: tools/m6_report.py's run values, the arrival phases at the
    condition's sampling period (tools/m7_report.py's), the summary's latency percentiles as Fractions, and the NPU's
    load per core (tools/m8_report.py's)."""
    run_dir = Path(run_dir)
    v = m6r.run_values(run_dir, idle)
    v.update(m7r.arrival(run_dir, ss.FPS[condition]))
    s = ss.summary_values(run_dir / "summary.csv")[1]
    v["p50_exact"], v["p99_exact"] = m6r.exact(s.get("latency_p50_ms")), m6r.exact(s.get("latency_p99_ms"))
    v.update(m8r.npu_loads(run_dir))
    return v


def read_values(run_dir, idle, condition):
    try:
        return run_values(run_dir, idle, condition)
    except m6r.READ_ERRORS as e:
        raise Unreadable(f"{Path(run_dir).parent.name}/{Path(run_dir).name}: {type(e).__name__}: {e}") from None


def split_superseded(session_dirs):
    dirs = [Path(d) for d in session_dirs]
    return [d for d in dirs if d.name not in ss.M9_SUPERSEDED], [d for d in dirs if d.name in ss.M9_SUPERSEDED]


def points_of(p_cap):
    """[(channels, condition)] of m9_s with this P_cap,s: H1's point, and the 30 fps point when n_30 is not 0."""
    n30 = ss.m9_n30(p_cap)
    return [ss.M9_H1_POINT] + ([(n30, "aux")] if n30 else [])


def position(repetition, arm):
    """A run's place in its repetition's order (M9 §4), 1-based."""
    order = ss.M9_ORDER.get(repetition, ())
    return order.index(arm) + 1 if arm in order else None


def s_collect(session_dirs, p_cap):
    """m9_s's runs: {"sessions", "superseded", "points": {(channels, condition): {(repetition, arm): values or None}},
    "complete": {(channels, condition): [repetitions]}, "every": [attempts], "superseded_runs"}."""
    sessions, superseded = split_superseded(session_dirs)
    idle = {d.name: m6r.read_idle(d) for d in sessions + superseded}
    rows = m6r.runs_rows(sessions + superseded)
    conditions = dict(points_of(p_cap))
    points, complete, counted = {}, {}, {}
    for channels, condition in points_of(p_cap):
        counting = m3r.counting_runs(sessions, "m9_s", channels, ss.M9_ARMS)
        values = {}
        for (rep, arm), d in counting.items():
            values[(rep, arm)] = None if d is None else read_values(d, idle[d.parent.name], condition)
            if d is not None:
                counted[(d.parent.name, d.name)] = True
                values[(rep, arm)].update(run=f"{d.parent.name}/{d.name}", seq=rows.get((d.parent.name, d.name), {})
                                          .get("seq", ""))
        points[(channels, condition)] = values
        complete[(channels, condition)] = sorted({rep for rep, _ in counting})

    def attempts(dirs, counts):
        out = []
        for r in ss.load_records(dirs, ("m9_s",)):
            key = (r["session"], r["name"])
            row, run_dir = rows.get(key, {}), {d.name: d for d in dirs}[r["session"]] / r["name"]
            condition = row.get("condition") or conditions.get(r["channels"], "main")
            try:
                values, problem = read_values(run_dir, idle[r["session"]], condition), ""
            except Unreadable as e:
                if counts and key in counted:
                    raise Unreadable(f"a run that counts cannot be read: {e}") from None
                values, problem = {}, ("no run directory" if not run_dir.is_dir() else f"record unreadable ({e})")
            out.append(dict(r, values=values, condition=condition, counts=counts and key in counted,
                            seq=row.get("seq", ""), problem=problem, position=position(r["repetition"], r["variant"]),
                            trip_samples=row.get("trip_samples", ""),
                            reasons="the session ended during the run" if r["lost"] else row.get("reasons", "")))
        return out

    return {"sessions": sessions, "superseded": superseded, "points": points, "complete": complete,
            "every": attempts(sessions, True), "superseded_runs": attempts(superseded, False)}


def exact_mean(values):
    values = [v for v in values if v is not None]
    return sum(values, Fraction(0)) / len(values) if values else None


def h1_verdicts(by_run, p_cap, no_model=None):
    """M9-H1 (§2): {"spec", "practical", "decided_by", "b", "c", "ratio", "flags", "mixed", "n"} from the runs that
    count at H1's point, {(repetition, arm): values or None}; p_cap: P_cap,s as a Fraction, "missing", or None before
    it is fixed; no_model: why there is no YOLOv8s model (stream_session.M9_NO_MODEL), or nothing when there is one.
    decided_by names the rule behind a verdict that is neither adopted nor rejected, or is None."""
    out = {"b": None, "c": None, "ratio": None, "flags": [], "mixed": None, "n": {}, "decided_by": None}
    if no_model:
        out.update(spec="indeterminate (no model)", practical="indeterminate (no model)",
                   decided_by="§5: there is no YOLOv8s model"
                              + (f" ({no_model})" if isinstance(no_model, str) else ""))
        return out
    runs = {arm: [v for (_, a), v in sorted(by_run.items()) if a == arm and v is not None] for arm in ss.M9_ARMS}
    out["n"] = {arm: len(v) for arm, v in runs.items()}
    b, c = (exact_mean(v["process_cpu_s"] for v in runs[arm]) for arm in ss.M9_ARMS)
    out.update(b=b, c=c)
    saturated = p_cap in (None, "missing") or H1_RATE > Fraction(4, 5) * p_cap
    saturation = "§2: P_cap,s is missing" if p_cap in (None, "missing") else "§2: 40 > 0.8 × P_cap,s"
    if b is None or c is None or b == 0:
        none = ("HYPOTHESES.md's \"Verdicts\", as §2's \"Missing runs\" has it: no run that counts of "
                + " and ".join(a for a in ss.M9_ARMS if not runs[a]))
        out.update(spec="indeterminate", practical="indeterminate (saturated)" if saturated else "indeterminate")
        # §2 gives the saturation label precedence over the 4.75 fps rule; with no run at all this tool gives it the
        # same precedence over HYPOTHESES.md's rule for missing runs, and says so.
        out["decided_by"] = (f"spec-literal: {none}; practical: {saturation}, which this tool puts before the rule "
                             "for missing runs as §2 puts it before the 4.75 fps rule" if saturated else none)
        out["flags"].append("no run that counts of " + " and ".join(a for a in ss.M9_ARMS if not runs[a]))
        return out
    out["ratio"] = (b - c) / b
    out["spec"] = "adopted" if out["ratio"] >= THRESHOLD else "rejected"
    short = [a for a in ss.M9_ARMS if len(runs[a]) < REPETITIONS]
    slow = [v.get("run", "a run") for arm in ss.M9_ARMS for v in runs[arm]
            if v.get("inference_fps_min") is None or v["inference_fps_min"] < MIN_FPS]
    other = []
    if short:
        out["flags"].append(f"fewer than {REPETITIONS} runs that count of {' and '.join(short)}: the spec-literal "
                            "verdict uses those that exist")
        other.append(f"HYPOTHESES.md's \"Verdicts\": fewer than {REPETITIONS} runs that count of {' and '.join(short)}")
    if slow:
        out["flags"].append(f"a channel below {float(MIN_FPS):g} fps in {', '.join(slow)}")
        other.append(f"H1's rule (§2): a channel below {float(MIN_FPS):g} fps")
    if saturated:
        out["practical"] = "indeterminate (saturated)"
        out["flags"].append("P_cap,s is missing" if p_cap in (None, "missing") else "40 > 0.8 × P_cap,s")
        out["decided_by"] = saturation + (f" (also: {'; '.join(other)}; the saturation label has precedence)"
                                          if other else "")
    elif other:
        out["practical"] = "indeterminate"
        out["decided_by"] = "; ".join(other)
    else:
        out["practical"] = out["spec"]
    mixed = []
    for key, name in (("system_total_s", "/proc/stat"), ("schedstat_total_s", "/proc/schedstat")):
        sb, sc = (exact_mean(v.get(key) for v in runs[arm]) for arm in ss.M9_ARMS)
        if sb is not None and sc is not None and (sb - sc) * (b - c) < 0:
            mixed.append(name)
    out["mixed"] = mixed
    return out


def cv_flag(by_run, arm):
    """The coefficient of variation of an arm's process CPU over its runs that count at a point, or None below 2."""
    v = [float(x["process_cpu_s"]) for (_, a), x in by_run.items() if a == arm and x is not None]
    if len(v) < 2 or not statistics.fmean(v):
        return None
    return statistics.stdev(v) / statistics.fmean(v)


def cv_notes(points):
    """§4: PROTOCOL §9.3's CV flag on process CPU of B and of C at each point, H1's point among them, in one wording."""
    out = []
    for (channels, condition), by_run in points.items():
        for arm in ss.M9_ARMS:
            cv = cv_flag(by_run, arm)
            if cv is not None and cv > CV_LIMIT:
                out.append(f"{channels} ch {condition}: CV of {arm}'s process CPU {cv:.2%}, above 10% (PROTOCOL §9.3, "
                           "M9 §4)")
    return out


def reference_values(root, channels, condition):
    """[(label, {arm: [values]})] of the earlier milestones' B and C with YOLOv8n at a point, across sessions."""
    out = []
    for label, pattern, phase, ch, cond in REFERENCES:
        if cond != condition or (ch is not None and ch != channels):
            continue
        dirs = sorted((root / "results").glob(pattern))
        if not dirs:
            continue
        runs = m3r.counting_runs(dirs, phase, channels, ("B", "C"))
        values = {a: [] for a in ("B", "C")}
        for (_, arm), d in sorted(runs.items()):
            if d is not None:
                values[arm].append(read_values(d, m6r.read_idle(d.parent), cond))
        if values["B"] or values["C"]:
            out.append((f"{label}, YOLOv8n (another session)", values))
    return out


# ---------------------------------------------------------------- m9_acc

def latest(root, name):
    found = sorted(d for d in (root / "results" / KIND).glob(f"*_{name}")
                   if d.is_dir() and re.fullmatch(ss.SESSION_NAME + re.escape(name), d.name))
    return found


def keyed(path):
    header, rows = ss.read_csv(path)
    return header, {r["key"]: r["value"] for r in rows}


def tensors_summary(path):
    """The per-image MAEs of a pass's tensors.tsv: {"c": [floats], "r": [...], "c2": [...], "listed": [ids]}."""
    out = {"c": [], "r": [], "c2": [], "listed": []}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader((line for line in f if not line.startswith("# ")), delimiter="\t"):
            out["c"].append(float(r["mae_c"]))
            out["r"].append(float(r["mae_r"]))
            if r.get("mae_c2"):
                out["c2"].append(float(r["mae_c2"]))
            if r.get("guard") == "listed" or r.get("guard_c2") == "listed":
                out["listed"].append(r["image_id"])
    return out


def utc_or_none(value):
    try:
        return m8r.utc(value)
    except (TypeError, ValueError):
        return None


def pass_attempt(d, model, root):
    """One record results/m9/<UTC>_m9_pass_<model> (the module's docstring): {"dir", "started", "ended", "header",
    "rows", "kind", "valid", "reason", "superseded", "unset", "wrong", "code", "start", "end", "role"}. started: the
    record shows that the pass began (pass_started.csv, or a pass.csv); ended: it has a pass.csv; unset and wrong:
    stream_session.m9_pass_identity's, and code: stream_session.m9_pass_code_problem's (why its code is not the
    frozen code, or None), for a started pass of run kind m9; role: filled by acc_collect."""
    d = Path(d)
    ended, marked = (d / "pass.csv").exists(), (d / ss.M9_PASS_STARTED).exists()
    header, rows = keyed(d / "pass.csv") if ended else keyed(d / ss.M9_PASS_STARTED) if marked else ({}, {})
    a = {"dir": d, "started": ended or marked, "ended": ended, "header": header, "rows": rows if ended else {},
         "kind": header.get("run_kind", ""), "valid": ended and rows.get("valid") == "1",
         "reason": rows.get("reason", "") if ended else NOT_ENDED if marked else "the run did not start",
         "superseded": d.name in ss.M9_PASS_SUPERSEDED, "unset": [], "wrong": [], "code": None, "role": "",
         "start": utc_or_none(header.get("start_time_utc")), "end": None}
    try:
        if ended and a["start"] is not None:
            a["end"] = a["start"] + dt.timedelta(seconds=float(rows["seconds"]))
    except (KeyError, ValueError):
        pass
    if a["started"] and a["kind"] == KIND:
        a["unset"], a["wrong"] = ss.m9_pass_identity(header, model, root)
        a["code"] = ss.m9_pass_code_problem(header, root)
    return a


def bootstrap_failures(root, model, pass_name):
    """The records of the bootstrap of a model that hold no m9_bootstrap.csv and were made after the pass's record:
    [(record directory, the --pass-dir it was given, the tool's exit code, the last line of its log)] (§5: "it is
    reported as not computed, with the reason, and the tool's log is kept")."""
    out = []
    for d in latest(root, f"m9_bootstrap_{model}"):
        if (d / "m9_bootstrap.csv").exists() or d.name[:16] <= pass_name[:16]:
            continue
        try:
            tool = json.loads((d / "pc.json").read_text(encoding="utf-8")).get("tool", [])
        except (OSError, ValueError):
            tool = []
        pass_dir = tool[tool.index("--pass-dir") + 1] if "--pass-dir" in tool[:-1] else "unknown"
        exit_text = (d / "exit.txt").read_text(encoding="utf-8") if (d / "exit.txt").exists() else ""
        code = ss.keyed(exit_text).get("exit_code", "not recorded")
        log = d / "m9_coco.log"
        lines = [line.strip() for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
                 if line.strip()] if log.exists() else []
        out.append((d, pass_dir, code, lines[-1] if lines else "no log"))
    return out


def acc_collect(root, model):
    """One model's accuracy pass (§4; the module's docstring): {"attempts": [pass_attempt's, with their role],
    "valid": the valid pass's attempt or None, "status", "blocked": None or {"label", "text"} when an attempt is not
    the registered pass, "eval": (header, rows, directory) or None, "bootstrap": the same or None,
    "bootstrap_failed": bootstrap_failures', "tensors": summary or None}. status: "valid", "invalid ×2" (missing,
    §4), "invalid" (one invalid attempt), "not run", or "not the registered pass" (a defect, §5)."""
    attempts = [pass_attempt(d, model, root) for d in latest(root, f"m9_pass_{model}")]
    valid, invalid, status, blocked = None, 0, "not run", None
    for a in attempts:
        if not a["started"]:
            a["role"] = "did not start: no attempt"
        elif a["superseded"]:
            a["role"] = "superseded (§5, §9): does not count"
        elif a["kind"] != KIND:
            a["role"] = f"run kind {a['kind'] or 'unknown'}, not {KIND}: does not count"
        elif status in ("valid", "invalid ×2", NOT_REGISTERED):
            a["role"] = f"after the pass was {status}: does not count"
        elif a["unset"] or a["wrong"] or a["code"]:
            status = NOT_REGISTERED
            a["role"] = f"{NOT_REGISTERED}: a defect (§5)"
            if a["wrong"] or a["code"]:
                why = []
                if a["wrong"]:
                    why.append(f"`{a['dir'].name}` is not the pass with {model} as the amendment of §8 step 4 fixed "
                               f"it: {'; '.join(a['wrong'])}")
                if a["code"]:
                    why.append(f"`{a['dir'].name}` is not a pass of the frozen code (§8 step 2, §9): {a['code']}")
                blocked = {"label": f"no verdict: {NOT_REGISTERED} (a defect, §5)", "text": "; ".join(why)}
            else:
                blocked = {"label": "no verdict: the values a pass must show are not fixed",
                           "text": f"`{a['dir'].name}` is a pass of run kind {KIND}, and these are not fixed yet in "
                                   f"{ss.M9_FIXED_FILE} or src/core/report.h: {', '.join(a['unset'])}"}
        elif a["valid"]:
            valid, status = a, "valid"
            a["role"] = "the valid pass"
        else:
            invalid += 1
            status = "invalid ×2" if invalid == 2 else "invalid"
            a["role"] = f"invalid, the {'first' if invalid == 1 else 'second'} of at most two"
    out = {"attempts": attempts, "valid": valid, "status": status, "blocked": blocked, "eval": None,
           "bootstrap": None, "bootstrap_failed": [], "tensors": None}
    if valid is None:
        return out
    name = valid["dir"].name
    for key, record, file in (("eval", f"m9_eval_{model}", "m9_eval.csv"),
                              ("bootstrap", f"m9_bootstrap_{model}", "m9_bootstrap.csv")):
        for d in reversed(latest(root, record)):
            if (d / file).exists():
                header, rows = keyed(d / file)
                if header.get("pass_record") == name:
                    out[key] = (header, rows, d)
                    break
    out["bootstrap_failed"] = bootstrap_failures(root, model, name)
    if (valid["dir"] / "tensors.tsv").exists():
        out["tensors"] = tensors_summary(valid["dir"] / "tensors.tsv")
    return out


def number(rows, key):
    try:
        return float(rows[key])
    except (KeyError, ValueError):
        return None


def h2_verdicts(acc, no_injection=False, no_model=None):
    """M9-H2's verdicts for one model's pass (§2): {"spec", "practical", "rule", "d", "d_pipeline", "folds",
    "second"}. rule names what decided a verdict that is neither adopted nor rejected, or is None. The verdicts
    from the differences are tools/m9_rules.py's."""
    out = {"d": None, "d_pipeline": None, "folds": [], "second": None, "rule": None}
    label = None
    if no_injection:
        label, out["rule"] = "indeterminate (no injection)", ("§5: C's prepare could read the tool's buffer in none "
                                                              "of the heaps, and m9_acc is not run")
    elif no_model:
        label, out["rule"] = "indeterminate (no model)", ("§2, §5: the YOLOv8s pass is not run for want of the model"
                                                          + (f" ({no_model})" if isinstance(no_model, str) else ""))
    elif acc["blocked"]:
        label, out["rule"] = acc["blocked"]["label"], "§5: " + acc["blocked"]["text"]
    elif acc["status"] == "invalid ×2":
        label, out["rule"] = "indeterminate", "§2 with §4: the pass is invalid ×2, which is missing"
    elif acc["valid"] is None or acc["eval"] is None:
        label = "not yet: " + ("the pass is not evaluated" if acc["valid"] else f"the pass is {acc['status']}")
    if label is not None:
        out.update(spec=label, practical=label)
        return out
    rows = acc["eval"][1]

    def three(arm):
        return (number(rows, f"diff_{arm}_map_all_ap"), number(rows, f"diff_{arm}_pipeline_all_ap"),
                [number(rows, f"diff_{arm}_map_fold{k}_ap") for k in range(FOLDS)])

    d, d_pipeline, folds = three("c")
    second = three("c2") if acc["valid"]["header"].get("c_twice") == "yes" else None
    if None in (d, d_pipeline, *folds) or (second is not None and None in (second[0], second[1], *second[2])):
        raise Unreadable(f"{acc['eval'][2].name}/m9_eval.csv lacks a difference §2 needs")
    spec, practical = m9_rules.h2_verdicts(d, d_pipeline, folds, second)
    if practical == "indeterminate":
        unmet = m9_rules.h2_unmet(d, d_pipeline, folds) + (m9_rules.h2_unmet(*second, name="C's second run")
                                                           if second else [])
        out["rule"] = "§2's practical verdict, neither rejected nor adopted: " + "; ".join(unmet)
    out.update(spec=spec, practical=practical, d=d, d_pipeline=d_pipeline, folds=folds, second=second)
    return out


def audit_note(acc):
    """§5's check that results trigger, from the YOLOv8n pass's evaluation, as one line of the report."""
    lead = "Audit trigger (§5: with YOLOv8n, AP_B below 15.0 or |AP_C − AP_B| above 5; triggered by results, " \
           "reported whatever it finds, and it cannot by itself void a pass)"
    if acc["eval"] is None:
        return f"{lead}: not computed, the YOLOv8n pass is not evaluated"
    rows = acc["eval"][1]
    try:
        fired, _, _ = m9_rules.audit_trigger(rows["b_map_all_ap"], rows["diff_c_map_all_ap"])
        ap_b = decimal.Decimal(rows["b_map_all_ap"]) * 100
        d_abs = abs(decimal.Decimal(rows["diff_c_map_all_ap"]))
    except (KeyError, ValueError, ZeroDivisionError, decimal.InvalidOperation):
        raise Unreadable(f"{acc['eval'][2].name}/m9_eval.csv lacks AP_B or D") from None
    return (f"{lead}: {'FIRED' if fired else 'not fired'}; AP_B {ap_b:f}, |AP_C − AP_B| {d_abs:f} (unrounded, from "
            "C's first run)")


# ---------------------------------------------------------------- Markdown

def points_text(x, digits=2):
    return "–" if x is None else f"{x:+.{digits}f}"


def utc_text(t):
    return f"{t:%Y-%m-%dT%H:%M:%SZ}" if t else "–"


def hypotheses_section(s, h1, acc, h2, p_cap):
    p_text = "not fixed" if p_cap is None else "missing" if p_cap == "missing" else fmt(p_cap, 4)
    out = ["## Hypotheses (§2)", "", "| Hypothesis | Values | Spec-literal | Practical |", "|---|---|---|---|"]
    label = "–" if p_cap is None else ss.m9_saturation(*ss.M9_H1_POINT, p_cap)
    values = (f"B {fmt(h1['b'])} s, C {fmt(h1['c'])} s, (B − C) / B {fmt(h1['ratio'], 4)}; runs that count: "
              + ", ".join(f"{a} {n}" for a, n in h1["n"].items()) + f"; P_cap,s {p_text}, H1's point {label}")
    out.append(f"| M9-H1 | {values} | {h1['spec']} | {h1['practical']} |")
    names = {"yolov8n": "M9-H2", "yolov8s": "M9-H2, secondary (YOLOv8s)"}
    for model in MODELS:
        h, a = h2[model], acc[model]
        name = names[model]
        if h["d"] is None:
            out.append(f"| {name} | pass: {a['status']} | {h['spec']} | {h['practical']} |")
            continue
        rows = a["eval"][1]
        values = (f"AP_B {fmt(number(rows, 'b_map_all_ap') * 100, 3)}, AP_C {fmt(number(rows, 'c_map_all_ap') * 100, 3)}, "
                  f"D {points_text(h['d'], 3)}; at the pipeline's settings {points_text(h['d_pipeline'], 3)}; folds "
                  + ", ".join(points_text(f, 3) for f in h["folds"]))
        if h["second"]:
            values += (f"; C's second run: D₂ {points_text(h['second'][0], 3)}, pipeline "
                       f"{points_text(h['second'][1], 3)}, folds " + ", ".join(points_text(f, 3) for f in h["second"][2]))
        values += f"; AP_R − AP_B {points_text(number(rows, 'diff_r_map_all_ap'), 3)}"
        if a["bootstrap"]:
            b = a["bootstrap"][1]
            values += (f"; bootstrap interval of D {points_text(number(b, 'd_interval_low'), 3)} to "
                       f"{points_text(number(b, 'd_interval_high'), 3)}")
        else:
            values += "; bootstrap interval of D: " + ("not computed (see m9_acc)" if a["bootstrap_failed"]
                                                        else "no record yet")
        if a["tensors"]:
            values += f"; images above the guard's limit: {len(a['tensors']['listed'])}"
        out.append(f"| {name} | {values} | {h['spec']} | {h['practical']} |")
    out += ["", "Differences are in percentage points, C − B (and R − B), from unrounded values. The secondary verdicts "
            "never replace M9-H2's (§2).", "", "Flags and notes:", ""]
    notes = [f"M9-H1: {f}" for f in h1["flags"]]
    if h1["decided_by"]:
        notes.append(f"M9-H1's verdicts ({h1['spec']}, {h1['practical']}): what is neither adopted nor rejected is "
                     f"decided by {h1['decided_by']}")
    if h1["mixed"]:
        notes.append("M9-H1 is *mixed*: B − C has the opposite sign on system CPU less idle from "
                     + " and ".join(h1["mixed"]))
    elif h1["mixed"] is not None:
        notes.append("M9-H1 is not mixed: B − C has the same sign on both measures of system CPU, where they exist")
    notes += cv_notes(s["points"])
    for model in MODELS:
        if h2[model]["rule"]:
            notes.append(f"{names[model]}: {h2[model]['practical']} is decided by {h2[model]['rule']}")
    notes.append(audit_note(acc["yolov8n"]))
    out += [f"- {n}" for n in dict.fromkeys(notes)] or ["- none"]
    return out


def point_section(s, root):
    out = ["## m9_s per point and arm (§3, §6)", "", "Mean ± sample sd (n) over the runs that count. " + LATENCY_NOTE
           + " The columns of another session are YOLOv8n's, across sessions and builds: descriptive only.", ""]
    for (channels, condition), by_run in s["points"].items():
        refs = reference_values(root, channels, condition)
        columns = [(f"{arm}, YOLOv8s", [v for (_, a), v in sorted(by_run.items()) if a == arm and v is not None])
                   for arm in ss.M9_ARMS]
        columns += [(f"{arm}: {label}", runs[arm]) for label, runs in refs for arm in ("B", "C")]
        out += [f"### {channels} channels, {condition} condition", "",
                "| Value | " + " | ".join(name for name, _ in columns) + " |", "|---|" + "---|" * len(columns)]
        for key, label, digits in POINT_ROWS:
            out.append(f"| {label} | " + " | ".join(cell((v.get(key) for v in runs), digits) for _, runs in columns)
                       + " |")
        b, c = (exact_mean(v["process_cpu_s"] for v in runs) for _, runs in columns[:2])
        out.append(f"| (B − C) / B, process CPU | {fmt((b - c) / b, 4) if b and c is not None else '–'} |"
                   + " |" * (len(columns) - 1))
        out += ["", "Paired differences C − B over the repetitions with a run that counts of both arms (a descriptive "
                "95% t interval, df = pairs − 1; none with fewer than 2 pairs):", "",
                "| Metric | r1 | r2 | r3 | Mean | 95% t interval |", "|---|---|---|---|---|---|"]
        for key, label, unit in PAIRED_METRICS:
            d, mean, half = m6r.paired(by_run, "C", "B", key)
            interval = "–" if half is None else f"{fmt(mean - half)} to {fmt(mean + half)} {unit}"
            out.append(f"| {label} ({unit}) | " + " | ".join(fmt(d.get(r)) for r in range(1, REPETITIONS + 1))
                       + f" | {fmt(mean)} | {interval} |")
        out.append("")
    return out[:-1]


def calib_loads(run_dir, cores):
    """The NPU's load in a run of tools/calib_npu, as text: "core 0 / core 1 / core 2" in percent, each the mean of
    samples.csv's npu_load<c> over the window's one-second samples (tools/m8_report.py's npu_loads, as for a
    bench_main run), and after it the mean of the three when the run used all three cores; "" without samples. A
    run's summary.csv has only the per-core means, rounded (npu_load_mean_core<c>), and no mean of the three."""
    try:
        loads = m8r.npu_loads(run_dir)
    except (OSError, KeyError, ValueError):
        loads = {}
    if not loads:
        return ""
    per_core = " / ".join(fmt(loads[f"npu_load_core{c}"], 1) for c in range(3))
    return per_core + (f" (mean {fmt(loads['npu_load_mean'], 2)})" if str(cores) == "3" else "")


def p_cap_section(root, p_cap, session):
    out = ["## P_cap,s (§3, §8 step 3)", ""]
    if session is None:
        return out + [f"P_cap,s is not fixed yet (M9_P_CAP_S of {ss.M9_FIXED_FILE})."]
    d = root / "results" / "calibration" / session
    out += [f"Session `{session}`: P_cap,s = " + ("missing (no run is valid, §5)" if p_cap == "missing" else
                                                  f"{fmt(p_cap, 4)} inferences per second, the median of its valid "
                                                  "`--with-post` runs on 3 cores")
            + f"; n_30 = {ss.m9_n30(p_cap)}; 0.8 × P_cap,s = "
            + ("–" if p_cap == "missing" else fmt(Fraction(4, 5) * p_cap, 4))
            + ". Next to it: YOLOv8n's P_cap 194.2083 and raw 70.7250 on 1 core (A7); the zoo's published "
            "single-core ratio YOLOv8s / YOLOv8n 38.0 / 73.5 = 0.517 (another party's numbers).", "",
            "| Run | Measurement | Cores | Attempt | Exit | Inferences per second | rknn_run (ms) | Post (ms) | Bind (ms) "
            "| NPU load, cores 0 / 1 / 2 (%) |", "|---" * 10 + "|"]
    with open(d / "runs.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            summary = d / r["dir"] / "summary.csv"
            v = ss.summary_values(summary)[1] if summary.exists() else {}
            out.append(f"| `{r['dir']}` | {r['measurement']} | {r['cores']} | {r['attempt']} | {r['exit']} | "
                       + " | ".join(text(v.get(k, "")) for k in ("inferences_per_s", "run_ms_mean", "post_ms_mean",
                                                                  "bind_ms_mean"))
                       + f" | {calib_loads(d / r['dir'], r['cores'])} |")
    return out + ["", "The loads are the means of each run's `samples.csv` over the window's one-second samples, per "
                      "core, with the mean of the three for a run on 3 cores. A raw run has no post-processing."]


def bootstrap_lines(a):
    """§3, §5: the bootstrap interval of D for a model's valid pass, or that it is not computed and why."""
    lead = "Bootstrap of D (§3, M4 §2.3's rule, a paired bootstrap over images, 2,000 resamples"
    if a["bootstrap"]:
        b = a["bootstrap"][1]
        return [f"{lead}, seed {b.get('seed')}): {points_text(number(b, 'd_interval_low'), 3)} to "
                f"{points_text(number(b, 'd_interval_high'), 3)} (2.5th and 97.5th percentiles), record "
                f"`{a['bootstrap'][2].name}`; no rule uses it.", ""]
    if not a["bootstrap_failed"]:
        return [f"{lead}): no record yet. It is computed whatever D is and however long it takes (§3).", ""]
    out = []
    for d, pass_dir, code, last in a["bootstrap_failed"]:
        defect = "defect:" in last
        out += [f"{lead}): not computed. Record `{d.name}` (pass directory {text(pass_dir)}): the tool ended with "
                f"exit code {code}; the last line of its log: \"{text(last)}\". Its log is kept in the record"
                + ("; this is a defect of the tool, to be fixed by an amendment, and not §5's \"cannot be computed\"."
                   if defect else " (§5).") + " No verdict depends on it.", ""]
    return out


def acc_section(acc, h2):
    out = ["## m9_acc (§3, §6)", "",
           "AP and AR in percent, over the 5,000 frames; differences in percentage points. M9's values are of images "
           "scaled up into 1080p frames and are not comparable with M4's or with published values (§1). Labelled as "
           f"obtained under other inputs: M4's YOLOv8n INT8 on PC-prepared inputs, AP {M4_INT8['ap']}, AP50 "
           f"{M4_INT8['ap50']}, and {M4_INT8['pipeline_ap']} at the pipeline's settings.", ""]
    for model in MODELS:
        a = acc[model]
        out += [f"### {model}", "", f"Pass: {a['status']}."
                + (f" Record `{a['valid']['dir'].name}`, which shows every value the amendment fixed." if a["valid"]
                   else "") + (f" {a['blocked']['text']}." if a["blocked"] else ""), ""]
        if a["valid"] is None:
            continue
        if a["eval"] is None:
            out += ["Not evaluated yet.", ""] + bootstrap_lines(a)
            continue
        rows = a["eval"][1]
        arms = rows.get("arms", "b c r").split()
        for rule, rule_name in RULE_NAMES.items():
            out += [f"{rule_name}:", "", "| Arm | Subset | " + " | ".join(n for _, n in STATS) + " |",
                    "|---|---|" + "---|" * len(STATS)]
            for arm in arms:
                for subset in ["all"] + [f"fold{k}" for k in range(FOLDS)]:
                    values = [number(rows, f"{arm}_{rule}_{subset}_{k}") for k, _ in STATS]
                    out.append(f"| {ARM_NAMES[arm]} | {subset} | "
                               + " | ".join("–" if v is None else fmt(v * 100, 3) for v in values) + " |")
            out += ["", "| Difference | Subset | " + " | ".join(n for _, n in STATS) + " |",
                    "|---|---|" + "---|" * len(STATS)]
            for arm in arms[1:]:
                for subset in ["all"] + [f"fold{k}" for k in range(FOLDS)]:
                    out.append(f"| {ARM_NAMES[arm]} − B | {subset} | "
                               + " | ".join(points_text(number(rows, f"diff_{arm}_{rule}_{subset}_{k}"), 3)
                                            for k, _ in STATS) + " |")
            out.append("")
        images = number(rows, "images")
        out += ["Detections kept (§3), in all and per image:", "", "| Arm | " + " | ".join(RULE_NAMES.values()) + " |",
                "|---|" + "---|" * len(RULE_NAMES)]
        for arm in arms:
            cells = []
            for rule in RULE_NAMES:
                n = number(rows, f"detections_{arm}_{rule}")
                cells.append("–" if n is None or not images else f"{n:.0f} ({n / images:.3f} per image)")
            out.append(f"| {ARM_NAMES[arm]} | " + " | ".join(cells) + " |")
        out.append("")
        out += bootstrap_lines(a)
        if a["tensors"]:
            t = a["tensors"]
            out += ["| Tensor MAE against B's, over the band | Mean | Median | Highest | A5, video ① |", "|---|---|---|---|---|"]
            for arm in ("c", "r", "c2"):
                if t[arm]:
                    out.append(f"| {ARM_NAMES[arm]} | {statistics.fmean(t[arm]):.4f} | {statistics.median(t[arm]):.4f} | "
                               f"{max(t[arm]):.4f} | {A5_MAE.get(arm, '–')} |")
            out += ["", f"Images above the guard's limit of 10 (§4): {len(t['listed'])}"
                    + (": " + ", ".join(t["listed"]) if t["listed"] else "") + ".", ""]
    return out[:-1] if out[-1] == "" else out


PASS_COLUMNS = ("Model", "Record", "Run kind", "Start (UTC)", "End (UTC)", "What it is", "Valid", "Images", "Reason",
                "Seconds", "VmHWM (kB)", "Highest temperature (m°C)", "C twice",
                "Dump images differing (b / c / r / c2)", "Images above the guard")


def pass_row(model, a):
    rows, header = a["rows"], a["header"]
    problems = "; ".join(a["wrong"] + ([a["code"]] if a["code"] else [])
                         or ([f"not fixed: {', '.join(a['unset'])}"] if a["unset"] else []))
    differing = " / ".join(rows.get(f"dump_images_differing_{arm}", "–") for arm in ("b", "c", "r", "c2"))
    return (f"| {model} | `{a['dir'].name}` | {header.get('run_kind', '')} | {utc_text(a['start'])} | "
            f"{utc_text(a['end'])} | {text(a['role'] + (': ' + problems if problems else ''))} | "
            f"{yes(a['valid']) if a['started'] else '–'} | {rows.get('images', '')} | {text(a['reason'])} | "
            f"{rows.get('seconds', '')} | {rows.get('vm_hwm_kb', '')} | {rows.get('temp_max_mc', '')} | "
            f"{header.get('c_twice', '')} | {differing} | {text(rows.get('images_above_guard_list', ''))} |")


def order_lines(s, acc):
    """§4, "Order overall": m9_s first, then m9_acc's YOLOv8n pass, then its YOLOv8s pass, with the times. The passes
    are the attempts that are not superseded and not of another run kind; tools/check_prereg_order.py checks the
    same."""
    ends = [end for d in s["sessions"] for _, end, _ in m8r.session_spans(d)]
    last_run = max(ends) if ends else None
    attempts = {m: [a for a in acc[m]["attempts"] if a["started"] and not a["superseded"] and a["kind"] == KIND]
                for m in MODELS}
    problems = []
    for m in MODELS:
        for a in attempts[m]:
            if last_run and a["start"] and a["start"] <= last_run:
                problems.append(f"`{a['dir'].name}` starts before m9_s's last run ended")
    n_last = [a["end"] or a["start"] for a in attempts["yolov8n"] if (a["end"] or a["start"])]
    for a in attempts["yolov8s"]:
        if n_last and a["start"] and a["start"] <= max(n_last):
            problems.append(f"`{a['dir'].name}` starts before the YOLOv8n pass's last attempt ended")

    def span(m):
        return "; ".join(f"`{a['dir'].name}` {utc_text(a['start'])} to {utc_text(a['end'])}" for a in attempts[m]) \
            or "none"

    return ["", "Order overall (§4: m9_s first, then the YOLOv8n pass, then the YOLOv8s pass): m9_s's last run ended "
            f"{utc_text(last_run)}; YOLOv8n: {span('yolov8n')}; YOLOv8s: {span('yolov8s')}. "
            + ("In that order." if not problems else "NOT in that order: " + "; ".join(problems) + ".")]


def passes_section(acc, s):
    out = ["## Every pass (§6)", "",
           "Every record `results/m9/<UTC>_m9_pass_<model>`, in the order of their names. A pass started when its "
           f"record has `{ss.M9_PASS_STARTED}` (written just before the first image) or a `pass.csv`; one without "
           "`pass.csv` ended abnormally and is invalid (§4).", "",
           "| " + " | ".join(PASS_COLUMNS) + " |", "|---" * len(PASS_COLUMNS) + "|"]
    shown = [(m, a) for m in MODELS for a in acc[m]["attempts"] if not a["superseded"]]
    out += [pass_row(m, a) for m, a in shown] or ["| none |" + " |" * (len(PASS_COLUMNS) - 1)]
    out += order_lines(s, acc)
    return out


def superseded_passes_section(acc):
    out = ["## Superseded passes (§5, §9)", "",
           "The records `stream_session.M9_PASS_SUPERSEDED` names: passes superseded after a defect, and invalid passes "
           "whose cause was a departure of the tool from §1 or §4, which do not count toward ×2 (§4).", "",
           "| " + " | ".join(PASS_COLUMNS) + " |", "|---" * len(PASS_COLUMNS) + "|"]
    shown = [(m, a) for m in MODELS for a in acc[m]["attempts"] if a["superseded"]]
    return out + ([pass_row(m, a) for m, a in shown] or ["| none |" + " |" * (len(PASS_COLUMNS) - 1)])


def runs_section(title, entries):
    out = [title, "", "| Run | Arm | Channels | Condition | Repetition | Attempt | Slot | Order | Valid | Counts | Process "
           "CPU (s) | Latency p50 (ms) | Latency p99 (ms) | Lowest channel (fps) | Drop rate | Highest temperature "
           "(m°C) | VmRSS (kB) | Trip samples | Reasons |", "|---" * 19 + "|"]
    for e in entries:
        v = e["values"]
        out.append(f"| `{e['session']}/{e['name']}` | {e['variant']} | {e['channels']} | {e['condition']} | "
                   f"{e['repetition']} | {e['attempt']} | {text(e['seq'])} | {text(e['position'] or '')} | "
                   f"{yes(e['valid'])} | {yes(e['counts'])} | "
                   + " | ".join(fmt(v.get(k), d) for k, d in (("process_cpu_s", 3), ("latency_p50_ms", 3),
                                                                ("latency_p99_ms", 3), ("inference_fps_min", 3),
                                                                ("drop_rate", 5), ("temp_max_mc", 0),
                                                                ("rss_window_max_kb", 0)))
                   + f" | {text(e['trip_samples'])} | {text('; '.join(x for x in (e['reasons'], e['problem']) if x))} |")
    if not entries:
        out.append("| none |" + " |" * 18)
    return out


def calibration_spans(d):
    """[(start, end, what)] of a session of tools/m9_calib.sh: each attempt of its runs.tsv."""
    spans = []
    with open(Path(d) / "runs.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r.get("start_utc") and r.get("end_utc"):
                spans.append((m8r.utc(r["start_utc"]), m8r.utc(r["end_utc"]), r["dir"]))
    return spans


def connections_section(sessions, calibration, pc_reads):
    """§4, §6: every line of each session's sshd.txt, and every read on the stream PC the operator noted, with the
    run or the idle period it fell in. sessions: m9_s's; calibration: P_cap,s's session, or None."""
    out = ["## Connections (§4, §6)", "",
           "From each session's `sshd.txt` (the board's journal lines of its SSH server, from the start of the idle "
           "period to the session's end) and from the operator's notes of the reads on the stream PC, each with the run "
           "or the idle period it fell in. A connection does not by itself make a run invalid (§4). The board's and "
           "the stream PC's SSH journals for the sessions' spans, saved after the sessions, are the record of the "
           "connection times; they and the operator's notes are kept under `docs/report/`.", "",
           "| Session | Time (UTC) | Fell in | What |", "|---|---|---|---|"]
    spans = {d.name: m8r.session_spans(d) for d in sessions}
    if calibration is not None and (calibration / "runs.tsv").exists():
        spans[calibration.name] = calibration_spans(calibration)
    rows = 0
    for d in list(sessions) + ([calibration] if calibration is not None else []):
        f = d / "sshd.txt"
        if not f.exists():
            out.append(f"| `{d.name}` | | | no sshd.txt |")
            rows += 1
            continue
        for t, line in m8r.journal_lines(f):
            when = f"{t.astimezone(m8r.dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}" if t else ""
            out.append(f"| `{d.name}` | {when} | {m8r.where(t, spans.get(d.name, []))} | sshd: {text(line)} |")
            rows += 1
    for t, session, line in pc_reads:
        out.append(f"| `{session}` | {t:%Y-%m-%dT%H:%M:%SZ} | {m8r.where(t, spans.get(session, []))} | a read on the "
                   f"stream PC (the operator's note: {text(line)}) |")
        rows += 1
    if not rows:
        out.append("| none | | | |")
    return out


def sessions_section(s):
    out = ["## Sessions", "", "| Session | Attempts | Status | Ambient (°C) | Idle baseline | sshd.txt | Superseded |",
           "|---|---|---|---|---|---|---|"]
    attempts_in = {}
    for e in s["every"] + s["superseded_runs"]:
        attempts_in[e["session"]] = attempts_in.get(e["session"], 0) + 1
    for d in sorted(s["sessions"] + s["superseded"], key=lambda x: x.name):
        header, rows = ss.summary_values(d / "result.csv") if (d / "result.csv").exists() else ({}, {})
        out.append(f"| `{d.name}` | {attempts_in.get(d.name, 0)} | {text(rows.get('session_status', 'no result.csv'))} | "
                   f"{text(header.get('ambient_c', ''))} | {yes((d / 'idle_baseline.csv').exists())} | "
                   f"{yes((d / 'sshd.txt').exists())} | {yes(d in s['superseded'])} |")
    if not s["sessions"] and not s["superseded"]:
        out.append("| none | | | | | | |")
    done = "; ".join(f"{ch} ch {cond}: {len(reps)} of {REPETITIONS} repetitions complete"
                     for (ch, cond), reps in s["complete"].items())
    return out + ["", f"m9_s: {done}."]


def report(root=ROOT, pc_reads=()):
    """The Markdown tables of M9 (§2, §3, §6) from the records under root/results."""
    root = Path(root)
    no_model = ss.M9_NO_MODEL  # §5: the amendment says why there is no YOLOv8s model, when there is none
    p_cap, session = ss.m9_p_cap_s(root=root / "results" / "calibration")
    sessions = sorted(d for d in (root / "results" / KIND).glob("*_m9_s")
                      if d.is_dir() and re.fullmatch(ss.SESSION_NAME + "m9_s", d.name))
    s = s_collect(sessions, "missing" if p_cap is None else p_cap)
    h1 = h1_verdicts(s["points"].get(ss.M9_H1_POINT, {}), p_cap, no_model)
    if no_model and sessions:
        h1["flags"].append("M9_NO_MODEL says that there is no YOLOv8s model, and m9_s has sessions: their runs are "
                           "listed and give no verdict")
    acc = {model: acc_collect(root, model) for model in MODELS}
    h2 = {"yolov8n": h2_verdicts(acc["yolov8n"], ss.M9_NO_INJECTION),
          "yolov8s": h2_verdicts(acc["yolov8s"], ss.M9_NO_INJECTION, no_model)}
    out = ["# M9 tables", "",
           "Generated by `tools/m9_report.py` from the records of M9's sweep, of P_cap,s's session and of the accuracy "
           "passes with their evaluation ([prereg/M9.md](../../prereg/M9.md)); nothing here is edited by hand. Every "
           "value is computed from the records' values and rounded only here; CPU values are per window.", ""]
    calibration = root / "results" / "calibration" / session if session else None
    for section in (sessions_section(s), hypotheses_section(s, h1, acc, h2, p_cap), point_section(s, root),
                    p_cap_section(root, p_cap, session), acc_section(acc, h2), passes_section(acc, s),
                    superseded_passes_section(acc),
                    runs_section("## Every run of m9_s (§6)", s["every"]),
                    runs_section("## Superseded runs (§5, §9)", s["superseded_runs"]),
                    connections_section(s["sessions"], calibration, list(pc_reads))):
        out += section + [""]
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pc-reads", help="the operator's notes of the reads on the stream PC (§4)")
    ap.add_argument("--out", help="write the Markdown tables there")
    a = ap.parse_args(argv)
    try:
        reads = m8r.read_pc_reads(a.pc_reads) if a.pc_reads else []
        text_out = report(ROOT, reads)
    except (Unreadable, m6r.Unreadable, m8r.Unreadable, ValueError, OSError, KeyError, ss.Stop) as e:
        print(f"m9_report: {e}", file=sys.stderr)
        return 2
    if a.out:
        Path(a.out).write_text(text_out, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text_out, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
