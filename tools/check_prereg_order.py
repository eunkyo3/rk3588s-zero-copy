#!/usr/bin/env python3
"""PROTOCOL §1.5: checks the start times of everything under results/ against the registration
reference times.

  - every file starts after prereg-v1;
  - every run of kind comparison, reference or m1.1 starts after freeze-m1;
  - every run of kind m2 starts after freeze-m2, and every run whose header names prereg-m2
    (prereg_m2_commit other than none) starts after prereg-m2 (prereg/M2.md §5.1);
  - every run or pass of kind m4 starts after freeze-m4, and every run whose header names prereg-m4
    or freeze-m4 (prereg_m4_commit or freeze_m4_commit other than none) starts after it
    (prereg/M4.md §4);
  - prereg/M4.md §8 step 5: every calib_npu session and pipeline session in results/m4/
    (<UTC>_m4_calib, <UTC>_m4_main, <UTC>_m4_aux) starts once the four accuracy passes that started
    before it were done and had ended (tools/m4_order.py: valid, or invalid twice), and every pipeline
    session starts after every record of the calib_npu session its saturation.txt names;
  - every run or record of kind m3 starts after freeze-m3, and every run whose header names freeze-m3
    (freeze_m3_commit other than none) starts after it (prereg/M3.md §4);
  - prereg/M3.md §3 in results/m3/: every setup record (<UTC>_setup, scripts/setup_board.sh) starts after
    every record of every m3_before session, and every m3_after session starts after the latest setup record
    before it, which passed on a fresh board (result ok, fresh yes), had ended;
  - every run of kind m6 starts after freeze-m6, and every run whose header names prereg-m6 or freeze-m6
    (prereg_m6_commit or freeze_m6_commit other than none) starts after it (prereg/M6.md §8);
  - every run or record of kind m7 starts after freeze-m7, and every one whose header names prereg-m7 or
    freeze-m7 (prereg_m7_commit or freeze_m7_commit other than none) starts after it (prereg/M7.md §8): bench_main's
    runs, and the other records of an M7 session, the idle pair of snapshots (build/m7_idle_snapshot) and the
    probe's records (tools/m7_probe.py), whose headers carry the same fields;
  - every run or record of kind m8 starts after freeze-m8, and every one whose header names prereg-m8 or
    freeze-m8 (prereg_m8_commit or freeze_m8_commit other than none) starts after it (prereg/M8.md §8): bench_main's
    and calib_npu's runs, and the records of M8's sessions and checks;
  - every run, pass or record of kind m9 starts after freeze-m9, and every one whose header names prereg-m9 or
    freeze-m9 (prereg_m9_commit or freeze_m9_commit other than none) starts after it (prereg/M9.md §8 step 2,
    "Order check"): bench_main's and calib_npu's runs, the accuracy tool's passes and checks, and the records of
    M9's sessions and of the PC's tools;
  - prereg/M9.md §4, "Order overall", in results/m9/: every accuracy pass (<UTC>_m9_pass_<model>, a record in which
    a pass started: it has pass_started.csv or pass.csv) starts after the last record and the last run's end of
    every session of m9_s (<UTC>_m9_s); every YOLOv8s pass starts after every YOLOv8n pass had ended (its pass.csv's
    start and seconds; for one without pass.csv, its start); and a pass with no session of m9_s before it is a
    problem unless the amendment says that there is no YOLOv8s model, so that m9_s is not run
    (stream_session.M9_NO_MODEL). Sessions and passes that an amendment superseded (stream_session.M9_SUPERSEDED,
    M9_PASS_SUPERSEDED) are left out: a rerun follows its amendment's own procedure;
  - every run whose header names an amendment with a Release amend-A<n> starts after that Release;
  - every commit a header gives for a stage (prereg_v1_commit, freeze_m1_commit, prereg_m2_commit,
    freeze_m2_commit, prereg_m4_commit, freeze_m4_commit, freeze_m3_commit, prereg_m6_commit,
    freeze_m6_commit, prereg_m7_commit, freeze_m7_commit, prereg_m8_commit, freeze_m8_commit, prereg_m9_commit,
    freeze_m9_commit; "none" gives none) is that stage's tag commit in the Registration table.

The reference times are the Releases' created_at, and the tag commits the Releases' commits, as the
Registration table of docs/notes/env.md records them (PROTOCOL §1.3). An amendment has a Release when
its entry in prereg/AMENDMENTS.md says "Release: amend-A<n>"; each such Release needs a row in that
table. File modification times are not used.

A file's start time, run kind, amendment and stage commits come from its own header:
  - a CSV must start with "# key: value" lines that include start_time_utc (PROTOCOL §1.4);
  - a JSONL whose first line is {"header": {...}};
  - a JSON object with "header_start_time_utc" (bench_main, calib_npu) or "start_time_utc";
  - a text file with a "time_utc: " line (tools/collect_env.sh).
Any other file (logs, hashes, tables, a crashed run's leftovers) takes the earliest start time of the
headers in its directory, or else in the nearest directory above it, and their run kinds, amendments
and stage commits. Every file's run kind also comes from its path, results/<run kind>/..., which is
where bench_main and the other tools write; a header that names another kind is a problem.

Usage: python3 tools/check_prereg_order.py [--results DIR] [--env-md FILE] [--amendments FILE]
Exit code 0 when every file passes, 1 when one does not, 2 for unreadable input.
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m4_order  # noqa: E402  (M4 §8 step 5: the accuracy passes)

KINDS = {"check", "calibration", "equivalence", "comparison", "reference", "m1.1", "m2", "m3", "m4",
         "m6", "m7", "m8", "m9"}  # PROTOCOL §1.4
AFTER_FREEZE = {"comparison": "freeze-m1", "reference": "freeze-m1", "m1.1": "freeze-m1",
                "m2": "freeze-m2", "m3": "freeze-m3", "m4": "freeze-m4",
                "m6": "freeze-m6",  # run kind -> the stage its runs start after (M2 §5.1, M3 §4, M4 §4, M6 §8,
                "m7": "freeze-m7", "m8": "freeze-m8",  # M7 §8, M8 §8,
                "m9": "freeze-m9"}  # M9 §8)
# Header field -> the stage whose tag commit it gives (PROTOCOL §1.4, M2 §5.1, M4 §4).
COMMITS = {"prereg_v1_commit": "prereg-v1", "freeze_m1_commit": "freeze-m1", "prereg_m2_commit": "prereg-m2",
           "freeze_m2_commit": "freeze-m2", "prereg_m4_commit": "prereg-m4", "freeze_m4_commit": "freeze-m4",
           "freeze_m3_commit": "freeze-m3", "prereg_m6_commit": "prereg-m6", "freeze_m6_commit": "freeze-m6",
           "prereg_m7_commit": "prereg-m7", "freeze_m7_commit": "freeze-m7",
           "prereg_m8_commit": "prereg-m8", "freeze_m8_commit": "freeze-m8",
           "prereg_m9_commit": "prereg-m9", "freeze_m9_commit": "freeze-m9"}
# The stages that a header naming them (any commit other than none) starts after (M2 §5.1, M3 §4, M4 §4, M6 §8,
# M7 §8, M8 §8, M9 §8).
NAMED = {"prereg-m2", "prereg-m4", "freeze-m4", "freeze-m3", "prereg-m6", "freeze-m6", "prereg-m7", "freeze-m7",
         "prereg-m8", "freeze-m8", "prereg-m9", "freeze-m9"}
M4_SESSION = re.compile(r"\d{8}T\d{6}Z_(m4_calib|m4_main|m4_aux)")  # M4 §8 step 5, after the passes
M3_RECORD = re.compile(r"\d{8}T\d{6}Z_(m3_before|setup|m3_after)")  # M3 §3: before, the setup, after
M9_SESSION = re.compile(r"\d{8}T\d{6}Z_m9_s")  # M9 §4: the sweep's sessions
M9_PASS = re.compile(r"\d{8}T\d{6}Z_m9_pass_(yolov8n|yolov8s)")  # M9 §4: a pass's record
TAG_ROW = re.compile(r"^\|\s*\[?`([^`]+)`\]?(?:\([^)]*\))?\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$")


class InputError(Exception):
    pass


def parse_time(s, where):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise InputError(f"{where}: not a UTC time: {s!r}") from None


def reference_times(env_md):
    """({tag: created_at or None}, {tag: tag commit or None}) from the Registration table of
    docs/notes/env.md. A commit is the first `...` of its cell."""
    refs, commits, section = {}, {}, None
    for n, line in enumerate(env_md.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if section != "Registration" or not line.startswith("|") or set(line) <= set("|- "):
            continue
        if line.startswith("| Stage"):
            continue
        m = TAG_ROW.match(line)
        if not m:
            raise InputError(f"{env_md}:{n}: cannot read this row of the Registration table")
        tag, commit, value = m.group(1), m.group(2), m.group(3)
        if tag in refs:
            raise InputError(f"{env_md}:{n}: a second row for {tag}")
        refs[tag] = parse_time(value, f"{env_md}:{n}, {tag}") if value else None
        c = re.match(r"`([^`]+)`", commit)
        commits[tag] = c.group(1) if c else None
    if refs.get("prereg-v1") is None:
        raise InputError(f"{env_md}: no created_at for prereg-v1 in the Registration table")
    return refs, commits


def amendments(amendments_md):
    """(every amendment's name, the names with a Release amend-A<n>) from prereg/AMENDMENTS.md."""
    names, released, current = set(), set(), None
    for line in amendments_md.read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"^## (A\d+) ", line)
        if m:
            current = m.group(1)
            names.add(current)
        if not line.startswith("- Release:") or current is None:  # the format block comes first
            continue
        rest = line[len("- Release:"):].strip()
        m = re.search(r"\bamend-(A\d+)\b", rest)
        if m:
            if m.group(1) != current:
                raise InputError(f"{amendments_md}: entry {current} names Release amend-{m.group(1)}")
            released.add(current)
        elif not rest.startswith("none"):
            raise InputError(f"{amendments_md}: entry {current}: cannot read its Release line: {rest!r}")
    return names, released


def stage_commits(get):
    """((stage, commit), ...) for the stage commits of COMMITS that a header gives, get(field) giving the
    header's value: a string other than "" and "none"."""
    out = []
    for field, stage in COMMITS.items():
        v = get(field)
        if isinstance(v, str) and v not in ("", "none"):
            out.append((stage, v))
    return tuple(out)


def header_of(path):
    """(start, run_kind, amendment, stage commits) from the file's own header; (None, ...) for a
    header without a start time; None if the file has no header."""
    if path.suffix not in (".csv", ".tsv", ".jsonl", ".json", ".txt"):  # tensors and logs are not read
        return None
    try:
        with open(path, encoding="utf-8-sig") as f:
            first = f.readline()
            if path.suffix in (".csv", ".tsv"):  # a .tsv without "# " lines (runs.tsv) has none
                if not first.startswith("# "):
                    return None
                h = {}
                line = first
                while line.startswith("# "):
                    k, _, v = line[2:].rstrip("\n").partition(": ")
                    h[k] = v
                    line = f.readline()
                return h.get("start_time_utc"), h.get("run_kind"), h.get("amendment"), stage_commits(h.get)
            if path.suffix == ".jsonl" and first.startswith('{"header"'):
                h = json.loads(first)["header"]
                return h.get("start_time_utc"), h.get("run_kind"), h.get("amendment"), stage_commits(h.get)
            if path.suffix == ".json":
                h = json.loads(first + f.read())
                if isinstance(h, dict) and ("header_start_time_utc" in h or "start_time_utc" in h):
                    return (h.get("header_start_time_utc") or h.get("start_time_utc"),
                            h.get("header_run_kind") or h.get("run_kind"),
                            h.get("header_amendment") or h.get("amendment"),
                            stage_commits(lambda k: h.get("header_" + k) or h.get(k)))
                return None
            if path.suffix == ".txt":
                for line in [first] + f.readlines():
                    if line.startswith("time_utc: "):
                        return line[len("time_utc: "):].strip(), None, None, ()
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return None


def check(results, refs, commits, names, released):
    """Returns (number of files, list of problems)."""
    problems = []
    for tag in sorted(released):
        if refs.get(f"amend-{tag}") is None:
            problems.append(f"amend-{tag}: AMENDMENTS gives it a Release, but env.md has no created_at for it")
    files = sorted(p for p in results.rglob("*") if p.is_file())
    headers = {}
    for p in files:
        h = header_of(p)
        if h is None:
            if p.suffix in (".csv", ".jsonl"):
                problems.append(f"{p}: a results {p.suffix[1:].upper()} without a header (PROTOCOL §1.4)")
            continue
        if not h[0]:
            problems.append(f"{p}: a header without start_time_utc")
            continue
        headers[p] = (parse_time(h[0], str(p)), h[1], h[2], h[3])
    by_dir = {}
    for p, h in headers.items():
        by_dir.setdefault(p.parent, []).append(h)

    for p in files:
        rel = p.relative_to(results)
        path_kind = rel.parts[0] if len(rel.parts) > 1 else None
        if path_kind not in KINDS:
            problems.append(f"{p}: not under results/<run kind>/ ({', '.join(sorted(KINDS))})")
        if p in headers:
            own = [headers[p]]
        else:
            d = p.parent
            while d not in by_dir and d != results and results in d.parents:
                d = d.parent
            if d not in by_dir:
                problems.append(f"{p}: no start time in its directory or above")
                continue
            start = min(h[0] for h in by_dir[d])
            own = [(start, kind, amendment, named) for _, kind, amendment, named in by_dir[d]]
        for start, kind, amendment, named in own:
            for stage, commit in named:  # PROTOCOL §1.4
                if commits.get(stage) is None:
                    problems.append(f"{p}: gives a {stage} commit, and {stage} has no tag commit in the table")
                elif commit != commits[stage]:
                    problems.append(f"{p}: gives {commit} as {stage}'s commit, the table has {commits[stage]}")
            if kind is not None and kind != path_kind:
                problems.append(f"{p}: header says run kind {kind!r}, its path says {path_kind!r}")
            if start <= refs["prereg-v1"]:
                problems.append(f"{p}: starts {start:%Y-%m-%dT%H:%M:%SZ}, not after prereg-v1")
            for k in {kind, path_kind} & AFTER_FREEZE.keys():
                stage = AFTER_FREEZE[k]
                freeze = refs.get(stage)
                if freeze is None:
                    problems.append(f"{p}: a {k} run, and {stage} has no reference time")
                elif start <= freeze:
                    problems.append(f"{p}: a {k} run that starts {start:%Y-%m-%dT%H:%M:%SZ}, not after {stage}")
            for stage in sorted({s for s, _ in named} & NAMED):  # M2 §5.1, M4 §4
                ref = refs.get(stage)
                if ref is None:
                    problems.append(f"{p}: names {stage}, and {stage} has no reference time")
                elif start <= ref:
                    problems.append(f"{p}: names {stage} but starts {start:%Y-%m-%dT%H:%M:%SZ}, not after {stage}")
            if amendment and amendment != "none":
                if amendment not in names:
                    problems.append(f"{p}: names {amendment}, which AMENDMENTS does not have")
                release = refs.get(f"amend-{amendment}")
                if amendment in released and release is not None and start <= release:
                    problems.append(f"{p}: names {amendment} but starts {start:%Y-%m-%dT%H:%M:%SZ}, "
                                    f"not after amend-{amendment}")
    problems += m4_order_problems(results, commits.get("freeze-m4"), headers)
    problems += m3_order_problems(results, headers)
    problems += m9_order_problems(results, headers)
    return len(files), sorted(set(problems))


def setup_values(path):
    """{key: value} of a setup record's setup.csv (its header and its key,value table), {} if unreadable."""
    out = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                k, _, v = line[2:].partition(": ")
            else:
                k, _, v = line.partition(",")
            out[k] = v
    except (OSError, UnicodeDecodeError):
        return {}
    return out


def m3_order_problems(results, headers):
    """M3 §3 in results/m3/: the m3_before sessions, then the setup of the reset board, then the m3_after
    sessions. A record's start is the earliest header in its directory, and its last the latest; headers:
    {path: (start, ...)} of check()."""
    m3 = results / "m3"
    if not m3.is_dir():
        return []
    starts = {}  # record directory -> the start of every header under it
    for p, h in headers.items():
        if m3 in p.parents and M3_RECORD.fullmatch(p.relative_to(m3).parts[0]):
            starts.setdefault(p.relative_to(m3).parts[0], []).append(h[0])
    befores = [max(v) for k, v in starts.items() if k.endswith("_m3_before")]
    problems, setups = [], []  # setups: (start, passed on a fresh board, end or None)
    for name in sorted(k for k in starts if k.endswith("_setup")):
        start, v = min(starts[name]), setup_values(m3 / name / "setup.csv")
        if befores and start <= max(befores):
            problems.append(f"{m3 / name}: a setup record that starts {start:%Y-%m-%dT%H:%M:%SZ}, before the last "
                            f"record of the m3_before sessions (M3 §3)")
        good = v.get("result") == "ok" and v.get("fresh") == "yes" and bool(v.get("end_time_utc"))
        setups.append((start, good, parse_time(v["end_time_utc"], str(m3 / name / "setup.csv")) if good else None))
    for name in sorted(k for k in starts if k.endswith("_m3_after")):
        start = min(starts[name])
        earlier = sorted(s for s in setups if s[0] < start)
        if not earlier or not earlier[-1][1] or not earlier[-1][2] < start:
            problems.append(f"{m3 / name}: an m3_after session that starts {start:%Y-%m-%dT%H:%M:%SZ}, and the "
                            "latest setup record before it did not pass on a fresh board and end before it (M3 §3)")
    return problems


def m9_order_problems(results, headers, superseded=None, passes_superseded=None, no_model=None):
    """M9 §4, "Order overall", in results/m9/ (the module's docstring): m9_s first, then m9_acc's YOLOv8n pass, then
    its YOLOv8s pass. headers: {path: (start, ...)} of check(). superseded, passes_superseded, no_model: the names of
    the superseded sessions and passes, and whether the amendment says that there is no YOLOv8s model;
    tools/stream_session.py's unless a test gives others."""
    m9 = results / "m9"
    if not m9.is_dir():
        return []
    if None in (superseded, passes_superseded, no_model):
        import stream_session as ss  # here: it imports tools/m4_order.py, as this module does

        superseded = ss.M9_SUPERSEDED if superseded is None else superseded
        passes_superseded = ss.M9_PASS_SUPERSEDED if passes_superseded is None else passes_superseded
        no_model = (ss.M9_NO_MODEL is not None) if no_model is None else no_model
    times = {}  # record directory -> the start of every header under it
    for p, h in headers.items():
        if m9 in p.parents:
            times.setdefault(p.relative_to(m9).parts[0], []).append(h[0])
    sessions = {}  # session -> the latest of its records' starts and its runs' ends
    for name, starts in times.items():
        if not M9_SESSION.fullmatch(name) or name in superseded:
            continue
        last = max(starts)
        try:
            with open(m9 / name / "runs.tsv", encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    if r.get("end_utc"):
                        last = max(last, parse_time(r["end_utc"], str(m9 / name / "runs.tsv")))
        except OSError:
            pass
        sessions[name] = last
    passes = []  # (name, model, start, end)
    for name in sorted(times):
        m = M9_PASS.fullmatch(name)
        d = m9 / name
        if not m or name in passes_superseded or not ((d / "pass_started.csv").exists() or (d / "pass.csv").exists()):
            continue  # not a pass's record, superseded, or of a run that did not start
        start, end = min(times[name]), max(times[name])
        kv = m4_order.key_values(d / "pass.csv") if (d / "pass.csv").exists() else None
        try:
            end = max(end, parse_time(kv[0]["start_time_utc"], str(d)) + timedelta(seconds=float(kv[1]["seconds"])))
        except (TypeError, KeyError, ValueError, InputError):
            pass
        passes.append((name, m.group(1), start, end))
    problems = []
    for name, model, start, _ in passes:
        for session, last in sorted(sessions.items()):
            if start <= last:
                problems.append(f"{m9 / name}: a pass of m9_acc that starts {start:%Y-%m-%dT%H:%M:%SZ}, not after the "
                                f"last record of the m9_s session {session}, {last:%Y-%m-%dT%H:%M:%SZ} (M9 §4: m9_s "
                                "first)")
        if not sessions and not no_model:
            problems.append(f"{m9 / name}: a pass of m9_acc, and no session of m9_s is before it (M9 §4: m9_s first; "
                            "the amendment does not say that there is no YOLOv8s model)")
        if model == "yolov8s":
            for other, other_model, _, other_end in passes:
                if other_model == "yolov8n" and start <= other_end:
                    problems.append(f"{m9 / name}: a YOLOv8s pass that starts {start:%Y-%m-%dT%H:%M:%SZ}, not after the "
                                    f"YOLOv8n pass {other} had ended, {other_end:%Y-%m-%dT%H:%M:%SZ} (M9 §4)")
    return problems


def m4_order_problems(results, freeze_m4, headers):
    """M4 §8 step 5 in results/m4/: the four accuracy passes, then the calib_npu session, then the
    pipeline sessions. A session's start is the earliest header in its directory, and its records'
    starts all of theirs; headers: {path: (start, ...)} of check()."""
    m4 = results / "m4"
    if freeze_m4 is None or not m4.is_dir():
        return []
    starts = {}  # session directory -> the start of every header under it
    for p, h in headers.items():
        if m4 in p.parents and M4_SESSION.fullmatch(p.relative_to(m4).parts[0]):
            starts.setdefault(p.relative_to(m4).parts[0], []).append(h[0])
    attempts = m4_order.pass_attempts(m4, freeze_m4)
    problems = []
    for name, times in sorted(starts.items()):
        start, d = min(times), m4 / name
        kind = "calib_npu" if name.endswith("_m4_calib") else "pipeline"
        done, missing = m4_order.passes_status(attempts, before=start)
        if missing:
            problems.append(f"{d}: an M4 {kind} session that starts {start:%Y-%m-%dT%H:%M:%SZ} before the accuracy "
                            f"passes are done (M4 §8 step 5): {'; '.join(missing)}")
        elif done >= start:
            problems.append(f"{d}: an M4 {kind} session that starts {start:%Y-%m-%dT%H:%M:%SZ}, before the accuracy "
                            f"passes ended at {done:%Y-%m-%dT%H:%M:%SZ} (M4 §8 step 5)")
        if kind == "pipeline":
            calib = Path(m4_order.keyed(d / "saturation.txt").get("calib_npu_session", "")).name
            if calib in starts and start <= max(starts[calib]):
                problems.append(f"{d}: an M4 pipeline session that starts {start:%Y-%m-%dT%H:%M:%SZ}, before the "
                                f"last record of its calib_npu session {calib} (M4 §8 step 5)")
    return problems


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--results", type=Path, default=root / "results")
    ap.add_argument("--env-md", type=Path, default=root / "docs" / "notes" / "env.md")
    ap.add_argument("--amendments", type=Path, default=root / "prereg" / "AMENDMENTS.md")
    args = ap.parse_args(argv)
    try:
        refs, commits = reference_times(args.env_md)
        names, released = amendments(args.amendments)
        if not args.results.is_dir():
            raise InputError(f"{args.results} is not a directory")
        n, problems = check(args.results, refs, commits, names, released)
    except (InputError, OSError) as e:
        print(f"check_prereg_order: {e}", file=sys.stderr)
        return 2
    for tag, t in refs.items():
        print(f"{tag}: {t:%Y-%m-%dT%H:%M:%SZ}" if t else f"{tag}: no reference time yet")
    for p in problems:
        print(f"FAIL {p}")
    print(f"{n} files, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
