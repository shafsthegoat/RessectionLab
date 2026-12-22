# Surgical physics V2 · Opt-in and patient identity

Part of [Surgical physics V2](../surgical-physics-v2.md).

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
[Mechanics comparison and evidence location](../../artifacts/mechanics-core-eval-20261130/RESULT.md)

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
posture workload. [Projection measurements and replay checks](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#shared-source-pial-contact)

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
[validation contract](../tissue-mechanics-validation.md#controls-of-the-engines-local-hex8-patch-revision-4-december-3-2026).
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
[revision 4 result](../../artifacts/hex8-revision4/RESULT.md).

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
instrument; [the law](02-tube-wall-indentation-tubecontactrevision-1-hex8.md#revision-2-switched-off-blunt-instruments-stop-at-contact-tubecontactrevision-2-december-13)),
and the start was prepared again by the same command into the same folder (the earlier files are kept in its
`previous-20261213-evening/`): state `sha256:9c996431…`, the same configuration digest and declaration state
(`sha256:8c658b95…`). Its 12 ids replay equal from source, save and reopen give the same id and the same next action,
120 s of idle is accepted, the declarations read back, the route is `prepared_exposure_assumed`, and it opens warm in
4.8 s (median of 3, all warm, all ids equal). After the `appliedCusa` amendment that night it was prepared and
qualified again (state `sha256:9a1ffd57…`; [the amendment](02-tube-wall-indentation-tubecontactrevision-1-hex8.md#revision-2-switched-off-blunt-instruments-stop-at-contact-tubecontactrevision-2-december-13)).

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
[shifted occupancy seam](../../src/resectionlab/surgical_brain_shift.py).
