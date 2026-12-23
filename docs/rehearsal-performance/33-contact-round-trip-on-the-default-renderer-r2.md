# Rehearsal performance · Contact round trip on the default renderer (R2, December 21)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Contact round trip on the default renderer (R2, December 21)

**What a surgeon would feel.** When the CUSA is already in tissue and the hand moves, the change appears about 160 ms later at the median and about 320 ms at the 95th percentile. Roughly half of that is the engine's: queueing the command, waiting for the tick that applies it, the tick itself, and holding the unit until the previous one is installed. The other half is the renderer rebuilding the cut wall in its worker, posing it, installing it and drawing it.

**Where the time goes.** The source is R1's quiet session (`f29a0fc2`, 1440 × 900). The summarizer's own matching of each input to the frame that drew it is joined, by unit revision, to the renderer's stages, the band worker's tasks, ticks over 50 ms and long tasks (`r1/stagesplit.py`, `r1/stagecut.mjs`). Values are ms, p50 / p95. In-contact means add up to the clock's mean exactly.

| Stage | First contact, from the effect tick (n=59): 104 / 407 | Sustained: held tool, hold step (n=12): 74 / 155 | Loaded cutting: CUSA in contact, hold-cut step (n=8): 159 / 305 | Unloaded cutting: CUSA in contact, cut step (n=37): 158 / 299 | All in contact (n=89): 161 / 322 | Tool response, every input (n=420): 74 / 471 |
|---|---|---|---|---|---|---|
| input event to goal sent (renderer) | – | 0.3 / 0 | 7.8 / 201 | 6.8 / 76 | 0.3 / 49 | 0.2 / 20 |
| goal to command accepted (engine mailbox) | – | 3.7 / 6 | 5.1 / 5 | 4.2 / 6 | 3.5 / 6 | 3.2 / 6 |
| wait for the tick that applies it | – | 16.0 / 29 | 10.2 / 58 | 9.1 / 23 | 11.0 / 45 | 10.4 / 30 |
| that tick itself | – | 9.5 / 34 | 30.4 / 79 | 19.8 / 35 | 23.2 / 91 | 6.8 / 37 |
| applied to effect tick (approach) | – | – | – | 0.0 / 0 | 0.0 / 0 | 0.0 / 44 |
| publish: held for the install credit | – | 0.0 / 27 | 0.0 / 8 | 9.7 / 70 | 5.8 / 70 | 0.0 / 30 |
| publish: encode and send | 2.4 / 6 | 2.3 / 5 | 3.6 / 4 | 2.8 / 6 | 3.0 / 6 | 2.1 / 5 |
| a later unit was the one drawn | 0.0 / 142 | – | 0.0 / 43 | 0.0 / 73 | 0.0 / 43 | 0.0 / 0 |
| sidecar hand-off and IPC to renderer | -0.6 / 6 | -2.7 / 1 | -3.2 / 1 | -0.6 / 7 | -0.7 / 8 | -1.1 / 4 |
| decode and admission | 0.9 / 2 | 10.5 / 90 | 1.4 / 2 | 1.1 / 2 | 1.3 / 14 | 9.3 / 49 |
| wall rebuild (band worker, cuts) | 22.2 / 131 | 0.0 / 21 | 4.4 / 28 | 20.9 / 66 | 15.9 / 115 | 0.0 / 32 |
| pose worker queue and transfer | 0.4 / 10 | 0.2 / 4 | 0.4 / 8 | 0.5 / 11 | 0.5 / 7 | 0.2 / 4 |
| pose worker compute | 8.3 / 41 | 3.7 / 15 | 13.6 / 15 | 7.5 / 21 | 10.5 / 36 | 3.4 / 18 |
| install (main thread) | 8.2 / 49 | 4.7 / 14 | 7.3 / 15 | 8.9 / 29 | 10.2 / 44 | 4.2 / 23 |
| install end to frame start | 0.5 / 5 | -4.1 / 5 | 0.9 / 29 | 0.4 / 13 | 0.4 / 8 | 0.0 / 10 |
| frame CPU to submit | 2.8 / 30 | 2.3 / 4 | 3.6 / 18 | 3.4 / 35 | 3.4 / 35 | 2.3 / 6 |
| GPU fence (frame drawn) | 21.7 / 28 | 20.1 / 29 | 22.8 / 28 | 17.9 / 41 | 22.4 / 35 | 20.9 / 32 |
| mean of stages / mean clock | 128 / 141 | 86 / 86 | 178 / 178 | 158 / 158 | 173 / 173 | 172 / 174 |

The tables use the summarizer's matching of each input to the frame that drew it. Header cells give the clock's p50 / p95 and its count. For first contact the clock starts at the end of the effect tick, so the stages before it read "–". A dash elsewhere means the stage did not occur. Stage means add up to each clock's mean.

What carries the slowest inputs:
- **First contact (6 inputs at 245 ms or more):** in 3 the effect's own unit was coalesced into a later one; the wall rebuild carries 2.
- **Sustained manipulation:** decode and admission carries the tail. The pose waits up to 90 ms for its wall, because the hold rule keeps the pose with the drawn geometry.
- **Loaded cutting:** the engine's tick (30–79 ms) and the wait for it dominate. The renderer's share is about 45–65 ms, fence included. Only 8 inputs fell in hold-cut steps, too few for a p95. The next programme needs about 30 s of CUSA strokes beside a holding retractor in each cycle, and about 20 steers of a held grasp.
- **Unloaded cutting:** the wall rebuild (21 / 66 ms) and the credit wait (10 / 70 ms) are the largest stages.

The worker-first install of one in-contact cut (rev 9008, 188 ms): wall build sent at +12 ms, computed for 105 ms, unit re-admitted and pose requested at +124, pose back at +155 (31 ms), install 33 ms (head sheets 13), content ready at +188, then the frame.

**The wall rebuild.** The band worker's inputs were recorded during a replay of R1's stream (`replay-unit-stream.cjs --band-record`) and the 813 builds rebuilt offline through the same worker code (`r1/band/bandreplay.mjs`). Offline, without contention, the builds take p50 3.6 ms, p95 27 ms, 8.6 s in all. Live they take p95 47 ms and up to 231 ms.

| Build stage, 813 builds | s | Share |
|---|---:|---:|
| Rim surface: marching, face clipping, restriction crossings, nearest wall | 2.07 | 24 % |
| Lattice sampling: the rim's whole box each rebuild | 1.55 | 18 % |
| Tile tissue attributes | 1.08 | 13 % |
| Tile surfaces | 0.95 | 11 % |
| Head cuts: each changed region's whole layer | 0.58 | 7 % |
| Depths, projection, rim order, clip diff | about 1.0 | 12 % |

A resident rim lattice was tried: copy the previous box and resample only dirty tiles, edited rows and their halo. It reproduced all 813 builds bit for bit and saved 3 %, because copying the stash costs nearly what sampling did. It was not kept; the patch is `r1/band/rim-lattice-incremental.patch`.

**Ready-content evidence.** On the worker-first path a successor is almost always waiting for its wall or pose, so the stricter admission left most frames without a content revision: 6,276 of 27,042 frames unproven. A frame now also reports the drawn view's revision when its own band, displacement, removal and transport are the ones drawn. A pending successor no longer hides that. The stale row is measured in the next session.

**Renderer memory.** Heap snapshots of the replay at 120 s and 290 s, with no recorder:
- **Total:** self size grew from 1,075 to 1,386 MiB.
- **ArrayBuffer backing:** +231 MiB. Of this, +203 MiB is two buffers that grew in place, the native cavity clip of `CavityClip.patchNative` (Float32 values, now 144 MiB, and their Uint16 texture copy, now 72 MiB). The clip is one dense volume over the bounding box of every cut cell plus a 12-cell margin, at four samples per cell. With cuts at sites A and B it spans both: 36 million samples. It reallocates when a cut leaves the box and is freed only at Reset. That is growth with the extent of the cuts, not a leak. A bricked or sparse clip would bound it by the cut cells.
- **Surface tables:** about 45 MiB is new entries (positions, normals, triangles) in number-keyed `Map` tables.
- **Harness:** strings and plain objects (+41 MiB) are mostly the hidden harness's own stage log.

In the session, the renderer's working set grew +25 MiB/min after 120 s (FAIL against 10).

**Unexplained inputs** (session: 9 by the tool meter, 19 by A4):
- **Hidden mesh (6):** irrigation, suction or bipolar steers and exchanges while the tool mesh was not drawn. Owner: the renderer.
- **Tip off screen (8):** scissors in the bleeding step and drill steers. Owner: the programme's aim.
- **Bipolar apply (3):** heat with 0.0003–0.0011 mm of motion, but the meter requires a pose change. Owner: the meter's bipolar rule.
- **CUSA below cutting load (1):** no fenced pose in its command window. Owner: renderer delivery.

The list is `r1/unexplained-s1440.md`.

**The page's share, December 22.** The surgeon sees a cut sooner, and the 100 ms gate still fails.
- **Cause.** Each cut that removed whole cells made the page derive its display anatomy from every moved and removed cell again: about 26 ms on the main thread. The finished wall waited for it, so a 3 ms wall was drawn 60 ms after its unit arrived.
- **Changes.** The page now reads only the newly removed cells. It draws a unit or a pose as soon as it is installed, and it repeats an unchanged picture every 28 ms, so a new unit rarely waits for a repeat.
- **Replay** of the same recorded units (31 s, first cuts, load 2 to 5): unit received to drawn 22.2 / 44.7 / 81.1 ms (p50 / p95 / p99) before, 19.3 / 40.4 / 53.0 after. With `native-timer-only`, which keeps the old frame schedule, it was 22.1 / 44.9 / 57.1.

Three hidden 240 s mixed sessions at 1050 × 720, seed 20261203, `--contact-steps`, native module of `dfb3b23d`. All are INDICATIVE: other units worked in the checkout, load was 1.3 to 4.2, and swap did not grow. Values are ms, p50 / p95 / p99, with inputs at 100 ms or more.

| Row | Before | After, session 1 (irrigation and drill did not run) | After, session 2 |
|---|---|---|---|
| Input to tool | 65 / 157 / 240, 35 of 198 | 65 / 154 / 233, 22 of 133 | 61 / 148 / 557, 27 of 195 |
| Input to drawn physical effect | 96 / 227 / 528, 29 of 61 | 82 / 160 / 233, 13 of 51 | 83 / 213 / 561, 19 of 60 |
| Units with a new wall, received to drawn (p50 / p95) | 46 / 98 | – | 43 / 79 |
| Before the first Reset only, input to tool (p50 / p95) | 61 / 149 | 65 / 147 | 56 / 140 |
| Before the first Reset only, input to drawn effect (p50 / p95) | 93 / 179 | 73 / 154 | 78 / 148 |
| Worst 10 s window, fps | 42.2 | 42.0 | 36.5 |
| Worst 10 s window, ticks/s | 39.7 | 26.5 (bleeding) | 28.4 |
| Unexplained inputs | 1 | 0 | 0 |

**What is left.** Without any page work between receipt and submit, session 2 would still read 118 ms p95 on both clocks. These stages carry it:
- **Engine ticks.** The tick that applies an input takes 28 to 41 ms under bipolar and cutting load, and 67 to 107 ms when fluid work begins.
- **Late first motion** is rare: 25 of 526 answered inputs in three sessions.
  - 3 were withdrawals or pull-backs from a tool pressed against tissue. The hand may stand 5 mm beyond a stopped tool, and it unwound that distance first: 13 to 41 ticks, 0.35 to 1 s. A live pull-back now leaves at once (`releasePush`, `3c4e39a1`).
  - 14 moved in the applying tick, and the page drew a later unit (18 to 59 ms).
  - 8 moved at once in free air, where the depth card reads "More than 25 mm" and so did not change.
- **CUSA activation.** Space waited 29 to 58 ms for the engine's cutting query before the press was sent. A press is now one command, checked and powered in one tick.
- **Page.** The first cut of an episode takes the wall worker about 49 ms, against 3 ms at the median. While bone is cut, jobs that rebuild the head patch take up to 44 ms.

**Reset and small cuts, December 23.** Both fixes leave every wall identical (942 recorded worker inputs, same output hash).
- **Reset.** The page rebuilt the unchanged prepared wall after each Reset, and the new episode's first wall waited for it. It now keeps the drawn one; `native-reset-rebuild` restores the rebuild.
- **Small cuts.** The worker emptied its depth cache after every job while a cut was small, so each stroke repeated about 3,400 depth queries. The cache now has a floor. The recorded jobs fell from about 100 ms to 20–35 ms (offline, background priority).

| Two Resets in a row | Before | After |
|---|---|---|
| First unit received to its wall sent | 545 and 701 ms | 7 and 6 ms |
| First unit received to the first complete frame | 776 and 908 ms | 206 and 175 ms |

The harness's `runningMs` (528 to 745 ms) stops when the episode runs, before that first frame, so it did not show the wait or its removal. The session recorder now keeps `firstComplete`: the GPU fence of each episode's first complete frame and the removal it draws.

**Ten warmed Resets** (`6090727f` plus the changes since landed as `3c4e39a1`, `17c8aa23` and `e4a33c00`; hidden, 1050 × 720, one cut before each, load 2.7 to 2.9, swap flat, normal collection):
- **Visible baseline:** 794 to 845 ms, median 828 (warm-up 933). All ten draw the baseline; after the last one 0.01 % of the field's pixels differ from the first picture.
- **Memory:** the four processes together went from 4,382 to 4,190 MiB, but only because the sidecar fell by 417. The renderer ended 173 higher at a high point of its collection cycle; its low points stayed at 1,714 to 1,764. The GPU process rose by 41, about 4 per Reset, and the main process by 10. Whether the GPU process levels off is NOT MEASURED.

One hidden 240 s session with both fixes (same seed and size, `373e9ee6` plus these changes, load 3.6 to 5.0, swap flat) read 58 / 132 / 518 ms from input to tool (20 of 194 at 100 ms or more) and 75 / 163 / 483 ms from input to drawn effect (10 of 44). It is INDICATIVE. It also carries the engine's blunt-pressure change `946ab772`, which the sessions above do not, so the difference is not these fixes alone.

A later session adds the release push and the one-command press (`e4a33c00`, load 2.3 to 3.2, 3.3 GB of swap in use but not growing, INDICATIVE). Only its harness differs from the commit. Input to tool read 52 / 96 / 165 ms (8 of 190 at 100 ms or more) and input to drawn effect 75 / 164 / 617 ms (4 of 37). Activation toggles read 87 / 398 ms and 78 / 126 ms (p50 / p95, 8 each; before, 96 / 292 and 92 / 131). All nine Space presses were one input with one outcome: eight powered, one refused with its sentence. The eight answered in 37 to 155 ms, one above 100; the engine's check and its wait took 4 to 18 ms. The engine also gained `b045aaa1` and `7f9c7705` in between, so the difference is not these changes alone.

The slow simulation windows of the later sessions are the engine's soft solve (33 of 36 ms per tick in the worst stretch), after the first Reset.

`native_session_budget.py --clocks RUN_DIR` prints both clocks and every input's outcome.

### R2 sessions with contact steps (December 21)

**What a surgeon gets.**
- **Instruments.** After `0be2a92b` the instrument a user steers is always drawn. Before it, the automatic Inspect cut hid both instruments whenever a tool left a cavity, and nothing brought them back but a second I. The sessions below spent most of their time in that view.
- **Frames.** They held at least 30 fps in every 10 s window at 1050 × 720 for the first time: worst 43.8.
- **Latency.** Touching tissue reaches the screen in 91 / 179 ms (p50 / p95) at 1440 and 88 / 204 ms at 1050. Every latency class is still over the 100 ms p95 gate.

**Runs.** Two hidden 600 s mixed sessions with `--contact-steps`:
- Seed 20261203, recording off, reference paths none, native `f39bf758`.
- `s1440c` exported `8d169015`. `s1050c` exported `1e29a1c6`, which adds the meter's heat rule and the programme's stills.
- Both are INDICATIVE: swap held 451–475 MiB, launch loads were 2.72 and 3.78, and the harness called the machine quiet.
- The budget script is the repository's `8d169015` or later, so it counts `heat`.

| Row | s1440 (R1, `f29a0fc2`) | s1440c | s1050c |
|---|---|---|---|
| Programme | all steps | d and g failed | d failed in all 4 cycles; drill never entered |
| Ticks/s: session / worst 10 s | 39.98 / 29.49 (100 s, bleeding) | 39.89 / 29.15 (140 s, bleeding) | 40.02 / 26.18 (440 s, hold-cut) |
| Tick ms p50 / p95 / p99 | 6.5 / 29.0 / 53.8 | 3.7 / 22.0 / 46.4 | 6.6 / 32.5 / 53.0 |
| Owed ticks: mean / p95 / max, slope | 2.4 / 15 / 148, 0.47 per min | 2 / 1 / 151, 0.03 per min | 4.3 / 40 / 142, 1.17 per min (FAIL) |
| fps: session / worst 10 s | 45.5 / 28.1 | 48.9 / 25.1 (250 s, hold) | 52.6 / 43.8 |
| Stale geometry | 27 % | 13 % | 24 % |
| MiB/min after 120 s: renderer / GPU / main / sidecar | +25.0 / −7.1 / +11.1 / −50.8 | +22.7 / +2.3 / +4.5 / −0.8 | −43.6 / −3.1 / +8.2 / −3.9 |
| Lost inputs | 0 | 0 | 0 |

In the 1050 run's worst window (hold-cut at 440–450 s, liquid already in the field) the tick averaged 25.3 ms: soft 15.0, fluid 6.0 and cutting 1.8. The soft-solve unit corrected one count. The bleeding steps rejected 3 and 4 settles (the per-tick `softSettleRejected`), not the sum of the cumulative counter. The session tools now read it that way.

**Latency by stage, p50 / p95 ms, 1440 / 1050.**

| Clock | 1440 | 1050 | Its largest stage |
|---|---|---|---|
| First contact, from the effect tick | 91 / 179 (n = 50) | 88 / 204 (n = 86) | the wall rebuild: 27 / 71 and 29 / 107 |
| Unloaded cutting | 143 / 463 (n = 9) | 145 / 239 (n = 20) | at 1440 the install-credit hold, 40 / 148 |
| Tool response, every input | 64 / 192 (n = 431) | 65 / 239 (n = 461) | |

At 1050 the sidecar-to-renderer clock offset shifts about 10 ms from the mailbox stage into IPC, and each clock's total is unchanged. The sustained and loaded classes are NOT MEASURED:
- `holdKept` was false after every run of held steers, so those 80 steers were mostly free-tool moves.
- At 1050 the loaded cuts (three of 30–36 s) ran without the hold.
- Neither class's p95 is a gate result.

**The 426 ms sustained input.** At 530 s a retractor steer removed 11 sub-samples itself. Its unit carried 144 new cut-front rows after about 90 unchanged revisions. The band's box grew, all 86 rim tiles were rebuilt, and the install took 527 ms. It waited on its own change, but the whole wall was rebuilt for it. Whether a retractor should remove material belongs to the physics owner.

**Unexplained inputs.**
- **Engine-response meter.** At 1440, 4: 3 bipolar applies that delivered heat while moving only passively, now accepted by `30645f31`, and 1 CUSA apply in the bleeding step (the programme's aim). At 1050, 1: a retractor hold with its tip off screen.
- **Tip-in-view meter (A3).** 30 and 45, nearly all "tip off screen". They were taken while the camera was in the automatic inspection.

**Instruments not drawn: cause and fix.**
- The programme's stills now save the wet field, the loaded cut, the bleeding step and the end. At every still the engine's hand was inserted, yet no instrument was drawn.
- Cause: Inspect cut (`4677386a`, December 14) calls `setInstrumentsHidden(true)` by design. It starts on its own when the tool leaves a cavity and steering pauses for 1.2 s, and only a second Inspect request ended it.
- `0be2a92b`: any hand input ends an inspection and draws the instruments on that frame ([desktop workflow](../desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate)). The automatic entry now follows only the user's own lift, never a Bring's draw-back or a tray change.
- Proof on R1's recorded stream: on HEAD a W key left the view in inspection with no tool drawn. With the fix the same key returned to the working view with both shafts drawn.

**Live confirmation of the instruments.** On a 250 s hidden mixed session with `--contact-steps`, on `1e29a1c6` plus the fix (`r1/runs/liquid-live`), no still was in an inspection. The instruments are drawn in the working microscope view: the CUSA and retractor at the loaded cut, and the CUSA touching at the end.

**Liquid a user can see: NOT DETERMINED.**
- In s1050c the world's ledger held 1,789 mm³ at the wet-field still and 100 mm³ had bled by the bleeding still, yet neither still shows liquid. Both were taken in the automatic inspection view.
- That view does not hide liquid: `setInstrumentsHidden` hides only the instrument group.
- The default path does run the liquid stages: in s1440c, `liquid-surface-and-floor` ran 21,892 times and did work in 11,856. The meter matched 5 inputs per session to a frame whose drawn liquid changed.
- Neither later run held enough liquid to decide. R1's recorded stream held 11.7 mm³ in 26 cells, with no blood and no wound. The live run held 0 mm³, because its irrigation and bleeding approaches were refused ("no clear way to the working point"), so it irrigated air.
- The programme's stills now record the view mode, the fluid bodies (cells, volume, level, blood share) and the wounds, and repeat a still taken in an inspection in the working view.
- The programme unit's 240 s session on `d4c1ec17` at 1050 × 720 (`p1/runs/s1050-inspect`) answers part of it. Its stills were taken in the working view, irrigation and aspiration both ran, and the wound bled 51.9 mm³ at 72–77 mm³/s, still open at the bleeding still (186.9 s). The session's blood record peaked at 5,425 mm³.
- At that still the renderer was current: content ready at unit 2460, unit 2461 installed. Its liquid stages did work in 860 of the 868 units around the still, and the fluid, species and wound fields changed in every unit.
- Yet **no red liquid is drawn**. Only the bipolar forceps and two small dark openings in the cortex show. The banner "previous accepted display retained" referred to a pending tissue request, not to an undrawn liquid unit.
- Whether that blood lay in the line of sight that run did not record.
- **A user does not see blood or pooled liquid on the default renderer today**, in any still of any run so far. That is the user-facing answer, but no display defect is proven: a body in view with no drawing has not yet been observed.
- **The answer: OUT OF SIGHT, no display defect shown.** It comes from the programme unit's 240 s session on `56bc7b6a` at 1050 × 720 (`p1/runs/s1050-final`). Its stills recorded the fluid bodies, both in the working view, and the scissors step bled 46.1 mm³.
- Method: cell ids map to RAS through the package's 157 × 157 × 189 affine, which reproduces the vessel probe cell to 0.001 mm. The up axis is the posture's −gravity (0.204, −0.232, −0.951 is gravity).
- At `session-bleeding-field-1050x720.png` (171.4 s) one blood body held 268.6 mm³ in 942 cells, all blood, with its surface at a level of 78.6 mm. The cortex at the working site is at 93.7 mm.
- At `session-wet-field-field-1050x720.png` (243.1 s) it held 293.1 mm³ (93 % blood), at level 79.2.
- Its cells lie in the camera's field: 3–7 mm right of the view centre, from 5 mm below to 23 mm above it. They run 25 mm along the grid's first axis, and the vessel probe cell lies in the same space, 9.5 mm below the surface.
- So the blood ran about 15 mm down into open space under the exposed cortex. From the microscope it is reachable only through the two openings about 3 mm wide that both stills show dark, and their walls hide it.
- The irrigant bodies at the wet-field still are at most 1.8 mm³ each, over 26 cells, so films about 0.1 mm thick. They are too thin to see.
- With today's renderer a user sees blood only where a body's surface is in the line of sight: pooled on the exposed cortex, or within a few millimetres of an opening's mouth.
- A visible-blood test therefore needs a wound at or near the exposed surface, or enough volume to fill the space below to the mouth. The record cannot say how much that is: its id range gives only two cells of each body.
- The analysis is from files only, so no camera aperture was measured. "In the field" is lateral offset at a working distance of 160 mm.

**The install credit (rule).**
- The publisher sends a unit only while fewer than `RESECTIONLAB_NATIVE_UNIT_WINDOW` units are outstanding (default 1; 1–3 allowed). Otherwise it coalesces ticks.
- The renderer returns `episodeAck` when it has installed a unit. The publisher then sends the newest frame as one unit.
- For a unit carrying a first removal or first contact not to wait, the publisher (`_Publication._unit`, physics_episode.py) would need a priority slot: one more in flight only for such a unit.
- The renderer would then start that unit's wall rebuild in the band worker while the previous unit installs. The rebuild runs off the main thread, so it overlaps.
- What it removes is the credit hold: at most 40 / 148 ms (p50 / p95) in unloaded cutting at 1440 and 4.5 / 47 at 1050. The unit's own install still follows the previous one.
- An A11 variant with two credits for every unit raised the physical-effect p95 to 2,568 ms. The priority slot is the bounded form.
- It needs a publisher hunk the lead must approve, and one replay to measure it.

**The GPU fence.** The fence is polled first 10 ms after submit, then every few milliseconds. It measures the GPU's own work for the frame: 13–23 ms p50, about 35 p95, at both sizes. A shown window adds 0–1 display refresh of presentation that the hidden harness does not measure.

**The wall rebuild: decision record, not built.**
- **Route:** (a), a proportional rim rebuild. Route (b), drawing the posed old wall while the new one builds, would show the tip inside removed tissue or a see-through hole while the rebuild runs.
- **What it removes:** the wall rebuild is the largest first-contact stage. It is 27 / 71 ms at 1440 and 29 / 107 at 1050, and up to 426 ms when the band box grows. Offline, the 813 recorded builds split into:
  - the rim surface, 24 %;
  - lattice sampling, 18 %;
  - tile tissue attributes, 13 %;
  - tile surfaces, 11 %;
  - head cuts, 7 %.
- **Why it is not proportional today:** `NativeFrontTiles.build` rebuilds every opening's whole rim whenever any one of its tiles is dirty. It samples a lattice over the opening's box and marches, clips and walks it end to end.
- **What it would take:**
  1. Split each rim into per-tile pieces with shared seam vertices.
  2. Rebuild only dirty tiles' pieces and their seam neighbours, from a resident lattice per tile. A copied-box lattice saved only 3 %: `r1/band/rim-lattice-incremental.patch`.
  3. Re-walk only the loops that cross a dirty tile, reusing `RimWalkCache`.
  4. Give the band a capacity margin, as the cavity clip has, so box growth stops forcing a full fill.
- **Weld proof required:** on all 813 recorded builds (`band-record-rec-band.json.gz` on the drive, `r1/band/bandreplay.mjs`), the joined rim must equal today's bit for bit, or differ only in vertex order. The test is the same set of welded positions, normals and loops at the same tolerances, with no new boundary edges at a tile seam.
- **Estimate:** several days. The owner closed development before it began.

**Sparse cavity clip: parked.** It holds the native clip's samples by cut cell. The GPU texture keeps the dense box and half floats, written chunk by chunk. Node tests show the same values, picks and texels as the dense path through growth, deletions, Reset and whole uploads. It is not proven in WebGL, so it is not committed: `r1/sparse-clip.patch`, with `native-cavity-dense` selecting the dense path. The one-replay WebGL proof ran: R1's stream to 150 s, sparse against `native-cavity-dense`, same export and same units.
- Three views aimed into the field after the end were bit-identical: 0 of 553,936 pixels differ.
- The end still taken 1.5 s after the last unit was not: 17,436 pixels differ, 940 by more than 2 and 33 by more than 20, a mean of 0.04, around the cavity edges. This is the region the clip acts on, so it stays parked.
- Next step: capture both arms at one fenced frame of the same unit, and compare the clip texture's texels by readback. That separates a timing difference from a value difference.
- Then measure retained growth with a snapshot pair.

**Pixel check of the inspection fix: not verified.**
- In the same replays W ended the inspection (`inspecting` true → false).
- But at the stream's end the right tool was off screen after the return (normalised x = 1.19) and not drawn, so no tool pixels could be counted. The earlier replay's still (`r1/runs/fix-irrig/inspect-after.png`) and the live session's stills show the instruments drawn.
- Next step: run `--inspect-check` on a stream that ends with the selected tool inserted and in view.

### Coupling made sound (S18, December 21)

**Frozen before the repair.** On the private export of `1e29a1c6`,
`RESECTIONLAB_TEST_COUPLING=2 python -m pytest tests/test_physics_soft.py -k s18 -s`
fails all twelve cases. The twelve cases now run by default against revision 3.
The signed normal reactions were +9.80545 and −56.1362 µN (ratio 5.725),
tangential +2.13983 and −46.1840 µN (21.583). A common translation
generated 0.688 mN in motion, a common rotation still gave 0.373 mN at
rest. An interface inside a two-cell element gave zero against −0.504 mN.
The half-face centroid was 2.00 instead of 1.75 mm. The unloaded brain
stayed at zero after a 0.01 mm lift. Both wake cases took zero rounds,
including the edit that keeps the same corners. The opened side gave zero
under compression and withdrawal. A failed dura step left brain committed.
A 4 Hz drive at 40 Hz for 400 ticks produced no measured energy excess
over actuator work but missed momentum balance by 74.52 µN (limit 1 nN).

**Revision 3 remains opt-in.** New worlds keep coupling 1 and failure 5.
Use `soft.couplingRevision=3` in a scene, `world.soft.set_parameters` or
`RESECTIONLAB_NATIVE_COUPLING=3` on creation. The scene can declare
`couplingNormalNPerMm3` and `couplingTangentialNPerMm3`. Only explicit
keys enter its digest. Model 20 records the two stiffnesses, partner
samples and permanently released cell pairs inside the failure-policy
wrapper. Restore follows the archive. Older models keep unilateral
support or model 19's staggered coupling. As for 2, use linear law 1,
solver 1, contact 1 and no free soft. Replay the same baseline with
`--law-override coupling-1-atomic-5`, `coupling-2-atomic-5` or
`coupling-3-atomic-5`. The earlier `coupling-2` still means failure 3.
For frozen reference cases use `--coupling-revision 3 --fast`.

**Spatial law.** For each neighbouring brain and dura cell, require
static anatomy, both masks unchanged and both pieces active. For each
retained facing sub-square, evaluate both elements at its centre, even
if the face is inside one element. Scatter by the transpose shape
weights. With relative displacement d, face area A and the entering
dural polar rotation applied to the scan normal n, the energy is
A [kt d·d + (kn − kt)(n·d)²] / 2. Forces at that same point cancel,
including in the first moving tick. On full faces four points at
±√5/8 of the voxel pitch reproduce the first three moments of the
four-centre rule on each axis. This integrates the same bilinear trace
products. Partial faces keep each retained centre. A cut, removal or
ownership change breaks eligibility. A mixed cell excludes only the
represented neighbour from contact. Open rows use the existing
weight-bearing anatomy rule against retained samples of the entering
deformed partner, with static proxies outside the active cover.
They do not solve two-body collision jointly or continuously through
the tick. This law adds no CSF pressure, fluid transport or visible gap.

**Bound on traction.** Use the [human normal modulus](https://pubmed.ncbi.nlm.nih.gov/34020233/)
of 12.6 kPa and the lowest-rate [bovine shear modulus](https://pubmed.ncbi.nlm.nih.gov/21087768/)
of 11.73 kPa over an ASSUMED 1 mm, as in S16. Human normal data and
the slower shear test are the basis for the choice. Transfer between
species and large-strain extrapolation are ASSUMED. [Bovine normal
traction](https://pubmed.ncbi.nlm.nih.gov/18278593/) was approximately
linear to failure and rate dependent. [Bennion 2020, table 3-3](https://orca.cardiff.ac.uk/id/eprint/133632/1/2020BennionNJPhD.pdf#page=74)
reports out-of-plane ultimate strain 0.35–0.93. The low end and the
1 mm effective thickness are ASSUMED. Pulling cortex more than 0.35 mm
off intact dura at any integration point opens that cell face
irreversibly to unilateral contact. At the chosen kn that is 4.41 kPa
just before release. The pair is solved again before acceptance. An
arrest discards tentative releases. This is a simulator bound. Human
failure and patient-specific thresholds remain UNKNOWN. There is no
shear rupture law, bridging-vein prediction or injury diagnosis.

**Time step.** Solve the two regions in one PCG recurrence with the
existing relative tolerance (default 1e-8). The block-diagonal
preconditioner applies each region's own multigrid V-cycle, including
its spring self terms. The fine product applies both cross terms.
For a projected rigid impact or resting partner, alternate trial fields
until the sum of point force discrepancies is at most 1e-10 N (ASSUMED
numerical gate). No history, velocity, strain dose or release advances
from a discarded trial. Accept both regions or stop both. Joint settles
use the same proximal passes and bounded retry as regional settles.
Only failure 4 permits its existing converged flicker exception.

**Forced stop and puncture.** `test_s18_puncture_uses_only_held_pressure_on_a_whole_step_stop`
forces one contact round and one CG iteration. Failure 5 reports
k times the positive penetration at the retained zero field.
`Cutting::failure` compares pressure, then checks proximity to retained
samples and the actual tool. Contact 1's 1 mm voxel and four samples
per axis give (1/4)² = 0.0625 mm² per row. The largest row,
56.89963 µN, gives 0.000910394 MPa or 910.394 Pa, 18.21 times the
fixture's ASSUMED 50 Pa threshold (3.125 µN per row). One probe
overlap lacerated four cells. Raising only the threshold to 1,000 Pa
gave the same force and zero puncture. Failure 3 cleared the reaction
and suppressed puncture on the same held overlap. A convergence gate
would suppress real retained overlap too. Cutting stays unchanged.
This synthetic threshold says nothing about clinical puncture strength.

**Qualification.** Private export of `f683a2ac` plus the repair.
[Gate table](../simulator-qualification/03-qualification-status-q1.md#joint-brain-dura-interface-s18-december-21).
Soft 100 passed, gravity 76, cutting 43, four existing skips and one
existing expected failure in total. The two fixtures checking the
original sliding and pressure laws declare 1. No tolerance or expected
result changed. The fast reference counts stayed 10 PASS, 4 FAIL,
2 NOT MEASURED, 1 NOT GATEABLE. Zero Python calls on the native tick
thread in 243 ticks. Fourteen original recordings reproduced every
family and the full final digest (prefixes below). Longer runs were
split at tick boundaries with exact archive checks on resume.

| Recording | SHA-256 prefix | Recording | SHA-256 prefix |
| --- | --- | --- | --- |
| 02d3d177 | 1e624a95ac47 | 4c1647b9 | 93f1938e8ba7 |
| 5889ed9f | d00381c7f2bc | 830c7a06 | 96225e068fb3 |
| 94347450 | c7b0d883a4bf | a16cf20e | f2ea3dab5c80 |
| afa3872c | c2a73c18a9fb | b818db51 | 6fb55de2c8c8 |
| bda8d72f | 3b1edce23661 | c61b8715 | f9872c3cdfcc |
| cafb93a8 | 15188e4025e2 | cea67453 | 1f0512dce9a7 |
| d5eb65d8 | 5e4328235165 | f189ebd3 | 644a01a0fb83 |

`7a77209e`, revision 3 with failure 5 from baseline, gave
`5872ed0255c931723c786e83082ff2318b9b4bd09ba9424a3eb70f94d9eb940d`
at tick 7,227 with 1, 2 (reversed, restore at 3,613), 4 and 6 workers.
Each run counted ten numerical stops for brain and ten for dura.

**Stretches.** Four workers, failure 5, no pacing. Held =
`4c1647b9` 4,583–4,864, scissors = `7a77209e` 5,298–5,697.
These switch laws on the same entering snapshot. Bipolar and
transection select bipolar instrument ticks and scissors ticks with
material removal in the whole `830c7a06` replay. The latter selection
changes with the trajectory. Revision 3 resumed at 5,413 with exact
snapshot equality. Linear p95 and worst sliding 10 s rate as in
`native_replay_budget.py`, dash for a shorter paced segment.
Load is the starting one-minute average and swap is used MB.

| Stretch | Coupling | Ticks | Mean / p95 ms | Worst ticks/s | Load / swap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Held | 1 | 282 | 22.02 / 81.22 | — | 2.11 / 2520 |
| Held | 2 | 282 | 20.84 / 35.98 | — | 2.24 / 2520 |
| Held | 3 | 282 | 109.91 / 304.21 | 6.7 | 2.38 / 2520 |
| Scissors | 1 | 400 | 45.38 / 131.13 | 10.5 | 2.88 / 2520 |
| Scissors | 2 | 400 | 35.59 / 69.92 | 22.8 | 2.94 / 2520 |
| Scissors | 3 | 400 | 70.39 / 208.12 | 5.4 | 3.24 / 2520 |
| Bipolar | 1 | 1388 | 26.61 / 37.67 | 28.5 | 1.69 / 2520 |
| Bipolar | 2 | 1388 | 8.10 / 18.72 | 39.8 | 3.09 / 2520 |
| Bipolar | 3 | 1388 | 78.87 / 127.03 | 8.5 | 5.44 / 1659, 3.17 / 1651 |
| Transection | 1 | 116 | 19.94 / 71.90 | — | 1.69 / 2520 |
| Transection | 2 | 141 | 22.42 / 27.43 | — | 3.09 / 2520 |
| Transection | 3 | 136 | 88.85 / 152.36 | 10.5 | 5.44 / 1659, 3.17 / 1651 |

Mean counters per tick, including rest. B/D = brain/dura. Coupling 2
counts separate corner targets (B/D), 3 counts common cell faces and
quadrature points (faces/points). Anatomy rows are the remaining
unilateral rows, separate from tool rows. Regional entries give
rounds, CG iterations and CG iterations per round. Joint CG appears
on both sides, so do not add the counts. In a release retry the
counters describe the final trial, wall time includes discarded work.

| Stretch / law | Elements B/D | Coupled | Anatomy rows B/D | Brain | Dura | Scalp rounds / CG / rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Held 1 | 1913/229 | — | 0/941 | 1.77, 27.76, 15.65 | 1.57, 66.47, 42.31 | 0.13/0.81/103 |
| Held 2 | 1913/230 | 389/951 | 0/235 | 1.80, 27.68, 15.40 | 1.22, 71.01, 58.38 | 0.13/0.81/103 |
| Held 3 | 1913/231 | 231/1232 | 0/818 | 4.85, 170.62, 35.15 | 4.86, 285.84, 58.79 | 0.14/0.89/103 |
| Scissors 1 | 791/495 | — | 0/1590 | 1.02, 25.20, 24.70 | 4.94, 213.78, 43.28 | 2.23/12.29/905 |
| Scissors 2 | 786/487 | 576/1571 | 0/510 | 1.14, 30.05, 26.42 | 2.81, 140.13, 49.78 | 2.17/11.87/931 |
| Scissors 3 | 651/447 | 352/2083 | 0/1328 | 3.21, 96.88, 30.13 | 3.44, 148.46, 43.12 | 1.75/9.06/781 |
| Bipolar 1 | 1485/331 | — | 0/1097 | 0.83, 6.63, 8.02 | 3.38, 193.61, 57.25 | 0/0/0 |
| Bipolar 2 | 1389/310 | 439/1035 | 0/237 | 0.89, 8.59, 9.63 | 0.35, 15.19, 43.19 | 0/0/0 |
| Bipolar 3 | 1389/310 | 250/1560 | 0/859 | 6.78, 50.25, 7.42 | 6.81, 291.09, 42.77 | 0/0/0 |
| Transection 1 | 1191/396 | — | 0/1299 | 2.38, 31.63, 13.29 | 1.23, 55.09, 44.69 | 0.01/0.01/0 |
| Transection 2 | 1237/392 | 515/1282 | 0/306 | 2.28, 29.46, 12.94 | 1.09, 100.59, 92.10 | 0.01/0.01/0 |
| Transection 3 | 1212/393 | 308/1896 | 0/1088 | 2.96, 131.04, 44.33 | 2.91, 160.64, 55.17 | 0.02/0.02/0 |

**Next step — the brain re-solved on every dural contact round.**
The combined system used the regional multigrid hierarchies from the
start. On the first eight held ticks alternating trials alone averaged
232 ms (load 11.32, swap 3038 MB), the initial block solve 104.96 ms
(2.67, 3728 MB). On the first eight scissors ticks those probes gave
74.91 and 39.50 ms (15.75/3014 and 2.44/3728). Treat the comparison
as indicative given the different loads. In the final full held stretch
the joint branch took 962 rounds on 258 ticks, 39.32 CG iterations per
round, across both regions. On scissors, 549 rounds on 281 ticks at
34.09 iterations per round. The other ticks can use alternating solves
or have no active seam. All three laws use the regional hierarchies.
No condition estimate was measured. Investigate reusing the brain
block and its response to interface loads while updating dural contact,
checking the full coupled residual before accepting each step.

The largest accepted point-force discrepancy summed over the interface
was below 1e-10 N in all four selections. On held ticks 4,828, 4,834
and 4,837 the alternating path exhausted 24 rounds at 4.24, 1.60 and
1.29 times that limit. Both fields stopped. There were no paired stops
on the other three selections. No partner breakdown of the remaining
anatomy rows was attempted.

**Sensitivity.** Four workers, first eight held and scissors ticks,
same snapshots. Peak nodal brain displacement (mm) and peak sum of
point-force magnitudes (mN), no stops. The stiffnesses are N/mm³.
The normal low comparator follows the [S16 table](../simulator-qualification/03-qualification-status-q1.md#brain-dura-coupling-and-reduced-soft-problem-s16).
The high comparator uses the [bovine quasi-static 61 kPa modulus](https://doi.org/10.1089/neu.2020.7288)
over the same assumed thickness. The spread, particularly on held cut,
is model uncertainty.

| kn / kt | Held mm / mN | Scissors mm / mN |
| --- | ---: | ---: |
| 0.0039 / 0.0117 | 3.07938 / 32.118 | 0.01131 / 0.192 |
| 0.0039 / 0.0224 | 1.25637 / 50.484 | 0.01122 / 0.232 |
| 0.0126 / 0.0117 | 1.28324 / 38.261 | 0.01117 / 0.209 |
| 0.0126 / 0.0224 | 1.31449 / 53.965 | 0.01110 / 0.239 |
| 0.061 / 0.0117 | 1.62881 / 76.117 | 0.01097 / 0.314 |
| 0.061 / 0.0224 | 2.03466 / 84.367 | 0.01093 / 0.321 |

**What moves.** On the prepared start with dura opened, declare all
three regions within 12 mm on each axis of the registered site. Use
the nearest retained soft samples to points 0.3 mm below the site and
4 and 8 mm sideways (sample offsets 0.19, 1.03, 2.01 mm). After 40
idle ticks, place the grasp fixture's retractor 1.5 mm into cortex
and hold 200 ticks. Sag is the inward projection before retraction.
Motion is the norm of the change from that settled position.

| Coupling | Inward sag at the three points, mm | Additional motion, mm | Retractor reaction, mN |
| --- | --- | --- | ---: |
| 1 | 0.04098, 0.03791, 0.03224 | 0.06660, 0.01528, 0.00639 | 0.2203 |
| 3 | 0.04073, 0.03765, 0.03203 | 0.06739, 0.01522, 0.00624 | 0.2102 |

Neither run stopped. This small difference on an already opened site
does not validate large separations on intact dura.
