# Surgical physics V2 · Generated glioma material assignments

Part of [Surgical physics V2](../surgical-physics-v2.md).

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

An optional `vesselRodGeometry` supplies a source description and a `sites` map of mapped source cell IDs to RAS-mm center and radius. With the `centerline-tubes` wall geometry (see [native vascular geometry](../native-vascular-geometry.md#centerline-tube-model)) the site positions, calibres and wall come from one stored tube model (which sites exist, and their bonds, still come from the local source chains); an edit cuts that model rather than re-extracting the wall. Contact is compliant as below, then a hard shell projection: after each compliant tick a damped least-squares step, smoothed along rod bonds, moves the rods so that every transported wall vertex inside a working shell leaves it (0.01 mm margin). The projected pose must pass the same section-motion and continuous wall-sweep checks. When it cannot, the tool stops as at the compliant limit and the step is `partial` or rejected; the limited tick is charged to the hand whose shell the push could not clear. Contact, compression and the certified fraction use the projected pose, and the projection stays out of the carried velocity (only the accepted share of the compliant solve is inertial). The shell then overlaps the displayed and collision wall by at most `SHELL_TOLERANCE_MM` (0.05 mm). Other wall geometries keep the axis-only limit. A case with retained native scores uses the same owned 0.5-isosurface triangles for display and instrument contact. The engine supplies accepted wall-owner displacements through `view().vesselMechanics`. Removing a vessel cell re-extracts the score wall with that positive excluded. A transection whose local wall forms two closed contours creates capped stumps by clipping the native triangles. An unresolved cut uses displaced source cuboids for the affected connected ownership group and retains the native score wall for other groups. The graph preserves severed source bonds. The coupled contact profile below handles local soft-tissue loads.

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
are indexed under the [private storage ledger](../local-storage-ledger.md).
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
full-shaft clear placement for a soft-only release. [Evidence and receipts](../local-storage-ledger.md)

The ordinary TopCoW-014 v5 case retains the same native wall in two
18-action runs. Aspiration removed three estimated brain cells and released
two assigned supports. The intact arm waited an equal interval at the checked
pose because retained tissue blocked the inactive approach. Both arms then
used identical contact, hold, withdrawal and settling requests. At the same
native wall vertex, motion after the 0.60 s hold was 0.05222 mm with the
supports intact and 0.05570 mm after release. After 1.20 s of recovery, the
modeled residuals were 0.000177 and 0.000275 mm. Cold replay reproduced every
accepted boundary. [Paired experiment and film](../local-storage-ledger.md)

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
cold-replayed exactly. [Evidence and receipts](../local-storage-ledger.md)

New local native-wall preparation requires verified positive brain-tissue
labels on their exact acquired grid. The historical TopCoW-012 and TopCoW-014
records remain available under their stored tissue assumptions. Their archived
brain envelopes need additional tissue evidence for new local preparation.
