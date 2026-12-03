#!/bin/sh
# Runs inside the rknn-toolkit2 image; writes into /models. M9's YOLOv8s (prereg/M9.md §1, §5, §8 step 2):
# the zoo's yolov8s.onnx from the same location as M1's yolov8n.onnx, converted as YOLOv8n was, with the
# checks YOLOv10n's conversion made first.
#   - The ONNX file's SHA-256 is pinned at the first download: /models/yolov8s.onnx.sha256 is written then
#     (commit it), and every later run checks the download against it. Nothing is pinned before the
#     download is known to be an ONNX model (onnx.checker), so an error page served with status 200 cannot
#     become the pin.
#   - One conversion decides: the first that completes gives M9's file. With /models/yolov8s_i8.rknn
#     there, nothing is downloaded or converted.
#   - If the ONNX file is not at the zoo's location, nothing is taken in its place (M9 §5). "Not at the
#     zoo's location" is the server answering 404 for it. Any other failure of the download (the network,
#     another status) is said as such, is not that case, and the script is run again.
set -eu

ZOO_REF=${ZOO_REF:-v2.3.2}
ONNX_URL=https://ftrg.zbox.filez.com/v2/delivery/data/95f00b0fc900458ba134f8b180b3f7a1/examples/yolov8/yolov8s.onnx
PIN=/models/yolov8s.onnx.sha256

[ ! -e /models/yolov8s_i8.rknn ] || {
    echo "models/yolov8s_i8.rknn exists: one conversion decides (M9 §1), and it is not made again" >&2
    exit 1
}
# YOLOv8n was converted on x86_64 in an image whose packages equal constraints.txt; hold YOLOv8s to the same.
[ "$(uname -m)" = x86_64 ] || { echo "needs an x86_64 host, got $(uname -m)" >&2; exit 1; }
pip freeze | diff /work/constraints.txt - || { echo "image packages differ from constraints.txt" >&2; exit 1; }

git clone -q --depth 1 --branch "$ZOO_REF" https://github.com/airockchip/rknn_model_zoo.git /tmp/zoo
(cd /tmp/zoo/datasets/COCO && sha256sum -c --quiet /models/coco_subset_20.sha256)
# -q with --server-response prints the response headers only; the last status line is that of the final
# response, after any redirect.
rc=0
wget -q --server-response -O /tmp/yolov8s.onnx "$ONNX_URL" 2> /tmp/yolov8s.wget || rc=$?
status=$(awk '$1 ~ /^HTTP\// { s = $2 } END { print s }' /tmp/yolov8s.wget)
if [ "$rc" -ne 0 ]; then
    if [ "$status" = 404 ]; then
        echo "yolov8s.onnx is not available at the zoo's location for $ZOO_REF (HTTP 404): no other file is taken (M9 §5)" >&2
    else
        echo "the download of yolov8s.onnx failed (wget exit $rc, HTTP status ${status:-none}): this is not M9 §5's" \
            "'not available at the zoo's location', which is a 404; nothing is pinned or converted, run it again" >&2
    fi
    exit 1
fi
# The file must be an ONNX model before its SHA-256 can be pinned or checked: a server's error page with status
# 200 is not one.
python -c "import onnx; onnx.checker.check_model('/tmp/yolov8s.onnx')" || {
    echo "the download (HTTP status ${status:-none}) is not an ONNX model: nothing is pinned or converted, and this" \
        "is not M9 §5's 'not available at the zoo's location'; run it again" >&2
    exit 1
}
if [ -e "$PIN" ]; then
    (cd /tmp && sha256sum -c "$PIN") || { echo "the download is not the file pinned in models/yolov8s.onnx.sha256" >&2; exit 1; }
else
    (cd /tmp && sha256sum yolov8s.onnx) > "$PIN.tmp"
    mv "$PIN.tmp" "$PIN"
    echo "first download: pinned in models/yolov8s.onnx.sha256 (commit it): $(cat "$PIN")"
fi
cp /tmp/yolov8s.onnx /models/yolov8s.onnx

# convert.py resolves its calibration list (datasets/COCO/coco_subset_20.txt) relative to its own directory.
# The .rknn is written under another name and moved into place only when the conversion has completed.
cd /tmp/zoo/examples/yolov8/python
python convert.py /models/yolov8s.onnx rk3588 i8 /tmp/yolov8s_i8.rknn
[ -s /tmp/yolov8s_i8.rknn ] || { echo "the conversion gave no file" >&2; exit 1; }
cp /tmp/yolov8s_i8.rknn /models/yolov8s_i8.rknn.tmp
mv /models/yolov8s_i8.rknn.tmp /models/yolov8s_i8.rknn

cd /models
{
    sha256sum yolov8s.onnx yolov8s_i8.rknn
    echo "rknn-toolkit2 $(python -c "import importlib.metadata as m; print(m.version('rknn-toolkit2'))")"
    echo "rknn_model_zoo $ZOO_REF $(git -C /tmp/zoo rev-parse HEAD)"
    echo "host $(uname -m)"
} > yolov8s.sha256.tmp
mv yolov8s.sha256.tmp yolov8s.sha256
cat yolov8s.sha256
