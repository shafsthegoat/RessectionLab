# Does the drawn tissue agree with the prepared field?

The [G19 check](../../scripts/sandbox_surface_agreement.py) compares the first
triangle visible in the assisted microscope with retained samples in the
same RAS+ frame. A separate comparison follows a CUSA, including its shaft.
These checks measure internal agreement. They cannot establish the location
of a patient's tumour or veins.

## Run the check

Build the [desktop and native module](../agent-index.md#build-and-test).
From the repository root, use a new private folder outside Git for the
captures, ray records and tables.

```sh
.venv/bin/python scripts/dev_job.py run --kind capture --wait --name agreement -- \
  .venv/bin/python scripts/sandbox_surface_agreement.py --output "$NEW_PRIVATE_FOLDER"
```

By default the check opens both [local starts](../../scripts/sandbox_prepared.py)
at 1050 × 720 and 1440 × 900. Each needs its own warm package and matching
`operative-source-surfaces.npz`. No archived run, model download or drive
is used. Missing inputs stop the check before capture. To relocate one start,
use `--start dec13` or `--start v3e2`, `--package PATH` and optionally
`--assets FOLDER`. The earlier package is already open. The later field
uses the original intact v3e2 package with the registered 219 opening edits
rebuilt from its labels, in memory, on a copy of the native world.

For another prepared practice use `--start saved --package PATH --sites FILE`.
Supply a JSON list in that scan's RAS+ frame. Each direction points inward
along the instrument. The default air distance is 45 mm.

```json
[{"site":"C1","ras":[-0.8169,20.3941,95.8241],"directions":{"S":[0.204,-0.232,-0.951],"A":[-0.742,-0.083,-0.665]}}]
```

The default list includes the [December 26 places](34-accessibility-demonstrated-physically-x2.md)
and the remaining December 29 probes. M on the earlier start and P2 on both starts begin 220 mm away.
The tilted P2 line crosses scalp before reaching the 45 mm station.
P2 and P3 originally involved a turn in place. Their tilt rows here sample
the final heading from outside. They cannot verify the turn itself.

## Read the table

- Each `table.md` has counts for the field and within 25 mm of each site.
  The [hidden driver](../../desktop/electron/live-surface-agreement.cjs)
  retains all 88 × 88 rays, using the picked point for locality and the
  physical front on a miss. `camera.json` includes misses, unnamed objects
  and signed depth errors in mm. Positive means drawn behind the grid.
- The [first occupied interval](../../src/resectionlab/surface_agreement.py)
  is computed between quarter-cell boundary planes, with posed boxes
  checked at their current centres. The old locations of displaced bodies
  are vacant. A class needs at least 30 physical and 30 drawn hits. At
  least 90% of **each** count must agree on material and depth within 1 mm.
  The G19 camera verdict covers bone, dura and vessels. A generic vessel
  cannot verify a vein. Separate vein, soft tissue and tumour rows preserve
  this distinction and show sparse evidence as UNVERIFIED.
- `registered.json` gives the axis, the continuous solid's first retained
  sample, first stiff sample, tip and shaft witnesses, native touch and
  block, and all 49 rays across the 1 mm radius face. The disk count
  describes only the front. The stepped [native query](../../src/resectionlab/physics/way_query.hpp)
  uses its own touch and block depths, ignores the other hand for this
  isolated sweep and never advances the world. Both first witnesses must
  meet the same labelled material as the front, with an agreeing drawn
  surface there. A deeper hard sample may be occluded. A missing witness,
  refused sweep or initial overlap cannot verify a stop.
- Inspect `start.json`, the app still and the underlying rays for a failed
  row. `agreement.json` records the combined verdict. Exit 0 means PASS,
  1 means FAIL, 2 indicates an input or execution error and 3 means
  UNVERIFIED without a measured failure.

Small checks use `.venv/bin/python -m pytest tests/test_surface_agreement.py -q`
and `node --test desktop/electron/live-surface-agreement.test.cjs`. They
need no patient files.

## December 31 comparison

The diagnostic copy reproduced the archived December 29 grid, moved
centres, 219 later opening edits, 1,034 registered-ray records and
30,976 original camera verdicts before the new display was measured.
[Private receipts](../local-storage-ledger.md) are under
`qc/realtime-rehearsal-20261231/08/final`. The verdict across all rows is
**UNVERIFIED**. No adequately sampled G19 camera class failed. Repeating
the four panels after adjusting lighting on supported dura (`08/lit`)
preserved all 30,976 camera and 2,842 registered ray classifications.
The largest change in reported depth was less than 0.000001 mm.
An additional repeat (`08/drain`) waited for the final episode to stop
before closing the sidecar. All four ended cleanly, with the same ray
classifications and no visible window.

Each entry gives **within 1 mm / physical / drawn**. A star marks
insufficient evidence. Local counts can change when a corrected first
pick crosses the 25 mm boundary. The same 88 × 88 pixels are used.

| Opening and size | Area | Bone | Assumed dura | Vessel |
| --- | --- | ---: | ---: | ---: |
| Dec 13 compact | Field | 674 / 674 / 674 | 2120 / 2120 / 2120 | 1676 / 1676 / 1676 |
| | C1 | 8 / 8 / 8 * | 1124 / 1124 / 1124 | 1359 / 1359 / 1359 |
| | P2 | 145 / 145 / 145 | 1204 / 1204 / 1204 | 359 / 359 / 359 |
| | P3 | 69 / 69 / 69 | 1909 / 1909 / 1909 | 1592 / 1592 / 1592 |
| Dec 13 wide | Field | 802 / 802 / 802 | 1849 / 1849 / 1850 | 1476 / 1476 / 1476 |
| | C1 | 104 / 104 / 104 | 980 / 980 / 981 | 1199 / 1199 / 1199 |
| | P2 | 124 / 124 / 124 | 1048 / 1048 / 1049 | 316 / 316 / 316 |
| | P3 | 59 / 59 / 59 | 1665 / 1665 / 1666 | 1403 / 1403 / 1403 |
| v3e2 compact | Field | 1021 / 1021 / 1021 | 1032 / 1032 / 1032 | 5 / 5 / 7 * |
| | C1 | 506 / 506 / 506 | 919 / 919 / 919 | 0 / 0 / 2 * |
| | P2 | 273 / 273 / 273 | 832 / 832 / 832 | 5 / 5 / 7 * |
| | P3 | 284 / 284 / 284 | 946 / 946 / 946 | 5 / 5 / 7 * |
| v3e2 wide | Field | 960 / 960 / 960 | 911 / 911 / 911 | 3 / 6 / 5 * |
| | C1 | 437 / 437 / 437 | 807 / 807 / 807 | 0 / 2 / 1 * |
| | P2 | 245 / 245 / 245 | 731 / 731 / 731 | 3 / 6 / 5 * |
| | P3 | 240 / 240 / 240 | 836 / 836 / 836 | 3 / 5 / 5 * |

### First contact and the CUSA face

The following rows give the continuous first sample and the number of
matching face rays out of 49, the same at both sizes. The native first
touch and continuous first sample passed their separate witness tests
where present. The two straight-line P3 sweeps without a witness remain
UNVERIFIED. Their face rays continue beyond the landmark.

| Target and direction | Original | Later opening |
| --- | --- | --- |
| C1 straight | Estimated vein · 49 | Assumed dura · 49 |
| C1 angled | Estimated tumour rim · 47 | Assumed dura · 49 |
| P2 straight | Assumed dura · 49 | Assumed dura · 49 |
| P2 along the tilt | Posed scalp · 49 | Scalp · 49 |
| P3 straight | No contact to target · 49 | Assumed sinus roof · 49 |
| P3 along the tilt | Assumed dura · 49 | Assumed dura · 49 |
| P3 angled | No contact to target · 49 | Assumed dura · 49 |

On each panel 635 of 637 face rays agreed across all 13 directions.
There is no separate percentage threshold for this disk. Angled C1 on
the original field had 2 of 49 in December 29's check. The earlier
smooth sheet covered an open region. A reflected flap now leaves its
original columns and occupies its posed samples. The exact exterior
makes the one-cell steps and small gaps between posed cells visible.

### Remaining disagreements

Pixel pairs below are app coordinates. Disk pairs are offsets in mm in
the two directions normal to the tool axis. All disagreeing rays remain
in the receipts.

- **Original, compact.** A grazing ray at (565,278) hits the drawn rim
  4.29 mm deeper. At (587,325), (554,339), (598,373) and (609,387)
  cortex is about 1.17 mm deeper.
- **Original, wide.** (733,369) shows cortex over the rim, (790,476)
  shows folded dura over cortex and (749,493) hits cortex 1.17 mm deeper.
  Another 32 rays went through air with no hit on either side.
- **Original, both sizes.** C1 angled at (0.25,−0.5) sees cortex 5.03 mm
  behind a grazing rim sample. (1,0) sees rim 1.58 mm forward. In all ten
  distinct original disagreements a parallel ray only 0.005–0.01 mm away
  on the resting grid finds the drawn class within 0.1 mm of its drawn
  depth (`08/edge-rays.json`). The displayed pial picks moved 0.015–0.034 mm
  with the field. One ray passes the moving cortex to the folded sheet.
  The first interval at these edges is unstable below a quarter cell.
  These extra rays diagnose the discrepancy and never replace a test ray.
- **Later, compact.** The fitted lumen `path-1876` appears ahead of the
  tumour at (456,142) and cortex at (451,149) by 1.82 and 2.50 mm.
- **Later, wide.** Two rays at (596,140) and (523,193) miss the fitted
  tube over estimated cortical vein 1 and reach cortex 2.44 and 2.54 mm
  later. At (571,166) the tube lies 2.03 mm ahead of tumour. At (579,166)
  it lies 1.26 mm ahead of the vessel cell. At (1073,865) the source skin
  context extends beyond the working grid.
- **Later, both sizes.** The same fitted tube lies over assumed dura at
  V angled (−0.5,0.5) and (−0.25,0.75). The fitted lumen and its
  discrete vessel label have different boundaries. The [lumen contract](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md)
  still applies. Replacing this bore with solid boxes would conceal that
  difference. No lumen, package, contact law or threshold was changed.

The same package T1CE values and affine were verified at both starts.
The source-only axial, coronal and sagittal sections in `08/sources-sites`,
`08/sources-angles` and `08/sources-vessel` use the registered targets,
accepted tips and disputed wide vessel hits respectively. The bright
band beside C1 reaches the vicinity of the straight stop. The P2 and P3
crosshairs show different positions relative to that band. These images
cannot identify a folded simulated flap, adjudicate the vessel radius or
confirm a tumour margin. Those labels retain their original provenance.

## Live stops and returns

Each current stop with a physical witness gets a circle on the tip or
a diamond on the shaft. The [hand card](../desktop-workflow.md) names
obstructions behind the visible surface or outside the view. It can
report the last shaft stop after the operator releases the load. A
nearby sample in the 0.6 mm query skin alone cannot establish contact.
In two compact P3 trials the unloaded shaft was 0.16 and 0.152 mm
clear of the folded sheet. Both **failed** the check that requires a
current stop on the settled card. In the latter (`08/anglesReadout1050`),
26 frames captured the shaft limit during the turn. The settled card
showed the last shaft stop on assumed folded dura, with zero current
reaction. On the next advance, the card named the same structure
under load (0.88 N) and placed a diamond on the instrument obscuring
the stop. The driver retains these observations separately. It still
checks the current line without giving credit for a past stop.

In the paired wide repeat (`08/anglesReadout1440`) the folded sheet
still held the shaft at the settled pose, 1.02 mm from P3. All seven
checks passed there, six of seven at 1050 × 720. I checked the wide
and compact captures against the same-coordinate sections in
`08/sources-anglesReadout*`. Replaying 41,369 ticks across the twelve
recordings reproduced their exact final bytes, including the unloaded trial.

The [two-angle exercise](34-accessibility-demonstrated-physically-x2.md)
uses real keyboard inputs from the same starting state on each trial.
In the following paired trials both sizes passed its seven checks, including identification of the
limiting structure, a shaft stop and a working-space reading. **Reached**
means the tip came within 2 mm. Values are distances to the landmark
after settling, in mm. The distinction matters where the tool reaches
the tolerance but its shaft cannot finish the requested rotation.

| Target and manoeuvre | 1050 × 720 | 1440 × 900 | What the card reported |
| --- | ---: | ---: | --- |
| C1 straight | 5.52 | 5.52 | Estimated vein at the tip |
| C1 angled | 3.74 | 0.52 reached | Compact stopped on estimated vein. Wide touched tissue |
| P2 straight | 7.77 | 7.76 | Assumed folded dura at the tip |
| P2 turn | 8.24 | 8.99 | Estimated folded scalp at the shaft outside the frame |
| P3 straight | 1.76 reached | 1.87 reached | No current stop |
| P3 turn | 2.22 | 1.15 reached | Assumed folded dura at the shaft |

The P2 turns ended 49.4° and 51.8° short, P3 8.7° and 8.6° short.
In the two leaned C1 trials the free advance lines passed 0.268 and
0.287 mm from the landmark, on different sides. The nearest points were
0.339 mm apart. Independent translation of the same solid down each
measured line predicted a vein stop 3.785 mm short in the compact run
and no stiff hit in the wide run. Centring each measured heading on C1
removed the stiff hit in both (`08/accepted-paths.json`). The sub-mm
difference in aim matters here. No removal or injury message was
observed in the twelve trials.
The captures and same-coordinate source sections are in
`08/anglesCompact`, `08/anglesWide` and the corresponding
`08/sources-angles*` folders. All 39,884 ticks of these trials and the
19,523 ticks of the earlier six attempts (`08/angles`) reproduced the
recorded final digests and bytes. In the P2 turn capture the handpiece
itself covered the tip. The [visibility check](../../desktop/tests/sandbox-contact-visibility.test.mjs)
also tests the drawn instrument triangles at the projected contact.

The [return test](../../tests/test_physics_contact.py) leaves an opening,
moves elsewhere and checks the opening after a return and restore. The
[viewer tests](../../desktop/src/viewer/retainedHead.test.mjs) check
the corresponding gap, clipping of the displaced wall and the same
oblique shaft edge against a vein at x = 14 mm. The
[flap check](../../tests/test_surface_agreement.py) tests the original
and reflected positions independently.

On a separate quiet two-hand P1 run at 1050 × 720 (`08/pPost`),
all five holds and releases completed. The opening was visible again
after release. All 13,249 completed frames paired the drawn tool and
geometry. The slowest window gave 35.3 frames/s and ten-second windows
ran at 39.5–40.5 Hz. Tick p95 was 12.25 ms. Tool motion including
exchanges took 218.1 ms at p95 (158 events), ordinary motion 111.3 ms
(151) and physical response 120.0 ms (85). This checks the cost of the
new surfaces. The [display gate](35-realtime-rehearsal.md#final-display-measurements)
remains unmet.

### Unpowered drill

In the [earlier unassisted take](35-realtime-rehearsal.md#recorded-profiles)
the bone fit saw the old positions of the moved scalp and subcutaneous
layer. The [fit](../../src/resectionlab/physics/runner.cpp) now excludes
vacated samples only after rejecting readings near any actual posed
body. It still requires sufficient uncut bone, a well-distributed fit
and at most 0.6 mm RMS residual. On replay all 541 bone-contact ticks
gave readings and the final 7,321-tick archive stayed byte-identical
(`08/audit.json`). The earlier high-residual K3 look remains unknown.

In a new hidden unassisted session at 1050 × 720 the operator selected
the exposed edge from the image, touched estimated bone, backed off,
tilted and repeated twice, then withdrew. The [three readings](../../desktop/tests/burr-contact-session.test.mjs)
were about 2°, 8° and 18° from the fitted local perpendicular. All three
appeared beside a circular tip marker. The drill stayed inactive.
The first two settled loads were unknown. The third showed a simulated
0.12 N. The private spool and capture log are under `06/angle2`. The
6,564-tick replay reproduced the exact final archive. All 505 ticks of
bone contact had readings (`08/live-replayed/angle2-1.json`).

## Replay after the drawing and contact changes

The [original scenes and native recordings](35-realtime-rehearsal.md#rechecking-the-original-scenes)
were checked again with the new contact readout. All 63 recorded state
IDs matched. Fourteen native recordings matched their recorded digests
and paired comparisons across 167,697 ticks. The three short recordings
also matched. Of nine older recordings (34,948 ticks), seven met their
existing expectations. The two Q2 fluid differences at `t1050-b` and
`t1440-b` reproduced exactly the digests and differing sections observed
before the branch. No reference was replaced. The checks are under
`08/default` on the [owner's drive](../local-storage-ledger.md).
