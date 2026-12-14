# Surgical research physics V2

V2 is an explicit, uncalibrated research surrogate for controlled simulator and RL experiments. It does not infer tissue properties, vessel caliber, perfusion, bone density, or patient prognosis from segmentation labels. Its parameters are declared assumptions, not measurements. Existing V1 scenes remain V1.

## Opt-in and patient identity

The complete profile lives at `scene.properties.tissuePhysicsV2`, with schema `resectionlab.tissue-physics.v2`, `provenance.kind = assumed-research`, and explicit `brain`, `bone`, and `vessel` sections. `surgical_physics_v2.default_profile()` supplies a baseline. Validation rejects simultaneous `tissuePhysics` and `tissuePhysicsV2` declarations.

The preparation script writes a derivative patient bundle and a preparation receipt. It compares MRI, affine, compartment arrays, source compartments, brain mask where present, source references, and material ownership labels; it also checks that the source bundle file hash remains unchanged. The derivative semantic identity changes because its simulation metadata changes.

```sh
PYTHONPATH=src .venv/bin/python scripts/prepare_patient_physics_v2.py \
  outputs/surgical-patient-sub06/patient.ressectionlab \
  outputs/surgical-patient-v2

PYTHONPATH=src .venv/bin/python scripts/verify_patient_physics_v2.py \
  outputs/surgical-patient-v2/patient.ressectionlab \
  outputs/surgical-patient-v2 \
  --source outputs/surgical-patient-sub06/patient.ressectionlab \
  --reference-directory outputs/surgical-patient-sub06
```

The verification script requires existing reference action receipts `verification.json`, `vessel-verification.json`, and `retraction-verification.json`. Their poses are candidates, rechecked through public engine transitions. Separate initially intact episodes exercise vessel injury/coagulation, drilling, and retraction/release on the same patient scene. Each action compares preview against commit; episode snapshots are serialized to JSON and restored by action replay. The script checks volume and work ledgers, source hashes, and unchanged anatomy. Generated receipts, rather than this document, establish whether a particular run passed. This is software verification, not clinical validation.

## Work-limited drilling

The bone model is `work-limited-drill-v2`. For force F in N, cutter radius r in mm, RPM n, assumed tangential-force fraction f, and duty d, the available power is

`P = d min(Pmax, F f (r/1000) (2π n/60))` in W.

Inputs are nonnegative; RPM, force, radius, and duty are capped at the declared model bounds. Zero force or zero RPM supplies no work. Contact cells share the single `P dt` budget equally, consistent with their equal physical voxel volumes. An additional contact does not create additional power. Each cell retains accumulated work across strokes and becomes removed only when its work reaches `specificEnergyJPerMm3 × voxelVolumeMm3`. Remaining budget after a cell saturates is recorded as unused rather than cutting inaccessible deeper material. Each removed cell releases exactly its full voxel volume as debris. Partial erosion remains occupied and generates no premature debris.

| Bone parameter | Baseline | Units / meaning |
| --- | ---: | --- |
| specificEnergyJPerMm3 | 0.5 | J/mm³ required for clearance |
| tangentialForceFraction | 0.1 | dimensionless force-to-torque assumption |
| maxRpm | 80000 | revolutions/min |
| maxForceN | 20 | N |
| maxPowerW | 30 | W |
| maxRadiusMm | 10 | mm |
| heatFraction | 0.35 | fraction of consumed cutting work converted to heat |
| heatCapacityJPerMm3K | 0.002 | J/(mm³ K) |
| coolingTimeSeconds | 8 | s |
| ambientTemperatureC | 37 | °C |
| doseThresholdC | 43 | °C |

For each heated cell, `C = heatCapacityJPerMm3K × voxelVolumeMm3` and

`d(T−Tamb)/dt = Q/C − (T−Tamb)/tau`.

Temperature uses the exact constant-power exponential update. Thermal dose is the exact integral of `max(T−doseThresholdC, 0)` in °C·s; it is separate from destructive cutting and is not a necrosis prediction. Heat is a partition of cutting work, not additional input energy. The ledgers satisfy `input = cutting + unused` and `heatGenerated = storedHeat + coolingLoss`, to floating-point tolerance. There is no spatial conduction or irrigation cooling model.

Before moving an active drill, `contact_limited_pose` searches for first bone contact and bisects its location. Existing contact holds the tool at that position while work accumulates. The engine commits dwell time and work; a request ending short of its intended endpoint reports `BONE_CUTTING_IN_PROGRESS`. Shaft, tool, and incompatible-material checks still apply. Removal is voxel-quantized, so intermediate work does not expose a fractional geometric cavity.

For simultaneous drills, the engine calls `begin_step`, accumulates each tool's power through `apply(..., cool=False)`, and calls `end_step` once with the shared interval. This integrates summed heat and idle cooling once. The transient accumulator is not serialized; persistent energy, temperature, and work are serialized. Standalone module use may call `apply` with its default cooling behavior, or `cool` for an idle interval.

## Coupled local deformation

The deformation surrogate uses continuous source-cell displacements u in mm and a bounded patch of neighboring soft tissue/tumor nodes. A vector spring Laplacian couples adjacent nodes. An additional discrete-divergence penalty approximately resists volume change, and a weak foundation represents unresolved surrounding tissue. Cuts remove lattice bonds; removed cells no longer participate.

With stiffness matrix K, held-node stiffness H, drag c, fixed step h, and target forcing f, the implicit update is

`(K + H + c/h I) u_next = c/h u_previous + f`.

Patch-interface nodes are anchored. Held targets are displacement-clamped; forcing is capped per node. A global displacement rescaling bounds neighboring displacement differences relative to bond length. Swept samples reject coupled increments that enter declared bone, vessel, unknown material, or leave the source grid. Release removes the target constraint and permits relaxation under the same dynamics.

| Brain parameter | Baseline | Units / meaning |
| --- | ---: | --- |
| radiusMm | 4 | mm local patch radius |
| maxNodes | 2000 | maximum active nodes |
| fixedStepSeconds | 1/120 | s; residual time is retained |
| brainStiffnessNPerMm | 0.0006 | N/mm |
| tumorStiffnessNPerMm | 0.0012 | N/mm |
| dragNsPerMm | 0.0003 | N·s/mm |
| holdStiffnessNPerMm | 0.02 | N/mm |
| bulkPenaltyRatio | 2 | dimensionless |
| maxDisplacementMm | 3 | mm per node |
| maxEdgeStrain | 0.65 | bound on neighbor displacement difference / rest length |
| maxForceN | 0.08 | N per-node target forcing cap |

This is a small-strain, local Kelvin–Voigt lattice surrogate, not an incompressible finite-element brain model. It omits gravity, CSF pressure, contact friction, tissue fracture, and patient material calibration. The strain bound is a numerical constraint, not an injury threshold.

### Tissue mechanics revision 3

Opt in before lattice motion using a replayed `configure` action. Both tools
must be withdrawn with no active holds. The action can also initialize the
shared clock and stepping revision 2. Enter the center in source physical
RAS millimeters. This example defines a 6 mm half-width and one source cell
per hex element.

```json
{"slot":"left","operation":"configure","clockRevision":1,"steppingRevision":2,"worldClockHz":40,"tissueMechanics":{"revision":3,"centerRasMm":[14,14,8],"halfWidthMm":6,"cellsPerElement":1}}
```

The engine records the source-aligned box origin and element counts in
`tissueMechanicsV3`. It rounds the center to a source index and extends each
side to a whole element. The declared half-width is 1–20 mm in each source
axis. One, two or four source cells per element axis are supported, with a
4096-element and 32,768-source-cell box limit and a 10–100 Hz world clock.
Select the domain to cover the patch and any expected retractor or suction
contacts. A coupled grip outside that domain is refused. Existing collision
and removal rules apply throughout the image. Local continuum motion and
its posture load are limited to the box. An independently declared scenario
shift still composes through the existing raster and grip frame. If a scene
declares a scenario with intracranial region IDs, those IDs also bound the
soft tissues that enter the hex model.

The hex8 model integrates shear at eight Gauss points and bulk deformation
using mean element dilatation. It uses a lagged element polar rotation and
one quasi-static backward-Euler solve per world period. The research
assumptions are 600 Pa brain and 1200 Pa tumor shear stiffness, Poisson ratio
0.48, a Maxwell branch with half the equilibrium shear modulus and 0.25 s
relaxation, and a weak distributed foundation of 0.00002 N/mm per mm³ of
retained tissue. The foundation conditions disconnected tissue components.
Surviving source-cell faces across the outer patch interface fix the adjacent
corners. Surrounding air, gaps, removed tissue and cut bonds provide no such
constraint. Rigidly transported fragments and operative exposure bodies
stay under their own laws.

Posture supplies the existing assumed full tissue weight and instruments use
the existing displacement-driven hold spring. The engine assembles both
through trilinear interpolation. Retained sub-cell volume scales element
stiffness, weight and spring stiffness. A load path across an element face
requires an uncut pair of opposing retained source faces, with overlapping
sub-samples if the removal field is enabled. A coarse element treats its
interior as homogenized and cannot resolve cuts within that element. Loss of
retained material or outer support changes the next solve. Release clears the
hold spring and remaining Maxwell memory relaxes. Sampled increments are
backtracked if they exceed the declared stretch, volume or displacement bounds
or cross a rigid raster obstacle. These bounds govern numerical admission.

Replay stores corotated memory and displacement at retained element corners in
the engine checkpoint. Tool contact and view rendering use the interpolated
source-cell `deformation` field. `view.physics.brain` reports the declaration
and the last world tick's supported nodes, retained volume, accepted increment
fraction and solver residual from the equilibrium proposal. The runtime
geometry still uses the common source raster. The model omits inertia, CSF
pressure, global brain mechanics,
an evolving exterior boundary, and validated contact or tissue parameters.
The legacy voxel continuum, glioma material and mechanical exposure profile
cannot be combined with this declaration.

Generated controls cover affine strains, rigid rotation, relaxation,
retractor and suction load, posture, CUSA volume loss, support release and
preview/commit/cold replay identity. A new full-head rehearsal can declare
revision 3 from the intact state. The integrated stage-6 package at action
1,726 has 998 local lattice displacement and velocity entries and peak
displacement 0.0414 mm even with both hands withdrawn, so it is ineligible.
The archived bone-parked, dura-open and pre-corticotomy checkpoints also
carry lattice motion. A transfer would need its own versioned state conversion.

**Acquired exposed-field control.** A 32 × 32 × 32 crop of the accepted
CTRL_1277 occupancy at action 267 preserves the source RAS transform and
the dominant raster source-owner lookup. A 6 mm half-width at two source cells per element
axis retained 118 hex elements and 718 source owners. Public Frazier suction
acquired one `Cerebral cortex` owner. A 0.5 mm tool withdrawal displaced
that owner 0.3540 mm from its pre-traction location, with a 0.00295 N modeled
reaction. Its residual displacement from that location was 0.0163 mm after
0.5 simulated seconds following vacuum release. Public CUSA removed 1.5781
mm³ from seven cortical owners and hit the existing clearance guard on
deeper feed. The accepted CUSA sequence cold-replayed to its state ID.

In one isolated profiled 20 Hz run the eight passive world ticks averaged
16.3 ms per tick, including 10.0 ms in the hex tick and 3.6 ms in occupancy
keying. The original intact-to-contact prefix spans 835 simulated seconds,
approximately 4.5 wall minutes at the coupon rate before full-head overhead.
This control covers geometry-bound interaction and numerical replay on the
crop. The displacement and reaction are model outputs with unknown patient
calibration.
[Mechanics comparison and evidence location](../artifacts/mechanics-core-eval-20261130/RESULT.md)

**Full-head opening and interaction.** The intact CTRL_1277 archive accepted the 40 Hz
revision-3 declaration at the same 6 mm patch used for the exposed-field
control. Its first four world ticks under posture took 76.6 ms together.
A separate public exposure branch deferred the archived position action
until the incised dura checkpoint so that revision 3 could start at rest.

The archived source-surface file lacks the working-grid registration
required for the shared pial boundary. The separately registered full-head
case carries the same scan arrays and RAS frame and has newer bone-holder,
field-composition and suction declarations. On that case, a separate intact
40 Hz startup accepted posture and emitted 880 moved pial vertices for the
shared contact and display geometry. Its first 0.1 s posture action took
0.787 s wall time including cold setup. A public exposure branch on the same
scene accepted archive actions 2–43 and saved a 42-action prefix at 41.41
simulated seconds in 21.7 wall seconds. The run reached scalp preparation.

The isolated continuation profile separated cold mesh construction from
warm projection. Initial pial construction took 658 ms. With posture
established, 16 world ticks averaged 35.9 ms wall time under profiling.
Sparse pial motion took 13.73 ms/tick within 14.33 ms/tick of total pial
contact refinement. The whole hex tick took 9.12 ms/tick including its
2.77 ms/tick solve. A full view emitted 880 moved pial vertices at 0.0451 mm
peak source displacement. A later four-repeat comparison on 16 ticks of the
same registered case projected only the affected vertices. Median warm tick
time fell from 31.77 to 18.28 ms, within the 25 ms allowance for this
posture workload. [Projection measurements and replay checks](../desktop/src/viewer/README.md#shared-source-pial-contact)

The alternate branch reached archive action 180 and saved its accepted
state. The next request, a closed-cup flap grasp from the original archive,
was refused by the registered case's bilateral purchase guard. A matching
donor recording shares the working grid and the revised holder law. The
open approach and opposed grip passed those guards. Both jaws purchased
source owner `1900226` before the flap was carried, parked and released.
At the archive action 248 equivalent, the dura was incised, both tools were
withdrawn and the legacy deformation and velocity fields and holds were
empty. The branch declared the 40 Hz clock, sub-cell CUSA field and tissue
mechanics revision 3 there, then applied the original posture. The dura
was reflected with the declared models through the action 266 equivalent.

Public CUSA activation and feed at the exposed field removed 10.5 mm³ across
18 cortical source owners. Retained volume in the 6 mm mechanics patch fell
from 718 to 707.5 mm³ and its hex count from 118 to 117. All 132 outer support
nodes remained. The accepted cavity gave Frazier access to one cortical
source owner, `1903397`, at tool position `[43.4800, 39.3654, 34.7788]` mm
RAS. A stationary vacuum activation acquired the owner. A 0.5 mm outward
move in 0.35 s displaced it 0.14635 mm from its gripped location and had a
0.000894 N modeled reaction. Stationary vacuum release cleared the hold.
After a further 0.4 s, the owner's residual displacement from its gripped
location was 0.00652 mm. The injury ledger stayed at 12 across these CUSA
and Frazier actions, with no vessel encounter or change in vessel support.
The tested Frazier approaches through the uncut field would have added
injury before acquisition. The driver declined them at preview and left the
accepted state intact.

The exact exposed, CUSA, inactive contact-ready, gripped, loaded and relaxed
endpoints and registered source companion live under `registered/` in
`qc/engine-continuation-20261201/mechanics-full-head/` on the owner drive.
`frazier-v3-controls.json` carries the public hand actions, RAS poses, scope
camera, cortical owner, state IDs and modeled bounds. Preview and commit
agreed for the admitted grip actions. A cut-wall ray intersected a triangle
with the held cortical owner on all three vertices. A separate 0.25 mm
withdrawal over 0.1 s displaced that owner 0.07013 mm from its gripped
location. Stationary release reduced the displacement to 0.00516 mm after
0.1 s, with the injury ledger unchanged. The modeled response provides no
patient displacement, force or injury calibration.

The desktop resumed the saved contact-ready checkpoint at 1440 × 900 and
1050 × 720. Both recordings acquired cortical owner `1903397`, displaced
it by up to 0.07368 mm in the trusted wheel move and released it without
moving the hand again. A chronological engine replay matched seven wide
and six compact live quanta, including six GPU-fenced grip views in each
size. Projecting the change in the held owner's position predicts 2.27 and 1.74
pixels of motion within the 12 mm optical field. The Frazier shaft covers
that point. Its immediate image stayed identical through release. These views establish instrument control and matching
engine state. The desktop receipts and same-camera stills are in the
`live/full-head-grip-*` folders beside the mechanics archive.

A separate cold run matched all 287 state IDs from the intact start
through the 286th action and sealed the chain under its archived engine
fingerprint. Warm-only opens matched the four saved contact-ready,
gripped, loaded and relaxed checkpoints. The registered ready checkpoint
is the 282-action prefix of that chain. `grip-proof.log` records the
exact engine build, terminal identity and warm entry modes.

### Tissue mechanics revision 4

Revision 4 is a separate opt-in declaration of the same local Hex8 patch.
Revision-3 states and recordings replay unchanged. The state field stays
`tissueMechanicsV3` with `declaration.revision = 4` and schema
`resectionlab.tissue-mechanics.v4`, so the cut transport, removal field,
Frazier, suction and metrics readers work unchanged. Declare it like
revision 3. The optional keys are `poissonRatio` (0.45–0.499),
`modulusScale` (0.25–4) and `recentre` (default true).

Standalone revision-4 setups derive the contact calibration from the exact
declared Poisson ratio. Full replay also reproduces recordings that stored
the derived table in the hashed state. It checks the recomputed endpoint in
both formats. For action-only archives, the bounded prefix viewer needs a
checkpoint to distinguish the two formats at a standalone setup. Full replay
can resolve that case from the recorded endpoint digest.

```json
{"slot":"left","operation":"configure","clockRevision":1,"steppingRevision":2,"worldClockHz":40,"tissueMechanics":{"revision":4,"centerRasMm":[14,14,8],"halfWidthMm":6,"cellsPerElement":1,"poissonRatio":0.495}}
```

Revision 4 makes these changes to revision 3:

* **Support.** Revision 4 removes the clamp of the outer patch interface and
  the distributed foundation. Each surviving outer face carries an isotropic
  Robin spring k = c·μ·A/r. Here A is the face area and r the distance from
  the box centre; c = 1.5 was calibrated for size invariance (see below). Faces
  against bone or dura get a frictionless normal penalty of 100·μ·A/h, shared
  by the face's four corners. Nodes
  of components with no Robin or sliding support stay where they are.
* **Gravity.** The patch carries no body force. Posture acts only once,
  through the existing brain-shift map. Revision 3 added the tissue weight a
  second time inside the patch.
* **Local admission.** Revision 3 cut back the whole increment. Revision 4
  stops only the nodes of a rejected element (barrier crossing, or a stretch,
  volume or displacement bound) and solves again with them held. Projected PCG
  removes the stops from the same factor. `lastTick.admission` counts the
  rounds, the stopped nodes and their causes.
* **Re-centring.** The load centroid has one point per hold and the tips of
  inserted tools within two cells of retained tissue. When it leaves the inner
  half of the box, the box moves by whole elements. Every held cell must stay
  one element inside the new box, or `lastTick.recentre` reports
  `blocked-by-hold`. Corner offsets and both Prony memories transfer by global
  element id. Elements entering the box start at zero local displacement.
* **Materials.** Equilibrium Young's moduli come from intraoperative
  indentation ([PMC11339078](https://pmc.ncbi.nlm.nih.gov/articles/PMC11339078/)).
  Healthy cortex measured 866 ± 279 Pa and glioma 1,038 ± 732 Pa. White matter
  is 842 Pa, derived from the white-to-grey shear ratio of Budday et al. 2017
  (J Mech Behav Biomed Mater 74:463). The default ν is 0.495, an assumption.
  Two Prony branches have relative shear moduli 1 and 0.5 and time constants of
  0.3 s and 20 s. They give 60 % relaxation of the instantaneous shear modulus;
  these values are assumptions, not a fit. `parameter_provenance()` labels
  every value as sourced, derived, calibrated or assumed-research. No patient
  parameter is estimated.
* **Tip contact.** Passive blunt contact keeps the registered-pia witnesses of
  revision 3, but the tip is compliant, not a rigid stop. The tip force solves
  δ = δ_Hertz(F) + F·(C_FE − C_mesh). C_FE is the patch compliance along the
  averaged contact row. C_mesh is the element-scale part of that compliance,
  calibrated once from the Hex8 surface Green's function, so the near field is
  Hertzian and the far field is the patch's own. Partial receivers are allowed.
  Every refusal has a named status in `lastTick.passiveContact[hand]`. Revision
  3 dropped those cases silently.
* **Holds.** The Frazier hold stiffness is the flat-punch value
  k = 2aE/(1 − ν²) with mouth radius a = 0.9588 mm. Other holds keep the shared
  per-cell spring. The 3 mm drive clamp is removed; `maxForceN / k` caps the
  drive.
* **Strain consequences.** An exposure ledger tracks peak principal strains
  and, for each retained cell, a dose: strain-seconds above 0.21 in
  compression or maximum shear, the Bain and Meaney 2000 morphological
  threshold. A dose above 0.05 strain-seconds is a contusion. A held patch
  tears when the larger of its elements' tensile strain and the nominal mouth
  stress divided by E exceeds 0.34, the upper end of the same study's range.
  Guarded mode refuses with `MECHANICAL_STRAIN_CONTUSION` or
  `MECHANICAL_TENSILE_STRAIN`. Injury mode records an avulsion and releases the
  hold with reason `tissue-tensile-limit`. These thresholds come from
  white-matter axon studies and are assumed here.
* **Coupling seam and transport.** Vessels and membranes can join the same
  solve as auxiliary blocks with penalty ties to Hex8 points; see
  `surgical_mechanics_coupling.py`. A tie is released with reason
  `host-absent` or `host-emptied`, and its stiffness scales with the retained
  fraction of its element. `displacement_at` and `node_field` publish the one
  Hex8 map that pial vertices, cut sub-samples and embedded nodes share.
  Revision 4 uses global element and node ids, so an id names the same element
  after re-centring.

The controls (rigid modes, uniaxial stress, shear, confined compression at
0.499, relaxation, Hertz and size invariance) are listed in the
[validation contract](tissue-mechanics-validation.md#controls-of-the-engines-local-hex8-patch-revision-4-december-3-2026).
With c = 1.5, a 0.1 mm point indentation of a quarter half-space with
half-widths 6, 9 and 12 mm gave reactions within 0.43 % of each other.
Surface displacement at r = 4 mm was within 3.8 % of a 24 mm box. The
same set-up with c = 1 gave 18.5 % at 6 mm.

**Registered full-head comparison.** Both revisions were run from the same
CTRL_1277 checkpoints, with revision 4 replacing the patch at the same centre.

* **Frazier draws.** The second 0.25 mm Frazier draw gave a 0.60 mN reaction
  under revision 4 and 3.00 mN under revision 3. The held patch moved 163 µm
  and 377 µm.
* **Recovery after release.** After 1 s, revision 4 kept 1.7 µm at 2 mm.
  Revision 3 returned to its 36 µm posture field.
* **Patch size.** A 0.149 mm passive CUSA indentation gave 0.1368, 0.1373 and
  0.1374 mN at half-widths 6, 9 and 12 mm under revision 4. Revision 3 gave
  1.378, 0.987 and 0.842 mN.
* **Tick cost.** At 6 mm the revision-4 hex tick cost 4–10 ms in the grip and
  17 ms while holding a contact, plus 182 ms once for the contact
  calibration. At 9 and 12 mm it cost 33–95 ms.
* **Status and strain.** Every action was accepted and no node was stopped by
  admission. No strain consequence fired.

The table, the sensitivity and the injury accounting are in the
[revision 4 result](../artifacts/hex8-revision4/RESULT.md).

**Limits.** Revision 4 does not model inertia, CSF pressure, mechanics of the
whole brain, friction, adhesion or tool–tissue suction beyond the hold spring.
It has no fracture mechanics beyond the hold tear rule. The patch is still a
local box. The material values are population estimates with wide spread. The
tear and contusion thresholds are borrowed from axonal-injury studies.
Nothing here is validated against surgical force or displacement measurements.

### Persistent tissue state and sub-cell force separation (Hex8 revision 4 options)

Two opt-in keys of the revision-4 `tissueMechanics` declaration
(`src/resectionlab/surgical_tissue_mechanics_v4.py`). Absent keys keep the
revision-4 law, its state and its state ids (recorded ids from `1bc76835` are
reproduced by `tests/test_surgical_tissue_persistence.py::test_absent_keys_reproduce_the_recorded_revision4_state_ids`).

#### `persistenceRevision: 1`: the world outside the box persists

**Law.** When the patch box moves, every element that leaves it is stored in a
dormant store (`tissueMechanicsV3.persistence.buckets`) keyed by its global
element id (the source-grid block: material identity), with the simulated time
it went dormant, its corner displacement, both Prony branch memories and the
published displacement of its cells. Its `deformation` entries stay, so contact,
occupancy and the renderer see the deformed tissue. Per-cell strain exposure
(dose, contusion, tears) was already keyed by cell and is unaffected.

While dormant the tissue is unloaded and relaxes by the patch's own two-branch
solid. With zero stress the memories obey
`dq_i/dt = (e - q_i)/tau_i`, `e = sum_j r_j q_j / (1 + sum_j r_j)`
(`r = [1, 0.5]`, `tau = [0.3 s, 20 s]`). Its exact propagator is applied in
closed form (`free_recovery`, symmetric eigen-decomposition; free-recovery
retardation rates −2.0 /s and −0.033 /s, i.e. about 0.5 s and 30 s). The
displacement of a record scales with the elastic strain its memories sustain,
projected on its value at dormancy: `f(t) = sum_m a_m exp(l_m t)`, `f(0) = 1`
(a record with no sustained strain follows the slow mode). On re-entry the
element's history is the record propagated to the current tick (zero elapsed
time returns the stored values exactly), and the solve starts from it.

The far-field support of a box face is a Robin transmission condition toward
the displacement trace of the dormant tissue just outside it (mean stored corner
value of the dormant elements sharing the node, at their current `f(t)`); with no
dormant neighbour it is the revision-4 support.

**Holds.** A retained hold is never dormant. Re-centring under persistence moves
the box as far toward the load centroid as keeps every held cell one element
inside (`recentre: 'recentred-toward-hold'`), then reports `blocked-by-hold`.
A hold in region A and a working tool in region B are both simulated only if
they fit in one box (choose the half-width accordingly); otherwise the tool in B
acts outside the patch, as in revision 4.

**Cadence and bounds.** Records younger than `youngSeconds` (5 fast free-recovery
times, 2.5 s; fast term then < 1 %) are republished every tick; older records
once per simulated second, in a slice chosen by element id (no tick scans the
store). A record whose displacement and memories are all below
`floorMm = 1e-6` mm is pruned with its cells (numerical floor, not a physical
threshold). The slow mode takes about 330 s to bring 0.05 mm below the floor, so
the store holds at most the tissue visited in the last ~5–6 minutes.
`lastTick.persistence` reports left/entered/dropped/refreshed/pruned counts,
dormant elements and cells, and `dormantFloatsPerMm3` (76 at 1 mm elements:
72 history values plus 4 per published cell).

**Parameters and provenance.** Prony ratios and times: assumed-research (as
revision 4). `floorMm`, `youngSeconds`, `refreshSeconds`: numerical. The
free-recovery law is the declared solid, not a new material parameter.

**Controls** (generated scene, half-width 4 mm, suction pull 4 s, release, a
dissector carried from x = 11 to x = 3 and back, one world tick per step):

| quantity | revision 4 (moving box) | persistence 1 | fixed box control |
| --- | --- | --- | --- |
| region A max displacement, tool at x = 3 | 0 (snapped to rest) | 4.6e-3 mm | 4.4e-3 mm |
| region A max displacement on return | 2.1e-7 mm | 3.33e-3 mm (+4 %) | 3.20e-3 mm |
| max branch memory on return | 2.7e-6 | 2.07e-3 | 2.07e-3 |

With the suction hold retained in A while the dissector travels to x = 3 and
back along y = 18, region C (x = 16–17) leaves and re-enters: on return its
maximum is within 10 % of the fixed box, median ratio 1.01; hold reaction within
5 %. Dormant memories match `expm(A t)` to 1e-10; snapshot, restore without
checkpoint (replay), preview and continued steps reproduce the state id.

**Limits.** Dormant tissue is treated as unloaded: tissue just outside a box that
still carries load (next to a hold) relaxes faster while dormant than it would
(region C at 77 % of the fixed box while away, recovered on return). The Robin
transmission omits the neighbour's traction trace; immediately after a box move
under sustained load it overestimates displacement near the face (up to +24 %
measured, settling within the return tolerance). The published displacement of
a record scales as one factor; it is exact in the slow mode and approximate
while the fast mode mixes. A cell removed by another writer while its element is
dormant keeps its published entry until the element re-enters or is pruned.

**Store contract for state digests and transition copies.** In
`tissueMechanicsV3.persistence.buckets` (name -> bucket dict, str(gid) -> record):
a bucket dict bound in the store is never mutated in place; any change binds a
new dict under the same name (copy-on-write, at most once per bucket per
transfer or refresh). Records, and everything inside them, are never mutated
after creation; moving a record between buckets moves the same object. An
engine may therefore share bucket objects between a committed state and its
transition candidate and cache a bucket's canonical bytes by object identity
while it holds the object (as for the append-only ledgers). Per tick at most
the young bucket, the buckets that receive aged-out young records, and the
cadence bucket that prunes are rebound; the others keep identity and bytes.
Snapshot and restore give new objects (a cache miss, never a wrong hit).

#### On the real prepared field through the persistent episode (December 13)

`tests/test_surgical_episode_persistence.py` drives the PTNT_9458 prepared start
(`cusa-standoff.ressectionlab`, stepping revision 3) with EpisodeLoop goals only.
The real-field cases are skipped without the package; a reduced generated-coupon case always runs.
Site A is the registered pial site. Site B is registered pia in the dural opening,
14.1 mm away. The 12 mm box (half width 6 mm, 2 cells per element) at B holds
none of A's band. The start also declares `brainShiftV1`: a 5 mm sag along
gravity that settles in six 10 s levels. So the cortex sinks while a user works,
and every return is aimed at A's shifted position.

The start of December 12 (configuration `50f924e2…`) declares revision 4 **without** `persistenceRevision`, as the
integrated configuration then did (since the evening of December 13 the configuration declares it and the Sandbox start
is prepared under it: see below). What a user leaves at A after working at B and idling 5 s on that start:

| state at A | as declared | with `persistenceRevision: 1` (counterfactual fork) |
| --- | --- | --- |
| removal-field sub-samples per cell, emptied and removed cells, material wall rows, injury cells | byte-equal | byte-equal |
| posed position | moves only by brain-shift settling (1 level, 0.97 mm along gravity) | same |
| a further cut | same depth: 7 new sub-samples (cavity kept); 2 mm deeper: 549 | same |
| released retractor indentation (0.20 mm when released, max \|z\| 0.46) | **dropped** when the withdrawing tool drags the box away: 0 history, 0 displacement at A from then on | 133 elements dormant at leave; 7.1e-3 mm at leave, 4.05e-3 mm 16.9 s later (ratio 0.57 = exp(−16.9/30), the slow mode); 56 restored on return (max \|u\| 5.5e-3, \|z\| 1.3e-2 mm) |
| retained retractor hold (other hand: CUSA, Frazier, CUSA, B, pause, idle) | kept, record unchanged; the box stays pinned on the hold and B is cut outside it; held deflection 1.377 mm max, mean 0.8774 → 0.8774 mm; a cut beside it removes 453 sub-samples with the hold, 535 released | — |
| liquid | ledger closes at every check (in = out + held, 0 conservation violations); the 0.17 mm³ irrigant left in A's cavity spills within 2.6 s and is booked as `spilledQ` | — |

**The deficiency (declared state).** Without persistence, mechanical history
outside the box is discarded. `recentre` (`surgical_tissue_mechanics_v4.py`
`recentre`) follows the load centroid, and an inserted tip near tissue counts
toward it, so a tool withdrawing from A pulls the box outward. `_publish` then
deletes the old box's displacements (the `del deformation[...]` loop) and
rewrites `history` from the new box's rows alone, which drops corner offsets and
both Prony memories. The user sees an indented or retracted surface snap back to
rest as the tool leaves. Cavities, walls, injury and fluid are unaffected; they
live in source-frame ledgers. The existing `persistenceRevision: 1` keeps that
history, but declaring it changes the configuration digest and the scene and
state ids of the prepared start, so it is a preparation decision.

**Idle and growth.** 30 s with nothing pressed runs exactly 1,200 ticks (no rest: the shift settles until 60 s and
the vessel and fluid fields change every second); removal, mechanics, injury, holds and slots rest; the run replays
cold to the same ids. Five A → B → A revisits and a six-site walk keep the history store empty, add about 50
recorded actions per revisit, and keep receipts under 0.7 kB. Peak RSS grows 1.11 → 1.17 GB and then stays flat. The
dwell cost at A follows A's own cavity: 24 ms per tick at 2 mm deep, 100 ms at 6 mm. A fresh site costs
40–70 ms per tick at every shift level. The live loop keeps one row per tick for the episode's life, about
0.5 kB pickled, so about 1.3 MB per simulated minute.

**Not covered there.** On this field an active Frazier takes no suction grip:
the stock-aperture acquisition finds no owner on uncut cortex or in a CUSA cavity.
So a suction grip cannot be carried across regions. The membrane-forceps hold on
the dural flap is byte-equal through the other hand's tool exchanges, a pause and
resume, and 10 s of idle.

**The Sandbox start under persistence revision 1 and tube contact revision 2 (December 13, evening).** The integrated
configuration now declares `persistenceRevision: 1` and `tubeContactRevision: 2` (digest `feeab3f6…`), and the
PTNT_9458 corridor-1 start was prepared again by the same path (`rehearse_host_glioma.py prepared-start`, stepping
revision 3 at 40 Hz): `testcases/outputs/sandbox-20261213/world/ptnt9458-corridor-1/` (local data; copy on the drive
under `qc/sandbox-20261213/world/`), state `sha256:f3c6f54a…`, the same scene, declaration state, stand-off and site as
the start of December 12. Its 12 recorded ids replay equal from source, it opens warm in 4.9 s (median of 3, exact cache
hit), save and reopen give the same id and the same next action, 120 s of idle is accepted, and the app's prepared-field
route recognises it (`prepared_exposure_assumed`). The tests find it through `tests/sandbox_start.py`
(`RESECTIONLAB_SANDBOX_START` overrides; the start of December 12 when it is absent).

Later that day revision 2 was amended (a vessel estimate is compliant, dose-booking contact for a blunt switched-off
instrument; [the law](#revision-2-switched-off-blunt-instruments-stop-at-contact-tubecontactrevision-2-december-13)),
and the start was prepared again by the same command into the same folder (the earlier files are kept in its
`previous-20261213-evening/`): state `sha256:9c996431…`, the same configuration digest and declaration state
(`sha256:8c658b95…`). Its 12 ids replay equal from source, save and reopen give the same id and the same next action,
120 s of idle is accepted, the declarations read back, the route is `prepared_exposure_assumed`, and it opens warm in
4.8 s (median of 3, all warm, all ids equal). After the `appliedCusa` amendment that night it was prepared and
qualified again (state `sha256:9a1ffd57…`; [the amendment](#revision-2-switched-off-blunt-instruments-stop-at-contact-tubecontactrevision-2-december-13)).

On it P2 **holds on the start itself**: the retractor's indentation at A (0.047 mm released) goes dormant when the box
follows the withdrawing tool (69 of A's elements in the store at leave, 4.8e-5 mm published near A), relaxes by the
slow free-recovery mode while the hand works at B (ratio 0.49 over 17.7 s; `exp(-t/30)` gives 0.55) and re-enters the
patch on return (77 history elements, max |z| 2.7e-4 mm). The magnitudes are smaller than on December 12 because the
retractor no longer tears 0.5 mm into the cortex: it indents to the contact limit. The scripts changed with the law,
not the persistence claims: on this field a vein estimate lies 1.5-5.5 mm above the registered pia at A, A2, H and the
former B, so the retractor, the left hand's hold and B use the vein-free registered sites nearest them, and the
switched-off CUSA is brought to 0.5 mm above A before it is switched on (resting on the cortex it would first aspirate
the tissue pressed into its face band). Under persistence the box may move toward a retained hold, and dormant tissue
keeps relaxing during idle (`tissueMechanicsV3` and `deformation` change every second while nothing is pressed).
The other properties hold on this start: P1 cavity at A 599 sub-samples, at B 286, the same stroke on return removes
16 and a deeper one 704; P3 the left retractor's hold record is unchanged through the CUSA at A, the Frazier, the CUSA
at B, a pause and 5 s idle, its mean held deflection 0.442 → 0.449 mm (the box moved once toward the hold), and a cut
beside it removes 39 sub-samples held and 58 released; the membrane-forceps hold on the dural flap is byte-equal; P4
1,200 ticks in 30 s idle, 0 fluid conservation violations, cold replay equal; P5 the ledger closes; P6 the live loop's
retained rows plateau at 1.32 MB (from 3,336 ticks on; `EpisodeLoop.rows` keeps the newest minute with exact running
aggregates) and peak RSS stays at 964 MB over five revisits, while the CUSA's per-tick cost at A grows with its cavity
(52 → 284 ms). A reset after a script that leaves 76 dormant elements restores the start's empty store and the same
script gives the same 28 commit ids (`tests/test_surgical_episode_pause_reset.py`).

#### `fractureRevision: 1`, part 1: a divided bridge carries no force

**Law.** Each Hex8 block is split into pieces, the 6-connected components of its
retained sub-samples (`(s n)^3` per block; `n` from the removal field), where
two sub-samples across a cut cell face are not connected. Each piece is its own
element with its own eight corners. Pieces of neighbouring blocks share the four
nodes of their common face only when at least `minimumLigamentSubSamplePairs`
(= 1) facing sub-sample pairs are retained on both sides and not cut. Corner or
edge contact never links. The same rule decides far-field support of a box face
and sliding support against bone or dura, per piece. A piece's moduli are its
mean full-tissue modulus times its stiffness fraction: per axis, extent fraction
times the harmonic mean of the retained area fraction of its slabs across that
axis, minimum over the axes. It equals the volume fraction for a slab and is
never above it. Piece history is keyed `gid:anchor` (lowest sub-sample index);
a new piece inherits the previous piece whose anchor it holds (exact at a split).
A cell holding sub-samples of two pieces is owned by the piece with most of them.

**Parameters.** `minimumLigamentSubSamplePairs = 1`: numerical floor, the
resolution of the removal field (one sub-sample face, (h/n)^2 = 0.0625 mm² at
1 mm, n = 4). No physical ligament strength is modelled: a thin bridge carries
load by its section until it is cut; ligament tearing is UNKNOWN (unit 3).

**Controls** (generated scene, plane x = 12 divided between grip and far side,
sub-sample layers 1–2 of 4 removed in every cell):

| far side (11, 14, 9) | intact | revision 4 | fracture 1 |
| --- | --- | --- | --- |
| s = 1, sub-cell division | 1.413e-2 mm | 1.403e-2 mm (99 %) | 0 |
| s = 2, sub-cell division | 1.400e-2 mm | 1.458e-2 mm | 0 |
| whole-cell division |: | 0 | 0, identical deformation |

A single bridging cell transmits load ordered by section: whole cell > sheet one
sub-sample thick (stiffness fraction 0.4, volume 0.625) > single column (4/34);
revision 4's volume scaling transmits more through the same sheet. Patch-size
control (half-width 4 vs 6 mm, same pull): hold reaction differs 2.6 % intact
and 5.6 % divided (test tolerance 7 %); held displacement 12 % and 20 % (25 %).
The keyed sparse LU is reused while the topology is unchanged (0 new factors
over 10 ticks) and renewed once when a division appears.

**Limits.** The cell-level ledgers (`deformation`, holds, contact rows) stay one
value per cell: the minority piece of a split cell moves with its majority
piece in those views. Components without support are still held and counted
in `floatingNodes` under revision 1; revision 2 makes them fragments.

**Cut-boundary transport with pieces.** `cutBoundaryRevision` may be declared
with `fractureRevision` (the refusal of the first version is removed). The
transport maps a cell to the piece holding most of its sub-samples, and a point
to the piece holding the sub-sample that contains it (on a sub-sample face it
looks at both sides; in a removed gap it keeps the cell's piece, never
extrapolating across the gap). Element ids stay integers: the global id of a
whole block, `-(gid * m^3 + anchor + 1)` for a piece; the view then carries
`pieceIndexBase = m^3`. Without `fractureRevision` the transport, its view and
every state id are unchanged.

#### `fractureRevision: 2`: fragments, debris, aspiration and tears

Revision 2 includes revision 1 and adds, recorded in `tissueMechanicsV3.fracture`:

**Fragments.** After each build, a component of the piece graph with no far-field,
sliding, hold or coupled-host support becomes a fragment record: stable id
`frag-<k>:<lowest piece key>`, its sub-sample words per cell, volume, regions,
tumour volume, tract memberships (UNKNOWN without functional mapping), cause
(`separation` with the responsible hand, or `tear` with its slot and cause),
action index, simulated and world time, and its frozen rigid displacement
(the volume-weighted mean of its element corners at detachment). Its
sub-samples leave the elastic patch, so no node is held; cells wholly detached
keep their published displacement. A component still held by a tool or tied to
a coupled structure is not detached (it stays held, as before).

**Gravity support (assumed-research).** With a declared patient position, a
fragment rests when retained material (not fluid) or a resting fragment lies
one sub-sample below one of its sub-samples along gravity and the frozen gap
there is at most one sub-sample (fixed point over fragments). Unsupported
fragments are listed in `lastTick.fragments.unsupportedFrozen`; without a
position the support is UNKNOWN (`gravityUnknown`). **Settling is not
simulated**: a lattice-exact rigid translation is not expressible because the
material ledgers are subtractive (removed cells, removed sub-samples) and cannot
place material into void cells, and the cell displacement ledger carries one
value per cell, so a sub-cell fragment cannot move apart from the retained
piece of its cell. Fragments stay frozen and are reported.

**Debris.** `debrisThresholdMm3 = 0.5` (assumed-research) is declared in the
state with its provenance; a fragment at or below it is `debris`, else a
`free-body`.

**Aspiration (assumed-research).** An active Frazier with no hold aspirates any
fragment within its contact radius before gripping. A fragment that holds all
remaining material of each of its cells leaves through the whole-cell removal
ledger (the removal field reconciles those cells at the end of the step). A
fragment that shares a cell with retained tissue needs sub-sample removal in
the removal field, which is not available: it stays, and
`fragment_aspiration_blocked` (`FRAGMENT_SHARES_A_CELL_WITH_RETAINED_TISSUE`)
is recorded once.

**Conservation.** In sub-samples, exactly: detached = live fragments +
aspirated + removed by another mechanism (CUSA carving a fragment, whole-cell
removal), checked by `check_fragment_conservation`.

**Tears.** A strain tear at a hold and a suction over-force release (injury
mode) keep their injury records and, under revision 2, cut every face between
the torn patch and retained tissue in the shared `cutEdges` ledger
(assumed-research). The next tick detaches the patch as a fragment.

| control (generated scene, 9-cell suction patch) | strain tear | suction over-force (aspiration 0.008) |
| --- | --- | --- |
| load through the patch at the tear | 1.00 mN | 0.73 mN |
| load after the tear | 0 (released, patch detached, no links) | 0 |
| cut faces written | 21 | 21 |
| patch / surrounding ring, 0.6 s later, revision 4 | 3.2e-3 / 1.44e-3 mm | 3.5e-3 / 1.56e-3 mm |
| patch / surrounding ring, 0.6 s later, revision 2 | 0.118 / 1.43e-3 mm | 0.093 / 1.55e-3 mm |

Without revision 2 the released patch relaxes back with its neighbours; with it
the patch keeps its detached place while the ring relaxes, and contact, the cut
transport and the removal field (which read the cut ledger, the transport
owners and the published displacement) see the separated surface.

**Limits.** Fragments do not move (no settling, no rigid-body dynamics). Sub-cell
fragments are not shown separately in the cell displacement ledger. Ligament
strength is not modelled.

**Aspiration of a fragment that shares a cell with retained tissue.**
- The suction takes such a fragment through the removal field's exact sub-sample removal (`remove_sub_samples`):
  - only the fragment's own sub-samples leave;
  - the retained sub-samples of the same cells stay;
  - a cell the fragment empties joins the removed ledger.
- The aspirated row records `route: 'sub-samples'`, `sharedCells` and `emptiedCells`.
- The fragment ledger (detached = live + aspirated + removed by another mechanism) and the removal-field ledgers (`removedSubSamples`, `removedByLabel`, `removedByTract`) both move by exactly the fragment's sub-samples.
- Without a declared removal field there is no sub-sample ledger. The fragment then stays, and `fragment_aspiration_blocked` is recorded once.
- Generated control: a bridge layer of one surface cell is carved, leaving a 2 × 2 × 2 sub-sample island on the retained wall layer. The Frazier takes exactly the 8 island sub-samples, the wall's 16 stay bit for bit, and the cell stays in the field. Restore and replay from the carved checkpoint reproduce every state id.
- The CUSA aperture uses the same entry (`aspirate_fragments(engine, slot, aperture centre, inner radius)`). It is wired only where the CUSA's owner calls it.

#### Per-tick cost (generated scene, mean ms; hex tick / whole one-tick step)

| configuration | static hold, hex tick | carried tool, hex tick | carried tool, whole step |
| --- | --- | --- | --- |
| HEAD 1bc76835 | 11.4 | 8.8 | 22.5 |
| keys absent | 11.2 | 8.8 | 22.4 |
| fixed-box control (`recentre: false`) | 11.3 | 10.3 | 33.7 |
| persistence 1 | 11.2 | 12.5–13.5 | 44–50 |
| fracture 1, intact | 11.3 | 10.0–10.5 | 22.6–23.0 |
| fracture 1, divided plane | 11.3 | 4.1–4.9 | 6.9–7.8 |

The persistence step cost above the fixed-box control is mostly the engine's
state digest of the larger state (about 71 chunk digests per step), not the
dormant bookkeeping (refresh and anchor about 1 ms per tick).

#### What loads the revision-4 patch, and the solve report (December 10)

Under the integrated declarations the patch is loaded only by:

| source | loads the patch? | how |
| --- | --- | --- |
| Frazier hold and pull (suction traction) | yes | hold springs toward the hold target |
| passive dissector cap (`passiveContactRevision: 1`) | yes | compliant Hertz/finite-element contact rows |
| embedded vessels and membranes (coupling seam) | yes, when the structure itself is loaded (a tool on a vessel wall) | coupled blocks and ties |
| persistence face anchor | yes, when dormant tissue outside the box is displaced | Robin anchor |
| existing deformation or Prony memory | yes | re-equilibrated every tick, on the current topology |
| active CUSA at the wall | **no** | removal, plus a kinematic refusal (`RETAINED_TISSUE_COLLISION`) |
| inactive CUSA (contact revision 1) | **no** | proximity refusal |
| Frazier contact revision 1 | **no** | clearance test of the mouth against the transported wall |
| gravity | **no** | revision 3 added tissue weight; revision 4 does not |
| fluid | **no** | fluid laws fill the cavity but exert no pressure on the patch |

When none of the loads is present and the patch has no history, the tick does not
solve (`solution = start`) and reports 0 iterations. A CUSA carving tissue that
carries no load therefore produces no deformation. Generated reproduction
(20 × 20 × 16 slab, hw 4, s = 1): an active CUSA removed 48 sub-samples, the
patch made 0 solver calls, and the maximum displacement stayed 0, with and
without the integrated set. When the patch is already loaded (a Frazier pull 4 mm
away), the same cut is re-solved on the new topology in the same tick, so the
solve does not wait for a new load. It made 92 PCG iterations in 12 solves, against
42 in 6 without the cut, the hold force fell from 0.2880 to 0.2871 mN, and the
displacement near the cut rose from 8.88e-3 to 8.92e-3 mm.

**Solve report.** The `iterations` field was correct: it counts PCG iterations of
the main solve, summed over admission rounds. It did not say whether a solve ran,
and it left out the compliance solves of passive contact. Each tick now gives
`{status: solved | skipped-unloaded | no-retained-tissue, pcgIterations,
mainSolves, contactSolves, contactPcgIterations, loads{holdSprings, faceAnchor,
coupledStructures, passiveContacts, history}}`:
- on the engine as `engine._hex8_solve_report`, which is not hashed and does not change any state id;
- in `lastTick.solve` under `multiPatchRevision: 1`.

**Limit (for the guide).** Carving tissue that carries no load produces no
deformation, because revision 4 applies neither gravity, fluid pressure nor in
vivo prestress to the patch, and the CUSA removes material without pushing on
it. The release of self-weight or prestress at a new cavity wall is therefore not
simulated: brain shift from resection alone is absent, not zero by measurement.
It stays unimplemented because its inputs are UNKNOWN: the effective body force
(buoyant in CSF or drained), the in vivo prestress from intracranial pressure
and mass effect, and whether a local box captures the whole-brain far field.

**Smallest honest law for carving, not implemented: self-weight release.** Take the
imaged configuration as the equilibrium under effective weight, with the
supports. In the linear regime the displacement after a cut is

    u = K_cut⁻¹ f_g(cut) − K_ref⁻¹ f_g(ref)

that is, the sag of the current geometry minus the sag of the imaged geometry, in
the same box. It is zero with no removal and does not move the imaging state.
The cost is one extra solve per box placement and per topology change, and it
needs a declared posture.

What is UNKNOWN:
- the effective body force. Submerged tissue in CSF carries about (1.04 − 1.007)/1.04 ≈ 3 % of its weight; in a drained cavity it carries the full weight. Which applies depends on a fluid state that no model gives the patch.
- in vivo prestress: ICP and tumour mass effect.
- whether a 4 mm Robin-supported box captures the far field of whole-brain sag.
- the time course.

The scale for a 4 mm region at μ ≈ 1 kPa is ρgL²/μ ≈ 0.16 mm at full weight and
about 5 µm when buoyant. This is an estimate, not a measurement.

#### `multiPatchRevision: 1`: two resident patches

(Requires `persistenceRevision: 1` and `recentre` not false.)

**Patches.**
- The primary patch (the box of the state) is pinned by the retained holds inside it.
- Every other hold, and every inserted tool tip near retained tissue that is not holding, is the working load of a second patch. The second patch has the declared size and follows that load with the same inner-half hysteresis as the single box.
- The second patch lives in `multiPatch.secondary`, with its own box, history and `lastTick`.
- Each tick the primary is solved first, then the second patch.

**Exchange.** There is no implicit coupling between the patches. Each box face is the persistence Robin anchor toward the displacement trace of the tissue just outside it:
- a dormant record, or
- under this revision, the other patch's last published corner trace (one solve lagged).

With half-width 4 at s = 1, two patches that touch are always merged. In practice they therefore exchange only through dormant traces.

**Merge, split and role exchange.**
- When the hold box and the tool box touch and their bounding box fits the element budget, they become one box.
- When the tool leaves that box, it splits again.
- A box keeps its place when its role changes: a released Frazier left at the tissue keeps its patch, and the remaining grip becomes primary.
- Histories move between patches and the dormant store by global element id and are never recomputed. A test checks this at every rearrangement: each entry is unchanged in its new patch, or stored dormant at age 0.

**Primary patch only.** Coupled structures (vessel and membrane blocks), the cut-boundary transport, `node_field` and `displacement_at` stay on the primary patch.

**Not simulated.** Tissue between split patches is not simulated. It shows its dormant trace or no displacement. The large box gives 1.6e-2 mm at the midpoint, where two patches show 0.

**Controls.** Generated slab 40 × 24 × 18, tissue z ≥ 8. Frazier grips at x = 12 and x = 23 mm, pulled to z = 6.1. The reference is one fixed box, half-width 8, s = 1.

| quantity | two patches (hw 4) | one large box | difference |
| --- | --- | --- | --- |
| left grip reaction | 0.2857 mN | 0.2793 mN | +2.3 % |
| right grip reaction | 0.2927 mN | 0.2905 mN | +0.8 % |
| displacement at the left grip | 4.57e-2 mm | 4.76e-2 mm | −4.1 % |
| displacement at the right grip | 4.23e-2 mm | 4.40e-2 mm | −3.8 % |
| left released, Frazier still there, 0.1 s | 1.06e-2 mm | 1.37e-2 mm | −22 % |
| right reaction then | 0.2913 mN | 0.2919 mN | −0.2 % |
| left withdrawn, 1.2 s (region dormant) | 1.83e-3 mm | 3.70e-3 mm | −51 % of residual, 4 % of peak |
| right reaction then | 0.2853 mN | 0.2846 mN | +0.2 % |

Dormant tissue recovers freely. It misses the far field of the remaining grip and its neighbours' resistance, so released, unloaded tissue relaxes faster than in the solved box.

**Tool travel.** A dissector travels from x = 23 to the hold and back, 1.5 mm above the tissue. The arrangement goes split → merged (x = 19…16) → single (x = 15, 14) → merged → split (x ≥ 21).

| at the end, against a dissector that stayed at x = 23 | travel | stayed |
| --- | --- | --- |
| left reaction | 0.2793 mN | 0.2861 mN (−2.4 %) |
| displacement at the grip | 4.83e-2 mm | 4.55e-2 mm (+6 %) |

The difference is the time spent in the larger, more compliant merged box. No history was lost.

**Cost per tick (median hex tick / whole step per tick, ms).**

| configuration | hex tick | whole step per tick |
| --- | --- | --- |
| one hold, hw 4 | 10.5 | 13.8 |
| persistence only | 10.6 | 13.4 |
| two patches, split | 22.2 | 28.2 |
| merged (768 elements) | 31.0 | 44.5 |

**Refusals.**
- `INVALID_TISSUE_MULTI_PATCH_REVISION`.
- `TISSUE_MULTI_PATCH_REQUIRES_PERSISTENCE_AND_RECENTRE`.
- `TISSUE_MULTI_PATCH_HOLDS_DO_NOT_FIT_ONE_PATCH`, raised in a tick when the pinned holds cannot fit one base box with a one-element margin.

#### Shared vessel membership after brain shift

Declare `tissueMechanics.shiftMembershipRevision: 1` with Hex8 revision 4
to retain existing vessel memberships when the patch moves. The shift raster
can assign two source cells to the same destination. A local displacement may
then be published for just one source because the other lies outside the patch.
If the local claim still names that destination, revision 1 admits it only
when the active shift map already lists the claiming source there. Membership
and raster-label precedence are resolved in the usual order.

A claim of a new destination occupied by vessel, or of a destination occupied
by another non-soft material such as bone or dura, raises
`DISPLACEMENT_COLLISION`. The engine records the integer revision in the
mechanics declaration and rejects other values with
`INVALID_SHIFT_MEMBERSHIP_REVISION`. An absent declaration selects the archived
collision rule. The archived-control test and opt-in case exercise the same
[shifted occupancy seam](../src/resectionlab/surgical_brain_shift.py).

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
ordinary fluid suction stays available. [Action and contact contract](surgical-toolbox-api.md#opt-in-selective-cusa-and-suction-traction)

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

### One material boundary and one transport (removal field revision 2)

Without a new declaration, material has two definitions. Away from cuts it is
the registered pia. Near cuts it is 1 mm cell boxes and their sub-cubes, and
pial faces within 2.5 mm plus the shift bound of an edit are untrusted. A
cortex box can extend up to about 0.4 mm beyond the pia. Pial vertices move
by a trilinear blend of cell displacements in which removed cells contribute
zero, while the cut wall moves through each owner's Hex8 element.

Removal field revision 2 with `materialBoundary: 'pia-clipped-v1'` defines
material once. It is the pial-region labels inside the rest pia, per
sub-sample, as `phi = min(phi_uncut, phi_pia)`. Collision, CUSA removal,
ownership, conservation and the viewer's surface all read this field. Every
capsule contact uses it instead of the pial trust band and exterior
witnesses. Inside the cut-boundary patch each pial vertex is bound to the
Hex8 element of its containing retained owner, or the nearest retained
neighbour. That element map moves the material sub-samples too. Removed and
exterior cells never enter the binding. Outside the patch the ordinary
projection applies. The tissue mechanics module is unchanged; the binding
reads its published owner map (`cut_transport`, `_corner_weights`). The law,
its parameters and the measurements are in
[the CUSA contact model](cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2).

The experimental revision-4 declaration `tissueMechanics.backgroundShiftRevision: 1`
requires a registered pia and material cut transport. It samples the scenario
on a fixed lattice aligned with the Hex8 nodes. A vertex keeps the same
trilinear background when the local patch moves. A retained piece adds its
local displacement. A void has no local contribution. The passive dissector
uses that piece's local corner weights. The physical wall currently uses
the Python map for this declaration. Native polytope mapping reports the
`background-shift-polytope-map` fallback. Recordings without this declaration
keep their original interpolation. To check the batched projection against
the original sort of lattice triplets, use
`RESECTIONLAB_REFERENCE_PATHS=hex-background-shift-projection`.
The discrete scenario still evolves in
steps. This option does not establish boundary accuracy or real-time speed.

### Passive dissector indentation on registered pia

The optional `tissueMechanics.passiveContactRevision: 1` uses the stock
dissector's rounded 0.48 mm distal cap and the posed, registered source pial
triangles shared with Rehearse. A shallow, exterior-sided witness on supported
intact pia defines a unilateral normal constraint. Barycentric weights and the
existing pial and Hex8 interpolation transfer the reaction by virtual work.
The local corotational tangent and Maxwell branch determine the force. The
normal reaction can push and cannot pull. Source ownership, tool geometry and
the existing motion, shaft, protected-structure and injury guards remain
authoritative. Active application, cut joins, folded or unsupported triangles,
and protected or absent local receivers supply no passive load.
[Sandia frictionless contact formulation](https://www.sandia.gov/files/sierra/SM_Theory_5_24/main/contact.html)

In the registered CTRL_1277 replay, a checked 0.113 mm normal deficit at the
blunt cap displaced the displayed pial triangle by up to 0.116 mm. Of 718
retained source owners, 172 moved more than 0.01 mm. At fixed tool pose the
modeled reaction fell from 1.378 to 1.085 mN over the 0.30 s hold. The reaction
went to zero on release. The pial residual was 0.0180 mm after release and
0.00371 mm after another 0.60 s. The preceding law yielded zero incremental
displacement on the same poses and timings. The clear approach preserved the
entire injury ledger. Both histories recorded the same 3.0 mm³ contusion on
withdrawal, the same subthreshold contact history and no extra laceration or
cut removal. Every action, preview and Hex increment passed. These are
research model outputs without measured patient forces or an injury
calibration.

Matched native microscope captures hold the same 12 mm field, camera, and
tool pose. The cap and surrounding cortex are legible, though the loaded
surface change is subtle at this scale. The recovered view shows the
withdrawal contusion recorded by both laws. The red injury overlay is
separate from the geometric displacement. The evidence index includes the
native field pairs and the default-off setup at both supported window sizes.

The matched load, hold and release comparison kept the original Hex8 history
on common nodes, extended the shell at rest and ran a time-matched unloaded
twin at each width. The 6 mm cold replay matched all four saved phase state
IDs. Every public action and continuum increment was admitted at every width.
The same 718 source cells were used for the common-field comparison.

| Local half-width | Indentation reaction | Held reaction | Indentation contribution to pial motion | Pial residual after 0.60 s |
| --- | ---: | ---: | ---: | ---: |
| 6 mm | 1.378 mN | 1.085 mN | 0.1162 mm | 0.00371 mm |
| 8 mm | 1.167 mN | 0.914 mN | 0.1052 mm | 0.00332 mm |
| 10 mm | 0.987 mN | 0.766 mN | 0.0923 mm | 0.00287 mm |
| 12 mm | 0.842 mN | 0.646 mN | 0.0801 mm | 0.00245 mm |

The paired unloaded fields show that some of the raw wider-domain movement
comes from the newly included shell settling under the existing posture load.
The indentation response on common owners differs by 0.00691 mm RMS between
the 6 and 12 mm patches. Reaction still decreases at 12 mm, so the current
experiment establishes sensitivity and leaves coarse outer support and
automatic domain adaptation unqualified.

In the separately recorded compact inactive CUSA episode, the nearest trusted
pial entry along the modeled annular mouth's sampled rays was still 1.294,
0.878, 0.794 and 0.294 mm ahead of the mouth at injury-bearing actions 278–281.
The wider existing 1.5 mm working sphere accounts for contact at a distance.
Eighteen attempted true-rim approaches to this field incurred laceration
before a retained registered rim witness could carry load. The shipped
indentation declaration covers the rounded dissector. The dated evidence
folder contains the exact CUSA branch and the separate registered dissector
proofs, including a negative control and cold phase replay.

### Frazier open tube that stops at tissue and grips it (`frazierContactRevision: 2`, December 12)

Under revision 1 the Frazier's contact envelope ended in a dome that is not the instrument, the suction tool was
exempt from the tissue stop, and capture could only see already-cut material, so on a real head it never took a
hold. Revision 2 is opt-in and recorded in the Hex8 revision-4 declaration. States without it are unchanged:
9,744 ordered state ids across 616 tests are equal before and after, and all 29 ids of the revision-1 coupon.
It is not in the integrated configuration and was verified on generated coupons only, not on a real head or in
the desktop.

Set `tissueMechanics.frazierContactRevision` to `2` in a Hex8 revision 4 declaration with `tubeContactRevision: 1` and `cutBoundaryRevision: 1`. The scene must be operative and supply the `resectionlab.suction-traction.v2` profile. The moving hand uses the tube admission seam in stepping revisions 2 and 3. The generated coupon exercises revision 3 at 40 Hz.

The distal instrument follows the stock research mouth geometry published to the desktop. Its mouth is at the distal plane, the open tube is 4 mm long, the outer radius is 1.41 mm, and the bore radius is 0.9588 mm. These dimensions come from `frazier_suction_mouth()` and are model geometry. The existing physics shaft capsule has a 1.5 mm radius and the drawn shaft has a 1.41 mm outer radius.

The flat rim acts as an annular punch. Retained material that enters through the face is displaced axially, while material that enters the wall from its side uses the outer radius minus the point's radial distance. The open bore belongs to aperture capture. The previous and proposed poses determine entry. The admitted pose retains its motion origin so resting and post-solve witnesses use the same entry rule. Where an admitted origin is unavailable, a resting witness in the annulus uses axial depth. The witness computation uses the current transported material in either case.

The tube uses a Hertz near field in series with the Hex8 patch. The indentation threshold is the contacting radius less one sub-sample, or 1.16 mm at the Frazier rim on the 1 mm coupon grid with four samples per axis. Indentation is relative to the transported tissue. The patch can deflect separately. The one-tenth-sample resting tolerance is numerical. The admission receipt gives the Hertz force calculated from the assumed local effective modulus, contacting radius and near-field indentation. Calibrated cortical force and strain limits for this contact are UNKNOWN.

`activate` and `deactivate` control continuous aspiration. `apply` can aspirate while moving to a pose. The `aspiration` control ranges from 0 to 1. With aspiration enabled, a hold requires positive-area rim and bore support from retained, eligible soft tissue or tumor in the assumed 0.25 mm capture reach. Cut transport supplies the current position of patch material. The proximal bore must remain open, and protected, rigid, removed, or separately held tissue cannot supply support. A failed attempt emits `suction_no_purchase` with `slot`, `reasonClass`, and `reasonCode`. Classes are `no-contact`, `rim-not-seated`, `bore-not-facing`, `bore-blocked`, `proximal-covered`, `covered-by-object`, and `regrip-blocked`. A placed cottonoid instead uses the existing through-cottonoid uptake path.

The existing traction law uses vacuum times the pressure area for a 2.0 mm profile lumen. The 2.0 mm diameter and vacuum profile are assumed research inputs. The contact bore is 1.9176 mm in diameter. A contact footprint establishes geometric support. Seal pressure quality remains UNKNOWN. Fluid uptake follows acquisition, so seating and uptake can occur in one step. The current legacy fluid and debris uptake still reads the voxel-sphere query. The tested effects patch connects it to the exact cylinder and reach cover. The fluid container law already drains liquid through the oriented mouth. Vacuum release and tissue recoil use existing traction and persistence paths when those laws are declared. A Hex8 tensile failure publishes a `suction_hold_released` event with reason `tissue-tensile-limit`. The engine records the tear in the exposure ledger and continues with the retained tissue response. Compressive and shear strain above the declared threshold contribute dose independently of the tensile failure criterion.

#### Generated coupon channels

Both coupons use a 1 mm grid and 0.25 mm sub-samples. Clearance and overlap are per lip in the rest shape. Bulge is the inward change in the nearest retained section at the capture plane.

| Width (mm) | Bore clearance (mm) | Rim overlap (mm) | Inward bulge (mm) | Near-field depth (mm) | Outcome |
| --- | --- | --- | --- | --- | --- |
| 2.00 | 0.0412 | 0.4100 | 0.0568 | 0.2441 | Both lips held at mouth height 83.8000 mm after earlier `bore-not-facing` steps |
| 2.50 | 0.2912 | 0.1600 | 0.1581 | 1.1600 | Tube stopped at mouth height 82.6626 mm with `bore-not-facing` |

The 2.50 mm coupon deflected by up to 0.4414 mm under the rim and the Hertz admission force was 0.002269 N. The annular wall is 0.4512 mm wide, so there is insufficient space for a full 0.25 mm sample of clearance and another full sample of overlap before deformation. The test uses the widest symmetric sample-aligned channel that still places a row of sub-sample centres under each rim. The 2.00 mm channel's captured material occupies a positive-area section of the transported boxes within the true 0.9588 mm bore. Those sections reach minimum radii of 0.9431–0.9452 mm at axial distance 0.249 mm, inside the 0.25 mm reach. The box centres lie outside the bore. The intersecting portions of their finite volumes carry the support.

### Embedded vessels and tensioned membranes

Opt-in declarations on a tissue-mechanics revision-4 engine, joined to the
Hex8 solve through the coupling seam (`surgical_mechanics_coupling`). The
replayed `configure` action takes `embeddedVessels`
(`surgical_embedded_vessels.default_declaration(paths)`) and `membranes`
(`surgical_membranes.default_declaration(centre, radius)`). Recordings without
them replay unchanged: every new branch is behind these state fields.

**Vessel rods (`embeddedVesselRevision` 1).** Each declared `vesselLumenV1`
path becomes a chain of centreline nodes every 0.5 mm over the part of the path
inside the patch plus a 2 mm margin at declaration. Elements are corotational
bars (`EA/(2 L0)(l - L0)^2`, `L0` the in-situ length over the in-situ axial
pre-stretch) and turning-angle hinges (`EI/(2 lbar)(theta - theta0)^2`), with
the annular rigidity of the lumen's radius and wall thickness. Each node is
tied to its host trilinear point by a central zero-rest-length penalty
(`0.02 N/mm` per mm of tributary length) scaled by the retained share of the
host element's parenchyma (the vessel's own wall cells, which the patch
treats as host tissue through `mechanics_host_cells`, do not support it). A
curved pre-stretched vessel needs lateral support in situ; that support is the
rod's own in-situ internal force, carried by the ties, rotated with the host's
lagged element rotation and scaled by the same retained share, so a rigid
rotation is force free and removing the parenchyma lets the span move. Nodes
outside the current patch and the chain ends are held. Each world tick the rod
gives the seam a lagged tangent (refreshed after 0.05 mm of node motion, so the
keyed factor is reused) and its right-hand side; the solve is monolithic.
Tool-wall contact is a penalty (`0.18 N/mm`, the earlier rod value) between
the tool envelopes and the rod's current capsules, evaluated at the world tick
from the committed tool pose (not per motion substep). The lumen display and
lumen contact geometry read the rod nodes inside the embedded arc, so the
guards still stop a tool at the moving wall. Consequences go through the
existing laws (see [vascular graph](vascular-graph.md#pressure-and-storage)).

| Parameter | Value | Provenance |
| --- | ---: | --- |
| Artery axial tangent modulus | 0.65 MPa | sourced: ovine MCA at the in vivo stretch, 0.65 ± 0.13 MPa (Bell, Sullivan and Monson 2015, doi 10.3389/fbioe.2015.00002) |
| Artery in-situ axial stretch | 1.12 | sourced: ovine MCA 1.12 ± 0.04 (same study) |
| Artery failure stretch over in situ | 1.61 | sourced: ovine MCA 1.61 ± 0.15 (same study) |
| Vein modulus, in-situ stretch, failure | 0.16 MPa, 1.05, 2.2 | assumed-research, scaled from Monson et al. 2003 (fresh human cortical arteries: about twice the venous failure stress at half the stretch) |
| Unclassified vessel (`uncertain`) | arterial values | assumed-research: the smaller failure stretch |
| Tie penalty | 0.02 N/mm per mm | assumed-research numerical embedding, 10–30 × the Hex8 nodal stiffness |
| Contact penalty | 0.18 N/mm | assumed-research (existing rod value) |
| Contact wound dose | scene `mechanicalDoseNs` | the existing compliant-wound parameter |

**Membranes (`membraneRevision` 1).** St Venant–Kirchhoff plane-stress
constant-strain triangles with an in-situ pre-stretch, an optional dihedral
hinge, frictionless unilateral penalty contact and an opening operation that
deletes elements. The engine record is the arachnoid: the registered source
pial triangles within the declared radius, each interior node tied by a
trabecular tie to the host 0.5 mm beneath it (stiffness per area = the human
pia–arachnoid normal traction modulus 12.6 kPa (Benko et al. 2021) over an
assumed 0.3 mm gap), rim nodes held, the same in-situ support rule as the rods.
`surgical_membranes.cut(engine, a, b)` opens it along a segment (the call a
micro-scissors hook would make; no instrument is wired yet). The display
arachnoid of `surgical_source_surfaces` remains the visual. Dura: material
values are declared (pooled cranial dura 68.1 MPa, strength 7.3 MPa, 14.4 %
strain at maximum force; 2022 meta-analysis, PMC9132839) and the element,
contact and opening controls cover it, but the engine dura is still the
kinematic exposure leaf: it is not coupled in this revision. The 88
pre-authored seam edges remain the dural cut record; an arbitrary cut path
would need the membrane's triangles to be the dura's own mesh so the incision
can delete the triangles it crosses, plus a stay-suture record for the
reflected leaf.

**Controls** (`tests/test_surgical_embedded_vessels.py`,
`tests/test_surgical_membranes.py`): an anchored rod in a homogeneously strained
host takes the host stretch to 1e-12; cumulative tie forces equal the rod axial
load to 1e-9; rigid rotation of a curved pre-stretched rod leaves tie force and
net moment below 1e-10; an unsupported span under a transverse load matches the
tensioned-beam formula within 1 %; host reciprocity and nodal equilibrium to
1e-10; a pre-tensioned disk under a central point load follows
`F ln(R/r)/(2 pi T)` within 1 %; a cut releases the analytic strain energy to
1e-9; contact pushes but never pulls; on a generated scene the coupled vessel
moves with a suction pull, carries tie forces, and snapshot, restore and replay
reproduce the state id; removed parenchyma leaves rod nodes unsupported; a
breach reaches the graph port, edge flow and the field source.

**Limits.** Quasi-static, one linearisation per world tick (the rod and the
sheet lag like the Hex8 corotation). Bending has no twist and no rest
curvature direction (the turning angle only). Ties are isotropic penalties,
not a fitted perivascular law. Tool contact is sampled at 40 Hz from the
committed pose. Vessels in the subarachnoid space are not yet tied to the
arachnoid sheet (the seam ties auxiliary nodes to the host only). Compression
and kinking do not change conductance. Patient blood flow, wall thickness and
downstream territory remain UNKNOWN; all moduli are from other species or
pooled cadaveric data.

#### Resident coupled blocks with identical results (December 10)

No physical law, parameter or tolerance changed. Every state id is unchanged; nothing is skipped: each
quantity is still computed from its inputs, and a stored result is reused only when the exact bytes of every
input it reads are equal to the inputs it was computed from.

**What is reused, and its invalidation key**

| Result | Module | Key (exact bytes) |
| --- | --- | --- |
| Arachnoid projected tangent K, K + 1e-6 I, force at the tangent point | surgical_membranes | open-triangle mask, `tangentAtMm` |
| Arachnoid internal force | surgical_membranes | open-triangle mask, displacement |
| In-situ support, used-node mask | surgical_membranes | open-triangle mask |
| Outward side and tie points | surgical_membranes | scene identity, soft-tissue labels |
| Located tie hosts (element ids, trilinear weights, rows) | both | host patch key: scene identity, inverse affine, box origin, cells per element, block counts, element index map, global element ids |
| Tie set | both | patch key, side, open triangles (membrane); per-path tied nodes and tie stiffness (vessels) |
| Commit measures (mean tension, elastic energy, max displacement) | surgical_membranes | open-triangle mask, displacement |
| Rod projected tangent, K + 1e-6 I | surgical_embedded_vessels | `tangentAtMm` of the path |
| Rod internal force | surgical_embedded_vessels | displacement of the path |
| Rod patch mask (held nodes) | surgical_embedded_vessels | box index bounds |
| Parenchyma cell lists per host element (scan order kept) | surgical_embedded_vessels | scene identity, cells per element, soft labels, wall cells, element ids (the fraction itself is recomputed each tick from `removed` and the removal field) |
| Assembled coupling matrix and tie table | surgical_mechanics_coupling | offset; per block: name, size, stiffness (shape, indptr, indices, data), tie arrays, host rows, element nodes and retained fractions of the tie elements |

Without a key match the same operations run as before. The array path of the seam builds the same COO
entries in the same order as the per-tie loop (block stiffness, then each tie's three 9 x 9 outer products)
and hands SciPy the same conversion; tie forces use a batched matrix product verified equal to the per-tie
product. Providers that declare `MECHANICS_REPORT_ARRAYS = True` receive the tie report as arrays; other
providers keep the per-tie dictionaries.

Reference selections: `RESECTIONLAB_REFERENCE_PATHS=membrane-block`, `vessel-block`, `coupling-assemble`
(each alone or together). Test: `tests/test_surgical_coupling_speed.py` (generated coupon with a fine pial
sheet, an embedded vessel, the arachnoid and a pulled Frazier hold; state ids per action, fast versus each
reference, at rest, loaded, after an arachnoid opening and after host removal; matrices and reports bit
for bit).

**Measured.** Integrated arm (`scripts/live_tick_profile.py`, CUSA standoff checkpoint, 160 one-tick quanta, seed 1,
resting: 0 PCG iterations), reference selection and new path run back to back under the same machine load:
Hex8 tick 74.2 -> 10.4 ms per tick (membrane block 39.8 -> 0.39, coupling assemble 17.7 -> 0.43, vessel
block 4.1 -> 0.51, coupling commit 5.2 -> 2.2). Generated workload (`tests/test_surgical_coupling_speed.py`
scene): at rest 22.4 -> 3.1 ms, loaded with a pulled Frazier hold (7 to 8 PCG iterations per tick)
24.1 -> 6.2 ms. What remains at rest is the Hex8 module's own work (build lookup,
lagged rotations by SVD, right-hand side, the preconditioner key hash, PCG residual check, publish) and the
membrane commit's list conversions.

**Limits.** Measured under machine load from concurrent agents; per-tick figures are indicative. The rebuild cost on a
tangent refresh, a cut or a host change is unchanged (the full matrix conversion runs again).

#### Piece-aware coupled hosts on a fracture patch
Only for patches that declare `fractureRevision` (the build data then carries `pieceKeys`); a state
without it reads the whole-block values byte for byte. `HostView.element_ids` are the unique piece ids
(`pieceElementIds`: a whole block keeps its global id, a piece of a split block is
`-(gid * m^3 + anchor + 1)`). `locate` hosts a point in the piece that holds its sub-sample
(`surgical_tissue_mechanics_v3.split_piece_rows`, `void='none'`): on a sub-sample face the block
lookup's piece is kept if it touches the point, else the first retained one in corner order; a point
whose eight neighbouring sub-samples are all removed (a cut gap, or a fragment that left the patch) has
no host and its tie drops through the absent-host path. There is deliberately no fallback to the largest
piece. `patch_key` adds the exact `pieceKey`, so every resident tie cache (membrane and vessel `located`,
the tie sets, the assembled matrix) misses when the pieces change. `HostView.block_ids` decodes piece ids
for consumers; the embedded vessels count a piece's own parenchyma share
(`surgical_tissue_mechanics_v4.piece_cell_counts`) as its support fraction.

Controls (`tests/test_surgical_coupling_pieces.py`, generated coupon): a horizontal sub-cell division
above the vessel, where the block lookup alone would tie the vessel to the pulled upper piece in part of
the row and to the lower piece in the rest. With the block lookup the pull reaches the tissue below the
division through the rod; with the piece lookup the vessel and the tissue below stay exactly at rest. A
membrane tied over material that detaches as a fragment (`fractureRevision` 2) is released (no host),
where the block lookup would bind it to a retained piece of the same block. Save, restore and replay
reproduce the state id. Limit: a block left with a single piece after a fragment leaves is a whole block
again, so a tie over the departed sub-samples follows the revision-4 hole law of that block (it stays
tied, scaled by the retained fraction for vessels) rather than being released.

#### Rod split at a lumen cut (`rodSplitRevision` 1)
Opt-in in the `embeddedVesselsV1` declaration and recorded in its state. At the first rod gather after
`vesselLumenV1.cuts[path]` appears, the rod is split at the cut record's rest arc station `s_c` into
`[a, s_c]` and `[s_c, b]`, each with its own nodes at the node spacing and one node exactly at `s_c`
(separate degrees of freedom); the displacement is interpolated at the new stations and the tangent
anchor reset to it. A cut end is neither held nor supported (its in-situ support is zero), so the stump
retracts by its own axial law; the arc and box ends keep the existing hold rule. The path row records
`cutAtMm` and `segments: [{arcMm, displacement, tangentAtMm, wound}]`; `lastTick[path]` gives each stump's
report with `stumpRetractionMm` and `cutEndTensionN`. The view has one entry per stump (`segment`,
`cutAtMm`); `node_displacement_at` reads the stump on each side (a station exactly at the cut belongs to
the first). A cut outside the embedded arc is recorded and leaves the rod whole. Recordings without the
key keep the single rod.

Controls: with no host support (ties dropped) each stump's free part relaxes to its stress-free length,
retraction `(1 - 1/lambda) L` within 0.1 % and cut-end tension below 1e-6 EA; with ties the retraction is
smaller and positive, and the two cut nodes part; restore and replay reproduce the state id (the cut is
supplied where the rods are gathered once the world passes 0.3 s, so the recorded actions reproduce it).

#### Rebuild ticks and the deferred factorisation (measured December 10, evening, load average 2-3)
Integrated arm (CUSA standoff checkpoint, live profile setup and 160 one-tick quanta, all at rest, 0 PCG
iterations). A resting tick costs 3.6 ms (solve 0.6, of which the factor key 0.3; gather 0.5; Hex8 build
0.3; commit 0.3). A tick that invalidates the resident blocks:

| event | tick ms | SuperLU | membrane block | assemble (COO to CSR) | factor key and host assembly | Hex8 build | vessel block |
| --- | --- | --- | --- | --- | --- | --- | --- |
| arachnoid cut (6 triangles) | 48.4 | 25.4 | 12.9 | 3.5 | 2.8 | 0.3 | 0.2 |
| 8 host cells removed | 36.6 | 25.1 | 0.3 | 3.2 | 2.8 | 2.3 | 0.3 |
| every resident cache dropped | 50.3 | 25.4 | 12.8 | 3.2 | 2.8 | 0.3 | 2.4 |

The factorisation runs on such a tick although the solve is already within tolerance. Deferring it
until the residual exceeds the tolerance (`CoupledSolver.solve`, hunk in
`coupling-speed/defer/factor-deferral.diff`) reproduced all 160 state ids against the current solve in
both directions, and every per-action state id of the generated coupled workload (rest 43, loaded 48,
stress 55). It skipped all 455 factor calls of the arm (5 of them refactorisations, 24 ms each): Hex8
tick 4.95 -> 3.46 ms per tick, Hex8 solve 1.16 -> 0.26 ms. On the loaded workload it skipped 90 of 246
calls and 5 of 17 refactorisations.

## Vessel damage and finite fluid supply

The vessel model is `compliant-wounds-v2`. Unique neighboring vessel-cell faces carry physical area from affine basis-vector cross products, injury severity s, patency, clot fraction c, and coagulation dose. Adjacent damaged faces cluster into one local outlet while preserving their distinct area contributions and emitted/reservoir volumes.

Direct transection sets severity to one and permanently clears face patency. Contact accumulates mechanical dose `F dt / (footprintArea × mechanicalDoseNs)` and, when explicitly supplied to the module, thermal dose `max(T−43,0) dt / thermalDoseCs`. Severity rises after combined normalized dose exceeds one. `mechanicalDoseNs` is a historical field name: its actual threshold units are N·s/mm². The integrated engine supplies mechanical contact force; it does not currently pass drill temperature into vessel contact. Thus thermal vascular injury is a module capability, not a coupled drill-to-vessel effect.

The shared compartment has capacity Vmax, remaining volume V, and pressure `P = P0 V/Vmax`. A wound's conductance is

`G = leakConductanceMmPerPaS × Σ(areaMm2 × s² × (1−c))`.

The compartment obeys `dV/dt = Grefill (P0−P) − ΣG P`. Refill and generated fluid have separate conserved volume ledgers. Clot approaches one with a first-order rate; coagulation also increases persistent clot according to integrated declared power exposure. Sealing does not restore patency. The ODE is integrated with tight numerical tolerances; generated volume is handed to the shared fluid system as an interval-average source rate exactly once. A blocked outlet retains fluid in its reservoir.

| Vessel parameter | Baseline | Units / meaning |
| --- | ---: | --- |
| pressurePa | 1000 | Pa full-compartment pressure |
| reservoirMm3 | 100 | mm³ capacity |
| refillConductanceMm3PerPaS | 0.001 | mm³/(Pa·s) |
| leakConductanceMmPerPaS | 0.0001 | mm/(Pa·s), multiplied by face area |
| mechanicalDoseNs | 2 | N·s/mm² contact-dose threshold |
| thermalDoseCs | 200 | °C·s above 43 °C |
| coagulationDose | 2 | declared power-proxy × seconds |
| clotRatePerSecond | 0.02 | 1/s |

A single finite compartment is not an anatomical vascular network. Neighboring outlets may cluster despite unknown anatomical connectivity. Caliber, collateral circulation, pulsatility, territory perfusion, and patient blood loss remain unknown. Grid-face area is a staircase approximation.

## Shared grid, transitions, and RL use

Source cell identities persist through cutting, deformation, and removal. Continuous displacement is mapped through the inverse scene affine and rounded onto the common source grid. Collision occupancy keeps all source memberships when soft cells compress into the same raster cell; visible occupancy is their union with deterministic region precedence. View `moved` pairs use that same raster. This avoids separate collision and display geometry interpretations, but it does not preserve incompressible volume or resolve subvoxel surfaces. The opt-in `removalFieldV1` (scene declaration with `cusaV4`) resolves sub-voxel CUSA removal: partly taken source cells carry exact integer sub-sample masks (4 per axis by default), the CUSA carves and contacts at that resolution, a cell joins `removed` only when emptied, and the display wall is extracted from the same field; other consumers still see whole cells until the engine applies the field to every capsule contact. Law, convergence, renderer contract and the matched real-case comparison are in the [CUSA contact model](cusa-contact-model.md#sub-cell-removal-field-removalfieldv1).

Actions remain the public engine operations with a slot, optional pose/path, duration, and parameter dictionary. V2 adds `rpm`, `forceN`, and `duty`; pose motion and hold/release drive deformation, scissors create transections, and bipolar `power` supplies coagulation exposure. Public validation currently permits RPM 0–80000, force 0–20 N, and duty 0–1. Geometry and material checks can reject requests; a successful drilling dwell can return partial completion. Use committed elapsed time and actual slot pose, not requested duration or endpoint alone, when constructing transition records.

`observe()` exposes the declared profile, capability limits, slot state, and metrics. `view()` additionally exposes `drillingV2`, `vesselsV2`, continuous `deformation`, `deformationModel`, debris, source reservoirs, removal IDs, and raster movement pairs. Useful research observables include pending drill work, input/cutting/unused energy, generated heat, maximum temperature, removed volume, brain maximum displacement and elastic energy, neighbor displacement ratio, wound area, active wounds, pressure, vascular reserve, generated fluid, and conservation residuals. These are simulator observables, not measured patient outcomes.

Each microstep is checkpointed. An actual collision/error rolls back that microstep, retaining earlier completed microsteps. Work-limited bone dwell itself does not trigger that rollback. Preview operates on a cloned state; restore replays actions and verifies the resulting state identity and checkpoint. Fixed deformation residual time and all persistent physics ledgers are part of state. Solver tolerances and voxel approximations should be retained in any reproducibility claim.

### Stepping revision 2: world clock and free flight

Declared by a replayed `configure` action with `steppingRevision: 2` (needs the
shared physical clock and this V2 profile; refused with vessel rods or the
planar blade maneuver). Without it every recording replays unchanged.
Implementation: `src/resectionlab/surgical_world_clock.py`, reached from
`SurgicalEngine._execute` (trajectory loop) and the end of
`_physical_substep_reference`.

- **Motion clock** (revision 1's substeps, one per 0.333 mm or 0.1 s): guards
  and refusals, injury admission (blunt dose `force·dt`, laceration by travel),
  tool effects, contact seconds, material exposure, drill and bipolar heat
  (powers queued by a contact must be integrated over that substep's `dt`).
- **World clock**, at the declared `worldClockHz` (default 10 Hz) in simulated time from the declaration (integer tick
  count in `state.worldClockV2`, so replay is deterministic): brain shift, the
  tissue lattice (still its own 1/120 s fixed step with remainder), suction
  support, occupancy and the post-deformation shaft recheck, the vascular graph
  and the bleeding and fluid fields. The same simulated time gives the same
  ticks whatever the tool does. The world lags the motion clock by less than
  one period; an action's end state shows the world at its last tick.
- **Broad phase.** For an inactive move or withdrawal with nothing held, no
  other active hand, no protected clearance or cranial contract, and other
  inserted hands touching no tissue, the swept covers of every substep up to
  the next world tick are computed in one batch (native capsule kernel) and
  read against the current occupancy, with vessel-lumen refinement where a
  lumen section is in reach; the tool-pair test and the placed-object and
  bone-rest checks run as in revision 1 (objects provably clear of the whole
  run skip to the access-depth test). The contact-free prefix advances pose,
  elapsed time and travel per substep with the same arithmetic; idle heat is
  cooled over the run. From the first contact the revision-1 substep runs.
  After each world tick the rest of the path is queried again against the new
  occupancy. Guarantee kept: between world ticks occupancy can change only
  through a contact, which the narrow phase handles; at each tick every shaft
  is rechecked as before. A free-flight run is checkpointed once; any refusal
  inside it restores that state and replays the run through the narrow phase,
  so the stop pose, reason and injury admission are revision 1's.

Law classification (revision 1): rate-based — bleeding source emission
(`surgical_effects.py:418`), ooze (exact exponential, `surgical_vessel_bleeding.py`
`tick`), vascular graph (LSODA over each interval, `surgical_vascular_graph.py:495`),
lattice (fixed step and remainder, `surgical_deformation_v2.py:691`), brain shift
(elapsed time, `surgical_brain_shift.py:536`), drill heat (exact exponential,
`surgical_drilling_v2.py:83`), bipolar heat (implicit Euler, `surgical_bipolar_thermal.py:180`),
posture relaxation (explicit Euler fraction `4 s⁻¹·dt`, `surgical_position.py:277`);
instantaneous projections — fluid relocation out of material and overflow of
over-capacity cells onto free neighbours with room (`surgical_effects.py:483`,
`:546`), idempotent within a call; motion-based — injury travel, contact and
exposure ledgers (`surgical_clock.py:130`, `:143`). No law advances per call:
on the saved states, one simulated second of the field laws delivered as 10,
100 or 667 calls differs by at most 9·10⁻⁵ of the liquid (L1, `fluid_probe.py`).
The field laws are therefore reused unchanged at the world rate. The recorded
liquid is not level for a structural reason, not a call-count one: every
over-capacity cell (471 cells, 1,449 mm³ of excess at action 1,513) has only
full free neighbours, and overflow moves excess one face into a cell with room,
so pressure is never transmitted through a full column; relaxation moves only
downhill and only for the 2,000 lowest-numbered wet cells (314 cells, 674 mm³
never relax at 1,243). A hydrostatic (fill-and-spill) law would be its own
versioned change.

World-rate convergence (generated slug released on a cavity wall, 0.6 s;
L1 distance of the liquid from the 160 Hz result): 13.7 % at 10 Hz, 5.6 % at
20 Hz, 2.3 % at 40 Hz, 0.7 % at 80 Hz, exact conservation at every rate. 10 Hz
is revision 1's own rate for every stationary action; it was chosen because
any higher rate makes CUSA holds slower than revision 1 while the world tick
costs about 31 ms in Python. The rate is an assumed-research discretisation.
Measured speed and the matched real-case comparison are in
[rehearsal performance](rehearsal-performance.md#stepping-revision-2-a-world-clock-beside-the-motion-clock-november-30).

### Resident world state and native field tick

Active only under stepping revision 2 (`src/resectionlab/surgical_world_state.py`,
kernel `world_native.cpp`). Layout:

- **Per scene, shared by every engine and fork:** grid shape and integer
  strides (face neighbours in the laws' order −x, +x, −y, +y, −z, +z), a label
  table for the lattice obstacle test, and an occupancy memo raster (one
  `uint32` per cell, `tag << 1 | occupied`). Each occupancy owner the engine
  returns gets a tag (revision counter) when first seen; an owner's values are
  fixed at construction (the engine replaces it whenever its cache key
  changes), so an entry is valid exactly while its tag is the owner's. Misses
  are filled from the owner's vectorised `values_many` (the wet cells and their
  face neighbours before each tick, single cells from inside the kernel).
- **Per engine:** the liquid and debris fields as cell (`int64`) and volume
  (`float64`) arrays in the JSON dicts' insertion order, which relocation's
  walk and the `debrisMm3` sum depend on, and the cell↔key caches.

Synchronisation. The JSON graph stays canonical everywhere except inside one
call: at the field tick, after the sources loop, the arrays are loaded from
`fluid`/`debris`, the kernel runs relocation, overflow and relaxation, and the
dicts are rewritten in place in the kernel's insertion order before any other
code runs. Readers and writers of these fields run at contact substeps
between world ticks (suction, irrigation, kerf, CUSA uptake, drilling debris,
bipolar wetting, per-substep telemetry, rollback checkpoints and the restore
`engine.state = old`) and at action level (metrics, `view`, field film and
pools, assessments, closure readiness, milling and cleanup planning, RL
observations, snapshots, forks, state ids); none can observe a value the
kernel holds, because the kernel holds none between calls. The price is a
load and write-back per tick (part of the kernel's 1.4 ms on D). Tests cover
in-place updates, pops, inserts, a replaced dict and a whole-state rollback
between ticks. A resident state that is canonical across ticks would need
every one of those writers to go through the arrays (several are in files
other work owns) or a dict watcher; it would save the load and write-back,
not the tick.

Exactness contract. The Python laws are the reference and remain callable:
`RESECTIONLAB_REFERENCE_PATHS=world-tick-native` runs them instead of the
kernel; `world-state-resident` also turns off the label table of the lattice
obstacle test and the per-run vessel-lumen geometry memo of the broad phase.
The kernel repeats `_relocate_keys`, `_overflow_reference` and
`_relax_fluid_reference` expression for expression in binary64 (Python's
`max(0., x)` and `min(a, b)` argument rules, the same accumulation order,
dicts modelled as insertion-ordered entries); anything outside its domain
(non-float volumes, non-canonical keys, an active flow display trace, a
replaced `relax_fluid`, no extension) takes the reference. Evidence: state ids
equal after every world tick on the full workloads B, C, D and E and on
generated wet fields with relocation, overflow, boundary escape and suction;
equal in a second process; forks isolated; revision 1 never reaches the module
(`tests/test_surgical_world_state.py`).

World rate. On the real workloads every rate from 10 to 160 Hz gives the same
outcome within 0.01 % of the liquid and 6·10⁻¹¹ of the ooze; the generated slug
needs 40 Hz for 3 %. The stage-2 measurement put 40 Hz below real time, but its
timing harness disabled the per-transition scene verification share (see
[stage 3](rehearsal-performance.md#stage-3-unchanged-world-scopes-journaled-rollback-and-forks-november-30));
measured correctly, after stage 3, 40 Hz runs at 1.12–1.73 simulated seconds
per wall second on B–E. 10 Hz remains the default until the owner decides.
The recordings that declare revision 2 so far all name `worldClockHz`. These
are the integrated operation run 11 and the desktop practice episodes, at 20 or
40 Hz. A new default therefore would not change them. A recording that omits
`worldClockHz` takes the default, so after one exists a new default needs a new
declaration.

### Unchanged-world scopes, journaled rollback and forks

Stage 3 of the real-time engine, again revision 2 only (revision 1 never
enters these paths; its recorded ids are unchanged). Measurements in
[rehearsal performance](rehearsal-performance.md#stage-3-unchanged-world-scopes-journaled-rollback-and-forks-november-30).

**Occupancy without re-keying.** `SurgicalEngine.occupancy()` derives its
cache key from the whole of its inputs (removed cells, holds, detached
fragments, deformation, brain-shift state, operative exposure geometry) on
every call. Revision counters bumped at each write site cannot be made safe:
the writers are spread over dozens of modules and many write through aliases
(`removed = state['removed']`, `hold['offset'] = …`, `field = state['deformation']`)
or replace containers, so a grep inventory (78 sites matched by pattern in 29 modules,
`testcases/outputs/engine-speed-20261130/stage3/writer-inventory.txt`) is
known to be incomplete and a missed counter would return a stale owner. The
validity is therefore scope-based: `surgical_world_state.unchanged_world(engine)`
pins the first owner built inside it (with the full key, exactly as before) to
the current state object, and later `occupancy()` calls in the scope return it.
The scopes are placed only around code that provably calls no writer: the
broad-phase query of a free-flight run (`_others_clear`, `_first_contact`,
`_covers`: capsule covers, sweeps, owner lookups, vessel-lumen refinement) and
the world tick's post-deformation shaft recheck up to its first injury
admission (`release` drops the pin before `injury.admit` runs). Replacing
`engine.state` (rollback, restore, a fork) ends a pin implicitly, a fork never
inherits its parent's pin, and writers outside the scopes are seen by the full
key as before. `RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1` re-keys every pinned
answer and raises `OCCUPANCY_PIN_STALE` if the owner would differ (it held on
every query of B–E); `RESECTIONLAB_REFERENCE_PATHS=occupancy-scope` turns the
scopes off. Tests edit each input through the public state graph inside and
outside a scope (`tests/test_surgical_world_revisions.py`).

**Batched shaft recheck.** The world tick's recheck of every inserted shaft
against the updated occupancy is one `touched_many` per tick (one owner, the
native batched capsule cover, the lumen section memo) instead of a `touched`
call per envelope; after an admission every later envelope is queried afresh,
exactly as the loop. `RESECTIONLAB_REFERENCE_PATHS=shaft-recheck` runs the
loop. Inside a `touched_many` batch and the broad phase, each vessel-lumen
section's support owners and their current points are also derived once per
section (state-only functions under `unchanged_state`).

**Journaled rollback.** A refusal ends the action, so at most one rollback
copy per action is ever restored, yet revision 1 copies the state before every
contact substep. `surgical_rollback_journal` keeps one shared-ledger copy per
eight cost units (a narrow substep is one unit, a free-flight run one plus its
world ticks) and journals what ran since; a refusal restores the copy and
re-executes the journal. This is a *redo* journal, not an undo log of writes:
an undo log must see every write a substep makes, through more than ninety
modules and their aliases, and one it missed would silently corrupt the
restored state. The redo journal needs no write inventory; its premise is
determinism of a substep given the state and its journaled arguments (pose,
orientation, articulation index; a free-flight run's poses and sweeps), the
same premise every recorded state id rests on. After the replay the engine's
attributes are put back exactly as the refused substep left them, which is
what the copy-based rollback leaves (per-substep heat queues, injury dedupe
sets, keyed caches). No substep kind falls back to the copy under revision 2;
the copy per substep remains under revision 1, with a replaced checkpoint
helper, with `RESECTIONLAB_REFERENCE_PATHS=rollback` or `rollback-journal`.
Verification: `RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL=1` takes the reference
copy at every journaled step, forces a journal rollback on the live engine and
requires the journal-restored state id to equal the copy's; tests force real
refusals (tissue contact, tool collision, protected structure through a legacy
guard-partial restore, injury mode with rigid refusals) in narrow-only and
free-flight runs at intervals 1, 3, 8 and unbounded. Under verification a real
refusal is checked as well: the state the journal restores after the refused,
partly executed substep (or free-flight run) must have the id of the copy taken
before it, so a write the refused substep made before raising cannot survive
the rollback; one placed-object refusal (a suction move into a dural retaining
stay on the CTRL_1277 run 9 haemostasis checkpoint) is a test that skips
without the local data. A journal replay that raises anything is
`JournalDiverged` (a `RuntimeError` with the cause chained), never a rejected
action: `_prepare_step` turns only `ValueError`, `KeyError`, `TypeError` and
`OverflowError` into refusals, and before this a `KeyError` or `TypeError` in a
replay would have been reported as an ordinary refusal. A latent quirk is kept
as it was: after a free-flight refusal the trajectory loop keeps reading the
pre-rollback world-clock dict to split later runs at tick boundaries (it only
decides where broad-phase runs end; changing it would change revision-2 ids).

**Forks.** `fork()` is the transition clone made public: every container of
the state is the fork's own, while the entries of the append-only ledgers
(observations, injury events, navigation readings; invariant in
`_append_only_ledgers`) and of the committed actions and history are shared,
because the engine only ever appends a freshly built entry. A step, rollback,
append, truncation, replacement or field edit in either engine never shows in
the other; editing a shared ledger entry in place is the one edit a fork does
not detach, and `clone()` remains the fully detached editable copy. Scene data
(labels, prepared tables, the occupancy memo raster) is per scene for every
engine. `clone()` now offers each state field, not the whole state, to the
native copy (the whole was always declined after a costly attempt);
`RESECTIONLAB_REFERENCE_PATHS=clone-split` restores the whole-graph copy.

### Stepping revision 3: the moving hand's contact on the motion clock, everything else on world ticks

#### Declaration

Revision 3 is declared by a replayed `configure` action carrying `steppingRevision: 3` (and optionally
`worldClockHz`). It is stored in `worldClockV2.revision`.

- It records the rest law (`worldClockV2.restLaw`, see Rest) with the declaration.
- It may also be declared on an episode already at revision 2, as an explicit recorded upgrade of a saved
  revision-2 state. Every instrument must be withdrawn, inactive and holding nothing. The rate and tick count are
  kept, and `worldClockHz` is refused. The clock is re-anchored so that the current time is its current tick; the
  dropped revision-2 phase (under one tick) is reported as `droppedPhaseSeconds`. Through the bridge,
  `resumeSavedState` with `steppingRevision: 3` at the saved rate declares this upgrade as the child's first action.
  Any other change of law on a saved state stays refused (`SAVED_STATE_LAW_DIFFERS`).
- Recordings under revisions 1 and 2 never contain it and replay unchanged.

#### Law

- **Time is counted in integer world ticks.** The elapsed time is derived, `originSeconds + ticks / rateHz`, and
  never accumulated, so ticks and elapsed time cannot go out of step. An `advance` of n ticks runs exactly n ticks;
  a `quantum` runs exactly one. An ordinary action (any other operation) runs its motion substeps and the world
  ticks they owe; its end is then carried to the next tick boundary as a quantum's tick ends. The action's hand,
  whose substeps covered the first part of that tick, is stationary for the remaining (1 − f)·tick only. The tick
  then runs with that hand as the moving hand, and every other hand stationary over the whole tick. A 0.13 s apply
  at 40 Hz therefore equals a 0.15 s apply. An end within 1e-6 tick of a boundary, from the float sum of substep
  durations, is that boundary. Short of it, the hand dwells for the sliver left and the boundary tick runs once, as
  the owed tick, never as an extra stationary tick.
- **Narrow substeps** (revision 1's spatial substeps, 0.333 mm or 0.1 s) resolve only the moving hand's own
  contact: guards, refusals, injury admission, effects, contact seconds, material exposure and heat input.
  `surgical_clock.advance_instruments(..., hands={key}, holds=False)`.
- **Each world tick** first runs, with dt equal to the tick:
  - the contacts, effects and contact seconds of every hand without a control in the interval, including a
    stationary active instrument, its removal, aspiration and irrigation;
  - the contact seconds of held patches;
  - one thermal interval per heat model (drill, bipolar). The heat input banked by the substeps since the last
    tick (`worldClockV2.heatJ`, joules per cell) is deposited as mean power over the tick. Energy banked on a cell
    removed before the tick is counted in `heatRemovedWithTissueJ` and not deposited.

  Then it runs revision 2's world tick (brain shift, mechanics, suction-traction, shaft recheck, vascular graph,
  bleeding and fluid fields).
- **Consequence:** a stationary cutter's integration does not depend on how the other hand's path is subdivided.
  Revision 2 applied it once per narrow substep of the other hand.

#### Free flight

Admitted for `move`, `withdraw` and `place` of an inactive hand that holds nothing. The other hand may be active or
holding.

**Proof.** Between two world ticks nothing but the moving hand changes the world, and a run ends at the next owed
tick. So the occupancy, including held patches at their offsets, the other instruments' poses and the placed
objects are fixed over the run. The run is contact-free exactly when every swept cover of the moving hand misses:

- the occupancy (`_covers`, a superset of `touched`);
- the other instruments' capsules (`pair_conflict`);
- the placed objects (`_objects_clear` or `check_motion`).

A held specimen of the other hand is checked per substep. After each tick the remaining path is queried again.
Any refusal restores the run's start and replays it through the narrow phase.

Still excluded:
- protected clearances;
- cranial access and stages;
- a moving hand that is active, articulating or holding;
- the dressing forceps, the craniotome, and the field-dressing hand.

#### Quanta and idle spans

- **`quantum`:** `{'slot': first, 'operation': 'quantum', 'controls': [left?, right?]}`. It carries at most one
  control per slot, in slot order, and always advances exactly one tick.
  - Each control is prepared, admitted and executed exactly as the same standalone action of one tick's duration,
    from the quantum's start time, left then right, with no world tick between them. This includes the
    vessel-lumen breach revision of moving active scissors, recorded in the control; the procedure and domain
    refusals; and the operative passive-guard feedback.
  - A control stopped by contact after some substeps is a partial of that control. The hand is then stationary
    for the rest of the tick, with a stationary hand's contacts, effects and contact seconds.
  - A control stopped at its first substep changes nothing for its hand, as the standalone action is rejected with
    nothing changed. What it set before the substep (parameters, the activation a withdraw drops, the hand's hold
    and suction coupling) is undone, and the hand is stationary on the tick exactly as a hand without a control.
    The quantum still advances one tick. The receipt records the attempt: a `quantum_control_stopped` event, and the
    control's row with status partial, fraction 0, `unchanged`.
  - Then the one tick runs at the next tick's time. The controlled hands are the moving hands, and the active
    controlled hand is the mechanics' active hand, so a dissector `apply` is not a passive indenter.
  - Only an invalid or refused control rejects the quantum, atomically. That means validation, procedure or domain
    policy, a guard that discards the transaction, or a control with no motion that cannot run at all.
  - Injury events appear once in the receipt.
  - Control operations: move, apply, activate, deactivate, inspect, place, withdraw, hold, grasp and release.
- **`quanta`:** a recorded run of quanta, one control list per tick, at most 30 s. It executes exactly as the same
  quanta one by one (tested). It is written by the persistent episode loop. Its form is validated up front.
  Each control is validated at execution against the state of its own tick: a breach revision that is valid only
  after an activation earlier in the run replays (tested). The run is atomic. It is refused under closure readiness,
  which judges a transition as a whole.
- **Uncommitted ticks** (`tick_uncommitted`, the episode loop) go through the same admission as `step`
  (`_prepare_step` with `_uncommitted`). That includes the action revision, the procedure, domain and cranial
  checks, validation, the closure check, finalization and CUSA reconciliation; only the state id and the history
  entry are left out. Under a complete-sequence procedure policy or closure readiness, which judge each committed
  transition by its ids and action count, uncommitted ticks are refused outright.
- **Durations** of `advance`, `quantum`, `quanta` and their controls must be an int or float (not a bool), finite
  and positive, so recordings stay strict JSON.
- **`advance`:** `{'slot', 'operation': 'advance', 'duration'}`. The duration is a whole number of ticks, at most
  30 s. It runs the world alone, with every hand stationary.
- **Splitting idle spans:** `coalesce_idle` splits an idle span every 30 s from its start. Ten one-tick advances
  and one ten-tick advance reach the same state (tested).

#### Rest

The rest law is recorded in the state when revision 3 is declared (`worldClockV2.restLaw`, revision 1) and read
from there, as the rate is. Its tolerances are rates (`tolerancePerSecond`, assumed-research), scaled by the tick.
So where a decaying field freezes does not depend on the world rate: a cooling temperature rise freezes where its
rate of change falls below the declared rate, at any world rate.

The predicates, cheap ones first:

- **sources** (read before the tick): no active instrument. An open source never sleeps. When this fails, nothing
  is copied or compared.
- **brainShift** (read before the tick): absent, or at its final settling level.
- **fluid, mechanics, thermal, vascular:** each field the law names changed by at most its rate times the tick.
  Model clocks are excluded, including nested paths: `vesselsV2.elapsedSeconds`,
  `bipolarThermalV1.elapsedSeconds`, and `vascularGraphV1` `elapsedSeconds`, `interval` and `pending.interval`.
- **ledgers:** every other field is unchanged, compared by one canonical digest.

Rest is recorded only after a tick that ran. When all predicates hold, `worldClockV2.rest` is recorded. Each later
tick then only counts the tick (its time is derived), until any other action wakes the world. The receipt (`world_advance`) gives the number of ticks, the rest ticks, `atRest` and
the predicates that failed. A hold keeps the world awake, because contact seconds accumulate. Sub-tolerance
evolution of a resting model is dropped: this is part of the declared law, with assumed-research tolerances.

#### Agreement with revision 2

- **Single-hand episodes with the other hand never inserted:** removal, fields and every ledger are identical to
  revision 2 (tested on the coupon).
- **What differs by cadence:**
  - the contact seconds and exposure of an inserted inactive other hand, and of held patches. These are now
    integrated per tick and lag by less than one tick at an action's end;
  - drill and bipolar cooling, which now uses one implicit interval per tick instead of one per substep;
  - `elapsedSeconds`, and time stamps taken from it: revision 3 derives them from the tick count, while revision 2
    accumulates substep durations (they differ by under 1e-12 s on the coupon).

#### Review fixes (December 11)

An independent review reproduced four defects, all fixed and tested:

1. A float clock let an advance pass owe zero ticks (after about 13,000 ticks at 40 Hz), which recorded a false
   rest that stopped an open bleed. Fixed by integer ticks: a 20,000-tick idle at 40 Hz and at 1000 Hz now adds
   exactly the source's rate times the time.
2. A quantum with partial controls ran no tick, and a first-substep stop rejected the whole quantum.
3. Injury events were doubled in a quantum's receipt.
4. NaN, string and bool durations were accepted.

A second pass reproduced two more, fixed and tested: the end of an ordinary action integrated its hand again as a
stationary hand over the whole last tick, and a first-substep stop kept the control's pre-motion changes. It also
inferred two, fixed and tested: uncommitted ticks skipped transition-level admission, and `quanta` validated every
tick against the state before the run.

The first pass also inferred defects in the rest law (constants not recorded, per-tick tolerances, the bipolar clock), the
breach revision of scissors controls, the active hand of a quantum's tick, the bridge upgrade path and the rest
predicate cost. These are fixed as described above.

### Fluid law revision 2: hydrostatic fill-and-spill per body

Opt-in (`src/resectionlab/surgical_fluid_hydrostatic.py`): a replayed
`configure` with `fluidLawRevision: 2`, refused unless stepping revision 2 and a
patient position are declared. Without it nothing runs (every recorded id is
unchanged, see below). It replaces relocation, overflow and posture relaxation
inside `tick_fields`; sources, ooze and the vascular graph still deposit first.
It exists because the revision-1 laws leave liquid unphysical (above):
open-top columns 1.5–21.5 mm under the pool level and half the liquid as excess
in over-capacity cells.

Law, per world tick of `dt`:

- **Integer volumes.** Each cell holds whole quanta of 2⁻²⁰ mm³, at most
  `floor(voxel_mm3 · 2²⁰)`; the `fluid` dict holds the exact binary64 value,
  so every reader works unchanged and sums are exact. Writers between ticks
  (suction, irrigation, CUSA, bleeding) change floats; at the tick each change is
  booked once, in whole quanta, to the body it touched: declared inflow (blood or
  irrigant, noted by the writers), unattributed gain (counted as non-blood: CUSA
  irrigation, scripted edits) or removal. The sub-quantum residual is recorded
  (`quantizationResidualMm3`). The integer ledger (`fluidLawV2.ledger`) then
  balances exactly: held = initial + blood in + irrigant in + unattributed in −
  removed − spilled − displaced out, and the same for blood.
- **Free cells.** Unoccupied tissue (`occupancy()`) outside the envelopes of
  placed operative objects (patties, clips; not the conforming lining or the
  topical sheet, and not instruments). Liquid found in a cell that is no longer
  free moves to its first free face neighbour, or leaves the field as displaced.
- **Drainage and bodies.** Each wet cell drains along steepest descent (along
  `up`, minus the gravity unit of the patient position) to a basin bottom; liquid
  draining to one bottom pours together, so a sheet over a ridge divides.
  Blood mixes per connected component and divides by volume where a component
  splits. Groups whose equilibria reach each other's liquid merge.
- **Equilibrium (fill-and-spill).** A priority flood from the basin bottom
  orders its free cells; a cell enters at the running maximum height minus half
  its vertical extent `t`. The level `h` holds `Σ capacity·clip((h−z)/t + ½, 0, 1)`
  over entered cells, solved exactly on the piecewise-linear breakpoints
  (sub-cell fill in the surface layer). When the flood passes a saddle and
  descends, the lake stays at the saddle and the excess fills the lower basin
  from its bottom at its own level; nested sub-basins below one saddle fill as
  one level. When the flood reaches the grid border, or the descent beyond a
  saddle runs off the head, that saddle is an outlet: the level stops there and
  the rest leaves the field, recorded in `ledger.spilledQ` and added to
  `fluidEscapedMm3`. Floods are cached per basin bottom and reused while every
  cell they inspected is as free as it was.
- **Settling.** Every cell moves `1 − exp(−dt/τ)` of its difference from the
  equilibrium per tick, in whole quanta (surplus cells give the ceiling of that,
  and at least their excess over capacity; deficits and the outlet receive in
  proportion, largest remainder). Exact in `dt`, so the world rate only matters
  where the equilibrium itself changes. No cell ever exceeds capacity.
- **Composition.** Integer blood quanta per body, well mixed within it. Within an
  interval inflow mixes before removal; removal, spill and displacement take
  blood at the body's share rounded up (blood never exceeds liquid); merges add;
  splits divide by volume. Liquid present at the declaration is adopted at the
  field-wide estimate (vessel-bleeding blood deposited ÷ all liquid added).
- **Suction.** Rate law unchanged: the mouth's own cells first as before, then
  the rest of the budget draws down the surface (highest liquid first) of each
  body the mouth is in; the tick books it at that body's share.

| Parameter | Value | Source |
| --- | --- | --- |
| Settling time constant τ | 0.2 s | assumed-research (no measurement of free blood/irrigant settling in a resection cavity; sensitivity below) |
| Quantum | 2⁻²⁰ mm³ | numerical choice (exactness) |
| Cell vertical extent `t` | Σ\|a_i·up\| (1 mm on CTRL_1277) | voxel geometry; the linear sub-cell fill of a tilted voxel is an approximation |
| Adopted blood share | blood deposited ÷ liquid added at the declaration | field-wide estimate, not a measurement |

Not modelled (named, not approximated): surface tension and menisci, wetting
films on walls, clot formation in the pool, travel time and flow resistance
through narrow channels (liquid fades from where it is and appears where it
settles over τ), turbulence and splashing, instrument displacement, absorption
by patties, debris transport (sediment stays where it was deposited), and mixing
gradients within a body. A tiny ooze deposit on a wall above the pool is drawn
as a near-empty cell until it settles; that is the absence of a film model, not
a film. Blood share is a modelled mixture, not a measurement.

Readers and writers made aware of the law (all only under the declaration):
writers `surgical_effects` (`tick_fields` source deposits, suction, irrigation),
`surgical_vessel_bleeding` (wound and ooze deposits note blood inflow);
readers `surgical_resection_assessment` (field-inspection pools carry the
column's `bloodShare`), `surgical_operator_observation` (passes it through),
`surgical_closure_readiness` (opacity uses each cell's body share as the
blood-equivalent thickness, and the visible blood content is per body, recorded
as `visibleBloodMm3`; readiness revisions 1–3 are unchanged otherwise),
`surgical_field_pools` (adds `fluidBodiesV2` to the display view). CUSA v4
irrigation and aspiration, telemetry, field film, the field composition flag,
cleanup and planning helpers and RL observations read or write the `fluid` dict
unchanged; their writes are booked at the next tick as above. Bypassed:
`surgical_world_state.field_laws` and `surgical_position.relax_fluid`.

Per-body view contract (`fluidBodiesV2`, display path of `displayFieldPoolsV1`):
`upRasUnit`, `cellCapacityMm3`, `cellVerticalExtentMm`, `spilledMm3`, and per
body `id` (stable while the body persists; the largest contributor keeps it),
`cells`, `volumeMm3`, `bloodShare`, `levelMm` (free-surface height `up·x` of the
equilibrium), `subLevelMm` (a lower basin being filled over a saddle),
`surfaceSpreadMm`, `settled`, `contactLineCells` (surface-layer cells touching
tissue), `bloodInflowCells` and `bloodInflowMm3PerSecond`. Renderer notes and a
frozen settled bundle:
`testcases/outputs/engine-speed-20261130/render-geometry/FLUID-LAW-FOR-RENDERER.txt`.

Evidence (generated fixtures, `tests/test_surgical_fluid_hydrostatic.py`, 14
tests): a U-shaped cavity filled from one arm stands level in both (open-top
spread < 10⁻³ mm); a slug released at the high end of a tilted cavity descends
over simulated time, collects at the low end with a level surface and stays;
a source filling basin A spills over the saddle into B, then out of the mouth
with `spilledQ` equal to `fluidEscapedMm3` and the level at the sill; capacity
never exceeded and exact integer conservation over 10⁵ ticks with blood and
irrigant inflow and suction (`RESECTIONLAB_FLUID_LAW_LONG=1`, 9 min; 10⁴ by
default); per-body blood share under bleeding, irrigation, merge (exact sum) and
split (equal shares); suction removes at the body share and lowers its level;
prone/supine reverses where the liquid lies; a submerged obstacle raises the
level by displaced volume ÷ water-plane area (0.38 mm, within 0.02); removal
lowers it; identical state ids in two runs and a second process; and the view
contract. Released-slug convergence against 160 Hz (L1 of liquid plus escaped,
the stage-1 fixture with its wall ooze, whose sideways-open cavity now drains):
2.0 / 1.1 / 0.43 / 0.14 % at 10 / 20 / 40 / 80 Hz, against 13.7 / 5.6 / 2.3 /
0.7 % under the revision-1 laws; on a closed tilted cavity with no source,
2.5·10⁻⁵ at 10 Hz (exponential settling is exact in `dt`).

Legacy isolation (commit `bbe449e0`; later changes are inside the law module):
recorded revision-1 ids equal on A (120 actions), B and D (15 each); revision-2
ids without the fluid law equal to the stage-3 ids at 10, 20 and 40 Hz on B, C,
D and E (162 states).

Real case (CTRL_1277 forks; stepping revision 2 alone versus with the fluid
law; 3 s of world ticks with no tool action, then the recorded actions;
`testcases/outputs/engine-speed-20261130/fluid-law/`, `fluid_real.py`,
`real/compare.py`; measured at 20 Hz, the same at 40 Hz):

| Fork | Open-top surface spread, max / p95−p5 (mm), law off → on | Over-capacity cells off → on | Suction removed over the actions (mm³), off → on | Statuses |
| --- | --- | --- | --- | --- |
| C 1,243 wet (15 actions) | 21.4 / 17.4 → 4·10⁻⁵ / 3·10⁻⁵ | 486 → 0 | 0.48 → 24.0 | unchanged |
| 1,309 controlled (settle only) | 21.0 / 17.0 → 0 / 0 | 598 → 0 | – | – |
| D 1,513 (15 actions) | 20.9 / 17.0 → 10⁻⁶; 0.86 / 2.5·10⁻⁴ just after suction | 471 → 0 | 37.2 → 282.1 | unchanged |
| E 1,807 haemostasis (9 actions) | 12.0 / 8.1 → 10⁻⁶ | 53 → 0 | 2.0 → 12.0 | unchanged |

Integer volume and blood ledgers balance to the quantum on every fork, and the
`fluid` dict equals the bodies' quanta exactly. Each suction now draws on the
whole body its mouth is in, so the same actions remove 6–50 times more liquid
(D's last two actions reach their full 150 mm³ budget); no status, reason or
completed fraction changes, because no guard reads the liquid. Blood share: the
liquid present at the declaration has no per-body history and is adopted at the
field-wide estimate, so the wet (1,243) and controlled (1,309) forks start at
0.140 and 0.150 and stay one dominant body each; shares diverge only for liquid
that enters after the declaration (C's body rose to 0.151 over its actions;
the generated tests show bodies at 1.0 and 0.0). The wet/controlled difference
of the recordings is therefore not recoverable from their saved states.
Settling time sensitivity (D, 20 Hz): suction over the actions 283.5 / 282.1 /
223.5 / 187.5 mm³ at τ = 0.05 / 0.2 / 0.5 / 1.0 s, statuses unchanged; τ
matters where suction outpaces refilling of the mouth's surroundings.

Cost. Measured in isolation on settled real states (`tickbench.py`), the law's
tick is 2.9 ms (C), 3.0–3.2 ms (D) and 1.8 ms (E) against the native
revision-1 field kernel's 1.0 / 0.8 / 0.4 ms, i.e. 1.4–2.3 ms more per world
tick. The ~1 ms budget is not met: what remains is NumPy call overhead spread
over ingestion, drainage, labelling, the solve and the write-back (floods are
cached and rerun only when a cell they inspected changes). A native kernel in
`_world_cpp` is the next step; it was not built. On D the actions run at 1.99
simulated s per wall s at 20 Hz and 1.46 at 40 Hz with the law, 2.37 and 1.85
without it.

### Fluid law revision 3: local transport and an exterior outlet

The registered CTRL_1277 CUSA pulse at action 277 exposed a limitation of revision 2.
It retained 6.666666 mm³ with exact liquid and blood balance. The only wet cell near
the instrument held 0.687288 mm³ at source IJK `[74,73,98]`. The other ten wet cells
were at `k=1–2`, 97.576–99.252 mm from the instrument and in border-connected
background outside the filled source-label envelope. The engine descended to seed
`[67,73,96]` and reached the lower basin over a saddle at 61.590494 mm along its
recorded gravity axis. The shortest six-face route through the admitted flood prefix
from the seed, plus the initial descent, spans 363 mm. The first exterior crossing
is 28 faces from the tip. This route is a connectivity measurement. The revision-2
equilibration rule books liquid at its target across this distance during the same
interval and gives the background the shape of a receiving basin. The engine can
conserve volume and still place it outside the operative field. The exact posed wall
stays 0.771985 mm from the only near-tip liquid cell, including the full cut-wall
geometry outside both fixed microscope viewports. Stationary CUSA aspiration
subsequently removed that cell's 0.687288 mm³. Another 2.298346 mm³ spilled and
3.681032 mm³ remained, with zero liquid or blood residual.

The experimental `configure` action with `fluidLawRevision: 3` records the transport
revision, propagation bound and outlet model. It keeps the hydrostatic volume/height
solve as an equilibrium target. A deterministic reverse search through free faces
chooses paths toward deficits or the outlet. Each completed face interval moves at
most one face toward a target. The interval is the longest affine cell edge divided
by an assumed-research speed cap of 160 mm/s. A one-cell transfer of surplus uses the
existing 0.2-second relaxation constant. Cell volumes and both ledgers retain the
2⁻²⁰ mm³ unit. An influx over cell capacity can occupy free immediate neighbors.
A confined inlet that exhausts that capacity refuses the action. CUSA inflow in this
revision is booked as irrigant. The overflow and displacement guards still use the
current mixed-material raster and placed-object envelopes.

Registered operative hosts with a scalp label use a border-connected exterior collar
derived from the filled source-label union, eroded by one face to exclude adjoining
cells. Generated scenes use the grid edge. This is a modeled drainage boundary. The
source-label mask can have gaps, so the model also requires a free current face in the
admitted flood. The face step models a conservative propagation bound without pressure
or momentum. Validation covers the observed pocket and outflow, closed communicating
arms, a blocked face opened by removal, and liquid and blood balance. Local and inertial
finite-volume transport provide context for the update and its limits.
[Hydrostatic reconstruction](https://doi.org/10.1137/S1064827503431090) · [Local shallow-water flux](https://doi.org/10.1016/j.jhydrol.2010.03.027).

On the same registered CTRL_1277 approach, revision 3 replayed the checked opening
and retained all 6.666666 mm³ from the stationary 2 mL/min, 0.2 s pulse. Seven wet
cells lay around the tip. A separate checked 0.12 s CUSA aspiration drew down the
entire inventory. Both actions conserve liquid and blood exactly, and the removal
and injury ledgers agree with the dry cut. The fixed-camera wall audit finds four
unoccluded points within 0.125 mm of recorded fill at both desktop window sizes.
An independent capacity check samples a hypothetical sleeve annulus outside the
modeled 1.27 mm metal rim. Eight nearby voxels give 7.9963–7.9991 mm³ of available
space within the measured retained-cut support. The accepted pulse uses the
registered tip outlet and successive face transfers. The sleeve's geometry and
delivery pattern remain unmeasured in this instrument model. [Manufacturer sleeve description](https://app.sales.integralife.com/advanced-energy/tissue-ablation/cusa-excel/cusa-excel-system/cusa-excel-technical-brief.pdf#page=2).
The packages and receipts live under `qc/engine-continuation-20261203/fluid-local-transport-v3/`
on the [local data drive](local-storage-ledger.md).

The registered branch continues from its aspirated checkpoint through Frazier purchase,
two traction moves, release and exterior withdrawal at action 292. Both held owners
persist through traction. The branch stays dry and the injury and removal ledgers stay
at their post-cut values. `combined-law3-grip.json` records this guarded sequence.
The mixed-fluid fixture also checks partial aspiration. Removing 0.125 mm³ from a
50% mixture removes 0.0625 mm³ of blood. Separate fresh pools with a common future
basin keep their own mixtures while their occupied faces remain separate.

`matched-render-sequence/` holds fixed-camera Electron stills at positions 276–278,
with the recorded tool shown and with the tool mesh hidden for inspection. Both sizes
display local contact shading during the pulse and clear it after aspiration. The
shader uses the recorded fill and posed wall. Capillary wetting films remain unmodeled. The
cut wall's rest vertices, normals and triangle indices match across phases, and the
accepted wall transport changes. Peak RGB-channel differences at the four supported
wall neighborhoods are 4–13 in the wide window and 5–13 in the compact window for wet
versus dry or aspirated. The dry-to-aspirated control differs by 1–3 and 1–2. These
stills depict accepted checkpoints. Live interaction timing is a separate measurement.

### Fluid law revision 4: the open space of the material field as container

Code: `src/resectionlab/surgical_fluid_container.py`, `surgical_fluid_hydrostatic.py` (gated on
`containerRevision == 4`), `surgical_effects.py` (aperture suction, ooze booking), renderer
`desktop/src/viewer/liquidLevel.ts`, the revision 4 branches of `surgical_resection_assessment._visible_field`
and `surgical_closure_readiness.window_sample`, and the native container flood in `world_native.cpp`. Tests:
`tests/test_surgical_fluid_container.py`, `test_surgical_fluid_container_speed.py` (reference against default
path, tick by tick), `test_surgical_fluid_sight.py`, `test_surgical_fluid_injury.py`,
`test_surgical_fluid_pia.py`, `desktop/src/viewer/liquidLevel.test.mjs` (golden fixture
`liquidLevel.golden.json`).

Opt-in: `configure` with `fluidLawRevision: 4` after stepping revision 2 and a patient position. Revisions 2
and 3 and the legacy law are unchanged; a state without the declaration carries none of the fields below.
Revision 4 keeps revision 2's per-body equilibrium (priority flood, fill-and-spill, outlets) and first-order
settling (`settlingTimeSeconds` 0.2 s, assumed-research). It does not include revision 3's local transport.

#### Container

* A sub-sample is open when it is not material under the declared field: pia-clipped material
  (`materialBoundary` pia-clipped-v1/v2) when declared, else the removal field's remaining-sub-sample masks,
  else whole cells.
* Capacity of a cell, in quanta of 2^-20 mm^3: `floor(open * capacityQ / n^3)`. A free raster cell (unoccupied,
  outside displacing objects) holds a full voxel. An occupied cell holds its open fraction when its owner source
  cell was edited by the removal field, or (pia-clipped only) when its owner is a never-edited clipped/exterior
  pial cell that is face-adjacent to a free raster cell: its outside-pia part is the open exterior space of
  that neighbour. This holds before any cell has been edited. A clipped cell behind other labelled cells holds
  nothing. Liquid moves between face neighbours only where the open sub-samples of both sides of the shared
  face meet (face masks of n x n sub-samples).
* Volume-height relation: a free cell is one element (vertical extent `t`, capacity `capacityQ`). A partial
  cell has one element per distinct height of its open sub-samples (extent `t/n`, `count*capacityQ/n^3`).
  Level `h` holds `sum cap_e * clip((h - z_e)/t_e + 1/2, 0, 1)`. A half-carved cell holds half a voxel, filled
  from its lowest open sub-sample.
* Flood keys: the priority flood, the steepest descent and the drainage order a cell by its open bottom plus
  half a cell (a free cell by its own height). The entry levels and saddles are then the bottoms of the open
  space a basin spills through, resolved to the sub-sample. Example (`test_surgical_fluid_pia.py`): a CUSA
  pit cut through the pia-clipped top layer (pia at 84.2 mm) holds its volume below its rim with no spill,
  and an overfilled pit stops at the rim 84.25 mm (the material top, a sub-sample boundary) and spills
  exactly the excess. Before this rule the saddle was cell-quantised at 83.5 mm.
* Incremental: capacities are derived, not stored. Each tick compares the removal field's per-cell word lists
  by identity with the cached ones (one identity scan; an unchanged field returns at once), recomputes the
  elements of changed sources only, and relocates edited sources in one batched owner lookup when the
  occupancy changed. Partial cells are held as resident sorted arrays (capacity, lift, six face words, packed
  mask, elements) shared by the lookups of one container version. Floods are cached as in revision 2 under
  their own key. A container change keeps a flood when no cell it read changed: its traced cells and their
  face neighbours (free status, capacity, lift and mask). Components and drainage are reused while the wet
  cells and the container are unchanged. The flood runs in the optional native kernel
  `priority_flood_container` (`_world_cpp`), the Python flood otherwise.
  Built December 10 (`python -m resectionlab.build_world_native`), binary SHA-256
  `5194fbee2a1f8404e833d735dfe1806d593f7e73bd76857a23bcf0e505312559`, source SHA-256
  `8ae7807cbc97915b863a924d07f1990ede373dcba5e9a311dc2467088deb128c`; the existing kernels' source is unchanged.
  Run-time memos and counters are lower-case module globals or engine attributes, so the verified-cache
  fingerprint is the same before and after a revision 4 episode (tested).
* Reference: `RESECTIONLAB_REFERENCE_PATHS=fluid-container` selects the per-cell Python lookups, union-find
  components, the flood rebuilt on every container change and the Python flood. The default path reproduces
  it in quanta on every tick (operative episode, three randomized carve/bleed/suction/irrigation sequences of
  90 ticks, and flood-by-flood against the native kernel on carved and pia-clipped scenes).

#### Motion

Capacity is re-derived every tick, and the equilibrium is re-solved against it. When the wall moves into a body
(raster displacement) or a capacity shrinks, the level rises and the volume is conserved. Liquid in a cell that
lost all capacity moves to a free face neighbour. With no free neighbour it leaves as `displacedQ`.
**Limit:** a partial cell follows its owner source to its current raster cell, which is whole-cell motion. The
raster rounds displacements to the nearest cell and does not move cells displaced by less than 0.25 cell. The
sub-cube cut-boundary transport of tissue mechanics is not applied to the open space. Flood order is per raster
cell with sub-sample keys (above); within one cell the open sub-samples are taken to be connected.

#### Ledger and conservation

All entries are non-negative integer quanta in `state.fluidLawV2.ledgerV4`:
* **Sources:** `woundQ` (wounds, graph ports, declared sources), `oozeQ` (vesselBleedingV1 inflow, booked apart),
  `irrigationQ` (irrigation instrument), `cusaIrrigationQ` (from the CUSA's own counters), `roundingQ`,
  `unattributedQ`.
* **Sinks:** `suctionQ` (noted by the suction), `cusaAspirationQ` (from `cusaV4.fluidAspiratedMm3`), `spilledQ`,
  `displacedQ`, `roundingQ`, `unattributedQ`.

Every tick the change not explained by the kinds is compared with a rounding bound of one quantum per loaded
cell plus three. Within the bound it goes to `roundingQ`. Beyond it, it goes to `unattributedQ` and is recorded
as a diagnostic (`diagnostics`, `diagnosticCount`). The instruments' counters are reconciled: the change in
`fluidRemovedMm3` must equal the noted suction plus the change in CUSA aspiration, or an
`instrument-counter-mismatch` diagnostic is recorded. The conservation check
`held == initial + sources - sinks` is exact in quanta and runs every tick. It also checks that the dict
equals the sum of the body volumes. A failure is recorded as a `conservation` diagnostic, and
`conservation.violations` is counted.

#### Sources in the container (injury path)

Every writer of liquid deposits through `surgical_effects._free_outlet` (graph ports, declared sources) or its
own outlet rule (vessel bleeding). Under revision 4 `_free_outlet` accepts the open space of a partly carved
cell: the source's own cell when it has capacity, else the first face neighbour (in axis order) that is a free
raster cell or has capacity. Under revisions 2 and 3 it is unchanged (the first free raster neighbour).
Tested (`test_surgical_fluid_injury.py`, generated vessel-lumen control in generated parenchyma, head turned so
`up` is +k): a `vesselLumenV1` graph-port breach cut with micro scissors inside a carved cavity and the
`vesselBleedingV1` ooze of a partly carved tumour floor put liquid only into the cavity (emptied cells and the
open space of partial cells). The level rises at about 8 mm^3/s and hides the 12 columns over the vessel.
Frazier aperture suction and CUSA aspiration take it (`suctionQ`, `cusaAspirationQ` equal the instruments' own
counters). The existing bipolar haemostasis seals both lumen stumps and both ooze faces, after which `woundQ`,
`oozeQ` and the graph's generated volume do not change. `woundQ` equals the graph's emitted minus
blocked-outlet volume and `oozeQ` equals vessel bleeding's `depositedMm3`, each within one quantum per tick
(whole-quantum booking of float deposits). The graph's conservation residual stays below 1e-9 mm^3 and the
ledger has no diagnostic.

Booking limit: vessel bleeding notes all its inflow as `blood`. Under revision 4 `tick_fields` books all of it
as `oozeQ`, cut-vessel wounds included, until `surgical_vessel_bleeding` notes ooze as `ooze` itself
(`NOTES_OOZE_KIND`). Its outlet search and `surgical_vessel_lumen.outlet_cell` read the raster only, so they
pick a free raster cell (correctly booked) rather than the open space of a partial cell. Both are open: on
the real head this deposits ooze outside the carved cavity.

Closure readiness (`_field_criteria_v2`) under revision 4 takes its wall and its sightlines from
`surgical_fluid_container.Sight`: the wall includes the edited cells and the hidden-wall test marches through open
space only (`unseeable(engine, occupied, wall, sight)`).

#### Suction through the aperture

The fluid capture region is the cylinder `r <= R`, `0 <= z <= reach` ahead of the mouth centre along the mouth
axis. Liquid is taken only when a point of the region lies in a body's liquid (or below a fresh deposit's own
fill). The captured body is drawn down from its highest liquid. For the Frazier, `R` is the mouth's inner radius
(`frazier_suction_mouth`, 0.959 mm) at the lumen's distal end. `reach = apertureReachBoreRadii * R` with
`apertureReachBoreRadii = 1` (assumed-research: no measured capture range of a suction mouth in a pool).
Debris keeps the voxel-sphere uptake (debris is not transported by the fluid law). CUSA: `aperture_aspirate`
takes liquid through the CUSA bore under the flat tip (`flat_tip.inner_radius`, the tip axis, reach the zone
depth); debris keeps the mouth cells. In one CUSA interval irrigation is deposited first (nearest free raster cell
of the sleeve, else it runs off the shaft as `irrigationEscapedMm3`), then the aspiration capacity
`aspirationCapacityMm3PerSecond x aspiration x dt` carries the fragmented solids and what remains takes liquid
through the aperture, the fresh irrigant included.

#### Renderer

`fluidBodiesV2` keeps `revision: 2` (record schema) and adds `containerRevision: 4`, `subSamplesPerAxis`, and
per body `container`:
* `partial`: [cell, capacity mm^3, open-sub-sample words];
* `volumeHeight`: [h, held mm^3] breakpoints;
* `heldAtLevelMm3`.

It also adds `ledgerV4`. Under revision 4 the level-liquid domain is the body's own cells: no `LEVEL_DOMAIN_MM`
reach and no box filter. The cavity clip removes the material part of partial cells.
`containerDrawnVolumeMm3` equals the ledger volume of a settled, non-spilling body within one quantum per cell
(golden fixture test). The shader's cavity clip is the drawn wall's smoothed field, so the shaded volume can
still differ from the container by the wall extraction's smoothing (about one sub-sample). It is not measured on
the GPU.

#### Visibility

Under revision 4 sight crosses open space only, down to the sub-sample (`surgical_fluid_container.column_sight`
and `Sight`). Revisions 2 and 3 are unchanged.
* Operator observation (`_visible_field`): each column is walked as n x n sub-columns from above. The surface is
  the first cell that closes every sub-column. Liquid at levels above the surface hides it by the existing rule,
  and a surface cell with capacity counts its own liquid, spread over its open space at density
  held/capacity. Clear irrigant is seen through.
* Closure readiness (`window_sample`): the wall is the occupied wall cells plus every edited cell and its
  occupied face neighbours. Its faces look into free cells or cells with capacity. The sightline march stops at
  the first material sub-sample. A partial wall cell's own liquid is fill x open fraction x the path across the
  cell.
* Tested (`test_surgical_fluid_sight.py`): a pool lying only in partial cells (six 3/4-open slabs, 9 mm^3 of
  blood each) hides the floor of all 36 columns and is reported as visible liquid. In the window, seen cells
  drop from 432 to 360 with 72 hidden by liquid. Frazier suction of the pool restores the view. Columns without
  evidence keep `UNKNOWN`/None.

#### Parameters

| Parameter | Value | Provenance |
| --- | --- | --- |
| `apertureReachBoreRadii` | 1 | assumed-research |
| `settlingTimeSeconds` | 0.2 s | assumed-research (revision 2) |
| quantum | 2^-20 mm^3 | numerical |
| rounding bound per tick | loaded cells + 3 quanta | numerical bound of per-cell `rint` and counter rounding |

#### Measurements of the default path (generated scenes, this Mac, December 10, after the speed work)

`testcases/outputs/surgical-sandbox-20261210/fluid/bench2.py`: 40^3 grid, sphere carved sub-sample by
sub-sample, a pool settled for 120 ticks, then 200 timed ticks at 20 Hz. Scenarios: settled; bleed (0.2 mm^3
of blood noted every tick); bleed+suction (an aperture take every tick as well); carve (a 0.6 mm sub-sample
sphere carved into the wall at the waterline every tick). The machine was shared with other jobs, so maxima
are noisy.

| Cavity | settled | bleed | bleed+suction | carve every tick |
| --- | --- | --- | --- | --- |
| R 7 mm, 694 partial cells | 0.63 / 0.80 | 0.73 / 1.10 | 0.74 / 1.29 | 3.5 / 12 |
| R 12 mm, about 1,980 partial cells | 1.5 / 2.1 | 1.7 / 2.1 | 2.4 / 3.0 (one 29 ms outlier) | 11 / 28 |

Median / max ms per tick. Before the speed work, the original per-cell path took 5.4 / 19 ms (R 7 mm, earlier
table) and 12.7 ms median under continuous bleeding (R 7 mm, profiled). With the per-cell path but the
resident arrays, carving every tick took 14 / 41 ms (R 7 mm) and 44 / 85 ms (R 12 mm); the native flood and the
flood reuse bring it to the values above.
Remaining cost in a carving tick: the table's relocation loop and the resident-array rebuild over all edited
sources (both O(edited sources) in Python), component and drainage recomputation, and the flood.

##### Earlier measurement (before the speed work)

`testcases/outputs/surgical-sandbox-20261210/fluid/bench_tick.py`: a 40^3 tissue grid with a sphere carved
sub-sample by sub-sample (n = 4) and a chimney to the top. Irrigant is deposited at the floor, and the law ticks
at 20 Hz for 200 ticks. The median is over ticks 100-200.

| Cavity | Revision 2 ms/tick (median, max) | Revision 4 ms/tick (median, max) | Level rev 2 / rev 4 / analytic cap |
| --- | --- | --- | --- |
| R 4 mm, 60 mm^3, 218 partial cells | 0.42, 5.4 (native flood) | 1.64, 5.9 (Python flood) | 19.31 / 18.44 / 18.45 mm |
| R 7 mm, 300 mm^3, 698 partial cells | 0.59, 2.5 | 5.37, 19.2 | 18.00 / 17.12 / 17.12 mm |

Revision 4 stays inside a 25 ms world tick on these scenes, but the 19 ms maximum leaves little margin. Revision 2
puts the level about 0.9 mm too high because a partly carved cell holds nothing.

#### Irrigation accounting on the CTRL_1277 stand-off state (December 10, headless)

`testcases/outputs/surgical-sandbox-20261210/fluid/ctrl1277_irrigation.py` steps the scenario-4 session's
actions headless: the setup withdraw, the six integrated configure actions (state ids equal the session's), the
approach and the 70 live-loop quanta of the `cut-a` gesture. From the approach on, state ids differ from the
session's because the desktop enters the pose through rounded Euler and position fields. The carved volume
still matches: 135 sub-samples, 2.109 mm^3.

* Irrigation: 233.3 mm^3 (2 mL/min while active). Each interval deposits it in a free raster cell of the CUSA
  sleeve (escaped 0, refused 0). In the same interval the CUSA's own aperture takes it back (233.3 mm^3,
  `cusaAspirationQ`). Spilled 0, held 0 at every quantum. Fluid law 4 has no evaporation sink.
* Why: the aspiration capacity is `aspirationCapacityMm3PerSecond x aspiration` = 40 mm^3/s at aspiration
  0.5. The fragmented solids take it first (about 0.3 mm^3/s here), and the rest exceeds 33.3 mm^3/s of
  irrigation. The CUSA's own irrigant can stay only when irrigation exceeds the capacity left after solids:
  at 2 mL/min that needs aspiration below about 0.42, or solids above about 6.7 mm^3/s. On the generated coupon,
  sparing-amplitude passes left 0.8 of 207 mm^3.
* Capacity: the container is the open space below the material rim. A 2.1 mm^3 pit holds at most about
  2.1 mm^3. The operator observation (`_visible_field`) obscures a column only when liquid above its floor
  reaches one voxel volume (1 mm^3 here), so even a full pit could hide at most two of the 29 field columns.
* Irrigation instrument at the same site (3 s, 60 mm^3): nothing is lost, but it does not pool at the site.
  The body runs through unlabelled (label 0) cells down the gravity direction, about 100 mm deep (heights
  -33 to 68 mm along `up`, 64 cells, capacity 63.9 mm^3). The field shows 0 obscured columns. The law treats
  unlabelled voxels inside the head as empty space. Their true content (CSF, unsegmented tissue) is UNKNOWN in
  this reconstruction.

#### The bleeding complication (generated pial coupon, integrated declarations)

`tests/test_surgical_fluid_complication.py` uses the registered cortical coupon with a generated wall vessel
(0.4 mm lumen, assumed research gradient) and the integrated declarations in the order of the practice
configuration. The opened field is a fixture state, so save and restore go through the checkpoint path. Action
sequence:
1. CUSA (amplitude 1, aspiration 0.5, irrigation 2 mL/min): six columns 0.8 mm apart to 82.3 mm, then the
   sparing amplitude 0.3 to 81.7 mm, 0.2 mm above the vessel wall. 36.7 mm^3 carved, no spared-wall failure.
2. Micro scissors, blade plane normal along the vessel: place above, then `apply` with `jawOpeningMm` 0.4 down
   to 0.6 mm past the lumen centre. The jaws close over the motion and the embedded rod yields about 0.8 mm
   ahead of them, so a stop at the centre leaves the crossing outside the working capsule. Then open the jaws
   in place (`jawOpeningMm` 1.5), lift and withdraw.
3. Bleed: in 6 s about 90 mm^3 enters. The pit fills to the material rim (84.25 mm), the rest spills, and all
   9 field columns are obscured.
4. Frazier, 1 s down to 83 mm and 1 s held: `suctionQ` 32 mm^3, level 83.0 mm.
5. Bipolar (`jawOpeningMm` 0.12, power 1, 2.2 s) at each stump's wall owner cell: seal fractions 1.0 and 1.0.
   After this, `woundQ` and the graph's generated volume stop changing.
6. Frazier again: level 81.9 mm, the floor shows in 4 of 9 columns.
The ledger has no violation or diagnostic. `woundQ` equals the graph's emitted volume within one quantum per
tick. Checkpoint restore and replay from the carved checkpoint give the same state id. Cost while bleeding:
3.4-3.8 ms per 25 ms world tick on the coupon and 2.4-3.2 ms on CTRL_1277, with no lumen open there.

Known gaps (outside the fluid files):
* A CUSA selectivity failure on a lumen wall owner (full amplitude dwelling about 1 s on a 1 mm wall)
  removes the cell and records `vessel_injury`. It opens no lumen breach, because vessel bleeding skips
  lumen-owned cells, and the lost owner then blocks the scissors cut. That lumen never bleeds.
* The operator-environment observation (`surgical_operator_env._visible`) ignores liquid. A patch proposes the
  assessment's one-voxel opacity rule under revision 4.

##### Closed regions that receive more than they can hold

A sealed region (flood end `closed`) used to raise `FLUID_LAW_CAPACITY_EXHAUSTED` once its sources delivered more
than its capacity. It now fills to its top, and the excess leaves as `spilledQ`. The same amount is counted
separately as `closedOverflowQ`. This is a numerical clamp, not a physical outflow: the region's pressure and the
sources' response to it are not modelled. Report every activation. When the volume fits, results are unchanged.
Test: `test_a_closed_pocket_holds_its_capacity_and_books_what_cannot_enter_as_a_counted_overflow`.

##### Real-head complication attempt inside the hydraulic arc of path-494

The target point was 14.7 mm from site A, 0.48 mm from the nearest owned wall cell, and inside the arc [11.28, 14.21] mm.
280 actions; checkpoint and replay ids equal (replay 322 s).
- CUSA carve: 803 mm³ of irrigation, all taken back by the CUSA aperture. The CUSA removed no solid (0 mm³), so it
  did not open tissue down to the lumen.
- Scissors apply: `no_material_effect` twice, so no transection.
- The withdrawal move afterwards lacerated tissue and booked a `vessel_injury`. That started an ooze (`oozeQ`), with no
  lumen source (`sources` 0). Over the run 4,920 mm³ oozed in and 1,863 mm³ spilled out. 3,016 mm³ was held in one body
  whose level (58.6 mm along up) is outside the field. Only 1–4 of the 29 field columns were ever obscured.
- Frazier suction took 0 mm³, because the liquid was not under its tip. With no ports, there was nothing for the bipolar
  to seal.
- Tick cost while oozing was 12–14.5 ms per 25 ms tick (2.4–3.2 ms with no bleed).
Conclusion: on this state the honest injury is a wall breach of an owned wall cell inside the hydraulic arc, reached
through a carved approach. The existing CUSA does not fragment the tissue along that line, and the laceration path
books ooze that pools outside the field. The ooze rate law and where it deposits belong to `surgical_vessel_bleeding`
(not a fluid file). Missing: a lumen-wall-loss breach opt-in, and depositing ooze into the nearest open cavity cell.

### Fluid law revision 5: revision 4 inside the boundaries of the known field

Declared by `configure` with `fluidLawRevision: 5`. It keeps every rule of revision 4 and sets
`containerRevision: 4` plus `boundaryRevision: 1`. Without the declaration nothing changes.

- **Boundary.** A cell of source label 0 (no segmented content) holds no liquid. Labelled cells that the engine made
  free (opened scalp, bone and dura, removed or carved tissue) are the known field. A flood that reaches a label-0
  cell stops there: that cell is an outlet.
  - If the cell is background connected to the grid border, the liquid has left over the head (`spilledQ`).
  - If the cell is an unlabelled space enclosed by labelled cells (`binary_fill_holes`), the liquid has gone to a
    space whose content is UNKNOWN. It is booked as the new out-kind `unknownSpaceQ`, never as held.
- **Falling.** A steepest descent passes through border-connected background, so irrigation released above the field
  falls into it. A descent stops in an enclosed unlabelled space.
- **Settling still applies.** Liquid in a label-0 cell leaves at the law's first-order settling rate
  (tau = 0.2 s), so about rate × tau is in such cells at any moment.
- **Path.** Floods under revision 5 use the Python flood with the outlet mask (`_flood`). The native container kernel
  takes no outlet mask, so it is not used under this revision.
- **Wounds.** A vessel-bleeding wound deposits only into open space touching the wound: its own cells and their face
  neighbours. Revision 4's bounded Chebyshev search through tissue is not used. With no open space at the wound, the
  blood is held at the wound (`reservoirMm3`) and `containedStatus` records that its fate is UNKNOWN (an upper bound):
  tissue tamponade and dissection are not modelled.
- **Real-head numbers** (CTRL_1277 stand-off state):
  - Label 0 has 2,236,603 cells, of which 2,230,144 are border-connected background and 6,459 are enclosed
    (932 components, the largest 720 cells).
  - The free space connected to site A holds 2,211,221 background cells, 3,292 enclosed unlabelled cells (heights
    55–73 mm; site A is at 67 mm) and 23,363 opened labelled cells: scalp, galea, bone, cortex, dura.
  - Under revision 4 all of this was container. The liquid ran about 100 mm down outside the head, or filled enclosed
    gaps of unknown content.

### Vessel wall-loss breach (`vesselWallLossRevision: 1`, in surgical_vessel_lumen)

Declared by a `configure` action. It needs vesselLumenV1 and vascularGraphV1.

- **Without it.** CUSA failure of an owned wall cell opens no bleed. Without local wall support the removed cell is
  ignored by the flow. With local wall support the path's flow edge leaves the graph: no flow, no wound.
- **With it.** Owned wall cells removed by any law breach the lumen at the station nearest the lost cells.
  `scan_wall_loss` runs from `tick_fields` after the graph interval has been consumed.
  - Orifice area = number of lost owners × the smallest cell-face area (an explicit raster proxy), with the radius
    capped at the local lumen radius.
  - Leak = the same Poiseuille law as the blade breach (`BREACH_HYDRAULIC_RADIUS_FRACTION`, assumed viscosity) over
    the declared wall thickness.
  - Inside the declared hydraulic arc it opens the path's one lateral port in the vascular graph, and the edge stays
    in the graph. Further loss widens the orifice.
  - Outside the arc the flow stays UNKNOWN: no port, and the edge is unsupported as before.
- **Outlet and sealing.** Blood leaves through the removed wall into the open cell there, so the cavity holds it. The
  existing bipolar law seals the breach at its rim (`lateral_electrode_contacts`).
- **Sparing rule.** Breach comes only from removal. CUSA dwell at or below the sparing amplitude (0.3) gives no wall
  dose, so it removes nothing and opens nothing. This is tested.
- **Not covered.** A scissors cut through a wall represented only by the embedded rod, with no owned cells in the jaws,
  is still not a transection. The graph requires port cells among the path's `wallOwnerCells`, and bipolar sealing of
  a transection stump needs the port cell in the jaws.

### Real-head approach to path-494 (CTRL_1277)

- **Earlier stop.** The trench of the earlier run stopped 8.2–9.7 mm along the line to the arc, inside open
  ("Dura (assumed)", free) cells. The stop was not dura, label 0, a spared kind or the pia. The CUSA tube (outer
  radius 1.0 mm, open bore 0.785 mm) rested its shaft side on grey matter 1.0–1.3 mm from the axis, which the face law
  never cuts. The pre-existing corridor is narrower than the tube, so every apply dwelt with no candidate sub-samples.
- **Reachability by rule.** The nearest owned wall cell of a lumen with hydraulics, inside its arc, on a straight line
  from site A that crosses only open cells, exterior or fragmentable kinds: path-494, cell 2256602, 15.3 mm from
  site A, station 12.98 mm in arc [11.28, 14.21]. The line crosses 6 exterior cells and 9 open cells.
- **Honest approach.** Widen the corridor layer by layer (five columns 0.9 mm apart per 0.3 mm layer), so the face
  cuts ahead of the shaft. Then dwell on the wall at full amplitude.

### Real-head end-to-end run (December 11; fluid law 5, wall-loss revision 1)

165 actions; save/restore state id equal. The replay from the setup checkpoint was
not run.

- **Layered carve.** It still wedged: 117 of 160 carve steps were partial. The tip reached 11.7 mm of the 15.3 mm
  line and fragmented 0.98 mm³ in total. CUSA irrigation was 523 mm³, all taken back by its own aperture.
- **No breach.** The four 1 s dwells toward the wall stopped short of it. There was no spared failure and no
  wall-loss breach.
- **Existing breach.** path-494 already carries a blade lateral breach from the recorded operation (opening radius
  0.08 mm, station 15.38 mm). By design it holds the path's one lateral opening.
- **Unplanned bleed.** The Frazier and bipolar approach moves on unplanned lines lacerated tissue and opened a
  vessel-bleeding wound: woundQ 1,069.5 mm³. Revision 5 booked 1,057.6 mm³ of it as `unknownSpaceQ` (it reached
  enclosed unlabelled space) and 10.9 mm³ as suction. 1.0 mm³ was held, and 1 of 680 opening columns was obscured.
  The ledger had no violations or diagnostics.
- **Tick cost.** 2.3–2.4 ms per 25 ms world tick, and 7.2 ms in the last second with the wound open.
- **Conclusion.** On this state the existing instruments cannot reach path-494's owned wall along a straight
  approach from site A. The tube's shaft side meets cortex that the face law does not cut. The wall-loss breach is
  proven on the generated coupon only.

### Finite unknown space (`fluidBoundaryRevision: 2`) and wall-loss revision 2 (December 12)

Two opt-in declarations close the bleeding chain that failed on the real head. Both are recorded in the state by a
`configure` action. A state without them replays unchanged: 11 generated endpoint ids are equal against the
modules before the change, four of them revision-1 scenes that reach each changed situation.

**`fluidBoundaryRevision: 2`** is declared together with `fluidLawRevision: 5`. A bare law 5 keeps boundary 1.

- Under boundary 1 an enclosed unlabelled space absorbs liquid without limit. On late CTRL_1277 a 720 mm³ pocket
  took 12 times its own volume and no pool formed.
- Under boundary 2 each enclosed unlabelled component absorbs at most its own voxel volume. The fill is kept per
  component in the state (`unknownSpaceFillQ`). A full component acts as a wall and the liquid stays in the known
  field.
- That capacity is an **assumed upper bound**. The true capacity and content of the space are UNKNOWN, and the
  space is not relabelled as anatomy. `ledgerV4.unknownSpace` reports each component's fill and bound.
- A boundary-1 state may be upgraded by a recorded configure only before its first export to unknown space.
  After that the past fill per component is UNKNOWN and the upgrade is refused.

**`vesselWallLossRevision: 2`** changes what revision 1 does in four situations. Revision 1 stays as first
committed.

- **One opening per path.** Lost wall owners on a path that already has a blade or rod breach widen that breach
  (`wallLossMerged`). Revision 1 skips the path. An existing hydraulic port is reused; an opening with no modeled
  port keeps UNKNOWN flow.
- **One law per vessel.** A removed cell of an angiography segment that shares cells with a modeled lumen opens
  no second free-bleed wound. It is recorded in `vesselBleedingV1.lumenLawNotes` with UNKNOWN flow.
- **Sealing at the lost wall.** Powered, closed bipolar jaws at the lip of the lost wall seal the port.
- **UNKNOWN haemostasis is reported.** An electrode within 2 mm of an opening or wound it cannot hold emits
  `haemostasis_unknown` with the reason. The 2 mm (`SEAL_ATTEMPT_MM`) only decides when the report is issued. It
  has no physical meaning.
- Revision 1 may be upgraded by a recorded configure with both tools withdrawn, and only while nothing would have
  differed: no removed wall owner on a breached path, no removed non-owner of a shared segment, and no open
  free-bleed wound whose rim is only lumen wall. Otherwise the action is refused with
  `VESSEL_WALL_LOSS_UPGRADE_REQUIRES_UNAFFECTED_STATE`.

**Real-head chain (late CTRL_1277, stepping revision 2, 40 Hz, both declarations, Frazier contact revision 1).**
Headless engine run of 73 actions (71 accepted, 2 CUSA dwell partials, none refused). A fresh engine reproduced
all 73 action ids and the saved endpoint reopened at the same id. Nothing here was observed in the desktop.

| Stage | Result |
| --- | --- |
| CUSA dwell on the wall | Two wall owners lost. The existing lateral opening of path-494 grew from 0.08 to 0.62 mm radius; modeled flow 7.94 mm³/s (assumed-research) |
| Pocket and pool | The 720 mm³ unlabelled component filled to its assumed bound. After 150 s the field held 198.1 mm³ and hid 39 of 680 opening columns (9 of 24 near the wound) |
| Frazier, port open | 34 mm³ taken; 17 opening columns cleared. After withdrawal the open port refilled the pool to 39 of 680 |
| Bipolar | Port seal 1.0, modeled flow 0. The field settled at 185.7 mm³, 18 of 680 columns hidden |
| Frazier after the seal | 2 mm³ taken; 183.7 mm³ remained |

Ledger, in mm³: 1,412.28 wound inflow + 590.00 CUSA irrigation = 183.74 held + 36.00 Frazier + 590.00 CUSA uptake
+ 461.46 spill + 10.66 displaced + 720.42 exported to unknown space. Zero conservation violations and zero
diagnostics over 8,162 ticks. A closed-region overflow clamp of 1.22 mm³ is counted inside spill (a numerical
clamp, reported apart).

Cost, measured in Python: the instrument-free state with a full pocket and a pool takes 4.3 to 4.6 ms per tick.
With the CUSA inserted the wall-loss scan costs 8.8 ms per tick and the tick is dominated by Hex8. Native share
was 1.9 % inserted and 4.4 % at rest.

Limits: the vessel's clinical flow and the pocket's capacity are UNKNOWN. The integrated configuration still
declares fluid law 4; it changes when the joint qualification runs with these declarations. The pool and the
wound are not yet shown to be drawn in the app.

The focused drilling tests exercise zero-input behavior, force/RPM response, persistent work, conservative contact power, exact debris volume, energy balance, deterministic caps, frontier stopping, thermal partition invariance, and simultaneous-source thermal integration. End-to-end patient receipts are required in addition to these module-level tests.

## Patient run on this Mac (18 October 2026)

The existing Zenodo 17486320 sub-06 derivative was used unchanged: 220 × 220 × 181 cells at 1 mm. Brain, meningioma, CT bone and vessel regions are the existing unreviewed segmentation estimates. The inherited CT registration uncertainty and 8.9% brain/dense-bone overlap remain visible. No anatomy or initial surgical exposure was added for these tests. This does not establish segmentation accuracy.

`outputs/surgical-patient-v2/verification.json` records passing public-action episodes, preview/commit identity checks, conserved ledgers, and fresh-process native save/reopen replay. Five vessel faces totaling 5 mm² clustered into one outlet; generated fluid stopped increasing after bipolar sealing, while severed patency stayed false. The drill removed 34 mm³ of bone, spent 17.28 J cutting work, and retained unfinished work. The uncalibrated maximum temperature proxy reached approximately 124 °C; this value illustrates the declared heat model and must not be treated as a tissue injury prediction. The retraction episode moved 36 nodes, with peak displacement 0.588 mm and nonheld-neighbor displacement 0.176 mm; after release and relaxation the maximum was 0.000496 mm.

Run the additional parameter checks with:

```sh
PYTHONPATH=src .venv/bin/python scripts/verify_patient_physics_v2_sensitivity.py
```

The saved `sensitivity.json` compares the same patient geometry. Pressure 500→1500 Pa increased generated fluid 0.250→0.749 mm³; 30000 rpm/2 N→60000 rpm/5 N increased removal 7→34 mm³; tissue stiffness 0.5×→2× decreased displacement 0.615→0.540 mm. Repeated open-jaw mechanical contact produced zero, intermediate, and full modeled injury with no geometric transection. This demonstrates parameter sensitivity, not validated physiological response.

Desktop verification opened the native drill episode, changed force and target coordinates, previewed 17 mm³ additional removal, applied it, undid to 34 mm³ total removal, redid to 51 mm³, and saved `patient-desktop-v2-verified.ressectionlab`. A separate Python process replayed that native artifact exactly. `desktop-verification.json` records its state identity; `desktop-drilling.png` shows the workspace. The desktop process tree sampled at 2543 MiB RSS (shared pages may be counted twice; this is not peak memory). The scripted patient run recorded preview plus commit times of roughly 0.01–2.7 seconds per action, including a long approach; these are backend timings, not frame latency. Surface rebuilding remains asynchronous and can take longer.

The regression run passed 230 backend tests covering surgical tools, adapters, physics, rehearsal, imaging and workspace imaging. The final geometry-radius guard also passed with the integration suite (14/14 tests). The desktop suites passed 681 tests (including 16 surgical renderer tests). The desktop production build passed with its existing large-chunk warning. No training run was started.

Open `patient-brain-retracted-verified.ressectionlab` to inspect the persistent hold, `patient-brain-verified.ressectionlab` for the relaxed state, `patient-vessel-verified.ressectionlab` for the sealed wound and fluid ledger, or `patient-desktop-v2-verified.ressectionlab` for the manually verified drilling state. All are inside `outputs/surgical-patient-v2/`. In Rehearse, expand “Recorded V2 mechanics and fluid budget”, scrub the timeline, then use Preview/Apply for a further action. Source images stay unchanged beneath the modeled overlays.

The retracted patient artifact was also opened in the desktop. Applying a one-second Release changed the displayed maximum displacement from 0.58832 mm to 0.01688 mm with an accepted action; `desktop-brain-release.png` records the relaxed state. The 69 active solver nodes include anchored nodes; 36 nodes had nonzero displacement in the scripted receipt.

A drawn drill path stops at an unfinished waypoint instead of skipping ahead to a later path leg. Ordinary work-limited dwell is excluded from the collision metric. A requested drill radius beyond the declared bone-profile limit is rejected before execution so cutting work and collision geometry cannot use different burr radii.

## Generated glioma material assignments

The generated convexity walkthrough opts into `gliomaMaterialsV1` alongside V2. Its source file records each assignment, the modeled pressure boundaries, and the vessel-to-tissue attachment pairs. The original categorical array stays immutable. An action queries current source membership through the same displacement raster used for collisions, field outlets, and saved scene state.

| Quantity or mechanism | Walkthrough assignment and interpretation |
|---|---|
| Equilibrium shear modulus | Brain 300–750 Pa and tumor 250–1,200 Pa. A smooth 8 mm source-coordinate wavelength selects within the overlapping ranges. These are generated scenarios. In human ex vivo rheology, Budday et al. fitted equilibrium shear moduli of 300 and 700 Pa in two regions. Cieśluk et al. found heterogeneous tumor indentation responses under a different loading protocol. [Human rheology](https://pubmed.ncbi.nlm.nih.gov/28658600/) · [Fresh tumor indentation](https://doi.org/10.2147/IJN.S270147) |
| Hold and recovery | A Maxwell branch in parallel with the equilibrium lattice uses a 10 s time constant and a transient-to-equilibrium stiffness ratio of 2.8. Lattice drag damps tool motion. The same spectrum applies to local distortion and volume resistance. This reduced single-branch model is informed by measured relaxation. [Human rheology](https://pubmed.ncbi.nlm.nih.gov/28658600/) · [Human multiaxial loading](https://pubmed.ncbi.nlm.nih.gov/27989920/) |
| Topology and volume | Cuts omit surviving axial bonds. Removal deletes source nodes and their material memory. Each retained node estimates the local deformation gradient from its available face neighbors. Missing directions have zero estimated slope. The numerical domain limits the gradient norm to 0.2 and the estimated local volume ratio to 0.82–1.18. The artificial patch edge anchors neighboring tissue. A weak foundation represents unresolved support. The walkthrough has no imposed gravity or interstitial fluid load. Fluid redistribution and loading rate matter in human quasi-static measurements. [In vivo positional loading](https://pubmed.ncbi.nlm.nih.gov/36514891/) |
| Aspiration | Current accessible tip contact receives one shared finite reference-volume budget. A completed brain voxel costs 1.0–1.25 reference volumes and a tumor voxel 1.0–1.4, with spatial variation. Both are susceptible. Work expended overcoming resistance, physical solid volume, pending work, discarded work and unused capacity are separate ledger terms. The transfer coefficients are engineering assumptions. [Experimental aspirator feedback in tissue models](https://pmc.ncbi.nlm.nih.gov/articles/PMC9463293/) |
| Vessel mechanics | Explicit attachments transfer motion to the cortical artery and vein. Positive axial stretch increases an assigned tether load with stiffness 0.06 N for the artery and 0.025 N for the vein per unit strain. Uncut stretched segments use a fixed-lumen-volume cylindrical approximation in which conductance scales as the inverse cube of stretch. The generated injury threshold is 0.18 tensile strain at the bound face. The artery/vein contrast and thresholds lack specimen calibration. Human passive cerebral artery tests support distinguishing axial loading and pressure. [Human artery biaxial loading](https://pubmed.ncbi.nlm.nih.gov/18855141/) |
| Pressure, bleeding and hemostasis | The cerebral network assigns inlet/bed/outlet pressures of 2,400/1,400/400 Pa initially. Storage over compliance determines subsequent node pressures. The normal closing force includes gauge pressure times assumed lumen area, 0.8 mm² for artery and 1.2 mm² for vein. Cut faces open source-owned ports, a seal changes that port’s leakage, and the cut edge remains disconnected. The separate scalp branch has an assigned supply of 1,800 Pa and a blind distal bed. A cut crossing its mapped margin opens it. A retained local Raney clip suppresses inflow until retrieval. Flow outputs remain regional engineering proxies. |

The biopsy neck binds a separate generated microvascular bed to two tissue cells. It starts with 8 mm³ of blood at 1,000 Pa and has no external inflow. Separating that specific tissue bond exposes the finite bed. Bipolar contact can seal the retained stump. A hemostatic dressing at the same stump reduces leakage while it exerts local pressure. The cortical artery and vein keep their own source identities and circuits.

Run the generated indentation, recovery, timestep, connectivity, aspiration, vessel traction and cold-replay controls with `.venv/bin/python -m pytest -q tests/test_surgical_glioma_materials.py`. The tests establish numerical behavior of the assigned models. Physical measurements from the generated case do not establish agreement with a surgical specimen or a patient.

### Distributed source-bound vessel motion

Set `gliomaMaterialsV1.vesselMotionModel` to `distributed-source-rods-v1` for an explicit source-chain rehearsal. Consecutive vascular graph sites share axial springs, and branches that share a source site share a mechanical junction. The bending solve preserves the magnitude of each rest angle between incident segments. Parallel springs attach each vessel site to its declared tissue supports. Removing a support or cutting its attachment removes that spring. The vessel retains its accepted position and velocity and continues evolving under the remaining loads. A local compliant contact law transfers working-tip force from the dissector and the unpowered bipolar forceps.

The fixed integration step is 1/120 s. The assigned per-site mass and drag are 0.000035 N·s²/mm and 0.0025 N·s/mm. The support stiffness is 0.035 N/mm, the tip contact stiffness is 0.18 N/mm and the radial contact stiffness is 0.25 N/mm. Local radius reduction is bounded to 25% of rest radius. The declared axial stiffness and traction limit remain engineering parameters. These values support reproducible research controls. Patient wall stiffness, tissue attachment strength, and flow are unresolved.

An optional `vesselRodGeometry` supplies a source description and a `sites` map of mapped source cell IDs to RAS-mm center and radius. With the `centerline-tubes` wall geometry (see [native vascular geometry](native-vascular-geometry.md#centerline-tube-model)) the site positions, calibres and wall come from one stored tube model (which sites exist, and their bonds, still come from the local source chains); an edit cuts that model rather than re-extracting the wall. Contact is compliant as below, then a hard shell projection: after each compliant tick a damped least-squares step, smoothed along rod bonds, moves the rods so that every transported wall vertex inside a working shell leaves it (0.01 mm margin). The projected pose must pass the same section-motion and continuous wall-sweep checks. When it cannot, the tool stops as at the compliant limit and the step is `partial` or rejected; the limited tick is charged to the hand whose shell the push could not clear. Contact, compression and the certified fraction use the projected pose, and the projection stays out of the carried velocity (only the accepted share of the compliant solve is inertial). The shell then overlaps the displayed and collision wall by at most `SHELL_TOLERANCE_MM` (0.05 mm). Other wall geometries keep the axis-only limit. A case with retained native scores uses the same owned 0.5-isosurface triangles for display and instrument contact. The engine supplies accepted wall-owner displacements through `view().vesselMechanics`. Removing a vessel cell re-extracts the score wall with that positive excluded. A transection whose local wall forms two closed contours creates capped stumps by clipping the native triangles. An unresolved cut uses displaced source cuboids for the affected connected ownership group and retains the native score wall for other groups. The graph preserves severed source bonds. The coupled contact profile below handles local soft-tissue loads.

Run the native-wall, passive contact, support-release, cut-topology and replay controls with `.venv/bin/python -m pytest -q tests/test_surgical_vessel_rods.py`.

#### Native annular section mechanics

The native annular section profiles require explicit source-bound sites, vertex transport, and continuous wall clearance. Saved scenes retain the response of their recorded profile. The model interprets the estimated site radius `r` as a lumen-radius proxy and uses an assumed wall thickness `t = 0.15r`. The rod uses `EA` for extension and `EI` for bending, with `A = π[(r+t)²−r²]` and `I = π[(r+t)⁴−r⁴]/4`. Half segments contribute compliance in series through a bend. Branch sites share positional degrees of freedom.

| Assigned quantity | Default | Basis |
| --- | --- | --- |
| Axial tangent modulus | 1.8 MPa artery, 0.7 MPa vein, 1.0 MPa unclassified | Passive human pial arteries measured 1.8–5.5 MPa around the approximate in vivo state. Pial arteries were stiffer than pial veins in uniaxial tests. The venous and unclassified values are sensitivity assumptions. [Biaxial experiments](https://pubmed.ncbi.nlm.nih.gov/18855141/), [axial experiments](https://pubmed.ncbi.nlm.nih.gov/12751292/) |
| Wall thickness to radius | 0.15 | Assumed annular section with unresolved wall thickness |
| Effective radial relaxation | 0.08 s | Assigned radial response time. Bridging-vein tension experiments measured viscoelastic effects under distinct loading conditions. [Relaxation experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC8472519/) |
| Contact friction coefficient | 0.15 | Assigned sliding parameter with a regularized Coulomb bound |

Closest points on the current indexed wall define a force patch per working-tool capsule. Relative feature areas and penetration distribute the bounded load, and barycentric weights transfer it through the same vertex transport used by collision and display. The radial load and effective axial area loss drive bounded lumen narrowing. Accepted lumen radii and segment lengths scale the assigned hydraulic resistance by integrated inverse fourth-power radius along each taper. An open cut uses the accepted endpoint lumen area to scale its modeled outlet conductance. Source-only ordinary rehearsals can declare zero flow when pressure and vascular boundaries are unavailable.

The v2 profile can resolve normal contact between disconnected native walls. If the original step fails the continuous wall check, the solver finds nearby triangle pairs on distinct connected components. A separating direction from the last accepted pose defines a unilateral constraint. The solver transfers opposing normal loads through each triangle corner's vertex-to-rod weights and the factorized damped rod stiffness. An assigned separation of 0.0002 mm provides numerical clearance for the projected constraint. The same translation field moves the visible wall and its collision triangles. This uses the rod's projection-based integration with a bounded contact solve. [Projective dynamics](https://doi.org/10.1145/2601097.2601116)

The continuous guard checks local facet collapse, folds across shared edges, and crossing between nonincident triangles. It rechecks the projected increment and can try smaller increments if the correction fails. The prior pose stays in force if no trial passes. The working instrument axis also needs clearance from retained vessel anatomy. Same-component wall contact, inter-vessel friction, pressure-dependent narrowing from neighboring vessels, and pulsatile coupling remain unresolved. Vessel material and support values are assigned research parameters.

New ordinary patient preparations record `continuous-source-triangles-v2` in the scene and native-wall receipt. Pairs of faces that share just one vertex must stay on opposite sides of a plane through that vertex, with both rays of each face strictly on its own side. The sweep checks the signed projections at both ends of a linear interval and subdivides when one plane cannot certify the whole interval. A crossing or an unresolved interval fails the clearance check. The reference implementation and native backend apply the same certificate. Previously saved scenes with `continuous-source-triangles-v1` use their original check during replay.

Ordinary native-wall preparations declare `passive-dissector-rigid-tick-v2` for contact timing. During a passive move or withdrawal with fixed tool dimensions, each completed 120 Hz rod tick samples the working capsule at the corresponding translation and orientation on the checked path. Friction uses the tip position and angular velocity at that same tick. The contact search bounds the entire swept translation and rotation before evaluating the sampled capsules at their physical radius. The saved fractional remainder carries the phase across movement increments and pauses. Saved `passive-dissector-fixed-tick-v1` scenes retain axial sampling and use the original endpoint sampling for other motions. Tissue reactions are still averaged over each engine increment, so differences with waypoint density can remain in the coupled response.

#### Native wall contact with surrounding tissue

The v3 contact model associates near-rest native wall triangle samples with exposed
soft-cell faces. A bounded, compressive normal force acts on the wall and an
opposing average reaction advances the soft-cell lattice in the same 120 Hz
increment. The normal stiffness uses an effective modulus of three times the
assigned equilibrium shear modulus, weighted by projected contact area and
cell width. The existing assigned shear range remains a research input.
Vacated support cells cease to carry force. Existing saves keep the model
stored in their physics profile.

In the generated paired control, peak tissue motion was 0.022 mm on initial
loading and 0.054 mm on continued loading. The same 12-action TopCoW-014
requests accepted and cold-replayed with both contact profiles. Peak tissue
motion with the new profile was 0.177 µm. The paired controls and M2 Pro timings
are indexed under the [private storage ledger](local-storage-ledger.md).
The v4 profile added a translational slip force opposing relative tangential velocity,
bounded by the normal force times an assigned friction coefficient of 0.15.
The force uses the trial rod velocity and the preceding lattice velocity, with
a 0.5 mm/s regularization scale. V3 and v4 with zero friction reproduce the
same state. Static sticking, inter-vessel friction and continuous collision
against a deforming tissue wall remain outside this approximation.

In the paired synthetic control, v4 increased mean tissue displacement along
the two prescribed slide directions by 0.37 and 0.47 µm. The TopCoW-014 slide
increased peak tissue displacement by less than 0.002 µm. The matched 240 ms
slide took 302 ms with v3 and 316 ms with v4 on the M2 Pro. These are
implementation controls with assigned parameters. The ordinary v4 preparation
retained the original CTA wall binding and all 12 actions cold-replayed.

New cursor-local patient preparations use `linear-annular-research-contact-v5`.
The lattice holds up to 512 slots, or one third of its node budget for smaller
domains, in reserve during optional contact-neighborhood expansion. Loaded
cells can use the full declared budget. The solver may omit a reaction on a
new receiver below 10⁻¹⁰ N, with the sum of omitted force magnitudes bounded
to 10⁻⁸ N per coupling update. Existing receivers retain their reactions.
The same checked action path enforces shaft clearance, working-axis clearance,
wall sweep, and the hard node limit. Earlier profiles retain their recorded
activation behavior.

New ordinary native-wall rehearsals with matching 120 Hz rod and tissue
steps declare `reciprocal-source-springs-v1` in both the scene and the
native-wall receipt. An intact spring pulls its assigned tissue cell toward
the accepted rod displacement over the current engine increment. Its target
is the mean of the wall-checked rod ticks. Each spring contributes 0.035 N/mm
to its receiver's implicit lattice diagonal. Several rods on one tissue
cell contribute through the sum of their spring forces. Cutting the source
attachment or removing either endpoint ends that contribution. Rigid holders
prescribe their support displacement while they own a cell.

The rod and tissue use the same spring law, with the other side held fixed
during each solve. Their evaluated forces can differ within an increment
because of this lag. Wall contact and sliding friction remain separate
loads. The tissue budget and wall clearance still apply. These stiffnesses
and attachments are model assignments. Older saves keep their original
one-way support behavior.

An offline reciprocal Hex8 probe used the reviewed TopCoW-014 CTA crop,
its native wall, and the 17 previously declared tissue–rod pairs. The
virtual 0.054 mm tissue drive used the archived loaded displacement at
parenchymal owner `30443` as its target. Its rod site `34898` stays free
because the archived dissector contacted it. The other local terminal,
`29290`, lay 5.25 mm from the recorded working cover and was fixed as a
research boundary condition. A matched arm freed that end as well. The
working grid preserves the acquired CTA's registered frame. The parenchymal
labels, vascular fit, attachment sites and mechanical boundary conditions
are model estimates or assumptions.

In the intact arm, the fitted native wall moved 0.03648 mm during the held
load and 0.01162 mm remained after 1.2 s of release. Peak tensile axial
strain decreased from 0.0130% to 0.00403%. Peak pair force at the loaded
boundary was 0.294 mN. Reciprocal resultant imbalance stayed below
6 × 10⁻¹⁹ N in the matched load and release arms. Applying the archived
three-cell parenchymal removal discarded both associated pairs and
increased held wall motion to 0.04119 mm. Isolating only those pair losses
gave 0.04119 mm. The free-end and 80 Hz controls gave 0.03651 and 0.03653 mm,
respectively. The uncoupled wall stayed at rest. The Hex8 admission check
refused an oversized virtual drive and preserved the last accepted state.

The archived vector springs exchange equal and opposite forces but can
exert a couple across spatially separated endpoints. A common 1° rotation
of the archived pairs produced 1.013 mN of spurious peak force and
0.00847 N·mm of net moment. An axial length-spring control was invariant
to roundoff for the same rotation. Using its tangent for the matched
tissue drive reduced held wall motion from 0.03648 to 0.00593 mm, with
0.00235 mm remaining 1.2 s after release. The directional law changes the
predicted response materially even with the same stiffness coefficient.
The probe used the source-grid and native wall-sweep guards with frozen
lumen radii. An engine integration still needs an objective attachment
law, reviewed attachment evidence, and simultaneous tissue, wall and
instrument contact qualification.
The source, scripts and bounded controls are indexed under
`qc/engine-continuation-20261203/topcow014-reciprocal-hex-probe/`.

New native-wall rehearsals also declare `native-passive-working-axis-v1`.
Each sampled rod tick checks the working axes of inserted dissectors and
unpowered bipolar tips against the same moved vessel triangles used for
rendering. The working shell can apply a load outside the axis. If recoil
would cross an axis, the solver tries successively smaller displacement and
caliber increments and retains a clear pose. Axes are checked for both hands
again at the accepted action boundary. The state records limited ticks by
hand. Earlier saves replay with their declared policy.
The operative view draws the accepted instruments from the same local
contact envelopes, including the working length and radius configured in
the saved action.

On the reviewed local TopCoW-012 CTA/MRA crop, v4 reached the 2,000-node limit
before meaningful contact. The ordinary v5 preparation retained the exact
source crop and wall binding and completed a checked approach, contact, and
withdrawal. Peak modeled wall displacement was 0.00644 mm. Withdrawal cleared
both contacted source cells and left 0.00566 mm of modeled wall displacement.
The loaded and withdrawn states contained 1,549 and 1,807 active tissue cells.
The largest sum of omitted reaction magnitudes was 8.33 × 10⁻⁹ N.
Cold replay reproduced every boundary, including the archived v4 refusal.
On the M2 Pro, the accepted 380 ms contact request and 500 ms withdrawal
took 2.89 s and 7.18 s through the bridge. The nearby support survey found no
full-shaft clear placement for a soft-only release. [Evidence and receipts](local-storage-ledger.md)

The ordinary TopCoW-014 v5 case retains the same native wall in two
18-action runs. Aspiration removed three estimated brain cells and released
two assigned supports. The intact arm waited an equal interval at the checked
pose because retained tissue blocked the inactive approach. Both arms then
used identical contact, hold, withdrawal and settling requests. At the same
native wall vertex, motion after the 0.60 s hold was 0.05222 mm with the
supports intact and 0.05570 mm after release. After 1.20 s of recovery, the
modeled residuals were 0.000177 and 0.000275 mm. Cold replay reproduced every
accepted boundary. [Paired experiment and film](local-storage-ledger.md)

The parallel-vessel control uses two independently supported 13-site rods and a 784-triangle native score wall. The same 0.4 s dissector stroke rolls back under v1 and advances under v2. The passive vessel moves 0.133 mm, reaches 0.250 mm with continued loading, and recoils below one quarter of that displacement after withdrawal and relaxation. The accepted wall clears the guard and cold replay reproduces its pose and subsequent receipts. Run `.venv/bin/python -m pytest -q tests/test_surgical_vessel_rods.py -k inter_vessel_contact`.

On an Apple M2 Pro with the native sweep guard, the accepted contact stroke took 470 ms at the median of five trials. The projection accounted for 67 ms across 26 correction calls. A well-separated vessel control took 293 ms with v1 and 292 ms with v2 and required no projection. These timings cover the engine action, including collision checks and state publication.

#### Continuous swept cover for axial dissector motion

New ordinary cursor-local native-wall preparations bind
`toolSweepPolicy: axial-dissector-capsule-v2` into the scene identity. Saved
scenes with no sweep declaration use the original midpoint capsule cover.
The second policy applies to passive motion and withdrawal of the fixed
generic dissector. It uses the original cover when instrument extent is
specified in the action, or when a substep exceeds the qualified range. The
absolute RAS coordinates are at most 4096 mm, substep travel is between
10⁻⁵ mm and 0.5 mm, lateral travel is at most 10⁻⁶ mm and rotation is at most
10⁻⁷ radians. Operative tools, active dissection and other instruments use
their established cover.

For each capsule, the midpoint-pose centerline has unit direction `u`.
The displacement between the two tips has axial component `αu` and
transverse component `d⊥`. A point on the centerline would move by at most
`|α|/2` along `u` from its midpoint location if orientation were fixed.
Extending both ends by that distance covers the projected axial travel.
The remaining translation is at most `‖d⊥‖/2`. Shortest-arc interpolation
with endpoint angle `θ` moves each point at most `84 sin(θ/4)` mm from
its orientation at the midpoint, since the centerline is within 42 mm of
the tip. Adding these two distances and outward numerical padding to the
capsule radius encloses every interpolated capsule throughout the substep.
The material guards still use swept cell coverage. The continuous wall
intersection, local fold and facet compression tests are independent.

On the historical TopCoW-012 field with reviewed local registration, a single 380 ms endpoint request completed
contact and a single 500 ms endpoint request withdrew the tool. The prepared
case retained the native score, mask, source crossings and wall triangles.
Contact moved the modeled wall up to 0.00765 mm and loaded the same two
source owners as the recorded fine-waypoint run. Withdrawal cleared both
contacts and left 0.00649 mm of wall displacement. All 105 assigned supports
remained attached. The two requests took 2.11 s and 3.93 s through the bridge
on the M2 Pro. The original direct request still replays its earlier partial
stop at step 8 of 11. Both old histories and all four new action boundaries
cold-replayed exactly. [Evidence and receipts](local-storage-ledger.md)

New local native-wall preparation requires verified positive brain-tissue
labels on their exact acquired grid. The historical TopCoW-012 and TopCoW-014
records remain available under their stored tissue assumptions. Their archived
brain envelopes need additional tissue evidence for new local preparation.
