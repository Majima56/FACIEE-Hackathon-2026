# AI libraries and models

Hackathon 2026 | Developer reference | 9 December 2026

## 1. Environment and scope

This reference covers the AI stack prepared for the contest image, rather than every publicly available AI framework. The contest specifies a Raspberry Pi 4 with 4 GB RAM, 32 GB SD card, Camera Module 2 and a touchscreen; an Arduino MEGA with Wi-Fi and PIR, MQ-2, DHT11, RFID and relay hardware. The objective is an accessible smart home with protection against tampering and data theft. Both local and remote interaction use a web application with separate presentation layers (H5): a basic Dillo-compatible local view and a modern remote view. See Kiosk.md; do not assume local browser video, JavaScript or WebSocket support.

**Build baseline:** DietPi/Debian 13 ARM64; unified uv-managed CPython 3.12.16; no additional virtual environment is required for the prepared ML stack. The system Python is separate (3.13.5 in the build record). The prepared model tree was reported as 255 MiB. The image was subsequently booted on a Pi 4, but the Python environments were not yet tested on that board in the retrieved record.

**2026-12-10 user clarification:** `py-ml` is the interactive alias for this
managed interpreter, resolved from `~/.local/bin/python3.12` to
`/home/dietpi/.local/share/uv/python/cpython-3.12.16-linux-aarch64-gnu/bin/python3.12`.
The user reports that package installation into this prepared interpreter
requires `--break-system-packages`. Target it explicitly with `--python`; this
does not authorize changing OS Python or upgrading the AI stack. Preserve the
live installed versions as constraints and preview changes first, as documented
in [Interfata/README.md](../Interfata/README.md). These are user-reported details,
not an independently executed dependency audit.

Run the following on the Pi (commands assume the `dietpi` account and the recorded project directory):

```sh
cd ~/Hackathon/2026
~/.local/bin/python3.12 --version
~/.local/bin/python3.12 -m pip list
find models -type f | sort
find . -name model-checksums.sha256
```

If pip is unavailable in the managed interpreter, use `uv pip list --python ~/.local/bin/python3.12`. Inspect `ml-environment/requirements-final-3.12.txt` and the model checksum manifest (locate it with the command above). Run `sha256sum -c model-checksums.sha256` from the directory against which its paths were generated. Do not upgrade or reinstall packages indiscriminately before the contest. Build-record package versions below are not claims about the newest upstream release.

### Library inventory (reported in the final build)

| Distribution | Version | Python import | Main role |
|---|---|---|---|
| numpy | 1.26.4 | numpy | Arrays and tensors |
| scipy | 1.17.1 | scipy | Signal processing |
| opencv-contrib-python | 4.11.0.86 | cv2 | Vision, DNN, image processing |
| mediapipe | 0.10.18 | mediapipe | Gesture and body landmarks |
| ai-edge-litert | 2.4.1 | ai_edge_litert | TFLite inference |
| onnxruntime | 1.32.0 | onnxruntime | ONNX inference |
| onnx | 1.22 | onnx | Model checking/conversion |
| torch | 2.15.0+cpu | torch | Neural nets, training/inference |
| torchvision | 0.29.2+cpu | torchvision | Vision networks/transforms |
| ultralytics | 8.4.230 | ultralytics | YOLO inference/export |
| jax | 0.7.1 | jax | Differentiation/JIT |
| scikit-learn | 1.9.1 | sklearn | Classical ML |
| scikit-image | 0.26.0 | skimage | Image analysis |

A previous pip metadata warning involved `opencv-python`; check the actual `cv2` import and avoid installing a second OpenCV wheel into the same environment. This is the recovered main-library inventory, not all 83 packages.

## 2. Model inventory and selection

**Confirmed downloaded/exported during image preparation:** the following YOLO11 nano assets were explicitly recorded. The full model manifest was not available when writing this document; additional model names below are candidates, not verified bundled assets. Confirm final file presence locally. Paths of exports outside the recorded detection directory are intentionally not assumed.

| Asset | Format | Purpose |
|---|---|---|
| models/detection/yolo11n.pt | PyTorch | Object detection baseline |
| yolo11n-320.onnx | ONNX | Fixed 320-pixel detection export |
| yolo11n-640.onnx | ONNX | Fixed 640-pixel detection export |
| yolo11n-320_ncnn_model/ | NCNN | Embedded detection, 320 |
| yolo11n-640_ncnn_model/ | NCNN | Embedded detection, 640 |
| yolo11n-seg.pt | PyTorch | Instance segmentation |
| YOLO11n-seg ONNX exports and NCNN directories | ONNX / NCNN | Segmentation; exact names unconfirmed |

NCNN directories contain `model.ncnn.param`, `model.ncnn.bin` and `metadata.yaml`; keep the files together. The 320/640 detection ONNX exports were reported as 10.09/10.21 MiB respectively. Model size on disk does not equal peak RAM consumption.

### Suggested model families to locate in the manifest or obtain separately

| Model / family | Outputs | Contest application |
|---|---|---|
| MediaPipe Gesture Recognizer | Gesture class, hand landmarks | Touch-free commands |
| MediaPipe Hand Landmarker | 21 landmarks per hand | Personalized gestures |
| MediaPipe Pose Landmarker Lite (BlazePose) | 33 body landmarks | Posture and possible fall alerts |
| MediaPipe Face Landmarker | Facial landmarks / optional blendshapes | Head/face-based interaction |
| OpenCV Zoo YuNet / SFace | Face boxes / embeddings | Optional consent-based face matching |
| OpenCV Zoo MP-PersonDet / MP-Pose | Person detection / pose | Alternative to MediaPipe Tasks |
| MoveNet Lightning | 17 body keypoints | Lightweight alternative for pose |
| SSD MobileNet / EfficientDet-Lite0 | Boxes, classes, scores | Alternative object detection |
| MobileNetV3 | Image class probabilities | Simple image classification |
| YOLO11n-pose / YOLO11n-cls | Keypoints / class probabilities | Alternative YOLO tasks |

Start with 320-pixel YOLO NCNN detection or a single MediaPipe task, not all models concurrently. Test 640-pixel detection only if the smaller input misses relevant objects. Use segmentation only when object boundaries matter. COCO-pretrained detection recognizes its trained classes, not arbitrary objects, fall events or user intent. Custom labels require appropriate data and training.

Sources: [YOLO11 models](https://docs.ultralytics.com/models/yolo11), [NCNN deployment](https://docs.ultralytics.com/guides/raspberry-pi), [MediaPipe model catalog](https://developers.google.com/edge/mediapipe/solutions), [OpenCV Zoo](https://github.com/opencv/opencv_zoo), [MoveNet](https://www.tensorflow.org/hub/tutorials/movenet).

## 3. Camera input and OpenCV

OpenCV is the common image-processing layer; it handles decoding, resizing, color conversion, masks, contours, drawing and several neural inference APIs. It does not need a model for basic color or shape recognition.

Examples below assume `image.jpg` is a local test image and Python code is run with `~/.local/bin/python3.12`. Paths such as `model.task` and `model.tflite` are placeholders to replace with real files. Use `cv2.imwrite` or return JPEG bytes through the web UI instead of relying on a desktop window.

```python
import cv2
frame = cv2.imread("image.jpg")  # BGR, H x W x 3
if frame is None:
    raise FileNotFoundError("image.jpg")
hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
mask = cv2.inRange(hsv, (35, 60, 60), (85, 255, 255))
contours, _ = cv2.findContours(
    mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
for c in contours:
    if cv2.contourArea(c) > 500:
        print(cv2.boundingRect(c))  # x, y, width, height
```

The HSV bounds are illustrative for green; tune to lighting. A contour method is suitable for colored markers and camera obstruction checks. It is not a robust general object detector.

### Camera Module 2: Picamera2 (supporting library; installation unconfirmed)

On an OS with the supported Raspberry Pi libcamera stack, use `rpicam-hello --list-cameras` to verify detection. The CSI camera is not necessarily a normal `/dev/video0` webcam. If necessary and supported by your OS repositories, install `python3-picamera2` with apt. Test imports with the interpreter actually used to run capture; apt bindings may not load in uv CPython 3.12 if compiled for system Python 3.13. If so, keep capture in a small system-Python process and pass frames over local IPC; do not copy ABI-specific extension files between interpreters.

```python
from picamera2 import Picamera2
import time
with Picamera2() as cam:
    config = cam.create_video_configuration(
        main={"size": (640, 480), "format": "RGB888"})
    cam.configure(config)
    cam.start()
    time.sleep(1)
    frame = cam.capture_array()  # RGB888 gives BGR bytes
```

Convert BGR to RGB for MediaPipe or model inputs that require RGB. Start the camera once, acquire frames in a loop, and share the newest frame with inference workers. For browser video (remote modern frontend only, if selected), use an explicit capture/streaming pipeline rather than competing for the camera device. Dillo does not support live video; a local still-image view would require separate design and testing.

Sources: [OpenCV docs](https://docs.opencv.org/4.x/), [Picamera2 repository](https://github.com/raspberrypi/picamera2), [Raspberry Pi camera documentation](https://www.raspberrypi.com/documentation/computers/camera_software.html).

## 4. Ultralytics YOLO and NCNN

Ultralytics provides a high-level Python interface for training, predicting and exporting YOLO. It handles image preprocessing and most output decoding (including non-maximum suppression), so it is the simplest way to compare the prepared PyTorch, ONNX and NCNN versions.

### Detection: YOLO11n

```python
from ultralytics import YOLO
from pathlib import Path
root = Path.home() / "Hackathon/2026/models"
weights = next(root.rglob("yolo11n-320_ncnn_model"))
model = YOLO(str(weights), task="detect")
r = model.predict("image.jpg", imgsz=320,
                  device="cpu", conf=0.5, verbose=False)[0]
for box in r.boxes:
    print(r.names[int(box.cls.item())],
          float(box.conf.item()), box.xyxy.tolist())
```

`xyxy` gives box corners in source-image pixel coordinates. To use the recorded ONNX or PT version, replace `weights` with the matching local file. Use `imgsz=640` for the fixed 640 export. For streaming, pass the BGR NumPy frame directly to `predict` and reuse `model`. A possible occupancy signal is the presence of a person in a defined zone over several frames.

### Instance segmentation: YOLO11n-seg

```python
weights = next(root.rglob("yolo11n-seg.pt"))
seg = YOLO(str(weights), task="segment")
r = seg.predict("image.jpg", imgsz=320,
                device="cpu", verbose=False)[0]
if r.masks is not None:
    for polygon in r.masks.xy:
        print(polygon.shape)  # pixel-coordinate contour
```

The segmentation model returns object instances and masks. To test an NCNN or ONNX segmentation export, select the actual file/directory and its matching size. It is generally more work than a detector; use it for boundaries, not simple presence.

### Export / custom models (prefer a development workstation)

```python
model = YOLO(str(root / "detection/yolo11n.pt"))
model.export(format="onnx", imgsz=320, dynamic=False)
model.export(format="ncnn", imgsz=320)
```

Exports may install missing dependencies or overwrite same-named exports; work in a separate directory and record checksums. For `yolo11n-pose.pt`, use `task="pose"` and inspect `r.keypoints.xy` and `r.keypoints.conf`; for `yolo11n-cls.pt`, use `task="classify"` and `r.probs.top1` / `r.probs.top1conf`. Neither checkpoint is confirmed in the bundle. Ultralytics software/models have AGPL-3.0/enterprise licensing; check obligations for your repository and deployment. NCNN is a runtime format/backend, not an additional trained model; a standalone `ncnn` import is not confirmed.

Sources: [YOLO11](https://docs.ultralytics.com/models/yolo11), [export](https://docs.ultralytics.com/modes/export), [NCNN](https://docs.ultralytics.com/integrations/ncnn), [segmentation](https://docs.ultralytics.com/tasks/segment).

## 5. MediaPipe Tasks

MediaPipe packages common vision pipelines with model preprocessing, tracking and output decoding. It uses `.task` bundles for the Tasks API. The installed 0.10.18 build predates current upstream setup guidance, which explicitly lists Pi 5 or newer for its current Pi wheel support. Do not replace the prepared wheel blindly; verify it on the Pi 4 first. Models must be compatible with the installed task implementation.

### Gesture Recognizer: hand commands

```python
import mediapipe as mp
from mediapipe.tasks.python import vision
options = vision.GestureRecognizerOptions(
    base_options=mp.tasks.BaseOptions(
        model_asset_path="gesture_recognizer.task"))
image = mp.Image.create_from_file("image.jpg")
with vision.GestureRecognizer.create_from_options(options) as g:
    result = g.recognize(image)
    for hand in result.gestures:
        if hand:
            print(hand[0].category_name, hand[0].score)
```

Download the compatible model from the official task page if missing. The standard gesture classifier includes labels such as `Open_Palm`, `Closed_Fist`, `Thumb_Up`, `Thumb_Down`, `Pointing_Up`, `Victory` and `ILoveYou`. It does not understand arbitrary sign language. Map only explicit, user-configurable gestures to actions after confidence and dwell checks. Use a cancel action and a manual UI alternative.

### Hand, pose and face landmarks

Each row below replaces the gesture-specific class/options and invocation with the corresponding task. The image and `BaseOptions` construction remain the same; change the model path to the compatible downloaded bundle.

| Task / model filename | Options / task class | Call / result field |
|---|---|---|
| hand_landmarker.task | HandLandmarkerOptions / HandLandmarker | detect / hand_landmarks |
| pose_landmarker_lite.task | PoseLandmarkerOptions / PoseLandmarker | detect / pose_landmarks |
| face_landmarker.task | FaceLandmarkerOptions / FaceLandmarker | detect / face_landmarks |

```python
opts = vision.PoseLandmarkerOptions(
    base_options=mp.tasks.BaseOptions(
        model_asset_path="pose_landmarker_lite.task"))
with vision.PoseLandmarker.create_from_options(opts) as p:
    result = p.detect(image)
    if result.pose_landmarks:
        shoulder = result.pose_landmarks[0][11]
        print(shoulder.x, shoulder.y, shoulder.visibility)
```

Hand landmarks enable custom finger geometry; pose provides normalized body landmarks and visibility for posture estimates; face landmarks enable head movement or blink-related interaction, not identity verification. For a live stream, select `RunningMode.VIDEO`, pass an RGB `mp.Image` and monotonically increasing millisecond timestamps to `detect_for_video` or `recognize_for_video`. Reuse the task. For fall alerting, combine posture, movement history, inactivity and confirmation; a single frame is not sufficient.

Sources: [Python setup](https://developers.google.com/edge/mediapipe/solutions/setup_python), [gesture](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer), [hand](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker), [pose](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker), [face](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker).

## 6. ONNX, ONNX Runtime and LiteRT

ONNX is a neural network exchange format and Python tooling for inspecting/validating models. ONNX Runtime executes those graphs. LiteRT executes `.tflite` files. The formats are not interchangeable without conversion. For raw runtime inference, preprocessing and output decoding must match the specific model.

### ONNX: inspect and validate a graph

```python
import onnx
from pathlib import Path
path = next(Path.home().joinpath("Hackathon/2026/models")
            .rglob("yolo11n-320.onnx"))
model = onnx.load(str(path))
onnx.checker.check_model(model)
print([x.name for x in model.graph.input])
print([x.name for x in model.graph.output])
```

Validation checks structure, not accuracy or safety. Export trained models on a workstation; confirm opset compatibility with the deployed runtime.

### ONNX Runtime: raw CPU inference

```python
import onnxruntime as ort
import numpy as np
opt = ort.SessionOptions()
opt.intra_op_num_threads = 2
s = ort.InferenceSession(str(path), sess_options=opt,
                         providers=["CPUExecutionProvider"])
i = s.get_inputs()[0]
print(i.name, i.shape, i.type)
# Smoke test of the fixed 320 export; not real detection.
x = np.zeros((1, 3, 320, 320), dtype=np.float32)
y = s.run(None, {i.name: x})
print([a.shape for a in y])
```

For YOLO, use RGB, letterbox to the fixed input size, scale pixel values to [0,1], transpose HWC to CHW and add the batch dimension. Decode the exported tensor, apply confidence filtering/NMS if required by the export, and undo letterboxing for source coordinates. Prefer the Ultralytics wrapper until raw postprocessing is necessary. For other ONNX models, inspect their own input contract.

### LiteRT: TensorFlow Lite-compatible inference

```python
from ai_edge_litert.interpreter import Interpreter
import numpy as np
it = Interpreter(model_path="model.tflite", num_threads=2)
it.allocate_tensors()
i = it.get_input_details()[0]
print(i["shape"], i["dtype"], i["quantization"])
# Single-input smoke test only, using the required shape.
x = np.zeros(i["shape"], dtype=i["dtype"])
it.set_tensor(i["index"], x)
it.invoke()
for o in it.get_output_details():
    print(o["name"], it.get_tensor(o["index"]).shape)
```

This uses the backward-compatible Interpreter API for inspection. Current LiteRT recommends `CompiledModel` for new deployments; validate its CPU backend and model signatures on this Pi first. For real data, follow the exact model's normalization, channel order, layout and quantization (integer input = round(real/scale + zero_point), clipped to dtype range). Dequantize outputs as needed. Candidate `.tflite` networks include MoveNet Lightning (pose keypoints), MobileNet (class scores) and EfficientDet-Lite/SSD MobileNet (boxes and scores); their file presence is unverified. A `.task` archive is not directly a `.tflite` model.

Sources: [ONNX](https://onnx.ai/get-started.html), [ONNX Runtime](https://onnxruntime.ai/docs/get-started/with-python.html), [LiteRT](https://developers.google.com/edge/litert/overview), [CompiledModel API](https://developers.google.com/edge/litert/next/python).

## 7. PyTorch, TorchVision and JAX

### PyTorch: neural network development

PyTorch provides tensors, automatic differentiation, model layers, training and CPU inference. Use it for experimentation, fine-tuning and export; prefer lighter deployed runtimes on the Pi where appropriate.

```python
import torch
from torch import nn
torch.set_num_threads(2)
net = nn.Sequential(nn.Linear(3, 8), nn.ReLU(), nn.Linear(8, 2))
net.eval()
with torch.inference_mode():
    print(net(torch.tensor([[22.0, 55.0, 0.0]])))
```

The network is randomly initialized and outputs meaningless scores until trained. For training, use `net.train()`, a loss, `optimizer.zero_grad()`, `loss.backward()` and `optimizer.step()`. Save weights from trusted training runs. Never load an untrusted `.pt` checkpoint: pickle-backed formats can execute code. Use weights-only loading when compatible and isolate necessary conversion of trusted legacy models.

### TorchVision: pretrained image classification

TorchVision supplies architectures, weights, dataset helpers and transforms. MobileNetV3 Small is a candidate lightweight classifier; the package does not automatically include pretrained weights. The first call below may download them; prepare and verify them before going offline.

```python
from PIL import Image
from torchvision.models import mobilenet_v3_small
from torchvision.models import MobileNet_V3_Small_Weights
w = MobileNet_V3_Small_Weights.DEFAULT
net = mobilenet_v3_small(weights=w).eval()
x = w.transforms()(Image.open("image.jpg").convert("RGB"))
with torch.inference_mode():
    scores = net(x.unsqueeze(0)).softmax(dim=1)[0]
    k = int(scores.argmax())
    print(w.meta["categories"][k], float(scores[k]))
```

This classifies the whole frame using ImageNet labels; it does not locate objects. Use a detector/crop if needed. Train custom classes on a workstation and export the final network to ONNX for deployment.

### JAX: numerical ML research

```python
import jax
import jax.numpy as jnp
@jax.jit
def loss(w, x, y):
    return jnp.mean((x @ w - y) ** 2)
x = jnp.array([[1., 2.], [2., 1.]])
y = jnp.array([3., 4.])
w = jnp.zeros(2)
print(jax.grad(loss)(w, x, y))
```

JAX can accelerate array calculations with compilation and differentiates functions. First-call compilation may be expensive, and varying input shapes may trigger new compilations. Use it for mathematical experiments; it is unnecessary for ordinary sensor rules or already-exported vision models. The installed package alone does not provide pretrained models.

Sources: [PyTorch inference](https://docs.pytorch.org/docs/stable/generated/torch.autograd.grad_mode.inference_mode.html), [TorchVision models](https://docs.pytorch.org/vision/stable/models.html), [JAX quickstart](https://docs.jax.dev/en/latest/quickstart.html).

## 8. NumPy, SciPy, scikit-image and scikit-learn

These libraries are useful for inexpensive local intelligence, even without deep neural networks. For the smart home, simple filters and deterministic logic may outperform a complicated model in reliability and interpretability.

### NumPy: array operations and features

```python
import numpy as np
samples = np.array([21.8, 22.0, 22.1, 22.0, 22.2])
print(samples.mean(), samples.std(), np.diff(samples))
```

Use vectorized operations on sensor windows, images and model tensors. Prefer float32 for model data when appropriate; inspect expected dtype and avoid unnecessary frame copies.

### SciPy: signal processing

```python
from scipy.ndimage import median_filter
filtered = median_filter(samples, size=3, mode="nearest")
print(filtered)
```

Median filtering can suppress isolated outliers in a recorded temperature sequence. For real-time use, compute a median over a trailing window rather than a centered filter that assumes future samples. Never filter away an emergency alarm or delay the immediate safety path. SciPy also provides interpolation, statistics and FFTs.

### scikit-image: segmentation and region measurements

```python
from skimage.color import rgb2gray
from skimage.filters import threshold_otsu
from skimage.measure import label, regionprops
from skimage.io import imread
im = imread("image.jpg")[:, :, :3]
gray = rgb2gray(im)
regions = regionprops(label(gray > threshold_otsu(gray)))
print([(r.area, r.bbox) for r in regions if r.area > 100])
```

This finds bright connected regions and reports their area and bounding box; it does not identify semantic objects. Suitable for marker geometry, calibration and offline image analysis.

### scikit-learn: classical machine learning

```python
from sklearn.ensemble import IsolationForest
# Illustrative data only: temperature, humidity, gas ADC.
normal = [[22, 50, 180], [22.1, 51, 185], [21.9, 49, 175],
          [22.2, 50, 181], [22, 52, 179], [21.8, 50, 183]]
m = IsolationForest(random_state=0).fit(normal)
print(m.predict([[22, 50, 180], [35, 80, 600]]))
```

IsolationForest outputs `1` for inlier and `-1` for outlier; fit on a meaningful baseline before using this for sensor anomalies. RandomForestClassifier, logistic regression and SVMs can classify hand-landmark feature vectors or activity windows if labeled data are available. Split validation by person/session, not adjacent frames, to avoid leakage. Persist only trusted artifacts; joblib/pickle loads can execute code. Do not use a trained anomaly score as the sole gas/fire alarm.

Sources: [NumPy](https://numpy.org/doc/stable/user/quickstart.html), [SciPy](https://docs.scipy.org/doc/scipy/reference/ndimage.html), [scikit-image](https://scikit-image.org/docs/stable/api/skimage.measure.html), [IsolationForest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html).

## 9. Additional models and features (not confirmed installed)

### OpenCV Zoo: YuNet and SFace

Download the ONNX artifacts and model-specific license from the official Zoo model folders. YuNet returns face bounding boxes and facial points; SFace generates embeddings for face similarity. With `cv2` already installed, a minimal YuNet example is:

```python
import cv2
im = cv2.imread("image.jpg")
h, w = im.shape[:2]
d = cv2.FaceDetectorYN.create("yunet.onnx", "", (w, h))
_, faces = d.detect(im)
print(faces)
```

For consent-based face matching, create `cv2.FaceRecognizerSF.create("sface.onnx", "")`, use `alignCrop(im, face)` and `feature(aligned)` for each face; `match` compares embeddings. Replace the illustrative filenames with real model paths. Calibrate thresholds using local conditions. Never grant access based on a face match alone; a photo or replay can spoof an ordinary camera. Prefer explicit user authentication and minimize biometric retention. The Zoo also has MP-PersonDet and MP-Pose ONNX examples: use their supplied demo wrappers because they include model-specific anchors, preprocessing and decoding.

### Speech accessibility (requires additional audio hardware or a client microphone)

| Library / model | Brief usage | Status |
|---|---|---|
| Vosk / small English model | Load local model with `Model(path)` and `KaldiRecognizer(model, 16000)`; feed mono 16-bit PCM via `AcceptWaveform` and read `Result()` | Optional; verify language availability |
| whisper.cpp / multilingual Whisper tiny | Build native CLI with CMake; download `tiny` model; transcribe a 16 kHz mono WAV with `whisper-cli -m models/ggml-tiny.bin -f input.wav -l ro` | Optional; benchmark latency |
| Piper / Romanian or English voice | Install `piper-tts` separately if needed; download ONNX voice and config; synthesize with `python -m piper_tts -m VOICE -f alert.wav -- 'Alert'` | Optional; verify voice/license |

Do not assume audio input/output hardware is included; it is not in the supplied hardware list. Browser microphone permissions and a secure context are needed for remote audio capture. Provide manual alternatives and never act on an unconfirmed high-impact spoken command. Speech models can mishear and should not be used as authentication.

Sources: [OpenCV Zoo](https://github.com/opencv/opencv_zoo), [Vosk models](https://alphacephei.com/vosk/models), [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [Piper CLI](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md).

## 10. Integration, performance and verification

### Practical shortlist

| Feature | Starting approach |
|---|---|
| Touch-free controls | MediaPipe Gesture Recognizer, or custom landmark classifier |
| Room occupancy | PIR first; YOLO11n 320 NCNN for contextual verification |
| Possible fall / inactivity | Pose Landmarker Lite and temporal logic; request confirmation |
| Object finding | YOLO11n; segmentation only when geometry matters |
| Sensor monitoring | NumPy/SciPy filters, deterministic limits, optional IsolationForest |
| Tamper evidence | Camera health/obstruction checks and sensor consistency; independent authentication |

Separate acquisition, inference, decision logic and actuator execution. Inference publishes timestamped events (label, score, model ID, source, validity), not raw relay commands. The controller checks authorization, allowed actions, age of data, dwell time, cooldown and confirmation. Retain the touchscreen/manual fallback. Keep MQ-2 alarm logic independent of AI; the contest hardware is not a certified life-safety system. Do not treat posture estimates as diagnosis or a guaranteed fall detector.

### Resource budget and test procedure

Start with one loaded model and 320-pixel inference, two CPU inference threads where configurable, and a latest-frame buffer rather than unbounded queues. Benchmark a representative set of frames after warm-up; report median and p95 latency, processed FPS, process RSS/peak RSS, CPU temperature, and end-to-end delay. Compare accuracy in low light, different distances, occlusions, seated users and different mobility patterns. Measure with the web UI and sensor services active. Leave memory headroom for the OS and browser; no swap reliance. A 4 GB board is the deployment target, not a workstation.

```sh
/usr/bin/time -v ~/.local/bin/python3.12 your_test.py
free -h
cat /sys/class/thermal/thermal_zone0/temp
```

`your_test.py` is your benchmark script. Temperature is generally reported in millidegrees Celsius on the Pi. Record failures as well as successes; none of the examples in this document has been executed on the final hardware by the author.

### Security and reproducibility

Use local inference and avoid storing or uploading raw video by default. Keep model assets read-only to the service account, verify hashes against a trusted manifest, record package versions and model provenance/licenses, and avoid arbitrary model uploads or runtime downloads. Run inference as a non-root service with only needed device/file access; separate web authentication, AI predictions and actuator permissions. Use authenticated encrypted connections (VPN and/or HTTPS as appropriate), rate limits, audit records without unnecessary personal data, and fail-safe behavior on missing/stale sensor data. Test disconnects, camera blocking and replayed commands. Model confidence is not authorization.

### Evidence and limitations

Project basis: `Contest-hardware.txt`, `Contest-objective.txt`, `UI-implementation-choices.txt`; prior December 8–9 image-build and boot records. External references above are upstream documentation consulted for API usage and candidate models. The full on-device model inventory and all 83 package entries were not accessible; use the local manifest and file listing to extend this reference. Some upstream documentation describes releases newer than the pinned environment. No live access to the Pi or measured performance was available. Treat all code as short integration examples, not tested production services.

## Demo/model location clarification — 2026-12-10

The user confirmed that the illustrative page is at
`~/Hackathon/2026/scripts/demo/` while shared model assets stay at
`~/Hackathon/2026/models/`. Do not copy model files into the demo to satisfy path
assumptions. The demo CLI now uses that shared directory by default and supports
`--models-dir` or explicit per-model paths. It is manually run for inspiration,
not a persistent systemd application in its current state. This changes neither
the prepared interpreter nor the installed AI package versions.
