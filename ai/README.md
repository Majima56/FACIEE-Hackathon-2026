# Live AI observations

The earlier UI implemented display hooks only. This pipeline now connects one
headless `rpicam-vid` feed to MediaPipe gesture and pose tasks and publishes real
results to the same cache used by the basic and modern dashboards.

It adapts the supplied `hand-scripts/teste/recognition_test.py` and the pose/fall
rule in `test cadere/a_cazut_bunica.py`. Those standalone scripts are unchanged.
The user reports they worked manually on the Pi; this combined worker has not
yet been run there. No inference/performance/accuracy result is claimed from the
local tests with fake runtime results.

## Run on the Pi

This is a manually run example for inspiration, not the final application. Update the demo code first. Stop the previous dashboard and any standalone
camera tests: only one process may own the CSI camera. Keep the existing managed
Python, MediaPipe, OpenCV and NumPy installation; do not reinstall/upgrade them.
No models are downloaded at startup. `requirements.txt` remains unchanged.

The confirmed Pi layout keeps code and models separate:

- Demo: `~/Hackathon/2026/scripts/demo/`
- Models: `~/Hackathon/2026/models/`

Keep the models in place; do not copy them into the demo. From the demo directory:

```fish
py-ml main.py --host 0.0.0.0 --port 5000 --serial-port /dev/ttyACM0 --vision
```

The default model directory is `~/Hackathon/2026/models/`, independent of the
demo directory and working directory. Files beneath it are
`hands/gesture_recognizer.task` and `pose/pose_landmarker_lite.task`.
`--models-dir /another/shared/models` overrides the shared directory;
`--gesture-model` and `--pose-model` override individual files. No directory
probing or model relocation is performed.

`--camera-rotation` is counterclockwise, accepting `0`, `90`, `180` or `270`.
Default is `0`, matching the gesture test; the supplied fall test rotates `90`
counterclockwise. Confirm the installed camera orientation and set it explicitly
if needed; no target orientation is claimed as verified. Both models receive the
same rotated frame. `--vision-fps` defaults to 3 maximum inference cycles/second;
actual cadence is lower by inference cost. Capture is fixed at 640×480, 10 FPS.
Benchmark the combined workload on the Pi before tuning; these defaults are not
measured target performance. No preview window or video endpoint is created.

Without `--vision`, AI remains disabled and the terminal/dashboard say so.
`--demo` and `--vision` cannot be combined. Missing models/runtime, camera startup
failure or a five-second camera stall stop the vision worker with visible
`Processing error`; check the terminal for details. The web
server and serial worker continue. Fix the issue and restart the backend to retry.
The camera process's stderr is suppressed; diagnose capture separately using the
already working standalone test if the combined worker reports a stream error.

## Scope

Run this demo manually and stop it with Ctrl+C. It is not to be installed as a
persistent systemd unit in its current state. The earlier demo-specific backend
unit, kiosk ordering drop-in, session-script replacement and readiness notification
were withdrawn from this checkout. No target service was installed by the agent.
The existing accepted kiosk infrastructure is separate and remains unchanged;
its final application endpoint and backend deployment will be chosen later.
The basic browser view still uses manual refresh.

## Behavior and limitations

- Hand labels/confidences use MediaPipe Gesture Recognizer VIDEO mode, at most
  two hands. Labels below 50% confidence or with category `None` show
  `Unclassified`; evaluated frames without hands show `None detected`.
- People count is the number of detected poses, capped at **four**. It is an
  estimate, can miss occluded people and saturates at the cap; it is not exact
  room occupancy. The source label identifies this limit. No third detector or
  identity/face recognition is loaded.
- Fall logic preserves the supplied heuristic: visible shoulder/hip landmarks,
  rapid normalized downward hip shift ≥0.10 over 0.5–0.9 seconds, torso angle ≥55°
  and horizontal dwell ≥1.5 seconds; an alert latches until ≥2 seconds upright
  (≤30°). Short-lived nearest-hip associations keep per-person histories when
  unambiguous. These are geometric associations, not identities: crossings,
  occlusion and camera movement can reset/misassociate history. Lost latched
  tracks are retained for at most two seconds, then become unknown.
- Missing/low-confidence poses, empty frames, insufficient temporal samples or
  an inference cadence too slow for the rule yield unknown fall status, not
  evidence of safety. Gaps over one second reset temporal candidates/dwell.
  A stationary horizontal posture alone does not trigger a fall. The rule is
  experimental, camera dependent, and must be validated for intended users.
- Camera reads continuously replace one latest JPEG. Parsing is bounded to 2 MiB
  per JPEG plus one read chunk; there is no growing inference queue. Frames
  older than two seconds are skipped before inference. Cache freshness uses
  camera-pipe receipt time so inference latency cannot make old results fresh;
  results older than five seconds display stale. Pipe receipt is not a hardware
  exposure timestamp and cannot establish camera-driver latency.
- Models load once; both consume one decoded RGB frame. All acquisition/inference
  runs outside HTTP requests. SIGTERM/Ctrl+C stop both serial and vision workers
  and terminate/reap the camera process. Errors do not operate relays or send
  alerts, and this prototype is not a certified fall-monitoring system.

## Modules and checks

`camera.py`: headless process, bounded JPEG parser and latest-frame handoff.
`inference.py`: optional imports/model lifecycle and shared-frame model calls.
`falls.py`: pure temporal rule and bounded associations, without CSV logging.
`worker.py`: background lifecycle, pacing, publication and visible errors.
No raw frames, landmarks, per-person identities or fall histories are persisted.

`py-ml -m unittest discover -s tests -v` runs the software checks. Tests cover a
real child pipe with fake JPEGs, mocked model outputs through the actual adapter,
temporal rules, stale-frame handling and publication to both HTTP views. They do
not run real MediaPipe models, real CSI capture or target benchmarks. Further Pi
checks: confirm model paths and orientation, observe all three fields, test camera
loss/restart, then assess sampling cadence, accuracy, CPU/RAM and kiosk usability
with sensors active. Real gesture/fall test success alone does not verify this
combined implementation.

Upstream API references: [Gesture Recognizer](https://ai.google.dev/edge/mediapipe/solutions/vision/gesture_recognizer/python),
[Pose Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker/python),
[Raspberry Pi camera tools](https://www.raspberrypi.com/documentation/accessories/camera-software.html).

## Caretaker live view — 2026-12-11

With a management configuration, `--vision` also enables the caretaker page
`/manage/vision`: the latest analysed image with switchable markers for hands,
people (pose skeleton) and possible falls. `ai/feed.py` keeps at most three frames
in memory and only while that page is open; nothing is stored. Image rate equals
`--vision-fps`. Markers are drawn in the browser from normalised landmarks, so
they match the shown image; with `--camera-rotation` the rotated image is
re-encoded once per frame only while someone watches. See docs/Security.md.

## Care features — 2026-12-11

- `behaviour.py`: per-frame posture (standing, sitting, upright, lying, unknown),
  motion in torso lengths per second (matched to the previous frame's person), wrist
  heights for the arm-drift test, and face asymmetry (mouth corners and eye line,
  frontal faces only). No camera or model imports.
- `motion.py`: `RhythmSampler` decodes every camera frame at quarter-size greyscale
  (`IMREAD_REDUCED_GRAYSCALE_4`) inside the largest person's box, only while the
  seizure rule is enabled; `MotionRhythm` finds the dominant rhythm over 10 s. The
  energy signal peaks twice per movement cycle, so at 10 fps it sees jerks of about
  0.8–2.5 Hz (faster ones alias into the band).
- Optional face model: `--face-model`, default
  `<models-dir>/face/face_landmarker.task`; skipped if the file is missing. It runs
  about once a second and only while the stroke rule is on. On the Pi the model is in
  `~/Hackathon/Hearth-Berry/models/face/`, so pass `--models-dir
  ~/Hackathon/Hearth-Berry/models` (the default is still `~/Hackathon/2026/models`).
- The rules live in `policies/care.py`; thresholds are uncalibrated. Not measured
  on the Pi: CPU with the face model and rhythm sampler enabled.
