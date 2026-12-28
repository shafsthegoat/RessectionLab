# Surgical physics V2 · Fluid law revision 2: hydrostatic fill-and-spill per body

Part of [Surgical physics V2](../surgical-physics-v2.md).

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
on the [local data drive](../local-storage-ledger.md).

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
