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

## Working surface comparison

The December 31 check drew individual retained samples. It exposed
box faces on folded tissue, gaps between neighbouring samples and
steps on the skull. Its private receipts remain under
`qc/realtime-rehearsal-20261231/08/drain` for diagnosis only.
The [working view](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#anatomy-at-an-opening)
again uses detailed source anatomy, reconstructs continuous surfaces
from the accepted pose and fits cut edges to retained material. Picking
and depth use those triangles. The engine, saved packages, probe
directions, windows and agreement thresholds are unchanged.

On January 1 UTC, the hidden desktop repeated all 30,976 camera rays.
The result is **UNVERIFIED**. All 68 adequately sampled bone, dura
and vessel rows passed. The other 16 lack enough samples. These cover
bone near C1 and M in the compact earlier view and vessels in both
later views. Read both denominators.
Each entry gives **within 1 mm / physical / drawn**.
A star marks a sparse row. The 25 mm neighbourhoods can overlap and
a changed first pick can cross a neighbourhood boundary.

At 1050 × 720 and 1440 × 900 the reflected sheet is continuous where
the old display showed a tiled pattern. The later opening retains the
layered scalp edge. Small angular remnants are still visible on parts
of the earlier bone rim, especially low in the wide view. Check the
occluded view as well. A lifted bone flap can move into the camera
without rotating and expose its entire underside.

| Opening and size | Area | Bone | Assumed dura | Vessel |
| --- | --- | ---: | ---: | ---: |
| Dec 13 compact | Field | 629 / 674 / 679 | 2006 / 2120 / 2148 | 1578 / 1676 / 1622 |
|  | C1 | 6 / 8 / 11 * | 1104 / 1123 / 1165 | 1283 / 1355 / 1320 |
|  | P2 | 133 / 142 / 147 | 1154 / 1203 / 1198 | 329 / 359 / 351 |
|  | P3 | 72 / 76 / 73 | 1838 / 1885 / 1947 | 1504 / 1592 / 1542 |
|  | M | 4 / 7 / 8 * | 1110 / 1128 / 1170 | 1226 / 1294 / 1261 |
|  | D | 233 / 244 / 255 | 1500 / 1592 / 1586 | 928 / 978 / 955 |
|  | V | 279 / 301 / 304 | 1499 / 1596 / 1588 | 693 / 737 / 718 |
| Dec 13 wide | Field | 759 / 802 / 814 | 1745 / 1849 / 1872 | 1389 / 1476 / 1425 |
|  | C1 | 102 / 102 / 112 | 950 / 982 / 1019 | 1129 / 1194 / 1160 |
|  | P2 | 114 / 123 / 126 | 999 / 1046 / 1045 | 295 / 321 / 314 |
|  | P3 | 58 / 60 / 60 | 1592 / 1638 / 1691 | 1323 / 1397 / 1354 |
|  | M | 80 / 80 / 87 | 954 / 983 / 1019 | 1078 / 1139 / 1109 |
|  | D | 199 / 213 / 220 | 1312 / 1387 / 1384 | 820 / 856 / 840 |
|  | V | 241 / 264 / 267 | 1308 / 1389 / 1385 | 611 / 645 / 630 |
| v3e2 compact | Field | 956 / 1021 / 1033 | 963 / 1032 / 1024 | 5 / 5 / 8 * |
|  | C1 | 479 / 501 / 515 | 871 / 919 / 907 | 0 / 0 / 2 * |
|  | P2 | 237 / 261 / 263 | 779 / 827 / 821 | 5 / 5 / 8 * |
|  | P3 | 269 / 284 / 288 | 898 / 942 / 936 | 5 / 5 / 7 * |
|  | M | 509 / 533 / 547 | 876 / 924 / 912 | 0 / 0 / 2 * |
|  | D | 71 / 78 / 72 | 812 / 855 / 858 | 5 / 5 / 8 * |
|  | V | 86 / 95 / 88 | 708 / 751 / 756 | 5 / 5 / 8 * |
| v3e2 wide | Field | 897 / 960 / 980 | 841 / 911 / 897 | 3 / 6 / 9 * |
|  | C1 | 420 / 435 / 454 | 762 / 807 / 792 | 0 / 2 / 2 * |
|  | P2 | 219 / 236 / 242 | 677 / 727 / 716 | 3 / 6 / 9 * |
|  | P3 | 231 / 239 / 249 | 786 / 832 / 818 | 3 / 5 / 8 * |
|  | M | 444 / 462 / 481 | 770 / 815 / 800 | 0 / 2 / 2 * |
|  | D | 59 / 63 / 62 | 698 / 747 / 744 | 3 / 6 / 9 * |
|  | V | 76 / 80 / 78 | 616 / 662 / 662 | 3 / 6 / 9 * |

### First contact and the CUSA face

Of 52 sweeps, 48 had agreeing continuous and native first witnesses.
The original P3 straight and angled sweeps had no contact through the
target in either window. Those four results are UNVERIFIED. Face rays
continue past the landmark. They measure the visible front and cannot
supply a missing contact witness.

The tissue is the continuous first sample. Counts give matching face
rays out of 49 in **compact / wide** order. A folded surface is in its
accepted pose. There is no separate percentage gate on the disk.

| Target and direction | Dec 13 tissue | Matches | v3e2 tissue | Matches |
| --- | --- | ---: | --- | ---: |
| C1 straight | Estimated vein | 48 / 48 | Assumed dura | 48 / 48 |
| C1 angled | Estimated tumour rim | 18 / 18 | Assumed dura | 48 / 48 |
| P2 straight | Posed assumed dura | 45 / 45 | Assumed dura | 49 / 49 |
| P2 along the tilt | Scalp | 48 / 48 | Scalp | 43 / 43 |
| P3 straight | No contact to target | 45 / 45 | Assumed sinus roof | 45 / 45 |
| P3 along the tilt | Posed assumed dura | 45 / 45 | Assumed dura | 46 / 46 |
| P3 angled | No contact to target | 30 / 30 | Assumed dura | 49 / 49 |
| M straight | Estimated vein | 49 / 49 | Assumed sinus roof | 48 / 48 |
| M angled | Posed cortical bone | 30 / 30 | Assumed dura | 49 / 49 |
| D straight | Cortex | 49 / 49 | Assumed dura | 49 / 49 |
| D angled | Posed assumed dura | 47 / 47 | Assumed dura | 49 / 49 |
| V straight | Posed assumed dura | 49 / 49 | Assumed dura | 49 / 49 |
| V angled | Assumed dura | 31 / 31 | Estimated cortical vein 1 | 47 / 47 |
| All directions |  | 534 / 534 |  | 619 / 619 |

### Remaining disagreements

The ancillary classes below use the same count convention. They stay
separate from the three G19 camera classes.

| Opening and size | Estimated vein | Soft tissue | Tumour |
| --- | ---: | ---: | ---: |
| Dec 13 compact | 1578 / 1676 / 1622 | 2877 / 3203 / 3232 | 32 / 71 / 63 |
| Dec 13 wide | 1389 / 1476 / 1425 | 3143 / 3520 / 3543 | 27 / 65 / 56 |
| v3e2 compact | 0 / 5 / 0 * | 5203 / 5683 / 5611 | 0 / 3 / 0 * |
| v3e2 wide | 0 / 6 / 0 * | 5275 / 5864 / 5794 | 0 / 2 / 0 * |

- In the earlier opening, the smooth cortex, estimated tumour and folded
  sheet can expose different first material or depth at a grazing edge.
  The tumour class fails both camera fractions. At angled C1 the disk
  agrees on 35 of 49 rays, compared with 47 on the literal faces, and the
  surface lies 0.66 mm behind the first tool witness. With the stepped
  outline (`native-stepped-tumour`) these were 18 rays and 0.76 mm, and 35
  and 31 camera rays agreed in place of 32 and 27. Blurring the label at
  its half level matched more camera rays but drew the engine's own touch
  more than 1 mm too far behind, so the
  [outline](../../desktop/src/viewer/tumourSurface.ts) uses level 0.45. A matching witness cannot establish
  agreement across the tool face.
- The later opening has only five and six physical vessel samples. The
  fitted lumen and the discrete estimated vein have different outlines.
  A generic vessel hit cannot verify the estimated vein. Soft tissue
  also falls short on some views. Keep the original evidence labels.
- The [private measurements](../local-storage-ledger.md) are under
  `qc/realtime-round-2-20261231/10`. Use `liftFinal/dec13` for the
  field with a raised bone flap, `edge/old` and `edge/new4` of the same
  folder's parent for the two tumour outlines and `surface/v3e2` for the stationary
  skull. The final change affected only the raised bone. Each size has
  `camera.json`, `registered.json`, `summary.json`, `table.md` and
  `app/stills`. The combined `surface/disagreements.tsv` lists every unmatched
  ray, including empty rays, with its source row, pixel or disk offset,
  first material, drawn object, signed error and reason. No ray was
  dropped or moved to obtain a pass.

The December 31 review verified the package T1CE values and affine
at both starts.
The source-only axial, coronal and sagittal sections in `08/sources-sites`,
`08/sources-angles` and `08/sources-vessel` use the registered targets,
accepted tips and disputed wide vessel hits respectively. The bright
band beside C1 reaches the vicinity of the straight stop. The P2 and P3
crosshairs show different positions relative to that band. These images
cannot identify a folded simulated flap, adjudicate the vessel radius or
confirm a tumour margin. Those labels retain their original provenance.

## Live stops and returns

The following live trials predate the restored working view. The new
comparison above repeats the fixed sweeps and camera rays.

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
(151) and physical response 120.0 ms (85). These times describe the
earlier display. The [display gate](35-realtime-rehearsal.md#final-display-measurements)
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
