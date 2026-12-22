# Surgical physics V2 · Tube-wall indentation (tubeContactRevision: 1, Hex8 revision 4)

Part of [Surgical physics V2](../surgical-physics-v2.md).

#### Tube-wall indentation (`tubeContactRevision: 1`, Hex8 revision 4)

An opt-in key of the revision-4 declaration (`tissueMechanics.tubeContactRevision: 1`). Without it
nothing changes: no state field, no witness, no admission. The top-level
`cusaPassiveContactRevision: 1` (the injury-footprint split of the inactive guard) is a different,
engine-configured declaration; the tube law is a mechanics law of the patch, so it is declared and
recorded where the patch is (`state.tissueMechanicsV3.tubeContact`, with the law text and the count
of limit stops).

**What it does.** The capsules of `surgical_cusa_flat_tip.contact_parts` (shaft and inactive working
capsules of the CUSA and the Frazier; an active tool's face keeps its fragmentation law, so material
within 0.5 mm behind an active face is excluded) are tested against the retained sub-samples of the
patch, at their cut-transported positions (piece-aware; the registered pia clips the initial masks
under a material boundary). Points inside a capsule are witnesses; those facing the deepest one form
one contact row that joins the existing compliant passive contact of `surgical_passive_contact.py`
(Hertz in series with the finite-element compliance). The patch deforms, the drawn cavity moves with
it through the cut transport, and when the tube leaves the wall recovers with its Prony history.

**Limit.** Indentation may reach the contacting radius less one sub-sample: as in the dissector law,
the tool axis may not reach retained material. (Every point inside retained material has a sub-sample
centre within 0.87 sub-sample, so an axis inside material always exceeds this limit; half a
sub-sample did not guarantee that.) Beyond it the moving hand stops at the last admitted
pose (`TUBE_CONTACT_LIMIT`, event `tube_contact_limit` with depth, limit, near-field force and
cells). The passive law has no force or strain limit, so none is declared: both stay UNKNOWN. A tenth
of a sub-sample is a numerical resting tolerance, not a physical threshold, by which the solved wall
may exceed the limit at a resting tube; each tick reports
`postSolveDepthMm`, `restingToleranceInUse` and `beyondRestingTolerance`. Beyond the tolerance, and
for tissue outside the patch, the existing kinematic guards apply unchanged.

**Reported.** `lastTick.passiveContact[hand]`: status (`tube-supported`, `tube-clear`,
`tube-receiver-unsupported`), the equilibrium reaction (`forceN`, `forceOnInstrumentRasN`), demand,
witness counts and the post-solve depth. The admission returns the Hertz near-field force at the
current wall and the last solved reaction.

**Admission seam.** `surgical_passive_contact.admit_tube_pose(engine, hand, position, quaternion,
previous=...)` returns the admitted pose, depth, limit, force and events, or None when the law does
not apply. The stepping clock's narrow substep calls it before each substep of the moving hand;
`tube_compliant_cells` exempts the indented cells from the moving hand's collision refusals and from
the post-deformation shaft recheck.

**Provenance.** An engineering law: no measurement of a tube side indenting cortex calibrates it. The
side of a cylinder is approximated by a Hertz sphere of the capsule radius; depth is resolved at the
removal field's sub-samples (0.25 mm on a 1 mm grid).

**Corridors.** In a corridor barely wider than the tube both walls touch. Witnesses facing the deepest
one form the first row; witnesses facing the reverse direction (within the same 60-degree cone) form a
second row of the same law, solved after the first as two tools' rows are. Both walls give way, and the
force on the instrument is the sum of the two reactions (`forceOnInstrumentRasN`; the second wall's
row is `opposingWall`). Witnesses in neither cone (a wall beside the tube) are counted
(`opposedWitnesses`) and not loaded. The limit is taken over every witness on either side, so neither
wall can reach the axis.

**The operative flat CUSA tip.** Under removal field revision 2 the law reads the tip law's exact tube
(outer radius, exact length) instead of the cover capsules of `contact_parts`, whose ring radius
(0.14 mm for the open tube) is not the tube's. Material standing in the open bore of tip revision 3
entered through the aperture and is the aperture law's, not wall contact; material that is in the bore
at a proposed pose but was neither in it nor ahead of the face at the start of the motion has crossed
the metal wall, and its depth is the solid tube's, so the limit sees it.

**The powered tip's stop.** The tip law stops the whole exact tube where its metal meets retained
material. Under the declaration only the first 0.5 mm behind the face (the face law's region) stops
it; the side behind indents compliant tissue (`tube_limited_pose`), provided every retained cell the
metal then overlaps is a patch cell and the depth is within the limit (with the resting tolerance).
Otherwise the full stop of the tip law applies.

##### Revision 2: switched-off blunt instruments stop at contact (`tubeContactRevision: 2`, December 13)

**Why.** Under revision 1 a switched-off open CUSA tube cores into cortex (material that enters the bore from ahead
is the aperture law's, and the annulus alone never reaches the limit), and no other instrument is covered. In the
scene's injury mode (`surgicalInjuryV1` 'injury') an inactive retractor, bipolar, Frazier or CUSA pushed into cortex
therefore kept moving, and each cell it travelled 1.5 mm through was booked torn and removed: on the PTNT_9458
start a switched-off bipolar pushed 8 mm left 38 lacerated cells, a CUSA 44 (4 with revision 1).

**Law.** Revision 2 keeps revision 1 and adds, for every inserted instrument that is **not switched on** and has no
law of its own on tissue (every effect except remove, incise, transect, kerf, sheet_cut, dissect and elevate; the
CUSA and Frazier included; `surgical_passive_contact.blunt_inactive`):

- its working capsules (not its shaft) indent the patch through the same witnesses, limit (contacting radius less one
  sub-sample; 0.29 mm for the retractor blade, 0 for the 0.25 mm bipolar tips, which therefore stop at first touch),
  bisection stop (`TUBE_CONTACT_LIMIT`, event `tube_contact_limit`) and compliant cells; carried cells within the
  swept reach of a substep are compliant;
- a switched-off flat CUSA tip presses with its whole face: material ahead of the face or within the limit behind it at
  the start of the motion is pressed axially, the open bore included; material deeper in the bore then stays the
  aperture law's;
- tissue the patch does not carry (outside the box, a membrane cell) that the tip **newly** meets is refused
  as in guarded mode (`RETAINED_TISSUE_COLLISION`, or `UNSUPPORTED_MATERIAL` on a hold or grasp stroke), never
  traversed. What it already rests against (moved onto it by brain shift, a released hold), what the exposure law lets
  it touch, and anything met while it retracts along its own axis never block it;
- from a pose beyond the limit (a released hold) a pure translation that does not move into the pressed tissue is
  admitted (`relieving`), so the hand can always back out;
- in injury mode each witness cell of a supported row takes `dt` x the solved reaction (both walls) as contusion dose,
  the dose path of a blunt contact without its travel: nothing is lacerated or removed by the contact;
- in injury mode a **vessel estimate** (material vessel) that the instrument newly meets, with its working part or its
  shaft, on the way in or out, is compliant contact (amended the same evening; `surgical_injury.admit`, law text
  `vesselEstimates`): it is neither refused nor torn and stays in place for the vessel model, and each such cell takes
  `dt` x the blunt contact force (`forceN`) as contusion dose, without travel. The tissue of the patch below it is
  indented as above. A contact that also meets other tissue the patch does not carry is refused whole, and guarded
  mode refuses vessel contact as before. Why: on the PTNT_9458 field TOF vein estimates lie 1.5-5.5 mm above the
  registered pia across the exposed band and are not drawn, so a refusal there is an invisible wall 3-5 mm above the
  cortex; a blunt instrument pressing a surface vein compresses it, it does not stop on it or tear it.

Switched-on instruments, sharp ones and the dissector keep their laws; an active CUSA is as under revision 1. The
shaft keeps the shaft guards. The state records `tubeContact.schema resectionlab.tube-contact.v2` with the added law
text; states without the key, and revision 1, are unchanged (`tests/test_surgical_tube_contact.py`; 149 tests of the
tube, Frazier, persistence, passive contact, injury, inactive CUSA, Hex8 and stepping-revision-3 suites pass
unchanged).

**On the real start** (`tests/test_surgical_episode_tool_matrix.py`, the start of December 13): pushed 8 mm at
5 mm/s, a switched-off CUSA stops 0.96 mm below the registered pia at 3.2 mN, a bipolar 0.11 mm above it, a retractor
and a Frazier at contact on a registered site with no vein estimate above it; none removes or lacerates a cell. Held at
the limit for 4 s the CUSA's witness cells take dose equal to the sum of dt x the solved reaction (about 3.2 mN). An
active CUSA cut from the stand-off removes the same 380 sub-samples with and without the key. At the registered work
site itself the TOF vein estimate lies 1.5-5.5 mm above the pia: a 6 mm retractor blade or the Frazier dome is refused
there (the earlier law tore through it, booking vessel injury), the bipolar and the 2 mm CUSA pass between its voxels.

**Cost** (unpaced EpisodeLoop ticks on this Mac, load average 2-3.4; ms p50/p95; the start of December 13 against the
start of December 12, same script): idle 4.7/5.1 against 4.4/4.9; a switched-off CUSA pushed onto the cortex
14.3/139 (stopped at the limit) against 15.5/27.3 (traversing); resting on it 63.5/72.5 against 14.6/17.0 (the
witnesses and the contact solve every tick); CUSA dwell in a 2 mm cavity 48.8/51.8 against 24.1/26.0, in a 6 mm cavity
62.7/65.7 against 29.5/32.3.

**Cost after the exact paths (December 13, late).** Unchanged law; every replaced path stays selectable through
`RESECTIONLAB_REFERENCE_PATHS`:

- `tube-cells-batch`: the tube's candidate cells are one array pass over each capsule's cover restricted to the
  patch's cells (a cover no patch centre comes within its radius plus half a cell diagonal of, such as a long shaft,
  is not asked), not Python sets of every covered voxel;
- `tube-witness-reject`: cells, then sub-samples, whose position moved by their element's mean corner displacement is
  farther from every capsule than its radius plus that element's corner spread (plus half a cell diagonal for a cell)
  cannot be witnesses and are dropped before the transport;
- `tube-witness-geometry-key`: witnesses are keyed on the tube geometry, position, axis and start cylinder they read,
  so poses that differ only by quaternion noise share them; a start through the pose's own cylinder reads as no start
  (the CUSA bore and closed-face laws give the same; the Frazier keeps its start);
- `tube-witness-transport`: equal offsets in another array (a step's state clone) keep their transport, a transport
  of the same patch build with equal corners keeps the answers, and the memo drops its least recently used answer;
- `tube-compliant-memo`: the compliant cells are computed once per transport, pose, slot pose, tool and material, and
  a cover query equal to one already asked (a travel below the margin's resolution, a start geometry equal to the
  pose's) is not asked again;
- `shaft-held-lazy`: the post-deformation shaft recheck asks a hand's held and compliant cells only at its first
  shaft contact (the stationary-instrument check likewise only when a shaft touches something).

Unpaced ticks on the start of December 13 (ms p50/p95, load average 1.2-1.7), the replaced paths against the new
ones, and the start of December 12 under the same script for reference:

| State | Replaced paths | New paths | Start of December 12 |
| --- | --- | --- | --- |
| Idle, CUSA inserted switched off at its stand-off | 21.0 / 21.3 | 9.1 / 9.2 | 8.1 / 8.4 |
| Switched-off CUSA resting on the cortex | 58.3 / 63.8 | 32.5 / 34.9 | 14.6 / 17.2 (no contact law) |
| Active CUSA dwell, 2 mm cavity | 47.7 / 50.6 | 33.5 / 35.4 | 23.8 / 25.3 |
| Active CUSA dwell, 6 mm cavity | 61.5 / 64.5 | 39.7 / 42.5 | 29.2 / 31.7 |

The 34 state ids of these runs (idle, push and rest, both dwells) are equal between the replaced and the new paths,
the start's 12 recorded ids replay equal from source, and the tube, passive-contact, Frazier, world-clock and
Sandbox episode suites (tool matrix, persistence, pause and reset) pass unchanged. What remains is law work, not
repetition: an active CUSA is under revision 1's side-wall law, so each dwell tick computes its witnesses again
where the goal's and the slot's quaternions differ by noise (about 1e-17; the geometry then differs in its last
bits), its compliant cells, and the powered tip's limited pose (one more flat-tip contact gather); resting in contact
is the patch's two contact solves (8.5 ms), the projection (4.2 ms) and the occupancy of the moving patch (5.2 ms).

**On the start prepared again under the amended law** (`sha256:9c996431…`, below): a switched-off retractor brought
to the registered site A passes the vein estimate above it (1.49 N·s of contusion dose on its cells, nothing torn) and
stops at the contact limit 0.13 mm above the site; its hold stroke forms the hold there (`coupled_hold_created`), and
likewise at H and at two points of the six-site walk (0 lacerated, 0 removed at all four). Two walk points lie outside
the opening (refused on non-vessel tissue 8 mm up) and one is refused 1.1 mm above the pia on tissue that is not a
vessel. A switched-off bipolar brought 0.5 mm into the vein estimate seats there (4.2 N·s of dose, 0 cells torn or
removed), closes and is energised for 1 s: 2.39 J of thermal dose on the vessel cells, `local_energy` every tick.

**Amendment: a CUSA under an apply control is switched on (`appliedCusa`, December 13, night).** The desktop energises
the CUSA with held Space, an `apply` control (a `move` goal with `apply: true`, or `apply`), without a separate
`activate`. The engine counts such a step as active, but the tube law read only the slot's persistent activation, so
it applied the switched-off law to the energised tip: closed face, blunt tip, no face margin. On the start, a CUSA
pressed onto the cortex with W alone stops at the limit 0.99 mm below the registered pia. Holding Space with W then
aspirated the pressed band (176 sub-samples) and stopped the energised face at `TUBE_CONTACT_LIMIT` on every later tick.
The tip stayed at 1.25 mm, the hand card alternated between "Removed tissue" and "Contact limit reached", and no cavity
showed. From the stand-off, without that press, the same keys cut. Revision 2 now records `appliedCusa` in its law
text. While an `apply` control and its tick run (`surgical_passive_contact.applying` and `switched_on`), a CUSA counts as
switched on. Its face keeps the fragmentation law, and its side wall and shaft keep the tube law. Other instruments,
`hold` and `grasp` strokes, and a CUSA moved without `apply` are unchanged. A state without the key keeps the earlier
reading, so recordings made before the amendment replay unchanged. The episode loop also no longer ends a held cut's
goal on the CUSA's aspiration dwell (`TISSUE_ASPIRATION_IN_PROGRESS`: the tip waits on tissue it is still aspirating)
while the tick moves the hand by more than 1 µm or removes material. A dwell that does neither ends the goal as before;
for example, held tissue beside a retractor hold that the tip cannot take. The reference path `episode-dwell-ends-goal`
restores the old ending. Neither change alters any id: quanta record
their controls.

Measured on the re-prepared start (`sha256:9a1ffd57…`, below) through EpisodeLoop goals with the desktop's pattern
(each tick a `move` goal with `apply` toward a request advanced at 5 mm/s and leashed 1.5 mm ahead; drive amplitude
0.5, aspiration 0.5, irrigation 4 ml/min):

| Held input | Result in 5 simulated seconds |
| --- | --- |
| W alone, then Space + W, after the press | 0.99 to 15.6 mm below the pia; removal grows every second to 3,573 sub-samples; 106 dwell ticks, and no goal ends on one |
| Space + W from the stand-off | 13.7 mm below the pia; 3,278 sub-samples |
| One `move` goal with `apply` 4 mm ahead, not re-issued | Reaches its target (`done`) through 48 dwell ticks |
| Stationary `apply` with the tip on the cortex | Takes what is within reach (96 sub-samples), then nothing is in the cutting region; the face does not advance without W, as the CUSA law gives |
| W alone (switched off) | Stops at `TUBE_CONTACT_LIMIT` with nothing removed |

After the cut, the 113 field cells the cut reached are among the material wall cells (`wall_cells`), with 899 new wall
cells for the display. Unpaced cut ticks on this Mac measured p50 45 ms from the stand-off and 109 ms after the press.
The deeper cut does more contact and removal work per tick; it is a cost of the law, not a stall.

The start was re-prepared by the same route (`rehearse_host_glioma.py prepared-start … --stepping-revision 3`; state
`sha256:9a1ffd577b14…`, scene and site unchanged). It was qualified as before: 12 ids from source, save and reopen
equal, the next action equal, 120 s idle accepted, sealed, and a warm open that matches. The earlier files are in
`previous-20261213-night/`. The intact start declares no patch, so its state carries no tube law, and its 8 ids replay
unchanged; it was not rebuilt. Tests: `tests/test_surgical_episode_tool_matrix.py::test_real_held_cut_advances_after_a_switched_off_press`,
`tests/test_surgical_episode_loop.py::test_a_held_cut_continues_through_the_aspiration_dwell`.

**Limits.** An energised bipolar closed on an intact vessel estimate coagulates nothing: the bleeding law
(`vesselBleedingV1`) seals only open wounds (`vessel_coagulation` carries a wound id), and an intact vessel has no
coagulation state on this field (the vascular graph is not declared; `vesselsV2` is superseded by the bleeding law).
The earlier coagulation followed switched-off tips tearing vein-estimate cells. Sealing an intact segment held between
closed electrodes needs a versioned bipolar law and its declaration. Contact with retained tissue the tip already
rests against books no dose. The limit of a capsule thinner than a sub-sample is zero.

##### Tick cost with the tube in contact (December 11)

Exact paths only; every state id is unchanged and each replaced path stays selectable through
`RESECTIONLAB_REFERENCE_PATHS`:

- `hex-history-rebuild`: the patch's node offsets and Prony memory are rebuilt from the published
  `history` mapping once per publication. The publisher seeds them with exactly what the rebuild
  gives (kept rows, positive zeros elsewhere); pieces and multiple patches still rebuild. The cut
  transport's offsets read the same memo.
- `hex-publish-rows`: the published `history` and displacement rows are written with one `tolist`
  per array, in the same row order.
- `hex-strain-batch-certificate`: when the strain certificate of the whole batch fails, each element
  is certified alone and only the uncertified ones are measured (det and SVD act on each matrix of a
  stack alone).
- `tube-witness-rebuild`: the tube witnesses are computed once per cut transport, pose, tool and
  retained material; the admission, the refusals, the post-solve report, the shaft recheck and the
  next tick's constraints share them.

Why two solves: the compliant projection needs the free solution and the patch's response to a unit
load on the witness row (compliance `row · K⁻¹ row` and the correction vector). The second depends on
the corotated operator and on the row, which both change every tick in contact (measured: 0 of 16
ticks with an identical row, rotation change up to 0.03 per tick), so no exact cache applies.
Reusing the previous tick's response while the witness support is unchanged would give compliance
errors up to 5–7 % (a declared approximation, not shipped). Warm-starting the response solve saves
about 10 % of its iterations and changes iterates (a candidate `hex8SolverRevision`, not shipped).

Measured on generated scenes with the tube in contact, milliseconds per tick over 10 ticks, before and after
these paths (2,768 state ids logged over 20 test files are equal between the new and the replaced paths):

| Stage | 104 elements (the real head's patch size) | 764 retained elements of a 2,197-element box |
| --- | --- | --- |
| Whole one-tick step | 37.9 → 26.3 | 152 → 116 |
| Hex8 tick | 18.3 → 13.6 | 116 → 87 |
| Two solves (unchanged work) | 6.2 → 5.8 | 73 → 67 |
| Strain limit check | 1.9 → 0.5 | 13.6 → 3.1 |
| Publish | 1.4 → 0.9 | 7.2 → 3.0 |
| `history` | 1.3 → 0.05 | 8.5 → 0.36 |
| Tube constraints and shaft recheck | 8.0 → 2.9 | 14.6 → 5.5 |

On the recorded CTRL_1277 site the tube never came into contact (0 of 156 steps), so these costs were not
measured on the real head; its Hex8 tick is 13.3 ms without and about 18 ms with the tube law declared.

These are consistency checks of the declared laws on generated scenes, not tissue validation.

#### `staticLatticeRevision: 1`: declaring over a displaced but static legacy lattice (December 11)

**What the displacement is.** On CTRL_1686 at the stand-off checkpoint (position 273) the legacy lattice
holds 456 displaced cells, maximum 0.095 mm. All 456 are **scalp skin (157) and subcutaneous galea (299)**,
not brain. They are the exposed patch the legacy Kelvin–Voigt lattice activates beside removed cells under a
declared patient position (`activate_exposed_patch`), sagging under the semi-sitting posture weight: the mean
displacement is within 5° of gravity (cosine 0.9965). It never relaxes because it is a static equilibrium
with a constant body force, not motion: with the posture as declared, 2 s of lattice ticks change it by
exactly 0 and every velocity is exactly zero (a floating-point fixed point); with the posture weight removed
the same ticks relax it from 0.095 to 0.040 mm. It is a held deformation under the declared posture, not a
numerical artefact; it is uncalibrated, like the whole legacy lattice.

**Law.** Revision 4 does not tick the legacy lattice and applies no gravity, so adopting the sag as the
patch's carried state would let it relax (wrongly: its load is still there), and dropping it would make the
drawn scalp jump by up to 0.095 mm and zero a held deformation. With `staticLatticeRevision: 1`, a declaration
over a lattice at exact rest (every velocity exactly zero, no holds, tools withdrawn) carries each displaced
cell **unchanged**, outside the revision-4 domain: the patch never builds those cells, no publication deletes
or rewrites their entries and no dormant record collects them. That is the legacy law's own continuation while
nothing loads that tissue. The record `tissueMechanicsV3.staticLattice` holds the rule, the cells, the
largest and mean displacement, the number of zero-velocity nodes and the posture preset.

**Refusals.** `INVALID_TISSUE_STATIC_LATTICE_REVISION`; `TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE`
(any non-zero velocity or a hold); `TISSUE_MECHANICS_STATIC_LATTICE_INSIDE_PATCH` (a carried cell in the
declared box or its one-cell halo). Without the option the refusal and every id are unchanged. A revision-3
patch that owns the displacement still takes the revision-3 upgrade.

**Limits.** The carried cells are frozen while revision 4 runs: a later tool load on that tissue (scalp)
would not move it. A later box that covers carried cells treats them as outside the domain (void), so the
patch does not see them as tissue.

**Proof on CTRL_1686.** From the stand-off package with the CUSA withdrawn, the declaration is refused without the
option and accepted with it (70 elements), followed by the inactive CUSA contact and the membranes. No entry of the
displacement ledger changes at the declaration or over five quanta of 0.1 s, the 456 carried cells are bit
identical, and save, restore and replay give equal ids. Continuity was measured on the ledger; the drawn surface
was not rebuilt.

### Cut-boundary transport revision 1

In the recorded loaded-to-released pair, the held source owner's centre
moved 0.06113 mm and all 32 sampled Hex8 boundary locations moved. The
boundary median was 0.05315 mm. All 99 local rays against the rounded
retained field stayed fixed. The finished wall also stayed fixed. Its
95th-percentile distance from rounded support along the sampled rays was
0.469 mm. Translating each source by its own centre displacement would
open a 0.0244 mm gap on one still-connected face in the loaded view.

An optional `cutBoundaryRevision: 1` in the `tissueMechanics` action
declaration binds transport to a configured, uncarved sub-cell removal
field. Its recorded declaration leaves earlier mechanic actions valid.
The engine chooses each point's Hex8 element from its source owner and
interpolates the retained element corners in the rest source grid. It adds
the assumed global shift by sampling neighbouring source-centre offsets at
each geometric corner. Connected element faces share the same offsets at
their corners. Across severed faces, each owner retains its side's local
mechanics. The global interpolation at the patch edge can differ from the
rounded scenario outside it.

`view.cutBoundaryTransportV1` carries the scene ID, source-index origin and
shape of the element block, its source cells per element, a bound on
displacement, retained source-owner-to-element rows and each element's
eight corner offsets in RAS mm. Source voxel centres have integral index
coordinates. The lowest corner is half a source voxel before the element's
first cell centre. Corner order is `000,001,010,011,100,101,110,111`.
Unsupported owner and point pairs retain the caller's prior geometry.
Local cut contact tests transported retained sub-cubes using a fixed
six-tetrahedron approximation. The engine treats a collapsed or inverted
tetrahedron as unresolved contact and withholds carving and suction purchase
on its affected owner. The smooth extraction can differ from those faces in
rest space. The measured rest-space gap and unknown patient
calibration still apply. The paired source and display receipts are in
`qc/engine-continuation-20261201/physical-visual-coupling/` on the owner drive.

On the registered CTRL_1277 case, a cold replay matched all 250 actions
through the same incised-dura checkpoint under the new engine fingerprint.
Action 251 declared transport with the 40 Hz clock and fresh removal
field. The ensuing public opening and CUSA approach reached the inactive
standoff at action 274. The 0.8 s CUSA sweep removed 11.23438 mm³ and
the local retained count fell from 718 to 713 source owners. The injury
ledger stayed at 12. A detached 0.2 s stationary pulse retained 6.66667 mm³
of irrigation with aspiration set to zero. The main branch kept its own
ordinary CUSA settings and dry state before Frazier.

The wet pulse occupied ten legacy liquid cells. The local four-cell audit
bounded possible liquid overlap with mapped retained tissue at 0–0.07545
mm³. With a bottom-filled assumption, the corresponding bracket was
0.00738–0.07544 mm³. These are volume bounds for the inspected support.
A free-surface position remains unknown in the legacy inventory.

The previous Frazier pose was reachable on this branch. Stationary
activation found zero retained owners under the transported aperture.
A bounded search considered 435 nearby poses and found 31 with candidate
aperture support. The 27 public approach previews that followed would
each add three to nine simulated injury events. The selected rehearsal
endpoint is the neutral standoff with its original 12 injury events. The
moving grip under the new transport law remains unverified.
The old grip recording, actual revised CUSA checkpoints and grip approach
receipts are in `qc/engine-continuation-20261201/mechanics-full-head/`.

An independent replay of those 27 previews matched their status, reason
and injury counts. At the accepted standoff neither tool-envelope part
contacted tissue. Every checked end pose had working-tip tissue contact
and three also had shaft contact. The separate previews produced 150
retained-tissue events in cerebral cortex and 11 shaft events in assumed
dura. Their first events occurred between 0.215 and 0.304 s into the
0.35 s moves. The detailed events and endpoint contact owners are in
`registered/transport-frazier-approach-injury-audit.json` in the archive.

An exposed-surface search outside the edited halo found 63 trusted pial
ray hits. The 2 mm retreat from the neutral standoff passed. The six
previewed exterior-waypoint approaches would add injury before their
planned final 0.55 mm approach. The earlier V3 desktop grip does move
adjacent uncut pia under its own law. A pair of unobstructed first-hit
rays tracked a neighboring cortical patch after 0.02470 mm of motion.
At the stock 12 mm field, that displacement projected to 0.264 and 0.203
pixels in the two microscope panes. The geometry-based projection is in
`physical-visual-coupling/prior-grip-neighbor-first-hit.json` beside the
mechanics archive.

The earlier grip's authenticated 0.5 mm tool withdrawal had a clear
neighboring pial witness that projected to 0.545 and 0.419 pixels. A new
branch from that verified grip accepted five 0.25 mm outward increments
under the same mechanics and vacuum settings. Each level supported
stationary neutral release without additional injury. The 1.5 mm proposal
ended with a zero continuum increment, so the branch stopped at 1.25 mm.
The modeled reaction at that level was 0.00221 N. One neighboring pial
patch moved 0.08294 mm and remained the first hit beside the stationary
tool. The stock 12 mm field at 8° tilt and 165° azimuth projects that
motion to 1.097 and 0.843 pixels. The exact physical and optical states
are in `mechanics-full-head/older-checked-grip-extension/`.

**Finite Frazier contact on the transported wall.** The earlier failure
compared a flat aperture at the displayed mouth with a working capsule that
extends 1.5 mm in front of it. Motion into the capsule's distal dome could
report passive contact before the aperture reached supported tissue. The
opt-in `tissueMechanics.frazierContactRevision: 1` resolves that case only
where valid retained cut-wall geometry proves that tissue lies in front of
the swept mouth plane. It keeps the existing radial, shaft, vessel,
independent pia and protected-structure checks. Suction purchase still needs
bore and rim support, an unobstructed actual inlet and continuing retained
material. The capture plane stands 0.25 mm ahead of the inlet, an assumed
research value. The declaration provides tissue grip only in the edited
transport patch. Intact surfaces elsewhere keep their collision checks and
ordinary fluid suction stays available. [Action and contact contract](../surgical-toolbox-api.md#opt-in-selective-cusa-and-suction-traction)

The registered CTRL_1277 branch from the incised checkpoint at action 250
declared 40 Hz stepping, Hex8 mechanics, removal and cut-boundary transport
with finite Frazier contact, then hydrostatic revision 2 after positioning.
CUSA removed 11.234375 mm³. The selected Frazier pose had nine cortical
owners inside the historical working dome, a clear revised envelope and
two supported bore owners, `1903730` and `1903897`. A checked 0.5 mm tool
draw displaced those owners 0.401–0.414 mm. The most displaced nonheld owner
moved 0.357 mm, and 202 nonheld owners moved at least 0.02 mm. A trusted
neighboring pial triangle moved 0.253 mm between load and release. Its
visibility under the ordinary microscope still needs verification. The
modeled reaction at 0.5 mm was 0.00300 N. After stationary vacuum-off and
0.5 s of relaxation, both held owners were within 0.0165 mm of their gripped
positions. The 0.75 mm draw reached a zero accepted increment and was
excluded. The entire injury ledger and the retained-source removal list
matched across the cut, acquisition, draw and release endpoints. The
checked 2.5 mm retreat and reversal through the recorded approach waypoints
reached the confirmed exterior placement with the same ledger. A separate
straight-line park request was refused for shaft collision.

The action tail compared preview and commit from the exact saved incised
ancestor. A second replay under the full capture-slab obstruction check
matched all six Frazier state IDs from standoff through relaxation. Cold
sealing of the new full chain remains pending. On the same advanced branch,
a stationary 0.2 s CUSA pulse with amplitude and aspiration at zero filled
one body with 6.666666 mm³ of irrigant without changing tissue removal. The
wet run repeated the acquisition, draws and release. Its hydrostatic ledger
balanced 6.5 mm³ of spill with 0.166666 mm³ retained. Local Frazier uptake
was zero and visible field clearance remains unverified. The packages,
commands, support bits, pial markers and displacement receipts are in
`qc/engine-continuation-20261203/grip-hydrostatic-v1/` on the owner drive.

The nearest fitted vascular centerline was 8.575 mm from the gripped tip
and its estimated outer wall was 7.929 mm away. None of the 8,407 tracked
wall owners, or of the working-grid vascular labels, lay inside the 6 mm
half-width Hex8 box. The nearest path and three controls farther than
20 mm had identical fitted coordinates and axial strain increments of zero
through loading and relaxation. There were no vessel encounters, cuts,
ports, wall-owner losses or injury ledger changes. These endpoints exercise
the cortical load and release law. The fitted lumen projection follows
vascular owners under the declared scenario sag, which stayed at one level.
Hex8 excludes those owners and supplies no tissue-to-vessel attachment
force. The `localWallSupportRevision` tests surviving wall evidence, while
attachment force, physiological recoil and injury from traction remain
unknown. The registered vessel labels are model estimates on the source
scan. The one modeled pressure edge kept the same flow with assumed
boundaries. Isolated human arteries show nonlinear, direction-dependent
wall response. [Human cerebral artery biaxial test](https://pmc.ncbi.nlm.nih.gov/articles/PMC2613334/)

The reflected, supported dural flap retained the same pose, seam and
recorded hinge moment during traction. The arachnoid asset estimates a
sulcus-spanning surface for display. The engine has no arachnoid opening
state or reciprocal connection to the cortex. Measurements of dura strip
tension and pia-arachnoid normal traction represent different load paths.
[Human cranial dura tensile test](https://pmc.ncbi.nlm.nih.gov/articles/PMC6853942/) ·
[Human pia-arachnoid traction test](https://pubmed.ncbi.nlm.nih.gov/34020233/)

A cropped, frozen-state tangent probe tested the artificial boundary in
the same registered material, topology and 713 source probe cells. With the
saved load and memory as the linearization point, a 0.05 mm additional
axial tool displacement gave incremental reactions of 0.359, 0.344, 0.335
and 0.331 mN at 6, 8, 10 and 12 mm half-widths. The 6–12 mm difference was
7.74% in incremental reaction and 0.00188 mm RMS in the fixed source field.
This measures one solve before collision and numerical admission. A domain
convergence test should compare matched admitted load, hold and release
histories across wider patches and smaller time steps. A distinct extension
would need reviewed source attachments and explicit distal support for
reciprocal vessel loading, with checks for release, missing evidence and
wall clearance. `registered-vessel-traction-audit.json` and
`registered-hex-boundary-sensitivity.json` are in the same owner-drive
evidence folder.
