# Rehearsal performance · The session programme completes on the native world, N3 (December 14)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### The session programme completes on the native world, N3 (December 14)

N2 left the programme failing in every 5-minute session at the return to A (step g: the right hand stopped 4.5 mm from A, bound 3 mm). The reported causes
(a working-site search that keeps 6 mm clear of the other hand's tip, and a way to A stopped by the placed retractor's shaft) were not what happened.
Recordings of the N2, S5 and N3 sessions replayed to the moment of each failure, and the hidden harness now records every F: the pointer, the engine's
answer, the plan and its result (`brings[].plan` in `live.json`), and every aim (`aims`).

**What failed, as measured.** (1) *g, the site.* The Python site search puts every registered site with no vessel estimate before any with one, at any
distance up to its 12 mm reach. Every site near A carries an estimate (16 to 208 voxels on its axis); the nearest vessel-free one was 3.5 to 4.5 mm from
A's, and the engine's 15 degree lean away from the other tip (always applied while the other hand is in the field) moved the stand-off another 1 mm. In the N2
recording the retractor was not in the way: at the failing pose the cutter stood 36 mm from the retractor's tip and 6.8 mm from its blade. (2) *g, the pointer.* The
harness pointed at the pixel of the cutter's tip, which lies 4 mm above the tissue it works, so the surface under it is up to 4 mm times the tangent of
the angle between camera and shaft away; after two deep cuts the surface under A's pixel is the floor of the cavity, 10 mm lower, and the registered pial
sites nearest to that point are not those above A. (3) *The ways that stop at contact* (the 11 s "stopped 2 to 11 mm short" of N2 and of the first
N3 sessions) are the stiff rim of the opening, not a tool: a cutter stalled at the force cap sat 0.86 mm into 13 bone samples of the rim (the prepared
stand-off lies 0.35 mm into the grid's samples and is not stopped); and after a tray change the right hand's way was aimed at the retractor's handle,
because with no pixel the pointer picks the displayed surface under the corner and a tool drawn there is a surface. (4) *c, the hold.* The depth cue
stayed at "2.4 mm above the surface" while the blade went on 30 to 40 mm into the tissue (the holds of N2 were taken at z = 62 against a surface at
z = 97); the engine's own contact flag in the POSE stream says touching 0.5 s after the key goes down. The retractor's way to a hold site six millimetres
to the left of A stalls against the rim (stiff, 10 N) in every cycle, and the desktop then withdrew it, after which the hold command was refused as "tool
not inserted". (5) *The ledger check* passed vacuously at 0 mm³ at both ends, and a forceps grasp that the extraction refused ("still attached") stayed in
the field at A through the next cycles and blocked the right hand's way there.

**What changed.** `physics_clearance.py` (new, read-only, no C++): `choose_site` answers the working-site question of the sidecar from a copy of the
world made at a tick boundary (`NativeEpisodeRunner.working_site`, 8 to 24 ms to restore, 1 to 9 ms to answer). It reads `World.hands()` and
`World.posed_tool`, `Grasp.placed()` (every instrument left holding tissue), `Scene.posed_tool` (the asking hand's instrument at each candidate stand-off)
and, for a hand in the field, the material grid's `samples_inside` and `sample_centre` along its straight line. Candidate sites are the registered pial
sites of the Python search, now also looked for above the point along the corridor's axis. A way costs the site's distance from the point across the
corridor, 0.1 mm per degree of lean and 1 mm for a withdrawal first; it is clear when the instrument, swept back 90 mm in 6 mm steps, keeps 1.5 mm from
every other tool and (for a hand in the field) its straight line goes no deeper into the rim than it started. No fixed separation from the other tip, no
vessel preference (the estimate goes back with the answer and the card says it). When nothing is clear the card says what is in the way and nothing
moves; a way that still stops at contact is tried once more from outside. The Python engine's rule is unchanged (tests, and the same request). Harness:
the pointer is placed by the app's own surface pick (two probes and a Newton step) at the tissue A works, the retractor is advanced to the engine's contact
flag, a stopped hold is re-planned once to the other side of A and otherwise stops with the reason, a forceps grasp is let go before the forceps are
withdrawn, the ledger row is NOT MEASURED when no liquid was held when A was left, and a placement, withdrawal or exchange whose accepted POSE and
installed hand agree and that the viewer itself says lies outside the frame (`tip off screen`) is counted as `outside-view` (never as a measured
response; a mesh the viewer failed to draw stays unexplained).
**Confirmation.** Two hidden sessions, seed 20261203, 300 s, `RESECTIONLAB_NATIVE_RECORD_DIR` set, on a rebuilt native world without the stale-sources switch,
through the production controls (`n3/c2-1440`, `n3/c2-1050`, `n3/runs/*/live.json`). The machine was never quiet, so every row is **indicative**: 1440 × 900
started at load 4.50 and ended at 6.02 (swap 8.0 GiB at the start, 9.0 at the end); 1050 × 720 started at 4.98 and ended at 3.31 (swap 7.3 GiB, 8.1 at the end).
Programme: both sessions ran a, b, c, d, e, f, g, x, h, i and j in three cycles with 3 of 3 Resets, a hold of the brain retractor in every cycle, the return to A
and a further cut there in every cycle (g 2 of 2 at each size).

**1440 × 900**

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✓ h✓ i✓ j✓ x✓ · resets 3/3 · hold: brain_retractor | PASS | PASS |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 40.08 ticks/s, 1x; worst window 34.91 ticks/s, 0.87x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 2.86, p95 22, max 92; slope -1.02 ticks/min, last third − first third -4.42 | PASS | PASS |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 43.37 fps; worst window 28.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 153 matched inputs: p50 83.6, p95 2430.2, max 8791.9 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 251 inputs: applied 153, superseded 4, cancelled 42, refused 1, no-effect-by-law 5, outside-view 16, unexplained 30, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 1870 of 13121 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 284.27 s: renderer 4.59 MiB/min (473.11 → 424.13); gpu 19.05 MiB/min (128.38 → 191.69); main 0.58 MiB/min (113.69 → 100.06); sidecar -1.59 MiB/min (85.67 → 34.81) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | [1] PASS: leaving A 3931 sub-samples / 609 cells; back at A 4249 / 610; the cells of A are all still removed / [2] PASS: leaving A 7729 sub-samples / 622 cells; back at A 9810 / 627; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | [1] PASS: left hand 1 cells leaving, 1 on return / [2] PASS: left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | [1] PASS: liquid 31.000 mm³ leaving A, 31.000 mm³ back at A / [2] PASS: liquid 28.597 mm³ leaving A, 28.368 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | [1] PASS: 4249 sub-samples / 610 cells on return, 5526 / 617 after cutting further | PASS | PASS |
| Reset | baseline state, no removal, no holds, clock < 6 s | 3 resets | PASS | PASS |

**1050 × 720**

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✓ h✓ i✓ j✓ x✓ · resets 3/3 · hold: brain_retractor | PASS | PASS |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 40.06 ticks/s, 1x; worst window 38.06 ticks/s, 0.95x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 3.17, p95 21, max 147; slope -0.68 ticks/min, last third − first third -2.19 | PASS | PASS |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 41.96 fps; worst window 24.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 176 matched inputs: p50 87.9, p95 1233.3, max 2210.7 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 257 inputs: applied 176, superseded 5, cancelled 46, refused 2, no-effect-by-law 4, outside-view 11, unexplained 13, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2073 of 12187 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 271.07 s: renderer 44.29 MiB/min (420.7 → 978.89); gpu -5.06 MiB/min (254.31 → 247.42); main 7.99 MiB/min (115.84 → 145.08); sidecar 18.85 MiB/min (111.23 → 141.36) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | [1] PASS: leaving A 4698 sub-samples / 622 cells; back at A 4698 / 622; the cells of A are all still removed / [2] PASS: leaving A 7483 sub-samples / 640 cells; back at A 8996 / 645; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | [1] PASS: left hand 1 cells leaving, 1 on return / [2] PASS: left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | [1] PASS: liquid 32.000 mm³ leaving A, 32.000 mm³ back at A / [2] PASS: liquid 42.067 mm³ leaving A, 42.067 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | [1] PASS: 4698 sub-samples / 622 cells on return, 5793 / 629 after cutting further | PASS | PASS |
| Reset | baseline state, no removal, no holds, clock < 6 s | 3 resets | PASS | PASS |

**Input accounting** (lost 0 in both). 1440 × 900: 251 inputs, applied 153, superseded 4, cancelled 42, refused 1, no-effect-by-law 5, outside-view 16, unexplained
30 (a `move` whose tip is off screen 17, a `withdraw` with a hidden mesh 5, an `apply` without a matching fenced pose or a liquid or removal change 7, a `release` with
a hidden mesh 1). 1050 × 720: 257 inputs, applied 176, superseded 5, cancelled 46, refused 2, no-effect-by-law 4, outside-view 11, unexplained 13 (`move` tip off
screen 3, `withdraw` hidden mesh 3, `move` or `release` with no requested change in the fenced pose 3, `release` hidden mesh 1, `apply` 2, `place` 1). N2 had 69 and 70 of about 190; the
off-screen placements and exchanges (16 and 11 here) are counted as `outside-view`; the unexplained ones that remain are display facts or missing mappings of
the viewer (a withdrawn tool's mesh hidden when the outcome arrives) and the late arrival of a move on a machine at load 4.5 to 6 with 7 to 9 GiB of swap
(inputs 1,200 to 2,400 ms behind at p95), so the zero target is not met. Option: count a `move` whose accepted POSE and installed hand agree and whose
tip the viewer marks off screen as `outside-view` too (the 20 `move` rows of the two sessions are of this kind); the withdrawn tool's hidden mesh is the
viewer's own (`presentParkedTools`).

**Replays.** `scripts/native_tick_trace.py RECORDING --out R.json --replay` of every episode of both sessions (five each, load 5.8 to 8.1, swap 8.6 to 9.1 GiB,
indicative) reproduces its recorded final digest: all ten episodes match (`n3/replay-c2-summary.json`; whole-tick p50 1.5 to 5.4 ms and p95 8 to 33 ms over the long episodes). No digest was rebaselined.

**Python engine.** Unchanged by construction and by test: `sandboxWorkingSite` without `slot` takes the Python search exactly as before (`lifts = (0,)`, the 3D
reach, the vessel-first choice); the native clearance is selected only when the episode's engine is `native`; `siteQuestion`, `siteOutcome`, `bringToStandoff` and
`arrivalText` take the old paths for it (`desktop/tests/sandbox-standoff.test.mjs`); the meter's `outside-view` is native only. The desktop suites (457, 1,065 and
804 tests), `tests/test_physics_episode.py`, `test_physics_world.py` and `test_physics_clearance.py` (52) and
`tests/test_surgical_episode_bridge.py` (41) pass. The plain Python-engine `--sandbox` check (`n3/py-1440.log`, 1440 × 900) ran 60 steps ok and
4 FAILED (`holdCardIsHonest`: a hold that ended at the tube contact limit, `trayWithdrawsThenExchanges`: a trailing `withdraw` after the bring, `noEffectReasonOnTheCard`,
`graspCardIsHonest`); the December 13 run of the same check (`sandbox-20261213/msA/s1440.log`) had three other failures. A run of the same check on the tree as it was when the unit began
(`git archive f4ff567d`) was queued for the baseline and cancelled unrun at the time box, so those four are not attributed by measurement; the requests of the Python path are
the same as before the unit.

**Disk.** The exploratory and confirmation sessions' recordings (0.9 GiB), `session-trace.json` files (0.6 GiB) and full replay reports (0.3 GiB) were moved to the owner's drive (`qc/sandbox-20261214/n3/`, byte-compared)
and removed locally; `n3/RESTORE.md` says how to bring one back.

##### Plain Sandbox check and tray coverage (X1, December 15)

The plain `--sandbox` check is distinct from `--sandbox --session`. The four Python failures in N3's
`n3/runs/py-1440/live.json` are explained by the earlier controls and checks:

* `holdCardIsHonest`: the stroke stopped at the tube contact limit without a hold. The card correctly said
  “Nothing was held: tube contact limit.” (`84f8cc24`). The check looks for lowercase `nothing was held`
  or `Refused`, case sensitive.
* `trayWithdrawsThenExchanges`: the goals were withdraw, exchange, place, move, **withdraw**. The first
  pair is the exchange. `bringWithApproaches` (`5bf32c59`, `67c9a21f`) withdraws after even the last failed approach;
  the check counts that withdrawal too.
* `noEffectReasonOnTheCard` and `graspCardIsHonest`: stills `10-bipolar-space` and `11b-grasp` show
  the failed bring messages (retained tissue collision and unsupported tissue respectively).
  `handCardModel` (`5bf32c59`) suppresses the last effect while a stop message is present. The bipolar
  effect row says “No compatible structure intersected by the working tip”; the grasp ended without a grip.

The checks date to `bbe0bcec` and `fdbd9027`. In `4e01b580` through `b0154a7a` the new pointer and hold sequences belong to the session programme;
the plain checks above did not change. The Python request still asks for 6 mm separation when the other
tool is inserted, and the bridge uses the original 3D reach and vessel-first ranking. Only native
episodes ask for clearance, route via the exterior or retry the registered approach. No N3 leak found.

**Initial decision before P6: keep Python as the default.** The tray is `toolGroups(view.catalog)` from the episode's
`started.instruments`, including the scene's navigation pointer. `test_native_tray_outcomes` on
PTNT_9458 exchanged and placed all 22 tools, then applied each for 0.1 s in air at RAS (1, 2, 300) mm
with the catalogue defaults and `handKeys` jaw closure. An accepted exchange, movement or a `done`
goal is not evidence of the advertised action. **NYN** means `NOT_YET_NATIVE` in the effect rows;
17 Space actions gave it at X1. The same code covers both absent actions and laws that report no reason in air.
P6 supplied nine actions. The remaining eight now report the family's own result on the input's tick,
including the energy delivered by the electrodes. The test requires the NYN set to be empty.

| Tray instrument | Space in air | Other native outcome or missing family |
| --- | --- | --- |
| CUSA, scalpel, micro scissors, dural scissors | `NO_TISSUE_IN_CUTTING_REGION` | No tissue within cutting reach. The app also cut with the CUSA. |
| Irrigation | Liquid changed | `flowMm3PerSecond` already maps to mL/min. |
| Cranial drill, craniotome | `NO_CUTTER_FEED` | Rotary removal with feed: 12,392 and 6,576 sub-samples on synthetic coupons. |
| Brain retractor | `NO_TISSUE_WITHIN_REACH` | G placed the arm, release accepted. Moving contact and retained hold differ from stationary Space. |
| Frazier suction | `NO_LIQUID_AT_MOUTH` | G activated, mouth unsealed (`MOUTH_UNSEALED`), deactivation accepted. Aspiration with liquid present on the coupon. |
| Bipolar forceps | `NO_ELECTRODE_HEAT_DELIVERED` | Heat on contact (0.25 J on the coupon); `electricalJ` reports heat, not proof of coagulation. |
| Tumor forceps, bone flap holder, membrane forceps | `NO_MATERIAL_BETWEEN_JAWS` | G: no material between jaws. Extract: not grasping. Release: not holding. These are native refusals, not retained grasps inferred from Space. |
| Dissector, periosteal elevator | P6: `NO_INTERFACE_SWEPT` | `bluntSeparation` after the hand pays for the swept interface; below threshold `BELOW_SEPARATION_WORK`. |
| Cortical and subcortical probes | P6: mapping readout | Native tip, contact classes and retained cells; publisher uses supplied probe/site evidence first, then declared model estimates, otherwise unknown. New sensing profiles have zero coagulation power. |
| Navigation pointer | P6: navigation readout | Actual tip in patient RAS, contact classes and cells, registered preoperative image position and assumed registration error. No shift compensation. |
| Raney clip applier | P6: `NO_OPPOSED_PURCHASE` | A placed clamp follows two scalp samples at a free edge. Its jaw pressure contributes to local wound back-pressure until purchase is lost. |
| Dressing forceps | P6: `NO_COVERED_SURFACE` | A rigid pad subject to gravity and contact. No absorption or automatic hemostasis. |
| Needle driver | P6: `NO_OPPOSED_PURCHASE` | A tensile thread joins opposed active margins across an opening. It fails on overload or loss of an anchor. |
| Fixation driver | P6: `NO_FIXED_PURCHASE` | A locked joint fixes a detached bone body to retained bone. It fails on overload or loss of purchase. |

P6: `INTERFACE_ENERGY_N_PER_MM` in `physics_world.py` declares assumed-research values only:
scalp (pericranial proxy)–bone 0.1, dura–bone 0.05, membrane–brain and membrane–dura 0.002,
tumour–brain 0.001 N/mm. Replace with rate-matched hydrated peel work per released area after
subtracting friction and bending. No label pair means no interface law. The discretisation opens
a one-sample kerf rather than a zero-thickness split; the interface normal is the original grid
face normal. On a 1 mm edge the 0.025 and 0.1 N/mm coupons opened at 102% of predicted force,
not at 98%, with hand work within 5%. Both tray tips opened the compliant side only.

Closure (`CLOSURE_DEVICES`, assumed-research): fixation reach 3 mm per side, failure at
10 N joint reaction; thread bite reach 2 mm, stiffness 0.1 N/mm, slack length half the initial
span, failure at 1 N. The closure tests use weaker bonds to exercise overload. The clip's
0.2 N over a circular pad of radius 1 mm contributes 63.66 kPa inside the jaw cylinder;
the synthetic wound stops flowing and resumes on anchor loss. This is pressure, not a permanent
thermal seal. The 1.9 × 1.9 × 0.4 mm dressing weighs 1 mg. These are lumped devices, without
screw insertion, needle passage or pad chemistry. Replace assumptions with pull-out tests,
force–extension curves, measured jaw force and contact area, and pad dimensions and mass.

The additional measurements used unpaced native `Runner` goals with the operative tool profiles
(`x1/coupons.py`, `native-base.txt`, `electrodes.txt`). Rotary: 4 mm at 4 mm/s on a 3 mm
`test_physics_bone.SYNTH` specimen. Electrical: four ticks with the tip at z = 3.5 mm on
`test_physics_fluid.cavity_block`; subcortical 0 J. Suction: the same block filled with irrigant.
These are software observations, not calibrated responses. A cumulative electrical ledger cannot
attribute heat to a particular hand or input. Converting a momentary apply to a retained hold or
grasp would change its semantics. None of the absent actions has an equivalent command to rename.

**Commands.** `setGoal` covers exchange, place, apply, activate, deactivate, hold, grasp, release
and extract above. The native mailbox/pose test also advances a move, steers the other hand, cancels
it (`cancelGoal`) and withdraws. The native episode tests and hidden check exercise `episodeAck`
(advance the FIELD base), `requestView` (slots and persistence from the native state), `pauseEpisode`
(clock frozen, goals ended), `resumeEpisode` (no catch-up), `stopEpisode` (final FIELD and END),
and Reset (`resetPractice`, new episode at baseline). `saveEpisode` is outside Sandbox and refused
with `EPISODE_SAVE_NOT_NATIVE`. The first tray run's entire `unsupportedFields` was
`{fluidLedgerV1: 5, injuryV1: 1}`. Both now travel unchanged as [keyed FIELD records](../episode-stream-contract.md#native-wet-field-fields-p5a);
the tray test and all eight finished native episodes below reported `{}`. Unknown fields are still counted.

**After the switch** (`x1/switched/`, selector unset, hidden, `RESECTIONLAB_NATIVE_TICK_TRACE=1`).
`sandboxEngine` now checks the status label and the engine in every completed episode summary.
All eight were native with no unsupported fields and no Python entries on the tick thread.
`default1440` passed 64/65 checks (load 1.44 → 2.90, swap 1933 MiB); `default1050` passed
64/65 (2.45 → 2.69, swap 1933 MiB). Both passed every check the native selector passed below.

* `holdCardIsHonest` exposed a display defect. The failed Bring left the instrument withdrawn,
  and its stop message hid the subsequent G refusal. The native hand now shows the newer outcome:
  “Refused: the instrument is withdrawn. Bring it to the working point first (F).” Both checks pass.
  Neither run took that hold.
* `graspGoalAcceptedByTheEngine` still fails. It requires a non-refused goal end, not a particular
  wording. The command reached the engine. At 1440 the hand was withdrawn (`TOOL_NOT_INSERTED`,
  same card as above); at 1050 the jaws closed on nothing (`NO_MATERIAL_BETWEEN_JAWS`, “Refused:
  no material between jaws.”). The card and extraction guard both passed. Unlike a Python
  `done` without purchase, these are explicit refusals. The scripted approach did not prove a grasp.
* The bipolar rows in these runs recorded no delivered heat alongside slight tool movement.
  The card used the old default “Coagulated tissue.” It now also reads `noRemovalReason` when
  motion is present, rather than inferring a thermal effect from the instrument name.

**Confirmation after the card fix** (same options, still no selector). Both runs showed
“Running · real time · C++ engine” and “Nothing happened: the electrodes delivered no heat.”
Each passed 64/65 checks, including `holdCardIsHonest` and every check the selector-set native
baseline passed. Each failed only `graspGoalAcceptedByTheEngine`: the forceps were withdrawn
(`TOOL_NOT_INSERTED`). The engine refused and the card said so. No extraction was sent.

| Run | Native ticks by ended episode | Hold card | One-minute load / used swap MiB |
| --- | --- | --- | --- |
| `confirm1440` | 4587, 920, 480, 112 | Refused: the instrument is withdrawn. Bring it to the working point first (F). | 2.35 → 3.37 / 1925 |
| `confirm1050` | 2540, 440, 457, 100 | Holding tissue · Hold taken. The retractor stayed in the field after exchange. | 2.52 → 2.92 / 1925 |

All eight ended episodes reported `unsupportedFields: {}` and passed the per-thread Native gate.
The separate `--native` trace (`gate.json`, load 3.91, swap 1933 MiB) counted 0 tick-thread
Python calls in 242 ticks, 14,668 on the publisher and 51 on the mailbox; the committed
practice endpoint was unchanged. The Python baseline before the switch (`x1/idle.json`,
`x1/cut.json`) passed 0/80 idle ticks and 0/245 ticks in the cutting scenario.

**Before the switch** (`x1/` under `testcases/outputs/sandbox-20261214`, `windowShown: false`, 64 checks,
one-minute load and used swap in MiB at start → finish). No check was relaxed.

| Engine | Size | Passed | Load / swap | Failures |
| --- | --- | ---: | --- | --- |
| Python, selector unset | 1440 × 900 | 60 | 7.82 / 6296 → 7.72 / 7893 | Same four as N3 above: tube limit, trailing withdrawal, no bipolar effect text, no grasp effect text (`Grasp tissue first (G), then X extracts it.`). |
| Python, selector unset | 1050 × 720 | 63 | 4.97 / 7797 → 5.54 / 6026 | `holdCardIsHonest`: contact limit, no hold or effect line; card shows retained tissue collision. |
| Native, selector set | 1440 × 900 | 62 | 3.92 / 1989 → 3.68 / 1989 | `holdCardIsHonest`: hold refused, effect line absent; card says “The left instrument stopped 2 mm short of the working point at contact.” `graspGoalAcceptedByTheEngine`: “Refused: no material between jaws.” |
| Native, selector set | 1050 × 720 | 62 | 2.81 / 1981 → 2.60 / 1965 | Same two failures and messages. |

Each native check's bipolar Space also recorded NYN (input 4264 / 4502). An earlier native launch with
the old renderer (`index-DV_Xasaq.js`) ended after one tick: `sessionCompleted`, “Timed out waiting for
viewer settled” (1.40 / 2045 → 1.26 / 1989). The complete runs used the rebuilt reader and writer.
See the [Native tick gate](../current-status/01-sandbox.md#sandbox-december-13-2026) for the separate traces.

##### First visible response and geometry with its pose, A4 (December 15)

**Definitions, written before any change.** The owner's gate is input to the first visible
response. The meter's time is always the input's key or pointer event to the completed GPU fence
of a presented frame; the frame must draw the engine's accepted state for that input (never a
locally predicted pose, a ghost or any cosmetic echo). Per input class:

| Class | The presented frame counted as the first visible response | The physically caused change it shows | What A3's meter counted |
| --- | --- | --- | --- |
| move (steer, drag, wheel) | the first fenced frame whose drawn POSE is the accepted pose of a tick that sampled the input, in which the tool has moved toward the requested pose, and in which some vertex of the drawn tool mesh lies inside the view (or did in the frame before: the move took it out of view) | the tool's drawn pose changed by the engine's motion | the same frame, but only once the tool's **tip** projected inside the view; a tool whose shaft was in view and whose tip was off screen waited for the tip (A3: about 400 ms of the move p95) |
| cut (apply with removal) | the first fenced frame whose drawn wall (or removal) revision is at least the tick that removed material for the input, with a POSE at least that tick | removed material drawn | unchanged |
| irrigate, aspirate (liquid) | the first fenced frame whose drawn liquid revision covers the tick that changed the liquid for the input and whose drawn liquid differs from before | liquid drawn | unchanged |
| exchange | the first fenced frame whose drawn hand carries the requested instrument (the engine's exchange began at that tick) and in which the change is on screen: the hand's tool is in view now, or it was in view in the frame before (the old tool leaving the field) | the commanded change beginning: the old tool gone, the new tool mounted | only a frame with the **new** tool's tip in view, after its approach (A3 p95 1,233 ms) |
| place, withdraw | as exchange: the first frame with the accepted insertion or withdrawal drawn and on screen (now or in the frame before) | the tool starting its placement or withdrawal | the same, with the tip test |
| hold, grasp, release, activate | the first frame with the accepted tool state drawn (activation, jaw, insertion or motion toward the hold) and on screen | the commanded change beginning | the same, with the tip test; a hold's acquisition after an approach was counted at the effect tick |

A3's quantity stays in every summary under its own name (`tip in view`) beside the first visible
response. The hand card is not counted: it is drawn by the DOM outside the fenced frame. A frame
that draws a POSE newer than its geometry is never a response (rule below).

**Runs.** All runs are hidden, PTNT_9458, seed 20261203, 1440 × 900, native world, one at a time through
`scripts/dev_job.py`. Each row gives the one-minute load at start → end and used swap in MiB. Loads above 3 are
indicative. Summaries are under `testcases/outputs/sandbox-20261214/a4/`.

| Run | What | Load, swap |
| --- | --- | --- |
| moveBefore | `--steps m` (new development step: the right hand drawn back, then 250 ms arrow presses away from tissue), 75 s, `RESECTIONLAB_REFERENCE_PATHS=episode-pose-geometry-hold` (A3 presentation) | 10.07 → 5.71, 1933 (indicative) |
| moveAfter | the same with the presentation rule | 4.02 → 1.97, 1933 (indicative at start) |
| prog1 | steps a–g and x, 120 s, presentation rule | 2.18 → 2.65, 1933 |
| prog2 | prog1 with `episode-field-coalescing` (attempt 1) | 2.63 → 1.14, 1933 |
| prog3 | prog1 with the FIELD acknowledged at decode instead of at the drawn fence (attempt 2, reverted) | 2.71 → 3.52, 1933 (indicative at end) |

**Fixed path of a move.** First visible response of a move with nothing else happening, p50 / p95 / max ms
by hop (`FIRST VISIBLE RESPONSE BY CLASS` of the summariser; spans overlap, small negative cross-clock spans
are alignment error). The publisher already waits on the runner's frame serial (`wait_serial`), so its wake
costs the publication column, not a cadence. The input that arrives just after a tick waits for the next
tick (the mailbox column), as the 40 Hz law requires.

| Hop | moveBefore (114 inputs) | moveAfter (115 inputs) |
| --- | --- | --- |
| key event to goal | 0.4 / 22.1 / 42.7 | 0.5 / 23.0 / 48.4 |
| IPC to mailbox | 1.1 / 1.6 / 3.7 | 1.1 / 1.6 / 3.7 |
| mailbox to tick start | 3.6 / 19.6 / 22.3 | 5.8 / 20.5 / 23.6 |
| tick | 1.5 / 2.1 / 19.9 | 1.4 / 2.0 / 3.0 |
| tick end to POSE published | 0.6 / 1.0 / 5.4 | 0.6 / 1.0 / 1.1 |
| main to renderer | 0.2 / 3.7 / 5.8 | 0.2 / 3.3 / 14.3 |
| receipt to installed (includes any hold) | 0.1 / 0.2 / 0.2 | 0.1 / 0.2 / 15.5 |
| installed to frame start | 9.1 / 19.2 / 20.7 | 7.8 / 19.0 / 21.2 |
| frame CPU | 3.9 / 5.0 / 5.7 | 3.9 / 4.9 / 5.5 |
| submit to GPU fence | 20.4 / 22.5 / 23.6 | 20.4 / 22.0 / 24.3 |
| **total** | **45.5 / 72.3 / 74.0** | **46.0 / 70.6 / 81.2** |

With nothing else happening, the move meets the target (p50 at most 50 ms, p95 under 100 ms) before and
after. Both meters agree here because the right tool stays in view. The largest fixed hops are the GPU
frame (about 20 ms) and the wait for the next animation frame. In free moves, deformation and pial rows
still changed in 33 FIELDs while the tool left tissue. This held 62 of 3,743 frames in moveAfter (released
waits 35 / 72 / 96 ms).

**Presentation rule.** A native POSE names the newest field revision of its tick. The viewer installs it only
over a drawn FIELD of at least that revision. Otherwise it holds the older pose and geometry together and counts
the hold ([contract](../episode-stream-contract.md#pose-and-geometry-of-one-tick-a4), [viewer](../../desktop/src/viewer/docs/05-one-outstanding-build-under-continuous-cuts.md#pose-and-geometry-of-one-tick-a4-december-15)).
Both A3 meters are unchanged. The original flag counts fenced frames drawn while a received FIELD newer than
the drawn geometry waited for more than one frame. The revision check counts frames whose drawn wall is older
than the wall the publisher had ingested at the drawn POSE.

| 120 s programme | Original stale flag | Wall older than POSE / compared (unflagged) | Held frames / fenced | Hold wait p50 / p95 / max ms |
| --- | --- | --- | --- | --- |
| A3 second (load 2.96 → 3.31, same steps) | 396 / 5063 | 675 / 5062 (503) | not held | not held |
| prog1, presentation rule | 354 / 5418 | **0 / 5417** | 3410 / 5438 | 69 / 228 / 694 |
| prog3, attempt 2 | 2973 / 5506 | 0 / 5506 | 3437 / 5524 | 60 / 249 / 1298 |

No presented frame drew a pose newer than its geometry. The rule creates holds whenever tissue moves. During
contact, deformation and pial rows change on most ticks. A pose then waits for the FIELD that covers it. In
prog1 the covering FIELD was published 30.1 / 170.3 ms (p50 / p95) after the tick, behind the one
outstanding acknowledged FIELD. The view install began 3.8 ms after receipt and took 31.8 / 40.8 ms of main
thread time. The release came 0.7 ms after install. The original flag still counts frames in which a newer
FIELD waits behind the build, so it is not zero.

Two attempts to shorten the hold both failed:

1. **Attempt 1:** send every changed FIELD at once (`episode-field-coalescing`, prog2). The desktop still
   acknowledges at the drawn fence. The FIELD base fell 64 messages behind in 10 s. The stream failed with
   `EPISODE_STREAM_BASE`, and the session ended after 411 ticks.
2. **Attempt 2:** acknowledge each FIELD when decoded, while drawing one view at a time (prog3). The covering FIELD
   left 1.6 / 34.1 ms after its tick. The hold changed from 69 / 228 to 60 / 249 ms. The original stale
   flag rose from 354 to 2,973 frames, and cut first visible worsened from 231 / 579 to 375 / 1,261 ms.
   This attempt was reverted.

The remaining cost is the per-FIELD view install on the main thread. Each view runs `cavity-update`
(9.5 ms), `wall-pose` (6.4 ms) and the accepted surfaces before its frame and fence. Options include installing
pial and deformation rows without the full view, or moving the band pose off the main thread. Both are open.

**First visible response by class in prog1** (p50 / p95 / max ms; A3 meter beside it)

| Class, n | First visible | A3 meter (tip in view) | Largest stages |
| --- | --- | --- | --- |
| move 52 | 126.5 / 1020.7 / 1829.3 | 126.5 / 1444.4 | hold 35.3 / 53.7; tail is the left tool approaching from above with no vertex in view (`inView` false) for up to 1.8 s |
| cut 14 | 231.3 / 578.7 / 578.7 | 239.7 / 578.7 | FIELD publication 72.7 / 323.9, worker 33.6 / 61.9, install 40.8 / 60.2 |
| exchange 6 | 642.8 / 2041.7 | 642.8 / 8186.7 | the exchanged tool is parked (not inserted) and hidden until the hand inserts it |
| place 6 | 95.5 / 173.7 | same | hold 37.1 / 82.6 |
| withdraw 11 | 137.7 / 274.8 | same | hold 39.1 / 50.7 |
| hold 1, grasp 1 | 140.9, 239.7 | 140.9, — | hold, tick |
| irrigate 1 | 146.9 | 146.9 | install 34.1 |
| all 93 / 91 | 150.6 / 1004.4 / 2041.7 | 150.6 / 927.9 / 8186.7 | |

The first visible response lowered the exchange tail (8.2 s to 2.0 s) and explained two inputs: 6 of
128 remained unexplained versus 8 under the A3 meter. The rule made moves in contact slower than A3's
81 ms p50, because the tool now waits for tissue drawn in the same tick. A tool approaching from above can
stay wholly outside the view volume for about a second, and an exchanged tool is parked and hidden until
inserted. Both are drawing facts, not delivery delays: drawing parked tools in the surgeon view, or
an approach path and framing that keep the tool in view, are decisions for the owner. This unit did not
change either.

**Five-minute confirmations.** Hidden sessions, recorded native episodes, 300 s, steps a–j and x, the same native
build at both sizes (`_physics_cpp` SHA-256 `d3c9fce86f1b3292e8fb2cc7b8baa1c2c249426bdf49bd93196b0e9d89232d65`)
and the presentation rule. Each column uses its heading's load and swap. Loads at or above 3 are indicative. Neither
session is the owner's quiet ten-minute qualification.

| Gate or diagnostic | 1440 × 900, load 2.56 → 2.79, swap 1925 MiB | 1050 × 720, load 1.99 → 3.16, swap 1925 MiB |
| --- | --- | --- |
| Programme | NOT MEASURED: a–j and x ran, but only 2 of 3 Resets fit in 305.6 s | PASS, 3 of 3 Resets, 307.4 s |
| Tick/s, session and worst 10 s | FAIL 40.00 / 37.13 | FAIL 40.05 / 35.85 |
| Backlog | not growing (slope −0.02 ticks/min; NOT MEASURED with the programme) | PASS +0.07 |
| Fenced FPS, session and worst 10 s | FAIL 39.67 / 28.9 | PASS 46.32 / 33.8 |
| First visible, matched, p50 / p95 / max ms | FAIL 189, 152.2 / 630.1 / 1038.6 | FAIL 177, 106.7 / 630.1 / 2557.2 |
| A3 tip in view, matched, p50 / p95 / max ms | FAIL 189, 153.0 / 638.3 / 2609.2 | FAIL 173, 110.1 / 711.1 / 3217.8 |
| Unexplained (first visible / A3 meter), lost | FAIL 17 / 17, 0 | FAIL 15 / 18, 0 |
| Original stale flag / fenced | FAIL 886 / 11717 | FAIL 910 / 13737 |
| Wall older than POSE / compared | **0 / 11717** | **0 / 13737** |
| Held frames, hold wait p50 / p95 / max ms | 7140 of 11858, 58.1 / 273.0 / 1319.5 | 6474 of 13893, 45.1 / 152.3 / 638.6 |
| Memory slope, renderer MiB/min | FAIL +36.95 | FAIL +195.66 |
| Removal, hold, liquid kept on return | PASS | PASS |
| Cut adds removal | PASS | FAIL 4755 → 4755 |
| Resets, slowest settled ms | PASS 2, 933 | PASS 3, 985 |

The renderer footprint samples move up and down by up to 900 MiB (1050: 1,604 at 18 s, 3,000 at 178 s,
2,336 at 219 s, 2,470 at 319 s). This is not a monotonic climb, but the gate FAILs. A3 measured −40 and −38
MiB/min. This unit did not isolate whether the held POSE copies or the meter contribute. First visible by class,
p50 / p95 / max ms (hold is the receipt-to-install span of the drawn POSE):

| Class | 1440 × 900 | 1050 × 720 |
| --- | --- | --- |
| move | 97: 120.7 / 331.2 / 803.3 (hold 31.0 / 81.5) | 90: 89.7 / 562.3 / 2122.6 (hold 19.6 / 48.8) |
| cut | 35: 265.2 / 421.1 / 537.4 | 30: 195.2 / 347.7 / 536.0 |
| exchange | 15: 630.1 / 1038.6 | 13: 604.3 / 2557.2 |
| place | 14: 80.5 / 155.2 | 14: 76.2 / 131.9 |
| withdraw | 22: 89.3 / 181.9 / 215.8 | 23: 88.8 / 267.1 / 335.1 |
| hold, grasp | 3: 155.0 / 183.6; 1: 170.4 | 2: 72.3 / 87.3; 2: 151.7 / 246.9 |
| irrigate | 2: 122.0 / 154.3 | 2: 97.3 / 119.0 |

**Unexplained inputs, classified from the session records** (`testcases/outputs/sandbox-20261214/a4/tools/unexplained.py`):

| Cause | 1440 | 1050 | Fixed |
| --- | --- | --- | --- |
| Placement drawn inserted and visible 102–218 ms after the input. The frame carries the next move's POSE because the move was sent 4–68 ms later and the placement's own held POSE was superseded before it could be drawn. | 7 | 7 | Meter, after the confirmations: an insertion or withdrawal persists through later moves until the next place, withdraw or exchange of that hand (test `A4 first visible response of a placement survives a superseded POSE`). Two of the 14 were drawn with the tool wholly out of view and stay unexplained. |
| Move accepted with 0 mm, no rotation and no reason | 3 | 0 | No. The native outcome needs a no-effect reason. This is a command-mapping hunk owned by the other unit. |
| Accepted motion below the meter's 0.001 mm toward the target (apply 0.00002–0.0003 mm, moves 0.04–0.08 mm away from the target direction) | 4 | 2 | No. Nothing visible changed, and the engine gave no reason. |
| A goal replaced by the hand's next goal within 0–19 ms, before its POSE could be drawn | 2 | 3 | No. |
| Released or withdrawn tool parked and hidden (`hidden mesh`) | 1 | 3 | No. Parked tools are hidden in the surgeon view. Drawing them is the owner's decision. |

**Replays.** Every recorded episode replayed (`scripts/native_tick_trace.py --replay`, the frozen build above)
to its recorded digest, with no rebaseline. Replay loads were 2.61 → 3.59 and 2.53 → 3.33, with swap at 1925 MiB.

| Size | Ticks | Digest |
| --- | --- | --- |
| 1440 | 4758 | `sha256:df879e00f4b2e4b0bc1957e30b557c5ee8844c8bfe70e096047d8fa052106512` |
| 1440 | 3957 | `sha256:de6faaa1033ff1bd840b95af897aa7472e09dbaaf2494b8a36a94b1e9906bf59` |
| 1440 | 8 | `sha256:324d5eb9549715325cf75ef0847653e4788cb4c4fe5d08d9cd85418e1cd9d50a` |
| 1440 | 3065 | `sha256:273c817012ed01c6083138c72b26f644f043cb30184a587bd776976ca5ca6acf` |
| 1050 | 6073 | `sha256:c6900f40eac56d8fbd5f61bd121d1580ea8da97c98b43c6f25832602077b1c4d` |
| 1050 | 1 | `sha256:393d9de0a8763e4fc15cf7c28786ae4fb6f3c84a4b964ef13d109449b24899d6` |
| 1050 | 8 | `sha256:324d5eb9549715325cf75ef0847653e4788cb4c4fe5d08d9cd85418e1cd9d50a` |
| 1050 | 4538 | `sha256:9567089a9850bb968c74adf9ab2aa5b7bc069eb8c2747c5a4a0050b5b4430e00` |
| 1050 | 1205 | `sha256:c749bb66a6a25d61295e9979286e4d009045ce9505cf36f6a3a7cf94ebff8984` |

Runs, recordings, the frozen build, replays and methods are under the drive's `qc/sandbox-20261214/a4/`,
verified by checksum. The pointers and summaries are in `testcases/outputs/sandbox-20261214/a4/`.

**What still fails and why.** The input gate fails at both sizes. Its p95 comes from three causes, none of
them the fixed path. First, the left tool approaches from above wholly outside the view volume for up to
1.8 s, and the meter counts it only once some vertex is in view. Second, an exchanged tool stays parked and
hidden until the hand inserts it, 0.6–2.6 s later. Third, the presentation rule holds a POSE for the FIELD
of its tick: the median wait is 45–58 ms and the p95 is 152–273 ms. Each FIELD's view install takes 32 ms of
main thread before its frame and fence. A cut's first visible response still includes 34 ms of worker build
and 41 ms of install. A move with nothing else happening meets the target. The original stale flag still
counts frames in which a newer FIELD waits behind the build. No presented frame drew a pose newer than its
geometry.

##### Native cutting strokes and grasp approach, N4 (December 15)

The plain check previously exchanged the loaded retractor, leaving it in the field.
The working-site answer named both that blade and the right bipolar as blockers
of every approach from the last tip. The exchange ended, no placement began
and G returned `TOOL_NOT_INSERTED` (64/65 at 1440 × 900, load 2.37 → 3.33,
swap 1893 MiB). After the retained-hold, swap and leave/return checks the
native script now takes the left hand with Tab and releases the retractor with G
before the idle bipolar’s Withdraw button takes keyboard focus. It requires
the replacement forceps to be inserted. The old line then gave
`NO_MATERIAL_BETWEEN_JAWS` at 1050 × 720 (load 3.10 → 3.45, swap 1885 MiB).
The check steers beside the cavity before the full advance, grasp and
extraction checks. The receipt keeps the site decisions and hand poses in
`twoHands.graspApproach`. A grasp accepted with purchase may lose it again.
On native poses the card now retires “Grasp taken” when neither grip nor hold
remains. This preserves the original fade time and the engine’s event.

**Plain check.** All windows stayed hidden. These were independent fresh native
builds in the shared checkout. Loads here and below are the one-minute average
at start and finish, with swap used in MiB. Results include concurrent light
checks from the solver work and are indicative.

| Window | Load / swap | Checks | Grasp |
| --- | --- | --- | --- |
| 1440 × 900 | 3.81 → 5.91 / 1885 | 65/65 | Arrived, accepted, then lost the grip. X sent nothing. |
| 1050 × 720 | 4.55 → 4.50 / 1885 | 35/37 before stop | Initial drag registered no travel. The replacement stopped 3 mm short and was withdrawn. The insertion assertion stopped the check. |
| 1050 × 720, identical repeat | 3.35 → 4.67 / 2739 | 64/65 | Arrived. G returned `NO_MATERIAL_BETWEEN_JAWS` and the card said so. X sent nothing. |

The smaller window still fails. The same lateral key press moved the open
jaws about 0.9 mm on the repeat and 3 mm in the larger window (loads and
swap above). Both the original line after clearing the field and its neighbour
missed at the smaller size. A next option is to check retained samples in the
closing jaw gap at a candidate pose before steering to it. The CUSA query
does not predict jaw purchase.

**Stroke selection.** The [native Space control](../desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate)
sends one move with `stroke` ([stream contract](../episode-stream-contract.md)); the native query answers it, or this one on a restored copy.
`physics_clearance.choose_stroke(scene, world, slot, labels, parameters, outward=None)`
reads the restored world and the immutable label volume. It excludes detached
owners, transports retained grid samples through active soft regions and tests
the face against the material's positive fragmentation rate and the mouth and
rim reach. A vessel limits travel. The check sweeps the turn and feed against
the other hand, placed tools and stiff anatomy using the existing penetration
criterion. The search follows the shaft first, then 5°, 10° and 15° rings
inside the corridor. It returns a target within the checked 20 mm or a reason.
A face already touching material can work without translating. The query
does not simulate deformation during the stroke. No binding or law changed.

The programme tries the image-right hold first, preserving the opposite-side
retry. With a blade held it aims B across the line to A at the seeded radius.
The original powered intervals start after the answer and extend if needed.
On return a pixel can pick the cavity wall. The programme now corrects the
lateral error with arrow keys from the accepted pose before advancing, then
checks the actual return against the original distance gate.

**Input accounting.** A held direction used to create a new pose target on
each display refresh, even while a hand was held at contact. Native translations
now keep one velocity until the input changes. The advance into a deep cut
continues into the Space request. A direction release stops the feed immediately
and waits one tick before issuing a stationary apply if Space is still down.
This avoids sending a dwell between W-up and the next sweep. Adjacent poses
and the native fluid result supply the [stationary reasons](../episode-stream-contract.md).
The response meters, drawing and programme verdict rules are unchanged.

**Recorded programmes.** Hidden Electron, prepared start, default native
world, 300 s requested, seed 20261203, native command recording on and
screen recording off. The table headers give load and swap for every
measurement in that column. NM means NOT MEASURED. These do not qualify
the ten-minute Sessions gate.

| Measure | 1440 × 900 · load 3.72 → 2.97 · swap 2715 | 1050 × 720 · load 3.21 → 3.71 · swap 2715 → 2707 |
| --- | --- | --- |
| Programme | NM, 313.9 s, all step IDs succeeded at least once, 2/3 resets | NM, 308 s, all step IDs succeeded at least once, 2/3 resets |
| Removal kept at A, sub-samples | PASS, 5559 → 7225 and 10918 → 13937 | PASS, 4907 → 4907 and 12180 → 15692 |
| Hold kept, liquid ledger, reset state | PASS, PASS, PASS | PASS, PASS, PASS |
| Cut adds removal, sub-samples / cells | PASS, 7225 / 632 → 8703 / 646 | PASS, 4907 / 633 → 6371 / 640 |
| Requests that removed / refused / approach failed before Space | 10 / 0 / 0 | 8 / 1 / 1 |
| Query ms, min / median / max, plus median restore | 57.2 / 63.4 / 124.4 + 16.0 | 55.1 / 62.7 / 172.1 + 14.4 |
| Engine removal by b, d, f, g in cycle order, sub-samples plus cells | 4058, 850, 1426, 1436 then 1807, 11, 2926, 1561 then 3778, 795 | 3844, 503, no approach, 1450 then 2166, 3203, 2748, 998 then 3557, refused |
| First visible, applied / superseded / cancelled / refused / no effect / outside view / unexplained / lost | FAIL, 202 / 0 / 45 / 1 / 0 / 0 / 5 / 0 of 253 | FAIL, 199 / 0 / 41 / 2 / 2 / 0 / 3 / 0 of 247 |
| Tip in view, same order | FAIL, 197 / 0 / 45 / 1 / 0 / 5 / 5 / 0 | FAIL, 188 / 0 / 41 / 2 / 2 / 8 / 6 / 0 |
| First visible / tip in view / cut phase p95 ms | FAIL, 1173.2 / 1027.5 / 520.3 | FAIL, 1057.5 / 906.7 / 665.4 |
| Speed ticks/s, session / worst window, backlog | FAIL, 40.05 / 39.26, backlog NM | FAIL, 40.05 / 39.01, backlog NM |
| Fenced fps, session / worst window | FAIL, 43.45 / 24.9 | FAIL, 46.29 / 28.4 |
| Stale geometry, renderer MiB/min | FAIL, 1402/13237, +101.96 | FAIL, 1528/13819, +146.63 |

For the larger window, a 10° neighbour reached material before the blade
limited travel on the second d. In the last partial cycle neither the
retractor nor suction acquired a hold. The cut removed material but d failed
its retained-hold requirement. For the smaller window the first f ended
without an inserted cutter. The bring result said success on its second
approach, but the pose check found the tool out. The step failed
before Space. The next B stroke removed tissue. The last d was blocked by
the left retractor and sent no powered stroke.
A next check would correlate the bring result with the hand's subsequent
withdrawal revision and test the full inward feed at hold placement.

Of the larger window's unexplained first-visible inputs, one was a release
with a hidden mesh, two were suction at a dry mouth, and two were bipolar
applications (one initial no-heat result, one with electrical energy).
The dry mouth result now reaches the stream but the accepted pose also
moved slightly. The meter still requires visible evidence. At the smaller
window two had hidden meshes (a move during the B approach and a release)
and one was an in-view forceps release with an engine state change but no
matching visible change. None of these were reclassified.

The earlier 1440 programme before lateral correction and the dry suction
mapping (load 3.10 → 3.11, swap 1885 MiB) passed the programme with 3/3
resets. A vessel blocked the first return, so cut adds removal was NM.
The other 11 requests removed tissue. That run had 6 unexplained and
0 lost of 266 inputs. The corrected run above is the reported result.

**Replay.** Each episode ran through `scripts/native_tick_trace.py --replay`
with its capture's frozen native build. Every recorded digest and every
state section matched without rebaselining. The SHA-256 prefixes are in
episode order.

| Run | Replay load / swap MiB | Ticks | Matching SHA-256 prefixes |
| --- | --- | --- | --- |
| 1440 | 2.25 → 2.66 / 2691 | 12142 | `b02b8f933bd4`, `85f14ccb56da`, `4d338bdb4c5c`, `9cd65f7d69c3` |
| 1050 | 3.04 → 2.80 / 2560 | 11905 | `3f9177e34238`, `c953b8da626c`, `4d338bdb4c5c`, `100f55938bbb` |
| Earlier 1440 | 2.66 → 3.60 / 2691 | 11598 | `9bc8e2ec6970`, `84e64b537e70`, `4d338bdb4c5c`, `52b0ef949141`, `4703d0bf154f` |

Local summaries, `digests.txt` and checksum lists are in
`testcases/outputs/sandbox-20261214/n4/`. The owner's drive holds the
captures, native recordings, frozen builds and replay reports under
`qc/sandbox-20261214/n4/`. No stale-source override was used.
The desktop build and all 2349 desktop tests passed (load 4.79 → 5.33,
swap 2739 → 2715 MiB). The 66 focused Python tests passed (load 3.65 →
2.00, swap 2707 → 2699 MiB), including the working-site result without
a native episode. Rehearse and Python Sandbox keep the existing controls.
