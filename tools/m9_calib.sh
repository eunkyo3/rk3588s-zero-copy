#!/bin/sh
# M9's NPU capacity with the larger model, P_cap,s (prereg/M9.md §1, §3, §5, §8 step 3): one session as
# A7's (tools/calib_npu.sh), whose idle period, baseline and cooldown gate this copies, with 3 runs of
# calib_npu --with-post on 3 NPU cores with the YOLOv8s model and M1's post-processing, each followed by
# one raw run on 1 core.
#   - Before the session: A7's tensor set (SHA-256 below) and M9's YOLOv8s model, whose SHA-256 is
#     kYolov8sSha256 of src/core/report.h. While that is empty (before the conversion is recorded) no
#     session starts.
#   - Before each run: the cooldown gate, then tools/collect_env.sh (PROTOCOL §9.1).
#   - An invalid run (calib_npu exit code other than 0: rule 1, or bound outputs that differ from
#     rknn_outputs_get, A7) is repeated once, after the gate; both are kept.
#   - Every run's header carries freeze-m1's commit (PROTOCOL §1.4) and prereg-m9's (calib_npu writes it).
#   - P_cap,s is the median inferences per second of the valid --with-post runs: tools/m9_checks.py and
#     tools/stream_session.py (m9_p_cap_s) read it from this session's records.
# It is made once, last among the checks of §8 step 3, with the build to be frozen (§5).
# If the gate holds a run back until 30 minutes have passed since the previous run, the session has
# ended (PROTOCOL §2): the script stops, and its runs are kept.
# M9 §4's rule on connections applies (§8 step 3), as M8 §4's did to tools/m8_calib.sh: once its directory
# exists, the session removes an earlier session_done on the stream PC; at its end, also when it stops
# early or is stopped by a signal, it writes sshd.txt from the start of its idle period (of the session, if
# it stopped before that) and then, as its very last step, session_done naming the session. Both steps are
# tools/stream_session.py's (m8-marker).
# Usage, on the board as root from the repository:
#   COOLING=<text> AMBIENT_C=<°C> tools/m9_calib.sh <tensors.u8> [out_dir]
#   (env: RUN_KIND, default calibration, or check for a smoke test; IDLE_S, default 600; WARMUP_S and
#    DURATION_S, default 20 and 120. The settings are recorded in session.txt, and only a session with
#    these defaults is P_cap,s's.)
#   <tensors.u8> needs the record tools/dump_tensor writes next to it (<tensors>.json).
set -u

TENSORS_SHA256=051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67  # A7
MODEL=models/yolov8s_i8.rknn
FREEZE_M1_COMMIT=2eec964d27545e081a44bc5ead01bbfcd2905a54  # docs/notes/env.md, Registration

fail() {
    echo "m9_calib.sh: $1" >&2
    exit 1
}

[ $# -ge 1 ] || fail "usage: COOLING=... AMBIENT_C=... tools/m9_calib.sh <tensors.u8> [out_dir]"
TENSORS=$1
RUN_KIND=${RUN_KIND:-calibration}
OUT=${2:-results/$RUN_KIND/$(date -u +%Y%m%dT%H%M%SZ)_p_cap_s}
IDLE_S=${IDLE_S:-600}
WARMUP_S=${WARMUP_S:-20}
DURATION_S=${DURATION_S:-120}
[ -n "${COOLING:-}" ] && [ -n "${AMBIENT_C:-}" ] || fail "set COOLING and AMBIENT_C (PROTOCOL §2)"
case $RUN_KIND in
    calibration | check) ;;
    *) fail "RUN_KIND must be calibration or check" ;;
esac
for v in IDLE_S WARMUP_S DURATION_S; do
    eval "x=\$$v"
    case $x in
        '' | *[!0-9]*) fail "$v must be a whole number of seconds" ;;
    esac
done
[ "$IDLE_S" -ge 60 ] || fail "IDLE_S must be at least 60"
[ -f "$TENSORS" ] || fail "no $TENSORS"
record=${TENSORS%.u8}.json
[ -f "$record" ] || fail "no $record: the generating path must be recorded (PROTOCOL §6.2)"
[ -x ./build/calib_npu ] || fail "no ./build/calib_npu"
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT")" ]; then
    fail "$OUT is not empty: every earlier run is kept (PROTOCOL §9.3)"
fi
# The files are checked before the session directory exists, so a wrong one leaves nothing behind.
MODEL_SHA256=$(sed -n 's/^constexpr const char\* kYolov8sSha256 = "\([0-9a-f]*\)";.*/\1/p' src/core/report.h)
[ ${#MODEL_SHA256} -eq 64 ] ||
    fail "the YOLOv8s model's SHA-256 is not fixed in src/core/report.h yet (M9 §1, §8 step 4)"
tensors_line=$(cd "$(dirname "$TENSORS")" && sha256sum "$(basename "$TENSORS")") || fail "sha256sum failed"
sha=${tensors_line%% *}
[ "$sha" = "$TENSORS_SHA256" ] || fail "$TENSORS is not A7's tensor set (SHA-256 $sha)"
grep -q "\"tensors_sha256\": \"$sha\"" "$record" || fail "$TENSORS does not match the SHA-256 in $record"
[ -f "$MODEL" ] || fail "no $MODEL"
model_line=$(sha256sum "$MODEL") || fail "sha256sum of the model failed"
[ "${model_line%% *}" = "$MODEL_SHA256" ] || fail "$MODEL is not M9's YOLOv8s (M9 §1)"

mkdir -p "$OUT" || fail "cannot create $OUT"
# M9 §4: from here on the session ends with sshd.txt and session_done, whatever stops it.
idle_start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
session_end() {
    status=$?
    trap - EXIT
    python3 tools/stream_session.py m8-marker --step end --out "$OUT" --since "$idle_start" ||
        echo "m9_calib.sh: the markers of the session's end failed (see $OUT/marker.log)" >&2
    exit "$status"
}
trap session_end EXIT
trap 'exit 1' HUP INT TERM
python3 tools/stream_session.py m8-marker --step start --out "$OUT" ||
    fail "cannot remove an earlier session_done on the stream PC (see $OUT/marker.log)"
printf 'run_kind: %s\nmodel: yolov8s\ncpus: a76\ncooling: %s\nambient_c: %s\nidle_s: %s\nwarmup_s: %s\nduration_s: %s\n' \
    "$RUN_KIND" "$COOLING" "$AMBIENT_C" "$IDLE_S" "$WARMUP_S" "$DURATION_S" >"$OUT/session.txt"
echo "$tensors_line" >"$OUT/tensors.sha256"
echo "$model_line" >"$OUT/model.sha256"
# Not as .json: the record's start_time_utc is the set's dump time (2026-11-02), which
# tools/check_prereg_order.py would read as this session's start.
cp "$record" "$OUT/tensor_set.record" || fail "cannot copy $record"
tools/set_perf_mode.sh >"$OUT/perf_mode.txt" || fail "set_perf_mode.sh failed"
tools/collect_env.sh >"$OUT/env.txt" || fail "collect_env.sh failed"

soc=
for z in /sys/class/thermal/thermal_zone*; do
    [ "$(cat "$z/type")" = soc-thermal ] && soc=$z/temp
done
[ -n "$soc" ] || fail "no soc-thermal zone"
# soc-thermal in m°C into soc_now (not in a subshell, so fail stops the script).
read_soc() {
    soc_now=$(cat "$soc")
    case $soc_now in
        '' | *[!0-9]*) fail "cannot read $soc" ;;
    esac
}
# /proc/uptime in hundredths of a second (the kernel prints two decimals).
uptime_cs() { cut -d' ' -f1 /proc/uptime | tr -d .; }

# PROTOCOL §9.2: the session starts idle; the baseline is the mean soc-thermal temperature over the
# last 60 s.
idle_start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "idle for $IDLE_S s"
sum=0
i=0
while [ "$i" -lt "$IDLE_S" ]; do
    sleep 1
    i=$((i + 1))
    if [ "$i" -gt $((IDLE_S - 60)) ]; then
        read_soc
        sum=$((sum + soc_now))
    fi
done
baseline=$((sum / 60))
printf 'idle_s: %s\nsoc_thermal_baseline_mc: %s\n' "$IDLE_S" "$baseline" | tee "$OUT/baseline.txt"
last_end=$(uptime_cs)

# A run starts when soc-thermal is at most 3 °C above the baseline and the previous run ended at
# least 60 s ago. soc_now then holds the temperature that passed.
gate() {
    while :; do
        read_soc
        since=$(($(uptime_cs) - last_end))
        # 30 minutes less a minute for collect_env.sh and loading the tensors.
        [ "$since" -lt 174000 ] || fail "no run for 30 minutes: the session has ended (PROTOCOL §2)"
        if [ "$soc_now" -le $((baseline + 3000)) ] && [ "$since" -ge 6000 ]; then
            return
        fi
        sleep 1
    done
}

printf 'repetition\tmeasurement\tcores\tcpus\tattempt\tdir\texit\tgate_soc_mc\tstart_utc\tend_utc\n' >"$OUT/runs.tsv"
# run <repetition> <p_cap|npu_raw> <cores>
run() {
    for attempt in 1 2; do
        gate
        temp=$soc_now
        name=${2}_s_${3}c_r${1}
        [ "$attempt" -eq 1 ] || name=${name}_repeat
        flag=
        [ "$2" = p_cap ] && flag=--with-post
        tools/collect_env.sh >"$OUT/$name.env.txt" || fail "collect_env.sh failed"
        start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
        # $flag is unquoted on purpose: it is empty or one word. A run takes about 150 s; the limit is
        # tools/m4_calib.sh's, calib_npu.sh's 600 s at the defaults.
        # shellcheck disable=SC2086
        timeout -k 30 $((WARMUP_S + DURATION_S + 460)) ./build/calib_npu --tensors "$TENSORS" $flag \
            --cores "$3" --model "$MODEL" --repetition "$1" --run-kind "$RUN_KIND" \
            --freeze-commit "$FREEZE_M1_COMMIT" --warmup "$WARMUP_S" --duration "$DURATION_S" \
            --fixed-clocks "$OUT/perf_mode.txt" --out "$OUT/$name" >"$OUT/$name.log" 2>&1
        status=$?
        last_end=$(uptime_cs)
        printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" a76 "$attempt" "$name" "$status" "$temp" \
            "$start" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >>"$OUT/runs.tsv"
        echo "$name: exit $status, $(grep '^inferences_per_s:' "$OUT/$name.log")"
        [ "$status" -eq 0 ] && return
    done
    echo "$2 $3 cores, repetition $1: invalid x2"
}

for rep in 1 2 3; do
    run "$rep" p_cap 3
    run "$rep" npu_raw 1
done
tools/collect_env.sh >"$OUT/env_end.txt" || fail "collect_env.sh failed"
echo "collected in $OUT: tools/m9_checks.py gives P_cap,s"
