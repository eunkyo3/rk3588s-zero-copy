#!/usr/bin/env python3
"""Tests for M8's parts (prereg/M8.md) in tools/stream_session.py and tools/check_prereg_order.py: the sweeps
m8_cap and m8_lat, m8-check and limit --cores a55 (§1, §4, §8 steps 2 and 3); rule 5 on cpu0-3 and the check that a
run shows its options (§4); L_A55 from the decode-only search's sessions and m8_cap's stop (§2); the H3 schedule with
that stop, the three-session rule and the sessions' gates (§2, §4, §8, §9); m8_lat's order table and its
repetitions, never split across sessions (§4); the session's end, sshd.txt and session_done on the stream PC (§4); the
records' headers; and the order check (§8).

Usage: python3 tests/test_m8.py
"""
import datetime as dt
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import stream_session as ss  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_stream_session as tss  # noqa: E402  (its session scaffolding; a module: its tests are not collected here)
from test_check_prereg_order import AFTER, Case  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UTC = dt.timezone.utc
F8 = "f8" * 20
# M8 §4's table as M8.md writes it, per repetition: arm and channels in run order
TABLE = {1: "B 8, C 8, C 16, B 16, B 32, C 32", 2: "C 32, B 32, B 16, C 16, C 8, B 8",
         3: "B 32, C 32, C 16, B 16, B 8, C 8"}
RUNS_COLUMNS = ("seq", "name", "phase", "variant", "channels", "condition", "repetition", "attempt", "exit", "valid",
                "passed", "reasons", "warnings", "trip_samples", "gate_soc_mc", "clock_offset_ms", "start_utc",
                "end_utc", "replaces")


class InTmp(unittest.TestCase):
    """A test that runs in a temporary working directory."""

    def setUp(self):
        self.here = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.here)
        self.tmp.cleanup()


def session(d, **attrs):
    """A Session without __init__, as tests/test_stream_session.py makes one, with M7's and M8's attributes."""
    s = tss.OperatorStop.session(None, d)
    s.freeze_m3 = s.freeze_m6 = s.freeze_m7 = "none"
    s.freeze_m8, s.snapshot_proc, s.idle_snapshot = F8, None, "not taken"
    s.created, s.idle_start = dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC), None
    for k, v in attrs.items():
        setattr(s, k, v)
    return s


def close(s):
    for f in (s.runs, s.started, s.log):
        f.close()


def write_tsv(path, rows, columns=RUNS_COLUMNS):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\t".join(columns) + "\n" + "".join("\t".join(str(r.get(c, "")) for c in columns) + "\n"
                                                        for r in rows), encoding="utf-8")


def write_records(d, runs):
    """A session's runs.tsv and started.tsv. runs: dicts with phase, variant, channels, repetition, attempt, valid,
    passed and lost (in started.tsv only), in order."""
    rows, started, seq = [], [], 0
    for r in runs:
        seq += 1
        name = f"{seq:02d}_{r['phase']}_{r['variant']}_{r['channels']}ch" + (
            f"_r{r['repetition']}" if r["phase"] in ("m8_lat", "m8_cap_confirm") else "")
        row = dict(seq=seq, name=name, condition="main", exit=0, start_utc="2026-12-01T01:00:00Z",
                   end_utc="2026-12-01T01:02:00Z", **{k: r.get(k, "") for k in
                                                     ("phase", "variant", "channels", "repetition", "attempt")})
        row.update(valid=int(r.get("valid", True)), passed=int(r.get("passed", True)) if r.get("valid", True) else "")
        started.append(row)
        if not r.get("lost"):
            rows.append(row)
    write_tsv(d / "runs.tsv", rows)
    write_tsv(d / "started.tsv", started, RUNS_COLUMNS[:8] + ("start_utc",))
    return d


def schedule(stop, sustains, start=ss.H3_START):
    """The runs of m8_cap's schedule with the stop, each sent sustains(run): [(arm, phase, channels, repetition)], and
    the confirmed n."""
    gen, out = ss.h3_schedule(stop, start, ss.M8_CAP_PHASES), []
    try:
        run = next(gen)
        while True:
            out.append(run[:4])
            run = gen.send(sustains(run))
    except StopIteration as e:
        return out, e.value


def cap_records(runs, sustains):
    return [dict(phase=p, variant=a, channels=c, repetition=r, attempt=1, valid=True, passed=sustains((a, p, c, r)))
            for a, p, c, r in runs]


def limit_session(name, status=None, value=None, runs=1, settings="yes"):
    """A session of the decode-only search on cpu0-3 in results/calibration/: started.tsv with runs attempts, and a
    result.csv when status is given."""
    d = Path("results/calibration") / name
    write_records(d, [dict(phase="a55_search", variant="none", channels=8, repetition=1, attempt=1)] * runs)
    if status:
        (d / "result.csv").write_text(f"# run_kind: calibration\nkey,value\ncores,a55\nsession_status,{status}\n"
                                      f"L_A55,{value}\nprotocol_settings,{settings}\n", encoding="utf-8")
    return d


class Sweeps(unittest.TestCase):
    def test_the_sweeps(self):
        self.assertEqual(ss.SWEEPS["m8_cap"], ((), "main", ("B", "C"), "m8"))  # M8 §1
        self.assertEqual(ss.SWEEPS["m8_lat"], ((8, 16, 32), "main", ("B", "C"), "m8"))
        self.assertEqual([n for n in ss.SWEEPS if ss.is_m8(n)], ["m8_cap", "m8_lat"])
        self.assertEqual(ss.session_kind("m8_cap"), "m8")
        self.assertEqual(ss.M8_CAP_PHASES, ("m8_cap_search", "m8_cap_confirm"))
        self.assertFalse(set(ss.M8_PHASES) & set(ss.M7_PHASES + ss.M6_PHASES + ss.H3_PHASES))

    def test_the_order_table(self):
        for rep, row in TABLE.items():  # M8 §4, as written
            want = tuple((a, int(c)) for a, c in (x.split() for x in row.split(", ")))
            self.assertEqual(ss.M8_LAT_ORDERS[rep], want, rep)
        plan = ss.m8_lat_plan()
        self.assertEqual([r for r, _ in plan], [1, 2, 3])
        self.assertEqual(sum(len(order) for _, order in plan), 18)  # 2 arms × 3 points × 3 repetitions
        for _, order in plan:
            self.assertEqual(sorted(order), sorted((a, c) for a in ("B", "C") for c in (8, 16, 32)))
        self.assertEqual(ss.M8_LAT_ORDERS[2], ss.M8_LAT_ORDERS[1][::-1])  # the second is the first reversed
        first = {c: [next(a for a, ch in ss.M8_LAT_ORDERS[r] if ch == c) for r in (1, 2, 3)] for c in (8, 16, 32)}
        self.assertEqual(first, {8: ["B", "C", "B"], 16: ["C", "B", "C"], 32: ["B", "C", "B"]})  # M8 §4
        self.assertEqual([c for _, c in ss.M8_LAT_ORDERS[3]][::2], [32, 16, 8])  # the second's order of the points
        for c in (8, 16, 32):  # and the first's order within each point
            self.assertEqual([a for a, ch in ss.M8_LAT_ORDERS[3] if ch == c],
                             [a for a, ch in ss.M8_LAT_ORDERS[1] if ch == c])
        # pairs back to back: the two runs of a point are adjacent in each repetition
        for _, order in plan:
            self.assertEqual([c for _, c in order][0::2], [c for _, c in order][1::2])
        self.assertEqual(ss.m8_lat_plan([8]), [(r, tuple(u for u in o if u[1] == 8)) for r, o in plan])

    def test_bench_options(self):
        for phase, arm, want in (("m8_cap_search", "B", ["--variant", "B", "--cores", "a55"]),
                                 ("m8_cap_confirm", "C", ["--variant", "C", "--cores", "a55"]),
                                 ("m8_lat", "B", ["--variant", "B", "--stagger", "on"]),
                                 ("m8_check_lat", "C", ["--variant", "C", "--stagger", "on"]),
                                 ("m8_check_cap", "B", ["--variant", "B", "--cores", "a55"]),
                                 ("m8_default", "C", ["--variant", "C"]),
                                 ("a55_search", "none", ["--variant", "none", "--cores", "a55"]),
                                 ("a55_confirm", "none", ["--variant", "none", "--cores", "a55"]),
                                 ("search", "none", ["--variant", "none"]),  # limit without the option, as before
                                 ("h3_search", "B", ["--variant", "B"])):
            self.assertEqual(ss.bench_args(arm, phase), want, phase)

    def test_rule_3(self):
        # M8 §4: m8_lat rules 1 to 4, with rule 3 at 8 and 16 channels and not at 32; m8_cap and the A55 runs 1, 2, 4
        for phase, channels, applies in (("m8_lat", 8, True), ("m8_lat", 16, True), ("m8_lat", 32, False),
                                         ("m8_check_lat", 8, True), ("m8_check_lat", 32, False),
                                         ("m8_default", 2, True), ("m8_check_cap", 8, False),
                                         ("m8_cap_search", 8, False), ("m8_cap_confirm", 2, False),
                                         ("a55_search", 8, False), ("a55_confirm", 1, False)):
            self.assertEqual(ss.rule3_applies(phase, "B", channels, "main", ss.LIMIT, {}), applies, (phase, channels))

    def test_the_session_predicates(self):
        def args(**kw):
            return types.SimpleNamespace(**kw)
        self.assertTrue(ss.m8_session(args(command="sweep", sweep="m8_cap")))
        self.assertTrue(ss.m8_session(args(command="sweep", sweep="m8_lat")))
        self.assertTrue(ss.m8_session(args(command="m8-check", sweep=None)))
        self.assertTrue(ss.m8_session(args(command="limit", sweep=None, cores="a55")))
        self.assertFalse(ss.m8_session(args(command="limit", sweep=None, cores=None)))
        self.assertFalse(ss.m8_session(args(command="limit", sweep=None)))
        self.assertFalse(ss.m8_session(args(command="sweep", sweep="m7_main")))
        self.assertFalse(ss.m7_session(args(command="sweep", sweep="m8_lat")))


class Rule5(unittest.TestCase):
    """M8 §4's rule 5: on cpu0-3, no pipeline thread allowed another CPU, and the metrics thread cpu4 only."""

    def threads(self, pipeline="0-3", metrics="4"):
        return [{"comm": "dec-1", "affinity": pipeline}, {"comm": "npu-0", "affinity": "0-3"},
                {"comm": "metrics", "affinity": metrics}]

    def test_the_affinity_lists(self):
        for text, want in (("0-3", {0, 1, 2, 3}), ("4", {4}), ("0,2-3", {0, 2, 3}), ("4-7", {4, 5, 6, 7}),
                           ("?", None), ("", None), ("3-1", None), ("a", None)):
            self.assertEqual(ss.cpu_list(text), want, text)

    def test_on_cpu0_3(self):
        self.assertEqual(ss.a55_affinity_problems(self.threads(), self.threads()), [])
        self.assertEqual(ss.a55_affinity_problems(self.threads("0-1"), self.threads("2")), [])  # within cpu0-3

    def test_a_pipeline_thread_allowed_another_cpu(self):
        for start, end, when in ((self.threads("0-7"), self.threads(), "start"), (self.threads(), self.threads("4"),
                                                                                    "end"),
                                 (self.threads("?"), self.threads(), "start")):
            problems = ss.a55_affinity_problems(start, end)
            self.assertEqual(len(problems), 1, problems)
            self.assertIn(f"at the window's {when}", problems[0])
            self.assertIn("rule 5, M8 §4", problems[0])

    def test_the_metrics_thread(self):
        for metrics in ("0", "4-5", "4-7", "?"):
            problems = ss.a55_affinity_problems(self.threads(metrics=metrics), self.threads())
            self.assertEqual(len(problems), 1, metrics)
            self.assertIn("the metrics thread is allowed cpu", problems[0])
        two = self.threads() + [{"comm": "metrics", "affinity": "4"}]
        self.assertIn("2 metrics threads", ss.a55_affinity_problems(self.threads(), two)[0])
        self.assertIn("0 pipeline threads", ss.a55_affinity_problems([{"comm": "metrics", "affinity": "4"}],
                                                                     self.threads())[0])

    def test_no_threads_csv(self):
        self.assertEqual(ss.a55_affinity_problems(self.threads(), None), ["no readable threads.csv (rule 5, M8 §4)"])


def env(a55=False, stagger=False, threads=None):
    return {"cores": {"pipeline": "cpu0-3" if a55 else "cpu4-7", "metrics_thread": "cpu4" if a55 else "cpu0"},
            "sampler": {"stride": 6, "stagger": stagger},
            "threads_at_window_start": threads or [{"comm": "dec-1", "affinity": "0-3" if a55 else "4-7"},
                                                   {"comm": "metrics", "affinity": "4" if a55 else "0"}]}


class RunOptions(unittest.TestCase):
    """M8 §4: a run whose header or env.json does not show its options stops the session; rule 5 on cpu0-3."""

    def problems(self, phase, variant="B", run_kind="m8", header=None, env_=None, threads=None, **kw):
        a55, stagger = phase in ss.A55_PHASES, phase in ss.STAGGERED_PHASES
        h = {"variant": variant, "stagger": "on" if stagger else "off", "run_kind": run_kind, **(header or {})}
        e = env(a55, stagger) if env_ is None else env_
        rows = [{"comm": "dec-1", "affinity": "0-3" if a55 else "4-7"}, {"comm": "metrics", "affinity": "4" if a55
                                                                          else "0"}] if threads is None else threads
        return ss.m8_run_problems(phase, variant, kw.get("want_kind", run_kind), h, e, rows)

    def test_runs_that_show_their_options(self):
        for phase, variant, kind in (("m8_cap_search", "B", "m8"), ("m8_cap_confirm", "C", "m8"),
                                     ("m8_lat", "B", "m8"), ("m8_default", "C", "check"),
                                     ("m8_check_lat", "C", "check"), ("m8_check_cap", "B", "check"),
                                     ("a55_search", "none", "calibration"), ("a55_confirm", "none", "check")):
            self.assertEqual(self.problems(phase, variant, kind), ([], None), phase)

    def test_a_run_that_does_not_show_them_stops_the_session(self):
        cases = (("m8_lat", {"header": {"stagger": "off"}}), ("m8_cap_search", {"header": {"stagger": "on"}}),
                 ("m8_lat", {"header": {"variant": "C"}}), ("m8_lat", {"header": {"run_kind": "check"}}),
                 ("m8_cap_search", {"env_": env(False, False)}), ("m8_lat", {"env_": env(True, True)}),
                 ("m8_lat", {"env_": env(False, False)}), ("m8_check_cap", {"env_": {}}))
        for phase, kw in cases:
            reasons, external = self.problems(phase, **kw)
            self.assertEqual(external, "a run's options are not its arm's", (phase, kw))
            self.assertIn("the run does not show its options (M8 §1, §4)", reasons[0])
        reasons, external = ss.m8_run_problems("m8_lat", "B", "m8", {"variant": "B", "stagger": "on",
                                                                     "run_kind": "m8"}, None, [])
        self.assertEqual(external, "a run's options are not its arm's")
        self.assertIn("its env.json cannot be read", reasons[0])

    def test_without_the_run_kind(self):
        self.assertEqual(self.problems("m8_lat", header={"run_kind": "other"}, want_kind=None), ([], None))

    def test_rule_5_on_cpu0_3_only(self):
        wrong = [{"comm": "dec-1", "affinity": "0-7"}, {"comm": "metrics", "affinity": "4"}]
        reasons, external = self.problems("m8_cap_confirm", threads=wrong)
        self.assertIsNone(external)
        self.assertEqual(len(reasons), 1)
        self.assertIn("rule 5, M8 §4", reasons[0])
        reasons, _ = self.problems("a55_confirm", variant="none", run_kind="calibration", threads=wrong)
        self.assertIn("rule 5, M8 §4", reasons[0])
        self.assertEqual(self.problems("m8_lat", threads=[{"comm": "dec-1", "affinity": "0-7"}]), ([], None))


class Judge(InTmp):
    """Session.judge on a finished M8 run, with its files."""

    def judged(self, phase="m8_cap_search", arm="B", channels=8, code=0, made=True, header=None, env_=None,
               threads=None, drops=0, run_kind="m8"):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d)
        s.clock_offset = lambda: (0.0, 0.001)
        s.pc = lambda command, **kw: ""
        s.trips, s.fixed = {"soc-thermal": 85000}, dict.fromkeys(ss.DOMAINS, 0)
        run_dir = d / "run"
        start, end = dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC), dt.datetime(2026, 12, 1, 0, 2, 31, tzinfo=UTC)
        o = ss.Outcome()
        o.code = code
        a55, stagger = phase in ss.A55_PHASES, phase in ss.STAGGERED_PHASES
        if made:
            run_dir.mkdir()
            h = {"variant": arm, "stagger": "on" if stagger else "off", "run_kind": run_kind, **(header or {})}
            (run_dir / "summary.csv").write_text(
                "".join(f"# {k}: {v}\n" for k, v in h.items()) + "key,value\n"
                + "".join(f"freq_min_{k},1\n" for k in ss.DOMAINS)
                + "warmup_start_utc,2026-12-01T00:00:10Z\nwindow_end_utc,2026-12-01T00:02:30Z\n", encoding="utf-8")
            (run_dir / "channels.csv").write_text(f"channel,decoder_drops,ended_early\n1,{drops},0\n", encoding="utf-8")
            (run_dir / "samples.csv").write_text("t_s,temp_mc_soc-thermal\n1,40000\n", encoding="utf-8")
            (run_dir / "env.json").write_text(json.dumps(env(a55, stagger) if env_ is None else env_),
                                              encoding="utf-8")
            rows = threads or [("101", "dec-1", "0-3" if a55 else "4-7"), ("102", "metrics", "4" if a55 else "0")]
            (run_dir / "threads.csv").write_text("tid,comm,affinity,cpu_s_in_window\n" + "".join(
                f'{t},{c},"{aff}",1.0\n' for t, c, aff in rows), encoding="utf-8")
        s.judge(o, run_dir, phase, arm, channels, "main", start, end, 0, run_kind)
        close(s)
        return o

    def test_a_valid_run(self):
        for phase, arm, kind in (("m8_cap_search", "B", "m8"), ("m8_lat", "C", "m8"), ("m8_check_cap", "C", "check"),
                                 ("a55_confirm", "none", "calibration")):
            o = self.judged(phase, arm, run_kind=kind)
            self.assertEqual((o.reasons, o.external), ([], None), phase)

    def test_rule_5_makes_it_invalid(self):
        o = self.judged(threads=[("101", "dec-1", "0-7"), ("102", "metrics", "4")])
        self.assertEqual(len(o.reasons), 1)
        self.assertIn("rule 5, M8 §4", o.reasons[0])
        self.assertIsNone(o.external)

    def test_a_run_that_does_not_show_its_options_stops_the_session(self):
        o = self.judged(phase="m8_lat", arm="B", header={"stagger": "off"})
        self.assertEqual(o.external, "a run's options are not its arm's")
        o = self.judged(phase="m8_cap_confirm", env_=env(False, False))
        self.assertEqual(o.external, "a run's options are not its arm's")

    def test_a_refused_run_stops_the_session(self):
        o = self.judged(phase="m8_lat", code=1, made=False)
        self.assertEqual(o.external, "bench_main refused an M8 run's options")
        o = self.judged(phase="m8_lat", code=1)  # it failed later: an invalid run, repeated
        self.assertEqual((o.reasons, o.external), (["bench exit 1"], None))

    def test_rule_3(self):
        o = self.judged(phase="m8_lat", channels=8, drops=2)
        self.assertEqual(o.reasons, ["2 decoder drops at an unsaturated condition (rule 3)"])
        self.assertEqual(self.judged(phase="m8_lat", channels=32, drops=2).reasons, [])  # M8 §4: not at 32
        self.assertEqual(self.judged(phase="m8_cap_search", channels=8, drops=2).reasons, [])  # PROTOCOL §10


class Commands(InTmp):
    """bench_main's command line for M8's runs (Session.attempt, Session.run)."""

    def bench_command(self, phase, arm, channels, run_kind, repetition=1, freeze=F8):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d, freeze_m8=freeze)
        cmds = []

        def sh(cmd, out_file, timeout=120):
            cmds.append(cmd)
            if cmd[0] == "./build/bench_main":
                raise ss.Interrupted("signal SIGTERM")
            return 0

        s.sh = sh
        with redirect_stdout(io.StringIO()), self.assertRaises(ss.Stop):
            s.run(phase, arm, channels, "main", run_kind, repetition)
        close(s)
        return [c for c in cmds if c[0] == "./build/bench_main"][0], d

    def test_the_commands(self):
        source = ["--source", "rtsp://10.88.0.1:8554/ch{n}"]
        times = ["--warmup", "1", "--duration", "1"]
        cmd, d = self.bench_command("m8_cap_search", "B", 9, "m8")
        self.assertEqual(cmd, ["./build/bench_main", "--variant", "B", "--cores", "a55", "--channels", "9", *source,
                               "--condition", "main", *times, "--run-kind", "m8", "--repetition", "1",
                               "--freeze-commit", ss.FREEZE_M1_COMMIT, "--freeze-m8-commit", F8,
                               "--out", str(d / "01_m8_cap_search_B_9ch")])
        cmd, d = self.bench_command("m8_cap_confirm", "C", 17, "m8", repetition=2)
        self.assertEqual(cmd[-4:], ["--freeze-m8-commit", F8, "--out", str(d / "01_m8_cap_confirm_C_17ch_r2")])
        cmd, d = self.bench_command("m8_lat", "C", 32, "m8", repetition=3)
        self.assertEqual(cmd[1:5], ["--variant", "C", "--stagger", "on"])
        self.assertEqual(cmd[-4:], ["--freeze-m8-commit", F8, "--out", str(d / "01_m8_lat_C_32ch_r3")])
        for phase, arm, ch, args in (("m8_default", "C", 2, ["--variant", "C"]),
                                     ("m8_check_lat", "B", 8, ["--variant", "B", "--stagger", "on"]),
                                     ("m8_check_cap", "C", 8, ["--variant", "C", "--cores", "a55"])):
            cmd, d = self.bench_command(phase, arm, ch, "check", freeze="none")
            self.assertEqual(cmd, ["./build/bench_main", *args, "--channels", str(ch), *source, "--condition", "main",
                                   *times, "--run-kind", "check", "--repetition", "1", "--freeze-commit",
                                   ss.FREEZE_M1_COMMIT, "--freeze-m8-commit", "none",
                                   "--out", str(d / f"01_{phase}_{arm}_{ch}ch")])
            self.assertNotIn("--freeze-m7-commit", cmd)  # bench_main refuses another milestone's freeze commit
        cmd, d = self.bench_command("a55_search", "none", 8, "calibration", freeze="none")
        self.assertEqual(cmd[1:5], ["--variant", "none", "--cores", "a55"])
        self.assertNotIn("--freeze-m8-commit", cmd)  # a calibration run, as A9's
        self.assertEqual(cmd[-1], str(d / "01_a55_search_none_8ch"))
        for phase, arm, ch in (("m7_main", "C", 8), ("h3_search", "B", 8), ("search", "none", 8)):
            cmd, _ = self.bench_command(phase, arm, ch, "check")
            self.assertNotIn("--freeze-m8-commit", cmd)  # the earlier phases as before
            self.assertNotIn("--cores", cmd)

    def test_passed_for_the_search_and_m8_cap(self):
        for phase, arm, rows, passed in (("a55_search", "none", "drift_max_s,decoder_drops\n0.5,0\n", "1"),
                                         ("a55_confirm", "none", "drift_max_s,decoder_drops\n0.5,1\n", "0"),
                                         ("m8_cap_confirm", "B",
                                          "inference_fps,drift_max_s,decoder_drops\n4.75,1.0,0\n", "1"),
                                         ("m8_cap_search", "C", "inference_fps,drift_max_s,decoder_drops\n4.749,0,0\n",
                                          "0")):
            d = Path(tempfile.mkdtemp(dir="."))
            s = session(d)

            def attempt(name, *args):
                (d / name).mkdir()
                (d / name / "channels.csv").write_text(rows, encoding="utf-8")
                o = ss.Outcome()
                o.code = 0
                now = dt.datetime(2026, 12, 1, tzinfo=UTC)
                return o, d / name, 40000, now, now

            s.attempt = attempt
            with redirect_stdout(io.StringIO()):
                s.run(phase, arm, 8, "main", "m8")
            close(s)
            row = (d / "runs.tsv").read_text(encoding="utf-8").splitlines()[-1].split("\t")
            self.assertEqual(row[10], passed, phase)


class LA55(InTmp):
    """M8 §2, §8 step 3: L_A55 from the sessions of the decode-only search on cpu0-3, and m8_cap's stop."""

    def test_no_session(self):
        self.assertEqual(ss.m8_l_a55(), (None, []))

    def test_a_session_that_completed(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 21)
        self.assertEqual(ss.m8_l_a55(), (21, ["20261201T000000Z_limit_a55"]))
        self.assertEqual(ss.m8_l_a55(Path("results/calibration")), (21, ["20261201T000000Z_limit_a55"]))

    def test_one_that_stopped_then_one_that_completed(self):
        limit_session("20261201T000000Z_limit_a55")  # stopped: no result.csv
        limit_session("20261201T010000Z_limit_a55", "completed", 32)
        self.assertEqual(ss.m8_l_a55(), (32, ["20261201T000000Z_limit_a55", "20261201T010000Z_limit_a55"]))

    def test_two_that_stopped(self):
        limit_session("20261201T000000Z_limit_a55", "stopped", "none")
        limit_session("20261201T010000Z_limit_a55")
        limit_session("20261201T020000Z_limit_a55", "completed", 30)  # too late: L_A55 is missing (M8 §2)
        self.assertEqual(ss.m8_l_a55(), ("missing", ["20261201T000000Z_limit_a55", "20261201T010000Z_limit_a55"]))

    def test_sessions_that_stopped_before_a_run(self):
        limit_session("20261201T000000Z_limit_a55", runs=0)  # stopped before its first run: started.tsv's header
        self.assertEqual(ss.m8_l_a55(), (None, ["20261201T000000Z_limit_a55"]))
        Path("results/calibration/20261201T010000Z_limit_a55").mkdir(parents=True)  # stopped in its start
        self.assertEqual(ss.m8_l_a55(), ("missing", ["20261201T000000Z_limit_a55", "20261201T010000Z_limit_a55"]))

    def test_sessions_that_do_not_count(self):
        limit_session("20261201T010000Z_limit_a55", "completed", 9, settings="no: idle_s 60 (protocol 600)")
        limit_session("20261201T020000Z_limit_a55")  # stopped: the first of the search's sessions
        self.assertEqual(ss.m8_l_a55(), (None, ["20261201T020000Z_limit_a55"]))
        limit_session("20261201T030000Z_limit")  # A9's kind of session, not on cpu0-3
        Path("results/calibration/20261201T040000Z_limit_a55_smoke").mkdir(parents=True)
        Path("results/calibration/20261201T050000Z_limit_a55.txt").write_text("x", encoding="utf-8")  # not a directory
        self.assertEqual(ss.m8_l_a55()[0], None)
        with mock.patch.object(ss, "M8_SUPERSEDED", ("20261201T020000Z_limit_a55",)):
            self.assertEqual(ss.m8_l_a55(), (None, []))

    def test_zero(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 0)
        self.assertEqual(ss.m8_l_a55()[0], 0)

    def test_a_completed_session_without_a_count(self):
        limit_session("20261201T000000Z_limit_a55", "completed", "none")
        with self.assertRaises(ss.Stop):
            ss.m8_l_a55()

    def test_the_stop(self):
        self.assertEqual([ss.m8_cap_stop(x) for x in (None, "missing", 0, 1, 17, 32)], [None, 32, 0, 1, 17, 32])


class CapSchedule(unittest.TestCase):
    """M8 §2: m8_cap is the H3 schedule with the stop at L_A55, from min(8, L_A55)."""

    def test_the_stop_at_32_is_h3s(self):
        def sustains(run):
            return run[0] == "C" or run[2] <= 17
        ours = ss.m8_dry_run("m8_cap", 32, lambda i, run: sustains(run))
        h3, _ = schedule(32, sustains)
        self.assertEqual([r[:4] for r in ours], h3)
        gen, theirs = ss.h3_schedule(32, 8), []  # H3's own phases, with the default arguments
        run = next(gen)
        try:
            while True:
                theirs.append(run[:4])
                run = gen.send(sustains(run))
        except StopIteration:
            pass
        self.assertEqual([(a, ss.M8_CAP_PHASES[ss.H3_PHASES.index(p)], c, r) for a, p, c, r in theirs], h3)
        self.assertTrue(all(r[4] == ["--variant", r[0], "--cores", "a55"] and r[5] == "m8" for r in ours))

    def test_a_stop_below_32(self):
        runs, n = schedule(20, lambda run: True)  # both reach the stop
        self.assertEqual(n, {"B": 20, "C": 20})
        self.assertEqual(max(c for _, _, c, _ in runs), 20)  # no run above L_A55
        self.assertEqual({c for _, p, c, _ in runs if p == "m8_cap_confirm"}, {20})  # at n = L_A55, no n + 1
        self.assertEqual([r for r in runs if r[1] == "m8_cap_search"][:2], [("B", "m8_cap_search", 8, 1),
                                                                            ("C", "m8_cap_search", 8, 1)])

    def test_a_stop_below_8(self):
        runs, n = schedule(5, lambda run: run[0] == "C" or run[2] <= 3)
        self.assertEqual(runs[:2], [("B", "m8_cap_search", 5, 1), ("C", "m8_cap_search", 5, 1)])  # starts at L_A55
        self.assertEqual(n, {"B": 3, "C": 5})
        self.assertLessEqual(max(c for _, _, c, _ in runs), 5)

    def test_the_replay_with_its_phases(self):
        runs, n = schedule(4, lambda run: run[0] == "C")
        records = [dict(r, session="s", name=f"{i:02d}", lost=False) for i, r in
                   enumerate(cap_records(runs, lambda run: run[0] == "C"), 1)]
        _, nxt, got, continued, replaced = ss.h3_replay(ss.h3_trials(records), 4, 8, ss.M8_CAP_PHASES)
        self.assertEqual((nxt, got, continued, replaced), (None, n, {}, {}))
        with self.assertRaises(ss.Stop):  # H3's phases are another schedule's records
            ss.h3_replay(ss.h3_trials(records), 4, 8)


class CapStatus(InTmp):
    """M8 §2, §4: m8_cap's status from its sessions, and the gates of M8's sweeps."""

    def setUp(self):
        super().setUp()
        for name, value in (("registered_commit", lambda tag: F8 if tag == "freeze-m8" else "none"),
                            ("m8_code_problem", lambda commit: None)):
            patch = mock.patch.object(ss, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def sessions(self, stop, sustains, cuts):
        """m8_cap's sessions, cutting its schedule's runs at cuts: session k has runs[cuts[k-1]:cuts[k]]."""
        runs, n = schedule(stop, sustains)
        records = cap_records(runs, sustains)
        bounds = [0, *cuts]
        for k, (a, b) in enumerate(zip(bounds, bounds[1:]), 1):
            write_records(Path(f"results/m8/20261202T0{k}0000Z_m8_cap"), records[a:b])
        return runs, n

    def test_waiting_for_l_a55(self):
        self.assertEqual(ss.m8_cap_status(), ("waiting", None, []))
        self.assertIn("L_A55, the stop of m8_cap's search, is not fixed", ss.m8_order_problem("m8_cap"))
        self.assertIn("m8_cap comes before m8_lat", ss.m8_order_problem("m8_lat"))

    def test_not_run(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 0)
        self.assertEqual(ss.m8_cap_status()[:2], ("not run", 0))
        self.assertEqual(ss.m8_order_problem("m8_cap"), "L_A55 is 0: no count passed on cpu0-3, and m8_cap is not "
                                                        "run (M8 §2)")
        self.assertIsNone(ss.m8_order_problem("m8_lat"))  # m8_lat then starts

    def test_new_started_complete(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 3)
        self.assertEqual(ss.m8_cap_status(), ("new", 3, []))
        self.assertIsNone(ss.m8_order_problem("m8_cap"))
        runs, _ = self.sessions(3, lambda run: True, [2])
        self.assertEqual(ss.m8_cap_status(), ("started", 3, ["20261202T010000Z_m8_cap"]))
        self.assertIsNone(ss.m8_order_problem("m8_cap"))
        self.assertIn("m8_cap comes before m8_lat", ss.m8_order_problem("m8_lat"))
        self.assertEqual(ss.progress("m8_cap"), "started")
        self.sessions(3, lambda run: True, [2, len(runs)])
        self.assertEqual(ss.m8_cap_status()[0], "complete")
        self.assertEqual(ss.progress("m8_cap"), "complete")
        self.assertEqual(ss.m8_order_problem("m8_cap"), "m8_cap is complete")
        self.assertIsNone(ss.m8_order_problem("m8_lat"))

    def test_the_three_session_rule(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 32)
        self.sessions(32, lambda run: True, [2, 4])
        self.assertEqual(ss.m8_cap_status()[0], "started")  # two sessions made a run
        self.assertIsNone(ss.m8_order_problem("m8_cap"))
        write_records(Path("results/m8/20261202T025000Z_m8_cap"), [])  # a session that made no run does not count
        self.assertEqual(ss.m8_cap_status()[0], "started")
        self.sessions(32, lambda run: True, [2, 4, 6])
        status, stop, ran = ss.m8_cap_status()
        self.assertEqual((status, stop, len(ran)), ("ended", 32, 3))
        self.assertIn("not complete at the end of its third session that made a run", ss.m8_order_problem("m8_cap"))
        self.assertIsNone(ss.m8_order_problem("m8_lat"))  # §2: m8_lat then starts

    def test_superseded_sessions_do_not_count(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 3)
        runs, _ = self.sessions(3, lambda run: True, [100])
        self.assertEqual(ss.m8_cap_status()[0], "complete")
        with mock.patch.object(ss, "M8_SUPERSEDED", ("20261202T010000Z_m8_cap",)):
            self.assertEqual(ss.m8_cap_status(), ("new", 3, []))
            self.assertEqual(ss.sweep_sessions("m8_cap"), [])

    def test_l_a55_missing_stops_at_32(self):
        limit_session("20261201T000000Z_limit_a55")
        limit_session("20261201T010000Z_limit_a55")
        self.assertEqual(ss.m8_cap_status()[:2], ("new", 32))

    def test_the_gate_of_freeze_m8_and_the_code(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 3)
        with mock.patch.object(ss, "registered_commit", lambda tag: "none"):
            self.assertIn("freeze-m8 comes before M8's runs", ss.m8_order_problem("m8_cap"))
            self.assertIn("(M8 §8)", ss.m8_order_problem("m8_lat"))
        with mock.patch.object(ss, "m8_code_problem", lambda commit: f"code {commit}"):
            self.assertEqual(ss.m8_order_problem("m8_lat"), f"code {F8}")
        with mock.patch.object(ss, "M8_CODE_TAG", "amend-A99"):
            self.assertIn("no row for amend-A99, whose code M8's runs use (M8 §9)", ss.m8_order_problem("m8_cap"))

    def test_the_code_paths_and_tag(self):
        self.assertEqual(ss.M8_CODE_PATHS, ("src", "tools", "tests", "CMakeLists.txt"))  # M8 §9
        self.assertEqual(ss.M8_CODE_TAG, "freeze-m8")
        self.assertEqual(ss.M8_SUPERSEDED, ())
        self.assertEqual(ss.M8_CAP_SESSIONS, 3)


class CapCommand(InTmp):
    """cmd_m8_cap: the schedule with the stop at L_A55, replaying the earlier sessions."""

    def run_cap(self, d, smoke=False, sustains=lambda arm, ch: True, cap=32, start=8):
        s = session(d)
        s.args = types.SimpleNamespace(command="sweep", sweep="m8_cap", cap=cap, start=start, counts=None,
                                       **{k: v for k, v in ss.PROTOCOL.items() if k not in ("cap", "start")})
        s.smoke, s.run_kind = smoke, "check" if smoke else "m8"
        ran, rows = [], {}

        def run(phase, variant, channels, condition, run_kind, repetition=1, first_attempt=1, replaces=""):
            ran.append((variant, phase, channels, repetition, first_attempt, run_kind))
            r = d / f"{len(ran):02d}"
            r.mkdir()
            ok = sustains(variant, channels)
            (r / "channels.csv").write_text(f"inference_fps,drift_max_s,decoder_drops\n{5 if ok else 4},0,0\n",
                                            encoding="utf-8")
            return True, r

        s.run = run
        s.write_result = lambda r, kind: rows.update(dict(r), kind=kind)
        with mock.patch.object(ss, "write_idle_baseline", lambda *a: None), redirect_stdout(io.StringIO()):
            ss.cmd_m8_cap(s)
        close(s)
        return ran, rows

    def test_a_protocol_session(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 4)
        d = Path("results/m8/20261202T000000Z_m8_cap")
        d.mkdir(parents=True)
        ran, rows = self.run_cap(d, sustains=lambda arm, ch: arm == "C" or ch <= 2)
        want, n = schedule(4, lambda run: run[0] == "C" or run[2] <= 2)
        self.assertEqual([r[:4] for r in ran], want)
        self.assertTrue(all(r[4:] == (1, "m8") for r in ran))
        self.assertEqual((rows["n_B"], rows["n_C"], rows["stop"], rows["L_A55"], rows["start"]), (2, 4, 4, 4, 4))
        self.assertEqual((rows["session_status"], rows["next_run"], rows["kind"]), ("completed", "none", "m8"))

    def test_it_goes_on_from_the_earlier_sessions(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 3)
        want, n = schedule(3, lambda run: True)  # B3, C3, then the six interleaved runs at 3
        write_records(Path("results/m8/20261202T000000Z_m8_cap"), cap_records(want[:4], lambda run: True))
        d = Path("results/m8/20261202T010000Z_m8_cap")
        d.mkdir(parents=True)
        ran, rows = self.run_cap(d)
        self.assertEqual([r[:4] for r in ran], want[4:])
        self.assertEqual(rows["earlier_sessions"], "20261202T000000Z_m8_cap")
        self.assertEqual((rows["n_B"], rows["n_C"]), (3, 3))

    def test_a_pair_a_session_ended_inside_is_redone(self):
        limit_session("20261201T000000Z_limit_a55", "completed", 3)
        want, _ = schedule(3, lambda run: True)
        write_records(Path("results/m8/20261202T000000Z_m8_cap"), cap_records(want[:3], lambda run: True))
        d = Path("results/m8/20261202T010000Z_m8_cap")
        d.mkdir(parents=True)
        ran, _ = self.run_cap(d)
        self.assertEqual([r[:4] for r in ran], want[2:])  # B's run of the split pair first, again (M8 §4)

    def test_a_smoke_test(self):
        d = Path("results/check/20261202T000000Z_m8_cap_smoke")
        d.mkdir(parents=True)
        ran, rows = self.run_cap(d, smoke=True, cap=2, start=1)
        self.assertEqual([r[:3] for r in ran[:4]], [("B", "m8_cap_search", 1), ("C", "m8_cap_search", 1),
                                                    ("C", "m8_cap_search", 2), ("B", "m8_cap_search", 2)])
        self.assertTrue(all(r[5] == "check" for r in ran))
        self.assertEqual((rows["stop"], rows["start"]), (2, 1))
        self.assertIn("smoke test", rows["L_A55"])


def lat_records(reps, session_cut=None, invalid=()):
    """m8_lat's runs of the repetitions, in §4's order, all valid but those in invalid ((rep, arm, ch, attempt))."""
    out = []
    for rep in reps:
        for arm, ch in ss.M8_LAT_ORDERS[rep]:
            out.append(dict(phase="m8_lat", variant=arm, channels=ch, repetition=rep, attempt=1,
                            valid=(rep, arm, ch, 1) not in invalid))
            if (rep, arm, ch, 1) in invalid:
                out.append(dict(phase="m8_lat", variant=arm, channels=ch, repetition=rep, attempt=2,
                                valid=(rep, arm, ch, 2) not in invalid))
    return out[:session_cut] if session_cut is not None else out


class LatState(InTmp):
    """M8 §4: m8_lat's repetitions are its six runs, never split across sessions."""

    def records(self, *sessions):
        dirs = []
        for k, recs in enumerate(sessions, 1):
            dirs.append(write_records(Path(f"results/m8/20261203T0{k}0000Z_m8_lat"), recs))
        return ss.load_records(dirs, ("m8_lat",))

    def test_complete_repetitions(self):
        complete, pending = ss.m8_lat_state(self.records(lat_records([1, 2, 3])), ss.m8_lat_plan())
        self.assertEqual((complete, pending), ({1, 2, 3}, {}))
        self.assertEqual(ss.progress("m8_lat"), "complete")

    def test_a_repetition_a_session_ended_inside_is_rerun_whole(self):
        first = lat_records([1, 2], session_cut=9)  # rep 2 ended after three of its runs
        complete, pending = ss.m8_lat_state(self.records(first), ss.m8_lat_plan())
        self.assertEqual(complete, {1})
        self.assertEqual(set(pending), {2})
        starts, replaced = pending[2]
        self.assertEqual(starts, dict.fromkeys(ss.M8_LAT_ORDERS[2], 1))  # every run starts again
        self.assertEqual(len(replaced), 3)  # the finished ones are kept, and replaced
        self.assertEqual(ss.progress("m8_lat"), "started")

    def test_an_invalid_first_attempt_continues_with_its_repeat(self):
        recs = lat_records([1], invalid={(1, "C", 16, 1)})
        complete, pending = ss.m8_lat_state(self.records(recs[:3]), ss.m8_lat_plan())
        self.assertEqual(pending[1][0][("C", 16)], 2)
        self.assertEqual(pending[1][0][("B", 8)], 1)
        complete, _ = ss.m8_lat_state(self.records(lat_records([1], invalid={(1, "C", 16, 1), (1, "C", 16, 2)})),
                                      ss.m8_lat_plan())
        self.assertEqual(complete, {1})  # invalid ×2 is final: it counts as missing (M8 §4)


class LatCommand(InTmp):
    """cmd_m8_lat: the three repetitions in the written orders, a split one rerun whole first."""

    def run_lat(self, d, counts=None, smoke=False):
        s = session(d)
        s.args = types.SimpleNamespace(command="sweep", sweep="m8_lat", counts=counts, **ss.PROTOCOL)
        s.smoke, s.run_kind = smoke, "check" if smoke else "m8"
        ran, rows = [], {}

        def run(phase, variant, channels, condition, run_kind, repetition=1, first_attempt=1, replaces=""):
            ran.append((variant, channels, repetition, first_attempt, replaces, phase, condition))
            return True, d

        s.run = run
        s.write_result = lambda r, kind: rows.update(dict(r))
        with mock.patch.object(ss, "write_idle_baseline", lambda *a: None), redirect_stdout(io.StringIO()):
            ss.cmd_m8_lat(s)
        close(s)
        return ran, rows

    def test_the_written_orders(self):
        d = Path("results/m8/20261203T000000Z_m8_lat")
        d.mkdir(parents=True)
        ran, rows = self.run_lat(d)
        self.assertEqual([(a, c, r) for a, c, r, *_ in ran],
                         [(a, c, r) for r in (1, 2, 3) for a, c in ss.M8_LAT_ORDERS[r]])
        self.assertTrue(all(x[5:] == ("m8_lat", "main") and x[3] == 1 for x in ran))
        self.assertEqual(rows["order_r1"], "B8 C8 C16 B16 B32 C32")
        self.assertEqual((rows["repetitions_run_here"], rows["session_status"]), ("r1 r2 r3", "completed"))

    def test_a_split_repetition_comes_first_and_whole(self):
        write_records(Path("results/m8/20261203T000000Z_m8_lat"), lat_records([1, 2], session_cut=8))
        d = Path("results/m8/20261203T010000Z_m8_lat")
        d.mkdir(parents=True)
        ran, rows = self.run_lat(d)
        self.assertEqual([(a, c, r) for a, c, r, *_ in ran],
                         [(a, c, r) for r in (2, 3) for a, c in ss.M8_LAT_ORDERS[r]])
        self.assertEqual(len(ran[0][4].split()), 2)  # rep 2's two finished runs are replaced
        self.assertEqual(ran[-1][4], "")
        self.assertEqual(rows["earlier_sessions"], "20261203T000000Z_m8_lat")

    def test_a_smoke_test_with_counts(self):
        d = Path("results/check/20261203T000000Z_m8_lat_smoke")
        d.mkdir(parents=True)
        ran, _ = self.run_lat(d, counts=[8], smoke=True)
        self.assertEqual([(a, c, r) for a, c, r, *_ in ran], [("B", 8, 1), ("C", 8, 1), ("C", 8, 2), ("B", 8, 2),
                                                              ("B", 8, 3), ("C", 8, 3)])


class Limit(InTmp):
    """limit --cores a55 (M8 §8 step 2): every run --variant none --cores a55, and the result row L_A55."""

    def limit(self, a55=True, passes=lambda c: c <= 10, stop_at=None, kind="calibration"):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d)
        s.args = types.SimpleNamespace(command="limit", sweep=None, cores="a55" if a55 else None, start=8, cap=32,
                                       **{k: v for k, v in ss.PROTOCOL.items() if k not in ("start", "cap")})
        s.run_kind = kind
        ran, rows = [], {}

        def run(phase, variant, channels, condition, run_kind, repetition=1, **kw):
            if stop_at is not None and len(ran) == stop_at:
                raise ss.Stop("the stream server is down")
            ran.append((phase, variant, channels, run_kind))
            r = d / f"{len(ran):02d}"
            r.mkdir()
            (r / "channels.csv").write_text(f"drift_max_s,decoder_drops\n0,{0 if passes(channels) else 1}\n",
                                            encoding="utf-8")
            return True, r

        s.run = run
        s.write_result = lambda r, k: rows.update(dict(r), kind=k)
        with redirect_stdout(io.StringIO()):
            if stop_at is None:
                ss.cmd_limit(s)
            else:
                with self.assertRaises(ss.Stop):
                    ss.cmd_limit(s)
        close(s)
        return ran, rows

    def test_on_cpu0_3(self):
        ran, rows = self.limit()
        self.assertEqual({(p, v, k) for p, v, _, k in ran},
                         {("a55_search", "none", "calibration"), ("a55_confirm", "none", "calibration")})
        self.assertEqual((rows["L_A55"], rows["session_status"], rows["cores"], rows["kind"]),
                         (10, "completed", "a55", "calibration"))
        self.assertNotIn("L", rows)

    def test_a_session_that_stops_is_kept_and_flagged(self):
        _, rows = self.limit(stop_at=3)
        self.assertEqual(rows["session_status"], "stopped")
        self.assertIn("stopped before its search completed", rows["L_A55"])

    def test_a_smoke_test_is_of_kind_check(self):
        ran, rows = self.limit(kind="check")
        self.assertTrue(all(k == "check" for *_, k in ran))
        self.assertEqual(rows["kind"], "check")

    def test_without_the_option_as_before(self):
        ran, rows = self.limit(a55=False, passes=lambda c: True)
        self.assertEqual({(p, v, k) for p, v, _, k in ran}, {("search", "none", "calibration"),
                                                             ("confirm", "none", "calibration")})
        self.assertEqual((rows["L"], rows["L_at_cap"], rows["main_set"]), (32, 1, "1 2 4 8 12 16 32"))
        self.assertNotIn("L_A55", rows)


class CheckPlan(InTmp):
    """m8-check (M8 §8 step 3): the default run first, then B's stagger, the stagger at 32 and the A55 cores."""

    def test_the_parts(self):
        self.assertEqual(ss.m8_check_plan("arms"),
                         [("m8_default", "C", 2), ("m8_check_lat", "B", 8), ("m8_check_lat", "C", 8),
                          ("m8_check_lat", "B", 32), ("m8_check_lat", "C", 32), ("m8_check_cap", "B", 8),
                          ("m8_check_cap", "C", 8)])
        self.assertEqual(ss.m8_check_plan("stagger_again"), [("m8_check_lat", "B", 8), ("m8_check_lat", "C", 8)])
        self.assertEqual(ss.M8_CHECK_PARTS, ("arms", "stagger_again"))
        self.assertEqual(ss.M8_CHECK_DURATION, 10)

    def test_the_command_runs_the_plan(self):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d)
        s.args = types.SimpleNamespace(command="m8-check", part="arms", sweep=None)
        ran, rows = [], {}

        def run(phase, arm, channels, condition, run_kind, repetition=1, **kw):
            ran.append((phase, arm, channels, condition, run_kind))
            return (phase, arm) != ("m8_check_cap", "C"), d / f"{phase}_{arm}_{channels}ch"

        s.run = run
        s.write_result = lambda r, kind: rows.update(dict(r), kind=kind)
        with mock.patch.object(ss, "write_idle_baseline", lambda *a: None):
            ss.cmd_m8_check(s)
        close(s)
        self.assertEqual(ran, [(p, a, c, "main", "check") for p, a, c in ss.m8_check_plan("arms")])
        self.assertEqual(rows["m8_default_C_2ch_run"], "m8_default_C_2ch")
        self.assertEqual(rows["m8_check_lat_B_32ch_run"], "m8_check_lat_B_32ch")
        self.assertEqual(rows["m8_check_cap_C_8ch_run"], "invalid_x2")
        self.assertEqual((rows["part"], rows["session_status"], rows["kind"]), ("arms", "completed", "check"))


class SessionEnd(InTmp):
    """M8 §4: at its end an M8 session writes sshd.txt, then session_done on the stream PC as its very last step;
    before it starts the stream server it removes an earlier one."""

    def ended(self, args, idle_start=None, pc_fails=False):
        d = Path(tempfile.mkdtemp(dir="."))
        s = session(d, args=args, server_launched=False, idle_start=idle_start)
        calls = []

        def pc(command, stdin=None, **kw):
            calls.append(("pc", command, stdin))
            if pc_fails:
                raise ss.Stop("stream PC: unreachable")
            return ""

        def sh(cmd, out_file, timeout=120, err_file=None):
            calls.append(("sh", cmd[0]))
            return 0

        def run(cmd, stdout=None, **kw):
            calls.append(("journal", cmd))
            stdout.write("2026-12-01T00:20:00+0000 board sshd[123]: Accepted password for pi from 192.168.123.5\n")
            return types.SimpleNamespace(returncode=0)

        s.pc, s.sh = pc, sh
        with mock.patch.object(ss.signal, "signal"), mock.patch.object(ss.signal, "SIGHUP", 1, create=True), \
                mock.patch.object(ss.subprocess, "run", run), redirect_stdout(io.StringIO()):
            s.end()
        close(s)
        return d, calls

    def test_an_m8_session(self):
        idle = dt.datetime(2026, 12, 1, 0, 10, 0, tzinfo=UTC)
        d, calls = self.ended(types.SimpleNamespace(command="sweep", sweep="m8_lat"), idle)
        self.assertEqual([c[0] for c in calls], ["sh", "journal", "pc"])  # collect_env, sshd.txt, session_done
        self.assertEqual(calls[1][1], ss.sshd_command(idle, dt.datetime.now(UTC))[:-1] + [calls[1][1][-1]])
        self.assertEqual(calls[1][1][-2], f"--since=@{int(idle.timestamp())}")
        command, stdin = calls[-1][1], calls[-1][2]
        self.assertEqual(command, f"cat > ~/{ss.PC_REPO}/stream-server/session_done")
        self.assertRegex(stdin, rf"^session: {d.name}\ntime_utc: \d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\dZ\n$")
        text = (d / "sshd.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(text[0].startswith("# command: journalctl --no-pager --utc"))
        self.assertEqual(text[1], "# since_utc: 2026-12-01T00:10:00Z")
        self.assertIn("Accepted password", text[3])
        log = (d / "session.log").read_text(encoding="utf-8")
        self.assertIn("writing session_done on the stream PC", log)

    def test_before_the_idle_period_from_the_sessions_start(self):
        d, calls = self.ended(types.SimpleNamespace(command="m8-check", sweep=None, part="arms"))
        self.assertEqual(calls[1][1][-2], f"--since=@{int(dt.datetime(2026, 12, 1, tzinfo=UTC).timestamp())}")
        d, calls = self.ended(types.SimpleNamespace(command="limit", sweep=None, cores="a55"))
        self.assertEqual(calls[-1][1], f"cat > ~/{ss.PC_REPO}/stream-server/session_done")

    def test_a_stream_pc_that_cannot_be_reached(self):
        d, calls = self.ended(types.SimpleNamespace(command="sweep", sweep="m8_cap"), pc_fails=True)
        self.assertEqual(calls[-1][0], "pc")
        self.assertIn("could not write session_done on the stream PC", (d / "session.log").read_text(encoding="utf-8"))

    def test_other_sessions_as_before(self):
        for args in (types.SimpleNamespace(command="sweep", sweep="m7_main"),
                     types.SimpleNamespace(command="limit", sweep=None, cores=None)):
            d, calls = self.ended(args)
            self.assertEqual(calls, [("sh", "tools/collect_env.sh")])
            self.assertFalse((d / "sshd.txt").exists())

    def test_the_marker_is_removed_before_the_server_starts(self):
        for args, first in ((types.SimpleNamespace(command="sweep", sweep="m8_cap"),
                             f"rm -f ~/{ss.PC_REPO}/stream-server/session_done"),
                            (types.SimpleNamespace(command="sweep", sweep="m7_main"), "test -f")):
            d = Path(tempfile.mkdtemp(dir="."))
            s = session(d, args=args)
            calls = []

            def pc(command, **kw):
                calls.append(command)
                raise ss.Stop("enough")

            s.pc = pc
            with redirect_stdout(io.StringIO()), self.assertRaises(ss.Stop):
                s.start_server()
            close(s)
            self.assertTrue(calls[0].startswith(first), calls[0])

    def test_the_command(self):
        since, until = dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC), dt.datetime(2026, 12, 1, 3, 0, 0, 500, UTC)
        self.assertEqual(ss.sshd_command(since, until),
                         ["journalctl", "--no-pager", "--utc", "--output=short-iso", "--identifier=sshd",
                          "--identifier=sshd-session", f"--since=@{int(since.timestamp())}",
                          f"--until=@{int(until.timestamp()) + 1}"])


class Marker(InTmp):
    """m8-marker (M8 §4) for tools/m8_calib.sh: the session tool's own two steps, for another tool's session."""

    def marker(self, argv, pc_fails=False):
        calls = []

        def pc(self_, command, stdin=None, **kw):
            calls.append(("pc", command, stdin))
            if pc_fails:
                raise ss.Stop("stream PC: unreachable")
            return ""

        def run(cmd, stdout=None, **kw):
            calls.append(("journal", cmd))
            stdout.write("2026-12-02T03:20:00+0000 board sshd[9]: Accepted password for pi\n")
            return types.SimpleNamespace(returncode=0)

        with mock.patch.object(ss.Session, "pc", pc), mock.patch.object(ss.subprocess, "run", run), \
                redirect_stdout(io.StringIO()):
            code = ss.main(["m8-marker", *argv])
        return code, calls

    def test_the_start(self):
        d = Path("results/calibration/20261202T030000Z_p_cap_a55")
        code, calls = self.marker(["--step", "start", "--out", str(d)])
        self.assertEqual((code, calls), (0, [("pc", f"rm -f ~/{ss.PC_REPO}/stream-server/session_done", None)]))
        self.assertIn("removed any earlier session_done", (d / "marker.log").read_text(encoding="utf-8"))
        code, _ = self.marker(["--step", "start", "--out", str(d)], pc_fails=True)
        self.assertEqual(code, 1)
        self.assertIn("could not remove an earlier session_done", (d / "marker.log").read_text(encoding="utf-8"))

    def test_the_end(self):
        d = Path("results/calibration/20261202T030000Z_p_cap_a55")
        code, calls = self.marker(["--step", "end", "--out", str(d), "--since", "2026-12-02T03:10:00Z"])
        self.assertEqual(code, 0)
        self.assertEqual([c[0] for c in calls], ["journal", "pc"])  # sshd.txt, then the marker as the last step
        since = dt.datetime(2026, 12, 2, 3, 10, tzinfo=UTC)
        self.assertEqual(calls[0][1][-2], f"--since=@{int(since.timestamp())}")
        self.assertEqual(calls[0][1][:-1], ss.sshd_command(since, since)[:-1])
        self.assertEqual(calls[1][1], f"cat > ~/{ss.PC_REPO}/stream-server/session_done")
        self.assertTrue(calls[1][2].startswith("session: 20261202T030000Z_p_cap_a55\ntime_utc: "))
        text = (d / "sshd.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(text[1], "# since_utc: 2026-12-02T03:10:00Z")
        self.assertIn("Accepted password", text[3])
        code, calls = self.marker(["--step", "end", "--out", str(d), "--since", "2026-12-02T03:10:00Z"], pc_fails=True)
        self.assertEqual(code, 0)  # logged: the session's records are already there
        self.assertIn("could not write session_done", (d / "marker.log").read_text(encoding="utf-8"))

    def test_its_arguments(self):
        for argv in (["m8-marker", "--out", "x"], ["m8-marker", "--step", "start"],
                     ["m8-marker", "--step", "end", "--out", "x"],
                     ["m8-marker", "--step", "start", "--out", "x", "--since", "2026-12-02T03:10:00Z"],
                     ["m8-marker", "--step", "end", "--out", "x", "--since", "yesterday"],
                     ["m8-check", "--part", "arms", "--step", "start"]):
            with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
                ss.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)
        self.assertFalse(Path("x").exists())

    def test_the_calibration_session_calls_them(self):
        script = (ROOT / "tools/m8_calib.sh").read_text(encoding="utf-8")
        start = script.index('mkdir -p "$OUT"')
        self.assertLess(start, script.index("trap session_end EXIT"))
        self.assertLess(script.index("trap session_end EXIT"),
                        script.index('m8-marker --step start --out "$OUT"'))
        self.assertLess(script.index('m8-marker --step start --out "$OUT"'), script.index("tools/set_perf_mode.sh"))
        self.assertIn('m8-marker --step end --out "$OUT" --since "$idle_start"', script)
        self.assertIn("trap 'exit 1' HUP INT TERM", script)
        self.assertIn('idle_start=$(date -u +%Y-%m-%dT%H:%M:%SZ)\necho "idle for $IDLE_S s"', script)


class Records(InTmp):
    """result.csv's header and the idle baseline's in M8's sessions (M8 §8)."""

    def test_result_header(self):
        d = Path(tempfile.mkdtemp(dir="."))
        for args, freeze, settings in (
                (dict(command="sweep", sweep="m8_cap", **ss.PROTOCOL), F8, "yes"),
                (dict(command="m8-check", sweep=None, **{**ss.PROTOCOL, "duration": 10}), "none", "yes"),
                (dict(command="m8-check", sweep=None, **ss.PROTOCOL), "none", "no"),
                (dict(command="limit", sweep=None, cores="a55", **ss.PROTOCOL), "none", "yes")):
            with self.subTest(args=args["command"], settings=settings):
                s = session(d, freeze_m8=freeze)
                s.args = types.SimpleNamespace(**args)
                s.code_commit = "abc"
                s.run_header = {"prereg_v1_commit": ss.PREREG_V1_COMMIT, "freeze_m1_commit": ss.FREEZE_M1_COMMIT}
                close(s)
                with mock.patch.dict(os.environ, {"COOLING": "fan", "AMBIENT_C": "24"}), \
                        redirect_stdout(io.StringIO()):
                    s.write_result([("x", "1")], "m8")
                header, rows = ss.read_csv(d / "result.csv")
                self.assertEqual(list(header)[4:7], ["prereg_m8_commit", "freeze_m8_commit", "run_kind"])
                self.assertEqual((header["prereg_m8_commit"], header["freeze_m8_commit"]),
                                 (ss.PREREG_M8_COMMIT, freeze))
                self.assertNotIn("prereg_m7_commit", header)
                self.assertTrue({r["key"]: r["value"] for r in rows}["protocol_settings"].startswith(settings))
        s = session(d)
        s.args = types.SimpleNamespace(command="limit", sweep=None, cores=None, **ss.PROTOCOL)
        s.code_commit, s.run_header = "abc", {}
        close(s)
        with mock.patch.dict(os.environ, {"COOLING": "fan", "AMBIENT_C": "24"}), redirect_stdout(io.StringIO()):
            s.write_result([("x", "1")], "calibration")
        self.assertNotIn("prereg_m8_commit", ss.read_csv(d / "result.csv")[0])  # limit as before

    def test_idle_baseline(self):
        Path("prereg").mkdir()
        Path("prereg/AMENDMENTS.md").write_text("## A18 — 2026-11-27 — title\n", encoding="utf-8")
        stat = "cpu0 1 0 0 0 0 0 0 0 0 0\n"
        before, after = tss.SCHEDSTAT.format(cpu0=0, cpu4=0), tss.SCHEDSTAT.format(cpu0=2_000_000_000, cpu4=0)
        start = dt.datetime(2026, 12, 1, 1, 0, 0, tzinfo=UTC)
        for command, sweep, freeze in (("sweep", "m8_lat", F8), ("m8-check", None, "none")):
            s = types.SimpleNamespace(args=types.SimpleNamespace(command=command, sweep=sweep), out=Path("."),
                                      code_commit="abc", freeze_m8=freeze,
                                      idle=[start, 0.0, stat, before, 120.0, stat, after])
            with mock.patch.object(ss.os, "sysconf", return_value=100, create=True), \
                    mock.patch.object(ss.subprocess, "run", return_value=types.SimpleNamespace(stdout="yes\n")):
                ss.write_idle_baseline(s, "m8" if sweep else "check")
            header, rows = ss.read_csv(Path("idle_baseline.csv"))
            self.assertEqual(list(header)[3:6], ["freeze_m1_commit", "prereg_m8_commit", "freeze_m8_commit"])
            self.assertEqual(header["freeze_m8_commit"], freeze)
            self.assertEqual({r["key"]: r["value"] for r in rows}["schedstat_cpu_total_s"], "2.000")  # M2 §3.2


class Main(InTmp):
    """main()'s arguments and gates for M8's commands."""

    def main_with(self, argv, err, **patches):
        made = mock.MagicMock()
        made.out = Path(tempfile.mkdtemp(dir="."))
        with ExitStack() as stack:
            for cm in (mock.patch.object(ss.signal, "signal"), mock.patch.object(ss.signal, "SIGHUP", 1, create=True),
                       redirect_stderr(err), *(mock.patch.object(ss, k, v) for k, v in patches.items())):
                stack.enter_context(cm)
            session_ = stack.enter_context(mock.patch.object(ss, "Session", return_value=made))
            commands = {name: stack.enter_context(mock.patch.object(ss, name))
                        for name in ("cmd_m8_check", "cmd_sweep", "cmd_limit")}
            code = ss.main(argv)
        return code, session_, commands

    def test_the_parts_and_the_option(self):
        for argv in (["m8-check"], ["m8-check", "--part", "rest"], ["m7-check", "--part", "arms"],
                     ["m6-check", "--part", "arms"], ["sweep", "m8_lat", "--part", "arms"],
                     ["sweep", "m8_cap", "--cores", "a55"], ["m8-check", "--part", "arms", "--cores", "a55"],
                     ["limit", "--cores", "a76"], ["sweep", "m8_cap", "--counts", "8"]):
            with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
                ss.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)

    def test_m8_checks_records(self):
        err = io.StringIO()
        for part in ss.M8_CHECK_PARTS:
            code, session_, commands = self.main_with(["m8-check", "--part", part], err,
                                                      redo_pending=lambda: ["main"])  # outside the others' order
            self.assertEqual(code, 0, err.getvalue())
            args = session_.call_args[0][0]
            self.assertRegex(args.out, rf"^results/check/\d{{8}}T\d{{6}}Z_m8_check_{part}$")
            self.assertEqual((args.duration, args.part), (10, part))  # M8 §8 step 3: windows of 10 s
            self.assertEqual(session_.return_value.run_kind, "check")
            commands["cmd_m8_check"].assert_called_once()

    def test_the_search_does_not_start_once_l_a55_is_fixed(self):
        err = io.StringIO()
        limit_session("20261201T000000Z_limit_a55")
        code, session_, _ = self.main_with(["limit", "--cores", "a55"], err)
        self.assertEqual(code, 0, err.getvalue())  # one stopped session: not fixed yet
        limit_session("20261201T010000Z_limit_a55", "completed", 21)
        code, session_, _ = self.main_with(["limit", "--cores", "a55"], err)
        self.assertEqual(code, 2)
        session_.assert_not_called()
        self.assertIn("not starting: L_A55 is fixed (21) by 20261201T000000Z_limit_a55, 20261201T010000Z_limit_a55 "
                      "(M8 §2, §8 step 3)", err.getvalue())
        code, session_, _ = self.main_with(["limit", "--cores", "a55", "--idle-s", "60"], err)
        self.assertEqual(code, 0)  # a smoke test goes to results/check/ and fixes nothing
        code, session_, _ = self.main_with(["limit"], err, redo_pending=lambda: [])
        self.assertEqual(code, 0)  # limit without the option as before

    def test_the_decode_only_search_on_cpu0_3(self):
        err = io.StringIO()
        code, session_, commands = self.main_with(["limit", "--cores", "a55"], err, redo_pending=lambda: ["main"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/calibration/\d{8}T\d{6}Z_limit_a55$")
        self.assertEqual((session_.return_value.run_kind, session_.return_value.smoke), ("calibration", False))
        commands["cmd_limit"].assert_called_once()
        code, session_, _ = self.main_with(["limit", "--cores", "a55", "--idle-s", "60"], err)
        self.assertRegex(session_.call_args[0][0].out, r"^results/check/\d{8}T\d{6}Z_limit_a55_smoke$")
        self.assertEqual(session_.return_value.run_kind, "check")
        code, session_, _ = self.main_with(["limit"], err, redo_pending=lambda: [])
        self.assertRegex(session_.call_args[0][0].out, r"^results/calibration/\d{8}T\d{6}Z_limit$")  # as before
        for out in ("results/calibration/x_limit_a55", "results/check/20261201T000000Z_limit_a55"):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                ss.main(["limit", "--cores", "a55", "--out", out])

    def test_a_sweep_waits_for_freeze_m8(self):
        Path("docs/notes").mkdir(parents=True)
        Path(ss.ENV_MD).write_text(tss.env_md(), encoding="utf-8")
        err = io.StringIO()
        for sweep in ("m8_cap", "m8_lat"):
            code, session_, _ = self.main_with(["sweep", sweep], err, redo_pending=lambda: ["main"])
            self.assertEqual(code, 2)
            session_.assert_not_called()
        self.assertIn("not starting: freeze-m8 comes before M8's runs", err.getvalue())
        self.assertNotIn("has a repetition to redo", err.getvalue())

    def test_a_protocol_sweep_and_a_smoke_test(self):
        err = io.StringIO()
        code, session_, commands = self.main_with(["sweep", "m8_lat"], err, m8_order_problem=lambda name: None)
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/m8/\d{8}T\d{6}Z_m8_lat$")
        self.assertEqual((session_.return_value.run_kind, session_.return_value.smoke), ("m8", False))
        commands["cmd_sweep"].assert_called_once()
        code, session_, _ = self.main_with(["sweep", "m8_cap", "--start", "1", "--cap", "2"], err)
        self.assertEqual(code, 0, err.getvalue())
        self.assertRegex(session_.call_args[0][0].out, r"^results/check/\d{8}T\d{6}Z_m8_cap_smoke$")
        self.assertEqual((session_.return_value.run_kind, session_.return_value.smoke), ("check", True))
        code, session_, _ = self.main_with(["sweep", "m8_lat", "--counts", "8"], err)
        self.assertEqual((code, session_.return_value.smoke), (0, True))


PREREG_M8, BETWEEN, FREEZE_M8, LATER = ("2026-11-30T00:58:47Z", "2026-12-01T00:00:00Z", "2026-12-05T00:00:00Z",
                                        "2026-12-05T03:00:00Z")
M8_ROWS = [f"| `prereg-m8` | `c1d8` | {PREREG_M8} |", f"| `freeze-m8` | `f8f8` | {FREEZE_M8} |"]


class Order(unittest.TestCase):
    """tools/check_prereg_order.py with run kind m8 and M8's two stages (M8 §8)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = Case(Path(self.tmp.name), freeze=AFTER, extra_rows=M8_ROWS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_m8_session_after_freeze_m8(self):
        m8 = {"prereg_m8_commit": "c1d8", "freeze_m8_commit": "f8f8"}
        self.c.csv("m8/20261205T030000Z_m8_lat/01_m8_lat_B_8ch_r1/summary.csv", LATER, kind="m8", **m8)
        self.c.csv("m8/20261205T030000Z_m8_lat/result.csv", LATER, kind="m8", **m8)
        self.c.write("m8/20261205T030000Z_m8_lat/sshd.txt", "# command: journalctl\n")  # the session's header
        code, out = self.c.run()
        self.assertEqual(code, 0, out)
        self.assertIn("3 files, 0 problems", out)

    def test_an_m8_run_before_freeze_m8(self):
        self.c.csv("m8/s/summary.csv", BETWEEN, kind="m8", prereg_m8_commit="c1d8", freeze_m8_commit="f8f8")
        code, out = self.c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("a m8 run that starts 2026-12-01T00:00:00Z, not after freeze-m8", out)

    def test_check_and_calibration_runs_between_the_stages_name_prereg_m8_only(self):
        self.c.csv("check/20261201T000000Z_m8_check_arms/summary.csv", BETWEEN, kind="check", prereg_m8_commit="c1d8",
                   freeze_m8_commit="none")
        self.c.csv("calibration/20261201T010000Z_limit_a55/result.csv", BETWEEN, prereg_m8_commit="c1d8",
                   freeze_m8_commit="none")
        self.c.csv("calibration/20261201T020000Z_p_cap_a55/p/summary.csv", BETWEEN, prereg_m8_commit="c1d8")
        code, out = self.c.run()
        self.assertEqual(code, 0, out)

    def test_a_record_that_names_prereg_m8_before_it(self):
        self.c.csv("check/20261120T000000Z_m7_check/summary.csv", AFTER, kind="check", prereg_m8_commit="c1d8")
        code, out = self.c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("names prereg-m8 but starts", out)

    def test_a_check_record_that_names_freeze_m8_before_it(self):
        self.c.csv("check/s/summary.csv", BETWEEN, kind="check", prereg_m8_commit="c1d8", freeze_m8_commit="f8f8")
        code, out = self.c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("names freeze-m8 but starts", out)

    def test_another_commit_than_the_tags(self):
        self.c.csv("m8/s/summary.csv", LATER, kind="m8", prereg_m8_commit="c1d8", freeze_m8_commit="0000")
        code, out = self.c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("gives 0000 as freeze-m8's commit", out)

    def test_an_m8_run_without_a_freeze_m8_row(self):
        c = Case(Path(tempfile.mkdtemp(dir=self.tmp.name)), freeze=AFTER, extra_rows=M8_ROWS[:1])
        c.csv("m8/s/summary.csv", LATER, kind="m8", prereg_m8_commit="c1d8")
        code, out = c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("freeze-m8 has no reference time", out)

    def test_an_m8_record_outside_results_m8(self):
        self.c.csv("check/s/summary.csv", LATER, kind="m8", prereg_m8_commit="c1d8", freeze_m8_commit="f8f8")
        code, out = self.c.run()
        self.assertEqual(code, 1, out)
        self.assertIn("header says run kind 'm8', its path says 'check'", out)


class Headers(unittest.TestCase):
    def test_the_prereg_commit_is_the_tags(self):
        rows = ss.registration_rows((ROOT / "docs/notes/env.md").read_text(encoding="utf-8"))
        self.assertEqual(rows["prereg-m8"][0], ss.PREREG_M8_COMMIT)
        self.assertIn(f'kPreregM8Commit = "{ss.PREREG_M8_COMMIT}"', (ROOT / "src/core/report.h").read_text(
            encoding="utf-8"))
        self.assertIn(f"PREREG_M8_COMMIT={ss.PREREG_M8_COMMIT}", (ROOT / "tools/m8_unchanged.sh").read_text(
            encoding="utf-8"))

    def test_the_binarys_header_and_rules(self):
        bench = (ROOT / "src/app/bench_main.cpp").read_text(encoding="utf-8")
        self.assertIn('{"prereg_m8_commit", kPreregM8Commit},\n        {"freeze_m8_commit", a["freeze-m8-commit"]},',
                      bench)
        self.assertIn('kind == "m7" || kind == "m8"', bench)
        rules = (ROOT / "src/core/run_rules.cpp").read_text(encoding="utf-8")
        self.assertIn('c.channels == 8 || c.channels == 16 || c.channels == 32', rules)  # m8_lat's points
        self.assertIn('c.cores == "a55" && !c.stagger && c.channels >= 1 && c.channels <= 32', rules)  # m8_cap's
        calib = (ROOT / "tools/calib_npu.cpp").read_text(encoding="utf-8")
        self.assertIn('pin_current_thread(a55 ? std::vector<int>{0, 1, 2, 3} : std::vector<int>{4, 5, 6, 7});', calib)
        self.assertIn('pin_current_thread({a55 ? 4 : 0});', calib)
        self.assertIn('CHECK(!a55 || a["run-kind"] == "calibration" || a["run-kind"] == "check",', calib)
        self.assertLess(calib.index('CHECK(!a55 || a["run-kind"]'), calib.index("pin_current_thread(a55 ?"))
        self.assertIn('{"prereg_m8_commit", kPreregM8Commit},', calib)

    def test_the_unchanged_objects(self):
        script = (ROOT / "tools/m8_unchanged.sh").read_text(encoding="utf-8")
        for f in ("src/core/pipeline.cpp", "src/core/snapshot.cpp", "src/core/perf_counters.cpp",
                  "src/core/npu.cpp", "src/preprocess/cpu_yuv.cpp"):
            self.assertIn(f":{f}", script)
        self.assertIn("REF_TAG=freeze-m7", script)
        self.assertIn('SUDO=${SUDO:-sudo}', script)
        self.assertIn("pipeline_h_differs", script)

    def test_the_calibration_session(self):
        script = (ROOT / "tools/m8_calib.sh").read_text(encoding="utf-8")
        self.assertIn("--with-post \\\n            --cpus a55 --cores 3", script)
        self.assertIn("TENSORS_SHA256=051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67", script)
        self.assertIn("for rep in 1 2 3; do", script)
        self.assertIn("_p_cap_a55}", script)

    def test_reproduce_names_m7s_tag(self):
        for name in ("reproduce.md", "reproduce.ko.md"):
            self.assertIn("`v0.7-m7`", (ROOT / "docs/notes" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
