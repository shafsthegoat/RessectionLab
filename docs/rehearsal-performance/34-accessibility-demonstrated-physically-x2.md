# Rehearsal performance · What the CUSA can reach at the tumour margin

Part of [Rehearsal performance](../rehearsal-performance.md).

<a id="accessibility-demonstrated-physically-x2-december-21"></a>

### What the CUSA can reach at the tumour margin

**A venous sinus stands in front of the margin.** In the prepared exposure of PTNT_9458 the engine holds a band labelled *Vein* between the opening and much of the drawn cortex, on the image-left half. On the contrast T1 it is a bright midline tube under the inner table with the falx below it (the superior sagittal sinus, a reading by eye, not reviewed), with smaller blobs beside it (lacunae or bridging veins) and thin sheets along the dura where enhancement is faint. No tool can move it, and none should. Down the prepared corridor, 253 of 613 sight lines through the opening meet it before cortex (median 3 mm thick, its near face a median 6 mm in front of the cortex).

| Part | Evidence | What it is |
| --- | --- | --- |
| That there is a venous structure | scan evidence (T1c with gadolinium) | 10–18 mm wide, median 2–4 mm thick on four coronal planes |
| Its outline on the working grid | model estimate (SuperSynth `Vein`, resampled 1 → 1.2 → 1 mm) | not materially fatter than the enhancement: 98 % of the 1,141 vein cells in the opening lie within 1 mm of an enhancing voxel, none over 2 mm; 22–34 % of its area in a plane is edge voxels below half-maximum enhancement |
| Tumour at C1 | model estimate (Raidionics on FLAIR, unreviewed registration) | C1 is at the outline's edge; whether that tissue is tumour is UNKNOWN |

The working view draws the band. It did not: the source vessel tubes had replaced every vessel layer, and they do not reach this sinus (nearest tube 9–13 mm; the angiography's field of view ends below it). The tubes now stand in for a vessel region only where they draw at least 90 % of its voxels (angiography 100 %, `Artery` 67 %, `Vein` 21 %), so the last two keep their own surfaces. Of the field's sight lines on which a `Vein` cell is the first thing a tool can be stopped by, the view draws vein there on 401 of 428 (1440×900) and 448 of 486 (1050×720); on the rest, dura or pia is drawn a median 2.7 mm behind it.

**Result at C1.** With ordinary keys and pointer from the same start, the unpowered CUSA stops on the sinus 4.6 mm short going straight and arrives leaned 60° under it (0.2–1.5 mm), against the modelled tumour rim and the vein. No tissue was removed and no injury was recorded. Powered removal at C1 is NOT MEASURED. Both places were run in the hidden app at 1050×720 and 1440×900 with the folded flaps as obstacles (`93ae8435`, movedBodyRevision 3, contact `projectionRevision` 4, December 25). With C1 and P3, the P3 lean taken toward the right, all seven of the driver's checks pass at both sizes (below); run with P2 alone, *one trial reaches* and *one trial is stopped by its shaft* both fail.

**Run it.** `desktop/electron/verify-live-practice.cjs … --sandbox --access-check angles --access-options @FILE`, driver `desktop/electron/live-sandbox-access.cjs`. Each trial starts from **Reset** (same removal, holds and tool pose, checked), lines the tool up with the keys and feeds with **W**. The verdict is read from the engine: the accepted pose and forces, and what the posed tool touches at its tip and against its shaft. The Bring query's answer is never the verdict. The driver lines the tool up from the engine's accepted tip pose and the tissue's displacement rows, having orbited until it looks along the shaft: an operator does this by eye. It fails unless the starts match, every stop has a named cause, at least one angle reaches, one is blocked, one is stopped by its shaft, and the hand card names that cause. The options used:

```json
{"caseHash":"sha256:8ead770418b4a72b9228e503b0a9b4f0ea16ad0923b0ab2fcca64d4415e7e9d4","slot":"right","tolMm":2,"backOutMs":8000,
 "targets":[
  {"name":"C1","ras":[-0.8169,20.3941,95.8241],"key":2420432,"angles":[
    {"name":"down the prepared corridor","axis":[0.204,-0.232,-0.951]},
    {"name":"leaned 60 degrees under the vein","axis":[-0.742,-0.083,-0.665]}]},
  {"name":"P2","ras":[17.4,17.4,89.3],"key":2744556,"angles":[
    {"name":"down the prepared corridor","axis":[0.204,-0.232,-0.951]},
    {"name":"at the place, leaned 60 degrees toward the bone rim","axis":[0.646,-0.734,-0.207],"backOutMs":0,"atPlace":true}]}]}
```

The same stage is run on C1 and P3 (the third place below) by putting this target in P2's place; nothing else changes:

```json
{"name":"P3","ras":[4.4895,13.1985,97.2408],"key":2389056,"angles":[
  {"name":"down the prepared corridor","axis":[0.204,-0.232,-0.951]},
  {"name":"at the place, leaned 85 degrees toward the right","axis":[-0.9509,0.0398,-0.3068],"backOutMs":0,"atPlace":true}]}
```

**Measured** (distance from the accepted tip to the place; neither place was displaced).

| Place and angle | 1050×720 | 1440×900 | Met at the end |
| --- | --- | --- | --- |
| C1, down the corridor | not reached, 4.61 mm, 10 N | not reached, 4.61 mm, 10 N | vein at the tip |
| C1, leaned 60° | reached, 1.49 mm | reached, 0.18 mm | tumour rim and vein |
| P2, down the corridor | not reached, 7.76 mm, 10 N | not reached, 7.76 mm, 10 N | folded dura flap at the tip |
| P2, leaned toward the rim | not reached, 9.13 mm; turn stops 52° short | not reached, 9.02 mm; turn stops 52° short | folded scalp flap against the shaft; folded dura flap at the tip where the turn stops |

P2 is closed by the folded dura flap as prepared: the tool stops on it 7.8 mm short going straight, and the lean, which starts there, ends 9.0–9.1 mm short. It turns about 11° from the corridor, toward the venous side rather than the rim, and stops. The bone-rim limit measured at P2 before the flaps were obstacles was reached through them. The C1 distances depend on how the driver lines the tool up on screen: over December 25's runs the straight feed stopped 4.6–5.6 mm short and the leaned one arrived at 0.2–2.0 mm (cause not separated).

The hand card names the stop: *Touching · stopped on Vein at the tip · 10.0 N* (C1, corridor) and *… stopped on Dura (assumed) at the tip · 10.0 N* (P2); where the P2 lean stops it adds *Subcutaneous tissue and galea against the shaft*. A folded flap is named by its tissue, not as a flap. On December 24, **F** on C1 read *The right instrument stopped 6 mm short of the working point, on Vein at the tip: the offered way does not get past it. Steer it by hand or point at another place.*, and the Bring query still answered `site` for C1.

**A third place, in the open strip (P3).** Chosen from the picture alone: the cortex between the sinus and the folded dura, pointed at (pixel 590, 430 at 1050×720; the same place at 1440×900) and brought with **F**.

With the repository's stage, unchanged, and P3 in P2's place (run line above), all seven checks pass at both sizes. Straight down the corridor P3 is reached (1.5–1.9 mm short, inside the 2 mm tolerance, nothing touched). Asked to lean 85° toward the right about the place, the shaft turns about 76° and stops on the folded dura flap with nothing stiff at the tip: the card reads *Touching · stopped on Dura (assumed) against the shaft* (0.1–0.3 N; one run adds the cortex, which is soft, at the tip), the trial counts as reached (0.7–1.2 mm) and as stopped by its shaft, and the independent check puts the shaft 0.14–0.18 mm into the flap. No injury line appeared and no tissue was removed; the card ends at 1.0–1.8 N. C1 reads as in the table, within the spread noted above. One 1440×900 run failed two checks after the same stop, the tool ending 277 mm off the place. The driver had measured its arrows by pressing them with the shaft resting on the flap, where the tool slides instead, and pressed on while its error grew; this is taken to be the cause, though that run's measurement was not kept. It now takes the arrows' directions from the view and stops lining up when a try brings the tool no closer, and three runs at 1440×900 and one at 1050×720 pass all seven.

The direction was chosen from the one-key measurements below as one whose stop the check counts: it shows that such a stop exists and is named, not that every lean meets one. Leaned 60° toward the front (the view-up key alone), the shaft stops at about 17° on the folded scalp flap, also with nothing stiff at the tip, and the check still fails: the stage's list of stiff names (`STIFF_NAMES`) predates the flaps being obstacles and has no galea.

The driver turns sideways first and then forward, so an angle's name says what was asked, not where the shaft went. The measurements by one key, and the front lean above, are from `7c236018` (projection revision 3) and were not re-run. To measure each direction, a driver step not kept in the repository fed straight to P3 (0.3–0.7 mm short) and then held one Shift + arrow from **Reset**:

| Key held | Handle turns toward | 1050×720 | 1440×900 | What stops the shaft |
| --- | --- | --- | --- | --- |
| Shift+Up | the front | 16° | 16° | folded scalp flap (named *Subcutaneous tissue and galea*) |
| Shift+Down | the back | 17° | 13° | vein |
| Shift+Left | the left, over the venous band | 24° | 25° | vein |
| Shift+Right | the right, toward the folded dura | 76° | 75° | folded dura flap |

The front and right leans are where they were before revision 3 let a tool turn away from a folded flap; the few degrees' difference on the vein is between runs. No injury line appeared and no tissue was removed. Leaning by hand, no bone limit was met at the places tried with the flaps as obstacles: the vein and the folded flaps stop the shaft first (the working-space query below, which leans a copy of the tool about the place, does meet skull bone at C1). One place in the strip was tried, so this says nothing about a bone limit elsewhere.

**Where on the modelled margin the tip can stand at all.** Over the whole tumour outline below the opening, not just C1: 1,502 places, *Tumour rim* cells at least 3 mm apart whose line back along the prepared corridor crosses no bone (the raised flap not counted), each tried from 25 directions (the corridor and 20, 40 and 60 degrees from it at eight azimuths) with the CUSA's solid stopped by bone, dura and vessels only. Soft tissue is taken to yield, so this is geometry of access, not of removal: most places lie under tissue that would have to be removed first.

| Of 1,502 places | Count | What stands against the straight way (a place can meet several) |
| --- | --- | --- |
| Tip stands straight down the corridor | 564 (38 %) | |
| Only when leaned 20–60 degrees | 865 (58 %) | |
| From none of the 25 directions | 73 (5 %) | |
| Straight way blocked (the last two rows) | 938 | vein 613 (the only thing at 424), assumed dura 436, angiography vessel 158 |

At 39 of the 73 some direction is stopped by the vein alone, and at 63 some direction by bone alone. The scalp matters little: at 4 of the 1,429 reachable places does every open direction lean on it. The labels are model estimates (dura assumed), the outline is not reviewed, and finer directions could open a few of the 73.

**With the folded flaps as obstacles** (December 25). The counts above leave the moved flaps out, as contact then did. New worlds hold them where they are posed ([movedBodyRevision 2](../episode-stream-contract.md)), and the same 1,502 places split into 327 straight (22 %), 827 only when leaned (55 %) and 348 from none of the 25 directions (23 %); a flap stands in the straight way at 601 of them (scalp 349, dura 252), 237 of which were open before. P2 itself lies inside the folded dura flap and its leaned line runs through the folded scalp flap, so neither P2 approach reaches it; C1 is clear of every flap. On the brain surface seen down the corridor, scanned in lines 1 mm apart along the opening, the strip between the vein and the folded dura is 9 to 13.5 mm wide over most of its length and 4 to 5.5 mm over about 6 mm in the middle; the CUSA's axis can stand straight in 3 to 12 mm of it. The CUSA's tip is 2 mm wide, the retractor's blade 6.1 mm, so the blade does not fit across the narrow part. This is geometry on the prepared start before anything is removed: the CUSA's solid against the flaps' 1 mm cells with the 0.7 mm route tolerance for the places and the 0.05 mm contact skin for the strip. The flaps' pose is authored (assumed): a limit of this prepared exposure, not patient evidence.

<a id="working-space-at-the-place"></a>

**Working space at the place** (`physics_clearance.surgical_freedom`). This follows the volume of surgical freedom of Houlihan, Naughton and Preul (*Front. Bioeng. Biotechnol.* 2021, PMC8076649): a cone from the target whose base joins the extreme directions the instrument can take, best-fit plane and shoelace area, normalised to the paper's height of 10 mm; the angles of attack are those between opposite directions. Here the extremes come from leaning the posed tool, with every part of its solid, about its tip on the place at eight azimuths, not from a tracked probe in fixed cadaver tissue. The paper's craniocaudal and mediolateral angles are its names for its own approaches; here the two angles are *along* a stated reference (anterior, or superior for an approach along the anterior axis: azimuths 0 and 180) and *across* it (90 and 270). Two readings are given:

- **hard limits**: only bone, dura, vessel and another instrument stop it (soft tissue yields): where the instrument can physically go;
- **touch-free**: soft tissue where it lies now also stops it past the 0.6 mm contact skin, except within 3 mm of the place: where it can work without leaning on tissue. This is the closer analogue of the paper's fixed corridor, and the reading a retraction or a removal changes.

| Place, about which approach | Hard limits only | Touch-free |
| --- | --- | --- |
| C1, down the corridor | none: the tip cannot stand there, the vein is against the shaft | none, the same |
| C1, leaned 60° | 143–144 mm³ (angles of attack 57° along anterior, 34° across); skull bone and vein on 3 of 8 directions each, dura on 2 | 139–140 mm³ (57°, 31–32°); tumour rim on 1 or 2 |
| P2, down the corridor | none: the folded dura is against the tool | none, the same |
| P2, leaned toward the rim | none: flaps, diploe, skull bone and vein are against it | none: cortex and tumour rim too |

These are the driver's queries at the place in the December 25 runs (the two sizes within 3 mm³). Without the flaps (December 24) C1 leaned read 728 mm³ (116°, 56°) and P2 down the corridor 837 mm³.

A surgeon asks for it with **Measure working space**, which the card of a tool offers once it is at rest (the same pose within 0.2 mm and 5° for 250 ms) and switched off, touching or not: it then says *Working space at the tip N mm³, M mm³ without leaning on tissue · limited most by …* (or, where no direction meets anything, how far it was leaned). It is never measured on its own (the question a resting tip asks stays the contact names): it runs beside the frame publisher, so it is given up after 1.5 s or at the next goal, and the card says it was not measured. It is taken where the tip rests, which is not the place pointed at when the tool stopped short (on top of the sinus at C1 app runs have read 5,581 to 17,492 mm³, stopped 4.6 to 5.5 mm short of a place that itself has none), and it is measured on a copy of the world of its own, so a Bring does not wait for it.

In the December 25 runs the card read 150–277 mm³ for C1 leaned and 840–1,350 mm³ where the tool stopped on the sinus.

**It is sensitive to where the tip is.** The limits lie within millimetres of the pivot, and the cone's volume grows with the square of the tangent of the lean (leans are capped at 80°). Without the flaps (December 24), at P2 a 0.7 mm difference between the resting tip and the place changed the hard-limit reading from 838 to 1127 mm³; at C1 1.6 mm changed the touch-free one from 184 to 548 mm³. Compare two approaches at one declared place, as in the table, not two card readings taken at different tips. These are offline queries on the prepared start through the bridge command the app sends. Cost at load 4 (about 1 GB of swap in use): the hard reading 128–148 ms (114–117 pose checks of about 1 ms), the touch-free one 205–250 ms (91–107 of about 2 ms), about 0.4 s for both; the second world is built once (42 ms) and added under 10 MB to the process's 1.2 GB peak. With the brain held 6 mm aside on a copy the hard reading is unchanged and the touch-free one takes 1.4–1.8 s, so the card's 1.5 s budget can end it as *not measured*; what a resting tip asks on its own (the contact names) is 1 ms after an 11 ms copy. The measure is geometry on the model: no head fixation, no second hand unless one is in the field, and the paper's own limits (fixed tissue, one probe) do not carry over.

**What the screen shows.** At the straight stop the still shows the tip resting on the drawn sinus, and the card names it. In the leaned view the handpiece and the raised bone flap cover the place from the working camera; **Inspection-only transparency** shows the tip against the vein, and **Frame operative field** (Sandbox panel, *Field and anatomy display*) moves the slices to the tool tip, where the vein overlay is visible. The camera stood 150–171 mm from the tip with an 18.8° field; the 20 mm handpiece is drawn at 17.6 mm, so it is true to scale.

**Independent check.** `tool_overlap` in `tests/test_physics_clearance.py` reads the label grid and the tool's own solid without the engine's contact code; a fixture test holds it and the engine's touching query to the same answers on a clear pose, a tip in matter, a shaft-only interference and a pose within the contact skin, where alone they may differ (by a quarter millimetre of sampling). For the December 25 poses the folded flaps were taken from their resting cells and added where the state poses them. On the accepted poses behind the table, on the P3 poses of the stage and on the eight single-key P3 leans it finds the obstruction the engine names, and C1 is clear of every flap. The declared P2 poses themselves (tip on the place) stand inside the folded dura flap going straight and inside the folded scalp flap leaned. The contrast T1 shows the sinus, bone and dura where they lie but the flaps only at rest: where a folded flap stands is the model's authored pose, which the scan cannot confirm.

**What would reverse the comparison.** A sinus outline about 1 mm smaller, or a vein that yields (every vessel is rigid here), could let the straight approach arrive. The lean relies on the blunt-load law (overload is recorded as injury and removes nothing), 1 mm cells and the contact skin of about 0.6 mm; the 10 N hand cap decides how hard the blocked tool pushes, not whether a rigid vein moves. The blocked distance depends on how the tool is lined up with the arrows. It does not show that either approach is safe: tracts, function, vessels below the imaging's resolution and injury thresholds are UNKNOWN.

**Gaps.**

- **Flaps on the card.** A folded flap is named by its tissue (*Dura (assumed)*, *Subcutaneous tissue and galea*): the words do not say that a reflected sheet, not tissue at the place, stops the tool.
- **Vessels under the cortex** (the angiography tubes) are hidden by depth in the working view; only the slices and the inspection transparency show them.
- **Bring planning.** Its clearance sweeps leave out the CUSA's solid flat tube, and on C1 it offers a way the contact law does not complete. In an opened trough a pointed Bring took the nearest registered cortex site, 1.4–4.2 mm beside the pointed place in eleven runs, and from 3.9 mm the first stroke there removed only 0.2–1.2 mm³; the plan is unchanged, and past 1 mm the card now says how far instead of *At the working point*.
- **Retraction at C1** is not shown to change access: a blade there meets the same rigid vein.
- **Injury note.** The stream does not say which tool loaded a cell; with two candidate hands the card says *A tool pressed past …*.
- **Tumour** is not coloured apart from cortex in the working view.

<a id="scoring-a-recorded-session"></a>

### Scoring a recorded session after it has ended

`scripts/score_sandbox_session.py` measures one recorded Sandbox session from its replay, and compares sessions. It reads engine state that nobody at the controls saw, so its output is evidence about a finished run and must never be read by an operator, a policy or a driver.

```sh
PY=".venv/bin/python scripts/score_sandbox_session.py"
$PY trace RECORDING TRACE --case CASE.json          # heavy: through dev_job.py; run again to continue after 420 s
$PY score RECORDING TRACE --case CASE.json --route A --t0-tick N --t0-review FRAME.json --session RUN/live.json --series --out A.json
$PY material RECORDING TRACE --case CASE.json --at TICK TICK --out MATERIAL.json   # where every sample is, by tissue
$PY compare A.json B.json --repeat-a A2.json --repeat-b B2.json --short-a ... --short-b ... --chord BC.json --mechanics ... --band BAND.json --out TABLE.json
$PY stress-band RECORDING TRACE --case CASE.json --score A.json --out BAND.json
$PY trace RECORDING TRACE-SOFT --case CASE.json --stiffness 0.5
$PY stress-order --first TRACE:FROM:TO --second TRACE:FROM:TO --out ORDER.json
```

The case file holds what a study fixes in advance: each target's original samples (grid cell and bits, with their digest), each route's bone centre, inward line and proposed outline, the windows and moments in active seconds after t0, and the shifts of the estimated vein. It belongs to the study, not to this repository. `FRAME.json` is `{episodeId, t0Tick, frameSha256, reviewer}`: the frame someone looked at.

**What must hold before a number is printed as a score.** The trace is of this recording, case, build and session record, with every tick and saved state, and ended on the recorded state. The start is an intact head, no brain, tumour or vessel was lost before t0, anatomy is in sight through an open dural edge for a second from t0 and not before, and a reviewed frame names it. Active time is the engine's own completion time of each tick less the logged pauses. Every reason that fails is listed in `notComparable`, and the scores are then withheld; the raw readings stay.

| Score | How it is obtained | Resolution |
| --- | --- | --- |
| Opening | Open where a ray that met the layer in the whole head passes it all now; a thinned place is a recess, reported apart. The rim is read on the outer face along its own normal: centre, normal, area, longest chord, distance from the proposed outline. With it: active seconds, what was lost before by tissue and cause, and where the flaps, their hinge and seam and the freed pieces lie at t0 | 0.25 mm lattice; compare contours at 1 mm |
| Visible part of the original material | Parallel rays on the moved quarter-millimetre samples, with folds, held, placed and dropped tools and loose pieces in the way; the samples hit, over the original count. Eight lattices, down the route and in one view common to all routes. The range spans the lattices and every ray at an edge or at two equal depths. Unknown (`known`, `inSight`) where matter has no known place, a target lies past 40 mm aside or the lattices disagree. Fluid, light and recognition in a frame are not in it | 1 sample (1/64 mm³) |
| Every second (`--series`) | The same reading at each whole active second, by the same eight lattices in both views, with the tools in the head. The most that lasts two whole seconds between 60 and 180 s is what came newly in sight; one missing second leaves it unknown | 1 sample |
| Bed in sight | The driver's rule on engine geometry (cut faces over 2 mm behind the uncut surface, the blade masked) beside the app's own reading, and their difference | 0.1 mm pixel; the driver's grid is about 0.56 mm. On 15 readings of two recordings the app read 0.80 mm² more on average, from 1.55 less to 2.07 more; why is UNKNOWN |
| Tip reach | Every tick: from the aspirator's working ring to the posed cube of the nearest attached original sample, and the force on that material at the ring. Reached means 0.25 mm or less, with force, for 0.25 s; unknown where the engine and the distance disagree | 0.25 mm; the distance is good to 0.01 mm |
| Feeds and stops | A feed begins with the order that sent the tool along the line. A stop is half a second of ordered advance without progress against a force that opposes it | one tick |
| What stopped it | The engine's force and stop codes, beside a distance from the declared parts to the posed cubes. Disagreement is UNKNOWN, a tie within 0.05 mm is mixed | 0.05 mm for a tie |
| Room and paired work | Directions of the aspirator held 0.25 s on the target, in 5° bins, beside a blade that really holds tissue and with no stop on either tool, against the unpowered recheck alone. Paired work also needs an exit or separation in such a stay and both hands moved by their own orders | 1 bin |
| Retraction | How far the tissue within 1 mm of the held blade lies from where it lay before the blade came in, with the load on every tick | 0.25 mm, 0.001 N |
| Material | Each original sample, by its identity, is attached, loose, delivered, aspirated, in transit or unresolved, once; the six add up for each target and for the whole lesion or the session is not comparable. In a tick where a tool and the engine's clearing both took samples, the tick is run again without the tool to see which it took. A held piece that crosses the rim is in transit until it is let go outside and is still there. `material` prints the table by tissue at any tick, with held pieces told apart in the head and across the rim; a soft piece at the jaws that cannot be told from the tissue round it is unresolved | 1 sample |

**What is independent of the engine and what is not.** Distances, rays and joins are computed here from the samples, the declared tool shapes and the published poses. The poses themselves are the engine's: the displacement of tissue, the pose of a freed piece, and the place of a folded flap (`contact.moved_samples`). A wrong pose would not show. The gap between two tools is sampled every 0.25 mm along one of them.

**Verdicts.** `compare` names a difference only between distinct, comparable sessions of both routes from one start, with repeats of the whole attempt and of the decisive minute, the control with an equal chord, both stiffness controls and the band control present. Each ordered difference must be strictly larger than the floor, than the spread of repeats within a route and than both measurement ranges added, with one sign in every order. Otherwise the row says INCONCLUSIVE or NOT MEASURED and why; the same recording twice is refused.

**The stress tests say something about this model only.** `stress-band` moves or removes the estimated vein at every pose of the first feed and reports the first stiff contact, with everything else touched then; nobody drives on, so the dynamic effect stays UNKNOWN. `--stiffness` replays the recorded commands on a brain whose Young's moduli alone are scaled, which no one reacts to: the protocol's mechanics control is a new session. `stress-order` shows only that the engine reproduces two manoeuvres in either order.

**Cost.** Tracing steps the recorded world once and writes a state each second: 141 and 158 s for two sessions of about 17,800 ticks, 8 to 9 ms a tick at loads 6 to 18 and 2.1 GB of swap. At that rate a three-hour session (432,000 ticks) takes about an hour and 15 GiB of states; no such session was traced. `--series` steps one world through the seconds once and poses and draws again only what changed; a test holds each carried view to the one drawn afresh. Its cost on a real recording is NOT MEASURED (the earlier series, which built every second anew, took 31 minutes for 301 seconds). `material` needs the trace and one restored state per tick asked for.
