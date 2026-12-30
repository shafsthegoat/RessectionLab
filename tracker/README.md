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

The first trial uses the original 15 mm/s command cap. Add
`--steering-revision 2` to request the [faster native law](../docs/episode-stream-contract.md#two-local-hand-sources).
It is opt-in. Omit the flag or launch both processes with
`RESECTIONLAB_REFERENCE_PATHS=native-steering-1` to use the original law.

Use `--width`, `--height` and `--fps` for an advertised camera format.
The default is 1280 × 720 at 30 Hz. AVFoundation prefers MJPEG where available
and supplies decoded frames. [Capture](resectionlab_tracker/capture.py) converts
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
4. Hold each pen tip in a dimple and tilt through 30–45 degrees in several
   directions for at least 200 poses. Follow the prompts for the first three
   outside corners, starting at near left and moving counterclockwise.
5. With A, touch the four white crosses in the same order around the
   200 × 150 mm work area. The centre anchors the view of the bare hands.
6. Check both tips on the far-left outside corner within 2 mm. Check drawn
   motion separately in free space. A desk fit alone cannot certify it.

[Calibration](resectionlab_tracker/calibrate.py) saves results in
`calibration/<camera-and-resolution-key>/`. On restart only the matching
intrinsics can be reused. Repeat the desk step if the camera moves and
recalibrate a tip if the pen changes. Use [Hands mode](../docs/desktop-workflow.md#hands-in-sandbox)
to operate. The panel shows which camera, calibration and hands are available.

## Pedals and pinch

Map the three pedals to C, G and Space. Use the [Hands controls](../docs/desktop-workflow.md#hands-in-sandbox)
to assign instruments. The tray starts 75 mm beyond centre, within 100 mm
either side and 12 mm above the desk. A bare left pinch uses the distance
between thumb and index tips divided by wrist-to-middle-knuckle length.
Engage below 0.25 for 80 ms. Release above 0.40 for 150 ms. Tracking loss
clears gesture history and requires a fresh pinch before any jaw command.

## Recording and replay

Record starts a neutral take. Stop recording to finalize a timestamped file
under `recordings/`. Each `.wire` log contains all emitted packets, including
refused neutral takes. The `.jsonl` used by Replay excludes those attempts. Add `--record-frames` only to save raw local BGR arrays,
which consume substantial disk space. Replay can send real tool commands.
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

A missing camera clip skips the [recorded input test](tests/test_recording.py)
with the expected local path. Synthetic tests need no camera or patient data.
