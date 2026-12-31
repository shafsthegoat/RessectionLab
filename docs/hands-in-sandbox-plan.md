# RessectionLab: Hands in Sandbox. Complete implementation plan

Single self-contained plan, written 2026-12-30. It carries everything an implementer
(you or a coding agent) needs: the decision, the repository facts it rests on, the
phases with files, acceptance numbers, hardware, commands and sources. Repository paths
are relative to the RessectionLab checkout. Values marked **[E]** are estimates until
measured on the Mac; everything else was read from the code on `main` or from a cited source.

## How to start (do this first)

1. In the checkout, make a new ordinary branch from `main` (no worktrees):
   ```sh
   git switch main && git pull --ff-only && git switch -c shaf/hands-in-sandbox
   ```
2. Copy this file into the repository as `docs/hands-in-sandbox-plan.md` and add one line
   under "Status, goals and planning" in `docs/agent-index.md`:
   `- [Hands in Sandbox plan](hands-in-sandbox-plan.md): camera-tracked hands and marked pens driving the Sandbox through the two-hand socket contract; phases, budgets and acceptance`
   (The planning session removed its copies from the checkout, so both edits are yours to make.)
3. Commit with explicit paths and push after every tested commit. Never commit to `main`; PRs are the owner's.
4. Work the phases in order (section 4). Within Phase 1, the tracker and the desktop units are
   independent and may run in parallel on disjoint files. One heavy Mac job at a time.
5. Put films, calibration files, clips and measurements on the HDD under
   `qc/hands-in-sandbox-20261230/phaseN/`, never in Git. Leave a one-line pointer in
   `docs/current-status/01-sandbox.md` when a phase lands.
6. Agent routing: Sonnet for ordinary units, Opus for the engine revision (Phase 3) and reviews,
   Astra xhigh when the Codex subscription allows. No AI trailers in commits.

## Everyday commands

| Task | Command |
| --- | --- |
| Desktop build and tests | `pnpm --dir desktop install --frozen-lockfile`, then `pnpm --dir desktop test`, `pnpm --dir desktop build` |
| Start Sandbox with the hand sockets | `pnpm --dir desktop start --case "/abs/path/prepared.ressectionlab" --sandbox --hand-sources "/tmp/rl-hands-$$"` (directory must not exist; it gets `left.sock`, `right.sock`) |
| Python tests | `.venv/bin/python -m pytest tests/<files> -q` |
| Native physics rebuild and gate | `.venv/bin/python -m resectionlab.build_physics_native`, then `pytest tests/test_physics_world.py tests/test_physics_grid.py tests/test_physics_episode.py -q` |
| Engine state-id gate | `scripts/engine_segment_bench.py` (exits 1 on any difference) |
| Hidden replay of a recorded hand file | hidden Sandbox harness with `--session --steps m --hand-stream FILE` (see `desktop/electron/sandbox-hand-stream.cjs`) |
| Tracker venv (new in Phase 1) | `python3.12 -m venv tracker/.venv && tracker/.venv/bin/pip install -e tracker` |

## 1. Decision

Build an **external tracker process** that feeds the Sandbox through the
existing two-hand socket contract, and a **Hands mode** of the Sandbox in the
desktop that guides calibration, draws the tracked hands and exposes the
device settings. The physics engine stays the only authority on where a tool
can go; the cameras only say where the owner wants it.

| Question | Decision | Why |
| --- | --- | --- |
| Where does vision run | A separate Python process (`tracker/`), own venv | The app forbids camera access by test (`desktop/electron/compositor-film.test.cjs:53`) and by CSP (`main.cjs:660`); the physics already uses six worker threads, so inference must never share the tick thread |
| How it reaches the engine | The `--hand-sources` Unix sockets (`desktop/electron/sandbox-hand-sources.cjs`), extended with a versioned row format | The path socket → preload → `sandbox-hand-sample` → `hand-stream.ts` → native `hands.cpp` exists, is tested and replays |
| What gives the **tool** pose | Printed fiducial cubes on pens (ArUco `DICT_4X4_50`), not finger landmarks | Fingers holding a pen are occluded and guessed; a marker cube gives a full 6-DOF pose from even one camera |
| What the **hand** landmarks are for | Drawing the hands, pinch for forceps jaw, which hand holds which pen | Markerless hand accuracy is 4–20 mm in the literature, too coarse for a blade tip |
| Hand tracker | MediaPipe Hand Landmarker (Tasks API, CPU, `num_hands=2`), Apple Vision in a small Swift tool as fallback | Only Mac measurement found: 5.5–7.1 ms per frame for two hands on an M4 Max; the macOS GPU delegate has missed hands silently in 1.1–1.2 |
| Cameras | Phase 1: the iPhone over the desk by Continuity Camera. Phase 4: two Arducam B0332 (OV9281 global shutter, UVC, about $50 each) | Zero cost to start; global shutter removes 5 mm of rolling-shutter error at 0.3 m/s **[E]** |
| Discrete commands | Keys today (Space apply, G take/release, X extract), a USB foot pedal that emits those keys from Phase 2 | Every precedent and the evidence on accidental release say: no gesture may cut, take or release |
| Camera moves | Clutch key held: the right pen orbits/zooms, tools frozen | da Vinci convention; mid-air zoom gestures while instruments are live are excluded |
| Motion scaling | 3:1 default, 1:1 to 5:1 selectable, applied in the adapter | The engine caps tip speed at 15 mm/s; scaling keeps the hand usable within it until the engine cap is raised |

## 2. What exists today (verified in the checkout)

- `pnpm --dir desktop start --case PKG --sandbox --hand-sources DIR` opens `left.sock` and `right.sock` (0700). Each writer sends one JSON line per sample: `{v:1, kind:take|sample|end, seq, epochMs, position, quaternion, active, jawOpeningMm}`. Any other key disconnects the writer. Position is RAS+ mm; quaternion is tool-to-RAS, xyzw, local +Z toward insertion. A take anchors on the drawn instrument and uses direct mapping (`desktop/src/hand-stream.ts:126-134`): translation 1:1 from the take pose, rotation in world axes.
- Limits: a sample older than 120 ms or 1 ms in the future ends ownership (`gap`); a step over 4 mm or 20° between consecutive samples interrupts (`jump`); 12 queued rows, one outstanding receipt, two writers per socket; the window must be focused unless `--automation-hidden`. Replies are `{"seq":n,"status":s}` only. Nothing (anchor, view, case) returns to the writer.
- Speed: a socket writer cannot set `speedMmPerSecond`, so its tool moves at the page default **5 mm/s and 30°/s** (`desktop/src/live-manipulation.ts:22-23`). The native ceilings are **15 mm/s and 60°/s** (`src/resectionlab/physics/hands.hpp:24-25`, enforced `hands.cpp:153-155`). Each direct sample grants one 40 Hz tick (`SAMPLE_COMPLETE`), so a 30 Hz device uses 30 of 40 ticks.
- A device cannot choose or bring a tool, send `action` (take/release/extract), or move the camera. The page functions exist: `c.sandbox.chooseTool`, `c.sandbox.bring`, `c.runEpisodeControl({kind:'grasp'|'release'|'extract'|...})` (`desktop/src/use-surgical.ts`), microscope `fieldMm`/`angleDeg`/`azimuthDeg` through `SurgeonViewControls.tsx`.
- Rendering draws instruments only (`desktop/src/viewer/VolumeRenderer.ts`, `surgicalGroup` ≈ line 2505, tool build ≈ 2926–2956). No hand mesh exists. The tracked-versus-realized ghost (`surgicalGhost`) is off in the Sandbox.
- The left rail is inline in `desktop/src/App.tsx:1838-1845` and already has a `sandbox` item. Sandbox is a mode of the `rehearsal` tab; leaving that tab pauses it (`App.tsx:814`). `--sandbox` reaches the page as `resectionApi.sandboxLaunch`.
- Live budget on this Mac, December 26 (`docs/current-status/01-sandbox.md:129`): quiet run tick p95 15.0 ms, 49.3 fps, 4,425 MiB, input→drawn tool 67 / 131 ms (median / p95); loaded run p95 21.3 ms, 44.9 fps, 60 / 125 ms. The 100 ms p95 input gate already fails without a tracker.
- Tests to extend: `desktop/tests/sandbox-device.test.mjs` (page path without sockets), `desktop/electron/sandbox-hand-sources.test.cjs` (real sockets), hidden replay `--session --steps m --hand-stream FILE` (`sandbox-hand-stream.cjs`). No vision code or dependency exists anywhere in the repo. `.venv` is Python 3.12.12.

## 3. Architecture

```
cameras ──► tracker/ (Python, own venv)                         desktop (Electron)
            capture threads, per-camera timestamps               main.cjs: sockets, flags
            MediaPipe hands  ──► 2D landmarks ─┐                 preload: events
            ArUco cubes      ──► 6-DOF pens    ├─► fuse,         page: hand-stream.ts (desk→RAS,
            stereo (phase 4) ──► 3D landmarks ─┘   filter,            jump/leash), LiveManipulation
                                                    scale,        viewer: hand overlay group
                                                    clutch   ──► left.sock / right.sock (poses)
                                                             ──► hands.sock (landmarks, status)
                                                             ◄── replies: status (+ anchor, view basis)
                                                                 native hands.cpp: speed caps, ticks
```

Rules that hold in every phase:

1. The tracker never touches the engine except through the sockets. It never runs inside Electron.
2. Vision never runs on the physics tick. The engine's state ids must reproduce (`scripts/engine_segment_bench.py` exits 1 on any difference). Any change to steering caps is an opt-in revision declared on the take and recorded in the state; recordings without it replay unchanged.
3. Tracking loss freezes the tool, forces `active` off, keeps a mechanical hold, and requires a fresh neutral take before motion resumes. Nothing cuts across a gap.
4. Every sample carries its camera acquisition time (Unix epoch ms) and reaches the page within 120 ms, or it is dropped by the adapter before sending.
5. Everything the user does is also reproducible without a camera: the tracker records its output as JSON Lines that the hidden harness replays.

## 4. Phases, deliverables and acceptance

Effort is in focused working days for one implementer plus delegated units **[E]**.

### Phase 0: unblock the socket path (1 day, desktop only)

Build:
- Row format `v:2` accepted beside `v:1` in `sandbox-hand-sources.cjs` and `hand-stream.ts`. New optional take fields: `speedMmPerSecond` (5 or 15), `frame` (`"ras"` default, or `"desk"`), `scale` (1 to 5, desk only). New optional sample field: `action` (`take|release|extract`, inactive samples only). `v:1` rows behave exactly as today.
- Reply `v:2` on an `anchored` take adds `anchor` (position, quaternion) and `view` (camera position, target, up in RAS) read from `data-steer-projection`; later replies stay `{seq,status}`.
- `frame:"desk"`: the page converts desk millimetres (x right, y away from the user, z up, origin on the desk board) into RAS using the view basis frozen at the take: desk x → screen right, desk y → screen up, desk z → toward the viewer. Re-take after an orbit. Scaling divides desk displacement before conversion.

Files: `desktop/electron/sandbox-hand-sources.cjs`, `preload.cjs`, `desktop/src/hand-stream.ts`, `LiveManipulation.tsx`, `types.ts`; tests in `sandbox-hand-sources.test.cjs` and `tests/sandbox-device.test.mjs`; contract in `docs/episode-stream-contract.md` ("Two local hand sources").

Done when: a scripted writer at 50 Hz with `v:2`, `speedMmPerSecond:15`, `frame:"desk"`, `scale:3` moves the drawn right tool 10 mm screen-right for a 30 mm desk move within 0.5 mm, and all existing hand tests pass unchanged.

### Phase 1: one camera, pens as tools, hands on screen (4–5 days)

Hardware: the iPhone on a stand about 45 cm above the desk, pointing down, Continuity Camera by USB cable, Center Stage off. Two pens, each with a paper marker cube at the rear (section 6). A printed ChArUco board on the desk.

Build `tracker/`:
- Own `pyproject.toml` and venv (`tracker/.venv`, Python 3.12). Pin `mediapipe==1.5.0` and the `opencv-contrib-python` it resolves to (OpenCV 5.1 at the time of writing; check `cv2.aruco.CharucoDetector` and `ArucoDetector` against 5.x). Never install `opencv-python` beside it.
- `tracker/resectionlab_tracker/capture.py`: AVFoundation capture by device name, one thread per camera, MJPG, frame timestamp from the capture clock converted to Unix epoch ms, stale frames dropped (never a backlog).
- `calibrate.py`: intrinsics from 30–50 ChArUco views (RMS < 0.5 px **[E]**), desk frame from the board lying on the desk (`solvePnP`), saved as JSON with camera serial, resolution and date. Pivot calibration of each pen tip (seat the tip in a dimple, 200+ poses over ±30–45°, least squares). Also touch three known board corners and report the residual.
- `hands.py`: MediaPipe Hand Landmarker, VIDEO mode, `num_hands=2`, handedness checked for mirroring on the pinned version; One Euro filter per landmark (`mincutoff` 1.0 Hz, `beta` 0.02–0.05 **[E]**).
- `pens.py`: ArUco `DICT_4X4_50` cube detection, `cv2.aruco.Board` pose per pen (`SOLVEPNP_IPPE_SQUARE` candidates checked against the previous pose to reject flips), tip = pose × calibrated tip offset, One Euro on position (1.5 Hz, 0.03) and on quaternion with sign continuity. Pen A IDs 0–4 = right hand; pen B IDs 10–14 = left hand. Which hand holds a pen comes from the nearest wrist landmark, not from the IDs.
- `adapter.py`: desk-frame poses at the camera rate, resampled to 50 Hz by linear interpolation of the last two frames (no extrapolation), scaled, clamped so that no sent step exceeds 3 mm or 15°, written as `v:2` rows to `left.sock`/`right.sock`. Clutch key held → `end`, move, neutral `take` on release. Tracking loss > 100 ms → `end`. Writes `hands.sock` lines: 21 landmarks per hand in desk mm (2D plus MediaPipe relative depth in Phase 1), confidence, tracking state, camera fps and inference ms.
- `record.py` / `replay.py`: record raw frames (optional) plus every emitted row; replay rows through the hidden harness without a camera.

Build in the desktop:
- A seventh rail item **Hands** (`App.tsx`), a `handsMode` flag over the Sandbox (not a new `workbenchTab`), a `--hands` launch flag following the `--sandbox` chain. The Hands panel shows: camera status and fps, calibration state and age, per-pen tip residual, scaling selector, key bindings, Record and Replay.
- `desktop/src/viewer/handOverlay.ts`: a `THREE.Group` added to the scene (not under `surgicalGroup`, which is cleared), 21 spheres and 20 capsules per hand, translucent, placed in RAS by the same desk→RAS mapping; dimmed when confidence is low; hidden over the operative field when it would occlude the tip (toggle). Fed by a new preload event from `hands.sock`.
- The Sandbox ghost (`surgicalGhost`) enabled in Hands mode: a faint tracked target drawn only when it diverges from the realized tool by more than 1 mm.

Calibration wizard in the Hands panel (software-guided, in this order): 1 pick camera; 2 intrinsics (board views counted, RMS shown); 3 desk frame (board flat on the desk, one shot); 4 pen tips (pivot, residual shown); 5 work volume (touch the four corners of a 20 × 15 cm desk rectangle: this defines the 3:1 mapping onto the field); 6 check (touch a board corner, the drawn tip must land within 2 mm). Each step writes its file and shows pass/fail.

Done when, filmed and measured on this Mac with the engine running:
- Both hands are drawn in the Sandbox while the owner moves them over the desk, at ≥ 25 Hz overlay rate.
- The owner picks up pen A, takes the inserted scalpel with G, and makes an incision in the prepared exposure by moving the pen; the cut follows the pen path. The owner retracts with pen B.
- Tick p95 with the tracker running rises by ≤ 3 ms against the same start without it; completed fps ≥ 40.
- Motion-to-photon (desk LED or counter filmed beside the screen) median ≤ 150 ms, p95 ≤ 200 ms **[E]**. Record the number; Phase 3 lowers it.
- Static-hold tip jitter ≤ 1 mm RMS after filtering at 3:1 scaling.
- A recorded JSONL replays through `--hand-stream` and reproduces the same engine command record.

### Phase 2: pedal, forceps pinch, and tool handling without a mouse (3 days)

Hardware: a USB foot pedal with three switches that emits keystrokes (about $30–45). Bind: left = clutch, middle = take/release (G), right = held apply (Space). Nothing in the app changes for this; the Hands panel shows the bindings.

Build:
- Forceps jaw from the bare left hand: `jawOpeningMm` = scaled thumb-tip to index-tip distance, engaged below 0.25 of the wrist-to-middle-MCP length and released above 0.40, 80 ms to engage and 150 ms to release **[E]**, null when no jawed tool is held.
- Tool choice by marker: the Hands panel maps pen IDs to instruments; `chooseTool` and `bring` are called from the panel (page side), never from the socket. A pen placed on the desk "tray" zone (defined in the work-volume step) ends its stream.
- Camera control under the clutch: while clutch is held and a second key (or the right pedal) is also held, right-pen motion sets microscope `azimuthDeg`/`angleDeg` (orbit) and push/pull sets `fieldMm` (zoom), through the existing settings path; instruments are frozen and the take is renewed on release.
- Load colour: a ring at each tip coloured by the engine's reported contact load, three bands (the only cue with evidence of reducing peak force).

Done when: the owner, without touching mouse or keyboard with the hands, takes forceps with the left hand, grasps a flap edge, retracts it, cuts under tension with the right pen, releases, and re-grasps; a film shows it; the pinch false-release count over 5 minutes of holding is ≤ 1.

### Phase 3: speed (engine revision, 3–4 days, hard engine work)

Problem: a surgical gesture is 20–50 mm/s at the tip, a gross move 100–300 mm/s. The native ceiling is 15 mm/s and 60°/s, and each direct sample moves one tick.

Build, as an opt-in declaration on the take, recorded in the state (`steeringRevision: 2`), so recordings without it replay unchanged:
- Tip speed cap 60 mm/s and 240°/s, still swept for contact; the contact and tissue solve already limit real penetration. Measure stability on the frozen reference cases before accepting.
- A sample's target persists until the next sample or 120 ms, at most 3 ticks, instead of one tick, so a 30–50 Hz device uses every tick.
- Jump limits scaled by the sample interval: 4 mm and 20° per 20 ms.
- Keep revision 1 selectable through `RESECTIONLAB_REFERENCE_PATHS`; `scripts/engine_segment_bench.py` must still reproduce every recorded state id.

Done when: at 1:1 scaling the drawn tool follows a 100 mm/s pen move with ≤ 10 mm lag at the end of the move; no reference case changes under revision 1; the replay gate passes; input→drawn tool p95 is reported again.

### Phase 4: stereo (3–4 days)

Hardware: two Arducam B0332 (OV9281, 1280 × 800, MJPG, M12 lens; about 70° horizontal FOV, verify on the listing). Buy **one first** and confirm that MediaPipe still detects hands on grayscale frames and that exposure can be fixed on macOS (`uvc-util`); if either fails, use two 60 fps colour webcams instead (OBSBOT Meet SE about $69, Elgato Facecam MK.2 about $130).

Placement **[E]**: cameras 30 cm left and right of the desk centre, 20 cm beyond it, 48 cm above the desk, aimed 8 cm above the centre; about 60° between viewing rays, 60 cm baseline; try 45–75°. Work area 40 × 30 cm. Bright lamp, 2–4 ms exposure.

Build: `stereoCalibrate` with fixed intrinsics from 20–30 board pairs; per-camera timestamps, the second camera's landmarks interpolated to the first's time (residual skew < 3 ms); `undistortPoints` + `triangulatePoints` for landmarks and marker corners; pen pose by rigid fit of the triangulated cube corners to the calibrated cube model (Kabsch), single-view `solvePnP` fallback when one camera loses the cube.

Done when: known distances at nine desk positions and two heights reproduce within 1 mm **[E]**; pen tip repeatability ≤ 1 mm RMS; a fixed desk marker drifts < 1 mm over a 30-minute session; bare-hand pinch depth error is small enough that the forceps jaw holds in Phase 2's test with no scaling tricks.

### Phase 5: scoring and sustained session (2 days)

Log per session from the engine, not the camera: tumour removed %, unintended removal, modelled blood loss, per-hand tip path length, peak and summed contact load, idle time per hand. Run a 30-minute continuous Hands session on the prepared exposure, film it, keep the session trace and tracker log, and report the budget numbers of section 5.

### Later, not planned here

Printed instrument handles with calibrated marker dodecahedra (DodecaPen reached 0.4 mm with one camera), tool-mounted jaw sensors, Ultraleap Leap 2 as an alternative hand sensor (macOS Hyperion 6.2 exists; overhead mounting unverified), force feedback.

## 5. Budget on this Mac

| Resource | Physics today | Tracker budget | Gate |
| --- | --- | --- | --- |
| CPU | 6 soft workers on 6 P-cores, 40 Hz | ≤ 1.5 cores at 30 Hz, two cameras **[E]**; run at default priority | tick p95 rise ≤ 3 ms |
| Memory | 4,425 MiB footprint | ≤ 600 MiB **[E]** | total < 12 GiB |
| Hand inference | — | 7–12 ms per frame per camera **[E]** | overlay ≥ 25 Hz |
| Latency | input→drawn 67 / 131 ms | camera 17–33 ms + inference ≤ 12 ms + socket ≤ 2 ms | motion-to-photon p95 ≤ 200 ms (Phase 1), ≤ 150 ms (after Phase 3) |

If the tick budget is exceeded: lower the tracker to 30 Hz and 640 × 400 first, then run hands on alternate frames while pens stay at full rate.

## 6. Hardware and consumables

| Item | Phase | Cost | Note |
| --- | --- | --- | --- |
| iPhone on a stand, USB cable | 1 | $0 | Continuity Camera: up to 1080p60; latency unmeasured, unlocking the phone pauses the feed |
| ChArUco board 7 × 5, 35 mm squares, 26 mm markers, `DICT_5X5_100` | 1 | paper | glue flat on card; measure one square with calipers |
| Two paper marker cubes, 30 mm, 22 mm black squares, 4 mm white border, five faces | 1 | paper | matte paper, no lamination; IDs 0–4 and 10–14 |
| Two pens | 1 | owned | cube at the rear, tip pivot-calibrated |
| USB foot pedal, three switches, keyboard emulation | 2 | $30–45 | |
| Two Arducam B0332 (or colour fallback) | 4 | $100 (or $140–260) | buy one first |
| Two arm mounts, one lamp | 4 | $40–50 | |

## 7. Tests and evidence

- Python: `tracker/tests/` for triangulation, pivot calibration, cube fit, flip rejection, One Euro, pinch hysteresis, adapter clamping and resampling, all on synthetic data; a replay test over a recorded clip (stored on the HDD, path in the test's skip message).
- Desktop: contract tests for `v:2` rows and replies, desk→RAS conversion, action rows, overlay event; the rail and Hands panel in `desktop/tests`.
- Engine: `engine_segment_bench.py`, the replay gate, reference cases A–E under revision 1 and 2.
- Acceptance: films of each phase's "done when" and the measured numbers, under `qc/hands-in-sandbox-20261230/phaseN/` on the HDD, with a one-line pointer in `docs/current-status/01-sandbox.md`.

## 8. Order of work and delegation

| Unit | Phase | Model | Size |
| --- | --- | --- | --- |
| Socket/contract `v:2`, desk frame, replies | 0 | Sonnet | 1 day |
| Tracker capture, calibration, pens, adapter | 1 | Sonnet (Opus for the pose fitting if flips persist) | 3 days |
| Hands rail item, panel, wizard, overlay, ghost | 1 | Sonnet | 2 days |
| Pedal bindings, pinch jaw, marker tool choice, camera clutch, load ring | 2 | Sonnet | 3 days |
| Steering revision 2 in `hands.cpp` with gates | 3 | Opus (or Astra xhigh when the Codex subscription allows) | 3–4 days |
| Stereo calibration and fusion | 4 | Sonnet, Opus review | 3–4 days |
| Scoring and 30-minute session | 5 | Sonnet | 2 days |

Work serially by phase; inside Phase 1 the tracker and the desktop units are independent and may run in parallel on disjoint files. One heavy Mac job at a time. The owner inspects every film himself.

## 9. Docs to update as each phase lands

`docs/episode-stream-contract.md` (contract `v:2`, desk frame, revision 2), `docs/desktop-workflow.md` (Hands mode, calibration), `docs/developer-guide.md` (feature and test map rows), `docs/agent-index.md` (tracker commands, this plan), `docs/current-status/01-sandbox.md` (measured numbers), `tracker/README.md` (install, calibration, replay).

## 10. Sources

Code: files and lines above, checked 2026-12-30 on `main`.
Hand tracking: [MediaPipe Hand Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker), [mediapipe on PyPI](https://pypi.org/project/mediapipe/), [GPU delegate missing hands, issue 6413](https://github.com/google-ai-edge/mediapipe/issues/6413), [mlxpipe Mac timings](https://github.com/AlanAditya/mlxpipe), [Apple VNHumanHandPoseObservation](https://developer.apple.com/documentation/vision/vnhumanhandposeobservation), [MediaPipe vs Leap accuracy, PMC11858933](https://pmc.ncbi.nlm.nih.gov/articles/PMC11858933/), [Ultraleap downloads](https://www.ultraleap.com/downloads/leap-motion-controller-2/).
Cameras and calibration: [Arducam B0332](https://www.arducam.com/arducam-120fps-global-shutter-usb-camera-board-1mp-720p-ov9281-uvc-webcam-module-with-low-distortion-m12-lens-without-microphones-for-computer-laptop-android-device-and-raspberry-pi.html), [Continuity Camera, WWDC22](https://developer.apple.com/videos/play/wwdc2022/10018/), [OpenCV ChArUco](https://docs.opencv.org/4.x/df/d4a/tutorial_charuco_detection.html), [OpenCV solvePnP and IPPE ambiguity](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html), [Anipose](https://pmc.ncbi.nlm.nih.gov/articles/PMC8498918/), [Mulla et al. 2025, two- vs four-camera MediaPipe](https://doi.org/10.1016/j.jbiomech.2025.112534), [uvc-util](https://github.com/jtfrey/uvc-util), [pivot calibration, scikit-surgery](https://scikit-surgerycalibration.readthedocs.io/en/stable/sksurgerycalibration.algorithms.pivot.html), [DodecaPen](https://research.fb.com/publications/dodecapen-accurate-6dof-tracking-of-a-passive-stylus), [One Euro filter](https://gery.casiez.net/1euro).
Interaction: [CHAI3D god-object](https://chai3d.org/download/doc/html/chapter17-haptics.html), [iMSTK virtual coupling](https://imstk.gitlab.io/doxy/a04438.html), [Reiley 2008, force colour cue](https://pmc.ncbi.nlm.nih.gov/articles/PMC2674617), [Meta grab specs](https://developers.meta.com/horizon/design/grab_specs/), [Ultraleap pinch and grab](https://docs.ultraleap.com/xr-and-tabletop/xr/unity/plugin/features/pinch-and-grab-detection.html), [Cassilly 2004, motion scaling](https://profiles.wustl.edu/en/publications/optimizing-motion-scaling-and-magnification-in-robotic-surgery/), [Leap Motion untracked 31.9 %, PMC7388055](https://pmc.ncbi.nlm.nih.gov/articles/PMC7388055), [NeuroTouch metrics](https://neurosim.mcgill.ca/wp-content/uploads/2025/03/alotaibi-et-al-2015-neurosurgical-assessment-of-metrics-including-judgment-and-dexterity-using-the-virtual-reality.pdf), [Shin et al. 2011, single-camera instrument tracking](https://pubmed.ncbi.nlm.nih.gov/21335860/).
