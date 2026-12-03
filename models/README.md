[한국어](README.ko.md)

# Models

Model files are not committed. The benchmark's files are kept in the release [`data-model-yolov8n_i8-04a76611`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/data-model-yolov8n_i8-04a76611). Download them with:

```sh
cd models
for f in yolov8n_i8.rknn yolov8n.onnx SHA256SUMS; do
    curl -fLO https://github.com/eunkyo3/rk3588s-zero-copy/releases/download/data-model-yolov8n_i8-04a76611/$f
done
sha256sum -c SHA256SUMS && rm SHA256SUMS
```

The conversion is repeated with the command below, but it gives a different `.rknn` file (see below):

```sh
tools/model/convert_yolov8n.sh
# Windows (Git Bash + Docker Desktop):
MSYS_NO_PATHCONV=1 ROOT="$(pwd -W)" tools/model/convert_yolov8n.sh
```

This builds a Docker image with rknn-toolkit2 (the same version as the board's librknnrt, 2.3.2) and converts YOLOv8n into `models/yolov8n_i8.rknn`. The base image is pinned by digest and the Python packages by `tools/model/constraints.txt`.

- **Source:** the RKNN-friendly YOLOv8n ONNX export distributed by [rknn_model_zoo](https://github.com/airockchip/rknn_model_zoo) `v2.3.2` (`examples/yolov8`). Its outputs stop before box decoding, so the post-processing runs on the CPU.
- **Conversion:** `examples/yolov8/python/convert.py` from the same tag, target `rk3588`, INT8. `mean 0, std 255` is built into the model, so the input is uint8 RGB NHWC 640×640.
- **Calibration set:** the 20 COCO images that rknn_model_zoo `datasets/COCO/coco_subset_20.txt` lists, at commit `bad6c73` (tag `v2.3.2`). [coco_subset_20.sha256](coco_subset_20.sha256) gives the SHA-256 of the list and of each image, relative to `datasets/COCO` (AMENDMENTS A10).
- **Checksums:** the downloaded ONNX is checked against its pinned SHA-256 before conversion. `models/yolov8n.sha256` is written by the conversion.

| File | SHA-256 |
|---|---|
| `yolov8n.onnx` | `0c8716701f471067932b797eeb67c8e5db47c693c2557c881d7679ec12e21bc5` |
| `yolov8n_i8.rknn` | `04a76611a785802b08703192455994e07bbfe4531821ae7ed35faf78fe1ec1ee` |

**The conversion is not bit-reproducible.** Two conversions in the same pinned image gave two different `.rknn` files (about 1,200 bytes differ), while the ONNX input was identical. The benchmark uses the file with the SHA-256 above. A new conversion gives a different file and must not replace it.

YOLOv8 is published by Ultralytics under AGPL-3.0. Both files are derived from it and are distributed under the same license; the release holds its text.

## YOLOv10n (M4)

M4 compares YOLOv8n with YOLOv10n, which needs no NMS. Its conversion uses the same pinned image:

```sh
tools/model/convert_yolov10n.sh
# Windows (Git Bash + Docker Desktop):
MSYS_NO_PATHCONV=1 ROOT="$(pwd -W)" tools/model/convert_yolov10n.sh
```

- **Source and conversion:** the YOLOv10n ONNX export and `examples/yolov10/python/convert.py` of rknn_model_zoo `v2.3.2`, target `rk3588`, INT8, with the same 20 calibration images.
- **Checks before converting:** the host is x86_64, as for YOLOv8n; the image's `pip freeze` equals `tools/model/constraints.txt`; the calibration images match [coco_subset_20.sha256](coco_subset_20.sha256); and the ONNX file has the SHA-256 `4a925bcb01b261ab97955bfe6c0dd5ad2e638f6db13198d4b6602750870603f6`.
- **Output:** `models/yolov10n.onnx`, `models/yolov10n_i8.rknn` and `models/yolov10n.sha256`. Since the conversion is not bit-reproducible, the `.rknn` file M4 uses is the one with the SHA-256 below, as for YOLOv8n.
- **The conversion M4 uses** ran on 2026-11-10 on this project's Windows PC, with the container's memory limited to 2 GB. Its use peaked at about 0.5 GB in samples taken every 2–4 s. The toolkit warned about outlier weights in two classification-head layers (`model.23.one2one_cv3.{0,1}.1.1.conv.weight`, about −11 against an absolute mean of 0.5–0.6), which may affect the quantization's accuracy.

| File | SHA-256 |
|---|---|
| `yolov10n.onnx` | `4a925bcb01b261ab97955bfe6c0dd5ad2e638f6db13198d4b6602750870603f6` |
| `yolov10n_i8.rknn` | `6a6442e1addbd1f08dbdb0772aeea1a992233b4f1db3bd451d20823522246f81` |

YOLOv10 is published by THU-MIG under AGPL-3.0.

## YOLOv8s (M9)

M9 measures B against C with a larger model of the same family and export ([prereg/M9.md](../prereg/M9.md) §1). Its conversion uses the same pinned image:

```sh
tools/model/convert_yolov8s.sh
# Windows (Git Bash + Docker Desktop):
MSYS_NO_PATHCONV=1 ROOT="$(pwd -W)" tools/model/convert_yolov8s.sh
```

- **Source and conversion:** the YOLOv8s ONNX export that rknn_model_zoo `v2.3.2` distributes for `examples/yolov8`, from the same location as `yolov8n.onnx`, and `examples/yolov8/python/convert.py` of that tag, target `rk3588`, INT8, with the same 20 calibration images.
- **Checks before converting:** the host is x86_64; the image's `pip freeze` equals `tools/model/constraints.txt`; the calibration images match [coco_subset_20.sha256](coco_subset_20.sha256); the download is an ONNX model (`onnx.checker`); and the ONNX file has the SHA-256 that its first download pinned in `models/yolov8s.onnx.sha256`. The first download writes that file, only after the model check, so a server's error page cannot become the pin; every later one is checked against it.
- **One conversion decides (M9 §1):** the conversion is not bit-reproducible, so the first one that completes gives M9's file, and the script refuses to run once `models/yolov8s_i8.rknn` exists. If the ONNX file is not at the zoo's location, or the conversion fails, no other file is taken in its place (M9 §5).
- **"Not at the zoo's location" is an HTTP 404.** The script says so only then. Any other failure of the download (the network, another status, a file that is not an ONNX model) is reported as a failed download, pins nothing, and the script is run again.
- **Output:** `models/yolov8s.onnx`, `models/yolov8s_i8.rknn` and `models/yolov8s.sha256`. The `.rknn` file's SHA-256 is then put in `src/core/report.h` (`kYolov8sSha256`), and the amendment of M9 §8 step 4 fixes it; until then nothing of run kind `m9` runs with this model.
- **The conversion M9 uses** ran on 2026-12-02, from 07:41:43Z to 07:44:13Z, on this project's Windows PC, from an export of the tree of commit `137d379` (`tools/model` and `models`). The toolkit gave 11 warning lines ([AMENDMENTS A20](../prereg/AMENDMENTS.md)): one that `model.0.conv.weight` has an outlier value (26.039 against an absolute mean of 4.03), which may affect the quantization's accuracy, and 10 that the input and the nine outputs change from float32 to int8. The files are kept in the release [`data-model-yolov8s_i8-68bbf534`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/data-model-yolov8s_i8-68bbf534).

| File | SHA-256 |
|---|---|
| `yolov8s.onnx` | `927da9dc878f5c1bc86471806a92e37d0df7fef782cb2164962691d871848b2e` |
| `yolov8s_i8.rknn` | `68bbf534f68d9bb93077825f30fd3917c74b77e9eb003c464383b3116be32cf1` |

YOLOv8 is published by Ultralytics under AGPL-3.0.
