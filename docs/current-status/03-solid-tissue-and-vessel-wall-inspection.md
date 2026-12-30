# Current status · Solid tissue and vessel wall inspection

Part of [Current status](../current-status.md).

### Solid tissue and vessel wall inspection

Iteration 06 uses the same
healthy host and generated tumour. Its material section samples accepted
occupancy in RAS millimetres. A through-hole exposes the material behind it.
In the hidden desktop at both review sizes, the pilot centre picked cortical
bone at action 106 and became an open sample at 119. The engine had removed
58 mm³ of bone by that point. The preoperative MRI still shows the source
anatomy. The corrected 1050 × 720 layout keeps the inset above the hole.
On the accepted deep section at actions 267 and 325, 171 sample points
changed from solid to open while 26 neighbouring points remained solid.
The operation removed 60 mm³ of cortex, 11 mm³ of white matter and 8 mm³
of generated tumour rim. Returning the flap did not refill the burr hole.

The registered angiographic fit contains 536 paths. The first derivative
assigned a model bore and an assumed wall to 260 paths. A shaft brushing
the distal end of path 521 at action 123 recorded a contusion in a source
cell more than 4.6 mm away. The fitted end had no local wall owner. That
459-action run is retained as a regression control. The corrected derivative
declares `localWallSupportRevision: 1` and has case hash
`f2a8b3b38efc8d1e154fe3797942e188c5d9a7cfe78c5b592787117332668ccd`.
The anatomy, physical frame and selected pressure experiment are identical.
The corrected operation finished at action 459, with 447 fully accepted
and 12 partial actions. Its package SHA-256 is
`8f0d2d05f9f89e163f9b9e3edc4e8f5a21d4258075e9e34c14bdccc0d2b13d4f`.
Its terminal state is `b7c7eb9707fde1174e913fc1e871800879d25b27e1a5ea837ceaec5a01cf6ca2`.
No fitted vessel was wounded in that operation. Local source evidence
supports a modeled bore on portions of 258 paths. Only path 494 has assigned
pressures, over an interval of 2.932 mm. In a separate control, opening its
sidewall delivered 0.585 mm³ into the visible field while downstream flow
continued. A differently aimed cut divided the same vessel and stopped axial
flow. Both cut ends faced occupied tissue, so their combined 65.375 mm³
remained in outlet reservoirs. The inactive sidewall control injured a
neighbouring coarse vessel cell and cannot establish an injury-free field.
Patient blood flow, wall thickness and downstream territory remain unknown.
The forced-reference replay matched the signed actions, all 460 boundary
states and the full terminal snapshot. A fresh C++ desktop bridge reproduced
the ordered history `1b8ff2bfbedd18d85d6b76d03c25cf48a97352a34826a27b5424fc5c326ec087`
from an empty cache in 993.84 s. A second process reopened the same case in
5.51 s with two authenticated cache hits. The two 118 s films show 48
matching excerpts. Both reviewers inspected the entire sequence. In the
ordinary microscope the source-bound vessel has a continuous exterior
across the coverage transition at actions 304 and 332. A detached distal
source estimate remains unresolved. In the separate inspection plane,
eight wall picks surround an open centre. The drilled skull and excavated
brain likewise retain a pickable floor or neighbouring material. The
microscope at the sampled inner wall still gives little indication of which
tissue is present, whether the suction tip has purchase, or how much fluid
is returning at the dressing edge.
[Vessel geometry and pressure experiment](../vascular-graph.md#hollow-vessels-in-the-ctrl_1277-research-rehearsal)

Two contact checks qualify those images. During flap transport at actions
182–185 the visible holder remains at least 1.08 mm from the transported
bone surface. At action 182 the separation projects to 13.6 pixels in the
wide film and 10.9 in the compact film. The broader collision envelope
admits the recorded grasp. At actions 304 and 327 the same unobscured axial
sightline through the planned corridor reaches solid material 9 mm deeper
after excavation. That comparison includes any tissue motion. The separate
pale disc in the ordinary 327 image is retained generated rim. At 332
the folded dura occludes the disc from the new camera angle.
Flap and jaw measurements (local file `testcases/outputs/surgical-realism-20261128-continuation/material-followup/bone-holder/renderer-geometry.json`) · Native depth readback (local file `testcases/outputs/surgical-realism-20261128-continuation/cavity-disc-audit/readback.json`)

| Gap | Evidence on the corrected rehearsal | Remaining limit |
| --- | --- | --- |
| 1. Injury and guards | A shaft contact at 123 no longer assigns an injury several millimetres from the tool. Suction countertraction at 351 produced a 1 mm³ cortical contusion. The earlier matched guarded/injury control above used the same host anatomy. | Tissue failure loads and clinical injury severity are unknown. |
| 2. Observations | The operator surveyed the covered centre and the exposed edge independently. The stop record carries the measured edge fluid gain and identifies the covered field as unknown. The registered MRI and intraoperative material section remain individually labelled. | The surface observation cannot identify the blood fraction in mixed fluid or see through the dressing. |
| 3. Brain shift | The complete operation uses opening-dependent shift. The pointer at 332 reported preoperative coordinates. Ray tests on the operated cavity recover shifted source tissue at both window sizes. | The host has no corresponding intraoperative scan for this generated tumour. |
| 4. Bleeding and haemostasis | The ordinary operation ended with 10.032 mm³ cumulative modeled blood loss and 12 active bed-ooze sites. The separate sidewall opening and complete cut above exercise different vascular outlets under assumed pressure. | Twelve sites still emitted a combined 0.0551 mm³/s at closure. The visible measurements establish neither haemostasis under the dressing nor individual vessel pressures. |
| 5. Functional risk and stopping | Cortical and subcortical stimulation returned anatomy-only evidence. At 380 the operator stopped at the sampled inner wall after two 20 s observations of recurrent fluid. The exact residual was available in the debrief. | Local function, the true tumour boundary and the patient's neurological outcome remain unknown. |
| 6. Opening, removal and closure | The signed history records positioning, incision, 1,361 mm³ drilled bone, transport and return of the flap, dural opening, corticotomy, aspiration, margin sampling and layered closure. The final count includes one dressing, four sutures and two anchors. | Bone and tissue occupy a 1 mm material grid. Interfaces in the magnified section are visibly stepped. The tumour and dura are synthetic. |
| 7. Instruments and bimanual work | CUSA fragmented and aspirated 79 mm³. The left suction's spherical query created a modeled hold during the low-power pass. The assumed spring load reached 5.265 mN before release. The hands travelled 9,940.7 mm in aggregate across the operation. | At hold creation (#350), the closest corners of the two held cortical cells were 0.648 and 1.049 mm beyond the displayed suction mouth after continuous displacement. No adjacent retained cell intersected the bore or rim, either in continuously displaced geometry or on the accepted raster. The spherical query therefore recorded a hold across a gap. The spring force lacks patient-specific calibration. |
| 8. Interaction and replay | The compiled annulus kernel and reference implementation agree on the three vascular control branches. In two hidden apps, seven actual guided clicks per arm reproduced the signed action and state and reached the matching microscope frame. Unedited guide actions preserve signed numeric types. | The geometry kernel uses C++, the procedure loop uses Python and the hydraulic solver uses SciPy. Cold verification of this 459-action package takes 16 min 34 s. |

The fresh independent AI proxy scored opening **3/5**, resection **2/5**,
haemostasis **2/5**, tissue behaviour **3/5** and instruments **3/5**.
Tissue behaviour rose one point from iteration 05. The opening transferred
a solid bone flap and exposed cortex. The clinical limitations were most
apparent at the angular cavity wall, during suction contact, and during
refill under partial occlusion. All five domains remain below the owner’s
4/5 threshold. Patient-specific wall strength, intraoperative shift, functional
margin and haemostasis beneath the dressing remain unmeasured. The five-page
surgeon packet includes ten questions to assess those limits on the two films.
[Rehearsal evidence](../local-storage-ledger.md)

The 96 matched opening clicks per build improved from 244.7/909.6 ms to
229.9/852.4 ms median/p95. The scalp-only p95 increased 11.4 ms. The
separate 25-click canonical control rose from 959.7 to 1,019.6 ms at p95.
On the separate exposed-vessel comparison, the same seven requests on the
05 and 06 material models took 1.061/8.994 s and 1.440/9.727 s median/p95.
The physical outcome changed on one scissors application. Both the focal cost
and the opening-tail increases remain open. A follow-up optimization of the
06 wall-owner calculation reduced the exposed-vessel median/p95 from
1.301/8.724 s to 1.144/8.074 s on a clean matched comparison and reproduced
the same 293-action snapshot. The owner retained both the
4/5 minimum in each realism domain and the input-to-visible no-regression gate.
[Opening and exposed-vessel measurements](../rehearsal-performance/01-manual-rehearsal-on-apple-m2-pro.md#opening-response-on-the-source-supported-lumen-release)

The subsequently qualified capsule and JSON changes brought the recovered
opening to 170.1 / 739.5 ms median / p95, versus 233.9 / 819.6 ms in the
matched baseline. The scalp subset reached 169.3 / 1,011.1 ms versus
220.5 / 1,069.9 ms. Both cleared their historical tail thresholds. The
25-input canonical control still exceeded its best historical p95 by
29.7 ms overall and 7.2 ms for scalp applications. At the same accepted
excavation, a separate renderer correction turned the wall's lighting
normals toward the cavity. The margin remained difficult to identify in
the ordinary microscope at both sizes.
[Matched opening measurements](../rehearsal-performance/01-manual-rehearsal-on-apple-m2-pro.md#opening-response-on-the-source-supported-lumen-release) · Cavity images (local file `testcases/outputs/surgical-realism-20261128-continuation/material-followup/cavity-lighting-ab/native-optical-review/native-cavity-crop-pairs.png`)

The next run uses the same acquired CTRL_1277 anatomy, estimated skull and
generated lesion. Its intact case hash is
`4607feffcbc45eb6ac2d97b6cc3aff701e1fa7e81ee9973f23ccd42d23251d44`.
The 83 source surface arrays and the volume archive match iteration 06.
The release enables opposed bone-holder contact, finite suction-mouth contact
and source tracking for deposited liquid. The ordinary operator reflected the
scalp at action 106, completed the kerf at 176, and closed both holder cups
around opposite faces of retained bone at 181. It transported the level flap
and withdrew from the parked bone at 187. The edge route was planned from the
simulated bone geometry and checked against the complete assembly during
execution. The first 07 run paused at action 374 with an unresolved field; its
continuation is described below.

**Iteration 07 continuation, November 29.** The paused 374-action branch
replays to its saved identity on the current tree, as does the 459-action
iteration 06 package (all boundaries and terminal snapshots identical). The
continuation is driven by `scripts/host_staged_operation.py` through the
desktop bridge. At the pause the Frazier could not reach the visible pool in
the 3 mm corticotomy, so the operator recorded a redirect (its note at action
376 quotes "about 1.2 mm³" per 20 s from an earlier driver's canned text, not
from this run's windows; the driver now quotes only recorded windows),
re-registered (the visible cortex lay 5.0 mm below its preoperative position
over 248 columns; the plan applies 4 mm, four 1 mm cells, at depth), opened
the corridor with the running aspirator, then cleared the field and
coagulated recurring columns wet. Resection continued in stages through the
existing corticotomy: two pivot-fan stages for the core, then target-driven
extent stages through a corticotomy widened to an 8 mm cone after the first
of them. The scripted operator plans from the case's exact segmentation with
no segmentation error; only registration error and intra-operative shift are
modelled, so its residual estimate is close to the hidden truth. After three extent stages (3 to 5) a probe reading inside the 3 mm band closed a third wall sector and the operator stopped for functional risk at action 1,577. Removal events record 3,108 of 13,696 mm³ of generated tumour (core 1,223 of 2,542, rim 1,885 of 11,154), 3,023 of the 9,329 mm³ planned extent (6,306 mm³ left), 497 mm³ of cortex and white matter and no tract-estimate cell outside the lesion beyond the 23 skull-kerf cells. The cavity is one component with 46 one-cell septa left inside the extent.

Engine additions are opt-in by action field; episodes without them, and
revision 2 dressings, keep their committed law and identities. They are a
conforming haemostatic lining (field dressing revision 3) and a pressed
cottonoid patty (revision 5) that spread only through vacated cells from the
delivery face (at most 30 mm along that open path) with an assumed-research
ooze response, the superseded patty walk (revision 4, kept so the recorded
stage patties replay), an opt-in wider axial look (`fieldRadiusMm`, up to
20 mm) that records its column footprint, and the `assessClosure` readiness
record. The record gates closure on observable criteria only: a recorded stop
decision and the operator's residual estimate; a footprint containing every
current cavity column; at every end of two matched 20 s windows at least 0.9
of the footprint and of the cavity seen (hardware and pooled liquid count
against it); per-column signed return with gross gain under 1 mm³ per window
(an implied 0.05 mm³/s) and under 0.1 mm³ lost out of view; retained
haemostats with the bed beneath UNKNOWN; removable items counted out. It is
bound to a digest of the removed cells and wound identifiers and valid for
120 s; in guarded mode every closure transition taken while the dura is open
is refused without a current passing record. The engine ledger (wounds,
reservoirs, active ooze) is recorded beside it but never gates closure or
reaches the operator; closure over it is recorded as unseen bleeding, a
postoperative haematoma risk. In run 9 (resumed from that stop; the cold replay reached the recorded identity) the tail lined 1,611 mm³ of wall, pressed and retrieved a patty for 6 min and swept 44 tunnels. Six guarded records then failed on observable criteria while visible return was zero: three cavity columns of tumour rim removed at action 1,043 lie under the retained dural margin, outside any axial footprint, and 88 cavity columns stayed under static liquid one re-angled suction pass could not clear (0.80 of the cavity seen). Closure was refused by the engine; the episode ends at action 1,897 without closure.

**Second engine batch, November 30 (run 10).** Readiness revision 2 judges the cavity wall instead of axial columns:
windows along declared microscope directions within 30° of the entry normal, sightlines through vacated cells only,
liquid clear by the operator observation's occlusion law applied to the field-wide tint (an upper bound under the
fluid ledger's one uniform mixture), up to four direction pairs bound to one state digest, wall no admissible
direction sees capped at 2 percent, and a pair failing when the visible level or blood content rises. Revision 1 and
the recorded runs replay to identical ids. Resumed in process from action 1,513, a closed sector now stops only its
own sector; after one extent stage and two corticotomy extensions to the edge of the opened dura the operator stopped
for limited exposure at action 1,741 with 3,218 mm³ (23.5 percent) of tumour removed. After haemostasis, three guarded
records refused closure at actions 2,144–2,346: 0.27 of the wall seen, 20.5 percent of it unseeable from any
admissible direction, and the visible blood content rising 0.65 mm³ per window. Closure was not attempted. The
operator still plans from exact segmentation. Details: [resume guide](../operative-rehearsal-resume.md#where-the-operation-stands).

On this intact case both backends found solid interior contact in the skull,
cortex, white matter and generated tumour rim and core. At the middle of the
short pressure-assigned interval on path 494, eight radial samples passed
from a clear bore into vessel wall. Its model flow was 0.3998 mm³/s under
the assigned pressures. No other path has assigned flow. Reinspection of
iteration 06 identified 1.680 mm³ of exposed liquid return in two separate
20 s windows, 22 s apart. Each window fell below the earlier operator's
single-window threshold. Four of the same columns refilled. The revised
operator must account for that recurrence before closing. A dressing can
hide the bed beneath it, so even a stable exposed edge leaves central
haemostasis unknown.
Intact-material readback (local file `testcases/outputs/surgical-realism-20261128-continuation/material-followup/intact-material-cpp.json`) · Exposed-field readback (local file `testcases/outputs/surgical-realism-20261128-continuation/material-followup/exposed-return-f3-audit.json`)
