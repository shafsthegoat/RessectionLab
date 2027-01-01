# Hands in Sandbox

The external tracker is the only process that opens cameras. The desktop owns
the private sockets, interprets desk positions and forwards goals to the
resident physics world. All measurements here are for a research simulator.

## Install and run

Use macOS with Python 3.12 in the primary checkout. Keep the tracker separate
from the sidecar. Its only OpenCV wheel is the contrib build.

```sh
python3.12 -m venv tracker/.venv
tracker/.venv/bin/pip install -e 'tracker[test]'
tracker/.venv/bin/python -m resectionlab_tracker --list-cameras
tracker/.venv/bin/python -m pytest tracker/tests -q
pnpm --dir desktop install --frozen-lockfile
pnpm --dir desktop build
```

Use a private output folder outside the checkout. On the owner's Mac, first
verify the optional [drive](../docs/local-storage-ledger.md) and use its
`qc/hands-in-sandbox-20261230/phase1` folder. Set `OUT` to that folder and
`PACKAGE` to an absolute path to an intact Sandbox start or prepared exposure.
Download the [MediaPipe Hand Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker)
once, or use the local copy. The Apple Vision fallback uses `--backend vision`
and needs the Swift compiler instead of a model file.

```sh
curl -fL https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task -o "$OUT/hand_landmarker.task"
shasum -a 256 "$OUT/hand_landmarker.task"
```

The tested file has SHA-256 `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1`.
Start from the checkout, with an unused socket path. The tracker connects
when the app is ready and waits for explicit camera selection.

```sh
SOCKETS="/tmp/rl-hands-$$"
tracker/.venv/bin/rl-tracker --sockets "$SOCKETS" --output "$OUT" --model "$OUT/hand_landmarker.task" &
TRACKER=$!
pnpm --dir desktop start --case "$PACKAGE" --hands --hand-sources "$SOCKETS"
kill "$TRACKER"
```

New live tracker takes request [steering revision 2](../docs/episode-stream-contract.md#two-local-hand-sources)
at 60 mm/s. Each fresh pen capture sends at most one new target.
Use `--steering-revision 1` on the tracker and `--steering-1` with the
desktop meter for the original 15 mm/s steering. Alternatively set
`RESECTIONLAB_REFERENCE_PATHS=native-steering-1` on both processes.
Undeclared older takes retain their original steering.

New Hands scenes use the [Rehearse profile](../docs/desktop-workflow.md#sandbox-profiles)
and its [direct blade solver](../docs/rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md).
It can change how a loaded edge settles and how much tissue it removes.
The scene records `edgeBalanceRevision` on sharp instruments. Set
`RESECTIONLAB_NATIVE_EDGE_BALANCE=1` on the desktop for the original solver.
Native replay reads the saved scene. For tracker input replay, start with
the same solver used for the recording.

For one camera, including wireless iPhone Continuity Camera, the tracker
requests 1920 × 1080 at 60 fps. If 60 fps is unavailable, the tracker
tries 30 fps at the same resolution. The same preference
applies to an explicit `--width` and `--height`. If neither rate is available,
camera selection reports the unsupported format. Specify `--fps` to require
an exact rate. Stereo defaults to 1280 × 720 at 30 fps on both cameras.

The [capture code](resectionlab_tracker/capture.py) waits for the session to start,
then applies the selected format and logs the configured rate (in `tracker.log` for the first-test launcher). Hands shows
the rate of processed frames, which can be lower. [Format tests](tests/test_capture.py)
exercise the choice without a camera. AVFoundation prefers MJPEG for
equivalent formats. The tracker converts
the [session timestamp](https://developer.apple.com/documentation/avfoundation/avcapturesession/synchronizationclock)
through the host clock and keeps only the newest frame. Apple Vision landmarks
have no measured depth. Single-camera MediaPipe depth is wrist-relative and
the hand drawing is approximate. Only a detected, calibrated marker steers a
tool. The nearest unambiguous wrist assigns the pen to a hand.

## Print and calibrate

```sh
tracker/.venv/bin/python -m resectionlab_tracker.templates --paper letter "$OUT/print"
```

Use `--paper a4` for A4. To render PDFs add `--pdf` with PyMuPDF available.
Print at actual size, single-sided, on matte paper. Check 35 mm squares,
30 mm cube faces and 22 mm black markers. Fold the dashed lines inward with
patterns outside. Fit the pen through the blank face and secure the cube at
its rear. Keep tape off the markers. Secure the iPhone rear cameras about
45 cm over the sheet, landscape, connected by USB, locked, with Center Stage
and other effects off. See [Continuity Camera](https://support.apple.com/en-us/102546).

1. In Hands select the camera, then allow access to the external tracker.
2. Capture 30–50 varied views with the sheet flat. Move the phone over a
   stationary sheet or tilt a flat backing. The fit requires RMS below 0.5 px.
3. Fix the camera, lay the board flat with NEAR toward you and register the
   desk. The near-left outside corner is the origin in millimetres.
4. Choose **Next · Pen tips**. With Pen A, touch the bottom left corner of
   the middle square (three squares from the left and two up from NEAR).
   Keep the tip planted. With two cube faces outlined in blue, gently rock
   the cube left and right about 2–3 cm in total. Leave the tip on the
   corner until the mint ring moves. The paper cube can sit at an angle.
5. Keep the same grip and tilt. Slide the tip along the arrow to the
   **next crossing**, 35 mm away on the same square. Rest the tip in the
   center of the ring for about 0.6 seconds. This checks the
   result independently within 2 mm. Single-camera setup finishes with A.
   To use two pens, choose **Tools & settings → Calibration → Add Pen B**.
   While verifying B you can still choose **Use Pen A only**. B cannot
   compete for the wrist or move a tool until verified. Its prior fit
   stays on disk. Stereo keeps the two-pen sequence.
6. If you move the other pen while the requested one rests, the tracker
   names the moving pen and asks you to pick up the requested pen. This
   does not count as a failed touch. While the head loads, move Pen A
   above the paper and watch the dot and height in **Tracking check**.
   [Pick a place](../docs/desktop-workflow.md#pick-a-place-on-the-head)
   once the field is ready.

For a first exercise, [equip the scalpel and draw freehand](../docs/desktop-workflow.md#pick-up-and-set-down-instruments).

The [live preview](resectionlab_tracker/preview.py) follows processed frames
up to 60 Hz. Its fixed crop is based on the registered board. A thin open
ring with four ticks marks the corner. The outer arc shows progress.
Leave the outer crosses alone. **Hide preview** restores the anatomy view.
Preview images stay in memory and stop on verification, replay, recording
or camera closure.

A missed one-touch check of a **saved** single-camera fit gives the error
and returns to the left ring to refit that pen. For a **new** fit,
keep aiming at the printed crossing. **Last check**
shows the discrepancy along the desk axes. It can include tracking error.

- One square past the target makes the arrow point back to the ring.
- A tip over one and a half squares away cannot count as a check or
  rearm a missed check. Bring the requested pen to the ring.
- For a small miss, lift the tip about 1 cm and touch the same crossing
  again. A fresh hold requires two successive observations at least 4 mm
  away from the missed contact. Simply waiting cannot clear the miss.
- After three failed checks at separate placements, return to the left
  ring for a fresh pivot. The desk registration and the other verified pen
  stay in place. A full square of overshoot does not count toward a refit.
  If the cube slips when turning the pen, secure it and choose **Redo pen**.

The [pen detector](resectionlab_tracker/pens.py) searches 1080p frames at
half size and measures the ink boundaries at full resolution. For a missing
or narrow face, it also checks a local crop with enhanced contrast. That
pass requires an exact marker code and refines edges on the original image.
When half-size detection loses the whole cube, the single-camera tracker
searches its last location for up to 100 ms. Recovery requires two freshly
decoded faces in the current image. An obscured or cropped cube may still
interrupt tracking. Keep the entire cube in frame throughout the stroke.
A single face cannot supply a mono calibration hold. With two or three
faces visible the solver can refine the cube pose and side folds together.
It allows up to 12° about each printed crease and requires a substantial
drop in pixel error. The requested point never steers the pose solve.
This models a bent fold. A shifted crease, warped paper or a loose mount
can still move the apparent tip.

[Pen calibration](resectionlab_tracker/pen_calibration.py) transforms the
known left corner into the cube frame for each observation. It makes no
assumption about the barrel direction. Across a small sideways pivot
(about 8°), the corner must stay fixed relative to the cube. At least ten
inlier samples in 0.6 seconds and 75% agreement are required. Their median
is the local tip. RMS describes variation during this pivot. The right
corner is reserved for verification and never enters the fit. The registered
board geometry supplies the 200 × 150 mm working rectangle.
For live placement, motion and rest detection, the tool axis points from
the cube center to the calibrated tip. The tracker tilts the printed frame
onto this direction, retaining the cube’s roll. This approximates the shaft
when the mount is off center. The tip check verifies position only.
[Calibration](resectionlab_tracker/calibrate.py) saves verified pens separately
under `calibration/<camera-and-resolution-key>/`. A pen saved with
`desk-middle-square-v3` needs only the right corner after desk registration.
Older tip fits require both touches once. Valid camera intrinsics are reused.
Choose **Redo pen A** or **Redo pen B** during that pen's check if its mount or
tip changed. When already calibrated, open **Tools & settings → Calibration** and **Repeat tip
check** to reach these controls. Repeat the desk step if the camera moves.
Use [Hands mode](../docs/desktop-workflow.md#hands-in-sandbox)
to operate. The panel shows which camera, calibration and hands are available.

After calibration the single-camera tracker solves markers and wrists
concurrently. Acquisition requires the current wrist. A single pen tied to
a single wrist with confidence at least 0.8 can keep moving through a missed
hand detection for at most 250 ms from that observation. Every pose still
requires a new, unambiguous marker solve. The service may deliver an
already active, neutral pen to the socket before that frame's hand inference
finishes. Only one such sample may be in flight. Conflicting wrist evidence
ends the take before another sample. A raw pose jump, rest, marker loss,
clutch or release clears the tie. This shortcut cannot acquire a pen, hold
power on, infer a gesture or transfer control. The unobserved moment of a
hand change between camera frames remains unknown.

The [adapter](resectionlab_tracker/adapter.py)
compares successive capture times and successive processing times separately.
A frame older than 100 ms is ineligible. Camera silence, a gap over 100 ms
or a lost pen interrupts the stroke. The next valid take uses the same
[registered work area](../docs/desktop-workflow.md#adjust-the-work-plane).
With steering revision 2 the tracker sends each marked pen once per fresh
acquisition. It limits motion to 3 desk mm and 15° per 20 ms, scaled to the
capture interval up to 40 ms. A slow frame no longer queues several older
poses, each waiting for a desktop receipt. The original steering and bare
pinch still use the 20 ms grid with interpolation between captures. Neither
path predicts future motion. See the [pen response measurements](../docs/rehearsal-performance/35-realtime-rehearsal.md#pen-response)
for the measured trade-offs. The tracker records whether it used a retained
tie (`retainedPen`) and whether a pose preceded inference (`earlyPen`) in
the private measurement log. Unavailable wrist landmarks stay absent.

With `--measurements`, check `capture.penAgeAtAdapterMs` in the camera
summary. It reports the median, p95 and count over 100 ms for frames
with an associated pen when the clutch is open for motion. The measurement
ends before waiting for the tool socket. Older logs and sessions without
these observations report `null`. The separate `processedMs` timestamp
includes the receipt wait. Camera-to-screen latency still needs a film.

## Stereo calibration and measurement

Use the one-camera route for the first phone trial. The optional stereo
route needs two synchronized views of the same desk, with the same resolution
and nominal frame rate. Enumerate the exact names with `--list-cameras`.
Identical models include a device identifier. Start the desktop with
`--hands --hand-sources "$SOCKETS"`, then run

```sh
tracker/.venv/bin/rl-tracker --sockets "$SOCKETS" --output "$OUT" \
  --model "$OUT/hand_landmarker.task" --second-camera "$SECOND" \
  --width 1280 --height 800 --fps 60 --measurements "$OUT/stereo.jsonl"
```

Use a supported format for both devices. Choose the primary camera in Hands.
The second device is reserved by name. Removing a camera stops the pair.
Before committing to a monochrome pair, verify hand detection in grayscale
and fixed exposure on the first unit. The proposed placement and 2–4 ms
exposure in the [plan](../docs/hands-in-sandbox-plan.md)
are estimates. Hardware compatibility and precision require measurements.

Keep the whole printed board in both views during the intrinsics step.
Hold still at each new distance and tilt. Keep the cameras fixed relative to
each other throughout. The tracker collects 30 distinct views with at least
12 common corners and may ask for 10 more twice. It estimates each camera
matrix independently (below 0.5 px RMS), then fits the latest 30 pairs with
those matrices fixed (below 1 px stereo RMS). Register the desk with at least
20 common corners, then pivot and check each tip on the middle square. Camera
order matters. The first camera supplies the acquisition time. The tracker
interpolates observations that bracket it in the second camera. A computed
alignment residual below 3 ms does not establish hardware synchronization.
When only one camera sees a cube its calibrated pose can still steer.
Single-camera observations never count as triangulated survey points.

**Check the pair before operating.** Use a fresh private measurements file.
It records capture and processing times, process costs, hand counts, fused
pinch distances and calibrated tip positions. No images are needed. With
both simulated instruments withdrawn, place pen B in a fixed holder in view
from the first Return prompt until at least 30 minutes later. The survey
starts the drift clock at that first prompt, after placement. Use A for the survey. Mark nine surveyed points in a
3 × 3 rectangle centred on the board, 100 mm apart across and 75 mm apart
away, and use a measured spacer for a second height. The reference is the
NEAR left outer corner in mm. Begin with A on the first point. Run in a
second terminal with the measured second height in place of 40.

```sh
tracker/.venv/bin/python -m resectionlab_tracker.measurements "$OUT/windows.jsonl" --guide 40
# Once the tracker has stopped and closed its log
tracker/.venv/bin/python -m resectionlab_tracker.measurements "$OUT/stereo.jsonl" --survey "$OUT/windows.jsonl"
```

Press Return after seating the tip at each prompted position and hold still
for one second. The report covers 18 means, all pairwise distance errors,
and within-hold RMS in mm. A point with fewer than two triangulated readings
leaves the survey unscored. A gap above 100 ms breaks the fixed-pen run.
A missing or incomplete 30-minute interval leaves drift unknown. The recorded
pinch distances still need comparison with a measured gap and the owner’s
forceps hold. Use the same reporting command without `--survey` for process
cost and frame timing on one camera. The measured frame rate is processed
camera input. Display rate and motion-to-photon timing require their own checks.

## Pedals and pinch

Map the three pedals to C, G and Space. Use the [Hands controls](../docs/desktop-workflow.md#hands-in-sandbox)
to assign instruments. To [leave a tool in place](../docs/desktop-workflow.md#pick-up-and-set-down-instruments),
lay the pen flat. A tip at most 10 mm above the desk and a shaft within
about 20° of horizontal count as resting. The far rest area starts 75 mm
beyond centre, within 100 mm either side and 12 mm above the desk. A resting
pen yields to a lifted pen at the same wrist. A marker on a live neutral
take only identifies the pen. Tool selection stays in the desktop.

Open the **3D tool tray** for unpowered bare-hand pickup. Outside the tray
the separate forceps control with the bare left hand uses the distance
between thumb and index tips divided by wrist-to-middle-knuckle length.
Engage below 0.25 for 80 ms. Release above 0.40 for 150 ms. Tracking loss
clears gesture history and requires a fresh pinch before any jaw command.

## Recording and replay

Record starts a neutral take. Stop recording to finalize a timestamped file
under `recordings/`. Each `.wire` log contains all emitted packets, including
refused neutral takes. The `.jsonl` used by Replay excludes those attempts.
Replay can send real tool commands.
Restore the same starting state, camera and inserted instruments first.
Choose Replay for the latest recording or use the [hidden harness](../docs/episode-stream-contract.md#hidden-hand-trials)
with a named file and a fresh private output directory.

```sh
RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 \
desktop/node_modules/.bin/electron desktop/electron/verify-live-practice.cjs \
  "$PACKAGE" "$OUT/replay" --sandbox --stepping r3-40 --session --duration 60 \
  --steps m --hand-stream "$FILE"
node desktop/scripts/summarize-hand-stream.mjs "$OUT/replay"
```

`--record-frames` also keeps the camera while recording, in a folder beside
the take. It needs `ffmpeg`. [The recorder](resectionlab_tracker/frames.py)
writes the grey pictures that the marker solver reads exactly (`grey.mkv`),
a compressed colour film of every other frame (`colour.mkv`), and every other
input of the tracker's decisions (`events.jsonl`). At 1080p and 60 frames/s
expect 40 to 65 MB/s, so 25 to 40 GB for ten minutes. A disk that falls behind
loses frames, never tracking time, and each loss is listed. Feed a recording
back through the tracker and compare every row it sent:

```sh
tracker/.venv/bin/python -m resectionlab_tracker.frames "$OUT/recordings/TAKE"
```

`--record-at-start` begins the recording when a tool first follows the pen.
[One pen session at the desk](../docs/pen-session.md) puts all of this in one command.

The check exits 1 at the first difference. Hand landmarks come from the recording,
because the hand model reads colour. Stereo still saves raw `.npy` arrays.

Replay reissues timestamped input. Repeat from the same start into a second
directory. Run `node desktop/scripts/summarize-hand-stream.mjs "$OUT/second" "$OUT/replay"`
to compare ordered goals and cancellations, including source sequences and
refusals, across the two runs. Transport credit acknowledgements, their
shared counter and process clocks vary independently. It exits
nonzero on a mismatch or interruption. Exact world replay uses the native recording.
For a measured static trial, hold the right pen still, start Record and wait
six seconds before moving. Stop recording. Run
`tracker/.venv/bin/python -m resectionlab_tracker.still "$FILE"` to report
the RMS distance to the mean over the first five seconds of the first right
take, in mm after motion scaling. A gap over 40 ms, action, power, jaw command
or early end makes that window unmeasured. A pass requires at most 1 mm.
The script cannot determine whether the owner actually held still.

For the archive-only check use
`tracker/.venv/bin/python -m resectionlab_tracker.pen_bench --measurements "$LIVE"`
where `$LIVE` contains the `session-*/camera.jsonl` measurements. The first
uninterrupted five seconds in session and pen order supply a **jitter
proxy**. These positions have already been filtered. Actual stillness
is UNKNOWN. The report keeps all qualifying intervals and labels the
source separately when you supply a declared hold with `--still "$FILE"`.

A missing camera clip skips the [recorded input test](tests/test_recording.py)
with the expected local path. Synthetic tests need no camera or patient data.

### Check recorded input accounting offline

The [offline regression](../desktop/tests/hand-accounting-replay.test.mjs) reads the
four original short Phase 3 captures (`replay-a`, `replay-b`, `free-a`, `free-b`).
Point it at the directory containing all four. It checks each source row against
its dispatch and receipt, then replays the recorded commands, engine effects,
poses and completed frames through the [response meter](../desktop/src/surgical-episode.ts).
It never opens the app or writes to the captures.

```sh
RESECTIONLAB_HANDS_REPLAY_DIR="$QC/phase3" node --experimental-strip-types --test desktop/tests/hand-accounting-replay.test.mjs
```

Two explanations for acknowledged, inactive translation samples carry no response time.

- `CONTACT_UNLOADING` requires a contact-limited prior pose, falling positive
  stop force and a matching visible pose at the accepted tick. The tip did
  not advance more than 1 µm toward the target. The directed response clock
  still credits a smaller advance when it independently qualifies.
- `SAMPLE_SUPERSEDED_AFTER_CANCEL` requires the engine's cancellation of that
  sample and acceptance of a newer sample for the same hand on the cancel
  tick. The first completed frame must show the replacement or its proven
  immediate successor.

The [synthetic tests](../desktop/tests/surgical-episode.test.mjs) also cover
missing and contradictory evidence. Rechecking these short traces measures
input accounting only. Camera latency, sustained performance and frame
freshness have separate checks.

## Sustained session and scores

Use the prepared exposure only after checking the unpowered controls on the
intact start. Use a trusted local package and new private folders on the
[verified drive](../docs/local-storage-ledger.md). From the checkout, set
`PACKAGE` to the exposure, `OUT` to the existing private tracker folder
containing the model, and `RUN` to a new absolute path in
`qc/hands-in-sandbox-20261230/phase5/`. Close other desktop instances first.
Both Hands launches use blade balance revision 2 by default. Use the
same profile and any blade override on both runs.
To measure original steering, use `--steering-1` on both desktop launches
and `--steering-revision 1` on the tracker.

1. Collect a baseline without the tracker. Let the same start run in the
   same-sized window with the same display settings and workload. Use
   one uninterrupted episode. Quit normally, then prepare its report.

   ```sh
   mkdir "$RUN"
   desktop/node_modules/.bin/electron desktop/electron/measure-hands.cjs \
     --case "$PACKAGE" --hands --steering-2 --measure-dir "$RUN/base"
   node desktop/electron/measure-hands.cjs --report "$RUN/base"
   ```

2. Start the tracker and desktop. Choose the phone in Hands, register the
   desk, verify A, optionally add B and choose the instruments. For stereo, supply the
   [second camera and format](#stereo-calibration-and-measurement) as well.

   ```sh
   SOCKETS="/tmp/rl-hands-$$"
   tracker/.venv/bin/rl-tracker --sockets "$SOCKETS" --output "$OUT" \
     --model "$OUT/hand_landmarker.task" --steering-revision 2 \
     --measurements "$RUN/camera.jsonl" > "$RUN/tracker.log" 2>&1 &
   TRACKER=$!
   desktop/node_modules/.bin/electron desktop/electron/measure-hands.cjs \
     --case "$PACKAGE" --hands --steering-2 --hand-sources "$SOCKETS" \
     --measure-dir "$RUN/live"
   kill "$TRACKER"
   wait "$TRACKER"
   node desktop/electron/measure-hands.cjs --report "$RUN/live"
   ```

3. During that second launch, film the desk and screen together using an
   independent camera with known frame times. Frame the pen, a fixed scale
   and the drawn tip. Keep identifiers and unrelated windows out of shot.
   Save the film locally alongside the logs. Press Record in Hands and
   operate continuously for over 30 minutes. Stop recording and quit
   without resetting. Keep the clip and its matching `.wire` file from
   `$OUT/recordings/`. Recordings contain tool inputs. The external film is
   separate. For optical latency, time each physical motion onset to its
   first visible response using the film timestamps. Keep all trials and
   report unmatched movements. Supply the measured median and p95 in ms
   as `--optical-median-ms` and `--optical-ms` only when available.

4. Each report command prints one `run.json` path per finished episode.
   Set `BASE` and `TAKE` to their respective **parent directories**. Never
   score downloaded or untrusted recordings. The simulator scene is a
   private Python pickle.

   ```sh
   .venv/bin/python scripts/hands_session_scores.py "$TAKE" --out "$RUN/scores.json"
   tracker/.venv/bin/python -m resectionlab_tracker.budget \
     --camera "$RUN/camera.jsonl" --session "$TAKE/run.json" \
     --baseline "$BASE/run.json" > "$RUN/budget.json"
   ```

The [scorer](../scripts/hands_session_scores.py) replays the native command
log including the final boundary and checks the scene and final state digests.
It counts actual inserted tip motion in mm and idle seconds per hand at or
below 0.5 mm/s, including parked tools and still holds. It reports peak and
summed contact loads in N and the time integral in N·s. Non-tumour net loss
includes access tissue and is a proxy for unintended removal. Inspect the
per-label inventory and unresolved exits. The vessel ledger models only
vessel bleeding. A zero change without a wound leaves overall blood loss
unknown. Missing evidence is null.

The [meter](../desktop/electron/measure-hands.cjs) retains GPU completion
times in `display.jsonl`, a full native recording, and the native ring samples
in `hands-ticks.json`. The recording thread samples the ring every two seconds.
In this mode partial replay checkpoints are refreshed every 30 seconds. A
missed ring interval makes tick p95 unknown. A reset or pause invalidates the
continuous duration. The v2 report keeps the clocks separate.

| Field | Count and interval |
| --- | --- |
| `physicsHz` | Native tick intervals per active second in `hands-families.json`, excluding pauses |
| `completedFps` | GPU completions between the first and last fence |
| `drawnPoseHz` | Changes of visible instrument pose on completed frames per display second |
| `trackerHz` | Distinct tracker observations received during the displayed episode per second, including gaps |
| `overlayHz` | Distinct two-skeleton observations drawn per display second |
| `inputToDrawP95Ms` | Production response meter, input to the first attributable GPU-completed change. Missing links stay unmeasured |

The software checks require 39.6–40.4 Hz, at least 30 completed frames/s,
tick p95 at most 25 ms and input p95 below 100 ms. A stationary instrument
can have a low pose rate. Read the separate movement and physical-change
clocks and every sliding ten-second window for qualification.
The [budget report](resectionlab_tracker/budget.py) also measures continuous
recording time within that episode. An acquisition gap over 120 ms breaks
that interval. It compares tick p95 only with a matching scene, baseline
snapshot and steering selection. Monitor the sampled app and engine footprint
plus the tracker process peak separately from the CPU average. The Apple
Vision child process is outside the Python cost readings. Socket round trips
include receipts. On stereo frames with two new secondary detections the
slower detection is retained. None of these software timings
establishes optical latency.

For a camera-free smoke test, pass the same prepared start and two fresh
output paths to `desktop/electron/verify-hands.cjs` with `--steady` and
`--steady --hands` respectively. The 30-second checks keep a 1440 × 900
window fixed and measure a baseline and synthesized landmarks. Add
`--measure` to the layout check to include resizing and captures. Neither
exercises camera inference or replaces an owner session.
