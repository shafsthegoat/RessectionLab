# Optional CUSA contact models v3 and v4, and the sub-cell removal field

Version 3 (below) is a contact- and time-limited removal law. Version 4
(`cusaV4`, [section](#tissue-selective-cusa-v4)) adds amplitude, aspiration,
irrigation and tissue selectivity on top of the same exact-progress scheme.
The opt-in removal field (`removalFieldV1`,
[last section](#sub-cell-removal-field-removalfieldv1)) replaces V4's whole-cell
removal and raster tip contact with an exact sub-cell field.

The historical CUSA law removes every compatible source cell intersected by an
active swept tip immediately. That remains the law for every existing scene
without an explicit `scene.properties['cusaV3']` profile. Saved rehearsals retain
their original interpretation. The new opt-in model supplies bounded contact
and time dependence for generated engineering experiments; it is uncalibrated
and does not qualify a clinical procedure or an RL policy.

The physical motivation is limited. Bond and Cimino's original experiments
examined fragmentation rate with respect to stroke, suction, frequency, tissue
type and tip area. Their reported mechanism combines tip impact and mechanical
and hydrodynamic forces. This supports requiring active contact and finite
capacity; it does **not** establish the numerical rate or linear law used here.
[Bond and Cimino, *Ultrasonics* 34 (1996), 579–585,
DOI 10.1016/0041-624X(96)00039-X](https://pubmed.ncbi.nlm.nih.gov/8701547/).

The manufacturer describes suction maintaining tissue contact, adjustable
amplitude and aspiration, and multiple tips for different tissue consistencies.
Its catalog lists differing dimensions, including 1.6 and 2.0 mm **inner
diameters**. These are not the same quantity as our generic catalog radius.
Our fixed 1.5 mm tip radius and 0.5 mm shaft radius preserve this application's
existing catalog geometry; they do not claim to reproduce a specified device.
[Integra CUSA Clarity brochure, revision 10/2019, pages 3–6](https://app.sales.integralife.com/advanced-energy/tissue-ablation/cusa-clarity/cusa-clarity-brochure-ca.pdf).

## Explicit profile and activation

Use `surgical_cusa_v3.default_profile()` to obtain a detached complete profile:

```json
{
  "schema": "resectionlab.cusa-contact.v3",
  "provenance": {
    "kind": "assumed-research",
    "description": "Uncalibrated contact-capacity surrogate; rate is an engineering assumption, not device or patient calibration."
  },
  "tipRadiusMm": 1.5,
  "shaftRadiusMm": 0.5,
  "capacityMm3PerSecond": 2.0,
  "maxActivation": 1.0
}
```

The example rate of **2 mm³/s is an arbitrary engineering assumption**. It has
not been fitted to manufacturer data, a phantom, patient tissue, tumor class,
or any preserved rehearsal result. Changing it changes the source scene and
its identity. A complete explicit profile is required; no legacy scene opts in
automatically.

### Inactive hardware contact

Eligible registered operative injury-mode cases can record
`cusaPassiveContactRevision: 1` through **Pose, stroke and tool settings →
Inactive CUSA contact** while both instruments are withdrawn and any holds
are released. The declaration is optional and persists in replay. The
1.5 mm working envelope still drives conservative guards and powered V4
treatment. The visible stock tube has an assigned 1.00 mm outside diameter
and an illustrative 0.78 mm bore.

On an inactive move or withdrawal, the engine can report **Inactive CUSA
effect range near tissue** where the full swept hardware cap is proved
outside trusted intact pia and both the raw and refined 0.5 mm hardware
covers are empty. The working envelope alone supplies no blunt pressure
dose to those proved exterior cortical receivers. Unresolved geometry,
nearby carrier edits, unsupported material, protected membership, and
existing shaft checks retain their original contact and injury behavior.
Guarded mode retains the broad refusal. When the path includes genuine
shaft contact and separately proved proximity, the ordinary readout can
report both. The observation carries the hand and contact category.

In the registered CTRL_1277 manual sequence, the first three verified
effect-range entries added no contusion under this declaration. The stock
episode's same entries added 12 mm³ of modeled contusion. The following motion
still reported shaft contact and built contact travel on the retained cells.
By the next step, six of those cells reached 0.75 mm of accumulated travel,
below the existing laceration threshold. In the stock episode the effect-envelope dose
had already contributed to their earlier travel. A separate powered pulse
from a matched starting geometry cleared the same 719 sub-samples in both
arms. These checks describe the research model on one registered sequence.

For CUSA v3 only, the existing generic `power` parameter means a dimensionless
activation fraction, not watts or a manufacturer's amplitude setting. Both
`power` and `duty` must be in `[0,1]`. Values outside the interval and any
`radiusMm` other than 1.5 mm are rejected instead of silently clamped. Effective
activation comes from the engine operation: a one-shot `apply` is active even
if the persistent instrument switch is off. Inactive motion supplies no capacity.

## Contact and accounting law

For each accepted physical interval `dt`, one total available capacity is:

```text
capacity_mm3 = capacity_mm3_per_second × power × duty × dt_seconds
```

The integrator first limits tip travel to the first retained compatible tissue.
The application then checks source/material/protection/shaft/tool collisions
using the shared engine. `apply` independently intersects its candidate IDs with
the actual current fixed-radius tip contact query. Remote or swept-only IDs
cannot receive capacity. Current source-cell centers determine nearest-contact
order; source ID breaks exact distance ties. Capacity is shared across contacts,
so adding cells cannot multiply the interval budget.

Each source cell retains sparse pending `progressMm3`, `progressExact`, and
`contactSeconds` entries. A cell disappears only after its entire affine voxel
volume has been supplied. Pending work has no partial removal, positive removal
reward, or aspirated mass. Exact binary-rational integer pairs authorize the
threshold comparison; rounded float display values and completion tolerances
cannot force a voxel to clear. At clearance, the complete source voxel is
credited to `aspiratedSolidMm3`, and its pending entries are deleted. This model
assumes complete fragment capture upon clearance. Liquid suction and drilling
debris remain separate ledgers.

Capacity with no eligible contact, or beyond the currently contacted material,
is unused; it does not carry forward to remove material at depth. If a different
mechanism removes a pending source cell, its work proxy becomes
`discardedCapacityMm3`. That is discarded capacity, **not** CUSA-aspirated mass.
The checkable cumulative partition, within floating ledger roundoff, is:

```text
inputCapacityMm3 = aspiratedSolidMm3 + sum(progressMm3)
                 + unusedCapacityMm3 + discardedCapacityMm3
```

For a fixed contact set, splitting the same supplied capacity preserves the
threshold law. Representably different floating durations can supply tiny
different capacities; no epsilon is added to hide that difference. Movement,
changing contact sets, concurrent tools and voxel quantization remain explicit
discretization effects.

## Integration contract

- Validate the optional profile when constructing a source scene, initialize
  state only when enabled, and include that profile in the normal scene digest.
- Validate CUSA action parameters before motion; use
  `contact_limited_pose(engine, start, requested, radius)` before sweeps/effects.
  It changes no state and returns the reachable tip plus retained contacts.
- Pass instantaneous compatible contacts to
  `apply(engine, cells, dt, params, position=tip_position, active=effective_active)`.
  Explicit finite RAS-mm position is mandatory. The return value is events;
  the sparse cumulative ledger is in `engine.state['cusaV3']`.
- Retain the limited pose, elapsed time and partial progress when tissue is not
  yet clear. Report `TISSUE_ASPIRATION_IN_PROGRESS` for an unreached requested
  endpoint. Never jump over the retained contact or present this as a collision.
- Call `reconcile_removed(engine)` during action finalization so other tools'
  removals discard pending capacity immediately. Existing transactional rollback
  must include the new state just as it includes other sparse effect state.

The generated tests cover activation, duration, fixed geometry, contact order,
capacity sharing, whole-voxel thresholds, an adversarial rounded-to-full display
value, timestep partitions, conservation and protected membership. They execute
no patient action, training, optimizer step or policy selection. They establish
the surrogate's implementation contract only. Acoustic fields, measured force,
suction pressure, irrigation coupling, thermal injury, tissue selectivity and
patient calibration remain unmodeled.

## Explicit patient-derived experiment

`scripts/prepare_patient_cusa_v3.py inspect --output testcases/outputs/new-inspection`
checks one fixed source line without stepping physics. Its `evaluate` mode uses
a separate new output directory and constructs a distinct case/scene with this
explicit profile. MRI, masks, affine, material ownership and source references
remain identical. Identical protection memberships are rebound to the new scene
with unchanged exclusion settings. Historical branches stay in the original
source file; no old checkpoint is restored under new physics.

The bounded experiment publicly executes five archival bone-access actions,
requiring their exact recorded receipts, then compares short, long and matched
partitioned CUSA dwells at a fixed surface contact. Historical oversized burrs
and durations are explicit native setup, not raw-RL admission. Source-preserving
native save/reopen checks replay all three new branches from intact anatomy.
This is a contact-law experiment that can remove non-target tissue; it does not
qualify tumor access, resection planning or a learned policy.

Electron exposes fixed-radius, dimensionless activation/duty controls only when
the selected scene explicitly enables v3. Its **CUSA contact and aspiration**
panel separates supplied, pending, aspirated, unused and discarded capacity.
Pending capacity is work toward voxel clearance, not removed tissue or fluid.

## Tissue-selective CUSA v4

A scene that declares `scene.properties['cusaV4']` (module
`surgical_cusa_v4.py`) uses this law for the `cusa` instrument instead of V3.
It serves the surgeon question "how will tumour and brain behave under the
tip". Scenes without the property keep identical state ids; the tests pin
captured V3 and suction/retractor sequences to their pre-V4 ids.

The only rule taken from practice is the well-known rationale for ultrasonic
aspirators: they fragment high-water-content parenchyma and relatively spare
collagen- and elastin-rich vessel walls and membranes. Every number below is an
assumed research value; none is fitted to a device, phantom or patient.

### Declaration and settings

When a source declares `contactFrame: current-material-centres-v1`, capacity
goes to the nearest eligible material centre in its accepted RAS position.
The pose accounts for the scenario's continuous brain shift and local lattice
displacement, translated holds and detached fragments, reflected exposure
bodies, and continuous vessel geometry when declared. The collision model
still determines which sources the tip actually touches. Exact numerical
distance ties resolve by source ID. The field is optional so older V4
archives can reproduce their original allocation order.

The EDEN1277 intermediate rehearsal demonstrated the difference at action
298. A second eligible source was 0.234 mm closer to the tip than the one
selected using the original order. Both sources were ultimately removed in
that action, but their allocation history differed. At the first contact,
action 291, the candidates were equal in distance to six decimal places.

`surgical_cusa_v4.default_profile()` returns the complete profile. A scene may
declare `{"schema": "resectionlab.cusa-selective.v4"}` and override any known
field; unknown fields, other schemas and non-assumed provenance are refused.
`regionKinds` maps a region name or id to a tissue kind; a region may also carry
`cusaTissueKind`. Otherwise the kind is inferred from the region name and
material (tumour `core` → `tumour_core`, `rim`/`margin`/`infiltrat` →
`tumour_rim`, other tumour → `tumour`; `tract` → `tract`, `white`/`brainstem` →
`white_matter`, `cortex`/`grey`/`gray`/`cerebellum`/`deep` → `grey_matter`,
other soft tissue → `soft_tissue`; membrane named `dura` → `dura`, other
membrane → `membrane`; vessel → `vessel`). A declared kind must match the
region material.

Action parameters, accepted only on scenes with `cusaV4` or
`suctionTractionV1`: `amplitude` 0–1 (tip stroke), `aspiration` 0–1 (vacuum),
`irrigation` 0–30 mL/min and `duty` 0–1. `power` is not used by V4. The tip keeps
the fixed 1.5 mm radius and 0.5 mm shaft of V3.

### Constants and provenance

| Constant | Value | Provenance |
| --- | ---: | --- |
| `baseRateMm3PerSecond` | 40 mm³/s at full amplitude on tumour core | assumed-research: clinical ultrasonic aspirators debulk soft glioma on the order of cm³ per minute (2.4 cm³/min here) |
| `relativeRate` | tumour core 1, tumour 1, tumour rim 0.6, grey matter 0.5, unspecified soft tissue 0.4, white matter 0.3, tract 0.3 | assumed-research ordering; tracts behave as white matter |
| `sparingAmplitude` | 0.3 | assumed-research: at or below it vessel walls and membranes take no dose |
| `vesselReferenceSeconds`, `vesselReferenceCalibreMm` | 1 s at 1 mm | assumed-research |
| `vesselCalibreExponent` | 2 | assumed-research: wall strength ~ diameter × wall thickness, thickness ~ diameter |
| `duraFailureSeconds` | 3 s | assumed-research (collagen-dense dura) |
| `membraneFailureSeconds` | 1 s | assumed-research (arachnoid and other thin membranes) |
| `aspirationCapacityMm3PerSecond` | 150 mm³/s at full vacuum (9 mL/min) | assumed-research |
| `irrigationRequiredMlPerMinute` | 2 mL/min at full amplitude | assumed-research |
| `tipHeatingPerSecond`, `tipCoolingPerSecond` | 1 /s, 0.5 /s | assumed-research efficiency proxy |
| `defaultAmplitude`, `defaultAspiration`, `defaultIrrigationMlPerMinute` | 0.5, 0.5, 4 mL/min | assumed-research defaults when an action omits them |

### Law

Each accepted interval `dt` at the current tip position:

1. **Fragmentation.** `capacity = baseRate × amplitude × duty × dt / (1 + tipHeat)`
   is shared across current tip contacts nearest first, exactly as V3. A cell of
   kind `k` needs `voxelVolume / relativeRate[k]` of capacity. The same sparse
   `progressMm3`, `progressExact` (integer rational pairs) and `contactSeconds`
   fields live under `state['cusaV4']`, so a renderer reading progress fraction
   per cell works unchanged. Only exact rational comparison clears a cell.
2. **Selectivity.** Vessel and membrane cells in contact take no capacity. Above
   the sparing amplitude they accumulate a dose
   `(amplitude − sparing)/(1 − sparing) × duty × dt` (exact rationals in
   `sparedDoseExact`). A cell fails when the dose reaches its threshold:
   `vesselReferenceSeconds × (calibre / 1 mm)^2` for a vessel, 3 s for dura,
   1 s for other membranes. Calibre comes from the `vesselBleedingV1` segment
   estimate when declared, else a region `calibreMm`, else a local-thickness
   estimate on the region mask (2R − s, floored at one voxel). A failed cell is
   added to `state['removed']`, recorded in `sparedFailures` and emitted as
   `cusa_spared_failure`, so `vesselBleedingV1` opens a wound on it.
3. **Irrigation** adds `irrigation × 1000/60 × dt` mm³ of fluid to the nearest
   free cell in the tip sphere; with none free it runs off as escaped fluid.
4. **Aspiration** carries away up to `aspirationCapacity × aspiration × dt`:
   fragmented solid first, the excess left as debris in the cells it came from;
   remaining capacity takes fluid, then debris, in the tip sphere, with the
   suction fields `fluidRemovedMm3`, `debrisRemovedMm3` and `debrisMm3`.
5. **Tip heat.** `tipHeat ← (tipHeat + heating × amplitude × duty × dry × dt) / (1 + cooling × dt)`
   with `dry = max(0, 1 − irrigation / (2 mL/min × amplitude))`. Idle time
   between applications cools the tip by the same implicit decay. Efficiency is
   `1 / (1 + tipHeat)`. No thermal injury is claimed.

The ledger partition is
`inputCapacityMm3 = fragmentedSolidMm3 + selectivityCapacityMm3 + Σ progressMm3 + unusedCapacityMm3 + discardedCapacityMm3`
and `fragmentedSolidMm3 + sparedFailedMm3 = aspiratedSolidMm3 + debrisLeftMm3`.

### Engine integration and rules

The engine calls V4 at the two V3 points: `contact_limited_pose` in the
reference substep (the tip stops at the first fragmentable **or** spared cell)
and `apply` in the remove branch of `_effect`. While the V4 tip is active,
vessel and membrane contacts are permitted contacts, so the engine does not
refuse them as unsupported material; V4 decides whether they survive. Bone,
unknown and other materials are refused as in V3. A protected contact raises
`PROTECTED_STRUCTURE` as in V3; in `surgicalInjuryV1` injury mode it is
recorded against the named structure instead. In injury mode a breached vessel
or membrane is also recorded as an `ultrasonic` laceration (and `vessel_injury`
with cell ids). V4 scenes run the Python reference transition (no compiled
ledger). Metrics carry `cusaV4*` keys, `view()` the `cusaV4` state and
`observe()['physics']['cusaV4']` the profile, sources and limits.

With the shared physical clock enabled (`clockRevision`), `surgical_clock.advance_instruments`
still refuses a CUSA touching a vessel or membrane
(`ACTIVE_TOOL_UNSUPPORTED_MATERIAL`); spared contacts there need a one-line
permit in that module.

### Limits

- Fixed generic 1.5 mm tip; no tip catalogue, frequency or tip angle.
- Rates, selectivity, sparing amplitude, failure doses, aspiration capacity and
  tip heat are uncalibrated; the ordering is the only claim.
- Whole source voxels; no partial cell, cavity wall smoothing or tissue tags
  (the opt-in `removalFieldV1` below removes this limit for the CUSA).
- No acoustics, cavitation, tissue temperature or thermal injury.
- Calibre is a grid estimate; vessels thinner than a voxel read as one voxel.
- Spared tissue below the sparing amplitude never fails, however long the dwell;
  a real low-amplitude tip still carries some risk.
- The dose ignores contact pressure; pushing harder does not breach sooner.

`tests/test_surgical_cusa_v4.py` covers the absent-property ids, amplitude and
kind scaling, sparing and calibre-dependent failure, the aspiration cap and
debris, irrigation and tip heat, exact progress, protected contact, replay and
snapshot restore, and V4 with `vesselBleedingV1` and `surgicalInjuryV1` together.

## Sub-cell removal field (`removalFieldV1`)

Module `surgical_removal_field.py`, dispatched from `surgical_cusa_v4.py`. It is
the first versioned, opt-in replacement of a physically limited subsystem; the
whole-cell V4 law stays the bit-exact reference for every existing recording.

**Why.** On the EDEN2020 CTRL_1277 rehearsal (stage 3, 264 recorded CUSA
strokes, 2,276 mm³) whole 1 mm cells removed 72 % of their volume outside the
swept tip, 3.7 × the tissue actually swept; removed cells reached 2.36 mm from a
1.5 mm tip; 72 % of substeps removed nothing and then cells vanished whole;
raster contact gave 6.3 % false contacts (gap p95 0.82 mm) and 2.3 % missed
contacts (penetration to 0.50 mm), and cavities kept one- and two-cell septa.
A sub-cell prototype kept the volume ledger within 0.49 % p95 per stroke with
exact integer conservation (evaluation scripts and `results.json` keys E1/E2
under `testcases/outputs/engine-speed-20261130/mechanics-eval/`, git-ignored).

### Declaration

A scene declares `scene.properties['removalFieldV1']` together with `cusaV4`
(alone it is refused with `REMOVAL_FIELD_REQUIRES_CUSA_V4`):

```json
{"schema": "resectionlab.removal-field.v1", "revision": 1,
 "subSamplesPerAxis": 4, "fragmentationMarginMm": 0.5,
 "provenance": {"kind": "assumed-research", "description": "..."}}
```

Omitted fields take these defaults (`surgical_removal_field.default_declaration()`).
`subSamplesPerAxis` is 2, 4 or 8; the margin must exceed half a sub-cube
diagonal (so the tissue the tip touches is always within reach) and be at most
2 mm. `surgical_removal_field.configure(engine, declaration)` enables the same
state on an existing engine; it is what a future `configure` action field
would call (that action needs an engine change, not yet made). Without the
declaration no code path runs, no state changes and every recorded id is
equal (below).

| Parameter | Value | Provenance |
| --- | ---: | --- |
| `subSamplesPerAxis` | 4 (64 per cell) | numerical: chosen from the convergence table below |
| `fragmentationMarginMm` | 0.5 mm beyond the 1.5 mm tip sphere | assumed-research: ultrasonic tips fragment tissue drawn against the tip face; the depth is UNKNOWN (no device or tissue measurement). The reach applies per 0.1 s substep, so it caps advance into solid tissue at about (margin − half a sub-cube) per substep; 0.5 mm is the smallest value whose cap (3.75 mm/s) exceeds the capacity-limited advance into tumour core (40 mm³/s ÷ π·2² mm² = 3.2 mm/s). Removed volume depends strongly on it (real case below: 158, 225 and 368 mm³ at 0.25, 0.5 and 1.0 mm) |
| tip geometry | V4 sphere, radius 1.5 mm, swept from the previous to the current substep pose | V4 catalogue geometry |

### State

Under `state['cusaV4']['removalFieldV1']` (so `view()` and the frozen bundle
already carry it with the `cusaV4` state):

- `cells`: `{source cell: [uint32 words]}` for partly taken cells only. Bit
  `k = (a·n + b)·n + c` (offsets a, b, c along voxel axes i, j, k) is bit
  `k mod 32` of word `k div 32`, least significant first; a set bit is
  remaining tissue. Untouched cells are absent and count as full.
- `emptied`: sorted cells the field emptied (also in the legacy `removed`).
- Integer ledgers: `removedSubSamples`, `removedByLabel` (label id → count),
  `removedByTract` (tract id → count, when `functionalMappingV1` declares
  tracts; a cell in two tracts counts in both), `reconciledSubSamples` and
  `reconciledCells` (sub-samples of partly taken cells that another mechanism
  removed whole), and the exact capacity carry `carryExact` (`carryMm3`).

Conservation is exact in integers: for every partly taken cell, remaining plus
taken sub-samples is `n³`, and
`removedSubSamples = Σ_label = Σ_partial taken + n³·(emptied + reconciledCells) − reconciledSubSamples`
(`check_conservation`). A cell enters `removed` exactly when its last
sub-sample goes, so occupancy, injury, bleeding, fluid, assessment and the
renderer keep their whole-cell consumers. Configuring the field on an engine
with pending V4 whole-cell progress moves that progress to
`discardedCapacityMm3` (`convertedPendingMm3`).

### Law

Per substep with the tip active and positive V4 capacity:

1. **Reach.** Eligible sub-samples are those of V4-fragmentable cells (by the
   owning cell's kind) whose centres lie within tip radius + margin of the
   segment from the previous to the current tip position. Cells are found in
   the current raster (brain shift, holds, local deformation and exposure
   bodies move a cell rigidly with its raster cell).
2. **Rate.** The V4 capacity of the substep, `40 mm³/s × amplitude × duty × dt / (1 + tipHeat)`,
   plus the carry, pays for sub-samples nearest the swept axis first (ties by
   source cell, then sub-sample index). A sub-sample of kind `k` costs
   `(voxel / n³) / relativeRate[k]`: the V4 whole-cell law at sub-sample
   granularity, so per unit of capacity the same tissue volume goes as in V4.
   Capacity left that cannot pay for the next sub-sample is carried exactly to
   the next substep; with no tissue in reach it is unused. Allocation is exact
   rational arithmetic; every geometric test is elementwise IEEE arithmetic in
   a fixed order, so results are identical across runs and processes.
3. **Selectivity.** Vessel walls, dura and membranes are not carved; they keep
   V4's dwell dose and whole-cell failure, in V4's contact order. Bone and
   other materials are untouched by the field.
4. **Accounting.** Fragmented solid is the carved volume (fractional);
   aspiration, debris, irrigation and tip heat follow V4. Excess debris from a
   substep that empties no cell settles in the nearest free cell at the tip.
   The V4 partition becomes
   `inputCapacityMm3 = fragmentedSolidMm3 + selectivityCapacityMm3 + unusedCapacityMm3 + discardedCapacityMm3 + carryMm3`.

Nothing outside the swept tip plus margin can be removed (tested per substep).
The assumed debulking rate is preserved per unit of contact capacity; the
realized rate per simulated minute depends on how much tissue is within reach
(below).

### Contact

CUSA `contact_limited_pose` keeps V4's raster contacts and drops a partly taken
cell unless one of its remaining sub-cubes lies within the tip radius
(`refine_contacts`, exact box distance). Untouched cells keep their whole cell
box, which is the raster test itself. The field never adds a contact. Against
the field's own surface the tip stops with zero gap and zero penetration;
against the analytic carved wall the stop error is a gap of at most half a
sub-cube diagonal (0.22 mm at n = 4), never a penetration (convergence table).
The pial surface of untouched tissue is still the 1 mm cell-box surface: the
field does not change the 6 % false / 2 % missed raster contacts measured
against the drawn pia, which come from the source segmentation.

The engine applies the same test (`refine_contacts(engine, a, b, radius,
contacts)`) to every capsule of `touched` and `touched_many` while the field is
enabled (commit `639a79ad`): every instrument body, the CUSA shaft, other
instruments' shafts and placed objects meet a partly taken cell only where one
of its remaining sub-cubes lies within the capsule radius
(`tests/test_surgical_removal_field.py`). Before that hook the shaft's raster
check brushed partly taken cells and injury mode recorded phantom contusions
and a laceration on the real case (table below). Consumers that read occupancy
or the `removed` list directly, rather than capsule contact, still see a partly
taken cell as whole until it is emptied (up to 1 mm of phantom tissue at a
carved wall for them).

With [cut-boundary transport revision 1](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md#cut-boundary-transport-revision-1),
CUSA queries the retained V3 source owners from the first cut in the domain.
The corner motion defines six tetrahedra per retained sub-cube. The midpoint
of their common diagonal supplies the carving sample in RAS mm, and the
ledger still counts bits in the original source cell. Capsule contact uses
the same solid tetrahedra for supported owners within one source cell of the
edited cut. An expanded rest-space cover can recover material outside its
rounded carrier. Existing protected contacts and independent tract
memberships keep their guards. Unsupported owners retain the prior tests,
and the smooth displayed wall can differ from this physical support in rest
space. Patient-specific geometry error remains unknown.

### Convergence and the default resolution

A grid-aligned tumour-core slab (its initial cell-box face is exact) carved by
30 fixed random strokes of the tip-plus-margin capsule (radius 2.0 mm, up to
6 mm long) with unlimited capacity, through the module's own plan/carve code.
References: removed volume by 0.025 mm midpoint quadrature (within 3·10⁻⁵ of
0.0125 mm), the analytic wall (slab minus capsules) sampled densely. Wall
error is from the extracted display wall; contact error is the stop of the
1.5 mm tip approaching carved walls from the stroke axis, against the analytic
wall (positive is a gap).

| Sub-samples per axis | 2 | **4 (default)** | 8 |
| --- | ---: | ---: | ---: |
| Volume error per stroke, p50 / p95 | 0.8 % / 11.8 % | 0.38 % / 1.6 % | 0.18 % / 0.66 % |
| Volume error, 30-stroke total | 0.35 % | 0.078 % | 0.021 % |
| Display wall to analytic wall, p95 / max | 0.16 / 0.29 mm | 0.085 / 0.17 mm | 0.070 / 0.20 mm |
| Display wall to collision surface, p95 / max | 0.19 / 0.25 mm | 0.078 / 0.125 mm | 0.035 / 0.063 mm |
| Contact stop vs analytic wall, p50 / max gap; max penetration | 0.32 / 0.42 mm; 0 | 0.16 / 0.21 mm; 0 | 0.084 / 0.106 mm; 0 |
| Plan + carve per 0–6 mm stroke, p50 / p95 | 1.0 / 1.3 ms | 2.4 / 6.7 ms | 72 / 326 ms |
| State per partly taken cell | 4 bytes | 8 bytes | 64 bytes |

Four per axis is the default: per-stroke volume within 1.6 % p95, the wall
within 0.09 mm p95 of the analytic surface and the contact gap below 0.21 mm,
at a few milliseconds per stroke in NumPy. Eight per axis improves the wall by
only 0.015 mm p95 (the display smoothing and creases dominate) at about 30×
the carve cost and 8× the state. Two per axis leaves a 0.42 mm contact gap and
12 % per-stroke volume error. Script and `convergence.json`:
`testcases/outputs/engine-speed-20261130/removal-field/` (git-ignored).

### Display wall and renderer data contract

`wall_surface(engine)` extracts the cavity wall from the same field the
collision uses: occupancy on the sub-sample lattice around the partly taken
and emptied cells (untouched cells full, partly taken cells by their masks,
the cavity empty), a signed distance (Euclidean distance transform, ±half a
sub-sample at the faces), Gaussian smoothing σ = 0.6 sub-sample, marching cubes
at zero. It returns RAS `verticesRas`, `faces`, and per vertex the owning
source cell and label (nearest remaining sub-sample) and its signed distance to
the collision surface (union of remaining sub-cubes and untouched cell boxes).

Contract for the renderer (implemented in `desktop/src/viewer/removalFieldWall.ts` on November 30;
see the viewer README):

- Input: `view()['cusaV4']['removalFieldV1']` (present only under the model;
  the cache key is the view's `geometryRevision`). Fields as in *State*;
  `declaration.subSamplesPerAxis` gives `n`.
- `export(engine)` (frozen-bundle form) gives
  `cells: [[source cell, current raster cell, label, words], ...]`, the grid
  `affine` and `shape`, `bitOrder`, `wordBits` and `subSampleVolumeMm3`, so a
  renderer needs no occupancy logic. The current raster cell already composes
  brain shift, holds, local deformation and exposure bodies.
- Sub-sample `(a, b, c)` of a cell drawn in raster cell `s` has its centre at
  voxel index `ijk(s) + ((a + ½)/n − ½, (b + ½)/n − ½, (c + ½)/n − ½)`, mapped to
  RAS by `affine`; it stands for a cube of side `spacing / n`.
- Draw the wall as `wall_surface` does (or call it); colour by the vertex label.
  Cells in `removed` (including `emptied`) are cavity; untouched cells are whole.
- Measured on the real case below: display wall to collision surface p50
  0.008 mm, p95 0.069 mm, max 0.125 mm (half a sub-sample spacing), 73,733
  vertices extracted in 0.9 s for the whole stage-4 cavity.
- The desktop renderer extracts the wall itself from the view's sparse rows (no
  mesh is shipped): partly taken cells are drawn at their SOURCE cell, like
  removed cells, because the renderer works in the rest frame and displays brain
  shift on top (`export()`'s current raster cell would shift them twice). It
  smooths the signed distance with σ 1.0 sub-sample, not 0.6: at 0.6 the
  0.25 mm terraces of the collision staircase show as rows of lit facets. Cells
  removed whole (before the field was declared, or by another instrument) are
  1 mm boxes in the collision geometry; the renderer draws them with the
  whole-cell smoothing (σ 0.7 cell), blended into the field within a cell or two.
  Measured on the 58-action fork: field-carved wall to collision p95 0.13 mm,
  max 0.25 mm; beside cells removed whole p95 0.35 mm, max 0.57 mm (the
  disagreement that smoothing leaves; the engine change that removes it is to
  declare the field from the first CUSA contact of an operation). Localised
  update median 246 ms (8 of 24 chunks) against 755 ms for the full wall.

#### Removal-wall extraction timing (December 1)

The desktop wall extractor pads the Gaussian filter lines once, projects the
opening only within each extraction window, and emits surface-net faces from
the sign-changing edges found during the vertex scan. The signed field and
surface use the same lattice and smoothing settings.

An offline paired run on the same EDEN2020 CTRL_1277 58-action field fork
measured 22 changed steps. Median/p95 extraction time went from
**57.62/184.65 ms to 44.19/149.11 ms** against `45198d5f`. The initial build
took 846.85 ms before and 944.06 ms after in this run. Across the sequence,
126 changed chunk instances and 1,290 reused instances had byte-identical
positions, normals, triangle indices and clip fields in both arms. The test
compared 738,147,816 bytes. Separate comparisons matched oblique and axial
opening windows and surface nets at strides 1 and 2.

The first benchmark used 12-cell chunks. In two repeats with the live worker's
8-cell chunks, alternating which arm ran first, median extraction improved
from 36.89/38.00 ms to 31.21/32.96 ms. The p95 moved from 73.12/104.59 ms to
76.61/88.48 ms. Initial builds went from 949.90/1,034.88 ms to 920.64/802.73 ms.
Each repeat compared 563,322,248 identical bytes across 255 changed chunk
instances and 3,178 reused instances. These runs isolate extraction on recorded
rows without opening projection. The live worker adds opening setup and
projection, wall attributes, films and transfer to the renderer. Its pending-window
measurements are in the [rehearsal performance guide](rehearsal-performance/03-live-step-fixed-cost.md#tiered-renderer-admission-november-30-later).

The [optional HDD](local-storage-ledger.md) contains `qc/renderer-wall-speed-20261201/`
with `bench.mjs`, `bench-blur-nets.log`, `bench-current-gpu.log`, the baseline source
and the input rows.
The same inputs are `render-geometry/field-steps/{scene.json,labels.u16,steps.jsonl.gz}`
in `qc/engine-speed-20261130/render-geometry-20261130.tar`. Run
`REMOVAL_WALL_CANDIDATE="$PWD/desktop/src/viewer/removalFieldWall.ts" node --experimental-strip-types "$scratch/bench.mjs"`
from the checkout, with `scratch` pointing to the HDD benchmark directory.
Set `REMOVAL_WALL_CHUNK_CELLS=8` for the live chunk dimensions and pass
`--candidate-first` to reverse which arm starts.

The resident clip texture uploads changed and deleted blocks once sampled.
Allocation, growth and context loss use the complete CPU mirror. Readback
on the Apple M2 Pro's ANGLE Metal renderer matched the full-upload texture
and CPU bits through texture growth, deletion at the active bounds, a
film-only update, induced context loss and restoration, and the next local
update. On 88 isolated local updates (four repeats of the 22 changed steps
above), GPU upload volume fell from 1,695,547,392 to 52,428,800 bytes.
Median/p95 update-to-GPU-fence time went from 3.4/4.6 ms to 1.1/2.0 ms.
Main-thread apply measured 1.0/1.9 ms in both arms. This check renders the
clip texture in isolation and measures neither full-scene draw nor
input-to-visible latency. The fixture and receipt are in
`qc/renderer-wall-speed-20261201/gpu-check/` on the HDD (`gpu-check.json`).

#### Geometry and film admission on the live stage 6 cut

The source scene submits geometry and film inputs from the same accepted
view together. The worker keeps resident positions for film-only updates.
For an unchanged chunk it reuses the stopped-site film when the ordered
stopped inputs in the contributing buckets and the strongest mark still
match. On re-extraction it can also reuse a stopped-film value for a vertex
with identical position bits and identical contributing stopped inputs.
New positions and locally changed inputs use the full calculation. Active
wetness always uses the current recorded rates, pool levels and gravity.

The first four shown cuts in the 1440 × 900 CTRL_1277 direct-manipulation
receipt each rebuilt eight geometry chunks and refreshed films on 32
other resident chunks. Nineteen action IDs matched the recorded prefix.
Across alternating isolated worker trials, exact combined processing
took 406–485 ms before caching. After caching, the first cut took
315/171/163 ms across three fresh repeats, and subsequent cuts took
169–225 ms. First-cut film computation fell from about 339 ms to
76–91 ms. Mesh, clip and final film hashes matched the original exact
calculation. The renderer measured in the original gesture had a worker
transfer that detached resident positions and left stale film values.
These timings measure worker compute and cloning on the recorded inputs.

With registered pial triangles in both arms, the same isolated first cut
took 327 ms without the cache and 185.5–185.9 ms in two cached repeats.
The later cached cuts took 188.7–234.3 ms. The triangle query increased
first-cut attribute work by about 22–27 ms relative to the older vertex
probe.

In a further alternating comparison with registered pial triangles, the
four cuts retained 82–84% of rebuilt vertex positions exactly. First-cut
film time was 93.3 and 79.7 ms with the previous cache, then 63.2 and
49.1 ms with vertex reuse. Complete first-cut worker and cloning time
was 278.8 and 186.1 ms before reuse, and 175.8 and 168.0 ms with reuse.
Later film times changed from 104–114 ms to 77–105 ms. Every worker
packet matched the reference, including changed and removed chunk keys,
geometry, clip values and both films.

The worker also retains the registered rest-pial depth for an identical
vertex in the previous generation of a live chunk, including cases with
no near-pial probe. The wall still recomputes its cap, facing and tissue
attributes from the current extraction. New and reintroduced chunks use
full queries. The synchronous first build and the worker comparison with
`localStorage['rl.fieldWallRestPialDepth'] = 'off'` use full queries. Set
the comparison switch before reopening the scene.

On the production worker, both settings emitted identical packets at all
five recorded states across 19 checks. On the first cut, two full queries
took 58.7 and 57.2 ms to build attributes. Reusing depth took 25.9 and
25.3 ms. The complete worker and clone took 227.3 and 154.7 ms before
reuse and 126.2 and 121.9 ms with reuse. On the other three cuts, attribute
time fell from 56–65 ms to 20–24 ms. These are worker measurements on the
same inputs. The per-state results are in
`qc/renderer-wall-speed-20261201/combined-admission/worker-ab-production-pial.json`.

On the later production build, the 100 ms normal and compact live probes
both completed carving and suction. The first settled cut measured 632.1 ms
at 1440 × 900 and 444.9 ms at 1050 × 720, versus 514.1 and 500.5 ms in the
earlier gestures. The normal run removed 853 sub-samples across the stroke
and the compact run removed 1,070. These runs combine renderer and control
changes and follow separate accepted action sequences.

An opt-in 1440 × 900 timing run recorded the first effect at 251.1 ms and
the settled fence at 403.6 ms. The one job for its eight changed chunks
took 166.3 ms in the worker, including 40.1 ms extraction, 52.5 ms
attributes and 73.7 ms films. Main apply took 7.9 ms, source-dependent layer
updates took 2.4 ms, and the deferred drain to fence took 16.6 ms. Later
worker jobs took 197–215 ms and started 106–123 ms before whole-view
admission finished. That run used the wall timing flag only for the
diagnostic capture.

The exact rows and paired receipts are in
`qc/renderer-wall-speed-20261201/combined-admission/` on the HDD
(`export-cut-rows.py`, `compare-worker.mjs`, `worker-ab-cached.json`,
`worker-ab-cached-triangle-depth.json`, `worker-ab-vertices.json`,
`diagnostic-1440/wall-timing-summary.json`). The vertex comparison uses
`compare-worker.mjs` with `--vertices --triangle-depth`.

### Matched real-case comparison

EDEN2020 CTRL_1277, from the saved checkpoint `run8/first-cusa-contact`
(action 1,184), the 58 recorded stage-4 actions to the aspirator's withdrawal
(55 CUSA applications at amplitude 1, aspiration 0.5, irrigation 2 mL/min),
re-executed (a) on the legacy law, whose every state id equals the recording,
and (b) on a fork with `removalFieldV1` configured at the checkpoint. The
comparison is not id-equal by design. Re-measured on November 30 after commit
`639a79ad` put the contact hook in the engine (`touched`/`touched_many` refine
every capsule while the field is enabled): the field columns run on the plain
`SurgicalEngine`. *Before the engine hook* is the earlier run without it (the
CUSA tip alone saw the field). The earlier script-applied hook (an engine
subclass in the analysis script) reached the same end state ids as the engine
hook at margins 0.5, 0.25 and 1.0, so every physical row of those columns is
unchanged; only the timings were re-measured. The margin columns vary the one
assumed parameter (with the engine hook). Script and outputs:
`testcases/outputs/engine-speed-20261130/review-fixes/` (`removal.sh`,
`rf-*.json`).

**Legacy isolation.** Without the declaration every recorded id is equal: the
frozen engine-speed workloads B, C, D and E (15, 15, 15 and 9 actions from
their checkpoints) and the 58-action stage below reproduce every recorded
state id on this code, and a V4 coupon episode keeps the ids captured from
HEAD 6ed42088 before the field existed (pinned in the tests).

"Swept" is the tip sphere plus 0.5 mm along each substep path; no
retained tissue is ever inside the bare 1.5 mm sphere under either contact
law, so the earlier 3.7 × (stage 3, bare sphere on an approximate raster) is
not directly comparable.

| | Legacy V4 (whole cells) | Field, before the engine hook | Field (engine hook) | Margin 0.25 | Margin 1.0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Actions accepted / partial | 38 / 20 | 58 / 0 | 58 / 0 | 29 / 29 | 58 / 0 |
| Recorded ids equal | 58/58 | n/a (fork) | n/a (fork) | n/a (fork) | n/a (fork) |
| Removed, mm³ (whole cells + partial) | 271.0 (271 + 0) | 225.0 (120 + 105) | 225.0 (120 + 105) | 158.5 (78 + 80) | 367.8 (216 + 152) |
| Removed by label, mm³ | rim 140, cortex 69, core 48, WM 14 | rim 124, cortex 53, core 39, WM 9 | rim 124, cortex 53, core 39, WM 9 | rim 86, cortex 38, core 29, WM 6 | rim 194, cortex 90, core 66, WM 18 |
| Target / non-target, mm³ | 188 / 83 | 163 / 62 | 163 / 62 | 115 / 44 | 260 / 108 |
| Removed outside tip + margin (legacy: + 0.5 mm) | 76 % | 0 % | 0 % | 0 % | 0 % |
| Farthest removed tissue from tip axis | 3.01 mm | 2.00 mm | 2.00 mm | 1.75 mm | 2.50 mm |
| Removed / swept tissue (tip + 0.5 mm) | 2.10 | 0.99 | 0.99 | — | — |
| Active substeps removing nothing | 78 % | 69 % | 69 % | 44 % | 67 % |
| … of those with tissue in reach | 21 of 271 | 0 of 560 | 0 of 561 | 0 of 565 | 0 of 606 |
| Capacity-limited substeps | 0 | 4 | 4 | 0 | 16 |
| Septa near the stage path, 1- / 2-cell | 17 / 6 | 15 / 7 | 15 / 7 | 17 / 8 | 12 / 12 |
| … counting cells ≥ half carved as removed | — | 13 / 11 | 13 / 11 | 13 / 10 | 21 / 5 |
| Tract removal (membership_harm, whole cells), mm³ | Arcuates 18, IFOFs 20 | Arcuates 4, IFOFs 10 | Arcuates 4, IFOFs 10 | Arcuates 4, IFOFs 3 | Arcuates 14, IFOFs 15 |
| Tract removal (field ledger, fractional), mm³ | — | Arcuates 14.1, IFOFs 16.0 | Arcuates 14.1, IFOFs 16.0 | Arcuates 10.2, IFOFs 7.8 | Arcuates 23.3, IFOFs 25.3 |
| Tip travel / contact stops | 310 mm / 271 | 409 mm / 0 | 409 mm / 0 | 308 mm / 346 | 409 mm / 0 |
| Simulated time; realized rate | 94 s; 174 mm³/min | 156 s; 87 mm³/min | 156 s; 87 mm³/min | 86 s; 110 mm³/min | 156 s; 141 mm³/min |
| Ooze sites created; spared failures | 111; 0 | 55; 0 | 55; 0 | 43; 0 | 88; 0 |
| Injury records | none | contusion:SHAFT_COLLISION 5, laceration:SHAFT_COLLISION 1 | none | none | none |
| CUSA substeps; apply + contact mean | 1138; 10.7 ms | 1834; 3.9 ms | 1834; 3.5 ms | 1007; 10.9 ms | 1834; 5.0 ms |

What the differences mean physically:

- **Reach.** Legacy removed 76 % of its volume outside the tip-plus-margin
  tube, up to 3.0 mm from the tip axis (2.1 × the tissue in the tube): a cell
  goes whole once its dose is paid, whatever part of it the tip touched. The
  field removes only inside the tube (by construction) and 0.99 × what the
  tube swept; the shortfall is four capacity-limited substeps.
- **Less tissue, same strokes.** The field took 17 % less tissue (225 vs
  271 mm³), 25 % less non-target cortex and white matter (62 vs 83 mm³) and
  21 % less tract-estimate tissue (30 vs 38 mm³ of Arcuates and IFOF cells),
  although the tip travelled further. The lines were planned and recorded under
  the legacy over-reach; under the field the same lines leave tissue between them.
- **No stall at 0.5 mm.** The recorded script did not stall: every action ran
  to its requested pose (legacy: 20 partial actions, 271 contact stops). The
  field clears the 0.5 mm zone ahead of the tip within each substep, and the
  recorded strokes (2.6 mm/s mean) stay below the geometric advance cap, so
  the tip never meets uncarved tissue; legacy stops whenever a 1 mm cell box
  enters the sphere and waits for the whole cell. Simulated time is therefore
  longer (156 vs 94 s: no stroke ends early) and the realized rate lower
  (87 vs 174 mm³ per simulated minute).
- **Stall at 0.25 mm.** With a 0.25 mm margin the tip can advance only about
  0.13 mm per 0.1 s substep before touching tissue it has not yet reached, so
  29 of 58 actions end partial (`TISSUE_ASPIRATION_IN_PROGRESS`, 346 contact
  stops): the wall is where the tip really is, and a thinner fragmentation
  zone is a slower tool. The margin therefore sets the maximum advance speed;
  0.5 mm is the smallest value at which the V4 capacity, not the substep
  geometry, limits advance into solid tumour core (below).
- **Rate law.** Where capacity binds, the field realizes the V4 rate: a tip
  pushed at 6 or 12 mm/s into a solid tumour-core coupon removes 39.9 mm³/s of
  the 40 mm³/s capacity (legacy 31.8 mm³/s, losing capacity to whole-cell
  contact waits); at 2 mm/s both are geometry-limited (27.0 vs 27.3 mm³/s)
  (`ratecheck.py`). The about-94 mm³/min stage-3 figure is a realized average
  of the legacy law, inflated by its over-reach; it is not a law parameter.
- **Zero-removal substeps** remain frequent (69 % vs 78 %) because most
  substeps move the running tip through cavity already cleared (retrace
  strokes). Under the field no substep with tissue in reach removes nothing
  (0 of 560); legacy had 21 such dose-accumulating substeps of 271.
- **Septa** near the stage path barely change (15/7 vs 17/6 one/two-cell
  septa); the whole-cell measure cannot see thinning inside a cell, and
  counting cells at least half carved as removed gives 13/11.
- **Ooze.** The field opened 55 new tumour ooze sites vs 111: ooze is a
  whole-cell consumer and sees only emptied cells (a limit, below).
- **Raster consumers.** Before the engine hook the CUSA shaft's raster check
  brushed partly taken cells and injury mode recorded 5 contusions and
  1 laceration (`SHAFT_COLLISION`) that are phantoms of the whole-cell
  stand-in; with the engine hook there are none and the removal is unchanged.
- **Wall.** The extracted display wall for the whole stage-4 cavity is within
  0.069 mm p95 (0.125 mm max) of the collision surface.

### Performance

Measured on this Mac (NumPy, Python reference engine), CUSA `apply` plus
`contact_limited_pose` per substep. Stage-4 field timings are from commit
ea1c017b; b3bef0a8 changed only how the contact search gathers sub-cubes
(same decisions; the coupon row and same-state row are on b3bef0a8). Runs,
scripts and JSON: `testcases/outputs/engine-speed-20261130/removal-field/`
(git-ignored).

| | Legacy V4 | Field, before the engine hook | Field + script-applied hook (before the engine hook) | Field, engine hook (re-measured) | Legacy V4, re-run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Same state (checkpoint 1,184, first five substeps): contact / apply, median | 1.59 / 1.52 ms | 1.58 / 1.68 ms | — | — | — |
| Stage 4: apply + contact, mean | 10.4 ms | 3.9 ms | 3.8 ms | 3.5 ms | 10.7 ms |
| Stage 4: apply p50 / p95 | 0.95 / 50.6 ms | 0.80 / 1.6 ms | 0.77 / 1.1 ms | 0.76 / 1.2 ms | 0.96 / 52.0 ms |
| Stage 4: whole engine per substep | 61 ms | 47 ms | 61 ms | 46 ms | 66 ms |
| Solid tumour-core coupon pushed at 6 mm/s (capacity-limited), whole substep | 19.5 ms | 24.7 ms | — | — | — |

On the same state the field substep costs the same contact time and about
0.15 ms more in `apply` (one more `engine.occupancy()` key evaluation, 0.33 ms
per call, engine-side, partly offset by ordering only spared V4 contacts).
Over the real stage it is faster: legacy `apply` spikes to tens of
milliseconds whenever whole cells leave and the shifted occupancy is rebuilt,
and the field empties fewer cells. Pushing into solid tissue the field is
slower, because its tip really advances every substep and V4's fixed 0.25 mm
contact search re-runs the raster test along the lag, while the legacy tip
waits in contact and returns after one test. Working data are cover-sized
NumPy arrays per substep (about 100–250 cells × 64 sub-samples); no grid-sized
array or dictionary is rebuilt, and only carved cells are re-encoded into the
JSON state (8 bytes of words per partly taken cell at n = 4). The
script-applied hook cost about 14 ms per substep on top (it refined every
capsule a second time after the engine's own contact path); the engine hook,
re-measured on the same 58 actions, costs nothing measurable over the field
before the hook (46 vs 47 ms per substep; one run each on a shared machine).

A compiled kernel would need: the owner lookup for a cover without the
occupancy cache-key digest; the contact search along the substep segment as
one call with an analytic first contact against cell boxes and remaining
sub-cubes instead of stepped raster tests; the sub-cube distance test and the
nearest-first allocation with exact integer costs (rational costs over a
common denominator, 128-bit integers); and mask decode/encode. Determinism
needs the same elementwise IEEE operations without fused multiply-add.

### Limits

- The source segmentation uses 1 mm cells. The default removal field uses
  cell-box contact for untouched tissue. The shared pial and local
  cut-boundary models each have separate admission rules.
- The fragmentation margin is assumed; it sets how deep one pass reaches and
  therefore the realized debulking rate (sensitivity below).
- Only the CUSA carves sub-samples. Suction, scissors, drilling, injury and
  spared-structure failure remove whole cells. Capsule contact of every
  instrument and object goes through the field (engine hook); consumers that
  read occupancy or the `removed` list directly see a partly taken cell as
  whole until it is emptied (up to 1 mm of phantom tissue at a carved wall).
- Fluid, debris, ooze and bleeding see a cell only when it is emptied; carved
  space inside a partly taken cell holds no fluid and exposes no ooze face.
- The default field moves a partly taken cell with its raster carrier. When
  several sources share a raster cell, the default applies the removal test
  to each owner at that location.
- Fragmentation uses V4's assumed capacity law. Acoustics and cavitation
  remain unresolved.

`tests/test_surgical_removal_field.py` covers the declaration, legacy ids
captured from HEAD 6ed42088, the exact rate mapping and carry, conservation,
determinism across runs and processes, monotone removal, selectivity and
spared dose, reach (nothing outside the swept tip plus margin), contact at the
true wall, the whole-cell transition, reconciliation, capsule refinement,
snapshot/restore/clone/fork and replay, metrics, the display wall and export,
and capsule contact of any instrument (shaft included) against a partly taken
cell through the engine hook.

## Flat CUSA tip and pia-clipped material (removal field revision 2)

Revision 1 removes tissue with an invisible 3 mm ball centred on the open
rim, plus a 0.5 mm numerical margin. It carves without contact: on the
removal-field coupon, a tip 1.8 mm from the face takes 16 sub-samples. On the
registered CTRL_1277 cut the first samples went 1.920–1.923 mm ahead of the
metal. Published sources do not support a spherical reach ahead of the tip.
Bond and Cimino place fragmentation at the vibrating face, with suction
drawing tissue into contact. Revision 2 is an opt-in, versioned replacement.
Every revision 1 declaration and recording is unchanged.

### Declaration

The `removalField` configure action (the same action field) carries
`{"schema": "resectionlab.removal-field.v1", "revision": 2, "cusaTipRevision": 2}`
and, optionally, `"materialBoundary": "pia-clipped-v1"`. A revision 2
declaration may replace a revision 1 field that has carved nothing; any
other change of law is refused. Revision 2 is admitted only with the
operative instrument catalogue (geometry revision 2 or 3). A
non-operative engine refuses the CUSA under it. The CUSA slot then uses the
appended catalogue profile `cusa_flat_tip`; the stock `cusa` profile and its
hash are unchanged.

| Parameter | Default | Provenance |
| --- | ---: | --- |
| `tipInnerDiameterMm` (bore, mouth disc) | 1.57 | sourced: neurosurgical microtips of 1.14, 1.57 and 1.9 mm inner diameter (FDA GUDID records); range enforced |
| `tipOuterDiameterMm` (flat face, collision) | 2.0 | assumed-research; fixed by the catalogue profile |
| `tipStrokeMm` (stand-off `s = stroke × amplitude`) | 0.355 | sourced: up to 0.355 mm at 23 kHz ([Integra CUSA Excel technical brief](https://app.sales.integralife.com/advanced-energy/tissue-ablation/cusa-excel/cusa-excel-system/cusa-excel-technical-brief.pdf)); the linear amplitude mapping is assumed |
| `suctionDrawMm` (`d = draw × aspiration`) | 0.5 (≤ 0.5) | assumed-research: compliant tissue drawn into the mouth ([Bond and Cimino, 1996](https://pubmed.ncbi.nlm.nih.gov/8701547/) describe the mechanism, not a depth) |
| `subSamplesPerAxis` | 4 | numerical convergence (unchanged) |
| `fragmentationMarginMm` | 0 | none; kept only for the display contract |
| `bandMm` (viewer export band) | 2.0 | display contract |

### Tip law (`surgical_cusa_flat_tip`)

- Geometry: a solid cylinder of outer radius 1 mm with a FLAT face in the
  tool z = 0 plane at the slot position (axis tool +Z). The bore is closed
  for collision. There is no ball and no hemispherical cap. The distal 12 mm
  is tested exactly (translation exact, rotation by the rigid angular bound).
  The profile's shaft capsule starts 12 mm behind the face and covers the
  rest of the tube. The engine replaces the capsule contacts of the distal
  tube with this exact test for both powered and inactive motion. The inactive
  effect-only split of `cusaPassiveContactRevision` does not apply to this
  profile. Every distal contact is a hardware contact.
- Material: retained sub-samples are balls of radius `phi` (h/2 = 0.125 mm,
  or less where the pia-clipped boundary cuts them) about their centres.
  Owners of the cut-boundary transport patch use their transported centres.
- Contact stop: a powered move stops at the last pose where no ball
  penetrates the cylinder deeper than it did at the start (bisection, 40
  steps). The face therefore stops on the material surface.
- Removal: only if fragmentable or spared material lies within the stroke
  `s` of the face. Then every sub-sample whose ball meets the zone
  `0 ≤ z ≤ s + d`, `r ≤ 1 mm` is eligible, nearest the face first. The
  unchanged V4 capacity and selectivity pay for it; vessel wall, dura and
  membrane keep V4's dwell dose and failure. A removed centre therefore lies
  within `s + d + h/2` of the face plane and `1 mm + h/2` of the axis.
- No numerical margin. One substep takes at most the zone. The next
  substep's pose advances into what was taken. If the capacity-limited
  advance stalls the tool, that is this law's answer.
- Suction of liquid and debris acts on the raster cells of the mouth disc's
  draw region. Irrigation leaves into the nearest free cell of the sleeve
  region.

### Pia-clipped material (`surgical_material_boundary`)

Material is the set of labels of the registered pial regions inside the rest
registered pia, resolved per sub-sample. Each sub-sample has
`phi = min(phi_uncut, phi_pia)`. Here `phi_uncut` is ±h/2 (retained or
carved), and `phi_pia` is the signed distance from its centre to the rest pia,
clamped to ±h/2 and quantised to int8 steps of (h/2)/127. Masks are
`phi > 0`. Initial masks come lazily per cell from the embedded pial arrays
and labels and are cached per scene. The state records only the law, the
pial digests, the grid digest and edited masks. A pial-region cell wholly
outside the pia has no material (`exterior`). It never enters `removed`.
Vessel, membrane and other labels are never clipped. A cell whose nearest
pia is untrusted keeps its material (`unknown`). Under the boundary every
capsule contact (`touched`, `touched_many`) reads this field. It replaces the
2.5 mm pial trust band, the exterior witnesses and the separate pial refine.
Protected memberships keep their raster contact. Inside the mechanics patch
each pial vertex is bound to the Hex8 element of its containing retained
owner, or the nearest retained neighbour. Removed and exterior cells never
contribute. The vertex and the material use the same map.

Conservation is exact per edited cell: initial material bits minus
retained bits equals carved bits, per label (`check_conservation`). Tract
memberships stay per source cell. Whole-cell consumers keep their API:
occupancy, fluid and hydrostatic bodies, debris, ooze, bleeding, injury and
harm ledgers, resection assessment and the protection guards. They still see
a partly clipped or exterior cell as a whole 1 mm³ box until it is removed.
`surgical_occupancy.material_fraction` reports the retained fraction.

### Viewer contract

The `materialBoundaryV1` view field lists every source cell within `bandMm`
of an edit. Each row holds the label, the current mask words (null = full)
and base64 int8 pial distances. The drawn surface is the zero set of `phi`
on the sub-sample lattice, without smoothing, mapped through
`cutBoundaryTransportV1` by owner. `slots.<hand>.cusaTip` gives the tube
radii and the current stand-off and draw. `material_surface()` is the
engine's reference extraction.

### Measured on the registered CTRL_1277 cut (December 3)

The fork started from the action 275 CUSA stand-off state of the dry-wall
evidence (`fluid-local-transport-v3/cusa-standoff.ressectionlab`). The old law
reproduced the progressive first cut (`sha256:831bf39a…`) and actions 276 and
277 of the receipt, matching every state id. The new arm declared revision 2
with the material boundary on an untouched copy of the revision 1 field. This
is a direct declaration on an analysis fork, not a recorded action. Both laws
then repeated the same commands. Because the new metal reaches 1.6–1.9 mm
further before contact, each command was also repeated with its target pushed
2.5 mm along the tool axis ("matched").

| Measure | Old law | Revision 2 |
| --- | ---: | ---: |
| First cut, removed centres ahead of the metal face (mm) | 1.920–1.923 | 0 removed (metal short of tissue); matched: 0.106–0.413 |
| Bound: stroke + draw + 0.125 mm | — | 0.730 |
| Lateral offset of removed centres (mm) | up to 1.97 | ≤ 1.118 (face radius + h/2) |
| Metal-to-material gap at each contact stop (mm) | 1.11–1.62 | 0.000 (all stops) |
| Engine surface vertices outside the pia > 0.05 mm, near the rim | 475 of 1,159 (max 1.18 mm) | 0 of 897 rest, 0 of 834 transported (max 0.018 mm) |
| Surface-to-collision distance p99 (mm) | 0.111 (smoothed wall vs boxes) | 0.127 rest, 0.146 transported (zero set vs balls) |
| Action 276 removed (mm³, all cerebral cortex) | 11.23 (719 sub-samples) | 2.72; matched 9.31 (596) |
| Realised rate over 0.8 s (mm³/s), unused capacity | 14.0, 9.5 of 32 mm³ | 3.4 (11.6 matched), 26.6 (13.4 matched) |
| Injury events, conservation | 0, exact | 0, exact per label |
| Wall time per 40 Hz tick, action 276 (ms) | 52.5 (81.5 matched) | 22.4 (37.3 matched) |

The old surface row uses the engine's smoothed `wall_surface`. The new row
uses `material_surface`. Both count vertices within 2.5 mm of an edit on
pial-region owners and measure against the posed pia. The December 3 GPU
ray protocol (280 of 1,490 rays) was not repeated. The surface-to-collision
p99 misses the 0.05 mm target. Where the pia passes close to an empty
sub-sample, linear interpolation puts the drawn zero set on the pia, but the
neighbouring ball is capped at h/2. The collision surface then lies up to
0.125 mm inside the drawn one. Within 10 mm of the tool, 301 cortex cells
are clipped (5,070 sub-samples), 19 are exterior (1,216 sub-samples) and 63
keep untrusted pia. The pia crosses 320 labelled cells of other regions;
these are not clipped.
Receipts: `qc/engine-continuation-20261203/material-boundary/` on the
[owner drive](local-storage-ledger.md).

#### Collision against the drawn zero set (investigated December 3, still open)

The 0.127 mm gap is not a clamp artefact that a better ball radius can
remove. At the 25 worst drawn vertices of the matched 276 cut the pia grazes
a lattice edge: phi changes by only 0.05–0.11 mm over the 0.25 mm edge
(for example +0.042 to −0.011), so the linear crossing lies 0.15–0.24 mm from
the last material sample, whose ball radius is its own phi (at most h/2,
set by `phi_uncut`). Every ball family was measured against the same
vertices with the acceptance metric (p99 of |gap| at near-edit cortical
vertices, rest frame):

| Collision radius of a material sample | p99 (mm) | Side |
| --- | ---: | --- |
| phi (current law) | 0.127 | collision inside the drawn surface |
| nearest crossing on its six lattice edges | 0.121 (0.104 with h for interior samples) | inside |
| farthest crossing on its six lattice edges | 0.143 | collision outside the drawn surface |
| exact rest-pia distance and half the distance to the nearest carved sample, capped at 0.125–0.5 mm | 0.121–0.127 | inside |

A union of balls cannot follow a surface that grazes the lattice, so no
radius rule meets the 0.05 mm target. The proposed correction (not built or
measured) puts the pia itself into the collision primitive: material = the
uncut sub-sample territory
(balls of h/2 for every uncut sample, including exterior ones) intersected
with the inside of the posed pia, with the capsule, the flat cylinder and the
removal zone tested against the pial triangles. An indicative measurement on
the same vertices (distance to the boundary of the intersection approximated
by the larger of ball gap and pia distance outside it, the smaller inside)
gives p99 0.049 mm, max 0.092 mm. That changes every contact routine of
revision 2 (capsule, cylinder and zone against a clipped ball instead of a
point) and was not made. Revision 2 should not be recorded until it is. Script: `native-contact/driver/radius_rules.py` in the
December 3 engine-continuation outputs.

`tests/test_surgical_cusa_flat_tip.py` and
`tests/test_surgical_material_boundary.py` cover the declaration, the
appended profile and the no-removal-without-contact probe. They also cover
the zone and rim-gap bounds, the advance, determinism, exact conservation,
fork and snapshot/restore, the upgrade rule and the non-operative refusal.
The pia-clipped masks, the clear inactive tube, the pia stop and the single
zero set are tested. So are one transport for pia and material, the
fraction query and opt-in isolation.

## Open CUSA tube (`cusaTipRevision: 3`) and Frazier acquisition on the drawn material

### Open annular tube

Revision 2 treats the tube as a solid cylinder whose face is closed. Its suction draw covers the whole outer disc, and
its aspiration reaches behind the face. Revision 3 is an opt-in, versioned replacement. The removal-field
configure action declares it as `{"schema": "resectionlab.removal-field.v1", "revision": 2, "cusaTipRevision": 3}`,
with `materialBoundary` either absent or `pia-clipped-v1`. The combination with `pia-clipped-v2` is refused: that
law's carve front is a signed distance to the solid tool body, which the open bore does not have. Revision 2
declarations and recordings are unchanged; a generated revision 2 episode keeps its HEAD `1bc76835` state id.

One geometry (`surgical_cusa_flat_tip`) is shared by contact, removal, aspiration and the drawn mesh, in tool-local mm
with +Z towards tissue and the face at z = 0:

| Region | Geometry | Role |
| --- | --- | --- |
| Metal | annular wall `Ri <= r <= Ro`, `-L <= z <= 0` (rim face, inner wall, outer wall), then the profile shaft capsule (radius Ro, z = -40 to -L) | The only hardware contact; the only thing that stops a move |
| Aperture | open bore `r < Ri`, from the face to the capsule's round end at `L - Ro` (11 mm) on the axis | Material there is reported as `aperture`, not metal contact |
| Aperture acquisition | `r < Ri`, from the bore closure to `d` ahead of the face (aspiration > 0) | Reported as `apertureAcquisition`; no traction is modelled |
| Fragmentation | rim stroke `Ri <= r <= Ro, 0 <= z <= s` together with the aperture `r < Ri, 0 <= z <= s + d` | A sub-sample is eligible when its material ball meets this region (exact distance test) |
| Aspiration of fluid and debris | raster cells containing a point of the disc `r <= Ri, 0 <= z <= s + d` (sampled at 0.05 mm) | Nothing behind the face plane |
| Irrigation | no sleeve is declared (`irrigationSleeve: null`); the outlet is the nearest free cell meeting `r <= Ro` over the same depth | Assumed outlet |

`s = tipStrokeMm x amplitude` and `d = suctionDrawMm x aspiration`, as in revision 2.

**Tissue at the aperture with the tip inactive.** The law has no tissue deformation under the rim and no force that
draws tissue without aspiration. The rim stops at contact, before it compresses tissue. Tissue therefore lies in the
bore only where its undeformed shape already reaches past the face plane. A ridge or column narrower than the bore
(`2 Ri` = 1.57 mm) can enter it, and a convex surface of radius R enters by its sagitta `Ri^2 / 2R` (0.06 mm at
R = 5 mm). The rim or a wall stops the tool, and material inside the open bore never does. How far real tissue bulges
into the bore under rim pressure is UNKNOWN, because this law has no contact pressure.

**With aspiration on and no vibration.** Material within the draw depth of the mouth is reported as
`apertureAcquisition`. Nothing is removed, because fragmentation needs amplitude. No hold or traction is created.

**Region reporting.** `swept_regions(engine, start, q0, end, q1, aspiration=…)` returns the source cells per
region: `metalRim`, `metalInnerWall`, `metalOuterWall`, `aperture` and `apertureAcquisition`. Each CUSA
`cusa_contact` event under revision 3 carries `cusaTip.regions` with those regions and two more:
`fragmentation`, the sources carved this substep, and `aspiration`, the raster cells drained. `swept_contacts` (the
engine's hardware working contacts) returns the union of the three metal regions only. Shaft contact stays the
engine's separate shaft capsule check.

**Swept contact.** The distance to an annulus is not convex along a translation, so revision 2's golden-section search
cannot be used. A branch and bound on the pose parameter brackets the meridian coordinates of each point in a box:
`z(t)` is linear, `r(t)` is convex, and its minimum is bounded by the lateral speed. The box-to-rectangle distance is
the lower bound. It is exact to 1e-7 mm and stays exact where the gap is flat, as when material slides along the wall
during axial motion. Tolerance and safety-cap decisions are counted in `SWEEP_COUNTERS`. Both counted 0 in the tests
and the measurement below. Rotation keeps the rigid angular inflation of revision 2.

| Parameter | Value | Provenance |
| --- | ---: | --- |
| `Ri` = `tipInnerDiameterMm / 2` | 0.785 mm | sourced (FDA GUDID microtip bores 1.14–1.9 mm), declared |
| `Ro` | 1.0 mm | assumed-research (catalogue profile `cusa_flat_tip`) |
| `L` (exact length), shaft capsule | 12 mm; capsule to -40 mm | catalogue geometry (unchanged) |
| open bore depth on the axis | `L - Ro` = 11 mm | follows from the catalogue geometry |
| `s`, `d` | `0.355 x amplitude`, `0.5 x aspiration` | sourced stroke with an assumed mapping; assumed-research draw (unchanged) |
| aperture disc sampling | 0.05 mm | numerical (a fifth of a sub-sample) |
| sweep tolerance | 1e-7 mm | numerical |
| bulge under rim pressure | — | UNKNOWN (not modelled) |

**Renderer.** `operativeInstrument.ts` builds the tube from the scene's assembly (`flatTube`) in a native episode, else
from `slot.cusaTip`. It draws the annular wall as a lathe of `[Ri, Ro] x [-L, 0]` with its face at `faceLocal` and its axis
along `axisLocal`, and the shaft from the contact cover, whose capsule the descriptor's `shaft` repeats. The drawn metal
is therefore the collision metal. Revision 2 is drawn
as what it collides with: a closed face with a flush darker mouth disc, the exact length from `exactLengthMm` and the
shaft capsule from the contact cover. The previous drawing was an open 40 mm bore with a recessed lumen disc.
`operativeInstrument.test.mjs` compares the drawn outer and inner radii, wall thickness, exact length, face plane,
bore closure and open-bore depth with the descriptor to 1e-6. It does so for both revisions, with axial rays into the
bore and onto the rim.

**Measured on the generated tumour-core block** (30 substeps of 0.1 s, amplitude 1, aspiration 0.5, axial and 25°
tilted strokes, Python reference, this Mac on December 10 with a baseline job running):

| Median per substep (ms) | Rev 2, axial | Rev 2, 25° | Rev 3, axial | Rev 3, 25° |
| --- | ---: | ---: | ---: | ---: |
| contact stop (`contact_limited_pose`) | 1.51 (native march) | 1.98 | 6.11 (Python) | 6.49 |
| swept hardware contacts | 3.09 | 4.47 | 4.80 | 4.71 |
| `apply` (includes the region report) | 1.83 | 1.81 | 4.88 | 5.05 |
| removed centre beyond its declared region, max (mm) | 0.078 | 0.174 | 0.101 | 0.125 |

Revision 3 removes no centre farther than h/2 = 0.125 mm (the material ball radius) from the declared fragmentation
region. The test asserts this bound. Revision 2's zone test bounds axial and radial reach separately, so its corner
reaches 0.174 mm. The revision 3 contact stop has no native kernel yet: the existing kernels are cylinder only and
stay bit-identical.

**Limits.** Tissue that enters the bore beyond the stroke is neither fragmented nor aspirated, because there is no
lumen transport. It is reported as `aperture` on every tick. Aperture acquisition holds nothing. Fluid and debris
are per 1 mm cell, so a cell that contains part of the aperture disc drains whole. The irrigation outlet is assumed.
No pressure, seal or tissue deformation at the rim is modelled.

Tests: `tests/test_surgical_cusa_tip_revision_3.py` (12 tests) cover the following. They check the declaration and
the descriptor. Approached over a column on the axis, the tube reports only `aperture`, while the solid revision 2
face reports the same column as hardware. With the rim offset onto the column, the result is `metalRim`. The open
tube descends to the floor. Aspiration drains only the cells meeting the aperture disc, and revision 2 also drained
the cell behind the face. Removal stays within h/2 of the posed region in axial and tilted strokes, with metal never
penetrating and exact conservation. Swept contact is checked against dense sampling (40 random motions × 300
points) and the flat-gap case. Events report every region. The revision 2 episode keeps its HEAD id. In the
operative registered coupon, the rim is a passive hardware contact 0.05 mm into the pia and clear 0.05 mm above it,
and a powered stroke stops on the pia.

### Frazier aperture acquisition against the drawn material (`suctionAcquisitionMaterial`)

The opt-in acquisition (`suctionTractionV1` with `acquisitionRevision: 1`, or cut-boundary transport) tested raw
removal-field sub-sample boxes and whole cell boxes. Under the pia-clipped boundary the cell boxes reach up to 1 mm
outside the drawn pia. The test coupon puts the pia 0.5 mm below the cell-box top. With the aperture resting on the
box top, 0.5 mm above the drawn wall, the original law created a hold (reproduced in the test). The opt-in key
`suctionAcquisitionMaterial: "material-boundary-v1"` in the removal-field revision 2 declaration requires
`materialBoundary: "pia-clipped-v1"`. Under it, each material sub-sample of a clipped, exterior or edited cell is a cube
of half-width `rho = min(h/2, phi)`, its contact-ball radius, about its current centre. Transported boxes are scaled to
`rho` about their centre, and sub-samples outside the pia are dropped. Unclipped whole cells keep their box. With the
key, a 0.5, 0.25 or 0.05 mm gap creates no hold. Seated on the drawn wall, the aperture grips with a sub-sample
footprint whose bits are all inside the pia. Through `suction_traction.apply`, the gap creates a hold without the key
and none with it. Absent the key, nothing changes. Tests: `tests/test_surgical_suction_material_acquisition.py`
(4 tests). Limits: the cube is the ball's bounding cube, so it overshoots the zero set by up to `(sqrt(3) - 1) rho` on
the diagonals. A contact primitive on the drawn zero set would replace it; it is not built yet. The Frazier finite-contact path with cut
transport (`frazierContactRevision`) under the key is implemented but has no dedicated test yet.

These are internal consistency checks of the declared laws on generated geometry, not anatomical or device
validation.

### CUSA aspiration under fluid law revision 4

With fluid law revision 4 declared, a flat CUSA tip (tip revision 2 or 3) takes liquid through
`surgical_fluid_hydrostatic.aperture_aspirate`: the capture region is the cylinder of the bore radius Ri
about the tip axis, from the posed face centre to the declared suction draw d ahead of it, the same
aperture geometry the tip descriptor states. Liquid is taken only where a point of that region lies
below a body's level (or in a fresh deposit below its own fill); a raster cell that merely contains
part of the disc above the surface gives nothing. Debris still leaves through the mouth cells. The
fluid ledger books CUSA aspiration and irrigation from the CUSA's own counters
(`cusaV4.fluidAspiratedMm3`, `irrigationAddedMm3`, `irrigationEscapedMm3`), so the CUSA notes neither
(`note_inflow` is not called under revision 4). Without revision 4 the per-cell take is unchanged.

### Resting open tube in the shared clock

Under tip revision 3 the shared clock (`surgical_clock.advance_instruments`) books a resting CUSA
hand's contacts from the exact open tube (`pose_contacts`: rim, inner and outer wall) instead of the
profile's `flat-annular-tip` sphere, which fills the open bore. Tissue standing in the bore without
touching metal is therefore not a contact. Revision 2 keeps the sphere.

Under fluid law revision 4 and tip revision 3 the fluid test `test_fluid_law_4_cusa_aspiration_takes_pool_liquid_only_inside_the_aperture_disc`
checks the aperture take and the ledger; `test_stationary_open_tube_reports_no_phantom_contact_from_its_bore` checks the clock.
Other consumers of the tool envelope (retained-tissue collision of the previous pose, free-flight admission, vessel
lumen and rod contact) still read the working sphere that fills the bore under revision 3. That is conservative for
tool-tool conflicts and a known phantom for tissue standing in the bore; it is the next change to this law.

## Material boundary `pia-clipped-v3`: the open tube against the drawn zero set

Engineering law of the sandbox on generated coupons; not tissue validation.

### Declaration

`materialBoundary: 'pia-clipped-v3'` is accepted only with `cusaTipRevision: 3` (refused otherwise with
`INVALID_REMOVAL_FIELD:pia-clipped-v3 is defined with cusaTipRevision 3`). `suctionAcquisitionMaterial:
'material-boundary-v1'` is accepted with `pia-clipped-v1` or `-v3`. v1, v2 and every recording without the
declaration replay unchanged (the revision 2 episode state id and the v1/v2 suites are unchanged). The desktop does not declare it yet.

### Fields and the drawn surface

v3 keeps v2's fields: the int8 pial distance table `phi_pia` (clamp +-2h) and the recorded carve front
`phi_uncut` (int8, clamp +-2h, quantum 2h/127), with retained bits `(phi_uncut > 0) & initial`
(`check_front`). The drawn material is, on the six-tetrahedron split of every sub-sample lattice cube,
`{f_lin > 0} & {g_lin > 0}` with `f = phi_uncut`, `g = phi_pia` linear on each tetrahedron: one convex polytope per
tetrahedron (`material_surfaces` draws its boundary; `view` reports `contactPrimitive:
'drawn-zero-set-polytopes-v1'` under v3).

### Collision primitive: the drawn polytopes

Contact, removal-zone admission and Frazier acquisition test the same polytopes the viewer draws
(`surgical_material_boundary.polytopes`). Their vertices are enumerated exactly from the integer quantised
corner values (corners, edge crossings of f or g, face points where both vanish, every feasibility decision an
integer sign). Cubes with all eight corners inside are one 8-vertex box. Each vertex is moved by the owner of
its nearest lattice sample (cut transport `points_ras` for patch owners, else the raster location shift, else
rest), which is the rule the drawn vertices follow, so the posed collision boundary is the posed drawn surface.
Each polytope's owner is the sample of its tetrahedron with g > 0 and the largest `min(f, g)`; its kind is
that owner's V4 kind (fragmentable, spared, other).

Why not h/2 balls of uncut samples cut by the posed pial triangles: with the
signed-distance carve front, the drawn cut wall lies between samples, and h/2 balls around retained samples
stand up to h/2 = 0.125 mm off that wall and leave gaps across diagonal cuts; an earlier 0.049 mm figure for that primitive
was measured at pia vertices only. On cut coupons balls cannot meet p99 <= 0.05 mm (see the measurement). The pia
side uses `g_lin` from the quantised table (quantum 0.0039 mm), because the drawn surface uses `g_lin`, not
the triangles.

Tests on a polytope (scalar reference in Python, native kernels in `_contact_cpp`):

- `tube_touch`: does the hull meet `{rin <= r <= rout, z0 <= z <= z1}` about an axis: the hull is cut to the
  slab (vertices in the slab plus every pairwise edge crossing of the two planes), its 2D convex hull meets the
  annulus when its largest radius reaches `rin` and the disc of `rout` meets it (a vertex, an edge, or the
  origin inside). Exact for convex polytopes.
- `capsule_touch`: the cylinder part of a capsule by the same slab test, the end balls by vertex, segment and
  triangle distances (Ericson's closest point).
- `tube_sweep`: a translation of the tube meets a polytope at fraction t exactly when the polytope swept back
  (hull of V and V - t delta) meets the tube at the start; that set grows with t, so bisection (`_BISECTION_STEPS`)
  returns the last free fraction. Polytopes the tube already meets at the start do not stop it (as revision 2
  allows the start depth).

A bounding-sphere prefilter precedes every exact test.

### Removal under v3

A sub-sample is carved when its centre lies in the tube's fragmentation region: rim `r <= Ro'` to the stroke
`z <= s`, aperture `r <= Ri'` to `z <= s + d` (draw), capped at the reached depth; the front is recorded as the
signed distance to that stepped solid (`record_front` with `innerRadius`, `rimDepth`). `Ro' = Ro + c`,
`Ri' = Ri + c` with `c = 3 h^2 / (8 (Ro - sqrt(3) h)) + quantum`: linear interpolation of a distance to a
cylinder of radius R on a tetrahedron (edges up to sqrt(3) h) overestimates it by at most `3 h^2 / (8 r_min)`, so
without `c` the drawn material of the tube's own cut stands inside the tube and stops it. `c` (0.027 mm at the
catalogue tip, h = 0.25 mm) is reported as `frontClearanceMm`; it is a margin of the representation, not a
physical law. Fragmentation needs drawn material of a stopping kind within the stroke ahead of the face
(`materialInStroke`, a `tube_touch` on the polytopes). When drawn material lies in the stroke but no sample centre
does and the stroke was not budget limited, the front is still recorded (bits keep their sign), so the tube does
not stall on sub-sample material between centres.

### Frazier acquisition under v3

With `suctionAcquisitionMaterial` and v3, the split cells (clipped, exterior or edited) and the transported patch
owners enter `classify` as their drawn polytopes (every vertex pair an edge; the section of a convex hull is the
hull of its crossings), not as sub-sample cubes or rho-scaled boxes (which overshoot the drawn wall by up to
0.09 mm).

### Region report

`swept_regions` reports the same regions as revision 3 with the polytope tests; the metal part a touched
polytope meets is labelled at the face position nearest its centre along the translation (a reporting label).
The fluid-law-4 aspiration region reads the cells `aperture_aspirate` took liquid from (its uptake records),
not a copy and diff of the fluid dictionary.

### Contact parts for capsule consumers

`surgical_cusa_flat_tip.contact_parts(engine, slot, position=None, quaternion=None)` returns
`surgical_motion.envelopes` unchanged for every slot except the open tube. For the open tube the profile's
'flat-annular-tip' sphere, which fills the open bore, is replaced by 32 'working' wall capsules (centre line at
the mean wall radius, z from -L to the face) whose union contains the metal annulus: radius 0.142 mm, overshoot
0.035 mm radially and up to 0.142 mm ahead of the face at the catalogue tip. Consumers that test material use
the exact `pose_contacts`.

The capsule consumers read it: the world clock's free-flight check (`surgical_world_clock._others_clear`), the
vessel lumen cut (`surgical_effects.apply_effect`), the vessel rod work capsules
(`surgical_vessel_rods._work_capsules`) and the embedded vessel contacts
(`surgical_embedded_vessels._tool_capsules`). Tissue or a vessel standing in the open bore therefore neither
blocks free flight nor registers vessel contact, while the wall still does
(`tests/test_surgical_open_tube_contact_parts.py`). Every other slot gets the profile list unchanged, so
recordings without tip revision 3 keep their state ids.

### Removing given sub-samples (fragment aspiration)

`surgical_removal_field.remove_sub_samples(engine, sub_samples) -> (emptied, summary)` takes a given set of
retained sub-samples: `sub_samples` maps a source cell to a boolean mask of `n**3` (field bit order) or the
field's packed words. Every requested sub-sample must be retained material now (an unedited cell holds its
initial material, the pia-clipped initial mask under a material boundary); otherwise nothing changes and
`ValueError` is raised (`REMOVAL_FIELD_SUBSAMPLE_NOT_RETAINED`, `REMOVAL_FIELD_SUBSAMPLE_CELL_REMOVED`). The
ledgers move as under `carve` (masks, `emptied`, `removedSubSamples`, `removedByLabel`, `removedByTract`); no
capacity, carry or `_removal_field_last` changes. Under a front law the taken sub-samples' `phi_uncut` becomes
-127, so `check_front` holds and the drawn wall lies between taken and retained sub-samples. As with `carve`,
the caller removes the emptied cells from `engine.state['removed']`. Tests:
`tests/test_surgical_removal_sub_samples.py` (pia-clipped-v1 and -v3).

### Native kernels

`_contact_cpp` adds `tube_touch`, `capsule_touch` and `tube_sweep` beside `cylinder_gap`, `swept_gap` and
`contact_march` (unchanged). Each mirrors the scalar reference operation for operation (built with `-O3
-fno-fast-math -ffp-contract=off`); `tests/test_surgical_material_v3.py` checks bit equality on random and
degenerate polytopes. `RESECTIONLAB_REFERENCE_PATHS=material-polytope-native` runs the Python reference.

### Measurements

Drawn zero set against the collision boundary (December 10, generated coupon `registered_cortex(84.2)`). Drawn wall and pia vertices
within 2.5 mm of a cut axis are probed along their mesh normal at 0.002 mm steps over +-0.2 mm with an exact
inside test (half-spaces of each polytope's convex hull); the deviation is the distance to the nearest
inside/outside change, so 0.001 mm is the probe resolution. "Transported" applies a smooth non-uniform owner map
(bend and shear, up to 0.35 mm) to the material and to the drawn vertices by their nearest-sample owner.

| Coupon | Vertices | Median | p99 | Over 0.05 mm |
| --- | --- | --- | --- | --- |
| oblique 25 deg, rest / transported | 9630 / 9862 | 0.001 / 0.001 | 0.001 / 0.001 | 0 / 0 |
| adjacent cuts 1.6 mm apart | 11752 / 11888 | 0.001 / 0.001 | 0.001 / 0.001 | 0 / 0 |
| undercut (45 deg then vertical) | 17444 / 17366 | 0.001 / 0.001 | 0.001 / 0.001 | 20 / 26 |
| thin bridge 0.3 mm | 18118 / 18094 | 0.001 / 0.001 | 0.001 / 0.001 | 0 / 0 |
| cut at x = -7.62 mm beside a cortical-artery column at x = -6 mm | 8542 / 8536 | 0.001 / 0.001 | 0.001 / 0.069 | 10 / 283 |

The undercut outliers (13 and 14 vertices with no boundary within 0.2 mm on their normal) are vertices whose
mesh normal is not defined by a surface sheet (the drawn wall and pia meeting at the overhang edge, where the
area-weighted normal of both sheets runs along the surface); they are not a gap between the drawn and the
collision material, which share vertices. The rev 2 ball primitive (retained sub-sample balls of radius rho) on
the same states shows median deviations of 0.075-0.125 mm where a crossing exists and no crossing within 0.2 mm
for about half the vertices (rho shrinks to zero at the front), so it cannot meet p99 <= 0.05 mm.

Per-substep cost, native kernels, median of 30 substeps on the same coupon under a machine load of about 10
(ms; contact stop / swept contacts / apply):

| Case | rev 2 + pia-clipped-v2 | rev 3 + pia-clipped-v3 |
| --- | --- | --- |
| plunge from the pia, axial | 1.5 / 2.4 / 2.4 | 9.3 / 7.6 / 14.6 |
| tube buried in material, axial | 1.7 / 4.2 / 1.6 | 14.4 / 15.0 / 19.4 |
| tube buried, 25 deg | 1.8 / 5.0 / 1.8 (does not advance) | 16.7 / 17.5 / 22.0 |

The vessel coupon passes at rest. Transported, 283 of 8536 vertices (3.3 percent) deviate by more than 0.05 mm
(p99 0.069 mm); the cause is not yet isolated. The coupon's smooth map moves only owners labelled 11 or 14, so a
discontinuity of the map at vessel-adjacent owners is the first thing to check.

Most of the v3 cost is the polytope gather in NumPy (about 4.5 ms per query; three queries per substep); the
exact tests run in the native kernels. A native polytope builder or a per-tick gather shared by the contact stop,
swept contacts and apply is the next step to fit the 25 ms tick.

#### One gather per substep

`surgical_material_boundary.gather_tick` gathers the polytopes once at the contact stop, over the tube's
translation and the zone ahead of the face (`zone_depth` at amplitude and aspiration 1). The swept contacts, the
apply pose scope and `pose_contacts` read that set when their capsule lies inside it, with the same filter as
`polytope_scope`. The set is tied by identity to `engine.state`, the field, the occupancy owner and the cut
transport, and to an epoch that `carve`, `record_front`, `reconcile` and `remove_sub_samples` advance; any
change falls back to a direct gather. `RESECTIONLAB_REFERENCE_PATHS=material-polytope-tick` gathers per query.
`tests/test_surgical_material_v3.py::test_one_gather_per_substep_repeats_the_per_query_gathers` checks equal
poses, contacts and field over 12 tilted substeps.

Per substep, median of 30, native kernels, same coupon, machine under load (ms; contact stop / swept / apply):

| Case | one gather per substep | gather per query |
| --- | --- | --- |
| plunge, axial | 14.6 / 6.1 / 9.9 (30.5) | 23.4 / 14.7 / 18.9 (56.9) |
| plunge, 25 deg | 17.1 / 7.4 / 11.4 (35.9) | 26.5 / 16.5 / 20.7 (63.7) |

Both runs remove the same sub-samples (572 and 610) and advance the same distance.

#### Removal zone on the drawn material under pia-clipped-v3 (December 11)

Under `pia-clipped-v3` the tube collides with the drawn material polytopes
`{f > 0} ∩ {g > 0}`. A retained sub-sample whose polytope is bounded by the
initial pia `g` (beside unlabelled cells, where `f` is held at +127) could
meet the stroke solid while its centre lay outside the centre-based removal
zone. The tube then stopped on material it could not carve; the hidden app
showed 38 partial applies without carving at site B.

The rule is now one surface for contact and removal. One application carves
the centre zone as before and records the front. It then takes a residual
pass (`surgical_cusa_flat_tip.residual_plan`). Every retained sub-sample whose
drawn polytope still meets the stroke solid (`tube_touch`, inner radius 0,
`0 <= z <= s`, contact tolerance on every side) is fragmented with the unused
capacity of the same application. The aperture draw is unchanged. The event
reports `residualSubSamples`.

- Conservation stays exact. The residual pass is a second `rf.carve` against
  the remaining budget and is counted in `carvedSubSamples`, `carvedMm3` and
  `carvedExact`. `check_conservation` holds on every coupon.
- Front record: a taken sub-sample now ends at `-1` quantum under v3 (it was
  `0`). Residual samples lie outside the swept solid, so their uncut distance
  could be exactly zero. A zero value on a lattice point gave degenerate drawn
  vertices (no crossing for the acceptance probe). `check_front`
  (`retained == (phi > 0) & initial`) is unchanged.
- Emptied cells: under v3, a cell that a carve empties keeps no positive value
  in its front row, including on bits outside the material (`g <= 0`). Without
  this, a tetrahedron between a taken bit and such a bit held a sliver of
  `{f > 0, g > 0}` that the view drew but no polytope carried, because its
  owner was the emptied cell. On the adjacent coupon this gave 216
  no-crossing vertices.
- Clearance: residual removal lies within one polytope (at most √3 h) of the
  swept solid. The drawn surface and the collision boundary both follow the
  recorded front, so they still agree.

This is a change inside v3. No recording declares `pia-clipped-v3`; the v1
and v2 laws and every recorded state id are unchanged.

#### Polytope gathers held per material token

`surgical_material_boundary.polytopes` keeps a small set (8) of gathers for
the current material token: `(state, field, material epoch, occupancy, cut
transport, builder flag)`. An identical capsule returns the same frozen
`Polytopes` object. A capsule inside a held substep gather returns that
gather's filtered subset, using the same filter as `polytope_scope`. That subset may
hold more polytopes than a direct gather, which is harmless because every
consumer runs exact tests. Only a substep's gather (`gather_tick`) serves
contained capsules; any other held gather serves only an identical capsule.
Callers must not mutate a returned set (its arrays are read-only). Selecting
`material-polytope-builder` also builds every query directly. Its tests edit
the field in place, outside the material writers that advance the epoch.

The reference names are `material-polytope-memo` (no identical-capsule
reuse) and `material-polytope-tick` (no containing-gather reuse). The
differential test runs all four combinations and requires equal results.

#### Unlabelled cells carry no uncut material under v3

Under `pia-clipped-v3`, an unlabelled cell (label 0, such as source vacancy
inside the head) carries `phi_uncut = -127` as well as `phi_pia = -127`
(`surgical_material_boundary.unlabelled_uncut`). This holds in
`_cell_values`, in `lattice_fields` and in the native builder
(`Lattice.polys(..., unlabelled_uncut)`).

With +127, a taken bit beside such a cell (`f <= -1`, `g` up to +127) left a
drawn sliver about h/2 thick. Its owner was the taken bit, so no retained
sub-sample could remove it. The tube stopped on it for good: at site B of
CTRL_1277, and on a generated coupon with an unlabelled column (23 of 30
strides without advance).

With -127, material beside an unlabelled cell ends at the first of the two
zero crossings, which is where the pia already ended uncut material. v1 and
v2 keep +127. The renderer must apply the same rule; the fixtures are in the
sandbox scratch.

#### Label boundary of pia-clipped-v3 (`labelBoundary`, law `label-net-v1`)

Opt-in on a revision-2 removal field with `materialBoundary: 'pia-clipped-v3'`:
`labelBoundary: {'law': 'label-net-v1', 'groups': ['brain']}` (groups default to `['brain']`; `dura`, `bone`,
`scalp` may be added). Without it v3 is unchanged and its recordings replay to the same ids.

Under plain v3 the tissue's edge against an unlabelled cell is a voxel face (0.71 mm steps on an oblique wall,
90° edges). With the label boundary, material is `{phi_uncut > 0} & {g > 0}` with `g = min(phi_pia, phi_X)`, where
`phi_X` is the signed distance to a constrained surface net of the class group's labels:

- **Groups.** brain: the regions the registered pia clips and every label not in another group (vessels and
  tracts included, so no gap opens between brain and vessel); bone: material `bone`; dura: CUSA kind `dura`;
  scalp and galea: CUSA kind `soft_tissue`. A labelled point of a group that is not enabled keeps `phi_pia`.
- **Net.** One vertex per dual cube the group's indicator crosses (edge padding at the grid border), one quad per
  face-adjacent label change (split on the shorter diagonal), 256 Jacobi steps of Taubin lambda|mu smoothing
  (0.5, -0.51) on the uniform umbrella, each clamped to a band `[0.5 - b, 0.5 + b]` of the vertex's own dual cube:
  `b = 0.125` voxel where a corner cell of the cube lies in a same-label run of at most two voxels along an axis,
  `b = 0.5` elsewhere. Sign from the cell's label and the parity of triangle crossings to the cell centre; the
  distance is exact point-to-triangle in mm, sampled at the sub-sample lattice points and quantised like
  `phi_pia`, never to zero (|phi| >= 1 quantum on the parity's side). The rule is symmetric in tissue and gap.
- **Vacant points** (unlabelled cells, and cells of an exposure body the engine holds `held`, `supported` or
  `parked`: such a body is not material at its rest location). The label term is `L = max_X phi_X`. Where
  `L > 0` the point is carried by the first labelled point of the maximising group within two lattice-tetrahedron
  steps (a fixed 64-offset stencil, nearest first) with `g > 0` and not in an exposure body: `g = min(L, phi_pia)`
  if the carrier's region is pial, else `L`; `f = min(stored phi_uncut of the vacant cell or +127, f(carrier))`.
  Without a carrier `f = -127` and `g = -1` quantum; with `L <= 0`, `g = L`.
- **Ownership.** A polytope whose best corner is vacant is owned by that corner's carrier, a retained sub-sample
  of a labelled cell, so everything drawn is carvable (the December 10 stall cannot return: tested with strides
  on a vacancy column and a one-voxel sulcus). The carve front also lowers `phi_uncut` of vacant points in the
  swept solid; those rows are geometry, not ledger entries (`check_front` reads labelled cells only).
- **Ledger.** The removal ledger stays on sub-samples of labelled cells. The initial material of a labelled cell
  is its points with `g > 0`: a definition change of v3 under this declaration (sizes below).
- **Provenance.** The state record (`materialBoundaryV1.labelBoundary`) names the law, groups, band, relaxation,
  carrier steps, group rule and displaced statuses, and states the boundary is a model estimate derived from
  segmentation labels. The registered pial surface stays drawn across a sulcus where no cut opened it.
- **Cache.** The nets are prepared patient assets: built on first use per process, keyed by the label array's
  digest, the law and the group's labels (`surgical_label_boundary._nets`, at most 8), never in the state or its
  hash; only the declaration record is in the state.
- **Consumers.** `material_rows(engine, cells)` gives `(f, g)` as the polytope builder reads them (vacant rules
  included) for the fluid container and other readers of the open space; `lattice_fields` and `view()` follow the
  same rows (`view()['labelBoundary']['vacantRows']` lists the vacant skin cells beside the band).

Choice of the band (generated cases, 1 mm voxels, n = 4; drawn field = the tetrahedral interpolation of the
quantised lattice values; `band_study.py` in the round's scratch, archived with it):

| relaxation, band | oblique terrace | p99 / max adjacent angle | thin features (sheet, gap, bridge, channel; axis, oblique, (1,1,0), (1,1,1)) | volume / labels (box 7x7x5, balls r 2.6, 4.3, 7) |
| --- | --- | --- | --- | --- |
| labels (b = 0) | 0.71 mm | 90° | reference | 1 |
| umbrella, b = 0.125 | 0.53 | 49.8° | nothing lost | |
| umbrella, b = 0.25 | 0.31 | 31.1° | (1,1,0) one-voxel sheet 13 -> 39 components | |
| umbrella, b = 0.375 | 0.17 | 10.6° | 1x1 and 1x2 bridges and channels lost | |
| umbrella, b = 0.5 | 0.02 | 1.3° | oblique sheet split in 14, (1,1,1) sheet lost | |
| umbrella, adaptive 0.125 / 0.5 | 0.0215 | 1.28° / 2.7° | nothing lost | 0.69, 0.72, 0.78, 0.88 |
| **Taubin (0.5, -0.51) x 256, adaptive 0.125 / 0.5** | **0.074** | **1.28° / 2.58°** | **nothing lost** | **1.06, 0.96, 1.05, 0.99** |

The uniform umbrella alone shrinks convex labels by up to half a voxel (the band is its only limit): a 7x7x5
coupon kept 69 % of its material. Taubin smoothing keeps compact volumes within 6 % of the labels at the price of
a 0.074 mm undulation on the oblique plane (adjacent angles unchanged). The one-voxel (1,1,0) and (1,1,1) sheets are
already split by the six-tetrahedron lattice at b = 0 and keep exactly the labels' components. Carriers within one
tetrahedron step left 144 orphan points on the oblique plane; two steps leave none.

Coupon agreement (drawn against collision, `v3/acceptance.py` with the declaration, median and p99): 0.001 and
0.001 mm on nine of the ten cases (oblique, adjacent, undercut, thin bridge at rest and transported; beside vessel
transported), outliers over 0.05 mm at unit-7 counts (0 to 40). Beside vessel at rest: p99 0.009 mm, 109 of
11,284 vertices over 0.05 mm; every one of them has a solid collision polytope at the vertex (crease and corner
vertices of the vessel/coupon junction where the probe along the averaged normal misses), none is drawn without
collision. Two rules came out of this measurement: |phi_label| is never quantised to zero (exact zeros made
zero-thickness fins), and a vacant point without a carrier has g = -1 (with g > 0 it formed slivers owned by an
uncarvable vacant point: 168 drawn-only vertices on the oblique case).

Real heads (read-only, `site_engine_study.py`; CTRL_1277 box around the stand-off tip with its flaps parked, CTRL_1686 box around the declared exposure site; volumes against plain v3 = labels inside the pia):

| | CTRL_1277 | CTRL_1686 |
| --- | --- | --- |
| brain net: build, vertices, memory | 8.6 s, 233,601, 52.6 MB | 11.5 s, 298,270, 66.5 MB |
| dura / bone / scalp nets | 2.4 / 7.7 / 7.9 s, 17 / 48 / 48 MB | 2.2 / 7.4 / 6.8 s, 15 / 45 / 41 MB |
| first fold of a labelled cell, vacant row | 0.50 ms, 0.12 ms (brain); 0.69, 0.46 ms (all groups) | 0.34, 0.22 ms; 0.61, 0.53 ms |
| site B (brain): trimmed / added / lost cells / closed gaps | 6.5 / 10.8 mm3 / 0 / 0 | n/a |
| exposed field 24 mm, brain: trimmed / added, points changed | 216 / 237 mm3 of 234,763 mm3, 29,013 | 247 / 267 mm3 of 195,992 mm3, 32,895 |
| exposed field 24 mm, all groups: trimmed / added, points changed | 2,227 / 1,994 mm3, 270,194 | 2,634 / 1,020 mm3, 233,867 |

Lost labelled cells and closed unlabelled cells are 0 in every box. The scalp, galea, bone and dura groups stay
off by default (`groups: ['brain']`).

What this does not yet show: the renderer does not read `g` and the vacant rows, so no app capture shows the label boundary; the fluid container still reads the material without `material_rows`; and a carving tick on the coupon costs 16.0 ms against 12.1 ms without the declaration, mostly the Python vacant-skin front. The net build of 9 to 12 s happens at the first declaration in a process and belongs in scene preparation with an on-disk cache.

##### Drawn rows equal contact rows, the wall change journal and native split transport (December 12)

Three changes of representation and execution under the label boundary. None changes a law: the 54 frozen
real-head state ids are equal with the native path, with the extension hidden and under each reference path, and
the 160-quantum comparison is equal. The wire and row layouts are in
[the stream contract](episode-stream-contract.md).

**What the view publishes.** `material_rows(engine, cells)` supplies the fluid container's two quantized fields. The label-boundary view publishes `resectionlab.material-boundary-view.v3`. Its rows give the source cell, original label, vacancy flag, f, g and the carrier code. The values include the contact builder's vacant rules. Displaced sources have rows even away from an edit, so the vacant rest geometry takes precedence over the base labels. The carrier is a fine-lattice stencil offset that assigns polytope ownership. Contact maps each clipped vertex by its nearest lattice sample using the row-independent cut map. The label boundary remains a model estimate derived from segmentation. The view introduces no physical threshold or calibration.

**Wall change journal.** With the label boundary declared, the episode publisher builds its wall from `wall_cells` and `wall_rows`. A cursor records the publication point in a bounded journal of source-cell writes. `wall_changes` returns sorted dirty cells, kind flags and an inclusive voxel bounding box. Select `RESECTIONLAB_REFERENCE_PATHS=material-journal` to rebuild the wall at each sample.

The cursor survives committed actions and episode ticks. The candidate stages its writes until the engine accepts it. Discarding a candidate leaves the committed cursor usable. A fork, save/restore, or history eviction requires a fresh wall, as does a field replacement whose ancestry the transaction cannot verify.

A contact stop can restore a checkpoint taken inside the same candidate. The engine verifies the identity of the installed checkpoint state and its removal field, then resumes the journal from that field. Cells touched by discarded substeps may still be included in the dirty set. The journal and checkpoint marker are private runtime data and do not enter the state ID or snapshot.

**Native split transport.** The row-independent native lattice map also evaluates Hex8 split transport. It selects the piece after the closed-element test. At a shared sub-sample face it keeps the incoming piece if that piece touches the point. A point entirely in removed sub-samples also keeps the incoming piece. The 1e-9 tolerance in block sub-sample coordinates is the existing numerical face tolerance. The same selection applies when a point follows a neighbouring patch cell. `RESECTIONLAB_REFERENCE_PATHS=material-transport-native` selects the Python implementation. The cube cache invalidates split topology changes and tracks displacement of every piece in a split block, including a piece that owns no whole raster cell. It synchronizes transport on gathers with relocated owners before it reuses mapped vertices. The centre prefilter still applies only when owners stay in their own raster cells.

**A stale cache in the resident gathers, fixed.** Commit `421f431c` (December 11) skipped the synchronisation of
the resident cube cache for a relocated gather, so a gather relocated after a cube edit could read stale cubes.
Runs made with that code and the resident cache on a state with relocated gathers can carry a different
trajectory: one real-head fluid receipt of December 11 did, and it reproduces exactly when the skip is restored.
The cache is now synchronised before the relocation branch, and
`test_cube_cache_refreshes_a_relocated_gather_after_an_edit` fails with the old condition. The frozen 54-id and
160-quantum references predate the defect or do not use the path, and still reproduce.


#### Cut transport of lattice points owned outside the patch (v3)

The cut transport moves a lattice point by the owner of its nearest sample.
Before this rule, a point whose owner was not a patch owner (an unlabelled
cell, a cell without a mechanics element) stayed at rest. The drawn surface
and the collision polytopes then tore at the patch edge. On the transported
besideVessel coupon, the 74 such vertices deviated p50 0.045, p90 0.073,
max 0.101 mm.

Under `pia-clipped-v3`, such a point follows the nearest patch owner among
the 26 raster neighbours of its owner cell. The nearest owner is the one whose
cell box `[c - 0.5, c + 0.5]` is closest to the point; ties go to the lower
cell id. The point is clamped into that box, and it moves by the neighbour's
map at the clamped point (`map(c, v') - rest(v')`). At the shared face this
equals the neighbour's own map, so there is no tear. A point with no patch
neighbour stays at rest.

One function (`surgical_material_boundary._transport_points`) serves both the
Python and the native builder. Result: the 74 vertices are now at 0.001 mm,
and every acceptance coupon is at p99 0.001 at rest and transported. v1 and
v2 are unchanged. The renderer needs the same rule. The fixture
`vessel-coupon-transport-v3.json` gives rest and mapped RAS per drawn vertex.

#### Exact speed items

`Polytopes.take` slices the held centres and radii; they are per-row
reductions, so the result equals recomputing them. The reference path
`material-polytope-take` recomputes them instead.

The material token of the held gathers is computed once per query (the query's
gather writes nothing). The reference path `material-memo-token` recomputes it
at every read and write.

Under `pia-clipped-v3` the motion map of a lattice point depends only on that point and its owner. It does not
depend on where the row sits in a batch. The steps are:

- the frame affine, per axis `((a0*x0 + a1*x1) + a2*x2) + a3`;
- the owner's element lookup;
- the trilinear corner weights `((1*f0)*f1)*f2`;
- the displacement `w0*c0 + ... + w7*c7`, summed left to right;
- for owners outside the patch, the follow rule: the first nearest eligible neighbour in raster order by the
  distance `(g0*g0 + g1*g1) + g2*g2`, the point clamped into it, the neighbour's displacement added.

None of these steps uses a fused multiply-add. The native kernel `lattice_map` (`_material_cpp`) and the Python
reference `surgical_material_boundary.lattice_map_reference` use the same scalar arithmetic. The reference is
written as explicit elementwise sums, not `@` or `einsum`. A test checks that the two give equal bits on single
rows, on reversed batches and with ties, NaN corners and relocated owners. The reference path
`material-transport-native` runs the Python version.

The earlier v3 map used a batch matrix product. Under Accelerate, the rows of that product depend on their place
in the batch, so the same lattice point could map to different bits in two gathers or on two machines. This change
is part of the definition of v3, not a new revision, because no recording declares v3. v1, v2 and every other user
of `CutBoundaryTransport.points_ras` keep the batch product and their bytes.

Size of the change (old batch map against the new map, on the lattice points of real gathers):

- the five acceptance coupons, at rest: 0 points differ;
- the same coupons under a cut transport with displaced corners: about 100 of 240,000 points differ, by at most
  1.4e-14 mm;
- CTRL_1277, after the moving applies: about 58 % of the points differ in the last bits (70,064 of 121,421 in
  the 12 mm tube capsule, 300,126 of 515,635 in a 4 mm band), by at most 3.6e-14 mm.

Agreement between the drawn surface and the collision surface stays at median and p99 0.001 mm on all ten coupon
cases.

#### CUSA aperture aspirates free fragments (cusaTipRevision 3)

Under tip revision 3, when the tube is active with aspiration above zero, the
aperture is passed to `surgical_tissue_mechanics_v4.aspirate_fragments` after
the removal of the interval. The aperture is the face centre with the bore
radius as reach; this is the entry the Frazier already uses. The volumes of the
aspirated fragments are added to `debrisAspiratedMm3`, both in the ledger and
in the `cusa_contact` event, which also carries `fragmentsAspiratedMm3`. The
`fragment_aspirated` events follow it. Without fracture revision 2, nothing is
called and no state changes. No existing recording or test combines tip
revision 3 with fracture revision 2, so no existing revision-3 id changes.

Measured on the real head (CTRL_1277 site B, stepping revision 3 at 40 Hz,
headless `u5/d_profile.py`, state ids equal across all runs, 30 of 30):

| | Reference paths | New default | Rule (C) removed |
| --- | --- | --- | --- |
| Moving apply, ms per tick | 19.1 | 18.3 | 17.9 |
| Stationary cutter (other hand inspects), ms per tick | 114.4 | 100.9 | 83.5 |
| Stationary apply, ms per tick | 33.9 | 32.5 | 27.7 |

The cut-transport mapping is the largest remaining cost of the stationary
tick, at about half of it. The rule (C) column is a scratch monkeypatch,
included only to show what the rule costs. It is not a selectable path.

#### A sideways stop on the tube wall is a side contact (pia-clipped-v3)

The side of the open tube does not cut. Only the zone ahead of the face
fragments, and there is no evidence that the vibrating side should. Without
this rule, a lateral move into the wall of the tube's own corridor stopped on
the outer wall and was reported as `TISSUE_ASPIRATION_IN_PROGRESS`, although
no later apply at that pose removes anything. On CTRL_1277 site A, 44 of 160
steps were such partials, with 0.0–0.05 mm³ carved and the budget unused.

Under `pia-clipped-v3` the dwell is classified by
`surgical_cusa_flat_tip.side_contact`. The stop reports `TUBE_SIDE_CONTACT`
when both of these hold:

- nothing ahead of the face is eligible (neither the stroke's zone nor the
  residual pass);
- every polytope the metal touches lies wholly behind the face plane.

The `tube_side_contact` event then replaces `cusa_contact_dwell` and carries:

- the unit side direction (RAS, perpendicular to the axis, towards the contacts);
- `behindFaceMm`, the smallest distance of a contact behind the face;
- the wall (outer or inner);
- the touching sources;
- `remainingPathMm`.

A stop with removal under way still reports `TISSUE_ASPIRATION_IN_PROGRESS`.
v1 and v2 keep today's strings. A sweep along a cavity wall makes headway only
when the face leads: some axial advance per lateral step, or a tilt.

#### The tube's side under tubeContactRevision

Under `tubeContactRevision`, the contact stop of the powered tip uses only the
first 0.5 mm of the tube behind the face
(`contact_limited_pose(..., stop_length)`, called through
`surgical_passive_contact.tube_limited_pose`). The side behind that band
indents compliant tissue the patch carries. Contacts within 0.5 mm of the face
still stop the tube; this includes the corner contacts of a sideways sweep.
Without the declaration, the whole exact tube stops it, as before.

#### Native cut transport

`_material_cpp.transport_rows` interpolates the cut transport per row. It does
the owner lookup, the closed-element test, the trilinear weights and the
8-term contraction as NumPy's fused chain. The affine part stays in NumPy on
the whole batch.

`_material_cpp.neighbour_follow` applies the follow rule to points owned
outside the patch. The squared gap is computed the way NumPy's two-lane inner
loop computes `einsum('rkd,rkd->rk')` on this platform:
`fma(g2, g2, g0*g0) + g1*g1`.

Each kernel is qualified against its Python reference at first use. An older
binary, or a kernel that differs from its reference, leaves the Python path in
place. The reference path `material-transport-native` selects Python.

The build compiles under a temporary name and renames the binary into place,
then the receipt, so a loaded binary is never overwritten.

Since the row-independent map of v3 (under "Exact speed items" above), gathers under v3 use the `lattice_map`
kernel and the resident caches described in the
[C++ record](cpp-acceleration.md#resident-gathers-of-the-material-lattice-december-11): a stationary active
cutter then costs 28.5 ms per world tick on this state, and a carving tick 64 to 83 ms, still above the 25 ms tick.

Measured on the late CTRL_1277 state, the same job on the reference paths and by default, milliseconds per world
tick, with all 30 state ids equal: a stationary active cutter 115.6 against 73.8, a stationary apply 33.7 against
25.8, a moving apply 18.9 against 17.5. The stationary tick grows with the cavity because the tube's capsule
holds more polytopes (195,000 to 393,000 mapped rows per tick, of which 25,000 to 48,000 are distinct) and every
gather maps them again; about 37 ms of the 73.8 ms is still mapping. The 25 ms tick is not met with the cutter on.


### Status on the real case (December 11)

The December 10 stall on the registered CTRL_1277 state (committed applies under v3 returning
`partial TISSUE_ASPIRATION_IN_PROGRESS` with no removal) had two causes, both removed: removal eligibility tested
sample centres while contact tested the drawn polytopes, and unlabelled source cells counted as uncut material
that no retained sub-sample owned. In the hidden app at 1440 x 900 and 1050 x 720 the same site now carves ten
applies in a row with no partial and advances 2.5 mm under v3. The transported vessel coupon agrees at p99
0.001 mm (it was 0.069 mm).

The integrated practice configuration still declares `pia-clipped-v1`. The renderer now draws the engine's
own v3 fields (its wall equals the engine's to 7e-6 mm on the exported fixtures), and the stills at fixed
poses show what the engine holds at site B: after the cut, a flat plate of carve wall where the cavity
breaks into unlabelled cells that lie inside the pia (an unlabelled cell is a step of the field, so the
material ends in flat faces at voxel resolution that never meet the pia), and, before any cut, a block of
31 cortex and assumed-dura cells partly outside the drawn registered pia. Both are contactable material
of the engine, not drawing faults, and neither is acceptable as a surface. The switch to v3 waits for a
smooth boundary of material towards unlabelled space and for a rule covering the edge of the registered
pia; see the [viewer guide](../desktop/src/viewer/docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#material-band-under-pia-clipped-v3-the-lamp-shadow-and-wall-normals-december-11).
A lateral move that brings the tube's outer wall onto a corridor wall stops with nothing to carve; under v3
it now reports `TUBE_SIDE_CONTACT` instead of an aspiration in progress.

