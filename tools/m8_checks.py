#!/usr/bin/env python3
"""The checks before freeze-m8 (prereg/M8.md §8 step 3), judged from their records.

Records, each the latest of its name (<UTC>_<name>) in results/check/ unless said otherwise:
  m8_unchanged             tools/m8_unchanged.sh. "Unchanged arms": the 18 objects of M8 §8 step 2 have the SHA-256
                           of freeze-m7's build's, compiled with the same flags; src/core/pipeline.h has no diff from
                           freeze-m7's; for B and C the input tensors, the NPU's outputs and the detections on 100
                           frames of video ① equal those of freeze-m7's build.
  m8_check_arms            tools/stream_session.py m8-check --part arms. The default path: the run of C at 2
                           channels has the threads, affinities and queues of M1's 32_main_C_2ch_r1. "B's stagger": in
                           the runs of B and C with --stagger on at 8 channels the sampler rule holds and the spread is
                           at least 133.3 ms. "The stagger at 32 channels": the sampler rule holds in both runs; their
                           spreads and stagger errors are recorded. "The A55 cores": the runs of B and C with
                           --cores a55 at 8 channels are each valid by rules 1, 2, 4 and 5.
  m8_check_stagger_again   m8-check --part stagger_again, needed only when the sampler rule held at 8 channels and a
                           spread there was below 133.3 ms: the two runs made once more (M8 §5).
  limit_a55                every session of the decode-only search on cpu0-3 in results/calibration/<UTC>_limit_a55,
                           read as tools/stream_session.py's m8_l_a55 reads them: L_A55, or that it is missing.
  p_cap_a55                the latest results/calibration/<UTC>_p_cap_a55 with M8's settings (tools/m8_calib.sh):
                           P_cap,A55, the median inferences per second of its valid runs, or that it is missing.
  the dry run              made here, once L_A55 is fixed, from the session tool's schedules
                           (stream_session.m8_dry_run): with the stop at 32 and M1's H3 session's outcomes,
                           m8_cap's runs are that session's, in its order, each with --cores a55 and run kind m8;
                           with the stop at L_A55 (32 if it is missing),
                           B sustaining up to 17 channels and C always, they are the H3 schedule's for that stop; and
                           m8_lat's 18 runs are §4's table, each with --stagger on.
What M8 §5 answers is an outcome, reported and not a failure of the checks: both pairs of staggered runs at 8 channels
with a spread below 133.3 ms, an A55 run invalid ×2 by rule 1, 2 or 4, L_A55 or P_cap,A55 missing. A defect is a
failure: the sampler rule broken, rule 5 failing in an A55 run, an unchanged arm changed.
Every record must name prereg-m8 (prereg_m8_commit, prereg-m8's commit) and be of its run kind (check; calibration for
L_A55 and P_cap,A55), and every record must come from one build: the same commit in each, a full commit and not
"-dirty", whose code (src, tools, tests, CMakeLists.txt) equals the checkout's that this tool runs in. The order of M8
§8 step 3 is checked on the records' start times: m8_unchanged, then m8_check_arms (and m8_check_stagger_again), then
the first session of the decode-only search, then p_cap_a55.
It runs where tools/m7_checks.py runs, with numpy for tools/m2_checks.py's comparison of the default path.

Usage, from the repository: python3 tools/m8_checks.py [--results DIR] [--out FILE]
  --results  the directory that holds check/, calibration/ and comparison/ (default results)
  --out      also write the rows there, as a CSV with a header (PROTOCOL §1.4, run kind check)
Prints key,value rows. Exit 0 when every check passed, 1 when one did not, 2 when a record is missing or cannot be read.
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m2_checks  # noqa: E402  (the default path's comparison with M1's run)
import m6_checks  # noqa: E402  (latest, keyed_csv, commit_problems)
import m7_checks  # noqa: E402  (the 15 objects of M7)
import m8_report as rep  # noqa: E402  (the sampler rule, the phases, the stagger error, P_cap,A55)
import stream_session as ss  # noqa: E402

FRAMES = 100  # M8 §8 step 3, as A18
ARMS = ("b", "c")  # tools/m6_arms_dump's file stems for B and C (M8 §8 step 3: "for B and C")
UNCHANGED_SOURCES = m7_checks.UNCHANGED_SOURCES + (  # M8 §8 step 2, "Not changed"
    "src/core/pipeline.cpp", "src/core/snapshot.cpp", "src/core/perf_counters.cpp")
H3_SESSION = Path("comparison/20261103T120210Z_h3")  # M1's H3 session (M8 §8 step 3, the dry run), under --results
B_SUSTAINS_UP_TO = 17  # M8 §8 step 3: the dry run's outcomes with the stop at L_A55
LAT_TABLE = (  # M8 §4's table, as M8.md writes it: per repetition, (arm, channels) in run order
    "B 8, C 8, C 16, B 16, B 32, C 32", "C 32, B 32, B 16, C 16, C 8, B 8", "B 32, C 32, C 16, B 16, B 8, C 8")
TENSORS_SHA256 = "051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67"  # A7's tensor set


class Missing(Exception):
    pass


def keyed_csv(path):
    try:
        return m6_checks.keyed_csv(path)
    except m6_checks.Missing as e:
        raise Missing(str(e)) from None


def unchanged_problems(objects, flags_m8, flags_ref, dump_m8, dump_ref, pipeline_h):
    """Why the arms are not shown unchanged; [] if they are. objects: rows of objects.csv (source, sha256_m8,
    sha256_freeze_m7); flags_*: the two builds' flags, with their own directory replaced; dump_*: tools/m6_arms_dump's
    rows from each build; pipeline_h: reference.txt's pipeline_h_differs."""
    problems = []
    listed = sorted(o["source"] for o in objects)
    if listed != sorted(UNCHANGED_SOURCES):
        problems.append(f"the objects compared are not the {len(UNCHANGED_SOURCES)} of M8 §8 step 2: {listed}")
    problems += [f"object of {o['source']} differs from freeze-m7's build's" for o in objects
                 if o["sha256_m8"] != o["sha256_freeze_m7"] or len(o["sha256_m8"]) != 64]
    if pipeline_h != "no":
        problems.append(f"src/core/pipeline.h differs from freeze-m7's ({pipeline_h!r})")
    if flags_m8 != flags_ref or not flags_m8.strip():
        problems.append("the two builds' compile flags, defines or include paths differ")
    for name, d in (("this build", dump_m8), ("freeze-m7's build", dump_ref)):
        if d.get("frames") != str(FRAMES):
            problems.append(f"{name}'s dump has {d.get('frames')} frames, not {FRAMES}")
    for arm in ARMS:
        for ext, what in ((".u8", "input tensors"), (".i8", "outputs"), (".detections", "detections")):
            a, b = dump_m8.get(f"sha256_{arm}{ext}"), dump_ref.get(f"sha256_{arm}{ext}")
            if not a or a != b:
                problems.append(f"{arm}: the {what} differ from freeze-m7's build's")
    return problems


def run_dir(d, result, phase, arm, channels):
    """The directory of the valid run of a phase, arm and channel count in an m8-check session, or None."""
    name = result.get(f"{phase}_{arm}_{channels}ch_run", "")
    run = d / name if name and name != "invalid_x2" else None
    return run if run is not None and (run / "summary.csv").exists() else None


def attempts_of(d, phase, arm, channels):
    """The rows of an m8-check session's runs.tsv for a phase, arm and channel count."""
    with open(d / "runs.tsv", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t")
                if r["phase"] == phase and r["variant"] == arm and r["channels"] == str(channels)]


def stagger_values(run):
    """(frames that break the sampler rule, the spread in ms, the stagger error in ms) of a staggered run, from its
    files, as tools/m8_report.py computes them."""
    v = rep.read_values(run, {})
    return v["sampler_broken"], v["arrival_spread_ms"], v["stagger_error_ms"]


def stagger_pair(d, result, channels, rows, tag):
    """The staggered runs of B and C at channels in an m8-check session: ({arm: (broken, spread, error)} of the valid
    runs, problems), with their rows. A spread that cannot be computed (a channel without a frame in the window) is a
    problem at 8 channels, where §8 step 3 judges it; at 32 it is recorded as missing, with no pass or fail."""
    out, problems = {}, []
    for arm in ss.M8_ARMS:
        run = run_dir(d, result, "m8_check_lat", arm, channels)
        if run is None:
            problems.append(f"{arm} at {channels} channels: no valid run")
            rows.append((f"{tag}_{arm}", "no valid run"))
            continue
        broken, spread, error = out[arm] = stagger_values(run)
        rule = "held" if not broken else f"broken in {broken} frames"
        spread_text = (f"{rep.fmt(spread, 4)} ms" if spread is not None
                       else "missing (a channel has no frame in the window)")
        rows.append((f"{tag}_{arm}", f"{run.name}: sampler rule {rule}, spread {spread_text}, stagger error "
                                     f"{rep.fmt(error, 1)} ms"))
        if broken:
            problems.append(f"the sampler rule does not hold for {arm} at {channels} channels: a defect (M8 §5)")
        if spread is None and channels == 8:
            problems.append(f"{arm} at {channels} channels: a channel has no frame in the window, no spread")
    return out, problems


def a55_problems(d, result, arm, rows):
    """M8 §8 step 3, "The A55 cores", for one arm: (problems, outcome). problems: a defect, rule 5 failing in an
    attempt or in the valid run's files; outcome: None, or that the run was invalid ×2 by rule 1, 2 or 4 (M8 §5:
    recorded, nothing changes)."""
    problems = [f"{a['name']}: rule 5 failed, a defect (M8 §5): {a['reasons']}" for a in attempts_of(d, "m8_check_cap",
                                                                                                   arm, 8)
                if "(rule 5, M8 §4)" in a["reasons"]]
    run = run_dir(d, result, "m8_check_cap", arm, 8)
    if run is None:
        rows.append((f"a55_{arm}", "invalid x2"))
        outcome = f"{arm} was invalid ×2 by rule 1, 2 or 4: recorded, nothing changes (M8 §5)"
        return problems, None if problems else outcome
    env = json.loads((run / "env.json").read_text(encoding="utf-8"))
    rule5 = ss.a55_affinity_problems(env.get("threads_at_window_start", []), ss.optional_rows(run / "threads.csv"))
    problems += [f"{run.name}: {p}" for p in rule5]
    if env.get("cores") != {"pipeline": "cpu0-3", "metrics_thread": "cpu4"}:
        problems.append(f"{run.name}: env.json's cores are {env.get('cores')}, not cpu0-3 with the metrics thread on "
                        "cpu4")
    _, s = keyed_csv(run / "summary.csv")
    rows.append((f"a55_{arm}", f"{run.name}: valid, process CPU {s.get('process_cpu_s')} s, latency p50 "
                               f"{s.get('latency_p50_ms')} ms, p99 {s.get('latency_p99_ms')} ms, drop rate "
                               f"{s.get('drop_rate')}"))
    return problems, None


def p_cap_problems(p_cap, rows):
    """P_cap,A55's session (tools/m8_calib.sh, M8 §8 step 3): (problems, outcome). problems: the session is not
    complete, its tensor set is not A7's, or a run is not on cpu0-3 with the metrics thread on cpu4; outcome: that
    P_cap,A55 is missing (no valid run, M8 §5), or None."""
    d = p_cap["session"]
    problems = []
    tensors = (d / "tensors.sha256").read_text(encoding="utf-8").split()[:1] if (d / "tensors.sha256").exists() else []
    if tensors != [TENSORS_SHA256]:
        problems.append(f"the tensor set is not A7's: {tensors}")
    with open(d / "runs.tsv", encoding="utf-8") as f:
        attempts = list(csv.DictReader(f, delimiter="\t"))
    for r in range(1, rep.P_CAP_RUNS + 1):
        mine = [a for a in attempts if a["repetition"] == str(r)]
        if not mine or not (mine[-1]["exit"] == "0" or mine[-1]["attempt"] == "2"):
            problems.append(f"repetition {r} is not final: the session did not complete (a new one is run in full)")
    for a in attempts:
        run = d / a["dir"]
        if not (run / "env.json").exists():
            continue
        env = json.loads((run / "env.json").read_text(encoding="utf-8"))
        args = env.get("args", [])
        if "--cpus" not in args or args[args.index("--cpus") + 1:args.index("--cpus") + 2] != ["a55"]:
            problems.append(f"{a['dir']}: not run with --cpus a55")
        threads = env.get("threads_at_window_start", [])
        problems += [f"{a['dir']}: {p}" for p in ss.a55_affinity_problems(threads, threads)]
    for v in p_cap["runs"]:
        rows.append((f"p_cap_a55_run_{v['name']}", f"attempt {v['attempt']}, valid {rep.yes(v['ok'])}, "
                                                   f"{rep.fmt(v['inferences_per_s'], 4)} inferences per second, NPU "
                                                   f"load {rep.fmt(v.get('npu_load_mean'), 2)}%"))
    m = p_cap["means"]
    rows += [("P_cap_A55", rep.fmt(p_cap["median"], 4) if p_cap["median"] is not None else "missing"),
             ("p_cap_a55_valid_runs", str(len(p_cap["valid"]))),
             ("p_cap_a55_run_ms_mean", rep.fmt(m.get("run_ms_mean"))),
             ("p_cap_a55_post_ms_mean", rep.fmt(m.get("post_ms_mean"))),
             ("p_cap_a55_bind_ms_mean", rep.fmt(m.get("bind_ms_mean"))),
             ("p_cap_a55_npu_load_mean", rep.fmt(m.get("npu_load_mean"), 2))]
    outcome = None if p_cap["median"] is not None else "P_cap,A55 is missing: no run is valid (M8 §5)"
    return problems, outcome


def dry_run_problems(results, l_a55, rows):
    """M8 §8 step 3, "The schedules, in a dry run that makes no run": its three comparisons' problems; [] if all
    hold."""
    problems = []

    def options_problems(runs, option, what):
        bad = [r for r in runs if r[4][:2] != ["--variant", r[0]] or r[4][2:] != option or r[5] != "m8"]
        return [f"{what}: {len(bad)} runs without {' '.join(option)} or run kind m8"] if bad else []

    # 1. the stop at 32, M1's H3 session's outcomes
    h3 = Path(results) / H3_SESSION
    trials = [t for t in ss.h3_trials(ss.load_records([h3], ss.H3_PHASES)) if t["final"]]
    if not trials:
        raise Missing(f"no trial in {h3}")
    runs = ss.m8_dry_run("m8_cap", ss.LIMIT_CAP, lambda i, run: i < len(trials) and trials[i]["sustained"])
    want = [(t["variant"], ss.M8_CAP_PHASES[ss.H3_PHASES.index(t["phase"])], t["channels"], t["repetition"])
            for t in trials]
    got = [r[:4] for r in runs]
    rows.append(("dry_run_h3", f"{len(got)} runs; {h3.name} has {len(want)}"))
    if got != want:
        first = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        problems.append(f"with the stop at 32, the runs differ from {h3.name}'s from run {first + 1}")
    problems += options_problems(runs, ["--cores", "a55"], "with the stop at 32")

    # 2. the stop at L_A55, B sustaining up to 17 channels and C always
    if l_a55 is None:
        problems.append("L_A55 is not fixed: the dry run with its stop is made once it is (M8 §8 step 3)")
        rows.append(("dry_run_l_a55", "not made: L_A55 is not fixed"))
    elif l_a55 == 0:
        rows.append(("dry_run_l_a55", "none: L_A55 = 0, and m8_cap is not run (M8 §2)"))
    else:
        stop = ss.m8_cap_stop(l_a55)
        def outcome(_, run):
            return run[0] == "C" or run[2] <= B_SUSTAINS_UP_TO
        runs = ss.m8_dry_run("m8_cap", stop, outcome)
        gen, want = ss.h3_schedule(stop, ss.H3_START), []
        try:
            nxt = next(gen)
            while True:
                want.append((nxt[0], ss.M8_CAP_PHASES[ss.H3_PHASES.index(nxt[1])], nxt[2], nxt[3]))
                nxt = gen.send(outcome(len(want) - 1, nxt))
        except StopIteration as e:
            n = e.value
        rows.append(("dry_run_l_a55", f"stop {stop}: {len(runs)} runs, n_B {n['B']}, n_C {n['C']}"))
        if [r[:4] for r in runs] != want:
            problems.append(f"with the stop at {stop}, the runs are not the H3 schedule's")
        problems += options_problems(runs, ["--cores", "a55"], f"with the stop at {stop}")

    # 3. m8_lat's 18 runs are §4's table
    runs = ss.m8_dry_run("m8_lat")
    want = [(arm, "m8_lat", int(ch), rep_) for rep_, row in enumerate(LAT_TABLE, 1)
            for arm, ch in (x.split() for x in row.split(", "))]
    rows.append(("dry_run_m8_lat", " | ".join(", ".join(f"{r[0]} {r[2]}" for r in runs if r[3] == k)
                                              for k in range(1, 4))))
    if [r[:4] for r in runs] != want or len(runs) != 18:
        problems.append("m8_lat's runs are not M8 §4's table")
    problems += options_problems(runs, ["--stagger", "on"], "m8_lat")
    return problems


def named(header, where, kind):
    """Why a record's header does not name prereg-m8, or is not of its run kind; [] if it does and is."""
    problems = []
    if header.get("prereg_m8_commit") != ss.PREREG_M8_COMMIT:
        problems.append(f"{where} does not name prereg-m8 ({header.get('prereg_m8_commit')!r})")
    if header.get("run_kind") != kind:
        problems.append(f"{where} is of run kind {header.get('run_kind')!r}, not {kind}")
    return problems


def first_start(d):
    """A session's first attempt's start, from started.tsv (the session tool writes it before each run)."""
    with open(d / "started.tsv", encoding="utf-8") as f:
        starts = [r["start_utc"] for r in csv.DictReader(f, delimiter="\t")]
    return ss.parse_utc(min(starts)) if starts else None


def check(results, m1_default=None, same_code=None):
    """([(key, value)], passed) over the records under results (check/, calibration/, comparison/)."""
    results = Path(results)
    check_dir, calibration = results / "check", results / "calibration"
    dirs = {name: m6_checks.latest(check_dir, name) for name in ("m8_unchanged", "m8_check_arms")}
    missing = [n for n, d in dirs.items() if d is None]
    if missing:
        raise Missing(f"no record in {check_dir} for: {', '.join(missing)}")
    again = m6_checks.latest(check_dir, "m8_check_stagger_again")
    rows, failed, commits, outcomes = [(f"record_{n}", d.name) for n, d in dirs.items()], [], {}, []
    rows.append(("record_m8_check_stagger_again", again.name if again else "none"))

    def judge(key, problems):
        rows.append((key, "pass" if not problems else "FAIL: " + "; ".join(problems)))
        if problems:
            failed.append(key)

    # ---- unchanged arms ----
    d = dirs["m8_unchanged"]
    try:
        with open(d / "objects.csv", encoding="utf-8") as f:
            lines = f.readlines()
        objects = list(csv.DictReader(line for line in lines if not line.startswith("#")))
        flags = [(d / f"flags_{b}.txt").read_text() for b in ("m8", "freeze_m7")]
        reference = ss.keyed((d / "reference.txt").read_text(encoding="utf-8"))
    except OSError as e:
        raise Missing(f"cannot read {d}: {e!r}") from None
    head_m8, dump_m8 = keyed_csv(d / "m8" / "dump.csv")
    _, dump_ref = keyed_csv(d / "freeze_m7" / "dump.csv")
    objects_head = {k: v for k, _, v in (line[2:].rstrip("\n").partition(": ") for line in lines
                                         if line.startswith("# "))}
    rows += [("code_commit", head_m8.get("code_commit", "")), ("objects_compared", str(len(objects)))]
    rows += [(f"object_{o['source']}", o["sha256_m8"]) for o in objects]
    rows.append(("pipeline_h_differs", reference.get("pipeline_h_differs", "")))
    commits["m8_unchanged dump"] = head_m8.get("code_commit", "")
    commits["m8_unchanged objects"] = objects_head.get("code_commit", "")
    names = named(objects_head, "m8_unchanged's objects.csv", "check")
    judge("unchanged_arms", unchanged_problems(objects, flags[0], flags[1], dump_m8, dump_ref,
                                               reference.get("pipeline_h_differs")) + names)

    # ---- the runs of the arms ----
    d = dirs["m8_check_arms"]
    head, result = keyed_csv(d / "result.csv")
    commits["m8_check_arms session"] = head.get("code_commit", "")
    problems = [] if result.get("session_status") == "completed" else ["the session did not complete"]
    if result.get("part") != "arms":
        problems.append(f"the session's part is {result.get('part')!r}, not arms")
    if result.get("protocol_settings") != "yes":
        problems.append(f"the session's settings are not m8-check's: {result.get('protocol_settings')}")
    problems += named(head, "m8_check_arms's result.csv", "check")
    with open(d / "runs.tsv", encoding="utf-8") as f:
        invalid = [r["name"] for r in csv.DictReader(f, delimiter="\t") if r["valid"] != "1"]
    rows.append(("m8_check_arms_invalid_attempts", " ".join(invalid) or "none"))
    runs = [run_dir(d, result, *x) for x in [(p, a, c) for p, a, c in ss.m8_check_plan("arms")]]
    for run in (r for r in runs if r is not None):
        header, _ = keyed_csv(run / "summary.csv")
        commits[f"m8_check_arms {run.name}"] = header.get("code_commit", "")
        problems += named(header, f"{run.name}'s summary.csv", "check")
    judge("m8_check_arms_session", problems)

    default = run_dir(d, result, "m8_default", "C", 2)
    problems = [] if default else ["no valid default run"]
    try:
        if default:
            env = json.loads((default / "env.json").read_text(encoding="utf-8"))
            m1_env = json.loads((Path(m1_default or m2_checks.M1_DEFAULT_RUN) / "env.json").read_text(encoding="utf-8"))
            problems = m2_checks.default_problems(env, m1_env)
    except (OSError, ValueError) as e:
        problems.append(f"cannot read the default run or M1's: {e!r}")
    judge("default_path", problems)

    values8, problems = stagger_pair(d, result, 8, rows, "stagger8")
    below = [a for a, (_, spread, _) in values8.items() if not rep.shown(spread)]
    arms_start = first_start(d)
    if not problems and below:  # M8 §5: the sampler rule holds and a spread is below 133.3 ms
        again_start = first_start(again) if again is not None else None
        if again_start is None or arms_start is None or again_start <= arms_start:
            problems.append(f"a spread at 8 channels is below 133.3 ms ({', '.join(below)}): the two runs are made "
                            "once more (M8 §5): m8-check --part stagger_again")
        else:
            ahead, aresult = keyed_csv(again / "result.csv")
            commits["m8_check_stagger_again session"] = ahead.get("code_commit", "")
            if aresult.get("session_status") != "completed" or aresult.get("part") != "stagger_again" or \
                    aresult.get("protocol_settings") != "yes":
                problems.append("m8_check_stagger_again did not complete with m8-check's settings")
            problems += named(ahead, "m8_check_stagger_again's result.csv", "check")
            values_again, more = stagger_pair(again, aresult, 8, rows, "stagger8_again")
            problems += more
            for arm in ss.M8_ARMS:
                run = run_dir(again, aresult, "m8_check_lat", arm, 8)
                if run is not None:
                    header = keyed_csv(run / "summary.csv")[0]
                    commits[f"m8_check_stagger_again {run.name}"] = header.get("code_commit", "")
                    problems += named(header, f"{run.name}'s summary.csv", "check")
            still = [a for a, (_, spread, _) in values_again.items() if not rep.shown(spread)]
            if not more and still:
                outcomes.append(f"a spread at 8 channels was below 133.3 ms again ({', '.join(still)}): recorded in "
                                "the amendment, nothing changes (M8 §5)")
    judge("stagger_b", problems)
    _, problems = stagger_pair(d, result, 32, rows, "stagger32")
    judge("stagger_32", problems)
    problems = []
    for arm in ss.M8_ARMS:
        more, outcome = a55_problems(d, result, arm, rows)
        problems += more
        if outcome:
            outcomes.append(outcome)
    judge("a55_cores", problems)

    # ---- L_A55 ----
    l_a55, l_sessions = ss.m8_l_a55(calibration)
    rows.append(("L_A55", "not fixed" if l_a55 is None else str(l_a55)))
    rows.append(("L_A55_sessions", " ".join(l_sessions) or "none"))
    sessions = sorted(x for x in calibration.glob(f"*_{ss.LIMIT_A55}")
                      if x.is_dir() and re.fullmatch(ss.SESSION_NAME + ss.LIMIT_A55, x.name)
                      and x.name not in ss.M8_SUPERSEDED and ss.has_rows(x / "started.tsv"))
    problems = [] if l_a55 is not None else ["L_A55 is not fixed: no session of the search completed, and fewer "
                                              "than two stopped (M8 §8 step 3)"]
    for s in sessions:
        status = keyed_csv(s / "result.csv")[1].get("session_status", "") if (s / "result.csv").exists() else ""
        rows.append((f"L_A55_session_{s.name}", status or "stopped: no result.csv"))
        if (s / "result.csv").exists():
            header = keyed_csv(s / "result.csv")[0]
            commits[f"{s.name} session"] = header.get("code_commit", "")
            problems += named(header, f"{s.name}'s result.csv", "calibration")
        for r in rep.limit_runs(s):
            rows.append((f"L_A55_run_{s.name}_{r['name']}", f"{r['channels']} ch, attempt {r['attempt']}, valid "
                                                            f"{rep.yes(r.get('valid') == '1')}, passed "
                                                            f"{rep.yes(r.get('passed') == '1')}"))
            if (s / r["name"] / "summary.csv").exists():
                header = keyed_csv(s / r["name"] / "summary.csv")[0]
                commits[f"{s.name} {r['name']}"] = header.get("code_commit", "")
                problems += named(header, f"{s.name}/{r['name']}'s summary.csv", "calibration")
    if l_a55 == "missing":
        outcomes.append("L_A55 is missing: two sessions of the search stopped before it completed (M8 §2)")
    judge("l_a55", problems)

    # ---- P_cap,A55 ----
    p_cap = rep.p_cap_collect(calibration)
    if p_cap["session"] is None:
        judge("p_cap_a55", ["no session of tools/m8_calib.sh with M8's settings in results/calibration/"])
    else:
        rows.append(("record_p_cap_a55", p_cap["session"].name))
        problems, outcome = p_cap_problems(p_cap, rows)
        for v in p_cap["runs"]:
            path = p_cap["session"] / v["name"] / "summary.csv"
            if path.exists():
                header = keyed_csv(path)[0]
                commits[f"p_cap_a55 {v['name']}"] = header.get("code_commit", "")
                problems += named(header, f"{v['name']}'s summary.csv", "calibration")
        if outcome:
            outcomes.append(outcome)
        judge("p_cap_a55", problems)

    # ---- the dry run of the schedules ----
    judge("dry_run", dry_run_problems(results, l_a55, rows))

    # ---- the order of M8 §8 step 3, and one build ----
    starts = {"m8_unchanged": ss.parse_utc(reference["start_time_utc"]), "m8_check_arms": arms_start}
    if again is not None:
        starts["m8_check_stagger_again"] = first_start(again)
    if sessions:
        starts["limit_a55"] = first_start(sessions[0])
    if p_cap["session"] is not None:
        with open(p_cap["session"] / "runs.tsv", encoding="utf-8") as f:
            times = [r["start_utc"] for r in csv.DictReader(f, delimiter="\t")]
        starts["p_cap_a55"] = ss.parse_utc(min(times)) if times else None
    rows += [(f"start_{n}", f"{t:%Y-%m-%dT%H:%M:%SZ}" if t else "none") for n, t in starts.items()]
    sequence = [n for n in ("m8_unchanged", "m8_check_arms", "m8_check_stagger_again", "limit_a55", "p_cap_a55")
                if starts.get(n) is not None]
    judge("order", [f"{b} does not start after {a}" for a, b in zip(sequence, sequence[1:]) if starts[b] <= starts[a]])
    judge("one_build", m6_checks.commit_problems(commits, same_code))
    rows.append(("outcomes", " | ".join(outcomes) or "none"))
    rows.append(("passed", "0" if failed else "1"))
    return rows, not failed


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", default="results")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        rows, passed = check(args.results)
    except (Missing, m6_checks.Missing, rep.Unreadable, ss.Stop, KeyError, OSError, ValueError) as e:
        print(f"m8_checks: {e}", file=sys.stderr)
        return 2
    text = "key,value\n" + "".join(f"{k},{v}\n" for k, v in rows)
    print(text, end="")
    if args.out:
        now = dt.datetime.now(dt.timezone.utc)
        commit = dict(rows).get("code_commit", "")
        header = {"start_time_utc": f"{now:%Y-%m-%dT%H:%M:%SZ}", "prereg_v1_commit": ss.PREREG_V1_COMMIT,
                  "prereg_m8_commit": ss.PREREG_M8_COMMIT, "run_kind": "check", "code_commit": commit,
                  "measurement": "the checks of prereg/M8.md §8 step 3, judged from their records; not a run"}
        Path(args.out).write_text("".join(f"# {k}: {v}\n" for k, v in header.items()) + text, encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
