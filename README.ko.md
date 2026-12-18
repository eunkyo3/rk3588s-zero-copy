[English](README.md)

# rk3588s-zero-copy

RK3588S에서 제로카피 영상 파이프라인은 실제로 얼마나 절약하며, 어떤 조건에서 그런가? 이 저장소는 NanoPi R6C에서 수행한 사전 등록 실험으로 이 질문에 답하고, 실험이 잰 경로를 그 보드에 설치하는 패키지로도 제공한다.

이 프로젝트가 공개하는 것:
- 사전 등록한 가설마다 판정과 그 근거가 된 측정을 담은 리포트: [docs/report/M1.ko.md](docs/report/M1.ko.md)
- 선택 설계에 대한 탐색용 리포트. 아무것도 판정하지 않는다: [docs/report/M1.1.ko.md](docs/report/M1.1.ko.md)
- C의 후처리를 빠르게 한 M2의 리포트. 따로 사전 등록한 가설이 있다: [docs/report/M2.ko.md](docs/report/M2.ko.md)
- NMS 없는 모델(YOLOv10n)에 대한 M4의 부록 리포트. 가설 없이 등록했다: [docs/report/M4.ko.md](docs/report/M4.ko.md)
- 초기화한 보드에서 명령 하나로 H1의 지점을 재현한 M3의 리포트: [docs/report/M3.ko.md](docs/report/M3.ko.md)
- 패키지로 만든 경로를 B, C와 비교해 잰 M5의 리포트: [docs/report/M5.ko.md](docs/report/M5.ko.md)
- C의 절감이 어디서 오는지를 본 M6의 리포트: [docs/report/M6.ko.md](docs/report/M6.ko.md)
- 보조 조건의 네 칸, 디코더 스레드, 커널 쪽을 본 M7의 리포트: [docs/report/M7.ko.md](docs/report/M7.ko.md)
- A55 코어에서의 수용량과 도착을 엇갈리게 했을 때의 지연을 본 M8의 리포트: [docs/report/M8.ko.md](docs/report/M8.ko.md)
- 더 큰 모델(YOLOv8s)과 라벨 대비 RGA 경로의 정확도를 본 M9의 리포트: [docs/report/M9.ko.md](docs/report/M9.ko.md)
- NanoPi R6C용 서비스와 라이브러리인 패키지 `rkzc`: [docs/install.ko.md](docs/install.ko.md)
- 다채널 검출 데모: [docs/notes/demo.ko.md](docs/notes/demo.ko.md)
- 결과를 다시 만드는 스크립트

실험이 먼저였고, 코드는 실험을 재현할 수 있도록 여기에 둔다. 제로카피가 아무것도 절약하지 못한다는 결과였어도 유효한 답이었다. 패키지는 그 뒤에 만들었고, 실험이 그것을 한 번 쟀다(M5: 0.1.1 버전, 한 지점).

## 제로카피 경로를 쓰려면

실험이 잰 경로(변형 C: 하드웨어 디코딩, RGA, NPU, 픽셀의 CPU 복사 없음)를 NanoPi R6C용 패키지 `rkzc`로도 만들었다. RTSP 카메라를 읽어 검출 결과를 JSON 줄로 내보내는 systemd 서비스와, C++, C, Python 인터페이스가 있는 라이브러리다.

```sh
wget https://github.com/eunkyo3/rk3588s-zero-copy/releases/download/rkzc-v0.1.2/rkzc_0.1.2-1_arm64.deb
sudo apt install ./rkzc_0.1.2-1_arm64.deb
sudo rkzc-fetch-model yolov8n                 # 모델은 패키지에 없다
sudoedit /etc/rkzc/detect.toml                # 카메라의 RTSP URL
sudo systemctl enable --now rkzc-detect
nc -U /run/rkzc/detect.sock                   # 프레임마다 JSON 객체 하나. video 그룹의 사용자가 읽을 수 있다
```

- **그 밖의 것**(설치가 내려받는 것, 시작 전 점검, Python과 C++에서 쓰기, 제거, 라이선스)은 [docs/install.ko.md](docs/install.ko.md)에 있다. 라이브러리가 무엇이고 한계가 무엇인지는 [lib/README.ko.md](lib/README.ko.md)에 있다.
- **시험한 환경**은 FriendlyElec의 Ubuntu 24.04 이미지를 올린 NanoPi R6C 한 대다. 다른 보드, 카메라, 모델에서 이 페이지의 수치가 나온다고 약속하지 않는다.
- **측정한 것**은 한 지점, 곧 1080p 8채널에 채널당 초당 5회 추론이다([M5](docs/report/M5.ko.md)). 0.1.2부터 패키지가 돌리는 방식인 A76 코어에서 서비스의 프로세스 CPU는 CPU 경로 B보다 58.6% 낮았고 C와 비슷했다. 여덟 코어 전부에 두면 C보다 39.8% 더 썼다. M5는 0.1.1에 그 줄을 드롭인으로 넣어 쟀고, 0.1.2 자체는 재지 않았다.

## 비교 대상

두 파이프라인은 RTSP 입력, 디코더(ffmpeg-rockchip `h264_rkmpp`, DRM PRIME 프레임), 모델(YOLOv8n INT8), 파이프라인 구조가 같다. 디코딩된 프레임에서 NPU 입력까지의 경로만 다르다.

| 변형 | 디코딩된 프레임 → NPU 입력 |
|---|---|
| **B** CPU 복사 | 프레임을 `mmap`하고, OpenCV로 전처리한 뒤, 바인딩된 NPU 입력 버퍼에 `memcpy`로 복사한다([AMENDMENTS A3](prereg/AMENDMENTS.ko.md)) |
| **C** 제로카피 | dma-buf fd → RGA → `rknn_create_mem_from_fd`로 등록한 dma-heap 버퍼 |
| A (참조) | 소프트웨어 디코딩 + B 경로, 1–2채널만 |
| none | 디코딩만 한다. 디코더가 몇 채널까지 감당하는지 찾는 데 쓴다 |

## M1 결과

`freeze-m1` 뒤 2026-11-03에 134회를 실행했고, 모두 유효했다. 전체 보고서는 [docs/report/M1.ko.md](docs/report/M1.ko.md)에 있다.

| 가설 | 사양 판정 | 실질 판정 | 수치 |
|---|---|---|---|
| H1, 8채널(채널당 5 fps)의 프로세스 CPU | 채택 | 채택 | 120초당 B 43.3초, C 18.6초: 57.1% 적음 |
| H2, 5채널(채널당 30 fps)의 p99 지연 | 기각 | 기각 | B 24.5 ms, C 25.9 ms |
| H3, 채널당 5 fps를 유지하는 최대 채널 수 | 채택 | 판정 불가(상한 도달) | B 32, C 32, 상한 |

- **CPU:** C는 모든 채널 수에서 프로세스 CPU를 절반가량 줄인다. 5 fps에서 50–58%, 30 fps에서 72–73%다.
- **지연:** C의 중앙값 지연은 16채널까지 낮다. NPU가 바빠지면, 즉 30 fps 5채널과 32채널에서는 p99가 낮지 않다.
- **채널:** 두 변형 모두 A76 코어 네 개 안에서 상한인 32채널까지 모든 채널 수를 유지했다.
- **조건:** 파이프라인이 A76 코어에서 돌고 디코더 버퍼가 CPU 캐시를 쓸 때의 결과다. 모든 C 결과에는 A6의 표시가 붙는다. NPU 런타임은 여전히 자체적으로 작은 복사를 한다.

![CPU, 본편 조건](docs/report/figures/cpu_main.svg)

- **4K, 탐색용(M1.1):** 2026-11-04에 1·2·4·8채널로 24회를 실행했고, 모두 유효했다. 이번에도 C의 프로세스 CPU가 59–60% 적었고, 모든 채널 수에서 p99가 낮았다. 4K에서는 A5의 동등성을 주장하지 않는다(B에 대한 텐서 MAE: C 4.52, R 1.88). 아무것도 판정하지 않는다. [M1.1 보고서](docs/report/M1.1.ko.md#4k-입력a11)를 보라.
- **§13의 설계, 탐색용(M1.1):** 2026-11-04에 26회를 실행했고 모두 유효했다. 설계마다 자기 B와 C를 다시 돌렸다. B의 마지막 복사만 없앤 B-direct는 8채널에서 B의 프로세스 CPU를 2.8% 줄였다. C는 55.7%다. 그러니 C의 절감은 대부분 C와 B-direct를 가르는 것, 주로 RGA3에서의 변환에 있다. 전처리 스레드 네 개는 B의 지연을 낮추지 않았고, A55 코어에서 두 변형 모두 8채널을 유지했다. 사후에 발견한 것: 채널들의 프레임이 얼마나 몰려 도착하는지는 프로토콜이 통제하지 않는데, 여러 채널의 측정점에서 지연이 이와 함께 움직였다. 아무것도 판정하지 않는다. [M1.1 보고서](docs/report/M1.1.ko.md)를 보라.
- **M2, C의 더 빠른 후처리(사전 등록):** 2026-11-05에 12회를 실행했고 모두 유효했다. 검출이 M1과 같은 NEON 후처리를 넣은 갈래 Cp는 C보다 프로세스 CPU를 8채널에서 6.07%, 5채널 × 30 fps에서 14.73% 적게 썼다. 두 가설(기준 3%와 5%, 프로토타입을 본 뒤 정했고 이를 공개함)이 모두 채택됐다. 차이의 대부분은 후처리가 도는 NPU 워커 스레드에 있다(탐색). [M2 리포트](docs/report/M2.ko.md)를 보라.
- **M4, NMS 없는 모델(등록한 부록, 가설 없음):** 2026-11-18에 COCO val2017 5,000장에 대한 정확도 패스 4개와 보드 실행 24회를 했고, 모두 유효했다. AP@[.5:.95]는 YOLOv8n이 36.8(INT8, 보드)과 37.3(FP32), YOLOv10n이 37.8과 38.4였다. YOLOv10n의 NPU 용량은 16% 낮아서(초당 161.8회 대 193.2회) 5채널 × 30 fps에서 포화다. C 파이프라인에서 그 `rknn_run`은 약 3 ms 길었고, 프로세스 CPU 차이는 +1.7%와 +5.4%였으며 구간은 0을 걸친다. 아무것도 판정하지 않는다. [M4 리포트](docs/report/M4.ko.md)를 보라.
- **M3, 재현(사전 등록):** 2026-11-19에 보드를 기본 이미지로 초기화하고 명령 하나로 설정한 뒤 H1의 지점을 쟀더니 프로세스 CPU가 B 44.4초, C 19.5초였다. 등록한 네 값 모두 M1의 ±10% 안이었다. [M3 리포트](docs/report/M3.ko.md)를 보라.
- **M5, 패키지로 만든 경로(사전 등록):** 2026-11-23에 12회, 모두 유효. `rkzc` 0.1.1의 서비스는 그 버전이 설치하던 대로 여덟 코어 전부에서 돌 때 B보다 프로세스 CPU를 38.5% 덜 썼고, A76 코어로 제한하면 58.6% 덜 썼다. 두 가설(임계값 25%) 모두 채택됐다. C에 비해서는 여덟 코어 전부에서 39.8% 더 썼고 A76 코어에서는 비슷했다. [M5 리포트](docs/report/M5.ko.md)를 보라.
- **M6, C의 절감이 어디서 오는가(사전 등록):** 2026-11-24에 24회, 모두 유효. 세 가설 모두 채택됐다. RGA3가 변환하고 CPU가 모든 텐서를 여전히 복사해도 B 대비 C의 절감 중 93.5%가 남았다. 임계값 90%를 작은 여유로 넘었다. 패키지의 후처리를 쓴 C에 다른 것은 그대로 두고 모든 CPU를 허용하자 프로세스 CPU가 47.8% 늘었다. OpenCV 대신 libyuv를 쓴 B는 B보다 28.8% 덜 썼고, C는 그보다 38.4% 낮다. [M6 리포트](docs/report/M6.ko.md)를 보라.
- **M7, 보조 조건의 네 칸, 디코더 스레드, 커널 쪽(사전 등록):** 2026-11-27에 두 세션으로 30회, 모두 유효. 두 가설 모두 채택됐다. 5채널 × 30 fps에서 RGA3가 변환하고 CPU가 여전히 복사해도 B 대비 C의 절감 중 96.2%가 남았다(임계값 90%). 8채널에서 C의 디코더 스레드는 Bd의 것보다 CPU를 1.74초 더 썼고, 이 차이를 보인 세 번째 세션이다(임계값 0.50초). 왜인지는 모른다. 명령어가 더 많이 돌았는지 같은 명령어가 더 느리게 돌았는지를 보였을 하드웨어 카운터가 동결 전 점검에서 실패해서, 카운터를 단 구성은 돌리지 않았다. 커널 쪽에서는 RGA3의 인터럽트 스레드와 kworker가 121초당 C에서 B보다 8채널에서 0.20초, 5채널 × 30 fps에서 0.77초 더 돌았다. [M7 리포트](docs/report/M7.ko.md)를 보라.
- **M8, A55 코어에서의 수용량과 도착을 엇갈리게 했을 때의 지연(사전 등록):** 2026-12-01에 두 세션으로 64회, 모두 유효. 두 가설 모두 채택됐다. 파이프라인을 A55 코어 네 개에 두고 채널당 초당 5회 추론할 때 C는 27채널, B는 17채널을 유지했다. C의 27은 경계선이어서, 지연 중앙값이 26채널의 30~40 ms에 비해 267~395 ms였다. A76 코어에서 엇갈림 샘플러로 8채널을 돌릴 때 C의 종단 간 p99 지연은 19.1 ms, B는 22.6 ms로, 세 반복 모두에서 약 15% 낮았다(임계값 10%). 그 판정을 대신하지 않는 보조 판정은 16채널에서 기각(세 반복 중 둘에서 C의 p99가 B보다 높았다), 32채널에서 채택이다(B의 첫 실행은 준비 구간의 밀린 프레임이 측정 구간까지 이어졌다). 16채널에서 왜 그런지는 모른다. [M8 리포트](docs/report/M8.ko.md)를 보라.
- **M9, 더 큰 모델과 라벨 대비 RGA 경로의 정확도(사전 등록):** 2026-12-16에 한 세션으로 12회, 모두 유효. COCO val2017 정확도 패스 둘도 모두 유효. 두 가설 모두 채택됐다. YOLOv8s로 8채널 × 초당 5회 추론할 때 C는 B보다 프로세스 CPU를 50.8% 적게 썼다(120초 측정 구간마다 22.9초 대 46.6초, 임계값 25%). 절감은 입력 경로에 그대로 있었다. YOLOv8n으로 돌린 M1의 실행에 비해 B는 3.3초, C는 4.4초 더 썼다. 정확도는 val2017 이미지 5,000장을 1080p NV12 프레임에 맞게 키워, 디코더 없이 각 경로의 준비 단계에 주입해 쟀다. C의 RGA 경로를 거친 YOLOv8n의 AP는 B의 CPU 경로보다 0.093포인트 낮았다(한계 0.5포인트, 부트스트랩 구간 −0.268~+0.088). 그 판정을 대신하지 않는 YOLOv8s의 보조 판정도 채택이다: 0.176포인트 낮았다(구간 −0.317~−0.029). 이 프레임은 디코딩한 영상이 아니라 키운 정지 이미지다. 2026-12-15부터 스트림 서버는 운영자 PC 위의 가상 머신이다(A21). [M9 리포트](docs/report/M9.ko.md)를 보라.
- **데모:** 8채널에서 C가 검출한 결과를 오프라인으로 렌더했다([docs/notes/demo.ko.md](docs/notes/demo.ko.md)). 영상은 `v0.1-m1` Release에 첨부하며, 그 속 원본 영상은 Apache-2.0이 아니다([라이선스](#라이선스)).

![검출 데모의 한 프레임](docs/report/demo/demo_m1.jpg)

## 지금까지의 발견

B/C 비교 실행 전에, 두 파이프라인을 만들고 캘리브레이션하면서 알아낸 것들이다.

- **`rknn_inputs_set`은 바인딩된 출력과 함께 쓸 수 없다**(librknnrt 2.3.2). 컨텍스트의 입력을 `rknn_inputs_set`으로 넣으면 `rknn_set_io_mem`으로 바인딩한 출력이 전혀 기록되지 않고 0으로 남는다. 그래서 B는 바인딩된 입력 버퍼에 `memcpy`로 입력을 복사한다. ([A3](prereg/AMENDMENTS.ko.md))
- **1/3 축소에서 RGA3의 축소기는 OpenCV와 한 픽셀 어긋난 고정 3×3 박스다.** 1920×1080 → 640×360에서 출력 픽셀 하나는 OpenCV `INTER_AREA`의 블록보다 한 픽셀 뒤에서 시작하는 3×3 입력 블록의 평균이고, RGA의 보간 설정은 효과가 없다. B를 여기에 맞춰 `INTER_AREA`의 휘도 박스를 한 픽셀 옮기자, B와 C 텐서의 평균 절대 차이가 2.41로 줄었다(0–255 기준). `INTER_LINEAR`로는 4.50, 그냥 `INTER_AREA`로는 3.78이었다. ([A4](prereg/AMENDMENTS.ko.md))
- **동등성에는 다른 잣대가 필요했다.** 이 작은 텐서 차이만으로 INT8 모델의 신뢰도가 최대 0.26 움직인다. 등록한 기준은 픽셀이 완전히 같은 입력만 통과할 수 있었고, B와 C는 통과하지 못했다. 수정한 기준은 C와 B의 차이가 B의 허용 가능한 두 OpenCV 변형 사이의 차이보다 크지 않고, 전체 박스 수가 2% 안에서 일치할 것을 요구한다. B와 C는 이를 통과한다. 이 기준은 데이터를 본 뒤에 정했다. 그래서 기준을 정할 때 쓰지 않은 영상 3개로 하는 검사를 실행 전에 등록했고([A8](prereg/AMENDMENTS.ko.md)), B와 C는 2,414프레임 전체로도, 영상별로도 이 검사를 통과한다. ([A5](prereg/AMENDMENTS.ko.md), [동등성](docs/notes/equivalence.ko.md))
- **"제로카피"도 NPU 런타임 안에서는 복사한다.** C의 코드는 픽셀 데이터를 복사하지 않지만, `rknn_run` 한 번마다 작은 복사가 약 1,150번(각 512바이트 이하, 모두 합쳐 약 15 KB) 일어나며 B도 같다. 프로파일 샘플로 세면 이것만으로 등록한 제로카피 perf 기준을 넘는다. strace 검사(C에서 dma-buf `mmap` 없음)는 통과한다. 런타임이 추론 1회당 약 1.2 MB인 출력을 CPU로 변환하는지는 아직 밝히지 못했다. ([A6](prereg/AMENDMENTS.ko.md))
- **A76의 최고 클럭이 부팅마다 바뀐다.** cpu4–5의 최고 주파수가 어떤 부팅에서는 2304 MHz, 다른 부팅에서는 2352 MHz였다. 그래서 두 A76 클러스터를, 확인한 모든 부팅에서 제공된 2208 MHz로 고정했다. ([A7](prereg/AMENDMENTS.ko.md))
- **NPU 코어 3개는 코어 1개의 2.8배다.** 코어를 늘릴수록 `rknn_run`이 14.1 ms에서 15.0 ms로 느려져, 메모리 대역폭 같은 공유 자원이 병목임을 시사한다. 후처리를 포함한 NPU 단계는 초당 194.2회 추론이 최대이며, 이것이 파이프라인 전체의 상한이다. ([캘리브레이션](docs/notes/calibration.ko.md))

## 구조

### 측정 구성

```mermaid
flowchart LR
    subgraph PC["송출 PC"]
        V["영상 4개<br>1080p30 H.264"] --> P["ffmpeg 송출기<br>재인코딩 없이 반복 재생"]
        P --> M["mediamtx<br>RTSP :8554"]
    end
    subgraph BOARD["NanoPi R6C, RK3588S"]
        BM["bench_main<br>변형 하나, N채널"]
        SS["stream_session.py<br>세션"]
    end
    M -- "RTSP over TCP, ch1~ch32<br>유선 이더넷" --> BM
    SS -. "SSH: 서버 시작·종료,<br>로그 읽기" .-> M
```

스트림은 별도 PC가 송출한다. 그래서 송출 부담이 보드에 걸리지 않는다. 채널 `chN`은 영상 4개 중 하나를 반복 재생하고([stream-server/assignment_m1.txt](stream-server/assignment_m1.txt)), 보드가 접속할 때 송출을 시작한다. 그래서 실행마다 각 영상이 처음부터 재생된다. 서버 로그는 모든 실행의 유효성 검사 항목 중 하나다(PROTOCOL §9.3).

### 파이프라인

모든 변형이 같은 단계를 거친다(PROTOCOL §5.1). A만 VPU 대신 소프트웨어로 디코딩한다.

```mermaid
flowchart LR
    D["디코더 스레드<br>채널당 1개<br>VPU에서 h264_rkmpp"] --> S["샘플러<br>6프레임마다 1개: 5 fps<br>또는 모든 프레임: 30 fps"]
    S --> Q1["Q1<br>2 × 채널 수<br>가장 오래된 것을 버림"]
    Q1 --> PP["전처리 풀<br>스레드 2개<br>슬롯 확보 → prepare"]
    PP --> Q2["Q2<br>깊이 6"]
    Q2 --> W["NPU 워커<br>NPU 코어당 1개, 3개<br>bind → rknn_run<br>→ 후처리"]
    W -. "슬롯 반환" .-> PP
```

- 입력 슬롯 11개를 전처리 풀과 NPU 워커가 함께 쓴다. 프레임을 버리는 큐는 Q1뿐이다.
- NPU 워커는 각각 NPU 코어 하나에 고정된 RKNN 컨텍스트를 하나씩 가진다. Q2에서 아무 슬롯이나 받아 자기 컨텍스트에 바인딩한다.
- 파이프라인과 라이브러리가 만드는 모든 스레드는 A76 코어 4개(cpu4–7)에서 돈다. cpu0의 스레드가 NPU 부하, 온도, 클럭, 프로세스 메모리, 채널별 디코딩 프레임 수를 1초마다 기록한다.
- CPU, DDR, NPU 클럭은 고정한다([AMENDMENTS A7](prereg/AMENDMENTS.ko.md)). 클럭이 고정값 아래로 내려간 실행은 무효다.

### B와 C

`prepare`, `bind`, 입력 슬롯의 메모리만 다르다(PROTOCOL §5.2).

```mermaid
flowchart TB
    F["디코딩된 프레임<br>DRM PRIME dma-buf, NV12 1920×1080"]
    subgraph B["B: CPU 복사"]
        B1["mmap, DMA_BUF sync<br>CPU가 프레임을 읽음"] --> B2["A76 코어에서 OpenCV<br>크기 조정 후 NV12 → RGB"]
        B2 --> B3["CPU 메모리의 슬롯"] --> B4["bind: memcpy로<br>컨텍스트 입력 버퍼에 복사"]
    end
    subgraph C["C: 제로카피"]
        C1["dma-buf fd를<br>RGA로 가져옴"] --> C2["RGA3<br>크기 조정과 NV12 → RGB"]
        C2 --> C3["슬롯: 모든 컨텍스트에<br>등록한 dma-heap 버퍼"] --> C4["bind: rknn_set_io_mem"]
    end
    F --> B1
    F --> C1
    B4 --> N["NPU: rknn_run<br>YOLOv8n INT8, 640×640"]
    C4 --> N
    N --> PO["CPU 후처리<br>박스 디코딩, NMS"]
```

둘 다 640×640 슬롯 가운데에 640×360 이미지를 쓴다. 슬롯 테두리는 시작할 때 한 번 채운다. C에서는 스트리밍 중에 CPU가 픽셀 데이터를 읽거나 쓰지 않는다. perf 프로파일로 이를 확인하며(PROTOCOL §11.4), 확인한 결과는 [AMENDMENTS A6](prereg/AMENDMENTS.ko.md)에 있다.

## 스택

| 계층 | 사용한 것 | 비고 |
|---|---|---|
| 보드 | FriendlyElec NanoPi R6C: RK3588S, Cortex-A76 4개와 Cortex-A55 4개, 3코어 NPU, 8 GB | 방열판과 팬. 냉각 구성은 M1-3 열 확인으로 확정한다 |
| OS | FriendlyElec Ubuntu 24.04, 커널 6.1 | RKNPU 드라이버 0.9.8 |
| 디코딩 | [ffmpeg-rockchip](https://github.com/nyanmisaka/ffmpeg-rockchip) 커밋 `8b4385e9`, Rockchip MPP 위의 `h264_rkmpp` | DRM PRIME 프레임. A는 ffmpeg의 소프트웨어 H.264 디코더를 쓴다. |
| C의 전처리 | librga 1.10.3, im2d API, RGA3 코어 2개 | |
| B와 A의 전처리 | OpenCV 4.6.0(Ubuntu 패키지), 단일 스레드 | [AMENDMENTS A2](prereg/AMENDMENTS.ko.md) |
| 추론 | RKNN 런타임(librknnrt) 2.3.2, C API | 컨텍스트 3개, NPU 코어당 1개 |
| 모델 | rknn_model_zoo v2.3.2의 YOLOv8n, rknn-toolkit2 2.3.2로 INT8 변환 | [models/README.ko.md](models/README.ko.md) |
| 코드 | C++17, CMake, gcc 13.3 | |
| 스트림 | 별도 Linux PC의 mediamtx v1.21.2와 ffmpeg | [stream-server/README.ko.md](stream-server/README.ko.md) |
| 스크립트 | POSIX 셸, Python 3(표준 라이브러리만. `tools/equivalence_check.py`와 `tools/m1_report.py`는 numpy, `tools/m1_plots.py`는 matplotlib도 씀) | 세션, 분석, 검사 |

정확한 버전과 하드웨어 블록은 [docs/notes/env.ko.md](docs/notes/env.ko.md)에 있다.

## 사전 등록

가설, 판정 규칙, 측정 프로토콜은 어떤 측정보다 먼저 등록했다.

- [prereg/HYPOTHESES.ko.md](prereg/HYPOTHESES.ko.md): H1 (8채널에서의 CPU), H2 (5채널에서의 p99 지연), H3 (최대 채널 수)
- [prereg/PROTOCOL.ko.md](prereg/PROTOCOL.ko.md): 조건, 지표, 유효성 규칙, 동등성 기준
- [prereg/AMENDMENTS.ko.md](prereg/AMENDMENTS.ko.md): 이후 변경의 추가 전용 기록

등록은 두 단계다. `prereg-v1`은 가설과 프로토콜을 고정한다. `freeze-m1`은 B/C 비교 실행 전에 구현 설정을 고정한다. 각 단계의 기준 시각은 커밋 날짜가 아니라 해당 GitHub Release의 `created_at`이다.

## 마일스톤

| 마일스톤 | 내용 | 상태 | 등록 | 릴리스 | 보고서 |
|---|---|---|---|---|---|
| M1 | B 대 C 파이프라인, 채널 스윕 리포트, 다채널 검출 데모 | 공개 | [`prereg-v1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-v1), [`amend-A8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A8), [`freeze-m1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m1) | [`v0.1-m1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.1-m1) | [M1](docs/report/M1.ko.md) |
| M1.1 (선택) | 민감도 및 탐색 실행: 4K 입력(A11)과 PROTOCOL §13의 설계 | 공개, 탐색적 | `freeze-m1` 뒤의 [`amend-A12`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A12) | [`v0.1.1`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.1.1) | [M1.1](docs/report/M1.1.ko.md) |
| M2 | 후처리 최적화, 동일 모델 | 공개, CPU 가설 두 개 모두 채택 | [`prereg-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m2), [`freeze-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m2)([`amend-A13`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A13)과 함께) | [`v0.2-m2`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.2-m2) | [M2](docs/report/M2.ko.md) |
| M4 | 부록: NMS 없는 모델, mAP와 처리량 | 보고함, 판정 없음(가설 없음) | [`prereg-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m4), [`freeze-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m4)([`amend-A14`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A14)와 함께) | [`v0.4-m4`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.4-m4) | [M4](docs/report/M4.ko.md) |
| M3 | 초기화한 보드에서 H1 지점을 명령 하나로 재현 | 공개: 재현됨, 네 값 모두 M1의 ±10% 안([prereg/M3.md](prereg/M3.ko.md)) | [`prereg-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m3), [`freeze-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m3) ([`amend-A15`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A15) 포함) | [`v0.3-m3`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.3-m3) | [M3](docs/report/M3.ko.md) |
| M5 | 패키지로 만든 경로(`rkzc`)를 H1 지점에서 B, C와 비교 | 공개: 두 가설 모두 채택. 서비스의 프로세스 CPU는 B보다 0.1.1이 설치하던 대로(여덟 코어 전부)일 때 38.5%, A76 코어에 고정했을 때 58.6% 낮았다. C와 비교하면 0.1.1이 설치하던 대로일 때 39.8% 높았고, A76 코어로 제한했을 때는 비슷했다([prereg/M5.md](prereg/M5.ko.md)) | [`prereg-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m5), [`freeze-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m5) ([`amend-A16`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A16) 포함) | [`v0.5-m5`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.5-m5) | [M5](docs/report/M5.ko.md) |
| M6 | C의 절감이 어디서 오는지를 H1 지점에서 측정: RGA 변환 + CPU 복사, libyuv를 쓴 B, CPU 고정을 푼 C, `rknn_run` 안의 CPU 시간 | 공개: 세 가설 모두 채택. RGA 변환 + CPU 복사는 B 대비 C의 절감 중 93.5%를 유지했다. 스레드에 모든 CPU를 허용한 Cp는 고정한 Cp보다 프로세스 CPU를 47.8% 더 썼다. libyuv를 쓴 B는 B보다 28.8% 덜 썼고, C는 그보다 38.4% 낮다([prereg/M6.md](prereg/M6.ko.md)) | [`prereg-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m6), [`freeze-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m6) ([`amend-A17`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A17) 포함) | [`v0.6-m6`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/v0.6-m6) | [M6](docs/report/M6.ko.md) |
| M7 | 보조 조건에서 M6의 네 칸, H1 지점에서 디코더 스레드, 커널 쪽과 `rknn_run` | 공개: 두 가설 모두 채택. RGA 변환 + CPU 복사는 5채널 × 30 fps에서 B 대비 C의 절감 중 96.2%를 유지했다. 8채널에서 C의 디코더 스레드는 Bd의 것보다 CPU를 1.74초 더 썼다. 카운터를 단 구성은 그 점검이 실패해서 돌리지 않았다([prereg/M7.md](prereg/M7.ko.md)) | [`prereg-m7`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m7), [`freeze-m7`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m7) ([`amend-A18`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A18) 포함) | | [M7](docs/report/M7.ko.md) |
| M8 | A55 코어 네 개에서 B와 C가 각각 유지하는 최대 채널 수, 도착을 엇갈리게 한 8·16·32채널에서 B와 C의 p99 지연 | 공개: 두 가설 모두 채택. A55 코어에서 C는 27채널, B는 17채널을 유지했다. 엇갈림을 켠 8채널에서 C의 p99 지연은 B보다 약 15% 낮았다. 보조 판정은 16채널에서 기각, 32채널에서 채택이다([prereg/M8.md](prereg/M8.ko.md)) | [`prereg-m8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m8), [`freeze-m8`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m8) ([`amend-A19`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A19) 포함) | | [M8](docs/report/M8.ko.md) |
| M9 | H1 지점과 2채널 × 30 fps에서 더 큰 모델(YOLOv8s)로 B와 C, 디코더 없이 주입한 프레임에서 B와 C의 준비 단계를 거친 COCO 라벨 대비 정확도 | 공개: 두 가설 모두 채택. YOLOv8s로 8채널에서 C는 B보다 프로세스 CPU를 50.8% 적게 썼다. C의 RGA 경로를 거친 YOLOv8n의 AP는 B보다 0.093포인트 낮았고(한계 0.5), YOLOv8s는 0.176포인트 낮았다(보조, 채택)([prereg/M9.md](prereg/M9.ko.md)) | [`prereg-m9`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/prereg-m9), [`freeze-m9`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/freeze-m9) ([`amend-A20`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A20) 포함), [`amend-A21`](https://github.com/eunkyo3/rk3588s-zero-copy/releases/tag/amend-A21) | | [M9](docs/report/M9.ko.md) |

- **순서:** M4를 M3보다 먼저 한다.
- **결과:** M1의 결과는 위의 [M1 결과](#m1-결과)에, 각 마일스톤의 결과는 그 보고서에 있다.
- **등록 시각:** 각 단계의 기준 시각은 그 Release의 `created_at`이며, [docs/notes/env.ko.md](docs/notes/env.ko.md#등록)의 등록 표에 있다.
- **이후 마일스톤의 계획:** M2는 [prereg/M2.md](prereg/M2.ko.md)에, M4는 [prereg/M4.md](prereg/M4.ko.md)에, M3는 [prereg/M3.md](prereg/M3.ko.md)에, M5는 [prereg/M5.md](prereg/M5.ko.md)에, M6는 [prereg/M6.md](prereg/M6.ko.md)에, M7은 [prereg/M7.md](prereg/M7.ko.md)에, M8은 [prereg/M8.md](prereg/M8.ko.md)에, M9는 [prereg/M9.md](prereg/M9.ko.md)에 있다.
- **M1 비교 실행 전:** M1-3 캘리브레이션([docs/notes/calibration.ko.md](docs/notes/calibration.ko.md))과 M1-4 동등성([docs/notes/equivalence.ko.md](docs/notes/equivalence.ko.md)).
- **M4 노트:** 탐색([docs/notes/m4_exploration.ko.md](docs/notes/m4_exploration.ko.md)), 그리고 정확도 도구와 점검([docs/notes/m4_accuracy.ko.md](docs/notes/m4_accuracy.ko.md)).
- **배경:** 디코딩된 프레임을 RKNN NPU에 넣는 기존 방법, 공개된 측정값, 이 프로젝트가 겪은 런타임 동작이 다른 곳에 문서화돼 있는지([docs/notes/background.ko.md](docs/notes/background.ko.md)).
- **마일스톤 이후:** 변형 C의 경로를 NanoPi R6C용 라이브러리, 프로그램, `.deb`로 만들었다. 설치 방법은 [docs/install.ko.md](docs/install.ko.md), 구성은 [lib/README.ko.md](lib/README.ko.md), 설계는 [docs/design/packaging.ko.md](docs/design/packaging.ko.md)에 있다. 보드에서 빌드하고 확인했다. M5가 그 서비스를 H1 지점에서 측정했다: [docs/report/M5.ko.md](docs/report/M5.ko.md).

## 빌드와 실행

보드에서 한다. MPP와 librga는 FriendlyElec 이미지에 들어 있다. librknnrt 2.3.2는 rknn-toolkit2에서 받는다: `scripts/setup_board.sh`가 아래의 나머지와 함께 설치한다([docs/notes/reproduce.md](docs/notes/reproduce.ko.md)).

```sh
sudo apt-get update && sudo apt-get install cmake libopencv-dev
tools/setup/build_ffmpeg_rockchip.sh   # build-essential, pkg-config, libdrm-dev 설치 후 ffmpeg-rockchip을 /opt/ffmpeg-rockchip에 설치
tools/setup/fetch_rknn_headers.sh      # RKNN C API 헤더를 /opt/rknpu2/include에 설치
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCODE_COMMIT=$(git rev-parse HEAD) # git 클론에서
cmake --build build -j4
```

다른 컴퓨터에서는 `tools/deploy_board.sh [user@host]`가 작업 트리를 보드에 복사하고 보드에서 빌드한다. 모든 결과 헤더에는 CMake에 `CODE_COMMIT`으로 넘긴 커밋이 들어간다(없으면 `unknown`). `deploy_board.sh`는 이 값을 넣고, 복사한 트리가 커밋과 다르면 `-dirty`를 붙인다.

그다음:
1. 모델을 `models/`에 내려받는다([models/README.ko.md](models/README.ko.md)).
2. PC에서 송출 서버를 시작한다([stream-server/README.ko.md](stream-server/README.ko.md)).
3. 변형 하나를 N채널로 root 권한으로 실행한다(NPU 부하를 debugfs에서 읽기 때문이다).

```sh
sudo build/bench_main --variant C --channels 8 --source 'rtsp://<pc>:8554/ch{n}'
```

`{n}`은 채널 번호로 바뀐다. 실행은 20초 예열한 뒤 120초 측정한다. `summary.csv`, `channels.csv`, `frames.csv`, `samples.csv`, `threads.csv`, `env.json`을 `results/check/<UTC 시각>_C_8ch/`에 쓴다. 옵션은 [src/app/bench_main.cpp](src/app/bench_main.cpp) 맨 위에 있다.

판정에 쓰는 실행은 PROTOCOL §9의 순서, 냉각 대기, 유효성 규칙도 따른다. `tools/calib_npu.sh`가 `P_cap` 캘리브레이션에, `tools/stream_session.py`가 RTSP 세션에 이를 적용한다([docs/notes/comparison.ko.md](docs/notes/comparison.ko.md)). 보고서의 파일은 [docs/report/M1.ko.md](docs/report/M1.ko.md#이-보고서-재현하기)의 명령으로 다시 만든다. 보드를 설정하고 H1 지점을 명령 하나로 다시 재려면 [docs/notes/reproduce.md](docs/notes/reproduce.ko.md)를 본다(M3).

테스트: 파이프라인 코어는 `build/test_core`, Python 도구는 `python3 tests/test_calib_summary.py`, `tests/test_check_prereg_order.py`, `tests/test_equivalence_check.py`, `tests/test_stream_session.py`, `tests/test_m1_report.py`, `tests/test_m1_plots.py`, `tests/test_m1_stages.py`, `tests/test_m1_phases.py`, `tests/test_demo_render.py`(동등성, 리포트, 단계, 위상, 데모 테스트는 numpy, 그림 테스트는 matplotlib 필요).

## 저장소 구조

| 경로 | 내용 |
|---|---|
| `prereg/` | 가설, 프로토콜, 수정 기록. M2의 사전 등록은 `M2.md`다. 영어판이 기준이고 `*.ko.md`는 번역이다. |
| `src/core/` | 공통 파이프라인: 입력, 큐, 슬롯, NPU 컨텍스트, 후처리, 지표, 결과 기록 |
| `src/preprocess/` | 변형별 부분: B(`cpu_copy`), C(`zero_copy_rga`), A(`cpu_sw`), 그리고 M1.1의 B-direct(`cpu_direct`) |
| `src/app/bench_main.cpp` | 벤치마크 실행 파일: 변형 하나를 채널 수 하나로 한 번 실행 |
| `tools/` | 클럭 고정, 캘리브레이션, 동등성, 제로카피 근거 도구, 진단 도구, 사전 등록 순서 검사, 보드 준비, 모델 변환, 배포, 환경 기록 |
| `stream-server/` | mediamtx 설정, 영상 준비, 주어진 채널 배정을 검사하는 송출 스크립트 |
| `models/` | 모델 다운로드와 변환. 파일은 Release에 있다. |
| `tests/` | 파이프라인 코어와 Python 도구의 테스트 |
| `docs/notes/` | 마일스톤별 기록: 환경, 스파이크, 전처리, 코어, 동등성, 캘리브레이션, 비교, 분석, M2 전의 탐색 |
| `docs/report/` | M1, M1.1, M2, M4 보고서와 그 표, 요약 파일, 단계별 시간, 도착 위상, 그림, 그리고 데모의 파일 |
| `results/` | 모든 실행의 원자료. 큰 텐서 덤프는 Release에 둔다. 파일마다 헤더에 코드, 모델, 수정 기록 번호가 있다(PROTOCOL §1). |

## 라이선스

이 저장소는 [Apache License 2.0](LICENSE)을 따른다.

- `src/core/yolov8_post.cpp`의 박스 디코딩은 rknn_model_zoo v2.3.2(Apache-2.0, Rockchip)를 따랐다.
- 모델 파일은 이 저장소에 없다. Ultralytics YOLOv8에서 파생됐으므로 AGPL-3.0으로 배포하며, 라이선스 전문은 해당 Release에 있다([models/README.ko.md](models/README.ko.md)).
- 벤치마크 영상도 이 저장소에 없다. 출처와 라이선스는 [docs/notes/preprocess.ko.md](docs/notes/preprocess.ko.md#벤치마크-영상)에 있다.
- **데모 속 영상:** `v0.1-m1`의 데모 영상과 그 정지 화면 `docs/report/demo/demo_m1.jpg`에는 이 영상들이 나온다. 이들은 Apache-2.0이 아니라 원본 영상 각자의 라이선스, Pexels License와 Pixabay Content License를 따른다.
  - 영상 제작자는 SHOX ART, Paul Bill, Sururi Ballıdağ(Pexels)와 Kanenori(Pixabay)다. 링크는 [docs/notes/demo.ko.md](docs/notes/demo.ko.md#영상과-라이선스)에 있다.
