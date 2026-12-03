// M4's rules on what a bench_main or calib_npu run may combine (prereg/M4.md §1, §3, §4), in one
// function that both binaries call before they create their output directory, and that test_core
// covers. The other run kinds keep their own checks in the binaries.
#pragma once

#include <map>
#include <string>

#include "core/pipeline_post.h"

struct RunChoice {
    bool calib = false;            // calib_npu; otherwise bench_main
    std::string kind;              // the run kind
    PostKind post = PostKind::M1;  // --post (m1 when not given)
    bool post_runs = true;         // calib_npu: --with-post; bench_main: a variant other than none
    std::string variant;           // bench_main
    std::string freeze_m4 = "none";
    std::string model_sha;         // SHA-256 of the model file
    // The shape of an m4 run.
    int cores = 3;                 // calib_npu: NPU cores
    int channels = 0;              // bench_main
    std::string condition;         // bench_main: main or aux
    bool stagger = false;          // bench_main
    bool a55 = false;              // bench_main: --cores a55
    int prep_threads = 2;          // bench_main: K
};

// The first rule c breaks, as a message for die(); empty when it breaks none.
//   - freeze-m4's commit is none or a full commit SHA.
//   - neon and v10 run in bench_main with variant C only (M2 §1, M4 §3.2), and in calib_npu with
//     run kind check or m4.
//   - v10 runs the YOLOv10n model, and the YOLOv10n model runs with run kind check or m4 only.
//   - An m4 run names freeze-m4's commit and is one of M4's runs:
//     bench_main: arm C8 (variant C, neon, YOLOv8n) or C10 (variant C, v10, YOLOv10n), K = 2 on the
//       A76 cores, at the main point (8 channels, staggered) or the auxiliary one (5 channels), §3.2;
//     calib_npu: one of M4's two models, P_cap on 3 cores with its model's post-processing (neon
//       for YOLOv8n, v10 for YOLOv10n) or the raw limit on 1 core, §3.1.
std::string m4_rule_problem(const RunChoice& c);

// M6's rules (prereg/M6.md §1, §8 step 2), which bench_main calls with what its command line gave.
struct M6Choice {
    std::string kind;                 // the run kind
    std::string variant;              // --variant
    PostKind post = PostKind::M1;     // --post
    std::string cores = "a76";        // --cores: a76, a55 or all
    bool time_rknn = false;           // --time-rknn on
    std::string freeze_m6 = "none";   // --freeze-m6-commit
    // The point, and the options an m6 run leaves at their defaults.
    int channels = 0;
    std::string condition;            // main or aux
    int warmup_s = 0, duration_s = 0;
    bool stagger = false;
    int prep_threads = 2;
    std::string model_path, model_sha;
    bool other_freeze = false;        // a commit given for another stage's freeze (M2 to M9)
};

// The arm of M6 §1 that these options select: B, Bd, Rc, C, By, Cp, Cpf or Ct; empty for anything else.
std::string m6_arm(const std::string& variant, PostKind post, const std::string& cores, bool time_rknn);

// The first rule c breaks, as a message for die(); empty when it breaks none.
//   - freeze-m6's commit is none or a full commit SHA.
//   - Variants Rc and By, --cores all and --time-rknn on are M6's: run kind check or m6. Run kind m7 may
//     use them too, and M7's own rules then say which (M7 §1: Rc, and --time-rknn on for Ct and Cpt).
//   - An m6 run names freeze-m6's commit, is one of the eight arms, and runs at H1's point with the
//     defaults: 8 channels, main condition, 20 s warm-up and a 120 s window, no stagger, K = 2, the
//     YOLOv8n model at its default path, and no commit of freeze-m2, freeze-m4 or freeze-m3.
std::string m6_rule_problem(const M6Choice& c);

// M7's rules (prereg/M7.md §1, §8 step 2), which bench_main calls with what its command line gave.
struct M7Choice {
    std::string kind;                 // the run kind
    std::string variant;              // --variant
    PostKind post = PostKind::M1;     // --post
    std::string cores = "a76";        // --cores
    bool time_rknn = false;           // --time-rknn on
    bool snapshot = false;            // --snapshot on
    bool thread_counters = false;     // --thread-counters on
    std::string freeze_m7 = "none";   // --freeze-m7-commit
    // The point, and the options an m7 run leaves at their defaults.
    int channels = 0;
    std::string condition;            // main or aux
    int warmup_s = 0, duration_s = 0;
    bool stagger = false;
    int prep_threads = 2;
    std::string model_path, model_sha;
    bool other_freeze = false;        // a commit given for another stage's freeze (M2 to M9)
};

// The arm of M7 §1 that these options select: B, Bd, Rc, C (the four cells with the snapshots), Bk, Bdk,
// Rck, Ck (the same with the counters), Ct or Cpt; empty for anything else.
std::string m7_arm(const std::string& variant, PostKind post, const std::string& cores, bool time_rknn,
                   bool snapshot, bool thread_counters);
// Whether an arm of M7 runs at a point: the four cells and the counted arms at the main condition, the
// four cells, Ct and Cpt at the auxiliary one (M7 §1).
bool m7_arm_at(const std::string& arm, const std::string& condition);

// The first rule c breaks, as a message for die(); empty when it breaks none.
//   - freeze-m7's commit is none or a full commit SHA.
//   - --snapshot on and --thread-counters on are M7's: run kind check or m7, and a warm-up of at least 3 s.
//   - An m7 run names freeze-m7's commit, is one of the ten arms at one of its points (8 channels at the
//     main condition, or 5 channels at the auxiliary one), and runs with the defaults: 20 s warm-up and a
//     120 s window, no stagger, K = 2, the YOLOv8n model at its default path, and no commit of freeze-m2,
//     freeze-m4, freeze-m3 or freeze-m6.
std::string m7_rule_problem(const M7Choice& c);

// M8's rules (prereg/M8.md §1, §8 step 2), which bench_main calls with what its command line gave.
struct M8Choice {
    std::string kind;                 // the run kind
    std::string variant;              // --variant
    PostKind post = PostKind::M1;     // --post
    std::string cores = "a76";        // --cores
    bool stagger = false;             // --stagger on
    bool time_rknn = false;           // --time-rknn on
    bool snapshot = false;            // --snapshot on
    bool thread_counters = false;     // --thread-counters on
    std::string freeze_m8 = "none";   // --freeze-m8-commit
    // The point, and the options an m8 run leaves at their defaults.
    int channels = 0;
    std::string condition;            // main or aux
    int warmup_s = 0, duration_s = 0;
    int prep_threads = 2;
    std::string model_path, model_sha;
    bool other_freeze = false;        // a commit given for another stage's freeze (M2 to M9)
};

// The first rule c breaks, as a message for die(); empty when it breaks none.
//   - freeze-m8's commit is none or a full commit SHA.
//   - An m8 run names freeze-m8's commit and is one of §1's four arm-and-sweep pairs: B or C with --cores a55,
//     unstaggered, at 1 to 32 channels (m8_cap), or B or C with --stagger on on the A76 cores, at 8, 16 or 32
//     channels (m8_lat). Every other option is at its default: the main condition, 20 s warm-up and a 120 s
//     window, K = 2, the YOLOv8n model at its default path, M1's post-processing, no snapshots, no counters, no
//     timing of rknn_run, and no commit of freeze-m2, freeze-m4, freeze-m3, freeze-m6 or freeze-m7.
std::string m8_rule_problem(const M8Choice& c);

// M9's rules for bench_main (prereg/M9.md §1, §8 step 2), which it calls with what its command line gave.
struct M9Choice {
    std::string kind;                 // the run kind
    std::string variant;              // --variant
    PostKind post = PostKind::M1;     // --post
    std::string cores = "a76";        // --cores
    bool stagger = false;             // --stagger on
    bool time_rknn = false;           // --time-rknn on
    bool snapshot = false;            // --snapshot on
    bool thread_counters = false;     // --thread-counters on
    std::string freeze_m9 = "none";   // --freeze-m9-commit
    // The point, and the options an m9 run leaves at their defaults.
    int channels = 0;
    std::string condition;            // main or aux
    int warmup_s = 0, duration_s = 0;
    int prep_threads = 2;
    std::string model_path;           // --model
    std::string model_sha;            // SHA-256 of the model file
    bool other_freeze = false;        // a commit given for freeze-m2, freeze-m4, freeze-m3, freeze-m6, freeze-m7 or
                                      // freeze-m8
};

// The first rule c breaks, as a message for die(); empty when it breaks none. yolov8s_sha256 is M9's YOLOv8s
// model's fixed SHA-256, kYolov8sSha256 of core/report.h in the binaries; "" while it is not fixed.
//   - freeze-m9's commit is none or a full commit SHA.
//   - An m9 run names freeze-m9's commit and is B or C with the YOLOv8s model, at the path §1 gives its arms
//     (models/yolov8s_i8.rknn, as M6 to M8 held YOLOv8n to its path) and by its fixed SHA-256, on cpu4-7,
//     unstaggered, at 8 channels at the main condition or at 1 to 5 channels at the auxiliary one, with every
//     other option at its default: M1's post-processing, 20 s warm-up and a 120 s window, K = 2, no snapshots, no
//     counters, no timing of rknn_run, and no commit of freeze-m2, freeze-m4, freeze-m3, freeze-m6, freeze-m7 or
//     freeze-m8. While the model's SHA-256 is not fixed, every m9 run is refused. n_30 is not here: the session
//     tool takes it from the amendment of M9 §8 step 4.
std::string m9_rule_problem(const M9Choice& c, const std::string& yolov8s_sha256);

// M9's rules for an accuracy pass (prereg/M9.md §1, §4, §8 step 2 and step 3), which tools/m9_accuracy calls.
struct M9PassChoice {
    std::string kind;                 // the run kind: check or m9
    std::string model_sha;            // SHA-256 of the model file
    std::string freeze_m9 = "none";   // --freeze-m9-commit
    bool root = false;                // the tool runs as root
    bool fixed_clocks = false;        // --fixed-clocks FILE was given
    long limit = 0;                   // --limit N, the manifest's first N frames; 0 for every frame
    bool compare_dump = false;        // --compare-dump DIR was given (§1's determinism check)
    long dump = 0;                    // --dump N: the images whose outputs are dumped
    bool objects = true;              // the compiled objects whose SHA-256 the header records are there
    long manifest_images = 0;         // the images the manifest lists
    bool heap_given = false;          // --heap NAME was given
    bool c_twice_given = false;       // --c-twice yes|no was given
    bool guard_mae_given = false;     // --guard-mae X was given
};

// The images of M9's manifest: all of COCO val2017 (§1).
constexpr long kM9Images = 5000;

// The first rule c breaks, as a message; empty when it breaks none.
//   - The run kind is check or m9, and freeze-m9's commit is none or a full commit SHA.
//   - A pass of run kind check is for before freeze-m9: no freeze-m9 commit, and the manifest's first frames
//     only, at most 50 of them (--limit 1..50, M9 §8 step 3). It may lower the guard's limit (--guard-mae), and
//     its heap and C's second run have defaults.
//   - A pass of run kind m9 has YOLOv8n's model or M9's YOLOv8s by SHA-256, freeze-m9's commit, runs as root with
//     fixed clocks over every frame of a manifest of 5,000 images, with --compare-dump (the dump of §8 step 3's
//     trial) and --dump of at least 50, and from the repository's build. It names what the amendment of §8 step
//     4 fixes, with no default: the injected frame's heap (--heap NAME) and whether C runs twice per image
//     (--c-twice yes|no, §5 (iii)). It keeps §4's guard limit: no --guard-mae. While the YOLOv8s model's SHA-256
//     is not fixed, only YOLOv8n's pass is accepted.
std::string m9_pass_rule_problem(const M9PassChoice& c, const std::string& yolov8s_sha256);

// M9 §4's per-image guard, for one run of C on one image. Every MAE is over the band, unrounded.
constexpr double kM9GuardMae = 10.0;  // §4's limit
enum class M9Guard {
    None,           // C's MAE against B is at most the limit: nothing more is done
    Listed,         // above the limit in both of C's reads, and not the previous frame: a result; the image is listed
    StaleThis,      // above the limit, and at most the limit when prepared once more: the first read was not of
                    // this frame, and the pass is invalid
    StalePrevious,  // above the limit in both reads, and at most the limit against B's tensor of the previous
                    // image: C read the previous frame, and the pass is invalid
};
// Whether the guard asks for C's prepare once more on the same buffer: mae, the MAE of C's first tensor against
// B's, is above the limit.
bool m9_guard_asks(double mae, double limit);
// The guard's outcome, in §4's order. mae: C's first tensor against B's; mae_again: C's tensor when prepared once
// more, against B's; has_previous: whether the manifest has an image before this one (the first has none);
// mae_previous: C's first tensor against B's tensor of that image, not looked at without one. "Above" is >, "at
// most" is <=, and all three comparisons use the same limit: §4's 10 in every m9 pass, or a check's --guard-mae.
// With a limit of 0 the stale outcomes need an MAE of exactly 0, so a check at 0 takes every image whose C tensor
// differs from B's at all through the second prepare and the previous image's comparison, and lists it.
M9Guard m9_guard(double mae, double mae_again, bool has_previous, double mae_previous, double limit);

// Whether a command line gives a commit for another stage's freeze than `own`: one of bench_main's options
// freeze-m2-commit, freeze-m4-commit, freeze-m3-commit, freeze-m6-commit, freeze-m7-commit, freeze-m8-commit and
// freeze-m9-commit other than own, with a value that is not "none" (freeze-m1's --freeze-commit is not one of
// them). args: option names without "--" to their values; an option that is not there counts as none. It is the
// other_freeze of the M6, M7, M8 and M9 choices above.
bool other_freeze_given(const std::map<std::string, std::string>& args, const std::string& own);
