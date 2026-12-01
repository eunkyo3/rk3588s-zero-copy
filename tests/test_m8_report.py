#!/usr/bin/env python3
"""Tests for tools/m8_report.py (prereg/M8.md §2, §3, §4, §5 and §6): M8-H1's verdicts with L_A55 at the cap, below
it, below 8, 0 and missing, the search not completed, and the lower bounds; M8-H2's verdicts in exact arithmetic,
thresholds met exactly, missing runs, the manipulation check and the CV flag; the sampler rule, the stagger error and
the spread compared unrounded; §3's labels of what bound an arm; the runs that count across sessions in both sweeps,
superseded sessions, P_cap,A55, the connections of §4, and the report. Fixtures are written to a temporary directory.

Usage: python3 tests/test_m8_report.py
"""
import json
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m8_report as m8r  # noqa: E402
import stream_session as ss  # noqa: E402
from test_m6_report import IDLE, keyed, table  # noqa: E402

WARMUP, WINDOW = 20, 120
COMMIT = "c0" * 20
RUNS_COLUMNS = ("seq", "name", "phase", "variant", "channels", "condition", "repetition", "attempt", "exit", "valid",
                "passed", "reasons", "warnings", "trip_samples", "gate_soc_mc", "clock_offset_ms", "start_utc",
                "end_utc", "replaces")


def staggered(channels):
    """Phases in ms of a staggered run: channel k in slot k mod 6, 33.3 ms apart, plus a small start offset."""
    return [(ch - 1) % 6 * 200 / 6 + 0.5 * ch for ch in range(1, channels + 1)]


def write_run(d_, arm, channels, phase="m8_lat", rep=1, p99=50.0, p50=30.0, phases=None, broken=0, fps=5.0, drift=0.0,
              dec_drops=0, drops=0, window=WINDOW, cpu=20.0, sched03=None, pre=None, npu=(80, 80, 80), kind="m8",
              empty_channel=False):
    """One run of bench_main as src/core/report.cpp writes it: summary.csv, channels.csv, threads.csv, samples.csv,
    frames.csv and env.json. phases: each channel's arrival phase in ms (staggered by default where the phase is);
    broken: how many frames break the sampler rule; fps: one rate, or one per channel."""
    a55, stagger = phase in ss.A55_PHASES, phase in ss.STAGGERED_PHASES
    d_.mkdir(parents=True)
    header = {"start_time_utc": "2026-12-05T03:00:00Z", "prereg_m8_commit": ss.PREREG_M8_COMMIT,
              "freeze_m8_commit": "none", "run_kind": kind, "variant": arm, "channels": channels,
              "stagger": "on" if stagger else "off", "repetition": rep, "code_commit": COMMIT, "warmup_s": WARMUP,
              "duration_s": window}
    sampled = channels * 5 * window
    summary = {
        "window_s": window, "process_cpu_s": f"{cpu:.3f}", "process_cpu_a76_s": "0.000", "process_cpu_a55_s": "0.000",
        "process_cpu_unattributed_s": f"{cpu:.3f}", "system_cpu0-3_s": "1.000", "system_cpu4-5_s": f"{cpu / 2:.3f}",
        "system_cpu6-7_s": f"{cpu / 2:.3f}", "system_cpu_total_s": f"{cpu + 1:.3f}", "schedstat_version": "15",
        "schedstat_cpu0-3_s": f"{cpu / 2 if sched03 is None else sched03:.3f}", "schedstat_cpu4-5_s": "1.000",
        "schedstat_cpu6-7_s": "1.000", "schedstat_cpu_total_s": f"{cpu + 2:.3f}", "sampled_in_window": sampled,
        "q1_drops_in_window": drops, "drop_rate": f"{drops / sampled:.5f}", "latency_p50_ms": f"{p50:.3f}",
        "latency_p99_ms": f"{p99:.3f}", "mpp_hold_p50_ms": "5.000", "mpp_hold_p99_ms": "6.000",
        "temp_max_mc": 50000, "rss_window_max_kb": 250000}
    keyed(d_ / "summary.csv", header, summary)
    rates = fps if isinstance(fps, (list, tuple)) else [fps] * channels
    table(d_ / "channels.csv", header, ["channel", "decoded_in_window", "decode_fps", "drift_max_s", "decoder_drops",
                                        "sampled_in_window", "q1_drops_in_window", "processed_in_window",
                                        "inference_fps", "ended_early"],
          [(ch, 30 * window, "30.000", f"{drift:.3f}", dec_drops if ch == 1 else 0, 5 * window,
            drops if ch == 1 else 0, round(r * window), f"{r:.3f}", 0) for ch, r in zip(range(1, channels + 1), rates)])
    pipeline, metrics = ('"0-3"', '"4"') if a55 else ('"4-7"', '"0"')
    pre = cpu * 0.4 if pre is None else pre
    table(d_ / "threads.csv", header, ["tid", "comm", "affinity", "cpu_s_in_window"],
          [(1, "pre-0", pipeline, f"{pre / 2:.3f}"), (2, "pre-1", pipeline, f"{pre / 2:.3f}"),
           (3, "npu-0", pipeline, f"{cpu * 0.2:.3f}"), (4, "dec-1", pipeline, f"{cpu * 0.2:.3f}"),
           (5, "mpp_dec_parser", pipeline, f"{cpu * 0.2 - 0.1:.3f}"), (6, "metrics", metrics, "0.100")])
    table(d_ / "samples.csv", header, ["t_s", "npu_load0", "npu_load1", "npu_load2", "temp_mc_soc-thermal"],
          [(k + 1, *(npu if WARMUP - 1 <= k <= WARMUP + window - 1 else (0, 0, 0)), 45000)
           for k in range(WARMUP + window + 1)])
    phases = phases or (staggered(channels) if stagger else [1.0 * ch for ch in range(1, channels + 1)])
    frames, n = [], 0
    for ch in range(1, channels + 1):
        for j in range(4):
            if empty_channel and ch == 1 and j > 0:
                continue
            t0 = (10**9 if j == 0 else (WARMUP + 1) * 10**9 + (j - 1) * 2 * 10**8) + round(phases[ch - 1] * 10**6)
            seq = 6 * j + ((ch - 1) % 6 if stagger else 0) + (1 if n < broken else 0)
            n += 1
            t1, t2a = t0 + 10**6, t0 + 6 * 10**6
            t2b, t2c = t2a + 2 * 10**6, t2a + 22 * 10**5
            t3, t4 = t2c + 15 * 10**6, t2c + 16 * 10**6
            frames.append([ch, seq, 3000 * seq, t0, t1, t2a, t2b, t2c, t3, t4, 500, 0, 0, 3])
    table(d_ / "frames.csv", header, ["channel", "seq", "pts", "t0_ns", "t1_ns", "t2a_ns", "t2b_ns", "t2c_ns", "t3_ns",
                                      "t4_ns", "slot_wait_ns", "ctx", "slot", "detections"], frames)
    threads = [{"tid": 1, "comm": "pre-0", "affinity": pipeline.strip('"')},
               {"tid": 6, "comm": "metrics", "affinity": metrics.strip('"')}]
    (d_ / "env.json").write_text(json.dumps({
        "args": ["--variant", arm], "threads_at_window_start": threads,
        "cores": {"pipeline": "cpu0-3" if a55 else "cpu4-7", "metrics_thread": "cpu4" if a55 else "cpu0"},
        "sampler": {"stride": 6, "stagger": stagger}, "queues": {"K": 2}}), encoding="utf-8")
    return d_


def run_name(seq, phase, arm, channels, rep, attempt):
    return (f"{seq:02d}_{phase}_{arm}_{channels}ch" + (f"_r{rep}" if phase in ("m8_lat", "m8_cap_confirm") else "")
            + ("_repeat" if attempt == 2 else ""))


def write_session(d_, runs, kind="m8", status="completed", idle=True, result=None, sshd=None, log=None, minute=0):
    """A session of an M8 sweep. runs: [(phase, arm, channels, repetition, attempt, valid, options)] in run order; a
    run's directory is written unless it is a lost attempt (valid None: in started.tsv only). options: replaces
    (runs.tsv's), reasons, and write_run's options. Each attempt takes 3 minutes from minute."""
    d_.mkdir(parents=True)
    if idle:
        keyed(d_ / "idle_baseline.csv", {"run_kind": kind}, IDLE)
    keyed(d_ / "result.csv", {"run_kind": kind, "ambient_c": "23", "code_commit": COMMIT},
          {"session_status": status, **(result or {})})
    lines, started, seq, last = ["\t".join(RUNS_COLUMNS)], ["\t".join(RUNS_COLUMNS[:8] + ("start_utc",))], 0, None
    for k, (phase, arm, ch, rep, attempt, valid, options) in enumerate(runs):
        seq += not (attempt == 2 and last == (phase, arm, ch, rep))
        last = (phase, arm, ch, rep)
        name = run_name(seq, phase, arm, ch, rep, attempt)
        t = minute + 3 * k
        start = f"2026-12-05T{4 + t // 60:02d}:{t % 60:02d}:00Z"
        end = f"2026-12-05T{4 + (t + 2) // 60:02d}:{(t + 2) % 60:02d}:30Z"
        started.append("\t".join(map(str, [seq, name, phase, arm, ch, "main", rep, attempt, start])))
        if valid is None:
            continue
        run_opts = {key: x for key, x in options.items() if key not in ("replaces", "reasons")}
        write_run(d_ / name, arm, ch, phase, rep, kind=kind, **run_opts)
        sustained = all(r >= 4.75 for r in (run_opts.get("fps", 5.0) if isinstance(run_opts.get("fps"), list)
                                           else [run_opts.get("fps", 5.0)])) and run_opts.get("drift", 0) <= 1 \
            and not run_opts.get("dec_drops", 0)
        passed = ("1" if sustained else "0") if valid and phase in ss.M8_CAP_PHASES else ""
        lines.append("\t".join(map(str, [seq, name, phase, arm, ch, "main", rep, attempt, 0, int(valid), passed,
                                         options.get("reasons", "" if valid else "clock below fixed: npu_hz"), "", 0,
                                         40000, 0.5, start, end, options.get("replaces", "")])))
    (d_ / "runs.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d_ / "started.tsv").write_text("\n".join(started) + "\n", encoding="utf-8")
    if log:
        (d_ / "session.log").write_text(log, encoding="utf-8")
    if sshd is not None:
        (d_ / "sshd.txt").write_text("# command: journalctl\n# since_utc: x\n# until_utc: y\n" + sshd, encoding="utf-8")
    return d_


def lat_runs(reps=(1, 2, 3), p99=None, **options):
    """m8_lat's runs of the repetitions, in §4's order, valid; p99: {(arm, channels, rep): value} (B 50, C 40 by
    default); options: {(arm, channels, rep): write_run's options}."""
    p99 = p99 or {}
    out = []
    for rep in reps:
        for arm, ch in ss.M8_LAT_ORDERS[rep]:
            o = {"p99": p99.get((arm, ch, rep), 50.0 if arm == "B" else 40.0), **options.get((arm, ch, rep), {})}
            out.append(("m8_lat", arm, ch, rep, 1, True, o))
    return out


def cap_runs(stop, sustains, start=ss.H3_START):
    """m8_cap's runs of its schedule with the stop: sustains(arm, channels) gives each run's outcome."""
    gen, out = ss.h3_schedule(stop, start, ss.M8_CAP_PHASES), []
    try:
        run = next(gen)
        while True:
            ok = sustains(run[0], run[2])
            out.append((run[1], run[0], run[2], run[3], 1, True, {"fps": 5.0 if ok else 4.0, "phase": None}))
            run = gen.send(ok)
    except StopIteration as e:
        return [(p, a, c, r, at, v, {k: x for k, x in o.items() if k != "phase"}) for p, a, c, r, at, v, o in out], \
            e.value


def limit_session(root, name, value, status="completed"):
    d = root / "results" / "calibration" / name
    d.mkdir(parents=True)
    keyed(d / "result.csv", {"run_kind": "calibration", "prereg_m8_commit": ss.PREREG_M8_COMMIT, "code_commit": COMMIT},
          {"cores": "a55", "session_status": status, "L_A55": value, "protocol_settings": "yes"})
    row = ["1", "01_a55_search_none_8ch", "a55_search", "none", "8", "main", "1", "1"]
    (d / "started.tsv").write_text("\t".join(RUNS_COLUMNS[:8] + ("start_utc",)) + "\n" + "\t".join(row)
                                   + "\t2026-12-02T00:10:00Z\n", encoding="utf-8")
    (d / "runs.tsv").write_text("\t".join(RUNS_COLUMNS) + "\n" + "\t".join(row + ["0", "1", "1", "", "", "0", "40000",
                                                                                  "0.5", "2026-12-02T00:10:00Z",
                                                                                  "2026-12-02T00:12:00Z", ""]) + "\n",
                                encoding="utf-8")
    return d


def p_cap_session(root, ips=(150.0, 152.0, 151.0), loads=(80, 82, 81), valid=(True, True, True), settings=None,
                  attempt=1):
    """A session of tools/m8_calib.sh in results/calibration/, its runs as tools/calib_npu.cpp writes them; attempt:
    the one runs.tsv gives each of them."""
    d = root / "results" / "calibration" / "20261202T030000Z_p_cap_a55"
    d.mkdir(parents=True)
    (d / "session.txt").write_text("".join(f"{k}: {v}\n" for k, v in (settings or m8r.P_CAP_SETTINGS).items()),
                                   encoding="utf-8")
    (d / "tensors.sha256").write_text("051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67  t.u8\n",
                                      encoding="utf-8")
    rows = ["repetition\tmeasurement\tcores\tcpus\tattempt\tdir\texit\tgate_soc_mc\tstart_utc\tend_utc"]
    for r, (x, load, ok) in enumerate(zip(ips, loads, valid), 1):
        name = f"p_cap_a55_3c_r{r}"
        run = d / name
        run.mkdir()
        header = {"start_time_utc": f"2026-12-02T03:{10 * r:02d}:00Z", "prereg_m8_commit": ss.PREREG_M8_COMMIT,
                  "run_kind": "calibration", "code_commit": COMMIT, "warmup_s": WARMUP, "duration_s": WINDOW}
        keyed(run / "summary.csv", header, {"inferences_per_s": f"{x:.4f}", "run_ms_mean": "15.000",
                                            "post_ms_mean": "3.000", "bind_ms_mean": "0.200",
                                            "npu_load_mean_core0": f"{load:.1f}", "valid": int(ok)})
        table(run / "samples.csv", header, ["t_s", "npu_load0", "npu_load1", "npu_load2"],
              [(k + 1, load, load, load) for k in range(WARMUP + WINDOW + 1)])
        (run / "env.json").write_text(json.dumps({"args": ["--with-post", "--cpus", "a55"],
                                                  "threads_at_window_start": [{"comm": "npu-0", "affinity": "0-3"},
                                                                              {"comm": "metrics", "affinity": "4"}]}),
                                      encoding="utf-8")
        rows.append(f"{r}\tp_cap\t3\ta55\t{attempt}\t{name}\t{0 if ok else 1}\t40000\t{header['start_time_utc']}\t"
                    f"{header['start_time_utc']}")
    (d / "runs.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return d


def values(p99, shown=True, drop=Fraction(0), run="s/r"):
    return {"p99_exact": Fraction(str(p99)), "shown": shown, "drop_rate": drop, "run": run}


def by_rep(b, c, **kw):
    """{(rep, arm): values} of three repetitions of B and C with these p99s; kw: {"C2": values options}."""
    out = {}
    for rep in (1, 2, 3):
        for arm, x in (("B", b[rep - 1]), ("C", c[rep - 1])):
            o = kw.get(f"{arm}{rep}", {})
            out[(rep, arm)] = None if o is None else values(x, run=f"s/{arm}{rep}", **o)
    return out


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class H1(unittest.TestCase):
    """M8-H1's verdicts (§2)."""

    def v(self, nb, nc, l_a55, status="complete"):
        return m8r.h1_verdicts({"B": nb, "C": nc}, l_a55, status)

    def test_at_the_cap(self):
        h = self.v(17, 32, 32)
        self.assertEqual((h["spec"], h["practical"], h["difference"], h["stop"]), ("adopted", "adopted", 15, 32))
        self.assertTrue(any("n_C = 32 is the search's stop, which n_B does not reach" in x for x in h["notes"]))
        h = self.v(31, 32, 32)  # both at least L_A55 − 1 = 31: met exactly
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate (ceiling reached)"))
        h = self.v(31, 31, 32)
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate (ceiling reached)"))  # n_C ≥ n_B
        h = self.v(31, 30, 32)
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))
        h = self.v(20, 20, 32)
        self.assertEqual((h["spec"], h["practical"], h["difference"]), ("adopted", "adopted", 0))
        h = self.v(32, 25, 32)
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))
        self.assertTrue(any("n_B = 32 is the search's stop, which n_C does not reach" in x for x in h["notes"]))

    def test_below_the_cap(self):
        h = self.v(19, 20, 20)
        self.assertEqual((h["practical"], h["stop"]), ("indeterminate (ceiling reached)", 20))
        h = self.v(18, 20, 20)
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "adopted"))
        self.assertTrue(any("n_C = 20 is the search's stop" in x for x in h["notes"]))
        h = self.v(3, 5, 5)  # L_A55 below 8
        self.assertEqual((h["spec"], h["practical"], h["stop"]), ("adopted", "adopted", 5))
        h = self.v(4, 4, 5)
        self.assertEqual(h["practical"], "indeterminate (ceiling reached)")
        h = self.v(0, 0, 1)
        self.assertEqual(h["practical"], "indeterminate (ceiling reached)")

    def test_l_a55_zero(self):
        h = m8r.h1_verdicts(None, 0, "not run")
        self.assertEqual((h["spec"], h["practical"]), ("indeterminate", "indeterminate"))
        self.assertIn("m8_cap is not run", h["notes"][0])

    def test_l_a55_missing(self):
        h = self.v(17, 32, "missing")
        self.assertEqual((h["spec"], h["practical"], h["stop"]),
                         ("adopted", "indeterminate (no decode-only limit)", 32))
        self.assertTrue(any("lower bound" in x for x in h["notes"]))
        h = self.v(31, 32, "missing")  # the ceiling rule has no basis
        self.assertEqual(h["practical"], "indeterminate (no decode-only limit)")
        h = self.v(20, 10, "missing")
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "indeterminate (no decode-only limit)"))

    def test_l_a55_not_fixed(self):
        h = m8r.h1_verdicts(None, None, "waiting")
        self.assertEqual((h["spec"], h["practical"]), ("not yet", "not yet"))

    def test_the_search_not_completed(self):
        for l_a55 in (32, 20, "missing"):
            h = m8r.h1_verdicts(None, l_a55, "ended")
            self.assertEqual((h["spec"], h["practical"]), ("indeterminate (search not completed)",) * 2)
        h = m8r.h1_verdicts(None, 32, "started")
        self.assertEqual((h["spec"], h["practical"]), ("not yet", "not yet"))


class H2(unittest.TestCase):
    """M8-H2's verdicts (§2) at one point, in exact arithmetic."""

    def test_an_adoption(self):
        h = m8r.h2_verdicts(by_rep((20.0, 21.0, 22.0), (16.8, 17.64, 18.48)))  # 0.84 of B's
        self.assertEqual((h["spec"], h["practical"], h["flags"]), ("adopted", "adopted", []))
        self.assertEqual(h["ratios"], {r: Fraction(84, 100) for r in (1, 2, 3)})

    def test_the_thresholds_met_exactly(self):
        h = m8r.h2_verdicts(by_rep((20.0, 30.0, 40.0), (18.0, 27.0, 36.0)))  # exactly 0.9 × B's
        self.assertEqual(h["practical"], "adopted")
        drops = {"C1": {"drop": Fraction(1, 100)}, "C2": {"drop": Fraction(1, 100)}, "C3": {"drop": Fraction(1, 100)}}
        h = m8r.h2_verdicts(by_rep((20.0, 30.0, 40.0), (18.0, 27.0, 36.0), **drops))  # 1 percentage point exactly
        self.assertEqual(h["practical"], "adopted")
        drops["C3"] = {"drop": Fraction(1, 100) + Fraction(3, 10**6)}
        h = m8r.h2_verdicts(by_rep((20.0, 30.0, 40.0), (18.0, 27.0, 36.0), **drops))
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate"))  # more: lower, not 10% each
        h = m8r.h2_verdicts(by_rep((20.0, 30.0, 40.0), (18.0, 27.001, 36.0)))  # one ratio above 0.9
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate"))

    def test_a_lower_drop_rate_for_c_needs_no_guard(self):
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (15.0, 15.0, 15.0),
                                   **{f"B{r}": {"drop": Fraction(5, 100)} for r in (1, 2, 3)}))
        self.assertEqual(h["practical"], "adopted")

    def test_a_rejection(self):
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (20.0, 20.0, 20.0)))  # C's mean equal to B's
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (25.0, 18.0, 19.0)))
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "rejected"))

    def test_missing_runs(self):
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (15.0, 15.0, 15.0), C2=None))  # invalid ×2: missing
        self.assertEqual((h["spec"], h["practical"], h["n"]["C"]), ("adopted", "indeterminate", 2))
        self.assertIn("fewer than 3 runs that count (C 2)", h["flags"][0])
        h = m8r.h2_verdicts({(r, "B"): values(20.0) for r in (1, 2, 3)})
        self.assertEqual((h["spec"], h["practical"]), ("indeterminate", "indeterminate"))
        self.assertIn("no run that counts of C", h["flags"][0])
        h = m8r.h2_verdicts({})
        self.assertIn("no run that counts of B, C", h["flags"][0])

    def test_the_manipulation_check(self):
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (15.0, 15.0, 15.0), B2={"shown": False}))
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "indeterminate"))
        self.assertTrue(any("stagger not shown in s/B2" in f for f in h["flags"]))
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (25.0, 25.0, 25.0), C1={"shown": False}))
        self.assertEqual((h["spec"], h["practical"]), ("rejected", "indeterminate"))  # whenever it fails

    def test_no_drop_rate(self):
        h = m8r.h2_verdicts(by_rep((20.0, 20.0, 20.0), (15.0, 15.0, 15.0), C1={"drop": None}))
        self.assertEqual(h["practical"], "indeterminate")

    def test_the_cv_flag(self):
        h = m8r.h2_verdicts(by_rep((20.0, 30.0, 40.0), (15.0, 15.1, 15.2)))
        self.assertEqual([f for f in h["flags"] if "CV" in f], ["CV of B's p99 33.33%, above 10% (§4)"])
        self.assertEqual(h["practical"], "adopted")  # a flag, not a verdict's rule


class Arrivals(unittest.TestCase):
    """§2: the sampler rule, the stagger error and the spread compared unrounded."""

    def test_the_sampler_rule(self):
        frames = [{"channel": str(ch), "seq": str(6 * j + (ch - 1) % 6)} for ch in range(1, 17) for j in range(3)]
        self.assertEqual(m8r.sampler_broken(frames), [])
        frames[5]["seq"] = str(int(frames[5]["seq"]) + 6)  # another frame of the same slot: still the rule
        frames[7]["seq"] = str(int(frames[7]["seq"]) + 1)
        self.assertEqual(m8r.sampler_broken(frames), [frames[7]])

    def test_the_stagger_error(self):
        self.assertAlmostEqual(m8r.stagger_error([k % 6 * 200 / 6 for k in range(8)]), 0.0)
        phases = [k % 6 * 200 / 6 for k in range(8)]
        phases[3] += 7.0
        self.assertAlmostEqual(m8r.stagger_error(phases), 7.0)
        self.assertAlmostEqual(m8r.stagger_error([10.0, 10.0 + 200 / 6 - 3.0]), 3.0)
        self.assertAlmostEqual(m8r.stagger_error([190.0, 190.0 + 200 / 6 + 2.0 - 200.0]), 2.0)  # around the circle

    def test_the_spread_compared_unrounded(self):
        self.assertTrue(m8r.shown(133.3))
        self.assertTrue(m8r.shown(150.0))
        self.assertFalse(m8r.shown(133.29999))  # rounded to 0.1 ms it would be 133.3
        self.assertFalse(m8r.shown(None))
        self.assertEqual(m8r.SHOWN_MS, Fraction("133.3"))


class Runs(TempDir):
    """One run's values (run_values)."""

    def test_a_staggered_run(self):
        d = write_run(self.root / "r", "B", 8, p99=48.123)
        v = m8r.read_values(d, IDLE)
        self.assertEqual((v["p99_exact"], v["p50_exact"], v["sampler_broken"]), (Fraction("48.123"), Fraction(30), 0))
        self.assertAlmostEqual(v["arrival_spread_ms"], 200 - (200 / 6 + 0.5), places=3)  # the largest gap: 33.8 ms
        self.assertAlmostEqual(v["stagger_error_ms"], 3.5, places=3)  # channel 8: 0.5 × (8 − 1)
        self.assertTrue(v["shown"])
        self.assertTrue(v["sustained"])

    def test_an_unstaggered_run_and_broken_frames(self):
        v = m8r.read_values(write_run(self.root / "r", "C", 8, phase="m8_check_cap"), IDLE)
        self.assertFalse(v["shown"])  # the phases of an unstaggered run: 1 to 8 ms
        self.assertAlmostEqual(v["arrival_spread_ms"], 7.0, places=3)
        v = m8r.read_values(write_run(self.root / "b", "C", 8, broken=3), IDLE)
        self.assertEqual(v["sampler_broken"], 3)
        v = m8r.read_values(write_run(self.root / "e", "C", 8, empty_channel=True), IDLE)
        self.assertEqual((v["arrival_spread_ms"], v["stagger_error_ms"], v["shown"]), (None, None, False))

    def test_the_conditions_of_sustained(self):
        v = m8r.read_values(write_run(self.root / "a", "B", 4, phase="m8_cap_search", fps=[5.0, 4.75, 4.749, 4.0]),
                            IDLE, cap=True)
        self.assertEqual((v["fails"], v["sustained"]), ({"rate": 2, "drift": 0, "drops": 0}, False))
        v = m8r.read_values(write_run(self.root / "b", "B", 4, phase="m8_cap_search", drift=1.0), IDLE, cap=True)
        self.assertTrue(v["sustained"])  # drift ≤ 1 s
        v = m8r.read_values(write_run(self.root / "c", "B", 4, phase="m8_cap_search", drift=1.001, dec_drops=2), IDLE,
                            cap=True)
        self.assertEqual((v["fails"], m8r.failed_text(v["fails"])),
                         ({"rate": 0, "drift": 4, "drops": 1}, "drift above 1 s in 4 channels; decoder drops in 1 "
                                                               "channel"))

    def test_what_may_have_bound_a_run_of_m8_cap(self):
        v = m8r.read_values(write_run(self.root / "r", "B", 16, phase="m8_cap_confirm", cpu=400.0, sched03=432.0,
                                      pre=216.0, npu=(70, 80, 90)), IDLE, cap=True)
        self.assertEqual(v["cpu03_share"], Fraction(432, 480))  # exactly 0.90
        self.assertEqual(v["pre_share"], Fraction(216, 240))
        self.assertEqual((v["npu_load_core0"], v["npu_load_core2"], v["npu_load_mean"]),
                         (Fraction(70), Fraction(90), Fraction(80)))
        self.assertEqual(v["metrics_cpu_s"], Fraction("0.1"))
        self.assertEqual(v["pipeline_cpu_s"], Fraction("455.9"))  # threads allowed cpu0-3, the metrics thread apart
        self.assertEqual(v["pipeline_share"], Fraction("455.9") / 480)


class Labels(unittest.TestCase):
    """§3's description of what bound an arm."""

    def run_(self, cores=Fraction(1, 2), pre=Fraction(1, 2), npu=Fraction(50)):
        return {"cpu03_share": cores, "pre_share": pre, "npu_load_mean": npu}

    def test_each_label_at_its_threshold(self):
        self.assertEqual(m8r.label([self.run_(cores=Fraction(9, 10))], None), ["the four A55 cores"])
        self.assertEqual(m8r.label([self.run_(cores=Fraction(899, 1000))], None), ["not shown"])
        self.assertEqual(m8r.label([self.run_(pre=Fraction(9, 10))], None), ["the two preprocessing threads"])
        self.assertEqual(m8r.label([self.run_(npu=Fraction("81.9"))], None), ["the NPU"])  # 0.90 of A7's 91%
        self.assertEqual(m8r.label([self.run_(npu=Fraction("81.8"))], None), ["not shown"])
        self.assertEqual(m8r.label([self.run_(npu=Fraction(72))], Fraction(80)), ["the NPU"])  # 0.90 of P_cap,A55's
        self.assertEqual(m8r.label([self.run_(npu=Fraction("71.9"))], Fraction(80)), ["not shown"])
        self.assertEqual(m8r.label([self.run_(Fraction(1), Fraction(1), Fraction(100))], None), list(m8r.LABELS))

    def test_from_the_means(self):
        runs = [self.run_(cores=Fraction(95, 100)), self.run_(cores=Fraction(84, 100))]  # mean 0.895
        self.assertEqual(m8r.label(runs, None), ["not shown"])
        runs[1]["cpu03_share"] = Fraction(85, 100)
        self.assertEqual(m8r.label(runs, None), ["the four A55 cores"])

    def test_no_valid_run_and_the_stop(self):
        self.assertEqual(m8r.label([], None), ["not shown"])
        self.assertEqual(m8r.label([self.run_(cores=Fraction(1))], None, at_stop=True), ["the search's stop"])


class Lat(TempDir):
    """m8_lat's runs that count across sessions (§4)."""

    def sessions(self):
        base = self.root / "results" / "m8"
        first = write_session(base / "20261205T040000Z_m8_lat", lat_runs((1, 2))[:9], status="stopped")
        rows = lat_runs((2,), p99={("B", 32, 2): 55.0})
        replaced = " ".join(f"20261205T040000Z_m8_lat/{run_name(k, *r[:4], 1)}" for k, r in enumerate(
            lat_runs((2,))[:3], 7))
        rows = [(p, a, c, r, at, v, {**o, "replaces": replaced}) for p, a, c, r, at, v, o in rows]
        second = write_session(base / "20261205T050000Z_m8_lat", rows + lat_runs((3,)), minute=60)
        return [first, second]

    def test_a_split_repetition_counts_from_the_session_that_completed_it(self):
        c = m8r.lat_collect(self.sessions())
        self.assertEqual(c["complete"], [1, 2, 3])
        self.assertEqual(c["points"][32][(2, "B")]["p99_exact"], Fraction(55))
        self.assertTrue(c["points"][32][(2, "B")]["run"].startswith("20261205T050000Z_m8_lat/"))
        whys = {e["name"]: e["why"] for e in c["every"] if e["session"] == "20261205T040000Z_m8_lat"}
        self.assertEqual(whys["07_m8_lat_C_32ch_r2"].split(" (")[0],
                         "its repetition was rerun in 20261205T050000Z_m8_lat")
        self.assertEqual(whys["01_m8_lat_B_8ch_r1"], "")  # rep 1 counts from the first session
        h = m8r.h2_verdicts(c["points"][8])
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "adopted"))  # 40 / 50 = 0.8, drops equal

    def test_an_invalid_x2_run_is_missing(self):
        runs = lat_runs((1,))
        runs[1:2] = [("m8_lat", "C", 8, 1, 1, False, {"p99": 40.0}), ("m8_lat", "C", 8, 1, 2, False, {"p99": 40.0})]
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_lat", runs)
        c = m8r.lat_collect([d])
        self.assertIsNone(c["points"][8][(1, "C")])
        self.assertEqual([e["why"] for e in c["every"] if e["variant"] == "C" and e["channels"] == 8],
                         ["invalid", "invalid ×2: counts as missing"])

    def test_the_positions(self):
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_lat", lat_runs((2,)))
        c = m8r.lat_collect([d])
        self.assertEqual([(e["variant"], e["channels"], e["position"]) for e in c["every"]],
                         [("C", 32, 1), ("B", 32, 2), ("B", 16, 3), ("C", 16, 4), ("C", 8, 5), ("B", 8, 6)])


class Cap(TempDir):
    """m8_cap's runs: the schedule's, with the stop at L_A55 (§2)."""

    def test_the_counts_and_the_paths(self):
        limit_session(self.root, "20261202T000000Z_limit_a55", 3)
        runs, n = cap_runs(3, lambda arm, ch: arm == "C" or ch <= 1)
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_cap", runs)
        c = m8r.cap_collect([d], self.root / "results" / "calibration")
        self.assertEqual((c["l_a55"], c["stop"], c["status"], c["n"]), (3, 3, "complete", n))
        self.assertEqual(n, {"B": 1, "C": 3})
        self.assertTrue(all(e["counts"] for e in c["every"]))
        self.assertEqual([t["channels"] for t in c["paths"]["B"] if t["phase"] == "m8_cap_search"], [3, 2, 1])
        h = m8r.h1_verdicts(c["n"], c["l_a55"], c["status"])
        self.assertEqual((h["spec"], h["practical"]), ("adopted", "adopted"))  # n_B 1 < L_A55 − 1 = 2

    def test_an_invalid_x2_run_counts_as_not_sustained(self):
        limit_session(self.root, "20261202T000000Z_limit_a55", 2)
        runs, _ = cap_runs(2, lambda arm, ch: arm == "C" or ch < 2)
        first = runs[0]  # B's search at 2, which sustains: here invalid twice
        runs[0:1] = [(*first[:4], 1, False, first[6]), (*first[:4], 2, False, first[6])]
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_cap", runs)
        c = m8r.cap_collect([d], self.root / "results" / "calibration")
        t = c["paths"]["B"][0]
        self.assertEqual((t["channels"], t["invalid_x2"], t["sustained"]), (2, True, False))
        self.assertEqual([e["why"] for e in c["every"][:2]],
                         ["an invalid first attempt: its repeat is the run's last attempt", ""])

    def test_the_three_session_rule(self):
        limit_session(self.root, "20261202T000000Z_limit_a55", 32)
        runs, _ = cap_runs(32, lambda arm, ch: True)
        base = self.root / "results" / "m8"
        dirs = [write_session(base / f"20261205T0{4 + k}0000Z_m8_cap", runs[2 * k:2 * k + 2], status="stopped")
                for k in range(3)]
        c = m8r.cap_collect(dirs, self.root / "results" / "calibration")
        self.assertEqual((c["status"], c["n"]), ("ended", None))
        h = m8r.h1_verdicts(None, c["l_a55"], c["status"])
        self.assertEqual(h["practical"], "indeterminate (search not completed)")
        c = m8r.cap_collect(dirs[:2], self.root / "results" / "calibration")
        self.assertEqual(c["status"], "started")

    def test_the_bound_values_at_n_and_n_plus_1(self):
        limit_session(self.root, "20261202T000000Z_limit_a55", 3)
        runs, n = cap_runs(3, lambda arm, ch: arm == "C" or ch <= 1)
        runs = [(p, a, ch, r, at, v, {**o, "sched03": 480 * 0.95 if (a, ch) == ("B", 2) else 100.0})
                for p, a, ch, r, at, v, o in runs]
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_cap", runs)
        c = m8r.cap_collect([d], self.root / "results" / "calibration")
        self.assertEqual(len(m8r.values_at(c, "B", 2)), 3)
        self.assertEqual(m8r.label(m8r.values_at(c, "B", 2), None), ["the four A55 cores"])
        self.assertEqual(m8r.values_at(c, "C", 4), [])  # n_C = 3 is the stop
        text = "\n".join(m8r.bound_section(c, {"npu_load_mean": None}))
        self.assertIn("- B: n = 1; the four A55 cores", text)
        self.assertIn("- C: n = 3; the search's stop", text)
        self.assertIn("A7's 91%: P_cap,A55 is missing", text)

    def test_a_record_out_of_the_schedules_order(self):
        limit_session(self.root, "20261202T000000Z_limit_a55", 3)
        runs, _ = cap_runs(3, lambda arm, ch: True)
        d = write_session(self.root / "results" / "m8" / "20261205T040000Z_m8_cap", runs[1:])
        with self.assertRaises(m8r.Unreadable):
            m8r.cap_collect([d], self.root / "results" / "calibration")


class PCap(TempDir):
    def test_the_median_of_the_valid_runs(self):
        p_cap_session(self.root, ips=(150.0, 160.0, 140.0), loads=(80, 84, 82), valid=(True, True, False))
        p = m8r.p_cap_collect(self.root / "results" / "calibration")
        self.assertEqual((p["median"], len(p["valid"]), p["npu_load_mean"]), (Fraction(155), 2, Fraction(82)))
        self.assertEqual(p["means"]["run_ms_mean"], Fraction(15))

    def test_missing(self):
        p_cap_session(self.root, valid=(False, False, False))
        p = m8r.p_cap_collect(self.root / "results" / "calibration")
        self.assertEqual((p["median"], p["npu_load_mean"]), (None, None))
        with tempfile.TemporaryDirectory() as t:
            p_cap_session(Path(t), settings={**m8r.P_CAP_SETTINGS, "idle_s": "60"})  # not M8's settings
            self.assertIsNone(m8r.p_cap_collect(Path(t) / "results" / "calibration")["session"])


class Connections(TempDir):
    """§4: the lines of sshd.txt and the operator's reads, with the run or the idle period they fell in."""

    def test_the_list(self):
        log = ("2026-12-05T03:50:00Z starting the stream server\n2026-12-05T03:50:30Z idle for 600 s\n"
               "2026-12-05T04:00:30Z soc-thermal baseline 40000 m°C\n")
        sshd = ("2026-12-05T03:55:00+0000 board sshd[1]: Accepted password for pi from 192.168.123.5 port 1\n"
                "2026-12-05T04:01:10+00:00 board sshd[2]: Connection closed by 192.168.123.5\n"
                "2026-12-05T04:10:00+0000 board sshd[3]: Accepted password for pi\n-- No entries --\n")
        d = write_session(self.root / "results" / "m8" / "20261205T035000Z_m8_lat", lat_runs((1,))[:2], log=log,
                          sshd=sshd)
        reads = self.root / "reads.txt"
        reads.write_text("# the operator's reads\n2026-12-05T04:02:00Z 20261205T035000Z_m8_lat  # a check\n\n",
                         encoding="utf-8")
        text = "\n".join(m8r.connections_section([d], m8r.read_pc_reads(reads)))
        self.assertIn("| 2026-12-05T03:55:00Z | the idle period | sshd: 2026-12-05T03:55:00+0000 board", text)
        self.assertIn("| 2026-12-05T04:01:10Z | 01_m8_lat_B_8ch_r1 | sshd:", text)
        self.assertIn("| 2026-12-05T04:10:00Z | between runs | sshd:", text)
        self.assertIn("| 2026-12-05T04:02:00Z | 01_m8_lat_B_8ch_r1 | a read on the stream PC", text)
        self.assertNotIn("No entries", text)

    def test_no_sshd_txt_and_bad_notes(self):
        d = write_session(self.root / "results" / "m8" / "20261205T035000Z_m8_lat", lat_runs((1,))[:1])
        self.assertIn("no sshd.txt", "\n".join(m8r.connections_section([d], [])))
        bad = self.root / "bad.txt"
        bad.write_text("yesterday 20261205T035000Z_m8_lat\n", encoding="utf-8")
        with self.assertRaises(m8r.Unreadable):
            m8r.read_pc_reads(bad)


class Report(TempDir):
    """The whole report from the sweeps' sessions, L_A55's and P_cap,A55's."""

    def setUp(self):
        super().setUp()
        limit_session(self.root, "20261202T000000Z_limit_a55", 3)
        p_cap_session(self.root)
        runs, _ = cap_runs(3, lambda arm, ch: arm == "C" or ch <= 1)
        base = self.root / "results" / "m8"
        self.cap = write_session(base / "20261205T040000Z_m8_cap", runs)
        p99 = {(a, c, r): (20.0 if a == "B" else 16.0) for r in (1, 2, 3) for a, c in ss.M8_LAT_ORDERS[r]}
        self.lat = write_session(base / "20261205T060000Z_m8_lat", lat_runs(p99=p99))
        self.refs = ({}, {"B": [], "C": []})

    def report(self, **kw):
        return m8r.report(m8r.m8_sessions(self.root), self.root, refs=self.refs, **kw)

    def test_the_verdicts(self):
        text = self.report()
        self.assertIn("Both sweeps are complete, or ended by §2's rules: the verdicts below are M8's (§2).", text)
        self.assertIn("| M8-H1 | main condition, cpu0-3 | n_B 1, n_C 3, n_C − n_B 2, L_A55 3, stop 3 | adopted | "
                      "adopted |", text)
        self.assertIn("| M8-H2 | 8 ch, staggered | mean p99 (ms) B 20.000, C 16.000; p99(C, r) / p99(B, r) r1 0.8000, "
                      "r2 0.8000, r3 0.8000; mean drop rate B 0.00000, C 0.00000 | adopted | adopted |", text)
        self.assertIn("| M8-H2, secondary | 32 ch, staggered |", text)
        self.assertIn("P_cap,A55 = 151.0000 inferences per second, the median of 3 valid runs.", text)
        self.assertIn("5 × n next to it: B 5, C 15 inferences per second.", text)
        self.assertIn("- C: n = 3; the search's stop", text)
        self.assertIn("| cpu0-3 | `20261202T000000Z_limit_a55` | completed, 3 |", text)
        self.assertIn("No session is superseded", text)

    def test_superseded_sessions(self):
        with mock.patch.object(ss, "M8_SUPERSEDED", (self.lat.name,)):
            text = self.report()
        self.assertIn(f"Superseded by an amendment (stream_session.M8_SUPERSEDED): `{self.lat.name}`", text)
        self.assertIn("| M8-H2 | 8 ch, staggered | mean p99 (ms) B –, C –", text)
        self.assertIn("0 of 3 repetitions of m8_lat are complete", text)

    def test_the_main_entry(self):
        out = self.root / "M8_tables.md"
        with mock.patch.object(m8r, "ROOT", self.root), mock.patch.object(m8r, "references", lambda root: self.refs):
            self.assertEqual(m8r.main(["--out", str(out)]), 0)
            self.assertIn("# M8 tables", out.read_text(encoding="utf-8"))
            self.assertEqual(m8r.main(["--session", str(self.lat), "--session", str(self.cap), "--out", str(out)]), 0)
            self.assertEqual(m8r.main(["--session", str(self.root)]), 2)  # not a session of the sweeps

    def test_a_smoke_test(self):
        smoke = self.root / "results" / "check" / "20261205T070000Z_m8_cap_smoke"
        runs, _ = cap_runs(2, lambda arm, ch: True, start=1)
        write_session(smoke, runs, kind="check", result={"stop": 2, "start": 1})
        sessions, is_smoke = m8r.session_dirs([smoke])
        self.assertTrue(is_smoke)
        text = m8r.report(sessions, self.root, smoke=True, refs=self.refs)
        self.assertIn("**A smoke test:**", text)
        self.assertIn("n_B 2, n_C 2", text)
        with self.assertRaises(ValueError):
            m8r.session_dirs([smoke, self.lat])


if __name__ == "__main__":
    unittest.main()
