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
    one is indeterminate; none at all: both are indeterminate (HYPOTHESES.md's "Verdicts"). No YOLOv8s model (§5):
    both are indeterminate (no model). Mixed: B − C has the opposite sign on system CPU with the idle baseline
    subtracted, from /proc/stat or from /proc/schedstat.
  - M9-H2 (§2), from the YOLOv8n pass, and the same rules on the YOLOv8s pass as secondary verdicts: D and the other
    differences are tools/m9_coco.py's, in percentage points, unrounded (tools/m9_coco.h2_verdicts). The pass
    invalid ×2: both verdicts indeterminate; no injection (§5, stream_session.M9_NO_INJECTION): indeterminate (no
    injection); for YOLOv8s, no model: indeterminate (no model).
  - §6's tables: m9_s per point and arm with §3's values; the paired differences C − B (a descriptive 95% t interval,
    df = pairs − 1, none below 2 pairs); next to them, across sessions and labelled so, M1's, M6's and M7's B and C with
    YOLOv8n at the same points (M7's at 5 channels × 30 fps only if n_30 = 5); P_cap,s and every run of its session;
    m9_acc's tables per model, arm and rule, with the folds, the differences, the bootstrap interval, the tensors'
    MAE and the images above the guard's limit; next to them, labelled as obtained under other inputs, M4's INT8
    values; every run and pass, valid or not; the connections of §4 from each session's sshd.txt and the operator's
    notes of the reads on the stream PC (--pc-reads).
Records, under results/: m9/<UTC>_m9_s (the sweep's sessions); calibration/<UTC>_p_cap_s; m9/<UTC>_m9_pass_<model>
(a pass's record: pass.csv, tensors.tsv, outputs.csv), m9/<UTC>_m9_eval_<model> (tools/m9_coco.py's m9_eval.csv) and
m9/<UTC>_m9_bootstrap_<model> (its m9_bootstrap.csv), <model> being yolov8n or yolov8s.
Standard library only, so that it also runs on the board.
Usage, from the repository:
  python3 tools/m9_report.py [--pc-reads FILE] [--out FILE]
  --pc-reads  the operator's notes of the reads made on the stream PC (§4): one per line, "<UTC time> <session>"
Exit 0, or 2 when a session, or a run or pass that counts, cannot be read.
"""
import argparse
import csv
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
import stream_session as ss  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KIND = "m9"
REPETITIONS = 3  # M9 §4
THRESHOLD = Fraction(1, 4)  # M9-H1: (B − C) / B ≥ 0.25
MIN_FPS = Fraction(475, 100)  # H1's rule (PROTOCOL §7.4)
H1_RATE = 40  # 8 channels × 5 inferences per second (§2)
CV_LIMIT = Fraction(1, 10)  # PROTOCOL §9.3's CV flag, on process CPU of B and of C at each point (§4)
MODELS = ("yolov8n", "yolov8s")
ARM_NAMES = {"b": "B", "c": "C", "r": "R", "c2": "C, second run"}
RULE_NAMES = {"map": "M4 §2.3's rule", "pipeline": "the pipeline's settings"}
STATS = (("ap", "AP@[.5:.95]"), ("ap50", "AP50"), ("ap75", "AP75"), ("ap_small", "AP small"),
         ("ap_medium", "AP medium"), ("ap_large", "AP large"), ("ar100", "AR@100"))  # §3
FOLDS = 5
M4_INT8 = {"ap": "36.8", "ap50": "51.9", "pipeline_ap": "30.6"}  # docs/report/M4.md: YOLOv8n INT8, PC-prepared inputs
A5_MAE = {"c": "2.41", "r": "4.54"}  # A5: the tensors' MAE against B's on 1,000 frames of video ①
REFERENCES = (  # §6, across sessions, YOLOv8n: (label, results/<kind>/<session glob>, phase, channels, condition)
    ("M1", "comparison/20261103T073439Z_main", "main", 8, "main"),
    ("M6", "m6/*_m6", "m6", 8, "main"),
    ("M7", "m7/*_m7_main", "m7_main", 8, "main"),
    ("M1", "comparison/20261103T101109Z_aux", "aux", 5, "aux"),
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


def h1_verdicts(by_run, p_cap, no_model=False):
    """M9-H1 (§2): {"spec", "practical", "b", "c", "ratio", "flags", "mixed", "n"} from the runs that count at H1's
    point, {(repetition, arm): values or None}; p_cap: P_cap,s as a Fraction, "missing", or None before it is fixed."""
    out = {"b": None, "c": None, "ratio": None, "flags": [], "mixed": None, "n": {}}
    if no_model:
        out.update(spec="indeterminate (no model)", practical="indeterminate (no model)")
        return out
    runs = {arm: [v for (_, a), v in sorted(by_run.items()) if a == arm and v is not None] for arm in ss.M9_ARMS}
    out["n"] = {arm: len(v) for arm, v in runs.items()}
    b, c = (exact_mean(v["process_cpu_s"] for v in runs[arm]) for arm in ss.M9_ARMS)
    out.update(b=b, c=c)
    saturated = p_cap in (None, "missing") or H1_RATE > Fraction(4, 5) * p_cap
    if b is None or c is None or b == 0:
        out.update(spec="indeterminate", practical="indeterminate (saturated)" if saturated else "indeterminate")
        out["flags"].append("no run that counts of " + " and ".join(a for a in ss.M9_ARMS if not runs[a]))
        return out
    out["ratio"] = (b - c) / b
    out["spec"] = "adopted" if out["ratio"] >= THRESHOLD else "rejected"
    short = [a for a in ss.M9_ARMS if len(runs[a]) < REPETITIONS]
    slow = [v.get("run", "a run") for arm in ss.M9_ARMS for v in runs[arm]
            if v.get("inference_fps_min") is None or v["inference_fps_min"] < MIN_FPS]
    if short:
        out["flags"].append(f"fewer than {REPETITIONS} runs that count of {' and '.join(short)}: the spec-literal "
                            "verdict uses those that exist")
    if slow:
        out["flags"].append(f"a channel below {float(MIN_FPS):g} fps in {', '.join(slow)}")
    if saturated:
        out["practical"] = "indeterminate (saturated)"
        out["flags"].append("P_cap,s is missing" if p_cap in (None, "missing") else "40 > 0.8 × P_cap,s")
    elif short or slow:
        out["practical"] = "indeterminate"
    else:
        out["practical"] = out["spec"]
    for arm in ss.M9_ARMS:  # §4: the CV flag of PROTOCOL §9.3 on process CPU
        v = [float(x["process_cpu_s"]) for x in runs[arm]]
        if len(v) >= 2 and statistics.fmean(v) and statistics.stdev(v) / statistics.fmean(v) > CV_LIMIT:
            out["flags"].append(f"CV of {arm}'s process CPU {statistics.stdev(v) / statistics.fmean(v):.2%}, above 10%")
    mixed = []
    for key, name in (("system_total_s", "/proc/stat"), ("schedstat_total_s", "/proc/schedstat")):
        sb, sc = (exact_mean(v.get(key) for v in runs[arm]) for arm in ss.M9_ARMS)
        if sb is not None and sc is not None and (sb - sc) * (b - c) < 0:
            mixed.append(name)
    out["mixed"] = mixed
    return out


def cv_flag(by_run, arm):
    v = [float(x["process_cpu_s"]) for (_, a), x in by_run.items() if a == arm and x is not None]
    if len(v) < 2 or not statistics.fmean(v):
        return None
    return statistics.stdev(v) / statistics.fmean(v)


def reference_values(root, channels, condition):
    """[(label, {arm: [values]})] of the earlier milestones' B and C with YOLOv8n at a point, across sessions."""
    out = []
    for label, pattern, phase, ch, cond in REFERENCES:
        if (ch, cond) != (channels, condition):
            continue
        dirs = sorted((root / "results").glob(pattern))
        if not dirs:
            continue
        runs = m3r.counting_runs(dirs, phase, ch, ("B", "C"))
        values = {a: [] for a in ("B", "C")}
        for (_, arm), d in sorted(runs.items()):
            if d is not None:
                values[arm].append(read_values(d, m6r.read_idle(d.parent), cond))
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


def acc_collect(root, model):
    """One model's accuracy pass: {"passes": [(record, header, rows)], "valid": that pass or None, "status", "eval":
    (header, rows) or None, "bootstrap": (header, rows) or None, "tensors": summary or None}. status: "valid",
    "invalid ×2" (two or more passes, none valid: missing, §4), "invalid" (one invalid pass) or "not run"."""
    passes = []
    for d in latest(root, f"m9_pass_{model}"):
        if (d / "pass.csv").exists():
            header, rows = keyed(d / "pass.csv")
            passes.append((d, header, rows))
    valid = next((p for p in reversed(passes) if p[2].get("valid") == "1" and p[1].get("run_kind") == KIND), None)
    status = "valid" if valid else "not run" if not passes else "invalid ×2" if len(passes) >= 2 else "invalid"
    out = {"passes": passes, "valid": valid, "status": status, "eval": None, "bootstrap": None, "tensors": None}
    if valid is None:
        return out
    for key, name, file in (("eval", f"m9_eval_{model}", "m9_eval.csv"),
                            ("bootstrap", f"m9_bootstrap_{model}", "m9_bootstrap.csv")):
        for d in reversed(latest(root, name)):
            if (d / file).exists():
                header, rows = keyed(d / file)
                if header.get("pass_record") == valid[0].name:
                    out[key] = (header, rows, d)
                    break
    if (valid[0] / "tensors.tsv").exists():
        out["tensors"] = tensors_summary(valid[0] / "tensors.tsv")
    return out


def number(rows, key):
    try:
        return float(rows[key])
    except (KeyError, ValueError):
        return None


def h2_verdicts(acc, no_injection=False, no_model=False):
    """M9-H2's verdicts for one model's pass (§2): {"spec", "practical", "d", "d_pipeline", "folds", "second"}."""
    out = {"d": None, "d_pipeline": None, "folds": [], "second": None}
    label = "indeterminate (no injection)" if no_injection else "indeterminate (no model)" if no_model else None
    if label is None and acc["status"] == "invalid ×2":
        label = "indeterminate"
    if label is None and (acc["valid"] is None or acc["eval"] is None):
        label = "not yet: " + ("the pass is not evaluated" if acc["valid"] else f"the pass is {acc['status']}")
    if label is not None:
        out.update(spec=label, practical=label)
        return out
    rows = acc["eval"][1]

    def three(arm):
        return (number(rows, f"diff_{arm}_map_all_ap"), number(rows, f"diff_{arm}_pipeline_all_ap"),
                [number(rows, f"diff_{arm}_map_fold{k}_ap") for k in range(FOLDS)])

    d, d_pipeline, folds = three("c")
    second = three("c2") if acc["valid"][1].get("c_twice") == "yes" else None
    if None in (d, d_pipeline, *folds) or (second is not None and None in (second[0], second[1], *second[2])):
        raise Unreadable(f"{acc['eval'][2].name}/m9_eval.csv lacks a difference §2 needs")
    spec, practical = _h2(d, d_pipeline, folds, second)
    out.update(spec=spec, practical=practical, d=d, d_pipeline=d_pipeline, folds=folds, second=second)
    return out


def _h2(d, d_pipeline, folds, second):
    """tools/m9_coco.py's h2_verdicts, restated here so that this tool needs no numpy (the two are tested equal)."""
    margin, fold_limit = -0.5, -1.0

    def holds(x, pipeline, in_folds):
        return x >= margin and pipeline >= margin and all(f >= fold_limit for f in in_folds)

    spec = "adopted" if d >= margin else "rejected"
    if d < margin and (second is None or second[0] < margin):
        return spec, "rejected"
    if holds(d, d_pipeline, folds) and (second is None or holds(*second)):
        return spec, "adopted"
    return spec, "indeterminate"


# ---------------------------------------------------------------- Markdown

def points_text(x, digits=2):
    return "–" if x is None else f"{x:+.{digits}f}"


def hypotheses_section(s, h1, acc, h2, p_cap):
    p_text = "not fixed" if p_cap is None else "missing" if p_cap == "missing" else fmt(p_cap, 4)
    out = ["## Hypotheses (§2)", "", "| Hypothesis | Values | Spec-literal | Practical |", "|---|---|---|---|"]
    label = "–" if p_cap is None else ss.m9_saturation(*ss.M9_H1_POINT, p_cap)
    values = (f"B {fmt(h1['b'])} s, C {fmt(h1['c'])} s, (B − C) / B {fmt(h1['ratio'], 4)}; runs that count: "
              + ", ".join(f"{a} {n}" for a, n in h1["n"].items()) + f"; P_cap,s {p_text}, H1's point {label}")
    out.append(f"| M9-H1 | {values} | {h1['spec']} | {h1['practical']} |")
    for model in MODELS:
        h, a = h2[model], acc[model]
        name = "M9-H2" if model == "yolov8n" else "M9-H2, secondary (YOLOv8s)"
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
                       f"{points_text(number(b, 'd_interval_high'), 3)}" if b.get("identity_check") == "1"
                       else "; bootstrap interval not computed")
        if a["tensors"]:
            values += f"; images above the guard's limit: {len(a['tensors']['listed'])}"
        out.append(f"| {name} | {values} | {h['spec']} | {h['practical']} |")
    out += ["", "Differences are in percentage points, C − B (and R − B), from unrounded values. The secondary verdicts "
            "never replace M9-H2's (§2).", "", "Flags and notes:", ""]
    notes = [f"M9-H1: {f}" for f in h1["flags"]]
    if h1["mixed"]:
        notes.append("M9-H1 is *mixed*: B − C has the opposite sign on system CPU less idle from "
                     + " and ".join(h1["mixed"]))
    elif h1["mixed"] is not None:
        notes.append("M9-H1 is not mixed: B − C has the same sign on both measures of system CPU, where they exist")
    for point, by_run in s["points"].items():
        for arm in ss.M9_ARMS:
            cv = cv_flag(by_run, arm)
            if cv is not None and cv > CV_LIMIT:
                notes.append(f"{point[0]} ch {point[1]}: CV of {arm}'s process CPU {cv:.2%}, above 10% (§4)")
    out += [f"- {n}" for n in dict.fromkeys(notes)] or ["- none"]
    return out


def point_section(s, root):
    out = ["## m9_s per point and arm (§3, §6)", "", "Mean ± sample sd (n) over the runs that count. " + LATENCY_NOTE
           + " The columns of another session are YOLOv8n's, across sessions and builds: descriptive only.", ""]
    for (channels, condition), by_run in s["points"].items():
        refs = reference_values(root, channels, condition)
        if condition == "aux" and channels != 5:
            refs = []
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


def p_cap_section(root, p_cap, session):
    out = ["## P_cap,s (§3, §8 step 3)", ""]
    if session is None:
        return out + ["P_cap,s is not fixed yet (stream_session.M9_P_CAP_S)."]
    d = root / "results" / "calibration" / session
    out += [f"Session `{session}`: P_cap,s = " + ("missing (no run is valid, §5)" if p_cap == "missing" else
                                                  f"{fmt(p_cap, 4)} inferences per second, the median of its valid "
                                                  "`--with-post` runs on 3 cores")
            + f"; n_30 = {ss.m9_n30(p_cap)}; 0.8 × P_cap,s = "
            + ("–" if p_cap == "missing" else fmt(Fraction(4, 5) * p_cap, 4))
            + ". Next to it: YOLOv8n's P_cap 194.2083 and raw 70.7250 on 1 core (A7); the zoo's published "
            "single-core ratio YOLOv8s / YOLOv8n 38.0 / 73.5 = 0.517 (another party's numbers).", "",
            "| Run | Measurement | Cores | Attempt | Exit | Inferences per second | rknn_run (ms) | Post (ms) | Bind (ms) "
            "| NPU load (%) |", "|---" * 10 + "|"]
    with open(d / "runs.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            summary = d / r["dir"] / "summary.csv"
            v = ss.summary_values(summary)[1] if summary.exists() else {}
            out.append(f"| `{r['dir']}` | {r['measurement']} | {r['cores']} | {r['attempt']} | {r['exit']} | "
                       + " | ".join(text(v.get(k, "")) for k in ("inferences_per_s", "run_ms_mean", "post_ms_mean",
                                                                  "bind_ms_mean", "npu_load_mean")) + " |")
    return out


def acc_section(acc, h2):
    out = ["## m9_acc (§3, §6)", "",
           "AP and AR in percent, over the 5,000 frames; differences in percentage points. M9's values are of images "
           "scaled up into 1080p frames and are not comparable with M4's or with published values (§1). Labelled as "
           f"obtained under other inputs: M4's YOLOv8n INT8 on PC-prepared inputs, AP {M4_INT8['ap']}, AP50 "
           f"{M4_INT8['ap50']}, and {M4_INT8['pipeline_ap']} at the pipeline's settings.", ""]
    for model in MODELS:
        a = acc[model]
        out += [f"### {model}", "", f"Pass: {a['status']}." + (f" Record `{a['valid'][0].name}`." if a["valid"] else ""),
                ""]
        if a["eval"] is None:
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
        if a["bootstrap"]:
            b = a["bootstrap"][1]
            out += ["Bootstrap of D (§3, M4 §2.3's rule, a paired bootstrap over images, 2,000 resamples, seed "
                    f"{b.get('seed')}): " + (f"{points_text(number(b, 'd_interval_low'), 3)} to "
                                              f"{points_text(number(b, 'd_interval_high'), 3)} (2.5th and 97.5th "
                                              "percentiles); no rule uses it."
                                              if b.get("identity_check") == "1" else
                                              f"not computed: {b.get('not_computed')}"), ""]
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


def passes_section(acc):
    out = ["## Every pass (§6)", "", "| Model | Record | Run kind | Position | Valid | Images | Reason | Seconds | VmHWM "
           "(kB) | Highest temperature (m°C) | C twice | Dump images differing (b / c / r) | Images above the guard |",
           "|---" * 13 + "|"]
    n = 0
    for model in MODELS:
        for k, (d, header, rows) in enumerate(acc[model]["passes"], 1):
            n += 1
            out.append(f"| {model} | `{d.name}` | {header.get('run_kind', '')} | attempt {k} | "
                       f"{yes(rows.get('valid') == '1')} | {rows.get('images', '')} | {text(rows.get('reason', ''))} | "
                       f"{rows.get('seconds', '')} | {rows.get('vm_hwm_kb', '')} | {rows.get('temp_max_mc', '')} | "
                       f"{header.get('c_twice', '')} | "
                       + " / ".join(rows.get(f"dump_images_differing_{a}", "–") for a in ("b", "c", "r"))
                       + f" | {text(rows.get('images_above_guard_list', ''))} |")
    if not n:
        out.append("| none | | | | | | | | | | | | |")
    return out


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
    no_model = ss.m9_model_sha256(root) is None
    p_cap, session = ss.m9_p_cap_s(root=root / "results" / "calibration")
    sessions = sorted(d for d in (root / "results" / KIND).glob("*_m9_s")
                      if d.is_dir() and re.fullmatch(ss.SESSION_NAME + "m9_s", d.name))
    s = s_collect(sessions, "missing" if p_cap is None else p_cap)
    h1 = h1_verdicts(s["points"].get(ss.M9_H1_POINT, {}), p_cap, no_model and not sessions)
    acc = {model: acc_collect(root, model) for model in MODELS}
    h2 = {"yolov8n": h2_verdicts(acc["yolov8n"], ss.M9_NO_INJECTION),
          "yolov8s": h2_verdicts(acc["yolov8s"], ss.M9_NO_INJECTION, no_model)}
    out = ["# M9 tables", "",
           "Generated by `tools/m9_report.py` from the records of M9's sweep, of P_cap,s's session and of the accuracy "
           "passes with their evaluation ([prereg/M9.md](../../prereg/M9.md)); nothing here is edited by hand. Every "
           "value is computed from the records' values and rounded only here; CPU values are per window.", ""]
    calibration = root / "results" / "calibration" / session if session else None
    for section in (sessions_section(s), hypotheses_section(s, h1, acc, h2, p_cap), point_section(s, root),
                    p_cap_section(root, p_cap, session), acc_section(acc, h2), passes_section(acc),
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
