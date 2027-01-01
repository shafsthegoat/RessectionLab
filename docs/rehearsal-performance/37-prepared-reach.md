# How vessel size changes access to a modelled outline

[Compare reach in Assisted Sandbox](../desktop-workflow.md#compare-reach-at-the-prepared-start)
holds the prepared opening fixed and places one instrument at the sampled
tumour rim from two directions. The question is whether its **whole
solid** can reach each point if soft tissue yields. A point can be deep
under cortex. The calculation omits removal, retraction, the second
instrument, shift and the mechanics of reaching it.

## PTNT_9458

**Vessel size reversed the order for 30 of 300 direction pairs on the
original field and 26 of 300 on v3e2.** For the preselected straight
and December lean pair the order held on each field. The two preparations
differ in their openings, fitted structures and point sets. These counts
cannot compare the preparations as treatments.

The exploratory check uses every unordered pair of the 25 December
directions. A reversal requires both a positive and a negative count
difference. A tie alone does not qualify. The first reversing pair on
each field in registration order was as follows. Each count includes
places reached by both directions.

| Prepared field | A and B | Original A / B | One change | Changed A / B |
| --- | --- | ---: | --- | ---: |
| December 13 | Straight and 20° lean at azimuth 270° | 202 / 265 | Vein −2 mm | 408 / 378 |
| v3e2 | Straight and 20° lean at azimuth 0° | 76 / 67 | Angiographic vessel +2 mm | 58 / 62 |

### Preselected comparison

Here A is the straight direction (0.204, −0.232, −0.951) and B the
December lean (−0.742, −0.083, −0.665), normalised in RAS+. The
[earlier margin study](34-accessibility-demonstrated-physically-x2.md)
asked about individual landmarks. The table counts sites across a whole
sampled outline. The instrument is an inactive CUSA.

| Prepared field | Labelled places | Both | A only | B only | Neither | Either answer changes | Always A only | Always B only |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| December 13 | 1,502 | 6 | 196 | 23 | 1,277 | 327 | 100 | 10 |
| v3e2 with the declared opening | 1,328 | 42 | 34 | 178 | 1,074 | 356 | 8 | 73 |

The first four categories partition the original model. Sensitivity
overlaps them. An exclusive place survives only if **that same place**
stays exclusive to the same direction in every variant. The map counts
access to coordinates. On the first field 46 selected cells have no
retained tumour samples. On the second, eight. These are labelled
coordinates only, identified in the panel and receipt.

| Field and direction | Reaches in all | Blocked in all | Sensitive | Original reach | All −2 mm | All +2 mm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| December 13 · A | 104 | 1,079 | 319 | 202 | 423 | 104 |
| December 13 · B | 23 | 1,469 | 10 | 29 | 33 | 23 |
| v3e2 · A | 24 | 1,141 | 163 | 76 | 187 | 24 |
| v3e2 · B | 131 | 974 | 223 | 220 | 354 | 131 |

The first stiff hit for straight A on the original field was the vein
estimate at 672 sites. For B it was stationary skull cortical bone at
1,148. On v3e2 the assumed sinus roof stopped A at 622 sites. These
are first intercepts. Other obstacles can stand behind them.

| Seconds on this machine | Load package | Sample and vary | A | B | One direction after load |
| --- | ---: | ---: | ---: | ---: | ---: |
| December 13 | 13.143 | 0.180 | 0.458 | 0.421 | 0.637 |
| v3e2 | 8.503 | 0.151 | 0.240 | 0.265 | 0.392 |

Each direction includes every variant. Durations are rounded separately.
The earlier run took 0.582 and 0.449 seconds per straight direction
after loading. Switching to the native contact solids preserved every
CUSA result for the chosen pair, all 37,550 standing outcomes, the two
first-reversal maps and all 25 sets of counts per field. The optional
25-heading check after the first pair took 16.3 and 9.6 seconds.
Comparing two cached directions took 1–2 ms. The app keeps at most six
directions for the current prepared geometry and variant set. The cache
key includes the tool, axis, roll and aperture. No cache crosses a reset.

## Reproduce the comparison

Use the [native build and ordinary test environment](../agent-index.md#build-and-test).
The calculation needs local prepared packages. The sources, captures and
previous results on the owner's drive are unnecessary. Choose new private
output directories. Use a separate command for each start.

```sh
.venv/bin/python scripts/dev_job.py run --kind replay --wait --name reach-original -- \
  .venv/bin/python scripts/sandbox_reach_map.py --start dec13 --survey --check-pairs --output "$ORIGINAL"

.venv/bin/python scripts/dev_job.py run --kind replay --wait --name reach-later -- \
  .venv/bin/python scripts/sandbox_reach_map.py --start v3e2 --check-pairs --output "$LATER"
```

The [start reader](../../scripts/sandbox_prepared.py) checks the package
fingerprint. The later preparation uses the same 219 opening edits as
[G19](36-surface-agreement.md). A relocated fixture accepts `--package PATH`.
For a different prepared practice use `--start saved --package PATH`
with an inward `--b R A S` direction in that study's frame. Optional
`--a` replaces A, `--corridor` changes the sampling axis, `--spacing-mm`
changes the minimum separation, and `--instrument` selects a catalogue
solid. `--sizes-mm 1 2` tests both signs of each offset. The command
uses the default aperture and carries the right hand's starting roll.
In the app A is current and B is saved, with their own rolls and the
current aperture for both. The result depends on the exact heading.

The [function](../../src/resectionlab/sandbox_reach.py) accepts a
`PreparedReach` built with an `Outline` of points and matching source
cells, an instrument and a map of named directions. It compares the
first two. The [CLI](../../scripts/sandbox_reach_map.py) writes
`table.md` and a compact `reach.json`. A reversal leads both. All
arrays index places and variants from zero. The panel labels the first
place 1. The file's `encoding` describes the signed structure numbers,
nominal distances, per-variant hits and first change per place.
`start` identifies the package, state and scene. Each structure carries
the source declaration and a separate assumed pose when folded.

Omit `--check-pairs` for just the requested headings. With that flag
`pairs.json` records the 25 axes, counts per variant and indices of
every reversed or indeterminate pair. Azimuth zero leans the handle
toward anterior in the plane normal to the corridor. The first reversing
pair gets its own `first-reversal.json` and `first-reversal.md`.
The private originals are under `09/comparison`. The command above
reproduced them under `09/grid` on the
[owner's drive](../local-storage-ledger.md).

## What is measured

1. [Sample the outline](../../src/resectionlab/reach_outline.py).
   Consider labelled tumour rim centres below the opening, in array
   order and at least 3 mm apart. Check bone back along the corridor
   in 0.5 mm steps for 90 mm. Authored flaps keep their original
   registration, excluding body-owned cells from the bone shadow.
   A field cut into an intact grid uses retained bone for the shadow.
   The inward normal is rounded to three decimals before normalisation
   for the original registration. Every intersection uses retained
   4 × 4 × 4 cell masks, including bodies at their posed locations.
2. Check the historical standing count first with `--survey`.
   At the target pose, the native catalogue's working-space rows use a
   0.7 mm allowance and 0.22 mm thin probe floor. The flap measurement
   uses the flat tube at saved two-decimal coordinates. On 1,502 points
   and 25 directions, **327 straight, 827 only leaned and 348 from none**
   match the [December 25 split](34-accessibility-demonstrated-physically-x2.md).
   With no flaps the counts are 564, 865 and 73. Posed flaps intersect
   601 straight ways, closing 237 that were open before.
3. The original tube's inscribed row started one radius inside the tube.
   A private measurement with that convention replicated every one of
   37,550 archived stationary obstruction lists. The present
   [working-space query](../../src/resectionlab/physics_clearance.py)
   closes the gap at the tube joint. It found 19 additional contacts
   and five additional blocked poses before the flaps. One binary
   result differs after the flaps, with the same three-way split.
   The fast standing check matched all 37,550 current results.
4. The displayed [access calculation](../../src/resectionlab/reach_geometry.py)
   follows the complete translation in from outside, with **zero
   penetration allowance**. The [native contact solids](../../src/resectionlab/physics/contact.cpp)
   include the handle, replace working covers with exact flat ends and
   treat the Frazier suction mouth as closed for contact, as in the engine.
   For each retained sample, project onto
   the plane normal to the approach. The front of the capsule or flat
   tube there gives the exact first translation reaching that sample.
   Take the earliest contact across all parts and structures. The distal
   3 mm count as the tip. A shaft or handle can intercept an obstacle
   before the tip. This is why the full sweep and the standing counts
   answer different questions.
5. Test the vein, artery and angiographic vessel estimates separately.
   v3e2 adds two estimated cortical veins. Grow or erode each retained
   label by balls of 1 and 2 mm in physical cell-centre distance.
   Include the nominal model and simultaneous changes at all four
   offsets, giving 17 and 25 variants. Shells of each label enter once.
   A change in another label never deletes an obstacle. Growth can
   overlap other labels including the target. The original masks keep
   their cuts. The assumed dura, sinus roof and posed flaps remain
   fixed. No package, live tool, world or replay state is edited.

## Interpretation and checks

Shrinking by 2 mm erases the angiographic label in both starts and
both small cortical vein labels on v3e2. These are stress tests of the
estimate. They give no evidence of absence. Tracts, functional effects,
perfusion and vessel completeness remain UNKNOWN. If a declared vessel
has no retained support or lacks provenance, even a path without an
intercept is UNKNOWN. An assumed roof cannot supply that evidence.
The reader of the angiography still needs to decide which enhancing structures are
vessels, their continuity, the location and uncertainty of each boundary,
and whether smaller or bridging branches are missing. The assumed sinus
roof and flap positions need separate review.

For both preparations an independent erosion and dilation agreed cell
for cell with every single-label envelope. An independent 250 mm sweep
using the [G19 reader](../../src/resectionlab/surface_agreement.py)
agreed on all 108 sampled original paths, including the first label,
pose, tip or shaft and distance to the reporting precision. The original
C1 straight intercept was 5.559 mm short. At the six trial candidates
the check also sampled eight lateral displacements of 0.45 mm. The
three chosen for live visits kept their respective first obstacles or
absence of an obstacle in all eight. Package hashes and the read-only
world digests were unchanged. See each field's `checks.json`.

Run [synthetic geometry and sidecar checks](../../tests/test_sandbox_reach.py)
with `.venv/bin/python -m pytest tests/test_sandbox_reach.py -q`.
The [desktop checks](../../desktop/tests/sandbox-reach.test.mjs) cover
selection, occlusion and reversal wording. For real interaction build the
desktop and run the [hidden check](../../scripts/sandbox_reach_check.py)
on the original package and its matching source surfaces.

```sh
.venv/bin/python scripts/dev_job.py run --kind capture --wait --name reach-window -- \
  .venv/bin/python scripts/sandbox_reach_check.py --output "$CHECK"
```

The [driver](../../desktop/electron/live-reach-map.cjs) saves the straight
direction, turns the inactive instrument with Shift and the arrows, reads
the resulting map, picks points and returns. It then resets before each
physical trial. Use `--panel-only` to omit the trials, `--size 1050x720`
or `--size 1440x900` for one window. The driver checks the real paused
and accepted angles, linked scan cursor and restored view. It compares
the repeated IPC result with the first map before resuming.

Use `--lean -0.14270014 -0.21802602 -0.96545395` with `--panel-only`
to aim at the first December 13 reversal. Here the panel shows **A
current** for the lean and **B saved** for straight, the opposite column
order from the registered table. Normal steering and the original tool's
unrounded orientation can change which sites are just reachable. Read
the actual axes in the saved map.

On the compact hidden desktop (`09/ui6`) the accepted headings were
20.145° apart. The panel led with **The order reverses with Vein −2 mm**.
The lean reached 268 places and straight reached 203 on the original
model. With the vein shrunk, the counts were 379 and 409. At 594 sites
at least one answer depended on vessel size. The first request took
1.215 s including IPC. The cached repeat took 10.5 ms. The 643-tick
recording replayed byte for byte with the CUSA inactive and unchanged
material masks. The nominal counts differ slightly from the exact
20° calculation because the controls reached a different heading.

At 1440 × 900 (`09/reversalWide`) the controls reached 20.439°.
The same change in estimated vein size reversed the order. Counts went
from 264 versus 203 to 370 versus 409, with 589 sensitive places. The
two calls took 1.076 s and 9.0 ms including IPC. All 12 interaction
checks passed and the 648-tick recording replayed exactly. Both checks
used the map only, with the tool off.

### Check the first contact

The three places are fixed in advance on the registered grid. The driver
lines the shaft up in air, then advances in 75 ms key presses until the
first reported stiff stop or arrival. Only the target coordinates and
heading guide the motion. The predicted distance never controls a press.
At a named contact the driver stops and waits for the accepted hand.
If the same inactive contact has exactly zero force at rest, it records
the unloaded reading and tries one more 75 ms press. It never repeats
that press, and never requests it on an unknown or positive force.
The unpowered CUSA must approach within 1 mm laterally. For arrival the
tip must finish within 2 mm with no stiff reaction. For an obstruction
the first published stop and the settled hand must agree on the
instrument part and structure within 1 mm of the predicted distance.
The settled stop must have positive force. A nearby label without load
gives no credit.

The [independent replay](../../scripts/sandbox_reach_check.py) checks
the first stiff contact on the native tick stream, including ticks
between displayed poses. It checks the witness label, tip or shaft and
distance both at first contact and at first positive force. The
[force contract](../episode-stream-contract.md) allows the first
force to be UNKNOWN while the tool is moving. A later load against a
different structure fails the check. The replay counts active ticks
and overloads and compares
the initial and final removal masks, the recorded digest and the actual
bytes of `final.bin`. The output includes `reach.json`, `result.json`,
`replayed.json`, the native recordings and the hidden app captures.

An earlier test at place 1,053 kept advancing until progress ceased.
It met the estimated vein with the tip, slid past the edge and finished
0.71 mm from the point with the shaft against the vein. That run
(`09/ui4`) failed. A displacement along a loaded vessel can give a
different final position from the first rigid contact. The new check
retains both readings.

Stopping at the first touch alone also left an ambiguity. In the two
trials without a confirming press (`09/ui7` and `09/ui8`), the first
vein contact at 1,053 was 9.332 and 9.333 mm short. Force was UNKNOWN.
The same tip carried 0.78 and 0.55 N respectively after a further
11 and 6 ticks. At 848, the sensitive point, the tip touched the vein
7.398 and 7.333 mm short and the reaction stayed at zero. Neither trial
verified resistance at 848. Both sessions reached 1,131 without a stiff
stop, though the compact approach recorded a simulated overload. All
11,861 ticks across the eight recordings replayed exactly, with no
power or removal. Reaching the coordinates gives no assurance about
loads in soft tissue.

### Three physical checks at both window sizes

All six visits agreed with the map on the December 13 start. The actual
instrument was the **inactive CUSA in the simulator**, steered with
the keyboard along the saved straight direction. Each trial started
from the same native baseline. The two blocked locations met the
**estimated vein at the tip**. At 848, shrinking that estimate by 2 mm
changes the prediction to reachable. The physical test used the original
vessel label. No package or simulator geometry was changed to test an
alternative outline.

Distances are in mm from the registered target. First touch comes from
the native tick stream. The end distance and load come from the settled
hand. The load column gives the simulated stiff reaction. A zero there
can coexist with a soft-tissue reaction.

| Width | Place | Prediction | First stiff touch | End distance | Lateral error | Load N |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 1050 | 1,131 | Reaches in every variant | None | 0.460 | 0.101 | 0 |
| 1050 | 1,053 | Blocked in every variant · 9.375 | 9.333 | 9.333 | 0.239 | 0.012 |
| 1050 | 848 | Sensitive · 7.375 | 7.339 | 7.331 | 0.143 | 0.235 |
| 1440 | 1,131 | Reaches in every variant | None | 0.706 | 0.101 | 0 |
| 1440 | 1,053 | Blocked in every variant · 9.375 | 9.333 | 9.331 | 0.331 | 0.549 |
| 1440 | 848 | Sensitive · 7.375 | 7.333 | 7.330 | 0.024 | 0.494 |

At 1,053 the force was UNKNOWN at first contact and became positive
after 1 and 6 ticks respectively. At 848 the first reaction was zero.
After 5 and 7 ticks it was positive at the same tip and label. No extra
press was necessary in either run. The eight recordings, including the
two panel visits, replayed to the exact final bytes over 11,580 ticks.
The initial and final edit masks matched. The CUSA had zero active
ticks and no overload event in these recordings.

Both panels passed all 12 interface checks, including selection on the
3D outline, linked MRI sections, clipping the front, comparison of the
cached result and restoring the cursor and camera. The two requests
took 1.045 s at 1050 × 720 and 1.436 s at 1440 × 900 including IPC.
Repeating them took 9.6 and 17.6 ms respectively. In both captures
the accepted directions gave 6 places in common, 25 only on the current
lean, 197 only on the saved direction, 1,274 on neither and 327 sensitive.
The [registered comparison](#preselected-comparison) uses the specified
vectors before the effects of keyboard steering. The [private receipts](../local-storage-ledger.md)
are under `09/ui9` and `09/ui10`.
