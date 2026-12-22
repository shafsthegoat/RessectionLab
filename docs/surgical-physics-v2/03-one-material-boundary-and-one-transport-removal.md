# Surgical physics V2 · One material boundary and one transport (removal field revision 2)

Part of [Surgical physics V2](../surgical-physics-v2.md).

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
[the CUSA contact model](../cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2).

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
existing laws (see [vascular graph](../vascular-graph.md#pressure-and-storage)).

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
