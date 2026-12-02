#!/usr/bin/env python3
"""Measurement sessions that read the RTSP stream server (PROTOCOL §3), run on the board.

Subcommands:
  limit        the decode-only limit L (§6.1): --variant none runs, searched from 8 channels up to
               the cap of 32 and confirmed with the procedure of §10, "passes" in place of "sustains"
  loop-check   the loop check of §3: for each video of the assignment, a 1-channel --variant none run
               with at least two of its loop points in the window, which passes with zero decoder drops
  thermal      the thermal check of §12: B at the largest auxiliary count (5, A7) and at the largest
               main count (L), 140 s each. It passes when no clock sample falls below its fixed value
               and every temperature stays below its zone's trip_point_0_temp.
  sweep        a sweep of §12 (M1-6), run kind comparison or reference, with the method of
               docs/notes/comparison.md: main (B and C at the main set), aux (B and C at the
               auxiliary set) or reference (A at the A set). Channel counts in the order of §9.1's
               seeded shuffle; per count, 3 repetitions, B->C, C->B, B->C. A sweep spans as many
               sessions as it needs: each session reads the earlier sessions' runs.tsv of its sweep,
               first redoes the repetitions they left incomplete (§9.1, §9.3), then goes on.
  sweep 4k     the exploratory 4K design of AMENDMENTS A11 (M1.1): B and C at 1, 2, 4 and 8 channels of
               the 4K set, run kind m1.1, after every sweep of §12 and after the 4K loop check
               (loop-check --set 4k). The session checks the 4K videos' SHA-256 against A11.
  sweep k4, a55, bdirect_main, bdirect_aux
               the optional M1.1 designs of §13 with AMENDMENTS A12, run kind m1.1, after the 4K sweep,
               each with its controls rerun in the same session: B with K = 4 (Bk4) against B at 8
               channels; B and C on the A55 cores at 8 channels, one repetition; B-direct (Bd) against B
               and C at 8 channels main and at 5 channels aux, once tools/bdirect_check has passed.
               With three arms the order rotates.
  sweep m2_main, m2_aux
               M2's comparison of prereg/M2.md §5.2, run kind m2, after the M1.1 designs: C against Cp
               (C with the NEON post-processing, --post neon) at 8 channels main with the staggered
               sampler (--stagger on, both arms), then at 5 channels aux. Each run passes freeze-m2's
               commit from docs/notes/env.md. A session starts only once freeze-m2 has its row there and
               M2 §4's equivalence check, in results/check/<UTC>_m2_equivalence, has passed with the
               SHA-256 of this build's post-processing objects.
  m2-check     the check runs of prereg/M2.md §7 step 3, run kind check, before freeze-m2: one run of each
               arm, C then Cp, at 8 channels main with the staggered sampler, once M2 §4's equivalence
               check has passed with this build's post-processing objects. Its runs pass no freeze-m2
               commit (bench_main's default, none).
  sweep m4_main, m4_aux
               M4's pipeline comparison of prereg/M4.md §3.2, run kind m4, after M2's sweeps: C8 (YOLOv8n with
               Cp's post-processing, --post neon) against C10 (YOLOv10n with yolov10_post, --post v10), both
               variant C, at 8 channels main with the staggered sampler (--stagger on, both arms), then at 5
               channels aux. Each run passes freeze-m4's commit from docs/notes/env.md. A session starts only
               once freeze-m4 has its row there, M2 §4's equivalence check has passed with this build's two
               objects of A13 (M4 §8 step 3), the four accuracy passes are done and a passed wiring check
               covers this build's post-processing objects (m4_gates_problem, M4 §8 steps 3 and 5), and M4's
               calib_npu session (tools/m4_calib.sh, in results/m4/<UTC>_m4_calib) decides
               (m4_calib_choice). That session gives each arm's saturation label at the sweep's point (M4
               §3.2). Every M4 pipeline session writes the session it took to saturation.txt, and none starts
               with another one than the earlier ones took.
  m4-check     the arms check of prereg/M4.md §8 step 3, run kind check: one run of each arm, C8 then C10,
               at 8 channels main with the staggered sampler, once M2 §4's equivalence check has passed with
               this build's two objects of A13. Its runs pass freeze-m4's commit, none before freeze-m4
               (M4 §4). With --calib DIR (a tools/m4_calib.sh session), that session's labels decide rule 3;
               without it, rule 3 does not judge its runs, as for an unknown label (M4 §5).
               Both M4 commands first check the two models' SHA-256 against M4 §1, and every M4 run's header
               against its arm's model and post-processing.
  sweep m3_before, m3_after
               M3's reproduction of prereg/M3.md §1 and §3, run kind m3: M1's B and C at 8 channels main
               (H1's point, unstaggered, the defaults), 3 repetitions, B->C, C->B, B->C. m3_before runs on the
               board as it is, before its reset; m3_after on the reset board that scripts/setup_board.sh set up.
               Each run passes freeze-m3's commit from docs/notes/env.md. A session starts only once freeze-m3
               has its row there. m3_before refuses a board with a setup record in results/m3/ (<UTC>_setup);
               m3_after needs the board's latest one to have passed on a fresh board (M3 §3). Neither waits
               for the other sweeps, nor for their redos.
               The session records the board's inventory and its diff from docs/notes/inventory_m1.txt, and
               stops only if a key that M3 §4 pins differs (M3_PINNED); the other lines are recorded.
  sweep m6     M6's sweep of prereg/M6.md §4, run kind m6: the eight arms of M6 §1 (B, Bd, Rc, C, By, Cp, Cpf,
               Ct) at 8 channels main (H1's point, unstaggered), 3 repetitions in M6 §4's three orders
               (M6_ORDERS), without the arms the amendment of M6 §8 step 4 says are not run (M6_NOT_RUN). Each
               run passes freeze-m6's commit from docs/notes/env.md. A session starts only once freeze-m6 has its
               row there and the checkout's code (src, tools, tests, CMakeLists.txt) equals freeze-m6's, built
               at the checkout's commit. Like M3's sweeps it stands outside the others' order, and its
               inventory check stops only for the keys M3 §4 pins (M6 §4).
  m6-check     the check runs of prereg/M6.md §8 step 3, run kind check, before freeze-m6: one run of C with
               every option at its default at 2 channels, then one run of each arm at 8 channels main, all
               with windows of 10 s (--duration, default 10 here). tools/m6_checks.py judges them.
  sweep m7_main, m7_aux
               M7's sweeps of prereg/M7.md §1 and §4, run kind m7, each in sessions of its own: m7_main's eight arms
               (B, Bd, Rc, C, and the same with the PMU's counters, Bk, Bdk, Rck, Ck) at 8 channels main, and
               m7_aux's six (B, Bd, Rc, C, Ct, Cpt) at 5 channels aux, 3 repetitions in M7 §4's orders (M7_ORDERS),
               without the arms the amendment of M7 §8 step 4 says are not run (M7_NOT_RUN). Every arm runs with
               --snapshot on. As M6's sweep: each run passes freeze-m7's commit, a session starts only once freeze-m7
               has its row in docs/notes/env.md and the checkout's code equals it, built at the checkout's commit,
               it stands outside the others' order, and its inventory check stops only for M3 §4's keys. m7_aux
               starts once m7_main is complete (M7 §4: m7_main first). The idle period holds the idle pair of
               snapshots (build/m7_idle_snapshot, M7 §4), and the session that runs m7_aux's last run then runs the
               probe of the output bindings (tools/m7_probe.py, M7 §3). Neither decides a run's validity (M7 §4, §5).
  m7-check     the check runs of prereg/M7.md §8 step 3, run kind check, before freeze-m7, with windows of 10 s,
               in two parts (--part): counters, one run of Ck at 8 channels main, which comes first; rest, C with
               every option at its default at 2 channels, C with --snapshot on at 2 channels, Cpt at 5 channels
               aux, then one run of each arm at its point, m7_main's then m7_aux's. Its runs pass no freeze-m7
               commit. Its idle period holds the idle pair of snapshots too. tools/m7_checks.py judges them.
  sweep m8_cap, m8_lat
               M8's sweeps of prereg/M8.md §1 and §4, run kind m8, each in sessions of its own. m8_cap: B and C at
               the main condition with the pipeline on cpu0-3 (--cores a55), unstaggered, in the H3 schedule of
               PROTOCOL §10 (h3_schedule), whose stop is L_A55, the decode-only limit on cpu0-3 that limit --cores
               a55 measured (m8_l_a55; the cap of 32 if it is missing, and m8_cap is not run if it is 0). Like h3,
               it spans sessions: each replays the earlier sessions' runs and goes on; its search and confirmation
               not complete at the end of its third session that made a run, no further session of it starts (M8
               §2, §4). m8_lat: B and C with the staggered sampler (--stagger on) at 8, 16 and 32 channels on
               cpu4-7, 3 repetitions in M8 §4's written orders (M8_LAT_ORDERS); a repetition is its six runs and is
               never split across sessions. m8_lat starts once m8_cap is complete, or ended by the rule for a search
               that does not end, or is not run. As M7's sweeps: each run passes freeze-m8's commit, a session starts
               only once freeze-m8 has its row in docs/notes/env.md and the checkout's code equals it, built at the
               checkout's commit, it stands outside the others' order, and its inventory check stops only for M3
               §4's keys. No idle pair of snapshots (M8 §4).
  m8-check     the check runs of prereg/M8.md §8 step 3, run kind check, before freeze-m8, with windows of 10 s, in
               two parts (--part): arms, C with every option at its default at 2 channels, then B and C with --stagger
               on at 8 channels, the same at 32 channels, and B and C with --cores a55 at 8 channels; stagger_again,
               the two staggered runs at 8 channels once more, which M8 §5 asks for when a spread there was below
               133.3 ms. Its runs pass no freeze-m8 commit. tools/m8_checks.py judges them.
  limit --cores a55
               the decode-only limit on cpu0-3, L_A55 (M8 §8 step 2): limit's search with every run --variant none
               --cores a55, run kind calibration, M8 §4's rule 5 applied, in results/calibration/<UTC>_limit_a55,
               with the result row L_A55. A session that stops before the search completes is kept, and the next
               starts again from §10 step 1; once two have stopped so, L_A55 is missing (m8_l_a55). Once L_A55 is
               fixed, a value or missing, no further protocol session of the search starts.
  m8-marker    M8 §4's markers for a session another tool runs (tools/m8_calib.sh, P_cap,A55's): --step start
               removes an earlier session_done on the stream PC; --step end writes the session's sshd.txt from
               --since (the start of its idle period) and then, as its very last step, session_done naming the
               session (--out). Both are the session tool's own steps (Session.write_sshd, write_session_done).
  Every M8 session (the sweeps, m8-check and limit --cores a55) ends as M8 §4 says: after the server's logs and
  the environment it writes sshd.txt, the board's journal lines of its SSH server from the start of the idle
  period (sshd_command), and as its very last step the file stream-server/session_done on the stream PC, with
  the session's name and the UTC time. Before it starts the stream server, it removes an earlier one.
  sweep m9_s   M9's sweep of prereg/M9.md §1 and §4, run kind m9, in one session: B and C with the YOLOv8s model
               (--model models/yolov8s_i8.rknn) on cpu4-7, unstaggered, in two blocks, H1's point first (8 channels
               main), then the 30 fps point (n_30 channels aux), each 3 repetitions in the arm order B->C, C->B, B->C.
               n_30 = min(5, floor(0.8 x P_cap,s / 30)); without it (0, or P_cap,s missing) the 30 fps point is not
               run. P_cap,s comes from the amendment of M9 §8 step 4, which puts its session and value in M9_P_CAP_S
               (tools/m9_fixed.py, the file of the amendment's values); the session's own records must give that
               value (m9_p_cap_s), and no session starts before it is fixed, nor when the amendment says that
               there is no YOLOv8s model (M9_NO_MODEL, M9 §5). As M8's sweeps: each run passes freeze-m9's commit, a
               session starts only once freeze-m9 has its row in docs/notes/env.md and the checkout's code equals
               it, built at the checkout's commit, it stands
               outside the others' order, its inventory check stops only for M3 §4's keys, and it ends with sshd.txt
               and session_done (M9 §4). The model file must have the SHA-256 that src/core/report.h fixes
               (kYolov8sSha256). A repetition is its two runs at a point and is never split across sessions.
  m9-check     the check runs of prereg/M9.md §8 step 3, run kind check, before freeze-m9, with windows of 10 s, in
               two parts (--part): default, C with every option at its default at 2 channels (the unchanged arms'
               run, which comes first); arms, one run of B and one of C with the YOLOv8s model at 8 channels main
               (not made when M9_NO_MODEL says that there is no model). Its runs pass no freeze-m9 commit.
               tools/m9_checks.py judges them.
  h3           the H3 search and confirmation of §10 for B and C (M1-6), run kind comparison, with the
               method of docs/notes/comparison.md. Like a sweep, it spans as many sessions as it needs:
               each session replays the earlier sessions' runs through the same schedule and goes on.

Each session:
  - first records the board's software, build and model (tools/inventory.sh), and stops if they differ
    from docs/notes/inventory_m1.txt, writing inventory.diff, or if that file is not the one AMENDMENTS
    A10 fixes (an m3 session stops only for the keys M3 §4 pins, and keeps the diff);
  - fixes the clocks (tools/set_perf_mode.sh) and records the environment (tools/collect_env.sh);
  - checks the SHA-256 of the stream PC's mediamtx and ffmpeg against A10, then starts
    stream-server/publish.sh there with the M1 assignment, with its log in UTC and
    under systemd-inhibit so the PC does not sleep, and stops it at the end, keeping its logs; records
    the PC's stream-server commit, the hashes of its configuration and the clock offset to the PC;
  - idles first for the soc-thermal baseline, then puts every run behind the cooldown gate (§9.2), and
    stops if 30 minutes pass without a run (§2); a sweep or m2-check also takes the idle baseline of
    system CPU (§7.2, and from /proc/schedstat for M2 §3.2) over the idle period's last 120 s;
  - records the environment before every run (§9.1), and the server's log lines and publisher output
    with every run (§3);
  - judges every run by §9.3 rules 1 to 4 where they apply, and repeats an invalid run once.

Which rules apply:
  - limit runs: rules 1, 2 and 4 (§6.1). A run passes when every channel keeps receive drift <= 1 s and
    has no decoder drops (§6.1); an invalid x2 run counts as not passing (§10.3).
  - loop-check runs: rules 1, 2 and 4. Zero decoder drops is the check's criterion, not rule 3.
  - thermal runs: rules 2, 3 (both runs are at unsaturated conditions when L <= 31) and 4. Rule 1 is
    the check's own criterion, so it does not make a thermal run invalid.
  - sweep runs: rules 1, 2 and 4, and rule 3 at unsaturated conditions (§6.2 with L = 32, A9): every
    count but 32 at the main condition, every auxiliary and every A count.
  - m2-check runs: rules 1, 2, 3 and 4 (8 channels main is unsaturated, M2 §5.2).
  - m3 sweep runs: rules 1, 2, 3 and 4 (8 channels main is unsaturated, §6.2 with A7).
  - m6 sweep and m6-check runs: rules 1, 2, 3 and 4, and for arm Cpf M6 §4's rule 5: at the window's start
    (env.json) and at its end (threads.csv), every pipeline thread is allowed cpu0-7 and the metrics thread
    cpu0 only. A run whose env.json does not name its arm stops the session, as for M4.
  - m8 sweep, m8-check and limit --cores a55 runs (M8 §4, §8 step 3): m8_cap's, rules 1, 2 and 4, as h3's;
    m8_lat's and m8-check's default and staggered runs, rules 1 to 4, rule 3 where §6.2 says the point is
    unsaturated (8 and 16 channels, not 32); m8-check's runs on cpu0-3 and limit --cores a55's, rules 1, 2 and 4.
    Every run on cpu0-3 (m8_cap, m8-check's A55 runs, limit --cores a55) also has M8 §4's rule 5: at the window's
    start (env.json) and at its end (threads.csv), no pipeline thread is allowed a CPU other than cpu0-3, and the
    metrics thread none other than cpu4. A run whose header or env.json does not show its options (the cores, the
    stagger, the variant and the run kind) stops the session, as for M6 and M7.
  - m9 sweep and m9-check runs (M9 §4, §8 step 3): m9_s's, rules 1, 2 and 4, and rule 3 only at a point that is
    unsaturated for YOLOv8s (channels x inference fps <= 0.8 x P_cap,s, M9 §1); with P_cap,s missing no point has
    rule 3. m9-check's default run, rules 1 to 4; its runs with YOLOv8s, rules 1, 2 and 4. A run whose header or
    env.json does not show its arm's options, its model's SHA-256 and the run kind stops the session.
  - m7 sweep and m7-check runs: rules 1, 2, 3 and 4, and for the counted arms (Bk, Bdk, Rck, Ck) M7 §4's rule 5:
    every pipeline thread of threads.csv has a group of counters in counters.csv that opened and was read, and
    every group that opened ran as long as it was enabled. A run whose env.json does not name its arm stops the
    session, as for M6. Snapshots never decide validity (M7 §4): the snapshots column of runs.tsv says whether a
    run's two are there and complete, or why its snapshot values are missing.
  - m4 sweep and m4-check runs: rules 1, 2 and 4, and rule 3 only for an arm whose label at the point is
    unsaturated (M4 §3.2). A saturated or unknown label leaves rule 3 out, and the runs are still made. A run
    whose header is not its arm's, or that bench_main refuses before it makes the run's directory, stops the
    session: the setup is wrong, and a repeat would fail the same way.
  - h3 runs: rules 1, 2 and 4 (§10). A run sustains as HYPOTHESES H3 defines it; an invalid x2 run
    counts as not sustained.
External failures (§9.3, last paragraph): an input that ends early, a server that is down before or
after a run, or a log that cannot be read make the run invalid with the reason given; a log that cannot
be read, a server that is
down, or a PC clock more than 5 ms behind or 100 ms ahead of the board's, stops the session. SIGTERM
or SIGHUP (the operator) stops the session too. In limit, loop-check, thermal and m2-check sessions a run
it cuts short is recorded with that reason and is neither repeated nor counted; a stopped limit search is kept
and flagged, and the search is run again from §10 step 1 in a new session. In sweep and h3 sessions,
a run cut short by the operator, by an external failure or by the session's death (a reboot) is an
invalid attempt (§9.3), and the next session goes on as docs/notes/comparison.md says.

Sweep and h3 sessions follow the order main, aux, h3, reference: a session starts only when the
earlier ones are complete and its own is not. Each attempt is written to started.tsv before it runs,
just before its bench starts, so that one the session's death cuts short is still known to the next
session. While a sweep or h3 has a repetition to redo, no other session starts, smoke tests included.

Rule 4 reads the server's log, whose lines have one-second resolution. An event counts when its second
lies in [warm-up start, window end], both rounded down to the second. In the window end's own second
the board's disconnect lines are exempt, since the bench disconnects right after the window; the
publishers stop at least 1 s later (runOnDemandCloseAfter). Events: an ERR line; a closed connection or
session of the board; a publisher that stops or exits; a publisher start after the first one of its
channel in this run; a session of another host that closes. WAR lines and publisher output (ffmpeg)
are recorded as warnings.

Usage, on the board as root from the repository (bench_main built by tools/deploy_board.sh), detached
from the login session (setsid nohup):
  COOLING=<text> AMBIENT_C=<°C> python3 tools/stream_session.py limit [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py loop-check [--set 4k] [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py thermal --limit L [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py sweep {main,aux,reference,4k,k4,a55,bdirect_main,
                                                                   bdirect_aux,m2_main,m2_aux,m4_main,m4_aux,
                                                                   m3_before,m3_after}
  (scripts/reproduce_m1.sh runs the m3 sweeps)
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m2-check [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m4-check [--calib DIR] [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py sweep m6
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m6-check [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py sweep {m7_main,m7_aux}
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m7-check --part {counters,rest} [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py sweep {m8_cap,m8_lat}
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m8-check --part {arms,stagger_again} [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py limit --cores a55
  python3 tools/stream_session.py m8-marker --step {start,end} --out DIR [--since UTC]   (tools/m8_calib.sh)
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py sweep m9_s
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py m9-check --part {default,arms} [--out DIR]
  COOLING=... AMBIENT_C=... python3 tools/stream_session.py h3
Options for smoke tests only (recorded, and flagged in the result): --idle-s, --warmup, --duration,
--gate-s, for limit, h3 and sweep m8_cap --start and --cap (m8_cap's stop), for sweep --counts, and for an m4
sweep --calib DIR, the
tools/m4_calib.sh session whose labels it takes (without it, a smoke test takes the protocol's session if
there is one, and otherwise the label unknown). A sweep or h3 session with any of
them is a smoke test: its runs are of kind check, it goes to results/check/<UTC>_<sweep or h3>_smoke, and
it neither reads nor counts toward the protocol sessions.
Writes <out>/runs.tsv, one directory per run with the server's log lines, server/ (the whole server
log), result.csv; prints progress. Exit code 0 when the session completed (whatever it found), 1 when
it stopped early, 2 for bad arguments.
"""
import argparse
import csv
import datetime as dt
import difflib
import hashlib
import json
import math
import os
import random
import re
import select
import signal
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m4_order  # noqa: E402  (M4 §8 steps 3 and 5: the accuracy passes and the wiring check)
import m9_fixed  # noqa: E402  (the values the amendment of M9 §8 step 4 fixes, and nothing else)

SERVER, BOARD_IP, RTSP_PORT = "10.88.0.1", "10.88.0.2", 8554
SSH = ["ssh", "-i", "/home/pi/.ssh/bench_stream", "-o", "UserKnownHostsFile=/home/pi/.ssh/known_hosts",
       "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", f"eunkyo@{SERVER}"]
PC_REPO = "rk3588s-zero-copy"  # relative to the PC user's home
VIDEO_SETS = {  # assignment, the PC's video directory, the board's manifest, the videos' SHA-256 to check
    "m1": ("stream-server/assignment_m1.txt", "media/bench", "/home/pi/media/bench/manifest.tsv", None),  # A9
    "4k": ("stream-server/assignment_4k.txt", "media/bench4k", "/home/pi/media/bench4k/manifest.tsv", {  # A11
        "pexels_36330861.mp4": "dc02ec11ee5774588b90233e5e364bac37f2b4e8e0be771fd023e06539a59a8e",
        "pexels_29130409.mp4": "0cd2060610d94766a27bc109d646348801b4abb75276537dc4557631bc08e7e8",
        "pixabay_180386.mp4": "f886a60d179264fa6683188fd1a5b6ac2178d311a10c05f7380a246ad88d6a2b"}),
}
ASSIGNMENT, PC_VIDEOS, MANIFEST, VIDEO_SHA256 = VIDEO_SETS["m1"]  # main() selects the set of the session
INVENTORY = "docs/notes/inventory_m1.txt"  # the board's software, build and model that freeze-m1 freezes (A10)
INVENTORY_SHA256 = "f6e5a78a15e5fecbae5ab5c132d866dcddd8eaec9562c48d6413d83f97f934dd"  # of INVENTORY as A10 fixes it
PC_BINARIES = {  # the stream PC's, as A10 fixes them: name -> SHA-256
    "mediamtx": "0ffb7f18210d08ee38cb16668c4f3a2c96622e69d401119c0026d078a2b89523",
    "ffmpeg": "e7e7fb30477f717e6f55f9180a70386c62677ef8a4d4d1a5d948f4098aa3eb99",
}
LIMIT_START, LIMIT_CAP = 8, 32  # §6.1
MAIN_SET = (1, 2, 4, 8, 12, 16)  # §6.1
P_CAP_BUDGET = Fraction(4661, 30)  # 0.8 × P_cap, inferences per second (A7)
AUX_MAX = 5  # the largest auxiliary channel count (A7)
FPS = {"main": 5, "aux": 30}
PROTOCOL = {"idle_s": 600, "warmup": 20, "duration": 120, "gate_s": 60, "start": LIMIT_START, "cap": LIMIT_CAP}
DOMAINS = ["policy0_khz", "policy4_khz", "policy6_khz", "dmc_hz", "npu_hz"]
GATE_MC, SESSION_END_S = 3000, 30 * 60 - 60  # a minute's margin for collect_env and setup
MAX_PC_AHEAD_S, MAX_PC_BEHIND_S = 0.1, 0.005
PREREG_V1_COMMIT = "87fe874b4f196dafd48f6a175b2d7604625aedba"  # docs/notes/env.md
FREEZE_M1_COMMIT = "2eec964d27545e081a44bc5ead01bbfcd2905a54"  # docs/notes/env.md; every run carries it
PREREG_M2_COMMIT = "5d9d6d04e50f17d52980dc5b958c7071d7107176"  # docs/notes/env.md; M2's headers carry it (M2 §5.1)
PREREG_M4_COMMIT = "8638685d9ef806a85e5042d7cc10febdd5ae93a9"  # docs/notes/env.md; M4's headers carry it (M4 §4)
PREREG_M6_COMMIT = "5a17d375d9aab77a302ec2295df886ee1257f3fd"  # docs/notes/env.md; M6's headers carry it (M6 §8)
PREREG_M7_COMMIT = "c40d1a05eadb5b9bb5ed93c592e3d339ca1aa2fb"  # docs/notes/env.md; M7's headers carry it (M7 §8)
PREREG_M8_COMMIT = "c1d82c3405ebf4cf3dc59d2e729729035ec920d1"  # docs/notes/env.md; M8's headers carry it (M8 §8)
PREREG_M9_COMMIT = "8c8adc4afcdcaaddf5eb0e8ca14fc7820da56f4d"  # docs/notes/env.md; M9's headers carry it (M9 §8)
ENV_MD = "docs/notes/env.md"  # its Registration table gives the freeze commits of M2, M4, M3, M6, M7 and M8
M3_SETUP = "setup"  # results/m3/<UTC>_setup: a record of scripts/setup_board.sh (prereg/M3.md §3)
M3_PINNED = (  # prereg/M3.md §4: the inventory keys (tools/inventory.sh) that must equal inventory_m1.txt's
    # the image's kernel, drivers and boot firmware
    "kernel", "boot_firmware", "rknpu_driver", "rga_driver",
    # ffmpeg-rockchip's commit, configuration and h264_rkmpp's defaults (h264_rkmpp_default_*)
    "ffmpeg", "ffmpeg_configuration", "h264_rkmpp_default_",
    # the NPU runtime, librga and the RKNN headers (rknn_header *)
    "librknnrt", "librga", "rknn_header ",
    # the build's type, flags, include paths and defines
    "cmake_build_type", "core_cxx_flags", "core_cxx_includes", "bench_main_cxx_flags", "bench_main_cxx_includes",
    "core_cxx_defines",
    # the model, and the files of the NPU runtime, librga and MPP
    "model", "lib /usr/lib/librknnrt.so", "lib /usr/lib/aarch64-linux-gnu/librga.so.2.1.0",
    "lib /usr/lib/aarch64-linux-gnu/librockchip_mpp.so.0")
POST_OBJECTS = {  # M2 §4: the post-processing objects of libcore, by their key in m2_equivalence.csv
    "sha256_yolov8_post_o": "build/CMakeFiles/core.dir/src/core/yolov8_post.cpp.o",
    "sha256_yolov8_post_neon_o": "build/CMakeFiles/core.dir/src/core/yolov8_post_neon.cpp.o",
}
M4_POST_OBJECTS = {  # M4 §8 step 3: also yolov10_post and the shared function (kPostObjects of src/core/report.h)
    **POST_OBJECTS,
    "sha256_yolov10_post_o": "build/CMakeFiles/core.dir/src/core/yolov10_post.cpp.o",
    "sha256_pipeline_post_o": "build/CMakeFiles/core.dir/src/core/pipeline_post.cpp.o",
}
M4_MODELS = {  # M4 §1: arm -> (model, its SHA-256, its name in tools/m4_calib_summary.py)
    "C8": ("models/yolov8n_i8.rknn", "04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee", "yolov8n"),
    "C10": ("models/yolov10n_i8.rknn", "6a6442e1addbd1f08dbdb0772aeea1a992233b4f1db3bd451d20823522246f81", "yolov10n"),
}
M4_CALIB = "m4_calib"  # results/m4/<UTC>_m4_calib: a session of tools/m4_calib.sh (M4 §3.1)
M4_CALIB_SETTINGS = {"run_kind": "m4", "warmup_s": "20", "duration_s": "120"}  # its session.txt (M4 §3.1)
LABELS = ("unsaturated", "saturated", "unknown")  # M4 §3.2 and §5, as tools/m4_calib_summary.py writes them
LIMIT = 32  # L (A9)
SEED, REPETITIONS = 20261030, 3  # §9.1, §8
M6_ARMS = ("B", "Bd", "Rc", "C", "By", "Cp", "Cpf", "Ct")  # prereg/M6.md §1, in the first repetition's order
M6_ORDERS = {1: M6_ARMS, 2: M6_ARMS[::-1], 3: ("By", "B", "Rc", "C", "Bd", "Cpf", "Cp", "Ct")}  # M6 §4
# M6 §4, §5: the arms that are not run, as the amendment of M6 §8 step 4 says (By, if it does not pass A5's
# criteria; an arm whose check failed). They are left out, and the order of the others stands.
M6_NOT_RUN = ()
M6_NOT_RUN_WHY = {}  # arm -> why it is not run, in one sentence that names the check's record; the report gives it
# M6 §5, §9: after a defect an amendment fixes, the sweep is rerun whole. The amendment names the sessions it
# supersedes here (results/m6/<name>). They stay where they are and are reported, and neither the session tool
# nor the report counts their runs.
M6_SUPERSEDED = ()
# The stage in docs/notes/env.md whose commit an m6 session's code must equal: freeze-m6, and for a sweep rerun
# under an amendment that changes the code, that amendment's Release (amend-A<n>), which the amendment puts here.
M6_CODE_TAG = "freeze-m6"
M6_CODE_PATHS = ("src", "tools", "tests", "CMakeLists.txt")  # M6 §9: what an m6 run's code is
# prereg/M7.md §1: each sweep's arms. Bk, Bdk, Rck and Ck are B, Bd, Rc and C with the PMU's counters on every
# pipeline thread; Ct is C with every rknn_run timed, Cpt Ct with the package's post-processing. Every arm of M7
# runs with the snapshots (SWEEP_OPTIONS).
M7_COUNTED = ("Bk", "Bdk", "Rck", "Ck")
M7_ORDERS = {  # M7 §4: {sweep: {repetition: arms in run order}}; the second is the first reversed
    "m7_main": {1: ("B", "Bd", "Rc", "C", "Bk", "Bdk", "Rck", "Ck"),
                2: ("Ck", "Rck", "Bdk", "Bk", "C", "Rc", "Bd", "B"),
                3: ("Bdk", "Bd", "C", "Ck", "Rc", "Rck", "B", "Bk")},
    "m7_aux": {1: ("B", "Bd", "Rc", "C", "Ct", "Cpt"), 2: ("Cpt", "Ct", "C", "Rc", "Bd", "B"),
               3: ("Rc", "C", "B", "Bd", "Cpt", "Ct")},
}
M7_POINTS = {"m7_main": (8, "main"), "m7_aux": (5, "aux")}  # M7 §1: each sweep's channels and condition
# M7 §5: the arms that are not run, as the amendment of M7 §8 step 4 says (Bk, Bdk, Rck and Ck if the counters' check
# fails; Cpt if its check fails). They are left out of the sweeps and of m7-check's runs of the arms, and the order of
# the others stands.
M7_NOT_RUN = ("Bk", "Bdk", "Rck", "Ck")
# arm -> why it is not run, in one sentence that names the check's record; the report gives it
M7_NOT_RUN_WHY = dict.fromkeys(M7_NOT_RUN, (
    "the counters' check failed in its second part (results/check/20261127T003302Z_m7_check_counters): the NPU "
    "workers' cycles divided by 2208 MHz were 0.6396 s against a run time of 0.6778 s, 5.6% apart and not within "
    "5% (M7 §5, §8 step 3)"))
# M7 §5, §9: after a defect an amendment fixes, the sweep it affects is rerun whole (both, for a defect in what both
# use). The amendment names the sessions it supersedes here (results/m7/<name>). They stay where they are and are
# reported, and neither the session tool nor the report counts their runs.
M7_SUPERSEDED = ()
# The stage in docs/notes/env.md whose commit an m7 session's code must equal, as M6_CODE_TAG: freeze-m7, or the
# Release of an amendment that changes the code (amend-A<n>), which the amendment puts here.
M7_CODE_TAG = "freeze-m7"
M7_CODE_PATHS = ("src", "tools", "tests", "CMakeLists.txt")  # M7 §9: what an m7 run's code is
M7_CHECK_DURATION = 10  # M7 §8 step 3: windows of 10 s
M7_CHECK_PARTS = ("counters", "rest")  # M7 §8 step 3: the counters' check comes first, the 10 s runs of the arms last
M7_IDLE_SNAPSHOT = "build/m7_idle_snapshot"  # M7 §4: the idle pair, built from the source of --snapshot on (M7 §1)
IDLE_SNAPSHOT_SPAN_S = 121  # M7 §4: 121 s apart, the span of a run's snapshots (M7 §1)
IDLE_SNAPSHOT_MARGIN_S = 30  # for the tool's start, its two reads and its files, before the idle baseline begins
M7_PROBE = "tools/m7_probe.py"  # M7 §3: the probe of the output bindings
M7_PROBE_TIMEOUT_S = 3600
# prereg/M8.md §1: two sweeps of B and C, each in sessions of its own. m8_cap runs PROTOCOL §10's search and
# confirmation (h3_schedule, with these phases) with the pipeline on cpu0-3; m8_lat runs the staggered sampler at three
# points on cpu4-7, in §4's written orders.
M8_ARMS = ("B", "C")
M8_CAP_PHASES = ("m8_cap_search", "m8_cap_confirm")  # h3_schedule's search and confirmation, for m8_cap
M8_LAT_POINTS = (8, 16, 32)  # M8 §1: channels, at the main condition
M8_LAT_ORDERS = {  # M8 §4: {repetition: (arm, channels) in run order}; the table governs
    1: (("B", 8), ("C", 8), ("C", 16), ("B", 16), ("B", 32), ("C", 32)),
    2: (("C", 32), ("B", 32), ("B", 16), ("C", 16), ("C", 8), ("B", 8)),
    3: (("B", 32), ("C", 32), ("C", 16), ("B", 16), ("B", 8), ("C", 8)),
}
# M8 §5, §9: after a defect an amendment fixes, the sweep it affects is rerun whole (both, for a defect in what both
# use). The amendment names the sessions it supersedes here (results/m8/<name>, or results/calibration/<name> for a
# session of the decode-only search redone before freeze-m8, §9). They stay where they are and are reported, and
# neither the session tool nor the report counts their runs.
M8_SUPERSEDED = ()
# The stage in docs/notes/env.md whose commit an m8 session's code must equal, as M7_CODE_TAG: freeze-m8, or the
# Release of an amendment that changes the code (amend-A<n>), which the amendment puts here.
M8_CODE_TAG = "freeze-m8"
M8_CODE_PATHS = ("src", "tools", "tests", "CMakeLists.txt")  # M8 §9: what an m8 run's code is
M8_CAP_SESSIONS = 3  # M8 §2, §4: m8_cap's search not complete at the end of its third session that made a run ends
M8_CHECK_DURATION = 10  # M8 §8 step 3: windows of 10 s
M8_CHECK_PARTS = ("arms", "stagger_again")  # M8 §8 step 3, and §5: the staggered runs at 8 channels once more
LIMIT_A55 = "limit_a55"  # results/calibration/<UTC>_limit_a55: the decode-only search on cpu0-3 (M8 §8 step 2)
LIMIT_A55_PHASES = {"search": "a55_search", "confirm": "a55_confirm"}  # limit_search's phases, with --cores a55
# The phases of M8's runs: m8_cap's two, m8_lat, and m8-check's default run (C with every option at its default),
# staggered runs on cpu4-7 and runs on cpu0-3 (M8 §8 step 3).
M8_PHASES = M8_CAP_PHASES + ("m8_lat", "m8_default", "m8_check_lat", "m8_check_cap")
A55_PHASES = M8_CAP_PHASES + tuple(LIMIT_A55_PHASES.values()) + ("m8_check_cap",)  # on cpu0-3: M8 §4's rule 5
STAGGERED_PHASES = ("m8_lat", "m8_check_lat")  # with --stagger on (M8 §1)
SESSION_DONE = "session_done"  # M8 §4: on the stream PC, next to stream-server/mediamtx.pid
# prereg/M9.md §1 and §4: one sweep of B and C with the YOLOv8s model, in two blocks, H1's point first.
M9_ARMS = ("B", "C")
M9_MODEL = "models/yolov8s_i8.rknn"  # M9 §1: the arms' --model
M9_MODEL_NAME = "kYolov8sSha256"  # src/core/report.h: the constant that fixes the model's SHA-256 (m9_model_sha256)
M9_H1_POINT = (8, "main")  # M9 §1: H1's point
M9_AUX_MAX = 5  # M9 §1: n_30 is at most 5, M1's and M7's auxiliary point
M9_ORDER = {1: ("B", "C"), 2: ("C", "B"), 3: ("B", "C")}  # M9 §4: B->C, C->B, B->C in each block (PROTOCOL §9.1)
# The values the amendment of M9 §8 step 4 fixes are tools/m9_fixed.py's, which holds nothing else; every tool reads
# them here, under the same names. That file says what each is.
M9_FIXED_FILE = "tools/m9_fixed.py"
M9_P_CAP_S = m9_fixed.M9_P_CAP_S  # (P_cap,s's session, its value or "missing"); None before it is fixed (m9_p_cap_s)
M9_NO_INJECTION = m9_fixed.M9_NO_INJECTION  # M9 §5: True when m9_acc is not run for want of a heap C can read
M9_NO_MODEL = m9_fixed.M9_NO_MODEL  # M9 §5: why there is no YOLOv8s model, or None when there is one
M9_MANIFEST_SHA256 = m9_fixed.M9_MANIFEST_SHA256  # what a pass of m9_acc must show in its header (m9_fixed_values)
M9_FRAME_HEAP = m9_fixed.M9_FRAME_HEAP
M9_FRAME_DESCRIPTOR = m9_fixed.M9_FRAME_DESCRIPTOR
M9_C_TWICE = m9_fixed.M9_C_TWICE
M9_DUMP_SHA256 = m9_fixed.M9_DUMP_SHA256
M9_MODELS = ("yolov8n", "yolov8s")  # M9 §1: m9_acc's passes, in their order
M9_PASS_NAME = r"m9_pass_(yolov8n|yolov8s)"  # results/m9/<UTC>_m9_pass_<model>: a pass's record
M9_PASS_STARTED = "pass_started.csv"  # tools/m9_accuracy.cpp writes it just before a pass's first image (M9 §4)
P_CAP_S = "p_cap_s"  # results/calibration/<UTC>_p_cap_s: the session of tools/m9_calib.sh (M9 §8 step 3)
P_CAP_S_SETTINGS = {"run_kind": "calibration", "idle_s": "600", "warmup_s": "20", "duration_s": "120"}  # its session.txt
# M9 §5, §9: after a defect an amendment fixes, m9_s is rerun whole. The amendment names the sessions it
# supersedes here (results/m9/<name>). They stay where they are and are reported, and neither the session tool nor
# the report counts their runs.
M9_SUPERSEDED = ()
# The same for the accuracy passes (M9 §4, §5, §9): the records (results/m9/<UTC>_m9_pass_<model>) that an amendment
# supersedes after a defect, among them an invalid pass whose cause was a departure of the tool from §1 or §4, which
# does not count toward ×2. They stay where they are and are reported in a section of their own; no pass named here
# counts as the valid pass or as an invalid one.
M9_PASS_SUPERSEDED = ()
# The stage in docs/notes/env.md whose commit an m9 session's code must equal, as M8_CODE_TAG: freeze-m9, or the
# Release of an amendment that changes the code (amend-A<n>), which the amendment puts here.
M9_CODE_TAG = "freeze-m9"
M9_CODE_PATHS = ("src", "tools", "tests", "CMakeLists.txt")  # M9 §9: what an m9 run's code is
M9_CHECK_DURATION = 10  # M9 §8 step 3: windows of 10 s
M9_CHECK_PARTS = ("default", "arms")  # M9 §8 step 3: the unchanged arms' default run first, then the arms with YOLOv8s
# The phases of M9's runs: its sweep, and m9-check's default run (C with every option at its default, YOLOv8n) and
# runs of the arms with YOLOv8s.
M9_PHASES = ("m9_s", "m9_default", "m9_check")
M9_MODEL_PHASES = ("m9_s", "m9_check")  # with --model models/yolov8s_i8.rknn (M9 §1)
YOLOV8N_SHA256 = "04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee"  # M1's model (M4 §1)
SNAPSHOT_COLUMNS = {  # core/snapshot.h: the snapshots' tables and their columns
    "snapshot_own.csv": "snapshot,tid,comm,run_ns,wait_ns,timeslices,voluntary_cs,involuntary_cs",
    "snapshot_tasks.csv": "snapshot,pid,tid,kernel,comm,run_ns"}
SNAPSHOT_FILES = ("snapshot_meta.csv", *SNAPSHOT_COLUMNS) + tuple(  # core/snapshot.h: every file of the two snapshots
    f"snapshot{k}_{name}.txt" for k in (1, 2) for name in ("schedstat", "stat", "interrupts", "softirqs"))
SWEEPS = {  # §12 with §6.3 and A9: counts, condition, variants, run kind, results/<kind>/<UTC>_<sweep>
    "main": ((1, 2, 4, 8, 12, 16, 32), "main", ("B", "C"), "comparison"),
    "aux": ((1, 2, 3, 4, 5), "aux", ("B", "C"), "comparison"),
    "reference": ((1, 2), "main", ("A",), "reference"),
    "4k": ((1, 2, 4, 8), "main", ("B", "C"), "m1.1"),  # A11, with the 4K video set
    # AMENDMENTS A12: §13's optional designs, each with its controls; the arms are named in ARMS
    "k4": ((8,), "main", ("B", "Bk4"), "m1.1"),
    "a55": ((8,), "main", ("B", "C"), "m1.1"),
    "bdirect_main": ((8,), "main", ("B", "C", "Bd"), "m1.1"),
    "bdirect_aux": ((5,), "aux", ("B", "C", "Bd"), "m1.1"),
    # prereg/M2.md §5.2: C against Cp, C with the NEON post-processing (§1)
    "m2_main": ((8,), "main", ("C", "Cp"), "m2"),
    "m2_aux": ((5,), "aux", ("C", "Cp"), "m2"),
    # prereg/M4.md §3.2: C8 (YOLOv8n, Cp's post-processing) against C10 (YOLOv10n, yolov10_post)
    "m4_main": ((8,), "main", ("C8", "C10"), "m4"),
    "m4_aux": ((5,), "aux", ("C8", "C10"), "m4"),
    # prereg/M3.md §1 and §3: M1's B and C at H1's point, before and after the board's reset
    "m3_before": ((8,), "main", ("B", "C"), "m3"),
    "m3_after": ((8,), "main", ("B", "C"), "m3"),
    # prereg/M6.md §1 and §4: eight arms at H1's point, in M6_ORDERS
    "m6": ((8,), "main", M6_ARMS, "m6"),
    # prereg/M7.md §1 and §4: two sweeps, each in sessions of its own, in M7_ORDERS
    "m7_main": ((M7_POINTS["m7_main"][0],), M7_POINTS["m7_main"][1], M7_ORDERS["m7_main"][1], "m7"),
    "m7_aux": ((M7_POINTS["m7_aux"][0],), M7_POINTS["m7_aux"][1], M7_ORDERS["m7_aux"][1], "m7"),
    # prereg/M8.md §1 and §4: two sweeps, each in sessions of its own; m8_cap's counts are its schedule's
    # (h3_schedule), m8_lat's order is M8_LAT_ORDERS
    "m8_cap": ((), "main", M8_ARMS, "m8"),
    "m8_lat": (M8_LAT_POINTS, "main", M8_ARMS, "m8"),
    # prereg/M9.md §1 and §4: one sweep in two blocks, 8 channels main and n_30 (1 to 5) channels aux; its plan is
    # m9_plan's, and the condition here is its first block's
    "m9_s": ((1, 2, 3, 4, 5, 8), "main", M9_ARMS, "m9"),
}
ARMS = {"Bd": ["--variant", "Bd"], "Bk4": ["--variant", "B", "--prep-threads", "4"],  # A12
        "Cp": ["--variant", "C", "--post", "neon"],  # M2 §1
        "C8": ["--variant", "C", "--post", "neon", "--model", M4_MODELS["C8"][0]],  # M4 §3.2
        "C10": ["--variant", "C", "--post", "v10", "--model", M4_MODELS["C10"][0]],
        "Cpf": ["--variant", "C", "--post", "neon", "--cores", "all"],  # M6 §1: Cp with the pipeline not pinned
        "Ct": ["--variant", "C", "--time-rknn", "on"],  # M6 §1
        # M7 §1: the four cells with the PMU's counters, and Ct with the package's post-processing
        "Bk": ["--variant", "B", "--thread-counters", "on"], "Bdk": ["--variant", "Bd", "--thread-counters", "on"],
        "Rck": ["--variant", "Rc", "--thread-counters", "on"], "Ck": ["--variant", "C", "--thread-counters", "on"],
        "Cpt": ["--variant", "C", "--post", "neon", "--time-rknn", "on"]}  # else --variant <arm>
SWEEP_OPTIONS = {"a55": ["--cores", "a55"],  # A12; on every run of the sweep or phase
                 "m2_main": ["--stagger", "on"], "m2_check": ["--stagger", "on"],  # M2 §3.1, both arms
                 "m4_main": ["--stagger", "on"], "m4_check": ["--stagger", "on"],  # M4 §3.2, both arms
                 # M7 §1: every arm of M7 with the snapshots; m7-check's default run (m7_default) has none
                 **{p: ["--snapshot", "on"] for p in ("m7_main", "m7_aux", "m7_counters", "m7_snapshot", "m7_cpt",
                                                      "m7_check")},
                 # M8 §1: the pipeline on cpu0-3 (m8_cap, the decode-only search on cpu0-3 and m8-check's runs there),
                 # and the staggered sampler (m8_lat and m8-check's staggered runs); m8_default has neither
                 **{p: ["--cores", "a55"] for p in A55_PHASES}, **{p: ["--stagger", "on"] for p in STAGGERED_PHASES},
                 # M9 §1: the arms with the YOLOv8s model; m9_default has M1's
                 **{p: ["--model", M9_MODEL] for p in M9_MODEL_PHASES}}
M2_CHECK = (8, "main", ("C", "Cp"))  # M2 §7 step 3: channels, condition, arms in run order, one run each
M4_CHECK = (8, "main", ("C8", "C10"))  # M4 §8 step 3, "Arms": the same
M6_CHECK = (8, "main")  # M6 §8 step 3: one run of each arm at the point
M6_DEFAULT = (2, "main", "C")  # M6 §8 step 3: C with every option at its default, as M1's 32_main_C_2ch_r1
M6_CHECK_DURATION = 10  # M6 §8 step 3: windows of 10 s
M6_PHASES = ("m6", "m6_check", "m6_default")  # the phases whose runs are M6's arms
# The phases of M7's sessions (M7 §4, §8 step 3): its two sweeps, and m7-check's counters run (Ck), default run (C
# with every option at its default), snapshots run (C with --snapshot on), Cpt's check and the 10 s runs of the arms.
M7_PHASES = ("m7_main", "m7_aux", "m7_counters", "m7_default", "m7_snapshot", "m7_cpt", "m7_check")
M4_POINTS = {"m4_main": "main", "m4_aux": "aux", "m4_check": "main"}  # M4 §3.2: the point of each M4 phase
SWEEP_REPETITIONS = {"a55": 1}  # A12 (§13: × 1); the other sweeps have REPETITIONS
IDLE_BASELINE_S = 120  # §7.2
H3_START, SUSTAIN_FPS = 8, 4.75  # §10 (min(8, L)), HYPOTHESES H3
H3_PHASES = ("h3_search", "h3_confirm")
ORDER = ("main", "aux", "h3", "reference", "4k", "k4", "a55", "bdirect_main", "bdirect_aux",  # comparison.md
         "m2_main", "m2_aux",  # M2 §5.3: main first
         "m4_main", "m4_aux")  # M4 §3.3: main first
M3_SWEEPS = ("m3_before", "m3_after")  # M3 §3: outside ORDER; m3_after's gate is the setup record
SESSION_NAME = r"\d{8}T\d{6}Z_"  # results/<kind>/<UTC>_<sweep or h3>

LOG_LINE = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) (\w+) (.*)$")


class Stop(Exception):
    """The session cannot go on."""


class Interrupted(Stop):
    """The operator stopped the session (SIGTERM or SIGHUP). Never taken as a run's outcome."""


def clock_problem(offset):
    """Why the PC's clock offset (PC minus board, s) makes rule 4 untrustworthy, or None. The bench
    disconnects within milliseconds of the window's end: a PC that lags by more could stamp that
    disconnect into the window's last full second, where it would count."""
    if offset < -MAX_PC_BEHIND_S or offset > MAX_PC_AHEAD_S:
        return f"the PC's clock is {offset * 1000:.1f} ms off the board's (allowed -{MAX_PC_BEHIND_S * 1000:.0f} " \
               f"to +{MAX_PC_AHEAD_S * 1000:.0f} ms)"
    return None


# ---------------------------------------------------------------- pure parts (tests/test_stream_session.py)

def parse_utc(s):
    """ISO 8601 UTC with optional fraction, e.g. 2026-11-02T08:30:01.123Z."""
    return dt.datetime.strptime(s.replace("Z", "+0000"),
                                "%Y-%m-%dT%H:%M:%S.%f%z" if "." in s else "%Y-%m-%dT%H:%M:%S%z")


def parse_server_log(text, utc_offset="+0000"):
    """[(utc time, level, message, raw line)] of a mediamtx log in local time with the given offset."""
    sign = -1 if utc_offset.startswith("-") else 1
    offset = dt.timedelta(hours=int(utc_offset[1:3]), minutes=int(utc_offset[3:5])) * sign
    out = []
    for line in text.splitlines():
        m = LOG_LINE.match(line)
        if m:
            local = dt.datetime.strptime(m.group(1), "%Y/%m/%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
            out.append((local - offset, m.group(2), m.group(3), line))
    return out


def server_events(lines, run_start, warmup_start, window_end, board_ip=BOARD_IP):
    """(events, warnings) of §9.3 rule 4 for a run whose bench process started at run_start."""
    lo, hi = warmup_start.replace(microsecond=0), window_end.replace(microsecond=0)
    track_from = run_start.replace(microsecond=0) - dt.timedelta(seconds=30)  # runs are >= 60 s apart
    creators, started, events, warnings = {}, set(), [], []
    for t, level, msg, _ in lines:
        m = re.search(r"\[session (\w+)\] created by ([\d.]+):\d+", msg)
        if m:
            creators[m.group(1)] = m.group(2)
        if t < track_from:
            continue
        path = re.search(r"\[path (ch\d+)\] runOnDemand command (started|stopped|exited)", msg)
        first_start = path is not None and path.group(2) == "started" and path.group(1) not in started
        if path and path.group(2) == "started":
            started.add(path.group(1))
        if not lo <= t <= hi:
            continue
        stamp = f"{t:%H:%M:%SZ} {msg}"
        session = re.search(r"\[session (\w+)\] destroyed", msg)
        board_conn = re.search(r"\[conn " + re.escape(board_ip) + r":\d+\] closed", msg)
        board_session = session is not None and creators.get(session.group(1)) == board_ip
        if t == hi and (board_conn or board_session):
            continue  # the bench's own disconnect after the window
        if level == "ERR":
            events.append("error: " + stamp)
        elif level == "WAR":
            warnings.append(stamp)
        if board_conn or board_session:
            events.append("reader disconnect: " + stamp)
        elif session and creators.get(session.group(1)) == "127.0.0.1":
            events.append("publisher exit: " + stamp)
        elif session:
            events.append("session of another host closed: " + stamp)
        elif path and path.group(2) != "started":
            events.append("publisher exit: " + stamp)
        elif path and not first_start:
            events.append("publisher restart: " + stamp)
    return events, warnings


def limit_search(trial, start=LIMIT_START, cap=LIMIT_CAP):
    """§10 steps 1 and 2 with the cap of §6.1. trial(count, phase) -> passed. Returns n."""
    if trial(start, "search"):
        n = start
        while n < cap and trial(n + 1, "search"):
            n += 1
    else:
        n = 0
        for c in range(start - 1, 0, -1):
            if trial(c, "search"):
                n = c
                break
    confirmations = {}  # count -> results of its confirmation runs; search runs do not count

    def confirm(count):
        runs = confirmations.setdefault(count, [])
        while len(runs) < 3:
            runs.append(trial(count, "confirm"))
        return sum(runs)

    while True:
        at_n = confirm(n) if n >= 1 else None  # counts in ascending order
        above = confirm(n + 1) if n < cap else None
        if above is not None and above >= 2:
            n += 1
        elif at_n is not None and at_n <= 1:
            n -= 1
        else:
            return n


def main_set(limit):
    return sorted({c for c in MAIN_SET if c <= limit} | ({limit} if limit >= 1 else set()))


def unsaturated(channels, condition, limit):
    """§6.2: channels <= L and channels × fps <= 0.8 × P_cap."""
    return channels <= limit and channels * FPS[condition] <= P_CAP_BUDGET


def read_csv(path):
    """(header, rows) of a bench CSV: "# key: value" lines, then a table."""
    header, body = {}, []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("# "):
                k, _, v = line[2:].rstrip("\n").partition(": ")
                header[k] = v
            else:
                body.append(line)
    return header, list(csv.DictReader(body))


def channels_pass(rows):
    """§6.1: every channel keeps drift <= 1 s and has no decoder drops."""
    return bool(rows) and all(float(r["drift_max_s"]) <= 1.0 and int(r["decoder_drops"]) == 0 for r in rows)


def clocks_below(summary, fixed):
    """Clock domains whose minimum over the window is below the fixed value (§9.3 rule 1)."""
    return [d for d in DOMAINS if int(summary[f"freq_min_{d}"]) < fixed[d]]


def thermal_problems(samples, fixed, trips):
    """§12: clock samples below the fixed values and temperatures at or above trip point 0, over
    every one-second sample of the run."""
    problems = []
    for s in samples:
        for d in DOMAINS:
            if int(s[f"freq_{d}"]) < fixed[d]:
                problems.append(f"t={s['t_s']} s: {d} {s[f'freq_{d}']}")
        for zone, trip in trips.items():
            if int(s[f"temp_mc_{zone}"]) >= trip:
                problems.append(f"t={s['t_s']} s: {zone} {s[f'temp_mc_{zone}']} m°C")
    return problems


def trip_samples(samples, trips):
    """Samples at or above a zone's trip point 0: warnings for any run (§9.3)."""
    return sum(1 for s in samples for zone, trip in trips.items() if int(s[f"temp_mc_{zone}"]) >= trip)


def channel_order(counts):
    """§9.1: the sorted counts, shuffled by a fresh random.Random(20261030)."""
    order = sorted(counts)
    random.Random(SEED).shuffle(order)
    return order


def variant_order(variants, repetition):
    """§9.1: B->C in repetitions 1 and 3, C->B in repetition 2. Three arms rotate (A12): B->C->Bd,
    C->Bd->B, Bd->B->C."""
    k = (repetition - 1) % len(variants)
    return tuple(variants[k:]) + tuple(variants[:k])


def bench_args(arm, phase):
    """bench_main's options for an arm in a phase: --variant, then K, the post-processing, the cores or the
    sampler where A12 or M2 change them."""
    return ARMS.get(arm, ["--variant", arm]) + SWEEP_OPTIONS.get(phase, [])


def is_m2(name):
    """Whether name is a sweep of M2 (run kind m2, M2 §5.1)."""
    return name in SWEEPS and SWEEPS[name][3] == "m2"


def m2_session(args):
    """Whether a session is M2's, an m2 sweep or m2-check: its headers carry M2's commits (M2 §5.1)."""
    return is_m2(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m2-check"


def is_m4(name):
    """Whether name is a sweep of M4 (run kind m4, M4 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m4"


def is_m3(name):
    """Whether name is a sweep of M3 (run kind m3, M3 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m3"


def is_m6(name):
    """Whether name is M6's sweep (run kind m6, M6 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m6"


def m6_session(args):
    """Whether a session is M6's, its sweep or m6-check: its headers carry M6's commits, its idle baseline
    has /proc/schedstat (M2 §3.2), and its inventory check keeps to M3 §4 (M6 §4)."""
    return is_m6(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m6-check"


def is_m7(name):
    """Whether name is one of M7's sweeps (run kind m7, M7 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m7"


def m7_session(args):
    """Whether a session is M7's, one of its sweeps or m7-check: its headers carry M7's commits, its idle baseline
    has /proc/schedstat (M2 §3.2), its idle period holds the idle pair of snapshots, and its inventory check keeps
    to M3 §4 (M7 §4)."""
    return is_m7(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m7-check"


def is_m8(name):
    """Whether name is one of M8's sweeps (run kind m8, M8 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m8"


def m8_session(args):
    """Whether a session is M8's, one of its sweeps, m8-check or limit --cores a55 (M8 §8 step 2): its headers carry
    M8's commits, its idle baseline has /proc/schedstat (M2 §3.2), its inventory check keeps to M3 §4 (M8 §4), and it
    ends with sshd.txt and session_done (M8 §4)."""
    return (is_m8(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m8-check"
            or (getattr(args, "command", None) == "limit" and getattr(args, "cores", None) == "a55"))


def is_m9(name):
    """Whether name is M9's sweep (run kind m9, M9 §4)."""
    return name in SWEEPS and SWEEPS[name][3] == "m9"


def m9_session(args):
    """Whether a session is M9's, its sweep or m9-check: its headers carry M9's commits, its idle baseline has
    /proc/schedstat (M2 §3.2), its inventory check keeps to M3 §4, and it ends with sshd.txt and session_done, as
    M8's sessions (M9 §4)."""
    return is_m9(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m9-check"


def m3_session(args):
    """Whether a session is M3's: its runs pass freeze-m3's commit, and its inventory check keeps to M3 §4."""
    return is_m3(getattr(args, "sweep", None))


def inventory_keyed(text):
    """{key: value} of tools/inventory.sh's "key: value" lines. A key may hold spaces ("lib /path")."""
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition(": ")
        if sep:
            out[k] = v
    return out


def pinned(key):
    """Whether an inventory key is one M3 §4 pins: an exact key of M3_PINNED, or one that starts with an entry
    ending in "_" or " "."""
    return any(key == p or (p[-1] in "_ " and key.startswith(p)) for p in M3_PINNED)


def m3_inventory_problems(now, reference):
    """M3 §4: the pinned keys whose value differs from the reference, or that one side lacks."""
    a, b = inventory_keyed(reference), inventory_keyed(now)
    problems = []
    for k in sorted(set(a) | set(b)):
        if not pinned(k) or a.get(k) == b.get(k):
            continue
        problems.append(f"{k}: {a.get(k, '(none)')} -> {b.get(k, '(none)')}")
    return problems


def m4_phase(phase):
    """Whether a run's phase is M4's, an m4 sweep or m4-check: its runs carry freeze-m4's commit, and its
    arms' saturation labels decide rule 3 (M4 §3.2, §4)."""
    return is_m4(phase) or phase == "m4_check"


def m4_session(args):
    """Whether a session is M4's, an m4 sweep or m4-check: its headers carry M4's commits (M4 §4)."""
    return is_m4(getattr(args, "sweep", None)) or getattr(args, "command", None) == "m4-check"


def rule3_applies(phase, variant, channels, condition, limit, labels):
    """Whether §9.3 rule 3 judges a run, which it does at unsaturated conditions. For M4's runs that is the
    arm's saturation label at the point (M4 §3.2): only "unsaturated" applies it. For the others, §6.2."""
    if m4_phase(phase):
        return labels.get(variant) == "unsaturated"
    if phase in M9_MODEL_PHASES:  # M9 §4: decided by P_cap,s (m9_rule3), not by §6.2's P_cap of YOLOv8n
        return False
    return phase in ("thermal", "m2_check", "m6_check", "m6_default") + M7_PHASES + tuple(SWEEPS) \
        + ("m8_default", "m8_check_lat", "m9_default") and unsaturated(channels, condition, limit)  # M8 §4, M9 §8


def m4_labels(calibration_csv, point):
    """{arm: saturation label} at a point (main or aux), from tools/m4_calib_summary.py's
    m4_calibration.csv (M4 §3.2). Stop for any other label: "incomplete" means that session stopped, and
    M4 §3.1 then has a new one run in full."""
    rows = summary_values(calibration_csv)[1]
    out = {}
    for arm, (_, _, model) in M4_MODELS.items():
        label = rows.get(f"{model}_{point}_point")
        if label not in LABELS:
            raise Stop(f"{calibration_csv}: {model}_{point}_point is {label!r}, not one of {', '.join(LABELS)}")
        out[arm] = label
    return out


def summary_values(path):
    """(header, {key: value}) of a results CSV with a key,value table. Stop if it cannot be read."""
    try:
        header, rows = read_csv(path)
        return header, {r["key"]: r["value"] for r in rows}
    except (OSError, KeyError, UnicodeDecodeError, csv.Error) as e:
        raise Stop(f"cannot read {path}: {e!r}") from None


def read_text(path):
    """The text of path. Stop if it cannot be read."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"cannot read {path}: {e!r}") from None


def read_header(path):
    """The "# key: value" lines at the top of a results CSV, without its table (a crashed run can leave a
    table cut short). Stop if it cannot be read."""
    header = {}
    for line in read_text(path).splitlines():
        if not line.startswith("# "):
            break
        k, _, v = line[2:].partition(": ")
        header[k] = v
    return header


def has_rows(path):
    """Whether a TSV with a header line has a row after it."""
    return Path(path).exists() and len(read_text(path).splitlines()) > 1


def calib_amendment(d):
    """The amendment of a calib_npu session: its m4_calibration.csv's header, else the first of its runs'
    summary.csv headers; None when it has neither (it stopped before a run wrote one)."""
    for path in [d / "m4_calibration.csv"] + sorted(d.glob("*/summary.csv")):
        if path.exists():
            return read_header(path).get("amendment") or None
    return None


def amendment_number(amendment):
    m = re.fullmatch(r"A(\d+)", amendment or "")
    return int(m[1]) if m else None


def calib_candidate(d, freeze_m4):
    """Whether d can be M4's calib_npu session: a tools/m4_calib.sh session (results/m4/<UTC>_m4_calib) with
    M4's settings and freeze-m4's commit in its session.txt, 10 minutes idle in its baseline.txt once that
    exists, and at least one attempt in runs.tsv. Smoke tests and sessions that ran nothing do not count."""
    if not re.fullmatch(SESSION_NAME + M4_CALIB, d.name) or not (d / "session.txt").exists():
        return False
    s = keyed(read_text(d / "session.txt"))
    if any(s.get(k) != v for k, v in M4_CALIB_SETTINGS.items()) or s.get("freeze_m4_commit") != freeze_m4:
        return False
    if (d / "baseline.txt").exists() and keyed(read_text(d / "baseline.txt")).get("idle_s") != "600":
        return False
    return has_rows(d / "runs.tsv")


def calib_start(d, header):
    """When a calib_npu session started: the earliest of its summary's start_time_utc and env.txt's
    time_utc, the earliest record in it (tools/check_prereg_order.py takes the directory's earliest)."""
    times = [header.get("start_time_utc", "")]
    if (d / "env.txt").exists():
        times.append(keyed(read_text(d / "env.txt")).get("time_utc", ""))
    parsed = [parse_utc(t) for t in times if t]
    return min(parsed) if parsed else None


def m4_calib_choice(freeze_m4, freeze_created):
    """M4 §3.2: the calib_npu session whose medians decide, as (directory, None), or (None, why none does).
    The candidates are the sessions of calib_candidate, in UTC order.
      - Their amendment is the latest candidate's: a session rerun whole after an amendment (§9) is made with
        a later one, and replaces those of earlier ones. None decides if the latest candidate stopped before
        a run wrote its summary (a new one is run in full, §3.1), or was made with an older amendment than an
        earlier one.
      - Of that amendment, the first session whose m4_calibration.csv says complete 1 and m4_settings yes,
        with freeze-m4's commit, and which started after freeze-m4's created_at and once the four accuracy
        passes were done (§8 step 5, tools/m4_order.py), decides. §3.1 has one session, so a later one
        does not replace it."""
    sessions = [d for d in sorted(Path("results", "m4").glob("*_" + M4_CALIB)) if calib_candidate(d, freeze_m4)]
    if not sessions:
        return None, "there is no calib_npu session with M4's settings and freeze-m4's commit in results/m4/"
    amendments = {d: calib_amendment(d) for d in sessions}
    latest = sessions[-1]
    amendment = amendments[latest]
    if amendment_number(amendment) is None:
        return None, (f"the latest calib_npu session, {latest.name}, stopped before any run wrote its summary "
                      f"(amendment {amendment}): a new one is run in full (M4 §3.1)")
    newest = max(n for n in map(amendment_number, amendments.values()) if n is not None)
    if amendment_number(amendment) < newest:
        return None, (f"the latest calib_npu session, {latest.name}, was made with {amendment}, after one made with "
                      f"A{newest}")
    attempts = m4_order.pass_attempts(Path("results", "m4"), freeze_m4)
    for d in sessions:
        summary = d / "m4_calibration.csv"
        if amendments[d] != amendment or not summary.exists():
            continue
        header, v = summary_values(summary)
        if v.get("complete") != "1" or v.get("m4_settings") != "yes" or header.get("freeze_m4_commit") != freeze_m4:
            continue
        start = calib_start(d, header)
        if freeze_created and not (start and start > parse_utc(freeze_created)):
            continue  # not §8 step 5's session; tools/check_prereg_order.py reports it
        done, _ = m4_order.passes_status(attempts, before=start)
        if not (start and done and done < start):
            continue  # before the accuracy passes were done (§8 step 5): the same
        return d, None
    return None, (f"no calib_npu session of {amendment}, the latest session's amendment, is complete with M4's "
                  "settings and freeze-m4's commit, after freeze-m4's created_at and the accuracy passes")


def m4_pins():
    """[(session name, its saturation.txt)] of M4's protocol pipeline sessions that made an attempt (in
    started.tsv); one without saturation.txt gives {}. A session that stopped before its first run took
    nothing."""
    out = []
    for sweep in ("m4_main", "m4_aux"):
        for d in sweep_sessions(sweep):
            if has_rows(d / "started.tsv"):
                f = d / "saturation.txt"
                out.append((d.name, keyed(read_text(f)) if f.exists() else {}))
    return out


def file_sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError as e:
        raise Stop(f"cannot read {path}: {e!r}") from None


def m4_gates_problem(freeze_m4):
    """Why M4's calib_npu session (tools/m4_order.py gate, for tools/m4_calib.sh) or a protocol pipeline
    session cannot start yet, or None (tools/m4_order.py):
      - §8 step 5: the four accuracy passes of freeze-m4's code in results/m4/ come first. Each is valid,
        or was invalid twice (§5), and none is running. The FP32 passes' records come from the PC
        (tools/m4_send_record.py). No build/m4_accuracy runs at all, whatever its record says.
      - §8 step 3 and §5: a passed wiring check in results/check/ covers this build's four post-processing
        objects (yolov10_post's and the shared function's among them), for C8 and for C10."""
    running = m4_order.tools_running()
    if running:
        return (f"build/m4_accuracy runs (PID {', '.join(running)}): M4's sessions do not overlap a pass or a "
                "check of the board tool (M4 §8 step 5)")
    _, problems = m4_order.passes_status(m4_order.pass_attempts(Path("results", "m4"), freeze_m4,
                                                                alive=m4_order.board_alive))
    if problems:
        return ("M4's accuracy passes come before its calib_npu and pipeline sessions (M4 §8 step 5): "
                + "; ".join(problems))
    objects = {M4_POST_OBJECTS[k]: sha for k, sha in post_object_hashes(M4_POST_OBJECTS).items()}
    missing = [p for p in M4_POST_OBJECTS.values() if p not in objects]
    if missing:
        return f"this build has no {', '.join(missing)} (M4 §8 step 3)"
    problems = m4_order.wiring_problems(Path("results", "check"), objects,
                                        {name: sha for _, sha, name in M4_MODELS.values()})
    return "; ".join(problems) if problems else None


def m4_model_problems():
    """The models of M4's arms whose SHA-256 is not M4 §1's."""
    out = []
    for arm, (path, sha, model) in M4_MODELS.items():
        got = hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else "none (no file)"
        if got != sha:
            out.append(f"{path} ({arm}) is not M4's {model}: SHA-256 {got}, M4 §1 fixes {sha}")
    return out


def arm_post(arm):
    """The post-processing an arm passes to bench_main (--post), or m1, bench_main's default."""
    args = ARMS.get(arm, [])
    return args[args.index("--post") + 1] if "--post" in args else "m1"


def m6_arms():
    """M6's arms that are run, in the first repetition's order (M6 §4)."""
    return tuple(a for a in M6_ARMS if a not in M6_NOT_RUN)


def m7_arms(sweep):
    """The arms of one of M7's sweeps that are run, in the first repetition's order (M7 §4)."""
    return tuple(a for a in M7_ORDERS[sweep][1] if a not in M7_NOT_RUN)


def sweep_variants(sweep):
    """The arms a sweep runs: SWEEPS', and for m6 and M7's sweeps without the arms that are not run (M6 §4, M7 §4)."""
    if sweep == "m6":
        return m6_arms()
    return m7_arms(sweep) if is_m7(sweep) else SWEEPS[sweep][2]


def registered_orders(sweep):
    """(its orders {repetition: arms in run order}, the arms not run) of a sweep whose plan gives each repetition's
    order (M6 §4, M7 §4), or None for the others, whose order variant_order gives."""
    if sweep == "m6":
        return M6_ORDERS, M6_NOT_RUN
    return (M7_ORDERS[sweep], M7_NOT_RUN) if is_m7(sweep) else None


def superseded(sweep):
    """The sessions of a sweep that an amendment superseded (M6 §5, M7 §5, M8 §5): kept, and not counted."""
    if sweep == "m6":
        return M6_SUPERSEDED
    if is_m8(sweep):
        return M8_SUPERSEDED
    if is_m9(sweep):
        return M9_SUPERSEDED
    return M7_SUPERSEDED if is_m7(sweep) else ()


def m7_check_plan(part):
    """[(phase, arm, channels, condition)] of m7-check's part, in run order (M7 §8 step 3). counters: one run of Ck at
    8 channels main, the counters' check, which comes first. rest: C with every option at its default at 2 channels
    (m7_default, as M1's 32_main_C_2ch_r1), C with the snapshots at 2 channels (m7_snapshot), Cpt's check at 5
    channels aux (m7_cpt), then one run of each arm that is run at its point (m7_check), m7_main's then m7_aux's."""
    if part == "counters":
        return [("m7_counters", "Ck", *M7_POINTS["m7_main"])]
    return ([("m7_default", "C", 2, "main"), ("m7_snapshot", "C", 2, "main"), ("m7_cpt", "Cpt", *M7_POINTS["m7_aux"])]
            + [("m7_check", arm, *M7_POINTS[sweep]) for sweep in M7_ORDERS for arm in m7_arms(sweep)])


def counter_problems(threads_rows, counter_rows):
    """M7 §4's rule 5 for the counted arms: why a run is invalid, as a list. threads_rows: the rows of its threads.csv
    (the window's end); counter_rows: the rows of its counters.csv (core/perf_counters.h), or None if it cannot be
    read. The run is invalid if some pipeline thread of threads.csv (every thread but the metrics thread, M6 §1) has no
    group of counters (one that opened, was enabled and disabled, and was read; a group enabled for 0 ns on a thread
    that used CPU in the window is none either), or if for some group that opened time_running differs from
    time_enabled."""
    if counter_rows is None:
        return ["no readable counters.csv (rule 5, M7 §4)"]
    groups = {r.get("tid"): r for r in counter_rows}
    pipeline = [t for t in threads_rows if t.get("comm") != "metrics"]
    if not pipeline:
        return ["threads.csv lists no pipeline thread (rule 5, M7 §4)"]
    problems = []
    def counted(tid):  # the group opened, both ioctls on it succeeded, and it was read
        g = groups.get(tid, {})
        return all(g.get(k) == "1" for k in ("opened", "enable_ok", "disable_ok", "read_ok"))
    without = [f"{t.get('comm')} ({t.get('tid')})" for t in pipeline if not counted(t.get("tid"))]
    if without:
        problems.append(f"pipeline threads without a group of counters that opened and was read: {', '.join(without)} "
                        "(rule 5, M7 §4)")
    for r in counter_rows:
        if r.get("opened") != "1":
            continue
        try:
            enabled, running = int(r["time_enabled_ns"]), int(r["time_running_ns"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"the group of {r.get('comm')} ({r.get('tid')}) has no readable times (rule 5, M7 §4)")
            continue
        used = next((t.get("cpu_s_in_window") for t in threads_rows if t.get("tid") == r.get("tid")), "0")
        if enabled == 0 and float(used or 0) > 0:  # it ran in the window, and its group never counted
            problems.append(f"the group of {r.get('comm')} ({r.get('tid')}) was enabled for 0 ns, and the thread "
                            f"used {used} s in the window (rule 5, M7 §4)")
        if running != enabled:
            problems.append(f"the group of {r.get('comm')} ({r.get('tid')}) ran {running} ns of the {enabled} ns it "
                            "was enabled (rule 5, M7 §4)")
    return problems


def m7_run_problems(phase, variant, env, threads_rows, counter_rows):
    """(reasons, external) for a finished run of an M7 phase. env: its env.json as a dict, or None if it cannot be
    read. A run whose env.json does not name its arm (M7 §1: bench_main's m7 arm, which is none for m7-check's default
    run, whose options are all at their defaults) is the setup's fault and stops the session, as for M6. For the
    counted arms, rule 5 gives the reasons (counter_problems); snapshots give none (M7 §4)."""
    want = "" if phase == "m7_default" else variant
    got = "unreadable env.json" if env is None else env.get("m7", {}).get("arm")
    if got != want:
        return [f"the run's env.json names M7 arm {got!r}, not {want!r} (M7 §1)"], "a run's options are not its arm's"
    if variant in M7_COUNTED:
        return counter_problems(threads_rows, counter_rows), None
    return [], None


def snapshot_problems(meta, files):
    """M7 §1, §4: why the snapshot values of a run, or of the idle pair, are missing, as a list; empty when both
    snapshots were taken and are complete and every file core/snapshot.h names is there and can be read. meta:
    snapshot_meta.csv's {key: value}, or None if it cannot be read; files: the names of the snapshot files that are
    there and can be read. Snapshots never decide a run's validity (M7 §4): the session records these, and the
    report lists the run."""
    if meta is None:
        return ["no readable snapshot_meta.csv"]
    problems = []
    for k in (1, 2):
        if meta.get(f"snapshot{k}_taken") != "1":
            problems.append(f"snapshot {k} was not taken")
        elif meta.get(f"snapshot{k}_complete") != "1":
            problems.append(f"snapshot {k} is incomplete")
    absent = [f for f in SNAPSHOT_FILES if f not in files]
    if absent:
        problems.append(f"no readable {', '.join(absent)}")
    return problems


def snapshots_state(d):
    """What a run's or the idle pair's snapshot files in directory d give, as runs.tsv and result.csv record it:
    "complete", or "missing: " and snapshot_problems' reasons."""
    try:
        meta = {r["key"]: r["value"] for r in read_csv(d / "snapshot_meta.csv")[1]}
    except (OSError, KeyError, UnicodeDecodeError, csv.Error):
        meta = None
    files = set()
    for name in SNAPSHOT_FILES:
        try:
            text = (d / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        table = [line for line in text.splitlines() if not line.startswith("# ")]
        if name in SNAPSHOT_COLUMNS and (not table or table[0] != SNAPSHOT_COLUMNS[name]):
            continue
        files.add(name)
    problems = snapshot_problems(meta, files)
    return "missing: " + "; ".join(problems) if problems else "complete"


def idle_snapshot_second(idle_s):
    """The second of the idle period at which M7 §4's idle pair of snapshots starts, or None if the period cannot hold
    it. It ends before §7.2's idle baseline (the period's last 120 s, which holds the soc-thermal one's 60 s) begins,
    so that no baseline holds its reads, and the period is not lengthened: no run overlaps it."""
    at = max(0, idle_s - IDLE_BASELINE_S) - IDLE_SNAPSHOT_SPAN_S - IDLE_SNAPSHOT_MARGIN_S
    return at if at >= 0 else None


def idle_snapshot_command(out_dir, run_kind, freeze_m7):
    """build/m7_idle_snapshot's command line for a session's idle pair (M7 §4): its run kind, and freeze-m7's commit
    when the session has one."""
    return ([M7_IDLE_SNAPSHOT, str(out_dir), "--span", str(IDLE_SNAPSHOT_SPAN_S), "--run-kind", run_kind]
            + (["--freeze-m7-commit", freeze_m7] if freeze_m7 != "none" else []))


def m7_probe_command(out_dir, run_kind, freeze_m7):
    """tools/m7_probe.py's command line for the probe of M7 §3, with a session's run kind and freeze-m7's commit."""
    return [sys.executable, M7_PROBE, "run", "--out", str(out_dir), "--run-kind", run_kind,
            "--freeze-m7-commit", freeze_m7]


def cpf_affinity_problems(window_start, window_end):
    """M6 §4's rule for arm Cpf: why a run is invalid, as a list. window_start: env.json's
    threads_at_window_start, dicts with comm and affinity; window_end: the rows of threads.csv. In both,
    every pipeline thread (every thread but the metrics thread) must be allowed cpu0-7, and the metrics
    thread cpu0 only."""
    problems = []
    for when, threads in (("at the window's start", window_start), ("at the window's end", window_end)):
        metrics = [t for t in threads if t["comm"] == "metrics"]
        others = [t for t in threads if t["comm"] != "metrics"]
        if len(metrics) != 1 or not others:
            problems.append(f"Cpf: {len(metrics)} metrics threads and {len(others)} pipeline threads {when} "
                            "(rule 5, M6 §4)")
        problems += [f"Cpf: the metrics thread is allowed cpu {t['affinity']} {when}, not 0 (rule 5, M6 §4)"
                     for t in metrics if t["affinity"] != "0"]
        wrong = sorted({f"{t['comm']} ({t['affinity']})" for t in others if t["affinity"] != "0-7"})
        if wrong:
            problems.append(f"Cpf: pipeline threads not allowed cpu 0-7 {when}: {', '.join(wrong)} (rule 5, M6 §4)")
    return problems


def m6_run_problems(variant, env, threads_rows):
    """(reasons, external) for a finished run of an M6 arm. env: its env.json as a dict, or None if it cannot be
    read; threads_rows: the rows of its threads.csv. A run whose env.json does not name its arm is the setup's
    fault and stops the session (external is then a text, M6 §1). For Cpf, M6 §4's rule 5 gives the reasons."""
    got = "unreadable env.json" if env is None else env.get("m6", {}).get("arm")
    if got != variant:
        return [f"the run's env.json names arm {got!r}, not {variant} (M6 §1)"], "a run's options are not its arm's"
    if variant == "Cpf":
        return cpf_affinity_problems(env.get("threads_at_window_start", []), threads_rows), None
    return [], None


def cpu_list(text):
    """The CPUs of an affinity as bench_main writes it ("0-3", "4", "0,2-3"), as a set; None if it cannot be read
    ("?": sched_getaffinity failed)."""
    cpus = set()
    for part in str(text).split(","):
        lo, sep, hi = part.strip().partition("-")
        if not lo.isdigit() or (sep and not hi.isdigit()) or (sep and int(hi) < int(lo)):
            return None
        cpus.update(range(int(lo), int(hi if sep else lo) + 1))
    return cpus or None


def a55_affinity_problems(window_start, window_end):
    """M8 §4's rule 5 for a run on cpu0-3 (M6 §4's rule 5 for Cpf, for these cores): why it is invalid, as a list.
    window_start: env.json's threads_at_window_start, dicts with comm and affinity; window_end: the rows of threads.csv,
    or None if it cannot be read. In both, no pipeline thread (every thread but the metrics thread) may be allowed a CPU
    other than cpu0-3, and the metrics thread none other than cpu4."""
    problems = []
    if window_end is None:
        return ["no readable threads.csv (rule 5, M8 §4)"]
    for when, threads in (("at the window's start", window_start), ("at the window's end", window_end)):
        metrics = [t for t in threads if t.get("comm") == "metrics"]
        others = [t for t in threads if t.get("comm") != "metrics"]
        if len(metrics) != 1 or not others:
            problems.append(f"{len(metrics)} metrics threads and {len(others)} pipeline threads {when} "
                            "(rule 5, M8 §4)")
        problems += [f"the metrics thread is allowed cpu {t.get('affinity')} {when}, not 4 (rule 5, M8 §4)"
                     for t in metrics if cpu_list(t.get("affinity")) != {4}]
        wrong = sorted({f"{t.get('comm')} ({t.get('affinity')})" for t in others
                        if not (cpu_list(t.get("affinity")) or {-1}) <= {0, 1, 2, 3}})
        if wrong:
            problems.append(f"pipeline threads allowed a CPU other than cpu0-3 {when}: {', '.join(wrong)} "
                            "(rule 5, M8 §4)")
    return problems


def m8_run_problems(phase, variant, run_kind, header, env, threads_rows):
    """(reasons, external) for a finished run of an M8 phase or of the decode-only search on cpu0-3. header: its
    summary.csv header; env: its env.json as a dict, or None if it cannot be read; threads_rows: the rows of its
    threads.csv, or None. A run whose header or env.json does not show its options (M8 §1: the cores, the stagger,
    and the variant and run kind it was started with; run_kind None skips the last) is the setup's fault and stops the
    session (M8 §4). On cpu0-3, rule 5 gives the reasons (a55_affinity_problems)."""
    a55, stagger = phase in A55_PHASES, phase in STAGGERED_PHASES
    want = {"variant": variant, "stagger": "on" if stagger else "off", **({"run_kind": run_kind} if run_kind else {})}
    shown = [f"its header says {k} {header.get(k)!r}, not {v!r}" for k, v in want.items() if header.get(k) != v]
    if env is None:
        shown.append("its env.json cannot be read")
    else:
        cores = env.get("cores", {})
        want_cores = ("cpu0-3", "cpu4") if a55 else ("cpu4-7", "cpu0")
        if (cores.get("pipeline"), cores.get("metrics_thread")) != want_cores:
            shown.append(f"its env.json gives the pipeline {cores.get('pipeline')} and the metrics thread "
                         f"{cores.get('metrics_thread')}, not {want_cores[0]} and {want_cores[1]}")
        if env.get("sampler", {}).get("stagger") is not stagger:
            shown.append(f"its env.json gives the sampler's stagger {env.get('sampler', {}).get('stagger')!r}")
    if shown:
        return ([f"the run does not show its options (M8 §1, §4): {'; '.join(shown)}"],
                "a run's options are not its arm's")
    if a55:
        return a55_affinity_problems(env.get("threads_at_window_start", []), threads_rows), None
    return [], None


def m9_model_sha256(root=None):
    """M9 §1, §8 step 4: the YOLOv8s model's fixed SHA-256, kYolov8sSha256 of src/core/report.h, or None while it is
    empty there (before the conversion is recorded). Stop if the line cannot be read."""
    path = Path(root or ".") / "src" / "core" / "report.h"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"cannot read {path}: {e!r}") from None
    m = re.search(r'^constexpr const char\* ' + M9_MODEL_NAME + r' = "([^"]*)";', text, re.M)
    if not m or not re.fullmatch(r"(?:[0-9a-f]{64})?", m.group(1)):
        raise Stop(f"{path}: no line that fixes {M9_MODEL_NAME} as a SHA-256 or as empty")
    return m.group(1) or None


def m9_models_sha256(root=None):
    """M9 §1: {model: SHA-256} of the two models of m9_acc's passes: YOLOv8n's (M1's model, 04a76611...), and
    YOLOv8s's as src/core/report.h fixes it (None while it is empty there)."""
    return {"yolov8n": YOLOV8N_SHA256, "yolov8s": m9_model_sha256(root)}


def m9_pass_model(record):
    """The model of a pass's record by its name, results/m9/<UTC>_m9_pass_<model>, or None for another name."""
    m = re.fullmatch(SESSION_NAME + M9_PASS_NAME, str(record))
    return m.group(1) if m else None


def m9_fixed_values(model, root=None):
    """M9 §1, §8 step 4: what the header of a pass of m9_acc with this model must show, as {header field: value}:
    the model's SHA-256, and what the amendment fixed (tools/m9_fixed.py): the manifest's SHA-256, the heap and the
    descriptor of the injected frame, whether C runs twice per image, and the SHA-256 of the dump.sha256 of §8 step
    3's trial with this model, which the pass's determinism check compares with. A value is None while it is not
    fixed."""
    return {"model_sha256": m9_models_sha256(root)[model],
            "manifest_sha256": M9_MANIFEST_SHA256,
            "frame_heap": M9_FRAME_HEAP,
            "frame_descriptor": M9_FRAME_DESCRIPTOR,
            "c_twice": None if M9_C_TWICE is None else "yes" if M9_C_TWICE else "no",
            "compare_dump_sha256": M9_DUMP_SHA256.get(model)}


def m9_pass_identity(header, model, root=None):
    """M9 §5: (the fixed values that are not fixed yet, why a pass's header is not that of the pass with this model
    as the amendment fixed it); ([], []) when every value is fixed and the header has each. A pass whose header
    differs is not the registered pass: "a frame or file whose SHA-256 differs from the values fixed" is a defect,
    and so is a heap, a descriptor or a number of C's runs other than the amendment's."""
    fixed = m9_fixed_values(model, root)
    unset = [k for k, v in fixed.items() if v is None]
    wrong = [f"its {k} is {header.get(k)!r}, and the fixed one is {v!r}" for k, v in fixed.items()
             if v is not None and header.get(k) != v]
    return unset, wrong


def m9_pass_code_problem(header, root=None, git=None):
    """M9 §8 step 2 ("with freeze-m9's commit"), §9: why the code of a pass of m9_acc is not the frozen code, or
    None. header: the pass's (pass.csv's, pass_started.csv's, or its detections', which carry it). Its code_commit,
    the commit the board's tool was built at, must be a full commit, 40 hex digits (a build of a tree with local
    changes says so, and is not one), and src/, tools/, tests/ and CMakeLists.txt at that commit must equal those
    at the commit of the stage whose code M9's runs and passes use (M9_CODE_TAG: freeze-m9, or the amendment's
    Release that it names; docs/notes/env.md): `git diff --quiet` between the two commits, in the repository root
    (the working directory unless given), with pathspecs from the repository's top. The header's freeze_m9_commit
    is only what the operator passed to the tool. What cannot be shown is a problem, with its reason, never a
    pass: no row for the stage yet, a commit this repository does not have, no git. git(args) -> (exit code,
    output) stands in for git in tests."""
    root = Path(root or ".")
    commit = header.get("code_commit") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return (f"its code_commit is {commit!r}, not a full commit: the pass's code cannot be shown to be "
                f"{M9_CODE_TAG}'s (M9 §9)")
    try:
        text = (root / ENV_MD).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return f"cannot read {ENV_MD}: {e!r}: the pass's code cannot be compared with {M9_CODE_TAG}'s (M9 §9)"
    frozen = registration_rows(text).get(M9_CODE_TAG, ("none", None))[0]
    if frozen == "none":
        return f"{ENV_MD} has no row for {M9_CODE_TAG}, whose code a pass of run kind m9 uses (M9 §9)"

    def run(args):
        top = root.resolve().as_posix()
        try:
            r = subprocess.run(["git", "-C", top, "-c", f"safe.directory={top}", *args], capture_output=True,
                               text=True)
        except OSError as e:
            return None, repr(e)
        return r.returncode, (r.stdout + r.stderr).strip()

    code, said = (git or run)(["diff", "--quiet", commit, frozen, "--", *(f":(top){p}" for p in M9_CODE_PATHS)])
    if code == 0:
        return None
    paths = ", ".join(M9_CODE_PATHS)
    if code == 1:
        return (f"its code ({commit}) differs from {M9_CODE_TAG}'s ({frozen}) in {paths}: not a pass of the frozen "
                "code (M9 §9)")
    last = said.splitlines()[-1] if said else "no output"
    return (f"git cannot compare its code ({commit}) with {M9_CODE_TAG}'s ({frozen}) in {paths} ({last}): the pass's "
            "code cannot be shown to be the frozen code (M9 §9)")


def p_cap_s_of(session):
    """M9 §3, §8 step 3: P_cap,s of a session of tools/m9_calib.sh, as (value, runs): the median inferences per
    second of its valid --with-post runs on 3 cores as a Fraction, or "missing" when none is valid (M9 §5); runs:
    [(directory name, inferences per second as its summary.csv prints it)] of those runs, by repetition. A run is
    valid when calib_npu exited 0 (A7); a repetition's valid run is its first attempt, or its repeat. Stop if the
    session's settings are not the protocol's (P_CAP_S_SETTINGS) or a valid run's summary cannot be read."""
    session = Path(session)
    settings = keyed(read_text(session / "session.txt"))
    off = [f"{k} {settings.get(k)!r}" for k, v in P_CAP_S_SETTINGS.items() if settings.get(k) != v]
    if off or settings.get("model") != "yolov8s":
        raise Stop(f"{session}: not a session of P_cap,s with the protocol's settings: "
                   + "; ".join(off + ([] if settings.get("model") == "yolov8s" else [f"model {settings.get('model')!r}"])))
    with open(session / "runs.tsv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    runs = {}
    for r in rows:  # in order: a repeat follows its first attempt
        if r["measurement"] == "p_cap" and r["cores"] == "3" and r["exit"] == "0":
            runs.setdefault(r["repetition"], r["dir"])
    values = []
    for rep in sorted(runs, key=int):
        value = summary_values(session / runs[rep] / "summary.csv")[1].get("inferences_per_s")
        try:
            Fraction(value)
        except (TypeError, ValueError, ZeroDivisionError):
            raise Stop(f"{session / runs[rep]}: no inferences_per_s in its summary.csv") from None
        values.append((runs[rep], value))
    if not values:
        return "missing", []
    ordered = sorted(Fraction(v) for _, v in values)
    mid = len(ordered) // 2
    return (ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2), values


def m9_p_cap_s(fixed="unset", root=None):
    """M9 §1, §5, §8 step 4: P_cap,s as the amendment fixed it (M9_P_CAP_S), as (value, session name): a Fraction,
    or "missing"; (None, None) before it is fixed. The named session's records, in results/calibration/, must give
    the same value (p_cap_s_of): Stop if they do not, or if the constant cannot be read."""
    fixed = M9_P_CAP_S if fixed == "unset" else fixed
    if fixed is None:
        return None, None
    try:
        name, text = fixed
        value = "missing" if text == "missing" else Fraction(text)
    except (TypeError, ValueError, ZeroDivisionError):
        raise Stop(f"M9_P_CAP_S is {fixed!r}, not (a session's name, a decimal or \"missing\")") from None
    if not re.fullmatch(SESSION_NAME + P_CAP_S, str(name)) or (value != "missing" and value <= 0):
        raise Stop(f"M9_P_CAP_S is {fixed!r}: its session is named <UTC>_{P_CAP_S}, and its value is positive")
    session = (Path("results", "calibration") if root is None else Path(root)) / name
    if not (session / "runs.tsv").exists():
        raise Stop(f"{session}: the session of P_cap,s that M9_P_CAP_S names has no runs.tsv here")
    measured, _ = p_cap_s_of(session)
    if measured != value:
        raise Stop(f"M9_P_CAP_S gives P_cap,s as {text}, and {session}'s runs give "
                   f"{measured if measured == 'missing' else format(float(measured), '.6f')} (M9 §8 step 4)")
    return value, name


def m9_n30(p_cap_s):
    """M9 §1: n_30 = min(5, floor(0.8 x P_cap,s / 30)), the largest channel count at 30 fps that P_cap,s leaves
    unsaturated, and at most 5; 0 (the 30 fps point is not run) when P_cap,s is missing."""
    if p_cap_s == "missing":
        return 0
    return min(M9_AUX_MAX, math.floor(Fraction(4, 5) * Fraction(p_cap_s) / FPS["aux"]))


def m9_saturation(channels, condition, p_cap_s):
    """M9 §1, §5: a point's label for YOLOv8s: "unsaturated" if channels x inference fps <= 0.8 x P_cap,s,
    "saturated" if not, and "saturation unknown" when P_cap,s is missing."""
    if p_cap_s == "missing":
        return "saturation unknown"
    return "unsaturated" if channels * FPS[condition] <= Fraction(4, 5) * Fraction(p_cap_s) else "saturated"


def m9_rule3(phase, channels, condition, p_cap_s):
    """M9 §4: whether PROTOCOL §9.3's rule 3 judges a run with the YOLOv8s model: in the sweep, only at a point that
    is unsaturated for YOLOv8s; never with P_cap,s missing, and never in m9-check, whose runs with YOLOv8s are
    judged by rules 1, 2 and 4 (M9 §8 step 3)."""
    return phase == "m9_s" and p_cap_s is not None and m9_saturation(channels, condition, p_cap_s) == "unsaturated"


def m9_plan(p_cap_s, counts=None):
    """[(channels, condition, repetition, arms in run order)] of m9_s, in run order (M9 §4): two blocks, H1's point
    first, then the 30 fps point at n_30 channels if n_30 is not 0; within each block the repetitions 1 to 3 in
    M9_ORDER. counts (a smoke test's --counts) keeps the blocks with those channel counts."""
    blocks = [M9_H1_POINT] + ([(m9_n30(p_cap_s), "aux")] if m9_n30(p_cap_s) else [])
    return [(channels, condition, r, M9_ORDER[r]) for channels, condition in blocks
            if not counts or channels in counts for r in sorted(M9_ORDER)]


def m9_run_problems(phase, variant, run_kind, header, env, model_sha256):
    """(reasons, external) for a finished run of an M9 phase. header: its summary.csv header; env: its env.json as a
    dict, or None if it cannot be read; model_sha256: the SHA-256 its model must have (YOLOv8s's fixed one, or M1's
    YOLOv8n for m9-check's default run). A run whose header or env.json does not show its arm's options, its model's
    SHA-256 and the run kind is the setup's fault and stops the session (M9 §4)."""
    want = {"variant": variant, "stagger": "off", "post": "m1", "model_sha256": model_sha256, "run_kind": run_kind}
    shown = [f"its header says {k} {header.get(k)!r}, not {v!r}" for k, v in want.items() if header.get(k) != v]
    if env is None:
        shown.append("its env.json cannot be read")
    else:
        cores = env.get("cores", {})
        if (cores.get("pipeline"), cores.get("metrics_thread")) != ("cpu4-7", "cpu0"):
            shown.append(f"its env.json gives the pipeline {cores.get('pipeline')} and the metrics thread "
                         f"{cores.get('metrics_thread')}, not cpu4-7 and cpu0")
        if env.get("sampler", {}).get("stagger") is not False:
            shown.append(f"its env.json gives the sampler's stagger {env.get('sampler', {}).get('stagger')!r}")
        if env.get("queues", {}).get("K") != 2:
            shown.append(f"its env.json gives K {env.get('queues', {}).get('K')!r}")
    if shown:
        return ([f"the run does not show its options (M9 §1, §4): {'; '.join(shown)}"],
                "a run's options are not its arm's")
    return [], None


def sweep_plan(sweep, counts=None):
    """[(channels, repetition, variants in run order)] of a sweep, in run order. M6's and M7's orders are their own
    (M6 §4, M7 §4), without the arms that are not run."""
    all_counts, _, variants, _ = SWEEPS[sweep]
    registered = registered_orders(sweep)
    if registered is not None:  # M6 §4, M7 §4
        orders, not_run = registered
        return [(c, r, tuple(a for a in orders[r] if a not in not_run))
                for c in (counts or all_counts) for r in sorted(orders)]
    return [(c, r, variant_order(variants, r)) for c in channel_order(counts or all_counts)
            for r in range(1, SWEEP_REPETITIONS.get(sweep, REPETITIONS) + 1)]


def sweep_state(records, variants):
    """Which repetitions earlier sessions completed, and what the others need (§9.1, §9.3).

    records: the attempts of the sweep's earlier sessions, in order, as dicts with session, name,
    channels, repetition, variant, attempt (1, or 2 for the repeat of an invalid run) and valid.
    A run is final when it is valid or its repeat is invalid too (invalid x2). A repetition is complete
    when all its runs are final within one session. An incomplete one is redone at the start of the
    next session, all of its runs: a run whose last attempt, in any earlier session, was an invalid
    first one continues with its repeat (attempt 2); every other run starts again at attempt 1. Its
    earlier runs are kept, and are replaced. Returns (complete, pending): complete is a set of
    (channels, repetition); pending maps (channels, repetition) to ({variant: first attempt},
    [names of the runs it replaces]).
    """
    by_rep = {}
    for r in records:
        by_rep.setdefault((r["channels"], r["repetition"]), []).append(r)
    complete, pending = set(), {}
    for key, recs in by_rep.items():
        sessions = list(dict.fromkeys(r["session"] for r in recs))
        if any(all(any(r["variant"] == v and (r["valid"] or r["attempt"] == 2)
                       for r in recs if r["session"] == s) for v in variants) for s in sessions):
            complete.add(key)
            continue
        first = {}
        for v in variants:
            mine = [r for r in recs if r["variant"] == v]
            first[v] = 2 if mine and not mine[-1]["valid"] and mine[-1]["attempt"] == 1 else 1
        pending[key] = (first, [f"{r['session']}/{r['name']}" for r in recs])
    return complete, pending


def load_records(session_dirs, phases):
    """The attempts of a sweep's or of h3's sessions, in order, from their runs.tsv (see sweep_state
    and h3_trials). phases: the runs.tsv phases to read. An attempt in started.tsv without a row in
    runs.tsv was cut short by the session's death (a reboot): it counts as invalid (§9.3), with
    lost = True."""
    out = []
    for d in session_dirs:
        rows, started = [], []
        for name, target in (("runs.tsv", rows), ("started.tsv", started)):
            path = Path(d) / name
            if path.exists():
                with open(path, encoding="utf-8") as f:
                    target.extend(r for r in csv.DictReader(f, delimiter="\t") if r["phase"] in phases)
        done = {r["name"] for r in rows}
        rows += [dict(r, valid="0", passed="", lost="1") for r in started if r["name"] not in done]
        rows.sort(key=lambda r: (int(r["seq"]), int(r["attempt"])))
        for row in rows:
            out.append({"session": Path(d).name, "name": row["name"], "phase": row["phase"],
                        "channels": int(row["channels"]), "repetition": int(row["repetition"]),
                        "variant": row["variant"], "attempt": int(row["attempt"]),
                        "valid": row["valid"] == "1", "passed": row["passed"] == "1",
                        "lost": row.get("lost") == "1"})
    return out


def sustained(rows):
    """HYPOTHESES H3: every channel at >= 4.75 fps inference, with drift <= 1 s and no decoder drops."""
    return bool(rows) and all(float(r["inference_fps"]) >= SUSTAIN_FPS and float(r["drift_max_s"]) <= 1.0
                              and int(r["decoder_drops"]) == 0 for r in rows)


def h3_schedule(limit=LIMIT, start=H3_START, phases=H3_PHASES):
    """§10 for B and C as one schedule: a generator that yields each run as (variant, phase, channels,
    repetition, pair) and is sent whether it sustained. It returns {variant: confirmed n}. phases: the names of the
    search's and the confirmation's runs (H3's, or m8_cap's, M8_CAP_PHASES).

    - Search (step 1): one run per variant and step, B->C at odd steps and C->B at even ones while both
      search (step 4); up from min(8, L) while runs sustain, or down from it until one does.
    - Confirmation (step 2), in rounds: each variant still confirming needs 3 runs at n (if n >= 1)
      and 3 at n + 1 (if n < L) that it does not have yet. A round runs the counts in ascending order;
      at a count both need, the 6 runs are interleaved B->C, C->B, B->C, and each such pair is marked
      with pair = (channels, i), i = 1, 2, 3 (docs/notes/comparison.md: a pair is not split over
      sessions). Then each variant goes up, down or is confirmed, "up" first.
    The repetition is 1 for a search run and 1 to 3 for a confirmation run at its count.
    """
    start = min(start, limit)
    st = {v: {"next": start, "up": True, "n": 0, "done": False} for v in ("B", "C")}
    step = 1
    while not all(x["done"] for x in st.values()):
        for v in (("B", "C") if step % 2 else ("C", "B")):
            x = st[v]
            if x["done"]:
                continue
            c = x["next"]
            ok = yield (v, phases[0], c, 1, None)
            if ok:
                x["n"] = c
                x["done"] = not x["up"] or c >= limit
                x["next"] = c + 1
            elif x["up"] and c == start and c > 1:  # the start does not sustain: go down
                x["up"], x["next"] = False, c - 1
            elif not x["up"] and c > 1:
                x["next"] = c - 1
            else:
                x["done"] = True
        step += 1

    n = {v: st[v]["n"] for v in ("B", "C")}
    runs = {"B": {}, "C": {}}  # variant -> channels -> outcomes of its confirmation runs there
    confirming = ["B", "C"]
    while confirming:
        need = {}
        for v in confirming:
            for c in (n[v], n[v] + 1):
                if 1 <= c <= limit and c not in runs[v]:
                    need.setdefault(c, []).append(v)
        for c in sorted(need):
            if len(need[c]) == 2:
                for i in (1, 2, 3):
                    for v in (("B", "C") if i % 2 else ("C", "B")):
                        runs[v].setdefault(c, []).append((yield (v, phases[1], c, i, (c, i))))
            else:
                v = need[c][0]
                for i in (1, 2, 3):
                    runs[v].setdefault(c, []).append((yield (v, phases[1], c, i, None)))
        still = []
        for v in confirming:
            at_n = sum(runs[v][n[v]]) if n[v] >= 1 else None
            above = sum(runs[v][n[v] + 1]) if n[v] < limit else None
            if above is not None and above >= 2:
                n[v] += 1
                still.append(v)
            elif at_n is not None and at_n <= 1:
                n[v] -= 1
                still.append(v)
        confirming = still
    return n


def h3_trials(records):
    """The h3 runs of earlier sessions as trials: consecutive attempts of one run within a session.
    Each trial is a dict with session, names, variant, phase, channels, repetition, final (valid, or
    invalid x2) and sustained (False unless valid and passed)."""
    out = []
    for r in records:
        last = out[-1] if out else None
        key = (r["session"], r["variant"], r["phase"], r["channels"], r["repetition"])
        if last and not last["final"] and key == (last["session"], last["variant"], last["phase"],
                                                  last["channels"], last["repetition"]) and r["attempt"] == 2:
            t = last
        else:
            t = {"session": r["session"], "names": [], "variant": r["variant"], "phase": r["phase"],
                 "channels": r["channels"], "repetition": r["repetition"]}
            out.append(t)
        t["names"].append(f"{r['session']}/{r['name']}")
        t["final"] = r["valid"] or r["attempt"] == 2
        t["sustained"] = r["valid"] and r["passed"]
    return out


def h3_replay(trials, limit=LIMIT, start=H3_START, phases=H3_PHASES):
    """Replays earlier sessions' trials through h3_schedule. Returns (schedule, next run or None, n or
    None, continued, replaced): continued maps a run (variant, phase, channels, repetition) to 2 when
    its next attempt is the repeat of an earlier session's invalid first attempt; replaced lists, per
    such run, the earlier runs it replaces. A pair's first run whose partner did not finish in the same
    session is replaced; an unfinished partner continues with its repeat (§9.1, §9.3). phases: as
    h3_schedule's."""
    gen = h3_schedule(limit, start, phases)
    nxt, n = next(gen), None
    continued, replaced = {}, {}
    i = 0
    while i < len(trials):
        t = trials[i]
        if nxt is None or (t["variant"], t["phase"], t["channels"], t["repetition"]) != nxt[:4]:
            raise Stop(f"h3 records out of §10's order at {t['names'][0]}: expected {nxt and nxt[:4]}")
        key = nxt[:4]
        if not t["final"]:  # the session ended before the repeat: the next session repeats it
            continued[key] = 2
            replaced.setdefault(key, []).extend(t["names"])
            i += 1
            continue
        pair = nxt[4]
        if pair is not None and pair_first(nxt):
            partner = trials[i + 1] if i + 1 < len(trials) else None
            if partner is None or partner["session"] != t["session"] or not partner["final"]:
                replaced.setdefault(key, []).extend(t["names"])
                continued.pop(key, None)
                if partner is not None and partner["session"] == t["session"]:  # unfinished partner
                    pkey = (partner["variant"], partner["phase"], partner["channels"], partner["repetition"])
                    continued[pkey] = 2
                    replaced.setdefault(pkey, []).extend(partner["names"])
                    i += 2
                else:
                    i += 1
                continue
        continued.pop(key, None)  # this run is done: nothing of it is left to repeat or to replace
        replaced.pop(key, None)
        t["counted"] = True  # for tools/m1_report.py: the trials whose outcome the schedule took
        try:
            nxt = gen.send(t["sustained"])
        except StopIteration as e:
            nxt, n = None, e.value
        i += 1
    return gen, nxt, n, continued, replaced


def pair_first(run):
    """Whether run, a confirmation run with a pair mark, is the first of its pair: B's at i = 1 and 3,
    C's at i = 2."""
    return run[0] == ("B" if run[3] % 2 else "C")


def proc_stat_nonidle(text):
    """{cpu: non-idle time in ticks} from /proc/stat: user + nice + system + irq + softirq + steal,
    as bench_main counts it (§7.2)."""
    out = {}
    for line in text.splitlines():
        f = line.split()
        if f and f[0].startswith("cpu") and f[0] != "cpu":
            v = [int(x) for x in f[1:9]]
            out[int(f[0][3:])] = v[0] + v[1] + v[2] + v[5] + v[6] + v[7]
    return out


def schedstat_run_ns(text):
    """(version, {cpu: rq_cpu_time in ns}) from /proc/schedstat: the 7th number after the label of each
    cpu<N> line, as bench_main reads it (M2 §3.2). Domain lines and the others are skipped."""
    version, out = "unknown", {}
    for line in text.splitlines():
        f = line.split()
        if len(f) == 2 and f[0] == "version":
            version = f[1]
        elif len(f) >= 8 and re.fullmatch(r"cpu\d+", f[0]):
            out[int(f[0][3:])] = int(f[7])
    return version, out


def idle_rows(before, after, tick_s, prefix="system"):
    """§7.2's idle baseline as rows named like bench_main's summary: per CPU, per cluster and total.
    tick_s: seconds per count; prefix "schedstat" for /proc/schedstat's ns (M2 §3.2)."""
    d = {c: (after[c] - before[c]) * tick_s for c in sorted(after) if c in before}
    rows = [(f"{prefix}_cpu{c}_s", f"{v:.3f}") for c, v in d.items()]
    for name, cpus in (("0-3", range(0, 4)), ("4-5", range(4, 6)), ("6-7", range(6, 8))):
        rows.append((f"{prefix}_cpu{name}_s", f"{sum(d.get(c, 0.0) for c in cpus):.3f}"))
    rows.append((f"{prefix}_cpu_total_s", f"{sum(d.values()):.3f}"))
    return rows


def schedstat_rows(before, after):
    """M2 §3.2's idle baseline from /proc/schedstat's text at the two moments: the version, then rows as
    idle_rows gives them. None for either text (no /proc/schedstat) gives no rows."""
    if before is None or after is None:
        return []
    (version, b), (_, a) = schedstat_run_ns(before), schedstat_run_ns(after)
    return [("schedstat_version", version)] + idle_rows(b, a, 1e-9, "schedstat")


def registration_rows(text):
    """{stage: (tag commit, Release created_at)} from the Registration table of docs/notes/env.md, for the
    rows that have both."""
    out, section = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        m = re.match(r"^\|\s*\[?`([^`]+)`\]?(?:\([^)]*\))?\s*\|\s*`([0-9a-f]{40})`\s*\|"
                     r"\s*(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\s*\|\s*$", line)
        if section == "Registration" and m:
            out[m.group(1)] = (m.group(2), m.group(3))
    return out


def registration_commits(text):
    """{stage: tag commit} of registration_rows."""
    return {k: commit for k, (commit, _) in registration_rows(text).items()}


def loops_in_window(duration_s, warmup, window):
    """Loop points of a video of duration_s that fall inside the window."""
    return math.floor((warmup + window) / duration_s) - math.floor(warmup / duration_s)


# ---------------------------------------------------------------- the session

def inventory_diff(now, reference):
    """None if the inventory equals the reference, else a unified diff from the reference to it."""
    if now == reference:
        return None
    return "".join(difflib.unified_diff(reference.splitlines(True), now.splitlines(True),
                                        INVENTORY, "inventory.txt"))


def pc_binary_problems(sha256sum_output):
    """The problems with sha256sum's output for the PC's binaries, in the order of PC_BINARIES."""
    hashes = [line.split()[0] for line in sha256sum_output.splitlines() if line.strip()]
    if len(hashes) != len(PC_BINARIES):
        return ["cannot hash the stream PC's binaries: " + sha256sum_output.strip()[-200:]]
    return [f"the stream PC's {name} has SHA-256 {got}, A10 fixes {want}"
            for (name, want), got in zip(PC_BINARIES.items(), hashes) if got != want]


def durable(f):
    """Flushes f to the disk, so that a reboot does not lose what was written."""
    f.flush()
    os.fsync(f.fileno())


def video_problems(assignment_tsv, expected):
    """The server's assignment.tsv (channel, video, SHA-256) against the expected {video name: SHA-256}."""
    problems = []
    for line in assignment_tsv.splitlines():
        f = line.split("\t")
        if len(f) != 3:
            problems.append(f"bad line in the server's assignment.tsv: {line!r}")
            continue
        name = Path(f[1]).name
        if name not in expected:
            problems.append(f"{f[0]} serves {name}, which is not in the set")
        elif f[2] != expected[name]:
            problems.append(f"{f[0]} serves {name} with SHA-256 {f[2]}, the set has {expected[name]}")
    if not assignment_tsv.strip():
        return ["the server's assignment.tsv is empty"]
    served = {Path(line.split("\t")[1]).name for line in assignment_tsv.splitlines() if line.count("\t") == 2}
    return problems + [f"no channel serves {name}" for name in sorted(set(expected) - served)]


def keyed(text):
    return {k: v for k, _, v in (line.partition(": ") for line in text.splitlines()) if v}


def read_optional(path):
    """The text of path, or None if it cannot be read (/proc/schedstat needs CONFIG_SCHED_INFO, M2 §3.2)."""
    try:
        return Path(path).read_text()
    except OSError:
        return None


def optional_rows(path):
    """The table rows of a results CSV (read_csv), or None if it cannot be read."""
    try:
        return read_csv(path)[1]
    except (OSError, UnicodeDecodeError, csv.Error):
        return None


def run_env(run_dir):
    """A run's env.json as a dict, or None if it cannot be read (M6 §1, M7 §1: it names the run's arm)."""
    try:
        return json.loads((Path(run_dir) / "env.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Outcome:
    def __init__(self):
        self.reasons, self.warnings = [], []
        self.external = None  # an external failure that stops the session
        self.code = None
        self.trip_samples = ""
        self.offset_ms = ""
        self.snapshots = ""  # M7 §4: whether its snapshots are there and complete (snapshots_state), never a reason


class Session:
    def __init__(self, args):
        self.args = args
        self.out = Path(args.out)
        if self.out.exists() and any(self.out.iterdir()):
            raise Stop(f"{self.out} is not empty: every earlier run is kept (PROTOCOL §9.3)")
        for k in ("COOLING", "AMBIENT_C"):
            if not os.environ.get(k):
                raise Stop(f"set {k} (PROTOCOL §2)")
        for f in ("build/bench_main", "build/CMakeCache.txt", ASSIGNMENT, MANIFEST, INVENTORY):
            if not Path(f).exists():
                raise Stop(f"no {f}")
        if hashlib.sha256(Path(INVENTORY).read_bytes()).hexdigest() != INVENTORY_SHA256:
            raise Stop(f"{INVENTORY} is not the file A10 fixes (SHA-256 {INVENTORY_SHA256})")
        self.out.mkdir(parents=True, exist_ok=True)
        self.log = open(self.out / "session.log", "a", encoding="utf-8")
        self.seq = 0
        self.server_dir = None
        self.server_launched = False
        self.launcher_pid = None
        self.server_started = False
        self.freeze_m3 = "none"  # start() sets freeze-m3's commit for an m3 session (M3 §4)
        self.freeze_m6 = "none"  # start() sets freeze-m6's commit for an M6 session; none before it (M6 §8)
        self.freeze_m7 = "none"  # start() sets freeze-m7's commit for an M7 sweep; m7-check passes none (M7 §8)
        self.freeze_m8 = "none"  # start() sets freeze-m8's commit for an M8 sweep; m8-check passes none (M8 §8)
        self.freeze_m9 = "none"  # start() sets freeze-m9's commit for M9's sweep; m9-check passes none (M9 §8)
        self.m9_p_cap = None  # M9 §4: P_cap,s for rule 3 in m9_s (main sets it); None applies rule 3 to no run
        self.m9_model = None  # M9 §1: the YOLOv8s model's fixed SHA-256 (main sets it for an M9 session)
        self.m9_p_cap_session = None  # the session of P_cap,s that M9_P_CAP_S names
        self.created = dt.datetime.now(dt.timezone.utc)  # M8 §4: where sshd.txt starts if the session never idled
        self.idle_start = None  # M8 §4: when the idle period began, where sshd.txt starts
        self.snapshot_proc = None  # M7 §4: build/m7_idle_snapshot while it runs in the idle period
        self.idle_snapshot = "not taken"  # M7 §4: what result.csv records of the idle pair
        self.last_end = None
        self.invalid_x2 = []
        self.run_header = None  # the first run's header, for result.csv
        self.freeze_m2 = self.freeze_m4 = "none"  # start() reads them (session_freezes)
        self.labels, self.calib = {}, None  # M4 §3.2: {arm: saturation label}, and the session they come from
        self.arm_headers = {}  # M4: each arm's first run header, for result.csv
        self.runs = open(self.out / "runs.tsv", "w", encoding="utf-8")
        self.runs.write("seq\tname\tphase\tvariant\tchannels\tcondition\trepetition\tattempt\texit\tvalid\t"
                        "passed\treasons\twarnings\ttrip_samples\tgate_soc_mc\tclock_offset_ms\tstart_utc\tend_utc\t"
                        "replaces" + ("\tsnapshots" if m7_session(args) else "") + "\n")  # M7 §4: snapshots
        self.started = open(self.out / "started.tsv", "w", encoding="utf-8")
        self.started.write("seq\tname\tphase\tvariant\tchannels\tcondition\trepetition\tattempt\tstart_utc\n")
        for f in (self.runs, self.started):
            durable(f)

    def say(self, msg):
        line = f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}"
        try:
            print(line, flush=True)
        except OSError:  # no terminal any more; session.log keeps the line
            pass
        self.log.write(line + "\n")
        self.log.flush()

    def sh(self, cmd, out_file, timeout=120, err_file=None):
        """Runs cmd with its output in out_file, and its error output there too or in err_file."""
        try:
            with open(out_file, "w", encoding="utf-8") as f:
                if err_file is None:
                    return subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, text=True,
                                          timeout=timeout).returncode
                with open(err_file, "w", encoding="utf-8") as e:
                    return subprocess.run(cmd, stdout=f, stderr=e, text=True, timeout=timeout).returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Stop(f"{cmd[0]}: {e}") from None

    def pc(self, command, stdin=None, timeout=60, tries=3):
        """Runs a command on the stream PC; read-only commands are tried up to 3 times."""
        error = ""
        for k in range(tries):
            try:
                r = subprocess.run(SSH + [command], input=stdin, capture_output=True, text=True, timeout=timeout)
                if r.returncode == 0:
                    return r.stdout
                error = r.stderr.strip()[-300:] or f"exit {r.returncode}"
            except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as e:
                error = str(e)
            if k + 1 < tries:
                time.sleep(5 * (k + 1))
        raise Stop(f"stream PC: `{command[:80]}` failed: {error}")

    def soc(self):
        for z in Path("/sys/class/thermal").glob("thermal_zone*"):
            if (z / "type").read_text().strip() == "soc-thermal":
                v = (z / "temp").read_text().strip()
                if not v.isdigit():
                    raise Stop(f"cannot read {z}/temp")
                return int(v)
        raise Stop("no soc-thermal zone")

    def clock_offset(self):
        """(PC clock minus board clock, round trip) in seconds: of 5 exchanges over one open SSH
        connection, the one with the shortest round trip, whose midpoint is then closest to the
        moment the PC read its clock. The connection's setup is not timed."""
        p = None
        try:
            p = subprocess.Popen(SSH + ["while read -r x; do date -u +%s.%N; done"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
            best = None
            for k in range(6):
                t0 = time.time()
                p.stdin.write("x\n")
                p.stdin.flush()
                if not select.select([p.stdout], [], [], 20)[0]:
                    raise Stop("the PC did not answer the clock exchange")
                line = p.stdout.readline()
                t1 = time.time()
                if not line.strip():
                    raise Stop("the clock exchange with the PC ended")
                pc_now = float(line)  # also for the first answer: anything else would shift every pair
                if k == 0:
                    continue  # the first answer waits for the connection's setup
                offset, rtt = pc_now - (t0 + t1) / 2, t1 - t0
                if best is None or rtt < best[1]:
                    best = (offset, rtt)
            return best
        except (OSError, ValueError) as e:
            raise Stop(f"clock exchange with the PC: {e}") from None
        finally:
            if p:
                p.kill()
                p.wait()

    def server_alive(self):
        """The server process runs and listens on its RTSP port. The SSH call itself goes over the
        wired link, so it checks the link too. (A TCP probe from the board would show in the
        server's log as a reader connection.)"""
        try:
            self.pc(f"kill -0 \"$(cat ~/{PC_REPO}/stream-server/mediamtx.pid)\" && ss -ltn | grep -q ':{RTSP_PORT} '",
                    tries=2)
            return True
        except Interrupted:
            raise
        except Stop:
            return False

    # -- start and end

    def start(self):
        a = self.args
        if self.sh(["tools/inventory.sh"], self.out / "inventory.txt", err_file=self.out / "inventory.err") != 0:
            raise Stop("inventory.sh failed: see inventory.err")
        now, reference = (self.out / "inventory.txt").read_text(), Path(INVENTORY).read_text()
        diff = inventory_diff(now, reference)
        if diff:
            (self.out / "inventory.diff").write_text(diff)
        if m3_session(a):  # M3 §6: every package and its version, to compare the board before and after its reset
            with open(self.out / "dpkg.tsv", "w", encoding="utf-8") as f:
                subprocess.run(["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${db:Status-Abbrev}\n"],
                               stdout=f, check=False)
        if diff and (m3_session(a) or m6_session(a) or m7_session(a) or m8_session(a)
                     or m9_session(a)):  # M3 §4, M6-M9 §4:
            problems = m3_inventory_problems(now, reference)  # only the pinned keys stop it; the rest is recorded
            if problems:
                (self.out / "inventory_pinned.txt").write_text("".join(f"{p}\n" for p in problems))
                raise Stop(f"a key that M3 §4 pins differs from {INVENTORY}: " + "; ".join(problems))
            self.say(f"the inventory differs from {INVENTORY} in lines that M3 §4 does not pin: see inventory.diff")
        elif diff:
            raise Stop(f"the board's software, build or model differs from {INVENTORY} (A10): see inventory.diff")
        if self.sh(["tools/set_perf_mode.sh"], self.out / "perf_mode.txt") != 0:
            raise Stop("set_perf_mode.sh failed: " + (self.out / "perf_mode.txt").read_text())
        self.fixed = {k: int(v) for k, v in keyed((self.out / "perf_mode.txt").read_text()).items()}
        if self.sh(["tools/collect_env.sh"], self.out / "env.txt") != 0:
            raise Stop("collect_env.sh failed")
        env = (self.out / "env.txt").read_text()
        self.trips = {m.group(1): int(m.group(2)) for m in
                      re.finditer(r"^thermal_(\S+): temp_mc=-?\d+ trip0_mc=(\d+)", env, re.M)}
        if "soc-thermal" not in self.trips:
            raise Stop("env.txt has no trip point for soc-thermal")
        self.code_commit = build_commit()
        self.freeze_m2, self.freeze_m4 = session_freezes(a)
        self.freeze_m3 = freeze_m3_commit() if m3_session(a) else "none"  # M3 §4; none before it (smoke tests)
        self.freeze_m6 = registered_commit("freeze-m6") if m6_session(a) else "none"  # M6 §8; none before it
        # M7 §8: a sweep's runs pass freeze-m7's commit (none before it: smoke tests); m7-check's pass none
        self.freeze_m7 = registered_commit("freeze-m7") if is_m7(getattr(a, "sweep", None)) else "none"
        # M8 §8: a sweep's runs pass freeze-m8's commit (none before it: smoke tests); m8-check's pass none
        self.freeze_m8 = registered_commit("freeze-m8") if is_m8(getattr(a, "sweep", None)) else "none"
        # M9 §8: the sweep's runs pass freeze-m9's commit (none before it: smoke tests); m9-check's pass none
        self.freeze_m9 = registered_commit("freeze-m9") if is_m9(getattr(a, "sweep", None)) else "none"
        self.start_server()
        self.idle_start = dt.datetime.now(dt.timezone.utc)
        self.say(f"idle for {a.idle_s} s")
        temps = []
        from_s = max(0, a.idle_s - IDLE_BASELINE_S)  # §7.2's idle baseline: the idle period's last 120 s
        snapshot_at = idle_snapshot_second(a.idle_s) if m7_session(a) else None  # M7 §4: the idle pair
        if m7_session(a) and snapshot_at is None:
            self.idle_snapshot = f"not taken: an idle period of {a.idle_s} s cannot hold it before the idle baseline"
            self.say(f"idle pair of snapshots (M7 §4): {self.idle_snapshot}")
        for i in range(a.idle_s):
            if i == snapshot_at:
                self.start_idle_snapshot()
            if i == from_s:
                self.finish_idle_snapshot()
                self.idle = [dt.datetime.now(dt.timezone.utc), time.monotonic(), Path("/proc/stat").read_text(),
                             read_optional("/proc/schedstat")]  # M2 §3.2
            time.sleep(1)
            if i >= a.idle_s - 60:
                temps.append(self.soc())
        self.idle += [time.monotonic(), Path("/proc/stat").read_text(), read_optional("/proc/schedstat")]
        self.baseline = sum(temps) // len(temps)
        (self.out / "baseline.txt").write_text(f"idle_s: {a.idle_s}\nsoc_thermal_baseline_mc: {self.baseline}\n")
        self.say(f"soc-thermal baseline {self.baseline} m°C")
        self.last_end = time.monotonic() - a.gate_s  # no bench ran during the idle period

    def start_idle_snapshot(self):
        """M7 §4: starts the idle pair of snapshots (build/m7_idle_snapshot), which reads what the idle board does in a
        span like a run's, into idle_snapshot/. A failure is recorded, and the session goes on: snapshots do not
        decide validity (M7 §4)."""
        cmd = idle_snapshot_command(self.out / "idle_snapshot", self.run_kind, self.freeze_m7)
        self.say(f"idle pair of snapshots (M7 §4): {' '.join(cmd)}")
        try:
            with open(self.out / "idle_snapshot.log", "w", encoding="utf-8") as log:
                self.snapshot_proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        except OSError as e:
            self.idle_snapshot = f"failed: {e}"
            self.say(f"idle pair of snapshots: {self.idle_snapshot}")

    def finish_idle_snapshot(self):
        """M7 §4: records how the idle pair of snapshots ended, before the idle baseline begins. One that still runs
        then is stopped, so that no baseline holds its reads."""
        p, self.snapshot_proc = self.snapshot_proc, None
        if p is None:
            return
        code = p.poll()
        if code is None:
            p.kill()
            p.wait()
            self.idle_snapshot = ("failed: it still ran when the idle baseline began, and was stopped "
                                  "(idle_snapshot.log)")
        elif code != 0:
            self.idle_snapshot = f"failed: exit {code} (idle_snapshot.log)"
        else:
            self.idle_snapshot = snapshots_state(self.out / "idle_snapshot")
        self.say(f"idle pair of snapshots: {self.idle_snapshot}")

    def start_server(self):
        self.say("starting the stream server")
        if m8_session(self.args) or m9_session(self.args):  # M8 §4, M9 §4: an earlier session's marker is removed
            # before the server starts
            self.pc(f"rm -f ~/{PC_REPO}/stream-server/{SESSION_DONE}")
        pid = f"~/{PC_REPO}/stream-server/mediamtx.pid"
        if self.pc(f"test -f {pid} && kill -0 \"$(cat {pid})\" 2>/dev/null && echo running || true").strip():
            raise Stop("a stream server is already running on the PC; stop it first")
        # publish.sh runs the ffmpeg on the PATH of these SSH commands.
        binaries = self.pc(f"sha256sum ~/{PC_REPO}/stream-server/mediamtx \"$(command -v ffmpeg)\"")
        problems = pc_binary_problems(binaries)
        if problems:
            raise Stop("; ".join(problems))
        self.pc(f"cat > ~/{PC_REPO}/stream-server/session_assignment.txt",
                stdin=Path(ASSIGNMENT).read_text(encoding="utf-8"), tries=1)
        # setsid makes the launcher the leader of its own process group, so end() can stop everything
        # it started, even a server that never reported its log directory.
        out = self.pc(f"cd ~/{PC_VIDEOS}; TZ=UTC setsid nohup systemd-inhibit --what=sleep:idle:handle-lid-switch "
                      f"--who=rk3588s-bench --why='RTSP server for a measurement session' --mode=block "
                      f"~/{PC_REPO}/stream-server/publish.sh ~/{PC_REPO}/stream-server/session_assignment.txt "
                      f"> ~/{PC_REPO}/stream-server/publish.out 2>&1 < /dev/null & echo $!", tries=1)
        self.server_launched = True
        self.launcher_pid = int(out.strip())
        for _ in range(90):
            time.sleep(1)
            out = self.pc(f"cat ~/{PC_REPO}/stream-server/publish.out")
            m = re.search(r"channels, logs in (\S+)", out)
            if m:
                self.server_started = True
                if "listeners on :8554" in self.pc(f"cat {m.group(1)}/mediamtx.log 2>/dev/null || true"):
                    self.server_dir = m.group(1)
                    break
            elif out.strip():
                raise Stop("publish.sh: " + out.strip()[-300:])
        else:
            raise Stop("the stream server did not start")
        offset, rtt = self.clock_offset()
        info = {
            "log_dir": self.server_dir,
            "log_time_zone": "UTC (TZ=UTC)",
            "clock_offset_s": f"{offset:.4f} (PC minus board; round trip of the exchange {rtt:.4f} s)",
            "pc_ntp_synchronized": self.pc("timedatectl show -p NTPSynchronized --value").strip(),
            "pc_repo_commit": self.pc(f"git -C ~/{PC_REPO} rev-parse HEAD").strip(),
            "pc_repo_status": self.pc(f"git -C ~/{PC_REPO} status --porcelain -- stream-server | grep -v "
                                      f"'session_assignment.txt\\|publish.out' || true").strip() or "clean",
            "pc_sha256": " ".join(self.pc(f"cd ~/{PC_REPO}/stream-server && sha256sum mediamtx.yml publish.sh "
                                          f"mediamtx").split()),
            "pc_versions": " | ".join(self.pc(f"cat {self.server_dir}/versions.txt").splitlines()),
            "pc_binaries_sha256": " ".join(binaries.split()),
        }
        (self.out / "server.txt").write_text("".join(f"{k}: {v}\n" for k, v in info.items()))
        if VIDEO_SHA256:
            problems = video_problems(self.pc(f"cat {self.server_dir}/assignment.tsv"), VIDEO_SHA256)
            if problems:
                raise Stop("; ".join(problems[:5]))
        problem = clock_problem(offset)
        if problem:
            raise Stop(problem)
        self.say(f"stream server up, logs in {self.server_dir}, clock offset {offset * 1000:.1f} ms")

    def end(self):
        # A second signal must not cut the cleanup short.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        if self.snapshot_proc is not None and self.snapshot_proc.poll() is None:  # the session stopped in its idle
            self.snapshot_proc.kill()  # period (M7 §4)
            self.snapshot_proc.wait()
            self.say("stopped the idle pair of snapshots")
        if self.server_launched:
            self.say("stopping the stream server")
            steps = []
            if self.server_started:  # mediamtx first, so that it stops its publishers itself
                steps.append(("stop", lambda: self.pc(
                    f"kill \"$(cat ~/{PC_REPO}/stream-server/mediamtx.pid)\"; sleep 2; "
                    f"! kill -0 \"$(cat ~/{PC_REPO}/stream-server/mediamtx.pid)\" 2>/dev/null", tries=1)))
            # Then whatever is left of the launcher's process group (a server still starting, the inhibitor).
            steps.append(("stop the launcher's process group", lambda: self.pc(
                f"kill -- -{self.launcher_pid} 2>/dev/null; sleep 2; ! kill -0 -- -{self.launcher_pid} 2>/dev/null",
                tries=1)))
            if self.server_dir:
                (self.out / "server").mkdir(exist_ok=True)
                for name in ("mediamtx.log", "assignment.tsv", "versions.txt", "console.log"):
                    steps.append((name, lambda n=name: (self.out / "server" / n).write_text(
                        self.pc(f"cat {self.server_dir}/{n}"))))
            steps.append(("publish.out", lambda: (self.out / "publish.out").write_text(
                self.pc(f"cat ~/{PC_REPO}/stream-server/publish.out"))))
            for what, step in steps:
                try:
                    step()
                except Exception as e:  # keep going: every step that can still work should
                    self.say(f"could not {what}: {e}")
        try:
            self.sh(["tools/collect_env.sh"], self.out / "env_end.txt")
        except Stop as e:
            self.say(f"collect_env.sh at the end: {e}")
        if m8_session(self.args) or m9_session(self.args):  # M8 §4, M9 §4: after the server's logs and the
            # environment, sshd.txt, then the marker
            self.write_sshd()
            self.write_session_done()

    def write_sshd(self):
        """M8 §4: sshd.txt, the board's journal lines of its SSH server from the start of the idle period (or of the
        session, if it stopped before its idle period) to now, after three header lines: the command, and the span."""
        since, until = self.idle_start or self.created, dt.datetime.now(dt.timezone.utc)
        cmd = sshd_command(since, until)
        try:
            with open(self.out / "sshd.txt", "w", encoding="utf-8") as f:
                f.write(f"# command: {' '.join(cmd)}\n# since_utc: {since:%Y-%m-%dT%H:%M:%SZ}\n"
                        f"# until_utc: {until:%Y-%m-%dT%H:%M:%SZ}\n")
                f.flush()
                code = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, text=True, timeout=120).returncode
            if code != 0:
                self.say(f"sshd.txt: {cmd[0]} exited {code}")
        except (OSError, subprocess.TimeoutExpired) as e:
            self.say(f"could not write sshd.txt: {e}")

    def write_session_done(self):
        """M8 §4: the very last step of an M8 session's end, the file session_done on the stream PC, next to
        stream-server/mediamtx.pid, with the session's name and the UTC time. The operator connects to the board only
        after reading one that names the session."""
        text = f"session: {self.out.name}\ntime_utc: {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}\n"
        self.say(f"the session ends: writing {SESSION_DONE} on the stream PC (M8 §4)")
        try:
            self.pc(f"cat > ~/{PC_REPO}/stream-server/{SESSION_DONE}", stdin=text)
        except Stop as e:
            self.say(f"could not write {SESSION_DONE} on the stream PC: {e}")

    # -- runs

    def gate(self):
        while True:
            temp = self.soc()
            since = time.monotonic() - self.last_end
            if since >= SESSION_END_S:
                raise Stop("no run for 30 minutes: the session has ended (PROTOCOL §2)")
            if temp <= self.baseline + GATE_MC and since >= self.args.gate_s:
                return temp
            time.sleep(1)

    def console_size(self):
        return int(self.pc(f"stat -c %s {self.server_dir}/console.log").strip())

    def attempt(self, name, phase, variant, channels, condition, run_kind, repetition, source, attempt_no=1):
        """One bench run, judged. Returns (Outcome, run directory, gate temperature, start, end)."""
        a, o = self.args, Outcome()
        temp = self.gate()
        if not self.server_alive():
            raise Stop("the stream server is down (external failure, PROTOCOL §9.3)")
        if self.sh(["tools/collect_env.sh"], self.out / f"{name}.env.txt") != 0:
            raise Stop("collect_env.sh failed")
        console_before = self.console_size()
        run_dir = self.out / name
        cmd = ["./build/bench_main", *bench_args(variant, phase), "--channels", str(channels), "--source", source,
               "--condition", condition, "--warmup", str(a.warmup), "--duration", str(a.duration),
               "--run-kind", run_kind, "--repetition", str(repetition), "--freeze-commit", FREEZE_M1_COMMIT,
               *(["--freeze-m2-commit", self.freeze_m2] if is_m2(phase) else []),  # M2 §5.1; M1's as before
               *(["--freeze-m4-commit", self.freeze_m4] if m4_phase(phase) else []),  # M4 §4
               *(["--freeze-m3-commit", self.freeze_m3] if is_m3(phase) else []),  # M3 §4
               *(["--freeze-m6-commit", self.freeze_m6] if phase in M6_PHASES else []),  # M6 §8
               *(["--freeze-m7-commit", self.freeze_m7] if phase in M7_PHASES else []),  # M7 §8
               *(["--freeze-m8-commit", self.freeze_m8] if phase in M8_PHASES else []),  # M8 §8
               *(["--freeze-m9-commit", self.freeze_m9] if phase in M9_PHASES else []),  # M9 §8
               "--out", str(run_dir)]
        start = dt.datetime.now(dt.timezone.utc)
        # Just before the bench, after the gate and the checks: if the session dies during the run,
        # the next session still knows of it; a run that never started leaves no row.
        self.started.write("\t".join(map(str, [self.seq, name, phase, variant, channels, condition, repetition,
                                               attempt_no, f"{start:%Y-%m-%dT%H:%M:%SZ}"])) + "\n")
        durable(self.started)
        self.say(f"{name}: {variant}, {channels} ch, {condition}")
        try:
            o.code = self.sh(cmd, self.out / f"{name}.log", timeout=a.warmup + a.duration + 180)
        except Interrupted as e:  # subprocess.run has killed the bench
            o.code = "interrupted"
            o.reasons.append(f"stopped by the operator ({e})")
            o.external = "stopped by the operator"
            self.last_end = time.monotonic()
            return o, run_dir, temp, start, dt.datetime.now(dt.timezone.utc)
        except Stop as e:
            o.code = f"failed: {e}"
        self.last_end = time.monotonic()
        end = dt.datetime.now(dt.timezone.utc)
        try:
            self.judge(o, run_dir, phase, variant, channels, condition, start, end, console_before, run_kind)
        except Interrupted as e:
            o.reasons.append(f"stopped by the operator before the run was judged ({e})")
            o.external = "stopped by the operator"
        return o, run_dir, temp, start, end

    def judge(self, o, run_dir, phase, variant, channels, condition, start, end, console_before, run_kind=None):
        """Fills o for a finished bench run (§9.3). run_kind: the one the run was started with, which an M8 run's
        header must show (M8 §4); None does not check it."""
        a = self.args
        made = run_dir.exists()  # bench_main makes it once its options pass (M4: m4_rule_problem)
        # The server's side: alive, its log lines and its publishers' output, kept with every run.
        alive = self.server_alive()
        lines = None
        try:
            offset, _ = self.clock_offset()
            o.offset_ms = f"{offset * 1000:.1f}"
            problem = clock_problem(offset)
            if problem:
                o.reasons.append(problem + " (external failure)")
                o.external = problem
            lines = parse_server_log(self.pc(f"cat {self.server_dir}/mediamtx.log"))
            run_dir.mkdir(exist_ok=True)
            lo, hi = start - dt.timedelta(seconds=2), end + dt.timedelta(seconds=2)
            (run_dir / "server.log").write_text("".join(raw + "\n" for t, _, _, raw in lines if lo <= t <= hi))
            added = self.pc(f"tail -c +{console_before + 1} {self.server_dir}/console.log")
            published = [l for l in added.splitlines() if not LOG_LINE.match(l)]  # mediamtx's own lines repeat its log
            if published:
                (run_dir / "server_console.txt").write_text("\n".join(published) + "\n")
                o.warnings.append(f"{len(published)} lines of publisher output")
        except Interrupted:
            raise
        except Stop as e:  # infrastructure, not an outcome: stop rather than count a repeat
            o.reasons.append(f"server log unavailable: {e} (external failure)")
            o.external = o.external or "the server's log could not be read"
        if not alive:
            o.reasons.append("stream server down after the run (external failure)")
            o.external = o.external or "the stream server is down"
        if phase in M7_PHASES:  # M7 §4: recorded with every attempt, valid or not; never a reason
            o.snapshots = "off" if phase == "m7_default" else snapshots_state(run_dir)

        summary_path, channels_path = run_dir / "summary.csv", run_dir / "channels.csv"
        if o.code != 0 or not summary_path.exists() or not channels_path.exists():  # rule 2
            o.reasons.append(f"bench exit {o.code}")
            if (m4_phase(phase) or phase in M6_PHASES + M7_PHASES + M8_PHASES + M9_PHASES) and not made \
                    and o.code != 0:  # it refused the run: the setup's fault
                o.reasons[-1] += " before it made its directory: it refused the run's options (see its log)"
                o.external = o.external or ("bench_main refused an M4 run's options" if m4_phase(phase) else
                                            "bench_main refused an M6 run's options" if phase in M6_PHASES else
                                            "bench_main refused an M7 run's options" if phase in M7_PHASES else
                                            "bench_main refused an M9 run's options" if phase in M9_PHASES else
                                            "bench_main refused an M8 run's options")
        else:
            header, rows = read_csv(summary_path)
            self.run_header = self.run_header or header
            if m4_phase(phase):  # M4 §1, §3.2: the run is its arm's; anything else is the setup's fault
                want = (M4_MODELS[variant][1], arm_post(variant))
                got = (header.get("model_sha256"), header.get("post"))
                if got != want:
                    o.reasons.append(f"the run has model {got[0]} with post-processing {got[1]}, not arm {variant}'s "
                                     f"{want[0]} with {want[1]} (M4 §1)")
                    o.external = "a run's model or post-processing is not its arm's"
                    return
                self.arm_headers.setdefault(variant, header)
            if phase in M6_PHASES:  # M6 §1: the run is its arm's; M6 §4: rule 5 for Cpf
                reasons, external = m6_run_problems(variant, run_env(run_dir), read_csv(run_dir / "threads.csv")[1])
                o.reasons += reasons
                if external:
                    o.external = external
                    return
            if phase in M7_PHASES:  # M7 §1: the run is its arm's; M7 §4: rule 5 for the counted arms
                threads, counters = [], None
                if variant in M7_COUNTED:
                    threads, counters = optional_rows(run_dir / "threads.csv") or [], \
                        optional_rows(run_dir / "counters.csv")
                reasons, external = m7_run_problems(phase, variant, run_env(run_dir), threads, counters)
                o.reasons += reasons
                if external:
                    o.external = external
                    return
            if phase in M8_PHASES + A55_PHASES:  # M8 §1, §4: the run shows its options; rule 5 on cpu0-3
                reasons, external = m8_run_problems(phase, variant, run_kind, header, run_env(run_dir),
                                                    optional_rows(run_dir / "threads.csv"))
                o.reasons += reasons
                if external:
                    o.external = external
                    return
            if phase in M9_PHASES:  # M9 §1, §4: the run shows its arm's options, its model and its run kind
                want_model = self.m9_model if phase in M9_MODEL_PHASES else YOLOV8N_SHA256
                reasons, external = m9_run_problems(phase, variant, run_kind, header, run_env(run_dir), want_model)
                o.reasons += reasons
                if external:
                    o.external = external
                    return
            summary = {r["key"]: r["value"] for r in rows}
            ch_rows = read_csv(channels_path)[1]
            samples = read_csv(run_dir / "samples.csv")[1]
            missing = [z for z in self.trips if samples and f"temp_mc_{z}" not in samples[0]]
            if missing:
                o.reasons.append(f"samples.csv has no temperature for {', '.join(missing)}")
                o.external = "the samples lack trip-point zones"
                return
            o.trip_samples = trip_samples(samples, self.trips)
            if phase != "thermal":  # rule 1; for the thermal check it is the criterion
                o.reasons += [f"clock below fixed: {d}" for d in clocks_below(summary, self.fixed)]
            limit = a.limit if phase == "thermal" else LIMIT
            if rule3_applies(phase, variant, channels, condition, limit, self.labels) \
                    or m9_rule3(phase, channels, condition, getattr(self, "m9_p_cap", None)):  # M9 §4
                drops = sum(int(r["decoder_drops"]) for r in ch_rows)
                if drops:
                    o.reasons.append(f"{drops} decoder drops at an unsaturated condition (rule 3)")
            ended = [r["channel"] for r in ch_rows if r["ended_early"] != "0"]
            if ended:
                o.reasons.append(f"input ended early on channel {', '.join(ended)} (external failure)")
            if lines is not None:
                events, warnings = server_events(lines, start, parse_utc(summary["warmup_start_utc"]),
                                                 parse_utc(summary["window_end_utc"]))
                o.reasons += events  # rule 4
                o.warnings += warnings

    def run(self, phase, variant, channels, condition, run_kind, repetition=1, source=None, first_attempt=1,
            replaces=""):
        """A run, repeated once if invalid (§9.3); first_attempt 2 when it is already the repeat of an
        earlier session's invalid run. Returns (valid, run directory of the last attempt)."""
        source = source or f"rtsp://{SERVER}:{RTSP_PORT}/ch{{n}}"
        self.seq += 1
        base = f"{self.seq:02d}_{phase}_{variant}_{channels}ch"
        if phase in SWEEPS or phase in ("h3_confirm", "m8_cap_confirm"):
            base += f"_r{repetition}"
        for attempt in range(first_attempt, 3):
            name = base if attempt == 1 else base + "_repeat"
            o, run_dir, temp, start, end = self.attempt(name, phase, variant, channels, condition, run_kind,
                                                        repetition, source, attempt)
            valid = not o.reasons
            passed = ""
            if valid and phase in ("search", "confirm") + tuple(LIMIT_A55_PHASES.values()):
                passed = "1" if channels_pass(read_csv(run_dir / "channels.csv")[1]) else "0"
            if valid and phase in H3_PHASES + M8_CAP_PHASES:
                passed = "1" if sustained(read_csv(run_dir / "channels.csv")[1]) else "0"
            self.runs.write("\t".join(map(str, [
                self.seq, name, phase, variant, channels, condition, repetition, attempt, o.code, int(valid), passed,
                "; ".join(o.reasons), "; ".join(o.warnings), o.trip_samples, temp, o.offset_ms,
                f"{start:%Y-%m-%dT%H:%M:%SZ}", f"{end:%Y-%m-%dT%H:%M:%SZ}", replaces,
                *([o.snapshots] if phase in M7_PHASES else [])])) + "\n")  # M7 §4: an M7 session's column
            durable(self.runs)
            self.say(f"{name}: " + ("valid" if valid else "invalid: " + "; ".join(o.reasons))
                     + (f", passed {passed}" if passed else ""))
            if o.external:
                raise Stop(f"{name}: {o.external}; the session stops (PROTOCOL §9.3)")
            if valid:
                return True, run_dir
        self.say(f"{base}: invalid x2")
        self.invalid_x2.append(base)
        return False, run_dir

    def write_result(self, rows, run_kind):
        a = self.args
        check_duration = {"m6-check": M6_CHECK_DURATION, "m7-check": M7_CHECK_DURATION,
                          "m8-check": M8_CHECK_DURATION,
                          "m9-check": M9_CHECK_DURATION}.get(getattr(a, "command", None))
        protocol = {**PROTOCOL, "duration": check_duration} if check_duration else PROTOCOL  # M6-M9 §8 step 3: 10 s
        off = [f"{k} {getattr(a, k)} (protocol {v})" for k, v in protocol.items() if getattr(a, k) != v]
        if getattr(a, "counts", None):
            off.append(f"counts {' '.join(map(str, a.counts))} (protocol: all of the sweep)")
        if getattr(a, "calib", None) and getattr(a, "command", None) == "sweep":
            off.append(f"calib {a.calib} (protocol: the latest complete M4 calib_npu session in results/m4/)")
        with open(self.out / "runs.tsv", encoding="utf-8") as f:
            starts = [r["start_utc"] for r in csv.DictReader(f, delimiter="\t")]
        h = self.run_header or {}
        m2 = ("prereg_m2_commit", "freeze_m2_commit") if m2_session(a) else ()
        if m4_session(a):  # M4 §4: its commits, and each arm's model and post-processing, from its first run
            m4 = {"prereg_m4_commit": PREREG_M4_COMMIT, "freeze_m4_commit": self.freeze_m4}
            models = {f"{k}_{arm}": self.arm_headers.get(arm, {}).get(k, "")
                      for arm in M4_MODELS for k in ("model_sha256", "post")}
        else:
            m4, models = {}, {"model_sha256": h.get("model_sha256", "")}
        m3 = {"freeze_m3_commit": self.freeze_m3} if m3_session(a) else {}  # M3 §4
        m6 = {"prereg_m6_commit": PREREG_M6_COMMIT, "freeze_m6_commit": self.freeze_m6,  # M6 §8
              "libyuv_commit": h.get("libyuv_commit", "")} if m6_session(a) else {}
        m7 = {"prereg_m7_commit": PREREG_M7_COMMIT,  # M7 §8
              "freeze_m7_commit": self.freeze_m7} if m7_session(a) else {}
        m8 = {"prereg_m8_commit": PREREG_M8_COMMIT,  # M8 §8
              "freeze_m8_commit": self.freeze_m8} if m8_session(a) else {}
        if m9_session(a):  # M9 §8: the same
            m8 = {**m8, "prereg_m9_commit": PREREG_M9_COMMIT, "freeze_m9_commit": self.freeze_m9}
        header = {"start_time_utc": min(starts) if starts else "", "ntp_synchronized": h.get("ntp_synchronized", ""),
                  "prereg_v1_commit": h.get("prereg_v1_commit", ""), "freeze_m1_commit": h.get("freeze_m1_commit", ""),
                  **{k: h.get(k, "") for k in m2},  # M2 §5.1, from the first run's header
                  **m4, **m3, **m6, **m7, **m8, "run_kind": run_kind, **models, "decoder": h.get("decoder", ""),
                  "code_commit": self.code_commit, "amendment": h.get("amendment", ""), "session": self.out.name,
                  "cooling": os.environ["COOLING"], "ambient_c": os.environ["AMBIENT_C"]}
        rows = rows + [("invalid_x2_runs", " ".join(self.invalid_x2) or "none"),
                       ("protocol_settings", "yes" if not off else "no: " + "; ".join(off))]
        text = "".join(f"# {k}: {v}\n" for k, v in header.items())
        text += "key,value\n" + "".join(f"{k},{v}\n" for k, v in rows)
        (self.out / "result.csv").write_text(text, encoding="utf-8")
        print(text, end="")


def cmd_limit(s):
    a55 = getattr(s.args, "cores", None) == "a55"  # M8 §8 step 2: the decode-only search on cpu0-3, L_A55
    run_kind = s.run_kind if a55 else "calibration"  # a smoke test of it is of kind check
    confirmations = {}  # count -> confirmation runs so far, for the repetition index

    def trial(count, phase):
        repetition = 1
        if phase == "confirm":
            repetition = confirmations[count] = confirmations.get(count, 0) + 1
        valid, run_dir = s.run(LIMIT_A55_PHASES[phase] if a55 else phase, "none", count, "main", run_kind, repetition)
        return valid and channels_pass(read_csv(run_dir / "channels.csv")[1])

    if a55:  # M8 §8 step 3: a session that stops before the search completes is kept and flagged
        limit, status = None, "stopped"
        try:
            limit = limit_search(trial, s.args.start, s.args.cap)
            status = "completed"
        finally:  # also when the session stops: m8_l_a55 reads session_status
            s.write_result([("cores", "a55"), ("session_status", status),
                            ("L_A55", "none: the session stopped before its search completed" if limit is None else
                             limit), ("cap", s.args.cap)] + inventory_rows(s), run_kind)
        return
    limit = limit_search(trial, s.args.start, s.args.cap)
    budget_main = math.floor(P_CAP_BUDGET / FPS["main"])
    rows = [("L", limit), ("L_at_cap", int(limit == s.args.cap)), ("main_set", " ".join(map(str, main_set(limit)))),
            ("unsaturated_main_max_channels", min(limit, budget_main)),
            ("unsaturated_aux_max_channels", min(limit, math.floor(P_CAP_BUDGET / FPS["aux"])))]
    s.write_result(rows, "calibration")


def session_kind(name):
    return "comparison" if name == "h3" else SWEEPS[name][3]


def sweep_sessions(sweep, current=None):
    """The protocol sessions of a sweep or of h3: results/<kind>/<UTC>_<name>, by name (UTC), not
    current."""
    pattern = re.compile(SESSION_NAME + re.escape(sweep) + "$")
    return sorted(d for d in Path("results", session_kind(sweep)).glob(f"*_{sweep}")
                  if d.is_dir() and pattern.match(d.name) and d.name not in superseded(sweep)
                  and (current is None or d.resolve() != Path(current).resolve()))


def progress(name):
    """'complete', 'started' or 'new' for a sweep or h3, from its protocol sessions."""
    sessions = sweep_sessions(name)
    if not sessions:
        return "new"
    if name == "h3":
        _, nxt, _, _, _ = h3_replay(h3_trials(load_records(sessions, H3_PHASES)))
        return "complete" if nxt is None else "started"
    if name == "m8_cap":  # M8 §2: its search and confirmation are done (m8_cap_status)
        return "complete" if m8_cap_status()[0] == "complete" else "started"
    if name == "m8_lat":  # M8 §4: its three repetitions
        complete, _ = m8_lat_state(load_records(sessions, ("m8_lat",)), m8_lat_plan())
        return "complete" if all(r in complete for r, _ in m8_lat_plan()) else "started"
    if name == "m9_s":  # M9 §4: both blocks' repetitions, the second block's count from P_cap,s
        value, _ = m9_p_cap_s()
        if value is None:
            return "started"
        complete, _ = sweep_state(load_records(sessions, ("m9_s",)), M9_ARMS)
        return "complete" if all((c, r) in complete for c, _, r, _ in m9_plan(value)) else "started"
    complete, _ = sweep_state(load_records(sessions, (name,)), sweep_variants(name))
    return "complete" if all((c, r) in complete for c, r, _ in sweep_plan(name)) else "started"


def redo_pending():
    """The sweeps, or h3, whose protocol sessions left a repetition or a repeat to redo."""
    out = []
    for name in ORDER:
        sessions = sweep_sessions(name)
        if not sessions:
            continue
        if name == "h3":
            _, _, _, continued, replaced = h3_replay(h3_trials(load_records(sessions, H3_PHASES)))
            if continued or replaced:
                out.append(name)
        elif sweep_state(load_records(sessions, (name,)), SWEEPS[name][2])[1]:
            out.append(name)
    return out


def loop_check_done(video_set):
    """Whether a loop check of the video set has completed with the protocol's settings:
    results/check/<UTC>_loop_<set> whose result.csv says protocol_settings yes. Whether its videos
    passed does not matter here (A11: a video that fails is reported, and the runs go ahead)."""
    for d in Path("results", "check").glob(f"*_loop_{video_set}"):
        result = d / "result.csv"
        if re.fullmatch(SESSION_NAME + "loop_" + re.escape(video_set), d.name) and result.exists():
            rows = {r["key"]: r["value"] for r in read_csv(result)[1]}
            if rows.get("protocol_settings") == "yes":
                return True
    return False


def build_commit():
    """The commit build/ was built from (tools/deploy_board.sh sets CODE_COMMIT), or "unknown"."""
    cache = Path("build/CMakeCache.txt")
    commit = re.search(r"^CODE_COMMIT:STRING=(.*)$", cache.read_text(), re.M) if cache.exists() else None
    return commit.group(1) if commit else "unknown"


def bdirect_check_done(commit):
    """Whether tools/bdirect_check has passed with the binary of the runs (A12): results/check/
    <UTC>_bdirect_check whose check.csv says passed 1, built from commit with amendment A12 or later."""
    for d in Path("results", "check").glob("*_bdirect_check"):
        check = d / "check.csv"
        if re.fullmatch(SESSION_NAME + "bdirect_check", d.name) and check.exists():
            header, rows = read_csv(check)
            amendment = re.fullmatch(r"A(\d+)", header.get("amendment", ""))
            if (amendment and int(amendment[1]) >= 12 and header.get("code_commit") == commit
                    and {r["key"]: r["value"] for r in rows}.get("passed") == "1"):
                return True
    return False


def freeze_m2_commit():
    """freeze-m2's tag commit from the Registration table of docs/notes/env.md, or "none" before it
    (M2 §5.1)."""
    return registration_commits(Path(ENV_MD).read_text(encoding="utf-8")).get("freeze-m2", "none")


def freeze_m4_registration():
    """(freeze-m4's tag commit, its Release created_at) from the Registration table of docs/notes/env.md, or
    ("none", None) before it (M4 §4)."""
    try:
        text = Path(ENV_MD).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"cannot read {ENV_MD}: {e!r}") from None
    return registration_rows(text).get("freeze-m4", ("none", None))


def freeze_m4_commit():
    return freeze_m4_registration()[0]


def freeze_m3_commit():
    """freeze-m3's tag commit from the Registration table of docs/notes/env.md, or "none" before it (M3 §4)."""
    try:
        text = Path(ENV_MD).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"cannot read {ENV_MD}: {e!r}") from None
    return registration_rows(text).get("freeze-m3", ("none", None))[0]


def registered_commit(tag):
    """A stage's tag commit from the Registration table of docs/notes/env.md, or "none" before it has a row."""
    try:
        text = Path(ENV_MD).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"cannot read {ENV_MD}: {e!r}") from None
    return registration_rows(text).get(tag, ("none", None))[0]


def code_problem(freeze, kind, tag, paths, git=None):
    """M6 §9, M7 §9: why this checkout is not the code of a stage (tag, at commit freeze) built at its own commit, or
    None. kind: the sessions' run kind (m6, m7); paths: what a run's code is. git(args) -> (exit code, stdout); the
    default runs git in the repository."""
    def run(args):  # the session runs as root, and git refuses a checkout another user owns unless it is named safe
        r = subprocess.run(["git", "-c", f"safe.directory={Path.cwd()}", *args], capture_output=True, text=True)
        return r.returncode, r.stdout.strip()
    git = git or run
    section = f"M{kind[1:]} §9"
    code, head = git(["rev-parse", "HEAD"])
    if code != 0:
        return f"git cannot read the checkout's commit: an {kind} session runs from a git checkout ({section})"
    built = build_commit()
    if built != head:
        return f"build/ was built at {built}, and the checkout is at {head}: build this commit ({section})"
    code, _ = git(["diff", "--quiet", freeze, "HEAD", "--", *paths])
    if code != 0:
        return (f"the checkout's {', '.join(paths)} differ from {tag}'s ({freeze}), or git cannot compare them "
                f"({section})")
    code, changed = git(["status", "--porcelain", "--", *paths])
    if code != 0 or changed:
        return f"the checkout has local changes in {', '.join(paths)} ({section})"
    return None


def m6_code_problem(freeze, git=None):
    """M6 §9: why this checkout is not freeze-m6's code built at its own commit, or None (code_problem)."""
    return code_problem(freeze, "m6", M6_CODE_TAG, M6_CODE_PATHS, git)


def m7_code_problem(freeze, git=None):
    """M7 §9: why this checkout is not freeze-m7's code built at its own commit, or None (code_problem)."""
    return code_problem(freeze, "m7", M7_CODE_TAG, M7_CODE_PATHS, git)


def frozen_order_problem_before_progress(kind, code_tag, check_code):
    """The gates of frozen_order_problem that come before the sweep's own progress: the stage freeze-<kind> has its
    row in docs/notes/env.md, so has code_tag, whose commit the checkout's code equals (check_code)."""
    milestone = f"M{kind[1:]}"
    if registered_commit(f"freeze-{kind}") == "none":
        return (f"freeze-{kind} comes before {milestone}'s runs, and {ENV_MD} has no row for it with its commit and "
                f"created_at ({milestone} §8)")
    code = registered_commit(code_tag)
    if code == "none":
        return f"{ENV_MD} has no row for {code_tag}, whose code {milestone}'s runs use ({milestone} §9)"
    return check_code(code)


def frozen_order_problem(name, kind, code_tag, check_code):
    """Why a protocol session of a sweep whose runs use a frozen stage's code cannot start now, or None (M6 §8, §9;
    M7 §8, §9): the stage freeze-<kind> has its row in docs/notes/env.md, so has code_tag, whose commit the checkout's
    code equals (check_code), and the sweep is not complete."""
    problem = frozen_order_problem_before_progress(kind, code_tag, check_code)
    if problem:
        return problem
    if progress(name) == "complete":
        return f"{name} is complete"
    return None


def m6_order_problem(name):
    """Why an M6 protocol session cannot start now (M6 §8, §9), or None."""
    return frozen_order_problem(name, "m6", M6_CODE_TAG, m6_code_problem)


def m7_order_problem(name):
    """Why a protocol session of one of M7's sweeps cannot start now (M7 §4, §8, §9), or None: as M6's, and m7_aux
    only once m7_main is complete (M7 §4: m7_main is run first)."""
    problem = frozen_order_problem(name, "m7", M7_CODE_TAG, m7_code_problem)
    if problem is None and name == "m7_aux" and progress("m7_main") != "complete":
        return "m7_main comes before m7_aux and is not complete (M7 §4)"
    return problem


def m8_code_problem(freeze, git=None):
    """M8 §9: why this checkout is not freeze-m8's code built at its own commit, or None (code_problem)."""
    return code_problem(freeze, "m8", M8_CODE_TAG, M8_CODE_PATHS, git)


def m8_l_a55(root=None):
    """M8 §2, §8 step 3: L_A55, from the sessions of the decode-only search on cpu0-3 (results/calibration/
    <UTC>_limit_a55, in UTC order, without those M8_SUPERSEDED names), as (value, sessions). value: the L_A55 of the
    first session whose search completed with the protocol's settings (an int, 0 to 32); "missing" once two sessions
    each stopped before their search completed; None while neither holds, before it is fixed. Every session directory
    whose result.csv does not say completed is one that stopped, whether or not it made a run (M8 §2: "if two of its
    sessions each stop"); the directory exists once Session() has passed its checks of the environment and the files.
    A completed one without the protocol's settings is not one of the search's sessions. sessions: the names of the
    sessions the value comes from, in order."""
    root = Path("results", "calibration") if root is None else Path(root)
    stopped = []
    for d in sorted(root.glob(f"*_{LIMIT_A55}")):
        if not d.is_dir() or not re.fullmatch(SESSION_NAME + LIMIT_A55, d.name) or d.name in M8_SUPERSEDED:
            continue
        rows = summary_values(d / "result.csv")[1] if (d / "result.csv").exists() else {}
        if rows.get("session_status") == "completed":
            if rows.get("protocol_settings") != "yes":
                continue  # not one of the search's sessions
            try:
                return int(rows["L_A55"]), stopped + [d.name]
            except (KeyError, ValueError):
                raise Stop(f"{d / 'result.csv'}: a completed search without a count in its row L_A55") from None
        stopped.append(d.name)
        if len(stopped) == 2:
            return "missing", stopped
    return None, stopped


def m8_cap_stop(l_a55):
    """M8 §2: the stop of m8_cap's search, from m8_l_a55's value: L_A55 itself, the cap of 32 if it is missing, None
    before it is fixed, and 0 (m8_cap is not run) when no count passed on cpu0-3."""
    if l_a55 is None:
        return None
    return LIMIT_CAP if l_a55 == "missing" else l_a55


def m8_cap_status():
    """M8 §2, §4: where m8_cap stands, as (status, stop, the names of its sessions that made a run). status: "waiting"
    while L_A55 is not fixed; "not run" when it is 0; else "complete" once its search and confirmation are done,
    "ended" when its third session that made a run (M8_CAP_SESSIONS) left them not done, in which case no further
    session of it is run, "started" or "new". stop: m8_cap_stop's."""
    stop = m8_cap_stop(m8_l_a55()[0])
    sessions = sweep_sessions("m8_cap")
    ran = [d.name for d in sessions if has_rows(d / "started.tsv")]
    if stop is None:
        return "waiting", None, ran
    if stop == 0:
        return "not run", 0, ran
    if not sessions:
        return "new", stop, ran
    _, nxt, _, _, _ = h3_replay(h3_trials(load_records(sessions, M8_CAP_PHASES)), stop, H3_START, M8_CAP_PHASES)
    if nxt is None:
        return "complete", stop, ran
    return ("ended" if len(ran) >= M8_CAP_SESSIONS else "started"), stop, ran


def m8_lat_plan(counts=None):
    """[(repetition, ((arm, channels), ...) in run order)] of m8_lat, M8 §4's table; counts (a smoke test's --counts)
    keeps those channel counts only."""
    return [(r, tuple((a, c) for a, c in order if not counts or c in counts))
            for r, order in sorted(M8_LAT_ORDERS.items())]


def m8_lat_state(records, plan):
    """sweep_state for m8_lat, whose repetition is a row of M8 §4's table, its runs at all the points: (complete,
    pending), complete a set of repetitions, pending {repetition: ({(arm, channels): first attempt}, [names of the runs
    it replaces])}. A repetition is complete when all its runs are final within one session; one that a session ended
    inside is rerun whole, in the same order, at the start of the next, and its finished runs are kept and replaced."""
    units = tuple(dict.fromkeys(u for _, order in plan for u in order))
    as_units = [dict(r, channels=0, variant=(r["variant"], r["channels"])) for r in records]
    complete, pending = sweep_state(as_units, units)
    return {rep for _, rep in complete}, {rep: v for (_, rep), v in pending.items()}


def m8_order_problem(name):
    """Why a protocol session of one of M8's sweeps cannot start now (M8 §2, §4, §8, §9), or None: as M7's sweeps',
    and m8_cap only once L_A55 is fixed and not 0, and not once its third session that made a run left it not
    complete; m8_lat only once m8_cap is complete, ended by that rule, or not run (M8 §4: m8_cap is run first)."""
    problem = frozen_order_problem(name, "m8", M8_CODE_TAG, m8_code_problem)
    if problem is not None:
        return problem
    status, _, ran = m8_cap_status()
    if name == "m8_cap":
        if status == "waiting":
            return ("L_A55, the stop of m8_cap's search, is not fixed: no session of the decode-only search on cpu0-3 "
                    f"(results/calibration/<UTC>_{LIMIT_A55}) has completed, and fewer than two have stopped (M8 §2, "
                    "§8 step 3)")
        if status == "not run":
            return "L_A55 is 0: no count passed on cpu0-3, and m8_cap is not run (M8 §2)"
        if status == "ended":
            return ("m8_cap's search and confirmation were not complete at the end of its third session that made a "
                    f"run ({', '.join(ran)}): no further session of m8_cap is run (M8 §2, §4)")
    elif status not in ("complete", "ended", "not run"):
        return ("m8_cap comes before m8_lat, and it is not complete, nor ended by the rule for a search that does not "
                "end (M8 §2, §4)")
    return None


def m9_code_problem(freeze, git=None):
    """M9 §9: why this checkout is not freeze-m9's code built at its own commit, or None (code_problem)."""
    return code_problem(freeze, "m9", M9_CODE_TAG, M9_CODE_PATHS, git)


def m9_model_problem(root=None):
    """M9 §1, §5: why the YOLOv8s model cannot run now, or None: there is one (M9_NO_MODEL is None), its SHA-256 is
    fixed in src/core/report.h, and the file models/yolov8s_i8.rknn has it."""
    if M9_NO_MODEL is not None:
        return (f"there is no YOLOv8s model (M9 §5; M9_NO_MODEL of {M9_FIXED_FILE}: {M9_NO_MODEL}): m9_s and the arms' "
                "check runs are not made")
    fixed = m9_model_sha256(root)
    if fixed is None:
        return (f"the YOLOv8s model's SHA-256 is not fixed in src/core/report.h ({M9_MODEL_NAME} is empty): the "
                "conversion of M9 §8 step 2 comes first")
    path = Path(root or ".") / M9_MODEL
    if not path.exists():
        return f"no {M9_MODEL}"
    sha = file_sha256(path)
    if sha != fixed:
        return f"{M9_MODEL} has SHA-256 {sha}, not the fixed {fixed} (M9 §1)"
    return None


def m9_order_problem(name):
    """Why a protocol session of M9's sweep cannot start now (M9 §1, §4, §8, §9), or None: as M8's sweeps', and only
    once P_cap,s is fixed by the amendment of §8 step 4 (M9_P_CAP_S, a value or missing) with its session's records
    here, and with the YOLOv8s model's file as fixed."""
    problem = frozen_order_problem_before_progress("m9", M9_CODE_TAG, m9_code_problem)
    if problem is not None:
        return problem
    if M9_NO_MODEL is not None:  # M9 §5: m9_s is not run, whatever else is fixed
        return m9_model_problem()
    value, _ = m9_p_cap_s()
    if value is None:
        return ("P_cap,s is not fixed: the amendment of M9 §8 step 4 puts its session and value in M9_P_CAP_S "
                f"({M9_FIXED_FILE}), a value or missing")
    problem = m9_model_problem()
    if problem is not None:
        return problem
    if progress(name) == "complete":
        return f"{name} is complete"
    return None


def m9_dry_run(p_cap_s):
    """M9 §8 step 3, "The schedule, in a dry run that makes no run": the runs a protocol session of m9_s would make
    with this P_cap,s (a Fraction, a decimal string or "missing"), in order, as (arm, phase, channels, condition,
    repetition, bench_main's options from bench_args, run kind, the point's saturation label), none of them made."""
    value = p_cap_s if p_cap_s == "missing" else Fraction(p_cap_s)
    return [(arm, "m9_s", channels, condition, rep, bench_args(arm, "m9_s"), session_kind("m9_s"),
             m9_saturation(channels, condition, value))
            for channels, condition, rep, order in m9_plan(value) for arm in order]


def sshd_command(since, until):
    """M8 §4: the command whose output sshd.txt holds, the board's journal lines of its SSH server (syslog identifier
    sshd, and sshd-session, OpenSSH's name for it from 9.8 on) from since to until (aware datetimes), with UTC times."""
    return ["journalctl", "--no-pager", "--utc", "--output=short-iso", "--identifier=sshd",
            "--identifier=sshd-session", f"--since=@{math.floor(since.timestamp())}",
            f"--until=@{math.ceil(until.timestamp())}"]


def m8_dry_run(sweep, stop=LIMIT_CAP, outcome=None):
    """M8 §8 step 3, "The schedules, in a dry run that makes no run": the runs a protocol session of the sweep would
    make, in order, as (arm, phase, channels, repetition, bench_main's options from bench_args, run kind), none of them
    made. m8_cap: its schedule (h3_schedule with M8_CAP_PHASES) with the stop, from min(8, stop), sent outcome(i, run)
    for its i-th run (from 0) as whether the run sustained; m8_lat: M8 §4's table."""
    kind = session_kind(sweep)
    if sweep == "m8_lat":
        return [(arm, sweep, ch, rep, bench_args(arm, sweep), kind) for rep, order in m8_lat_plan()
                for arm, ch in order]
    out, gen = [], h3_schedule(stop, H3_START, M8_CAP_PHASES)
    try:
        run = next(gen)
        while True:
            out.append((run[0], run[1], run[2], run[3], bench_args(run[0], run[1]), kind))
            run = gen.send(bool(outcome(len(out) - 1, run)))
    except StopIteration:
        return out


def m3_setup_records(root=Path("results", "m3")):
    """[(directory, {key: value of setup.csv's header and table})] of the setup records in results/m3/
    (<UTC>_setup, scripts/setup_board.sh), by name (UTC)."""
    out = []
    for d in sorted(root.glob(f"*_{M3_SETUP}")):
        f = d / "setup.csv"
        if d.is_dir() and re.fullmatch(SESSION_NAME + M3_SETUP, d.name) and f.exists():
            header, rows = summary_values(f)
            out.append((d, {**header, **rows}))
    return out


def m3_order_problem(name, records=None):
    """Why an M3 protocol session of name cannot start now (M3 §3, §4), or None."""
    if freeze_m3_commit() == "none":
        return (f"freeze-m3 comes before M3's runs, and {ENV_MD} has no row for it with its commit and created_at "
                "(M3 §4)")
    records = m3_setup_records() if records is None else records
    if name == "m3_before" and records:
        return (f"m3_before runs on the board before its reset, and results/m3/ has a setup record "
                f"({records[-1][0].name}): this board was set up again (M3 §3)")
    if name == "m3_after":  # the latest setup is the board's: an older one that passed does not count
        if not records or records[-1][1].get("result") != "ok" or records[-1][1].get("fresh") != "yes":
            return ("m3_after needs the latest setup record in results/m3/<UTC>_setup to be one that "
                    "scripts/setup_board.sh passed on a freshly reset board (result ok, fresh yes; M3 §3)")
    if progress(name) == "complete":
        return f"{name} is complete"
    return None


def session_freezes(args):
    """(freeze-m2's commit, freeze-m4's commit) that a session's runs pass. M2's sweeps take freeze-m2's;
    m2-check runs before it and passes none (M2 §7). M4's sessions, m4-check too, take freeze-m4's, which is
    none before it (M4 §4): a check that §5 repeats after freeze-m4 names it."""
    return (freeze_m2_commit() if is_m2(args.sweep) else "none",
            freeze_m4_commit() if m4_session(args) else "none")


def post_object_hashes(objects=POST_OBJECTS):
    """{key: SHA-256} of this build's post-processing objects (POST_OBJECTS, or M4_POST_OBJECTS); a missing
    one is left out."""
    return {k: hashlib.sha256(Path(p).read_bytes()).hexdigest() for k, p in objects.items() if Path(p).exists()}


def m2_equivalence_done(hashes):
    """Whether M2 §4's equivalence check has passed with these post-processing objects: results/check/
    <UTC>_m2_equivalence whose m2_equivalence.csv says passed 1, with the SHA-256 of both objects equal
    to hashes (post_object_hashes). Objects that differ need the check again with their build (M2 §4).
    A check of the same objects in which a frame or a set differed stops Cp for good: the decoding is
    deterministic, so a later pass of the same objects does not undo it (M2 §4, "On failure"). A check
    that is incomplete (the wrong videos, say) neither passes nor stops them."""
    passed = False
    for d in Path("results", "check").glob("*_m2_equivalence"):
        check = d / "m2_equivalence.csv"
        if re.fullmatch(SESSION_NAME + "m2_equivalence", d.name) and check.exists():
            rows = {r["key"]: r["value"] for r in read_csv(check)[1]}
            if all(k in hashes and rows.get(k) == hashes[k] for k in POST_OBJECTS):
                if rows.get("differing_total", "0") != "0":
                    return False
                passed |= rows.get("passed") == "1" and rows.get("complete") == "1"
    return passed


def equivalence_problem():
    """Why M2's or M4's runs and checks cannot start yet for want of M2 §4's equivalence check of this
    build's two objects of A13 (m2_equivalence_done), or None. M4 §8 step 3: they equal A13's, which M2's
    check passed with, or the check is repeated with M4's build."""
    if m2_equivalence_done(post_object_hashes()):
        return None
    return ("a passed equivalence check of this build's post-processing objects (their SHA-256), in "
            "results/check/<UTC>_m2_equivalence, comes before M2's and M4's runs and checks (M2 §4, §7 step 3; "
            "M4 §8 step 3)")


def order_problem(name):
    """Why a protocol session of name cannot start now (docs/notes/comparison.md), or None."""
    for earlier in ORDER[:ORDER.index(name)]:
        if progress(earlier) != "complete":
            return f"{earlier} comes before {name} and is not complete"
    if name == "4k" and not loop_check_done("4k"):
        return "the loop check of the 4K set (loop-check --set 4k) comes before the first 4K session (A11)"
    if name.startswith("bdirect_") and not bdirect_check_done(build_commit()):
        return ("a passed tools/bdirect_check of this build, in results/check/<UTC>_bdirect_check, comes before "
                "B-direct (A12)")
    if is_m2(name) and freeze_m2_commit() == "none":
        return f"freeze-m2 comes before M2's runs, and {ENV_MD} has no row for it with its commit and created_at " \
               "(M2 §5.1)"
    if is_m4(name) and freeze_m4_commit() == "none":
        return f"freeze-m4 comes before M4's runs, and {ENV_MD} has no row for it with its commit and created_at " \
               "(M4 §4)"
    problem = equivalence_problem() if is_m2(name) or is_m4(name) else None
    if problem:
        return problem
    if is_m4(name):
        problem = m4_gates_problem(freeze_m4_commit())  # the passes and the wiring check (§8 steps 3, 5)
        if problem:
            return problem
        calib, why = m4_calib_choice(*freeze_m4_registration())
        if calib is None:
            return f"M4's calib_npu session (tools/m4_calib.sh) comes before its pipeline sessions, and {why} " \
                   "(M4 §3.2, §8 step 5)"
        sha = file_sha256(calib / "m4_calibration.csv")
        for session, pin in m4_pins():
            took = (Path(pin.get("calib_npu_session", "unknown")).name, pin.get("calib_npu_csv_sha256", "unknown"))
            if took != (calib.name, sha):
                return (f"M4's pipeline session {session} took its labels from {took[0]} (m4_calibration.csv "
                        f"SHA-256 {took[1]}), and the calib_npu session that decides now is {calib.name} ({sha}): one "
                        "session decides (M4 §3.2). A rerun under an amendment (§9) needs that amendment's own "
                        "procedure")
    if progress(name) == "complete":
        return f"{name} is complete"
    return None


def write_idle_baseline(s, run_kind):
    """§7.2: system CPU over the idle period's last 120 s, from /proc/stat and, where it can be read,
    /proc/schedstat (M2 §3.2), with a results header (§1.4)."""
    start, t0, stat0, sched0, t1, stat1, sched1 = s.idle
    rows = [("window_s", f"{t1 - t0:.1f}")] + idle_rows(proc_stat_nonidle(stat0), proc_stat_nonidle(stat1),
                                                       1.0 / os.sysconf("SC_CLK_TCK"))
    # M2 §3.2, M4 §3.3, M3 §6; none without /proc/schedstat. M1's sessions keep their rows.
    if (m2_session(s.args) or m4_session(s.args) or m3_session(s.args) or m6_session(s.args) or m7_session(s.args)
            or m8_session(s.args) or m9_session(s.args)):
        rows += schedstat_rows(sched0, sched1)
    amendments = re.findall(r"^## (A\d+) ", Path("prereg/AMENDMENTS.md").read_text(encoding="utf-8"), re.M)
    ntp = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True,
                         text=True).stdout.strip()
    m2 = {"prereg_m2_commit": PREREG_M2_COMMIT, "freeze_m2_commit": s.freeze_m2} if m2_session(s.args) else {}
    m4 = {"prereg_m4_commit": PREREG_M4_COMMIT, "freeze_m4_commit": s.freeze_m4} if m4_session(s.args) else {}
    m3 = {"freeze_m3_commit": s.freeze_m3} if m3_session(s.args) else {}
    if m6_session(s.args):  # M6 §8: its commits, in the same fields as the runs' headers
        m3 = {**m3, "prereg_m6_commit": PREREG_M6_COMMIT, "freeze_m6_commit": s.freeze_m6}
    if m7_session(s.args):  # M7 §8: the same
        m3 = {**m3, "prereg_m7_commit": PREREG_M7_COMMIT, "freeze_m7_commit": s.freeze_m7}
    if m8_session(s.args):  # M8 §8: the same
        m3 = {**m3, "prereg_m8_commit": PREREG_M8_COMMIT, "freeze_m8_commit": s.freeze_m8}
    if m9_session(s.args):  # M9 §8: the same
        m3 = {**m3, "prereg_m9_commit": PREREG_M9_COMMIT, "freeze_m9_commit": s.freeze_m9}
    header = {"start_time_utc": f"{start:%Y-%m-%dT%H:%M:%SZ}", "ntp_synchronized": ntp,
              "prereg_v1_commit": PREREG_V1_COMMIT, "freeze_m1_commit": FREEZE_M1_COMMIT, **m2, **m4, **m3,
              "run_kind": run_kind,
              "measurement": "idle baseline of system CPU (PROTOCOL §7.2), not a run", "code_commit": s.code_commit,
              "amendment": amendments[-1] if amendments else "none"}
    text = "".join(f"# {k}: {v}\n" for k, v in header.items())
    text += "key,value\n" + "".join(f"{k},{v}\n" for k, v in rows)
    (s.out / "idle_baseline.csv").write_text(text, encoding="utf-8")


def cmd_sweep(s):
    a = s.args
    if a.sweep == "m8_cap":  # M8 §2, §4: the H3 schedule, and the written orders
        return cmd_m8_cap(s)
    if a.sweep == "m8_lat":
        return cmd_m8_lat(s)
    if a.sweep == "m9_s":  # M9 §4: two blocks, the second one's count from P_cap,s
        return cmd_m9_s(s)
    _, condition, _, run_kind = SWEEPS[a.sweep]
    variants = sweep_variants(a.sweep)
    write_idle_baseline(s, s.run_kind)
    earlier = [] if s.smoke else sweep_sessions(a.sweep, s.out)
    complete, pending = sweep_state(load_records(earlier, (a.sweep,)), variants)
    plan = sweep_plan(a.sweep, a.counts)
    todo = [p for p in plan if (p[0], p[1]) in pending] + \
           [p for p in plan if (p[0], p[1]) not in pending and (p[0], p[1]) not in complete]
    s.say(f"{a.sweep}: {len(complete)} of {len(plan)} repetitions complete in earlier sessions, "
          f"{len(pending)} to redo, {len(todo)} to run")
    done_here, status = [], "stopped"
    probe = "not run: the session stopped before m7_aux's last run"  # M7 §4
    try:
        for channels, repetition, order in todo:
            first, replaced = pending.get((channels, repetition), ({}, []))
            for variant in order:
                s.run(a.sweep, variant, channels, condition, s.run_kind, repetition,
                      first_attempt=first.get(variant, 1), replaces=" ".join(replaced))
            done_here.append(f"{channels}ch_r{repetition}")
        status = "completed"
        if a.sweep == "m7_aux":  # M7 §4: the probe once, after m7_aux's last run, in the same session
            probe = "started; the session stopped during it"
            complete, _ = sweep_state(load_records(earlier + [s.out], (a.sweep,)), variants)
            probe = m7_probe(s, all((c, r) in complete for c, r, _ in plan))
    finally:  # also when the session stops: what it ran and what is left
        complete, _ = sweep_state(load_records(earlier + [s.out], (a.sweep,)), variants)
        left = [f"{c}ch_r{r}" for c, r, _ in plan if (c, r) not in complete]
        s.write_result([("sweep", a.sweep), ("session_status", status),
                        ("channel_order", " ".join(map(str, channel_order(a.counts or SWEEPS[a.sweep][0])))),
                        ("earlier_sessions", " ".join(d.name for d in earlier) or "none"),
                        ("repetitions_run_here", " ".join(done_here) or "none"),
                        ("repetitions_left", " ".join(left) or "none")]
                       + (list(post_object_hashes().items()) if is_m2(a.sweep) else [])  # M2 §4
                       + (m4_rows(s) if is_m4(a.sweep) else [])
                       + (m3_rows(s) if is_m3(a.sweep) else [])
                       + (m6_rows(s) if is_m6(a.sweep) else [])
                       + (m7_rows(s) if is_m7(a.sweep) else [])
                       + ([("probe", probe)] if a.sweep == "m7_aux" else []), s.run_kind)


def m7_probe(s, sweep_complete):
    """M7 §3, §4: the probe of the output bindings (tools/m7_probe.py), once, after m7_aux's last run, in the same
    session, into probe/. Returns what result.csv records of it: its exit code, or why it did not run. A smoke test
    runs no probe (M7 §8 step 3: not before freeze-m7). A probe that fails does not invalidate the sweep (M7 §5)."""
    if s.smoke:
        return "not run: a smoke test runs no probe (M7 §8 step 3)"
    if not sweep_complete:
        return "not run: m7_aux is not complete"
    cmd = m7_probe_command(s.out / "probe", s.run_kind, s.freeze_m7)
    s.say(f"the probe of the output bindings (M7 §3): {' '.join(cmd)}")
    try:
        code = s.sh(cmd, s.out / "probe.log", timeout=M7_PROBE_TIMEOUT_S)
    except Interrupted:
        raise
    except Stop as e:
        result = f"failed: {e} (M7 §5: the sweep's runs stand)"
    else:
        result = "exit 0" if code == 0 else f"failed: exit {code}, see probe.log (M7 §5: the sweep's runs stand)"
    s.say(f"probe: {result}")
    return result


def m3_rows(s):
    """M3's rows of result.csv: the setup record the session took, and whether the inventory equals M1's (M3 §3,
    §4)."""
    setup = m3_setup_records()
    diff = s.out / "inventory.diff"
    changed = sum(1 for line in diff.read_text().splitlines()
                  if line[:1] in "+-" and line[:3] not in ("+++", "---")) if diff.exists() else 0
    return [("setup_records", " ".join(d.name for d, _ in setup) or "none"),
            ("inventory_same_as_m1", "no" if diff.exists() else "yes"),
            ("inventory_changed_lines", str(changed))]


def inventory_rows(s):
    """Whether the session's inventory equals M1's, and how many of its lines differ (M3 §4's check, which M6 §4 and
    M7 §4 keep to)."""
    diff = s.out / "inventory.diff"
    changed = sum(1 for line in diff.read_text().splitlines()
                  if line[:1] in "+-" and line[:3] not in ("+++", "---")) if diff.exists() else 0
    return [("inventory_same_as_m1", "no" if diff.exists() else "yes"), ("inventory_changed_lines", str(changed))]


def m6_rows(s):
    """M6's rows of result.csv: the arms run and not run, each repetition's order (M6 §4), and whether the
    inventory equals M1's (M6 §4, as M3's sessions record it)."""
    return ([("arms", " ".join(m6_arms())), ("arms_not_run", " ".join(M6_NOT_RUN) or "none")]
            + [(f"order_r{r}", " ".join(order)) for _, r, order in sweep_plan("m6")]
            + inventory_rows(s))


def m7_rows(s):
    """M7's rows of result.csv: the arms run and not run, a sweep's orders (M7 §4), whether the inventory equals M1's
    (as M6's sessions record it), and the idle pair of snapshots: "complete", or why it is missing (M7 §4)."""
    sweep = getattr(s.args, "sweep", None)
    if is_m7(sweep):
        rows = [("arms", " ".join(m7_arms(sweep)))] + [(f"order_r{r}", " ".join(order))
                                                         for _, r, order in sweep_plan(sweep)]
    else:  # m7-check: the arms of both sweeps
        rows = [(f"arms_{w}", " ".join(m7_arms(w))) for w in M7_ORDERS]
    return (rows + [("arms_not_run", " ".join(M7_NOT_RUN) or "none")] + inventory_rows(s)
            + [("idle_snapshot", s.idle_snapshot)])


def cmd_m7_check(s):
    """M7 §8 step 3: m7-check's part (m7_check_plan), with windows of 10 s, before freeze-m7. tools/m7_checks.py judges
    the runs. result.csv names each run by its phase, arm and condition."""
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        for phase, arm, channels, condition in m7_check_plan(s.args.part):
            valid, run_dir = s.run(phase, arm, channels, condition, "check")
            rows.append((f"{phase}_{arm}_{condition}_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran
        s.write_result([("part", s.args.part), ("session_status", status)] + rows + m7_rows(s), "check")


def m8_rows(s):
    """M8's rows of result.csv: whether the inventory equals M1's (M8 §4, as M7's sessions record it)."""
    return inventory_rows(s)


def cmd_m8_cap(s):
    """M8 §2, §4: m8_cap's search and confirmation, as cmd_h3 runs H3's: h3_schedule with M8_CAP_PHASES, on cpu0-3,
    run kind m8, from min(8, stop) with the stop at L_A55 (m8_l_a55, 32 if it is missing). Each session replays the
    earlier sessions' runs through the schedule and goes on; a record out of its order stops the session. A smoke test
    takes --start and --cap as its start and stop, and no earlier session."""
    a = s.args
    write_idle_baseline(s, s.run_kind)
    if s.smoke:
        l_a55, stop, start = "none: a smoke test, with --start and --cap", a.cap, a.start
    else:
        l_a55 = m8_l_a55()[0]
        stop, start = m8_cap_stop(l_a55), H3_START
    if not stop:  # m8_order_problem refuses these
        raise Stop(f"m8_cap has no stop: L_A55 is {l_a55} (M8 §2)")
    earlier = [] if s.smoke else sweep_sessions("m8_cap", s.out)
    gen, nxt, n, continued, replaced = h3_replay(h3_trials(load_records(earlier, M8_CAP_PHASES)), stop, start,
                                                 M8_CAP_PHASES)
    s.say(f"m8_cap: stop {stop} (L_A55 {l_a55}), {len(earlier)} earlier sessions; "
          + (f"next {nxt[:4]}" if nxt else f"already done: {n}"))
    status = "stopped"
    try:
        while nxt is not None:
            variant, phase, channels, repetition, _ = nxt
            key = nxt[:4]
            valid, run_dir = s.run(phase, variant, channels, "main", s.run_kind, repetition,
                                   first_attempt=continued.pop(key, 1), replaces=" ".join(replaced.pop(key, [])))
            ok = valid and sustained(read_csv(run_dir / "channels.csv")[1])  # invalid x2: not sustained (§10 step 3)
            try:
                nxt = gen.send(ok)
            except StopIteration as e:
                nxt, n = None, e.value
        status = "completed"
    finally:  # also when the session stops: where the search is
        s.write_result([("sweep", "m8_cap"), ("session_status", status), ("n_B", n["B"] if n else "not yet"),
                        ("n_C", n["C"] if n else "not yet"),
                        ("next_run", " ".join(map(str, nxt[:4])) if nxt else "none"), ("stop", stop),
                        ("L_A55", l_a55), ("start", min(start, stop)),
                        ("earlier_sessions", " ".join(d.name for d in earlier) or "none")] + m8_rows(s), s.run_kind)


def cmd_m8_lat(s):
    """M8 §4: m8_lat's three repetitions in the written orders (M8_LAT_ORDERS), each its six runs, B and C at 8, 16 and
    32 channels with the staggered sampler, run kind m8. A repetition a session ended inside is rerun whole, in the same
    order, at the start of the next session (m8_lat_state); a smoke test reads no earlier session."""
    a = s.args
    write_idle_baseline(s, s.run_kind)
    earlier = [] if s.smoke else sweep_sessions("m8_lat", s.out)
    plan = m8_lat_plan(a.counts)
    complete, pending = m8_lat_state(load_records(earlier, ("m8_lat",)), plan)
    todo = [p for p in plan if p[0] in pending] + [p for p in plan if p[0] not in pending and p[0] not in complete]
    s.say(f"m8_lat: {len(complete)} of {len(plan)} repetitions complete in earlier sessions, {len(pending)} to redo, "
          f"{len(todo)} to run")
    done_here, status = [], "stopped"
    try:
        for repetition, order in todo:
            first, replaced = pending.get(repetition, ({}, []))
            for arm, channels in order:
                s.run("m8_lat", arm, channels, "main", s.run_kind, repetition,
                      first_attempt=first.get((arm, channels), 1), replaces=" ".join(replaced))
            done_here.append(f"r{repetition}")
        status = "completed"
    finally:  # also when the session stops: what it ran and what is left
        complete, _ = m8_lat_state(load_records(earlier + [s.out], ("m8_lat",)), plan)
        s.write_result([("sweep", "m8_lat"), ("session_status", status),
                        ("earlier_sessions", " ".join(d.name for d in earlier) or "none"),
                        ("repetitions_run_here", " ".join(done_here) or "none"),
                        ("repetitions_left", " ".join(f"r{r}" for r, _ in plan if r not in complete) or "none")]
                       + [(f"order_r{r}", " ".join(f"{arm}{ch}" for arm, ch in order)) for r, order in plan]
                       + m8_rows(s), s.run_kind)


def m8_check_plan(part):
    """[(phase, arm, channels)] of m8-check's part, in run order (M8 §8 step 3), all at the main condition. arms: C
    with every option at its default at 2 channels (m8_default, as M1's 32_main_C_2ch_r1) first, then B's stagger, B
    and C with --stagger on at 8 channels on cpu4-7 (m8_check_lat); the stagger at 32 channels, the same at 32; and the
    A55 cores, B and C with --cores a55 at 8 channels (m8_check_cap). stagger_again: the two staggered runs at 8
    channels once more (M8 §5: when the sampler rule held and a spread there was below 133.3 ms)."""
    lat8 = [("m8_check_lat", arm, 8) for arm in M8_ARMS]
    if part == "stagger_again":
        return lat8
    return ([("m8_default", "C", 2)] + lat8 + [("m8_check_lat", arm, 32) for arm in M8_ARMS]
            + [("m8_check_cap", arm, 8) for arm in M8_ARMS])


def cmd_m8_check(s):
    """M8 §8 step 3: m8-check's part (m8_check_plan), with windows of 10 s, before freeze-m8. tools/m8_checks.py judges
    the runs. result.csv names each run by its phase, arm and channels."""
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        for phase, arm, channels in m8_check_plan(s.args.part):
            valid, run_dir = s.run(phase, arm, channels, "main", "check")
            rows.append((f"{phase}_{arm}_{channels}ch_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran
        s.write_result([("part", s.args.part), ("session_status", status)] + rows + m8_rows(s), "check")


def m9_rows(s):
    """M9's rows of result.csv: whether the inventory equals M1's (M9 §4, as M8's sessions record it)."""
    return inventory_rows(s)


def cmd_m9_s(s):
    """M9 §4: m9_s's two blocks, H1's point (8 channels main) and the 30 fps point (n_30 channels aux), each 3
    repetitions of B and C with the YOLOv8s model in M9_ORDER, run kind m9. A repetition a session ended inside is
    rerun whole at the start of the next session (sweep_state), and its finished runs are kept and flagged; a smoke
    test reads no earlier session. Rule 3 judges a run only at a point that is unsaturated for YOLOv8s (m9_rule3)."""
    a = s.args
    write_idle_baseline(s, s.run_kind)
    p_cap = s.m9_p_cap
    earlier = [] if s.smoke else sweep_sessions("m9_s", s.out)
    plan = m9_plan(p_cap, a.counts)
    complete, pending = sweep_state(load_records(earlier, ("m9_s",)), M9_ARMS)
    key = lambda p: (p[0], p[2])  # noqa: E731  (channels, repetition): the blocks have different channel counts
    todo = [p for p in plan if key(p) in pending] + [p for p in plan if key(p) not in pending and key(p) not in complete]
    labels = [(f"{channels}ch_{condition}", m9_saturation(channels, condition, p_cap))
              for channels, condition in dict.fromkeys((p[0], p[1]) for p in m9_plan(p_cap))]
    s.say(f"m9_s: P_cap,s {p_cap if p_cap == 'missing' else format(float(p_cap), '.4f')}, n_30 {m9_n30(p_cap)}; "
          + ", ".join(f"{k} {v}" for k, v in labels) + f"; {len(complete)} repetitions complete in earlier sessions, "
          f"{len(pending)} to redo, {len(todo)} to run")
    done_here, status = [], "stopped"
    try:
        for channels, condition, repetition, order in todo:
            first, replaced = pending.get((channels, repetition), ({}, []))
            for arm in order:
                s.run("m9_s", arm, channels, condition, s.run_kind, repetition,
                      first_attempt=first.get(arm, 1), replaces=" ".join(replaced))
            done_here.append(f"{channels}ch_r{repetition}")
        status = "completed"
    finally:  # also when the session stops: what it ran and what is left
        complete, _ = sweep_state(load_records(earlier + [s.out], ("m9_s",)), M9_ARMS)
        s.write_result([("sweep", "m9_s"), ("session_status", status),
                        ("p_cap_s", p_cap if p_cap == "missing" else f"{float(p_cap):.4f}"),
                        ("p_cap_s_session", s.m9_p_cap_session or "none"), ("n_30", m9_n30(p_cap)),
                        *((f"saturation_{k}", v) for k, v in labels),
                        ("model_sha256_fixed", s.m9_model or "none"),
                        ("earlier_sessions", " ".join(d.name for d in earlier) or "none"),
                        ("repetitions_run_here", " ".join(done_here) or "none"),
                        ("repetitions_left", " ".join(f"{p[0]}ch_r{p[2]}" for p in plan if key(p) not in complete)
                         or "none"),
                        ("arm_orders", " ".join(f"r{r}:{''.join(o)}" for r, o in sorted(M9_ORDER.items())))]
                       + m9_rows(s), s.run_kind)


def m9_check_plan(part):
    """[(phase, arm, channels)] of m9-check's part, in run order (M9 §8 step 3), all at the main condition. default:
    C with every option at its default at 2 channels (m9_default, as M1's 32_main_C_2ch_r1), the unchanged arms'
    run; arms: one run of B and one of C with the YOLOv8s model at 8 channels (m9_check)."""
    if part == "default":
        return [("m9_default", "C", 2)]
    return [("m9_check", arm, M9_H1_POINT[0]) for arm in M9_ARMS]


def cmd_m9_check(s):
    """M9 §8 step 3: m9-check's part (m9_check_plan), with windows of 10 s, before freeze-m9. tools/m9_checks.py judges
    the runs. result.csv names each run by its phase, arm and channels."""
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        for phase, arm, channels in m9_check_plan(s.args.part):
            valid, run_dir = s.run(phase, arm, channels, "main", "check")
            rows.append((f"{phase}_{arm}_{channels}ch_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran
        s.write_result([("part", s.args.part), ("session_status", status),
                        ("model_sha256_fixed", s.m9_model or "none")] + rows + m9_rows(s), "check")


def cmd_m8_marker(args):
    """M8 §4 for a session that another tool runs (tools/m8_calib.sh, the session of P_cap,A55): --step start removes
    an earlier session_done on the stream PC, as Session.start_server does; --step end writes sshd.txt in the
    session's directory (--out) from --since, the start of its idle period, and then, as its very last step,
    session_done with the directory's name, as Session.end does. Each logs to <out>/marker.log. Exit 0, or 1 when the
    stream PC could not be reached at the start."""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    s = Session.__new__(Session)  # only the parts the two steps use
    s.out, s.args = out, args
    s.log = open(out / "marker.log", "a", encoding="utf-8")
    try:
        if args.step == "start":
            try:
                s.pc(f"rm -f ~/{PC_REPO}/stream-server/{SESSION_DONE}")
            except Stop as e:
                s.say(f"could not remove an earlier {SESSION_DONE} on the stream PC: {e}")
                return 1
            s.say(f"removed any earlier {SESSION_DONE} on the stream PC (M8 §4)")
            return 0
        s.created = s.idle_start = parse_utc(args.since)
        s.write_sshd()
        s.write_session_done()
        return 0
    finally:
        s.log.close()


def cmd_m6_check(s):
    """M6 §8 step 3: one run of C with every option at its default at 2 channels, then one run of each arm at
    the point, with windows of 10 s, before freeze-m6. tools/m6_checks.py judges them."""
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        channels, condition, arm = M6_DEFAULT
        valid, run_dir = s.run("m6_default", arm, channels, condition, "check")
        rows.append(("default_run", run_dir.name if valid else "invalid_x2"))
        channels, condition = M6_CHECK
        for arm in m6_arms():
            valid, run_dir = s.run("m6_check", arm, channels, condition, "check")
            rows.append((f"{arm}_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran
        s.write_result([("session_status", status)] + rows + m6_rows(s), "check")


def m4_rows(s):
    """M4's rows of result.csv: the calib_npu session that gave the labels, each arm's label at the point
    (M4 §3.2), and the SHA-256 of the build's four post-processing objects (M4 §8 step 3)."""
    return ([("calib_npu_session", str(s.calib) if s.calib else "none")]
            + [(f"saturation_{arm}", s.labels[arm]) for arm in M4_MODELS]
            + list(post_object_hashes(M4_POST_OBJECTS).items()))


def cmd_m2_check(s):
    """M2 §7 step 3: one run of each arm at 8 channels, main condition, staggered, before freeze-m2."""
    channels, condition, arms = M2_CHECK
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        for arm in arms:
            valid, run_dir = s.run("m2_check", arm, channels, condition, "check")
            rows.append((f"{arm}_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran, and the objects it ran with (M2 §4)
        s.write_result([("session_status", status)] + rows + list(post_object_hashes().items()), "check")


def cmd_m4_check(s):
    """M4 §8 step 3, "Arms": one run of each arm, C8 then C10, at 8 channels, main condition, staggered,
    before freeze-m4."""
    channels, condition, arms = M4_CHECK
    write_idle_baseline(s, "check")
    rows, status = [], "stopped"
    try:
        for arm in arms:
            valid, run_dir = s.run("m4_check", arm, channels, condition, "check")
            rows.append((f"{arm}_run", run_dir.name if valid else "invalid_x2"))
        status = "completed"
    finally:  # also when the session stops: what it ran, its labels and its objects
        s.write_result([("session_status", status)] + rows + m4_rows(s), "check")


def cmd_h3(s):
    a = s.args
    write_idle_baseline(s, s.run_kind)
    earlier = [] if s.smoke else sweep_sessions("h3", s.out)
    gen, nxt, n, continued, replaced = h3_replay(h3_trials(load_records(earlier, H3_PHASES)), a.cap, a.start)
    s.say(f"h3: {len(earlier)} earlier sessions; " + (f"next {nxt[:4]}" if nxt else f"already done: {n}"))
    status = "stopped"
    try:
        while nxt is not None:
            variant, phase, channels, repetition, _ = nxt
            key = nxt[:4]
            valid, run_dir = s.run(phase, variant, channels, "main", s.run_kind, repetition,
                                   first_attempt=continued.pop(key, 1), replaces=" ".join(replaced.pop(key, [])))
            ok = valid and sustained(read_csv(run_dir / "channels.csv")[1])
            try:
                nxt = gen.send(ok)
            except StopIteration as e:
                nxt, n = None, e.value
        status = "completed"
    finally:  # also when the session stops: where the search is
        s.write_result([("session_status", status), ("n_B", n["B"] if n else "not yet"),
                        ("n_C", n["C"] if n else "not yet"), ("next_run", " ".join(map(str, nxt[:4])) if nxt else "none"),
                        ("limit", a.cap), ("earlier_sessions", " ".join(d.name for d in earlier) or "none")],
                       s.run_kind)


def loop_channels():
    """[(channel, video, duration in s)] for the first channel of each video in the assignment."""
    durations = {}
    for line in Path(MANIFEST).read_text(encoding="utf-8").splitlines()[1:]:
        f = line.split("\t")
        durations[f[0] + ".mp4"] = float(f[11])
    out = []
    for line in Path(ASSIGNMENT).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            ch, video = line.split()
            if video not in durations:
                raise Stop(f"{video} is not in {MANIFEST}")
            if video not in [v for _, v, _ in out]:
                out.append((ch, video, durations[video]))
    return out


def cmd_loop_check(s):
    rows = []
    for ch, video, duration in s.loops:
        loops = loops_in_window(duration, s.args.warmup, s.args.duration)
        valid, run_dir = s.run("loop", "none", 1, "main", "check", source=f"rtsp://{SERVER}:{RTSP_PORT}/{ch}")
        drops = int(read_csv(run_dir / "channels.csv")[1][0]["decoder_drops"]) if valid else None
        ok = valid and loops >= 2 and drops == 0
        rows += [(f"{video}_channel", ch), (f"{video}_loop_points_in_window", loops),
                 (f"{video}_decoder_drops", drops if drops is not None else "invalid_x2"),
                 (f"{video}_passed", int(ok))]
    rows.append(("passed", int(all(v == 1 for k, v in rows if k.endswith("_passed")))))
    s.write_result(rows, "check")


def cmd_thermal(s):
    rows, passed = [], True
    for condition, channels in (("aux", AUX_MAX), ("main", max(main_set(s.args.limit)))):
        valid, run_dir = s.run("thermal", "B", channels, condition, "calibration")
        if valid:
            samples = read_csv(run_dir / "samples.csv")[1]  # a valid run has every trip zone (judge)
            problems = thermal_problems(samples, s.fixed, s.trips)
            (run_dir / "thermal_check.txt").write_text("\n".join(problems or ["pass"]) + "\n")
            state = "passed" if not problems else f"failed ({len(problems)} samples)"
        else:
            problems, state = ["invalid x2"], "invalid_x2"
        passed &= not problems
        rows.append((f"{condition}_{channels}ch", state))
    rows.append(("passed", int(passed)))
    s.write_result(rows, "calibration")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["limit", "loop-check", "thermal", "sweep", "h3", "m2-check", "m4-check",
                                        "m6-check", "m7-check", "m8-check", "m8-marker", "m9-check"])
    ap.add_argument("sweep", nargs="?", choices=list(SWEEPS), help="sweep: which one")
    ap.add_argument("--out")
    ap.add_argument("--limit", type=int, help="thermal: L, which gives the largest main count")
    ap.add_argument("--idle-s", type=int, default=PROTOCOL["idle_s"])
    ap.add_argument("--warmup", type=int, default=PROTOCOL["warmup"])
    ap.add_argument("--duration", type=int, help=f"the window, s (default {PROTOCOL['duration']}; m6-check: "
                                                 f"{M6_CHECK_DURATION}, M6 §8 step 3; m7-check: {M7_CHECK_DURATION}, "
                                                 f"M7 §8 step 3; m8-check: {M8_CHECK_DURATION}, M8 §8 step 3; "
                                                 f"m9-check: {M9_CHECK_DURATION}, M9 §8 step 3)")
    ap.add_argument("--gate-s", type=int, default=PROTOCOL["gate_s"])
    ap.add_argument("--start", type=int, default=PROTOCOL["start"])
    ap.add_argument("--cap", type=int, default=PROTOCOL["cap"])
    ap.add_argument("--counts", type=int, nargs="+", help="sweep, smoke tests only: these counts of the sweep")
    ap.add_argument("--set", choices=list(VIDEO_SETS), help="loop-check: the video set (default m1)")
    ap.add_argument("--calib", help="m4-check, and an m4 sweep as a smoke test: the tools/m4_calib.sh session whose "
                                    "saturation labels decide rule 3 (M4 §3.2)")
    ap.add_argument("--part", choices=tuple(dict.fromkeys(M7_CHECK_PARTS + M8_CHECK_PARTS + M9_CHECK_PARTS)),
                    help="m7-check: counters (Ck's run, which comes first) or rest (M7 §8 step 3); m8-check: arms or "
                         "stagger_again (M8 §8 step 3, §5); m9-check: default or arms (M9 §8 step 3)")
    ap.add_argument("--cores", choices=["a55"], help="limit: every run on cpu0-3, the search of L_A55 (M8 §8 step 2)")
    ap.add_argument("--step", choices=["start", "end"], help="m8-marker: the session's start or its end (M8 §4)")
    ap.add_argument("--since", help="m8-marker --step end: the start of the session's idle period, UTC")
    args = ap.parse_args(argv)
    if (args.command == "m8-marker") != (args.step is not None):
        ap.error("m8-marker needs --step start or end; the other commands take none")
    if args.command == "m8-marker":  # M8 §4, for tools/m8_calib.sh: no session of its own
        if not args.out or (args.step == "end") != (args.since is not None):
            ap.error("m8-marker needs --out DIR, and --since UTC with --step end only")
        if args.since is not None:
            try:
                parse_utc(args.since)
            except ValueError:
                ap.error(f"--since is not a UTC time: {args.since!r}")
        return cmd_m8_marker(args)
    if args.duration is None:
        args.duration = {"m6-check": M6_CHECK_DURATION, "m7-check": M7_CHECK_DURATION,
                         "m8-check": M8_CHECK_DURATION,
                         "m9-check": M9_CHECK_DURATION}.get(args.command, PROTOCOL["duration"])
    if (args.command == "sweep") != (args.sweep is not None):
        ap.error(f"sweep needs one of {', '.join(SWEEPS)}; the other commands take none")
    parts = {"m7-check": M7_CHECK_PARTS, "m8-check": M8_CHECK_PARTS, "m9-check": M9_CHECK_PARTS}
    if (args.command in parts) != (args.part is not None) or args.part not in parts.get(args.command, (None,)):
        ap.error(f"m7-check needs --part {' or '.join(M7_CHECK_PARTS)}, m8-check --part {' or '.join(M8_CHECK_PARTS)}, "
                 f"m9-check --part {' or '.join(M9_CHECK_PARTS)}; the other commands take none")
    if args.cores and args.command != "limit":
        ap.error("--cores is for limit (M8 §8 step 2)")
    if args.counts and (args.command != "sweep" or not set(args.counts) <= set(SWEEPS[args.sweep][0])
                        or len(set(args.counts)) != len(args.counts)):
        ap.error("--counts is for sweep, with distinct counts of that sweep")
    if args.limit is not None and args.command != "thermal":
        ap.error("--limit is for thermal")
    if args.set and args.command != "loop-check":
        ap.error("--set is for loop-check; sweep 4k uses the 4K set by itself")
    m4 = args.command == "m4-check" or is_m4(args.sweep)
    if args.calib and not m4:
        ap.error("--calib is for m4-check and the m4 sweeps")
    if args.calib and not (Path(args.calib) / "m4_calibration.csv").exists():
        ap.error(f"{args.calib} has no m4_calibration.csv (tools/m4_calib_summary.py)")
    video_set = args.set or ("4k" if args.sweep == "4k" else "m1")
    global ASSIGNMENT, PC_VIDEOS, MANIFEST, VIDEO_SHA256
    ASSIGNMENT, PC_VIDEOS, MANIFEST, VIDEO_SHA256 = VIDEO_SETS[video_set]
    if args.command == "thermal" and not (args.limit and 1 <= args.limit <= 32):
        ap.error("thermal needs --limit L (1..32)")
    if args.idle_s < 60:
        ap.error("--idle-s must be at least 60")
    if not 1 <= args.start <= args.cap <= 32:
        ap.error("need 1 <= --start <= --cap <= 32 (the assignment has 32 channels)")
    now = f"{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}"
    smoke = any(getattr(args, k) != v for k, v in PROTOCOL.items()) or bool(args.counts) \
        or (bool(args.calib) and args.command == "sweep")
    if args.command in ("sweep", "h3"):
        name = args.sweep or "h3"
        run_kind = "check" if smoke else session_kind(name)
        if args.out and Path(args.out).parent != Path("results", run_kind):
            ap.error(f"this session goes to results/{run_kind}/" + ("" if smoke else "<UTC>_" + name))
        if args.out and not smoke and not re.fullmatch(SESSION_NAME + re.escape(name), Path(args.out).name):
            ap.error(f"a protocol session is named <UTC>_{name}, where the next one finds it")
        args.out = args.out or f"results/{run_kind}/{now}_{name}" + ("_smoke" if smoke else "")
    elif args.cores == "a55":  # M8 §8 step 2: a protocol session in results/calibration/<UTC>_limit_a55
        run_kind = "check" if smoke else "calibration"
        if args.out and Path(args.out).parent != Path("results", run_kind):
            ap.error(f"this session goes to results/{run_kind}/" + ("" if smoke else f"<UTC>_{LIMIT_A55}"))
        if args.out and not smoke and not re.fullmatch(SESSION_NAME + LIMIT_A55, Path(args.out).name):
            ap.error(f"a protocol session is named <UTC>_{LIMIT_A55}, where m8_cap finds it")
        args.out = args.out or f"results/{run_kind}/{now}_{LIMIT_A55}" + ("_smoke" if smoke else "")
    else:
        kind = {"limit": "limit", "loop-check": "loop", "thermal": "thermal", "m2-check": "m2_check",
                "m4-check": "m4_check", "m6-check": "m6_check",
                "m7-check": f"m7_check_{args.part}",  # M7 §8 step 3: one record per part
                "m8-check": f"m8_check_{args.part}",  # M8 §8 step 3: the same
                "m9-check": f"m9_check_{args.part}"}[args.command]  # M9 §8 step 3: the same
        run_kind = "check" if kind in ("loop", "m2_check", "m4_check", "m6_check") or args.command in (
            "m7-check", "m8-check", "m9-check") else "calibration"
        args.out = args.out or f"results/{run_kind}/{now}_{kind}" + (f"_{video_set}" if video_set != "m1" else "")

    def on_signal(signum, _frame):
        raise Interrupted(f"signal {signal.Signals(signum).name}")

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGHUP, on_signal)
    try:
        this = (args.sweep or "h3") if args.command in ("sweep", "h3") and not smoke else None
        # M3's sweeps stand outside the others' order (M3 §3): they do not wait for the others' redos.
        # So do M6's sweep (M6 §4), and m6-check, M7's sweeps and m7-check (M7 §4: as M6 §4), and M8's sessions.
        outside = (is_m3(args.sweep) or m6_session(args) or m7_session(args) or m8_session(args)
                   or m9_session(args))  # M9 §4: as M8's
        waiting = [] if outside else [w for w in redo_pending() if w != this]
        if waiting:
            raise Stop(f"not starting: {', '.join(waiting)} has a repetition to redo, so its next session comes "
                       "first (docs/notes/comparison.md)")
        if args.cores == "a55" and not smoke:  # M8 §8 step 3: the search is not run again once L_A55 is fixed
            value, sessions = m8_l_a55()
            if value is not None:
                raise Stop(f"not starting: L_A55 is fixed ({value}) by {', '.join(sessions)} (M8 §2, §8 step 3)")
        if this:
            problem = m3_order_problem(this) if is_m3(this) else m6_order_problem(this) if is_m6(this) else \
                m7_order_problem(this) if is_m7(this) else m8_order_problem(this) if is_m8(this) else \
                m9_order_problem(this) if is_m9(this) else order_problem(this)
            if problem:
                raise Stop(f"not starting: {problem} (docs/notes/comparison.md)")
        # Not freeze-m2 or freeze-m4: the checks come before them.
        problem = equivalence_problem() if args.command in ("m2-check", "m4-check") else None
        if problem:
            raise Stop(f"not starting: {problem}")
        if m4:
            problems = m4_model_problems()
            if problems:
                raise Stop("not starting: " + "; ".join(problems))
            # M4 §3.2: the labels at the point. order_problem has checked a protocol sweep's calib_npu session.
            point = M4_POINTS[args.sweep or "m4_check"]
            calib, why = (Path(args.calib), None) if args.calib else \
                m4_calib_choice(*freeze_m4_registration()) if args.command == "sweep" else (None, "m4-check")
            if calib is None and args.command == "sweep" and not smoke:
                raise Stop(f"not starting: {why}")
            labels = m4_labels(calib / "m4_calibration.csv", point) if calib else dict.fromkeys(M4_MODELS, "unknown")
            calib_sha = file_sha256(calib / "m4_calibration.csv") if calib else "none"
        m9_p_cap, m9_p_cap_session, m9_model = None, None, None
        if m9_session(args):  # M9 §1, §4: the model as fixed, and for the sweep P_cap,s as the amendment fixed it
            if args.command == "sweep" or args.part == "arms":
                problem = m9_model_problem()
                if problem:
                    raise Stop(f"not starting: {problem}")
                m9_model = m9_model_sha256()
            if args.command == "sweep":
                m9_p_cap, m9_p_cap_session = m9_p_cap_s()
                if m9_p_cap is None:  # a smoke test before the amendment: no rule 3, no 30 fps point
                    if not smoke:
                        raise Stop("not starting: P_cap,s is not fixed (M9_P_CAP_S, M9 §8 step 4)")
                    m9_p_cap = "missing"
        s = Session(args)
        s.smoke, s.run_kind = smoke, run_kind
        s.m9_p_cap, s.m9_p_cap_session, s.m9_model = m9_p_cap, m9_p_cap_session, m9_model
        if m4:
            s.labels, s.calib = labels, calib
            with open(s.out / "saturation.txt", "w", encoding="utf-8") as f:  # before any run (m4_pinned_calib)
                f.write(f"calib_npu_session: {calib or 'none'}\ncalib_npu_csv_sha256: {calib_sha}\npoint: {point}\n"
                        + "".join(f"label_{k}: {v}\n" for k, v in labels.items()))
                durable(f)
            s.say(f"saturation at the {point} point: " + ", ".join(f"{k} {v}" for k, v in labels.items())
                  + f" (from {calib or 'no calib_npu session'}; rule 3 only where unsaturated, M4 §3.2)")
        if args.command == "loop-check":
            s.loops = loop_channels()  # before the idle period, so a bad input fails at once
    except Stop as e:
        print(f"stream_session: {e}", file=sys.stderr)
        return 2
    try:
        s.start()
        {"limit": cmd_limit, "loop-check": cmd_loop_check, "thermal": cmd_thermal, "sweep": cmd_sweep,
         "h3": cmd_h3, "m2-check": cmd_m2_check, "m4-check": cmd_m4_check,
         "m6-check": cmd_m6_check, "m7-check": cmd_m7_check, "m8-check": cmd_m8_check,
         "m9-check": cmd_m9_check}[args.command](s)
        status = 0
    except Stop as e:
        s.say(f"stopped: {e}")
        status = 1
    finally:
        s.end()
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
