[한국어](AMENDMENTS.ko.md)

# Amendments

Append-only record of changes to [HYPOTHESES.md](HYPOTHESES.md) and [PROTOCOL.md](PROTOCOL.md) after `prereg-v1`, and of every value PROTOCOL §14 says is fixed later. Existing entries are never edited or removed. If the English and Korean entries disagree, the English entry governs.

Each entry has this form:

```
## A<number> — YYYY-MM-DD — <short title>
- Change:
- Reason:
- Affected data: (runs or results that must be redone, or "none")
- Release: (after freeze-m1 only: amend-A<number>)
```

## A1 — 2026-10-30 — Spike results: RGA core, context path, release policy, decoder buffers
- Change: fixes these values of PROTOCOL §14.
  - RGA core: `im_opt_t.core = IM_SCHEDULER_RGA3_CORE0 | IM_SCHEDULER_RGA3_CORE1`. The spike observed that the mask is honoured: with RGA3 core 1 alone, the load moved to core 1. The mask excludes RGA2.
  - Context path: late binding (§5.1). One dma-buf registers with all three contexts, so the symmetric context fallback of §5.4 is not used.
  - Release policy: freeing an RKNN memory object in one context leaves the other contexts working, so the release fallback of §5.4 is not used. At shutdown, RKNN memory objects are still freed before their fds are closed.
  - C path fallback: none. C2 works.
  - Decoder buffer cacheability: CPU-cached. The decoder allocates from the `system-dma32` heap (below 4 GiB, cached).
- Reason: results of the M1-0 spike, [docs/notes/spike.md](../docs/notes/spike.md).
- Affected data: none. No measurement has been made.
- Release: none (before `freeze-m1`).

## A2 — 2026-10-30 — OpenCV build
- Change: fixes the OpenCV build (PROTOCOL §14, before the first B run of M1-2).
  - Ubuntu packages `libopencv-core406t64` and `libopencv-imgproc406t64` 4.6.0+dfsg-13.1ubuntu1: OpenCV 4.6.0 for aarch64, baseline NEON FP16, parallel framework TBB 2021.11, built with GCC 13.2.0.
  - `libopencv_core.so.4.6.0` SHA-256 `270377fc59116c2045fae2891c03a5abdeabb5c58982afd7183bc715cdeca6b3`; `libopencv_imgproc.so.4.6.0` SHA-256 `9f2b345b4b666bab4ce3d6db44fd5ef312a49f98d9233720f501460e64d9ebef`.
  - The full `cv::getBuildInformation()` output is [docs/notes/opencv_build.txt](../docs/notes/opencv_build.txt) (SHA-256 `f639ef8a42c044303ee94b2dff3dcba728e4ae713302421c8943620588c7dd26`).
  - `bench_main` calls `cv::setNumThreads(1)` (PROTOCOL §8).
- Reason: PROTOCOL §14 fixes the OpenCV build before B runs for the first time.
- Affected data: none. No B run has been made.
- Release: none (before `freeze-m1`).

## A3 — 2026-10-30 — B's bind copies into a bound input buffer
- Change: PROTOCOL §5.2 makes B's `bind` a call to `rknn_inputs_set`. Instead, B's `bind` copies the slot with `memcpy` into an input buffer from `rknn_create_mem`, one per context, bound once as UINT8 NHWC with `rknn_set_io_mem`. A uses B's `bind` and changes the same way. The description of B in HYPOTHESES.md ("What is compared") changes with it: B copies into the NPU input with `memcpy`, not `rknn_inputs_set`.
- Reason: with librknnrt 2.3.2, a context whose input comes from `rknn_inputs_set` never writes the outputs bound with `rknn_set_io_mem`. B shares that output binding with C (§5.1, §5.3).
  - Measured with `tools/inputs_set_probe` on the first frame of video ① ([output](../docs/notes/preprocess/inputs_set_probe.txt)). The bound outputs were zeroed before each run.
    - After `rknn_inputs_set` and `rknn_run`, they were still zero, and post-processing found 370 boxes in them. `rknn_outputs_get` on the same input gave 17.
    - Binding the outputs again after `rknn_inputs_set` changed nothing.
    - After a `memcpy` into an input buffer bound with `rknn_set_io_mem`, they equalled `rknn_outputs_get`.
  - Reading B's outputs with `rknn_outputs_get` would give B an output copy that C does not make.
  - The `memcpy` keeps B's defining CPU copy into the NPU input, and an output binding identical to C's. `tools/compare_prepare` checks B's bound outputs against `rknn_outputs_get` on the first and the last of its 1,000 frames: equal.
- Affected data: none. No B run of `bench_main` had been made.
- Release: none (before `freeze-m1`).

## A4 — 2026-10-30 — Scaling: RGA3's kernel and OpenCV's interpolation
- Change: fixes RGA's scaling settings (PROTOCOL §14), and adds a third OpenCV choice to the two of §8.
  - RGA: `im_opt_t.interp` stays `IM_INTERP_DEFAULT`. RGA3 ignores it. On a noise frame, linear, cubic and average gave output byte-identical to the default, both as bare values and as `IM_INTERP(h, v)`, which sets librga's apply flags (`tools/rga_kernel`).
  - RGA3's kernel for 1920×1080 → 640×360, measured with impulses (`tools/rga_kernel`):
    - Output pixel (c, r) is the mean of input columns 3c+1…3c+3 and rows 3r+1…3r+3, for Y and for the chroma repeated to full resolution. That is a 3×3 box one pixel off OpenCV's `INTER_AREA` box (3c…3c+2).
    - The last output column and row give the frame's last column or row a weight of about 3/9.
    - RGA3 does not read the decoder's padding rows below the frame.
  - OpenCV for B and A: §8 allows `INTER_LINEAR` or `INTER_AREA`. This amendment adds a third choice and picks it: `INTER_AREA` with the luma box moved by one pixel to match RGA3, at exactly 1/3 scale.
    - That is `INTER_AREA` on the frame shifted by one pixel. The last row and column repeat the frame's edge, which gives the edge a weight of 2/9 instead of RGA3's about 3/9.
    - Chroma uses `INTER_AREA` at chroma resolution, unshifted.
    - The order stays: resize, then convert (BT.601 limited range).
- Reason: §8 fixes RGA's settings first, then picks OpenCV's interpolation by the lower §11.1 MAE against C. The one-pixel shift is a measured property of RGA3's fixed scaler, not a tuned parameter.
  - On the 1,000 frames of video ① (see A5), C against B had these MAEs: 4.50 with `INTER_LINEAR` (`tools/compare_prepare`), 3.78 with `INTER_AREA` (`tools/rga_probe`), 2.41 with the shifted `INTER_AREA` (`tools/compare_prepare`).
  - `tools/rga_probe` also tried other OpenCV interpolations, converting before resizing, and full models of RGA3 ([output](../docs/notes/preprocess/rga_probe_1000.txt)). These are diagnostics outside §8's choices. The closest, with 4:4:4 chroma, a custom color conversion and truncated averages, reached an MAE of 2.04, still above the registered 2. It is not used because it needs code outside OpenCV.
- Affected data: none.
- Release: none (before `freeze-m1`).

## A5 — 2026-10-30 — Equivalence relative to B's own admissible variants
- Change: the pass conditions of PROTOCOL §11.1 and §11.2 are replaced. These stay:
  - the inputs;
  - the border check, which is still a pass condition: every border element of every B and C tensor is 114;
  - the matching of §11.2;
  - the histograms.
- The new conditions compare C against a reference pair R.
  - **R:** B's preprocessing with plain `INTER_LINEAR` (`cv::resize` on both planes, no shift; §8's other choice), against B as used (A4), on the same frames.
  - In R, the `INTER_LINEAR` side takes C's place: its boxes are matched to B's and counted against B's.
  - **Tensor level:** the MAE of C against B is at most R's, and the minimum per-frame PSNR of C against B is at least R's.
  - **Detection level:**
    - (a) the share of matched pairs with IoU ≥ 0.95 and confidence difference ≤ 0.02 is at least R's;
    - (b) the share of frames whose counted boxes agree in every class is at least R's;
    - (c) the total number of boxes differs from B's by at most 2%: |N_C − N_B| / N_B ≤ 0.02. N counts every box post-processing returns (confidence ≥ 0.25 after NMS, every class, summed over the frames), not only the counted boxes of (b).
  - The registered §11.1 and §11.2 results are still computed and reported, and so is the box count per class.
- Reason: the registered conditions can only be met by pixel-identical tensors.
  - On 1,000 frames of video ① (Pexels 36330861, the only benchmark video with at least 1,000 frames), measured with `tools/compare_prepare` (greedy matching; [output](../docs/notes/preprocess/compare_v1_1000.txt)):

    | | C vs B | R |
    |---|---|---|
    | Tensor MAE | 2.41 | 4.54 |
    | Minimum PSNR | 34.36 dB | 28.52 dB |
    | Pairs within both thresholds | 41.8% | 28.4% |
    | Frames with equal counts | 52.4% | 34.7% |
    | All boxes, against B | +0.44% | −1.04% |

  - Under input differences this small, the INT8 model's confidences move by up to 0.26 between C and B, and by up to 0.34 between the two OpenCV variants.
  - The amended conditions require two things:
    - C differs from B no more than B's own admissible variants differ from each other.
    - The post-processing workload, measured as the total box count, matches.
  - **Per class:** R also misses 2% in 4 of the 8 classes with at least 100 boxes in B (person −2.02%, truck −3.98%, handbag +2.06%, stop sign −93.4%). The project owner chose the total over all classes. C's largest per-class deviations, bus +14.65% and stop sign +72.64%, are reported.
  - **Not an independent test:**
    - These criteria were chosen after C's and R's results on these frames were known, and after A4 had moved B's luma box toward C.
    - M1-4's check runs on video ① too, the only video with 1,000 frames.
    - R's tensor difference is close to that of C against `INTER_LINEAR` B (4.54 and 4.50) almost by construction, since B now approximates C.
- Affected data: none. Recorded before any equivalence run of M1-4.
- Release: none (before `freeze-m1`).

## A6 — 2026-10-30 — Zero-copy evidence: small copies inside the NPU runtime
- Change: none to the protocol. This records a criterion of §11.4 that was not met, and its cause, as §11.4 requires.
- Result, on video ① with default governors:
  - **Tools:**
    - `tools/zero_copy_evidence.sh` and `.py`: perf, 10 s per run ([output](../docs/notes/preprocess/zero_copy_evidence.txt)).
    - `tools/copy_sizes.sh` and `.py`: uprobes on `__memcpy_generic` and `__memmove_generic`, the variants glibc picks on this CPU, that record every call's length. 4 s of one channel, 20 or 21 inferences, no lost events ([output](../docs/notes/preprocess/copy_sizes.txt)). Kernel user-copies are not measured.
  - **Build:** all code is built with `-fno-omit-frame-pointer -fno-optimize-sibling-calls`, so a copy's caller stays on the stack. A first run without the second flag could not attribute B's `bind` copy, which was a tail call.
  - **perf, C:** copy samples with `prepare`, `bind` or `rknn_run` on the stack are 1.04% of all samples at 1 channel and 1.43% at 4 channels, above 0.5%. By the innermost of the three, at 1 / 4 channels:
    - `prepare`: 0 / 1. The 1 is the kernel copying an `fstat` result (the per-buffer cache key).
    - `bind`: 0 / 2. One is a copy of the `rknn_tensor_attr` struct in `bind` itself; the other is a stream write in libstdc++ (`basic_streambuf::xsputn`) inside `rknn_set_io_mem`.
    - `rknn_run`: 39 / 171. These are `__memcpy_generic` called from `librknnrt.so`, and kernel user-copies in the runtime's `ioctl` calls.
  - **What the copies move,** at 1 channel:
    - **C, under `rknn_run`** (21 inferences): 23,994 calls, 306,170 bytes. That is about 1,150 calls and 15 KB per inference, none longer than 512 bytes. Most are `std::vector` copies inside `librknnrt.so`, which go through `memmove`.
    - **C, under `prepare` and `bind`:** 903 calls, 33,726 bytes, none longer than 512 bytes.
    - **B, under `bind`** (20 frames): 20 calls of 1,228,800 bytes, one input tensor per frame.
    - **B, under `rknn_run`** (20 inferences): 23,408 calls, 297,640 bytes. These are the same runtime copies as C's. C also makes about 24 formatting copies per inference (`printf` and libstdc++ string writes) that B does not.
  - **Positive control, B (perf):**
    - `bind`: 78 / 473 samples, its input copy.
    - `rknn_run`: 29 / 113, the same runtime copies as C.
  - **C − none, total copy samples:** +33 at 1 channel, +75 at 4 channels. As copy shares, −0.96 and −1.61 points: the runs have different sample totals.
  - **Cause:** the criterion counts samples, not bytes. Inside `rknn_run`, the runtime makes about 1,150 small copies per inference, in B as in C. None is longer than 512 bytes, so none moves pixel or tensor data. Together they exceed 0.5% of samples.
  - **Not covered by this criterion:** the NPU's native outputs are NC1HWC2, and the pipeline binds them as NCHW INT8, about 1.2 MB per inference.
    - Binding the native NC1HWC2 layout fails in `rknn_run` ("unsupported tensor dtype … OutputOperator … fallback cpu failed"), also with `pass_through`. This suggests that the runtime converts the outputs on the CPU.
    - If it does, it uses code other than `memcpy` or `memmove`. `librknnrt.so` has no symbols, and 15.7% / 22.4% of C's samples end unresolved in it.
    - B binds its outputs the same way.
  - **strace:** C made no dma-buf `mmap` call. B's preprocessing threads made two `DMA_BUF_IOCTL_SYNC` calls on the same fd per frame, 50 frames in 10 s.
  - **Cache maintenance** (`dcache_*_poc`), at 1 / 4 channels: B 8.6% / 9.5%, C 28.4% / 26.2%, none 43.9% / 43.4%.
    - MPP itself syncs every decoded frame.
    - Under default governors, the CPU clock differs between runs, which distorts shares across runs.
- Consequence (§11.4):
  - The report states that C's zero-copy property was not met under the §11.4 perf criterion.
  - Every C result carries this label: "input path without CPU pixel copies; §11.4 perf criterion not met because of about 1,150 small copies (about 15 KB) per inference inside the NPU runtime, as in B".
  - The report also states the open question of the output conversion.
- Affected data: none.
- Release: none (before `freeze-m1`).

## A7 — 2026-11-02 — Fixed clocks, P_cap and the H2 auxiliary point
- Change: fixes these values of PROTOCOL §14 (M1-3), and departs from §8 and adds to §9.3 as follows.
  - **Fixed frequencies:** A55 (policy0) 1800 MHz, A76 policy4 and policy6 2208 MHz, DDR (`dmc`) 2112 MHz, NPU 1000 MHz. Every later run is checked against these values (§9.3 rule 1).
    - **Departure from §8:** §8 fixes the frequencies that *result* from the `performance` governor, that is, each domain's maximum. For both A76 clusters, the fixed value is instead 2208 MHz, below their maximum.
    - `tools/set_perf_mode.sh` sets the `performance` governor with each maximum at its fixed value. It fails if a value is not offered or not reached.
  - **`P_cap`** = 194.2083 inferences per second: the median of 194.5333, 194.1667 and 194.2083 (23,305 inferences completed in the 120 s window).
  - **H2 auxiliary point** = floor(0.8 × 194.2083 / 30) = 5 channels. So the auxiliary set (§6.3) is {1, 2, 3, 4, 5}. The point coincides with H2's 5-channel point, so H2's secondary verdicts (HYPOTHESES, H2) are taken at the same channel count as its verdicts.
  - **The `P_cap` part of the unsaturated condition** (§6.2): channels × fps ≤ 4661/30 ≈ 155.37, that is, at most 31 channels at the main condition and 5 at the auxiliary one. The boundary is fixed together with `L`, by a later amendment.
  - **Raw NPU limit**, for reference only: 70.7250 inferences per second on 1 core, 137.2250 on 2 and 199.2083 on 3.
  - **Addition to §9.3 for these runs:** a run of `tools/calib_npu` is also invalid if, after its window, a context's bound outputs differ from `rknn_outputs_get` on the same tensor (A3). No run was.
- Reason:
  - **A76 at 2208 MHz, not at their maximum** ([docs/notes/calibration/a76_tables.txt](../docs/notes/calibration/a76_tables.txt)):
    - The highest entry of policy4's frequency table changes between boots. It was 2304 MHz on the boot of 2026-10-30 and on the boot of 2026-11-02 at about 05:25 UTC. It was 2352 MHz on the boot of the M1-4 runs and on the boot of 2026-11-02 07:20 UTC.
    - The 05:25 boot was read by hand from sysfs; the others are in `collect_env.sh` output. policy6 showed 2352 MHz on all four.
    - A fixed value taken from the maximum would therefore differ between sessions, or make every run after a reboot invalid.
    - 2208 MHz is offered on both clusters on every boot seen. It is also the kernel's high-temperature cap for both A76 clusters (`h_limit=2208000000`, applied above 85 °C).
    - The A55 cluster and the NPU keep their maxima. Their high-temperature caps are 1608 and 800 MHz.
    - These caps are not the only limit: thermal throttling from `soc-thermal`'s 75 °C trip went lower on 2026-10-30, to 1416 MHz on the A55 cluster and 2016 MHz on the A76 clusters, with the NPU at 800 MHz (`docs/notes/env.md`, thermal observation). A clock sample below a fixed value, for either reason, makes the run invalid (§9.3 rule 1).
    - `tools/collect_env.sh` now records the frequency tables, the boot time and the `h_limit` caps before every run.
  - **Measurement:** `tools/calib_npu.sh`, session [results/calibration/20261102T073918Z_npu](../results/calibration/20261102T073918Z_npu), code `3789a7a`, ambient 28 °C, cooling "heatsink + always-on mini fan (unbranded, AliExpress)".
    - The session started with 10 minutes idle (`soc-thermal` baseline 39.9 °C), and every run passed the cooldown gate (§9.2).
    - 3 repetitions of the 4 measurements, interleaved. All 12 runs were valid: no clock sample below its fixed value, no temperature at a trip point (highest 55.5 °C).
  - **Tensor set** (§6.2): `tools/dump_tensor`, the first 1,000 frames of video ① (`file_source`), written by C's preprocessing (RGA3), into `system-uncached-dma32` buffers.
    - Its SHA-256 is `051d6f12…`. That is the hash of the `c.u8` that `tools/equivalence_dump` at code `669fb9b` wrote in the M1-4 deciding run, which is kept in Release `data-equivalence-20261102T011123Z`. The set is therefore that run's C input.
    - The set's own record (`tensors.json`) names code `38ddd37` with the then uncommitted `dump_tensor`.
  - **The raw limit keeps the bind of each step** (`rknn_set_io_mem`), which cycling the tensors needs: 0.014 to 0.021 ms per step, against 14.1 to 15.0 ms for `rknn_run`.
  - The cooling configuration is fixed by the thermal check (§12), not by this entry.
- Affected data: none. M1-4 ran with the default governors; its tensors and detections do not depend on the clocks.
- Release: none (before `freeze-m1`).

## A8 — 2026-11-03 — Held-out check of the equivalence criteria
- Change: registers, before it runs, a check that applies A5's criteria to videos they were not chosen on. A5's criteria stay in force, and M1-4's verdict under them stands.
  - **Inputs:** every frame of videos ②, ③ and ④ ([docs/notes/preprocess.md](../docs/notes/preprocess.md#benchmark-videos)), as prepared for the benchmark, read as `file_source`:

    | Video | Frames | SHA-256 |
    |---|---|---|
    | ② `pexels_29130409` | 752 | `e560dd8481d5fe1c615f208fae192fc7fd583097d202e785dc026eae8fb75b41` |
    | ③ `pexels_29969146` | 714 | `592b6847e2e63e07393af6f4a04b691be438c23eba2c73f79b021dca877c2772` |
    | ④ `pixabay_180386` | 948 | `2538f54d36e0d763ec3e13f9e606bf01e2d142fff82181eb156f792576b0555b` |

    According to the repository's records, B, C and R have not preprocessed or run inference on these videos before this entry. The only earlier run on them is the RTSP check of 2026-11-02, which decoded only (`--variant none`).
    The M1-3 sessions running while this entry is written use them too. The `L` search and the loop check decode only. The thermal check runs B alone: it records B's box count per frame, and no tensors. Nothing compares those runs with C or R.
  - **Procedure:** `tools/equivalence_holdout.sh` on the board.
    - It first checks each video's SHA-256 and frame count against the table, and stops if one differs.
    - For each video, `tools/equivalence_dump` runs C, B and R on every frame, as in M1-4: the same decoded frame for all three, NPU core 0, with the harness checks of M1-4.
    - Then `tools/equivalence_check.py --set` pools the three videos, in the order ②, ③, ④.
    - **Code:** a build that is not `-dirty`, whose latest amendment is A8, with no change under `src/`, `tools/`, `models/` or `CMakeLists.txt` since the merge of the pull request that adds this entry. So the check runs before any later amendment is merged.
  - **Which run decides:**
    - Every run is kept and reported. The first run whose check completes (exit 0 or 1) decides.
    - A run that stops earlier (exit 2 or 3, for example when a harness check fails) decides nothing. Its cause is recorded, and the check is run again.
    - If B's, C's or R's code changes before `freeze-m1`, M1-4 is redone (§15), and so is this check. The report then gives both results.
    - A rerun that needs changed code, after a stopped run or a change of B, C or R, runs on that code and names its amendment. The Code rule above applies to the first run only.
  - **Verdict:** A5's six conditions, unchanged, on the 2,414 pooled frames:
    - the border check of B and C;
    - C's MAE at most R's, and C's minimum per-frame PSNR at least R's;
    - (a) and (b) at least R's;
    - (c) C's total box count within 2% of B's.
  - **Reported, not verdicts:** each video's own results under A5, the registered criteria of §11.1 and §11.2 on the pool, and the box counts per class.
  - **What follows from the result:**
    - The result is reported whatever it is. A pass is reported as A5's equivalence holding on videos its criteria were not chosen on, together with any video that fails on its own.
    - A failure goes into the report's summary. Every hypothesis verdict then carries this caveat: B and C were shown equivalent under A5 only on video ①, the video A5's criteria were chosen on.
    - Either way, the comparison runs of §12 go ahead. §11.3 does not apply, because M1-4's verdict under A5, on its own input, stands.
    - No criterion, setting or implementation changes because of this check's result. A change made later for another reason needs its own amendment.
  - **Registration:** although this entry comes before `freeze-m1`, it gets a Release, `amend-A8`, created after the pull request that adds it is merged. Its `created_at` is the reference time (§1).
    - The check's results name A8 as the latest amendment, so `tools/check_prereg_order.py` checks that they start after that time.
    - The check runs before `freeze-m1`.
- Reason: A5's criteria were chosen after C's and R's results on video ① were known, and after A4 had moved B toward C (A5, "Not an independent test").
  - Applying them unchanged to videos that played no part in that choice tests whether they hold beyond the video they were chosen on. Fixing in advance what follows from each outcome keeps the result from being used selectively.
  - Videos ②, ③ and ④ each have fewer than the 1,000 frames §11 registers, so the check pools them.
    - The pool has 2,414 frames, comparable with the 1,000 frames A5's criteria were chosen on.
    - A single video has as few as 714 frames, which makes condition (c), a 2% bound on a box count, more sensitive to chance.
  - **Tool changes:**
    - `tools/equivalence_check.py` gains `--set DIR FRAMES`, which pools sources. Its single-source output is unchanged: on a test case of 120 frames, the old and new versions print the same report and write the same JSON.
    - `tools/equivalence_holdout.sh` is new.
- Affected data: none. M1-4's results and verdict are unchanged.
- Release: `amend-A8`.

## A9 — 2026-11-03 — `L`, main set, unsaturated boundary, channel assignment, cooling
- Change: fixes these values of PROTOCOL §14 (M1-3).
  - **`L` = 32,** at the cap of §6.1: 32 channels, the size of the channel assignment. All 28 runs of the search and its confirmation passed: 8 to 32 channels, then 3 more at 32 (§10).
  - **Main set** (§6.1): {1, 2, 4, 8, 12, 16, 32}.
  - **Unsaturated boundary** (§6.2, with A7): at most 31 channels at the main condition and 5 at the auxiliary one. In the main set, only 32 is saturated: 32 × 5 = 160 > 4661/30 ≈ 155.37.
  - **Channel-to-video assignment** (§3): [stream-server/assignment_m1.txt](../stream-server/assignment_m1.txt). Channel n plays video ((n − 1) mod 4) + 1: ch1 ①, ch2 ②, ch3 ③, ch4 ④, ch5 ①, and so on to ch32.
  - **Cooling configuration** (§12): a heatsink and an always-on mini fan (unbranded, AliExpress), as in every M1-3 session. The thermal check passed with it at 26 °C ambient.
  - **The loop check of §3** passed for all four videos.
  - **How these sessions judge their runs:** `tools/stream_session.py`, fixed before the runs in [docs/notes/calibration.md](../docs/notes/calibration.md).
    - Rule 4 of §9.3 is read from the stream server's log, whose times have one-second resolution. A line counts if its second lies between the warm-up start and the window end, both rounded down. In the window end's own second, the board's disconnect is exempt, because the bench disconnects right after the window.
    - External failures (§9.3): an input that ends early, or an unreadable server log, makes the run invalid. A stream server that is down, an unreadable server log, or a PC clock more than 5 ms behind or 100 ms ahead of the board's also stops the session.
    - In the thermal check, rule 1 is the check's criterion, not an invalidity. Every one-second sample counts, warm-up included.
  - **Time:** from 2026-11-03 02:19 UTC, the board takes its time from the stream PC's chrony over the wired link, instead of from `ntp.ubuntu.com` over Wi-Fi. From 04:10 UTC it polls the PC no less often than every 64 s. Both machines stay NTP-synchronized.
- Reason: the M1-3 sessions on 2026-11-03, each with 10 minutes idle, the cooldown gate and the environment before every run (§9.1, §9.2). Cooling as above.

  | Session | Time (UTC) | Code, amendment | Ambient | Result |
  |---|---|---|---|---|
  | [`L`](../results/calibration/20261103T000647Z_limit) | 00:16–01:51 | `9553f70`, A7 | 24 °C | 28 runs valid and passing; drift ≤ 0.033 s; no decoder drops |
  | [Loop check](../results/check/20261103T032849Z_loop) | 03:38–03:51 | `5c9bc80`, A8 | 25 °C in its header; the operator reported 26 °C at 03:50 | 4 runs valid; 3 to 5 loop points in each window, from each video's duration; no decoder drops |
  | [Thermal check](../results/calibration/20261103T035136Z_thermal) | 04:01–04:08 | `5c9bc80`, A8 | 26 °C | 2 runs valid (rule 3 applies to the 5-channel run only; 32 channels is saturated); no clock sample below its fixed value; highest `soc-thermal` 67.5 °C (trip point 75 °C) at 32 channels |

  - **Time:** the PC's clock minus the board's wandered from +8 ms (PC ahead) to beyond −5 ms. At 02:10 UTC it stopped the first loop check, after two valid runs, and the first thermal check before its first run.
    - The sessions run with the board on the PC's time recorded offsets of 0 to −3 ms, inside the bounds.
    - After the poll change at 04:10 UTC, `timesyncd` reported an offset of −0.14 ms, read by hand and not recorded. No session has run since.
  - **Build defect:** two later sessions, a loop check from 02:25 and a thermal check from 03:01 UTC, had every run crash at its end (exit −11).
    - `tools/deploy_board.sh` restored each file's original time. A build from `main` for the held-out check had rebuilt `pipeline.cpp` and `report.cpp` from `main`'s versions. The next deploy, from this branch, brought back its own versions of these files with older times, so make skipped them. The tools whose commit define changed, `bench_main` among them, were rebuilt against this branch's `RunResult`. Objects of two versions were linked together.
    - Commit `5c9bc80` makes the copy take the time of extraction, so each deploy rebuilds every file it copies.
    - The `L` session is not affected. Its 28 runs exited normally, and their `summary.csv` holds `warmup_start_utc` and `window_*_utc`, which only this branch's `pipeline.cpp` and `report.cpp` write, with times that match `runs.tsv`.
    - The held-out check of A8 is not affected. `tools/equivalence_dump` uses none of `RunResult`, `run_pipeline` or the result writers, and the four `src/` files that differ between `main` and this branch change only these and a clock helper they use.
    - The defect needs a deploy whose files are older than the objects of the build before it, made from other sources. No deploy log is kept for earlier builds. Their results carry checks of their own: M1-4's three runs gave the same bytes and its harness checks held, and every `P_cap` run passed its output checks (A7; `tools/calib_npu.cpp`).
  - **Repeated checks:** the loop check and the thermal check each ran three times.
    - The first loop check's two valid runs are not used: the check was redone in full in a new session.
    - A session with invalid ×2 runs has no result. It is not a failure of §12, which would call for a cooling change. These calibration checks are redone before `freeze-m1` (§15).
  - All four sessions that stopped or were invalid are kept and flagged ([docs/notes/calibration.md](../docs/notes/calibration.md#sessions-that-stopped-or-were-invalid)). None of their runs counts.
  - PROTOCOL sets no bound on the ambient temperature. `P_cap` ran at 28 °C, these sessions at 24 to 26 °C.
- Affected data: none. The `L` session ran before the time change, with offsets of +4 to +8 ms, inside the bounds. The held-out check of A8 reads local files and does not use the stream PC.
- Release: none (before `freeze-m1`).

## A10 — 2026-11-03 — Software, build and model for `freeze-m1`
- Change: fixes the remaining values of PROTOCOL §14 that are due before `freeze-m1`, and sets variant A's decoder threading. The channel-to-video assignment, also due then, was fixed by A9.
  - **Reference:** [docs/notes/inventory_m1.txt](../docs/notes/inventory_m1.txt) (SHA-256 `f6e5a78a15e5fecbae5ab5c132d866dcddd8eaec9562c48d6413d83f97f934dd`), written on the board by the new `tools/inventory.sh`.
    - It holds the board's versions, builds and flags, and the model's SHA-256. It also holds the SHA-256 of every shared library the dynamic linker resolves for `bench_main` (`ldd`), with its package and version.
    - The other values below are in the files this entry names. For the values the reference holds, the file governs.
  - **Decoder** (§5.1):
    - **Build:** [ffmpeg-rockchip](https://github.com/nyanmisaka/ffmpeg-rockchip) commit `8b4385e985c0a50bf7d3f96cf3cb6d0b63c53e6c` (branch 7.1), built on the board by `tools/setup/build_ffmpeg_rockchip.sh` with gcc 13.3.0, into `/opt/ffmpeg-rockchip`.
      - Configuration: `--enable-shared --disable-static --disable-doc --enable-version3 --enable-libdrm --enable-rkmpp --enable-rkrga`, with the prefix and an rpath to it.
      - libavcodec 61.19.101, libavformat 61.7.103, libavutil 59.39.100, libswresample 5.3.100.
    - **Options, B and C** (`src/core/video_source.cpp`): `h264_rkmpp`, opened with `afbc=off`, set explicitly. Its other options keep their defaults: `deint` true, `fast_parse` true, `buf_mode` half.
      - `deint` enables the IEP de-interlacer for interlaced input. The prepared videos are progressive: `prepare_videos.sh` does not ask x264 for interlaced coding, and ffprobe reported `field_order` progressive for all four on 2026-11-03 (not recorded).
      - Output `AV_PIX_FMT_DRM_PRIME`, chosen in `get_format`; `extra_hw_frames=8`; no `hw_device_ctx` (§5.1, §8).
    - **Input:** RTSP over TCP (`rtsp_transport=tcp`) with `timeout=5000000`, that is 5 s. Local files (`file_source`) are opened without options. No other demuxer or decoder option is set.
    - **A:** libavcodec's native `h264` decoder with its default options, except `thread_count = 0`: automatic threading, where libavcodec takes the thread count from the CPUs in the affinity mask (cpu4–7, §8).
      - **Code change:** the code said "automatic threading" but did not set `thread_count`, so A would have decoded with libavcodec's default of one thread. "Automatic" is only the default of the `ffmpeg` command line. The code now sets it, as it intended. No A run had been made.
      - With it, both A runs of [the run-time library check](../results/check/20261103T053143Z_runtime_libs) decoded with 5 threads (`av:h264:df0` to `df4`): the 4 CPUs of the mask, plus 1.
  - **Libraries and drivers** (§2):

    | Component | Version |
    |---|---|
    | OS, kernel | Ubuntu 24.04.4 LTS; 6.1.141 `#16 SMP Thu Dec  4 14:51:28 CST 2025` |
    | Boot firmware | `ddr-v1.18-9fa84341ce,bl31-v1.49,bl32-v1.19,uboot-44f011c4ba-07/17/2025` (`/proc/cmdline`) |
    | RKNPU driver, RGA driver | v0.9.8; v1.3.10 |
    | librknnrt | 2.3.2 (`429f97ae6b@2025-04-09T09:09:27`), SHA-256 `d31fc19c85b85f6091b2bd0f6af9d962d5264a4e410bfb536402ec92bac738e8`. It came with the board's image, not from a package. |
    | RKNN headers | rknn-toolkit2 v2.3.2, in `/opt/rknpu2/include` (`tools/setup/fetch_rknn_headers.sh`) |
    | librga | 1.10.3, package `librga2` 2.2.0-1 |
    | MPP | package `librockchip-mpp1` 20251211-1 |
    | libdrm | package `libdrm2` 2.4.125-1ubuntu0.1~24.04.2 |
    | OpenCV | 4.6.0, as fixed by A2 |
    | C and C++ runtime | `libc6` 2.39-0ubuntu8.9; `libstdc++6` 14.2.0-4ubuntu2~24.04.1 |

    - **Libraries opened at run time:** [results/check/20261103T053143Z_runtime_libs](../results/check/20261103T053143Z_runtime_libs), from the new `tools/runtime_libs.sh`. B, C and A, 1 channel, each from a local file and over RTSP, mapped one library beyond `ldd`'s list: `libtbbmalloc`, TBB's memory allocator, which `libtbb` opens with `dlopen`. The reference includes it.
  - **Model** (§4): `models/yolov8n_i8.rknn`, SHA-256 `04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee`, from the release named in [models/README.md](../models/README.md).
    - It was converted from `yolov8n.onnx` (SHA-256 `0c8716701f471067932b797eeb67c8e5db47c693c2557c881d7679ec12e21bc5`), the export that rknn_model_zoo v2.3.2 distributes, downloaded from the URL in `tools/model/convert_in_container.sh`.
    - The conversion used `examples/yolov8/python/convert.py` of rknn_model_zoo commit `bad6c7334531becaf90a561988519b7bec34d0ab` (tag v2.3.2), with rknn-toolkit2 2.3.2.
    - Settings: target `rk3588`, INT8, `mean 0, std 255`. `convert.py` sets nothing else, so every other setting is the toolkit's default.
    - **Quantization dataset:** the 20 COCO images that `datasets/COCO/coco_subset_20.txt` lists at that commit. [models/coco_subset_20.sha256](../models/coco_subset_20.sha256) gives the SHA-256 of the list and of each image.
  - **`rknn_init` flags** (§8): `rknn_init(&ctx, model, size, 0, NULL)`, that is, flags 0 and no extension, for every variant.
    - So no flag is set: neither `RKNN_FLAG_ASYNC_MASK` nor any `RKNN_FLAG_DISABLE_FLUSH_*` flag.
    - `rknn_run(ctx, NULL)` blocks until the inference ends.
    - Then `rknn_set_core_mask(ctx_i, RKNN_NPU_CORE_0 << i)` pins context i to NPU core i, for i = 0, 1, 2.
    - The flags are the constant `NpuContexts::kInitFlags` in `src/core/npu.h`.
  - **Compiler and flags:** on the board, g++ 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1), GNU ld 2.42, CMake 3.28.3 and GNU Make 4.3, through `tools/deploy_board.sh`.
    - CMake build type Release. Every C++ file is compiled with `-O3 -DNDEBUG -std=gnu++17 -Wall -Wextra -fno-omit-frame-pointer -fno-optimize-sibling-calls -pthread`.
    - No `-march` or `-mcpu` is given, so GCC's default target applies.
    - `bench_main` is linked with `-O3 -DNDEBUG -pthread` and the rpath `/lib:/opt/ffmpeg-rockchip/lib`.
  - **Stream PC** (§3): mediamtx v1.21.2, binary SHA-256 `0ffb7f18210d08ee38cb16668c4f3a2c96622e69d401119c0026d078a2b89523`; ffmpeg 7.0.2, the static build from johnvansickle.com, binary SHA-256 `e7e7fb30477f717e6f55f9180a70386c62677ef8a4d4d1a5d948f4098aa3eb99`. §14 does not list them; they are fixed here too.
  - **Checks:** `tools/stream_session.py` now does the following at the start of every session.
    - Before it sets the clocks, it runs `tools/inventory.sh`, keeps the output as `inventory.txt`, and stops before the first run if the output differs from the reference. It writes the difference to `inventory.diff`.
    - It also stops if the reference is not the file of this entry: its SHA-256 is a constant in the tool.
    - Before it starts the stream server, it compares the SHA-256 of the PC's mediamtx and ffmpeg with the values above, and stops if one differs.
    - Every session of §12 has to make the same checks and stop on a difference.
    - A session's `inventory.txt` is the record of the compiler and flags (§2) for every run in that session. `tools/deploy_board.sh` builds outside sessions, and each run's header names the code's commit.
  - Changing any of these values needs an amendment (§15), which states the data it affects.
- Reason: §14 fixes these values before `freeze-m1`, and §2 freezes the versions, builds, compiler and flags there.
  - **The reference:** written on 2026-11-03 by this entry's tool. At commit `436168b`, in a build that is not `-dirty`, whose `tools/inventory.sh` and reference are this entry's, `tools/inventory.sh docs/notes/inventory_m1.txt` reported "same".
    - Nothing in the output reads the commit or the amendment (`CODE_COMMIT`, `LATEST_AMENDMENT`). It depends on `CMakeLists.txt` and on where the repository is, by design.
    - An earlier version of the tool gave the same values for the build of `cf7e40b`, the merge of PR #14.
  - **No package change since the first run under `results/`:**
    - The dpkg log shows the last change on 2026-10-30 at 07:26 UTC: `libc6` from 2.39-0ubuntu8.7 to 8.9, installed together with its debugging symbols for perf (A6).
    - The files that come from no package have these modification times: the ffmpeg-rockchip libraries 2026-10-30 01:33 UTC, the RKNN headers 04:02 UTC that day, librknnrt 2026-08-13. No earlier hash of them exists: earlier runs recorded only their version strings, which are the same.
    - Every run under `results/` started on 2026-11-02 or later.
    - `unattended-upgrades` is not installed, and APT's periodic jobs are not configured.
    - Evidence under `docs/notes/` from 2026-10-30 (M1-0 to M1-2) was partly produced before the `libc6` change. None of it is a measurement that these values bind.
  - The quantization images were downloaded from that commit of rknn_model_zoo, and their hashes were computed then. The conversion of 2026-10-30 used the same commit (`models/yolov8n.sha256`).
- Affected data: none. Only A's decoder threading changed, and no A run had been made.
- Release: none (before `freeze-m1`).

## A11 — 2026-11-03 — Exploratory M1.1 design: 4K input
- Change: adds a design to the optional M1.1 designs of PROTOCOL §13. It is registered before `freeze-m1`, so before any comparison run. Like the others, it is not used for any verdict.
  - **Question:** B's work per frame grows with the decoded frame's pixels: it maps and resizes the frame on the CPU. C's CPU does not touch the pixels. M1's 1080p input cannot show whether C's advantage grows with the input's resolution; 4K input, with four times the pixels, can.
  - **Inputs:** videos ①, ② and ④ ([docs/notes/preprocess.md](../docs/notes/preprocess.md#benchmark-videos)), re-encoded by `stream-server/prepare_videos.sh` with `SIZE=3840x2160 BITRATE=16M`. That is §3's encoding at four times the pixels and four times the bit rate: 3840×2160 H.264 High, 30 fps, no B-frames, GOP 30, 16 Mbps CBR, limited range. ffprobe reports level 5.1 and progressive frames ([docs/notes/preprocess/videos_4k_ffprobe.txt](../docs/notes/preprocess/videos_4k_ffprobe.txt)).

    | Video | Frames | SHA-256 |
    |---|---|---|
    | ① `pexels_36330861` | 1,186 | `dc02ec11ee5774588b90233e5e364bac37f2b4e8e0be771fd023e06539a59a8e` |
    | ② `pexels_29130409` | 752 | `0cd2060610d94766a27bc109d646348801b4abb75276537dc4557631bc08e7e8` |
    | ④ `pixabay_180386` | 948 | `f886a60d179264fa6683188fd1a5b6ac2178d311a10c05f7380a246ad88d6a2b` |

    - Video ③ is left out: its source is 2560×1440.
    - **Channel assignment:** [stream-server/assignment_4k.txt](../stream-server/assignment_4k.txt). Channel n plays ①, ② and ④ in turn: ch1 ①, ch2 ②, ch3 ④, ch4 ①, and so on.
  - **Pipeline:** everything that `freeze-m1` fixes stays as it is: the binary, the settings of §5 and §8, the fixed clocks, the cooling and A10's software.
    - The letterbox scales 3840×2160 by 1/6 into the same 640×360 band as at 1080p.
    - B's `INTER_AREA` is then OpenCV's own. A4's one-pixel shift of the luma box applies only at a scale of exactly 1/3.
    - C's RGA3 scales by 1/6.
  - **Runs:** run kind `m1.1`, after `freeze-m1` and after the comparison runs of §12, in sessions of their own.
    - B and C at 1, 2, 4 and 8 channels, main condition (5 fps per channel), × 3 repetitions.
    - Blocks, order, cooldown gate and validity as in §9. The channel order is the shuffle of §9.1, with its seed.
    - **Unsaturated:** §6.2 is read with M1's `L` = 32, the only `L` there is, and that `L` was measured at 1080p. With it, all four counts are unsaturated: 8 × 5 = 40 inferences per second, below 4661/30 ≈ 155.37. So rule 3 of §9.3 applies to every run.
      - That 8 channels decode in real time at 4K rests only on the decode-only check below.
      - If B's or C's load makes the decoder drop frames, those runs are invalid. A point whose runs end invalid ×2 is reported as such. That is an accepted outcome of this design.
    - **Loop check:** before the first 4K session, the loop check of §3 runs for each 4K video (run kind `check`, with the session tool). A video that fails it is reported. The runs go ahead, and rule 3 still applies to them.
    - The sessions make A10's checks, and check the 4K videos' SHA-256 against the table above.
  - **Reported:** the metrics of §7 for each point, B and C side by side. Next to them come M1's main-condition values at the same channel counts, which are all in M1's main set.
    - Each result is labelled exploratory. No hypothesis is tested.
  - **Tensors, descriptive:** after `freeze-m1`, run kind `m1.1`, stored under `results/m1.1/`.
    - `tools/equivalence_dump` runs on the first 1,000 frames of ① at 4K (`file_source`), with its new run-kind argument set to `m1.1`, followed by `tools/equivalence_check.py`.
    - Its numbers are reported: MAE, PSNR and box counts, C against B and R against B, as in A5.
    - Nothing is judged. Equivalence under A5 is not claimed at 4K.
- Reason: the project owner chose to explore a 4K condition in a small design, labelled exploratory.
  - **Why 1, 2, 4 and 8 channels:** a decode-only functional check of the 4K set ([results/check/20261103T051010Z_4k_probe](../results/check/20261103T051010Z_4k_probe), `tools/decode_probe.sh`). It ran `--variant none` over RTSP once per count, with a 5 s warm-up and a 30 s window, at 27 °C, with the clocks fixed.

    | Channels | 1, 2, 4, 6, 8 | 10 | 12 | 16 |
    |---|---|---|---|---|
    | Every channel at 30 fps, drift ≤ 1 s, no decoder drops | yes | yes | no | no |
    | Largest drift (s) | 0 to 0.033 | 0 | 1.2 to 1.7 | 10.4 to 11.9 |
    | Decoder drops per channel | 0 | 0 | 0 to 58 | 286 to 494 |
    | dma-buf memory (MiB) | 166 to 1,310 | 1,531 | 1,862 | 2,747 |

    - At 10 channels, every channel started the window behind and caught up, at up to 31.3 fps. So 10 is close to the decoder's limit, and 8 leaves room for the load that B and C add.
    - Memory is not the limit. The decoder's dma-bufs took about 150 to 172 MiB per channel. The DMA zone (memory below 4 GiB) still had at least 87 MiB of free pages at every count, the least at 16 channels.
    - **Server warnings:** from 6 channels up, mediamtx logged "reader is too slow, discarding … frames".
      - At 6, 8 and 10 channels, these lines came before or early in the warm-up, never in a window.
      - At 12 and 16 channels, they went on through the window, where the decoder fell behind.
      - They are WAR lines, which A9's method records as warnings.
    - The check is not a measurement of `L` (§6.1): one run per count, short, without the cooldown gate.
    - Its memory samples got the header of the run they belong to, from the run's `summary.csv`, after the runs. The tool now writes it itself.
  - **Paths at 4K:** a functional check of B and C, so that a problem in their code would show before `freeze-m1`. A change after the freeze would invalidate comparison runs (§15).
    - `tools/equivalence_dump` on 10 frames of ① at 4K wrote every frame, and every harness check held: equal outputs on cores 0, 1 and 2, and bound outputs equal to `rknn_outputs_get`. The band is 640×360.
    - Its directory is [results/equivalence/20261103T052617Z_4k_paths](../results/equivalence/20261103T052617Z_4k_paths). This is the 4K path check, not an M1-4 or A8 run. It was moved there from `results/check/` because `equivalence_dump` wrote run kind `equivalence`. Its tensors are replaced by their SHA-256.
    - `bench_main` with B and with C, 1 channel, `file_source`, a 5 s window ([results/check/20261103T052617Z_4k_paths](../results/check/20261103T052617Z_4k_paths)): both exited normally, with no decoder or Q1 drops, and each processed all 25 sampled frames.
  - **Timeline:** the decode-only check ran from 05:10 to 05:16 UTC on 2026-11-03, and the path checks at 05:26. This entry was first written after them; its first commit is `84185a5`, at 05:38. No record of the design's parameters exists before that commit.
    - The channel counts rest only on the decode-only check.
    - The path checks' tensors were kept only as hashes and not compared. Their CPU figures are in the committed `summary.csv` files but were not examined.
  - **Tool changes:**
    - `stream-server/prepare_videos.sh` gains `SIZE` (16:9, even height) and `BITRATE`. With the defaults, it gives ffmpeg the same arguments as before, compared on the stream PC with a stand-in for ffmpeg.
    - **Encodings are not reproducible byte for byte:** three encodings of ① at 1080p with the same arguments on the stream PC gave three different files (SHA-256 `e12b26cd…`, `98ea3c48…`, `e3dd8398…`). So the 4K files, like the 1080p ones, are identified by their SHA-256 and kept on the stream PC and the board. They are not regenerated.
    - `tools/equivalence_dump` gains an optional run-kind argument: `equivalence` by default, or `m1.1`. Without it, the tool writes what it wrote before.
    - `tools/decode_probe.sh` and `stream-server/assignment_4k.txt` are new.
    - The session tool gets the 4K set, as an option, before these runs. It is not part of the shared core.
- Affected data: none.
- Release: none. The runs come after `freeze-m1`, whose Release is their reference time (§1).

## A12 — 2026-11-04 — M1.1 designs of §13: how they are built and run
- Change: fixes what PROTOCOL §13 leaves open for its three optional M1.1 designs, before any of their runs. §13 itself registered the designs at `prereg-v1`. None of them is used for any verdict.
  - **B-direct** (variant `Bd`):
    - B's decoder-buffer access and its OpenCV preprocessing (`letterbox_nv12` with A4's interpolation) are unchanged. They write into input slots from the cached heap `system-dma32`, mapped by the CPU.
    - Each `prepare` brackets its writes with one `DMA_BUF_IOCTL_SYNC` START(WRITE) and one END(WRITE) on the slot.
    - Every context registers every slot with `rknn_create_mem_from_fd`, and `bind` is `rknn_set_io_mem`, as in C. So `bind` copies nothing.
    - N = 11 slots. Their border is filled with 114 once, as for B and C; here, after the registration.
    - The runtime keeps its default input flush (§8). Any cache maintenance it adds on these cached slots is part of what B-direct measures.
    - The code is a new file, `src/preprocess/cpu_direct.cpp`. B's and C's files do not change.
  - **B-direct's functional check** (`tools/bdirect_check`, run kind `check`, in `results/check/<UTC>_bdirect_check/`, with a `check.csv` whose header names the commit, the amendment and `freeze-m1`):
    - On the first 100 frames of ① at 1080p, B and B-direct prepare every frame, each on its own contexts, and context 0 runs on the bound input.
    - B-direct's input tensor, read back after the run, must equal B's byte for byte, and the outputs must be equal.
    - On frames 0 and 99, B-direct's bound outputs must also equal `rknn_outputs_get`, and contexts 1 and 2 must give context 0's outputs.
    - It runs after `amend-A12`. The session tool starts no B-direct session until a check has passed that was built from the same commit as the session's binary, with A12 or a later amendment. If it fails, B-direct does not run; the other two designs do not depend on it.
  - **B with K = 4** (arm `Bk4`): `bench_main --variant B --prep-threads 4`. It runs 4 preprocessing threads and N = K + 6 + 3 = 13 slots. Everything else is B.
  - **A55 only** (`bench_main --cores a55`):
    - The binary pins itself to cpu0–3 instead of cpu4–7 before any library starts a thread. So every decoder, MPP, preprocessing, NPU and runtime thread runs on the A55 cores.
    - The metrics thread, on cpu0 in M1, moves to cpu4, off the measured cores.
    - Process CPU then counts the metrics thread on the A76 cores, where M1 counted it on the A55 cores (about 0.1 s per run).
  - **The code change and §15:**
    - K and the metrics thread's CPU become fields of the shared core's `PipelineConfig`. `bench_main` gains `--prep-threads` and `--cores`, and now rejects an option it does not know. M1's sessions passed none.
    - §13's last sentence puts this change under §15, because it touches the shared core.
    - Read literally, §15 would invalidate M1's comparison and reference runs and A11's 4K runs, which used the shared core this change touches. A12 does not rerun them. That is a judgement made here, after M1's results, on two grounds:
      - they all ran before this change, on the code of `freeze-m1` and of A11, which stays tagged, and their verdicts and numbers rest on that code;
      - the change leaves the default path as it was. Without the new options, the threads, slots, pinning and queues are M1's.
    - **Evidence for the default path:** a short run of B at 2 channels during development had the same threads, affinities and `queues` record in `env.json` as M1's run `31_main_B_2ch_r1`. It was not kept. So after `amend-A12`, with the binary of the runs, one such run is kept in `results/check/<UTC>_default_b/` and compared the same way, before the first session.
    - The output of a default run changes in three places: `env.json` gains a `cores` line; the header names amendment A12; and `code_commit` changes.
    - Every M1.1 run of these designs uses the changed code, and is compared only with the controls of its own session.
  - **Sessions:** `tools/stream_session.py sweep <name>`, run kind `m1.1`, M1's 1080p video set, `results/m1.1/<UTC>_<name>/`. They run in this order, after the 4K sweep:

    | Sweep | Channels, condition | Arms | Repetitions |
    |---|---|---|---|
    | `k4` | 8, main | B, Bk4 | 3 |
    | `a55` | 8, main, every arm with `--cores a55` | B, C | 1 |
    | `bdirect_main` | 8, main | B, C, Bd | 3 |
    | `bdirect_aux` | 5, auxiliary (H2's point) | B, C, Bd | 3 |

    - The order within a repetition rotates. With three arms it is B→C→Bd, C→Bd→B, Bd→B→C; with two, B→C, C→B, B→C, as in §9.1.
    - Cooldown gate, validity rules 1 to 4 and the repeat of an invalid run are as in §9. Every point is unsaturated, so rule 3 applies to every run.
    - A run that is invalid twice is reported as such. On the A55 cores that is an accepted outcome.
    - **Where the arm is recorded:** in `runs.tsv` and the run's name. A Bk4 run's `summary.csv` header says variant B, and an A55 run's header does not name its cores. `env.json` records K, N and the cores of every run.
  - **Reported:** §7's metrics, each design side by side with its own controls. Nothing is judged.
    - B-direct: Bd against B and C. How much of C's saving remains when only the last copy is removed.
    - K = 4: Bk4 against B.
    - A55: B against C on the A55 cores.
- Reason:
  - §13 registered these designs but not how to build or run them. Their details are fixed here, before any of their runs.
  - **What was done before this entry:** while the code was written, there were short runs on the board, in `/tmp` and not kept: Bd, Bk4, C with `--cores a55` and B, at 2 channels from a file, with 6 s windows. They checked threads, slots, pinning and `env.json`. Their CPU figures were printed, but they come from 6 s windows and are not used. `tools/bdirect_check` also passed on 100 frames, in an earlier form and in this one, with its output in `/tmp`.
  - This amendment is written after M1's results are known. The designs, their channel counts and repetitions are §13's own. What is fixed here is how they are built, the order and the controls.
  - **Why the controls are rerun:** K and the cores change the shared core's code, so no comparison mixes binaries. A repetition's runs complete within one session (§9.1), so each comparison within a repetition is on one binary and one day.
- Affected data: none, by the judgement above. M1's runs and A11's 4K runs are not rerun, and no M1.1 run of these designs is compared with them.
- Release: `amend-A12`. Every run of these designs, B-direct's check included, starts after it.

## A13 — 2026-11-05 — M2: the values fixed before `freeze-m2`
- Change: fixes the values of the table in [M2.md](M2.md) §7, after the checks of §7 step 3. Nothing in M2.md changes.
  - **Code:** commit `7104241`, the merge of PR #36, built on the board without `-dirty`.
    - Arm C is `bench_main --variant C`. Arm Cp is `bench_main --variant C --post neon`.
    - Every run of `m2_main` adds `--stagger on`.
    - The session tool passes every M2 run `--run-kind m2` and `--freeze-m2-commit` with `freeze-m2`'s commit from the Registration table of `docs/notes/env.md`.
  - **Post-processing objects (§4):** the SHA-256 of `build/CMakeFiles/core.dir/src/core/yolov8_post.cpp.o` is `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2`. That of `…/yolov8_post_neon.cpp.o` is `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555`. Both stayed the same through full rebuilds during the implementation.
  - **Compiler, flags, libraries, model, clocks and cooling:** those of A10, A7 and A9; none differs.
    - With this build, `tools/inventory.sh` matches `docs/notes/inventory_m1.txt`. The m2-check session checked it before its runs.
    - The session fixed the clocks with `tools/set_perf_mode.sh`. The cooling is A9's heatsink and always-on mini fan.
  - **Equivalence (§4):** [results/check/20261105T061858Z_m2_equivalence](../results/check/20261105T061858Z_m2_equivalence), passed.
    - Videos ① to ④ had 1,186, 752, 714 and 948 frames, each with the SHA-256 of `docs/notes/preprocess/videos_manifest.tsv`, and none of their frames differed.
    - 12,500 synthetic sets, with 1,000,000 box decodings, had none that differed.
  - **Default path (§7 step 2):** [results/check/20261105T062050Z_default_c](../results/check/20261105T062050Z_default_c). This is C with the defaults, at 2 channels, main condition, from a file, with a 6 s window. Its 13 threads, their affinities and its `queues` equal those of M1's `32_main_C_2ch_r1`.
  - **m2-check (§7 step 3):** [results/check/20261105T062145Z_m2_check](../results/check/20261105T062145Z_m2_check), 06:21 to 06:38 UTC, ambient 28 °C. Both runs were valid.

    | Arm | Sampler rule | Stagger error | Phase spread | Process CPU | `/proc/schedstat` sum | Every CPU above 0 |
    |---|---|---|---|---|---|---|
    | C | held | 3.8 ms | 160.2 ms | 17.910 s | 21.665 s | yes |
    | Cp | held | 6.0 ms | 160.7 ms | 18.280 s | 21.705 s | yes |

    - `tools/m2_checks.py` passes all four checks.
    - The schedstat sums are at least process CPU, so M2's secondary metric is `/proc/schedstat` (§3.2). There is no fallback.
  - **The check runs' CPU (reported; §7 step 3; it changes nothing):** one run of each arm.
    - Process CPU was 2.1% higher for Cp (17.910 s against 18.280 s).
    - Cp's post-processing stage took 0.118 ms at the median, against 0.344 ms for C. Its NPU workers used 5.77 s against 6.69 s.
    - The decoder's threads (`dec-*`, MPP's parser and hal threads) used 11.88 s against 10.66 s. They do the same work in both arms.
- Reason:
  - M2.md §7 fixes these values before `freeze-m2`.
  - **Development runs**, all of run kind `check` and kept in `results/check/`:
    - `20261105T050152Z_m2_smoke`: C and Cp, 2 channels, 6 s windows.
    - `20261105T050252Z_m2_equivalence_smoke` and `20261105T060549Z_m2_equivalence_smoke`: the equivalence tool on video ② only. The second, with the revised tool, is recorded as incomplete.
    - They checked the options and records; their CPU figures come from 6 s windows and are not used.
  - **A board reset:** the board reset itself during a rebuild. Its journal's last entry is at 05:43:53 UTC, when the rebuild's ssh session opened, and it booted again at 05:44:15 (`boot_time_utc` in the checks' `env.txt`). No shutdown and no kernel warning were logged. Its cause is unknown. The checks above ran after it, and every session fixes the clocks again.
- Affected data: none.
- Release: `amend-A13`. `freeze-m2` tags the merge of the pull request that adds this entry. Its `created_at` is the reference time of M2's runs.

## A14 — 2026-11-18 — M4: the values fixed before `freeze-m4`
- Change: fixes the values of the table in [M4.md](M4.md) §8 step 4, after the checks of §8 step 3. Nothing in M4.md changes.
  - **Code:** commit `63febdfd9c84c9f30fb4c7ef56d1a052a0eeb38b`, the merge of PR #55, built on the board without `-dirty`. Every check of §8 step 3 ran with this build.
    - **Later commits, up to this entry:** in `src/`, `CMakeLists.txt`, `tools/` and `tests/` they change only tools that read records, which M4's runs do not use. These are `tools/m4_checks.py` (the verdicts below), `tools/cpu_breakdown.py` and `tools/m1_intervals.py` (exploratory notes on M1 and M2), their tests, and a fix to `tests/test_demo_render.py`.
    - **M4's runs** are built from a later commit of `main`, which each run's header names. Between `63febdf` and that commit nothing in §9's list may change. M4's report lists the files changed between them in `src/`, `CMakeLists.txt`, `tools/` and `tests/`.
  - **Arms (§1, §3.2):** both are `bench_main --variant C`.
    - **C8:** `--post neon --model models/yolov8n_i8.rknn` (SHA-256 `04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee`). This is Cp's post-processing, at conf 0.25 and NMS 0.45.
    - **C10:** `--post v10 --model models/yolov10n_i8.rknn` (SHA-256 `6a6442e1addbd1f08dbdb0772aeea1a992233b4f1db3bd451d20823522246f81`). This is `yolov10_post`, at conf 0.25 and `max_det` 300.
    - **Sampler:** every run of `m4_main` adds `--stagger on`. The runs of `m4_aux` do not.
    - **Freeze commit:** the session tool passes every M4 run `--run-kind m4`, and `--freeze-m4-commit` with `freeze-m4`'s commit from the Registration table of `docs/notes/env.md`.
    - **`calib_npu` (§3.1):** `tools/m4_calib.sh` runs on M1-3's tensors (`051d6f12…`, A7).
      - `P_cap` is measured on 3 cores, with `--with-post` and the arm's post-processing (`--post neon` for YOLOv8n, `--post v10` for YOLOv10n).
      - The raw limit is measured on 1 core, without post-processing.
    - **Accuracy passes (§2.5):** two kinds, at §2.3's settings, which the tools fix. The commands are in [m4_accuracy.md](../docs/notes/m4_accuracy.md).
      - The board's INT8 passes: `tools/m4_board_pass.py pass --model <model> --kind m4`.
      - The PC's FP32 passes: `tools/m4_fp32.py` through `tools/eval/pc_run.py --kind m4`.
  - **Post-processing objects (§8 step 3):** all 7 records that name them give the same objects.
    - **A13's two:**
      - `build/CMakeFiles/core.dir/src/core/yolov8_post.cpp.o`: `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2`;
      - `…/yolov8_post_neon.cpp.o`: `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555`.
      - Both are A13's, so M2 §4's equivalence check is not repeated.
    - **`…/yolov10_post.cpp.o`:** `b7642a3b11681ac79c4d0f0bb494f04988eb444bfdc9361f195983560f7cbeb8`.
    - **`…/pipeline_post.cpp.o`:** `28a471ca0bfa158e34d320c05c6d68950e665b62c9c43d38f7d03baec9c9a14a`. This is the shared function that chooses the post-processing.
    - **The accuracy tool's YOLOv8n rule,** `build/CMakeFiles/m4map.dir/src/m4/map_rules.cpp.o`: `94f5f4316f0505c5b1ac0d298258d578c910f697b475c112712a89dec38be35e`.
  - **COCO's files and the input manifest (§2.1, §2.2):**
    - **The two zips,** as in [tools/eval/coco.sha256](../tools/eval/coco.sha256):
      - `val2017.zip`: `4f7e2ccb2866ec5041993c9cf2a952bbed69647b115d0f74da7ce8f4bef82f05`;
      - `annotations_trainval2017.zip`: `113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268`.
    - **The input manifest:** [results/check/20261116T064917Z_m4_inputs](../results/check/20261116T064917Z_m4_inputs)'s `manifest.tsv`.
      - Its SHA-256 is `b29adf50175677fd031adbc2600f68a5115a075c80095b73d5b8665b35ffc444`, and that of its rows `5a63ad71886c7d670184bd1f91601a719d6d0f456d5e5c35bfa93c2418d69a69`.
      - Every accuracy pass is of this manifest.
  - **The evaluation image (§8 step 2):** `sha256:c676e76f95356ea1aac39a87694ac5a498207890922f2a01c9fdbedd773f250a`, as in `tools/eval/image_id.txt`.
    - **Base:** the converter image `sha256:3ea3796529342281fdb543b8911261112e5ab942798c2fea4363edf3eca67f8f`. That image is built on `python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370`.
    - **`pip freeze`:** it equals [tools/eval/constraints.txt](../tools/eval/constraints.txt), 25 packages, whose SHA-256 is `d62f5342280814927165b03de87c7d49e463e397bb786206186d576110af67e9`.
      - The record is `results/check/20261116T065949Z_m4_eval_image`, which passed every check of `tools/eval/build.sh`.
    - **Archive:** `m4-eval_c676e76f95356ea1.tar`, SHA-256 `ae9a7dcfd59672e8573cda16c7985c99542c0e8f0c4c2543ca9f38d3f53d71ab`, kept outside the repository. Its record is `results/check/20261116T064711Z_m4_eval_image_archive`.
  - **Results of §8 step 3:** all passed. On these records `tools/m4_checks.py` exits 0. The commands are in [m4_accuracy.md](../docs/notes/m4_accuracy.md#8-step-3-at-the-code-to-be-frozen).

    | Check | Record in `results/check/` | Result |
    |---|---|---|
    | Data | `20261116T064917Z_m4_inputs` | COCO's two zips as above. 5,000 images, each at its annotated size, and the 20 quantization images by name and SHA-256 |
    | Decoding | `20261117T081135Z_m4_decode` | 5,000 of 5,000 PNGs decoded to the manifest's bytes |
    | Rules, YOLOv8n | `20261117T081427Z_rules_yolov8n`, `20261117T081555Z_rules_check_yolov8n` | 50 of 50 lists equal. 74,996 of 75,000 values bit for bit; the other 4 differ by 1 ulp. No IoU within 1e-6 of 0.7 |
    | Rules, YOLOv10n | `20261117T081441Z_rules_yolov10n`, `20261117T081622Z_rules_check_yolov10n` | 50 of 50 lists equal. 75,000 of 75,000 values bit for bit |
    | Wiring, C8 and C10 | `20261117T081456Z_wiring_yolov8n`, `20261117T081504Z_wiring_yolov10n` | 10 of 10 frames equal, each |
    | Default path | `20261117T081656Z_m4_default_c` | the threads, affinities and `queues` of M1's `32_main_C_2ch_r1` |
    | Arms | `20261117T082036Z_m4_check` | both runs valid. Every frame follows M2's sampler rule, and each `env.json` records the arm's model SHA-256 and post-processing |
    | Build | the 20 places the records name it | `63febdf` in all. The data record's `9dbf814` has the same `tools/m4_prep.py` and evaluation image |
    | Objects | the 7 records that name them | as above |

    - **For §2.5's determinism check:** the dumps' `dump.sha256` are `74e4829065b022f15ec6d30271ea28bc226f7848977542b5221d4fe62568df97` (YOLOv8n) and `b7b4f93aa5fd3ee7e66ddd64752d96a053bb4dbe11e72d53fe99db9c4debd439` (YOLOv10n). The dumps are kept on the PC and the board.
    - **The arms check** ran from 08:20 to 08:37 UTC on 2026-11-17, at an ambient 25 °C.
  - **The check runs' values (reported; §8 step 3; they change nothing):** one run of each arm at 8 channels, main condition, staggered.
    - **Process CPU:** C8 17.560 s, C10 17.810 s.
    - **Stagger error:** 7.4 ms and 17.0 ms. **Phase spread:** 159.9 ms and 136.9 ms.
    - **Saturation labels:** `unknown`, since no `calib_npu` session of kind `m4` existed yet.
  - **The COCO evaluation's memory:** checked at 5,000 images before `freeze-m4`. It is not one of §8's checks; it is a check of the tool, which the accuracy notes required first.
    - The record is [results/check/20261117T134147Z_m4_coco_memory](../results/check/20261117T134147Z_m4_coco_memory), made on another PC at `3f6d24d`.
    - It passed: exit 0, with a peak of 4,883 MB under the container's 6 GB without swap. `tools/eval/pc_run.py` keeps that limit for `m4_coco.py`.
  - **Compiler, flags, libraries, clocks and cooling:** those of A10, A7, A9 and A13; none differs.
    - **Inventory:** the arms check's `inventory.txt` equals `docs/notes/inventory_m1.txt`. The session checked it before its runs.
    - **Clocks:** fixed with `tools/set_perf_mode.sh`.
    - **Cooling:** A9's heatsink and always-on mini fan.
- Reason:
  - M4.md §8 fixes these values before `freeze-m4`.
  - **Development runs:** all are of run kind `check` and kept in `results/check/`.
    - They are the exploration (`20261110T073848Z_m4_probe`, which M4.md discloses), and the tools' tests and trials of 2026-11-16 and 2026-11-17.
    - [m4_accuracy.md](../docs/notes/m4_accuracy.md) lists the trials. Their values are not used.
- Affected data: none.
- Release: `amend-A14`. `freeze-m4` tags the merge of the pull request that adds this entry. Its `created_at` is the reference time for M4's runs.

## A15 — 2026-11-18 — M3: the values registered with `freeze-m3`
- Change: registers [M3.md](M3.md) and fixes the values of its §8 step 2. Nothing in M3.md changes.
  - **One stage:** `prereg-m3`, `amend-A15` and `freeze-m3` all tag one commit, the merge of the pull request that adds M3.md and this entry.
  - **Code:** commit `0114c2431dfcc9927b77d5d266204960bae61b85`, which adds M3's tools.
    - **What runs:** both sweeps run code whose `src/`, `tools/`, `scripts/`, `tests/` and `CMakeLists.txt` equal this commit's. Both scripts check this against `freeze-m3`'s commit (M3 §3, §4).
    - **Against `freeze-m4`'s code:** `src/app/bench_main.cpp` gains run kind `m3`, `--freeze-m3-commit` and the header field `freeze_m3_commit`. Nothing else in `src/` or `CMakeLists.txt` changes.
    - **The tools:**
      - `tools/stream_session.py` gains the sweeps `m3_before` and `m3_after`.
      - `tools/check_prereg_order.py` gains M3's order checks.
      - `tools/setup/build_ffmpeg_rockchip.sh` fixes git's hash abbreviation at 8 characters (below).
      - New: `tools/m3_report.py`, `scripts/setup_board.sh`, `scripts/reproduce_m1.sh` and `tests/test_m3.py`.
  - **The runs (§1):**
    - **Options passed:** the session tool passes `--variant B` or `--variant C`, `--channels 8`, `--condition main`, `--warmup 20`, `--duration 120` and `--run-kind m3`. It also passes `--freeze-m3-commit`, with `freeze-m3`'s commit from the Registration table of `docs/notes/env.md`.
    - **Defaults:** it passes no other option, so `--post m1`, `--stagger off`, `--prep-threads 2`, `--cores a76` and `models/yolov8n_i8.rknn` stay at their defaults.
    - **Refusal:** `bench_main` refuses a run of kind `m3` that differs in any of these.
  - **Pinned inventory keys (§4):** the session stops if any of these 25 keys of `tools/inventory.sh` differs from [inventory_m1.txt](../docs/notes/inventory_m1.txt). The list is `M3_PINNED` in `tools/stream_session.py`:
    - `kernel`, `boot_firmware`, `rknpu_driver`, `rga_driver`;
    - `ffmpeg`, `ffmpeg_configuration`, and the four `h264_rkmpp_default_*`;
    - `librknnrt`, `librga`, and the three `rknn_header *`;
    - `cmake_build_type`, `core_cxx_flags`, `core_cxx_includes`, `bench_main_cxx_flags`, `bench_main_cxx_includes`, `core_cxx_defines`;
    - `model`;
    - `lib /usr/lib/librknnrt.so`, `lib /usr/lib/aarch64-linux-gnu/librga.so.2.1.0`, `lib /usr/lib/aarch64-linux-gnu/librockchip_mpp.so.0`.
  - **Not pinned:** the other 36 keys are recorded and reported. They are:
    - `os` and `ffmpeg_built_with`;
    - the four `CMAKE_*` tools;
    - `link_bench_main`, the link line, whose library paths follow from the pinned keys and the packages;
    - 29 `lib` lines of Ubuntu's packages and ffmpeg-rockchip's own libraries.
  - **Fresh-board markers (§3):**
    - `/var/lib/rk3588s-bench/setup-started`, which the setup writes before its first change;
    - `/opt/ffmpeg-rockchip`, `/opt/rknpu2`, `/usr/lib/librknnrt.so`, `/home/pi/.ssh/bench_stream` and `/etc/systemd/timesyncd.conf.d/50-bench.conf`.

    A setup that finds none of them records `fresh: yes`. The board's base image has none of them. The board as set up for M1 has all of them but the first.
  - **What the setup checks (§3):**
    - `librknnrt.so` 2.3.2 from rknn-toolkit2 `v2.3.2` (`rknpu2/runtime/Linux/librknn_api/aarch64/`): SHA-256 `d31fc19c85b85f6091b2bd0f6af9d962d5264a4e410bfb536402ec92bac738e8`, the same as the board's;
    - the model, from the Release `data-model-yolov8n_i8-04a76611`: `04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee`;
    - the video manifest `media/bench/manifest.tsv` from the stream PC: `fcd33374d77ede742ef3a646ac870f9ab6d8e16c605f31b122f607ec78cbbf93`, the same on the board and on the PC;
    - after the packages, the kernel and the SHA-256 of librga's and MPP's libraries, against `inventory_m1.txt`.
  - **What the setup installs (§3):**
    - `apt-get upgrade`, then `build-essential cmake git pkg-config libdrm-dev libopencv-dev binutils wget ca-certificates python3`, from the image's own sources (`mirrors.ustc.edu.cn`, `ubuntu-ports`);
    - ffmpeg-rockchip at `8b4385e985c0a50bf7d3f96cf3cb6d0b63c53e6c`, as for M1.
  - **The reset (§3):** FriendlyElec's `/usr/local/bin/firstboot`, then a reboot. It marks the data partition (`data=` on the kernel command line), and the next boot wipes it.
  - **Development runs before this registration (§8 step 1),** all of run kind `check`:
    - **Smoke test** [results/check/20261118T091529Z_m3_before_smoke](../results/check/20261118T091529Z_m3_before_smoke). It ran before the tools' commit (`db0308f…-dirty`). All 3 repetitions completed, with no invalid run, and the inventory equalled M1's.
    - **Chroot test 1,** 09:22–09:27 UTC:
      - The packages step passed.
      - My guard stopped the test in the ffmpeg step. The data partition, which the live root file system shares, had fallen below 700 MB.
      - An earlier version of the script wrote its record inside the chroot, as run kind `m3`. So the record is not kept, and these lines stand for it.
    - **Taking down chroot test 1** unmounted the host's `/sys` and `/dev` submounts, among them debugfs, `/dev/pts` and the cgroup tree.
      - **Why:** the test had bound `/sys` recursively, and the host's mounts are shared.
      - **Repair:** the board was rebooted at 09:41 UTC to restore them. No measurement was running, and nothing on disk changed.
      - **Since then:** the tests mount fresh, private file systems in the chroot.
    - **Chroot test 2,** [results/check/20261118T093021Z_m3_setup](../results/check/20261118T093021Z_m3_setup): every step passed up to the record. The record failed because debugfs was missing after test 1's teardown.
    - **Chroot test 3,** [results/check/20261118T094315Z_m3_setup](../results/check/20261118T094315Z_m3_setup): every step passed up to the record. The record failed on one pinned key, `ffmpeg`:
      - M1's build reads `ffmpeg version 8b4385e9`; this one read `8b4385e`.
      - The commit is the same. FFmpeg's version string is git's abbreviated hash, and git chooses its length from the clone's size. M1's source folder was a larger clone than the script's shallow fetch.
      - **Fix:** `tools/setup/build_ffmpeg_rockchip.sh` now fixes the abbreviation at 8.
    - **A review of the tools and of M3.md,** before the tools' commit. It led to these changes:
      - the clone's commit, and the check that its code equals `freeze-m3`'s;
      - the setup's own marker, written before its first change;
      - only the latest setup record counts;
      - the network and stream PC steps come first;
      - apt never prompts, and waits for another apt;
      - early checks of the image's pinned keys;
      - the boot time from `/proc/stat`;
      - the scripts committed as executable;
      - no outcome before a sweep is complete, and `m3_before` reported as descriptive;
      - the hedges on §2's probabilities.
    - **At the tools' commit `0114c24`:**
      - **Smoke test** [results/check/20261118T100910Z_m3_before_smoke](../results/check/20261118T100910Z_m3_before_smoke): all 3 repetitions completed, with no invalid run, and the inventory equalled M1's.
      - **Chroot test 4,** [results/check/20261118T101519Z_m3_setup](../results/check/20261118T101519Z_m3_setup): result `ok`, on a fresh board, in 550 s.
        - **Steps:** packages 201 s, librknnrt 2 s, ffmpeg 310 s, model 1 s, build 32 s, record 4 s.
        - **Pinned keys:** every one equals M1's.
        - **Keys that differ:** 10 of the 61:
          - `os` (Ubuntu 24.04.5 against 24.04.4);
          - libavutil's SHA-256 (libavcodec, libavformat and libswresample are byte-identical to M1's);
          - libc6 `2.39-0ubuntu8.12` against `8.9`, in 5 lines;
          - the security updates of libX11, liblzma and zlib.
        - **Not covered:** a chroot cannot test the network and stream PC steps (`--no-services`).
    - **Their values:** the smoke tests' CPU and latency come from 10 s windows. They are not compared with anything.
- Reason: M3's plan and its values are registered together, after the tools were written, tested and reviewed, and before any of M3's runs.
- Affected data: none.
- Release: `amend-A15`. `prereg-m3` and `freeze-m3` tag the same commit, the merge of the pull request that adds this entry. `freeze-m3`'s `created_at` is the reference time for M3's runs.

## A16 — 2026-11-20 — M5: the values fixed before `freeze-m5`
- Change: fixes the values of [M5.md](M5.md) §8 step 4, and changes one sentence of its §8 step 3 (the check "The tool against `bench_main`"). Nothing else in M5.md changes.
  - **The package (§8 step 2):** `rkzc_0.1.1-1_arm64.deb`, SHA-256 `d88a13c82781dd256f742aacfd87d9ad41016393361982180efeb183975a8241`, built on the board by `lib/packaging/build_deb.sh` from commit `3fdc5caa9ea98e214a4cd4eebe734a61ceffc5d8`. [lib/measure/package.txt](../lib/measure/package.txt) records it, and the tool refuses any other file.
    - **Its source against 0.1.0's** (`rkzc-v0.1.0`, built from `0b6f5bd`): `lib/tools/rkzc_detect.cpp` gains the three fields and their comment, and `lib/CMakeLists.txt` the version. `lib/src/`, `lib/shim/`, `lib/include/`, `lib/python/`, `lib/packaging/` and `lib/dist/` are unchanged.
    - **Its files against 0.1.0's:** both hold 30. `librkzc.so.0.1.0` is now `librkzc.so.0.1.1`. Six differ in content: `rkzc-detect`, `rkzc-check`, `librkzc.so.0.1.1`, and `control`, `md5sums` and `copyright`, which carry the version, the checksums and the source commit. The other 24 are byte-identical, the four FFmpeg libraries, the unit file and the shipped configuration among them.
    - **Fixed when:** the SHA-256 was committed (`a44d742`) before the service was first started. Before that the package's own test `lib/tests/test_rkzc_detect.py` ran the installed program directly, not as the service: 32 of its 33 checks passed. The one that failed needs a video with a frame that has no detection, and the video given had none.
    - **The package did not change after it was fixed.**
  - **The tool (§8 step 2):** commit `a8eaa31dbfd4afbcd7c77882fb41014996929e2a`, under [lib/measure/](../lib/measure/README.md).
    - **Its content:** one SHA-256 over every `.py` of `lib/measure/` and `package.txt`: `5f419c1ce89d0416dbe979fba001811dc9f3c94a93b09941738244959ea1beba`. Every record's header carries it (`tool_sha256`) next to the commit the board had checked out (`tool_commit`). The sweep's sessions run from the commit that adds `freeze-m5`'s row to `docs/notes/env.md`, which is later than `a8eaa31`; the content must be this one.
    - **One change after it was fixed.** The tool was first fixed at `a44d742` (content `c67fdcde…`), before the service's first start. The first check session showed a defect of the check "The tool against `bench_main`", and `a8eaa31` fixes it (below). Every check of step 3 was then redone with `a8eaa31`.
    - **What it takes from the registered `tools/stream_session.py`,** imported and unchanged: the session's start, the gate, the clock exchange, the idle baselines, every B and C run with its judgement and its repeat, `runs.tsv` and `started.tsv`, the server log's parsing with rule 4's events, and the bookkeeping of repetitions across sessions.
      - **How:** the tool adds one entry, `m5`, to the imported table `SWEEPS`, with M3's kind. So a session keeps to M3 §4's pinned inventory keys, and B and C run with M3 §1's options and M3 §3's validity rules.
      - **Options passed to `bench_main`:** `--variant`, `--channels 8`, `--source`, `--condition main`, `--warmup 20`, `--duration 120`, `--run-kind check`, `--repetition` and `--out`, as §1 says. As in M3's runs, also `--freeze-commit` with `freeze-m1`'s commit and `--freeze-m3-commit` with `freeze-m3`'s. These two are header fields.
    - **What it implements itself:**
      - the checks that the `.deb` is the recorded one, that each of its files equals the installed one, and that the model is M1's;
      - `/etc/rkzc/detect.toml`, written from the package's shipped copy with only `sources` changed;
      - P4's drop-in, its removal and the `daemon-reload` after each change;
      - the service's run: the start, the socket's reader, the timed reads, the one-second samples, the stop and the unit's journal;
      - §3's values and §4's rules 1, 2, 3 and 5 for the service, computed from the run's stored files (`m5_metrics.py`);
      - rule 4 for the service: the reading of the server's log follows the registered tool's `judge` line for line, and the events come from its `server_events`, from `t_svc` to `t_e`;
      - M5's header beside every run, the order of the arms, and the session's own record;
      - the order check (`m5_order.py`), which uses the registered order checker's two readers;
      - the summary (`m5_summary.py`): the runs that count, §2's verdicts and §6's values. It was written, reviewed and committed with the tool, before any run. It runs on the PC, since §3's latency percentiles need numpy and the board has none.
  - **The change to §8 step 3:** "the tool also reads `bench_main`'s utime + stime from `/proc` once per second" becomes "ten times per second". The rest of the check stands: interpolation at `bench_main`'s `window_start_utc` and `window_end_utc`, and agreement within 0.1 s.
    - **Why:** `bench_main` exits within half a second of its window's end. In the first check session its last one-second read came 0.59 s before the end and none came after, so there was nothing to interpolate between.
    - **This is the thread that reads `bench_main`'s CPU in a check session.** It does not run in the sweep, and nothing of the service's measurement changes.
  - **Readings of M5.md** where its text leaves a choice. The tool had them before its first run:
    - **"Between `t_svc` and `t_e`" in rule 2:** the tool reads until `t_e` + 2 s, so a connection the service closes in those 2 s, or a main process that is another one at the stop, also makes the run invalid.
    - **A journal without the program's stop log** makes the run invalid by rule 2: the two client counters could not be read.
    - **A line that is not JSON,** other than a last line cut by the tool's own close, makes the run invalid by rule 2: the tool has not read every line.
    - **A clock that could not be read** counts as below its fixed value (rule 1).
    - **The one-second samples "in the window"** are those from `t_w` to `t_e`, both included, as `bench_main` takes its own.
    - **Receive drift:** a channel's lines "in the window" are those with `out_ns` inside it, as for the latency and the rate.
    - **Decoder drops:** the difference of `decode_errors` between the two lines is added when it is positive.
    - **Arrival phases** are those of `tools/m1_phases.py`, which M2 §3.1 names: each channel's phase and drift, and the run's spread, with `capture_ns` as `t0`, over the lines with `out_ns` in the window. For B and C the summary calls that script.
    - **Per-thread CPU and the share on cpu0–3** come from the one-second samples, a few milliseconds after the timed reads. Process CPU comes from the timed reads.
    - **The sweep's sessions** are those that ran this tool's content and this package. After a change to either, the sweep starts again, and the earlier sessions stay where they are.
    - **The CV flag** of §9.3 is raised above 10%, for B and for the hypothesis's arm.
    - **A check session's ambient temperature** is recorded as "not reported": the operator reports it for the sweep's sessions.
  - **The checks of step 3,** all of run kind `check`, naming `prereg-m5` and the package's SHA-256.
    - **With the tool at `a44d742`:**
      - **Detections,** [20261120T081511Z_m5_detections](../lib/measure/results/20261120T081511Z_m5_detections): passed. This was the service's first start.
      - **One run of each arm,** [20261120T081615Z_m5_check](../lib/measure/results/20261120T081615Z_m5_check): all four valid. The tool against `bench_main` could not be judged (above).
    - **With the tool at `a8eaa31`,** all redone:
      - **Detections,** [20261120T082514Z_m5_detections](../lib/measure/results/20261120T082514Z_m5_detections): passed. `rkzc-jsonl`, built from `3fdc5ca`, and the service read the same file once, with 1 frame in 6: 126 frames, and the same 1,810 detections.
      - **One run of each arm** with a 10 s window, [20261120T082607Z_m5_check](../lib/measure/results/20261120T082607Z_m5_check), in the order B, C, P, P4: all four valid at the first attempt.
      - **Fields:** in both service runs of each session, `out_ns − capture_ns` is positive for every line, `capture_ns` increases with `seq`, and no channel's `decode_errors` decreases.
      - **The tool against `bench_main`,** on the C run: 1.635 s from the tool's reads against `bench_main`'s 1.630 s. The difference of 0.005 s is within 0.1 s.
      - **Affinity:** all 32 threads of the P run were allowed cpu0–7, and all 32 of the P4 run cpu4–7 only, at both ends of the window.
      - **The timed reads** came 0.5 ms after `t_w` and `t_e` in both service runs, against the limit of 50 ms.
    - **Their values,** from 10 s windows. Nothing M5.md fixes changes because of them (§5):

      | Session | Arm | Process CPU (s) | Latency p50 (ms) | Latency p99 (ms) | Share of P's CPU on cpu0–3 |
      |---|---|---|---|---|---|
      | `a44d742` | B | 3.65 | 35.4 | 49.0 | |
      | `a44d742` | C | 1.58 | 24.7 | 32.1 | |
      | `a44d742` | P | 2.26 | 30.8 | 44.7 | 0.52 |
      | `a44d742` | P4 | 1.62 | 29.5 | 44.7 | 0.00 |
      | `a8eaa31` | B | 3.69 | 36.7 | 49.2 | |
      | `a8eaa31` | C | 1.63 | 30.5 | 44.7 | |
      | `a8eaa31` | P | 2.25 | 30.9 | 47.3 | 0.49 |
      | `a8eaa31` | P4 | 1.50 | 30.4 | 44.2 | 0.00 |

    - **Every run:** inference at 5.000 fps on every channel, no drop, no decoder drop, and the service's values recomputed by the summary equal the session's.
    - **The unit's journal is stored with each service run.** It holds systemd's own line of the CPU time the service consumed. The tool does not read that line, and I have not read it.
  - **Reviews of the tool before it was fixed:** three passes by an independent reviewer. The first asked for changes (6 defects, 9 risks), the second too (2 defects in the bookkeeping across sessions, 3 smaller ones), and the third approved `a44d742`. The change of `a8eaa31` came after and was not reviewed separately; it is the one interval.
  - **Library versions, clocks and cooling:**
    - **Clocks:** A7's values, as `tools/set_perf_mode.sh` set and read them.
    - **Cooling:** A9's.
    - **Inventory:** every key M3 §4 pins equals `docs/notes/inventory_m1.txt`. Ten other lines differ, as after M3's reset (A15): `os`, libavutil's file, and Ubuntu's libc, libX11, liblzma and zlib.
    - **The package's own libraries** in `/opt/rkzc/lib` are hashed per session (`package.txt` in the session's record). `bench_main` does not load them.
- Reason: M5 §8 step 4. The package and the tool were fixed before the service's first start, and the checks of step 3 passed before `freeze-m5`.
- Affected data: none. The first check session's runs are kept and listed above; no run of the sweep has been made.
- Release: `amend-A16`. `freeze-m5` tags the same commit, the merge of the pull request that adds this entry; its `created_at` is the reference time for M5's runs. The Release `rkzc-v0.1.1`, with the file of the SHA-256 above, is published before both (§8 step 2).

## A17 — 2026-11-24 — M6: the values fixed before `freeze-m6`
- Change: fixes the values of [M6.md](M6.md) §8 step 4, and states four readings of its text. Nothing in M6.md changes.
  - **The code (§8 step 2):** commit `7d8e520207cf6f8c18ff8d1d2a3e49e7ef7443e0`. `freeze-m6`'s commit is the merge of the pull request that adds this entry; its `src/`, `tools/`, `tests/` and `CMakeLists.txt` equal that commit's.
    - **Its diff from `freeze-m3`** in the registered paths: 27 files, 4,463 lines added and 80 removed.
      - **New:** `src/preprocess/rga_copy.cpp` (Rc), `src/preprocess/cpu_yuv.cpp` (By), their header `src/preprocess/m6_backends.h`; `tools/m6_arms_dump.cpp`, `m6_by_check.cpp`, `m6_unchanged.sh`, `m6_rc_trace.sh`, `m6_checks.py`, `m6_report.py`, `tools/setup/fetch_libyuv.sh`; `tests/test_m6.py`, `tests/test_m6_report.py`.
      - **Changed, as §8 step 2 lists:** `src/app/bench_main.cpp`, `src/core/pipeline.cpp` and `.h`, `report.cpp` and `.h`, `run_rules.cpp` and `.h`, `CMakeLists.txt`, `tools/stream_session.py`, `tools/check_prereg_order.py`, `tests/test_core.cpp`.
      - **Changed, for By's check "with `tools/equivalence_dump` (By in C's place)":** `tools/equivalence_dump.cpp`, `equivalence_check.py`, `equivalence.sh` and `equivalence_holdout.sh` take By in C's place when asked; without that option they do what they did.
      - **`scripts/` is not changed.** `scripts/setup_board.sh` and `reproduce_m1.sh` refuse `main`, whose code no longer equals `freeze-m3`'s; M3 runs from `v0.3-m3` and M5 from `v0.5-m5` ([reproduce.md](../docs/notes/reproduce.md)).
    - **What changes for B, Bd, C and Cp with the new options at their defaults:**
      - every header gains `prereg_m6_commit`, `freeze_m6_commit` and `libyuv_commit`, and `env.json` a key `m6` with the arm's name;
      - a frame's record grows from 104 to 112 bytes, about 38 kB more over a run at 8 channels;
      - each NPU worker takes one more branch per inference, on the option of Ct;
      - `bench_main` links By's library and libyuv statically, so the binary and the inventory's `link_bench_main` line differ. No shared library is added;
      - `frames.csv`'s columns, `summary.csv`'s rows and `threads.csv` are as before. Ct alone has one more column and six more rows.
    - **The 13 objects of §8 step 2** have the same SHA-256 in this build and in a build of `freeze-m3`'s commit made on the board with the same compiler and flags ([20261124T044548Z_m6_unchanged](../results/check/20261124T044548Z_m6_unchanged)). One list, since both sets are equal:

      | Source | SHA-256 of its object, both builds |
      |---|---|
      | `src/preprocess/cpu_common.cpp` | `19c900cd0840c36283a85e0c07b7fe34bbc3c91d1dd7235234411056bb29cc96` |
      | `src/preprocess/cpu_copy.cpp` | `e99d168f8074409d14c5b0ab89c0de9d1a15e8c77f1a071850227bd4eb4bb2a7` |
      | `src/preprocess/cpu_direct.cpp` | `ee2d7443b5d9e013f44618e993ccbdd2f217e9af93507f21060686299aff93ab` |
      | `src/preprocess/cpu_sw.cpp` | `496ca33bed61058b4911338e624fe477b5870b87193a7b50157d3cd1a4d7c84b` |
      | `src/preprocess/zero_copy_rga.cpp` | `7ddd5060afe89910654feddc79ad0211cdb469b10971cbf59456b437613fab06` |
      | `src/core/npu.cpp` | `01db03a89aeeefa94e4ca84ea9fc2da1fef2519ff469cdc926b6a9020f929c14` |
      | `src/core/video_source.cpp` | `99f57937d8fc579899aa735dc4feda4417782325e2708a1ca338162d59499e3a` |
      | `src/core/slot_pool.cpp` | `08173a21643a49ee88027aef5c6efc26258fe359e7b47aad14fbd6c34f2d35da` |
      | `src/core/metrics.cpp` | `dd8bc752ab0c405aaa8226060e9ed1a7a05bcb2e1b39b29b2addc9deeb8e0e2d` |
      | `src/core/pipeline_post.cpp` | `28a471ca0bfa158e34d320c05c6d68950e665b62c9c43d38f7d03baec9c9a14a` |
      | `src/core/yolov8_post.cpp` | `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2` |
      | `src/core/yolov8_post_neon.cpp` | `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555` |
      | `src/core/yolov10_post.cpp` | `b7642a3b11681ac79c4d0f0bb494f04988eb444bfdc9361f195983560f7cbeb8` |

      The reference build is a git worktree of `freeze-m3` with `tools/m6_arms_dump.cpp` copied in and one target for it appended to its `CMakeLists.txt`; nothing else of it differs.
  - **Rc's heap:** `system-dma32`. RGA3 writes into it, so §1's fallback is not taken.
  - **libyuv's commit:** `0ec9f68d82634f6f3414aaaf780e03f9edf002b3`. It builds on the board, so §1's fallback is not taken.
    - **How it is added:** `tools/setup/fetch_libyuv.sh` puts a git checkout of that commit in `third_party/libyuv`, which is not in the repository; the configure step runs the script when the directory is missing, and stops unless it is a clean checkout of that commit.
    - **As built:** libyuv's CMake found Ubuntu's libjpeg and so defines `HAVE_JPEG`, its default; GCC 13 cannot compile its SME files, which it then leaves out (`LIBYUV_DISABLE_SME`). By calls no function these touch. The flags are in the record (`flags_libyuv.txt`).
  - **By's equivalence: passed. By is run.** A5's criteria against B on the 1,000 frames of video ①, R computed in the same run ([20261124T044621Z_m6_by_equivalence](../results/check/20261124T044621Z_m6_by_equivalence)):

    | Criterion | By against B | R against B | |
    |---|---|---|---|
    | Tensor MAE | 1.5143 | 4.5384 | pass |
    | Tensor minimum PSNR | 42.16 dB | 28.52 dB | pass |
    | (a) pairs within both thresholds | 51.34% | 28.37% | pass |
    | (b) frames agreeing | 62.30% | 34.70% | pass |
    | (c) total boxes | 15,711 against B's 15,740: 0.18% | | pass (≤ 2%) |
    | Border 114 in every tensor | yes | | pass |

    - **By's tensors are darker than B's** in red and blue: the mean difference is −1.82, +0.16 and −2.18 for R, G and B. On synthetic frames with flat chroma, By's luma is 0.65 of a byte below B's on average, and never more than 2 bytes. M6's disclosure expected about half a level.
    - **Held out,** as A8 made it for C, on every frame of videos ②, ③ and ④ pooled ([20261124T044731Z_m6_by_holdout](../results/check/20261124T044731Z_m6_by_holdout)): every criterion holds on the pool (MAE 1.4871 against R's 5.8061; (a) 51.90% against 25.78%; (b) 64.50% against 32.81%; (c) 0.91%). Video ④ alone has (c) at −2.12%, over the 2%; ② and ③ pass alone. These are reported and do not decide (§8 step 3).
    - **Where the check ran:** the board has no numpy since its reset (M3), and `tools/equivalence_check.py` needs it. The dumps were made on the board; the check ran on the PC, with the same script at the same commit, over the record's files copied from the board, their SHA-256 checked against the record's. Each record keeps the board's failed output beside the PC's.
  - **Results of the other checks of step 3,** all of run kind `check`, all from the build `7d8e520`, judged by `tools/m6_checks.py` ([20261124T052943Z_m6_checks](../results/check/20261124T052943Z_m6_checks)): every check passes.
    - **Unchanged arms:** the objects above. For B, Bd, C and Cp, the input tensors, the NPU's outputs and the detections on the first 100 frames of video ① have the same SHA-256 from this build and from the reference build. The run of C with every option at its default, at 2 channels, has the threads, affinities and queues of M1's `32_main_C_2ch_r1`.
    - **Rc:** the input buffer the NPU read and the outputs equal C's, byte for byte, on the same 100 frames.
    - **Rc's trace** ([20261124T050450Z_m6_rc_trace](../results/check/20261124T050450Z_m6_rc_trace)), 1 channel, 10 s: 100 `DMA_BUF_IOCTL_SYNC` calls from the three NPU workers, all on one slot's dma-buf (`system-dma32`, 1,228,800 bytes), in pairs; 90 of them for the 45 frames bound inside the trace without its first and last half second. No other thread of the pipeline made one.
    - **By's functional check:** channel order, band, border and orientation as required; the last row and the last column equal to B's on 21 frames; and the two checks added in stage 2: each box in its place (4 stripes of 4), and the rest of the luma plane within 2 bytes of B's.
    - **Cpf:** all pipeline threads allowed cpu0–7 and the metrics thread cpu0 only, at the window's start and end.
    - **Ct:** 400 timed calls for 400 inferences in the window, the smallest 1.03 ms of thread CPU.
    - **One run of each arm** with a 10 s window ([20261124T050543Z_m6_check](../results/check/20261124T050543Z_m6_check)), in the order B, Bd, Rc, C, By, Cp, Cpf, Ct after the default run: all valid at the first attempt, no drop. Nothing M6.md fixes changes because of these values (§5):

      | Arm | Process CPU (s) | Latency p50 (ms) | Latency p99 (ms) |
      |---|---|---|---|
      | B | 3.67 | 35.6 | 47.0 |
      | Bd | 3.56 | 21.2 | 34.4 |
      | Rc | 1.66 | 27.1 | 33.8 |
      | C | 1.55 | 29.7 | 43.8 |
      | By | 2.64 | 33.1 | 51.8 |
      | Cp | 1.48 | 29.7 | 42.7 |
      | Cpf | 2.31 | 32.6 | 47.8 |
      | Ct | 1.66 | 29.4 | 44.0 |

      Ct: 0.465 s of the NPU workers' thread CPU inside `rknn_run`, 28.0% of its process CPU; 1.163 ms per call against 15.6 ms of wall time.
    - **The order of step 3:** the records of the unchanged arms, of By's functional check and of By's equivalence were committed at 2026-11-24T05:04:29Z (`743bde7`). Rc's trace started at 05:04:51Z and the arms' runs at 05:15:56Z.
  - **Readings of M6.md** where its text leaves a choice or cannot be met as written:
    - **"None on the decoder's buffer" (§8 step 3, Rc's trace).** MPP makes `DMA_BUF_IOCTL_SYNC` calls of its own on its buffers, from the decoder's threads (`dec-<n>` and `mpp_dec_parser`): 600 in 10 s for one channel, on two 2 MB bitstream buffers and four 4,177,920-byte frame buffers. They are in every arm; a trace of C made the same way has the same 600 and no other sync call. No arm can show none. The sentence is read with §1 ("Rc and C do not read it with the CPU") as being about the arm: of the calls made outside the decoder's threads, two per frame, on a slot, from an NPU worker, and none on any other buffer; the decoder's threads touch no slot; and C shows the decoder's calls at the same rate within 10% and nothing else. B's count was taken per thread in the same way ([preprocess.md](../docs/notes/preprocess.md)).
      - **Not in M6's disclosure:** these calls are part of every arm's process CPU, in the decoder's threads. §1's table of syncs counts the slot only.
      - **The flags are not read from the trace.** The board's strace does not print them. That Rc's two calls are START(READ) and END(READ) is shown by its code.
    - **"Cpf drops frames" (§5) and the 1-point rule (§2).** Both apply. M6-H2's practical verdict is *indeterminate* if a run of Cpf that counts has a frame dropped from Q1 in the window, whatever Cp's drop rate; and, as for all three hypotheses, if the mean drop rates of two named arms differ by more than 1 percentage point.
    - **A threshold met exactly** counts as met: the report compares exact fractions of the records' decimal values, with no tolerance, for §2's ratios, the 1-point rule, 4.75 fps and the CV flags.
    - **Latency and rates in the report** are computed from `frames.csv` and the window's counts, not from `summary.csv`'s rounded values; the last digit can differ from the earlier reports' tables.
  - **Fixed for a rerun (§5, §9):** the session tool and the report count no run of a session named in `M6_SUPERSEDED`, and a session's code must equal that of the stage named in `M6_CODE_TAG` (`freeze-m6`). An amendment that reruns the sweep sets both.
  - **Earlier rounds of the checks.** They were made three times, since the tools changed twice after a round (§9, "redone from scratch"). `src/` did not change between the rounds.
    - **At `1bad68a`:** the four checks without a window passed. Rc's first trace showed MPP's sync calls, and the judge was changed to the reading above.
    - **At `de64e35`:** every check passed ([20261124T044115Z_m6_checks](../results/check/20261124T044115Z_m6_checks)). `tools/check_prereg_order.py` then took the dump's detection files, named `.jsonl` and without a header line, for results files with no header; the dump now names them `.detections`.
    - **Their records are kept** in `results/check/` (20261124T0111Z to T0417Z). In the two earlier `m6_unchanged` records those files were renamed, their content unchanged (`renamed.txt`). By's equivalence gave the same tensors and the same values in all three rounds.
  - **Library versions, clocks and cooling:** as A7, A9, A10 and A15. Every key M3 §4 pins equals `docs/notes/inventory_m1.txt`; 22 other lines differ: `os`, `link_bench_main` (By's library and libyuv), and the files of libavutil and Ubuntu's libc, libX11, liblzma and zlib, as after M3's reset.
- Reason: M6 §8 step 4. The checks of step 3 passed before `freeze-m6`, and the readings are stated before any run of the sweep.
- Affected data: none. The check records of the earlier rounds are kept and listed above; no run of the sweep has been made.
- Release: `amend-A17`. `freeze-m6` tags the same commit, the merge of the pull request that adds this entry; its `created_at` is the reference time for M6's runs.

## A18 — 2026-11-27 — M7: the values fixed before `freeze-m7`
- Change: fixes the values of [M7.md](M7.md) §8 step 4, records that the counters' check failed and what follows from it by M7 §5, and states the readings of its text. Nothing in M7.md changes.
  - **The code (§8 step 2):** commit `e2a6b7f4b8fc3913b06247c24e37c60860abc182`. `freeze-m7`'s commit is the merge of the pull request that adds this entry; its `src/`, `tools/`, `tests/` and `CMakeLists.txt` equal that commit's.
    - **Its diff from `freeze-m6`** in the registered paths: 26 files, 7,803 lines added and 84 removed.
      - **New:** `src/core/snapshot.cpp` and `.h` (the snapshots), `src/core/perf_counters.cpp` and `.h` (the counters); `tools/m7_idle_snapshot.cpp`, `m7_cpu0_check.cpp`, `m7_output_probe.cpp`, `m7_probe.py`, `m7_unchanged.sh`, `m7_checks.py`, `m7_report.py`; `tests/test_m7.py`, `test_m7_checks.py`, `test_m7_probe.py`, `test_m7_report.py`.
      - **Changed, as §8 step 2 lists:** `src/app/bench_main.cpp`, `src/core/pipeline.cpp` and `.h`, `report.cpp` and `.h`, `run_rules.cpp` and `.h`, `CMakeLists.txt`, `tools/stream_session.py`, `tools/check_prereg_order.py`, `tests/test_core.cpp`.
      - **`scripts/` and `lib/` are not changed by M7's commits.** M6's sweep runs from `v0.6-m6` ([reproduce.md](../docs/notes/reproduce.md)).
    - **What changes for the earlier arms with the new options at their defaults:**
      - every header gains `prereg_m7_commit` and `freeze_m7_commit`, and `env.json` a key `m7` with the arm's name, empty outside M7's runs, and the two options, in every run;
      - the metrics thread takes a few more branches per tick, on the two options;
      - `frames.csv`, `summary.csv` and `threads.csv` are as before. The options write files of their own (§1).
    - **The 15 objects of §8 step 2** have the same SHA-256 in this build and in a build of `freeze-m6`'s commit (`b3381dc`) made on the board with the same compiler and flags ([20261127T023424Z_m7_unchanged](../results/check/20261127T023424Z_m7_unchanged)). One list, since both sets are equal:

      | Source | SHA-256 of its object, both builds |
      |---|---|
      | `src/preprocess/cpu_common.cpp` | `19c900cd0840c36283a85e0c07b7fe34bbc3c91d1dd7235234411056bb29cc96` |
      | `src/preprocess/cpu_copy.cpp` | `e99d168f8074409d14c5b0ab89c0de9d1a15e8c77f1a071850227bd4eb4bb2a7` |
      | `src/preprocess/cpu_direct.cpp` | `ee2d7443b5d9e013f44618e993ccbdd2f217e9af93507f21060686299aff93ab` |
      | `src/preprocess/cpu_sw.cpp` | `496ca33bed61058b4911338e624fe477b5870b87193a7b50157d3cd1a4d7c84b` |
      | `src/preprocess/rga_copy.cpp` | `7933762d2bf16d3c4386f02efe6fe6824a1932b4ee08bf546e290e3e149d4d12` |
      | `src/preprocess/zero_copy_rga.cpp` | `7ddd5060afe89910654feddc79ad0211cdb469b10971cbf59456b437613fab06` |
      | `src/preprocess/cpu_yuv.cpp` | `c42bef79df9e758390c4278149fe6a78ddf19a55fd4505636e5ed3d2b691c3a1` |
      | `src/core/npu.cpp` | `01db03a89aeeefa94e4ca84ea9fc2da1fef2519ff469cdc926b6a9020f929c14` |
      | `src/core/video_source.cpp` | `99f57937d8fc579899aa735dc4feda4417782325e2708a1ca338162d59499e3a` |
      | `src/core/slot_pool.cpp` | `08173a21643a49ee88027aef5c6efc26258fe359e7b47aad14fbd6c34f2d35da` |
      | `src/core/metrics.cpp` | `dd8bc752ab0c405aaa8226060e9ed1a7a05bcb2e1b39b29b2addc9deeb8e0e2d` |
      | `src/core/pipeline_post.cpp` | `28a471ca0bfa158e34d320c05c6d68950e665b62c9c43d38f7d03baec9c9a14a` |
      | `src/core/yolov8_post.cpp` | `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2` |
      | `src/core/yolov8_post_neon.cpp` | `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555` |
      | `src/core/yolov10_post.cpp` | `b7642a3b11681ac79c4d0f0bb494f04988eb444bfdc9361f195983560f7cbeb8` |

      The reference build is a git worktree of `freeze-m6`, as that commit has it, with libyuv's source copied from this checkout (the same pinned commit); nothing else of it differs.
  - **The counters' events and their codes:** none was left out. All five opened on every thread and counted above zero in the decoder's group. From the board's sysfs, PMU `armv8_pmuv3` (type 7): `cpu_cycles` 0x11, `inst_retired` 0x8, `l2d_cache_refill` 0x17, `l3d_cache_refill` 0x2a, `stall_backend` 0x24. They count user and kernel mode. `perf_event_open` works as root on the board's kernel with nothing installed.
  - **The counters' check failed in its second part. Bk, Bdk, Rck and Ck are not run (§5).** One run of Ck at 8 channels with a 10 s window, valid, both snapshots complete ([20261127T003302Z_m7_check_counters](../results/check/20261127T003302Z_m7_check_counters)):
    - **Part 1, passed:** each of the 31 threads in `threads.csv` has its group, every `ioctl` on it succeeded, and `time_running` equals `time_enabled` for each.
    - **Part 2, failed:** the NPU workers' cycles are 5.6% below their run time, outside the 5%.

      | Group | Threads | Run time (s) | Cycles ÷ 2208 MHz (s) | Ratio | |
      |---|---|---|---|---|---|
      | Decoder | 24 | 0.9999 | 0.9499 | 0.9501 | within 5% |
      | NPU workers | 3 | 0.6778 | 0.6396 | 0.9436 | **not within 5%** |
      | Preprocessing | 2 | 0.0270 | 0.0253 | 0.936 | below 0.2 s: not judged |
      | Metrics | 1 | 0.0126 | 0.0099 | 0.785 | pinned to cpu0 at 1800 MHz: not compared |
      | The main thread | 1 | 0.0000 | 0.0000 | | did not run |

    - **Part 3, passed:** every event counts above zero on a thread of the decoder's group.
    - **What follows, by §5:** the four counted arms are not run in either the 10 s runs of the arms or `m7_main`, which is then 4 arms × 3 repetitions = 12 runs, in the registered orders with the counted arms taken out. Question 2's description by counters is missing, and with it `Xk − X` and §5's 2% rule. M7-H2 is not affected. `tools/stream_session.py` names the four arms and the reason (`M7_NOT_RUN`), and the report says so.
    - **The cause is not established.** The cycles of every group that ran are below its run time, the decoder's by 5.0%. The criterion was not changed and the check was not run again.
  - **cpu0's counter: passed. Its value is reported** ([20261125T095023Z_m7_cpu0_check](../results/check/20261125T095023Z_m7_cpu0_check)). Over 10 s of idle 86,069,291 cycles, 0.048 s at 1800 MHz and 0.48% of 10 s × 1800 MHz; over 10 s with a 2.0 s loop on cpu0 3,727,782,079; the difference is 2.023 s at 1800 MHz, 1.2% above 2.0 s.
  - **Results of the other checks of step 3,** all of run kind `check`, judged by `tools/m7_checks.py` ([20261127T030600Z_m7_checks](../results/check/20261127T030600Z_m7_checks)): every one passes.
    - **Unchanged arms:** the objects above. For B, Bd, Rc, C and Cp, the input tensors, the NPU's outputs and the detections on the first 100 frames of video ① have the same SHA-256 from this build and from the reference build. The run of C with every option at its default, at 2 channels, has the threads, affinities and queues of M1's `32_main_C_2ch_r1`.
    - **The snapshots,** in a run of C at 2 channels with `--snapshot on`: both exist and parse; no thread of `bench_main` is among the 505 other threads; the first took 35.2 ms and ended 964 ms before the window's start; `frames.csv`, `channels.csv` and `threads.csv` have the columns, `channels.csv` the number of rows, and `summary.csv` the keys, of the default run of the same session.
    - **Cpt: passed. Cpt is run.** At the auxiliary condition, 1,500 timed calls for 1,500 inferences in the window, the smallest 0.977 ms of thread CPU; 1.654 s inside `rknn_run`, 60.4% of the run's process CPU; 1.103 ms per call against 15.3 ms of wall time.
    - **The probe's tool starts:** configuration 1 ran on one frame ([20261127T023501Z_m7_probe_smoke](../results/check/20261127T023501Z_m7_probe_smoke)). Configurations 2 to 6 were not run.
    - **One run of each arm that is run** with a 10 s window ([20261127T023509Z_m7_check_rest](../results/check/20261127T023509Z_m7_check_rest)), after the default, snapshot and Cpt runs: all valid at the first attempt, no drop, both snapshots complete in each. Nothing M7.md fixes changes because of these values (§5):

      | Point | Arm | Process CPU (s) | Latency p50 (ms) | Latency p99 (ms) |
      |---|---|---|---|---|
      | 8 ch, main | B | 3.68 | 36.1 | 53.0 |
      | | Bd | 3.62 | 21.2 | 26.0 |
      | | Rc | 1.74 | 30.1 | 44.8 |
      | | C | 1.66 | 29.7 | 44.5 |
      | 5 ch, auxiliary | B | 10.93 | 22.5 | 31.4 |
      | | Bd | 10.87 | 21.1 | 22.4 |
      | | Rc | 3.30 | 17.9 | 25.2 |
      | | C | 3.02 | 17.8 | 25.8 |
      | | Ct | 3.03 | 18.0 | 28.3 |
      | | Cpt | 2.72 | 18.9 | 25.7 |

    - **The order of step 3:** cpu0's check started at 2026-11-25T09:50:23Z and the counters' run at 2026-11-27T00:43:14Z; their records, with the events' set, were committed at 02:32:15Z (`e2a6b7f`). The unchanged arms' check started at 02:34:25Z, the probe's start at 02:35:01Z and the session of the other runs at 02:35:09Z, its first run at 02:45:21Z.
    - **Two builds.** The two first checks ran from the build `28b09bf`, the others from `e2a6b7f`. Between the two, in the registered paths, only `tools/stream_session.py`, `tools/m7_checks.py` and files under `tests/` differ: the list of the arms not run and its reason, and the judge's rule that lets the two first checks name an earlier commit when nothing but those two files, `src/core/perf_counters.h` and tests differ. `src/` is the same, so the binary that was checked is the one frozen but for its commit stamp.
  - **Readings of M7.md** where its text leaves a choice:
    - **"One run of each arm" (§8 step 3) after the counters' check failed.** §5 says the counted arms are not run; the 10 s runs are then of the ten other arm-point pairs. The only run of a counted arm ever made is the check's own run of Ck.
    - **"Every pipeline thread … has its group" (§8 step 3, §4's rule 5).** The metrics thread, which opens the groups, is not a pipeline thread here, as in PROTOCOL §9.3: rule 5 does not ask for its group, and it is not compared with 2208 MHz, being pinned to cpu0, which runs at 1800 MHz. Its group is still opened, and every opened group must have `time_running` equal to `time_enabled`. A group that did not open, that could not be read, whose `ioctl` failed, or that was enabled for 0 ns on a thread that used CPU, counts as no group.
    - **When the groups are opened and stopped.** They are opened at the tick 2 s before the window's start, enabled at the window's start right after the window's CPU reading, and disabled at its end right after the end's CPU reading, before the second snapshot; disabling took about 1 ms in the check's run, which the time before the second snapshot includes in a counted arm.
    - **The snapshots' moments.** The first is taken at the tick 1 s before the window's start and stops 50 ms before it if it is not finished; the second right after the window's end. cpu0's counter is enabled, and read, right after each snapshot's read of `/proc/schedstat`.
    - **The idle pair (§4)** is taken once per session, 121 s apart, from second 329 of the 600 s idle period: it ends 30 s before the period's last 120 s, over which the idle baselines are read. "During the idle baseline" is read as during the 10 minutes of idle: 121 s do not fit in the 120 s, and the pair's own reads then stay out of the baselines' values.
    - **M7-H2's scaling (§2, §3):** a value from the snapshots is scaled to the window by the span from the first snapshot's start to the second's start. cpu0's counter covers the span from its enabling to its reading, and the report corrects both ends with the recorded times of the ticks. The per-inference `Rc − C` and `B − Bd` use the nominal 4,800 (main) and 18,000 (auxiliary) inferences of a window; the NPU workers' CPU per inference of Ct and Cpt divides by the run's own number of timed calls.
    - **Kernel threads in the report** are grouped by name at the second snapshot, the NPU's before `kworker`. A `kworker`'s name carries its current work item, so one whose name holds `npu` at the second snapshot counts in the NPU's group (§3's order); the time of the other `kworker` threads is not attributed to a driver.
    - **The snapshot check's "columns and rows"** are compared with the default 2-channel run of the same session: the columns of `frames.csv`, `channels.csv` and `threads.csv`, the number of rows of `channels.csv`, and the keys of `summary.csv`.
    - **The probe (§3).** Configurations 1 to 4 keep the dimensions the query returns and change only the format and the type; for FLOAT32 the size is the number of elements × 4, and the size with stride × 4. The header does not say whether a requested layout must come with reordered dimensions; a refusal is a result (§5). Each configuration makes 40 untimed runs before its 20 timed ones, an addition to §3: the earlier output probe timed each context after its 40 correctness runs, and a context here is timed after as many; its value is the mean per round. The full probe is refused unless its run kind is `m7`.
    - **"Each naming `prereg-m7`" (§8 step 3).** The runs and the tools new in M7 write `prereg_m7_commit`. The unchanged arms' record does not: its dumps are made by `freeze-m6`'s `tools/m6_arms_dump`, which must be the same in both builds and writes M6's header. That record is tied to M7 by its `code_commit` in `reference.txt`.
    - **A threshold met exactly** counts as met, as in A17: the 5% and 0.2 s of the checks and §2's thresholds are compared without tolerance.
  - **Fixed for a rerun (§5, §9):** as A17, with `M7_SUPERSEDED` and `M7_CODE_TAG` (`freeze-m7`).
  - **Tries during development, and a failed start.** Before the checks above, the tools were tried on the board from a separate copy of the working tree: cpu0's counter (idle 0.052 s, difference 1.987 s), a snapshot run from a local file, and the unit tests of the snapshots and the counters as root. No record of them is kept; none was a run of kind `check` from a committed build. The first start of the unchanged arms' check, at 02:33:44Z, built both trees and then stopped while it recorded the environment, because `sudo` could not ask for its password; it hashed and dumped nothing, wrote part of one `env.txt` and judged nothing ([20261127T023344Z_m7_unchanged](../results/check/20261127T023344Z_m7_unchanged)).
  - **Library versions, clocks and cooling:** as A7, A9, A10 and A15. Every key M3 §4 pins equals `docs/notes/inventory_m1.txt`; the same 22 other lines differ as in A17.
- Reason: M7 §8 step 4. The checks of step 3 were made before `freeze-m7`; the one that failed has the consequence M7 §5 registered for it, and the readings are stated before any run of the sweeps.
- Affected data: none. No run of the sweeps has been made. The check records are listed above.
- Release: `amend-A18`. `freeze-m7` tags the same commit, the merge of the pull request that adds this entry; its `created_at` is the reference time for M7's runs.

## A19 — 2026-11-30 — M8: the values fixed before `freeze-m8`
- Change: fixes the values of [M8.md](M8.md) §8 step 4, among them `L_A55` and `P_cap,A55`, and states the readings of its text. Nothing in M8.md changes.
  - **The code (§8 step 2):** commit `e5946ec415fb8a9b31908634dc87fab8b6a3629e`. `freeze-m8`'s commit is the merge of the pull request that adds this entry; its `src/`, `tools/`, `tests/` and `CMakeLists.txt` equal that commit's. Every check below was made from a build of this commit made on the board; every record names the commit, with no local change.
    - **Its diff from `freeze-m7`** (`bfc6858`) in the registered paths: 15 files, 5,025 lines added and 72 removed.
      - **New:** `tools/m8_unchanged.sh`, `m8_calib.sh` (the session of `P_cap,A55`), `m8_checks.py`, `m8_report.py`; `tests/test_m8.py`, `test_m8_checks.py`, `test_m8_report.py`.
      - **Changed:** `src/app/bench_main.cpp`, `src/core/report.h`, `run_rules.cpp` and `.h`, `tools/calib_npu.cpp`, `tools/stream_session.py`, `tools/check_prereg_order.py`, `tests/test_core.cpp`.
      - **`src/core/report.cpp` is not changed,** though §8 step 2 lists it among the files that change: nothing in it needed to. One consequence: a run on cpu0–3 has all of its process CPU under `process_cpu_unattributed_s`, since the split by cluster knows the affinities 4–7 and 0 only. M8 uses `process_cpu_s`, which is not affected.
      - **`CMakeLists.txt`, `scripts/` and `lib/` are not changed by M8's commits.** M7's sweeps run from `v0.7-m7` ([reproduce.md](../docs/notes/reproduce.md)).
    - **What changes for the earlier arms:** every header gains `prereg_m8_commit` and `freeze_m8_commit`; `calib_npu`'s header gains `prereg_m8_commit`. `freeze-m8`'s commit is one more "other freeze commit" that the rules of run kinds `m3`, `m6` and `m7` refuse, as A18 did with `freeze-m7`'s; `--freeze-m8-commit` was an unknown option before, so no invocation that ran before runs differently. `calib_npu` without `--cpus` pins as before, to cpu4–7 and its metrics thread to cpu0.
    - **The 18 objects of §8 step 2** have the same SHA-256 in this build and in a build of `freeze-m7`'s commit made on the board with the same compiler and flags ([20261130T024534Z_m8_unchanged](../results/check/20261130T024534Z_m8_unchanged)); `src/core/pipeline.h` has no diff from `freeze-m7`. One list, since both sets are equal:

      | Source | SHA-256 of its object, both builds |
      |---|---|
      | `src/preprocess/cpu_common.cpp` | `19c900cd0840c36283a85e0c07b7fe34bbc3c91d1dd7235234411056bb29cc96` |
      | `src/preprocess/cpu_copy.cpp` | `e99d168f8074409d14c5b0ab89c0de9d1a15e8c77f1a071850227bd4eb4bb2a7` |
      | `src/preprocess/cpu_direct.cpp` | `ee2d7443b5d9e013f44618e993ccbdd2f217e9af93507f21060686299aff93ab` |
      | `src/preprocess/cpu_sw.cpp` | `496ca33bed61058b4911338e624fe477b5870b87193a7b50157d3cd1a4d7c84b` |
      | `src/preprocess/rga_copy.cpp` | `7933762d2bf16d3c4386f02efe6fe6824a1932b4ee08bf546e290e3e149d4d12` |
      | `src/preprocess/zero_copy_rga.cpp` | `7ddd5060afe89910654feddc79ad0211cdb469b10971cbf59456b437613fab06` |
      | `src/preprocess/cpu_yuv.cpp` | `c42bef79df9e758390c4278149fe6a78ddf19a55fd4505636e5ed3d2b691c3a1` |
      | `src/core/npu.cpp` | `01db03a89aeeefa94e4ca84ea9fc2da1fef2519ff469cdc926b6a9020f929c14` |
      | `src/core/video_source.cpp` | `99f57937d8fc579899aa735dc4feda4417782325e2708a1ca338162d59499e3a` |
      | `src/core/slot_pool.cpp` | `08173a21643a49ee88027aef5c6efc26258fe359e7b47aad14fbd6c34f2d35da` |
      | `src/core/metrics.cpp` | `dd8bc752ab0c405aaa8226060e9ed1a7a05bcb2e1b39b29b2addc9deeb8e0e2d` |
      | `src/core/pipeline_post.cpp` | `28a471ca0bfa158e34d320c05c6d68950e665b62c9c43d38f7d03baec9c9a14a` |
      | `src/core/yolov8_post.cpp` | `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2` |
      | `src/core/yolov8_post_neon.cpp` | `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555` |
      | `src/core/yolov10_post.cpp` | `b7642a3b11681ac79c4d0f0bb494f04988eb444bfdc9361f195983560f7cbeb8` |
      | `src/core/pipeline.cpp` | `b30bbb34d2db6b6409235100a7308cdb53b9f3d927b79955bef2147e90c10f19` |
      | `src/core/snapshot.cpp` | `b7228c98ba09a4dae1d5b30f20ff3b2abd0a8f160bd5049916bcb4b63a7a88a8` |
      | `src/core/perf_counters.cpp` | `3d21d93d805f636e94ed3ed445101c6562f1122d7548cef0d7610a290971f968` |

      The first 15 are A18's, with the same hashes. The reference build is a git worktree of `freeze-m7`, as that commit has it, with libyuv's source copied from this checkout (the same pinned commit); nothing else of it differs.
  - **`L_A55` = 32** ([20261130T082316Z_limit_a55](../results/calibration/20261130T082316Z_limit_a55)), from the first session of the search, which completed. 28 runs of `bench_main --variant none --cores a55`, as A9's search had: 25 search runs from 8 to 32 channels, each of which passed, and 3 confirmation runs at 32, each of which passed. Every run was valid at its first attempt. The first run started at 08:33:29Z and the last window ended at 10:08:33Z.
    - **What follows, by §2:** this is the case "`L_A55` = 32, at the cap of its search as A9's `L` was". `m8_cap`'s search starts at 8 channels and stops at 32; a count of 32 has no runs at 33; the practical verdict is *indeterminate (ceiling reached)* if both `n_B` and `n_C` are at least 31. A count equal to 32 is not a limit found (§2).
    - **The decoders on cpu0–3 against cpu4–7** (a description; A9's session is [20261103T000647Z_limit](../results/calibration/20261103T000647Z_limit)): in all 28 runs here the decode rate stayed between 29.992 and 30.008 fps, the largest drift was 0.033 s and no decoder dropped a frame; A9's runs also had no drop and a largest drift of 0.033 s, with the rate between 30.000 and 30.008 fps. Process CPU in the window was 24.57 s at 8 channels and 108.25 to 112.76 s in the four runs at 32, against 9.63 s and 41.83 to 44.04 s in A9's.
    - **Warnings of the stream server, in 24 of the 28 runs:** `reader is too slow, discarding N frames`, in the run at 11 channels and in every run from 13 channels up; 2,275 such lines in those runs' server logs. Each of them lies between the start of its run's server log, when the run's readers connected, and the logged second that began 3.5 s after the warm-up's start (the server logs whole seconds, so before 4.5 s). None lies in a window. 1,185 of them, those from the warm-up's start on, lie in rule 4's span; they are the ones `runs.tsv` lists. A9's 28 runs on cpu4–7 have none, nor have M1's H3 session, M7's two sweeps or the seven check runs below, the two on cpu0–3 at 8 channels among them; A11's 4K records have them.
      - **Which rule they touch:** none, by the reading on server warnings below. Rules 1 and 2 are read from the window, where the decode rate and drift above were measured.
      - **What they say:** read from the message, the server's queue for a reader overflowed in the seconds after the readers connected, at 11 and from 13 channels with the decoders on cpu0–3, and those frames were discarded. Their cause was not tested. A11 recorded the same warning in decode-only runs at 4K: early in the warm-up at 6 to 10 channels, and through the window at 12 and 16, where the decoder fell behind ([20261103T051010Z_4k_probe](../results/check/20261103T051010Z_4k_probe); also in [20261104T005719Z_4k](../results/m1.1/20261104T005719Z_4k)). `m8_cap`'s runs at those counts may carry the same warnings; they do not make a run invalid, and the report lists them.
  - **`P_cap,A55` = 161.0000 inferences per second** ([20261130T101515Z_p_cap_a55](../results/calibration/20261130T101515Z_p_cap_a55)): the median of 161.0000, 161.0167 and 160.9500, three runs of `tools/calib_npu --with-post --cpus a55` on 3 NPU cores, each valid at its first attempt, with the bound outputs equal to `rknn_outputs_get` before and after the window. A7's tensor set (SHA-256 `051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67`), a 20 s warm-up, a 120 s window, the fixed clocks of A7.

    | | `P_cap,A55` (cpu0–3) | `P_cap` (cpu4–7, A7) |
    |---|---|---|
    | Inferences per second | 161.0000 | 194.2083 |
    | `rknn_run`, mean | 16.939 ms | 15.04 ms |
    | Post-processing, mean | 1.621 ms | 0.374 ms |
    | Bind, mean | 0.075 ms | 0.023 ms |
    | NPU load, mean of the three cores | 76.35% (76.37, 76.34, 76.33 by run) | 91% |

    The loads are the means of `samples.csv`'s window rows, as §3 has it, not `summary.csv`'s rounded per-core means.

    - **§3's label *the NPU*** then holds for an arm whose mean NPU load is at least 0.90 of 76.35%, that is 68.7%; the tool compares with the unrounded means. As §5 says, the label then means the NPU stage with its workers on cpu0–3, as `P_cap,A55` measured it.
    - **An observation, not a result:** 161.0 inferences per second are 32.2 channels at 5 per second, so 32 channels, 160 per second, are at the NPU stage's measured bound on cpu0–3. Each worker runs its three steps in turn, so 3 ÷ 161.0 per second equals their sum, 18.63 ms, as 3 ÷ 194.2083 per second, 15.45 ms, equals A7's (15.44 ms from its rounded means). The NPU's cores were busy about 14.2 ms of that cycle (76.35%), against about 14.1 ms (91%) in A7. The cycle grew 3.2 ms (post-processing +1.25, `rknn_run` +1.90, bind +0.05), and process CPU was 83.0 s of the four cores' 480 s. This suggests that the workers' time per inference on the A55 cores, not the NPU's cores or the A55 cores' capacity, set this bound; it was not tested. It is an upper bound only, as `P_cap` is (PROTOCOL §6.2). Nothing M8.md fixes changes because of it (§1, §5).
  - **The command that writes `sshd.txt` (§4),** run as root at the session's end, with the start of the idle period and the end as whole seconds since the epoch:

    `journalctl --no-pager --utc --output=short-iso --identifier=sshd --identifier=sshd-session --since=@<epoch> --until=@<epoch>`

    The board's systemd (255) accepts the form, and its SSH server logs under `sshd`. A file with no connection holds journalctl's `-- No entries --`.
  - **Results of the other checks of step 3,** judged by `tools/m8_checks.py` ([20261130T104000Z_m8_checks](../results/check/20261130T104000Z_m8_checks)): every one passes.
    - **Unchanged arms:** the objects above. For B and C (and Bd, Rc and Cp, which the dump also holds), the input tensors, the NPU's outputs and the detections on the first 100 frames of video ① have the same SHA-256 from this build and from the reference build. The run of C with every option at its default, at 2 channels, has the threads, affinities and queues of M1's `32_main_C_2ch_r1`.
    - **B's stagger: passed.** At 8 channels on cpu4–7 the sampler rule held in both runs; the spread was 162.6500 ms for B and 160.8622 ms for C, both at least 133.3 ms, and the stagger error 3.7 and 5.0 ms. Both spreads are at least 133.3 ms, so §5's second pair of runs was not made.
    - **The stagger at 32 channels,** recorded with no pass or fail: the sampler rule held in both runs; the spread was 176.1115 ms for B and 177.1938 ms for C, the stagger error 91.2 and 56.3 ms.
    - **The A55 cores: passed.** B and C at 8 channels with `--cores a55` were valid by rules 1, 2, 4 and 5.
    - **The seven runs,** one session ([20261130T080142Z_m8_check_arms](../results/check/20261130T080142Z_m8_check_arms)), each with a 10 s window, all valid at the first attempt and none with a dropped frame. Nothing M8.md fixes changes because of these values (§5):

      | Run | Arm | Process CPU (s) | Latency p50 (ms) | Latency p99 (ms) |
      |---|---|---|---|---|
      | Default, 2 ch, cpu4–7 | C | 0.34 | 18.9 | 19.3 |
      | Staggered, 8 ch, cpu4–7 | B | 3.49 | 20.5 | 22.5 |
      | | C | 1.56 | 17.1 | 19.1 |
      | Staggered, 32 ch, cpu4–7 | B | 17.14 | 182.4 | 278.9 |
      | | C | 8.40 | 23.5 | 40.1 |
      | Unstaggered, 8 ch, cpu0–3 | B | 12.84 | 72.7 | 102.7 |
      | | C | 4.38 | 38.1 | 54.4 |

    - **The schedules' dry run: passed.** With the stop at 32 and the outcomes of M1's H3 session, `m8_cap` would make that session's 56 runs in its order. With the stop at `L_A55` = 32 and the outcomes of §8 step 3 (B sustains up to 17 channels, C always), it would make 45 runs and find `n_B` = 17 and `n_C` = 32. `m8_lat`'s 18 runs are §4's table.
    - **The order of step 3:** the unchanged arms' check started at 02:45:35Z; the session of the arms' runs made its first run, the default one, at 08:11:58Z; the search of `L_A55` its first at 08:33:29Z; the session of `P_cap,A55` its first at 10:26:19Z; the dry run was made after that, with the judge, at 10:36:19Z.
  - **Readings of M8.md** where its text leaves a choice:
    - **Where `L_A55` comes from.** The tools read it from the search's records, not from a constant in the code: it is the count of the first session under `results/calibration/<UTC>_limit_a55` whose search completed with the protocol's settings. So the code did not change once the value was known. Once it is fixed, `limit --cores a55` refuses to start a protocol session.
    - **Where `P_cap,A55` comes from.** The tools read it from the latest `results/calibration/<UTC>_p_cap_a55` whose `session.txt` has M8's settings: here `20261130T101515Z_p_cap_a55`. No further session of it is made after this entry; one made would be a defect (§5). The judge also requires each run on cpu0–3 with the metrics thread on cpu4, and reruns in full a session that left a repetition unfinished; neither rule changed anything here.
    - **"Two sessions stop" (§2, §8 step 3).** Every session directory of the search that did not complete counts as a session that stopped, whether or not it made a run. A start that fails before the directory is made leaves none and is not a session: an argument error, a non-empty output directory, missing `COOLING` or `AMBIENT_C`, a missing build, a wrong inventory file. This rule was not used: the first session completed.
    - **"Made at least one run" (§2, §4),** for `m8_cap`'s three sessions: a session with at least one row in `started.tsv`. Once `m8_cap` has ended by that rule, a session of `m8_lat` may start.
    - **Rule 5 for `--cores a55`:** every pipeline thread's affinity is within cpu0–3 and the metrics thread's is cpu4 exactly, with one metrics thread and at least one pipeline thread, read from `env.json` and `threads.csv`.
    - **The setup check:** a run whose header does not show its variant, stagger and run kind, or whose `env.json` does not show its cores and sampler, stops the session.
    - **Which validity rules apply where.** `m8_lat`: §4's, with rule 3 at 8 and 16 channels and not at 32, the saturated point. `m8_cap`, the runs of the arms on cpu0–3 and the search of `L_A55`: rules 1, 2, 4 and 5. The check runs on cpu4–7: as `m8_lat`'s, with rule 3 at 2 and 8 channels and not at 32.
    - **The runs of the arms (§8 step 3)** are one session, `m8-check --part arms`: the default run, then B and C staggered at 8 and at 32 channels, then B and C on cpu0–3, the default run with a 10 s window as the others. §5's second pair of staggered runs is a part of its own, `stagger_again`, which would have come before the search of `L_A55`.
    - **The manipulation check (§2).** The spread is compared as computed, unrounded, with the number 133.3, not with 400/3. A run for which no spread can be computed counts as *stagger not shown*. In the check before the freeze, at 32 channels a spread that cannot be computed is recorded as missing, with no pass or fail.
    - **M8-H2's values (§2, §3).** p99 is `latency_p99_ms` of the run's `summary.csv`, read as an exact decimal; the drop rate is the run's Q1 drops in the window over its sampled frames.
    - **`sshd.txt` and `session_done` (§4)** are written for every session of M8 the tools run: the two sweeps, the runs of the arms, the search of `L_A55`, and the session of `P_cap,A55`, whose script calls the session tool's own steps for both (`stream_session.py m8-marker`). A session that stops early writes them too. `session_done` is removed at the session's start.
    - **`calib_npu --cpus a55`** is refused unless the run kind is `calibration` or `check`.
    - **Server warnings (§4, rule 4).** A warning line of the stream server (`WAR`) is recorded as a warning and is not one of rule 4's events, which are an error line, a disconnect, and a publisher that stops or starts again (`tools/stream_session.py`, A9's method, as A11 recorded for its 4K runs). So a `reader is too slow` line makes no run of `m8_cap` invalid.
    - **"Each naming `prereg-m8`" (§8 step 3).** The dumps of the unchanged arms' record are made by `tools/m6_arms_dump`, which writes M6's header; the record's `objects.csv` and `reference.txt` name `prereg-m8`.
    - **A threshold met exactly** counts as met, as in A17 and A18.
  - **Fixed for a rerun (§5, §9):** as A18, with `M8_SUPERSEDED` and `M8_CODE_TAG` (`freeze-m8`).
  - **Events between the checks, and the operator's connections.**
    - **The board went down and came up again between two checks.** The unchanged arms' check ran at 02:45Z on a boot of 2026-11-19T04:40:21Z; the three sessions ran on a boot of 2026-11-30T03:36:44Z (each record's `env.txt`). The operator did not restart it; the journal of the earlier boot, read by the operator at 08:01Z, ends at 03:17:01Z with no shutdown logged; the board booted again at 03:36:44Z without the operator. Its cause is not established: a loss of power, a hang or a reset would each leave this. The journal was read, not saved. The checkout and the build were as before: the sessions' own checks of the build's commit passed, and the judge found one commit in every record, with no local change; no binary was hashed after the restart.
    - **The launching connection of the arms' session** closed at 08:02:02Z, 5 s after the line that starts the idle period (08:01:57Z): the launcher waited to read the session's first lines. It was shortened afterwards; the search's launch closed before its idle line, and its `sshd.txt` has no entry. That of `P_cap,A55`'s session has the launching connection's close at 10:15:20Z, 2 s after its span begins: that script reaches its idle period within about 3 s of its start, and the launcher still waited 5 s before closing, so the shortening did not prevent it. Both closed after the line that starts the idle period, which §4 says the launching connection closes before: two breaches of that sentence. No other connection to the board was made during a session; no run and no baseline was near any of these.
    - **The reads on the stream PC,** by the operator's script (the operator's notes; no record of their times is in `results/`), each a read of `session_done` and of the last line of the server's log unless said otherwise. During the arms' session (08:01:57Z to 08:22:05Z): 08:02:18Z (a listing of the server's log directory) and 08:12:25Z (inside the 10 s window of `01_m8_default_C_2ch`, 08:12:19.775Z to 08:12:29.775Z); 08:22:26Z after its end. During the search (08:23:28Z to 10:08:41Z): ten reads, at 08:33:27Z, 08:43:29Z, 08:53:30Z, 09:03:32Z, 09:13:33Z, 09:23:34Z, 09:33:35Z, 09:43:36Z, 09:53:36Z and 10:03:37Z; 10:13:38Z after its end. During `P_cap,A55`'s session (10:15:18Z to 10:35:29Z): 10:15:40Z (of `session_done` only, to see that the session had removed the earlier one) and 10:25:48Z; 10:35:49Z after its end. One more at 10:14:11Z, between sessions. The read at 10:15:40Z came 89 s after the one at 10:14:11Z, across the session's start, against §4's "at most one every 10 minutes". No two reads within a session were less than 10 minutes apart.
    - **A start of `P_cap,A55`'s session that made nothing.** At 10:13:56Z the script stopped at its first checks, before any directory: A7's tensor set was no longer on the board. The operator connected to the board to read why; no session was running. The set was written again with `build/dump_tensor` from the first 1,000 frames of video ① (`pexels_36330861`), as A7's was, and has A7's SHA-256; its record is in the session's `tensor_set.record`. The session then started at 10:15:15Z.
    - **The ambient temperature,** 28 °C, was reported once by the operator, before the arms' session. §4 asks for the report at each session's start: the search's and `P_cap,A55`'s 28 °C repeat that value; it was not read again.
    - **Tries during development.** None of M8's C++ was built or run on the board before the commit above. Between its build on the board (binaries dated 02:44Z) and the unchanged arms' check (02:45:35Z), `build/test_core` was run twice (0 failures), `build/calib_npu --help` once, and the `journalctl` command above once by hand, to see that this systemd takes its form; no run of `bench_main`, and no record kept. At 10:14:58Z `build/dump_tensor` of the same build wrote the tensor set again (above; its record names the commit). Except for that record, these are the operator's statements.
    - **Review before the build** (the author's statement; no record of it is kept in the repository). A review of the code found no defect that blocked it and seven points, among them the reading of "two sessions stop" above and the two files of `P_cap,A55`'s session; all seven were applied before the commit above.
  - **Library versions, clocks and cooling:** as A7, A9, A10 and A15. Every key M3 §4 pins equals `docs/notes/inventory_m1.txt`; the same 22 other lines differ as in A17 and A18.
- Reason: M8 §8 step 4. The checks of step 3 were made before `freeze-m8`, and the readings are stated before any run of the sweeps.
- Affected data: none. No run of the sweeps has been made. The check and calibration records are listed above.
- Release: `amend-A19`. `freeze-m8` tags the same commit, the merge of the pull request that adds this entry; its `created_at` is the reference time for M8's runs.

## A20 — 2026-12-03 — M9: the values fixed before `freeze-m9`
- Change: fixes the values of [M9.md](M9.md) §8 step 4, among them the model, `P_cap,s`, `n_30`, the frames' manifest and the injected frame's heap and descriptor, states the readings of its text, and departs from M9.md's letter in two points, both named below. M9.md itself is not edited.
  - **The code (§8 step 2):** commit `8dd66e75a76880ac634d4366a7a9949c659cc33f`. Every check below that ran on the board ran from a build of this commit made on the board; every record names the commit, with no local change. `freeze-m9`'s commit is the merge of the pull request that adds this entry; its `src/`, `tools/`, `tests/` and `CMakeLists.txt` equal that commit's but for `tools/m9_fixed.py`, which holds this entry's values (the first reading below).
    - **Its diff from `freeze-m8`** (`0306f05`) in the registered paths: 32 files, 10,857 lines added and 67 removed.
      - **New:** `tools/m9_accuracy.cpp` (the accuracy tool for the board), `m9_calib.sh` (the session of `P_cap,s`), `m9_unchanged.sh`, `m9_checks.py` (the judge of step 3), `m9_report.py`, `m9_rules.py`, `m9_coco.py`, `m9_prep.py`, `m9_prep_check.py`, `m9_model_check.py`, `m9_image_tests.py`, `m9_fixed.py`, `tools/model/convert_yolov8s.sh` and `convert_yolov8s_in_container.sh`; `tests/test_m9.py`, `test_m9_checks.py`, `test_m9_coco.py`, `test_m9_image_tests.py`, `test_m9_prep.py`, `test_m9_report.py`.
      - **Changed:** `CMakeLists.txt` (the new tool's target), `src/app/bench_main.cpp`, `src/core/report.h`, `run_rules.cpp` and `.h`, `tools/calib_npu.cpp`, `tools/stream_session.py`, `tools/check_prereg_order.py`, `tools/eval/pc_run.py`, `tools/m8_report.py`, `tests/test_core.cpp`, `tests/test_pc_run.py`.
      - **`src/core/report.cpp` is not changed,** though §8 step 2 lists it among the files that change: nothing in it needed to, as in A19.
      - **`scripts/` and `lib/` are not changed by M9's commits.** M8's sweeps run from `v0.8-m8` ([reproduce.md](../docs/notes/reproduce.md)).
    - **What changes for the earlier arms:** every header gains `prereg_m9_commit` and `freeze_m9_commit`; `calib_npu`'s header gains `prereg_m9_commit`. `freeze-m9`'s commit is one more "other freeze commit" that the rules of run kinds `m3`, `m6`, `m7` and `m8` refuse, as A19 did with `freeze-m8`'s; `--freeze-m9-commit` was an unknown option before, so no invocation that ran before runs differently. `bench_main`'s four expressions for "another freeze's commit is given" became one function with the same sets. `tools/m8_report.py`'s `m8_sessions` takes its root when it is called (§8 step 2, the failing test); its output for M8's records is unchanged (below).
    - **The 17 objects of §8 step 2** have the same SHA-256 in this build and in a build of `freeze-m8`'s commit made on the board with the same compiler and flags ([20261202T101019Z_m9_unchanged](../results/check/20261202T101019Z_m9_unchanged)). One list, since both sets are equal:

      | Source | SHA-256 of its object, both builds |
      |---|---|
      | `src/preprocess/cpu_common.cpp` | `19c900cd0840c36283a85e0c07b7fe34bbc3c91d1dd7235234411056bb29cc96` |
      | `src/preprocess/cpu_copy.cpp` | `e99d168f8074409d14c5b0ab89c0de9d1a15e8c77f1a071850227bd4eb4bb2a7` |
      | `src/preprocess/cpu_direct.cpp` | `ee2d7443b5d9e013f44618e993ccbdd2f217e9af93507f21060686299aff93ab` |
      | `src/preprocess/cpu_sw.cpp` | `496ca33bed61058b4911338e624fe477b5870b87193a7b50157d3cd1a4d7c84b` |
      | `src/preprocess/rga_copy.cpp` | `7933762d2bf16d3c4386f02efe6fe6824a1932b4ee08bf546e290e3e149d4d12` |
      | `src/preprocess/zero_copy_rga.cpp` | `7ddd5060afe89910654feddc79ad0211cdb469b10971cbf59456b437613fab06` |
      | `src/preprocess/cpu_yuv.cpp` | `c42bef79df9e758390c4278149fe6a78ddf19a55fd4505636e5ed3d2b691c3a1` |
      | `src/core/npu.cpp` | `01db03a89aeeefa94e4ca84ea9fc2da1fef2519ff469cdc926b6a9020f929c14` |
      | `src/core/video_source.cpp` | `99f57937d8fc579899aa735dc4feda4417782325e2708a1ca338162d59499e3a` |
      | `src/core/slot_pool.cpp` | `08173a21643a49ee88027aef5c6efc26258fe359e7b47aad14fbd6c34f2d35da` |
      | `src/core/metrics.cpp` | `dd8bc752ab0c405aaa8226060e9ed1a7a05bcb2e1b39b29b2addc9deeb8e0e2d` |
      | `src/core/pipeline.cpp` | `b30bbb34d2db6b6409235100a7308cdb53b9f3d927b79955bef2147e90c10f19` |
      | `src/core/pipeline_post.cpp` | `28a471ca0bfa158e34d320c05c6d68950e665b62c9c43d38f7d03baec9c9a14a` |
      | `src/core/yolov8_post.cpp` | `536b9351e78e815c09ba6e8c4f643e06e2e06454028163362ed5eaeaa4adbfa2` |
      | `src/core/yolov8_post_neon.cpp` | `3956c1ba1f541bfe6ebd44b67cef4b67403eb1c1deb31cd842354d034bae7555` |
      | `src/core/yolov10_post.cpp` | `b7642a3b11681ac79c4d0f0bb494f04988eb444bfdc9361f195983560f7cbeb8` |
      | `src/m4/map_rules.cpp` | `94f5f4316f0505c5b1ac0d298258d578c910f697b475c112712a89dec38be35e` |

      The first 16 are in A19's list too, with the same hashes; A19's other two, `src/core/snapshot.cpp` and `src/core/perf_counters.cpp`, are not among the files §8 step 2 lists for M9. `src/core/pipeline.h` has no diff from `freeze-m8`. The reference build is a git worktree of `freeze-m8`, as that commit has it; the record's `reference.txt` shows no local change in it.
  - **The model (§1, §8 step 2):** YOLOv8s INT8, converted once, on 2026-12-02 from 07:41:43Z to 07:44:13Z, by `tools/model/convert_yolov8s.sh` on the PC (x86_64) in the conversion's image (`python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370`, rknn-toolkit2 2.3.2), with rknn_model_zoo at `v2.3.2` (`bad6c7334531becaf90a561988519b7bec34d0ab`). It was run from an export of the tree of commit `137d379` (`git archive`, the paths `tools/model` and `models`), not from a checkout; the files of `tools/model/` did not change from that commit to the code's commit.
    - **`yolov8s.onnx`:** SHA-256 `927da9dc878f5c1bc86471806a92e37d0df7fef782cb2164962691d871848b2e`, 44,668,840 bytes, pinned at this first download from the zoo's location for `v2.3.2` (`models/yolov8s.onnx.sha256`); `onnx.checker` (onnx 1.16.1) passed before the pin was written.
    - **`yolov8s_i8.rknn`:** SHA-256 `68bbf534f68d9bb93077825f30fd3917c74b77e9eb003c464383b3116be32cf1`, 12,466,635 bytes (`models/yolov8s.sha256`; `kYolov8sSha256` in `src/core/report.h`). It is kept in the Release `data-model-yolov8s_i8-68bbf534`, published before the pull request that adds this entry is merged.
    - **The toolkit's warnings:** 11 lines, and none at error level. One, before the quantization: "found outlier value, this may affect quantization accuracy", for `model.0.conv.weight` (absolute mean 4.03, standard deviation 4.41, outlier value 26.039). Ten: "The default input dtype of 'images' is changed from 'float32' to 'int8' in rknn model for performance!", and the same for the output dtype of each of the nine outputs.
    - **The commit that recorded it:** `c87c2b1`, with the two pins and the constant.
  - **`P_cap,s` = 100.1917 inferences per second** ([20261203T072036Z_p_cap_s](../results/calibration/20261203T072036Z_p_cap_s)): the median of 100.1667, 100.1917 and 100.1917, three runs of `tools/calib_npu --with-post` on 3 NPU cores with the YOLOv8s model, M1's post-processing and A7's tensor set (`051d6f12662e0b8ef9b72f00f74f498683913c39f197deb42c34ac1a54340c67`), each with a 20 s warm-up and a 120 s window, each valid at its first attempt, with the bound outputs equal to `rknn_outputs_get`. It is one session, made once and last among the checks, with the build of the code's commit: 10 minutes idle from 07:20:39Z, a baseline of 37.9 °C, every run started between 37.9 and 40.7 °C, the ambient temperature 28 °C.

    | | `P_cap,s` (YOLOv8s) | `P_cap` (YOLOv8n, A7) |
    |---|---|---|
    | Inferences per second, 3 cores with post-processing | 100.1917 | 194.2083 |
    | `rknn_run`, mean | 28.886 ms | 15.04 ms |
    | Post-processing, mean | 1.033 ms | 0.374 ms |
    | Bind, mean | 0.025 ms | 0.023 ms |
    | NPU load, mean of the three cores | 92.88% (92.91, 92.83, 92.89 by run) | 91% |
    | Raw rate on 1 core, inferences per second | 36.1500 (36.1333, 36.1500, 36.1667 by run) | 70.7250 |

    The times are the means of the three runs' means; the loads are the means of `samples.csv`'s window rows, as in A19.

    - **Against YOLOv8n:** `P_cap,s` is 0.516 of `P_cap`, and the raw rate on 1 core is 0.511 of A7's. The zoo's README at `v2.3.2` gives 38.0 and 73.5 frames per second for `yolov8s` and `yolov8n` on RK3588 with one core, a ratio of 0.517.
    - **`n_30` = min(5, floor(0.8 × 100.1917 / 30)) = 2.** The 30 fps point is run at 2 channels.
    - **The saturation labels:** a point is unsaturated up to 0.8 × 100.1917 = 80.15 inferences per second. H1's point, 8 × 5 = 40, is unsaturated, and so is the 30 fps point, 2 × 30 = 60. Rule 3 of PROTOCOL §9.3 applies to the runs of both, and §2's *indeterminate (saturated)* does not apply.
  - **The frames (§1, §8 step 3).**
    - **The manifest:** SHA-256 `01a1efc7b24a42b8b3466d56686de6530006189574aabd4f888a36177adc81de` (`manifest.tsv` of [20261203T004855Z_m9_frames](../results/check/20261203T004855Z_m9_frames), 5,000 rows by image id; the SHA-256 of its rows alone is `5885a9b0089b7a2a188998c3435381625c5b367b5ef07d937df5bc4343fb3e8f`). `tools/m9_prep.py` made the 5,000 frames on the PC in the evaluation image in 6,460 s from `val2017.zip`, one of A14's two zips ([tools/eval/coco.sha256](../tools/eval/coco.sha256)), and the annotations' list of images: no JPEG missing, none without an entry, no size mismatch, every PNG read back to its frame's 3,110,400 bytes. The PNGs take 5,641,458,369 bytes, in 10 directories of 500.
    - **The check of the frames: passed** ([20261203T023749Z_m9_frames_check](../results/check/20261203T023749Z_m9_frames_check)). On the first 50 images, (a) the second implementation gave the frame's bytes for 50 of 50, (b) the per-pixel loop in Python integers for 50 of 50, and (c) the fill came back as 114 ± 1 in 50 of 50. Converted back with B's conversion, the frames differ from their canvas by a mean absolute error of 0.48 on average and 1.18 at most, with a largest single difference of 59 (§1 expects that the canvas does not come back; nothing is judged on it). The manifest's 5,000 rows agree with the check's own geometry and with the annotations' list of images.
    - **Decoding on the board: passed** ([20261203T023819Z_m9_decode](../results/check/20261203T023819Z_m9_decode)). All 5,000 PNGs, copied to the board, decoded to the bytes whose SHA-256 the manifest gives, in 281 s; the board's copy of the manifest has the SHA-256 above.
  - **The injected frame (§1's steps on the board, §5, §8 step 3): passed** ([20261203T024356Z_m9_inject](../results/check/20261203T024356Z_m9_inject)), with YOLOv8n's model on 10 frames of video ① (every 30th of the first 271 decoded).
    - **The heap:** `system-uncached-dma32`, the first of §5's order; RGA accepted it, and no other heap was tried.
    - **The descriptor:** 1 object of 4,177,920 bytes, modifier 0; 1 layer, NV12, with 2 planes, the first at offset 0 and the second at offset 2,088,960, each with pitch 1920; frame 1920×1080. In these it equals the descriptor of the decoder's own frames (the record's `decoder_descriptor`). The rest is the tool's: the `AVFrame` has the format `AV_PIX_FMT_DRM_PRIME` and no `hw_frames_ctx`, and rows 1080 to 1087 of the luma plane and the bytes after the chroma rows are 0. The whole text, as the tool's header writes it, is `M9_FRAME_DESCRIPTOR` in `tools/m9_fixed.py`.
    - **Injected against decoded:** the tensor B prepared from the injected frame equalled, byte for byte, the one it prepared from the decoded frame itself in 10 of 10 frames, and so did C's. §5's case that the check fails did not arise.
    - **C against itself on the decoded frame,** which the check runs on every frame (the reading below): its two runs gave equal tensors in 10 of 10 frames. So nothing of §5's (ii) and (iii) applies, and **C runs once per image in a pass** (`--c-twice no`).
    - **The decoded tensors of the 10 frames differ from one another,** for B and for C.
  - **The tool's trial (§8 step 3): passed** for both models, each one run of the pass tool on the manifest's first 50 frames with the arms B, C and R, as root with the clocks fixed, valid by §1's and §4's checks (bound outputs, border, guard), in 12 s and 14 s.

    | | YOLOv8n | YOLOv8s |
    |---|---|---|
    | Record | [20261203T024400Z_m9_trial_yolov8n](../results/check/20261203T024400Z_m9_trial_yolov8n) | [20261203T024413Z_m9_trial_yolov8s](../results/check/20261203T024413Z_m9_trial_yolov8s) |
    | SHA-256 of `dump.sha256`, the dump a pass compares with | `0cf2472e5cf303ac918b1fcbe694523cedad145c3afed63e0bee59019c1b646b` | `d707174b74214adbec58fd4d118aa6eba722f6f737b0dc9833a7942ba8734bc2` |
    | Images above the guard's limit of 10 | 0 | 0 |
    | Peak resident memory (VmHWM) | 209 MB | 311 MB |

    - **The input tensors on these 50 frames** (the same for both models, which share the arms' inputs): C's mean absolute error against B in the band is 1.72 on average, between 0.57 and 3.79; R's is 3.20 on average, between 0.99 and 11.33. The guard's limit of 10 applies to C.
    - **The dumps** hold 1,350 files each (50 images × 3 arms × 9 outputs), 182,700,000 bytes; they stay on the board for the passes and are not in the repository (`results/**/*.i8` is ignored), as M4's.
    - **The guard's exercise** ([20261203T024428Z_m9_guard_yolov8n](../results/check/20261203T024428Z_m9_guard_yolov8n)), the YOLOv8n trial with a limit of 0: valid; all 50 images went through the guard and are listed; in each, C's second read equalled its first, and its error against the previous image's B tensor (49 images) lay between 30.5 and 90.5, far above C's own. Its dump equals the trial's.
    - **The second trials** ([20261203T024440Z_m9_trial2_yolov8n](../results/check/20261203T024440Z_m9_trial2_yolov8n), [20261203T024455Z_m9_trial2_yolov8s](../results/check/20261203T024455Z_m9_trial2_yolov8s)): valid; the tool accepted each trial's dump and compared 50 images per arm; 0 of 50 differ for B, for C and for R, with both models.
  - **Results of the other checks of step 3.** All of step 3's checks, those above among them, were judged by `tools/m9_checks.py` ([20261203T080201Z_m9_checks](../results/check/20261203T080201Z_m9_checks)): every one passes, and with this entry's values in `tools/m9_fixed.py` the judge reports the checks ready for the freeze.
    - **Unchanged arms:** the objects above. For B and C (and Bd, Rc and Cp, which the dump also holds), the input tensors, the NPU's outputs and the detections on the first 100 frames of video ① have the same SHA-256 from this build and from the reference build. The run of C with every option at its default, at 2 channels, in a session of its own ([20261203T000801Z_m9_check_default](../results/check/20261203T000801Z_m9_check_default)), was valid at its first attempt and has the threads, affinities and queues of M1's `32_main_C_2ch_r1`: process CPU 0.340 s in a 10 s window, latency p50 19.0 ms and p99 19.4 ms, no dropped frame (A19's default run: 0.34 s, 18.9 and 19.3 ms).
    - **The model: passed** ([20261203T003308Z_m9_model_rgb](../results/check/20261203T003308Z_m9_model_rgb)). The runtime on the board loads the model and gives nine outputs, three per scale: `1x64x80x80`, `1x80x80x80`, `1x1x80x80`, `1x64x40x40`, `1x80x40x40`, `1x1x40x40`, `1x64x20x20`, `1x80x20x20`, `1x1x20x20`.
      - **The two implementations of M4 §2.3's rule** (C++ on the board, Python on the PC), on the board's INT8 outputs for the 21 images: equal on 21 of 21 lists, with a largest score difference of 0 and a largest box difference of 0 px; no pair of boxes had an IoU within 1e-6 of 0.7.
      - **INT8 on the board against FP32 on the PC at confidence 0.25,** reported with no pass or fail: 289 detections from FP32, 287 from INT8, 276 matched, 13 only in FP32 and 11 only in INT8; the matched pairs' IoU has a minimum of 0.638 and a median of 0.985; the score difference, INT8 minus FP32, has a median of −0.0098 and lies between −0.1376 and +0.1275.
      - The comparison ran on the PC in the conversion's image, which the tool is written for, without the wrapper of the evaluation image; its result is the record's `m9_model_check.json`.
    - **B and C with YOLOv8s: passed.** One session ([20261203T003455Z_m9_check_arms](../results/check/20261203T003455Z_m9_check_arms)), each run at 8 channels and 5 inferences per second with a 10 s window, valid at its first attempt and with no dropped frame; both headers show YOLOv8s's SHA-256 and run kind `check`. Nothing M9.md fixes changes because of these values (§5):

      | Arm | Process CPU (s) | Latency p50 (ms) | Latency p99 (ms) |
      |---|---|---|---|
      | B | 3.92 | 62.7 | 91.0 |
      | C | 2.00 | 59.1 | 87.6 |

    - **The whole test suite: passed.** The judge ran it itself: on the PC 1,074 tests passed and 25 were skipped, which need the evaluation image's libraries or files that are not in the checkout. In the evaluation image ([20261202T101040Z_m9_image_tests](../results/check/20261202T101040Z_m9_image_tests)): `test_m9_prep` 24 tests, `test_m9_coco` 39, `test_m4_prep` 13, `test_m4_coco` 11, no failure, no error, none skipped.
    - **M8's tables: passed.** `tools/m8_report.py` over M8's records gives `docs/report/M8_tables.md` byte for byte.
    - **The schedule's dry run: passed.** With `n_30` = 2, `m9_s` would make 12 runs: B and C at 8 channels × 5 inferences per second in three repetitions, in the arm orders B C, C B and B C, and then the same at 2 channels × 30 fps.
    - **The order of step 3: passed for the records, with one departure.** The unchanged arms' check started on 2026-12-02 at 10:10:20Z. On 2026-12-03: the default run at 00:18:13Z; the model's run on the board at 00:33:09Z; the first run with YOLOv8s at 00:45:07Z; the frames' preparation at 00:48:55Z, their check at 02:37:49Z and the decoding on the board at 02:38:19Z; the injection at 02:43:56Z, and the trials, the guard's exercise and the second trials from 02:44:00Z to 02:44:58Z; `P_cap,s`'s first run at 07:31:40Z; the dry run after that, with the judge, from 08:02Z to 08:07Z. The departure: §8 step 3 names M8's tables, and with them the test suite, second in its order, and here they came last. The judge makes M8's tables and runs the suite itself when it judges, which it did after `P_cap,s`: first from about 07:56Z to 08:01Z, and again in the run of the record above. Of the suite, only the tests in the evaluation image (2026-12-02, 10:10:40Z) ran before the model's check. No other check uses anything that M8's tables or the suite produce, and the code they test is the code's commit throughout, apart from `tools/m9_fixed.py`, which was filled in the judge's second run.
    - **One build: passed.** Every record made on the board names the code's commit, and no file that only the PC runs changed after the records.
  - **Two departures from M9.md's letter,** neither of which changes a value, a rule or a verdict:
    - **The stamps in `calib_npu` (§5).** §5 counts as a change that affects `P_cap,s` one that changes the SHA-256 of `calib_npu`'s binary. `CODE_COMMIT` and `LATEST_AMENDMENT` are compiled into that binary: the build that measured says the code's commit and `A19`, and the build of `freeze-m9`'s commit will say that commit and `A20`. So the frozen build's binary has another SHA-256, as would that of any build whose measurement came before the freeze, and §5 cannot be met to the letter. This entry fixes that these two stamps are outside §5's definition, and nothing else is: the sources of `calib_npu` and of everything it links, the libraries and the model are those of the measurement (the reading on one build, below), and `P_cap,s`'s session is not made again for the stamps. The measuring binary's SHA-256, read on the board by the operator before the session, was `aa5718827613484aefee1aa0d9f97e62b735f00e9e4c5d448d18509a463036c1`; no record holds it.
    - **M8's tables and the test suite in the order (§8 step 3):** they came last instead of second (the order of step 3, above).
  - **Readings of M9.md** where its text leaves a choice:
    - **Where the values of this entry live.** In `tools/m9_fixed.py`, a file of literals only (a test reads it as such): `P_cap,s`'s session and its exact median as text, the manifest's SHA-256, the heap, the descriptor, whether C runs twice, the SHA-256 of the two trials' `dump.sha256`, and the two outcomes "no model" and "no injection". §8 step 2 has the session tool take `n_30` "from the amendment of step 4"; this file is that. `n_30` is computed from the median in exact rational arithmetic, and the named session's records must give the same median, or no sweep starts. YOLOv8s's SHA-256 is in `src/core/report.h` alone.
    - **One build (§8 step 3, "with the build to be frozen").** Every record made on the board names one full commit, and at that commit `src/`, `tools/`, `tests/` and `CMakeLists.txt` equal the checkout's, with two exceptions: `tools/m9_fixed.py`, and the files that only the PC runs (the judge `tools/m9_checks.py`, `m9_report.py`, `m9_rules.py`, `m9_coco.py`, `m9_prep.py`, `m9_prep_check.py`, `m9_model_check.py`, `m9_image_tests.py`, `check_prereg_order.py`, `tools/eval/` and the Python tests). A change to a file of the second kind after the board's records does not redo them; the judge names each such file; the records made on the PC are then redone. A change to anything the board builds or runs redoes the board's records. The records made on the PC must come from a clean checkout.
    - **`P_cap,s` with two valid runs** would be their mean. `m9-check` has two parts, `default` and `arms`, since §8's order puts the model between them. `tools/m9_unchanged.sh` stops if anything under `src/preprocess/` differs from `freeze-m8`, which is stricter than "the amendment gives its diff".
    - **A `bench_main` run of kind `m9`** needs the model at `models/yolov8s_i8.rknn` (§1 names that path for both arms) and with the fixed SHA-256.
    - **`sshd.txt` and `session_done` (§4)** are written as in A19, by the same command, for every session of M9 that the tools run: the two parts of `m9-check`, `P_cap,s`'s session and the sweep `m9_s`.
    - **The injected frame (§1's steps on the board, §5).**
      - The tool does not fall back to another heap by itself: it takes `--heap` (`system-uncached-dma32` unless given, in the injection check and in a check pass; a pass of kind `m9` must be given it), and the operator moves down §5's order if RGA refuses one.
      - The buffer has the size of the decoder's object, 4,177,920 bytes ([spike.md](../docs/notes/spike.md)); the bytes after the chroma rows are 0. M9.md fixes the pitch, the chroma plane's offset and so the 8 rows between the planes, and nothing after them.
      - The frame given to the backends has the format `AV_PIX_FMT_DRM_PRIME`, no `hw_frames_ctx` and no buffer reference.
    - **The pass tool (§1, §4).**
      - On each frame the arms run in the order B, C, R. C has three slots: its first run's, its second run's (§5 (iii)) and the guard's spare one.
      - The MAE is the mean absolute difference over the band's 640 × 360 × 3 elements, compared unrounded with the limit; "above" is `>` and "at most" is `<=`, with the same limit in the guard's three comparisons. The tool writes MAEs with 17 significant digits.
      - A pass of kind `m9` must be given `--heap`, `--c-twice yes|no` and `--compare-dump`, and a manifest of 5,000 rows; a check pass is refused above 50 frames. `--guard-mae` is taken by a check pass only. The tool never deletes its inputs; `--keep-inputs` is accepted and changes nothing.
      - **The compared dump belongs to its trial:** `--compare-dump` is refused unless the dump's record is a valid check pass that equals this pass in model, manifest (the whole file and its rows), arms, C's number of runs, heap, descriptor, guard limit, the three backends and the SDK's version, unless its `dump.sha256` is the file its `pass.csv` records, and unless every dump file compared is the one `dump.sha256` lists. The trial is therefore a run with `--limit 50` on the whole manifest, not a run on a manifest of 50 rows.
      - **A pass is an attempt from `pass_started.csv` on,** which the tool writes, with the pass's header, just before the first image and after everything that can refuse it: its options, the model, the manifest, every frame's file being there, the backends, the trial. Before that there is no attempt. A record directory holds one pass: one that already has `pass_started.csv`, `pass.csv` or the `--out` file is refused.
      - A pass records VmHWM and VmRSS at its end and the hottest thermal zone every 100 images (§6 asks for both; §1 does not say how).
      - The fixed clocks are M4's: the file that `tools/set_perf_mode.sh` printed is copied into the record, not compared.
    - **The injection check (§8 step 3, §5).** Its 10 frames are every 30th decoded frame of video ① from the first. C runs twice on every decoded frame, so that §5's (i) and (ii) can be judged from the one record; (i) and (ii) are judged over the 10 frames as a whole, as (ii)'s means are. A failure leaves a record with the heap and the descriptor (`inject.csv` is written before the first `prepare`).
    - **The check of the frames (§8 step 3).** (b)'s loop derives its integers from §1 step 4's decimals at run time; the manifest is compared with the annotations' list of images (ids, names, sizes), which reads no label; a frame whose `w'` or `h'` would be 0 is refused (val2017 has none).
    - **The model's check (§8 step 3).** The 21 inputs are numbered 1 to 21, `bus.jpg` first; the FP32 side uses the zoo's `post_process` at 0.25. In its RGB-input mode the tool refuses any model but the fixed one.
    - **"The whole test suite passes" (§8 step 3)** means that the suite on the PC exits 0 and that the tests which need the evaluation image ran in it with none of M9's skipped; that run is a record, `<UTC>_m9_image_tests`. The judge fails the item unless it ran the suite itself.
    - **M9-H1's verdicts (§2, §5).** *Indeterminate (saturated)* takes precedence over the indeterminate of fewer than 3 runs, also when an arm has no run; the report names the rule that gave each verdict that is neither adopted nor rejected. *Mixed* compares the signs of the means of the runs that count; a measure with no value shows no opposite sign. That there is no model (§5) is said by this entry alone, through `M9_NO_MODEL`, and the tools do not find it out themselves; it is not set.
    - **Passes and their count (§4).**
      - "Invalid ×2 is missing" goes by the records' order: the first valid attempt is the pass; two invalid attempts before a valid one make it missing; later attempts do not count either way. An attempt without `pass.csv` (the tool died or the board reset) is invalid.
      - The tools cannot tell an invalid pass caused by a defect from one that failed; an amendment names the former (`M9_PASS_SUPERSEDED`), and such a pass is listed apart.
      - **Not the registered pass.** A pass whose header does not show the values fixed here (the model's SHA-256, the manifest, the heap, the descriptor, C's number of runs, the compared dump) or whose code is not the frozen code gives no verdict and is not counted as invalid: §5's "a frame or file whose SHA-256 differs from the values fixed", extended to those values. The model of a pass is the one in its record's name; a pass with another model under that name is such a pass too, although §4 lists a wrong model SHA-256 under invalid: the tool refuses any model but the two, so only a record under the wrong name can show it.
    - **Order overall (§4),** as the order check has it: a pass starts after the last record and the last run's end of every `m9_s` session; a YOLOv8s pass starts after the end of every YOLOv8n attempt (for one without `pass.csv`, its start). A rerun of `m9_s` after the passes (§9) would be flagged by this check; the amendment that orders such a rerun says how it is read.
    - **M9-H2's values (§2).** `D` and the other differences are computed exactly from the two unrounded APs and written as the nearest double. The H2 rule lives in one place (`tools/m9_rules.py`), which the evaluation and the report both call.
    - **The audit trigger (§5)** uses `AP_B` and `D` of C's first run with M4 §2.3's rule, with strict `<` and `>` on the records' decimals; it is reported as triggered by results.
    - **The bootstrap (§3).** The tool first checks that accumulating the images in their own order gives `COCOeval`'s AP exactly. If it does not, that is a defect of the tool (exit 2, no record), not "cannot be computed", which is the tool failing on memory or an error.
    - **Evaluation is gated (§8 step 3).** `tools/eval/pc_run.py` refuses kind `m9` until `freeze-m9` has its row in `docs/notes/env.md`, and then unless the checkout's registered paths equal the frozen code's and the values of this entry are set; a detections file without its model's SHA-256 is refused in every kind.
    - **Record names.** `results/check/<UTC>_m9_{unchanged, check_default, model_rgb, check_arms, frames, frames_check, decode, inject, trial_<model>, trial2_<model>, guard_yolov8n, image_tests, checks}`, `results/calibration/<UTC>_p_cap_s`, `results/m9/<UTC>_m9_{s, pass_<model>, eval_<model>, bootstrap_<model>}`.
    - **The judge has no outcome "no injection".** §5 makes a refusal of every heap an outcome (`M9_NO_INJECTION`); the judge's injection item would have failed there. The path was not needed: the injection passed on the first heap.
    - **A threshold met exactly** counts as met, as in A17 to A19.
  - **Two checks added in stage 2 that §8 step 3 does not list,** before any pass of M9.
    - **The guard's exercise** runs the YOLOv8n trial with a limit of 0 (`--guard-mae 0`), so that §4's guard, which C's MAE of about 2.4 would otherwise never reach before a pass, runs on the board for every image. It shows that the guard's path runs and what it records; it cannot show that a stale read would be caught, and it decides nothing about a pass.
    - **The second trial** repeats each trial against its own dump (`--compare-dump`). It shows that the tool accepts its trial and compares 50 images per arm; its count of differing images is §1's determinism count before the freeze, reported with no pass or fail.
  - **Fixed for a rerun (§5, §9):** as A19, with `M9_SUPERSEDED` for sessions of `m9_s` and `M9_PASS_SUPERSEDED` for passes, both empty, and `M9_CODE_TAG` (`freeze-m9`).
  - **Every run of the accuracy tool with a model before the freeze (§8 step 3).** Each used the manifest's first 50 frames, 10 or 2 frames of video ① (the injection check), or the model check's 21 images, and no other frame of M9. No detection of any of them was converted to COCO or compared with a label; the detections of the pass runs are kept unevaluated in their records. The tries were made on the board in directories outside the repository's records; the last seven rows are the records of step 3. Tries 3 and 11, a decode-only run and the unchanged arms' script, ran no model in the accuracy tool and are not in the table.

    | Run | Start (UTC) | Build of commit | Mode | Model | Input | Outcome |
    |---|---|---|---|---|---|---|
    | try 1 | 12-02 07:02:26Z | `d727daa` | injection | YOLOv8n | 10 frames of video ① | complete; B and C equal in 10 of 10 |
    | try 2 | 12-02 07:45:08Z | `d727daa` | injection | YOLOv8s | 2 frames of video ① | complete (the runtime loads the model) |
    | try 4 | 12-02 09:06:01Z | `c87c2b1` | injection | YOLOv8n | 10 frames of video ① | complete |
    | try 5 | 12-02 09:06:05Z | `c87c2b1` | pass | YOLOv8n | first 50 frames | valid |
    | try 6 | 12-02 09:06:20Z | `c87c2b1` | pass against try 5's dump | YOLOv8n | first 50 frames | valid; 0 images differ |
    | try 7 | 12-02 09:06:32Z | `c87c2b1` | pass with a guard limit of 0 | YOLOv8n | first 50 frames | valid |
    | try 8 | 12-02 09:06:45Z | `c87c2b1` | pass | YOLOv8s | first 50 frames | valid |
    | try 9 | 12-02 09:07:02Z | `c87c2b1` | pass against try 8's dump | YOLOv8s | first 50 frames | valid; 0 images differ |
    | try 10 | 12-02 09:08:47Z | `c87c2b1` | RGB input | YOLOv8s | the model check's 21 images | valid |
    | try 12 | 12-02 09:59:42Z | the code's | pass | YOLOv8n | first 50 frames | valid |
    | try 13 | 12-02 09:59:56Z | the code's | pass against try 12's dump | YOLOv8n | first 50 frames | valid; 0 images differ |
    | try 14 | 12-02 10:00:09Z | the code's | pass with a guard limit of 0 | YOLOv8n | first 50 frames | valid |
    | try 15 | 12-02 10:00:22Z | the code's | pass | YOLOv8s | first 50 frames | valid |
    | try 16 | 12-02 10:00:39Z | the code's | pass against try 15's dump | YOLOv8s | first 50 frames | valid; 0 images differ |
    | try n5 | 12-02 10:00:57Z | the code's | pass against try 12's dump | YOLOv8n | first 50 frames | valid; 0 images differ. Meant as a refusal: the changed copy's dump was a link to try 12's |
    | `20261203T003308Z_m9_model_rgb` | 12-03 00:33:09Z | the code's | RGB input | YOLOv8s | the model check's 21 images | valid |
    | `20261203T024356Z_m9_inject` | 12-03 02:43:56Z | the code's | injection | YOLOv8n | 10 frames of video ① | complete |
    | `20261203T024400Z_m9_trial_yolov8n` | 12-03 02:44:00Z | the code's | pass | YOLOv8n | first 50 frames | valid |
    | `20261203T024413Z_m9_trial_yolov8s` | 12-03 02:44:14Z | the code's | pass | YOLOv8s | first 50 frames | valid |
    | `20261203T024428Z_m9_guard_yolov8n` | 12-03 02:44:28Z | the code's | pass with a guard limit of 0 | YOLOv8n | first 50 frames | valid |
    | `20261203T024440Z_m9_trial2_yolov8n` | 12-03 02:44:43Z | the code's | pass against the trial's dump | YOLOv8n | first 50 frames | valid; 0 images differ |
    | `20261203T024455Z_m9_trial2_yolov8s` | 12-03 02:44:58Z | the code's | pass against the trial's dump | YOLOv8s | first 50 frames | valid; 0 images differ |

    - **The dumps are the same throughout.** For each model, the SHA-256 of `dump.sha256` is the same in every pass above, with the builds of both commits that ran passes, `c87c2b1` and the code's; the development passes used a manifest of 50 rows and the registered ones the manifest of 5,000 rows with `--limit 50` (the reading above). Try 10's dump has the SHA-256 of the registered model check's.
    - **Refused before the first image,** each with exit code 2 and no record, with the build of the code's commit on 2026-12-02 between 10:00:53Z and 10:01:35Z, to see the pass tool's refusals on the board: a record directory that already held a started pass; a frame's PNG missing; run kind `m9` with the manifest of 50 rows; and `--compare-dump` given the guard exercise's dump, the other model's trial, a trial whose `dump.sha256` was changed and a trial with one dump file changed. The tool sets up its NPU contexts with the model before it checks the dump given to `--compare-dump`, so the model was loaded in the four refusals of that kind.
    - **The development frames** were the first 50 images of the manifest's order, made with `tools/m9_prep.py`'s own functions by a script of the operator's in the evaluation image.
    - **The injection record's 10 PNGs** (frames of video ①, 14 MB) are not in the repository; their SHA-256 are in the record's `inject_frames.csv`, with the frames' numbers in the video.
  - **Events between the checks, and the operator's connections.**
    - **The wrapper of the frames' preparation was stopped before the tool ended.** `tools/eval/pc_run.py` started `tools/m9_prep.py` in its container at 00:48:55Z. At 02:06:44Z the operator's harness stopped the wrapper and its shell, because the PC was short of memory. The container was not stopped, and the tool wrote its result at 02:36:43Z and ended with exit code 0. So the record has an empty `m9_prep.log` and no `exit.txt`, which the wrapper writes; its `pc.json`, written at the start, and `m9_frames.csv` and `manifest.tsv`, which the tool writes itself, are whole. The tool's output and exit code were read from Docker instead, with `docker logs -f` and `docker wait` started at 02:08:51Z; the tool had printed nothing before. That output equals the record's `m9_frames.csv` ([M9_checks_frames_docker.txt](../docs/report/M9_checks_frames_docker.txt)). The judge reads this record's `m9_frames.csv` and `manifest.tsv`, not `exit.txt`. The run was not made again: the check of the frames and the board's decoding of all 5,000 PNGs against the manifest came after it and do not depend on the wrapper.
    - **The frames were copied to the board in parts:** 4,500 of them, the directories that were complete, from 02:16Z to 02:20Z while the tool was still writing the last directory, and the rest with the manifest after its end. The decoding on the board compared every PNG with the manifest afterwards.
    - **The model's comparison on the PC was run twice.** The first run, at 00:36Z, was given the board's record under another directory name, so its result named the record `record`, which the judge refuses. The second, at 02:50Z, was given the record under its own name; the two results differ in that one line. The second is the record's `m9_model_check.json`.
    - **A look at the judge's rows before `P_cap,s`'s session.** At about 02:48Z the operator read what the judge made of the records until then, with a script of the operator's own that calls the judge's function and writes nothing; it showed that item failing and, apart from the test suite, which that look did not run, no other failure. The judge itself gives no judgment without `P_cap,s`'s session. It was then run twice after that session: once before `tools/m9_fixed.py` was filled (from about 07:56Z to 08:01Z; no record of that run is kept), with every item passing and the seven values listed as not set, and once after, which is the record above.
    - **No connection to the board during a session.** The three sessions' `sshd.txt` have no entry. The launching connections closed before the idle periods began: at 00:08:02Z for the default run's session (idle from 00:08:12Z), at 00:34:56Z for the session of the arms with YOLOv8s (idle from 00:35:06Z), and at 07:20:21Z for `P_cap,s`'s session, whose launcher starts the session's script 15 s after it returns (idle from 07:20:39Z), since that script reaches its idle period within seconds (A19). The connection lines of the board's and the stream PC's SSH journals from 00:00Z to 08:00Z of that day are in [M9_checks_ssh_journals.txt](../docs/report/M9_checks_ssh_journals.txt).
    - **The reads on the stream PC,** by the operator's script ([M9_checks_pc_reads.txt](../docs/report/M9_checks_pc_reads.txt)), each a read of `session_done` and of the last line of the server's log. The default run's session (00:08:12Z to 00:18:52Z): 00:18:48Z, during it, and 00:28:49Z. The session of the arms with YOLOv8s (00:35:06Z to 00:47:20Z): 00:48:10Z, after its end, and none during it. `P_cap,s`'s session (07:20:39Z to 07:50:54Z): 07:34:31Z and 07:44:32Z during it, and 07:54:34Z. No two reads are less than 10 minutes apart during a session. The times are those of the operator's PC; the stream PC's journal has each within a second.
    - **The ambient temperature** was reported by the operator twice: 26 °C at about 00:07Z, before the default run's session, which the session of the arms with YOLOv8s repeats without a new reading, and 28 °C at about 07:20Z, just before `P_cap,s`'s session. The board stood idle from 02:52Z until then, waiting for that report.
    - **Tries during development,** with builds of the commits `d727daa`, `c87c2b1` and the code's commit, in a worktree beside the repository on the board: the runs of the table above and the refusals; a decode-only run of the 50 development frames; `tools/m9_unchanged.sh` once; `build/test_core` after each build (0 failures). On the PC: the check of the frames on the 50 development frames ((a) 50 of 50, (b) 50 of 50, the fill 50 of 50), the model's comparison on the same 21 images, and the tests.
    - **Reviews before the build** (the author's statement; no record of them is kept in the repository). Two rounds, each by reviewers separate from the code's author, one for the C++ and one for the Python. The first round's findings were applied in the commits `e7734e0` (the C++) and `16f894a` (the Python), with `4ea52c3` for what the latter needed from the pass tool. The second round found 4 major points (a record directory used again by a second pass; a pass's code not compared with the frozen code; the PC records' `code_status`; "one build" against "`P_cap,s` is measured once") and 11 minor ones, applied in `fc12446` and the code's commit but for three that are readings above: the pass tool's refusals were tried on the board instead of in a unit test, the injection is judged over the 10 frames as a whole, and a rerun of `m9_s` after the passes is left to its amendment. A verification of the second round's fixes found no blocker and 5 minor points, left as they are: a test that does not tell the exact formula of `D` from a rounded one (they agree on 200,000 random pairs); only the record's parent directory is synced to disk; one redundant line; the report tool needs git; the NPU contexts are set up before the trial's dump is checked.
  - **Library versions, clocks and cooling:** as A7, A9, A10 and A15. Every key M3 §4 pins equals `docs/notes/inventory_m1.txt`; the same 22 other lines differ as in A17 to A19.
- Reason: M9 §8 step 4. The checks of step 3 were made before `freeze-m9`, and the readings and the two departures are stated before any run of the sweep or the passes.
- Affected data: none. No run of the sweep or of a pass has been made, and no detection of an M9 frame has been evaluated. The check and calibration records are listed above.
- Release: `amend-A20`. `freeze-m9` tags the same commit, the merge of the pull request that adds this entry; its `created_at` is the reference time for M9's runs.

## A21 — 2026-12-16 — M9: a new stream server, and the first session of `m9_s`
- Change: M9's sweep takes its streams from a new stream server, a virtual machine on the operator's PC, in place of the stream PC of [env.md](../docs/notes/env.md), which the project no longer has. The new server gives the board what the old one gave: the same address, user and key, and the same mediamtx, ffmpeg, configuration, script and videos by their SHA-256. No registered file changes: `src/`, `tools/`, `tests/` and `CMakeLists.txt` stay `freeze-m9`'s, and so do §2's statements and thresholds, the model, the points, `P_cap,s`, `n_30` and the frames. This entry says what happened, what the new server is, where it departs from M9.md's letter, and what the checks with it showed, before any run of `m9_s`. M9.md itself is not edited.
  - **What happened.** Where no record is named, what is said here of the two machines comes from the operator's notes of what was read on them then, and from the board's journal ([M9_server_ssh_journals.txt](../docs/report/M9_server_ssh_journals.txt)).
    - **The first session of `m9_s` stopped without a run** ([20261207T082541Z_m9_s](../results/m9/20261207T082541Z_m9_s)). It started on 2026-12-07 at 08:25:41Z, with an ambient temperature of 26 °C reported at about 08:25Z, and stopped at 08:26:31Z at the start of the stream server, its step after the inventory check, before its idle period: the board could not reach the stream PC (`ssh: connect to host 10.88.0.1 port 22: Connection timed out`). Its `runs.tsv` and `started.tsv` hold only their header lines, it has no idle baseline and no `result.csv`, and its `sshd.txt` has no entry. It could not write `session_done` either (08:27:17Z). Its `env.txt` says `ntp_synchronized: yes`: the kernel's flag was still set about 80 minutes after the link went down.
    - **The cause, as far as the board shows it:** the wired link was down before the launch. The board's kernel logged `r8125: eth1: link down` at 07:05:46Z, and `systemd-timesyncd` timed out on 10.88.0.1 from 07:07:11Z. The operator's look at the stream PC before the launch, at 08:25:23Z, went over the LAN and was answered; the board's own path to it was not checked. The operator's launcher, a script of the operator's that is not in the repository, now refuses to start a session unless `eth1` has a carrier, 10.88.0.1 answers on port 22 from the board, and timesyncd's last synchronization is less than 5 minutes old; the kernel's flag alone would not have shown the loss.
    - **The stream PC** answered the operator's look at 08:25:23Z of that day, and gave nothing back to the script's read at 08:39:33Z or to any read after it. On 2026-12-09 it answered again. It had booted at 2026-12-08T06:25:20Z with its clock fallen back to 2025-12-03, which chrony then stepped, and its journal held that one boot: the signs of a machine that had been without any power. Its wired port and the board's `eth1` both had no carrier. On 2026-12-15 the project's owner reported that the PC is no longer available to the project, for good. Nothing was connected to it after that report.
    - **Its SSH journal for 2026-12-07 does not exist.** Its journal was kept in memory only, and the PC had booted again before the journal was read. So the stream PC's journal for the first session's span, which §4 asks for, cannot be saved; the board's is ([M9_server_ssh_journals.txt](../docs/report/M9_server_ssh_journals.txt)).
    - **The operator's reads of that session** ([M9_server_pc_reads.txt](../docs/report/M9_server_pc_reads.txt)): the operator's script made its ten, one every 10 minutes from 08:39:33Z to 10:10:51Z, over the LAN, and nothing came back from any. The script kept no error text; its reads lie 608 to 609 s apart for a wait of 600 s, which fits a connection that timed out each time. At 09:01:11Z the operator's harness reported that it had stopped the script, the operator's PC being short of memory; the script's log shows that it ran on to its tenth read all the same. One more read, at 2026-12-08T00:26:51Z, timed out. The operator then connected to the board, 16 hours after the session's start (§4: not before 2 hours when the stream PC cannot be read), and found the session stopped.
    - **The board from 2026-12-07 to 2026-12-15** ran nothing of the benchmark. Its clock had no source from 07:05Z on 12-07: 10.88.0.1 is its only server, and timesyncd logged a timeout on it about every 75 s until 2026-12-15T07:04:53Z. On 2026-12-15 two logins that the operator made one after the other stand at 03:46:00Z in the new server's journal and at 03:46:03Z in the board's, so the board's clock was then within a few seconds of the server's.
    - **The board restarted on 2026-12-15,** at the time the operator's notes give for the move of the cable to the new server's host (before 07:07Z). Its journal ends at 07:04:53Z with no line of a shutdown, as after a loss of power or a reset, and the next boot begins at 07:07:00Z (the board's `uptime -s`, with the clock as it was set afterwards); its boot before that was the one of 2026-11-30. The cause was not recorded. Its clock came back from the time stamp timesyncd keeps on disk, about 104 s behind (a look at 07:09:28Z of the operator's PC found it at 07:07:44Z), and was set right at its first synchronization to the new server, at 07:10:05Z.
    - **After the restart,** read on 2026-12-16 after the check sessions below: the repository at `e55caa4` with no change to a tracked file; the 101 objects and 5 binaries of its build with the SHA-256 the operator listed when it was built on 2026-12-03 ([M9_build_e55caa4_sha256.txt](../docs/report/M9_build_e55caa4_sha256.txt), with the command of the comparison; its outcome is the operator's note); `build/test_core` with 0 failures; the 5,000 PNGs in place (§4) and their manifest with A20's SHA-256 (a pass compares every frame's bytes with it); both models with their fixed SHA-256. The check sessions below ran in this boot (their `env.txt`: `boot_time_utc: 2026-12-15T07:07:00Z`), and so will `m9_s` unless the board restarts again; `P_cap,s` was measured in the boot of 2026-11-30.
  - **The new stream server** is the virtual machine `rkzc-stream` on the operator's PC, built on 2026-12-15 from 03:34Z to 03:46Z and linked to the board from 07:09Z. What follows is from the operator's notes of its build ([M9_server_build.txt](../docs/report/M9_server_build.txt)), but for what the sessions' `server.txt` record.
    - **The host:** HP ProBook 470 G3, Intel Core i7-6500U (2 cores, 4 threads), 16 GB RAM, Windows 11 Pro 10.0.26100 with Hyper-V. On AC power, with standby and hibernation off and no action on closing the lid. It is the PC the operator works on: the conversion, the frames and the evaluation of M9 were made on it, and the operator's harness runs on it.
    - **The virtual machine:** generation 2, 2 virtual processors, 2,048 MB of memory (static), a 10 GB disk, no checkpoints. Hyper-V's time synchronization service is off for it, so chrony alone sets its clock.
    - **The guest:** Rocky Linux 9.9, kernel 5.14.0-741.22.1.el9_9, from the image `Rocky-9-GenericCloud-Base-9.9-20261112.0.x86_64.qcow2` (SHA-256 `4f88f4209de50813d8054ab97309e7169a580206a0c4ea04f375d36c4846d50e`, as its mirror's checksum file gives it), with no package updated. Installed from its repositories: git 2.52.1, firewalld 1.3.4 and xz. In the image already: chrony 4.8, OpenSSH 9.9p1, polkit 0.117.
    - **The link:** the cable from the board's `eth1` goes to the host's Ethernet port (Realtek PCIe GbE), 1000 Mb/s full duplex at both ends, as before. That port belongs to a Hyper-V external switch that the host's own system has no adapter on; the virtual machine's second interface is the only other thing on it, with the address 10.88.0.1/24 and no gateway. The host reaches its own network over Wi-Fi.
    - **The operator's access** to the virtual machine is its first interface, on Hyper-V's internal switch with NAT ("Default Switch"), which also gives it the Internet for chrony. Nothing of it passes the board's link.
  - **What is the same as on the stream PC.**
    - **What the session tool checks before it starts the server** (`tools/stream_session.py`, unchanged): mediamtx v1.21.2 with SHA-256 `0ffb7f18210d08ee38cb16668c4f3a2c96622e69d401119c0026d078a2b89523`, from `stream-server/fetch_mediamtx.sh`, and, in the user's `~/.local/bin`, ffmpeg 7.0.2, the static build from johnvansickle.com, with SHA-256 `e7e7fb30477f717e6f55f9180a70386c62677ef8a4d4d1a5d948f4098aa3eb99` (its archive: `abda8d77ce8309141f83ab8edf0596834087c52467f6badf376a6a2a4c87cf67`).
    - **The repository** at `~/rk3588s-zero-copy`, at commit `7a438ae3c3fb89823ec5e952472348d36fac5615` with no local change, which is what the stream PC had in every record of M9's checks; `mediamtx.yml` (`f719931d…`) and `publish.sh` (`1f7d0851…`) have the SHA-256 those records give.
    - **The four videos and their manifest** in `~/media/bench`, copied from the board's copy; each video has the SHA-256 the manifest gives, and the manifest has the SHA-256 A15 gives (`fcd33374…`).
    - **The address, the user and the key:** `eunkyo@10.88.0.1`, with the board's key `bench_stream`. The firewall (firewalld, zone `public`) has the stream PC's two rules, TCP 8554 from 10.88.0.2 only and NTP from 10.88.0.2 only, beside the zone's services as they come (ssh, dhcpv6-client, cockpit; nothing listens for cockpit). chrony serves 10.88.0.2 (`allow 10.88.0.2/32`); the board's `timesyncd` settings are untouched (`NTP=10.88.0.1`, `PollIntervalMaxSec=64`).
    - **RTSP over TCP** on a direct cable at 1000 Mb/s (PROTOCOL §3), and the server's log in UTC.
  - **What differs.**
    - **The machine.** The stream PC was a laptop of its own with Rocky Linux 9.7 (kernel 5.14.0-611.13.1.el9_7) on an Intel Core i7-4712MQ (8 threads) with 3.5 GB of RAM. The new server has 2 virtual processors of a host with 2 cores, shared with the host's own software; the guest's release and kernel are newer.
    - **A virtual switch lies between the cable and the server,** and the round trip is longer. A ping from the server to the board took 0.6 ms at least, 1.3 ms on average and 8.5 ms at most over 20 packets; env.md gives 0.2 ms for the stream PC. The round trip of the session tool's clock exchange was 2.2 and 3.1 ms at the start of the two check sessions below, against 0.8 ms in A20's; made by hand 20 times on 2026-12-15, it took 3.6 to 7.2 ms (median 4.1 ms). The clock offsets those sessions recorded, the server's clock minus the board's, were +0.5 to +1.2 ms, against −0.3 to +0.2 ms in A20's: inside the tool's bounds.
    - **The host is the operator's PC.** During a session the operator's script reads the server from it once every 10 minutes at most, as §4 has it. During the session of `m9_s` the operator's harness does nothing else on the PC, and the PC's user leaves it alone; that is the operator's statement, and nothing records the host's load. The host's other software (a browser, a chat client, the system's own services) keeps running. The host's free memory was about 5.3 GB before the virtual machine started and 1.7 to 1.9 GB just before the check sessions below, after the virtual machine's 2,048 MB and the host's other software; it was on this PC that the operator's harness reported a script stopped for lack of memory on 2026-12-07. Docker Desktop, which the conversion and the evaluation use, is stopped while the virtual machine runs. What the server delivered is in each run's record as before: the server's log (rule 4 of PROTOCOL §9.3), the decoder's drops (rule 3), the channels' decoded rates, the drop rate and the arrival phases.
    - **The server's time source:** chrony with `pool 2.rocky.pool.ntp.org` over the host's NAT; the stream PC's used public servers in Korea. Both at stratum 2 when read.
    - **One rule added for the server's start.** The session tool starts the server under `systemd-inhibit --what=sleep:idle:handle-lid-switch` over SSH. In the new guest that is refused to a user without a local session ("Failed to inhibit: Access denied"), so `/etc/polkit-1/rules.d/49-rkzc-inhibit.rules` lets the user `eunkyo` take logind's inhibitors. Nothing else was added to make the tool's commands work.
    - **The server's host keys are new,** so the board's `/home/pi/.ssh/known_hosts`, which the session tool gives to `ssh`, was replaced on 2026-12-15 at 03:46Z by the new server's three keys (ED25519 `SHA256:H/xv9j3V5iTVdaBzgosLS3F7sYlzutnrz3CKLeuSF+M`, RSA `SHA256:WkscH8SRc+F5eeecRWUXrgoYXKpHXKd9RJ9BmzAFOi0`, ECDSA `SHA256:QfR4pVncSewXaGACnlxbFRWEzgPSAJj9od042WaJyoI`). The old file is kept beside it as `known_hosts.stream-pc-20261215`. Nothing else on the board changed, and nothing was installed on it.
    - **The server's journal is kept on disk** (the stream PC's was not), so its SSH journal survives a restart.
  - **Departures from M9.md's letter, and readings.**
    - **"Nothing is installed on the board or on the stream PC" (§1).** Nothing is installed on the board. A stream server was built, which this entry describes whole; it could not be had otherwise. This is a departure.
    - **"A separate PC runs the RTSP server" (PROTOCOL §3)** is read as: a machine other than the board, so that serving does not load the board. The virtual machine is that. It is not a PC of its own any more: it shares the operator's PC, as said above.
    - **"Over the LAN" (§4, the reads of `session_done`):** the reads now go over the host's internal switch to the virtual machine, not over the LAN. They are the same reads otherwise: the file and a `tail -n 1` of the server's log, at most once every 10 minutes, each read's time noted. They do not pass the board's link.
    - **"The stream PC's SSH journals" (§4)** are the virtual machine's from now on. For the first session there is none (above).
    - **`m9-check` after `freeze-m9`.** §8 step 3 has its runs before the freeze. They are made again here, after it, as a functional check of the new server and nothing else: run kind `check`, windows of 10 s, no `freeze-m9` commit passed, no result of M9. Their records are named `<UTC>_m9_server_default` and `<UTC>_m9_server_arms`, so that the judge of step 3 (`tools/m9_checks.py`), which takes the latest record of each of its names, still reads the records A20 lists.
    - **`m9_s` is "one session" (§4).** The first session ran nothing, so the next one makes all 12 runs: the session tool reads the earlier session's `runs.tsv` and `started.tsv`, which hold no attempt, so no repetition is complete or to be redone, and every run starts at its first attempt. The first session is not superseded in §9's sense (no change to a registered path, no run), and `M9_SUPERSEDED` stays empty; its record is kept and reported with the others.
    - **`L` (PROTOCOL §6.1, A9) and `L_A55` (A19)** include the stream server and the network, and were measured with the stream PC. They are not measured again: M9 runs at 8 and at 2 channels (§1), which no limit decides.
    - **Nothing is tuned to the new server.** The validity rules, the clock bounds (5 ms behind, 100 ms ahead), the check of the binaries and the handling of invalid runs are the frozen tool's. If the new server does not deliver a run's streams, that run is invalid or stops its session by those rules, and is reported as such. After this entry's Release the server above is not changed before the last run of `m9_s`, except by another amendment.
  - **What it means for the results.**
    - **M9-H1** compares B and C at one point within one session, both from the same server in alternating order (§4). The server is common to both arms, as it was registered; which server it is does not enter the comparison's design. It can enter its values: a server that delivers frames with other timing changes what both arms see.
    - **Latency, the stages and the arrival phases** (§3) depend on the server's timing and on the two clocks. They are reported as measured with the new server, with each session's clock offset and round trip from its `server.txt`.
    - **The tables across sessions (§6),** B and C with YOLOv8n from M1, M6 and M7 beside M9's, now compare sessions with different stream servers too. The report says so where it shows them.
    - **`P_cap,s` and `n_30`** do not involve the stream server (`calib_npu` reads no stream), and stay A20's.
    - **`m9_acc`** does not involve it either (§4): the passes read frames from the board's disk.
  - **The checks with the new server,** on 2026-12-16: `m9-check`'s two parts, each a session as §4 has them (10 minutes idle, the cooldown gate, the environment before every run, the inventory check), with the build of `e55caa4` that stands on the board since 2026-12-03, whose binaries carry A20's number. The ambient temperature was 25 °C, reported at about 03:56Z, before the first; the second repeats it without a new reading. In both, the inventory differs from `docs/notes/inventory_m1.txt` in the 22 lines of A17 to A20 and in no key M3 §4 pins.
    - **The default path** ([20261216T035725Z_m9_server_default](../results/check/20261216T035725Z_m9_server_default)): C at 2 channels with YOLOv8n and every option at its default, valid at its first attempt. The judge's item for this run (the threads, affinities and queues of M1's `32_main_C_2ch_r1`) passes when a script of the operator's applies the judge's own functions to this record; the judge itself was not run again.
    - **The arms with YOLOv8s** ([20261216T041058Z_m9_server_arms](../results/check/20261216T041058Z_m9_server_arms)): one run of B and one of C at 8 channels, each valid at its first attempt by rules 1, 2 and 4, with the model's SHA-256 in its header. The judge's item passes in the same way.
    - **What the server delivered,** beside the same runs of A20's checks with the stream PC ([20261203T000801Z_m9_check_default](../results/check/20261203T000801Z_m9_check_default), [20261203T003455Z_m9_check_arms](../results/check/20261203T003455Z_m9_check_arms), made with the build of `8dd66e7` in the board's boot of 2026-11-30). So the server is not the only difference between the columns: the new runs are of the build of `e55caa4`, which differs from that one in the compiled stamps and in `tools/m9_fixed.py` (A20's values, which no binary holds), and of the boot of 2026-12-15. Each is one run with a window of 10 s, and none is a result of M9.

      | | C, 2 ch, YOLOv8n | | B, 8 ch, YOLOv8s | | C, 8 ch, YOLOv8s | |
      |---|---|---|---|---|---|---|
      | Stream server | stream PC | new | stream PC | new | stream PC | new |
      | Decoded rate, lowest and highest channel (fps) | 30.000, 30.000 | 30.000, 30.000 | 30.000, 30.000 | 30.000, 30.000 | 30.000, 30.000 | 30.000, 30.000 |
      | Decoder drops | 0 | 0 | 0 | 0 | 0 | 0 |
      | Frames sampled and processed in the window | 100, 100 | 100, 100 | 400, 400 | 400, 400 | 400, 400 | 400, 400 |
      | Drop rate | 0.00000 | 0.00000 | 0.00000 | 0.00000 | 0.00000 | 0.00000 |
      | Clock offset at the run, server minus board (ms) | 0.2 | 1.0 | −0.2 | 0.5 | −0.3 | 0.7 |
      | Arrival phases, spread (ms) | 0.5 | 11.1 | 7.1 | 73.1 | 7.1 | 76.3 |
      | Arrival phases, drift (ms) | 0.1 | 0.3 | 0.1 | 0.9 | 0.1 | 1.2 |
      | Latency p50 (ms) | 19.029 | 16.803 | 62.732 | 42.052 | 59.108 | 38.149 |
      | Latency p99 (ms) | 19.429 | 18.692 | 91.038 | 59.819 | 87.631 | 60.280 |
      | Process CPU in the window (s) | 0.340 | 0.330 | 3.920 | 3.840 | 2.000 | 1.880 |

      The arrival phases are computed by the report tool's own function (`tools/m9_report.py`), called by a script of the operator's. The server's log has no error and no warning line in any of the four sessions, and the same number of lines in the two sessions of the arms (214).
    - **The arrival phases are further apart with the new server.** With the stream PC the eight channels' frames arrived within 7.1 ms of one another in A20's two runs; the means per arm of M6's and M7's sweeps at 8 channels lie between 6.5 and 36.9 ms ([M6_tables.md](../docs/report/M6_tables.md), [M7_tables.md](../docs/report/M7_tables.md)). With the new server the spread is 73.1 and 76.3 ms of the 200 ms period, and the channel that stands apart is not the same in the two runs. Why was not looked for; the server starts each channel's publisher when the board connects (`runOnDemand` in `mediamtx.yml`), eight ffmpeg processes on 2 virtual processors here. The latency of these runs is lower than with the stream PC; whether the spread is why was not examined (M8 measured latency with arrivals set apart on purpose, and M2 saw lower latency there without measuring it as an effect). At 2 channels the spread moved too, from 0.5 to 11.1 ms. The runs of `m9_s` stay "unstaggered" (§1), which is the bench's own option, and these spreads are below M8's 133.3 ms for a stagger that is shown; the spread and the drift of every run are reported (§3). Nothing is done to move the phases, here or later.
  - **The build for the runs.** The runs of `m9_s` and the passes are made from a build of the merge commit of the pull request that adds this entry, or of a later commit of `main` with the same registered paths. That build is made on the board when this entry's Release exists; it compiles this entry's number into every binary, so every header names A21. Its objects are compared with those of the current build of `e55caa4`, and the report gives the comparison; A20's departure on the stamps applies as it did there.
  - **The operator's connections and reads.**
    - **No connection to the board during a session.** The `sshd.txt` of the first session of `m9_s` and of both check sessions has no entry. The launching connections closed 15 s before the session tool started: at 08:25:26Z on 2026-12-07 (the tool from 08:25:41Z); at 03:57:10Z on 2026-12-16 for the default path's session (the tool from 03:57:25Z, idle from 03:57:45Z, end 04:08:26Z); at 04:10:43Z for the arms' session (the tool from 04:10:58Z, idle from 04:11:13Z, end 04:23:28Z).
    - **The reads on the new server** ([M9_server_pc_reads.txt](../docs/report/M9_server_pc_reads.txt)): one for each check session, each after its end, at 04:10:17Z and at 04:24:11Z; none during a session.
    - **What the operator's harness did on the host during the check sessions:** in their idle periods it read files of the repository, of its own notes and of its own session log, read the host's Hyper-V settings, and ran the report tool once over the records; from about 04:04Z to 04:10Z and from about 04:15Z to 04:24Z it only waited for its script. The three runs lie in those two spans (04:07:46Z to 04:08:18Z, 04:21:14Z to 04:21:46Z, 04:22:47Z to 04:23:20Z).
    - **The journals** ([M9_server_ssh_journals.txt](../docs/report/M9_server_ssh_journals.txt)): the board's connection lines from 2026-12-07 to 2026-12-09 and for 2026-12-15 and 2026-12-16, and the new server's lines of the operator's logins since it was built. With them, the board's kernel and timesyncd lines on the link and the clock, and its list of boots. The board's times from its restart to 2026-12-15T07:10:05Z are about 104 s early (above); the line of 07:07:44 is the look the operator's PC timed at 07:09:28Z.
    - **Outside sessions** the operator connected to the board on 2026-12-07 (its state, at 03:19Z and at 08:24:37Z, before the launch), 2026-12-08 (the first session's record), 2026-12-09 (its state), 2026-12-15 (its state; its key, manifest and videos for the new server; `known_hosts`; the link, SSH and the clock) and 2026-12-16 (the launches and the records; then, from 04:41Z to 04:47Z, timesyncd's marker, the journal's lines on the link, the clock and the boots, and the build's hashes: these last connections came after the SSH journal above was read, at 04:24:53Z, and are not in it). The stream PC was last connected to on 2026-12-09, for its state.
    - **How the new server was built,** with what was read from the machines: [M9_server_build.txt](../docs/report/M9_server_build.txt).
- Reason: the stream PC is lost to the project, and `m9_s` cannot run without a stream server. The server is replaced before any run of `m9_s` exists, with the registered code and every registered value as they are, and its differences from the old one are stated before the first run.
- Affected data: none. No run of `m9_s` exists: the first session stopped before its idle period. No pass has been made, and no detection of an M9 frame has been evaluated. The check records with the new server are listed above; they are not results.
- Release: `amend-A21`.
