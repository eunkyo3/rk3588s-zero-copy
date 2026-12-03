#!/usr/bin/env python3
"""M8's tables and verdicts (prereg/M8.md §2, §3, §4, §5 and §6) from the records of its two sweeps, m8_cap (B and
C on cpu0-3, PROTOCOL §10's search and confirmation) and m8_lat (B and C with the staggered sampler at 8, 16 and 32
channels), and of the two measurements of §8 step 3, L_A55 and P_cap,A55.

The runs that count (§4): in m8_cap, the runs the schedule took (stream_session.h3_replay with M8_CAP_PHASES and the
stop at L_A55, or 32 if it is missing); in m8_lat, per repetition, point and arm, the valid run of the session that
completed the repetition (an invalid ×2 run counts as missing). A session that stream_session.M8_SUPERSEDED names (§5,
§9) never counts: its runs are listed in a section of their own. L_A55 is stream_session.m8_l_a55's, from the sessions
of the decode-only search on cpu0-3 (results/calibration/<UTC>_limit_a55); P_cap,A55 is the median inferences per second
of the valid runs of the latest results/calibration/<UTC>_p_cap_a55 (tools/m8_calib.sh) with M8's settings.
  - M8-H1 (§2): n_B and n_C, the counts the schedule confirmed. Spec-literal: adopted if n_C ≥ n_B, else rejected.
    Practical: indeterminate (ceiling reached) if both are at least L_A55 − 1, indeterminate (no decode-only limit) if
    L_A55 is missing, else as the spec-literal one. L_A55 = 0: m8_cap is not run, and both are indeterminate. A search
    not complete at the end of the third session of m8_cap that made a run: both are indeterminate (search not
    completed). A count at the search's stop that the other arm does not reach is a lower bound, and so is n_C − n_B.
  - M8-H2 (§2), at 8 channels, and the same rules at 16 and 32 channels as secondary verdicts: the p99 of each run is
    summary.csv's latency_p99_ms, bench_main's PROTOCOL §7.3 p99, and the drop rate Q1 drops over sampled frames, both
    in exact arithmetic (fractions.Fraction) on the records' decimal values. Spec-literal: adopted if C's mean p99 is
    lower than B's. Practical: adopted if p99(C, r) ≤ 0.9 × p99(B, r) for r = 1, 2, 3 and C's mean drop rate is at
    most 1 percentage point above B's; rejected if C's mean p99 ≥ B's; indeterminate otherwise, and whenever an arm
    has fewer than 3 runs that count or a run that counts of either arm fails the manipulation check. A threshold met
    exactly counts as met (A17's reading).
  - The manipulation check (§2): the spread of a run's arrival phases, tools/m1_phases.py's (restated in
    tools/m6_report.py), compared unrounded with 133.3 ms; a run whose spread cannot be computed (a channel without a
    frame in the window) does not show the stagger either. The sampler rule, seq % 6 == (channel − 1) % 6 for every
    frame of frames.csv (tools/m2_checks.py's), and the stagger error of M2 §3.1 are reported for every run.
  - §3's description of what bound an arm in m8_cap, from the means over its valid confirmation runs at n + 1 (at n,
    and the label "the search's stop", when n is the stop): the four A55 cores (cpu0-3's /proc/schedstat busy time, no
    idle baseline subtracted, at least 0.90 of 4 × the window), the two preprocessing threads (their group's CPU at
    least 0.90 of 2 × the window), the NPU (the mean NPU load of the three cores at least 0.90 of the same mean in
    P_cap,A55's valid runs, or of A7's 91% if P_cap,A55 is missing); "not shown" if none holds or no run is valid. The
    NPU's load is the mean of samples.csv's npu_load0 to npu_load2 over the one-second samples in the window (rows
    warmup − 1 to warmup + window − 1, as src/core/report.cpp takes them).
  - §6's tables: every m8_cap run in order and each arm's path; the values and labels at n and n + 1; P_cap,A55 and
    5 × n; the decode-only search next to A9's on cpu4-7; M1.1's single A55 runs next to m8_cap's runs at 8 channels;
    m8_lat per point and arm, with the paired differences C − B (a descriptive 95% t interval, df = pairs − 1, none
    below 2 pairs); next to them, across sessions and labelled so, M7's unstaggered B and C at 8 channels, M1's at 16
    and 32 and M2's staggered C at 8; every run, valid or not; the connections of §4 from each session's sshd.txt and
    the operator's notes of the reads on the stream PC (--pc-reads).
Standard library only, so that it also runs on the board.
Usage, from the repository:
  python3 tools/m8_report.py [--pc-reads FILE] [--out FILE]    every M8 session, results/m8/<UTC>_<sweep>
  python3 tools/m8_report.py --session DIR [--session DIR ...] [--pc-reads FILE] [--out FILE]
                                                               these sessions of the two sweeps, or smoke tests
                                                               (<UTC>_<sweep>_smoke)
  --pc-reads  the operator's notes of the reads made on the stream PC (§4): one per line, "<UTC time> <session>",
              the time as 2026-12-01T10:20:00Z; blank lines and lines from "#" on are left out
Exit 0, or 2 when a session, or a run that counts, cannot be read.
"""
import argparse
import csv
import datetime as dt
import re
import statistics
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m3_report as m3r  # noqa: E402  (counting_runs, mean_sd, cv)
import m6_report as m6r  # noqa: E402  (run values, phases, the runs' bookkeeping, paired, the tables' helpers)
import stream_session as ss  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KIND = "m8"  # results/m8/<UTC>_<sweep> (M8 §8 step 2)
SWEEPS = ("m8_cap", "m8_lat")
REPETITIONS = 3  # M8 §4
DECIDING = 8  # M8 §2: the 8-channel verdicts are M8-H2's; 16 and 32 give secondary ones
STRIDE = 6  # the main condition samples 1 frame in 6 (M2 §3.1)
PERIOD_MS = 200.0  # and so a channel's period
SHOWN_MS = Fraction("133.3")  # M8 §2: the manipulation check, the spread compared unrounded
RATIO = Fraction(9, 10)  # M8 §2: p99(C, r) ≤ 0.9 × p99(B, r)
DROP_PP = Fraction(1, 100)  # M8 §2: C's mean drop rate at most 1 percentage point above B's
CV_LIMIT = Fraction(1, 10)  # M8 §4: the CV flag of the p99 of B and of C at each point
SUSTAIN_FPS = Fraction(475, 100)  # HYPOTHESES H3, PROTOCOL §7.4
BOUND = Fraction(9, 10)  # M8 §3: the labels' 0.90
A7_NPU_LOAD = Fraction(91)  # M8 §3: the NPU load A7's P_cap runs read, if P_cap,A55 is missing
P_CAP_SETTINGS = {"run_kind": "calibration", "cpus": "a55", "idle_s": "600", "warmup_s": "20", "duration_s": "120"}
P_CAP_RUNS = 3  # M8 §8 step 3
LABELS = ("the four A55 cores", "the two preprocessing threads", "the NPU")  # M8 §3
A9_LIMIT = Path("results/calibration/20261103T000647Z_limit")  # A9's decode-only search on cpu4-7
M11_A55 = "a55"  # results/m1.1/<UTC>_a55: M1.1's single A55 runs (A12)
REFERENCES = (  # §6, across sessions: (label, results/<kind>, sweep, channels, arms, its arms for completeness)
    ("M7, unstaggered", "m7", "m7_main", 8, ("B", "C"), None),
    ("M1, unstaggered", "comparison", "main", 16, ("B", "C"), ("B", "C")),
    ("M1, unstaggered", "comparison", "main", 32, ("B", "C"), ("B", "C")),
    ("M2, staggered", "m2", "m2_main", 8, ("C",), ("C", "Cp")),
)
PAIRED_METRICS = (("p50_exact", "Latency p50", "ms"), ("p99_exact", "Latency p99", "ms"),
                  ("stage_q2_wait_p50_ms", "Q2 wait p50", "ms"), ("process_cpu_s", "Process CPU", "s"))  # §6
LAT_ROWS = (  # (key, label, digits): §6, m8_lat per point and arm
    (("p50_exact", "Latency p50 (ms)", 3), ("p99_exact", "Latency p99 (ms)", 3))
    + tuple((f"stage_{k}_{p}_ms", f"Stage {name}, {p} (ms)", 3) for k, name, _, _ in m6r.STAGES for p in ("p50", "p99"))
    + (("mpp_hold_p50_ms", "MPP hold t2a − t0, p50 (ms)", 3), ("mpp_hold_p99_ms", "MPP hold t2a − t0, p99 (ms)", 3),
       ("arrival_spread_ms", "Arrival phases, spread (ms)", 1), ("arrival_drift_ms", "Arrival phases, drift (ms)", 1),
       ("stagger_error_ms", "Stagger error (ms)", 1), ("drop_rate", "Drop rate", 5),
       ("inference_fps_min", "Inference rate, lowest channel (fps)", 3),
       ("inference_fps_mean", "Inference rate, channel mean (fps)", 3), ("process_cpu_s", "Process CPU (s)", 3))
    + m6r.SYSTEM_ROWS
    + (("temp_max_mc", "Highest temperature (m°C)", 0), ("rss_window_max_kb", "VmRSS, highest (kB)", 0)))
BOUND_ROWS = (  # (key, label, digits): §3's values for what may have bound a run of m8_cap
    ("pipeline_cpu_s", "Pipeline threads' CPU, allowed cpu0-3 (s)", 3), ("pipeline_share", "Of 4 × the window", 4),
    ("metrics_cpu_s", "The metrics thread's CPU, cpu4 (s)", 3),
    ("cpu03_busy_s", "cpu0-3 busy, /proc/schedstat, no idle subtracted (s)", 3),
    ("cpu03_share", "Of 4 × the window", 4),
    ("threads_dec_s", "Decoder group (s)", 3), ("threads_pre_s", "Preprocessing group (s)", 3),
    ("pre_share", "Preprocessing, of 2 × the window", 4), ("threads_npu_s", "NPU workers (s)", 3),
    ("npu_load_core0", "NPU load, core 0 (%)", 1), ("npu_load_core1", "NPU load, core 1 (%)", 1),
    ("npu_load_core2", "NPU load, core 2 (%)", 1), ("npu_load_mean", "NPU load, mean of the three (%)", 1),
    ("inference_fps_min", "Inference rate, lowest channel (fps)", 3), ("drift_max_s", "Drift, highest channel (s)", 3),
    ("decoder_drops", "Decoder drops", 0), ("q1_drops", "Q1 drops", 0),
    ("stage_q1_wait_p50_ms", "Q1 wait p50 (ms)", 3), ("stage_q2_wait_p50_ms", "Q2 wait p50 (ms)", 3),
    ("stage_prepare_p50_ms", "Preparation p50 (ms)", 3))
A55_ROWS = (("process_cpu_s", "Process CPU (s)", 3), ("latency_p50_ms", "Latency p50 (ms)", 3),
            ("latency_p99_ms", "Latency p99 (ms)", 3), ("stage_prepare_p50_ms", "Preparation p50 (ms)", 3),
            ("stage_q1_wait_p50_ms", "Q1 wait p50 (ms)", 3), ("stage_q2_wait_p50_ms", "Q2 wait p50 (ms)", 3),
            ("inference_fps_min", "Inference rate, lowest channel (fps)", 3), ("drop_rate", "Drop rate", 5),
            ("temp_max_mc", "Highest temperature (m°C)", 0))  # §6: M1.1's single A55 runs next to m8_cap's at 8
LATENCY_NOTE = ("The staggered sampler sets one term of the arrival phases, the sampler's; the start offsets stay as "
                "they come (M8 §2).")
SLOT_NOTE = ("Slot: the run's place in its session's sequence (runs.tsv's seq), its position in its session; a repeat "
             "shares the slot of the run it repeats.")
LOG_TIME = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) (.*)$")
JOURNAL_TIME = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)\s")


class Unreadable(ValueError):
    """A record that cannot be read."""


# ---------------------------------------------------------------- one run

def window_samples(header, rows):
    """The one-second samples in the window, as src/core/report.cpp and tools/calib_npu.cpp take them: rows warmup − 1
    to warmup + window − 1 of samples.csv."""
    w, d = int(header["warmup_s"]), int(header["duration_s"])
    return rows[w - 1:w + d]


def npu_loads(run_dir):
    """§3: {npu_load_core0..2: the mean of samples.csv's npu_load<c> over the window's samples, npu_load_mean: the mean
    of the three}, as Fractions; {} without a sample."""
    header, rows = ss.read_csv(Path(run_dir) / "samples.csv")
    win = window_samples(header, rows)
    if not win:
        return {}
    out = {f"npu_load_core{c}": Fraction(sum(int(r[f"npu_load{c}"]) for r in win), len(win)) for c in range(3)}
    out["npu_load_mean"] = sum(out.values(), Fraction(0)) / 3
    return out


def sampler_broken(frames, stride=STRIDE):
    """M8 §2's sampler rule, as tools/m2_checks.py computes it: the frames of frames.csv whose seq breaks
    seq % 6 == (channel − 1) % 6."""
    return [f for f in frames if int(f["seq"]) % stride != (int(f["channel"]) - 1) % stride]


def stagger_error(phases_ms, period_ms=PERIOD_MS, stride=STRIDE):
    """M2 §3.1's stagger error, as tools/m2_checks.py computes it: the largest circular distance, over the channel
    index k, between phases_ms[k] − phases_ms[0] and (k mod 6) × 33.3 ms on the 200 ms circle."""
    worst = 0.0
    for k, p in enumerate(phases_ms):
        d = abs((p - phases_ms[0] - (k % stride) * period_ms / stride) % period_ms)
        worst = max(worst, min(d, period_ms - d))
    return worst


def shown(spread_ms):
    """M8 §2's manipulation check: whether the spread, unrounded, is at least 133.3 ms; False without a spread. The
    spread is a floating-point value, as tools/m1_phases.py computes it, and is compared as one, not rounded first."""
    return spread_ms is not None and spread_ms >= float(SHOWN_MS)


def failed_conditions(channel_rows):
    """§3: {"rate", "drift", "drops"}: how many channels failed each condition of "sustained" (HYPOTHESES H3): an
    inference rate below 4.75 fps, a receive drift above 1 s, a decoder drop."""
    return {"rate": sum(1 for r in channel_rows if Fraction(r["inference_fps"]) < SUSTAIN_FPS),
            "drift": sum(1 for r in channel_rows if Fraction(r["drift_max_s"]) > 1),
            "drops": sum(1 for r in channel_rows if int(r["decoder_drops"]) > 0)}


def failed_text(fails):
    parts = [f"{what} in {fails[k]} channel{'s' if fails[k] != 1 else ''}"
             for k, what in (("rate", "inference rate below 4.75 fps"), ("drift", "drift above 1 s"),
                             ("drops", "decoder drops")) if fails.get(k)]
    return "; ".join(parts) or "none"


def run_values(run_dir, idle, cap=False):
    """{key: value} of one bench_main run: tools/m6_report.py's run values, and M8's: p99_exact and p50_exact
    (summary.csv's decimal values as Fractions), the sampler rule's broken frames, the phases' stagger error, the
    manipulation check ("shown"), "sustained" with the conditions that failed, and for a run of m8_cap (cap) §3's
    values of what may have bound it. Raises whatever reading a partial record fails with."""
    run_dir = Path(run_dir)
    v = m6r.run_values(run_dir, idle)
    header, rows = ss.read_csv(run_dir / "summary.csv")
    s = {r["key"]: r["value"] for r in rows}
    window_s = Fraction(s["window_s"])
    v["p50_exact"], v["p99_exact"] = m6r.exact(s.get("latency_p50_ms")), m6r.exact(s.get("latency_p99_ms"))
    v["mpp_hold_p50_ms"], v["mpp_hold_p99_ms"] = (m6r.exact(s.get("mpp_hold_p50_ms")),
                                                  m6r.exact(s.get("mpp_hold_p99_ms")))
    frames = ss.read_csv(run_dir / "frames.csv")[1]
    v["sampler_broken"] = len(sampler_broken(frames))
    warmup_ns = int(header["warmup_s"]) * 10**9
    end_ns = warmup_ns + round(window_s * 10**9)
    t0 = {}
    for f in frames:
        if warmup_ns <= int(f["t4_ns"]) < end_ns:
            t0.setdefault(int(f["channel"]), []).append(int(f["t0_ns"]))
    channel_rows = ss.read_csv(run_dir / "channels.csv")[1]
    if t0 and len(t0) == len(channel_rows):  # every channel has frames in the window
        v["stagger_error_ms"] = stagger_error([m6r.phase(t0[c], PERIOD_MS * 1e6) / 1e6 for c in sorted(t0)])
    else:
        v["stagger_error_ms"] = None
    v["shown"] = shown(v["arrival_spread_ms"])
    v["fails"] = failed_conditions(channel_rows)
    v["sustained"] = bool(channel_rows) and not any(v["fails"].values())
    v["drift_max_s"] = max((Fraction(r["drift_max_s"]) for r in channel_rows), default=None)
    v["decoder_drops"] = sum(int(r["decoder_drops"]) for r in channel_rows)
    v["q1_drops"] = sum(int(r["q1_drops_in_window"]) for r in channel_rows)
    v["channels"] = int(header["channels"])
    if cap:
        pipeline = metrics = other = Fraction(0)
        for t in ss.read_csv(run_dir / "threads.csv")[1]:
            cpus, cpu = ss.cpu_list(t["affinity"]), Fraction(t["cpu_s_in_window"])
            if cpus and cpus <= {0, 1, 2, 3}:
                pipeline += cpu
            elif cpus == {4}:
                metrics += cpu
            else:
                other += cpu
        busy = m6r.exact(s.get("schedstat_cpu0-3_s"))
        v.update(pipeline_cpu_s=pipeline, metrics_cpu_s=metrics, other_affinity_cpu_s=other,
                 pipeline_share=pipeline / (4 * window_s), cpu03_busy_s=busy,
                 cpu03_share=None if busy is None else busy / (4 * window_s),
                 pre_share=v["threads_pre_s"] / (2 * window_s), **npu_loads(run_dir))
    return v


def read_values(run_dir, idle, cap=False):
    """run_values, with a failure to read raised as Unreadable, which names the run."""
    try:
        return run_values(run_dir, idle, cap)
    except m6r.READ_ERRORS as e:
        raise Unreadable(f"{Path(run_dir).parent.name}/{Path(run_dir).name}: {type(e).__name__}: {e}") from None


# ---------------------------------------------------------------- the hypotheses (§2)

def h1_verdicts(n, l_a55, status):
    """M8-H1's verdicts (§2) as a dict: "spec", "practical", "difference" (n_C − n_B, or None), "stop", "notes" (the
    lower bounds and why a verdict is indeterminate). n: {"B": n_B, "C": n_C}, or None while the schedule has not
    confirmed them; l_a55: stream_session.m8_l_a55's value (an int, "missing" or None); status: m8_cap's (complete,
    ended, started, new, waiting, not run)."""
    out = {"spec": "indeterminate", "practical": "indeterminate", "difference": None, "notes": [],
           "stop": ss.m8_cap_stop(l_a55)}
    notes = out["notes"]
    if l_a55 is None:
        notes.append("L_A55 is not fixed (§8 step 3): no verdict yet")
        out["spec"] = out["practical"] = "not yet"
        return out
    if l_a55 == 0:
        notes.append("L_A55 = 0: no count passed on cpu0-3, m8_cap is not run, and both verdicts are indeterminate "
                     "(§2)")
        return out
    if status == "ended":
        out["spec"] = out["practical"] = "indeterminate (search not completed)"
        notes.append("the search and confirmation were not complete at the end of the third session of m8_cap that "
                     "made a run: no further session is run, and the runs found so far are reported (§2)")
        return out
    if n is None:
        out["spec"] = out["practical"] = "not yet"
        notes.append("the search and confirmation are not complete: no verdict yet")
        return out
    nb, nc, stop = n["B"], n["C"], out["stop"]
    out["difference"] = nc - nb
    out["spec"] = "adopted" if nc >= nb else "rejected"
    if l_a55 == "missing":
        out["practical"] = "indeterminate (no decode-only limit)"
        notes.append("L_A55 is missing: the search stopped at the cap of 32, and the ceiling rule has no basis (§2)")
    elif nb >= l_a55 - 1 and nc >= l_a55 - 1:
        out["practical"] = "indeterminate (ceiling reached)"
        notes.append(f"both n_B and n_C are at least L_A55 − 1 = {l_a55 - 1} (§2)")
    else:
        out["practical"] = out["spec"]
    for a, b in (("C", "B"), ("B", "C")):
        if n[a] == stop and n[b] < stop:
            notes.append(f"n_{a} = {n[a]} is the search's stop, which n_{b} does not reach: n_{a} is a lower bound, "
                         "and so is n_C − n_B (§2)")
    return out


def h2_verdicts(by_rep):
    """M8-H2's rules (§2) at one point, in exact arithmetic, as a dict: "n", "means" (p99), "drops" (mean drop rates),
    "ratios" {repetition: p99(C, r) / p99(B, r)}, "spec", "practical", "flags". by_rep: {(repetition, arm): the values
    of the run that counts, or None for an invalid ×2 run}."""
    runs = {a: [(r, v) for (r, arm), v in sorted(by_rep.items()) if arm == a and v is not None] for a in ss.M8_ARMS}
    out = {"n": {a: len(runs[a]) for a in ss.M8_ARMS}, "means": {}, "drops": {}, "ratios": {}, "spec": "indeterminate",
           "practical": "indeterminate", "flags": []}
    flags = out["flags"]
    empty = [a for a in ss.M8_ARMS if not runs[a]]
    if empty:
        flags.append(f"no run that counts of {', '.join(empty)}: both verdicts are indeterminate (§2)")
        return out
    p99 = {a: {r: v["p99_exact"] for r, v in runs[a]} for a in ss.M8_ARMS}
    unreadable = [v["run"] for a in ss.M8_ARMS for _, v in runs[a] if v["p99_exact"] is None]
    if unreadable:
        flags.append(f"no p99 in {', '.join(unreadable)}: both verdicts are indeterminate")
        return out
    for a in ss.M8_ARMS:
        x = list(p99[a].values())
        out["means"][a] = m6r.exact_mean(x)
        if m6r.cv_above(x, CV_LIMIT):
            flags.append(f"CV of {a}'s p99 {100 * m3r.cv([float(y) for y in x]):.2f}%, above 10% (§4)")
    out["spec"] = "adopted" if out["means"]["C"] < out["means"]["B"] else "rejected"
    practical_ok = True
    few = [f"{a} {out['n'][a]}" for a in ss.M8_ARMS if out["n"][a] < REPETITIONS]
    if few:
        flags.append(f"fewer than 3 runs that count ({', '.join(few)}): the spec-literal verdict uses the runs that "
                     "exist (§2)")
        practical_ok = False
    not_shown = [v["run"] for a in ss.M8_ARMS for _, v in runs[a] if not v["shown"]]
    if not_shown:
        flags.append(f"stagger not shown in {', '.join(not_shown)}: the practical verdict is indeterminate, and the "
                     "spec-literal one is taken from the runs that count (§2)")
        practical_ok = False
    out["ratios"] = {r: p99["C"][r] / p99["B"][r] for r in sorted(set(p99["B"]) & set(p99["C"])) if p99["B"][r]}
    drops = {a: [v["drop_rate"] for _, v in runs[a]] for a in ss.M8_ARMS}
    if any(d is None for a in ss.M8_ARMS for d in drops[a]):
        flags.append("a run that counts has no drop rate: the practical verdict is indeterminate")
        practical_ok = False
    else:
        out["drops"] = {a: m6r.exact_mean(drops[a]) for a in ss.M8_ARMS}
    if not practical_ok:
        return out
    within = all(r in p99["B"] and r in p99["C"] and p99["C"][r] <= RATIO * p99["B"][r]
                 for r in range(1, REPETITIONS + 1))
    if within and out["drops"]["C"] - out["drops"]["B"] <= DROP_PP:
        out["practical"] = "adopted"
    elif out["means"]["C"] >= out["means"]["B"]:
        out["practical"] = "rejected"
    else:
        out["practical"] = "indeterminate"
    return out


# ---------------------------------------------------------------- the records

def runs_rows(session_dirs):
    return m6r.runs_rows(session_dirs)


def split_superseded(session_dirs):
    """(the sessions whose runs can count, the superseded ones), by stream_session.M8_SUPERSEDED, read at run time."""
    dirs = [Path(d) for d in session_dirs]
    return [d for d in dirs if d.name not in ss.M8_SUPERSEDED], [d for d in dirs if d.name in ss.M8_SUPERSEDED]


def attempts(session_dirs, phases, cap, counted, position=None):
    """Every attempt of the sessions, in order (stream_session.load_records), with its runs.tsv row's slot, reasons,
    trip samples and times, and its values. An attempt whose record cannot be read gets {} and the problem, unless it
    counts (counted: {(session, name)}): then Unreadable. position(record) gives its place in its repetition's order."""
    dirs = {Path(d).name: Path(d) for d in session_dirs}
    rows = runs_rows(dirs.values())
    idle = {name: m6r.read_idle(d) for name, d in dirs.items()}
    out = []
    for r in ss.load_records(list(dirs.values()), phases):
        key = (r["session"], r["name"])
        row, run_dir, problem = rows.get(key, {}), dirs[r["session"]] / r["name"], ""
        try:
            values = read_values(run_dir, idle[r["session"]], cap)
        except Unreadable as e:
            if key in counted:
                raise Unreadable(f"a run that counts cannot be read: {e}") from None
            values, problem = {}, ("no run directory" if not run_dir.is_dir() else f"record unreadable ({e})")
        values.update(run=f"{r['session']}/{r['name']}", seq=row.get("seq", ""), arm=r["variant"])
        out.append(dict(r, values=values, counts=key in counted, seq=row.get("seq", ""), problem=problem,
                        position=position(r) if position else None, trip_samples=row.get("trip_samples", ""),
                        start_utc=row.get("start_utc", ""), end_utc=row.get("end_utc", ""),
                        reasons="the session ended during the run" if r["lost"] else row.get("reasons", "")))
    return out


def cap_collect(session_dirs, calibration, smoke=False):
    """m8_cap's runs: {"sessions", "superseded", "l_a55", "l_a55_sessions", "stop", "status", "ran", "n", "trials"
    (each with its records' names, "counted" and "invalid_x2"), "every", "superseded_runs", "paths" {arm: [counted
    trials]}}. calibration: where the sessions of the decode-only search are. A smoke test (smoke) takes its stop from
    its result.csv and no L_A55."""
    sessions, superseded = split_superseded(session_dirs)
    start = ss.H3_START
    if smoke:  # its --cap and --start, from its result.csv (cmd_m8_cap's rows stop and start)
        rows = next((ss.summary_values(d / "result.csv")[1] for d in sessions if (d / "result.csv").exists()), {})
        stop, start = int(rows.get("stop", 0)) or None, int(rows.get("start", ss.H3_START))
        l_a55, l_sessions = "none (a smoke test)", []
    else:
        l_a55, l_sessions = ss.m8_l_a55(calibration)
        stop = ss.m8_cap_stop(l_a55)
    ran = [d.name for d in sessions if ss.has_rows(d / "started.tsv")]
    records = ss.load_records(sessions, ss.M8_CAP_PHASES)
    trials = ss.h3_trials(records)
    n, status = None, ("waiting" if stop is None else "not run" if stop == 0 else "new")
    if stop:
        try:
            _, nxt, n, _, _ = ss.h3_replay(trials, stop, start, ss.M8_CAP_PHASES)
        except ss.Stop as e:
            raise Unreadable(f"m8_cap: {e}") from None
        status = "complete" if nxt is None else ("ended" if len(ran) >= ss.M8_CAP_SESSIONS and not smoke else
                                                 "started" if sessions else "new")
    last = {f"{r['session']}/{r['name']}": r for r in records}
    for t in trials:
        t["invalid_x2"] = t["final"] and not last[t["names"][-1]]["valid"]
    counted = {tuple(name.split("/", 1)) for t in trials if t.get("counted") for name in t["names"][-1:]}
    every = attempts(sessions, ss.M8_CAP_PHASES, True, counted)
    of_trial = {name: t for t in trials for name in t["names"]}
    for e in every:
        name = f"{e['session']}/{e['name']}"
        t = of_trial[name]
        if e["counts"]:
            e["why"] = ""
        elif e["lost"]:
            e["why"] = "lost"
        elif t["names"][-1] != name:
            e["why"] = "an invalid first attempt: its repeat is the run's last attempt"
        elif not t["final"]:
            e["why"] = "an invalid first attempt whose session ended before its repeat"
        else:
            e["why"] = "the schedule did not take it: its interleaved pair was redone in a later session"
        if e["problem"] and not e["lost"]:
            e["why"] += f"; {e['problem']}"
    old = attempts(superseded, ss.M8_CAP_PHASES, True, set())
    for e in old:
        e["why"] = "superseded (M8 §5, §9)"
    paths = {a: [t for t in trials if t.get("counted") and t["variant"] == a] for a in ss.M8_ARMS}
    return {"sessions": sessions, "superseded": superseded, "l_a55": l_a55, "l_a55_sessions": list(l_sessions),
            "stop": stop, "status": status, "ran": ran, "n": n, "trials": trials, "every": every,
            "superseded_runs": old, "paths": paths}


def values_at(c, arm, channels):
    """The values of the valid confirmation runs of arm at channels that the schedule took."""
    by_name = {f"{e['session']}/{e['name']}": e for e in c["every"]}
    out = []
    for t in c["paths"].get(arm, []):
        if t["phase"] == ss.M8_CAP_PHASES[1] and t["channels"] == channels and not t["invalid_x2"]:
            e = by_name.get(t["names"][-1])
            if e and e["valid"] and e["values"]:
                out.append(e["values"])
    return out


def mean_key(runs, key):
    """The exact mean of key over runs where it has a value, None without one."""
    x = [Fraction(v[key]) for v in runs if v.get(key) is not None]
    return m6r.exact_mean(x) if x else None


def label(runs, p_cap_load, at_stop=False):
    """§3's description of what bound an arm, from the means over runs (its valid confirmation runs at n + 1, or at n
    when n is the stop): [labels]. p_cap_load: the mean NPU load of the three cores in P_cap,A55's valid runs, None if
    it is missing (A7's 91% is then taken)."""
    if at_stop:
        return ["the search's stop"]
    if not runs:
        return ["not shown"]
    out = []
    cores, pre, npu = mean_key(runs, "cpu03_share"), mean_key(runs, "pre_share"), mean_key(runs, "npu_load_mean")
    if cores is not None and cores >= BOUND:
        out.append(LABELS[0])
    if pre is not None and pre >= BOUND:
        out.append(LABELS[1])
    if npu is not None and npu >= BOUND * (A7_NPU_LOAD if p_cap_load is None else p_cap_load):
        out.append(LABELS[2])
    return out or ["not shown"]


def lat_counting(session_dirs, records):
    """({(repetition, arm, channels): run directory or None}, {repetition: the session that completed it}) of m8_lat:
    per complete repetition, the valid run of each of its six of the session that completed it, None for an invalid ×2
    run (§4), as stream_session.m8_lat_state completes them."""
    by_name = {Path(d).name: Path(d) for d in session_dirs}
    out, completed_in = {}, {}
    for rep, order in ss.m8_lat_plan():
        recs = [r for r in records if r["repetition"] == rep]
        for s in dict.fromkeys(r["session"] for r in recs):
            mine = [r for r in recs if r["session"] == s]
            if all(any(r["variant"] == a and r["channels"] == ch and (r["valid"] or r["attempt"] == 2) for r in mine)
                   for a, ch in order):
                for a, ch in order:
                    valid = [r for r in mine if r["variant"] == a and r["channels"] == ch and r["valid"]]
                    out[(rep, a, ch)] = by_name[s] / valid[-1]["name"] if valid else None
                completed_in[rep] = s
                break
    return out, completed_in


def lat_position(r):
    """A run's place in its repetition's order (M8 §4's table), 1-based; None outside the table."""
    order = ss.M8_LAT_ORDERS.get(r["repetition"], ())
    return order.index((r["variant"], r["channels"])) + 1 if (r["variant"], r["channels"]) in order else None


def lat_collect(session_dirs):
    """m8_lat's runs: {"sessions", "superseded", "complete", "points": {channels: {(repetition, arm): values or None}},
    "every", "superseded_runs"}."""
    sessions, superseded = split_superseded(session_dirs)
    records = ss.load_records(sessions, ("m8_lat",))
    counting, completed_in = lat_counting(sessions, records)
    counted = {(d.parent.name, d.name) for d in counting.values() if d is not None}
    every = attempts(sessions, ("m8_lat",), False, counted, lat_position)
    replaced_by = {old: s for (s, _), row in runs_rows(sessions).items() for old in (row.get("replaces") or "").split()}
    values_of = {(e["session"], e["name"]): e["values"] for e in every}
    for e in every:
        rep, key = e["repetition"], f"{e['session']}/{e['name']}"
        if e["counts"]:
            e["why"] = ""
        elif e["lost"]:
            e["why"] = "lost"
        elif not e["valid"]:
            e["why"] = ("invalid ×2: counts as missing" if e["attempt"] == 2 and completed_in.get(rep) == e["session"]
                        else "invalid")
        elif key in replaced_by:
            e["why"] = f"its repetition was rerun in {replaced_by[key]} (runs.tsv replaces)"
        elif rep in completed_in and completed_in[rep] != e["session"]:
            e["why"] = f"repetition {rep} was completed in {completed_in[rep]}"
        elif rep not in completed_in:
            e["why"] = "its repetition is not complete"
        else:
            e["why"] = "another run of its arm, point and repetition counts"
        if e["problem"] and not e["lost"]:
            e["why"] += f"; {e['problem']}"
    points = {ch: {(rep, a): (values_of[(d.parent.name, d.name)] if d is not None else None)
                   for (rep, a, c), d in counting.items() if c == ch} for ch in ss.M8_LAT_POINTS}
    old = attempts(superseded, ("m8_lat",), False, set(), lat_position)
    for e in old:
        e["why"] = "superseded (M8 §5, §9)"
    return {"sessions": sessions, "superseded": superseded, "complete": sorted(completed_in), "points": points,
            "every": every, "superseded_runs": old}


def p_cap_collect(calibration):
    """P_cap,A55 (§3, §8 step 3) from the latest results/calibration/<UTC>_p_cap_a55 with M8's settings (session.txt):
    {"session", "runs": [(name, exit, values)], "valid": [values], "median", "npu_load_mean", "means": {...}}, or
    {"session": None} without one. A run is valid when it exited 0 and its summary says valid 1 (A7's rules)."""
    found = sorted(d for d in Path(calibration).glob("*_p_cap_a55")
                   if d.is_dir() and re.fullmatch(ss.SESSION_NAME + "p_cap_a55", d.name)
                   and (d / "session.txt").exists()
                   and all(ss.keyed(ss.read_text(d / "session.txt")).get(k) == v for k, v in P_CAP_SETTINGS.items()))
    if not found:
        return {"session": None, "runs": [], "valid": [], "median": None, "npu_load_mean": None, "means": {}}
    d = found[-1]
    with open(d / "runs.tsv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    runs, valid = [], []
    for r in rows:
        run = d / r["dir"]
        try:
            _, s = ss.summary_values(run / "summary.csv") if (run / "summary.csv").exists() else ({}, {})
            loads = npu_loads(run) if (run / "samples.csv").exists() else {}
        except (ss.Stop, *m6r.READ_ERRORS) as e:
            raise Unreadable(f"{d.name}/{r['dir']}: {e}") from None
        v = {k: m6r.exact(s.get(k)) for k in ("inferences_per_s", "run_ms_mean", "post_ms_mean", "bind_ms_mean",
                                               "npu_load_mean_core0", "npu_load_mean_core1", "npu_load_mean_core2",
                                               "temp_max_mc", "process_cpu_s")}
        v.update(loads, ok=r["exit"] == "0" and s.get("valid") == "1", name=r["dir"], attempt=r["attempt"])
        runs.append(v)
        if v["ok"]:
            valid.append(v)
    out = {"session": d, "runs": runs, "valid": valid, "means": {}}
    out["median"] = statistics.median(v["inferences_per_s"] for v in valid) if valid else None
    out["npu_load_mean"] = mean_key(valid, "npu_load_mean") if valid else None
    for k in ("run_ms_mean", "post_ms_mean", "bind_ms_mean", "npu_load_core0", "npu_load_core1", "npu_load_core2",
              "npu_load_mean"):
        out["means"][k] = mean_key(valid, k)
    return out


def limit_runs(session_dir):
    """The attempts of a decode-only search's session, from its runs.tsv (and started.tsv for one the session's death
    cut short): [{seq, name, phase, channels, repetition, attempt, valid, passed, reasons}]."""
    rows = runs_rows([session_dir])
    return sorted(rows.values(), key=lambda r: (int(r["seq"]), int(r["attempt"])))


def references(root):
    """§6, across sessions: {(label, sweep, channels): {arm: [values of its runs that count]}}, and M1.1's single A55
    runs {arm: [values]}: tools/m3_report.py's counting_runs over the earlier sweeps' sessions."""
    out = {}
    for label_, kind, sweep, channels, arms, all_arms in REFERENCES:
        dirs = sorted(d for d in (root / "results" / kind).glob(f"*_{sweep}")
                      if d.is_dir() and re.fullmatch(ss.SESSION_NAME + sweep, d.name)
                      and d.name not in (ss.M7_SUPERSEDED if kind == "m7" else ()))
        variants = all_arms or ss.m7_arms(sweep)
        counting = m3r.counting_runs(dirs, sweep, channels, variants) if dirs else {}
        out[(label_, sweep, channels)] = {a: [m6r.read_values(m6r.run_values, d, m6r.read_idle(d.parent))
                                              for (_, arm), d in sorted(counting.items()) if arm == a and d is not None]
                                          for a in arms}
    dirs = sorted(d for d in (root / "results" / "m1.1").glob(f"*_{M11_A55}")
                  if d.is_dir() and re.fullmatch(ss.SESSION_NAME + M11_A55, d.name))
    counting = m3r.counting_runs(dirs, M11_A55, 8, ("B", "C")) if dirs else {}
    a55 = {a: [m6r.read_values(m6r.run_values, d, m6r.read_idle(d.parent))
               for (_, arm), d in sorted(counting.items()) if arm == a and d is not None] for a in ("B", "C")}
    return out, a55


# ---------------------------------------------------------------- the connections (§4)

def utc(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def journal_lines(path):
    """[(UTC time or None, line)] of an sshd.txt: its journal lines, without the header and journalctl's "-- " notes."""
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.startswith(("# ", "-- ")):
            continue
        m = JOURNAL_TIME.match(line)
        t = None
        if m:
            zone = m.group(2).replace(":", "")
            t = dt.datetime.strptime(m.group(1) + ("+0000" if zone == "Z" else zone), "%Y-%m-%dT%H:%M:%S%z")
        out.append((t, line))
    return out


def session_spans(d):
    """[(start, end, what)] of a session: its idle period (session.log, from "idle for" to the soc-thermal baseline) and
    each attempt (runs.tsv's start_utc and end_utc)."""
    spans = []
    log = Path(d) / "session.log"
    if log.exists():
        idle = baseline = None
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            m = LOG_TIME.match(line)
            if m and m.group(2).startswith("idle for ") and idle is None:
                idle = utc(m.group(1))
            elif m and m.group(2).startswith("soc-thermal baseline") and baseline is None:
                baseline = utc(m.group(1))
        if idle:
            spans.append((idle, baseline or idle, "the idle period"))
    for r in runs_rows([d]).values():
        if r.get("start_utc") and r.get("end_utc"):
            spans.append((utc(r["start_utc"]), utc(r["end_utc"]), r["name"]))
    return spans


def where(t, spans):
    """The run or the idle period of a session a time fell in, or "between runs"."""
    if t is None:
        return "unknown (no time)"
    hit = [what for start, end, what in spans if start <= t <= end + dt.timedelta(seconds=1)]
    return ", ".join(hit) or "between runs"


def read_pc_reads(path):
    """[(UTC time, session, the line)] of the operator's notes (--pc-reads)."""
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            raise Unreadable(f"{path}: not \"<UTC time> <session>\": {line!r}")
        try:
            out.append((utc(parts[0]), parts[1], line))
        except ValueError:
            raise Unreadable(f"{path}: not a UTC time: {parts[0]!r}") from None
    return out


# ---------------------------------------------------------------- Markdown

def fmt(x, digits=3):
    return m6r.fmt(x, digits)


def text(x):
    return m6r.text(x)


def cell(values, digits=3):
    return m6r.cell(values, digits)


def yes(b):
    return "yes" if b else "no"


def verdict_line(h):
    return f"{h['spec']} | {h['practical']}"


def status_line(cap, lat, smoke):
    if smoke:
        return ("**A smoke test:** its settings are not the protocol's, and it counts for nothing. The verdicts below "
                "are §2's arithmetic on its runs, not M8's outcome.")
    cap_done = cap["status"] in ("complete", "ended", "not run")
    if cap_done and len(lat["complete"]) == REPETITIONS:
        return "Both sweeps are complete, or ended by §2's rules: the verdicts below are M8's (§2)."
    return (f"**No outcome yet:** m8_cap is {cap['status']}, and {len(lat['complete'])} of {REPETITIONS} repetitions "
            "of m8_lat are complete. The verdicts below are §2's arithmetic on the runs that count so far.")


def hypotheses_section(cap, lat, h1, h2, smoke):
    n = cap["n"] or {}
    out = ["## Hypotheses (§2)", "", status_line(cap, lat, smoke), "",
           "| Hypothesis | Point | Values | Spec-literal | Practical |", "|---|---|---|---|---|"]
    diff = "–" if h1["difference"] is None else str(h1["difference"])
    out.append(f"| M8-H1 | main condition, cpu0-3 | n_B {n.get('B', '–')}, n_C {n.get('C', '–')}, n_C − n_B "
               f"{diff}, L_A55 {cap['l_a55'] if cap['l_a55'] is not None else 'not fixed'}, stop "
               f"{cap['stop'] if cap['stop'] is not None else '–'} | {verdict_line(h1)} |")
    for ch in ss.M8_LAT_POINTS:
        h = h2[ch]
        means = ", ".join(f"{a} {fmt(h['means'].get(a))}" for a in ss.M8_ARMS)
        ratios = ", ".join(f"r{r} {fmt(x, 4)}" for r, x in sorted(h["ratios"].items())) or "–"
        drops = ", ".join(f"{a} {fmt(h['drops'].get(a), 5)}" for a in ss.M8_ARMS) if h["drops"] else "–"
        name = "M8-H2" if ch == DECIDING else "M8-H2, secondary"
        out.append(f"| {name} | {ch} ch, staggered | mean p99 (ms) {means}; p99(C, r) / p99(B, r) {ratios}; mean drop "
                   f"rate {drops} | {verdict_line(h)} |")
    out += ["", "Flags and notes:", ""]
    lines = [f"- M8-H1: {x}" for x in h1["notes"]]
    lines += [f"- M8-H2 at {ch} channels: {x}" for ch in ss.M8_LAT_POINTS for x in h2[ch]["flags"]]
    out += lines or ["- none"]
    out += ["", "The 8-channel verdicts are M8-H2's; those at 16 and 32 channels are secondary and never replace them "
            "(§2). Neither hypothesis judges H2 or H3 again: H3 stays indeterminate (ceiling reached) on cpu4-7, and "
            "H2 rejected at 5 channels × 30 fps (§2). One board, one image, one model, file-backed RTSP streams at "
            "1080p."]
    return out


def manipulation_section(lat):
    out = ["## The manipulation check (§2), per run that counts", "",
           "The spread of the arrival phases, compared unrounded with 133.3 ms; the sampler rule (every frame of "
           "frames.csv with seq % 6 == (channel − 1) % 6) and the stagger error of M2 §3.1 for each run. A run that "
           "fails the check stays valid and counts, flagged stagger not shown. " + LATENCY_NOTE, "",
           "| Point | Repetition | Arm | Run | p99 (ms) | Spread (ms) | Stagger shown | Sampler rule | "
           "Stagger error (ms) |",
           "|---|---|---|---|---|---|---|---|---|"]
    rows = 0
    for ch in ss.M8_LAT_POINTS:
        for (rep, arm), v in sorted(lat["points"][ch].items()):
            if v is None:
                out.append(f"| {ch} | {rep} | {arm} | invalid ×2: missing | | | | | |")
            else:
                out.append(f"| {ch} | {rep} | {arm} | `{v['run']}` | {fmt(v['p99_exact'])} | "
                           f"{fmt(v['arrival_spread_ms'], 4)} | {yes(v['shown'])} | "
                           f"{'held' if v['sampler_broken'] == 0 else str(v['sampler_broken']) + ' frames break it'} | "
                           f"{fmt(v['stagger_error_ms'], 1)} |")
            rows += 1
    if not rows:
        out.append("| none | | | | | | | | |")
    return out


def cap_runs_section(cap):
    out = ["## m8_cap: every run of the search and confirmation, in order (§6)", "",
           "Every attempt, valid or not. Sustained: as HYPOTHESES H3 defines it; a run invalid ×2 counts as not "
           "sustained and is flagged (PROTOCOL §10 step 3). Counts: whether the schedule took it. " + SLOT_NOTE, "",
           "| Session | Slot | Run | Arm | Phase | Channels | Repetition | Attempt | Valid | Reasons | Sustained | "
           "Failed | VmRSS, highest (kB) | Highest temperature (m°C) | Trip samples | Counts |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in cap["every"]:
        v = e["values"]
        sus = "–" if not e["valid"] or not v else yes(v.get("sustained"))
        out.append(f"| `{e['session']}` | {e['seq']} | `{e['name']}` | {e['variant']} | {e['phase']} | {e['channels']} "
                   f"| {e['repetition']} | {e['attempt']} | {yes(e['valid'])} | {text(e['reasons'])} | {sus} | "
                   f"{failed_text(v['fails']) if v.get('fails') else '–'} | {fmt(v.get('rss_window_max_kb'), 0)} | "
                   f"{fmt(v.get('temp_max_mc'), 0)} | "
                   f"{text(e['trip_samples'])} | {'yes' if e['counts'] else text(e['why'])} |")
    if not cap["every"]:
        out.append("| none |" + " |" * 15)
    out += ["", "### Each arm's path through the schedule", ""]
    for a in ss.M8_ARMS:
        steps = [f"{'search' if t['phase'] == ss.M8_CAP_PHASES[0] else 'confirm'} {t['channels']}"
                 + (f" r{t['repetition']}" if t["phase"] == ss.M8_CAP_PHASES[1] else "")
                 + (": invalid ×2, not sustained" if t["invalid_x2"] else ": sustained" if t["sustained"]
                    else ": not sustained") for t in cap["paths"][a]]
        out.append(f"- {a}: " + ("; ".join(steps) or "no run yet"))
        flagged = [t for t in cap["paths"][a] if t["invalid_x2"]]
        if flagged:
            reasons = {f"{e['session']}/{e['name']}": e["reasons"] for e in cap["every"]}
            out.append(f"  - runs of {a} invalid ×2, counted as not sustained (§5): " + "; ".join(
                f"`{t['names'][-1]}` ({text(reasons.get(t['names'][-1], ''))})" for t in flagged))
    return out


def bound_section(cap, p_cap):
    load = p_cap["npu_load_mean"]
    basis = (f"{fmt(load, 2)}%, the mean NPU load of P_cap,A55's valid runs" if load is not None else
             "A7's 91%: P_cap,A55 is missing (§5)")
    out = ["## m8_cap: what bound each arm (§3)", "",
           f"From the means over each arm's valid confirmation runs at n and at n + 1. The NPU label's reference is "
           f"{basis}; its threshold is 0.90 of that. The labels are a description, not a verdict.", ""]
    n = cap["n"]
    if not n:
        return out + ["No arm's n is confirmed yet: no label."]
    out += ["| Value | " + " | ".join(f"{a} at {k}" for a in ss.M8_ARMS for k in ("n", "n + 1")) + " |",
            "|---|" + "---|" * 4]
    cols = []
    for a in ss.M8_ARMS:
        for c in (n[a], n[a] + 1):
            cols.append(values_at(cap, a, c) if 1 <= c <= cap["stop"] else None)
    heads = [f"{n[a]}" if k == 0 else (f"{n[a] + 1}" if n[a] + 1 <= cap["stop"] else "none (the stop)")
             for a in ss.M8_ARMS for k in (0, 1)]
    out.append("| Channels | " + " | ".join(heads) + " |")
    out.append("| Valid runs | " + " | ".join("–" if c is None else str(len(c)) for c in cols) + " |")
    for key, name, digits in BOUND_ROWS:
        out.append(f"| {name} | " + " | ".join("–" if c is None else cell([v.get(key) for v in c], digits)
                                               for c in cols) + " |")
    out += [""]
    for a in ss.M8_ARMS:
        at_stop = n[a] == cap["stop"]
        runs = values_at(cap, a, n[a] if at_stop else n[a] + 1)
        out.append(f"- {a}: n = {n[a]}; " + ", ".join(label(runs, load, at_stop)))
    return out


def p_cap_section(cap, p_cap):
    out = ["## P_cap,A55 (§3, §8 step 3)", ""]
    if p_cap["session"] is None:
        return out + ["No session of `tools/m8_calib.sh` with M8's settings in results/calibration/: P_cap,A55 is "
                      "missing (§5)."]
    out += [f"Session `{p_cap['session'].name}`; P_cap,A55 = "
            + (f"{fmt(p_cap['median'], 4)} inferences per second, the median of {len(p_cap['valid'])} valid runs."
               if p_cap["median"] is not None else "missing: no run is valid (§5)."), "",
            "| Run | Attempt | Valid | Inferences per second | rknn_run mean (ms) | Post-processing mean (ms) | "
            "Bind mean (ms) | NPU load 0, 1, 2 (%) | Mean of the three (%) |", "|---|---|---|---|---|---|---|---|---|"]
    for v in p_cap["runs"]:
        loads = ", ".join(fmt(v.get(f"npu_load_core{c}"), 1) for c in range(3))
        out.append(f"| `{v['name']}` | {v['attempt']} | {yes(v['ok'])} | {fmt(v['inferences_per_s'], 4)} | "
                   f"{fmt(v['run_ms_mean'])} | {fmt(v['post_ms_mean'])} | {fmt(v['bind_ms_mean'])} | {loads} | "
                   f"{fmt(v.get('npu_load_mean'), 1)} |")
    m = p_cap["means"]
    out += ["", f"Means over the valid runs: rknn_run {fmt(m.get('run_ms_mean'))} ms, post-processing "
                f"{fmt(m.get('post_ms_mean'))} ms, bind {fmt(m.get('bind_ms_mean'))} ms, NPU load "
                f"{fmt(m.get('npu_load_mean'), 2)}%. It is an upper bound only, as P_cap is (PROTOCOL §6.2): it has "
                "no decoding and no preparation."]
    if cap["n"]:
        out.append("5 × n next to it: " + ", ".join(f"{a} {5 * cap['n'][a]}" for a in ss.M8_ARMS) + " inferences per "
                   "second.")
    return out


def limit_section(cap, calibration, root):
    out = ["## The decode-only search on cpu0-3, L_A55 (§8 step 3)", "",
           f"L_A55 = {cap['l_a55'] if cap['l_a55'] is not None else 'not fixed'} "
           f"(from {', '.join(f'`{s}`' for s in cap['l_a55_sessions']) or 'no session'}). Every session of the search, "
           "and every run of it, next to A9's on cpu4-7. A session that stopped before its search completed is kept "
           "and flagged.", "",
           "| Search | Session | Status | Slot | Run | Channels | Attempt | Valid | Passed | Reasons |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    dirs = sorted(d for d in Path(calibration).glob(f"*_{ss.LIMIT_A55}")
                  if d.is_dir() and re.fullmatch(ss.SESSION_NAME + ss.LIMIT_A55, d.name))
    a9 = root / A9_LIMIT
    for what, d in [("cpu0-3", d) for d in dirs] + ([("cpu4-7 (A9)", a9)] if a9.is_dir() else []):
        result = d / "result.csv"
        rows = ss.summary_values(result)[1] if result.exists() else {}
        status = rows.get("session_status", "completed" if "L" in rows else "stopped: no result.csv")
        if d.name in ss.M8_SUPERSEDED:
            status += ", superseded"
        value = rows.get("L_A55", rows.get("L", "–"))
        for r in limit_runs(d):
            out.append(f"| {what} | `{d.name}` | {text(status)}, {value} | {r['seq']} | `{r['name']}` | "
                       f"{r['channels']} | {r['attempt']} | {yes(r.get('valid') == '1')} | "
                       f"{yes(r.get('passed') == '1')} | {text(r.get('reasons', ''))} |")
    return out


def a55_section(cap, a55):
    out = ["## m8_cap's runs at 8 channels, next to M1.1's single A55 runs (§6)", "",
           "M1.1's runs (A12) are of another session, so labelled.", "",
           "| Value | " + " | ".join(f"{a}, m8_cap" for a in ss.M8_ARMS) + " | "
           + " | ".join(f"{a}, M1.1 (another session)" for a in ss.M8_ARMS) + " |", "|---|" + "---|" * 4]
    ours = {a: [e["values"] for e in cap["every"] if e["variant"] == a and e["channels"] == 8 and e["valid"]
                and e["values"]] for a in ss.M8_ARMS}
    out.append("| Valid runs | " + " | ".join(str(len(ours[a])) for a in ss.M8_ARMS) + " | "
               + " | ".join(str(len(a55.get(a, []))) for a in ss.M8_ARMS) + " |")
    for key, name, digits in A55_ROWS:
        out.append(f"| {name} | " + " | ".join(cell([v.get(key) for v in ours[a]], digits) for a in ss.M8_ARMS) + " | "
                   + " | ".join(cell([v.get(key) for v in a55.get(a, [])], digits) for a in ss.M8_ARMS) + " |")
    return out


def lat_section(lat, refs):
    out = ["## m8_lat: per point and arm (§6)", "",
           "Mean ± sample sd (runs that count) per 120 s window. Latency p50 and p99 are summary.csv's, bench_main's "
           "PROTOCOL §7.3 percentiles, as the verdicts take them; the stage times are over the frames whose t4 is in "
           "the window. System CPU is the window's sum less the session's idle baseline. " + LATENCY_NOTE, ""]
    for ch in ss.M8_LAT_POINTS:
        per = {a: [v for (_, arm), v in sorted(lat["points"][ch].items()) if arm == a and v is not None]
               for a in ss.M8_ARMS}
        out += [f"### {ch} channels", "", "| Value | B | C |", "|---|---|---|",
                "| Runs that count | " + " | ".join(str(len(per[a])) for a in ss.M8_ARMS) + " |",
                "| Sampler rule held | " + " | ".join(f"{sum(1 for v in per[a] if v['sampler_broken'] == 0)} of "
                                                     f"{len(per[a])}" for a in ss.M8_ARMS) + " |"]
        for key, name, digits in LAT_ROWS:
            out.append(f"| {name} | " + " | ".join(cell([v.get(key) for v in per[a]], digits) for a in ss.M8_ARMS)
                       + " |")
        out += ["", "Paired differences C − B, over the repetitions with both runs (descriptive 95% t interval, df = "
                    "pairs − 1):", "", "| Metric | Pairs | Mean | 95% interval |", "|---|---|---|---|"]
        for key, name, unit in PAIRED_METRICS:
            d, mean, half = m6r.paired(lat["points"][ch], "C", "B", key)
            interval = "–" if half is None else f"{fmt(mean - half)} to {fmt(mean + half)}"
            out.append(f"| {name} ({unit}) | {len(d)} | {fmt(mean)} | {interval} |")
        out += ["", "Next to them, across sessions and labelled so (mean ± sd over their runs that count):", "",
                "| Source | Arm | Runs | Latency p50 (ms) | Latency p99 (ms) | Spread (ms) |",
                "|---|---|---|---|---|---|"]
        rows = 0
        for (label_, sweep, channels), per_arm in refs.items():
            if channels != ch:
                continue
            for a, runs in per_arm.items():
                out.append(f"| {label_}, `{sweep}` (another session) | {a} | {len(runs)} | "
                           f"{cell([v.get('latency_p50_ms') for v in runs])} | "
                           f"{cell([v.get('latency_p99_ms') for v in runs])} | "
                           f"{cell([v.get('arrival_spread_ms') for v in runs], 1)} |")
                rows += 1
        if not rows:
            out.append("| none | | | | | |")
        out.append("")
    return out


def lat_runs_section(lat):
    out = ["## m8_lat: every run (§6)", "",
           "Every attempt of the sessions that can count, valid or not, in session order. " + SLOT_NOTE + " Order: its "
           "place in its repetition's row of §4's table. Counts: whether it is a run that counts, and why not.", "",
           "| Session | Slot | Run | Repetition | Order | Arm | Channels | Attempt | Valid | Reasons | p50 (ms) | p99 "
           "(ms) | Spread (ms) | Shown | Drop rate | VmRSS, highest (kB) | Highest temperature (m°C) | Counts |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in lat["every"]:
        v = e["values"]
        out.append(f"| `{e['session']}` | {e['seq']} | `{e['name']}` | {e['repetition']} | {e['position'] or '–'} | "
                   f"{e['variant']} | {e['channels']} | {e['attempt']} | {yes(e['valid'])} | {text(e['reasons'])} | "
                   f"{fmt(v.get('p50_exact'))} | {fmt(v.get('p99_exact'))} | {fmt(v.get('arrival_spread_ms'), 1)} | "
                   f"{yes(v.get('shown')) if v else '–'} | {fmt(v.get('drop_rate'), 5)} | "
                   f"{fmt(v.get('rss_window_max_kb'), 0)} | {fmt(v.get('temp_max_mc'), 0)} | "
                   f"{'yes' if e['counts'] else text(e['why'])} |")
    if not lat["every"]:
        out.append("| none |" + " |" * 17)
    return out


def connections_section(session_dirs, pc_reads):
    out = ["## Connections during the sessions (§4)", "",
           "Every line of each session's sshd.txt (the board's journal of its SSH server from the start of the idle "
           "period to the session's end), and every read on the stream PC that the operator noted, with the run or the "
           "idle period it fell in. A connection does not by itself make a run invalid (§4).", "",
           "| Session | Time (UTC) | Fell in | What |", "|---|---|---|---|"]
    rows = 0
    spans = {d.name: session_spans(d) for d in session_dirs}
    for d in session_dirs:
        f = d / "sshd.txt"
        if not f.exists():
            out.append(f"| `{d.name}` | | | no sshd.txt |")
            rows += 1
            continue
        for t, line in journal_lines(f):
            out.append(f"| `{d.name}` | {t.astimezone(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ} | "
                       f"{where(t, spans[d.name])} | sshd: {text(line)} |" if t else
                       f"| `{d.name}` | | unknown (no time) | sshd: {text(line)} |")
            rows += 1
    for t, session, line in pc_reads:
        out.append(f"| `{session}` | {t:%Y-%m-%dT%H:%M:%SZ} | {where(t, spans.get(session, []))} | a read on the "
                   f"stream PC (the operator's note: {text(line)}) |")
        rows += 1
    if not rows:
        out.append("| none | | | |")
    return out


def superseded_section(cap, lat):
    out = ["## Superseded runs (§5, §9)", ""]
    olds = cap["superseded"] + lat["superseded"]
    if not olds:
        return out + ["No session is superseded (stream_session.M8_SUPERSEDED)."]
    out += ["Superseded by an amendment (stream_session.M8_SUPERSEDED): " + ", ".join(f"`{d.name}`" for d in olds)
            + ". They stay under their records and are reported; none of their runs counts.", "",
            "| Session | Run | Arm | Channels | Repetition | Attempt | Valid | Reasons |",
            "|---|---|---|---|---|---|---|---|"]
    for e in cap["superseded_runs"] + lat["superseded_runs"]:
        out.append(f"| `{e['session']}` | `{e['name']}` | {e['variant']} | {e['channels']} | {e['repetition']} | "
                   f"{e['attempt']} | {yes(e['valid'])} | {text(e['reasons'])} |")
    return out


def sessions_section(cap, lat):
    out = ["## Sessions", "", "| Sweep | Session | Attempts | Status | Ambient (°C) | Idle baseline | sshd.txt | "
           "Superseded |", "|---|---|---|---|---|---|---|---|"]
    for sweep, c in (("m8_cap", cap), ("m8_lat", lat)):
        attempts_in = {}
        for e in c["every"] + c["superseded_runs"]:
            attempts_in[e["session"]] = attempts_in.get(e["session"], 0) + 1
        for d in sorted(c["sessions"] + c["superseded"], key=lambda x: x.name):
            header, rows = ss.summary_values(d / "result.csv") if (d / "result.csv").exists() else ({}, {})
            out.append(f"| {sweep} | `{d.name}` | {attempts_in.get(d.name, 0)} | "
                       f"{text(rows.get('session_status', 'no result.csv'))} | {text(header.get('ambient_c', ''))} | "
                       f"{yes((d / 'idle_baseline.csv').exists())} | {yes((d / 'sshd.txt').exists())} | "
                       f"{yes(d in c['superseded'])} |")
    out += ["", f"m8_cap: {cap['status']}; its sessions that made a run: {len(cap['ran'])} (§4: no session after the "
                f"third, if the search is not complete). m8_lat: {len(lat['complete'])} of {REPETITIONS} repetitions "
                "complete."]
    return out


def report(sessions, root=ROOT, smoke=False, pc_reads=(), refs=None):
    """The Markdown tables of M8 (§2, §3, §6) from its sessions {sweep: [directories]}, superseded ones apart. root:
    the repository, whose results/calibration/ holds L_A55's and P_cap,A55's sessions and whose results/ the earlier
    sweeps' (refs: references(root), read when None)."""
    calibration = root / "results" / "calibration"
    cap = cap_collect(sessions.get("m8_cap", []), calibration, smoke)
    lat = lat_collect(sessions.get("m8_lat", []))
    p_cap = p_cap_collect(calibration)
    refs, a55 = references(root) if refs is None else refs
    h1 = h1_verdicts(cap["n"] if cap["status"] == "complete" else None, cap["l_a55"] if not smoke else
                     cap["stop"], cap["status"])
    h2 = {ch: h2_verdicts(lat["points"][ch]) for ch in ss.M8_LAT_POINTS}
    out = ["# M8 tables", "",
           "Generated by `tools/m8_report.py` from the records of M8's sweeps and of its measurements before "
           "`freeze-m8` ([prereg/M8.md](../../prereg/M8.md)); nothing here is edited by hand. Every value is computed "
           "from the records' values and rounded only here; CPU values are per window.", ""]
    for section in (sessions_section(cap, lat), hypotheses_section(cap, lat, h1, h2, smoke), manipulation_section(lat),
                    cap_runs_section(cap), bound_section(cap, p_cap), p_cap_section(cap, p_cap),
                    limit_section(cap, calibration, root), a55_section(cap, a55), lat_section(lat, refs),
                    lat_runs_section(lat),
                    connections_section(sorted(cap["sessions"] + lat["sessions"], key=lambda d: d.name), pc_reads),
                    superseded_section(cap, lat)):
        out += section + [""]
    return "\n".join(out).rstrip("\n") + "\n"


# ---------------------------------------------------------------- the sessions

def m8_sessions(root=None):
    """{sweep: every protocol session of it, results/m8/<UTC>_<sweep>, by name (UTC)}, superseded ones included.
    root: the repository, ROOT as it is when this is called (not when the module was loaded: prereg/M9.md §8 step
    2)."""
    root = ROOT if root is None else Path(root)
    return {sweep: sorted(d for d in (root / "results" / KIND).glob(f"*_{sweep}")
                          if d.is_dir() and re.fullmatch(ss.SESSION_NAME + sweep, d.name)) for sweep in SWEEPS}


def session_dirs(paths):
    """({sweep: [directories]}, smoke) of --session's directories: protocol sessions of the two sweeps, each with the
    earlier sessions of its sweep (a sweep spans sessions), or smoke tests (<UTC>_<sweep>_smoke) alone."""
    out, smoke, protocol = {s: [] for s in SWEEPS}, False, False
    for p in map(Path, paths):
        if not p.is_dir():
            raise ValueError(f"{p} is not a directory")
        sweep = next((s for s in SWEEPS if re.fullmatch(ss.SESSION_NAME + s + "(_smoke)?", p.name)), None)
        if sweep is None:
            raise ValueError(f"{p} is not a session of m8_cap or m8_lat")
        if p.name.endswith("_smoke"):
            smoke = True
            out[sweep].append(p)
        else:
            protocol = True
            out[sweep] += [d for d in p.parent.glob(f"*_{sweep}") if d.is_dir() and d.name <= p.name
                           and re.fullmatch(ss.SESSION_NAME + sweep, d.name)]
    if smoke and protocol:
        raise ValueError("a smoke test is read alone, without protocol sessions")
    return {s: sorted(set(v), key=lambda d: d.name) for s, v in out.items()}, smoke


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--session", action="append", help="a session of m8_cap or m8_lat (with the earlier ones of its "
                                                       "sweep), or a smoke test alone; again for the other sweep")
    ap.add_argument("--pc-reads", help="the operator's notes of the reads on the stream PC (§4)")
    ap.add_argument("--out", help="write the Markdown tables there")
    a = ap.parse_args(argv)
    try:
        sessions, smoke = session_dirs(a.session) if a.session else (m8_sessions(), False)
        reads = read_pc_reads(a.pc_reads) if a.pc_reads else []
        text_out = report(sessions, ROOT, smoke, reads)
    except (Unreadable, m6r.Unreadable, ValueError, OSError, ss.Stop) as e:
        print(f"m8_report: {e}", file=sys.stderr)
        return 2
    if a.out:
        Path(a.out).write_text(text_out, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text_out, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
