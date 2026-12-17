[한국어](README.ko.md)

# rk3588s-zero-copy

How much does a zero-copy video pipeline actually save on an RK3588S, and under which conditions? This repository answers that with a pre-registered experiment on a NanoPi R6C, and ships the path it measured as a package that installs on that board.

The project publishes:
- a report that gives each pre-registered hypothesis its verdicts, with the measurements behind them: [docs/report/M1.md](docs/report/M1.md);
- an exploratory report on the optional designs, which judges nothing: [docs/report/M1.1.md](docs/report/M1.1.md);
- M2's report, a faster post-processing for C with its own pre-registered hypotheses: [docs/report/M2.md](docs/report/M2.md);
- M4's report, an appendix on an NMS-free model (YOLOv10n), registered with no hypotheses: [docs/report/M4.md](docs/report/M4.md);
- M3's report, a one-command reproduction of H1's point on a reset board: [docs/report/M3.md](docs/report/M3.md);
- M5's report, the packaged path measured against B and C: [docs/report/M5.md](docs/report/M5.md);
- M6's report, where C's saving comes from: [docs/report/M6.md](docs/report/M6.md);
- M7's report, the four cells at the auxiliary condition, the decoder's threads and the kernel's side: [docs/report/M7.md](docs/report/M7.md);
- M8's report, capacity on the A55 cores and latency with staggered arrivals: [docs/report/M8.md](docs/report/M8.md);
- M9's report, a larger model (YOLOv8s) and the RGA path's accuracy against labels: [docs/report/M9.md](docs/report/M9.md);
- the package `rkzc`, a service and a library for the NanoPi R6C: [docs/install.md](docs/install.md);
- a multi-channel detection demo: [docs/notes/demo.md](docs/notes/demo.md);
- scripts that reproduce the results.

The experiment came first, and its code is here to make it reproducible: a result in which zero copy saves nothing would have been a valid answer. The package came after it and was measured by it once (M5: version 0.1.1, at one point).

## Use the zero-copy path

The path the experiment measured (variant C: hardware decoding, RGA, NPU, no CPU copy of the pixels) is also packaged for the NanoPi R6C as `rkzc`: a systemd service that reads RTSP cameras and writes detections as JSON lines, and a library with C++, C and Python interfaces.

```sh
wget https://github.com/eunkyo3/rk3588s-zero-copy/releases/download/rkzc-v0.1.2/rkzc_0.1.2-1_arm64.deb
sudo apt install ./rkzc_0.1.2-1_arm64.deb
sudo rkzc-fetch-model yolov8n                 # the model is not in the package
sudoedit /etc/rkzc/detect.toml                # your cameras' RTSP URLs
sudo systemctl enable --now rkzc-detect
nc -U /run/rkzc/detect.sock                   # one JSON object per frame; for members of the group video
```

- **Everything else** (what the install downloads, the check before starting, Python and C++ use, removal, licences): [docs/install.md](docs/install.md). What the library is and its limits: [lib/README.md](lib/README.md).
- **Tested on** one NanoPi R6C with FriendlyElec's Ubuntu 24.04 image. It promises none of this page's numbers on another board, camera or model.
- **Measured** at one point, 8 channels of 1080p at 5 inferences per second each ([M5](docs/report/M5.md)): on the A76 cores, which is how the package runs it from 0.1.2, the service used 58.6% less process CPU than the CPU path B and about as much as C. Left on all eight cores it used 39.8% more than C. M5 measured 0.1.1 with that line added as a drop-in; 0.1.2 itself was not measured.

## The comparison

Two pipelines share the same RTSP input, decoder (ffmpeg-rockchip `h264_rkmpp`, DRM PRIME frames), model (YOLOv8n INT8) and pipeline structure. Only the path from the decoded frame to the NPU input differs.

| Variant | Decoded frame → NPU input |
|---|---|
| **B** CPU copy | `mmap` the frame, preprocess with OpenCV, copy with `memcpy` into a bound NPU input buffer ([AMENDMENTS A3](prereg/AMENDMENTS.md)) |
| **C** zero copy | dma-buf fd → RGA → dma-heap buffer registered with `rknn_create_mem_from_fd` |
| A (reference) | software decoding + the B path, 1–2 channels only |
| none | decoding only, to find how many channels the decoder sustains |

## M1 results

134 runs on 2026-11-03, all valid, after `freeze-m1`. The full report is [docs/report/M1.md](docs/report/M1.md).

| Hypothesis | Spec-literal | Practical | Numbers |
|---|---|---|---|
| H1, process CPU at 8 channels, 5 fps each | adopted | adopted | B 43.3 s, C 18.6 s per 120 s: 57.1% less |
| H2, p99 latency at 5 channels, 30 fps each | rejected | rejected | B 24.5 ms, C 25.9 ms |
| H3, most channels at 5 fps each | adopted | indeterminate (ceiling reached) | B 32, C 32, the cap |

- **CPU:** C about halves the process CPU at every channel count, by 50 to 58% at 5 fps and 72 to 73% at 30 fps.
- **Latency:** C's median latency is lower up to 16 channels. Its p99 is not lower once the NPU is busy: at 5 channels × 30 fps, and at 32 channels.
- **Channels:** both variants sustained every count up to the cap of 32 channels, within the four A76 cores.
- **Conditions:** these hold with the pipeline on the A76 cores and CPU-cached decoder buffers. Every C result carries A6's label: the NPU runtime still makes small copies of its own.

![CPU, main condition](docs/report/figures/cpu_main.svg)

- **4K, exploratory (M1.1):** 24 runs on 2026-11-04 at 1, 2, 4 and 8 channels, all valid. C again used 59 to 60% less process CPU, and its p99 was lower at every count. Equivalence under A5 is not claimed at 4K (tensor MAE against B: C 4.52, R 1.88). Nothing is judged; see [the M1.1 report](docs/report/M1.1.md#4k-input-a11).
- **The designs of §13, exploratory (M1.1):** 26 runs on 2026-11-04, all valid, each design with its own B and C rerun. B-direct, which drops only B's last copy, saved 2.8% of B's process CPU at 8 channels, against C's 55.7%: most of C's saving lies in what separates C from B-direct, chiefly the conversion on RGA3. Four preprocessing threads did not lower B's latency, and on the A55 cores both variants held 8 channels. Found after the fact: how close together the channels' frames arrive is not controlled by the protocol, and at multi-channel points latency went with it. Nothing is judged; see [the M1.1 report](docs/report/M1.1.md).
- **M2, a faster post-processing for C (pre-registered):** 12 runs on 2026-11-05, all valid. Arm Cp, C with a NEON post-processing whose detections equal M1's, used 6.07% less process CPU than C at 8 channels and 14.73% less at 5 channels × 30 fps; both hypotheses (thresholds 3% and 5%, set after the prototype, which is disclosed) were adopted. Most of the difference is in the NPU workers' threads, where post-processing runs (exploratory). See [the M2 report](docs/report/M2.md).
- **M4, an NMS-free model (registered appendix, no hypotheses):** on 2026-11-18, four accuracy passes over COCO val2017's 5,000 images and 24 board runs, all valid. AP@[.5:.95] was 36.8 (INT8, board) and 37.3 (FP32) for YOLOv8n, 37.8 and 38.4 for YOLOv10n. YOLOv10n's NPU capacity was 16% lower (161.8 against 193.2 inferences/s), so it is saturated at 5 channels × 30 fps. In C's pipeline its `rknn_run` took about 3 ms longer; its process CPU differed by +1.7% and +5.4%, with intervals that span 0. Nothing is judged; see [the M4 report](docs/report/M4.md).
- **M3, reproduction (pre-registered):** on 2026-11-19, on the board reset to its base image and set up by one command, H1's point gave B 44.4 s and C 19.5 s of process CPU; all four registered values were within ±10% of M1's. See [the M3 report](docs/report/M3.md).
- **M5, the packaged path (pre-registered):** 12 runs on 2026-11-23, all valid. The service of `rkzc` 0.1.1 used 38.5% less process CPU than B as that version installed it, on all eight cores, and 58.6% less restricted to the A76 cores; both hypotheses (threshold 25%) were adopted. Against C it used 39.8% more on all eight cores and about as much on the A76 cores. See [the M5 report](docs/report/M5.md).
- **M6, where C's saving comes from (pre-registered):** 24 runs on 2026-11-24, all valid; all three hypotheses adopted. With RGA3 converting and the CPU still copying every tensor, 93.5% of C's saving against B remained, by a small margin over the threshold of 90%. Allowing every CPU to C with the package's post-processing, with nothing else changed, raised its process CPU by 47.8%. B with libyuv in place of OpenCV used 28.8% less than B, and C is 38.4% below that. See [the M6 report](docs/report/M6.md).
- **M7, the four cells at the auxiliary condition, the decoder's threads and the kernel's side (pre-registered):** 30 runs on 2026-11-27 in two sessions, all valid; both hypotheses adopted. At 5 channels × 30 fps, with RGA3 converting and the CPU still copying, 96.2% of C's saving against B remained (threshold 90%). At 8 channels, C's decoder threads used 1.74 s more CPU than Bd's, the third session to show that difference (threshold 0.50 s). Why is not known. The hardware counters, which would have shown whether more instructions ran or the same ones ran more slowly, failed their check before the freeze, so the arms with them were not run. On the kernel's side, RGA3's interrupt threads and the kworkers ran 0.20 s more in C than in B per 121 s at 8 channels, and 0.77 s more at 5 channels × 30 fps. See [the M7 report](docs/report/M7.md).
- **M8, capacity on the A55 cores and latency with staggered arrivals (pre-registered):** 64 runs on 2026-12-01 in two sessions, all valid; both hypotheses adopted. With the pipeline on the four A55 cores at 5 inferences per second per channel, C sustained 27 channels and B 17; C's 27 is at an edge, with a median latency of 267 to 395 ms against 30 to 40 ms at 26. With the staggered sampler on the A76 cores at 8 channels, C's p99 end-to-end latency was 19.1 ms against B's 22.6 ms, about 15% lower in each of three repetitions (threshold 10%). The secondary verdicts, which never replace that one: rejected at 16 channels, where C's p99 was above B's in two of three repetitions, and adopted at 32 channels, where B's first run carried a backlog from its warm-up into its window. Why at 16 channels is not known. See [the M8 report](docs/report/M8.md).
- **M9, a larger model and the RGA path's accuracy against labels (pre-registered):** 12 runs in one session on 2026-12-16, all valid, and two accuracy passes over COCO val2017, both valid; both hypotheses adopted. With YOLOv8s at 8 channels × 5 inferences per second, C used 50.8% less process CPU than B (22.9 against 46.6 s per 120 s window; threshold 25%). The saving stayed in the input path: against M1's runs with YOLOv8n, B used 3.3 s more and C 4.4 s more. For accuracy, the 5,000 val2017 images were scaled into 1080p NV12 frames and injected into each path's preparation without the decoder: YOLOv8n's AP through C's RGA path was 0.093 points below B's CPU path (margin 0.5 points; bootstrap interval −0.268 to +0.088). The secondary verdicts with YOLOv8s, which never replace that one, are adopted too: 0.176 points below (interval −0.317 to −0.029). These frames are upscaled stills, not decoded video. Since 2026-12-15 the stream server is a virtual machine on the operator's PC (A21). See [the M9 report](docs/report/M9.md).
- **Demo:** C's detections on eight channels, rendered offline ([docs/notes/demo.md](docs/notes/demo.md)). The video is attached to the `v0.1-m1` Release; its footage is not Apache-2.0 ([License](#license)).

![Detection demo, one frame](docs/report/demo/demo_m1.jpg)

## Findings so far

Building and calibrating the two pipelines, before any B/C comparison run, turned up these:

- **`rknn_inputs_set` does not mix with bound outputs** (librknnrt 2.3.2). When a context's input comes from `rknn_inputs_set`, the outputs bound with `rknn_set_io_mem` are never written; they stayed zero. So B copies its input with `memcpy` into a bound input buffer instead. ([A3](prereg/AMENDMENTS.md))
- **At 1/3 scale, RGA3's scaler is a fixed 3×3 box, one pixel off OpenCV's.** At 1920×1080 → 640×360, each output pixel is the mean of a 3×3 input block that starts one pixel later than OpenCV's `INTER_AREA` block, and RGA's interpolation setting has no effect. Matching B to it, with the luma box of `INTER_AREA` moved by one pixel, cut the mean absolute difference between B's and C's tensors to 2.41 (on 0–255), from 4.50 with `INTER_LINEAR` and 3.78 with plain `INTER_AREA`. ([A4](prereg/AMENDMENTS.md))
- **Equivalence needed a different yardstick.** Those small tensor differences move the INT8 model's confidences by up to 0.26. The registered criteria could only be met by pixel-identical inputs, and B and C failed them. Under the amended criteria, C may differ from B no more than B's two admissible OpenCV variants differ from each other, and the total box count must agree within 2%; B and C pass. These criteria were chosen after seeing the data. So a check on three videos not used to choose them was registered before it ran ([A8](prereg/AMENDMENTS.md)), and B and C pass it too, on all 2,414 frames together and on each video. ([A5](prereg/AMENDMENTS.md), [equivalence](docs/notes/equivalence.md))
- **"Zero copy" still copies inside the NPU runtime.** C's own code copies no pixel data, but each `rknn_run` makes about 1,150 small copies (none over 512 bytes, about 15 KB in all), in B as in C. Counted as profile samples, they exceed the registered perf threshold for zero copy; the strace check (no dma-buf `mmap` in C) passes. Whether the runtime converts the outputs, about 1.2 MB per inference, on the CPU is still open. ([A6](prereg/AMENDMENTS.md))
- **The A76 top clock changes between boots.** The highest frequency of cpu4–5 was 2304 MHz on some boots and 2352 MHz on others. Both A76 clusters are fixed at 2208 MHz, which every boot seen offers. ([A7](prereg/AMENDMENTS.md))
- **Three NPU cores give 2.8 times one core.** `rknn_run` slows from 14.1 to 15.0 ms as cores are added, which points to a shared resource such as memory bandwidth. With post-processing, the NPU stage tops out at 194.2 inferences/s, an upper bound for the whole pipeline. ([calibration](docs/notes/calibration.md))

## Architecture

### Test setup

```mermaid
flowchart LR
    subgraph PC["Stream PC"]
        V["4 videos<br>1080p30 H.264"] --> P["ffmpeg publishers<br>remux only, looped"]
        P --> M["mediamtx<br>RTSP :8554"]
    end
    subgraph BOARD["NanoPi R6C, RK3588S"]
        BM["bench_main<br>one variant, N channels"]
        SS["stream_session.py<br>sessions"]
    end
    M -- "RTSP over TCP, ch1 to ch32<br>wired Ethernet" --> BM
    SS -. "SSH: start and stop the server,<br>read its log" .-> M
```

A separate PC serves the streams, so that serving them costs the board nothing. Channel `chN` loops one of four videos ([stream-server/assignment_m1.txt](stream-server/assignment_m1.txt)), and its publisher starts when the board connects, so every run starts each video from the beginning. The server's log is one of the validity checks of every run (PROTOCOL §9.3).

### Pipeline

All variants run the same stages (PROTOCOL §5.1). Only A decodes in software instead of on the VPU.

```mermaid
flowchart LR
    D["Decoder threads<br>1 per channel<br>h264_rkmpp on the VPU"] --> S["Sampler<br>every 6th frame: 5 fps<br>or every frame: 30 fps"]
    S --> Q1["Q1<br>2 × channels<br>drops the oldest"]
    Q1 --> PP["Preprocessing pool<br>2 threads<br>acquire slot → prepare"]
    PP --> Q2["Q2<br>depth 6"]
    Q2 --> W["NPU workers<br>3, one per NPU core<br>bind → rknn_run<br>→ post-process"]
    W -. "slot returned" .-> PP
```

- 11 input slots are shared by the preprocessing pool and the NPU workers. Q1 is the only queue that drops.
- Each NPU worker owns one RKNN context on one NPU core. It takes any slot from Q2 and binds it to its own context.
- The pipeline, and every thread the libraries start, run on the four A76 cores (cpu4–7). A thread on cpu0 samples every second the NPU load, temperatures, clocks, the process's memory and each channel's count of decoded frames.
- CPU, DDR and NPU clocks are fixed ([AMENDMENTS A7](prereg/AMENDMENTS.md)). A run in which a clock falls below its fixed value is invalid.

### B and C

Only `prepare`, `bind` and the memory behind the input slots differ (PROTOCOL §5.2):

```mermaid
flowchart TB
    F["Decoded frame<br>DRM PRIME dma-buf, NV12 1920×1080"]
    subgraph B["B: CPU copy"]
        B1["mmap, DMA_BUF sync<br>the CPU reads the frame"] --> B2["OpenCV on an A76 core<br>resize, then NV12 → RGB"]
        B2 --> B3["slot in CPU memory"] --> B4["bind: memcpy into<br>the context's input buffer"]
    end
    subgraph C["C: zero copy"]
        C1["import the dma-buf fd<br>into RGA"] --> C2["RGA3<br>scale and NV12 → RGB"]
        C2 --> C3["slot: dma-heap buffer<br>registered with every context"] --> C4["bind: rknn_set_io_mem"]
    end
    F --> B1
    F --> C1
    B4 --> N["NPU: rknn_run<br>YOLOv8n INT8, 640×640"]
    C4 --> N
    N --> PO["CPU post-processing<br>box decoding, NMS"]
```

Both write the 640×360 image into the middle of a 640×640 slot whose border was filled once at start. In C the CPU does not read or write pixel data while streaming. perf profiles check this (PROTOCOL §11.4); what they found is in [AMENDMENTS A6](prereg/AMENDMENTS.md).

## Stack

| Layer | Used | Note |
|---|---|---|
| Board | FriendlyElec NanoPi R6C: RK3588S, 4 Cortex-A76 and 4 Cortex-A55 cores, 3-core NPU, 8 GB | heatsink and fan; the M1-3 thermal check fixes the cooling |
| OS | FriendlyElec Ubuntu 24.04, kernel 6.1 | RKNPU driver 0.9.8 |
| Decoding | [ffmpeg-rockchip](https://github.com/nyanmisaka/ffmpeg-rockchip) commit `8b4385e9`, `h264_rkmpp` over Rockchip MPP | DRM PRIME frames. A uses ffmpeg's software H.264 decoder. |
| C's preprocessing | librga 1.10.3, im2d API, on the two RGA3 cores | |
| B's and A's preprocessing | OpenCV 4.6.0 (Ubuntu packages), single-threaded | [AMENDMENTS A2](prereg/AMENDMENTS.md) |
| Inference | RKNN runtime (librknnrt) 2.3.2, C API | three contexts, one per NPU core |
| Model | YOLOv8n from rknn_model_zoo v2.3.2, INT8 with rknn-toolkit2 2.3.2 | [models/README.md](models/README.md) |
| Code | C++17, CMake, gcc 13.3 | |
| Streams | mediamtx v1.21.2 and ffmpeg on a separate Linux PC | [stream-server/README.md](stream-server/README.md) |
| Scripts | POSIX shell; Python 3, standard library only, plus numpy for `tools/equivalence_check.py` and `tools/m1_report.py`, and matplotlib for `tools/m1_plots.py` | sessions, analysis, checks |

Exact versions and the hardware blocks: [docs/notes/env.md](docs/notes/env.md).

## Pre-registration

The hypotheses, verdict rules and measurement protocol were registered before any measurement:

- [prereg/HYPOTHESES.md](prereg/HYPOTHESES.md): H1 (CPU at 8 channels), H2 (p99 latency at 5 channels), H3 (maximum channel count)
- [prereg/PROTOCOL.md](prereg/PROTOCOL.md): conditions, metrics, validity rules, equivalence criteria
- [prereg/AMENDMENTS.md](prereg/AMENDMENTS.md): append-only record of later changes

Registration has two stages. `prereg-v1` fixes the hypotheses and protocol. `freeze-m1` fixes the implementation settings before any B/C comparison run. The reference time of each stage is the `created_at` of its GitHub Release, not the commit date.

## Milestones

| Milestone | Content | State | Registration | Release | Report |
|---|---|---|---|---|---|
| M1 | B vs C pipelines, channel sweep report, multi-channel detection demo | released | [`prereg-v1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-v1), [`amend-A8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A8), [`freeze-m1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m1) | [`v0.1-m1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.1-m1) | [M1](docs/report/M1.md) |
| M1.1 (optional) | sensitivity and exploratory runs: the 4K input (A11) and PROTOCOL §13's designs | released, exploratory | [`amend-A12`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A12), after `freeze-m1` | [`v0.1.1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.1.1) | [M1.1](docs/report/M1.1.md) |
| M2 | post-processing optimization, same model | released; both CPU hypotheses adopted | [`prereg-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m2), [`freeze-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m2) (with [`amend-A13`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A13)) | [`v0.2-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.2-m2) | [M2](docs/report/M2.md) |
| M4 | appendix: NMS-free model, mAP and throughput | reported, with no verdict (no hypotheses) | [`prereg-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m4), [`freeze-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m4) (with [`amend-A14`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A14)) | [`v0.4-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.4-m4) | [M4](docs/report/M4.md) |
| M3 | one-command reproduction of H1's point on a reset board | released: reproduced, all four values within ±10% of M1's ([prereg/M3.md](prereg/M3.md)) | [`prereg-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m3), [`freeze-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m3) (with [`amend-A15`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A15)) | [`v0.3-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.3-m3) | [M3](docs/report/M3.md) |
| M5 | the packaged path (`rkzc`) at H1's point, against B and C | released: both hypotheses adopted. Against B, the service used 38.5% less process CPU as 0.1.1 installed it (on all eight cores) and 58.6% less restricted to the A76 cores; against C, 39.8% more as 0.1.1 installed it and about as much restricted to the A76 cores ([prereg/M5.md](prereg/M5.md)) | [`prereg-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m5), [`freeze-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m5) (with [`amend-A16`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A16)) | [`v0.5-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.5-m5) | [M5](docs/report/M5.md) |
| M6 | where C's saving comes from, at H1's point: RGA conversion with a CPU copy, B with libyuv, C with no CPU affinity, the CPU time inside `rknn_run` | released: all three hypotheses adopted. RGA conversion with a CPU copy kept 93.5% of C's saving against B; Cp with its threads allowed every CPU used 47.8% more process CPU than Cp pinned; B with libyuv used 28.8% less than B, and C is 38.4% below it ([prereg/M6.md](prereg/M6.md)) | [`prereg-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m6), [`freeze-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m6) (with [`amend-A17`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A17)) | [`v0.6-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.6-m6) | [M6](docs/report/M6.md) |
| M7 | M6's four cells at the auxiliary condition; the decoder's threads at H1's point; the kernel's side and `rknn_run` | released: both hypotheses adopted. RGA conversion with a CPU copy kept 96.2% of C's saving against B at 5 channels × 30 fps; C's decoder threads used 1.74 s more CPU than Bd's at 8 channels; the counted arms were not run, their check having failed ([prereg/M7.md](prereg/M7.md)) | [`prereg-m7`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m7), [`freeze-m7`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m7) (with [`amend-A18`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A18)) | | [M7](docs/report/M7.md) |
| M8 | B and C on the four A55 cores, the largest number of channels each sustains; B and C with staggered arrivals at 8, 16 and 32 channels, p99 latency | released: both hypotheses adopted. C sustained 27 channels and B 17 on the A55 cores; at 8 channels with the stagger C's p99 latency was about 15% below B's; the secondary verdict at 16 channels is rejected, the one at 32 channels adopted ([prereg/M8.md](prereg/M8.md)) | [`prereg-m8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m8), [`freeze-m8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m8) (with [`amend-A19`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A19)) | | [M8](docs/report/M8.md) |
| M9 | B and C with a larger model (YOLOv8s) at H1's point and at 2 channels × 30 fps; accuracy against COCO labels through B's and C's preparation, on frames injected without the decoder | released: both hypotheses adopted. With YOLOv8s C used 50.8% less process CPU than B at 8 channels; through C's RGA path YOLOv8n's AP was 0.093 points below B's (margin 0.5), and YOLOv8s's 0.176 points below (secondary, adopted) ([prereg/M9.md](prereg/M9.md)) | [`prereg-m9`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m9), [`freeze-m9`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m9) (with [`amend-A20`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A20)), [`amend-A21`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A21) | | [M9](docs/report/M9.md) |

- **Order:** M4 comes before M3.
- **Results:** M1's are in [M1 results](#m1-results) above, and each milestone's in its report.
- **Registration times:** each stage's reference time is its Release's `created_at`, as the Registration table of [docs/notes/env.md](docs/notes/env.md#registration) gives it.
- **The later milestones' plans:** M2's in [prereg/M2.md](prereg/M2.md), M4's in [prereg/M4.md](prereg/M4.md), M3's in [prereg/M3.md](prereg/M3.md), M5's in [prereg/M5.md](prereg/M5.md), M6's in [prereg/M6.md](prereg/M6.md), M7's in [prereg/M7.md](prereg/M7.md), M8's in [prereg/M8.md](prereg/M8.md), M9's in [prereg/M9.md](prereg/M9.md).
- **Before M1's comparison runs:** the calibration of M1-3 ([docs/notes/calibration.md](docs/notes/calibration.md)) and the equivalence of M1-4 ([docs/notes/equivalence.md](docs/notes/equivalence.md)).
- **M4's notes:** the exploration ([docs/notes/m4_exploration.md](docs/notes/m4_exploration.md)), and the accuracy tooling and checks ([docs/notes/m4_accuracy.md](docs/notes/m4_accuracy.md)).
- **Background:** existing ways to feed decoded frames to the RKNN NPU, published measurements, and whether the runtime behaviours this project ran into are documented elsewhere ([docs/notes/background.md](docs/notes/background.md)).
- **After the milestones:** variant C's path as a library, a program and a `.deb` for the NanoPi R6C: [docs/install.md](docs/install.md) to install it, [lib/README.md](lib/README.md) for what it is, [docs/design/packaging.md](docs/design/packaging.md) for the design. It is built and checked on the board. M5 measured its service at H1's point: [docs/report/M5.md](docs/report/M5.md).

## Build and run

On the board. The FriendlyElec image provides MPP and librga. librknnrt 2.3.2 comes from rknn-toolkit2: `scripts/setup_board.sh` installs it, with everything below ([docs/notes/reproduce.md](docs/notes/reproduce.md)).

```sh
sudo apt-get update && sudo apt-get install cmake libopencv-dev
tools/setup/build_ffmpeg_rockchip.sh   # build-essential, pkg-config, libdrm-dev, then ffmpeg-rockchip into /opt/ffmpeg-rockchip
tools/setup/fetch_rknn_headers.sh      # RKNN C API headers into /opt/rknpu2/include
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCODE_COMMIT=$(git rev-parse HEAD) # in a git clone
cmake --build build -j4
```

From another machine, `tools/deploy_board.sh [user@host]` copies the working tree to the board and builds it there. Every result header carries the commit given to CMake as `CODE_COMMIT` (`unknown` without it). `deploy_board.sh` sets it, with `-dirty` when the copied tree differs from the commit.

Then:
1. Download the model into `models/` ([models/README.md](models/README.md)).
2. Start the stream server on the PC ([stream-server/README.md](stream-server/README.md)).
3. Run one variant on N channels, as root (the NPU load is read from debugfs):

```sh
sudo build/bench_main --variant C --channels 8 --source 'rtsp://<pc>:8554/ch{n}'
```

`{n}` becomes the channel number. A run warms up for 20 s and measures for 120 s. It writes `summary.csv`, `channels.csv`, `frames.csv`, `samples.csv`, `threads.csv` and `env.json` to `results/check/<UTC time>_C_8ch/`. Options are listed at the top of [src/app/bench_main.cpp](src/app/bench_main.cpp).

Runs that count also follow the order, cooldown gate and validity rules of PROTOCOL §9. `tools/calib_npu.sh` applies them to the `P_cap` calibration, and `tools/stream_session.py` to the sessions over RTSP ([docs/notes/comparison.md](docs/notes/comparison.md)). The report's files are regenerated by the commands in [docs/report/M1.md](docs/report/M1.md#reproducing-this-report). To set up a board and rerun H1's point with one command, see [docs/notes/reproduce.md](docs/notes/reproduce.md) (M3).

Tests: `build/test_core` for the pipeline core; `python3 tests/test_calib_summary.py`, `tests/test_check_prereg_order.py`, `tests/test_equivalence_check.py`, `tests/test_stream_session.py`, `tests/test_m1_report.py`, `tests/test_m1_plots.py`, `tests/test_m1_stages.py`, `tests/test_m1_phases.py` and `tests/test_demo_render.py` for the Python tools (the equivalence, report, stage, phase and demo tests need numpy, the plot test matplotlib).

## Repository layout

| Path | Content |
|---|---|
| `prereg/` | hypotheses, protocol and amendments; M2's pre-registration in `M2.md`. English governs; `*.ko.md` are translations. |
| `src/core/` | the shared pipeline: input, queues, slots, NPU contexts, post-processing, metrics, reports |
| `src/preprocess/` | the variant-specific part: B (`cpu_copy`), C (`zero_copy_rga`), A (`cpu_sw`), and M1.1's B-direct (`cpu_direct`) |
| `src/app/bench_main.cpp` | the benchmark binary: one run of one variant at one channel count |
| `tools/` | fixed clocks, calibration, equivalence and zero-copy evidence tools, diagnostics, the pre-registration order check, board setup, model conversion, deployment, environment capture |
| `stream-server/` | mediamtx configuration, video preparation, and the publisher, which checks the channel assignment it is given |
| `models/` | model download and conversion. The files are kept in a Release. |
| `tests/` | unit tests of the pipeline core and of the Python tools |
| `docs/notes/` | notes per milestone: environment, spike, preprocessing, core, equivalence, calibration, comparison, analysis, the exploration before M2 |
| `docs/report/` | the M1, M1.1, M2 and M4 reports, their tables, summary file, stage times, arrival phases and figures, and the demo's files |
| `results/` | the raw results of every run; large tensor dumps are kept in Releases. Each file's header names its code, model and amendment (PROTOCOL §1). |

## License

This repository is licensed under the [Apache License 2.0](LICENSE).

- The box decoding in `src/core/yolov8_post.cpp` follows rknn_model_zoo v2.3.2 (Apache-2.0, Rockchip).
- The model files are not in this repository. They derive from Ultralytics YOLOv8 and are distributed under AGPL-3.0, whose text is in their Release ([models/README.md](models/README.md)).
- The benchmark videos are not in this repository either. Their sources and licenses are listed in [docs/notes/preprocess.md](docs/notes/preprocess.md#benchmark-videos).
- **Demo footage:** the demo video of `v0.1-m1` and its still frame, `docs/report/demo/demo_m1.jpg`, show these videos. They stay under the videos' own licenses, the Pexels License and the Pixabay Content License, not Apache-2.0.
  - The videos are by SHOX ART, Paul Bill and Sururi Ballıdağ (Pexels) and Kanenori (Pixabay). [docs/notes/demo.md](docs/notes/demo.md#videos-and-licenses) links them.
