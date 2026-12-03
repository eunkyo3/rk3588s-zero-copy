#include "core/run_rules.h"

#include "core/report.h"

std::string m4_rule_problem(const RunChoice& c) {
    const bool check_or_m4 = c.kind == "check" || c.kind == "m4";
    const bool v8 = c.model_sha == kYolov8nSha256, v10 = c.model_sha == kYolov10nSha256;
    if (c.freeze_m4 != "none" && !is_commit_sha(c.freeze_m4))
        return "freeze-m4-commit must be none or a full commit SHA";
    if (c.post != PostKind::M1 && !c.calib && c.variant != "C")
        return "post neon and v10 are arms of variant C (M2 §1, M4 §3.2)";
    if (c.post != PostKind::M1 && c.calib && !check_or_m4)
        return "post neon and v10 in calib_npu are M4's: run kind check or m4";
    if (c.post == PostKind::V10 && !v10)
        return "post v10 is for the YOLOv10n model (M4 §1), and this is not it";
    if (v10 && !check_or_m4)
        return "the YOLOv10n model is M4's: run kind check or m4";
    if (c.kind != "m4")
        return "";

    if (!is_commit_sha(c.freeze_m4))
        return "run kind m4 needs freeze-m4's commit (M4 §4)";
    if (c.calib) {
        if (!v8 && !v10)
            return "run kind m4: the model is not one of M4's two (M4 §1)";
        if (c.post_runs && !(c.cores == 3 && c.post == (v10 ? PostKind::V10 : PostKind::Neon)))
            return "run kind m4: P_cap is on 3 cores with its model's post-processing, neon or v10 (M4 §3.1)";
        if (!c.post_runs && c.cores != 1)
            return "run kind m4: the raw limit is on 1 core (M4 §3.1)";
        return "";
    }
    const bool c8 = c.post == PostKind::Neon && v8, c10 = c.post == PostKind::V10 && v10;
    if (c.variant != "C" || !(c8 || c10))
        return "run kind m4 is arm C8 (variant C, neon, YOLOv8n) or C10 (variant C, v10, YOLOv10n) (M4 §1, §3.2)";
    const bool main_point = c.condition == "main" && c.channels == 8 && c.stagger;
    const bool aux_point = c.condition == "aux" && c.channels == 5;
    if (!(main_point || aux_point) || c.a55 || c.prep_threads != 2)
        return "run kind m4 runs at M2's two points: 8 channels main staggered, or 5 channels aux, with K = 2 on "
               "the A76 cores (M4 §3.2)";
    return "";
}

std::string m6_arm(const std::string& variant, PostKind post, const std::string& cores, bool time_rknn) {
    const bool plain = post == PostKind::M1 && cores == "a76" && !time_rknn;
    if (plain && (variant == "B" || variant == "Bd" || variant == "Rc" || variant == "C" || variant == "By"))
        return variant;
    if (variant != "C")
        return "";
    if (post == PostKind::Neon && !time_rknn && cores == "a76")
        return "Cp";
    if (post == PostKind::Neon && !time_rknn && cores == "all")
        return "Cpf";
    if (post == PostKind::M1 && time_rknn && cores == "a76")
        return "Ct";
    return "";
}

std::string m6_rule_problem(const M6Choice& c) {
    const bool check_or_m6 = c.kind == "check" || c.kind == "m6" || c.kind == "m7";  // m7: m7_rule_problem
    if (c.freeze_m6 != "none" && !is_commit_sha(c.freeze_m6))
        return "freeze-m6-commit must be none or a full commit SHA";
    if ((c.variant == "Rc" || c.variant == "By" || c.cores == "all" || c.time_rknn) && !check_or_m6)
        return "variants Rc and By, --cores all and --time-rknn on are M6's: run kind check or m6 (or m7, by M7's "
               "rules)";
    if (c.kind != "m6")
        return "";

    if (!is_commit_sha(c.freeze_m6))
        return "run kind m6 needs freeze-m6's commit (M6 §8)";
    if (m6_arm(c.variant, c.post, c.cores, c.time_rknn).empty())
        return "run kind m6 is one of M6's eight arms: B, Bd, Rc, C, By, Cp, Cpf or Ct (M6 §1)";
    if (c.channels != 8 || c.condition != "main" || c.warmup_s != 20 || c.duration_s != 120 || c.stagger ||
        c.prep_threads != 2 || c.model_path != "models/yolov8n_i8.rknn" || c.model_sha != kYolov8nSha256 ||
        c.other_freeze)
        return "run kind m6 runs at H1's point with the defaults: 8 channels, main condition, 20 s warm-up and a "
               "120 s window, no stagger, K = 2, the YOLOv8n model, and no other freeze commit (M6 §1)";
    return "";
}

std::string m7_arm(const std::string& variant, PostKind post, const std::string& cores, bool time_rknn,
                   bool snapshot, bool thread_counters) {
    if (!snapshot || cores != "a76")
        return "";
    const bool cell = variant == "B" || variant == "Bd" || variant == "Rc" || variant == "C";
    if (cell && post == PostKind::M1 && !time_rknn)
        return variant + (thread_counters ? "k" : "");
    if (variant != "C" || !time_rknn || thread_counters)
        return "";
    return post == PostKind::M1 ? "Ct" : post == PostKind::Neon ? "Cpt" : "";
}

bool m7_arm_at(const std::string& arm, const std::string& condition) {
    const bool cell = arm == "B" || arm == "Bd" || arm == "Rc" || arm == "C";
    if (condition == "main")
        return cell || arm == "Bk" || arm == "Bdk" || arm == "Rck" || arm == "Ck";
    if (condition == "aux")
        return cell || arm == "Ct" || arm == "Cpt";
    return false;
}

std::string m7_rule_problem(const M7Choice& c) {
    const bool check_or_m7 = c.kind == "check" || c.kind == "m7";
    if (c.freeze_m7 != "none" && !is_commit_sha(c.freeze_m7))
        return "freeze-m7-commit must be none or a full commit SHA";
    if ((c.snapshot || c.thread_counters) && !check_or_m7)
        return "--snapshot on and --thread-counters on are M7's: run kind check or m7";
    if ((c.snapshot || c.thread_counters) && c.warmup_s < 3)
        return "--snapshot on and --thread-counters on need a warm-up of at least 3 s (M7 §1)";
    if (c.kind != "m7")
        return "";

    if (!is_commit_sha(c.freeze_m7))
        return "run kind m7 needs freeze-m7's commit (M7 §8)";
    const std::string arm = m7_arm(c.variant, c.post, c.cores, c.time_rknn, c.snapshot, c.thread_counters);
    if (arm.empty())
        return "run kind m7 is one of M7's ten arms: B, Bd, Rc, C, Bk, Bdk, Rck, Ck, Ct or Cpt, each with "
               "--snapshot on (M7 §1)";
    const bool main_point = c.condition == "main" && c.channels == 8;
    const bool aux_point = c.condition == "aux" && c.channels == 5;
    if (!(main_point || aux_point) || !m7_arm_at(arm, c.condition))
        return "run kind m7 runs the four cells and the counted arms at 8 channels, main condition, and the four "
               "cells, Ct and Cpt at 5 channels, auxiliary condition (M7 §1)";
    if (c.warmup_s != 20 || c.duration_s != 120 || c.stagger || c.prep_threads != 2 ||
        c.model_path != "models/yolov8n_i8.rknn" || c.model_sha != kYolov8nSha256 || c.other_freeze)
        return "run kind m7 runs with the defaults: 20 s warm-up and a 120 s window, no stagger, K = 2, the "
               "YOLOv8n model, and no other freeze commit (M7 §1)";
    return "";
}

std::string m8_rule_problem(const M8Choice& c) {
    if (c.freeze_m8 != "none" && !is_commit_sha(c.freeze_m8))
        return "freeze-m8-commit must be none or a full commit SHA";
    if (c.kind != "m8")
        return "";

    if (!is_commit_sha(c.freeze_m8))
        return "run kind m8 needs freeze-m8's commit (M8 §8)";
    const bool arm = (c.variant == "B" || c.variant == "C") && c.post == PostKind::M1;
    const bool cap = arm && c.cores == "a55" && !c.stagger && c.channels >= 1 && c.channels <= 32;
    const bool lat = arm && c.cores == "a76" && c.stagger && (c.channels == 8 || c.channels == 16 || c.channels == 32);
    if (!cap && !lat)
        return "run kind m8 is B or C with M1's post-processing: with --cores a55, unstaggered, at 1 to 32 channels "
               "(m8_cap), or with --stagger on on the A76 cores at 8, 16 or 32 channels (m8_lat) (M8 §1)";
    if (c.condition != "main" || c.warmup_s != 20 || c.duration_s != 120 || c.prep_threads != 2 || c.time_rknn ||
        c.snapshot || c.thread_counters || c.model_path != "models/yolov8n_i8.rknn" || c.model_sha != kYolov8nSha256 ||
        c.other_freeze)
        return "run kind m8 runs with the defaults: main condition, 20 s warm-up and a 120 s window, K = 2, the "
               "YOLOv8n model, no snapshots, no counters, no timing of rknn_run, and no other freeze commit (M8 §1, "
               "§8 step 2)";
    return "";
}

std::string m9_rule_problem(const M9Choice& c, const std::string& yolov8s_sha256) {
    if (c.freeze_m9 != "none" && !is_commit_sha(c.freeze_m9))
        return "freeze-m9-commit must be none or a full commit SHA";
    if (c.kind != "m9")
        return "";

    if (!is_commit_sha(c.freeze_m9))
        return "run kind m9 needs freeze-m9's commit (M9 §8)";
    if (yolov8s_sha256.empty())
        return "run kind m9: the YOLOv8s model's SHA-256 is not fixed in core/report.h yet (M9 §1, §8 step 4)";
    if (c.model_path != "models/yolov8s_i8.rknn" || c.model_sha != yolov8s_sha256)
        return "run kind m9 runs the YOLOv8s model, models/yolov8s_i8.rknn, by its fixed SHA-256 (M9 §1), and this "
               "is not it";
    const bool arm = (c.variant == "B" || c.variant == "C") && c.post == PostKind::M1;
    const bool main_point = c.condition == "main" && c.channels == 8;
    const bool aux_point = c.condition == "aux" && c.channels >= 1 && c.channels <= 5;
    if (!arm || c.cores != "a76" || c.stagger || !(main_point || aux_point))
        return "run kind m9 is B or C with M1's post-processing on cpu4-7, unstaggered, at 8 channels at the main "
               "condition or at 1 to 5 channels at the auxiliary one (M9 §1, §8 step 2)";
    if (c.warmup_s != 20 || c.duration_s != 120 || c.prep_threads != 2 || c.time_rknn || c.snapshot ||
        c.thread_counters || c.other_freeze)
        return "run kind m9 runs with the defaults: 20 s warm-up and a 120 s window, K = 2, no snapshots, no "
               "counters, no timing of rknn_run, and no other freeze commit (M9 §1, §8 step 2)";
    return "";
}

std::string m9_pass_rule_problem(const M9PassChoice& c, const std::string& yolov8s_sha256) {
    if (c.kind != "check" && c.kind != "m9")
        return "--run-kind is check or m9";
    if (c.freeze_m9 != "none" && !is_commit_sha(c.freeze_m9))
        return "freeze-m9-commit must be none or a full commit SHA";
    if (c.kind == "check") {
        if (c.freeze_m9 != "none")
            return "run kind check is for before freeze-m9: --freeze-m9-commit none";
        if (c.limit < 1 || c.limit > 50)
            return "before freeze-m9 a run with a model uses only the manifest's first 50 frames: --limit 1 to 50 "
                   "(M9 §8 step 3)";
        return "";
    }
    const bool v8n = c.model_sha == kYolov8nSha256;
    const bool v8s = !yolov8s_sha256.empty() && c.model_sha == yolov8s_sha256;
    if (!v8n && !v8s)
        return yolov8s_sha256.empty()
                   ? "a pass of run kind m9 has YOLOv8n's model: the YOLOv8s model's SHA-256 is not fixed in "
                     "core/report.h yet (M9 §1, §8 step 4)"
                   : "a pass of run kind m9 has YOLOv8n's model or M9's YOLOv8s by SHA-256 (M9 §8 step 2), and "
                     "this is neither";
    if (!is_commit_sha(c.freeze_m9) || !c.root || !c.fixed_clocks || c.limit != 0 || !c.compare_dump ||
        c.dump < 50 || !c.objects)
        return "a pass of run kind m9 runs every frame as root, with --fixed-clocks, freeze-m9's commit, "
               "--compare-dump (the dump of §8 step 3's trial) and --dump of at least 50, from the repository's "
               "build (M9 §1, §4, §8 step 2)";
    if (c.guard_mae_given)
        return "a pass of run kind m9 keeps the guard's limit of 10: --guard-mae is for a check (M9 §4)";
    if (!c.heap_given || !c.c_twice_given)
        return "a pass of run kind m9 names the injected frame's heap and whether C runs twice per image, as the "
               "amendment fixes them: --heap NAME and --c-twice yes|no, with no default (M9 §5, §8 step 4)";
    if (c.manifest_images != kM9Images)
        return "a pass of run kind m9 runs the manifest of all 5,000 images (M9 §1)";
    return "";
}

bool m9_guard_asks(double mae, double limit) {
    return mae > limit;
}

M9Guard m9_guard(double mae, double mae_again, bool has_previous, double mae_previous, double limit) {
    if (!m9_guard_asks(mae, limit))
        return M9Guard::None;
    if (mae_again <= limit)
        return M9Guard::StaleThis;
    if (has_previous && mae_previous <= limit)
        return M9Guard::StalePrevious;
    return M9Guard::Listed;
}

bool other_freeze_given(const std::map<std::string, std::string>& args, const std::string& own) {
    for (const char* stage : {"freeze-m2-commit", "freeze-m4-commit", "freeze-m3-commit", "freeze-m6-commit",
                              "freeze-m7-commit", "freeze-m8-commit", "freeze-m9-commit"}) {
        if (own == stage)
            continue;
        const auto it = args.find(stage);
        if (it != args.end() && it->second != "none")
            return true;
    }
    return false;
}
