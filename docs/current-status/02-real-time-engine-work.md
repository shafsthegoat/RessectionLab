# Current status · Real-time engine work (November 30, 2026)

Part of [Current status](../current-status.md).

## Real-time engine work (November 30, 2026)

**Patient-to-surgery work paused December 12, 2026.** Preserve the branch for later work.
See the [preservation notice](../../DO-NOT-DELETE.md) and [gate table](../patient-to-surgery-gates.md).

**Closed December 12, 2026.** The branch was closed with its real-time gates unmet. The state at the close,
the gate table, the known defects and the order to resume are in
[Real-time engine branch closed](../operative-rehearsal-resume.md#real-time-engine-branch-closed-december-12-2026).
The summary below is the record up to December 11.

Branch `shaf/the-game-engine-branch` investigated real-time simulator
infrastructure on the paused CTRL_1277 operation: an acquired healthy head with a generated tumour and estimated
skull, cortex, vessels and tracts. The timed interactive workloads use one Apple M2 Pro and CTRL_1277. The separate access experiment also uses CTRL_1686. It is a research
prototype, not a medical device. The authoritative statement of what is met is the
[exit-gates table](../operative-rehearsal-resume.md#exit-gates-for-the-engine-speed-and-real-time-work-set-november-30-2026);
this section summarises it.

**December 3.** In the registered CTRL_1277 microscope, six native drags moved the
inactive CUSA and all three reversals returned to the starting tip. Matching visible
frames took 138–559 ms. With the Frazier, a checked 0.25 mm draw moved two held
tissue owners by 0.462 and 0.476 mm. Both returned within 0.009 mm of their starting
positions after deactivation. The 31-second desktop recordings at both sizes show four
progressive cuts, irrigation, aspiration, held traction and reversal, release and checked
withdrawal in one episode. The filmed grip ran at 5.53–6.04 completed frames/s and
8.08–8.99 physical ticks/s (0.202–0.225 simulated seconds per wall second). The first
cut removed 16 sub-samples 1.88–1.95 mm from the accepted tip, beyond the visible
metal. The pale cut rim also differs from the posed pial contact surface in places.
[Hands-on controls](../rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#native-drag-completion-and-the-oblique-frazier-view-december-3) · [Progressive cut and reversal](../rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#progressive-cut-and-held-direction-reversal-december-3) · [Cut-wall registration evidence](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#shared-source-pial-contact)

An optional inactive CUSA model distinguishes verified hardware contact from proximity
of the wider treatment envelope. On the registered test sequence, three exterior moves
added no contusion. The subsequent move still produced shaft contact and a visible
contusion. Selecting **Move tool** in the compact app reproduced that exact action and
displayed both shaft contact and effect-range proximity. [Inactive CUSA contact](../cusa-contact-model.md#inactive-hardware-contact)

On the separate registered 12-notch CUSA cut, the December 3 production build
rendered 8.88–9.21 frames/s. The visible tool pose or tissue removal changed
1.81–1.84 times/s. Physics advanced 13.05–13.72 ticks/s (0.326–0.343× real
time). The slowest of four inputs at each window size first became visible
after 0.77–1.22 s. Both runs reached the same cut and withdrew successfully.
[Accepted motion, visible updates and throughput](../rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md#matched-quiet-live-performance-with-the-combined-build-december-3)

**December 1.** The practice pad now steers an instrument in the camera plane, through depth and in rotation while the user applies it. Matched films and stills at both window sizes show a cut on the exposed CTRL_1277 cavity wall and fluid leaving under Frazier suction. The two initial CUSA gestures measured 22–23 FPS and 18–19 physical ticks per wall second. A later pair with the same 100 ms quantum measured 16–18 physical ticks per wall second. Input and geometry latency remain open. On a separate registered full-head episode the Frazier acquired cortical tissue, loaded it and released it under local hex mechanics. A 0.5 mm withdrawal moved the held cortical owner by 0.146 mm. The initial desktop grip films put the shaft in front of the measured tissue. In five additional frozen camera views a neighboring wall surface obscured it. The shared pial boundary and hex law are explicit episode declarations. [Desktop gesture measurements](../rehearsal-performance/03-live-step-fixed-cost.md#direct-live-manipulation-on-the-stage-6-recording-december-1) · [Local tissue mechanics](../surgical-physics-v2/01-opt-in-and-patient-identity.md#tissue-mechanics-revision-3) · [Shared source pia](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#shared-source-pial-contact)

**What exists.** Unless marked opt-in, the recorded laws are unchanged and every recorded state id is reproduced.
- Bit-exact speedups of the reference law (engine-speed batches 1, 2 and 3a). Each replaced path stays selectable
  through `RESECTIONLAB_REFERENCE_PATHS`. See the [engine speed handoff](../operative-rehearsal-resume.md#engine-speed-handoff).
- Opt-in stepping revision 2 adds a world clock beside the motion clock, with contact-free flight
  ([design](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#stepping-revision-2-world-clock-and-free-flight)). Under it run a resident world
  state with an occupancy memo, an optional native field kernel (`_world_cpp`), redo-journal rollback, pinned
  unchanged-world occupancy and a `fork()` of 1.75 ms on the haemostasis checkpoint
  ([resident state](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#resident-world-state-and-native-field-tick),
  [scopes, journal and forks](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#unchanged-world-scopes-journaled-rollback-and-forks)).
- Opt-in sub-cell CUSA removal field `removalFieldV1` ([law and renderer contract](../cusa-contact-model.md#sub-cell-removal-field-removalfieldv1)).
- Opt-in fluid law revision 2: hydrostatic fill and spill per liquid body
  ([law](../surgical-physics-v2/05-fluid-law-revision-2-hydrostatic-fill-and-spill.md#fluid-law-revision-2-hydrostatic-fill-and-spill-per-body)).
- Closure readiness revisions 2 and 3: angled views, and the clear-irrigation standard. Revision 3 counts wall under
  a lining as unseen, with the bed beneath UNKNOWN ([batch record](../operative-rehearsal-resume.md#1-second-engine-batch-for-closure-done-november-30-closure-refused)).
- Segmented parallel verification and warm reopen ([verifying and reopening](../operative-rehearsal-resume.md#verifying-and-reopening-the-recording)).
- Live practice from a saved late state (resumed from that state, not replay-verified), field-level view deltas,
  the live simulation loop and tiered renderer admission
  ([how to start](../desktop-workflow.md#start-a-real-time-practice-episode-from-a-saved-late-state),
  [measurements](../rehearsal-performance/02-real-head-field-tick-on.md#live-practice-on-a-late-real-head-state-november-30)).
- Display: a cavity wall drawn from the removal field, cut-wall tissue materials and level-surface liquid
  ([viewer contracts](../../desktop/src/viewer/docs/02-source-resolution-surfaces.md#source-resolution-surfaces)).
- Tract-membership harm accounting (revision 2). Function stays UNKNOWN
  ([contract](../functional_evidence.md#stimulation-mapping-estimate-and-structure-aware-harm-functionalmappingv1)).
  An operator-observation environment and one shared action contract ([observation](../rl-observation-gap.md#operator-observation-and-hidden-truth-november-30)).
- A two-corridor comparison under sampled hidden truth. It covers one host, starts after exposure and runs 200 actions
  per arm ([results and limits](../approach-comparison-checkpoint.md#two-corridors-under-sampled-hidden-truth-november-30-2026)).

**Headline numbers.**
- Reference law under legacy stepping: a `git archive` export of `84309f3e` against the branch head on a quiet
  machine, with every state id equal. A early opening 75.0 → 54.0 s (1.39×), B debulking 61.5 → 19.5 s (3.16×),
  C field control 59.8 → 11.7 s (5.12×), D late field control 252.9 → 37.5 s (6.74×), E haemostasis
  110.8 → 12.0 s (9.26×) ([table](../rehearsal-performance/02-real-head-field-tick-on.md#clean-final-comparison-of-the-reference-law-november-30)).
- Stepping revision 2 at 40 Hz, headless, is a different stepping law: 1.12–1.73 simulated seconds per wall second
  on B–E. Under the legacy law C, D and E run at 0.30–0.56.
- The November 30 held-step workload in the hidden desktop ran 35–38 world ticks per wall second and 0.88–0.94 simulated seconds per
  wall second, at 64–83 fps. Every state the loop sends is shown, with 12–13 ms renderer admission.
- On the 459-action package, a warm bridge open takes 4.89–5.24 s. Segmented verification takes 157–205 s with
  five workers, against 768 s sequentially.
- A frozen December 3 engine at `0dc8ed62` reproduced all 1,897 Run 9 actions and
  1,898 state IDs. Three fresh processes reopened the fully verified endpoint in
  6.99–7.24 s. [Replay proof and warm opens](../operative-rehearsal-resume.md#verifying-and-reopening-the-recording)

**Not met** (from the exit gates):
- 5× on every workload: A and B fall short (1.39× and 3.16×).
- Real time under the legacy law: not met on C, D and E.
- Input-to-visible p95 under 100 ms: not met. Press-to-visible is 165–210 ms; on a CUSA advance, received-to-visible
  is 39 / 82 ms (median / p95).
- No pre-change latency baseline exists.
- On one liquid-heavy frozen state the GPU p95 is 13.4 ms, against the 12 ms target.
- The full Run 9 proof exceeded the 15-minute cold target. Its verification jobs
  occupied the heavy-job lock for 51.6 minutes.
- Whole-cell cuts made before the removal-field declaration retain terraces. The legacy raster missed the source cortex by about
  1.9 mm at p95. The registered pial law uses the source triangles for intact contact. In episodes declaring
  cut-boundary transport, the engine tests locally retained sub-cells in their deformed positions and the renderer uses
  the same support to pose the smoothed wall. The registered two-size desktop trial carved 11.17 mm³. Its first settled
  cut took 7.30–7.78 seconds from activation. Liquid still uses raster cells, and the renderer draws deep grey matter,
  cerebellum and brainstem from cells. [Filmed cut and retraction](../rehearsal-performance/03-live-step-fixed-cost.md#filmed-cusa-contact-with-cut-boundary-transport)
- Patient-specific constitutive parameters, vessel anchoring and injury calibration remain unknown. The local hex model has
  been tested on a registered head and on generated controls.
- On the second head, CTRL_1686, the operator parked the flap, secured the dura at 100° of reflection and reached a superficial tumour sector. At action 476 the first treatment stage had removed 103 mm³ of generated tumour and 104 mm³ of additional non-target tissue on the whole-cell ledger. Slow ooze persisted and deeper wall findings remained unknown. The route comparisons and procedure receipts are in the
  [frozen access experiment](../../artifacts/access-planning-v1/RESULT.md).

**Owner decisions, November 30, 2026.**
- This goal is real-time simulator infrastructure, with no RL training.
- The wall-stop v1 experiment stands as a recorded degenerate result: all three learned policies stop immediately.
  No v2 was run ([record](../rl-readiness.md#wall-stop-skill-experiment-harness)).
- Open: whether the readiness thresholds or the operative approach should change. That is the owner's clinical
  decision.

Finished evidence is archived on the owner's drive under `qc/engine-speed-20261130/`
([ledger](../local-storage-ledger.md)).

## Operative realism gap ledger

**Paused on November 30, 2026 for engine speed.** A cold replay of the recorded 1,897-action operation took more than
four hours. The engine-speed prerequisite of the [resume guide](../operative-rehearsal-resume.md#0-prerequisite-engine-speed)
is only partly met (see the section above):
- the warm open is under 10 s on the 459-action package;
- the reference law is 5× faster or more on C, D and E, but not on A or B;
- run 9 exceeded the cold-time limit and stopped at signed action 500. Two resumptions sealed all 1,897 actions on the archived December 1 source. Three authenticated opens took 11.75, 11.79 and 11.99 s. [Verification record](../operative-rehearsal-resume.md#verifying-and-reopening-the-recording)

The operation has ended in honest closure refusals twice. Both runs stopped resection at about 23 percent for limited
exposure through the corticotomy, and the readiness law refused closure on observable criteria:
- run 10, legacy laws, action 2,346: 23.5 percent removed, revision-2 readiness;
- run 11, all new models, action 2,171: 23.0 percent removed, revision-3 readiness.

No gap below has been accepted or deferred by the owner, and the final films, latency gate and attending review
have not been run. The [resume guide](../operative-rehearsal-resume.md) gives the exact state, the gap ledger as of the
pause, the engine-speed evidence and where the files are. The dated ledgers below record earlier iterations and are
true only of the runs they name.

Work on branch `shaf/surgical-realism` targeted one complete, realistic rehearsal,
positioning to closure. The needs it serves (N1–N7) are listed in the
[surgeon rehearsal guide](../surgeon-rehearsal.md#what-the-surgeon-needs-the-night-before).
The integration case is EDEN2020 CTRL_1277, synthetic tumour 02 on an acquired
healthy host. The healthy T1 is acquired. The rehearsal changes the T1 signal
inside generated compartments and resamples the image on a 1 mm grid. The
skull, cortex, vessel candidates and tract memberships are estimates. The tumour
is generated and the dura and epidural
plane are assumed. No reviewed tumour-patient procedure declaration was found.
The 368-row integrated catalog reports no subject with matched tumour MRI, skull
CT and dedicated angiography. The newer restricted EDEN collection has tumour
imaging and 29 native TOFs, but its 30 native study manifests have no procedure
declaration. See the [admission contract](../supratentorial-procedure-policy.md).
The November 27 owner decision allows manual practice on prepared reconstructions
and removes the source-class blanket refusal for search. The procedure-specific
bindings and evidence checks still apply. [Iteration 06 results and outstanding gates](03-solid-tissue-and-vessel-wall-inspection.md#solid-tissue-and-vessel-wall-inspection)

**Recovered comparison, November 28, 2026.** The `run-z12` job continued after
the last progress message in Claude. The portable package under
`testcases/outputs/surgical-realism-20261127/run-z12/` has SHA-256
`8434939893ad69848f917b513e2d6a5ea5007c3803fdcc7bcab259310ca78723`.
Its recorded uncached replay reproduced 2,928 actions and its closed endpoint
`b1baa10ae5cd93c18465bba57555655a2887b80a93f2b92219d39d8557c9fbcb`.
A fresh bridge process returned that same endpoint in 20 min 59 s. The reopen
script shared the development verifier's disk cache. The case begins with
inspection of an already positioned head. It ends with both tools outside,
the cottonoid retrieved, dura and scalp closed, and the bone fixed.
A separate hidden 1440 × 900 desktop subsequently opened the same saved
episode from a verified empty cache. Launch to its first rendered overview
took 23 min 41 s. This includes desktop and rendering startup.

| Gap and surgeon need | Implementation and tests before continuation | Enabled and exercised in the recovered episode | Visual evidence and open issue |
| --- | --- | --- | --- |
| 1. Injury and guards (N4, N7) | Opt-in injury events and guarded controls have focused tests. | The host records 910 partial actions. No injury profile is declared. | Separate scenario captures exist. Injury and guarded refusal still need a matched demonstration on this host. |
| 2. Observations (N6, N7) | The engine supports a navigation pointer and a privileged evaluation channel. | No pointer profile. The treatment script read exact residual material labels. | Earlier scenario stills do not establish operator-visible uncertainty here. |
| 3. Operative shift (N6) | An opening-dependent shift scenario is implemented separately from local deformation. | No shift profile or recorded patient-position action. | There is no shift observation in this episode. Corresponding intraoperative scans for this synthetic tumour do not exist. |
| 4. Bleeding and haemostasis (N5) | Separate scenario tests cover perfused vessel segments, wound flow and tumour-bed ooze. | No bleeding profile, wound or generated blood. The 20 mm³ added to the field was irrigant. | Cottonoid and suction actions can be verified. The recorded episode lacks an active bleed. |
| 5. Functional risk and stopping (N2, N7) | Named tract estimates, stimulation observations and structure-specific harm accounting exist. | Mapping was UNKNOWN. Aspiration included 456 mm³ assigned to four tract estimates. A response-size budget skipped 125 planned strokes. | No observed functional stopping decision was recorded. Neurological outcome and vascular territory remain UNKNOWN. |
| 6. Complete workflow and removal (N1–N3) | Source-resolution scalp, skull and brain surfaces, cut faces, tool actions and closure exist. | Of 13,696 mm³ of tumour, 9,522 mm³ was aspirated and 4,174 mm³ remained. Non-target removal was 2,680 mm³ aspirated and 1,361 mm³ drilled. | The polished microscope stills show an earlier opening. The dural edge is continuous, the leaf sits upright, and the field is dry. Progressive bone rendering and picking need verification before lift. |
| 7. Instruments and bimanual work (N4, N5) | Selective CUSA and suction traction exist in opt-in profiles. | This scene uses CUSA V3. Low-power wall passes removed 229 mm³ target and 1 mm³ non-target. The assistant was parked through aspiration. | Pressure-dependent release and bimanual counter-traction remain unverified here. |
| 8. Interaction and native execution (all) | Verified reopen and compiled numerical kernels support the Python-authoritative operative scene. | Total tool travel was 25,289 mm. The recorded script spent 7,348 s inside bridge steps. | The historical 89.9/247.1 ms median/p95 is input-to-visible on a smaller control. The host's 647/1,732 ms is bridge-step timing on an earlier action set. |

On November 28, a fresh hidden 1440 × 900 desktop measured a median/p95 of
264.25/969.60 ms from 24 trusted guided-action clicks to the GPU fence of the
matching accepted frame on the intact host. Seventeen scalp-cut commands took
258.90/1,039.70 ms. The initial observation and tool preparation account for the
other seven commands. All 24 state IDs matched the recovered sequence. This is
a capture-free opening-prefix benchmark on an M2 Pro with 16 GiB, DPR 1.
Its receipt is under `testcases/outputs/surgical-realism-20261128-continuation/interaction/`.

The November 21 package has a separate 427-action audit and 28 of 523 mm³ target
removed. Its scalp-scout film shows the stepped incision through the last 12
seconds. Its contact-preflight film shows a retractor against a separate block
control. Neither film depicts the entire saved operation. The HDD timeline is
`qc/surgical-realism-20261127/`. Entry 02 contains stills at both sizes.
Its promised short film is absent.

**Tests on the November 28 integration source.** The new scene uses the same
entry and tumour. Its case hash is
`be9ac282dc8aeeb73d30a54f9baeb6c1535e98d9b71e29f16d34106ca8276a0d`.
The eight gaps above describe the recovered episode. On the new scene:

- **Injury and guards (N4, N7).** A separate matched control replayed the
  first eight opening actions and reused the first incision path with an
  inactive instrument. Guarded mode stopped at 10.8% with zero damage.
  Injury mode accepted the motion and charged 53 mm³ of laceration and
  5 mm³ of contusion, with zero target treatment credit. Each arm reproduced
  its own endpoint. These are model outputs on the same anatomy under the
  respective injury declarations. They are separate from the main operation.
- **Corridor and exposure (N1–N3).** The new anatomical mask includes 3,057
  intratumoural working-grid cells in the arcuate estimate. A registered
  probe over one such cell reports zero anatomical distance and UNKNOWN
  function. In the new opening the surgeon actually positions the head and
  raises the bone flap. A previous attempt halted because local deformation
  put reflected scalp back into the kerf. Correcting transformed-body ownership
  completed the same stroke in both numerical backends. The original placement
  and the absent-revision replay are covered by a regression control.

**Iteration 04 material-frame rehearsal and controls.** This CTRL_1277 source uses
case hash `5396f6c055c45a60a20e34e6f836eec6bbecb898d93d0a4a180e38f56e457161`.
The earlier exclusive-body scene above and the recovered closed episode are
separate recordings. The new branch reached its closed and counted endpoint at action 459. Its saved package hash is
`c4b9a191fb2f30a7e67b5ff3321c703629e6ed991d11e3a117a66c27fe83941a` and endpoint is
`abcddd630efdd6fac44d691d814e69bd595c8679c8b48b3eb00dc6cebf801310`.
A fresh desktop bridge replayed all 459 inputs from an empty verification cache
in 892.54 s. A separate process loaded the signed result in 4.84 s. Both
returned the same ordered history digest
`6ceec3ec151af3792a9f6fb896b1ab46395bd46ad3846930fceeab751ecfcde0`.
The times cover case loading and surgical inspection on the local SSD. A forced-reference numerical replay matched all 460 boundary states, accepted and partial actions, events and the full terminal snapshot against the recording made with compiled geometry.

The following evidence has been checked on November 28.

| Gap | Implemented and exercised | Inspection and outstanding evidence |
| --- | --- | --- |
| 1. Consequences | The inactive-tool control above gives different physical outcomes in guarded and injury mode. The treatment probes also expose harm from inactive travel. | An earlier Frazier approach to the tumour bed caused 40 mm³ of new modeled laceration on its first descent. A later route on that identical state approached a reachable surface without new injury. In the complete operation, suction countertraction at action 351 produced 1 mm³ of modeled cortical contusion, with no laceration or vessel injury. |
| 2. Observations | The operative HUD and the entry and margin policy use measured surface columns, the reported preoperative pointer position and registered tract estimates. The exact state stays available for replay and teaching audit. | In the opaque microscope, a genuinely exposed simulated rim preserves its surface geometry. Ordinary optics withhold its planning colour and the derivative MRI’s synthetic lesion brightness across the cortical field and cavity. Both remain inspectable in the registered source views. The true residual and local shift are unavailable to the operator. Commanded physical coordinates and reported image coordinates reveal the rigid discrepancy at a sampled point. The generated host is ineligible for the acquired-case RL benchmark because a required brainstem annotation is missing. |
| 3. Shift | At action 286 the same two visible columns had moved 1 mm over 7.15 s. The repeated survey, pointer and stimulation sampled the revised entry before the first aspiration. The observed difference was then 0 mm over 6.45 s. | This is a change in cortical height at two fixed columns. CSF loss and the patient's response remain UNKNOWN. The opening-driven scenario also shifts with zero fluid removal. |
| 4. Bleeding | Tumour-bed ooze and mixed-fluid optics are active. In a failed earlier treatment, four bipolar attempts delivered no tissue effect. The last 20 s observation rose from 6.85 to 9.86 mm³ within the inspection patch. The branch stopped before closure. | The modeled tissue bled despite the treatment labels. Discrete source perfusion, patient-specific flow and the amount of blood in any mixed-fluid collection remain unmeasured. At action 372 the surgeon placed one retained topical haemostat at an observed site. It controlled 5 of 17 ooze sites. The exposed patch still gained 0.850 and 0.830 mm³ in successive 20 s observations. At closure cumulative modeled loss was 10.03 mm³ and the remaining rate was 0.0551 mm³/s. Bleeding under the pad was UNKNOWN to the operator. A separate matched scissors control at action 286 divided an exposed but unclassified angiographic component. Three of 24 sampled columns became obscured on the active arm. The inactive arm remained clear. Modeled active loss was 353.89 mm³ under the assumed arterial law and 40.36 mm³ under its venous alternative. Almost all observed fluid concentrated in one model column. |
| 5. Function and stopping | The new entry decision records redirection after movement and continuation after repeat navigation and stimulation. The predicted rim depth changed from 6.5 to 5.5 mm. | A registered proximity is an anatomical estimate. Stimulation supplies no patient language or motor response on this host. The recorded stop at action 380 cites the sampled inner wall, uncompensated navigation, absent functional evidence and observed fluid gain. Neurological outcome is UNKNOWN. |
| 6. Full workflow | The new branch starts with actual head positioning. Two-size matched films of the recovered anatomy show accepted scalp edges, the progressive burr hole and the kerf before lifting the flap. | The older full film has an upright dural leaf and a poorly visible cavity wall. The new branch sampled 8 mm³ of rim and 71 mm³ of non-target brain, left 13,688 mm³ of generated tumour, and reclosed dura, bone and scalp. An independent review of both complete 118 s edits found a small angular cavity, poor visual depth cues and a stiff reflected dural leaf. The uncached reference replay matched all 460 states. |
| 7. Instruments | Material-frame selective CUSA, suction hold and zero-vacuum release have matched source controls. A dedicated withdrawal avoided collateral damage caused by passive motion through tissue. The new operator contact test reports simulated bilateral bipolar engagement at zero power. | A one-cell suction hold changes a local displacement in the control. It supplies no measured tactile feedback or validated patient tissue response. The older placement failed contact at each of its four candidate sites. In the new branch, the left hand held two cells during the right CUSA pass, peak modeled reaction 0.943 mN. Zero vacuum released both. The low-power pass earned no additional tumour removal. A boundary-by-boundary check placed the stationary left and working right tips 7.22 mm apart in their recorded positions. The suction spring on this branch counts local displacement only. Its recorded load omits the last increment of global settling during action 356. Applying that increment to the recorded configuration gives 31.72 mN against a 16.75 mN vacuum limit. Release in a re-solved configuration requires a separate control. |
| 8. Interaction | With 18 trusted manual initiations per arm on the same recorded host, median/p95 input-to-visible was 199.7/238.5 ms before and 199.7/238.8 ms after the incision rendering change. On the new source the paired 25-input sequence measured 340.4/941.6 and 339.2/929.8 ms. | Held-proposal p95 rose from 216.4 to 310.1 ms. The 17 new-source scalp inputs rose from 327.5/1,249.0 to 329.3/1,341.9 ms. These intermediate regressions remain in the comparison. The delivered transport brought held-proposal p95 to 210.2 ms. The new-source 25-input and 17-scalpel median/p95 were 319.0/871.7 and 309.7/1,222.7 ms. A separate recovered-host 24-input p95 was 760.0 ms against frozen controls of 969.6 and 750.5 ms. The authoritative solver uses Python with C++ geometry on supported paths. [Rehearsal performance](../rehearsal-performance.md) |

The drive timeline `qc/surgical-realism-20261127/` preserves the recovered
2,928-action episode under `2026-11-28-03-recovered-episode/`. The complete
459-action episode, paired 36-excerpt films, source MRI key, three recorded
decisions with readable evidence, clinician packet and independent AI proxy
review are under `2026-11-28-04-corridor-rehearsal/`. All 331 payload files
were read back and hashed after copying. The manifest SHA-256 is
`76262a69ddacbbedac6590e7de977cc586f1df25f2dd25daf9662d865644e0ad`.
The proxy scored opening 3, resection 3, haemostasis 2, tissue behaviour 2
and instruments 3 out of 5. The two visible shafts give little evidence of
the assistant's tissue purchase, and the exposed rim alone gives little
evidence about bleeding under the dressing. The compact preoperative scan
has overlapping provenance and scale labels.

**Shift-aware suction on the same operation.** Iteration 05 shares every
action and state through 349 with iteration 04. The new left-hand grip at 350
continues to load its spring when the tissue settles during the right-hand
CUSA stroke. The operator can see the simulated grip and its release reason
in the observed readout. Force, hidden cell identities and the exact
remaining target belong to the simulator debrief. The head and gravity
setting, generated lesion, healthy anatomy and public mapping evidence stay
the same across the comparison. Only the structural T1 is an observed image
reference inside this portable package. Its MRA-derived vessel references
are estimates. The synthetic case has no tumour-patient procedure declaration
or training admission.

Under the same movement, the revised 20% vacuum grip reached 5.265 mN
against its assumed 16.754 mN limit and remained engaged. The operator
deactivated the suction at 357 and withdrew both tools. In a separately saved
control, changing only aspiration to 5% lowered the limit to 4.188 mN. The
grip released during action 356 and the engine assigned a two-cell cortical
avulsion. The scripted operator received the completed action about 9.85
simulated seconds later. The observed release and model injury describe the
assumed suction law. A patient's tissue-failure load is unknown.

The operator inspected the covered centre, then twice measured the exposed
edge before stopping resection at action 379. The two 20 s intervals gained
0.850 and 0.831 mm³. The 458-action branch then completed closure. Twelve of seventeen
tumour-bed ooze sites still emitted at closure, with 9.957 mm³ cumulative
model blood loss and a final rate of 0.0551 mm³/s. Haemostasis beneath the
dressing remained unknown. The episode sampled 8 mm³ of generated rim and
removed 71 mm³ of access brain. Neither the unchanged 13,688 mm³ residual
nor the hidden flow rate was available to the operator. The saved case
SHA-256 is `438617888d964db360f161a385340955031f4b86768e22e1d45544dbb7dd74b0`.

The forced-reference replay reproduced all 459 boundary states, the ordered
actions and the complete closure snapshot. The two 118 s native recordings
show 47 excerpts from positioning through closure at 1440 × 900 and 1050 × 720.
The oblique view of action 356 shows both shafts and the sampled cortical lip.
The 20% and 5% fields appear nearly identical. The visible grip readout reports
the different outcomes. The two contused cells in the lower-vacuum trial can
be identified in the simulator debrief. On the compact view the grip readout
obscures the end of the previous surface observation at actions 350, 351, 356
and 357. The separately captured stop panel at 379 shows the covered centre,
recurrent edge fluid and uncertainty under the dressing.

Iteration 05 is on the research drive under
`qc/surgical-realism-20261127/2026-11-28-05-shift-aware-rehearsal/`.
All 360 payload files passed readback. The independent AI proxy scored
opening 3, resection 2, haemostasis 2, tissue behaviour 2 and instruments 3
out of five. It could follow the bone lift and the decision to stop, but
could not identify the inner-wall tissue, verify suction purchase or judge
refill directly from the field. No clinician score is available. The
pooled guided median and p95 improved against the contemporaneous control,
while the scalp-only p95 rose 9.5 ms. The latency and face-validity gates
remain open. [Timing protocol and results](../rehearsal-performance.md)
