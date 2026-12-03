// M9's accuracy tool on the board (prereg/M9.md §1 "m9_acc", §4, §5, §8 steps 2 and 3). Four modes:
//
//   m9_accuracy pass --model FILE --manifest FILE --inputs DIR --record DIR --out DIR
//                    --run-kind check|m9 --freeze-m9-commit SHA|none [--fixed-clocks FILE] [--limit N]
//                    [--dump N] [--chunk N] [--compare-dump DIR] [--heap NAME] [--c-twice yes|no]
//                    [--guard-mae X] [--keep-inputs]
//     An accuracy pass over the manifest's frames in its order, with three arms on each frame: B
//     (make_cpu_copy with A4's interpolation), C (make_zero_copy_rga) and R (B's code with plain
//     INTER_LINEAR, A5's reference), the pipeline's backend classes, each with its own NpuContexts. For
//     each image:
//       - its PNG (8-bit greyscale, 1920 x 1620: the Y rows, then the 540 CbCr rows; tools/m9_prep.py) is
//         decoded, and its 3,110,400 bytes must have the manifest's nv12_sha256; otherwise the pass is
//         invalid (§4) and stops;
//       - the bytes are written into the tool's dma-heap buffer, laid out as the decoder's 1080p frames are
//         (pitch 1920, the chroma plane at offset 1920 x 1088, the 8 rows between filled with 0), between
//         exactly one DMA_BUF_IOCTL_SYNC START(WRITE) and one END(WRITE), before any arm's prepare; the
//         buffer is wrapped in an AVFrame with the DRM PRIME descriptor that prepare reads (FrameBuffer);
//       - each arm's own prepare writes its slot from that frame, its own bind binds it, and rknn_run runs
//         on its context 0 (NPU core 0) with M1's bindings; the arm's tensor is its slot as read_slot
//         returns it, read after the NPU ran;
//       - a border element of B's or C's tensor that is not 114 makes the pass invalid (§4); R's is
//         recorded;
//       - the MAE of C's and of R's tensor against B's over the band goes to <record>/tensors.tsv,
//         unrounded (%.17g), and §4's per-image guard applies to C, its decision being core/run_rules.h's
//         m9_guard: above 10, C's prepare runs once more on the same buffer into another slot, after C's
//         first tensor has run on the NPU. A second MAE of at most 10 means the first read was not of this
//         frame: the pass is invalid. Above 10 too, C's first tensor is compared with B's tensor of the
//         previous image: at most 10 means C read the previous frame, and the pass is invalid; otherwise
//         the image is listed and the pass goes on. --guard-mae X, for run kind check only, puts X in the
//         place of 10 in all three comparisons: with X = 0 every image whose C tensor differs from B's at
//         all goes through the second prepare and the previous image's comparison and is listed, which
//         runs the guard's code on the board before a registered pass can meet it (an MAE of exactly 0 in
//         the second read or against the previous image would end such a check as a stale read does);
//       - on every 100th image (the 1st, the 101st, ...) each arm's bound outputs must equal
//         rknn_outputs_get of a separate context on that arm's tensor (§1, M4 §2.5); otherwise the pass is
//         invalid and stops;
//       - the first --dump images' outputs (default 50) of each arm are written raw to <record>/dump, and
//         their SHA-256 to <record>/dump.sha256. With --compare-dump DIR (the dump of §8 step 3's trial)
//         they are compared byte for byte with that dump (§1's determinism), and how many images differ is
//         reported per arm; this does not invalidate the pass. The record that holds DIR must be this
//         pass's trial, or the pass does not start: a valid pass of run kind check with the same model,
//         manifest file, arms, C's second run, heap, frame descriptor, guard limit, runtime version
//         (sdk_version) and backends as the header describes them (backend_b, backend_c with the heap of
//         C's slots, backend_r), whose dump.sha256
//         is the one its pass.csv records and lists every file compared. The header's compare_dump_sha256
//         is the SHA-256 of that record's dump.sha256 (none without --compare-dump): which trial's dump the
//         pass compared with, as tools/m9_report.py and tools/m9_coco.py check it against the amendment's;
//       - each arm's outputs are post-processed twice (§1): mAP's rule of M4 §2.3 (src/m4/map_rules,
//         yolov8_map: conf 0.001, class-wise greedy NMS at IoU 0.7, at most 300) into
//         <out>/<arm>/map/{detections,images}.tsv, and the pipeline's settings (yolov8_post, conf 0.25,
//         NMS 0.45) into <out>/<arm>/pipeline/, as tools/m9_coco.py reads them.
//     With --c-twice yes (§5 (iii), after an RGA3 that is not the same from run to run), C's prepare, bind
//     and rknn_run run twice on every image: the second run is the arm c2, with its own detections, dump
//     and guard. A check's default is no. A pass of run kind m9 has no default for it or for --heap: both
//     are what the amendment of §8 step 4 fixes, and both must be given.
//     <record>/pass.csv has the header, the counts, the files' SHA-256, the process's memory (VmHWM and VmRSS
//     of /proc/self/status at the end) and the highest temperature of any thermal zone, read before the first
//     image, after every 100th and at the end (§6), and valid 1, or valid 0 with the reason (§4); any error once
//     the first image has started makes it invalid. <record>/outputs.csv has
//     the outputs' attributes. <record>/pass_started.csv, with the same header, is written and flushed to
//     the disk (the file, then its directory) just before the first image, once nothing can refuse the pass
//     any more: a record that has it and no pass.csv is a pass that started and ended abnormally (the tool
//     was killed, a backend died, the board reset), which §4 counts as an invalid pass; a record without
//     it is of a run that did not start (tools/m9_report.py, tools/check_prereg_order.py). If it cannot be
//     written and flushed, it is removed again and the pass does not start. pass.csv is flushed to the
//     disk too (the file, then its directory), and so is the directory that holds the record once the
//     record's own directory is made; a pass.csv that cannot be flushed ends the tool with exit 1 and a
//     message.
//     A record holds one pass: the tool refuses a record that has a pass.csv or a pass_started.csv, or an
//     --out that exists, so a pass that started and did not end keeps its mark, and its repetition is a
//     record of its own (§4: "both are kept"). It also refuses, before anything is written, a pass one of
//     whose frames' PNGs is not there (§4: the frames are on the board whole before the first pass
//     starts), so that a wrong --inputs or --chunk does not count as a pass that started.
//     What a pass of each run kind must be is core/run_rules.h's
//     m9_pass_rule_problem: a check uses at most the manifest's first 50 frames; an m9 pass runs every
//     frame of the manifest of 5,000 images as root with fixed clocks, freeze-m9's commit, --compare-dump,
//     --heap and --c-twice, without --guard-mae, on YOLOv8n's model or M9's YOLOv8s. The model's outputs
//     must be the nine of the zoo's YOLOv8 export with YOLOv8n's layout (§5). --fixed-clocks FILE is
//     copied into the header and is not compared with the board's state, as in tools/m4_accuracy (§4: the
//     outputs do not depend on the clocks).
//     The inputs are never deleted (§4: the frames are kept through both passes); --keep-inputs says so
//     and changes nothing.
//   m9_accuracy decode --manifest FILE --inputs DIR --record DIR [--limit N] [--chunk N]
//     §8 step 3, "The frames": every PNG decoded and checked against the manifest's bytes; no model.
//     <record>/decode.csv.
//   m9_accuracy rgb --model FILE --manifest FILE --inputs DIR --record DIR [--chunk N]
//     §8 step 3, "The model": M4-style 640 x 640 RGB inputs (a manifest with image_id and rgb_sha256,
//     PNGs as tools/m4_prep.py and tools/m9_model_check.py write them), bound as B binds its slots
//     (CpuSlots), on context 0. Per image: the bound outputs against rknn_outputs_get, the outputs dumped
//     to <record>/dump (with dump.sha256), mAP's rule into <record>/dets/map/ and the pipeline's settings
//     into <record>/dets/pipeline/. <record>/pass.csv and outputs.csv as a pass's, so that
//     tools/m9_model_check.py reads them as tools/m4_rules_check.py reads M4's. Run kind check; at most 50
//     images. The model is YOLOv8n or M9's YOLOv8s by SHA-256. While the YOLOv8s model's SHA-256 is not
//     fixed in core/report.h, another file runs too and its record says "unfixed" with its SHA-256; once
//     it is fixed, another file is refused.
//   m9_accuracy inject --model FILE --video FILE --record DIR [--frames N] [--step N] [--heap NAME]
//     §8 step 3, "The injection": N (default 10) decoded frames of the video, every --step-th (default
//     30) from the first. For each: B and C prepare the decoded frame, C twice (§5); the frame's 3,110,400
//     bytes (Y rows 0 to 1079, CbCr rows 0 to 539, without the decoder's padding) are written as §1 step
//     5's PNG to <record>/frames, decoded by this tool's decoding, and injected by the pass's own function
//     into the pass's buffer; B and C prepare the injected frame. <record>/inject_frames.csv has, per frame
//     and arm, whether the two tensors are equal byte for byte, their SHA-256 and their MAE, and for C the
//     same between its two runs on the decoded frame; <record>/inject.csv the counts, whether the decoded
//     tensors of the frames differ from one another, the heap and both descriptors. tools/m9_checks.py
//     judges them (§5). Run kind check. Exit 0 when B's and C's tensors are equal on every frame and the
//     decoded tensors all differ, 1 otherwise. inject.csv is written before the first prepare, with the
//     heap and the frame's descriptor in its header and complete 0, and written again at the end: a
//     backend's own failure ends the process (RGA refusing the heap's buffer, §5), and the record then
//     still says which heap was tried.
//
// Inputs (pass, decode, rgb): DIR/chunk_0000, chunk_0001, ... each hold the PNGs <image id, 12 digits>.png
// of --chunk (default 500) consecutive images of the manifest.
// --heap: the dma-heap of the injected frame's buffer, system-uncached-dma32 (the heap of C's slots, the
// default), system-dma32 or cma: §5's order if RGA refuses one; the amendment of §8 step 4 fixes the one used.
//
// Run from the repository (the header records the compiled objects' SHA-256 by their build paths).
// Exit: pass, decode and rgb 0 when valid, 1 when not, 2 when the run cannot start. A model the runtime
// refuses, or a backend's own failure (RGA refusing the buffer), ends the run with exit 1 and no pass.csv
// (the former before pass_started.csv is written, the latter after it if a frame had been reached).
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

extern "C" {
#include <libavutil/avutil.h>
#include <libavutil/frame.h>
#include <libavutil/hwcontext_drm.h>
#include <libavutil/pixfmt.h>
}

#include <drm_fourcc.h>
#include <opencv2/core.hpp>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

#include "core/metrics.h"
#include "core/npu.h"
#include "core/report.h"
#include "core/run_rules.h"
#include "core/util.h"
#include "core/video_source.h"
#include "core/yolov8_post.h"
#include "m4/map_rules.h"
#include "m4/sha256.h"
#include "preprocess/backend.h"
#include "preprocess/cpu_common.h"

#ifndef CODE_COMMIT
#define CODE_COMMIT "unknown"
#endif
#ifndef LATEST_AMENDMENT
#define LATEST_AMENDMENT "none"
#endif

namespace fs = std::filesystem;

namespace {

// Tag freeze-m1 (docs/notes/env.md, Registration), as tools/m4_accuracy.cpp names it.
constexpr const char* kFreezeM1Commit = "2eec964d27545e081a44bc5ead01bbfcd2905a54";
// The compiled mAP rules and the backends of the three arms, relative to the repository (§8 step 2, "Not changed").
constexpr const char* kMapRuleObject = "build/CMakeFiles/m4map.dir/src/m4/map_rules.cpp.o";
constexpr int kPrepObjectCount = 3;
constexpr const char* kPrepObjects[kPrepObjectCount] = {
    "build/CMakeFiles/core.dir/src/preprocess/cpu_common.cpp.o",
    "build/CMakeFiles/core.dir/src/preprocess/cpu_copy.cpp.o",
    "build/CMakeFiles/core.dir/src/preprocess/zero_copy_rga.cpp.o"};
// NpuContexts (the contexts, their core masks and the output bindings) and, for the injection check, the decoder:
// "Not changed" too (§8 step 2).
constexpr const char* kNpuObject = "build/CMakeFiles/core.dir/src/core/npu.cpp.o";
constexpr const char* kVideoSourceObject = "build/CMakeFiles/core.dir/src/core/video_source.cpp.o";
constexpr int kReferenceEvery = 100;  // §1, M4 §2.5
constexpr long kDumpImages = 50;      // §1, §8 step 3: the dumped images
constexpr long kRgbImages = 50;       // the rgb mode's most images
// The pipeline's settings (§1), written out here as tools/m4_accuracy.cpp writes them.
constexpr float kPipeConf = 0.25f;
constexpr float kPipeNms = 0.45f;
// §1: the frame, and the decoder's layout of it (docs/notes/spike.md, "Frame layout").
constexpr int kFrameW = 1920, kFrameH = 1080;
constexpr int kPitch = 1920;                          // the decoder's pitch at 1080p
constexpr int kHstride = 1088;                        // the chroma plane starts at row 1088
constexpr size_t kLumaBytes = size_t(kFrameW) * kFrameH;          // 2,073,600
constexpr size_t kChromaBytes = size_t(kFrameW) * (kFrameH / 2);  // 1,036,800: 540 rows of interleaved CbCr
constexpr size_t kFrameBytes = kLumaBytes + kChromaBytes;         // 3,110,400
constexpr size_t kChromaOffset = size_t(kPitch) * kHstride;       // 2,088,960
constexpr size_t kObjectBytes = size_t(kPitch) * kHstride * 2;    // 4,177,920, the decoder's object size
constexpr int kPngH = kFrameH + kFrameH / 2;                      // 1620 rows
constexpr uint8_t kPad = 114;
constexpr const char* kHeaps[] = {"system-uncached-dma32", "system-dma32", "cma"};  // §5's order

[[noreturn]] void refuse(const std::string& why) {
    std::fprintf(stderr, "m9_accuracy: %s\n", why.c_str());
    std::exit(2);
}

std::string read_text(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f)
        throw std::runtime_error("cannot read " + path);
    std::stringstream s;
    s << f.rdbuf();
    return s.str();
}

std::string fmt(const char* f, double x) {
    char buf[64];
    std::snprintf(buf, sizeof buf, f, x);
    return buf;
}

std::string image_name(long id) {
    char buf[32];
    std::snprintf(buf, sizeof buf, "%012ld", id);
    return buf;
}

struct Manifest {
    std::vector<long> ids;
    std::vector<std::string> bytes_sha256;  // nv12_sha256 (tools/m9_prep.py) or rgb_sha256 (M4-style inputs)
    std::string sha256, rows_sha256;
};

// A manifest.tsv as tools/m9_prep.py and tools/m4_prep.py write it: "# " header lines, then a column
// line with image_id and sha_column among its columns, then one row per image.
Manifest read_manifest(const std::string& path, const std::string& sha_column) {
    const std::string text = read_text(path);
    Manifest m;
    m.sha256 = sha256_hex(text);
    std::string rows;  // as the tools' rows_sha256: the lines without "# ", newlines included
    std::istringstream in(text);
    std::string line;
    int id_col = -1, sha_col = -1;
    while (std::getline(in, line)) {
        if (line.rfind("# ", 0) == 0)
            continue;
        rows += line + (in.eof() ? "" : "\n");
        std::vector<std::string> cols;
        std::stringstream ls(line);
        for (std::string c; std::getline(ls, c, '\t');)
            cols.push_back(c);
        if (id_col < 0) {
            for (size_t i = 0; i < cols.size(); i++) {
                if (cols[i] == "image_id")
                    id_col = static_cast<int>(i);
                if (cols[i] == sha_column)
                    sha_col = static_cast<int>(i);
            }
            if (id_col < 0 || sha_col < 0)
                throw std::runtime_error(path + ": no image_id and " + sha_column + " columns");
            continue;
        }
        if (line.empty())
            continue;
        if (static_cast<int>(cols.size()) <= std::max(id_col, sha_col))
            throw std::runtime_error(path + ": a short row");
        m.ids.push_back(std::stol(cols[id_col]));
        m.bytes_sha256.push_back(cols[sha_col]);
    }
    m.rows_sha256 = sha256_hex(rows);
    if (m.ids.empty())
        throw std::runtime_error(path + ": no images");
    return m;
}

using Args = std::map<std::string, std::string>;

Args parse_args(int argc, char** argv, int first, const std::vector<std::string>& flags) {
    Args a;
    for (int i = first; i < argc; i++) {
        std::string k = argv[i];
        if (k.rfind("--", 0) != 0)
            refuse("unexpected argument " + k);
        k = k.substr(2);
        if (std::find(flags.begin(), flags.end(), k) != flags.end()) {
            a[k] = "1";
            continue;
        }
        if (i + 1 >= argc)
            refuse("--" + k + " needs a value");
        a[k] = argv[++i];
    }
    return a;
}

void only(const Args& a, const std::vector<std::string>& known) {
    for (const auto& [k, v] : a)
        if (std::find(known.begin(), known.end(), k) == known.end())
            refuse("unknown option --" + k);
}

std::string need(const Args& a, const std::string& key) {
    auto it = a.find(key);
    if (it == a.end() || it->second.empty())
        refuse("--" + key + " is needed");
    return it->second;
}

long number(const Args& a, const std::string& key, long dflt, long min) {
    auto it = a.find(key);
    if (it == a.end())
        return dflt;
    char* end = nullptr;
    const long v = std::strtol(it->second.c_str(), &end, 10);
    if (it->second.empty() || *end || v < min)
        refuse("--" + key + " must be a whole number of at least " + std::to_string(min));
    return v;
}

// --key yes|no; dflt when it is not given.
bool yes_no(const Args& a, const std::string& key, bool dflt) {
    auto it = a.find(key);
    if (it == a.end())
        return dflt;
    if (it->second != "yes" && it->second != "no")
        refuse("--" + key + " is yes or no");
    return it->second == "yes";
}

// --guard-mae X: the limit of §4's guard in a check; §4's 10 when it is not given.
double guard_option(const Args& a) {
    auto it = a.find("guard-mae");
    if (it == a.end())
        return kM9GuardMae;
    char* end = nullptr;
    const double v = std::strtod(it->second.c_str(), &end);
    if (it->second.empty() || *end || !std::isfinite(v) || v < 0.0)
        refuse("--guard-mae must be a number of at least 0");
    return v;
}

// The path of the run's i-th image in the inputs' chunk directories (header comment). Nothing is deleted.
std::string input_path(const std::string& dir, long chunk, long i, long id) {
    char buf[32];
    std::snprintf(buf, sizeof buf, "/chunk_%04ld/", i / chunk);
    return dir + buf + image_name(id) + ".png";
}

// Decodes a frame's PNG as tools/m9_prep.py wrote it (8-bit greyscale, 1920 x 1620) into out, the frame's
// 3,110,400 bytes: the Y plane, then the interleaved CbCr plane. Returns their SHA-256.
std::string load_nv12(const std::string& png, std::vector<uint8_t>& out) {
    const cv::Mat g = cv::imread(png, cv::IMREAD_UNCHANGED);
    if (g.empty())
        throw std::runtime_error("cannot decode " + png);
    if (g.type() != CV_8UC1 || g.cols != kFrameW || g.rows != kPngH)
        throw std::runtime_error(png + " is not an 8-bit greyscale image of 1920x1620");
    out.resize(kFrameBytes);
    for (int r = 0; r < kPngH; r++)
        std::memcpy(out.data() + size_t(r) * kFrameW, g.ptr<uint8_t>(r), kFrameW);
    return sha256_hex(out.data(), out.size());
}

// Decodes a PNG as tools/m4_prep.py wrote it into the slot as RGB and returns its SHA-256 (the rgb mode).
std::string load_rgb(const std::string& png, uint8_t* slot, int w, int h) {
    cv::Mat bgr = cv::imread(png, cv::IMREAD_COLOR | cv::IMREAD_IGNORE_ORIENTATION);
    if (bgr.empty())
        throw std::runtime_error("cannot decode " + png);
    if (bgr.cols != w || bgr.rows != h)
        throw std::runtime_error(png + " is not " + std::to_string(w) + "x" + std::to_string(h));
    cv::Mat rgb(h, w, CV_8UC3, slot);
    cv::cvtColor(bgr, rgb, cv::COLOR_BGR2RGB);
    if (rgb.data != slot)
        throw std::runtime_error("cvtColor did not write into the slot");
    return sha256_hex(slot, size_t(w) * h * 3);
}

void dmabuf_sync(int fd, uint64_t flags) {
    dma_buf_sync s{flags};
    if (ioctl(fd, DMA_BUF_IOCTL_SYNC, &s) != 0)
        throw std::runtime_error("DMA_BUF_IOCTL_SYNC failed");
}

std::string descriptor_text(const AVDRMFrameDescriptor& d, int w, int h) {
    std::string s = std::to_string(d.nb_objects) + " object(s)";
    for (int i = 0; i < d.nb_objects; i++)
        s += " of " + std::to_string(d.objects[i].size) + " bytes modifier " +
             std::to_string(static_cast<unsigned long long>(d.objects[i].format_modifier));
    s += "; " + std::to_string(d.nb_layers) + " layer(s)";
    for (int l = 0; l < d.nb_layers; l++) {
        const AVDRMLayerDescriptor& layer = d.layers[l];
        char fourcc[5] = {char(layer.format & 0xff), char((layer.format >> 8) & 0xff), char((layer.format >> 16) & 0xff),
                          char((layer.format >> 24) & 0xff), 0};
        s += std::string(" ") + fourcc + " with " + std::to_string(layer.nb_planes) + " planes";
        for (int p = 0; p < layer.nb_planes; p++)
            s += " [object " + std::to_string(layer.planes[p].object_index) + " offset " +
                 std::to_string(layer.planes[p].offset) + " pitch " + std::to_string(layer.planes[p].pitch) + "]";
    }
    return s + "; frame " + std::to_string(w) + "x" + std::to_string(h);
}

// §1: the injected frame. One dma-heap buffer of the decoder's object size, laid out as the decoder's
// 1080p frames are, and an AVFrame with the DRM PRIME descriptor that prepare reads: one object, one NV12
// layer of two planes, pitch 1920, the chroma plane at offset 1920 x 1088, DRM_FORMAT_MOD_LINEAR. The frame
// has no hw_frames_ctx and no buffer references: prepare reads data[0], width and height only.
class FrameBuffer {
public:
    FrameBuffer() = default;
    FrameBuffer(const FrameBuffer&) = delete;
    FrameBuffer& operator=(const FrameBuffer&) = delete;
    ~FrameBuffer() {
        if (frame_) {
            frame_->data[0] = nullptr;
            av_frame_free(&frame_);
        }
        if (virt_ != MAP_FAILED)
            munmap(virt_, kObjectBytes);
        if (fd_ >= 0)
            close(fd_);
    }

    // Allocates the buffer in /dev/dma_heap/<heap> and fills it with 0. Throws if it cannot.
    void open(const std::string& heap) {
        heap_ = heap;
        const int hfd = ::open(("/dev/dma_heap/" + heap).c_str(), O_RDONLY | O_CLOEXEC);
        if (hfd < 0)
            throw std::runtime_error("cannot open /dev/dma_heap/" + heap);
        dma_heap_allocation_data d{};
        d.len = kObjectBytes;
        d.fd_flags = O_RDWR | O_CLOEXEC;
        const int r = ioctl(hfd, DMA_HEAP_IOCTL_ALLOC, &d);
        close(hfd);
        if (r < 0)
            throw std::runtime_error("dma-heap allocation in " + heap + " failed");
        fd_ = static_cast<int>(d.fd);
        virt_ = mmap(nullptr, kObjectBytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd_, 0);
        if (virt_ == MAP_FAILED)
            throw std::runtime_error("mmap of the frame buffer failed");
        dmabuf_sync(fd_, DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
        std::memset(virt_, 0, kObjectBytes);
        dmabuf_sync(fd_, DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE);

        desc_ = AVDRMFrameDescriptor{};
        desc_.nb_objects = 1;
        desc_.objects[0].fd = fd_;
        desc_.objects[0].size = kObjectBytes;
        desc_.objects[0].format_modifier = DRM_FORMAT_MOD_LINEAR;
        desc_.nb_layers = 1;
        desc_.layers[0].format = DRM_FORMAT_NV12;
        desc_.layers[0].nb_planes = 2;
        desc_.layers[0].planes[0].object_index = 0;
        desc_.layers[0].planes[0].offset = 0;
        desc_.layers[0].planes[0].pitch = kPitch;
        desc_.layers[0].planes[1].object_index = 0;
        desc_.layers[0].planes[1].offset = static_cast<ptrdiff_t>(kChromaOffset);
        desc_.layers[0].planes[1].pitch = kPitch;
        frame_ = av_frame_alloc();
        if (!frame_)
            throw std::runtime_error("av_frame_alloc failed");
        frame_->format = AV_PIX_FMT_DRM_PRIME;
        frame_->width = kFrameW;
        frame_->height = kFrameH;
        frame_->data[0] = reinterpret_cast<uint8_t*>(&desc_);
    }

    // §1: one frame's 3,110,400 bytes into the buffer, through this mapping, between exactly one
    // START(WRITE) and one END(WRITE): the Y rows, the 8 rows of 0 between, then the CbCr rows.
    void write(const uint8_t* nv12) {
        auto* p = static_cast<uint8_t*>(virt_);
        dmabuf_sync(fd_, DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
        std::memcpy(p, nv12, kLumaBytes);
        std::memset(p + kLumaBytes, 0, kChromaOffset - kLumaBytes);
        std::memcpy(p + kChromaOffset, nv12 + kLumaBytes, kChromaBytes);
        dmabuf_sync(fd_, DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE);
    }

    const AVFrame* frame() const { return frame_; }
    const std::string& heap() const { return heap_; }
    std::string describe() const {
        return descriptor_text(desc_, kFrameW, kFrameH) +
               "; AVFrame format AV_PIX_FMT_DRM_PRIME, no hw_frames_ctx; rows 1080 to 1087 of the luma plane 0, "
               "the bytes after the chroma rows 0";
    }

private:
    int fd_ = -1;
    void* virt_ = MAP_FAILED;
    std::string heap_;
    AVDRMFrameDescriptor desc_{};
    AVFrame* frame_ = nullptr;
};

std::string heap_option(const Args& a) {
    const std::string heap = a.count("heap") ? a.at("heap") : kHeaps[0];
    if (std::find_if(std::begin(kHeaps), std::end(kHeaps), [&](const char* h) { return heap == h; }) == std::end(kHeaps))
        refuse("--heap is system-uncached-dma32, system-dma32 or cma (M9 §5)");
    return heap;
}

std::string header_text(const Header& h) {
    std::string s;
    for (const auto& [k, v] : h)
        s += "# " + k + ": " + v + "\n";
    return s;
}

FILE* open_table(const std::string& path, const Header& header, const char* columns) {
    FILE* f = std::fopen(path.c_str(), "w");
    if (!f)
        throw std::runtime_error("cannot write " + path);
    std::fputs(header_text(header).c_str(), f);
    std::fputs(columns, f);
    return f;
}

void close_table(FILE* f, const std::string& path) {
    if (!f)
        return;
    if (std::ferror(f) || std::fclose(f) != 0)
        throw std::runtime_error("writing " + path + " failed");
}

// A value as a CSV field: quoted, with its quotes doubled, when it holds a comma, a quote or a line break.
std::string csv_field(const std::string& v) {
    if (v.find_first_of(",\"\r\n") == std::string::npos)
        return v;
    std::string out = "\"";
    for (char c : v)
        out += c == '"' ? std::string("\"\"") : std::string(1, c);
    return out + "\"";
}

void write_key_values(const std::string& path, const Header& header, const Header& rows, bool echo) {
    FILE* f = open_table(path, header, "key,value\n");
    for (const auto& [k, v] : rows) {
        std::fprintf(f, "%s,%s\n", k.c_str(), csv_field(v).c_str());
        if (echo)
            std::printf("%s: %s\n", k.c_str(), v.c_str());
    }
    close_table(f, path);
}

// Whether a directory's entries were flushed to the disk (fsync of the directory): a file or directory made in it
// is then there after a reset of the board.
bool sync_directory(const std::string& dir) {
    const int fd = ::open(dir.empty() ? "." : dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    const bool flushed = fd >= 0 && fsync(fd) == 0;
    if (fd >= 0)
        close(fd);
    return flushed;
}

// A key,value file as write_key_values writes it, flushed to the disk: the file, then the directory that holds it.
// Throws when a step fails; the file may then be there, whole or in part.
void write_key_values_synced(const std::string& path, const Header& header, const Header& rows, bool echo) {
    FILE* f = open_table(path, header, "key,value\n");
    for (const auto& [k, v] : rows) {
        std::fprintf(f, "%s,%s\n", k.c_str(), csv_field(v).c_str());
        if (echo)
            std::printf("%s: %s\n", k.c_str(), v.c_str());
    }
    const bool flushed = !std::ferror(f) && std::fflush(f) == 0 && fsync(fileno(f)) == 0;
    if (std::fclose(f) != 0 || !flushed)
        throw std::runtime_error("writing " + path + " failed");
    if (!sync_directory(fs::path(path).parent_path().string()))
        throw std::runtime_error("flushing the directory of " + path + " to the disk failed");
}

// §4: the mark of a pass that started, <record>/pass_started.csv (the header comment): a key,value file with the
// pass's header, flushed to the disk with its directory before the first image is read, so that a record shows
// that its pass began whatever ends it, a reset of the board too. If a step fails the mark is removed again before
// the tool refuses the pass: a record must not say that a pass started which did not.
void write_started(const std::string& record, const Header& header, const Header& rows) {
    const std::string path = record + "/pass_started.csv";
    try {
        write_key_values_synced(path, header, rows, false);
    } catch (const std::exception&) {
        ::unlink(path.c_str());
        sync_directory(record);
        throw;
    }
}

// detections.tsv's rows, as tools/m4_coco.py's detection_rows: floats as %.9g.
void write_detections(FILE* f, long id, const std::vector<Detection>& dets) {
    for (size_t n = 0; n < dets.size(); n++) {
        const auto& d = dets[n];
        std::fprintf(f, "%ld\t%zu\t%d\t%.9g\t%.9g\t%.9g\t%.9g\t%.9g\n", id, n, d.cls, d.score, d.x1, d.y1, d.x2, d.y2);
    }
}

// The model's name by its SHA-256: YOLOv8n, or M9's YOLOv8s once its SHA-256 is fixed (core/report.h).
std::string model_name(const std::string& sha) {
    if (sha == kYolov8nSha256)
        return "yolov8n";
    if (kYolov8sSha256[0] != '\0' && sha == kYolov8sSha256)
        return "yolov8s";
    return "";
}

// rknn_outputs_get's outputs for the input from a separate context, as NpuContexts::reference_outputs,
// but throwing on failure, so that the pass records the reason in pass.csv (§4).
std::vector<std::string> reference_outputs(const std::string& model, const NpuContexts& npu, const uint8_t* input,
                                           size_t size) {
    rknn_context ref = 0;
    if (rknn_init(&ref, const_cast<char*>(model.data()), model.size(), NpuContexts::kInitFlags, nullptr) != RKNN_SUCC)
        throw std::runtime_error("the reference context: rknn_init failed");
    rknn_input in{};
    in.index = 0;
    in.type = RKNN_TENSOR_UINT8;
    in.fmt = RKNN_TENSOR_NHWC;
    in.size = static_cast<uint32_t>(size);
    in.buf = const_cast<uint8_t*>(input);
    std::vector<rknn_output> out(npu.outputs.size());
    for (auto& o : out)
        o.want_float = 0;
    const bool ok = rknn_inputs_set(ref, 1, &in) == RKNN_SUCC && rknn_run(ref, nullptr) == RKNN_SUCC &&
                    rknn_outputs_get(ref, static_cast<uint32_t>(out.size()), out.data(), nullptr) == RKNN_SUCC;
    std::vector<std::string> result;
    if (ok) {
        for (auto& o : out)
            result.emplace_back(static_cast<const char*>(o.buf), o.size);
        rknn_outputs_release(ref, static_cast<uint32_t>(out.size()), out.data());
    }
    rknn_destroy(ref);
    if (!ok)
        throw std::runtime_error("the reference context: rknn_inputs_set, rknn_run or rknn_outputs_get failed");
    return result;
}

// "<sha256>  <file>" lines of a dump.sha256, as a map from file to SHA-256.
std::map<std::string, std::string> read_sha256_lines(const std::string& path) {
    std::map<std::string, std::string> m;
    std::istringstream in(read_text(path));
    for (std::string line; std::getline(in, line);)
        if (line.size() > 66 && line[64] == ' ' && line[65] == ' ')
            m[line.substr(66)] = line.substr(0, 64);
    return m;
}

// A key,value file of a record as write_key_values writes it: its "# key: value" header lines, and its rows
// after the column line, a quoted value unquoted.
struct KeyValues {
    std::map<std::string, std::string> header, rows;
};

KeyValues read_key_values(const std::string& path) {
    const std::string text = read_text(path);
    KeyValues kv;
    size_t pos = 0;
    while (text.compare(pos, 2, "# ") == 0) {
        const size_t end = std::min(text.find('\n', pos), text.size());
        const std::string line = text.substr(pos + 2, end - pos - 2);
        const size_t colon = line.find(": ");
        if (colon == std::string::npos)
            throw std::runtime_error(path + ": a header line without \": \"");
        kv.header[line.substr(0, colon)] = line.substr(colon + 2);
        pos = std::min(end + 1, text.size());
    }
    if (text.compare(pos, 10, "key,value\n") != 0)
        throw std::runtime_error(path + ": no key,value rows");
    pos += 10;
    while (pos < text.size()) {
        const size_t comma = text.find(',', pos);
        if (comma == std::string::npos)
            throw std::runtime_error(path + ": a row without a value");
        const std::string key = text.substr(pos, comma - pos);
        std::string value;
        pos = comma + 1;
        if (pos < text.size() && text[pos] == '"') {  // csv_field's quoting: quotes doubled
            pos++;
            for (;;) {
                const size_t q = text.find('"', pos);
                if (q == std::string::npos)
                    throw std::runtime_error(path + ": an open quote");
                value += text.substr(pos, q - pos);
                pos = q + 1;
                if (pos < text.size() && text[pos] == '"') {
                    value += '"';
                    pos++;
                    continue;
                }
                break;
            }
            pos = std::min(text.find('\n', pos), text.size());
        } else {
            const size_t end = std::min(text.find('\n', pos), text.size());
            value = text.substr(pos, end - pos);
            pos = end;
        }
        kv.rows[key] = value;
        pos = std::min(pos + 1, text.size());
    }
    return kv;
}

// §1: a pass compares "with the dump of §8 step 3", its own trial. compare is that dump's directory, in the
// record that holds its pass.csv and dump.sha256. Throws unless that record is a valid pass of run kind check
// whose header has each of same's values (this pass's model, manifest file, arms, C's second run, heap, frame
// descriptor and guard limit, the runtime's version, and the three backends' descriptions as the header writes
// them, the heap of C's slots among them), whose dump.sha256 is the file its pass.csv records, and which dumped
// at least the images this pass compares.
void require_trial(const std::string& compare, const Header& same, long compared) {
    const std::string path = compare + "/../pass.csv", list = compare + "/../dump.sha256";
    const KeyValues trial = read_key_values(path);
    const auto get = [](const std::map<std::string, std::string>& m, const std::string& k) {
        const auto it = m.find(k);
        return it == m.end() ? std::string("(not there)") : it->second;
    };
    if (get(trial.header, "run_kind") != "check" || get(trial.rows, "valid") != "1")
        throw std::runtime_error(path + " is not a valid pass of run kind check: the dump compared with is that of "
                                        "§8 step 3's trial (M9 §1)");
    for (const auto& [k, v] : same)
        if (get(trial.header, k) != v)
            throw std::runtime_error(path + ": its " + k + " is " + get(trial.header, k) + " and this pass's is " + v +
                                     ": the dump compared with is not this pass's trial (M9 §1, §8 step 3)");
    if (file_sha256(list).empty() || file_sha256(list) != get(trial.rows, "sha256_dump_sha256"))
        throw std::runtime_error(list + " is not the file its pass.csv records (sha256_dump_sha256)");
    const std::string dumped = get(trial.rows, "dumped_images");
    char* end = nullptr;
    const long n = std::strtol(dumped.c_str(), &end, 10);
    if (dumped.empty() || *end || n < compared)
        throw std::runtime_error(path + ": the trial dumped " + dumped + " images, and this pass compares " +
                                 std::to_string(compared));
}

Header common_header(const std::string& kind, const std::string& freeze_m9, const std::string& record) {
    return {
        {"start_time_utc", utc_now("%Y-%m-%dT%H:%M:%SZ")},
        {"run_kind", kind},
        {"prereg_v1_commit", kPreregCommit},
        {"freeze_m1_commit", kFreezeM1Commit},
        {"prereg_m9_commit", kPreregM9Commit},
        {"freeze_m9_commit", freeze_m9},
        {"amendment", LATEST_AMENDMENT},
        {"code_commit", CODE_COMMIT},
        {"record", fs::path(record).filename().string()},
        {"ntp_synchronized", command_output("timedatectl show -p NTPSynchronized --value")},
    };
}

std::string outputs_rows(const std::vector<rknn_tensor_attr>& attrs) {
    std::string s;
    for (size_t k = 0; k < attrs.size(); k++) {
        const auto& a = attrs[k];
        std::string dims;
        for (uint32_t d = 0; d < a.n_dims; d++)
            dims += (d ? "x" : "") + std::to_string(a.dims[d]);
        s += std::to_string(k) + "," + a.name + "," + dims + "," + std::to_string(a.zp) + "," + fmt("%.9g", a.scale) + "\n";
    }
    return s;
}

std::string fixed_clocks(const std::string& path) {
    std::string out;
    std::istringstream in(read_text(path));
    for (std::string line; std::getline(in, line);)
        if (!line.empty())
            out += (out.empty() ? "" : "; ") + line;
    return out;
}

std::string objects_json(const char* const* objects, int n) {
    std::string s = "{";
    for (int i = 0; i < n; i++)
        s += std::string(i ? ", " : "") + json_string(objects[i]) + ": " + json_string(file_sha256(objects[i]));
    return s + "}";
}

// The MAE of two model inputs over the band (§1: the 640 x 360 image band of the slot).
double band_mae(const std::vector<uint8_t>& a, const std::vector<uint8_t>& b, const Band& band, int model_w) {
    uint64_t sum = 0;
    for (int y = band.y; y < band.y + band.h; y++) {
        const uint8_t* pa = a.data() + (size_t(y) * model_w + band.x) * 3;
        const uint8_t* pb = b.data() + (size_t(y) * model_w + band.x) * 3;
        for (int i = 0; i < band.w * 3; i++)
            sum += static_cast<uint64_t>(pa[i] > pb[i] ? pa[i] - pb[i] : pb[i] - pa[i]);
    }
    return static_cast<double>(sum) / (double(band.w) * band.h * 3);
}

// Whether every element of the model input outside the band is 114 (§1, §4).
bool border_is_pad(const std::vector<uint8_t>& t, const Band& band, int model_w, int model_h) {
    for (int y = 0; y < model_h; y++) {
        const uint8_t* row = t.data() + size_t(y) * model_w * 3;
        const bool in_rows = y >= band.y && y < band.y + band.h;
        for (int x = 0; x < model_w; x++) {
            if (in_rows && x >= band.x && x < band.x + band.w)
                continue;
            if (row[x * 3] != kPad || row[x * 3 + 1] != kPad || row[x * 3 + 2] != kPad)
                return false;
        }
    }
    return true;
}

// A "<key>:  <n> kB" line of /proc/self/status, as its number; -1 if it cannot be read.
long status_kb(const char* key) {
    std::ifstream f("/proc/self/status");
    const std::string prefix = std::string(key) + ":";
    for (std::string line; std::getline(f, line);)
        if (line.rfind(prefix, 0) == 0)
            return std::strtol(line.c_str() + prefix.size(), nullptr, 10);
    return -1;
}

// The highest temperature of the board's thermal zones now, in m°C, with its zone's type; -1 if none can be read.
long hottest_zone_mc(std::string* zone) {
    long best = -1;
    std::error_code ec;
    for (const auto& entry : fs::directory_iterator("/sys/class/thermal", ec)) {
        if (entry.path().filename().string().rfind("thermal_zone", 0) != 0)
            continue;
        std::ifstream temp(entry.path() / "temp"), type(entry.path() / "type");
        long mc = -1;
        std::string name;
        if (temp >> mc && mc > best) {
            best = mc;
            std::getline(type, name);
            *zone = name;
        }
    }
    return best;
}

// One arm of a pass: its backend, its own contexts, and its tensor of the current image.
struct Arm {
    std::string name;  // b, c or r
    NpuContexts npu;
    std::unique_ptr<Backend> backend;
    std::vector<uint8_t> tensor;
};

// prepare, bind and rknn_run of one arm on a frame into a slot; then its tensor, read after the NPU ran.
void run_arm(Arm& a, const AVFrame* frame, int channel, int slot, std::vector<uint8_t>& tensor) {
    a.backend->prepare(frame, channel, slot);
    a.backend->bind(a.npu, 0, slot);
    if (rknn_run(a.npu.ctx[0], nullptr) != RKNN_SUCC)
        throw std::runtime_error("rknn_run failed (arm " + a.name + ")");
    a.backend->read_slot(slot, tensor.data());
}

// The tables and counts of one arm's detections in a pass (c2 is C's second run, §5 (iii)).
struct Lane {
    explicit Lane(std::string l) : label(std::move(l)) {}
    std::string label;
    FILE *md = nullptr, *mi = nullptr, *pd = nullptr, *pi = nullptr;
    std::string map_dets, map_images, pipe_dets, pipe_images;
    long map_n = 0, pipe_n = 0, tied = 0, references = 0, compared = 0, differ = 0, listed = 0;
};

int run_pass(const Args& a) {
    only(a, {"model", "manifest", "inputs", "record", "out", "run-kind", "freeze-m9-commit", "fixed-clocks", "limit",
             "dump", "chunk", "compare-dump", "heap", "c-twice", "guard-mae", "keep-inputs"});
    const std::string model = need(a, "model"), record = need(a, "record"), out = need(a, "out");
    const std::string kind = need(a, "run-kind"), freeze_m9 = need(a, "freeze-m9-commit");
    const long limit = number(a, "limit", 0, 1), dump = number(a, "dump", kDumpImages, 0);
    const long chunk = number(a, "chunk", 500, 1);
    const std::string compare = a.count("compare-dump") ? a.at("compare-dump") : "";
    const std::string heap = heap_option(a);
    const bool c_twice = yes_no(a, "c-twice", false);
    const double guard_limit = guard_option(a);
    const std::string model_sha = file_sha256(model), name = model_name(model_sha);
    std::string objects_missing;
    for (const char* o : kPostObjects)
        if (file_sha256(o).empty())
            objects_missing += std::string(" ") + o;
    for (const char* o : kPrepObjects)
        if (file_sha256(o).empty())
            objects_missing += std::string(" ") + o;
    for (const char* o : {kMapRuleObject, kNpuObject})
        if (file_sha256(o).empty())
            objects_missing += std::string(" ") + o;
    Manifest m;
    try {
        m = read_manifest(need(a, "manifest"), "nv12_sha256");
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    M9PassChoice choice;
    choice.kind = kind;
    choice.model_sha = model_sha;
    choice.freeze_m9 = freeze_m9;
    choice.root = geteuid() == 0;
    choice.fixed_clocks = a.count("fixed-clocks");
    choice.limit = a.count("limit") ? limit : 0;
    choice.compare_dump = !compare.empty();
    choice.dump = dump;
    choice.objects = objects_missing.empty();
    choice.manifest_images = static_cast<long>(m.ids.size());
    choice.heap_given = a.count("heap");
    choice.c_twice_given = a.count("c-twice");
    choice.guard_mae_given = a.count("guard-mae");
    if (const std::string problem = m9_pass_rule_problem(choice, kYolov8sSha256); !problem.empty())
        refuse(problem + (objects_missing.empty() ? "" : "; no" + objects_missing) + " (model " + model + ", SHA-256 " +
               model_sha + ")");
    if (name.empty())
        refuse(model + " is neither YOLOv8n nor M9's YOLOv8s (§1): SHA-256 " + model_sha);
    std::string model_bytes, clocks = "none";
    try {
        model_bytes = read_text(model);
        if (a.count("fixed-clocks"))
            clocks = fixed_clocks(a.at("fixed-clocks"));
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    const long n = limit ? std::min<long>(limit, m.ids.size()) : static_cast<long>(m.ids.size());
    // A record holds one pass: one that started there, whether or not it ended (pass_started.csv, §4), stays as
    // it is, and its repetition goes to a record of its own ("both are kept").
    if (fs::exists(record + "/pass.csv") || fs::exists(record + "/pass_started.csv") || fs::exists(out))
        refuse("the record already has a pass.csv or a pass_started.csv, or " + out +
               " exists: a pass writes new ones, in a record of its own");
    const std::string inputs = need(a, "inputs");
    // §4: "the frames are on the board whole before the first pass starts". A pass one of whose frames is not
    // there does not start, and leaves no mark of one that did.
    for (long i = 0; i < n; i++) {
        std::error_code ec;
        if (const std::string png = input_path(inputs, chunk, i, m.ids[i]); !fs::is_regular_file(png, ec))
            refuse("no frame " + png + ": every frame of the pass must be there before it starts (M9 §4; --inputs, "
                   "--chunk)");
    }

    pin_current_thread({4, 5, 6, 7});
    cv::setNumThreads(1);  // PROTOCOL §8
    // §1: the three arms, the pipeline's backends unchanged, each with its own contexts. C has three slots:
    // one per run of an image (§5 (iii)) and one for the guard's second prepare (§4).
    std::vector<std::unique_ptr<Arm>> arms;
    for (const char* arm : {"b", "c", "r"}) {
        arms.push_back(std::make_unique<Arm>());
        arms.back()->name = arm;
    }
    Arm &B = *arms[0], &C = *arms[1], &R = *arms[2];
    B.backend = make_cpu_copy(opencv_interpolation());
    C.backend = make_zero_copy_rga(model, rga_interpolation());
    R.backend = make_cpu_copy(cv::INTER_LINEAR);
    for (auto& arm : arms)
        arm->npu.open(model);  // dies (exit 1) if the runtime refuses the model
    const int mw = B.npu.model_w(), mh = B.npu.model_h();
    const Band band = letterbox_band(kFrameW, kFrameH, mw, mh);
    const size_t tensor_bytes = size_t(mw) * mh * 3;
    FrameBuffer frame;
    std::map<std::string, std::string> compare_sha;
    std::vector<Lane> lanes;
    for (const char* label : {"b", "c", "r"})
        lanes.emplace_back(label);
    if (c_twice)
        lanes.emplace_back("c2");
    const std::string arms_text = std::string("b c r") + (c_twice ? " c2" : "");
    const std::string guard_text = fmt("%.17g", guard_limit);
    try {
        // §5: the nine outputs of the zoo's YOLOv8 export with YOLOv8n's layout, or no pass with this model.
        yolov8_map_check_layout(B.npu.outputs);
        frame.open(heap);
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    // Before the trial is compared: a backend's description is complete once it is initialized (C's says which
    // heap its slots came from).
    B.backend->init(B.npu, 1);
    C.backend->init(C.npu, 3);
    R.backend->init(R.npu, 1);
    for (auto& arm : arms)
        arm->tensor.resize(tensor_bytes);
    const std::string backend_b = "{" + B.backend->describe() + "}", backend_c = "{" + C.backend->describe() + "}";
    const std::string backend_r = "{" + R.backend->describe() + "}";
    try {
        // §1: the dump compared with must be §8 step 3's, this pass's own trial, whole, as its record's
        // dump.sha256 lists it.
        if (!compare.empty()) {
            require_trial(compare,
                          {{"model_sha256", model_sha},
                           {"manifest_sha256", m.sha256},
                           {"manifest_rows_sha256", m.rows_sha256},
                           {"arms", arms_text},
                           {"c_twice", c_twice ? "yes" : "no"},
                           {"frame_heap", frame.heap()},
                           {"frame_descriptor", frame.describe()},
                           {"guard_mae", guard_text},
                           {"sdk_version", B.npu.sdk_version},
                           {"backend_b", backend_b},
                           {"backend_c", backend_c},
                           {"backend_r", backend_r}},
                          std::min(n, dump));
            compare_sha = read_sha256_lines(compare + "/../dump.sha256");
            for (long i = 0; i < std::min(n, dump); i++)
                for (const Lane& lane : lanes)
                    for (size_t k = 0; k < B.npu.outputs.size(); k++) {
                        const std::string file = image_name(m.ids[i]) + "_" + lane.label + "_out" + std::to_string(k) + ".i8";
                        const std::string bytes = read_text(compare + "/" + file);
                        if (!compare_sha.count(file) || sha256_hex(bytes) != compare_sha[file] ||
                            bytes.size() != B.npu.outputs[k].size)
                            throw std::runtime_error(compare + "/" + file + " is not the one its record's dump.sha256 lists");
                    }
        }
        fs::create_directories(record + "/dump");
        // The record's directory itself is on the disk, in the directory that holds it, before anything is
        // written into it (pass_started.csv then flushes the record's own entries).
        if (!sync_directory(fs::absolute(record + "/dump").lexically_normal().parent_path().parent_path().string()))
            throw std::runtime_error("flushing the directory that holds " + record + " to the disk failed");
        for (const Lane& lane : lanes) {
            fs::create_directories(out + "/" + lane.label + "/map");
            fs::create_directories(out + "/" + lane.label + "/pipeline");
        }
    } catch (const std::exception& e) {
        refuse(e.what());
    }

    const std::string map_rule = "yolov8_map: conf 0.001, first 30000, class-wise greedy NMS at IoU 0.7, max 300";
    const std::string pipe_rule = "yolov8_post, conf 0.25, NMS 0.45";
    Header header = common_header(kind, freeze_m9, record);
    const Header pass_fields = {
        {"model", name},
        {"model_file", fs::path(model).filename().string()},
        {"model_sha256", model_sha},
        {"precision", "int8"},
        {"map_rule", map_rule},
        {"pipeline_post", pipe_rule},
        {"manifest", need(a, "manifest")},
        {"manifest_sha256", m.sha256},
        {"manifest_rows_sha256", m.rows_sha256},
        {"images_planned", std::to_string(n)},
        {"arms", arms_text},
        {"c_twice", c_twice ? "yes" : "no"},
        {"sdk_version", B.npu.sdk_version},
        {"npu", "each arm its own contexts, context 0 on NPU core 0, M1's output bindings"},
        {"backend_b", backend_b},
        {"backend_c", backend_c},
        {"backend_r", backend_r},
        {"frame_heap", frame.heap()},
        {"frame_descriptor", frame.describe()},
        {"guard_mae", guard_text},
        {"compare_dump_sha256", compare.empty() ? "none" : file_sha256(compare + "/../dump.sha256")},
        {"fixed_clocks", clocks},
        {"user", geteuid() == 0 ? "root" : "not root"},
        {"post_objects_sha256", post_objects_json()},
        {"map_rule_object_sha256", file_sha256(kMapRuleObject)},
        {"preprocess_objects_sha256", objects_json(kPrepObjects, kPrepObjectCount)},
        {"npu_object_sha256", file_sha256(kNpuObject)},
    };
    header.insert(header.end(), pass_fields.begin(), pass_fields.end());

    const char* det_columns = "image_id\trank\tclass\tscore\tx1\ty1\tx2\ty2\n";
    const char* image_columns = "image_id\tcandidates\tdetections\ttied\n";
    FILE* tensors = nullptr;
    const std::string tensors_path = record + "/tensors.tsv";
    try {
        FILE* f = open_table(record + "/outputs.csv", header, "output,name,dims,zp,scale\n");
        std::fputs(outputs_rows(B.npu.outputs).c_str(), f);
        close_table(f, record + "/outputs.csv");
        for (Lane& lane : lanes) {
            // The detections files' headers: the pass's, with the arm, the pass's name and its rule.
            Header map_header = header, pipe_header = header;
            map_header.push_back({"arm", lane.label});
            map_header.push_back({"pass", "int8_" + name + "_" + lane.label});
            map_header.push_back({"rule", map_rule});
            pipe_header.push_back({"arm", lane.label});
            pipe_header.push_back({"pass", "int8_" + name + "_" + lane.label + "_pipeline"});
            pipe_header.push_back({"rule", pipe_rule});
            const std::string base = out + "/" + lane.label;
            lane.map_dets = base + "/map/detections.tsv";
            lane.map_images = base + "/map/images.tsv";
            lane.pipe_dets = base + "/pipeline/detections.tsv";
            lane.pipe_images = base + "/pipeline/images.tsv";
            lane.md = open_table(lane.map_dets, map_header, det_columns);
            lane.mi = open_table(lane.map_images, map_header, image_columns);
            lane.pd = open_table(lane.pipe_dets, pipe_header, det_columns);
            lane.pi = open_table(lane.pipe_images, pipe_header, image_columns);
        }
        tensors = open_table(tensors_path, header,
                             "image_id\tmae_c\tmae_r\tborder_b\tborder_c\tborder_r\tguard\tmae_c_again\tmae_c_prev_b"
                             "\tmae_c2\tborder_c2\tguard_c2\tmae_c2_again\tmae_c2_prev_b\n");
    } catch (const std::exception& e) {
        refuse(e.what());
    }

    long done = 0;
    std::string hottest = "none";
    long temp_max_mc = hottest_zone_mc(&hottest);
    const auto read_temperature = [&] {
        std::string zone;
        const long mc = hottest_zone_mc(&zone);
        if (mc > temp_max_mc) {
            temp_max_mc = mc;
            hottest = zone;
        }
    };
    double t_decode = 0, t_arms = 0, t_post = 0;
    std::string reason = "none", dump_lines, listed_images;
    std::vector<uint8_t> nv12, again(tensor_bytes), c2(tensor_bytes), prev_b;
    const auto started = std::chrono::steady_clock::now();
    const auto seconds = [](auto t0) { return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); };

    // The bound outputs of arm's context 0, after a run: the reference check, the dump and both rules.
    const auto outputs_of = [&](Arm& arm, Lane& lane, const std::vector<uint8_t>& tensor, long i, long id) {
        const auto ptrs = arm.npu.output_ptrs(0);
        if (i % kReferenceEvery == 0) {
            const auto ref = reference_outputs(model_bytes, arm.npu, tensor.data(), tensor.size());
            for (size_t k = 0; k < ref.size(); k++)
                if (ref[k].size() != arm.npu.outputs[k].size || std::memcmp(ref[k].data(), ptrs[k], ref[k].size()) != 0)
                    throw std::runtime_error("image " + image_name(id) + ", arm " + lane.label +
                                             ": the bound outputs differ from rknn_outputs_get (M9 §4)");
            lane.references++;
        }
        if (i < dump) {
            bool differs = false;
            for (size_t k = 0; k < ptrs.size(); k++) {
                const std::string file = image_name(id) + "_" + lane.label + "_out" + std::to_string(k) + ".i8";
                std::ofstream f(record + "/dump/" + file, std::ios::binary);
                f.write(reinterpret_cast<const char*>(ptrs[k]), arm.npu.outputs[k].size);
                f.close();  // the last bytes are written here: a failure of the close is one of the write
                if (!f)
                    throw std::runtime_error("writing " + record + "/dump/" + file + " failed");
                const std::string sha = sha256_hex(reinterpret_cast<const uint8_t*>(ptrs[k]), arm.npu.outputs[k].size);
                dump_lines += sha + "  " + file + "\n";
                if (!compare.empty())
                    differs |= sha != compare_sha[file];
            }
            if (!compare.empty()) {
                lane.compared++;
                lane.differ += differs;
            }
        }
        const auto t0 = std::chrono::steady_clock::now();
        const MapResult r = yolov8_map(ptrs, arm.npu.outputs, mw, mh);
        write_detections(lane.md, id, r.dets);
        std::fprintf(lane.mi, "%ld\t%ld\t%zu\t%d\n", id, r.candidates, r.dets.size(), int(r.tied));
        const std::vector<Detection> p = yolov8_post(ptrs, arm.npu.outputs, mw, mh, kPipeConf, kPipeNms);
        write_detections(lane.pd, id, p);
        std::fprintf(lane.pi, "%ld\t-1\t%zu\t0\n", id, p.size());
        t_post += seconds(t0);
        lane.map_n += static_cast<long>(r.dets.size());
        lane.pipe_n += static_cast<long>(p.size());
        lane.tied += r.tied;
    };
    // §4's guard for one run of C: its tensor against B's, after that tensor has run on the NPU. The decision is
    // core/run_rules.h's m9_guard. Returns the row's three fields.
    const auto guard = [&](const std::vector<uint8_t>& c_tensor, int spare_slot, double mae, long i, long id,
                           Lane& lane) -> std::string {
        if (!m9_guard_asks(mae, guard_limit))
            return "none\t\t";
        C.backend->prepare(frame.frame(), 0, spare_slot);  // once more, on the same buffer, into another slot
        C.backend->read_slot(spare_slot, again.data());
        const double mae_again = band_mae(again, B.tensor, band, mw);
        const bool has_previous = i > 0;  // the first image has none
        const double mae_previous = has_previous ? band_mae(c_tensor, prev_b, band, mw) : 0.0;
        const M9Guard outcome = m9_guard(mae, mae_again, has_previous, mae_previous, guard_limit);
        const std::string what = "image " + image_name(id) + ", arm " + lane.label + ": C's tensor has MAE " +
                                 fmt("%.17g", mae) + " against B's and " + fmt("%.17g", mae_again) +
                                 " when prepared once more";
        if (outcome == M9Guard::StaleThis)
            throw std::runtime_error(what + ", the limit being " + guard_text +
                                     ": its first read was not of this frame (M9 §4)");
        if (outcome == M9Guard::StalePrevious)
            throw std::runtime_error(what + ", and " + fmt("%.17g", mae_previous) +
                                     " against B's of the previous image, the limit being " + guard_text +
                                     ": C read the previous frame (M9 §4)");
        lane.listed++;  // M9Guard::Listed: above the limit in both reads, and not the previous frame
        listed_images += (listed_images.empty() ? "" : " ") + image_name(id) + (lane.label == "c2" ? "(c2)" : "");
        return "listed\t" + fmt("%.17g", mae_again) + "\t" + (has_previous ? fmt("%.17g", mae_previous) : "");
    };
    try {  // §4: nothing refuses the pass from here on; the record now shows that it started (the header comment)
        write_started(record, header,
                      {{"started", "1"},
                       {"started_utc", utc_now("%Y-%m-%dT%H:%M:%SZ")},
                       {"first_image", n > 0 ? image_name(m.ids[0]) : "none"},
                       {"images_planned", std::to_string(n)}});
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    try {
        for (long i = 0; i < n; i++) {
            const long id = m.ids[i];
            auto t0 = std::chrono::steady_clock::now();
            const std::string png = input_path(inputs, chunk, i, id);
            if (load_nv12(png, nv12) != m.bytes_sha256[i])
                throw std::runtime_error(image_name(id) + ".png's bytes are not the manifest's (M9 §4)");
            t_decode += seconds(t0);
            t0 = std::chrono::steady_clock::now();
            frame.write(nv12.data());  // before any arm's prepare (§1)
            run_arm(B, frame.frame(), 0, 0, B.tensor);
            t_arms += seconds(t0);
            outputs_of(B, lanes[0], B.tensor, i, id);
            t0 = std::chrono::steady_clock::now();
            run_arm(C, frame.frame(), 0, 0, C.tensor);
            t_arms += seconds(t0);
            outputs_of(C, lanes[1], C.tensor, i, id);
            t0 = std::chrono::steady_clock::now();
            run_arm(R, frame.frame(), 0, 0, R.tensor);
            t_arms += seconds(t0);
            outputs_of(R, lanes[2], R.tensor, i, id);

            const bool border_b = border_is_pad(B.tensor, band, mw, mh), border_c = border_is_pad(C.tensor, band, mw, mh);
            const bool border_r = border_is_pad(R.tensor, band, mw, mh);
            if (!border_b || !border_c)
                throw std::runtime_error("image " + image_name(id) + ": a border element of " +
                                         (border_b ? "C" : "B") + "'s tensor is not 114 (M9 §4)");
            const double mae_c = band_mae(C.tensor, B.tensor, band, mw), mae_r = band_mae(R.tensor, B.tensor, band, mw);
            std::string row = std::to_string(id) + "\t" + fmt("%.17g", mae_c) + "\t" + fmt("%.17g", mae_r) + "\t" +
                              (border_b ? "1" : "0") + "\t" + (border_c ? "1" : "0") + "\t" + (border_r ? "1" : "0") +
                              "\t" + guard(C.tensor, 2, mae_c, i, id, lanes[1]);
            if (c_twice) {  // §5 (iii): C's prepare, bind and rknn_run once more, into C's second slot
                t0 = std::chrono::steady_clock::now();
                run_arm(C, frame.frame(), 0, 1, c2);
                t_arms += seconds(t0);
                outputs_of(C, lanes[3], c2, i, id);
                const bool border_c2 = border_is_pad(c2, band, mw, mh);
                if (!border_c2)
                    throw std::runtime_error("image " + image_name(id) +
                                             ": a border element of C's tensor (second run) is not 114 (M9 §4)");
                const double mae_c2 = band_mae(c2, B.tensor, band, mw);
                row += "\t" + fmt("%.17g", mae_c2) + "\t1\t" + guard(c2, 2, mae_c2, i, id, lanes[3]);
            } else {
                row += "\t\t\t\t\t";
            }
            std::fprintf(tensors, "%s\n", row.c_str());
            prev_b = B.tensor;
            done++;
            if (done % 100 == 0) {
                read_temperature();
                std::printf("m9_accuracy: %ld of %ld images, %.0f s\n", done, n, seconds(started));
                std::fflush(stdout);
            }
        }
    } catch (const std::exception& e) {  // §4: an invalid pass, kept and repeated from the first frame
        reason = e.what();
    }
    read_temperature();
    const long vm_hwm_kb = status_kb("VmHWM"), vm_rss_kb = status_kb("VmRSS");  // before the contexts close
    for (Lane& lane : lanes) {
        const std::pair<FILE*, std::string> tables[] = {
            {lane.md, lane.map_dets}, {lane.mi, lane.map_images}, {lane.pd, lane.pipe_dets}, {lane.pi, lane.pipe_images}};
        for (const auto& [f, path] : tables) {
            try {
                close_table(f, path);
            } catch (const std::exception& e) {
                if (reason == "none")
                    reason = e.what();
            }
        }
    }
    try {
        close_table(tensors, tensors_path);
    } catch (const std::exception& e) {
        if (reason == "none")
            reason = e.what();
    }
    {
        std::ofstream f(record + "/dump.sha256", std::ios::binary);  // §1: what the passes compare with
        f << dump_lines;
        f.close();  // as for the dump's files: the close writes the last bytes
        if (!f && reason == "none")
            reason = "writing " + record + "/dump.sha256 failed";
    }
    for (auto& arm : arms) {
        arm->backend->shutdown(arm->npu);
        arm->npu.close();
    }

    const bool valid = reason == "none" && done == n;
    Header rows = {
        {"images", std::to_string(done)},
        {"images_planned", std::to_string(n)},
        {"dumped_images", std::to_string(std::min(done, dump))},
        {"dump_compared_with", compare.empty() ? "none" : compare},
    };
    for (const Lane& lane : lanes) {
        const Header mine = {
            {"detections_" + lane.label, std::to_string(lane.map_n)},
            {"images_tied_" + lane.label, std::to_string(lane.tied)},
            {"pipeline_detections_" + lane.label, std::to_string(lane.pipe_n)},
            {"reference_checks_" + lane.label, std::to_string(lane.references)},
            {"dump_images_compared_" + lane.label, std::to_string(lane.compared)},
            {"dump_images_differing_" + lane.label, std::to_string(lane.differ)},
            {"sha256_" + lane.label + "_map_detections_tsv", file_sha256(lane.map_dets)},
            {"sha256_" + lane.label + "_map_images_tsv", file_sha256(lane.map_images)},
            {"sha256_" + lane.label + "_pipeline_detections_tsv", file_sha256(lane.pipe_dets)},
            {"sha256_" + lane.label + "_pipeline_images_tsv", file_sha256(lane.pipe_images)},
        };
        rows.insert(rows.end(), mine.begin(), mine.end());
    }
    const Header after = {
        {"images_above_guard_c", std::to_string(lanes[1].listed)},
        {"images_above_guard_c2", c_twice ? std::to_string(lanes[3].listed) : "n/a"},
        {"images_above_guard_list", listed_images.empty() ? "none" : listed_images},
        {"seconds", fmt("%.0f", seconds(started))},
        {"decode_s", fmt("%.1f", t_decode)},
        {"arms_s", fmt("%.1f", t_arms)},
        {"post_s", fmt("%.1f", t_post)},
        {"vm_hwm_kb", std::to_string(vm_hwm_kb)},
        {"vm_rss_end_kb", std::to_string(vm_rss_kb)},
        {"temp_max_mc", std::to_string(temp_max_mc)},
        {"temp_max_zone", hottest},
        {"out", out},
        {"sha256_tensors_tsv", file_sha256(tensors_path)},
        {"sha256_dump_sha256", file_sha256(record + "/dump.sha256")},
        {"valid", valid ? "1" : "0"},
        {"reason", reason},
    };
    rows.insert(rows.end(), after.begin(), after.end());
    try {  // on the disk before the tool ends: a reset just after a pass must not leave it looking abnormal
        write_key_values_synced(record + "/pass.csv", header, rows, true);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "m9_accuracy: %s: the pass's record is not safely on the disk\n", e.what());
        return 1;
    }
    return valid ? 0 : 1;
}

int run_decode(const Args& a) {
    only(a, {"manifest", "inputs", "record", "limit", "chunk", "keep-inputs"});
    const std::string record = need(a, "record"), inputs = need(a, "inputs");
    const long limit = number(a, "limit", 0, 1), chunk = number(a, "chunk", 500, 1);
    Manifest m;
    try {
        m = read_manifest(need(a, "manifest"), "nv12_sha256");
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    if (fs::exists(record + "/decode.csv"))
        refuse(record + "/decode.csv exists");
    fs::create_directories(record);
    pin_current_thread({4, 5, 6, 7});
    cv::setNumThreads(1);
    Header header = common_header("check", "none", record);
    header.push_back({"manifest", need(a, "manifest")});
    header.push_back({"manifest_sha256", m.sha256});
    header.push_back({"manifest_rows_sha256", m.rows_sha256});
    const long n = limit ? std::min<long>(limit, m.ids.size()) : static_cast<long>(m.ids.size());
    std::vector<uint8_t> nv12;
    long done = 0, wrong = 0;
    std::string first = "none", reason = "none";
    const auto started = std::chrono::steady_clock::now();
    try {
        for (long i = 0; i < n; i++) {
            std::string got;
            try {
                got = load_nv12(input_path(inputs, chunk, i, m.ids[i]), nv12);
            } catch (const std::exception& e) {  // cv::Exception too: a PNG that does not decode is one image's
                got = e.what();
            }
            if (got != m.bytes_sha256[i]) {
                wrong++;
                if (first == "none")
                    first = image_name(m.ids[i]) + ": " + (got.size() == 64 && got.find(' ') == std::string::npos
                                                               ? "other bytes"
                                                               : got);
            }
            done++;
        }
    } catch (const std::exception& e) {
        reason = e.what();
    }
    const bool valid = reason == "none" && done == n && wrong == 0;
    const Header rows = {
        {"images", std::to_string(done)},
        {"images_planned", std::to_string(n)},
        {"images_in_manifest", std::to_string(m.ids.size())},
        {"images_not_the_manifests", std::to_string(wrong)},
        {"first_problem", first},
        {"seconds", fmt("%.0f", std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count())},
        {"valid", valid ? "1" : "0"},
        {"reason", reason},
    };
    write_key_values(record + "/decode.csv", header, rows, true);
    return valid ? 0 : 1;
}

int run_rgb(const Args& a) {
    only(a, {"model", "manifest", "inputs", "record", "chunk"});
    const std::string model = need(a, "model"), record = need(a, "record"), inputs = need(a, "inputs");
    const long chunk = number(a, "chunk", 500, 1);
    const std::string model_sha = file_sha256(model);
    if (model_sha.empty())
        refuse("cannot read " + model);
    // The model by its SHA-256. While the YOLOv8s model's SHA-256 is not fixed in core/report.h, a file that is
    // not YOLOv8n's is not given a name: its record says "unfixed" and its SHA-256. Once it is fixed, another
    // file is refused.
    std::string name = model_name(model_sha);
    if (name.empty()) {
        if (kYolov8sSha256[0] != '\0')
            refuse(model + " is neither YOLOv8n nor M9's YOLOv8s by its fixed SHA-256 (§1): SHA-256 " + model_sha);
        name = "unfixed";
    }
    Manifest m;
    std::string model_bytes;
    try {
        m = read_manifest(need(a, "manifest"), "rgb_sha256");
        model_bytes = read_text(model);
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    const long n = static_cast<long>(m.ids.size());
    if (n > kRgbImages)
        refuse("the rgb mode takes at most " + std::to_string(kRgbImages) + " images");
    if (fs::exists(record + "/pass.csv"))
        refuse(record + "/pass.csv exists");
    pin_current_thread({4, 5, 6, 7});
    cv::setNumThreads(1);
    NpuContexts npu;
    npu.open(model);  // dies (exit 1) if the runtime refuses the model
    const int mw = npu.model_w(), mh = npu.model_h();
    const std::string dets = record + "/dets";
    try {
        yolov8_map_check_layout(npu.outputs);  // §5: the nine outputs with YOLOv8n's layout
        fs::create_directories(record + "/dump");
        fs::create_directories(dets + "/map");
        fs::create_directories(dets + "/pipeline");
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    CpuSlots slot;
    slot.init(npu, 1);
    const std::string map_rule = "yolov8_map: conf 0.001, first 30000, class-wise greedy NMS at IoU 0.7, max 300";
    const std::string pipe_rule = "yolov8_post, conf 0.25, NMS 0.45";
    Header header = common_header("check", "none", record);
    const Header fields = {
        {"model", name == "unfixed" ? "unfixed (SHA-256 " + model_sha + ")" : name},
        {"model_file", fs::path(model).filename().string()},
        {"model_sha256", model_sha},
        {"precision", "int8"},
        {"map_rule", map_rule},
        {"pipeline_post", pipe_rule},
        {"manifest", need(a, "manifest")},
        {"manifest_sha256", m.sha256},
        {"manifest_rows_sha256", m.rows_sha256},
        {"images_planned", std::to_string(n)},
        {"sdk_version", npu.sdk_version},
        {"npu", "context 0, NPU core 0; input bound as B binds its slots (CpuSlots), M1's output bindings"},
        {"post_objects_sha256", post_objects_json()},
        {"map_rule_object_sha256", file_sha256(kMapRuleObject)},
        {"npu_object_sha256", file_sha256(kNpuObject)},
    };
    header.insert(header.end(), fields.begin(), fields.end());
    Header map_header = header, pipe_header = header;
    map_header.push_back({"pass", "int8_" + name + "_rgb"});
    map_header.push_back({"rule", map_rule});
    pipe_header.push_back({"pass", "int8_" + name + "_rgb_pipeline"});
    pipe_header.push_back({"rule", pipe_rule});
    const char* det_columns = "image_id\trank\tclass\tscore\tx1\ty1\tx2\ty2\n";
    const char* image_columns = "image_id\tcandidates\tdetections\ttied\n";
    const std::string map_dets = dets + "/map/detections.tsv", map_images = dets + "/map/images.tsv";
    const std::string pipe_dets = dets + "/pipeline/detections.tsv", pipe_images = dets + "/pipeline/images.tsv";
    FILE *md = nullptr, *mi = nullptr, *pd = nullptr, *pi = nullptr;
    try {
        FILE* f = open_table(record + "/outputs.csv", header, "output,name,dims,zp,scale\n");
        std::fputs(outputs_rows(npu.outputs).c_str(), f);
        close_table(f, record + "/outputs.csv");
        md = open_table(map_dets, map_header, det_columns);
        mi = open_table(map_images, map_header, image_columns);
        pd = open_table(pipe_dets, pipe_header, det_columns);
        pi = open_table(pipe_images, pipe_header, image_columns);
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    long done = 0, map_n = 0, pipe_n = 0, tied = 0, references = 0;
    std::string reason = "none", dump_lines;
    try {
        for (long i = 0; i < n; i++) {
            const long id = m.ids[i];
            if (load_rgb(input_path(inputs, chunk, i, id), slot.data(0), mw, mh) != m.bytes_sha256[i])
                throw std::runtime_error(image_name(id) + ".png's RGB bytes are not the manifest's");
            slot.bind(npu, 0, 0);
            if (rknn_run(npu.ctx[0], nullptr) != RKNN_SUCC)
                throw std::runtime_error("rknn_run failed");
            const auto ptrs = npu.output_ptrs(0);
            const auto ref = reference_outputs(model_bytes, npu, slot.data(0), slot.size());
            for (size_t k = 0; k < ref.size(); k++)
                if (ref[k].size() != npu.outputs[k].size || std::memcmp(ref[k].data(), ptrs[k], ref[k].size()) != 0)
                    throw std::runtime_error("image " + image_name(id) + ": the bound outputs differ from rknn_outputs_get");
            references++;
            for (size_t k = 0; k < ptrs.size(); k++) {
                const std::string file = image_name(id) + "_out" + std::to_string(k) + ".i8";
                std::ofstream f(record + "/dump/" + file, std::ios::binary);
                f.write(reinterpret_cast<const char*>(ptrs[k]), npu.outputs[k].size);
                if (!f)
                    throw std::runtime_error("writing " + record + "/dump/" + file + " failed");
                dump_lines += sha256_hex(reinterpret_cast<const uint8_t*>(ptrs[k]), npu.outputs[k].size) + "  " + file + "\n";
            }
            const MapResult r = yolov8_map(ptrs, npu.outputs, mw, mh);
            write_detections(md, id, r.dets);
            std::fprintf(mi, "%ld\t%ld\t%zu\t%d\n", id, r.candidates, r.dets.size(), int(r.tied));
            const std::vector<Detection> p = yolov8_post(ptrs, npu.outputs, mw, mh, kPipeConf, kPipeNms);
            write_detections(pd, id, p);
            std::fprintf(pi, "%ld\t-1\t%zu\t0\n", id, p.size());
            map_n += static_cast<long>(r.dets.size());
            pipe_n += static_cast<long>(p.size());
            tied += r.tied;
            done++;
        }
    } catch (const std::exception& e) {
        reason = e.what();
    }
    const std::pair<FILE*, std::string> tables[] = {{md, map_dets}, {mi, map_images}, {pd, pipe_dets}, {pi, pipe_images}};
    for (const auto& [f, path] : tables) {
        try {
            close_table(f, path);
        } catch (const std::exception& e) {
            if (reason == "none")
                reason = e.what();
        }
    }
    {
        std::ofstream f(record + "/dump.sha256", std::ios::binary);
        f << dump_lines;
        if (!f && reason == "none")
            reason = "writing " + record + "/dump.sha256 failed";
    }
    slot.release(npu);
    npu.close();
    const bool valid = reason == "none" && done == n;
    const Header rows = {
        {"images", std::to_string(done)},
        {"images_planned", std::to_string(n)},
        {"detections", std::to_string(map_n)},
        {"images_tied", std::to_string(tied)},
        {"pipeline_detections", std::to_string(pipe_n)},
        {"reference_checks", std::to_string(references)},
        {"dumped_images", std::to_string(done)},
        {"sha256_map_detections_tsv", file_sha256(map_dets)},
        {"sha256_map_images_tsv", file_sha256(map_images)},
        {"sha256_pipeline_detections_tsv", file_sha256(pipe_dets)},
        {"sha256_pipeline_images_tsv", file_sha256(pipe_images)},
        {"sha256_dump_sha256", file_sha256(record + "/dump.sha256")},
        {"valid", valid ? "1" : "0"},
        {"reason", reason},
    };
    write_key_values(record + "/pass.csv", header, rows, true);
    return valid ? 0 : 1;
}

// The 3,110,400 bytes of a decoded 1080p frame: Y rows 0 to 1079 and CbCr rows 0 to 539, without the
// decoder's padding, read through a mapping of its buffer between START(READ) and END(READ). *descriptor
// gets the frame's layout as descriptor_text gives it.
std::vector<uint8_t> decoded_bytes(const AVFrame* f, std::string* descriptor) {
    const auto* desc = reinterpret_cast<const AVDRMFrameDescriptor*>(f->data[0]);
    const AVDRMLayerDescriptor& layer = desc->layers[0];
    if (!(desc->nb_objects == 1 && desc->nb_layers == 1 && layer.format == DRM_FORMAT_NV12 && layer.nb_planes == 2 &&
          desc->objects[0].format_modifier == DRM_FORMAT_MOD_LINEAR && f->width == kFrameW && f->height == kFrameH))
        throw std::runtime_error("the decoded frame is not a 1920x1080 NV12 frame in one linear object");
    *descriptor = descriptor_text(*desc, f->width, f->height);
    const int fd = desc->objects[0].fd;
    const size_t size = desc->objects[0].size;
    const size_t pitch0 = static_cast<size_t>(layer.planes[0].pitch), pitch1 = static_cast<size_t>(layer.planes[1].pitch);
    const size_t off0 = static_cast<size_t>(layer.planes[0].offset), off1 = static_cast<size_t>(layer.planes[1].offset);
    if (!(pitch0 >= size_t(kFrameW) && pitch1 >= size_t(kFrameW) && off0 + pitch0 * (kFrameH - 1) + kFrameW <= size &&
          off1 + pitch1 * (kFrameH / 2 - 1) + kFrameW <= size))
        throw std::runtime_error("the decoded frame's planes do not fit its object");
    // The mapping is released on every path out of here, a failed sync's too.
    struct Mapping {
        void* p;
        size_t size;
        ~Mapping() {
            if (p != MAP_FAILED)
                munmap(p, size);
        }
    } map{mmap(nullptr, size, PROT_READ, MAP_SHARED, fd, 0), size};
    if (map.p == MAP_FAILED)
        throw std::runtime_error("mmap of a decoder buffer failed");
    const auto* base = static_cast<const uint8_t*>(map.p);
    std::vector<uint8_t> out(kFrameBytes);
    dmabuf_sync(fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ);
    for (int r = 0; r < kFrameH; r++)
        std::memcpy(out.data() + size_t(r) * kFrameW, base + off0 + pitch0 * r, kFrameW);
    for (int r = 0; r < kFrameH / 2; r++)
        std::memcpy(out.data() + kLumaBytes + size_t(r) * kFrameW, base + off1 + pitch1 * r, kFrameW);
    dmabuf_sync(fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
    return out;
}

int run_inject(const Args& a) {
    only(a, {"model", "video", "record", "frames", "step", "heap"});
    const std::string model = need(a, "model"), video = need(a, "video"), record = need(a, "record");
    const long want = number(a, "frames", 10, 2), step = number(a, "step", 30, 1);
    const std::string heap = heap_option(a);
    if (fs::exists(record + "/inject.csv"))
        refuse(record + "/inject.csv exists");
    if (file_sha256(model).empty() || file_sha256(video).empty())
        refuse("cannot read " + model + " or " + video);
    pin_current_thread({4, 5, 6, 7});
    cv::setNumThreads(1);  // PROTOCOL §8
    Arm B, C;
    B.name = "b";
    C.name = "c";
    B.backend = make_cpu_copy(opencv_interpolation());
    C.backend = make_zero_copy_rga(model, rga_interpolation());
    B.npu.open(model);
    C.npu.open(model);
    const int mw = B.npu.model_w(), mh = B.npu.model_h();
    const Band band = letterbox_band(kFrameW, kFrameH, mw, mh);
    const size_t tensor_bytes = size_t(mw) * mh * 3;
    FrameBuffer frame;
    try {
        frame.open(heap);
        fs::create_directories(record + "/frames");
    } catch (const std::exception& e) {
        refuse(e.what());
    }
    B.backend->init(B.npu, 2);
    C.backend->init(C.npu, 3);
    Header header = common_header("check", "none", record);
    const Header fields = {
        {"model_sha256", file_sha256(model)},
        {"decoder", std::string("h264_rkmpp, ffmpeg ") + av_version_info()},
        {"source", video},
        {"source_sha256", file_sha256(video)},
        {"frames_planned", std::to_string(want)},
        {"frame_step", std::to_string(step)},
        {"frame_heap", frame.heap()},
        {"frame_descriptor", frame.describe()},
        {"backend_b", "{" + B.backend->describe() + "}"},
        {"backend_c", "{" + C.backend->describe() + "}"},
        {"preprocess_objects_sha256", objects_json(kPrepObjects, kPrepObjectCount)},
        {"npu_object_sha256", file_sha256(kNpuObject)},
        {"video_source_object_sha256", file_sha256(kVideoSourceObject)},
    };
    header.insert(header.end(), fields.begin(), fields.end());
    const std::string table_path = record + "/inject_frames.csv";
    FILE* table = nullptr;
    try {
        table = open_table(table_path, header,
                           "frame,video_frame,pts,arm,equal,mae_injected_vs_decoded,sha256_decoded,sha256_injected,"
                           "c_two_runs_equal,mae_c_two_runs,sha256_decoded_second_run,png_sha256\n");
        if (std::fflush(table) != 0)
            throw std::runtime_error("writing " + table_path + " failed");
        // Before any prepare: the record says which heap and descriptor were tried, whatever follows. A backend's
        // own failure ends the process (zero_copy_rga's CHECK when RGA refuses the buffer, §5's reason to try the
        // next heap), and this file then stays as it is. The end of the run writes it again.
        const Header started = {
            {"frames", "0"},
            {"frames_planned", std::to_string(want)},
            {"complete", "0"},
            {"reason", "the run ended before its record was written: a backend's own failure on the frame's buffer of "
                       "heap " + frame.heap() + " (RGA refusing it, M9 §5), or the tool's exit; see its output"},
        };
        write_key_values(record + "/inject.csv", header, started, false);
    } catch (const std::exception& e) {
        refuse(e.what());
    }

    std::vector<uint8_t> b_dec(tensor_bytes), c_dec(tensor_bytes), c_dec2(tensor_bytes), b_inj(tensor_bytes),
        c_inj(tensor_bytes), nv12;
    std::set<std::string> distinct_b, distinct_c;
    long frames = 0, seen = 0, b_equal = 0, c_equal = 0, c_self_equal = 0;
    double mae_c_sum = 0, mae_c_self_sum = 0, mae_b_sum = 0;
    std::string decoder_descriptor = "none", reason = "none";
    std::atomic<bool> stop{false};
    VideoSource src(video, /*software=*/false, /*paced=*/false);
    src.open(&stop);
    src.run(
        [&](AVFrame* f) {
            if (frames < want && reason == "none" && seen % step == 0) {
                try {
                    // The decoded frame itself: channel 0, the decoder's own buffers.
                    run_arm(B, f, 0, 0, b_dec);
                    run_arm(C, f, 0, 0, c_dec);
                    run_arm(C, f, 0, 1, c_dec2);  // §5: C compared with itself on the decoded frame
                    std::string descriptor;
                    const std::vector<uint8_t> bytes = decoded_bytes(f, &descriptor);
                    if (frames == 0)
                        decoder_descriptor = descriptor;
                    else if (descriptor != decoder_descriptor)
                        throw std::runtime_error("the decoder's frame layout changed between frames");
                    // §1 step 5's PNG, this tool's decoding, and the pass's own injection: channel 1, the tool's buffer.
                    const std::string png = record + "/frames/" + image_name(frames) + ".png";
                    const cv::Mat grey(kPngH, kFrameW, CV_8UC1, const_cast<uint8_t*>(bytes.data()));
                    if (!cv::imwrite(png, grey))
                        throw std::runtime_error("cannot write " + png);
                    if (load_nv12(png, nv12) != sha256_hex(bytes.data(), bytes.size()))
                        throw std::runtime_error(png + " does not decode to the frame's bytes");
                    frame.write(nv12.data());
                    run_arm(B, frame.frame(), 1, 1, b_inj);
                    run_arm(C, frame.frame(), 1, 2, c_inj);
                    const bool eq_b = b_inj == b_dec, eq_c = c_inj == c_dec, eq_self = c_dec == c_dec2;
                    const double mae_b = band_mae(b_inj, b_dec, band, mw), mae_c = band_mae(c_inj, c_dec, band, mw);
                    const double mae_self = band_mae(c_dec, c_dec2, band, mw);
                    const std::string sha_b = sha256_hex(b_dec.data(), b_dec.size()), sha_c = sha256_hex(c_dec.data(), c_dec.size());
                    const std::string png_sha = file_sha256(png);
                    std::fprintf(table, "%ld,%ld,%lld,b,%d,%.17g,%s,%s,,,,%s\n", frames, seen, static_cast<long long>(f->pts),
                                 int(eq_b), mae_b, sha_b.c_str(), sha256_hex(b_inj.data(), b_inj.size()).c_str(),
                                 png_sha.c_str());
                    std::fprintf(table, "%ld,%ld,%lld,c,%d,%.17g,%s,%s,%d,%.17g,%s,%s\n", frames, seen,
                                 static_cast<long long>(f->pts), int(eq_c), mae_c, sha_c.c_str(),
                                 sha256_hex(c_inj.data(), c_inj.size()).c_str(), int(eq_self), mae_self,
                                 sha256_hex(c_dec2.data(), c_dec2.size()).c_str(), png_sha.c_str());
                    b_equal += eq_b;
                    c_equal += eq_c;
                    c_self_equal += eq_self;
                    mae_b_sum += mae_b;
                    mae_c_sum += mae_c;
                    mae_c_self_sum += mae_self;
                    distinct_b.insert(sha_b);
                    distinct_c.insert(sha_c);
                    frames++;
                } catch (const std::exception& e) {
                    reason = e.what();
                }
                if (frames == want || reason != "none")
                    stop = true;
            }
            seen++;
            av_frame_free(&f);
        },
        [] { die("decoder error"); });
    try {
        close_table(table, table_path);
    } catch (const std::exception& e) {
        if (reason == "none")
            reason = e.what();
    }
    B.backend->shutdown(B.npu);
    C.backend->shutdown(C.npu);
    B.npu.close();
    C.npu.close();
    const bool complete = reason == "none" && frames == want;
    const bool distinct = static_cast<long>(distinct_b.size()) == frames && static_cast<long>(distinct_c.size()) == frames;
    const double d = frames ? static_cast<double>(frames) : 1.0;
    const Header rows = {
        {"frames", std::to_string(frames)},
        {"frames_planned", std::to_string(want)},
        {"video_frames_read", std::to_string(seen)},
        {"b_equal_frames", std::to_string(b_equal)},
        {"c_equal_frames", std::to_string(c_equal)},
        {"c_two_runs_equal_frames", std::to_string(c_self_equal)},
        {"mean_mae_b_injected_vs_decoded", fmt("%.17g", mae_b_sum / d)},
        {"mean_mae_c_injected_vs_decoded", fmt("%.17g", mae_c_sum / d)},
        {"mean_mae_c_two_runs", fmt("%.17g", mae_c_self_sum / d)},
        {"distinct_decoded_tensors_b", std::to_string(distinct_b.size())},
        {"distinct_decoded_tensors_c", std::to_string(distinct_c.size())},
        {"decoded_tensors_all_differ", distinct && frames > 1 ? "1" : "0"},
        {"decoder_descriptor", decoder_descriptor},
        {"sha256_inject_frames_csv", file_sha256(table_path)},
        {"complete", complete ? "1" : "0"},
        {"reason", reason},
    };
    write_key_values(record + "/inject.csv", header, rows, true);
    return complete && distinct && frames > 1 && b_equal == frames && c_equal == frames ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
    const std::string mode = argc > 1 ? argv[1] : "";
    try {
        if (mode == "pass")
            return run_pass(parse_args(argc, argv, 2, {"keep-inputs"}));
        if (mode == "decode")
            return run_decode(parse_args(argc, argv, 2, {"keep-inputs"}));
        if (mode == "rgb")
            return run_rgb(parse_args(argc, argv, 2, {}));
        if (mode == "inject")
            return run_inject(parse_args(argc, argv, 2, {}));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "m9_accuracy: %s\n", e.what());
        return 1;
    }
    refuse("usage: m9_accuracy pass|decode|rgb|inject ... (see tools/m9_accuracy.cpp)");
}
