"""The values that the amendment of prereg/M9.md §8 step 4 fixes before freeze-m9, and nothing else.

Every statement here is the assignment of a literal to a name (tests/test_m9.py checks that): no code runs
from this file. tools/stream_session.py imports it and gives the values under the same names, which is where the
other tools read them. Because it holds only these values, tools/m9_checks.py's rule that the board's records
come from one build leaves this one file out of its comparison of the code (§8 step 3): the checks are judged
again once the amendment has filled it, and tools/m9_checks.py then compares each value with the checks' records.
After freeze-m9 this file is part of the frozen code like any other (M9 §9).
"""

# P_cap,s with the session it comes from (§5, §8 step 3): (the session's name in results/calibration/, its value
# in inferences per second as a decimal string), or (the session's name, "missing") when no run of that session
# was valid. None before it is fixed: no m9_s session starts then. The session's records must give this value
# (stream_session.m9_p_cap_s). n_30 is not in the run rules (§8 step 2): it is computed from this value.
M9_P_CAP_S = ("20261203T072036Z_p_cap_s", "100.1917")

# §5: True when C's prepare could read the tool's buffer in none of the heaps: m9_acc is then not run, and
# M9-H2's verdicts are indeterminate (no injection).
M9_NO_INJECTION = False

# §5: why there is no YOLOv8s model, as one line of text, when there is none: the conversion failed, the runtime
# on the board refused the model, yolov8s.onnx was not available at the zoo's location, or the model's outputs are
# not the nine of YOLOv8n's export with the same shapes. m9_s and the YOLOv8s pass are then not run; M9-H1's
# verdicts and M9-H2's secondary verdicts are indeterminate (no model). None when there is a model.
M9_NO_MODEL = None

# §8 step 4's table, "the frames' manifest and its SHA-256; the dma-heap and the descriptor of the injected frame;
# whether C runs twice per image (§5)", and "the SHA-256 of the 50-frame dumps": what a pass of m9_acc must show in
# its header (stream_session.m9_fixed_values). None before each is fixed: no pass is evaluated then.
# of the frames' manifest.tsv (results/check/<UTC>_m9_frames)
M9_MANIFEST_SHA256 = "01a1efc7b24a42b8b3466d56686de6530006189574aabd4f888a36177adc81de"
M9_FRAME_HEAP = "system-uncached-dma32"  # the dma-heap of the injected frame's buffer (§1, §5)
# the injected frame's descriptor, as the accuracy tool's header writes it
M9_FRAME_DESCRIPTOR = (
    "1 object(s) of 4177920 bytes modifier 0; "
    "1 layer(s) NV12 with 2 planes [object 0 offset 0 pitch 1920] [object 0 offset 2088960 pitch 1920]; "
    "frame 1920x1080; AVFrame format AV_PIX_FMT_DRM_PRIME, no hw_frames_ctx; "
    "rows 1080 to 1087 of the luma plane 0, the bytes after the chroma rows 0"
)
M9_C_TWICE = False  # True when each pass runs C twice on every image (§5 (iii)), else False
# Per model, the SHA-256 of the dump.sha256 of §8 step 3's trial (results/check/<UTC>_m9_trial_<model>), which the
# pass's determinism check compares with (§1).
M9_DUMP_SHA256 = {
    "yolov8n": "0cf2472e5cf303ac918b1fcbe694523cedad145c3afed63e0bee59019c1b646b",
    "yolov8s": "d707174b74214adbec58fd4d118aa6eba722f6f737b0dc9833a7942ba8734bc2",
}
