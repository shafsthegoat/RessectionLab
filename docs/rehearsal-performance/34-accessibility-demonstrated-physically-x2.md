# Rehearsal performance · Accessibility demonstrated physically (X2, December 21)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Accessibility demonstrated physically (X2, December 21)

**What a user can find out today, on PTNT_9458's prepared exposure, with ordinary controls only.** A user can point at a place where the working view draws tumour. F shows the CUSA cannot reach it: the tool stops 5.5 mm short on a reconstructed vein at the hand's 10 N cap. Space is refused with *Cannot cut here. a vessel blocks the cutter before it can reach tissue it can fragment*. A brain retractor pointed onto the cortex beside the place and pushed with W also stands on a vein. It moves the drawn target by 0.007 mm and does not change access. **The demonstration's positive half is NOT DONE:** reaching the obstructed tumour after a change of exposure, removing it there and seeing the removal persist were not shown. The reasons are recorded below, each with its owner. The verdicts are read from the engine's state, not from the Bring query:

- the accepted POSE: tip, axis, contact flags and the slot's `reactionN` (2e2f5fc7);
- the read-only touching query on a copy of the world: what the posed tool touches, by region, and how far into it;
- `requestView` of `removed` and `nativeWorldV1.placed`: emptied cells, placed instruments with `reactionN` and `holdingForceN`;
- the app's own picks: the surface under a pixel, and the material along the camera ray through it.

The Bring query's answer is recorded beside each verdict as the query's answer. Where the query and the physical outcome disagree, the row is listed for the Bring owner (W3).

Runs are hidden at 1440×900 on private exports: 56973a2e (rows marked †), then d4c1ec17 (native built from 8d169015's sources; no native source changed up to e283611f), with "reference paths: none (app defaults)". Folders are under `testcases/outputs/sandbox-20261220/x2/runs/`. The tick numbers are indicative only: load was 2.4 to 9 and swap 3.0 to 4.3 GiB, because six units shared the machine. **No 1050×720 run was made (NOT DONE).**

**Item 1: X1's `--access-check` stages today (`access-1440`†, 186 s, load 2.9 → 1.1).**

- `reach`: steered by hand (arrows to line up, then W) toward T2, the tumour under the bone rim, the CUSA stops 16.7 mm short at the contact limit. The card reads *Touching · contact limit reached / Stopped on Cerebral cortex, Vein.* The query offers T2 as a site pressing through cortex and white matter.
- `retract`: FAILED. On 56973a2e a pointed Bring that stopped short at contact was drawn back out, so G held nothing. This was fixed by e283611f and d4c1ec17 after this unit's report.
- Not ordinary controls in X1's stages: targets chosen offline from the scene's label grid (a user cannot see it); reach counted through the `sandboxWorkingSite` IPC over a 20-point label-grid sample; the touching query called directly; arrow durations solved from the engine's tip pose (a stand-in for the user's eye). New X2 stages select tumour by the app's own along-ray material (`tumor`), which is what the view draws. C1's coordinates were found that way and are kept in the options file.

**Item 2: what the view draws, and what physically stops the tool.**

| | Number or text | Evidence |
| --- | --- | --- |
| Drawn tumour in the default 1440 working view | 5 places 3 mm apart on a 36 × 36 grid of the app's along-ray picks (X1's offline census: 28 places) | `physical-1440`† |
| C1 [−0.8, 20.4, 95.8] (upper-left edge of the exposed cortical strip, under the reflected dural edge) | Drawn: the along-ray material is `tumor`. F: *The right instrument stopped 2 mm short of the working point at contact. Press F again or steer it the rest of the way.* With W the tip stops **5.52 mm** from the drawn point. Touching: **Vein** (gap 0.21 mm, stiff); POSE `reactionN` **10.0 N** (the hand's cap). Space: *Cannot cut here. a vessel blocks the cutter before it can reach tissue it can fragment.*, 0 cells emptied | `demo-1440`, still `x2-demo-1-cusa-stopped` |
| C1, the query | `site` (a registered cortex site 0.5 mm from the point): the query offers what the engine stops. **Disagreement row for W3** | `demo-1440` |
| C2 [2.7, 18.7, 97.6] | F then W: the tip reaches 1.35 mm from the drawn point but touches only **Vein** (0.04 mm, at the contact limit), never tumour | `physical-1440`† |
| Drawn place [17.4, 17.4, 89.3] | Reached: tip 0.67 mm away, touching Tumour rim (−0.58 mm gap) and Dura 0.85 mm | `physical-1440`† |
| T2 (under the bone rim, not drawn in the default view) | Steered stop 16.7 mm short on Cerebral cortex and Vein; the query offers a pressing site | `access-1440`† |

So C1 is a tumour place the view draws and the CUSA cannot reach. Here geometry (the reconstructed vein over and beside it) and the contact law decide. The card after F does not name the vein, so a user learns it only from Space's refusal (gap below).

**Item 3: changing access at C1.**

- **(b) Retraction** (`demo-1440`): CUSA withdrawn; the left hand's brain retractor was taken from the tray, pointed by F onto the cortex at [0.06, 10.17, 94.27] (it stays where it met tissue since d4c1ec17) and pushed with W for 1 s.
  - The blade travelled 3.36 mm after touch and stands in Cerebral cortex 0.43 mm, on Vein 0.05 mm, with white matter at −0.26 mm.
  - POSE `reactionN` was 7.50 N. This is the hand pushing against the vein, which is stiff and fixed in this model, not tissue load: brain at 0.4 mm carries milli-newtons.
  - The drawn surface at C1 moved **0.007 mm**. The CUSA brought again stopped at the same 5.52 mm on the same Vein (its shaft also touched galea 0.95 mm), and Space was refused the same way.
  - **Retraction did not change access at C1.** Every push met a vein within a millimetre of cortex.
- **The hold.** Hold probe (`holdprobe4-1440`, same cortex place):
  - W 1 s took the hand's `reactionN` to 2.50 N, again against Vein and Tumour rim, the fixed stiff labels.
  - G gave *Holding tissue* with a placed retractor of `reactionN` **0.0023 N** (`holdingForceN` 5). That is all the soft load there was.
  - When the tray placed the retractor itself (`holdprobe2-1440`), it rested on a Vein: the card read *Holding tissue / Stopped on Vein.* with placed `reactionN` [0, 0, 0], still *stays in the field holding tissue* after the hand took the suction, and 0 N at 30 s.
  - A hold that keeps cortex loaded and displaced after the hand takes another tool was **not shown** on this patient. Whether it would on cortex clear of vessels is NOT MEASURED.
- **(a) Another approach angle** (`tilt-1440`, load 2.9–5.1): from the stop, the user backs off with S for 1.2 s, tilts with Shift+arrow, lines up again with the arrows and feeds with W.
  - Six tilts were tried: Shift+Left, Right, Up and Down for 1.2 s (36°, 36°, 31°, 31°), then Shift+Left 2.4 s (72°) and Shift+Down 2.4 s (63°).
  - **0 of 6 reach C1.** Five stop 4.95 to 6.10 mm short on the Vein, at the hand's 10 N cap (`reactionN` 9.69 to 10.0 N). Two of those five also press scalp and galea (0.93 to 0.99 mm) with the shaft.
  - The 72° tilt stops 20.0 mm short on scalp (0.82 mm) and skull bone (0.02 mm).
  - The physical working freedom at C1 is 0 of 6 tried directions. The query still offers `site`.
- **(c) A larger opening:** not attempted; the bone and dura opening belongs to the bone unit.

**Items 4 and 5: NOT DONE.** Removal at C1, release and persistence, and two instruments at a reached point all need a reach first, and C1 was reached neither by a change of angle nor by retraction. The demo run still exercised the controls: after the left hand withdrew the retractor, the drawn surface at C1 moved 0.005 mm over 10 s, and 0 cells were emptied, so there was nothing to persist. A tool exchange (CUSA, suction, CUSA) and a visit to B and back left the CUSA again 5.53 mm short on the Vein.

**Ticks in `demo-1440` (p50 / p95 / worst 10 s p95, ms; load).** Step 1: 0.86 / 4.33 / 24.8 (load 5.4). Retraction: 0.80 / 5.07 / 21.8 (5.1). Second Bring: 4.41 / 5.70 / 10.1 (4.4). Release: 4.07 / 17.2 / 40.0 (4.0). Return: 0.58 / 1.53 / 32.1 (3.0). Swap was 4.1 GiB of 5.1.

**What this shows and what it does not.** It shows the geometry of this reconstruction (tumour, cortex, dura, bone and the reconstructed veins), the instruments' shapes and the modelled contact response:

- veins and the tumour rim are fixed stiff labels;
- brain stiffness is estimated (ASSUMED);
- the hand's cap is 10 N.

It does not show that a reach would be safe. Tracts, function, vessel completeness below the imaging's resolution and retraction injury are UNKNOWN here. Nor does it show that the operation will go this way. That the vein over C1 cannot be displaced is **a limit of the model, not anatomy's verdict**.

**Gaps, by owner.**

- **Hold law (bone unit).** A placed retractor carries only the soft load at the moment of G, and the card's *Holding tissue* does not say when that load is about 0 or the blade rests on a vessel. Evidence: `holdprobe2-1440`, `holdprobe4-1440`.
- **Model (soft-solve / contact).** Veins and the tumour rim are undisplaceable, so no retraction can move a vessel off a target.
- **Bring (W3).** The query offers C1 (`site`) while the engine stops 5.5 mm short on a Vein. A pointed Bring's card no longer names what stopped it (691683fe), so on C1 the vein is named only by Space's refusal. The touching query names it, so the card could too.
- **Usability.** Tab does not change hands while a just-clicked button has focus (by design, `sandboxHotkey`); a user must click the hand's card. Tumour and cortex look alike, so a user cannot tell where tumour is drawn: there is no pointer readout of the material under the pointer.
- **Renderer.** The stopped hand's vein is not visibly drawn at the contact in the working view. In `x2-demo-4` the inserted CUSA is out of sight under the scalp edge.

**Regression check (item 7): NOT DONE as specified.** `--access-check demo` asserts these physical facts in `out.verdicts`: drawn, inaccessible before, stop distance, retractor reaction, reached after, removed at target, kept after release, exchange and return. The demo ran in 80 s after the app was up. It is not yet a pass/fail gate, because no reach exists to assert.
