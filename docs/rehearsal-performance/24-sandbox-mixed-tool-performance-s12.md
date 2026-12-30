# Rehearsal performance · Sandbox mixed-tool performance (S12, December 19)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Sandbox mixed-tool performance (S12, December 19)

The target remains 40 Hz within 1% in every active 10 s, tick p95
≤25 ms, ≥30 completed frames/s, and p95 below 100 ms from input to a
visible physical response. Count outstanding debt, unexplained inputs,
stale frames, pose and field disagreements, per-process growth, total
footprint and warmed Reset separately. Run the same prepared start with
the default native world and solver 1. No law override or rebaseline.

**Implementation.** On arm64, each pair of independent rows of a
double-precision block shares its loads. Each component keeps its
original product and sum order. The terminal triangular solve uses
disjoint slices of the existing smoother scratch and processes one
node's three coordinates together. The worker pool acknowledges
completed chunks once per worker, separates contended counters and
parks between bursts. Neither the contact rounds nor the CG stopping
criteria change. The single-piece embedding shortcut only applies
when a nonempty element has exactly one possible owner. Split elements
still search the retained samples.

Contact transforms samples directly into the destination, walks saved
planes in cell and sample order and sizes the face vectors before
appending. Consecutive puncture rows for a cell and tool reuse the
same sample distances until the next change of cell or tool. Heat
stores six neighbour bits and a validity bit on existing thermal
entries. A grid edit invalidates its centre and neighbours. Overflow,
large edits and restore take the cold path. Damage updates merge the
ordered maps. The heat, dose, injury and removal calculations keep the
original order.

The publisher retains one static view, keeps a sequence anchor and
pending mail, and releases translated goal bookkeeping after emitting
the complete frame. It joins typed columns into each section and
combines the pose and field in the final packet allocation. The ordered
consumer can adopt detached FULL columns. Later keyed merges allocate
their own columns. This leaves the install credit, geometry dependency
and GPU fence contracts intact.

Compare to the original kernels by setting
`RESECTIONLAB_REFERENCE_PATHS` to
`soft-scalar-kernels,soft-search-single-piece,pool-per-task-completion,pool-yield,contact-copy-samples,cutting-per-row-puncture,cutting-scan-heat,fluid-damage-lookup`.
To isolate dense constraint assembly, use `soft-serial-ranks` alone.
At 96 or more ranks with multiple workers, each fine block row and
each coarse matrix has a single writer, with terms in original order.
Free directional ranks share one projection across the three axes.
The serial path also restores the original per-axis projection.
Run `pytest tests/test_physics_soft.py -k dense_contact_rank` for
snapshot, displacement and solver comparisons across a slit.
For smooth bone, `bone-clear-placements` drops all cached sample
placements after any edit of bone or its cover. A cut confined to
the cover otherwise drops only cells that used a valid cover height.
Bone edits, restores and journal overflow still invalidate every cell.
Among those it drops only the ones near the cut; `bone-cover-placements`
drops them all. A blunt tool pressed on bone is probed at tens of places
a tick: only the samples that can reach it are asked, and a clearance
that a lower bound settles is not worked out (`contact-full-admissible`
restores both). A blunt edge asks only the cells beside a layer that
parts (`cutting-whole-gather`). Run `pytest
tests/test_physics_bone_surface.py -k probed_only` to compare them.
Run `pytest tests/test_physics_bone_surface.py -k cover_cut_only` to
compare each snapshot through cutting and restore, with and without cover.
The Python controls are `episode-copy-fields,episode-retain-mail`.
Use `scripts/native_tick_trace.py RECORDING --replay --workers 4 --out REPORT.json`
on each of the six S11 inputs, and `--native` on the prepared package
for the independent thread trace. Keep all heavy jobs serial through
`scripts/dev_job.py`.

**App protocol.** With the built desktop, a warmed prepared package
in `PACKAGE`, and a fresh `OUT` per run, use the following command at
each size. Set `SIZE` to `1440x900` and `1050x720` in turn.

```sh
export RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1
export RESSECTIONLAB_STATE_STREAM=1 RESSECTIONLAB_EPISODE_LATENCY=1
export RESSECTIONLAB_SOURCE_SURFACE_DIRS="$(dirname "$PACKAGE")"
desktop/node_modules/.bin/electron desktop/electron/verify-live-practice.cjs \
  "$PACKAGE" "$OUT" --sandbox --session --stepping r3-40 --size "$SIZE" \
  --duration 600 --seed 20261203 --mixed-session
node desktop/scripts/summarize-live-practice.mjs --text "$OUT"
```

The mixed run keeps the existing programme and deferred Resets. After
the first pause and resume it selects the cranial drill through the tray,
probes the accepted shaft line, presses W unpowered, and powers the
feed at the observed limit. One further approach is allowed after the
next cycle if the first did not reach the drive step. Check the evidence
for a force stop, rotary removal and both liquid operations. A ray
through a bone surface identifies the approach. The removal counts
do not label the removed material. Irrigation alone cannot establish
bleeding. Use `--reset-cycles 10 --duration 2700` in place of `--mixed-session` for the
warm-up and ten counted cycles of cut, hold and Reset ([how the gate is read](15-native-real-time-defects-s4.md)). Record motion separately
with `--record` and exclude those runs from timing.

Add `--contact-steps` to the mixed run for the contact clocks (R2,
December 21). Every native session withdraws the cutter, brings the
retractor beside the cut and presses W until the hand card says the tissue
pushes back (5 mN), trying other places when it stops on something stiff
(`holds[].tried[].places`; each `press.settled` pairs the card with the
engine's forces 0.6 s after the push). It takes the hold and brings the cutter back.
With this option the left hand then gives 20 steers under that load, before
G: moving a placed tool takes it back into the hand, which ended every hold
of the December 21 sessions here. The hold-cut step then goes on for
30 s of deeper CUSA strokes beside the retractor. `contactSteps` records
the steers and the loaded cut's strokes and seconds, `holdLoads` the placed
blade's reaction around every stroke, and `refusedStrokes` the lines the
engine refused. A hold with no load fails step c.
The run also keeps four stills in `contactStills`: the first wet field
after irrigation, the first loaded cut, the first bleeding step and the
end. Each still records the view mode, the camera, the tool tips' projections,
the fluid bodies (cells and their id range, volume, level, blood share) and
the wounds. A still taken in a cut inspection is repeated in the working view.
A cut counts as loaded only while the hold was actually kept (`holdLoads`).

When the hand card refuses a cut (for example "a vessel blocks the cutter"),
the harness does what an operator does: it draws the tip back 2 mm, moves it
1.5 mm and then 3 mm to a side inside the cavity with the arrow keys, and asks
again. It does the same when a cut took nothing (`closedLines`). Refusals are
read from the card. In `--operation` a cut took something when the card says so
("Removed about N mm³ of tissue", N at least 1); the engine's counts stay in the row
and decide nothing. In every other session any engine effect row counts. `vesselLimits` keeps the card's words, the place
and what became of each line a vessel closed; the vessel is never forced.

A cutting step that removed nothing, or any step that was blocked, fails the
run (`passed` in `live.json`), also when the same step worked in another cycle.
The bleeding step takes its vessel from the scene's table, which no user can
see: its row is marked as a privileged check and is not an operator's action.

**Prepared extraction attempt (E1, unaudited development evidence only).** In a hidden
1050 × 720 prepared Sandbox session with a CUSA at standoff, add
`--session --steps x --extract-pixel X,Y --duration 240 --record` to
`verify-live-practice.cjs START OUT --sandbox --stepping r3-40 --size 1050x720`.
Choose a visible point after the microscope turn. Set `RESECTIONLAB_NATIVE_GRIP=2`,
`RESECTIONLAB_NATIVE_SEPARATION=2` and `RESECTIONLAB_NATIVE_RECORD_DIR` before launch.
`stepExtraction` in `live-sandbox-session.cjs` uses the drawn field and hand cards.
During the initial cut, debulking rows and trench passes, a right-hand stop at or above 0.1 N or a stop with
unresolved force ends that pass. The same reading blocks the recovery sweep under the ridge.
Check the [card reader](../../desktop/electron/live-card-stop.cjs) with
`node --test desktop/electron/live-card-stop.test.cjs` from the repository root.
`--cut-only` ends after aspiration and `--grip-only` tries a short pull on the uncut field.
`--test-pull` includes the CUSA pass and ends with an in-place release after the short pull.
The `--extraction-take` take leaves the base for the loaded pull, stopping the trench on a normal-tissue word or after three layers. Its additional stills come from decoding the movie to avoid stalls from PNG capture.
After G, allow the 4 mm stroke at 2 mm/s to finish before checking for a hold.
With `--debulk-minute` the operator attempts a minute of straight CUSA rows between visible olive endpoints before changing tools, at the 5 mm/s key speed, both powers 0.5 and 0.6 mm per layer. Stop early on a missing tumour response or a normal layer. The recorded elapsed time includes the card readings.
Add `--recover` to keep the close view during the initial lift, zoom out progressively near the rim, and look for a new purchase on an empty hand card during pickup or lift. The operator rolls the tool and points at the middle of the largest nearby olive patch. A second attempt changes inclination and aims shallower. The card cannot distinguish a new bite of attached tissue from a regrasp of the same piece. Verify identity in the native recording.
Each extraction probe and pointed F first requires a tissue-coloured centre and four neighbouring pixels in the composited app capture. Check the actual pixels and `extraction.picks` alongside each recorded pointer. No opaque shaft or label is a permitted target. Before a powered advance or turn, an explicit refusal on the working hand card aborts the cut. The wheel changes the view in equal steps over at least 4.5 s. The four lateral moves total 33 mm at nominal speed.
With `--lump HX,HY,LAPS,DZ,OPEN,GRAB[,OX,OY]` (and `--extraction-take --recover`) the operator cuts first: a square trench round the pointed place, power off as soon as the card names a stop, then forceps OPEN mm wide over the lump and G. It stops when the card no longer says that the jaws grip. `--cap LAYERS,HX,HY` first aspirates the layers above the lump in rows, `--to-tumour` goes on until the picture shows the olive tumour face there, `--feel` touches the place unpowered first, `--revisit` ends with the other hand's suction in the cavity. `--let-go RIGHT,UP,PAN` moves the camera PAN px across, points at uncovered bone there and lets the piece go 3 mm above it. `--two-hands` keeps the cutter in the right hand and takes the lump with forceps in the left.
For the other order, `--free-first` tries a short trench and a basal crossing between
the visible ends of the cut strip before the exchange. Verify actual detachment in replay.
With `--under-load` the second hand tries to cut at the exposed lip during the hold and the operator continues through withdrawal if the card still says it holds.
In recovery mode, the first order aims the left CUSA at the visible side of the patch under traction. The free-first order makes up to six trench passes and a tilted basal return on the last one. A slip can trigger regrasp in either order. These controls do not certify that the supporting connection was cut or a free piece was picked up.
The optional pixel suffix `X,Y,side,depth,jaws` sets the path width, depth and jaw opening
in mm (defaults 0, 1.8, 7). The point probe advances in steps of at most 0.6 mm while
the card still names tumour. Aim the jaws at the nearby green edge with the cutter withdrawn.
Score from the recorded commands, state and film. The harness cannot certify extraction.

**One continuous operation (`--operation`, December 23).** Replace
`--mixed-session` with `--operation` and use `--duration 180`. The run has no
Reset, no bone and no vessel chosen from the scene. In order: idle; the working
view is brought about 1.8 times closer once (Navigate, the wheel, Operate) and
then stays where it is; the CUSA is pointed at exposed cortex, as far from the
drawn vein and dura as the view shows and with 8 mm of cortex above it that
does not fall away over the edge of the gyrus, and cuts a trough there, six rows
1.6 mm apart with side-to-side sweeps of 2 mm (site A). Each row lies where the picture of the uncut strip shows soft tissue and no vessel, dura, bone or
flap within 1.5 mm of the line the shaft will take, at the end away from the wall drawn aside first, which has to carry the hold. (Runs through opv2 swept
8 mm about A in every row; with the flaps solid those rows ran into the folded dura.) The retractor's handle is leaned
10° below the line of sight and turned straight at the eye (Shift and the arrows); through cp8 it was leaned 40° up first and lowered from there, and at
1440 × 900 came against the folded scalp. Where the picture shows that it does not turn there it is lowered to 20° below the line of sight and turned again; where the card names scalp or bone against the shaft on the way in,
the other wall is tried (the folded scalp is outside the pane at this zoom; an operator sees it in the opening view before zooming in).
A timed run or a film starts with the rows and the way that held. The 2 mm and the lean below the line of sight were chosen from trials on recordings of
this exposure; everything the driver decides during the run it reads from the picture, the drawn handle and the card. The blade, its tip under the trough's middle, is rolled with E
until its face lies along the trough's long wall. Its line is moved by the shortest step in the view, at most 2 mm across the
trough and 1.5 mm along it, that keeps every vessel, dura, bone or flap drawn before the first cut 0.75 mm clear of the blade's outline
(the arrow keys place it to 0.4 mm, the picture was read every 0.55 mm; the margin was checked in replay on this exposure, where 0.5 to 1.25 mm did equally
well). A blade the card says is stopped, whatever it names, more than 1.5 mm short is drawn back and tried beside that line. It goes in with W, draws that
wall aside with the left arrow until the card names a stop, is let back in 0.3 mm
presses until the card gives no stop force in newtons (let back below the 0.01 N the hold must carry, it is drawn by one such press
and let back again, three times at most), and is held there with G (a
retractor that carries tissue is held where it stands); at least 60 s of CUSA cuts in the opening beside the loaded hold; the hold
released, the blade eased back the way it was drawn and withdrawn, and the
tissue watched for 6 s; CUSA, suction and CUSA again in the right hand; site B
(5 to 16 mm away, further down the strip); the return to A, where F takes a site
up to several millimetres beside the pixel in a deep cavity, so the arrow keys steer the
tip back over A, within 3 mm as in the cycles, and a deeper
cut; then late cavity work until the duration ends. Step d fails when the hold
is lost during the loaded cuts, or when the hand card's volumes add up to less
than 10 mm³ removed under it. `contactStills` keeps the working view before the
load, under it, after the release, on the return and at the end; each waits for
a current full-resolution frame and says whether it got one. `release.surface`
follows the displayed surface where the blade pressed. Every place is a pixel
of the working view (`visiblePlace`). What happens next is decided by what an operator sees: the hand
card's words, the drawn surfaces (the bed below) and how far the tool in view has
moved and turned, read from the last drawn frame. Uncut tumour is drawn like cortex, so
the driver does not tell them apart either. It looks for a place only with the cutter withdrawn by
its own button, since its surface picks see through an instrument. The engine's forces, contact flags,
counts and answers are kept to check the run (`readings` in the record names both kinds). A cutter stopped against something on its
way is withdrawn and pointed at the same place once more, as its card says, and then
2 mm beside it.
No step ends by the clock alone: a move ends when the tool in view has gone its
distance or its card says what stops it, a cut when the card says it took 1 mm³, and
the loaded cuts go on past 60 s until the card has counted the 10 mm³ (120 s at
most). The time the cutter is out of the field for a look is left out of the 60 s, not of the 120 s; fewer than 60 s fail the step. Every run below through fl43 asked for 30 s; cp4 and the runs from op44 on asked for 60 s, and
only those compare in length with the earlier 60 s workload. The cutter is pointed at cut tissue in sight under the hold, and anew after a stroke that
took nothing, on 11 × 11 rays 1 mm apart, where no vessel, dura, bone or flap in that picture comes within 1.5 mm of the line
the shaft will take (what the picture does not show it cannot rule out). Bring goes to the nearest registered site, up to 4.2 mm
beside it in an opened trough, so where the card gives that distance the arrow keys steer the tip back over the place pointed at, after S has drawn it back 3 mm
where the card reads a stop on arrival (a stopped tool's arrow presses end at once).
A hold that carries its load but uncovers less than the 3 mm² below is let go and the picture read again: a shelf (tissue
left less than 2 mm deep between deeper cut faces above and below it) is cut away and the same wall drawn once more, against
the bed as it is after that cut. A second failure is the step's. The hold is judged after G, by the load the card reads on it (0.01 N) and by
the picture: at least 3 mm² more of the bed in sight than before the blade. A hold
that fails either is let go and the opposite wall tried; if that fails too, step c fails.
A slow machine makes the run up to 180 s longer than its duration, not shorter.

It runs in three ways with the same steps and inputs, and `runKind` in the
summary says which. The **verification** run, as above, looks for its places
with ray picks, keeps the stills and reads the bed (about 3 s each; the picture
stands still meanwhile): on a 29 × 29 grid of rays about 0.55 mm apart round the
trough, the cut faces drawn more than 2 mm behind the uncut surface, without
those the retractor hides (`bedInView`, also in each of `contactStills`). In the stills after the loaded cuts, after
release, on the return and at the end the bed is read through the cutter: a check, not what the operator sees at that moment. The other two add
`--places-from VERIFICATION_RUN/live.json`: the operator's own earlier choice of
places and of the side the wall was drawn to, made in that run from the card and the
picture. They repeat that operation without stills, whole-state reads or a reading of the bed; their only ray picks are the small looks before loaded cuts (longest frame gap 47 ms in t39). With `--record` or the
native recording that is a **film** run; with neither it is the **timed** run,
and only its rate, backlog, frame, latency and memory rows count.

PTNT_9458 verification on native `ca12e3ed` at 1050 × 720 unless marked. Bed area is in mm² and load is the soft tissue reaction on the placed blade. Before op33, site B left the view at 3.1× zoom (op29, step f failed), and the blade missed the trough or failed to expose it (op30–32, step c failed). In op32 G drove the blade farther in.

| Run | Steps | Bed before → held → after the loaded cuts → 6 s after release | Load on the hold | What differed |
| --- | --- | --- | --- | --- |
| op28 | 9 of 9 | 12.6 → 19.9 → 24.9 → 20.8 | 9.9 → 8.5 mN | G still drove the blade on |
| op33 | 9 of 9 | 12.3 → 22.1 → 24.0 → 14.5 | 15 → 13 mN | the rules above; the retractor was drawn about three times too wide |
| op34 | 9 of 9 | 14.2 → 20.5 → 24.0 → 17.3 | 13 → 11 mN | the rules above |
| op35 | 9 of 9 | 14.8 → 22.7 → 24.3 → 19.2 | 13 → 12 mN | the rules above |
| op36 | 9 of 9 | 11.2 → 19.9 → 23.3 → 14.8 | 13 → 12 mN | the rules above, at 1440 × 900 |

In op33–36 the hold exposed another 6.3–9.8 mm² of deep bed (1.4–1.8×) in all four trials, with partial recovery within 6 s of release. Backing off 1 mm too far closed the wall.
Film and timed runs do not measure the bed. On the first attempt at op35 the driver released a good hold because a stationary tool sent no field update to the card. The card now reads the accepted pose and the driver no longer waits for it.
Both films completed all nine steps. See `testcases/outputs/sandbox-20261222/l1/runs/fl36/session.mp4` (op35 places, second attempt, operation ends at 3:16) and `runs/fl37/session.mp4` beside it (op36 places, 1440 × 900, first attempt).

On native `d1a0df2c` (failure revision 7), at 1050 × 720 unless said. Timed and film runs read no bed. The
machine was shared in every run but cp4-timed, so no other rate here counts:

| Run | Driver | Steps | Bed before → held → after cuts → 6 s after release | Load on the hold | Removed under it |
| --- | --- | --- | --- | --- | --- |
| cp2-verify | Bring only | c, d, r failed: the blade stopped 1.0 mm short on something stiff, not yet named | 16.1 → 6.9 | none | – |
| cp3-verify | Bring only | 9 of 9 | 13.6 → 20.2 → 20.5 → 14.5 | 9.2 → 7.1 mN | 30.3 mm³ |
| cp3-timed | Bring only | d failed: Bring stood 3.9 mm beside the place | – | 11.5 → 9.1 mN | 1.8 mm³ in 94 s |
| cp3-film | Bring only | 9 of 9 | – | 9.9 → 7.9 mN | 39.3 mm³ |
| op38 | points in sight | 9 of 9 | 16.7 → 23.0 → 26.5 → 18.3 | 9.2 → 8.2 mN | 36.3 mm³ |
| t39, timed | points in sight | 9 of 9 | – | 10.1 → 8.8 mN | 33.3 mm³ |
| fl40, film | points in sight | 9 of 9, refused on looking: the cutter hollowed the wall from outside the trough | – | 12.0 → 10.2 mN | 15.2 mm³ |
| op41 | and steers back | c, d, r failed: the held bed gained 2.2 mm², then no load on the opposite wall | 14.8 → 17.0 | none kept | – |
| t42, timed | and steers back | 9 of 9 | – | 10.7 → 9.1 mN | 19.3 mm³ |
| fl43, film | and steers back | 9 of 9 | – | 12.1 → 10.5 mN | 36.7 mm³ |
| cp4-verify | Bring only, 60 s | 9 of 9 | 17.0 → 23.6 → 26.5 → 21.1 | 8.9 → 7.5 mN | 78.1 mm³ |
| cp4-timed | Bring only, 60 s | 9 of 9 | – | 9.3 → 7.2 mN | 54.5 mm³ |
| cp4-film | Bring only, 60 s | 9 of 9 | – | 11.6 → 9.1 mN | 72.7 mm³ |
| cp4-verify1440, 1440 × 900 | Bring only, 60 s | 9 of 9 | 11.5 → 22.4 → 21.4 → 15.1 | 9.4 → 7.6 mN | 56.1 mm³ |
| cp4-film1440, 1440 × 900 | Bring only, 60 s | 9 of 9 | – | 10.9 → 8.5 mN | 70.7 mm³ |
| op44 | and steers back, 60 s | 9 of 9 | 14.8 → 22.7 → 21.4 → 18.0 | 8.5 → 7.1 mN | 42.2 mm³ |
| t45, timed | and steers back, 60 s | c, d, r failed: let back off a vessel, the hold read 0.009 N | – | none kept | – |
| fl46, film | and steers back, 60 s | 9 of 9 | – | 10.7 → 8.7 mN | 68.3 mm³ |
| op47 | the rules above, 60 s | 9 of 9 | 14.8 → 22.7 → 22.1 → 19.2 | 11.8 → 10.0 mN | 63.9 mm³ |
| t48, timed | the rules above, 60 s | 9 of 9 | – | 9.4 → 7.1 mN | 55.3 mm³ |
| fl49, film | the rules above, 60 s | 9 of 9 | – | 9.7 → 8.0 mN | 60.1 mm³ |

The same driver on native `a511a20e` (same laws, faster loose-piece step), 60 s:

| Run | Steps | Bed before → held → after cuts → 6 s after release | Load on the hold | Removed under it |
| --- | --- | --- | --- | --- |
| cp5-verify | 9 of 9 | 13.6 → 18.0 → 18.0 → 14.8 | 9.7 → 8.5 mN | 61.3 mm³ |
| cp5-timed | f failed: a stroke at B took 25 mm³ without clearing one whole cell, was read as nothing, and the search for another line ended 14 mm away | – | 11.6 → 9.3 mN | 52.4 mm³ |
| cp5b-timed | 9 of 9 | – | 10.8 → 8.7 mN | 54.4 mm³ |
| cp5-film | 9 of 9 | – | 10.6 → 8.7 mN | 64.5 mm³ |
| cp5-verify1440, 1440 × 900 | 9 of 9 | 14.8 → 24.5 → 23.9 → 17.8 | 12.3 → 10.4 mN | 50.4 mm³ |
| cp5-film1440, 1440 × 900 | 9 of 9 | – | 10.4 → 7.3 mN | 42.6 mm³ |

The rules above for what the driver may read, the cut rule among them, are newer than these runs. Of their 89 strokes the cut
rule counts 82, that 25 mm³ stroke included; on the other seven the card says 0.9 mm³ or less, or that nothing happened.

The driver that reads only what an operator sees, 60 s, 1050 × 720. From opv2 on the folded scalp, dura and bone flaps stop a tool:

| Run | Steps, with the card's words where one failed | Bed before → held → after cuts → 6 s after release | Load on the hold | Removed under it |
| --- | --- | --- | --- | --- |
| opv1, `a511a20e`, flaps not solid | 9 of 9 | 13.1 → 18.8 → 19.1 → 16.3 | 12.7 mN at its start | 49.6 mm³ |
| opv2, `e20c4b71` | c, d failed: "galea against the shaft" at 40° and 30°; at 20°, handle to the side, "loaded, but it does not open the bed"; other wall, no load on the card | 7.5 → 3.4, other wall 8.4 | none kept | – (one stroke, 5.2 mm³) |
| opv3, `e20c4b71`, rows inside the strip | c, d failed: "Stopped on Subcutaneous tissue and galea against the shaft" at each height; f failed: "Cannot cut here" on nine lines within 3 mm of B | 7.2, no hold | none kept | – (one stroke, 7.7 mm³) |
| opv4, `fd249526`, driver of opv3 | c, d failed: handle at the eye, "loaded, but it does not open the bed" (0.02 N); other wall, no load on the card. f, k failed: "Cannot cut here"; g failed: F ended 5.6 mm from A | 2.2 → 3.8, other wall 2.5 | none kept | – (one stroke, 7.4 mm³) |
| cp6-verify, `fd249526` | c, d failed: "stopped on Vein at the tip" 0.2 mm in, then "no load on the card" on both walls | 5.0 → 0.6, other wall 5.0 | none kept | – (one stroke, 7.8 mm³) |
| cp6-timed | f failed: "Cannot cut here" | – | 10.6 → 8.7 mN | 47 mm³ in 61.5 s |
| cp6-film | 9 of 9 | – | 14.0 → 11.4 mN | 51.3 mm³ in 64.2 s |
| cp6-verify1440, 1440 × 900 | c, d failed: "galea against the shaft"; other wall, Bring stopped 4 mm short on dura and galea | 7.5, no hold | none kept | – (one stroke, 4 mm³) |
| cp6-film1440, 1440 × 900 | 9 of 9 | – | 8.3 → 7.6 mN | 42.2 mm³ in 61.8 s |
| cp6b-timed | c, d, g failed: "no load on the card" on both walls; the way back to A ended 5.5 mm from it | – | none kept | – (one stroke, 9 mm³) |
| cp6c-timed | c, d failed: "no load on the card" on both walls | – | none kept | – (one stroke, 8 mm³) |
| opv5, the reading's mask corrected (`5c51a0c6`) | f failed: "Cannot cut here" | 5.6 → 9.4 → 12.5 → 8.1 | 12.8 → 10.9 mN | 39.3 mm³ in 60.9 s |
| opv5-1440, 1440 × 900 | c, d, g, k failed: "no load on the card" on both walls | 3.0, no hold | none kept | – |
| cp7-1050-verify1 to 3, `eb493522` (contact revision 4) | c, d failed in all three: "no load on the card" on both walls | 6.6 / 4.4 / 3.1, no hold | none kept | – |
| cp7-1050-timed (machine not quiet) | 9 of 9 | – | 11.8 → 10.8 mN | 51.4 mm³ in 61.1 s |
| cp7b-timed (quiet machine) | 9 of 9 | – | 9.3 → 7.9 mN | 46.7 mm³ in 60.0 s |
| cp7-1050-film | c, d failed: "no load on the card" on both walls | – | none kept | – |
| cp7-1440-verify1 to 3, 1440 × 900 | c, d failed in all three: "no load on the card" (two), "galea against the shaft" (one) | 5.4 / 8.1 / 4.2, no hold | none kept | – |
| cp7-1440-film, 1440 × 900 | c, d failed: "galea against the shaft" | – | none kept | – |
| cp8 at 1050 × 720, five runs, `c0261368` (the blade's line kept clear of what is drawn; handle still leaned up first) | 9 of 9 in all five | gains 4.1, 3.4, 5.6 | 10.6 to 14.0 → 9.4 to 11.7 mN | 35 to 51 mm³ in 60 to 65 s |
| cp8 at 1440 × 900, four runs | two 9 of 9; two failed c, d: "no load on the card", "galea against the shaft" | gain 6.3 in the one read | 12.2 and 14.6 → 10.5 and 11.3 mN, or none kept | 37 and 43 mm³, or one stroke |
| cp9 at 1050 × 720, five runs, `9a1d9c3c` (handle turned straight below the line of sight) | 9 of 9 in all five | gains 4.4, 5.7, 3.7 | 10.5 to 12.7 → 8.9 to 10.2 mN | 31 to 54 mm³ in 61 to 65 s |
| of these cp9-1050-timed, the quiet machine | 9 of 9 | – | 12.7 → 10.2 mN | 53.7 mm³ in 62.0 s |
| cp9 at 1440 × 900, four runs | three 9 of 9; one failed c, d: "loaded, but it does not open the bed" | gains 3.0, 3.9 | 9.7 to 14.6 → 9.0 to 11.4 mN, or none kept | 28 to 51 mm³ in 64 to 65 s, or one stroke |
| cp10-1050-verify1, `85ffc195` (the cutter drawn back 3 mm when it arrives stopped) | 9 of 9 | 2.2 → 6.6 → 7.8 → 6.3 | 13.4 → 11.5 mN | 37.8 mm³, 11 strokes |
| cp10-1050-verify2 | c, d failed: "loaded, but it does not open the bed"; other wall, "no load on the card" | 5.0 → 6.9, other wall 5.0 | none kept | – (one stroke) |
| cp10-1050-verify3 | 9 of 9 | 3.8 → 10.3 → 15.0 → 6.3 | 11.5 → 11.1 mN | 52.3 mm³, 11 strokes |
| cp10-1050-timed (machine in use) | 9 of 9 | – | 14.0 → 11.5 mN | 43.6 mm³, 11 strokes |
| cp10-1050-film | f failed: "Cannot cut here" on nine lines within 3 mm of B | – | 11.8 → 10.7 mN | 47.9 mm³, 11 strokes |
| cp10-1440-verify1, 1440 × 900 | 9 of 9 | 2.7 → 8.1 → 10.8 → 9.6 | 11.8 → 10.0 mN | 38.4 mm³, 10 strokes |
| cp10-1440-verify2, 1440 × 900 | c, d failed, in the same words as cp10-1050-verify2 | 3.3 → 3.6, other wall 3.6 | none kept | – (one stroke) |
| cp10-1440-verify3, 1440 × 900 | 9 of 9 | 7.2 → 11.7 → 13.8 → 11.1 | 11.9 → 10.2 mN | 44.4 mm³, 11 strokes |
| cp10-1440-film, 1440 × 900 | 9 of 9 | – | 13.6 → 11.1 mN | 40.1 mm³, 10 strokes |

**On `85ffc195` with native `eb493522`, flaps solid, a loaded hold formed and was kept for a minute, while the other hand cut beside it, in seven of nine runs: four of five at 1050 × 720 and three of four at 1440 × 900 (cp9: five of five and three of four).
In the other two the hold carried 13 and 14 mN and the driver let it go because its own reading of the picture gave less than the 3 mm² asked. The four kept holds that read the bed gained 4.4, 6.5, 5.4 and 4.5 mm². The whole operation, all nine steps, passed in six of nine.** The machine was in use throughout the cp10 set, so its timings are indicative; cp9-1050-timed stays the quiet one.
Every loaded stroke of the set took tissue (the least 0.8 mm³). Before the blade's line was kept clear of the drawn vessels, six of twenty runs held.
Up to opv4 and the cp6 runs the driver left out of its reading what a 3 mm shaft and an 8.5 mm blade would hide; the retractor in contact and in the
picture has a 1 mm shaft and a 5 mm blade. So every bed read with the blade in the field, here and in the tables above, can only be too low (a pass stands, a failure on the bed does not), and the look for a place to cut under the
hold passed over tissue in sight. The driver now takes the shape the page draws. opv3, cp6-verify and cp6-verify1440 kept no load and fail as before.
A timed run or a film counts a hold as formed on its load alone, so opv4's hold, 15 mN, would have passed there.

Four holds replayed and read again in the driver's own view and by its 2 mm rule, on a surface drawn at 0.1 mm, in mm². With the old shape this gives the app's own held values (3.6 for its 3.8, 3.7 for its 3.4):

| Recording | Before → held, old shape | Held, the retractor's shape | Gain | Gain on the driver's grid | Uncut cortex pressed in |
| --- | --- | --- | --- | --- | --- |
| opv4 | 1.5 → 3.6 | 5.6 | 4.1 | 3.7 | 28.6 |
| opv2 | 4.2 → 3.7 | 7.3 | 3.1 | 1.3 | 25.8 |
| cp6-film | 1.3 → 4.5 | 4.9 | 3.6 | 3.1 | 23.1 |
| cp6-film1440 | 3.1 → 4.1 | 5.4 | 2.3 | 1.8 | 15.4 |

The gains lie round the 3 mm² line, and where the 0.55 mm grid happens to fall moves one reading by 0.3 to 0.6 mm² (s.d.), so these holds neither pass nor fail by it. Before the blade the app reads more than this surface
does (2.2 and 7.5 in opv4 and opv2), so its gains may be smaller. The earlier replay reading (opv4 0.2 → 8.0) is withdrawn: its coarser samples closed narrow pits before the load and
showed too much under it. The bed numbers of the replays further down come from the same samples: read their direction, not their size.

The two film recordings, replayed (same digest): over the 3,077 and 3,102 ticks of the hold only soft tissue touches the blade, and no tool goes past the 0.05 mm skin of a flap on any tick of either run.

| Recording | Soft load, min / median / max | Removed under the hold, of it labelled tumour |
| --- | --- | --- |
| cp6-film | 10.3 / 12.0 / 15.3 mN | 51 mm³, 45 % |
| cp6-film1440 | 4.9 / 8.0 / 9.7 mN | 42 mm³, 50 % |

The eight cp10 recordings, replayed whole (same digest). Bed on the 0.1 mm surface with the retractor's shape; "eased" is the blade let back 0.11 mm more and held 2 s:

| Recording | Soft load, min / median / max | Bed before → held → eased | Removed, of it labelled tumour | Cutter leaning on the folded dura |
| --- | --- | --- | --- | --- |
| cp10-1050-verify1 | 9.2 / 12.1 / 16.1 mN | 1.4 → 5.6 → 5.5 | 38 mm³, 46 % | 70 ticks, to 2.0 N |
| cp10-1050-verify2, let go after 4 s | 13.0 / 13.3 / 13.5 mN | 4.3 → 9.0 → 8.7 | – | – |
| cp10-1050-verify3 | 9.0 / 11.2 / 14.4 mN | 2.0 → 7.4 → 7.3 | 52 mm³, 56 % | 96 ticks, to 3.7 N |
| cp10-1050-film | 7.7 / 11.2 / 14.4 mN | 4.8 → 10.9 → 10.6 | 47 mm³, 55 % | 96 ticks, to 5.1 N |
| cp10-1440-verify1 | 7.4 / 10.6 / 13.6 mN | 1.8 → 5.9 → 5.7 | 38 mm³, 45 % | none |
| cp10-1440-verify2, let go after 4 s | 14.0 / 14.3 / 14.6 mN | 1.5 → 4.7 → 4.6 | – | – |
| cp10-1440-verify3 | 8.4 / 10.6 / 14.1 mN | 5.1 → 11.7 → 11.5 | 44 mm³, 56 % | none |
| cp10-1440-film | 8.4 / 11.7 / 15.0 mN | 1.1 → 3.8 → 3.8 | 40 mm³, 52 % | none |

Tissue under the held blade is soft only, no tool goes past the 0.05 mm skin of a flap, and the load never reaches zero. On this surface every hold opened the bed, the two let go by 4.7 and 3.2 mm² (the app read 1.9 and 0.3); the 1440 film's kept hold gained 2.7, under the 3 asked (3.0 on the driver's own ray spacing).
On the other wall the draw met dura and no tissue, as in every run before (with the lean mirrored it carries 2 to 4 mN of tissue before the dura, see the placements below). The draw ends on a stop in all nine runs, at 0.3 to 2.9 N; one or two presses back take that off before G. About half of what is removed under the hold is not labelled tumour.
The cutter does not lean on the held retractor in any of the eight (it did, to 2.7 N, in two cp9 and two cp8 runs). The easing back at the release pushes the blade against the parked cutter in one (cp10-1440-film, 0.25 N for 0.9 s; to 1.8 N in three cp9 runs).

**How far the bed reading can be trusted.** All 22 holds of cp8, cp9 and cp10 that carried the load asked, the three the driver let go included, read again from replays with the depth line at 1.5, 2.0 and 2.5 mm, the rays 0.1, 0.55 (the driver's) and 1 mm apart, the grid shifted half a ray each way, at the start, middle and end of the hold before the first loaded cut.
The spread is what the same reading varies by with no blade at work: the state before the blade read at every shift of the grid, and twice, 90 to 100 ticks apart (settled tissue reads the same).

| Window, bed before → held (mean) | Rays | Lowest gain in a hold, over the holds | Highest gain, over the holds | Gain above zero in every variation | Above the spread too |
| --- | --- | --- | --- | --- | --- |
| 1050 × 720, 12 holds, 3.3 → 8.4 mm² | 0.1 mm | 3.3 to 6.6 | 4.0 to 7.1 | 12 | 12 |
| | 0.55 mm | 2.2 to 5.3 | 4.4 to 9.4 | 12 | 12 |
| | 1 mm | 0.0 to 4.1 | 4.1 to 11.4 | 11 | 5 |
| 1440 × 900, 10 holds, 2.5 → 6.1 mm² | 0.1 mm | 1.8 to 6.2 | 2.7 to 6.9 | 10 | 10 |
| | 0.55 mm | 0.9 to 5.1 | 3.3 to 8.1 | 10 | 8 |
| | 1 mm | −2.1 to 2.1 | 3.1 to 7.2 | 3 | 1 |

At 1050 × 720 the bed in sight, as the driver defines it and at its own ray spacing or finer, opens under every hold by more than the reading's own spread. At 1440 × 900 it opens on average, but that is not shown hold by hold: two of ten do not clear the spread, and the app's own gains, read in seven, differ from these by 2.5 mm² (s.d.) and are 0.3 in two (1.7 at 1050, read in nine, least gain 1.9).
Rays 1 mm apart, each worth 1 mm² of bed, are too coarse to show it at either size. Which of the two readings is right in the holds let go cannot be told, since no picture of them was kept.
About two fifths to three fifths of the mean gain is not new sight: with no depth line at all the cut face in sight grows by 1.4 to 5.1 mm² at 1050 and 0.4 to 4.1 at 1440 (under 1 in five of ten); the rest was in sight before and is pushed past the 2 mm line. A further hold, cp8-1440-verify1, carried 7 mN, was let go, and gains 0.4 here, below zero in some variations.
The camera stands in the same place at both sizes. What differs is the trough: at 1440 the driver lays its rows 0.3 to 0.4 mm lower, the same rows in every run of a size, and the blade follows by as much; that this makes the smaller gain is not proven. So these are repeats at one place in one case, not places of their own.
**With the blade placed as recorded, room for the cutter does not grow; it shrinks.** Of the driver's 121 lines of sight, those that pass its clear-shaft rule, counted by this reader and averaged over the grid shifts, go from 3.9 before the blade to 2.3 under the hold at 1050 and from 2.9 to 1.1 at 1440, down in every one of the 22 holds. The blade stands in front of or beside the places it opens. The driver's own counts under the hold (0 to 5 at 1050, 0 to 2 at 1440) are mostly lower still; it makes none before the blade.

**Where the second instrument fits, by placement of the retractor.** The eight cp10 recordings, replayed under MSVC x64 and measured from the engine's own geometry, with no camera.
A pose is the CUSA's whole solid (flat tip, tube, shaft, handle) with its tip on a place, in one of 25 directions up to 60° from the corridor. It is clear when it reaches no more than 0.7 mm into anything stiff, no more than 0.6 mm into soft tissue where that lies now (tissue within 3 mm of the place left out), and does not touch the retractor.
Places: 175 to 199 a recording on the wall of the slot cut before the retractor, 55 to 72 % of them labelled tumour rim, and 94 to 99 cells of tumour rim within 10 mm of the slot and more than 1.5 mm from what was cut ("margin"). They are carried with the tissue.
Checked by a second program that tests every pose against every material cell (cp10-1050-verify1 and cp10-1440-verify3): at the same limits the two give the same answer on 90,306 of 90,350 poses; 21 of the other 44 are loose crumbs of dura, left out here.
Spread: the same state asked twice gives the same count, one second earlier 0 to 1 poses differ, and the lattice of places shifted by half its spacing moves a net change by 2 to 6 points on average, 14 at most (9 for the recorded holds).

The recorded holds, clear poses of 4,400 to 5,000 asked, first lattice / shifted lattice; the split adds both:

| Recording | Before → held | Lost to the retractor | Lost to moved tissue | Gained from moved tissue |
| --- | --- | --- | --- | --- |
| cp10-1050-verify1 | 505 → 320 / 554 → 393 | 315 | 169 | 138 |
| cp10-1440-verify1 | 451 → 342 / 477 → 318 | 251 | 143 | 126 |
| cp10-1050-verify2 | 588 → 394 / 685 → 456 | 397 | 179 | 153 |
| cp10-1440-verify2 | 547 → 330 / 571 → 312 | 440 | 173 | 137 |
| cp10-1050-verify3 | 500 → 390 / 551 → 407 | 244 | 143 | 133 |
| cp10-1440-verify3 | 596 → 434 / 701 → 462 | 354 | 172 | 125 |
| cp10-1050-film | 549 → 393 / 674 → 464 | 326 | 193 | 153 |
| cp10-1440-film | 380 → 242 / 389 → 257 | 233 | 122 | 85 |

Every recorded hold costs the cutter room, 22 to 45 %, in both lattices, with the tool's edge on the wall instead of its tip, and at every contact tolerance tried.
Before → held → after the loaded cuts → released, first lattice, places that survive the cuts, in the order of the table: 428 → 246 → 278 → 478, 320 → 215 → 244 → 408, 588 → 394 → no cut → 588, 547 → 330 → no cut → 547, 426 → 316 → 346 → 436, 487 → 324 → 360 → 514, 458 → 305 → 338 → 479, 259 → 118 → 155 → 296. Without a cut the release gives back exactly what the hold took; with the cuts it ends higher, because tissue is gone.

The same eight states before the retractor, the blade placed in other ways by the engine's ordinary commands, one thing changed at a time from the recorded placement (shaft 31° from the corridor). Net change of clear poses, mean over the eight with the lowest and highest recording; the other pose columns are means per reading:

| Placement | Net change | Retractor takes | Tissue closes | Tissue gives | Soft load | What ended the draw |
| --- | --- | --- | --- | --- | --- | --- |
| Recorded, driven again | −29 % (−38 to −23) | 144 | 82 | 66 | 14 to 16 mN | vein on the shaft at 2.6 mm, eased back |
| Drawn 1.2 mm only | −44 % (−54 to −36) | 202 | 67 | 29 | 8 to 11 mN | the length asked |
| Held at the vein stop | −27 % (−35 to −22) | 136 | 85 | 73 | 15 to 17 mN | vein on the shaft |
| 2 mm shallower | −12 % (−22 to −5) | 61 | 59 | 56 | 11 to 12 mN | vein on the shaft |
| 3 mm deeper | −53 % (−60 to −46) | 205 | 121 | 42 | 18 to 22 mN | vein on the shaft |
| 2.5 mm along the trough, one way | −26 % (−33 to −18) | 123 | 81 | 59 | 13 to 19 mN | vein on the shaft |
| 2.5 mm along the trough, the other way | refused, 8 of 8 | – | – | – | – | vein at the tip |
| Upright (11°), drawn 2.4 mm | −34 % (−43 to −26) | 172 | 74 | 57 | 11 to 13 mN | the length asked |
| Upright, drawn 5 mm | −8 % (−19 to +4) | 83 | 107 | 142 | 20 to 23 mN | the length asked |
| † Upright, drawn 6.5 mm | +1 % (−7 to +10) | 52 | 116 | 171 | 26 to 28 mN | vein on the shaft, eased back |
| † Upright, drawn 5 mm, 2 mm shallower | 0 % (−8 to +6) | 36 | 70 | 103 | 15 to 16 mN | the length asked |
| Leaned to 38°, and to 46° | both refused, 8 of 8 | – | – | – | – | vein on the shaft |
| Opposite wall, lean mirrored | −47 % (−51 to −39) | 215 | 52 | 8 | 2 to 4 mN | dura in place at 1.6 to 1.9 mm |
| Opposite wall, straight | −45 % (−50 to −37) | 246 | 3 | 0 | about 0 | dura in place: a hard stop, not retraction |
| Nothing placed, the same time | 0 | 0 | 0 | 0 | – | – |

† Added after the first results were seen, because the upright blade was the one that came near even; not part of the first choice.

- **Where the blade stands decides how much room the cutter keeps.** Upright and drawn 6.5 mm keeps 23 to 43 points more than the recorded placement in every one of the eight. The lean sets how far the wall can be drawn: at 31° the vein stops the shaft at 2.6 mm, at 11° at 6.5.
- **No placement gives more than it takes, reliably.** The two best are even within the spread. The rest cost room on average.
- **What a surgeon gets.** Retraction closes ways at the mouth of the slot and opens them half-way down: upright at 6.5 mm the upper third goes from 998 to 937 clear poses and the middle third from 86 to 156 (both lattices), for about 1.8 times the recorded load. On the first lattice it opens 5 to 18 closed wall places a recording and closes 7 to 23; 51 of the 84 opened have two or more ways. The recorded hold opens 51, 46 of them by one way only.
- **What stays closed whatever the placement.** 50 to 101 of the wall places and 78 to 83 of the margin places have no clear pose before or under any placement. Uncut tissue stands against essentially all of them, often with folded scalp, vein or dura as well. The margin gains nothing that repeats: 22 to 34 clear poses before, +1 to +9 with the upright blade at 6.5 mm and −1 to −4 with the recorded one; on a second, separate set of 95 to 102 margin places 35 to 43 before, −2 to −10 and −10 to −15.
- **What the loaded cuts add at the margin.** In the six recordings that cut under the hold (38 to 52 mm³), the margin's clear poses after release stand 0 to 6 above the count before the blade: on both sets of places in two of them, on one set in three, on neither in cp10-1440-film; in the two that cut nothing, release changes nothing. Under the hold the cuts add 0 to 6, which outweighs the retractor in three recordings on the first set (by 1 or 2) and in none on the second. Thirteen margin places across both sets, none in cp10-1440-film, were closed before and under either hold and opened only by cutting, each by one or two ways and 0.2 to 4.7 mm from the new cut. Cutting under the upright hold is NOT MEASURED.
- **If the cutter may push soft tissue aside**, every wall place is within reach without a retractor, and retraction only takes ways away.
- **Vein outline and flaps.** With the vein's outline 1 mm smaller, the blades left where they stood, the upright 6.5 mm goes to +9 % (−2 to +21) and the recorded placement stays at −28 %. With no folded flaps at all they read 0 % and −24 %. The order of the two does not change. The stops and refusals themselves follow the vein's outline, a model estimate, and were not driven again; a larger outline, other places for the flaps and another brain stiffness were not measured.
- **With the plain arrow key.** Added after the table. The upright handle leans 17 to 18° to the right of the line of sight, so the left arrow, which draws in the plane of the view, also pushes the blade 0.3 mm deeper for every millimetre: from the same depth it ends 2 mm deeper and costs 10 % (−17 to +5). Started 2 mm shallower it ends within 0.6 mm of the upright placement at 6.5 mm (drawn 7.0 to 7.3 mm to the same stop, 26 to 28 mN held) and changes the room by +3 % (−3 to +10), 26 to 43 points more than the recorded placement in every one of the eight.
- **Limits.** A clear pose is not a way in, and no powered cut was made from one. All eight recordings are one patient and one site: they show that the result repeats, not that it holds elsewhere.

**The two placements in the app, at one target (December 26).** `--operation --retractor leaned|upright|none` places the retractor the operation's way (blade about 31° from the corridor, wall drawn 2 to 3 mm), upright (about 13°, 2 mm shallower, drawn 5 to 6 mm, both to a vein's stop and eased back), or not at all: the left hand stays empty, the hold and its release are pauses as long as they took, and twelve cuts are made with nothing held by the rule the loaded cuts use. With `--target X,Y` the cutter also goes for one pixel of the working view, chosen before the first run: before the retractor, under the hold, after the loaded cuts, after the release and at the end. Bring first; where the card refuses, the operator steers by hand on a line the picture shows free, up to three lines on different sides of the retractor, and pulls the view back when the tip or what stops it leaves the picture; the card's working space is read there and a powered cut tried. The target is always sought from the first pixel. With `--cross` both placements are held in turn on one cavity, in the order named, with no loaded cuts between them. The operator decides from the cards, tags and picture; the numbers below are from the engine state afterwards: the Mac's replay of each recording and, for the three crossover sessions that kept the live rate and the three long sessions, a second program on another machine that read exact copies of the recorded states with its own geometry. The two agree to the printed digits on distances and on the landmark, and to 0.05 mm³ on what a block of cuts removed when both count cells; the engine's own removal ledger reads up to 0.4 mm³ lower over a block, which is not traced.

Target: pixel 600, 395 at 1050 × 720, the cut face of the estimated tumour label on the left wall of the round hole at the lower end of the trough; RAS 13.2, 9.5, 91.7 mm, about 5 mm behind the uncut surface. Two things are followed: the landmark, label tissue within 1.5 mm of that point (7.88 mm³ at rest, 3.6 to 6.1 left by the setup cuts), carried with the tissue; and the original place, the point fixed in space. The scan gives no enhancing edge there: the tumour label, the layers and the vein's outline are estimates, the opening and flap poses assumed, stiffness and cutting uncalibrated. A prediction was written from the static view alone, in a room outside the repository, before any attempt.

Four sessions with both placements on one cavity, two in each order (`cross-ul-2`, `cross-lu-1`, `cross-ul-3`, `cross-lu-2`; the last ran too slowly in one stretch to count as live footage):

| | Nothing held (before and after the holds) | Upright hold | Leaned hold |
| --- | --- | --- | --- |
| Attempts | 12 | 4 | 4 |
| Powered | 11 | 2 | 3 |
| Tip within 1.5 mm of the original place | 8 | 1 | 3 |
| Landmark removed, all attempts, mm³ | 0.46 | 0.62 (one attempt) | 0 |
| Target-coloured area in sight, mm² | 0 to 0.18 | 1.1 to 2.6 | 0.9 to 2.7 |
| Bed in sight, mm² (3.8 to 5.0 before) | 3.4 to 7.2 after release | 8.4 to 15.0 | 6.9 to 10.3 |
| Clear leans for the cutter's solid, tip on the place, of 121 (second program, of 169) | 48 (62) | 39 to 41 (58) | 47 (61 to 62) |
| Gap between the instruments while steering, mm | – | 0.00 in three of four | never under 1.9 |

One long session of each placement and one with no retractor, each from its own setup cuts (`long-upright2`, `long-leaned2`, `long-none1`; about 7.5 minutes, recording on, no 10 s window under 39.6 ticks/s):

| | Nothing held | Upright hold | Leaned hold |
| --- | --- | --- | --- |
| Tip to the original place before the twelve cuts, mm | 2.58, 1.26 (on the tissue over it) | 2.99 unheld, 2.05 held (on the cortex over it) | 0.29 unheld, 0.26 held |
| Twelve cuts, mm³ (cortex / white matter / tumour label) | 53.4 (36.4 / 1.0 / 15.9) | 45.6 (16.6 / 1.1 / 27.9) | 43.1 (23.8 / 0.6 / 18.6) |
| Landmark across them, mm³ | 4.45 → 4.45 | 6.11 → 0.89 | 4.28 → 1.41 |
| Removed within 3 mm of the target, by where the tissue lay at rest, mm³ | 6.4 | 28.2 | 29.3 |
| Cutting ticks with the tip within 3 mm of the place (median distance, mm) | 55 of 515 (4.23) | 390 of 532 (2.18) | 334 of 482 (2.30) |
| Attempt after the cuts | 0.08 mm, landmark 4.45 → 3.77 | 7.80 mm, not powered; after release 0.96 mm, none of the landmark | 0.72 mm; after release 0.79 mm, 1.41 → 1.16 |
| Whole session, mm³ (cortex / white matter / tumour label) | 99.1 / 17.7 / 137.8 | 76.9 / 17.4 / 162.1 | 86.8 / 16.1 / 152.6 |
| Clear poses at 40 points of the landmark after the cuts, of 6,760 (also clear of soft tissue) | 2,151 (791) | 2,128 (1,630) | 2,096 (1,083) |
| Nearest the two instruments came during the cuts, mm | – | 4.03 | 1.14 |
| Retractor's shaft to the nearest vein through the hold, mm | – | −0.04: touching | 0.38 |

- **A hold changes what is seen. It is not shown to change what is reached.** More of the target shows under every hold, and the bed grows more under the upright one; most of it goes within about a second of release. The cutter came within 1.5 mm of the place with nothing held as well, and the count of clear directions falls a little under either hold. That count is taken at the original place while the tissue moves under a hold, and no session tried every side with nothing held, so "a hold opens no way" is not shown either. After the twelve cuts the landmark has as many clear poses with nothing held as under either hold; poses clear of soft tissue as well are twice as many under the upright hold, in cavities that differ by what was cut near the target, so the cuts and the hold cannot be told apart. In the long upright session the attempt under the hold after the cuts stopped 7.8 mm short and was not powered although clear poses existed; why is UNKNOWN.
- **The two placements leave different sides open.** With the tip on the place, 198 of 673 directions are clear of everything stiff and of the retractor under the upright hold, 213 under the leaned one and 217 with nothing held; tilting the cutter towards the retractor's handle, 6 of 24 are clear upright and 21 leaned; a quarter turn round, 24 and 24. Where the operator tilted towards the upright retractor's handle the two handles met on 2,086 of 4,293 ticks with the tip 12 mm short, outside the picture; where it swung about 38° round (`cross-lu-1`) the tip came within 0.54 mm and took 0.62 mm³ of the landmark with 6 mm between the instruments. A clear pose is not a path.
- **Bring seldom takes the tip to the target.** In `cross-ul-2` and `cross-lu-1` all 23 arrivals stopped 6.6 to 13.3 mm short, most at the folded dura's edge; where the target lay under a lip the cutter landed on the tissue over it, and the driver counted that as brought. In the long leaned session Bring arrived twice. The card's "short of the working point" leaves out that its working point stood 3.1 to 4.4 mm from the place pointed at.
- **Single attempts take little of the target.** They stop at the first cut the card reports and often pass the place and cut 2 to 3 mm deeper: about 3 mm³ of tumour label an attempt, almost none of it landmark.
- **Twelve cuts beside a held retractor took most of the landmark; twelve with nothing held took none.** 85 % of what was left under the upright hold and 67 % under the leaned one, against none and mostly cortex in the one unheld session; 39 %, 57 % and 70 % of what those cuts took lay outside the tumour label. That does not show an effect of the hold. No cut in any session was aimed at the landmark: each starts from the same pixel, a hold moves the tissue under it, and the unheld cuts fell mostly elsewhere, about 2 mm nearer the opening, with the tip within 3 mm of the place on 11 % of the cutting ticks against 73 % and 69 %; the unheld block shares 1.5 and 2.6 mm³ with the held ones, which share 23.9 with each other. It is one unheld session from its own cavity. The landmark was within reach with nothing held: one aimed attempt afterwards took 0.68 mm³ of it, and the setup cuts, no retractor in, had taken 1.8 to 3.5 mm³ of it in the three sessions, more in the leaned one (3.54) than the twelve beside its held retractor. A fair control would aim at the same tissue without the hold.
- **The holds.** The blade touches cortex only, on every saved state of all eight, and does not move; the load is the soft tissue's (0.018 to 0.021 N upright, 0.010 to 0.013 leaned). In three of eight holds, two of the four upright (the long session's among them) and one of the four leaned, the shaft lies at a vein's contact skin throughout, which the engine counts as stiff contact (in the crossover sessions it had eased back 0.15 to 0.19 mm where the others eased 0.27 to 0.40); what the vein itself carries is not published by the engine. By the balance of forces it is left no measurable load in any of the three (0.0001 to 0.0004 N): in the long upright session it had taken about 1.0 N for a second and a half while the wall was drawn, the hand eased back 0.40 mm, and the stop force fell to the soft tissue's own push (0.029 N) before the hold began. The shaft is touching, so the wall can be drawn no further, and that session's twelve cuts were made beside such a hold. The card could not have told the operator: before G it read "Vein against the shaft" in all eight holds, the five that stood 0.2 to 0.4 mm clear among them, because it names whatever lies within 0.6 mm of the tool without the gap, keeps a name until the hand has moved 0.8 mm, and names a stop only where the hand's force exceeds the tissue's push by 5 mN; through the hold it reads "Holding tissue" and a load, and no vein. In the engine state a stop force above zero separates the three touching holds from the five clear ones. In that session's two last attempts the cutter's own shaft lay on a vein. Entering, the retractor presses on a vein in every hold (0.7 to 2.5 N, at most 0.05 mm deep).
- **Against the prediction.** Wrong: that the folded dura would stop both draws at 1 to 2 mm (a vein on the shaft did, at 2 to 3 and 5 to 6), that the leaned blade would block the cutter, and that the upright hold would reach better. Right: that the upright hold shows more, that its shaft stands on the cutter's side, and that neither hold would clearly beat no retractor.

Four independent reviews of the films (rooms outside the repository; a blind pass, hashed, then a pass against the prediction and the record): A (Opus 5.6) and B (GPT-6.3 Astra) on `cross-ul-2`, `cross-lu-1`, `cross-ul-3` in that order; C (Opus 5.6) and D (Astra) on the long upright and leaned sessions.

| Question | A | B | C | D |
| --- | --- | --- | --- | --- |
| Visibility | PASS, PASS, PASS | PARTLY, PARTLY, PARTLY | PARTLY, PASS | PARTLY, PASS |
| Achievable motion | PARTLY, PARTLY, FAIL | PARTLY, PARTLY, FAIL | FAIL, PARTLY | PARTLY, PARTLY |
| Actual removal at the target | PARTLY, FAIL, FAIL | FAIL, FAIL, FAIL | FAIL, FAIL | PARTLY, PARTLY |
| Visual fidelity | PARTLY, PARTLY, FAIL | PARTLY, PARTLY, PARTLY | PARTLY, PARTLY | PARTLY, PARTLY |
| Anatomy | PARTLY, FAIL, FAIL | PARTLY, PARTLY, PARTLY | FAIL, FAIL | FAIL, FAIL |
| Use to a surgeon new to the tool | PARTLY, FAIL, FAIL | FAIL, PARTLY, FAIL | FAIL, PARTLY | PARTLY, PARTLY |

- **What they could read.** The holds opening and closing; that seeing more did not mean reaching more; that cutting leaves a lasting opening and release takes the held view back.
- **What they could not.** Whether a cut was at the target: the one sizeable removal of landmark under a hold looked like a miss, the clearest visible change at the target took no tumour label, and the cuts that took the landmark were the ones marked "cannot tell". Why the cutter stopped under the upright hold: the handles meet outside the picture and no card names it.
- **What misleads.** A vein named as a stop that none of them could find in the picture (the stop's name omits that the outline is an estimate); "stopped on Dura" where the picture shows the tool over the scalp; the shaft drawn through uncut cortex; Bring turning the tool about 20° with its tip in the cavity while the tissue does not react; "injury recorded, nothing removed" beside a removal; the reset at the end, which looks like healing.
- **What they ask for.** A mark on the target that moves with the tissue and the tip's distance to it in depth; what each cut took, by label; both instruments and the contact in view whenever a tool stops; the vein drawn.
- **The vein is drawn: it is the mauve-grey sheet over the left half of every frame.** Read afterwards from the recorded states and the films' own camera: the retractor's shaft in both long holds and the cutter's shaft in the long upright session's last two attempts meet one body of the head model's `Vein` label (SuperSynth code 914, unreviewed), 6,387 cells of 1 mm in a sheet mostly one cell thick over the convexity, 1.3 to 4.0 mm outward of the drawn pia, with nothing between it and the eye; from the camera it is the first thing met in 51 % of the working view against 11 % for cortex. At the retractor's contact (RAS 0.3, 16.5, 100.4) the T1c shows a large bright midline structure 1 to 2 mm away, where the superior sagittal sinus runs: probably a real venous structure with an uncertain edge (no radiologist has read it). The vessel that refuses strokes at the second site is a separate body of 15 cells, the dark teardrop at the lower right, on a faint spot of the T1c: whether a vein is there is UNKNOWN. The surgeon's view paints the label `#7e7489`, a greyed mauve, so a sheet that wide reads as dura or a folded flap, and every viewer took it for one, the operator's notes and the first captions among them (the upright blade is hidden under this sheet, not under the dura's edge). The cards say "Vein" without "estimated", and Bring's "vessel estimated under it" counts cells level with the place or up to 5 mm above it, none below. The label itself should be reviewed before a stop against it is trusted.
- **Limits.** One target, one patient, an automated operator whose steering rules were set while it was built, the same for every placement; the setup cuts of any two sessions share only 127 to 145 of their 182 to 186 mm³; later attempts start from a cavity earlier ones changed. In the long upright session the first attempt under the hold was never steered by hand, because Bring's landing on the cortex over the target counted as brought, while the leaned one's was: not the same procedure. Counted afterwards over eight sessions, three of them too slow to be live, the tip came within 1.5 mm in 5 of 8 attempts with nothing held, 5 of 6 under the leaned hold and 1 of 6 under the upright one, with at least 39 straight lines free under every upright hold: that describes this operator. Nothing here ranks the placements, credits the angle apart from depth and draw, or says anything of margin, safety or benefit. In these sessions the driver mapped the stiff parts of the view once, at its first steered attempt: in `cross-ul-2`, `long-upright2` and `long-none1` that came after the first attempt, in two of them with the retractor already in, and what that did to the lines it then called free is UNKNOWN. Later runs map at the first reading of the session, before the retractor enters; the map still does not follow what later cuts uncover or a hold moves. The choice of the next line and the search for the target's pixel are tested with the two cases that went wrong while the operator was built; the steering itself, `--cross` and `--retractor none` run only live.

**Working space at a resting cutter while the other hand takes, holds and lets go (December 26).** With `--rest N` added to `--operation --retractor leaned|upright|none --target X,Y`, the cutter is left resting where its first reading at the target stands, and N times the left hand takes the tissue, holds it and lets go (with `none`, waits as long), "Measure working space" pressed on the right card at each stage. The card's two numbers are the space the tool can lean through about its tip against stiff anatomy and instruments, and the same without leaning on soft tissue; only the second can show tissue held aside. The card offers the reading for any tool at rest since `73620fa4`; before that it showed the button only when its last contact query had named something, which withheld the reading where a hold had drawn the tissue from the tip and, in two leaned sessions of the first round, also with nothing held and the card reading "Touching"; those two have no readings. These sessions ran on a pin with the three clearance corrections of the Windows branch laid over, so the readings are not this branch's own code.

| Session | Nothing held | Under the hold, cycle by cycle | Change, first number | Change, second number | Surface before the tip under the hold | Load, N |
| --- | --- | --- | --- | --- | --- | --- |
| Upright 1 | 559 / 515 | no hold; 346 / 315; 347 / 316 | −213, −212 | −200, −199 | 0.8, 0.8 mm | 0.03, 0.03 |
| Upright 3 | 515 / 478 | no hold; 343 / 315; 344 / 316 | −172, −171 | −163, −162 | 0.5, 0.6 mm (2.2 with nothing held) | 0.03, 0.03 |
| Leaned 3 | 571 / 523 | 556 / 508; 555 / 507; 558 / 510 | −15, −16, −13 | −15, −16, −13 | 0.5, 0.7 mm, touching | 0.02, 0.01, 0.01 |
| Leaned 4 | 761 / 682 | no hold; 670 / 595; 670 / 594 | −91, −91 | −87, −88 | 1.2, 1.3 mm | 0.01, 0.01 |
| Leaned 5 (two cycles) | 170 / 19 | 12 / 8; 12 / 9 | −158, −158 | −11, −10 | touching | 0.02, 0.02 |
| Nothing held 1, 2, 3 | 110 / 89, 182 / 21, 909 / 809 | unchanged at every reading | 0 | 0 | touching | – |

Upright 2 formed no hold in three cycles (the blade came to rest on the cutter's shaft and carried no load); leaned 1 and 2 held but were never offered the reading. In the first four rows the distance of the surface is read from the stills: the driver then took the card's depth words too early after the change of hand.

- **Neither placement gained space in any cycle.** Every release brought both numbers back exactly to the reading with nothing held, and with the left hand empty nothing moved over three waits.
- **The upright hold costs space, repeatably.** 171 to 213 mm³ on the first number and 162 to 200 on the second, in both cycles of both sessions, against a spread of 0 over the control's waits and 44 and 37 between the two sessions with nothing held. The retractor's shaft lies close beside the cutter's.
- **The leaned hold lowered both numbers in every cycle, by an amount that does not repeat.** 13 to 158 mm³ on the first and 10 to 88 on the second over three sessions whose readings with nothing held run from 170 to 761: less than the spread between sessions, so it is not counted. In the session with the largest loss the cutter had been steered in on another line and the retractor lay against its shaft.
- **Tissue does leave the tip, without a net gain.** In the four sessions that began with the tip touching, the surface stood 0.5 to 1.3 mm off in 6 of 9 held readings and the picture shows the cavity opened; in leaned 5 the tip stayed touching, and in upright 3 the surface came nearer, 2.2 to 0.5 mm. The second number did not rise in any of them: what the instrument takes is more than what the tissue gives at that pose.
- **With the cutter resting at the target the retractor is not always placed.** A loaded hold formed in 15 of 23 cycles over eight sessions. In five of the eight sessions the change of tool set the retractor down inside the field, 3.8 to 5.0 mm from the cutter's tip, and from there it was stopped in 4 of the 5; pressed from outside the head it was accepted every time with the cutter unmoved. That is an association, not a traced cause.
- **The cards.** The left card read "estimated vein against the shaft" before G in every loaded hold but those of leaned 5, where it named the assumed dura at the tip and the cutter against the shaft; "Pressed past the modelled tissue limit · injury recorded, nothing removed" stood on a card in five held cycles and, with nothing held, at the first reading of three sessions.
- **Limits.** One resting pose a session, 2.6 to 2.8 mm beside the target where F took the registered place and elsewhere where the cutter was steered in; the reading with nothing held runs from 110 to 909 between sessions, so only changes inside a session compare; nothing here ranks the placements, or says anything of the view or of the cutter used elsewhere in the opened cavity.

**The engine's cavity wall, timed (December 26).** With `RESECTIONLAB_REFERENCE_PATHS=episode-engine-wall` (off by default, `324332d7`) the engine builds the wall the page draws and sends it with each unit. Four 180 s timed runs of the operation at 1050 × 720 on one pinned build, recording off, in the order off, on, on, off; the machine was quiet at every start (1-minute load 1.2 to 3.7, no other process over half a core):

| | Wall off | Wall on | Wall on | Wall off |
| --- | --- | --- | --- | --- |
| Input to the drawn tool, median / p95, ms | 51.5 / 101.3 | 52.7 / 81.9 | 51.4 / 84.0 | 50.8 / 102.5 |
| Input to the drawn physical change, median / p95, ms | 74.6 / 120.3 | 62.2 / 89.3 | 67.6 / 90.1 | 76.3 / 130.6 |
| The tick that had the effect to its drawing, median / p95, ms | 57.1 / 103.6 | 44.9 / 65.1 | 46.5 / 65.0 | 57.5 / 103.9 |
| Frames drawn with geometry older than the tick | 2,523 of 10,369 | 66 of 8,802 | 57 of 9,979 | 2,903 of 12,248 |
| Completed frames a second (worst 10 s) | 49.2 (45.8) | 42.6 (40.3) | 42.5 (39.9) | 49.2 (44.8) |
| Slowest 10 s window, ticks/s | 39.93 | 39.95 | 39.88 | 39.90 |
| Tick p95 in each third, ms | 17.8, 16.8, 14.3 | 16.2, 16.4, 14.3 | 21.6, 17.6, 11.6 | 16.5, 17.4, 18.0 |
| Inputs lost or unexplained | 0 of 426 | 0 of 424 | 0 of 481 | 0 of 507 |
| Engine process, MiB/min | +13.2 | +23.4 | +18.6 | +8.4 |
| Steps | 9 of 9 | 9 of 9 | f refused | f refused |

- **Both clocks pass with the engine's wall and miss without it, in both orders.** The gain is in the path from the tick to its drawing: the page no longer waits for its own worker to rebuild the wall.
- **It costs about seven completed frames a second**, still above 40 in the worst 10 s.
- **Not a qualification.** The wall is not the default: an independent review found a read out of bounds at the grid's first and last x planes, that the first scalp, bone or dura cut puts the page back on its own wall until a Reset, and that one rejected record does the same silently. The engine process grows by 8 to 23 MiB a minute, more with the wall, against a limit of 10. Step f, the cut at the second site, was refused in two of the four runs ("the shaft meets bone, a vessel or a membrane"), with the wall on and off, so those two runs do not count as the whole operation.

**The cutter on the edge of the folded dura.** Bring can set the tip down on that edge, 3 to 4 mm beside the place pointed at, and a stopped tool's arrow presses end at once; in cp9 that cost the first six and the first four loaded strokes of two runs, with 1,691 and 1,449 ticks on the dura at 10 N. The driver now draws back 3 mm first where the card reads a stop:
needed in two of the nine cp10 runs, after which the tip came free and the first stroke cut (8.8 and 7.3 mm³). What the model does there is unchanged: pressed on with W and Space the tip stands on the edge at up to 10 N, slides off it and runs 5 mm in about a second, at up to 7 mm/s where the key asks 5, never more than 0.050 mm into the flap. A surgeon would call it a slip.
Under a bridge of cortex the cutter bores a channel of its own width (cp9-1050-film); no whole tissue stands inside the tool.

**Three things in the cp10 films.** The refusals at the second site of cp10-1050-film (203 to 233 s) are true by geometry: at six of the nine places the tip stands on the vein, which covers all 25 lines the tool may take, with tissue only 4 mm behind it; at the other three the shaft would meet the folded dura 3 to 4 mm on, before the tissue, on 72 of 75 lines (the last three pass by a plain reading without the engine's sweep allowance).
The sliver of cortex that hangs in the hole at 148 to 170 s is drawn but is not in the engine: the nearest tissue on those lines of sight lies more than 5 mm behind it, no loose piece exists, and the strand it was part of was gone by 149 s. The page goes on drawing a shred of the uncut surface there, which is why the cutter passes behind it and it never moves. It is a leftover of the registered pia, which lies just above the top cortex cells where the engine holds no brain: for that thin layer the page knows only where the cutter swept, and keeps every sample it missed after the cortex under and beside it is gone (opened fresh on the recorded state at tick 6,030 it draws the same: seven such samples in three pieces, the shred five of them, about 0.08 mm³; none or one at 1440 × 900). Cleared by hand in a private build, the shred goes. A distance rule does not separate these samples from supported ones at the rim, so the worker that rebuilds the wall now follows each leftover face to face until it meets tissue the engine holds or layer no tool has touched, and cuts it with its samples just outside the pia if it meets neither: on 30 states of the two cp10 films every unsupported sample goes (3 to 8 a state at 1050 × 720 from tick 5,500, one at 1440 × 900) and no supported one, for 0.17 ms at the 95th percentile of a rebuild; beside one of them at 1440 × 900 the drawn edge of the opening moves back by up to 0.1 mm where the engine still supports it.
In cp10-1440-film (177.6 to 179.5 s) the card says the suction is stopped on the retractor. It is not: the retractor left the engine's field with its withdrawal and the suction carries 0.00 N of stiff force. The page keeps the name of what a hand last touched by hand and pose only, and the suction came to the pose where the cutter had been touched by the retractor at the release, less than 30 s after the page's last question there, so it did not ask again; the other cp10 runs do not show it. Corrected after these films (`f395f4de`, a page test): a tool that leaves the field drops its kept name and the other hand's where that names a tool, and an answer that names nothing ends the name.

Why the handle is no longer leaned up first: in two of the four cp8 runs at 1440 × 900 it came against the folded scalp there and stayed 28 to 35° up however far it was then lowered, so the draw met the flap. Replayed from nine recordings, that way sticks in six, and turned straight to 10° below the line of sight
the handle comes to the eye in all nine and touches nothing.

In the films' pictures the pits widen and slits open under the draw. All the loaded cuts lie at the lowest pit, within about 2.5 mm of A along the strip; some of
them (mostly in cp6-film) lean on the folded dura, which stops them.
Whether the hold forms varies from run to run and does not follow the kind of run. All seven final runs start alike: the same wall, handle 40° up, lowered to 10° below the eye by the same rule. In cp6-verify, cp6b-timed and cp6c-timed the blade met
a vein 0.2 to 0.4 mm in and stopped; in cp6-timed and both films it went past and held: three of six. At 1050 × 720 the
tip differs between the two groups by about 0.3 mm and the handle by 1 to 2°; what sets that was not traced. In the seventh,
cp6-verify1440, Bring set the blade 2.5 mm beside the place, the handle came to stand above the scalp flap and the flap rightly stopped it from being lowered.

The passes above opv2 do not show the hold with solid flaps. In opv1, replayed against the
flaps' places, the retractor's shaft stood 0.5 mm inside the scalp flap from the end of its turn to its release, and the shaft lines of all 12 loaded cuts met the
dura flap (an estimate); the runs before it were not checked.
opv3's handle was stopped by a defect, not by the exposure: a tool leaning on a flap stayed wound up into it, and was refused a turn that went 1 to 3 µm deeper at its start. `7c236018` corrects both.
opv4's recording, replayed: the six rows removed 184 mm³, a slot about 3 mm across, 10 mm long and 8 to 13 mm deep along the shaft, two of the rows under a roof of
standing cortex. The eye looks across it at 28° to the shaft, so of its depth little is in sight; the picture shows one pit and shallow cut faces. The blade's tip stood
3.6 mm under the cortex with 15 mN on it and moved the wall by up to 4.8 mm; the 22.8 mm² pressed in is the uncut cortex of that wall beside the blade.
Site B is the same pixel in all four runs and a vessel lies across the cutter's line there; opv1 and opv2 found a line 1.5 mm beside it, opv3 and opv4 none.

The four native recordings replayed over the whole hold (2,544 to 3,147 ticks): nothing stiff touches the blade on any tick, and soft
tissue loads it with 6.7 to 14.2 mN. The bed, by the method of the table below, in mm²:

| Recording | Trough | Held | Blade eased 0.1 mm more, held 2 s | Soft load, min / median / max |
| --- | --- | --- | --- | --- |
| cp5-verify | 5.0 | 24.7 | 23.7 | 7.0 / 8.8 / 11.1 mN |
| cp5-film | 5.0 | 24.2 | 22.5 | 6.9 / 9.2 / 11.2 mN |
| cp5-verify1440 | 5.7 | 24.8 | 24.6 | 10.1 / 10.7 / 14.2 mN |
| cp5-film1440 | 6.1 | 27.2 | 26.2 | 6.7 / 7.6 / 11.2 mN |

The hand card's "Vein against the shaft" during a hold lists what lies within 0.6 mm of the tool; it gives a depth only past 0.05 mm.
The draw before the hold did end on a stop: the hand pushed on it with 0.7 to 2.6 N until the key was let go, and the let-back took that to zero.

In op41's stills an uncut shelf lies across the trough where op38 shows floor, and the blade went in as deep as
asked. That the shelf hid the floor is read from the pictures, not measured. The 3 mm² rule stays. No run since has
needed the shelf cut. cp5b-timed and cp5-film needed the second draw and then held. op47 opened its bed with 5 mm² of such shelf in sight.
cp4-verify's native recording replayed, by the method of the table below: bed 7.0 mm² (trough) → 24.4 (held, 10.2 mN on soft
tissue only) → 26.4 (after the cuts, 7.5 mN) → 10.1 (6 s after release); eased 0.1 mm off the wall, the hold keeps 23.8.
Of the 78.3 mm³ removed under it, 74.7 is labelled tumour.

The load is not constant while the cutter works. op44's recording read tick by tick over 22 s of its loaded cuts: the held blade does
not move, and its load falls from 7.9 to 5.1 mN within 13 ticks while the cutter leans on the tissue with up to 9.7 mN and removes 0.2 mm³, then
is back at 7.6 mN on the tick after the cutter is let off. In a later stroke the same lean raises it to 9.9 mN. So this
loss is the cutter's push on tissue both tools touch, not lost support, and the load never reached zero in that window. The other runs were not read this way.

**Sight, room and removal move apart.** op35's native recording replayed, three quantities
read separately. The bed is read here from the engine's samples with the blade's solid shape:
another method than the app's drawn faces above, so the levels differ. In brackets: the same
state with the blade left out. Tumour is the model's label, an estimate.

| Stage | Bed > 2 mm in sight, mm² | Trough floor in sight, % of its samples | Cortex pressed in > 2 mm, mm² | Bed points the cutter can stand on untouched, of 60 | Removed / labelled tumour, mm³ |
| --- | --- | --- | --- | --- | --- |
| Trough cut | 8.1 | 2.1 | 1.1 | 10 | 339 / 173 |
| Held | 27.5 (30.2) | 5.3 (5.7) | 10.0 | 10 (15) | 339 / 173 |
| After the loaded cuts | 29.3 (32.0) | 5.1 (5.6) | 4.8 | 9 (14) | 373 / 204 |
| 6 s after release | 12.2 | 2.4 | 1.2 | 13 | 373 / 204 |
| 40 s after release | 8.5 | 1.9 | 1.1 | 10 | 373 / 204 |
| Return, second site cut | 13.0 | 2.5 | 1.7 | 14 | 409 / 220 |

- Retraction raises sight and removes nothing. Part of the gain is the same floor stretched:
  the share of the floor's own material in sight rises 2.5 times, the area 3.4 times.
- The loaded cuts remove 34 mm³, 89 % of it labelled tumour, and add about 2 mm² of sight.
  Release takes the sight back and keeps the removal.
- **The second instrument gains no room in op35.** The blade takes back what the opening gives (60
  points resolve about ±3); the cp10 holds take more than they give, and how much depends on
  where the blade stands (record above, by placement). A landmark on the trough's rim ends under the blade's tip and
  loses its cone (4154 mm³ to none). In op28 a deeper one keeps its cone (2114 → 2147).

**What holds the wall.** A vessel stops the draw (0.31 N of hand push, 17 mN of tissue). After
the let-back the held blade touches soft tissue only, at 12.6 mN. Eased 0.1 mm more it keeps
27.4 mm² at 11.7 mN, so the gain does not rest on the stop. op28's hold does touch a vessel;
eased 0.1 mm off it, 24.0 of 24.3 mm² remain. The other holds were not replayed.

**The same hold with nothing cut under it.** Both branches start from op35's held state and let
go at the same tick; the control gets none of the cutter's inputs. The wall is the 1211 tissue
samples within 0.5 mm of the held blade, measured from where they lay before the blade.

| | Bed > 2 mm, mm²: cuts / control | Cortex pressed in, mm²: cuts / control | Blade load, mN: cuts / control | Wall, median and largest, mm: cuts / control |
| --- | --- | --- | --- | --- |
| Before the blade | 8.1 | 1.1 | – | 0 |
| Held | 27.5 | 10.0 | 12.6 | 2.20, 5.39 |
| Before the release, 48 s later | 29.3 / 27.8 | 4.8 / 9.4 | 11.5 / 9.7 | 2.16, 5.43 / 2.20, 5.39 |
| 6 s after release | 12.2 / 8.1 | 1.2 / 1.1 | – | 0.13, 0.81 / 0.00, 0.00 |
| 20 s after | 8.5 / 8.1 | 1.1 / 1.1 | – | 0.00, 0.00 / 0.00, 0.00 |
| 40 s after | 8.5 / 8.1 | 1.1 / 1.1 | – | 0.02, 0.03 / 0.00, 0.00 |

Retraction alone gives 19 mm² and takes all of it back within 6 s; the cuts leave 0.4 mm². That
the wall returns exactly is the elastic model's, not evidence of how brain recovers. Why it takes
longer after the cuts was not traced.

**Load path.** The blade's fall from 12.6 to 11.5 mN over the loaded cuts does not show that they
interrupted what it carries: the cutter took the right wall, all the drawn wall's samples are still
there, and with nothing cut the load falls further, to 9.7 mN. Removal does unload a blade when it takes
the pressed tissue itself: on an earlier pressing hold (blade pushed down on cortex, not this one)
the CUSA under the blade brings it from 18.5 to 1.6 mN, against 13.0 for the same motions unpowered.
That was repeated on this build with contact projection 3 (1.9 against 12.8 under the earlier law).
All the pressed samples were removed by then, so it shows load lost with the tissue, not a
piece cut loose from its support.

**What hides the floor.** Contact geometry dominates.

- *Contact geometry.* Flat across a slot, the blade gains at best 9 to 10 mm² with 12 to 26 mm²
  of cortex pressed in (12 placements in op21's state); on edge along the long wall, 9.5 mm²
  with 4. From op28's place, G's 4 mm stroke gives 18.2 mm² with 15.7 pressed in; held in
  place, 21.8 with 3.0.
- *Tissue mechanics.* At half, assumed and double brain stiffness the same commands hold
  28.5, 27.5 and 26.9 mm² at 5.9, 12.6 and 24.9 mN. The hand sets the distance, so stiffness
  sets the load and hardly the sight. The draw stops at the same vessel, not on dura or bone.
- *Rendering.* op28 and op33 show the retractor about three times too wide (fixed in 009c75db);
  op34, op35 and the film show the blade's edge 0.38 mm thick for a solid of 1.11 (fixed in
  d135d722), so they hide slightly too little.
- *Trade-off of any blade.* On edge it hides 2.7 of 30.2 mm² and presses 5 to 10 mm² of cortex
  in to carry 10 to 13 mN.

For this exposure: in a trough 2 to 3 mm wide a 6 mm blade mostly hides and presses. Sight is
gained only with the blade on edge along the long wall and held where it stands; a vessel
limits the draw to under 3 mm at the recorded lean (6.5 mm with the blade upright); and what is
gained is sight, not net room for a second instrument, though some closed places open.

The offline summary also sweeps both endpoints of every fully active
10 s interval, including view probes. It uses clock-aligned native tick
ends deduplicated by episode and revision, and GPU completion timestamps.
It reports the nearest-rank tick p95 over the active samples. Check
coverage against terminal tick counts and retain the original gate table.
A missing clock correlation leaves the native window rate unmeasured.
Use the first-visible physical meter and report unmatched inputs separately.
The broader engine-response meter allows card changes.

**Integrated results.** FAIL on the M2 Pro with 16 GB. S12 build
`24577ea9` at base `d97f2a0f`, default native Sandbox, prepared
PTNT_9458, recording off. The two runs were serial. The harness marked
both indicative. One-minute load and swap in MiB were 3.15 → 5.85
and 2865 → 2833, then 5.75 → 3.22 and 2833 → 2810. The start, end,
paused and Reset intervals explain the difference between episode
totals and active samples. Both stops were clean. A ping reached the
stopped sidecar at teardown.

| Measure | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Elapsed seconds | 603.70 | 606.57 |
| Active ticks / all episode ticks | 23,643 / 23,774 | 23,703 / 23,832 |
| Session rate, ticks/s | 39.95 | 39.99 |
| Active rolling 10 s range, ticks/s | FAIL 34.6–47.9 | FAIL 33.2–46.8 |
| Active tick median / p95 / max, ms | FAIL 4.82 / 25.51 / 190.96 | FAIL 4.73 / 25.57 / 214.40 |
| Fenced fps, session / minimum rolling 10 s | FAIL 40.41 / 29.7 | FAIL 44.02 / 25.8 |
| First physical response matched / all inputs | 361 / 459 | 371 / 475 |
| Physical p50 / p95 / max, ms | FAIL 106.4 / 1552.3 / 2093.1 | FAIL 101.5 / 1758.2 / 3603.0 |
| First engine response including cards, p95 ms | FAIL 316.8 | FAIL 265.0 |
| Lost / unexplained on physical meter | FAIL 0 / 9 | FAIL 0 / 12 |
| Owed ticks, maximum / end of each episode | PASS 78 / 0 | PASS 65 / 0 |
| Stale / metered frames | FAIL 1854 / 24196 (7.66%) | FAIL 2117 / 26406 (8.02%) |
| Native tick Python entries, terminal reports | PASS 0 | PASS 0 |
| Highest sampled total physical footprint, MiB | PASS 4501.1 | PASS 4438.1 |
| Renderer / GPU / main / sidecar working-set growth, MiB/min | FAIL +44.47 / +0.51 / −0.80 / +7.76 | PASS +5.68 / −2.27 / −1.17 / −0.57 |
| Pause and resume cycles | PASS 4/4 | PASS 5/5 |
| Scheduled Resets, maximum settled ms | PASS 3/3, 888 | PASS 3/3, 1050 |

The minimum at 1440 falls between fixed buckets. The fixed-window
30.4 fps result alone would pass. Debt cleared, but bursts reached
47.9 and 46.8 Hz while catching up. The stale meter also counts waits
for newer geometry. Compare the actual wall revision with the
publisher at the drawn pose separately.

Both runs formed a brain retractor hold, cut beside it, left and
revisited the damaged tissue, and passed the removal, hold, liquid,
further cutting and Reset persistence checks. Some later strokes
were blocked by the retractor. The first large-window lateral drill
approach met an obstruction. The next reached the bone line. At
1050 the first reached it. The observed unpowered stops were 3.65
and 2.88 mm from the probed surface. Rotary removal followed in
86 and 84 engine rows (4,130 and 4,495 sub-samples respectively).
Neither receipt matched an explicit CONTACT_FORCE_LIMIT move row
in the impact interval. Both strict mixed impact and drill checks
therefore **FAIL**. The fluid phase delivered 127.0 and 103.5 mm³
of irrigation. Neither recorded aspiration during that phase, so
the dedicated liquid check **FAILS** even though later views show
aspiration. All sampled liquid balances had zero residual quanta.
Bleeding in these app sessions is **NOT MEASURED**.

Physical p95 in ms by class was 1500 / 1359 for motion, 982 / 1078
for cutting, 2080 / 2454 for exchange and 1766 / 1990 for placement.
An exchange can update the instrument card long before its mesh
is back in view. Hidden or off-screen tools and missing physical
changes remain in the unexplained counts. No credit is given here
for a card update. At 1440, matched first-visible inputs had p95
worker time 69.4 ms and a 1600 ms p95 delay from the effect to a
later pose used for visibility. These intervals can overlap.

The independent event-boundary sweep found the slowest rate windows
starting at 570.14 s during a held cut and 272.76 s during a hold.
The slowest frame windows both fell during cutting. The native trace
covered every episode tick and the maximum clock alignment errors were
0.20 and 0.22 ms. Wall content matched at 23,833 and 26,121 drawn poses
with publisher data. There were 363 and 285 frames without both sides
of this comparison. For the field revision, 22,297 and 24,089 matched
the pose revision exactly. The other 6 and 130 comparable pairs had
no intervening content changes. Unsettled or missing samples prevent
a universal zero-mismatch claim (**NOT MEASURED**). At 1050 the
publisher also sent nonempty wound rows. A wound record alone gives
no proof of nonzero blood flow.

**Warmed Resets.** PASS on the Reset-specific measurements at
1440 × 900. One warm-up plus ten cuts and Resets finished in 144.77 s.
All eleven returned the original baseline digest, 600 previously
removed cells, zero new removed sub-samples and no holds. Subsequent
ticking gives each running state its own digest. The slowest warmed
Reset settled in 838 ms. Post-warm-up footprint was 4076.3 MiB and
the tenth ended at 4059.1 MiB (−17.2 MiB). No forced collection.
The fixed-cycle process exited 2 on its general evidence check. It
ended before the 600 s programme and also failed latency, stale
geometry and working-set growth. Its measurements do not qualify
a full session.

**Publication and display.** The same 31,263-row temperature record
encoded to 875,416 identical bytes by both paths. On this machine
nine batches of 100 calls gave median 55.20 → 15.95 µs per record.
Single-call peak allocations measured separately with tracemalloc
were 2,627,028 → 876,473 bytes including the result. These figures
cover record packing only. A 242-tick independent native call trace
reported zero tick thread Python calls. The build reported zero
Python symbols in physics objects.

A recorded 1050 × 720 diagnostic showed the CUSA contacting tissue and
a visible change in the cut. During the drill sequence the shaft went
out of view and black patches appeared around the opening briefly.
A proposed lazy CPU pose for atlas tiles was removed before both
timed sessions. The patches recurred in the subsequent diagnostic
with the original viewer path. The cause and visual fidelity of this
sequence remain unresolved.

**Frozen replay.** PASS for exact state. All six recordings used
their original expectations. Each reports an exact digest and empty
differing and extra sections. A permuted four-worker run restoring
`94347450` at tick 500 matched again. This is unpaced tick cost.
The last column uses the S9 model of a 25 ms release period, carrying
all elapsed work forward. It does not measure completed app frames.

| Recording | Load | Ticks | Tick p95 ms | Over 25 ms | Slowest modeled 10 s, ticks/s |
|---|---:|---:|---:|---:|---:|
| 4c1647b9 | 6.25 | 6313 | 38.74 | 692 | 9.2 |
| 02d3d177 | 4.65 | 4546 | 20.21 | 101 | 39.6 |
| cea67453 | 4.34 | 4469 | 18.99 | 72 | 39.6 |
| afa3872c | 3.60 | 8227 | 18.47 | 195 | 37.8 |
| bda8d72f | 3.44 | 7194 | 18.00 | 98 | 39.6 |
| 94347450 | 3.44 | 937 | 6.40 | 0 | 40.0 |

In total 1,158 of 31,686 ticks exceeded budget. The fresh HEAD
build `9ec37d3c` on `4c1647b9` had p95 54.85 ms and 982 over
budget (load 3.81, briefly sampled for profiling). The preferred
comparison is two uninstrumented passes of the rebuilt extension
with and without the reference selectors. These were single runs
at differing load (7.64 → 6.25). The sample maximum increased.

| 4c1647b9, four workers | Reference | Optimized |
|---|---:|---:|
| Total native tick time, s | 87.67 | 67.25 |
| Tick p50 / p95 / max, ms | 4.10 / 51.69 / 259.17 | 3.80 / 38.74 / 296.29 |
| Ticks over 25 ms / total excess ms | 941 / 28,249 | 692 / 20,533 |
| Hold stationary, 707 ticks, p95 ms | 24.29 | 9.56 |
| Hold with indentation, 598 ticks, p95 ms | 120.10 | 107.42 |
| Hold with cutting, 545 ticks, p95 ms | 153.46 | 138.32 |
| Mean cutting family / fluid / publication, ms | 2.72 / 0.46 / 1.27 | 0.67 / 0.21 / 0.75 |
| Mean contact / soft solve, ms | 2.62 / 6.74 | 2.51 / 6.45 |
| Hold with cutting, mean contact / soft solve, ms | 7.26 / 34.68 | 7.33 / 33.70 |

Most of this gain came from cutting, heat and publication. Contact
during held cuts was slightly slower in this comparison. The mean
soft cost alone exceeded budget during these cuts. Changing contact
sampling, changing the smoother or recycling a different initial
iterate could change the recorded trajectory. None was used.

The separate 1440 recording showed the loaded retractor, cutter
advancing into the opening, and the remaining cavity after withdrawal.
Both recordings were inspected locally and excluded from timing.
The desktop type check, production build, and all 460 main, 1096
renderer and 838 viewer tests passed.

**Regression and coverage.** The full `tests/test_physics_*.py` and
`tests/test_surgical_state_stream.py` run passed 471 tests and skipped
seven. Six timing tests passed separately with
`RESECTIONLAB_SOFT_PERF=1 RESECTIONLAB_CONTACT_PERF=1 RESECTIONLAB_CUTTING_PERF=1`.
D1 stayed held out. The fast reference status checks preserved the
recorded mix of passing, failing and unmeasured cases. This run did
not requalify the slow reference set. The regression suite covers
bleeding, interrupted contact, Pause and Resume, Reset, ordered
publication and restore at each recorded tick in the cut, app and
hold windows. The standalone soft checks reproduced the same bytes
under different worker counts and order.

With four workers, moving hold p95 was 7.9, 21.2 and 50.8 ms at
1,223, 4,112 and 8,569 elements. The next tick after a cut took
10.6, 24.6 and 58.3 ms. Standalone indentation, rest and bone
sliding came in at 19.00, 12.48 and 4.70 ms p95. The separate
79-tick prepared insertion measured 148.93 ms p95 with 139.34 ms
in soft, 124.26 ms in CG and 2.23 ms in topology at their respective
p95s. The four install ticks measured 128.08 ms wall p95. CUSA
cortex cutting and scalpel scalp cutting measured 12.01 and 14.10 ms
p95 in isolation. The isolated timings do not qualify the loaded
mixed runs.

The first completed non-stale GPU fence with matching pose, field
and publisher wall in each warmed Reset was at revision one. The
largest elapsed time from the **start of the Reset phase** to this
fence was 916.3 ms, an upper bound since the phase starts before
the click. In each mixed run the first of the consecutive Resets
was replaced again before a comparable frame was recorded. Its
settled interval is known, its visible interval **NOT MEASURED**.

Local receipts are under `testcases/outputs/sandbox-20261214/s12/`.
The two session directories are `full1440` and `full1050`. See
`resets`, `fence-verify.log`, `pose2.log`, `trace.json`,
`replay-table.log`, `regression.log` and `perf.log`. Compression with
a digest check reduced this evidence from 963 to 113 MiB. The
per-tick reports and session traces are gzip files. Restore a trace
with `gzip -dk session-trace.json.gz` in its directory before running
the offline summarizer again.

After timing, the shared checkout acquired further changes to the
ordered field consumer and displacement texture updates. Type checking
and 93 affected desktop tests passed on the combined sources. The
timings above apply to the earlier measured desktop bundle.

### Sandbox solver and cut processing (S13, December 19)

Follow the [S12 app protocol](#sandbox-mixed-tool-performance-s12-december-19)
at both sizes with solver 1 and no law override. The opt-in mixed session
now checks the unpowered drill's own steering sequence for a native
force limit. A contact flag on an accepted pose also occurs on an ordinary
touch. It cannot establish that the cap was reached. Rotary counts cover
all material removed on the approach. The liquid check pairs the actual
irrigation and Frazier application intervals in the same episode and
cycle. The scissors approach uses a displayed vessel or a retained
vessel sample projected onto the displayed field. It requires a cut,
new native vessel damage, a new open wound with positive flow near the
target and an increase in cumulative blood volume supplied. The field
observer separately records a rise in the blood ledger with an open
flowing wound from any tool. Failed approaches and missing evidence
remain in the receipt. These exercises use ordinary tray and steering
inputs. The programme still measures persistence on revisiting site A.

**Native changes.** Each first Chebyshev increment can be written when
the fine residual or restricted coarse right side is available. The last
fine smoother writes one dot product per node. Component sums still visit
nodes in order. The first orthogonalization candidate has no predecessors,
so its operator product and energy are already available. The reductions
reuse the direction buffer before its first use and the right side after
the warm start and unloaded-component check. The sparse product assigns
whole rows by block count on intermediate levels. The thread pool counts
unclaimed tasks down. A worker acquires a task before reading the callback
and publishes completion after its last access. The publisher only signals
workers that may be asleep.

The cutting family samples independent rows of the distance field against
the same pre-edit deformation. Each task has room for one cell of points.
Fragmentation retains all the points for the ordered stroke reduction.
Tear distances already come from strain slabs. The grid edit stays on
the tick thread after completion of all rows.

For the previous passes, row scheduling, worker rendezvous and cut sampling,
use `RESECTIONLAB_REFERENCE_PATHS=soft-cycle-passes,pool-locked-dispatch,cutting-serial-front`.
For the earlier kernels include the S12 controls too. The new differential
tests are in `tests/test_physics_soft.py` and `tests/test_physics_cutting.py`.
The latter compares every tick through puncture, restore and reversed task
order on four workers with serial sampling on one worker.

**Loaded diagnostic.** In recording `4c1647b9` restore the state after tick
4660 and replay the next 180 ticks. Retain every goal and publication.
The uninterrupted replay and restored runs agreed on the final digest
and the full sequence of initial and final residuals, iteration counts by
round, convergence and active contact counts. All times below are ms.
This slice isolates work during the cut and is separate from acceptance.

| Same build, four workers | Mean tick | Tick p95 | Mean cutting | Mean soft | Mean CG |
| --- | ---: | ---: | ---: | ---: | ---: |
| S12 controls for the S13 changes | 78.38 | 145.65 | 6.09 | 60.57 | 47.57 |
| S13 | 70.15 | 130.71 | 2.65 | 55.84 | 43.12 |

Counting component activity over 2,565 solves showed 2.1% inactive fine
block visits. No inactive-component skipping was added. Balancing sparse
products only above 4,096 blocks took 76.23 ms against 75.34 ms with the
original row schedule. Lowering the parallel threshold to 1,920 blocks
gave 73.36 ms, then 73.60 and 73.64 ms bracketing a 76.36 ms control.
A separate ThreadSanitizer run covered 105,000 pool dispatches, including
sleep, changing worker counts and reversed order.

**Geometry worker.** Fixed-size interior tiles reuse one 16³ work area.
The stencil shares retained distance arrays with the edge cache. One
16-bit mask per row records needed samples and another records which
have owners. A sample at a fixed local coordinate in the same tile can
only have its own grid cell as owner. Variable-size rim regions keep
independent storage. The two trial runs and the integrated build matched
all 223 A9 fresh-build hashes, including normals, tissue, depth and patch
columns. Worker p95 on the 222 updates was 20.01 and 19.71 ms on the
bracketing controls, 18.49 and 18.84 ms in the trial and 17.59 ms after
integration. These are offline worker times.

**Frozen workloads.** The S13 native build `4c00b9b4` at base
`d97f2a0f` reproduced all six original digests. Of 31,686 ticks,
665 exceeded 25 ms, down from 1,158 for S12. The permuted run with
restore at 500 on `94347450` matched again. The standalone thread
trace counted zero Python entries in 242 ticks.

| Recording | Ticks | p95 ms | Over 25 ms | Slowest modeled 10 s, ticks/s |
|---|---:|---:|---:|---:|
| 4c1647b9 | 6313 | 29.28 | 474 | 10.8 |
| 02d3d177 | 4546 | 15.98 | 24 | 39.8 |
| cea67453 | 4469 | 15.34 | 32 | 39.8 |
| afa3872c | 8227 | 15.21 | 102 | 39.8 |
| bda8d72f | 7194 | 14.40 | 33 | 39.8 |
| 94347450 | 937 | 5.97 | 0 | 40.0 |

The separate four-worker run of `4c1647b9` with all three S13 reference
selectors took 59.11 s of native time at load 2.97, against 55.23 s
at load 3.31 enabled. Tick p95 was 31.21 and 29.28 ms respectively,
with 560 and 474 ticks over budget. The earlier profiled HEAD result
was 54.85 ms. Run load differed across these single passes.

**Integrated results.** FAIL on M2 Pro, 16 GB, prepared PTNT_9458.
The serial 600 s runs used seed 20261203, recording off, solver 1
and the standard 40 Hz clock. Each row uses the same run at that size.
The window sweep includes view probes and every fully active interval.
The two trajectories diverged during drilling. Size alone cannot
explain the timing difference.

| Measure | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Elapsed seconds | 611.11 | 600.08 |
| Active ticks / all episode ticks | 6,915 / 6,999 | 23,541 / 23,673 |
| Session rate, ticks/s | 11.37 | 40.00 |
| Active rolling 10 s range, ticks/s | FAIL 2.0–40.4 | FAIL 36.5–43.5 |
| Active tick median / p95 / max, ms | FAIL 3.48 / 465.14 / 492.89 | PASS 3.61 / 20.71 / 89.73 |
| GPU-fenced fps, session / rolling minimum | FAIL 43.57 / 22.7 | FAIL 44.35 / 23.9 |
| First physical response timed / all inputs | 134 / 178 | 383 / 503 |
| Physical p50 / p95 / max, ms | FAIL 110.3 / 4272.5 / 30926.6 | FAIL 89.8 / 868.2 / 4207.4 |
| Physical meter lost / unexplained | FAIL 0 / 2 | FAIL 0 / 11 |
| Maximum owed ticks / trend, ticks per minute | FAIL 17,438 / +1918.99 | PASS 33 / +0.07 |
| Stale / metered frames, 5% gate | PASS 1124 / 26671 (4.21%) | FAIL 1716 / 26380 (6.51%) |
| Python calls on the native tick thread | PASS 0 | PASS 0 |
| Highest sampled physical footprint, MiB | PASS 4545.2 | PASS 4338.1 |
| Renderer / GPU / main / sidecar working-set growth, MiB/min | FAIL +27.86 / +1.77 / +2.98 / −30.75 | PASS −1.87 / −15.90 / +7.63 / −45.83 |
| Pause and resume | PASS 1 | PASS 4 |
| Scheduled Resets / maximum settled ms | NOT MEASURED 0/3 | PASS 3/3, 869 |

The physical footprint samples, taken every 30 s, also warrant a
per-process check. The post-initial renderer slopes were −10.32 and
+48.46 MiB/min. The remaining process slopes were at most +1.60.
The 1050 renderer therefore fails the physical growth target even
though the harness working-set trend passes. A fitted slope alone
cannot establish a leak. The original harness still flags *any* stale
frame, which fails in both runs. Few poses changed in the long stalls.

In 26,612 and 26,162 comparable frames the installed wall matched
the wall at the presented pose. The 3 and 29 field revision lags
crossed only unchanged publications. There were 59 and 218 frames
without a comparable wall and 1,154 and 1,751 unsettled field samples.
Zero mismatches across *all* frames remains **NOT MEASURED**.
The physical meter leaves two unexplained inputs at 1440, one
hidden release and one off-screen steer. At 1050 it leaves four
hidden, four off-screen and three applications without the requested
physical change. Hand cards receive no credit.

During the 1440 run the first rotary removal was at revision 5608.
The field at 5609 showed an open flowing wound and 37.965 mm³ of
new blood. The cumulative increase reached 27,884.351 mm³. On the
1,527 ticks over budget, the fluid family alone took 457.29 s.
The next tool exchanges and hold attempt stalled. The programme
never reached a Reset boundary. At 1050 the blood ledger stayed
at zero. Of 547 over-budget ticks, 309 were in cutting and 88
in cutting with a hold. Soft and contact accounted for 10.66 and
5.16 s respectively on over-budget ticks.

Both sessions saw an unpowered force stop but neither matched it
to the probed bone location. The paired impact and drill check
**failed** at both sizes. The larger run removed 6,577 samples
by rotary action, the smaller run zero. The first paired liquid
exercise at 1440 irrigated 31.000 mm³ and aspirated 21.916 mm³.
At 1050 irrigation was positive, aspiration zero. Neither session
established a scissors-induced bleed. At both sizes the removed
cells, hold and liquid persisted on leaving and returning to A.
The vessel blocked further cutting there at 1440. Further removal
after return was confirmed at 1050.

At 1050 the cut worker and install times reached 76.5 and 53.1 ms
p95, and waiting on prior credit reached 92.9 ms p95. These intervals
can overlap. Off-screen travel is also material. One placement in the
1440 run took 29.5 s to show the inserted tool. There were 1,131
completed frames with the tip outside the view between the accepted
placement and first visibility. The slow native clock amplified the
time taken to travel the approach. The harness keeps these inputs.

**Reset and visual checks.** Independent warm-up plus ten cut/Reset
cycles per size reproduced the baseline every time. Maximum warmed
settled times were 667.4 and 695.7 ms. From phase start to a non-stale
GPU completion with matching pose, field and wall the maxima were
706.9 and 725.6 ms. Footprint changed by −246.1 and −276.2 MiB
from warm-up to cycle ten. In the smaller mixed run the second
consecutive Reset replaced the first before a comparable fence,
so the first visible interval is unknown. The other two were at
most 934.5 ms. Separate recorded motion checks showed approach,
removal and withdrawal at both sizes, including long periods with
the tool out of view and close views of the openings. The short
checks reached both matched impact and rotary removal. They do
not qualify the timed sessions or resolve the S12 occlusion concern.

S13 evidence is local under `testcases/outputs/sandbox-20261214/s13/`.
See `table.log`, `compare-ref.log`, `audit.log`, `pose.log`,
`full-phases.log`, `visible.log`, `fence.log`, `full1440`, `full1050`,
`motion1440`, `motion1050`, `reset1440` and `reset1050`.

**Regressions before the bleeding optimization.** The two Python
runs passed 167 and 377 checks respectively. Two were skipped and ten
were expected failures. This includes the six opt-in native timing
checks. D1 remained held out. The checks on the fast physics reference
cases require their recorded outcomes, including known failures. The
slow cases were not requalified. The production desktop built and
type checked. The final desktop counts were 465 Electron, 1,097
renderer and 839 viewer tests passed.

**Sustained bleeding follow-up.** A diagnostic uses the same prepared
scene as `4c1647b9`. From its initial snapshot the existing external cut
test API removes all remaining samples in vessel cells 3129168, 3128979
and 3158652, then adds 0.5 mm³ of irrigant per cell. Run the default
40 Hz physics unpaced, retaining all adaptive substeps. Restore after
250 ticks and time ticks 251–276. This is a separate pressure workload.
It cannot reproduce the interactive drill path or its wall time.
Earlier probes of nearby venous cells opened wounds at negative
effective pressure and supplied no blood. A prefilled arterial box
supplied blood but did no iterative pressure work in the sampled ticks.

The hot solve repeats two triangular sweeps and a matrix product. A
pressure row now packs the six possible neighbours and their coefficients
once per substep when at least 32 rows are coupled. Grouping by depth
of the lower-triangular dependencies makes independent divisions
available together. Every neighbour still contributes in face order,
and reductions still visit the original node numbers in order. Zero
padding reads a signed zero chosen separately for each operation.
The factor, right sides, stopping rules and limiters stay unchanged.
In the separate source search, the final geometry stays constant
through the substeps. Up to four source cells reuse the ordered
prefix of their breadth-first searches for this tick. Each deposit
checks the current room again. The old search still handles extra
roots and swept-solid displacement. The per-root depth limit is
unchanged.

| Same 26 ticks, mean ms | Whole tick | Fluid | Pressure CG | Sources |
|---|---:|---:|---:|---:|
| Pre-change build | 114.92 | 110.86 | 87.86 | 6.25 |
| Source routing only | 107.86 | 103.73 | 86.24 | 0.81 |
| Packed rows, original order | 116.65 | 112.66 | 89.92 | 6.03 |
| Packed rows by depth | 71.02 | 66.91 | 43.40 | 6.15 |
| Final build, both reference selectors | 106.41 | 102.38 | 79.63 | 6.08 |
| Final build, both enabled | 63.81 | 59.75 | 41.81 | 0.78 |

Use `RESECTIONLAB_REFERENCE_PATHS=fluid-scalar-pressure,fluid-source-bfs`
to repeat the control. All variants reproduced the same final digest
and the same per-tick counts. The final build also matched the control
at each of 36 ticks including restore halfway through. There were
52,416 iterations, 504 adaptive substeps and zero missing quanta.
The checked-in differential test is
`tests/test_physics_fluid.py::test_arterial_overflow_matches_reference_through_restore`.
The independent native trace counted zero tick-thread Python calls
in 242 ticks. Local diagnostic receipts include `artery.log`,
`press-control.log`, `press-integrated.log` and `blood-exact.log`.

**Final integrated rerun with the pressure and source changes.**
Build `78fc8f7a` still **fails** acceptance. All six recording digests
and the permuted restore matched again. Of 31,686 ticks, 655 exceeded
25 ms. The loaded `4c1647b9` recording took 54.72 s of native time,
with p95 29.06 ms and 467 over budget. The other five p95s ranged
from 6.08 to 15.93 ms. All 71 fluid and fast reference checks passed.
This last regression pass focused on the changed family. The broader
suite above ran before the fluid edits.

The two new full sessions used the same desktop, seed and measurement
protocol. There was no blood increase in any of the eight episodes.
These runs leave active bleeding under integrated load **NOT MEASURED**
on the final build. The improvement on the controlled arterial workload
cannot be inferred from the live session differences.

| Final gate | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Elapsed seconds | 601.85 | 600.69 |
| Active ticks / all episode ticks | 23,615 / 23,744 | 23,489 / 23,625 |
| Session ticks/s | 40.01 | 39.87 |
| Rolling active 10 s range, ticks/s | FAIL 11.1–73.5 | FAIL 18.4–61.7 |
| Active tick median / p95 / max, ms | FAIL 3.88 / 27.74 / 211.82 | PASS 4.41 / 20.90 / 279.75 |
| Completed fps, session / minimum rolling 10 s | FAIL 40.84 / 20.7 | FAIL 42.87 / 29.2 |
| Visible physical response timed / all inputs | 323 / 528 | 312 / 419 |
| Physical p50 / p95 / max, ms | FAIL 125.0 / 1487.4 / 16355.8 | FAIL 94.3 / 1024.6 / 4208.2 |
| Field meter lost / unexplained | FAIL 0 / 69 | FAIL 0 / 10 |
| Maximum owed ticks / slope per minute / final | PASS 336 / −0.94 / 0 | PASS 216 / −0.37 / 0 |
| Stale / metered frames | FAIL 2672 / 24390 (10.96%) | FAIL 1579 / 25541 (6.18%) |
| Python entries in native ticks | PASS 0 | PASS 0 |
| Peak sampled physical footprint, MiB | PASS 4468.1 | PASS 4440.1 |
| Renderer / GPU / main / sidecar physical growth, MiB/min | FAIL +41.39 / +9.21 / +2.71 / −14.08 | FAIL +61.72 / +6.01 / +1.52 / +1.64 |
| Renderer / GPU / main / sidecar working-set growth, MiB/min | FAIL +96.99 / +1.01 / +22.63 / −8.38 | PASS −33.72 / −13.51 / +2.44 / −43.21 |
| Pause and Resume | PASS 4 | PASS 4 |
| Mixed Resets, maximum settled ms | PASS 3/3, 810.5 | PASS 3/3, 872.1 |
| Persistent removal, hold, liquid and further cutting | PASS | PASS |

Neither run accumulated debt across the session. Both had large
transient queues and caught up outside the 1% band. At 1050 the
fixed-window minimum was 30.2 fps. Sweeping all windows caught a
29.2 fps interval. On over-budget ticks soft mechanics consumed
47.12 and 22.23 s, contact 8.21 and 4.61 s. The 1440 drill phase
took 20 ticks, all over budget. The 1050 approach recorded 117
over-budget ticks. The engine reported rotary removal of 476 and
3,923 samples respectively. Neither force limit was matched to the
probed bone surface. Paired irrigation and aspiration passed at
both sizes. The scissors attempt at 1440 did not establish outflow,
and the 1050 approach did not establish a closure on a vessel.

Over 24,146 and 25,234 comparable GPU completions no wall differed
from the published wall at the displayed pose. The 66 and 12 known
field revision lags crossed only unchanged fields. There were 244
and 307 unknown walls and 2,705 and 1,616 unknown field comparisons.
The all-frame zero-mismatch gate remains **NOT MEASURED**. Among the
1050 unexplained inputs a cancellation 0.9 ms before the Reset phase
lacked an effect row. It remains unexplained. Off-screen and hidden
tools account for all 40 preserved examples at 1440. For cuts the
worker took 91.4 and 65.8 ms p95, installation 63.4 and 50.0 ms,
and the prior-credit wait 106.4 and 96.3 ms. The p95 time from
physical effect to GPU completion was 299.7 and 235.4 ms.

Local receipts include `flow-table.log`, `flow-tests.log`,
`trace-flow.json`, `flowrun1440`, `flowrun1050`, `flow-audit.log`,
`flow-pose.log`, `flow-phase.log` and `flow-visible.log`. For a
compressed trace use the S12 decompression command above.

**Final warmed Resets and motion.** After one warm-up, ten repeated
cut/Reset cycles restored the baseline every time at each size. The
maximum times to settle were 676.7 and 701.8 ms. The first matching
GPU completion at revision one came within 725.7 and 730.3 ms from
phase start respectively. Total physical footprint changed from
4,478.3 to 4,301.2 MiB and from 4,203.3 to 3,767.2 MiB. Both the
time and retention gates **pass** on these dedicated runs. Each
mixed run replaced its first Reset before a comparable frame. The
other mixed Reset fences arrived within 975 ms. See `flow-fence.log`,
`flowwarm1440` and `flowwarm1050`.

Separate recordings of the final build at both sizes showed tool
travel, changes to the cut and long periods with the working tool
out of view. Black gaps appeared around the opening during the
drill sequence in both recordings and persisted into later frames
at 1050. The cause is unresolved. Frozen worker array hashes do
not establish end-to-end visual fidelity. No cosmetic changes
were made. See `flowmotion1440` and `flowmotion1050` for the
diagnostic videos and sampled frames. These short runs are excluded
from the performance table. The S13 reports and traces were
compressed after verifying the uncompressed digest of each file.
