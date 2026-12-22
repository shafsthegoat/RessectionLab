# Simulator qualification before physiological planning

The qualification runner preserves the current engine and recordings while
checking what an episode can support. Its frozen
[contract](../manifests/experiments/simulator-qualification-v1.json) specifies a
post-exposure, finite-CUSA development task, mechanism gaps, validation questions
and numerical tolerances. It grants no held-out payload access, training
admission, physiological calibration or clinical outcome claim.

`scripts/qualify_surgical_simulator.py` inventories native-study metadata without
decoding image arrays. Patient versions remain separate. Series/layer identity,
declared units/affines, registration status, source hashes, review status,
vascular modality and typed labels are inspectable. Missing layer units remain
unknown even when the reference image declares millimetres. Diffusion and
diagnostic tensor scalars do not establish functional pathways. This inventory
does not requalify absent historical catalogs or legacy-only bundles.

An optional baseline replay admits the entire frozen archive by SHA-256 before
loading any primary or auxiliary payload. It reconstructs public actions from
intact source anatomy and compares the full final state. An independent checker
counts original source labels, checks uniqueness/ownership/monotonic removal
after every action, and reports exposure, setup, finite work and cleanup costs.
The historical authored opening remains a cost and an explicit assumption.
It is not a measured or clinically planned exposure.

Run with existing local data and a new ignored output directory:

```sh
.venv/bin/python scripts/qualify_surgical_simulator.py \
  --native-root "$CASE_ROOT" --native-root "$LEGACY_NATIVE_ROOT" \
  --case "$FROZEN_BASELINE_ARCHIVE" --mechanics \
  --output "$NEW_OUTPUT_UNDER_TESTCASES"
```

The local `testcases/README.md` points to exact case paths, commands, report
versions and test logs. Outputs are compact JSON; the runner copies no patient
datasets or workspaces. `coverage.json`, `baseline.json`, `mechanics.json` and
`validation-suite.json` distinguish numerical passes, partial evidence, failed
grid invariance and unvalidated physical mechanisms. A baseline pass applies
only to canonical replay and source accounting. An episode with zero active
deformation substeps has not exercised deformation, even if all diagnostic
residuals are zero.

## Observing the existing lattice

`surgical_deformation_v2.diagnostic_scope()` collects constant-size aggregate
counts outside canonical state: target/force/displacement caps, strain
projection, collision rejection, free-node residual and discrete energy defect.
Its scope includes attempted and rolled-back solves; it is not an injury ledger.
Nested scopes and exceptions restore the prior observer. Unobserved engine
arithmetic and recorded state remain unchanged.

The residual uses the actual system, including hold-spring stiffness. For a
constant target and zero fixed anchors, with `A = K_tissue + K_hold`,
`d = u_new - u_old`, and nodal drag `c`, the independent identity is:

```text
r = A u_new + (c/h) d - f
f·d - Δ(½uᵀAu) - (c/h)||d||² - ½dᵀAd = -r·d
```

The quadratic hold potential is included. This is solver verification, not
measured retractor work or a constitutive energy-damage law. Collision rejection
can have zero displacement/work but nonzero residual, so residuals and
projection counts must be read together. Changing prescribed anchor positions
would require separate constraint-work accounting.

`scripts/qualify_surgical_mechanics.py` checks a one-node response against both
an independently derived backward-Euler recurrence and its continuous solution.
A fixed-physical-cube energy check uses independent bond/foundation counts at
three spacings. It deliberately exposes the unchanged profile's grid dependence;
it does not tune coefficients to hide it. The cube excludes the bulk penalty to
isolate these terms. It is not a complete mesh-convergence assessment of patient
mechanics; its finest static kernel audit exceeds the runtime patch-node cap
and is not offered as a runnable patient patch. Tests separately force all five
cap/projection/rejection mechanisms.

## What the human measurements support

[Budday et al.](https://doi.org/10.1016/j.jmbbm.2017.07.014) measured postmortem
human tissue under controlled shear, axial loading and relaxation. Their finite
viscoelastic identification supports testing loading history and force relaxation.
It does not identify this app's absolute nodal drag or a surgical CUSA rate.
[Hinrichsen et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC10511383/) provide
region-dependent, bonded-specimen axial/torsional measurements; processed
hyperelastic curves do not identify relaxation time constants. Neither provides
glioma cutting/separation or living-patient retractor-injury calibration.

The existing [specimen calibration result](../artifacts/hbe-v5-axial-calibration-result-v1/RESULT.md)
retains large axial residuals. Its separate FEBio numerical controls do not
validate the app lattice. The preserved
[torsion format failure](../artifacts/hbe-v5-torsion-format-failure-v1/REPORT.txt)
is not a held-out torque-validation pass.

A separate [donor-held-out continuum comparison](continuum-donor-transfer.md)
now uses a prospectively selected motor-cortex specimen and a development-only
effective stiffness fit. The calibrated continuum beats both default-lattice
variants, but loses to a zero-force baseline in tension. Numerical admission,
independent scoring checks and this mixed measured result remain distinct;
physical-response acceptance is still open.

[ReMIND](https://www.cancerimagingarchive.net/collection/remind/) and
[RESECT](https://doi.org/10.1002/mp.12268) can support appropriately framed paired
anatomical observation tests. Missing maneuver records prevent interpreting
anatomical agreement as causal validation of an instrument. Existing
TRAIN/SELECT/MEASUREMENT_EVAL and Case4 boundary/calibration/validation
reservations remain intact. Prospective evaluation candidates in the contract
are metadata-only; actual acquisition/admission, measurement coverage and metric
freezes remain open.

An [opt-in voxel continuum](voxel-continuum.md) now provides a source-owned
discretization, material/history scenarios, numerical controls and a limited
exposed-specimen comparison. Independent measured-response and patient-anatomy
gates remain open. An [opt-in vascular graph](vascular-graph.md) now separates
compression, occlusion, transection, sealing and declared supply/drainage
signals, with independent numerical checks and matched generated maneuvers.
Acquired vascular connectivity and measured flow response remain unvalidated.
Separate motor/language evidence, device calibration, responsive viewer and
bounded RL comparison remain subsequent open stages. Large-scale RL stays on hold.

The [opt-in bipolar heat model](bipolar-thermal.md) now budgets delivered heat,
passive conduction, declared bath exchange and heat exported with removal.
Continuous/pulsed generated controls replay with distinct temperature histories.
Temperature-to-coagulation, device response and injury remain unvalidated;
independent numerical checks do not promote those gates.

The [source-bound consequence comparison](consequence-comparison.md) now keeps
full access costs and separately modeled consequences in a vector. Matched
parameter-world Pareto checks select a conditional research program; requiring
unavailable vascular, motor, language and shift evidence selects checked STOP
with residual. This adds no measured physical acceptance or training admission.

The [non-affine domain audit](continuum-domain-sensitivity.md) exposes substantial
retractor-force/stress changes between 4 and 8 mm artificial patches. Both 12 mm
worlds refuse the unchanged source-cell budget, so the prespecified radius
stability result is not estimable. Silent continuum patch truncation is now a
rejected action, and the legacy scalar reward refuses this unqualified model.

The [offline contact-compliance reference](continuum-contact-reference.md) now
reproduces detailed fixed-topology histories and computes larger source domains
within explicit resources. Independent primitive checks pass; both frozen
16-to-20 mm stress-stability gates fail. Live model caps, measured physical
acceptance and physiological RL admission are unchanged.

The [distributed-history computation](continuum-history-solve.md) adds an
explicitly versioned opt-in solver for source-owned memory through cuts,
removal, contact changes and release. New tagged methods also rebuild support
constraints when an outside-active neighbor is removed; historical untagged
recordings preserve their prior behavior. Generated independent algebra,
source-history and alias controls pass. Both first source runs hit their wall
caps; the second completed all twelve paired comparisons before timing out in
observer replay. An isolated profile identified repeated occupancy-key encoding
as a runtime bottleneck; an exact private snapshot reduces that cost while
preserving canonical public state and the frozen programs, tolerances and caps.
The subsequent unchanged revision-2 protocol completes in 874.76 seconds:
all twelve paired runs, three exact observer replays, six exact legacy snapshots,
22 independently checked systems and fourteen conserved removal events pass.
Numerical completion remains separate from the failed boundary gates and
physical/physiological acceptance. Geometry-only
[exterior preparation](continuum-exterior-coupling.md) now makes the source-owned
core/exterior partition and four larger-domain node joins explicit before any
new boundary coupling solve.

The separately frozen [offline exterior-history witness](continuum-exterior-coupling.md)
now reproduces all 336 complete-20 mm history states through the induced core,
with independent full-domain/interface force and physical spring-energy checks.
It completes in 140.40 seconds including verification, within unchanged offline
ceilings. The inner artificial clamp is replaced relative to that declared
reference; outer-boundary adequacy still fails. The subsequent
[complete captured-input qualification](continuum-topology-history.md)
passes 4,218 full-field steps and exact fresh replay in 449.72 seconds including
independent verification. All 26 sampled Q1 worlds and all scalar/clock/event
records pass. This preserves eight removals, release, relaxation and whole
source costs on the declared larger mesh; actual larger-domain public actions
and collisions are not re-admitted. Every exterior DOF remains counted, the
live caps are unchanged, and physical/physiological RL gates remain open.

## Sandbox reference cases A to E (frozen December 14, 2026)

For the later readings of A2b, A4a, A4b and E4b and the separate burr and seal comparisons,
see the [December 15 evidence amendment](#q5-evidence-amendment-december-15).

The [frozen manifest](../manifests/physics-reference-cases-v1.json)
(`resectionlab.physics-reference-cases.v1`) fixes the fixtures, units, parameters,
loading and tolerances of the independent reference cases for the Sandbox physics
before any physics is tuned. It holds data only. Each case carries its split
(`calibration`, `held-out` or none), an empty `resolutionStudy` for the simulator to
fill (baseline, dt/2, h/2), the exact table or page and, for every verified number, a
quoted sentence. Gates are the owner's: response NRMSE and peak/work error ≤ 20 %,
resolution change ≤ 5 %, analytic error ≤ 1 %, fluid residual ≤ 0.1 %. Missing evidence
is NOT MEASURED, never zero. Mean ± SD is not a population range: most references scatter
more than the 20 % gate, so errors are reported beside the experimental dispersion.

| Case | Fixture and reference | Evidence | Split |
| --- | --- | --- | --- |
| A1a–c brain | 5 mm cubes, 2 mm/min, bonded; compression, tension, shear of [Budday 2017](https://doi.org/10.1016/j.actbio.2016.10.036) (Table 7 Ogden fit per region, e.g. corona radiata μ 0.66 kPa, α −24.3); curves regenerated from the fit | verified (full text) | A1a calibration; A1b, A1c held out |
| A1d brain needle | blunt 1 mm needle at 0.2, 2, 10 mm/s; reference NOT MEASURED (rat friction stress only) | fixture | none |
| A2a dura tension | [Zwirner 2019](https://doi.org/10.1038/s41598-019-52836-9): E 70 ± 44 MPa, strength 7 ± 4 MPa, strain 11 ± 3 %, 20 mm/min | verified | calibration |
| A2b dura puncture | porcine spinal dura, spinal needles at 200 mm/min, maxima 0.23–1.0 N by needle ([Utsumi 2021](https://doi.org/10.1371/journal.pone.0247346)) | verified, weak (species) | held out |
| A3 scalp tension | native scalp, control group of [Zwirner 2020](https://doi.org/10.1038/s41598-020-75875-z): E 22.5 ± 5.1 MPa, UTS 3.2 ± 1.0 MPa, strain 18.3 ± 3.4 % | verified | calibration |
| A4a skull bending | [Motherway 2009](https://doi.org/10.1016/j.jbiomech.2009.05.030), 0.5/1/2.5 m/s, 63 specimens; values NOT READ | design only | calibration (planned) |
| A4b skull bending | [Zwirner 2021](https://doi.org/10.1038/s41598-021-90322-3), 2.5–3.5 m/s; Fmax medians 716 N and 1264 N | verified | held out |
| A5 layered stack | 1.71 mm skin, 5.0 mm subcutis/galea, 5.31 mm parietal bone, 0.68 mm dura, brain; 2 mm probe at 1 mm/s; reference NOT MEASURED | thicknesses verified, response not | none |
| B1 bridge | two 4 mm² bridges, E 22.5 MPa, 2 % strain: 3.6 N, one cut 1.8 N, both cut ≤ 0.036 N | analytic | none |
| B2 scalpel on bone | 2 mm cortical coupon, one 20 mm stroke at 1 mm/s at 0.1–5 N: no through-cut; soft control cuts at 5 N | grounding values verified, outcome defined | none |
| C1–C4 | free fall (49.03325 mm, 0.980665 m/s at 0.1 s), hinged-plate torque, 1-D collision (e 0, 0.5, 1), tunnelling at 0.1/1/5 m/s | analytic | none |
| D1 parietal drilling | [Hollensteiner 2017/2018](https://doi.org/10.1016/j.jmbbm.2017.04.021): 2 mm head, 1 mm/s, 40,000 rpm, mean maximum axial insertion force 1.8 ± 0.5 N (target 1.44–2.16 N) | verified | held out |
| D2 cortical drilling | bovine bone thrust and temperature ([Ein-Afshar 2020](https://doi.org/10.22038/abjs.2020.45014.2233)), Figures 3–4; bits 2.5 mm (point 70°, helix 25°) and 3.2 mm (80°, 35°) | approximate graph readings, P4a, Q3 | calibration (thrust) |
| D3 cortical drilling (fresh, B1, frozen December 20 before its run; not in the v1 manifest) | bovine tibial cortex, new 3.2 mm twist drill, point 118°, helix 30°, 2 flutes, 100–500 rpm at imposed 30 and 60 mm/min, no irrigation; first-use thrust, Table 2 ([Tsiagadigui 2022](https://doi.org/10.1016/j.heliyon.2022.e08927), PMC8861400, full text). Chisel area not reported: assumed 0.025 mm² (D2's 3.2 mm bit). Tolerance: each of 8 readings within 20 %, peak thrust change ≤ 5 % under dt/2 and h/2 (`RESECTIONLAB_B1_D3=1`, `test_d3_frozen_reference`) | verified, tabulated | fresh, evaluated once: **FAIL** (+62 to +148 %) |
| D3T drilling temperature (fresh, B1, frozen December 20 before its run) | the same source and conditions as D3: maximum rise of a T thermocouple 0.5 mm from the hole wall, 2 mm deep, no irrigation, first use (Table 2, TMM − TMI). Model probe: the cell nearest (2.1, 0, −2) mm, maximum published temperature over a 6 mm plunge. Tolerance: each of 8 readings within 20 %, change ≤ 5 % under dt/2 and h/2 (`RESECTIONLAB_B1_D3T=1`, `test_d3t_frozen_reference`) | verified, tabulated | fresh, evaluated once: **FAIL** (1 of 8; h/2 7.8 %) |
| E1 fluid balance | 10 mL in, 3 aspirated, 2 spilled leaves 5 mL; residual ≤ 0.015 mL of 15 mL handled | analytic | none |
| E2, E3 flow | Hagen–Poiseuille plus entrance kinetic term for a vessel stump (bleeding) and a suction bore (Frazier) | analytic; measured response NOT MEASURED | none |
| E4a, E4b sealing | burst pressure by calibre: [Kirschbaum 2016](https://doi.org/10.1016/j.jss.2015.09.031) (1–6 mm, 290.5 ± 77.1 mbar at 35 N) and [Harold 2003](https://doi.org/10.1007/s00464-002-8833-7) (128, 601, 442 mmHg at 2–3, 4–5, 6–7 mm) | verified (abstracts) | E4a calibration; E4b held out |

**A, scalp, skull, dura, brain.** The constituent tensile, compression and shear
responses are established for ex vivo tissue at quasi-static rates (the brain at room
temperature, 2 mm/min, aged donors). The brain reference curve is the paper's Ogden
fit, not raw data, and the paper fitted all three modes to the same specimens, so
held-out here means a loading mode or region not used to tune the solver; independent
brain evidence stays the sealed HBE specimen in
[the measurements record](tissue-mechanics-measurements.md). No human brain, cranial
dura or scalp needle or blade force-depth data were verified, no skull bending number
was read (Motherway), and the stack response is NOT MEASURED, so contact, puncture and
breakthrough are checked as ordered, layer-attributable events and never as a force
multiplier.

**B, cutting.** The bridge case is analytic with a fixture constant. The scalpel
coupon is a defined fixture: bone work of fracture (3.4 kJ/m², male femur, Zioupos
1998) is below porcine dermis toughness (17 kJ/m², Comley and Fleck 2010), so fracture
energy alone does not separate them. The expectation rests on the strength ratio
(about 170 MPa to 3.2 MPa), contact stress and the owner's requirement, and not on a
measured scalpel record.

The native cutting family (`physics/cutting.hpp`, units P2b and P2b2) cuts with a sharp edge by one energy balance on
the swept cut area, so pushing, slicing and closing scissors follow from the same law. The cutting edge is the in-plane outline
of each sharp capsule of the tool's profile (the blade plane is the part's local X/Z plane). Moving it by a planar displacement d
sweeps the area dA of the outline that lies in retained material, and creating that area costs W = Σ (Gc + H t) dA. Gc is the
label's cutting toughness (N/mm = kJ/m²). H t is the plastic work of forcing the declared wedge through a material with
indentation hardness H. The wedge thickness t is set by edge radius and included angle at the depth of material on the blade's
flanks in P2b2. P4a reports this bevel separately and prices the full cover diameter t, the width of the cleared track.
Each cleared sub-sample spends its own label's paid volume t dA within the paid pose. An unused balance follows only a
nearby continuous front. The hand drives through its capped coupling spring. The tool takes the
displacement that minimises ½|D − d|²_K + W(d), D being the command offset, so f · d = W exactly. A push therefore needs
Gc × the outline's width. A draw cuts to the depth where the force along it equals Gc × depth, and an inclined edge sinks only
while the normal force pays for it. An edge resting in an existing kerf costs nothing. Motion out of the blade plane is left to
the contact family. On static material the tool goes where the law cut to. On soft-active tissue the contact admittance moves
it. The law runs inside the contact stage after the hands move, so it has no tick of latency. Closing jaws take each aperture
step while its cost is at most the grip × the edges' travel.

Parameters (`physics_world.CUTTING_PARAMETERS`, owner decision of December 14 on the amendment below: Gc matched to the mode of
the measurement):

- Scalp Gc is 2.79 N/mm (blade cutting, Doran 2004, abstract only, species unverified). The 17 N/mm trouser-tear value stays in
  `CUTTING_MODE_ALTERNATIVES`.
- Bone Gc is 3.4 N/mm (work of fracture, femoral proxy) and H is 413 MPa (cranial nanoindentation, Wang 2022, 77 y mean; adult
  means 398–450 MPa). This replaces the 170 MPa strength proxy.
- Brain Gc is 0.001 N/mm (1 J/m², upper end of Terzano 2021's wire-cutting estimate).
- Dura and vessel wall Gc stay 17 N/mm, assumed-research: no cutting-mode value exists.
- H is 0 for every soft class by declaration: the opening of a cut in soft tissue is elastic, so the wedge does no plastic work.
- The scalpel's wedge is 10 µm (assumed-research) and 25° (measured No. 16 blade). B2 keeps its fixture wedge of 10 µm and 15°.

Results:

- Energy bookkeeping: the hand's work equals Σ (Gc + H t) dA within 0.5 % for a push, draws at 30° and 45°, a combined move
  and a push into a hard material.
- Draw depth: a steady draw gives force = Gc × depth within 1–2.4 %.
- Kerf: a second pass needs Gc × (h₂ − h₁) within 4.4 %.
- Force ripple fell from 0.5 N per sub-sample layer (P2b) to 0.006–0.014 N peak to peak on draws.

B2 was run with the scalpel drawn along its plane (a) and with the literal wedge across the width (b), at 0.1 to 5 N:

| B2 case | (a) at 30° | (a) at 45° | (b) literal wedge |
| --- | --- | --- | --- |
| Bone | no through-cut at any force: PASS | no through-cut at any force: PASS | no through-cut at any force: PASS |
| Scalp control, Gc 2.79 | through at 5 N: PASS | through at 5 N: PASS | not through: FAIL, about 15 N needed (a push over a 5.5 mm outline) |
| Scalp control, Gc 17 | kerf under 0.25 mm (about 0.09 mm from the swept area): FAIL; at least about 40 N needed if depth scales with force | same as at 30°: FAIL | not through: FAIL, about 94 N needed |
| Brain control | through | through | through at 5 N |

In (b) the stroke runs across the blade's plane, so the wedge plows rather than cuts. Only the push cuts, and a stuck wedge
holds the hand at its cap.

In the historical soft-block B1 fixture, the retained bridge carried 1.842 N (+2.3 %) and the severed one 0.0 %
(PASS). The pre-cut force was +2.36 % above analytic (FAIL against the 1 % gate). Restricting lateral contraction across both grip faces gave
+4.5 %. An isolated bridge is exact. The excess came from the soft end blocks restraining contraction.
[Q2](#q2-solver-and-contact-measurements) applies the displacement at the rigid grips.

In the historical P2b2 run on PTNT_9458's intact start, the scalpel was drawn 10 mm per pass, pressed with 4 N, under its own 10 N cap:

- At Gc 2.79 it reaches the bone in 4 passes in all three orientations, at depths of 1.1–2.2, 2.6–3.5, 4.3–4.5 and 5.5–5.8 mm.
  The hand force is 5.3–7.0 N and the bone is never cut.
- At Gc 17 it cannot enter the scalp (entry needs about 17 × the 0.6 mm tip outline, about 10 N, against 4 N pressed). Only a
  wound edge already open at 120° goes 1.5 mm.
- A cortical incision on the prepared start separates 394 sub-samples by the edge law and 106 by puncture or tear.

Limits:

- Samples already inside a placed blade can consume subsequent paid volume of their own label.
- The literal wedge's plowing relies on frictionless contact.
- No resolution study has been run.

**P4a clearance check, December 14.** A deformable 2 mm layer tied to the fixed B2 coupon left
every bone sample intact at 0.1, 0.5, 1, 2 and 5 N. The default 30° and 45° soft controls still cut
through at 5 N. On the intact start the default blade now removes zero bone at all three angles,
including the previous 24-sample failure on the fifth pass at 60°. The pass-depth test **fails**
at all three angles. The lowest tip position per pass, reported as depth below the original site
surface in mm, includes elastic motion and negative values when the point stays above that height.

| Direction | Depths by pass at 2.79 N/mm | Pass reaching the bone-height criterion |
| --- | --- | ---: |
| 0° | 5.23, 3.12, 5.10, 4.23, 3.22, 0.50, 5.68 | 7 |
| 60° | 4.10, 4.53, 5.06, −1.29, 0.97, 5.76 | 6 |
| 120° | 1.93, −0.12, 0.79, −0.16, 3.64, 3.09, 2.74, 6.41 | 8 |

For the 17 N/mm sensitivity, 0° failed monotonic depth and 60° reached the height criterion
on pass two. Neither cleared bone. The 120° run was interrupted on pass two after minutes
without a result. A timed retry showed one detachment at tick 583 and 36.71 s in the rigid
stage of that 36.73 s tick. Tick 584 spent 47.86 s in the same stage. A follow-up should profile
the detached body's contact pairs. Only scalp and subcutaneous samples had been removed through tick 585.
The full outcome is NOT MEASURED. The prepared cortical incision removed 374 samples by the
edge and 149 by puncture or tear.

Median reported hand force during these draws was zero despite the 4 N command. Constraining
all motion on a deforming surface to the paid front prevented elastic indentation (−0.10 mm).
Doing so just on ticks with positive cut area prevented both B1 cuts (81.7% residual transmission).
Both trials were discarded. The next investigation should couple elastic indentation to the
moving edge's work and measure tip depth relative to the deformed surface as well as the original one.

**Cutting-mode evidence (December 14 amendment).** The skin value above is a trouser tear (Mode III, tearing), not a blade or
scissors cut. A literature pass added mode-matched evidence to B2, A3, A2b and A1d (`cuttingModeEvidenceDec14`; manifest
`amendments`). Nothing frozen changed: no expectation, tolerance, split or value, and the trouser-tear value stays, now labelled
with its mode. Units: 1 kJ/m² = 1 N/mm.

| Quantity | Value | Mode | Species and method | Evidence |
| --- | --- | --- | --- | --- |
| Skin cutting toughness | 2.79 ± 0.55 kJ/m², 8 samples | blade cutting under tension (strain-energy model) | Doran 2004; species, site, rate and blade not stated in the abstract (chicken skin per a secondary description) | verified (abstract only); species unverified |
| Skin tear toughness | 20.60 ± 2.15 (Mode III) and 30.38 ± 4.90 (Mode I) kJ/m² | tearing (trouser; crack opening) | Pissarenko 2020; juvenile porcine, 0.3 mm/s | verified (full text) |
| Dermis tear toughness | 17 kJ/m² (existing value) | tearing (trouser) | Comley 2010, porcine | verified (abstract) |
| Brain intrinsic toughness | 0.1 to 1 J/m² (model value 0.1) | wire cutting, extrapolated to quasi-static | Terzano 2021, porcine, wires 0.05–0.5 mm at 5 mm/s, 19 °C | verified (preprint; authors' estimate) |
| Dura microscissors force | 0.27 N maximum | scissors cutting (force, not toughness) | Takeuchi 2020, porcine, within 24 h | verified (full text) |
| Cranial bone indentation hardness | HIT 450.4 ± 74.1 MPa (51 y), 413.3 ± 96.6 MPa (77 y); 398.1 ± 93.5 MPa left frontal, all ages | nanoindentation, 20 mN | Wang 2022, 5 skulls, epoxy-embedded | verified (full text) |
| Blade edge and wedge | No. 16: radius about 1 µm, wedge 25°; No. 11: radius 12 µm | micrograph; thesis abstract | McCarthy 2010; Smith 2013 | verified (No. 16), thesis-grade (No. 11) |

Recommended cutting-mode toughness per class, with the weakness stated: scalp or skin 2.79 kJ/m² (mean ± 0.55; the only
blade-cutting number found, one abstract, species unverified, thin membrane), against 17–30 kJ/m² by tearing, which prices a
blade cut 6 to 11 times too high; brain 0.1–1 J/m² (porcine wire cutting, an extrapolation), 10 to 100 times below the
simulator's 10 J/m² stand-in; dura and vessel NOT MEASURED, so any number there stays assumed-research. Bone fracture energy
is not separated from skin by cutting values (2.79 against 3.4 kJ/m² work of fracture); the separation rests on the wedge
resistance, where adult cranial indentation hardness is about 2.4–2.7 times the 170 MPa strength now used. The simulator's
defaults are unchanged; the alternatives sit beside them in `physics_world.CUTTING_MODE_ALTERNATIVES`. No measured scalpel
force-versus-depth record was verified, so there is no B3 case; the nearest candidate (human autopsy skin, edges loaded 0 to
89 N, [Sorrells 1973](https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nbsir73-262.pdf)) was not extracted. NOT MEASURED: scalp, galea
and cranial dura toughness, blade cutting of brain, No. 10 and No. 15 blade geometry (the fixture's 10 µm and 15° stay
labelled as not from the literature; the measured No. 16 wedge is 25°), and any scalpel-on-bone observation. Pereira 1997 (scissors
cutting test) could not be opened.

**C, gravity and impact.** All values are closed-form and exact. Under semi-implicit
Euler the free-fall position error is dt/t, so dt = 1 ms sits at the 1 % gate at 0.1 s.
At 5 m/s and dt = 1 ms the projectile moves five wall thicknesses per step.

**D, bone. P4a, December 14.** The [manifest amendment](../manifests/physics-reference-cases-v1.json)
records the source excerpts, fit, frozen parameter digest, all 400 baseline force and torque samples
and the refinement matrix. The original split and criteria are unchanged. The
[tests](../tests/test_physics_bone.py) reproduce the non-human calibration. D1 is opt-in
(`RESECTIONLAB_P4A_D1=1`, `test_d1_frozen_reference`). The frozen evaluation was run once,
before adding heat transport and island failure. Neither feeds back on the coupon's rotary parameters.

The [rotary law](../src/resectionlab/physics/rotary.cpp) integrates the active working capsule's
forward projected area A. The burr feeds in any direction. The side flute projects feed perpendicular
to its axis and leaves the post and foot to ordinary contact. For spindle frequency n in rev/s,
z teeth and feed v, chip load h = v/(nz). An element at radius r contributes effective edge
length dL = dA/(2πr). With h₀ = 0.05 mm, thrust F = Σ z Kf h₀ (h/h₀)^p dL, capped at
C = 1000 Σ u dA. The effective tangential coefficient is (C − F)/A in MPa, so spindle torque
is (C − F)v/(2πn) N mm. Bisection limits feed by available spring force, spindle power and
stall torque. The geometric feed search spans at most 15 mm/s. Removal follows the translated
envelope in steps ≤ half a sub-sample. The grid charges whole chips at u per volume, with partial
work carried when the motor cannot finish a slice. Torque is the continuous estimate, so instantaneous
power can differ from the discrete ledger. No wear, explicit flute phases, helix, bending of the
shaft or swept rotation at fixed position is represented.

| Input | Value | Basis and limits |
| --- | --- | --- |
| Cortical Kf, p (revision 1) | 1282.46 MPa, 0.569765 | Equal-weight least squares on 12 approximate peak forces read from [D2 Fig. 3](https://pmc.ncbi.nlm.nih.gov/articles/PMC7547161/) at 900 rpm. RMS 71.03 N. The model reverses the observed diameter trend. Superseded by revision 2 (below); kept as `physics_world.ROTARY_REVISION_1`. |
| Cortical u | 0.45421 J/mm³ | Mean of (2π torque / feed per revolution + thrust)/(1000 πR²) for two [bovine twist-bit speed groups](https://doi.org/10.1155/2020/8817422). Peak forces and torques may occur at different times. Steady work is unknown. |
| Bending | 98 MPa | [A4b](https://doi.org/10.1038/s41598-021-90322-3) median at 2.5 m/s, IQR 115 MPa. Used as a strength proxy only. No bending curve fit or independent A4b qualification. |
| Diploë and soft tissue | Explicit cancellous labels take 0.2 × cortical Kf, u and strength, same p. Soft labels take 10 MPa, 0.005 J/mm³ and p = 1. | Assumed. No inferred cancellous layer on a single-label skull. |
| Both drives | 60,000 rpm, 60 W, 30 N mm stall, two equivalent straight teeth | Assumed. D1 substitutes the stated speed and diameter. |

All transfers to operative tools and tissues are **assumed-research**. The bovine data sets differ
sharply in peak loads. The 40,000 rpm regime extrapolates far beyond both experiments.

**Q3, rotary revision 2 (December 14).** Revision 1 missed its own calibration (−55 to +117 % by reading) because
one power law of chip load, proportional to diameter, cannot carry D2's two bits. The 2.5 mm bit holds about 150 N at
zero feed and rises 70 % to 3 mm/s, while the 3.2 mm bit holds almost none and rises 335 %. D2's methods give the bits'
points: 70° (2.5 mm) and 80° (3.2 mm), helix 25° and 35°, two flutes, used up to 20 times. Revision 2 is still one law,
and drills and burrs differ only by geometry numbers. Each edge element's normal force, Kf × chip area, loads the hand
only through its component along the feed. On a conical point (`pointAngleDeg`) that component is sin κ, so a twist
drill's lips give Kf f_rev R sin κ. On a ball end it is cos θ, so a full plunge gives Kf f_rev R π/4. A drill point
adds the indentation thrust H × `pointAreaMm2` of its chisel edge: a feed- and speed-independent pressure on the web's
projected area, with H the label's `indentationHardnessMPa`. A burr has no chisel edge, so its area is 0. The
instrument's `rotaryRevision` selects the law, and revision 1 replays recorded scenes unchanged. The work bookkeeping
(hand F ds plus spindle (C − F) ds = 1000 u A ds), stall, power, feed limits and heat are unchanged.

The law was chosen on D2 alone. Fitted separately, the bits' slopes against f_rev R sin κ give Kf 1088 and 1202 MPa,
so one material coefficient scales with R sin κ. A free chip exponent gives 0.88 or 1.27 depending on the weighting:
D2 resolves no size effect between 17 and 100 µm per tooth, so p = 1. The fit uses least squares of the relative
errors, because the gate is relative.

| Revision 2 input | Value | Basis and limits |
| --- | --- | --- |
| Cortical Kf, p | 1169.1 MPa (SE 93), 1 | D2 only, both bits; the reversed reading of the point angles gives 1254 MPa |
| D2 bits' point thrust | 149.9 N (2.5 mm), 10.4 N (3.2 mm); 0.363 and 0.025 mm² at H | per-bit tool properties (web geometry not reported) |
| Indentation hardness H | 413.3 MPa (diploë one fifth) | [Wang 2022](https://doi.org/10.1038/s41598-022-11216-6) human cranial HIT, verified; only H × A is identified by D2 |
| Operative burrs | `pointAngleDeg` 0 (ball), `pointAreaMm2` 0 | geometry: no chisel edge |

Through the world (each D2 bit as an instrument on a cortical block, maximum thrust within 0.8 % of the closed
form) the errors by reading are −6.4, +2.8, +1.6, −1.3, +5.1 and −0.7 % for 2.5 mm, and −8.3, **+20.6**, −5.4, −18.7,
−2.7 and +2.4 % for 3.2 mm. Eleven of twelve readings are within 20 %. The 3.2 mm bit at 1 mm/s cannot be met: that
series rises 55, 75, 138, 210 N, a 2.8-fold rise over a 2-fold feed after 1 mm/s, which no law at most linear in feed
follows. The paper also finds 0.5 and 1 mm/s not significantly different. The independent small-chip evidence:
[Zawadzki 2022](https://doi.org/10.3390/ma15186414) (bovine orthogonal cutting, full text) finds the specific cutting
force rising non-linearly below about 25 µm depth of cut, set by the edge radius. Liao, as quoted there (secondary),
stays at 100–750 MPa down to 5 µm with a 1 µm edge. Plaskos 2003 and the Shaw–Oxford chisel term were seen only in
search summaries (unverified-secondary). The frozen D1 fixture is a 2 mm ball with two flutes at 40,000 rpm, so the
feed per tooth is 0.75 µm (0.25 µm with six flutes; at p = 1 the thrust does not depend on the count). That is two
decades below D2 and inside the regime where bone shows a size effect revision 2 does not represent. Hollensteiner's
Discussion attributes D1's maximum to "the drilling tip in combination with frictional forces of the flutes and
helices of the drill bit". The tool may therefore be a twist drill. If it has a chisel edge, revision 2 adds H × A,
10–150 N with D2's areas. The frozen spherical fixture was kept, and this was recorded before the second run.
Manifest amendments `q3BoneDec14` (freeze, commit `95c519ea`) and `q3D1SecondEvaluation`.

**D1, second evaluation (revision 2): FAIL.** Peak **1.376 N** at 1.05 mm, −23.6 % against 1.8 ± 0.5 N (required
1.44–2.16 N). The value lies inside the specimens' SD and their 0.74–4.34 N range, but outside the owner's window. The
closed form for full engagement is 1.377 N. At nominal thicknesses of 4.07 and 6.55 mm the peaks are 1.372 and
1.376 N, so the case's whole uncertainty band misses the window. Peak torque is 0.340 N mm and work 3.80 J. Breakouts
come at 1.10, 4.35 and 5.10 mm (thrust 1.368 → 1.154, 0.274 → 0.231, 1.334 → 1.120 N), and thrust reaches zero by
6.23 mm. Refinement passes: peak change 0.60 % (dt/2), 0.10 % (h/2) and 0.76 % (both), and the breakout count is 3 at
every resolution (revision 1 went from 3 to 9). D1 has now been evaluated twice. It stays held out, and nothing was
refitted after either run. Binary `2ac20e7a`, built from the committed sources.

**D1, first evaluation (revision 1): FAIL.** The [parietal reference](https://pmc.ncbi.nlm.nih.gov/articles/PMC6105196/) is the
mean maximum insertion force from two autoclaved, frozen-stored bones thawed in saline. The fixed
20 × 80 mm coupon uses outer, cancellous and inner layers of 1.26, 3.28 and 0.76 mm rounded to cells
(sum 5.30 mm, independently reported total 5.31 mm). A stiff driver advances a 2 mm spherical proxy
at 1 mm/s to 10 mm. Flute shape is unknown. Storage, heat treatment and room temperature have no
material correction. The peak is **11.504 N**, +539.1% against 1.8 ± 0.5 N (required 1.44–2.16 N).
At nominal thicknesses 4.07 and 6.55 mm the peaks are 10.603 and 11.703 N. No refit followed.

| Grid pitch / Hz | Peak N | Peak N mm | Work J |
| --- | ---: | ---: | ---: |
| 0.25 / 40 | 11.504 | 0.32731 | 3.75983 |
| 0.25 / 80 | 11.478 | 0.32547 | 3.75983 |
| 0.125 / 40 | 11.559 | 0.32935 | 3.58908 |
| 0.125 / 80 | 11.440 | 0.32713 | 3.61665 |

Refinement passes 5% on those three metrics (≤0.56%, 0.63%, 4.55%). Four samples per axis
are fixed, so halving pitch also halves sample spacing from 0.0625 to 0.03125 mm. Breakout
count changes from three to nine and is unresolved. At 40 Hz the outer table's first breakout at
0.850 mm precedes a drop from 11.504 to 10.106 N on the next tick. The diploë at 4.100 mm gives
2.326 to 2.038 N and the inner table at 4.850 mm gives 9.284 to 8.889 N. The flanks remain engaged
after local failure. Thrust reaches zero by 6.25 mm. Human torque, trace, breakthrough, kerf,
work and heat references are NOT MEASURED. This comparison cannot establish fresh-patient accuracy. The numbers in this
paragraph and its table are revision 1's.

**Heat.** The cutting family archives [sparse cell energies and doses](../src/resectionlab/physics/thermal.cpp)
with the chips that produced them. Half the work enters the retained cell and its retained face
neighbours equally, following a [published partition model](https://pmc.ncbi.nlm.nih.gov/articles/PMC6059311/).
The balance leaves with chips. The uniform effective medium uses
[bovine cortical inputs, Table 1](https://www.andrew.cmu.edu/user/yr25/RabinPublications/Rabin_Pub273.pdf),
0.002268 J/(mm³ K) and 0.238 mm²/s, including full capacity on partial cells. Six-face explicit
exchange keeps the central weight ≥0.1 by subdivision and insulates void faces. Exponential cooling
to 37 °C uses 0.02/s plus 2/s times irrigation within 5 mm of each inserted tip. Discarded tails
below 10⁻⁵ K count as outflow. Detached and emptied cells carry their heat out. Transfer, sinks
and footprint are assumptions. There is no boiling or latent heat model.

At 5 s the infinite-medium point-source error was 0.382% of the analytic peak rise. A synthetic
4.516 J cut gave 69.32 °C dry and 52.68 °C irrigated, with 22.03 and 11.53 K s above ambient.
Stored heat, outflow, cooling and chip energy closed within 1% on both. The keyed F64 field
`temperatureV1` holds °C, integrated K s above 37 °C and seconds at or above 47 °C. The latter is
descriptive. A [rabbit implant study](https://pubmed.ncbi.nlm.nih.gov/6593442/) found reduced bone
formation after a minute at 47 °C. A human injury threshold is unknown. Kerfs use `removed` and
`materialBoundaryV1`, with `injuryV1` bits 16 for rotary laceration and 32 for breakage.

**Fracture.** A simply supported strip of span and width equal to the diameter fails at
2σt²/3 under central load. At the sampled apex the predicted 1.073 N threshold was bracketed
by 1.010 and 1.116 N. The [bridge search](../src/resectionlab/physics/bridge.cpp) considers
opposed emptied cells across at most four retained cells, sections up to 64 cells in source
planes and islands up to 4096 cells. It evaluates retained sub-plane areas and second moments
against weight, local tool force or grip reaction, with uncoupled bending, axial stress and
shear strength σ/√3. The 1 × 3 mm ligament at a 4.375 mm arm held 31.92 N and broke at 35.28 N
(prediction 33.6 N). Failed sections clear through the grid and attachment decides detachment.
This conservative cell search can miss oblique or partial bridges. Crack propagation, blows,
fracture energy and fragment size distributions are outside this model.

**PTNT_9458 intact start.** The full source grid was exposed by a box restricted to soft tissue
above the chosen site. A local dura region with 7 × 7 × 5 mm half-widths remained active, with
automatic following off. Hand goals drove a 4 mm burr and the 1.5 mm side cutter (14 mm flute)
on a radius 3.5 mm circle about source coordinates (68, 100, 99.8), off the registered site.
The guard trailed along the chord. The 270° arc kept a bridge. The longer arc released the
island at about 308° on the return toward the hole. The 0.192 g body (6415 samples) settled
over the dura at unchanged position over five ticks, then the holder grasped 232 samples and
lifted it 12 mm. The support share of dura versus bony rim is unknown. The ledger includes
**482 samples of assumed dura removed** alongside 11,486 cortical samples. This is a destructive
interaction test.

| 10 N hand cap | Simulated s | Peak N / N mm | Tick p50 / p95 ms | One-minute load | Peak bone °C / K s / s ≥47 °C to date |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dry drilling | 14.775 | 10 / 2.124 | 3.26 / 5.38 | 5.37 | 125.07 / 343.94 / 12.625 |
| Dry kerf to release | 31.65 | 9.796 / 0.370 | 4.89 / 27.27 | 5.50 | 125.07 / 901.55 / 45.025 |
| Irrigated drilling | 14.775 | 10 / 2.124 | 2.96 / 5.15 | 4.88 | 98.80 / 37.75 / 1.175 |
| Irrigated kerf to release | 31.65 | 9.796 / 0.370 | 3.45 / 24.96 | 5.16 | 98.80 / 276.33 / 9.375 |
| Dry open kerf | 28.05 | 9.796 / 0.370 | 4.72 / 26.04 | 5.39 | 125.07 / 847.85 / 41.425 |

Ticks exclude publication. The table above is revision 1's. Under revision 2 the 4 mm burr reaches the drilling
depth in 2.43 s (peak 7.57 N, 6.42 N mm; bone 134.2 °C dry, 112.5 °C irrigated). The side cutter carries only 0.41 N,
so the test's kerf goal now follows the circle: revision 1's resistance had held the tool back against a goal 4.8 mm
along the tangent, and that goal now carried the guard off the circle. The closed dry kerf releases the island in
57.6 s (p95 15.8 ms; bone 1085 K s and 60.3 s at or above 47 °C dry, 304 K s irrigated), the open dry kerf runs 50.4 s,
and the flap is lifted 11.6 mm. Revision 1's numbers: closed cuts used 28.63 J drilling and 81.31 J total. At release there
were 5,025 wall rows, 1,804 removed cells (including exposure), 307 injury rows, 131 detached
cells, one rigid body, 270 deformation rows and 9,439 dry or 2,605 irrigated temperature rows.
Tool exchange took 2.81–2.82 s wall time, the next settling tick 6.00–6.02 s. The dry kerf p95
exceeds the 25 ms budget. This session fails real-time qualification. No display test was run.

**B1, December 20. D3, fresh, evaluated once: FAIL.** Rotary revision 2 was run unchanged on the frozen case. Bone class numbers, the
D3 bit's geometry, and the D2 3.2 mm bit's chisel area (assumed, 10.3 N at H). Peak thrust through the world against
Tsiagadigui 2022 Table 2 (first use), with error by reading:

| rpm | 30 mm/min | 60 mm/min |
| --- | --- | --- |
| 100 | 490.9 against 262.5 N (+87.0 %) | 971.4 against 547.3 N (+77.5 %) |
| 200 | 250.6 against 154.6 N (+62.1 %) | 490.9 against 226.2 N (+117.0 %) |
| 300 | 170.5 against 94.7 N (+80.1 %) | 330.7 against 170.7 N (+93.7 %) |
| 500 | 106.4 against 60.6 N (+75.7 %) | 202.5 against 81.5 N (+148.4 %) |

0 of 8 readings are within 20 %. Resolution is within its gate: dt/2 changes the peak by 0.0 % and h/2 by 0.62 %. The
law is linear in feed per revolution (p = 1, Kf 1169 MPa fitted on D2). D3 lies along a line about 1.8 times lower at
overlapping chip loads (0.03–0.3 mm per tooth). A slope from D3's own readings would give Kf ≈ 690 MPa. That was not
fitted, because an evaluated case is not used for tuning. D3 and D2 are both bovine and both use two-flute
twist drills at an imposed feed, so the gap is the scatter between sources (tibia against femur, bit wear, reading
error), not a missing term. The test was run a second time only to read its printed rows; the law is deterministic and the
numbers were identical.

**D3T, fresh, evaluated once: FAIL.** The model's temperature rise at the thermocouple position is the same at every
spindle speed and feed: 13.96 K at 30 mm/min and 14.00 K at 60 mm/min. The measured rise is 17.3 to 49.1 K and grows
with speed. Errors run from −19.0 % (100 rpm, 60 mm/min, the one reading within 20 %) to −71.6 % (500 rpm). Change
under dt/2 is 0.21 %; under h/2 it is 7.77 %, above the 5 % gate. The law deposits `heatFraction` of the cutting work
per removed volume. That work does not depend on rpm, so the model has no heat that grows with speed. The source
attributes the rise to friction of the margins and flanks, which grows with speed. A rubbing term (margin normal load
times a cutting-friction coefficient, Zawadzki 2022 measures 0.5–0.95, times surface speed) would be a new
`rotaryRevision`. It needs a fresh case to evaluate, because D3T is now spent.

**Fracture of a bridge by a lever: PASS.** `test_lever_breaks_a_bridge_at_the_beam_load` uses a 7 × 7 × 3 mm cortical
island held by a 2 mm wide, 3 mm thick bridge across a 1 mm kerf. A blunt unpowered tool presses it 6 mm from the
section; the bridge breaks within 20 % of σ b t² / (6 L) at the bone class's 98 MPa. Results: 46.12 N against 49.00 N
(−5.9 %) at h = 1 mm and 45.75 N (−6.6 %) at h = 0.5 mm, a 0.81 % change under h/2. The section law is the bridge
family's: the weakest of four sub-cell planes, Euler–Bernoulli moments about the section centroid, and a shear check.
Three-layer assumption: the source labels the calvarium as one cortical label, plus diploë only where diploë is
segmented (2,440 of 188,826 bone voxels on PTNT_9458). A bridge therefore fails at the cortical value. The tables'
quasi-static means are 92 MPa outer and 90 MPa inner, and 67 MPa for the composite (Zwirner 2021, PMC7881109, Table 2).
The model keeps 98 MPa, the A4b dynamic median; it was not re-chosen on this check.

**Blunt impact on intact bone: no fracture, as required.**
`test_a_dropped_instrument_at_one_metre_per_second_does_not_fracture_intact_bone` drops a 30 g blunt body, a released
instrument's order of mass, onto an intact 3 mm plate at 1 m/s (15 mJ). No bone is edited, nothing detaches, and the
body rests on the plate. This is structural, not a validation of impact tolerance. The bridge law acts only on a
section whose loss isolates an island, so the model has no fracture of intact calvarium at any energy. The hands
cannot throw at 1 m/s (steering is capped at 15 mm/s), so the body was set moving directly.

**B2 unchanged.** `test_physics_cutting.py` passes as before; the edge law was not touched. The scalpel at its cap
does not cut a 2 mm cortical coupon. One case fails, the known one recorded with the thin-layer contact work: the
third 120° scalp incision at 2.79 N/mm loses 0.57 mm of depth.

**Liquid cooling (thermal, opt-in): built and checked, not calibrated.** A label declaring `liquidCoolingPerS`
cools at that rate in every cell where its own retained samples, or a face neighbour, hold liquid of the fluid
family. This adds to the irrigating tool's 5 mm field. The bone class declares 2 /s, the irrigating tool's own
assumed rate. Scenes without the number keep the earlier law bit for bit.
`test_liquid_in_contact_cools_a_declared_label_only`: a heated cortical cell beside a pocket of irrigant keeps
0.0058 J after 1 s against 0.0196 J dry. An undeclared label, or a dry pocket, gives exactly the dry value. Bone dust
and the kerf's temperature tint are illustrative.

**A flap of any size comes free (O1, December 21).** Attach v4 declares `supportRevision` (archived; new worlds 2,
archives before v4 1, selectable through the attach parameters). A v4 world always archives its attach section, even
while it holds nothing; an archive without the section was written before v4 (the empty family was left out) and
restores as v2, or v3 with closure devices, at support revision 1, with the old bytes (fixed after the replay of
recording `830c7a06` diverged under the first v4 build). Under revision 2 a bone (rigid-class) component is
supported when its flood passes half of the samples of the start component it belongs to, or reaches the scene's
boundary, instead of when a sample lies 60 mm from the flood's seed or the flood passes 1,048,576 samples. Under the old
rule a flap wider than about 60 mm never came free, whatever was cut. The start components are found once per world in
one pass over the scene. A global flood of a bone component is bounded by half its start component and runs only when an
edit leaves two local components. `test_a_flap_cut_all_the_way_round_is_free_however_wide_it_is`: a 70 mm disc cut all
the way round in a 3 mm plate that continues beyond the scene comes free as one rigid body of 11,283 cells, 21.09 g
(density times its retained volume). The attach check of that tick took 32.5 ms over 704,517 flooded samples; under
revision 1 the same cut leaves the disc in place. The cheaper option offered for the fragments in a burr hole (a free
soft piece smaller than one Hex8 element becomes debris) was not adopted. On PTNT_9458 one element is one cell (64
samples), which the existing debris threshold already clears, and the flecks that stopped the craniotome are 1–5 cells.
The other option (a tool pushing a body of negligible mass) needs a declared revision of the tool–body admittance in
`rigid.cpp` and is not done.

**E, fluid.** Conservation is exact but cannot qualify bleeding. Pressure-flow and
suction are analytic references; a measured Frazier flow-versus-vacuum curve, cortical
bleeding rate and neurosurgical sealing data were not found. The sealing references
come from large-vessel surgical sealers.

**E, wet field. P5a, December 14.** The [fluid family](../src/resectionlab/physics/fluid.hpp) is qualified by
[its tests](../tests/test_physics_fluid.py); the parameters, with their evidence levels, are
`physics_world.FLUID_PARAMETERS` and the manifest amendment `wetFieldDec14` (no case, split or tolerance changed).

| Parameter | Value | Evidence |
| --- | --- | --- |
| Blood density, viscosity | 1060 kg/m³, 3.5 mPa s | E2/E3 fixture constants |
| Irrigant density, viscosity | 1005 kg/m³, 0.69 mPa s | assumed-research; water at 37 °C unverified-secondary |
| CSF density, viscosity | 1000.59 kg/m³, 0.69 mPa s | verified-from-secondary (Lui 1998); viscosity assumed |
| Class pressures at heart level | arterial 90, venous 10 mmHg; UNKNOWN takes arterial | the start's `vesselBleedingV1` (assumed-research) |
| Site height above the heart | the posture's estimate along gravity (PTNT_9458: 260 mm) | unmeasured research posture |
| Conductance | square duct, A²/(28.45 μ L), wetted share c² + (1 − c²) f² | analytic duct law; lattice wetting declared |
| Retained film, region margin, wound join | 0.05 mm, 8 mm, 2 mm | assumed-research |
| Entrance loss K | 1.0 | E2 declaration |
| Electrode power, gap, desiccation | 5 W, 3 mm, 100 °C | assumed-research; boiling analytic |
| Arrhenius A, Ea | 7.39 × 10³⁹ s⁻¹, 2.577 × 10⁵ J/mol | unverified-secondary (recalled, not opened) |
| Seal strength S (burst P = S φ / r) | 0.0531 N/mm (Q3; P5a 0.0508 from the 1–6 mm group alone) | calibrated on E4a only, all three groups |
| Clot half time | off | NOT MEASURED (F6: no opened primary source; tamponade by back-pressure is the only spontaneous stop) |

Stability: backward Euler on the head system is unconditionally stable and monotone; the substep is
chosen for the front, h = min(1/40 s, L/v) with v the previous substep's largest face velocity (at most 16
substeps per tick). Results (all on the built extension, load 2.7–3.2):

Transport after F3 (December 14). The implicit solve runs on the wet cells and their open in-region
face neighbours only, built once per active tick from the state and grown as liquid arrives. Nodes that
no conducting face couples are solved by a division. The others use conjugate gradients with an
incomplete Cholesky preconditioner, which needs no fill on the bipartite voxel face graph. The tolerance
is unchanged. The kinematic part is routed explicitly by *fall routing*. Liquid with a free surface over
an air gap falls through the face along the axis nearest gravity. An air gap means the surface of the
cell below lies under the upper cell's floor. The flux is the solve's own law, Q = K_f (Φ_upper −
Φ_lower), and a downward exit from the region spills at the outside cell's floor. Upwind sweeps visit
these faces from the lowest cell up. Each moves min(V_upper, room up to the upper floor, trunc(Q h_s/q))
integer quanta, with species split exactly. A quantum moves at most one cell per sweep, and no cell can go
negative or over capacity. The scheme is therefore conservative and monotone for any sweep length. Each
substep has n = ⌈max Q h / V⌉ sweeps, at most `maxFallSweeps` (32).

F3 distinguishes support from supply. A wet cell bears on a closed or partly obstructed downward
face, or spans an opening beside a full cell on a closed floor. Support propagates up open faces
through touching liquid. A supported cell within max(64 quanta, 0.1% of capacity) of full counts as
touching: treating that last quantum as an air gap can stop liquid rising in a communicating vessel
or make the two solvers exchange it indefinitely. A full supported cell with liquid above transmits
pressure, including down its contiguous wet jet through a drain. Support is evaluated before routing
and again after movement. An unsupported stack, even if fed full, routes from the bottom up as room
opens; it supplies no implicit outflow. Removing the floor of a standing column switches it to fall
without a source flag. The connected-vessel test levels both arms within a sub-sample. Splitting the
CG rows into lower and upper triangles removes the neighbour comparison from the triangular solves.

The substep rule is unchanged: CFL 1 on the implicit faces' largest velocity. Routed liquid does not count.
A front-only rule failed the drain gate (9–11 %). CFL 2 passed it (2.7, 4.2 %), but doubled the dam-break
error at 1 s (7.5 → 14.5 %) and still missed the pour budget, so CFL 1 was kept. Rest uses contact-line
pinning, a declared state rule. A film spreads sideways onto a dry cell only if it is at least twice the
retained film, 0.1 mm. Thinner fronts are held and move again when liquid arrives. Errors against the same
cases: E1 identical in quanta (residual 0 at h = 25, 12.5 and 5 ms); dam-break front 7.5, 7.2 and 7.6 % at
1, 2 and 4 s (gate 20); drain time 2.1 and 3.0 % at h/2 and h/4 (gate 5); tilted pools level within
1.5e-4 mm (gate one sub-sample, 0.25 mm). A pool at rest skips its ticks. It drains through a later cut
and re-levels when carried into a rotated posture. The falling level is 0.00 % at half and 0.24 % at the
mouth top. Its thin last film lags by 8.27 % (14.6 % after F2; not gated). At rest, unchanged grid and
liquid, unchanged interpolation topology and byte-identical nodal fields of contacting regions allow
reuse of the exact intrusion. Prescribed soft motion alone wakes the liquid. A local-step trial kept
fast faces and pressure columns on the fine step and integrated slow faces over the remaining interval
after a pilot step. Drain changes of 18.70 and 26.05 % failed the 5 % gate; the trial was discarded.

<a id="solid-displacement-f4"></a>

**F4, solid displacement (December 15, `750561ef`).** Newly prepared native scenes declare
`solidDisplacementRevision` 1 in the fluid inputs. Recordings without it keep the previous law.
Each tool at its contact pose, parked instrument and rigid body excludes the sub-sample centres it
covers. The union counts overlaps once. An open tube excludes its wall and admits liquid in the bore.
The grid's open mask less this union sets capacity, surface heights and conducting face pairs. A changed
pose or region updates the object's raster. Only changed samples affect the union. Excess leaves through
connected faces, including those just covered by a thick body, with a shared search for room during that
tick. If the connected region has no room left, the ledger books the excess as spill.
A stationary plug closes the drain and withdrawal wakes the pool.
This coupling is one-way. It adds no fluid force on the solid. Resolution is still four samples per axis.

In an 8 × 8 mm cavity initially at 9.75 mm, a vertical capsule of radius 1 mm with distal hemisphere
centred at z = 8.5, 6.25 and 4 mm gave levels 9.853, 9.973 and 10.094 mm. Solving
64 (H − 9.75) = π (H − z) + 2π/3 gives 9.849, 9.965 and 10.081 mm. Withdrawal restored 9.75 mm.
At a full 11.5 mm rim, cumulative spill equalled the independently counted submerged samples exactly
(11.9375, 19.25 and 26.5625 mm³). A dropped 48 mm³ voxel block raised the surface to 10.50 mm without
spill. With the capsule still, the solver skipped 40 ticks. Restore during insertion reproduced the
parked and released digests. With F4 enabled, E1 closed at zero quanta at all three steps. The
falling-level error at the mouth top was 4.58 % (gate 5 %), and at the mouth centre 14.87 % (ungated).

On PTNT_9458, an 8 × 8 mm test cavity cleared in the prepared grid (i = 77–84, j = 72–79, k = 77–95)
held 528 mm³ of irrigant. A 1 mm radius capsule travelled twice down and up between k = 88 and 79.
Moving samples include the part of each stroke below k = 85.75 at the distal centre. Still samples follow
settling. The separate rigid trial dropped a sphere of radius 1.5 mm. Clean build `2406f9fe`,
five paired runs, median fluid p50/p95 in ms (median one-minute load). All still samples skipped transport.

| PTNT_9458 | Ticks/run | Revision 0 | Revision 1 | Added p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Capsule at 5 mm/s | 214 | 0.002/0.706 (5.38) | 0.991/1.079 (5.59) | +0.373 |
| Capsule at 15 mm/s | 70 | 0.002/1.021 (5.59) | 1.051/1.489 (5.80) | +0.468 |
| Still in liquid | 80 | 0.0022/0.0024 (5.59) | 0.0028/0.0030 (5.80) | +0.0006 |
| Still above the pool | 80 | 0.0020/0.0022 (5.59) | 0.0026/0.0028 (5.80) | +0.0006 |
| Resting rigid sphere | 80 | 0.0005/0.0005 (5.59) | 0.0006/0.0007 (5.80) | +0.0002 |

At the speed cap the added p95 was 0.468 ms against 1.5 ms. The stationary cost includes checking poses.
These measurements cover the fluid family in this pool. The separate pour and irrigation budgets remain open.

| Case | Result | Gate |
| --- | --- | --- |
| E1 | 10.000000 in, 3.000000 aspirated, 2.000000 spilled, 5.000000 mL final at h = 25, 12.5 and 5 ms; residual 0 quanta, no negative cell; E1b gives 3 of 4 mL requested | PASS |
| E2 | nine points 0.000 % for the law; bled volume within 0.19 % (the first point's quantum) | PASS (analytic); in vivo NOT MEASURED |
| E3 | six points 0.000 %; drawn volume within 0.001 % | PASS (analytic); device NOT MEASURED |
| Falling level (E3 law, 1 mm bore, 5 mmHg) | half 0.00 %, mouth top 0.24 %; the thin last film lags by 13 % (viscous drainage to the mouth) | PASS to the mouth top |
| E4a calibration (Q3) | 3.5 mm 227.5 against 217.9 ± 57.8 (+4.4 %), 9.5 mm 83.8 against 81.1 ± 14.3 (+3.4 %), 15 mm 53.1 against 58.3 ± 8.8 (−8.9 %) | PASS (calibration) |
| E4b held out, second evaluation (Q3) | 2.5 mm 318.5 against 128 (+148.9 %), 4.5 mm 177.0 against 601 (−70.6 %), 6.5 mm 122.5 against 442 (−72.3 %) | **NOT GATEABLE**; dispersion not readable |
| E4b first evaluation (P5a) | 305.1 (+138 %), 169.5 (−72 %), 117.3 (−74 %) with S 0.0508 | was reported as FAIL |
| Resolution | drain time ±2 % for h/2 and h/4; spatial refinement not run | partial |

E4a and E4b disagree in trend (burst falls with calibre in E4a and rises from 2–3 to 4–5 mm in E4b), and
both come from large-vessel sealers, not bipolar forceps on cortical vessels below 1 mm; a Laplace seal
calibrated on one cannot meet the other.

**Q3, the seal law (December 14).** A thermal seal is a fused band across the collapsed lumen, opened by the wall's
hoop tension. A band of peel strength S per unit length bursts at P = S / r. If S scaled with the fused wall (S = 2σt,
with t/r roughly constant in a vascular bed), the burst would not depend on calibre. A fixed jaw force spread over the
flattened width πr also weakens larger seals as 1/r. E4a has three group means (n = 15, SD 15–27 % of the mean) at
mid calibres 3.5, 9.5 and an assumed 15 mm. A free power law gives an exponent of −0.90 ± 0.05: the burst falls almost
as 1/r. That rejects a calibre-independent wall-thickness seal, which, anchored on the 1–6 mm group, misses the
7–12 mm group by +169 %. The gate cannot choose between −0.9 and −1, so one parameter is what E4a supports. The Laplace
form is kept, and S is now fitted on all three 35 N groups (least squares of the relative errors), not by construction
on one. S = 0.0531 N/mm. The group values S = P r are 0.0508, 0.0513 and 0.0583. Taking 1/r-weighted calibres of
uniformly spread groups instead of mid calibres gives 0.0474 (−11 %). E4a's jaw-force series rises with force in the
two larger groups and is flat at 1–6 mm. That fits compression-limited seals, but the simulator's seal has no jaw force
and does not use it. E4b's standard deviations could not be read: the full text is paywalled and the abstract gives
means only. Its means rise and then fall with calibre (128, 601, 442 mmHg), which no monotone calibre law follows. E4b
is therefore **NOT GATEABLE**. Its second evaluation, after the freeze (commit `fa054477`), is a comparison:
+148.9, −70.6 and −72.3 %. The first was +138, −72 and −74 %. Nothing was refitted after either run. **Bipolar sealing
of sub-millimetre cortical vessels, the Sandbox's default vessels, has no reference: NOT MEASURED.** The Laplace law's
extrapolation there (about 800 mmHg at 1 mm calibre, rising as 1/r) is unqualified. Manifest amendments
`q3SealDec14` and `q3E4bSecondEvaluation`.

<a id="bleeding-supply-and-sustained-flow-f6"></a>

**Bleeding supply and sustained flow (F6, December 20).** The checks were frozen before the law was written
([tests](../tests/test_physics_fluid.py), `test_f6_*`). Expected values come from the analytic laws, with the numbers
each test passes in its scene. The frozen A–E manifest is unchanged, and E1–E3 keep running on revision 0.

| Check | Expected | Tolerance | Status |
| --- | --- | --- | --- |
| a. Supply limit | a transected straight vessel fed where it leaves the scene bleeds at most π r⁴ ΔP / (8 μ L) and equals the series law of the path, the tree beyond the graph and the lumen orifice; both stumps bleed by their own supply, an unfed stump nothing (ASSUMED no collateral), a nick is one orifice fed in parallel | 1 % | **PASS**, seven cases 0.000 % (L 4, 10, 20 mm; tree beyond; two stumps; nick; unfed stump) |
| b. Vessel tree | a branch wound bleeds by its centreline path to the inflow (11 + √2 mm), less than a trunk wound at 5 mm; a fragment with no cell on the face of the scene (connectivity UNKNOWN) bleeds through the declared bound alone, above zero and below the bare orifice | 1 % | **PASS**, 0.000 %: 9.444, 9.609 and 9.723 mm³/s against 823.9 mm³/s for the bare orifice |
| c. Pressure dependence | flow falls with liquid over the wound and with the site's height, stops at tamponade; a coagulated wound stays sealed 200 ticks at 60 mmHg | 1 % | **PASS**, 0.000 %; tamponade 0 mm³/s; sealed after 2 ticks at 5 W, no burst |
| d. Balance | 60 s of bleeding to a drain, suction on then off: added = held + spilled + aspirated at every tick | 0.1 % (integer ledger: 0 quanta) | **PASS**, 0 quanta at every tick, both revisions (76.71 mm³/s; 1,954.8 mm³ aspirated in the first 30 s) |
| e. Sustained-flow cost | e1: after 20 s, at most 2 substeps and 40 CG iterations per tick and digests equal to the full solve; e2: graph built only when the wet set changes | counters | e1 **PASS** (1 substep, 16 iterations at 76.71 mm³/s). e2 is a strict expected failure: no `graphBuilds` counter and no reuse (F6e; the first version passed its graph clause without measuring it) |
| f. D1 | `test_a_vessel_opened_by_drilling_bleeds_its_supply_cheaply_and_rests_once_sealed` (F6b). The drive is now the bore of D1's powered feed, because D1's drive opens no vessel at HEAD. The lead withdrew the original `at_rest` and `wet <= 64` assertions on F6's analysis: an unsealed fed wound keeps liquid moving | each open wound at its supply-law value within 1 %; ≤ 2 substeps and ≤ 40 CG iterations per steady tick; exact ledger every tick; at rest within 4,000 ticks after sealing | **PASS**: 77.36 and 77.47 mm³/s at 0.0000 %; 2 substeps and 20 iterations; residual 0; rest 3,487 ticks after sealing (a 15 mm³ film drains, then creeps a few quanta per tick at 1 substep and 4 iterations). Native tick gate on this bleeding start: PASS, 402 ticks, 0 Python calls on the tick thread |

The law (`bleedingSupplyRevision` 1, default for new scenes; scenes and recordings without it keep revision 0).
The vessel graph of a segment is its cells joined through 26 neighbours. A cell on a face of the scene grid is where
the vessel leaves the scene. The cells of every wound on the segment are removed. Each side of a wound is a stump.
It is fed along its shortest centreline path L to such a cell; otherwise it is unfed (ASSUMED: no collateral). A
segment with no such cell is a fragment whose feeder the graph does not show (UNKNOWN), and it gets one stump with L = 0.
A fed stump is R = 128 μ L / (π d⁴) + R_beyond, in series with E2's orifice K ρ / (2 A²). The unseen tree beyond the
graph is R_beyond = P_ref / Q_ref · (d_ref / d)ⁿ. A transection bleeds from each fed stump through its own lumen; a nick
is one orifice fed by the stumps in parallel. The stumps are rebuilt when a wound's cells change, not per tick. The
method follows [Boisvert et al. 2013](https://doi.org/10.1109/TBME.2012.2230326) (abstract read): flows on the MRA
graph, completed by virtual vessels from minimum work. Here it is steady and lumped.

| Parameter | Value | Evidence | Uncertainty |
| --- | --- | --- | --- |
| Reference cut flow Q_ref | 35 mL/min | verified (paper): median superficial temporal artery cut flow, distal end cut, flow meter "with no resistance", n = 257 ([Eun and Park 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC10924909/), J Korean Neurosurg Soc 67:158–165) | IQR 21.0–48.8 (−40/+39 %), range 6–98 |
| Reference calibre d_ref | 1.8 mm | verified (paper): median STA diameter by micro-gauge, same series | range 0.7–3.0 mm |
| Reference pressure P_ref | 90 mmHg | ASSUMED: the series reports no blood pressure | 70–105 mmHg: R_beyond −22/+17 % |
| Calibre exponent n | 3 | ASSUMED: minimum work (Murray 1926), as Boisvert's virtual vessels | Eun's diameter groups rise less steeply; with n = 1 a 1 mm vessel delivers 3.2 times more |
| Blood viscosity μ, density ρ | 3.5 mPa s, 1060 kg/m³ | E2 fixture constants; μ lies within one SD of 3.26 ± 0.43 mPa s at 100 s⁻¹, 37 °C ([Rosenson 1996](https://pubmed.ncbi.nlm.nih.gov/8697575/), abstract) | wall shear of a 77 mm³/s bleed in 1 mm is about 800 s⁻¹: Newtonian |
| Calibre d | the segment's (PTNT_9458: all 716 at the 1 mm grid floor) | the start's local thickness | below the grid UNKNOWN; the floor overstates small vessels |
| Collateral supply of a distal stump | none | ASSUMED | a stump fed through collaterals would bleed |
| Spontaneous clotting | none | no opened primary source for a clotting time at a cut small vessel | a wound bleeds until sealed, tamponaded or reset |

<a id="vessel-wall-cutting-f6c"></a>

**Vessel wall cutting (F6c, December 20).** The checks were frozen before the law ([tests](../tests/test_physics_cutting.py),
`test_f6c_*`). A vessel is a thin-walled tube: severing it cuts the wall section π d t, not the solid voxel raster
that represents it. Each check passes its own parameters (Gc_wall 2.79 N/mm, t = 0.1 d). B1, B2 and the other cutting
tests stay as they are.

| Check | Expected | Tolerance | Status (law `vesselCutRevision` 1) |
| --- | --- | --- | --- |
| a. Work to sever | closing micro-scissors across 0.5, 1 and 2 mm vessels (h = 1 mm) and 1 mm at h/2: work = Gc_wall π d t (0.219, 0.877, 3.506 N mm) | 15 %, the edge law's own swept-area discretisation (a solid label sweeps 1.13× its section at h = 1 mm, 1.08× at h/2); h → h/2 change ≤ 5 % | **PASS**: 0.248, 0.992, 3.976 N mm (+13.1, +13.1, +13.4 %); 0.950 N mm at h/2 (+8.4 %); refinement 4.2 % |
| b. Force to sever | grip F = Gc_wall π d t / A · L; a one-cell vessel is severed at 1.1 F and stalls at 0.9 F; 0.5 and 1 mm within the declared scissor grip; 2 mm severed at the capacity | ±10 % bracket | **PASS**: 0.219, 0.877 N (one cell) severed at 1.1 F, stalled at 0.9 F (jaws at 2.75 mm); 2 mm (F 2.10 N) severed at 1.1 F, at 0.9 F and at the 2 N capacity |
| c. Blunt tool | a blunt probe at F and 5 F opens no vessel (the edge law needs a sharp part) | none cut | PASS |
| d. Wound | a scissor transection of a 1 mm vessel fed at both ends bleeds from both stumps by the supply law, at the cut cell's position | 1 % | **PASS**: 154.78 mm³/s from stumps of 4 and 3 mm, 0.000 %, opening the full lumen |
| e. Other tissues | scalp, dura, brain and bone cutting tests unchanged | their own | PASS (34 passed, 7 skipped without local starts; grasp and fluid suites pass) |

The law: a vessel-wall label with `vesselCutRevision` 1 is a thin-walled tube within its cells. Its edge cost per swept
area is Gc_wall π d t / A, with d the calibre of its segments, t = ratio × d, and A = max(h², n V / L) the raster
section. Severing the raster then costs the wall's own section. Scenes and recordings without the property keep the
label's own toughness; the six frozen recordings and D1's two replay to their digests. On the PTNT_9458 start
(native), micro-scissors closed on vessel cell 2685020 transect it at four jaw rolls: segment 513 bleeds 77.2–77.3 mm³/s
by the supply law (51.9 at one roll with liquid already over it).

Parameters (`physics_world.CUTTING_PARAMETERS['vessel']` and `SHARP_CAPACITY`; vessel labels declare `vesselCutRevision`
1 in new scenes, recorded scenes keep their own numbers):

| Parameter | Value | Evidence | Effect on the grip to sever a 1 mm vessel (h = 1 mm; 0.877 N at the values) |
| --- | --- | --- | --- |
| Wall cutting toughness Gc_wall | 2.79 N/mm | ASSUMED: no primary blade-cutting value for vessel wall opened; guillotine tests exist for plaque only (Barrett 2016, Cunnane 2016, values not in the abstracts); taken equal to the table's skin cutting-mode value (Doran 2004) | range 0.5–17 N/mm → 0.157–5.34 N; 17 is the dermis tearing mode used before |
| Wall thickness t / d | 0.1, every vessel label | ASSUMED: dimensions of the cortical arteries and veins Monson et al. tested (2003, 2005) are not in the abstracts | range 0.05–0.2 → 0.44–1.75 N; veins are thinner-walled |
| Micro-scissor grip capacity `gripForceCapN` | 2 N, on every instrument with scissor edges | ASSUMED: closing force through micro-scissor jaws NOT MEASURED. For scale, tip-force maxima in cadaver microneurosurgery were 1.33 N in sharp dissection (2.49 N with injury) and 2.04 N blunt (Marcus 2014, Int J Med Robot 10:251, Table 2) | range 1–5 N; at 1 N (the former default) a 1 mm vessel is severed only below Gc_wall 3.2 N/mm |
| Blade push | the hand's coupling cap (10 N) | unchanged | a drawn blade needs Gc_eff × depth along the draw |

<a id="bleeding-network-f6e"></a>

**Bleeding as one network per vessel and the review's findings (F6e, December 20).** An independent review found that
revision 1 gave every wound and every stump a whole unseen tree. Two wounds on one feeder, or both ends of a transected
vessel, bled about twice what the tree delivers. `bleedingSupplyRevision` 2, the default for new scenes, solves the
wounds of a vessel as one Kirchhoff network:
- each inlet (a connected group of the segment's cells on a face of the scene) has one unseen tree;
- the proximal tree is full, and the others feed at `supplyRetrogradeFraction`;
- only transected or sealed wounds block their vessel.

Revision 1 stays selectable, and its recordings replay. Checks, each against an independent scipy network solve
(`test_f6e_*`):

| Check | Result | Tolerance |
| --- | --- | --- |
| Two nicks on one inlet | 9.624 mm³/s total, 0.000 % from the network; the nearer nick alone 9.575 | 1 %; total ≤ single + 1 % |
| Branch plus trunk wounds | 9.638 total, 0.000 %; trunk alone 9.597 | same |
| Transection fed at both faces | proximal 9.497; distal at retrograde fraction 0 / 0.5 / 1: total 9.497 / 14.252 / 18.800, each 0.000 % (revision 1 gave 18.800, both ends at full conductance) | 1 % |
| A nick leaves its vessel open | far nick 3.31 mm³/s; beyond a transection 0 | flow > 0 and = 0 |
| Floored calibre range | 9.50 / 76.84 / 617.3 mm³/s at 0.5 / 1 / 2 mm | low < declared < high |
| A sealed wound leaves the network | flow 0, ledger stops | exact |

On PTNT_9458 (revision 1 → 2):
- one wound (cell 2685020): 77.47 → 77.47 mm³/s, range 9.69–618.7;
- two wounds 13.8 mm apart on one fragment: 154.93 → 77.50 in total;
- `artery-1` transected at the cell nearest the site: 74.12 → 74.12, range 8.88–605.1. Its distal side reaches no
  feeder.

What each bleeding number rests on:
- **ASSUMED:** the retrograde or collateral fraction 0.5 (no source; range 0–1); veins and UNKNOWN vessels on the
  arterial reference tree (no venous cut-flow source); the reference pressure, the calibre exponent and the wall ratio
  (above).
- **UNKNOWN:** the calibre of every PTNT_9458 vessel at the working site, which is the 1 mm grid floor.
  `floorCalibreLowFraction` 0.5 (ASSUMED) and `floorCalibreHighFraction` 2 (the scene's local-thickness estimator: a
  vessel not resolved at the grid is thinner than two voxels) give 0.5–2 mm. The simulation runs at the floor, the only
  calibre the scene measured. The supply scales roughly as d³: 9.7–619 mm³/s for one wound at the site, 77.5 at the floor.
  Each wound reports its low and high flow (`flowLowMm3PerS`, `flowHighMm3PerS`, `calibreUnknown`).
- **Wall cut force** at h = 1 mm over the same range, F = Gc_wall π ρ d² / h: 0.22 N at 0.5 mm, 0.88 N at 1 mm and
  3.51 N at 2 mm. The last is above the declared 2 N grip, so a 2 mm vessel would not be severed in one close if it is
  that thick.

The review's other findings:
- **Scissor grip.** The 2 N grip is declared for every scissor instrument (ASSUMED, 1–5 N). On dura and membrane
  (17 N/mm) closing scissors remove nothing at 1 or 2 N. On scalp-class 2.79 N/mm the micro-scissors take 2 sub-samples
  of a 1 mm sheet at 2 N and none at 1 N. No frozen reference row uses scissors; the B rows use blades.
- **Labels.** A vessel label with no segment takes d = h (UNKNOWN). A label mixing calibres is priced at its
  cell-weighted mean.
- **Rebuild cost (bounded by F6f).** While a wound grew by one cell per tick on the 12,295-cell
  `vessel-angiography-6`, the network rebuild cost 29.0 ms mean and 47.1 ms max per tick. Under `supplyPathRevision` 1
  the labels are kept and repaired from the removed cells: 0.71 ms mean, at most 0.55 ms after the segment's first build,
  with the same bytes as the full rebuild ([record](rehearsal-performance.md#bleeding-supply-and-steady-flow-f6-december-20)).
- **F6 check e** passed without measuring its graph clause. It is now e1, a bounded work check that passes, and e2,
  a strict expected failure until a `graphBuilds` counter and the reuse exist.

### Qualification status (Q1, December 14)

One runner, [`scripts/physics_reference.py`](../scripts/physics_reference.py), reads the manifest and runs every
case the native world can express through its public binding. Groups B to E use their unit tests' fixtures; group A and
the contact family's indentation block are built in the runner. Per case it writes the response, the reference, the
manifest's metric, the status with its reason, the resolution, the change under dt/2 (80 Hz) and h/2, the parameters
with their evidence, and the experimental dispersion. The dispersion sits beside the error and never widens a gate.
Results go to `testcases/outputs/sandbox-20261214/q1/` (git-ignored); `--merge` assembles `results.json` and
`results.md`. [`tests/test_physics_reference.py`](../tests/test_physics_reference.py) asserts today's status of the
fast cases and both tensile refinements. This table includes Q2 for groups A and B and indentation,
and Q3 for D1, D2, E4a and E4b. The original Q1 numbers and diagnoses remain below. Q1 used
`d9da6a23`. A5 and A1d also reproduced on two then-uncommitted builds (`29513dc4`, `2985d5f2`),
including an A5 run with the stale-source override. Q2 used matching builds without that override.
An unconverged trace is diagnostic only. None of these cases establishes clinical validity.
This table retains the linear brain results. [Q4](#q4-regional-ogden-brain-december-15) compares
both brain laws on group A, including the held-out counts and the decision on defaulting.

| Case | Role | Metric | Value | Gate | Status | Resolution | Change dt/2, h/2 | Reference evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1a | calibration | NRMSE, bonded cube to −10 % (CR) | 35.9 % (peak −83 %) | ≤ 20 % | **FAIL** | 1 mm Hex8, 125 elements, 1/40 s, tol 1e-8 | 0.003, 2.3 % | verified (fit; derivation checked) |
| A1b | held out | NRMSE, tension to +10 % (CR) | 14.7 % (peak −8.5 %) | ≤ 20 % | **PASS** | same | 0.007, 1.4 % | verified (fit) |
| A1c | held out | NRMSE, shear to γ 0.2 (cortex) | 44.5 % (peak −88 %) | ≤ 20 % | **FAIL** | same | 0.006, 2.9 % | verified (fit) |
| A1d | none | flat 1 mm needle at 2 mm/s | 243 of 420 ticks unconverged | none | **NOT MEASURED** | 0.5 mm, box half 4 mm (manifest asks 0.125 mm) | invalid baseline | NOT MEASURED |
| A2a | calibration | modulus, peak stress, gauge strain | 68.93 MPa, 7.013 MPa, 10.17% | ≤ 20%, refinement ≤ 5% | **FAIL** (refinement) | 0.34 mm, two elements through 0.68 mm | 0.19%, 9.19% (both 10.09%) | verified |
| A2b | held out, not eligible | peak over the 4 mm stroke with deformable backing | 27G 2.857 N, 25G invalid | not gated | **NOT MEASURED** | 0.34 mm sheet mesh, 0.68 mm brain mesh | 78.86% (FAIL), h/2 invalid | Q5 verified seven porcine means and SDs. Tip dimensions and aperture missing |
| A3 | calibration | modulus, peak stress, gauge strain | 22.23 MPa, 3.945 MPa (+23.27%), 17.71% | ≤ 20% | **FAIL** (strength) | 1 mm, two elements through 2 mm | 0.001%, 1.77% | verified |
| A4a | calibration (planned) | force and energy in bending | — | ≤ 20 % | **NOT MEASURED** | — | — | Q5 verified Table 2. No paired geometry or elastic bending |
| A4b | held out | rule failure load | 946.6 N at 10 mm width (+48.4%, consistency only) | ≤ 20 % | **NOT MEASURED** | closed form | — | Q5 verified width. Strength taken from A4b |
| A5 | none | stack force-depth, flat 2 mm probe | deepest 4.057 mm in scalp, 166 of 380 ticks unconverged | none | **NOT MEASURED** | 0.5 mm, 20 × 20 mm | not run | thicknesses only |
| B1 | analytic | pre-cut, one bridge, severed | 3.6 N, 1.8 N, < 0.000001 N | ≤ 1% error, ≤ 1% transmission | **PASS** | 0.5 mm, rigid grips | both < 0.000001% | analytic |
| B2 (a) | fixture | scalpel drawn at 30/45°: bone never through, scalp control through at 5 N | as required | as stated | **PASS** | 1 mm cells, 0.25 mm sub-samples | outcome and kerfs unchanged | grounding verified |
| B2 (b) | non-gating variant | literal 5 mm wedge | scalp control not through (about 15 N needed) | excluded | **FAIL** (diagnostic) | same | not run | grounding verified |
| C1 | analytic | free fall position and speed at 0.1 s | 2.0e-11 % | ≤ 1 % | **PASS** | exact primitives | dt 1, 0.5, 0.1 ms all PASS; no mesh | analytic |
| C2 | analytic | hinge torque, released acceleration | 7.6e-9 % | ≤ 1 % | **PASS** | same | same | analytic |
| C3 | analytic | collision velocity, momentum, energy | 2.5e-8 % | ≤ 1 % | **PASS** | same | same | analytic |
| C4 | analytic | tunnelling at 0.1, 1, 5 m/s | 0 crossings, 0 mm | 0; ≤ 0.1 mm | **PASS** | same | same | analytic |
| D1 | held out, evaluated twice | peak thrust, 2 mm ball at 40,000 rpm (Q3 revision 2; first evaluation 11.50 N, +539 %) | 1.376 N (−23.6 %) | 1.44–2.16 N | **FAIL** | 0.25 mm pitch, 40 Hz | 0.60, 0.10 % (work 0.6 %; breakouts 3 → 3) | verified |
| D2 | calibration | revision 2 through the world at 12 graph readings (revision 1: −55 to +117 %) | −18.7 to +20.6 % | ≤ 20 % | **FAIL** (one reading: 3.2 mm at 1 mm/s) | 0.5 mm cells, 40 Hz | not run (world = closed form within 0.8 %) | approximate graph readings |
| E1 | analytic | balance residual, no negative cell | 0 % | ≤ 0.1 % | **PASS** | 1 mm cells | 0 % at 12.5 and 5 ms; space not run (integer ledger) | analytic |
| E2 | analytic | bleeding law and bled volume | 0.19 % | ≤ 1 % | **PASS** | law per substep | not applicable | analytic; in vivo NOT MEASURED |
| E3 | analytic | suction law and drawn volume | 0.000 % | ≤ 1 % | **PASS** | same | not applicable | analytic; device NOT MEASURED |
| E4a | calibration | burst at full dose, three 35 N groups (Q3; P5a fitted the 1–6 mm group alone) | +4.4, +3.4, −8.9 % | ≤ 20 % | **PASS** | closed form | not applicable | verified |
| E4b | held out, evaluated twice | burst by calibre (first evaluation +138, −72, −74 %) | +148.9, −70.6, −72.3 % | none without SD | **NOT GATEABLE** | closed form | not applicable | Q5 verified means and absence of group SDs in full text |
| Indentation | numerical | flat punch and Hertz, 2 → 1 → 0.5 mm | up to 15.96% and 17.90% | ≤ 5% | **FAIL** | box half 10 mm, 500 to 32,000 elements | elastic | analytic |

Of 24 rows including both B2 readings, **11 PASS, 7 FAIL, 5 NOT MEASURED, 1 NOT GATEABLE**.
One of the seven failures is the non-gating wedge. The separate indentation block fails too.
After Q3 (`2ac20e7a`, before Q2) these counts were 10, 8, 5 and 1. Q1 had 10, 9 and 5 with
E4b classified as FAIL. Q2 changes the B1 result. Dura strength can now be measured, but fails
the spatial refinement gate. The scalp strength fails the material gate.

#### Thin stiff layers (D2, December 20)

A reflected scalp flap still hangs under gravity and a scalpel drawn
along its plane still divides the scalp control while leaving bone
intact. The [experimental sheet](rehearsal-performance.md#thin-stiff-layers-d2-december-20)
does **not** qualify for new worlds. Use
`scripts/physics_reference.py --sheet-revision 2 --cases A2a,A3,B1,B2`
and the unchanged frozen manifest. The reference and experimental
layers both use solver 1. The table covers calibration and fixture checks.

| Check | Original → sheet 2 | Result |
| --- | --- | --- |
| One-element cantilever, transverse load and couple | 1.345/1.347 → 0.980/0.986 times beam theory | **PASS** new element, both within 5% |
| A2a dura | 68.94 MPa modulus, 7.096 MPa peak, 10.28% gauge strain. Spatial change 9.19 → 7.72%, both refinements 10.09 → 8.35% | **FAIL** above 5%. The h/2 curve stops after tear at step 111, relative residual 0.00814. Metrics use only accepted steps. |
| A3 scalp | 22.15 MPa modulus, 4.050 MPa peak, 18.24% gauge strain. Peak error +23.27 → +26.56%. Spatial change 1.77 → 0.285%, both refinements 0.531% | **FAIL** worse strength error, limit 20% |
| B1 load path | 3.6 N intact, 1.8 N retained, transmission 6.1e−11% from step 3 | **PASS** within 1% |
| B2 (a) drawn blade and (b) transverse wedge | Bone blocks both through 5 N. At 5 N only the drawn blade passes through the scalp control at 30° and 45°. | **PASS** drawn, **FAIL** non-gating wedge, unchanged |
| Scalp flap and hinge | Along-flap stretch ≤ 8.78e−5 mm, torque error 0.0001% | **PASS** [gravity checks](../tests/test_physics_gravity.py) |

The two non-gating probes (`--cases A2b,A5`) stay **NOT MEASURED**.
The 27G surrogate peak went from 2.857 to 3.124 N. Halving the step
changed it by 79.11%. The 25G and h/2 runs had 19 and 36 rejected
ticks. The A5 probe reached 6.60 mm in the 9 mm stroke but 324 of 380
baseline ticks failed (previously 166), with zero peak interface
load and no demonstrated layer specificity. Those are diagnostic
outputs. Neither the missing needle data nor the missing stack
reference is supplied by this experiment.

#### Brain-dura coupling and reduced soft problem (S16)

The [S16 record](rehearsal-performance.md#brain-dura-coupling-and-a-smaller-soft-problem-s16-december-21)
replaces, on intact interface cells, the dura's unilateral rows against a rigid
brain proxy and the brain's normal-only sliding support at dura with one
compliant spring per area of the pia-arachnoid complex. Select
`soft.couplingRevision=2` (Soft model archive 19, failure policy 2 or 3,
linear law 1, solver 1, contact 1) or `RESECTIONLAB_NATIVE_COUPLING=2` on
creation. Replay with `--law-override coupling-2` and its own
`expected-coupling-2.json`. Reference cases take `--coupling-revision 2`.

| Parameter | Value | Range | Source or status |
| --- | --- | --- | --- |
| Normal stiffness per area kn | 0.0126 N/mm³ | 0.0024–0.0225 (Benko, lowest and highest location); 0.0039 (Bennion) | [Benko et al. 2021](https://pubmed.ncbi.nlm.nih.gov/34020233/): human PAC normal traction modulus 12.6 ± 4.8 kPa (fully recruited trabeculae), strain over the 1 mm arachnoid-pia distance the authors ASSUMED. [Bennion et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9748497/): 7.7 kPa in vivo over a subarachnoid space of at least 2 mm |
| Tangential stiffness per area kt | 0.0117 N/mm³ | 0.0117–0.0224 (0.8 to 72 s⁻¹) | [Jin, Yang, King 2011](https://pubmed.ncbi.nlm.nih.gov/21087768/): bovine PAC shear modulus 11.73 kPa at 0.8 s⁻¹ (abstract); thickness 1 mm ASSUMED |
| Intact interface | both cells static anatomy, neither edited | — | ASSUMED: any cut through either cell, removed material or a moved flap opens it for good |
| Coupled area | facing sub-sample pairs retained on both sides, per source cell | — | geometry of the source labels |
| Wake travel | 1e-5 mm (REST_MM) | — | the existing rest law |
| Dural border cells, CSF, tension-only response, traction failure | not represented | — | NOT MEASURED for this patient |

Checks on the unit's build, before any tuning (`tests/test_physics_soft.py`):

| Check | Result |
| --- | --- |
| Normal: a block under a held dura plate, reaction against the series compliance d / (1/(kn A) + H/(E A)), 1 kPa and 1 GPa blocks, ν = 0 | **PASS** within 1e-10 at one and two cells per element (refinement change 0) |
| Tangential: rigid block, reaction against kt A d | **PASS** −0.016 % |
| An opened interface (a cut through the brain cells) | **PASS** a 0.02 mm lift pulls only the plate's weight; a 0.02 mm press engages the anatomy rows |
| Archive round trip, law validation | **PASS** restore continues identically; other solvers rejected |
| Frozen A rows with `--coupling-revision 2` | NOT RUN (their scenes have no dura, so the coupling is inert there) |
| Hanging and standing column, retractor hold with coupling | NOT RUN under coupling 2 (pass under the default) |

Coupling 2 stays opt-in: the transection of `830c7a06` still exceeds 25 ms at p95 under it (31.1 ms),
and its own qualification row set is incomplete.

#### Joint brain-dura interface (S18, December 21)

[Model, measurements and limits](rehearsal-performance.md#coupling-made-sound-s18-december-21).
**Opt-in** with `soft.couplingRevision=3` or `RESECTIONLAB_NATIVE_COUPLING=3`.
New worlds keep coupling 1 and failure 5. Model 20 records the joint
law and irreversible releases. The earlier `coupling-2` replay override
retains failure 3. For failure 5 use `--law-override coupling-3-atomic-5`
or the corresponding `coupling-1-atomic-5` and `coupling-2-atomic-5`.

| Check on the private build of `f683a2ac` with S18 | Result |
| --- | --- |
| Frozen mechanics (`tests/test_physics_soft.py -k s18`) | **PASS** all 12 negative controls now pass. Signed normal and tangential ratios 1 within 1e-15. Common translation and rotation at most 1.60e-19 N. Interior reaction ±0.504 mN, partial centroid 1.75 mm. |
| Wake, mixed contact and arrest | **PASS** sleeping brain moved 0.0009624 mm on lift, 0.000002195 mm on edit. Open side press/withdrawal 0.75/0 N. Neither field advanced on rejection. |
| Passivity on driven coupon | **PASS** no measured excess energy over 400 ticks at 40 Hz, 4 Hz drive. Peak impulse discrepancy expressed as force 5.81e-18 N or less. |
| Tensile bound | **PASS** attached at 0.34 mm, released at 0.36 mm, stays open after restore, carries compression. ASSUMED transfer of 0.35 strain from [bovine normal traction, range 0.35–0.93, table 3-3](https://orca.cardiff.ac.uk/id/eprint/133632/1/2020BennionNJPhD.pdf#page=74) times an ASSUMED 1 mm. Human failure UNKNOWN. |
| Failure 5 and puncture | **PASS** 910.394 Pa on held geometry lacerated four cells at 50 Pa and none at 1,000 Pa (synthetic thresholds). Failure 3 cleared this reaction. |
| Scene and archive | **PASS** declared keys enter the digest. Restore follows the archived law, including models preceding 20. |
| Soft, gravity, cutting | **PASS** 100, 76 and 43 passed under coupling 3 where applicable. Four existing skips and one existing expected failure. Original sliding and pressure fixtures explicitly select 1. Columns within 0.38% of analytic, retractor hold passed. |
| `scripts/physics_reference.py --coupling-revision 3 --fast` | **PASS** unchanged frozen counts of 10 PASS, 4 FAIL, 2 NOT MEASURED, 1 NOT GATEABLE. These cases do not validate the interface. |
| Recorded laws | **PASS** 14/14 exact final digests, all families. |
| `7a77209e` with coupling 3 and failure 5 | **PASS** 1, 2 reversed with restore at 3,613, 4 and 6 workers gave `5872ed0255c9` at 7,227. Ten stops per partner. |
| Native tick gate | **PASS** zero Python calls on the tick thread and zero runner entries in 243 ticks. |
| Stiffness sweep and opened-dura comparison | **PASS** measured all six stiffness combinations and three cortical samples. No clinical accuracy claim. |
| 25 ms p95 and 39.6 ticks/s in every 10 s | **FAIL** held cut 304.21 ms and 6.7 ticks/s, scissors 208.12 ms and 5.4 ticks/s (load 2.38 and 3.24, swap 2520 MB). See the record for bipolar and transection. |
| Residual row breakdown by opposing material | **NOT RUN** excluded at closeout. |

#### Free deformable pieces (P3c)

Frozen December 20 separately from A–E. Run [gravity](../tests/test_physics_gravity.py)
and [soft](../tests/test_physics_soft.py) with `-k p3c`. Before implementation,
13 failed and only the grip slip report passed. A block that becomes a rigid
body fails even if it falls the right distance.

| Check | Gate | Measurement |
| --- | --- | --- |
| a. Cut and fall in two postures | 49.03325 mm in 100 ms, 0.980665 m/s, linear and angular momentum within 1%, strain <1e-6 | PASS in both directions, 49.03325 mm and 0.980665 m/s, specific angular momentum <2e−9 mm²/s, peak strain 2.67e−14 |
| b. One-cell floor | drop heights for 0.1, 1 and 5 m/s, ≤0.1 mm overlap, impulse within 1%, asleep by 2 s | PASS, worst 0.0000572 mm, summed absolute impulse error ≤0.0156%, all came to rest |
| c. Standing | ρgL²/(2E) within 0.37%, reaction within 1% of mg | PASS, 0.01305459 vs 0.01305461 mm, 0.002610916 vs 0.002610922 N |
| d. Flat punch | 0.05–0.2 mm, within 5% of attached response and both refinements | PASS, 37.135 / 76.887 / 156.405 mN, ≤0.184% from attached, ≤0.042% in time and ≤0.0011% in space |
| e. Last bridge | tension ≤1% after one tick | PASS, 0.000979096 N to 0 N in 25 ms |
| f. Lift | weight within 1%, elongation within 0.34%, slip and tear reported | PASS, 4.972 mm lift, 0.652731 mN, 0.00734527 vs 0.00734322 mm, both release reasons |
| g. Supported soft pair | both compress, excess reaction within 1% of mg, overlap ≤0.1 mm | PASS in one region, 0.652731 vs 0.652731 mN, 0.000131 mm |
| h. State | identical restore and 1/2/4/6 worker bytes, pause, resume, reset and eight recording digests | PASS on fixture and earlier archive, 8/8 exact digests over 49,266 ticks at four workers |
| i. Work | no resting solve, moving rounds plus CG iterations ≤3 times the attached press at 64 elements | PASS, press 18, flight 13 vs attached 14, rest 0 |

New linear worlds can opt into `RESECTIONLAB_NATIVE_FREE_SOFT=2`. Soft
archive 16 stores this choice, the free piece keys, resident elements
and resting reactions. Earlier archives retain rigid detachment even
if the environment changes. The cutoff is one full element **by retained
volume**, (4 × cellsPerElement)³ samples, so merely shifting a cut
relative to element boundaries cannot change its classification.
This is an assumed resolution rule for the eight-node strain field.
The edit debris threshold takes precedence. Entry still removes nothing.

The mass term supports rigid modes of a free component. Compare
[Courtecuisse et al., §§3.1–3.2](https://orbilu.uni.lu/bitstream/10993/15809/1/media2013.pdf),
[SOFA implicit Euler](https://sofa-framework.github.io/doc/components/odesolver/backward/eulerimplicitsolver/),
[SOFA Hex8 rotations](https://github.com/sofa-framework/sofa/blob/master/Sofa/Component/SolidMechanics/FEM/Elastic/src/sofa/component/solidmechanics/fem/elastic/HexahedronFEMForceField.inl)
and [Vega FEM's sparse integrator](https://github.com/FabienPean/VegaFEM/blob/main/libraries/integratorSparse/implicitBackwardEulerSparse.cpp).
P3c keeps the local corotational tangent, mass and Prony history and
splits the gravity kick equally around an unconstrained drift. A 25 ms
backward Euler drift alone would fall 61.29 mm in four ticks. Pressure
uses the existing penalty, with paired shape functions in one PCG for
two components in the same soft region. Sliding uses the attachment
coefficient (ASSUMED 0.5, tested at 0 and 0.5). The sampled sweep is
also evaluated on the solved motion before advancing the state.
A newly struck plane outside the prediction adds a row and retries
the solve. Other rejected trials bisect the time interval. Exhausting
six subdivisions reports failure, with no guarantee of completing
that interval. This remains a qualification limit.

The first lift read 44.90 mN. The springs and the jaw surfaces were
pushing against each other. Free-piece jaw travel now stops at the
measured patch width plus the two tip radii, and grip load includes
the same hand’s pressure on that component. Extraction respects the
same material bonds as detachment and still requires full exit. The
64 mm³ lift refused extraction inside, then took exactly 4096 samples
when the bottom reached 20.468 mm (exterior at 16 mm). A material
cut in flight left two 32 mm³ children on the same ballistic path.
A 4 mm blade through a separate 6 × 2 × 2 mm free coupon left two
components of 704 and 754 samples with 78 removed, all ticks converged.
These are synthetic fixtures. [Two hidden attempts](rehearsal-performance.md#free-deformable-pieces-p3c-december-20)
freed zero resolved brain elements. The ordinary-control demonstration
remains **FAIL**. The [mixed runs](rehearsal-performance.md#p3c-promotion-gate)
also failed the time and convergence gates. Neither ordinary mixed
run stayed free of mobile dura, so no comparison without any mobile
soft component is available.

#### Released instruments and coupled impact (P3b)

**P3b2, December 20.** New worlds use `bodySoftRevision=1` (one-way
support by retained anatomy). The unchanged prepared drop slept after
0.1 s with 1.67e-12 mm depth. Cut cube, entry cube and fleck fell 1, 1
and 3 mm. The prepared CUSA press differed from the full solve by at
most 9.36e-7 and 4.51e-8 relative for contact 1 and 4 (limit 1e-6).
The new [edge test](../tests/test_physics_contact.py) recovered within
0.30 mm per tick under continued steering, then travelled 0.25 mm per
tick with zero force. A backed sphere stopped the second tip short of
the soft block and stopped a blade before it removed any material.
Both 400-tick grasps survived. Comparing the instrument neighbourhood
cache with the original scan gave equal snapshots throughout three
18-tick drops at the recorded app poses, including a restore.

Hidden 120 s mixed runs at 1440 × 900 without release (same harness,
different gesture timing) gave 39.992 ticks/s, p95 17.96 ms, worst active
10 s 39.6 ticks/s on revision 1 and 39.986, 21.53 ms, 39.3 on the
`b7a1894e` export. Load 4.75 to 5.00 and 4.74 to 6.93 respectively,
swap 911 MiB throughout, neither backlog growing.

With three releases, 1440 × 900 and 1050 × 720 held 40.008 and 39.999
ticks/s overall without growing backlog. The 39.6 ticks/s window gate
still **FAILS**. Worst 10 s 18.7 (fluid exchange) and 38.6 (first cut
after Reset). Tick p95 35.86 and 25.80 ms. Load 7.80 to 12.64 and 10.86
to 8.34, swap 911 to 911 and 911 to 903 MiB. The released pair and
loaded hold were visible. Black cut margins remain. On a separate
4,563-tick replay, caching recent grid queries and nearby shape pairs
preserved the final bytes. The most expensive 400 ticks with a released
instrument took 6.16 s of compute, down from 12.59 s (load 7 to 8).

The coupled block tests explicitly declare revisions 2 and 3. The six earlier
failures and timings below describe that experimental law, selected on
fresh Sandbox starts by `RESECTIONLAB_NATIVE_BODY_SOFT=2`.

For diagnosis, run [native_tick_trace.py](../scripts/native_tick_trace.py)
with `RECORDING --replay --contact-history FIRST LAST --out REPORT.json`.
Tick numbers are inclusive. Each region records rebuilds, body and tissue
forces, changed row indices and gaps, friction on inactive rows, and CG
residuals by round, including trials. The [held cut](rehearsal-performance.md#held-cut-contact-diagnosis-s15-december-20)
also uses each round's active rows, component CG coefficients and tool
origins (hand, placed id, cell, sub-sample or −1 for merged, interior).
`removedBits` lists the cell and newly cleared mask on this tick. Use a
separate run for budgets.
The [trace test](../tests/test_physics_gravity.py) checks unchanged state.

* Intact scalp, suction, revision 2. A five-tick replay after release
  reproduced the final bytes. Tick 2 had 2,946 candidate rows on 548
  elements, just three loaded. CG ended at 5.36e-9 but 24 rounds and 485
  iterations left 0.00863 mm complementarity error and a 1.278 N force
  imbalance. Of 6,269 body row changes none was within the roundoff band.
  At tick 5 the instrument had 478 scalp rows. Nine loose bodies supplied
  all 1,225 dura rows (2,587 elements, 24 rounds, 3,682 iterations,
  1,853 ms CG), two more all 1,167 brain rows. Full scans cost 30 ms
  of 3,160 ms. Activation of fragments amplified a failed impact.
* Exposed cortex, forceps, revision 2. All 24 ticks after release ended
  on the recorded bytes. The rigid stall and sleep alternated with wake
  until tick 18, when no brain pressure rows opposed the fall. Tick 19
  converged on 393 elements and 1,227 rows (17 rounds, 385 iterations),
  yet 0.0108 N drag remained on inactive rows. Tick 22 converged too
  (16 rounds, 481 iterations), with 51.28 mm peak nodal motion from
  rest and 0.424 mm overlap at loaded points. The linearized sample
  gaps did not constrain the swept rotating shape. Active tissue had
  no backing collider. Hard and soft support were solved separately.
  Tick 24 took 551 ms, including 249 ms in rigid collision.
* These timings include tracing (load 7.22 to 6.88, swap 903 MiB).
  A sleeping sphere still processed 1,632 rows, but with zero CG steps
  and no rebuild. In a split block at 200 Hz two regions independently
  slowed the sphere by 88.32 mm/s combined vs 46.71 on one block.
  A hard stop left the single block with the same load despite 0.241 mm
  less approach. Without projection the Ogden fixture rebounded at
  1,392 mm/s from 100 mm/s. These are failed experimental checks.
* `4c1647b9`, ticks 4583–4864, reproduced its recorded digest. Dura
  took 72,568 iterations in 2,345 rounds and 5.66 s of CG (load
  10.79 to 10.69, swap 903 MiB). Of 168,631 active changes, 167,842
  came from anatomy and none from bodies. Thin stiff layers are costly
  in both cases. This recording has no free-body mass block.

**P3b2 experimental revision 3.** The first attempt left the entire
undeformed collider behind the pressure solve. That stopped indentation
(0 vs 0.357 mm) and carried part of the weight (tissue 0.00596 vs
0.01961 N). The second uses exposed sample centres displaced by Hex8
with backing points half a sub-sample pitch inside (ASSUMED). For a
sweep beyond the row margin only the first tangent per solid proposes
pressure. The first loaded linear region uses the body's inertia once.
Friction is rechecked against the active pressures. Unconverged or
inverted impact trials are discarded before commit and counted in
`rigid.contacts().rejectedImpacts`. Detached cells, unprojected paths,
hand sweeps and rejected trials use one-way support. Hard and soft
contact still lack a common impulse solve. The second attempt passes
the four [block checks](../tests/test_physics_gravity.py) at their
original tolerances, including the Hertz results in row e below.

Revision 3 **FAIL** on the prepared head. Hidden 40 Hz drops, p95
tick ms in flight / contact / asleep (25 ms gate). Dashes mean no
such ticks. Depth is overlap at the last recorded tick, checked against
deformed active samples and retained material. Motion is displacement
at the strongest pressure row, including gravity. A gap counts as zero
depth. Load is the one-minute average at start and end, swap 903 MiB.

| Start and tool | Ticks per phase | p95 ms | End soft / hard mm | Motion mm | Load |
| --- | --- | --- | --- | --- | --- |
| Exposed suction | 1 / 1 / 203 | 3.4 / 38.1 / 1.9 | 0 / 0 | 0 | 7.68–7.23 |
| Exposed forceps | 1 / 1 / 204 | 1.5 / 30.0 / 1.8 | 0 / 0 | 0 | 7.63–7.33 |
| Exposed drill | 1 / 1 / 204 | 3.5 / 22.1 / 2.4 | 0 / 0 | 0 | 6.86–6.57 |
| Intact suction | 1 / 22 / 21 | 2.1 / 209 / 187 | 0.125 / 0 | 0.0100 | 9.96–11.97 |
| Intact forceps | 3 / 4 / 0 | 1007 / 1280 / — | 0 / 0 | 0.00127 | 16.19–14.78 |
| Intact drill | 3 / 4 / 0 | 962 / 1889 / — | 0 / 0 | 0.00028 | 12.74–11.62 |

With [sheet 2 on the same intact drops](rehearsal-performance.md#thin-stiff-layers-d2-december-20),
suction contact p95 fell to 28.52 ms and the overlap stayed at
0.125 mm. Forceps and drill still took over one second per contact
tick at p95. All three still **FAIL**. The table above retains the
original measurements.

Each exposure rejected its pressure trials and slept on fixed support.
On scalp the suction alternated asleep and awake. The forceps and
drill slid out of view and were awake at Pause. None demonstrated
visible deformation and recovery. No broken cortex was visible at
impact or Pause. All six final snapshots matched at 1, 2, 4 and 6
workers, including permuted work and restore two ticks after release.

On continuation without input, forceps and drill reached 0.123 and
0.120 mm soft overlap before falling clear (over 200 mm of travel
within 32 and 17 ticks). In a separate diagnostic lift from the suction
snapshot, applying twice its weight against gravity for two ticks
reduced displacement at a loaded point from 0.000854 to 0.000065 mm.
On return the rigid collision report reached 0.248 mm depth. This
does not qualify visible recovery or stable support.

At both revisions 1 and 3 the other forceps picked the released
forceps up by its shank on the exposed start (181 held ticks, 8.25 mm
lift, 0.166 N). This requires steering to its **current** position.
The approach still fails overlap. Placing the second tool produced
2.818 mm before pickup.

A per-station grid cache cut the same 400 ticks from 6.16 to 3.45 s
(load 7.33 to 4.65, swap 903 MiB). Final bytes were unchanged. The
[reference scan](../src/resectionlab/reference_paths.py) is selectable
with `RESECTIONLAB_REFERENCE_PATHS=rigid-instrument-pairs`.
Four more hidden 120 s sessions each accepted two releases before Reset
and a third after the loaded cut. All sustained 40 ticks/s overall
without growing backlog. The worst active ten seconds **outside** the
held cut must sustain 39.6. Times below are seconds from session start,
swap 903 MiB. Gestures and load varied.

| Revision and size | Hz | Tick p95 ms | Held cut s | Worst outside, Hz at s | Load | Window gate |
| --- | --- | --- | --- | --- | --- | --- |
| 1, 1440 × 900 | 39.994 | 20.98 | 28.58–36.07 | 39.2 at 15.42 | 6.56–6.02 | FAIL |
| 1, 1050 × 720 | 40.004 | 20.35 | 28.29–36.19 | 39.6 at 59.23 | 6.21–6.34 | PASS |
| 3, 1440 × 900 | 40.003 | 23.19 | 28.54–36.51 | 38.5 at 90.64 | 15.24–14.50 | FAIL |
| 3, 1050 × 720 | 40.012 | 31.22 | 30.84–38.81 | 29.6 at 20.03 | 20.26–12.39 | FAIL |

**Original P3b measurements (coupled revision 2).**
Frozen separately from A–E in [rigid](../tests/test_physics_rigid.py) and
[gravity](../tests/test_physics_gravity.py) (`-k p3b`). Parts are additive
solid envelopes. Alloy assignment, hollow and composite envelopes, overlap,
friction 0.4 and inelastic impact (e = 0) are ASSUMED. Use
[Ti-6Al-4V ELI](https://www.azom.com/article.aspx?ArticleID=9365) at 4430 kg/m³
for motor and ultrasonic handpieces and
[316LVM](https://www.alleima.com/contentassets/289240b10b1244309cdf4d5ea0a5d04a/datasheet-alleima-316lvm-en-v2025-05-09-0638-version-1.pdf/download#page=2)
at 8000 kg/m³ elsewhere. Instrument masses have not been measured.

| Check | Gate | Status |
| --- | --- | --- |
| a. Mass, centre, tensor | relative 1e-9 | PASS. Capsule and box errors ≤2.32e-16. Oblique parallel-axis test passed. |
| b–c. Drop, throw and release twist | 1% at release and 100 ms, camera invariant | PASS. Drop 49.03325 mm, 0.980665 m/s. Relative error ≤1.30e-14 for flight, ≤2.13e-16 for release, zero angular momentum drift. Both camera rows agree. |
| d. Normal impact, both ends | 0 crossings, ≤0.1 mm, energy and momentum 1%, sleep | PASS on the fixtures. 18 drops, ≤9e-16 mm, zero rebound and zero relative error in the two-body momentum check. |
| e. Sphere on Hex8 | Hertz depth and duration 20%, dt/2 and h/2 5%, impulse and weight 1%, overlap ≤0.1 mm | PASS on the block. 0.306 vs 0.357 mm, 9.8 vs 10.50 ms, refinement ≤2.4%, impulse error <1e-10%, 0.0196133 N, 0.002423 mm asleep |
| Loaded fragment on soft support | cut 1 ±0.1 mm, entry 1 ±0.01 mm, fleck 3 ±0.01 mm | FAIL. 1.567031, 1.567029 and 3.137345 mm on deforming support. |
| Prepared head, dropped bone cell | depth ≤0.1 mm, asleep | FAIL. The cell drifted sideways off the scalp patch and fell clear. Height error 842.893 mm after 1 s. |
| Prepared CUSA press, contact 1 and 4 | converged, displacement difference ≤1e-6 relative | FAIL. Both solves exhausted 24 rounds at index 39 with eight detached bodies. Differences 7.62e-4 and 2.43e-3. |
| Prepared CUSA release at the standoff, native diagnostic | stable contact | FAIL. 0.957 mm overlap and >19 kN spurious force on step 7 at 40 Hz. The earlier midpoint step also stalled and reached 4.98 mm overlap. These diagnostics preceded the joint line search. The final app still shows excessive penetration. |
| f. Held strike | velocity and reaction 1% | PASS. 10 mm/s and −0.008 N exactly. Squeeze stops at x = 5.1 mm with 10 N and 5 mm spring offset. |
| g. Persistence | exact restore, pause, reset and six old replays | PASS. No drift over 40 paused steps. Both exchanges and a 9 mm excursion keep the id. Restore, Resume, Reset and all six digests match exactly, 31,686 replay ticks. At load 3.46–4.11 and swap 919 MiB, 252.44 ticks/s, p95 14.445 ms, 442 over 25 ms. |
| Native app release | zero Python calls in a tick | PASS. Release at tick 123 of 129 exposed and tick 124 of 243 intact. Both counters zero. |
| Two 120 s mixed windows | 40 Hz, p95 ≤25 ms | FAIL. 6.24 and 6.08 Hz, p95 311 and 317 ms. Both include three accepted releases, cutting and a retained retractor. |

The mixed checks count active time in the first 120 wall seconds, excluding
Reset. Both runs reset after the initial pair of releases at 2.93–2.95 s.
Thus those two bodies were absent during the slow cuts and holds. The
third releases occurred at 108.1 and 119.0 s. The 1440 × 900 driver drained a tool change until 155.5 s and the
1050 × 720 driver ended at 120.1 s. Worst active ten seconds gave 1.7
and 3.1 ticks/s despite 41.8 and 52.2 completed frames/s. Load 10.88
to 7.74 and 6.77 to 7.50, swap 919 MiB throughout. Both runs have
stale frames and growing backlog. The withdrawn hand's off-screen release
lacked a visible mesh response in both. Cuts removed 568 and 546
sub-samples before the hold and 35 and 39 with the retractor loaded.
The larger run irrigated 2 mm³ and aspirated zero. The smaller run
did not reach irrigation. Neither qualified the full mixed programme.

The hidden intact suction drop froze at tick 263 through Pause and
resumed at 264. Its six contact ticks had median 1626 ms (load 4.02
to 4.16, swap 919 MiB) and it had not slept at Reset. On the prepared
exposure, the drill fell along a probed bone approach, slept and moved
when struck. The same id persisted through a partial A–B–A excursion.
Peak hard overlap in this run was 0.124 mm. The forceps failed to pick
up the drill (`heldBody=0`). A stationary forceps drop showed severe
distortion with 1.439 mm soft and 2.914 mm hard overlap. A moving
throw reached sleep after one stall without establishing a cortical
response. The prepared head fails the impact gate. A unified
hard and soft contact solve and an approach that admits the shank
between the jaws remain open.

#### Q5 evidence amendment, December 15

The [manifest](../manifests/physics-reference-cases-v1.json) records the source tables and locators in
`q5EvidenceDec15`. The new readings supersede the earlier access notes below. The 24 frozen rows keep
their counts, splits and tolerances. The three comparisons below are outside those counts pending a
separate freeze. No parameters changed.

**A2b.** [Figure 2](https://journals.plos.org/plosone/article/figure/image?size=large&id=10.1371/journal.pone.0247346.g002)
prints the porcine peak means and SDs for 20 punctures per needle type. Cutting means span 0.23–0.42 N,
pencil points 0.66–1.00 N and the open end reaches 1.63 ± 0.23 N. The [objective experiment](https://doi.org/10.1371/journal.pone.0247346)
used pinned 40 mm squares. Neither the exact tip dimensions nor the support aperture can be recovered.
The reported 125–485 µm thickness range excludes the 0.68 mm human proxy. Q1's through-sheet peak
changed by 24% and 567% under dt/2 and h/2. Q2's backed stroke peak changed by 78.86% under dt/2
and the finer mesh failed to converge. Neither qualifies as a first evaluation.

**A4a.** [Table 2, p. 2132](https://www.academia.edu/18980905/The_mechanical_properties_of_cranial_bone_The_effect_of_loading_rate_and_cranial_sampling_position)
gives means and SDs for nine site and rate groups, 60 of 63 beams after slip exclusions. The manifest
records peak load, shear-corrected modulus, rupture stress, work per volume and strain rate. One frontal
trace at 2.5 m/s went off scale for rupture stress and work density. Table 3 groups thickness by skull.
The simulator lacks elastic bending and the paired geometry needed to compare force and work.

**A4b.** The [beam preparation and results](https://pmc.ncbi.nlm.nih.gov/articles/PMC8167104/)
give width b = 10 mm, span L = 13 mm and pooled temporal thickness t = 4.34 mm. With σ = 98 N/mm²,
2σbt²/(3L) gives 946.61 N against the 2.5 m/s temporal median 638 N (IQR 519 N, n = 14).
This +48.37% difference is a consistency check only. The strength is the same study's all-site
median at 2.5 m/s, and the thickness pools all three rates. The held-out label conveys no independence here.

**E4b.** [Table 1 and Results, p. 1229](https://www.academia.edu/105694790/Comparison_of_ultrasonic_energy_bipolar_thermal_energy_and_vascular_clips_for_the_hemostasis_of_small_medium_and_large_sized_arteries)
give the three EBVS means and comparison p-values. Neither group SDs nor individual pressures are printed.
Table 2 concerns thermal spread. The two historical evaluations stand.

| Separate comparison | Verified reference | Simulator response |
| --- | --- | --- |
| [E-Caiman-OD1-2](https://pmc.ncbi.nlm.nih.gov/articles/PMC4029388/), Table 1 | Bovine uterine arteries, 1–2 mm outer diameter (OD), mean OD 1.9 ± 0.3 mm, n = 85. Peak at wall leak or seal burst 1015 ± 536 mmHg | First evaluation at full seal, 419.1 mmHg (−595.9 mmHg, **−58.7%**) |
| [D-temporal-climb-20deg](https://pmc.ncbi.nlm.nih.gov/articles/PMC3761064/), Table A1 | Human temporal cortex, 5 mm fluted burr, 20° to surface, 80,000 rpm, 2 mm/s, 1 mm depth. Mean resultant after full engagement 1.01 ± 0.294 N over eight trials | NOT MEASURED. Axial peak thrust cannot supply the mean resultant. Irrigation flow is unspecified |
| [D-flood-grinding-stroke5](https://pmc.ncbi.nlm.nih.gov/articles/PMC4108487/), Figs. 3–4 and Results | Bovine cortex under 22 °C flood, five 100 µm strokes. Higher of two sensors 530 µm below the initial surface at 5 Hz, shifted to start at 20 °C. Final peak 27.8 ± 0.9 °C over four tests | NOT MEASURED. Turnaround timing is unspecified. The 30 µm final clearance and cooling require a matched run |

The Caiman 5 prototype used opposing electrodes on a 5 mm laparoscopic instrument and one feedback-controlled
Lektrafuse activation before division. The 150 W rating describes generator capacity. Delivered power and
duration for this group are unknown. The 3.9 s average belongs to the in vivo experiment. The native
`full_dose_burst_mmhg(1.9)` check (build `2406f9fe`) takes the mean flattened OD as lumen diameter,
so r = 0.95 mm in P = S/r with Q3's E4a-only S = 0.0530847 N/mm. This tests a single full-seal pressure
at the mean diameter. Individual lumen radii, thermal dose and sub-millimetre cortical performance remain unknown.

#### Q2 solver and contact measurements

Q2 keeps the S5 laws as defaults. Set `world.soft.set_parameters({'lawRevision': 4})` and
`world.contact.set_parameters({'lawRevision': 3})` before declaring a field to exercise both changes.
The soft revisions are cumulative. Revision 2 checks the rotation, 3 adds material failure, and 4 adds
coupled interfaces and the exact solution for an unloaded clamped component. They write soft archive 10.
Contact laws 2 and 3 write contact archive 3. The loaders continue soft 9 and contact 2 under their original
laws, including their original archive bytes. Earlier supported versions retain their existing migrations.
The runner selects revisions by fixture. Cubes and indentation use soft 2. The tensile strips
and needle use soft 3, and the layered fixtures and bridge use soft 4. Indentation and the probes
use contact 3. Results under `testcases/outputs/sandbox-20261214/q2/results/` are from the matching native
receipts. Native builds were checked against the 44 sources of each revision. Group A cubes,
strips, bending and group B used `1f72d94f` at `b6117ae9`. Indentation and the needle used
`9654c966` at `ebb9f34a`. The coupled probes used `fc77f4f6` at `f4ff567d` after the display
distance changes. There is no change to material parameters, gates or splits.

**Rotation and failure.** A fully gripped single Hex8 stayed planar through 20% extension. On the
29 × 12 × 2 dura strip at 0.34 mm, the lagged solve displaced the mid-plane by 0.0259 mm at 6.75%
nominal extension and 0.705 mm at 7.59%. Repeating the lagged solve eight times per increment made
the instability earlier (0.808 mm by 5.9%). The scalp's original 14.7% warning also counted ordinary
symmetric thinning. The runner now measures the intact mid-plane. Above a polar chord of 0.001
(about 0.057°, spurious axial strain at most 5 × 10⁻⁷), the same Hex8 solve relinearizes with the
positive tensile spin tangent. Twelve corrections are allowed, then the step is flagged. The
`rotationIterations` counter includes trials. Velocity, Prony history and injury advance once.
On the one-element control there were no corrections. The corrected strip stays within 0.005 mm
through 11% in the independent pull test and gives identical digests across worker counts and restore.
The cube results still require the nonlinear constitutive law.

After a converged solve, a connected zone above the material's tensile limit nucleates at its peak.
One section normal to the dominant tensile axis advances per tick, each element opening on its
principal plane. The grid clears the affected sub-samples and records tear cause 8 without a hand.
Redistribution determines subsequent failure. There is no cell-count cap. Grips ignore virtual copies
across a crack. In a uniform 8 × 2 × 2 strip exactly four elements split, unloading the grip below
1% on the next step with no further tear. In a reduced gauge the 2 mm neck narrowed by 15.2%
against 5.6% at a 6 mm shoulder. At 21.3% nominal strain the local maximum reached 34.037%
against a 34% threshold. Four cells opened in one section of the gauge and the grip unloaded.
The narrowing is elastic. This is a local initiation criterion with a lattice front,
without a calibrated fracture energy or regularized damage length.

**Tool contact.** See also the [S10 patch comparison](#s10-contact-qualification-december-16).
No indentation run reached the 16,384-row budget. The closest-point law could
keep loading oblique rim samples while the face moved down. At 1 mm punch depth on 1 mm elements the
lowest node reached −1.645 mm in the diagnostic. The first change, moving quadrature to actual
exposed sub-sample faces and integrating their areas, still gave a 43.42% refinement change.
Projecting the profile along the normal on aligned faces reduced the overshoot to −1.086 mm.
Oblique faces keep closest-point contact. Areas add when rows merge. All 18 runs settled and
converged. A diagnostic on a full instrument also found a reversed handle segment 194 mm away
that shared the face footprint. Projecting its plane through the tissue on tick 315 produced a
spurious 164 mm displacement. Contact revision 3 bounds that projection at the proximal end.
The same step then converged in two corrections at 0.801 mm. Forces in mN and absolute changes from the preceding mesh follow.

| Tool | Depth (mm) | Analytic | Sandbox 2 mm | 1 mm | 0.5 mm | 2 → 1 | 1 → 0.5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| flat | 0.25 | 1.3204 | 1.5771 | 1.3773 | 1.2891 | 12.67% | 6.40% |
| flat | 0.5 | 2.6409 | 3.0815 | 2.6625 | 2.4712 | 13.60% | 7.19% |
| flat | 1 | 5.2827 | 5.8589 | 4.9236 | 4.4846 | 15.96% | 8.92% |
| sphere | 0.25 | 0.3119 | 0.3500 | 0.3393 | 0.3007 | 3.05% | 11.37% |
| sphere | 0.5 | 0.8818 | 0.9089 | 0.9198 | 0.7552 | 1.20% | 17.90% |
| sphere | 1 | 2.4930 | 2.4405 | 2.0856 | 1.7536 | 14.54% | 15.92% |

No mesh pair passes 5% across depths and tools. Some forces cross the analytic value, then move
farther away. The 2 mm Sandbox uncertainty remains unresolved. A segment contact integral with
moving overlap or a local `cellsPerElement` refinement study in the same family is still needed.
The analytic column uses the depth achieved on the 2 mm mesh. Driver compliance changes
the analytic value by less than 0.1% across meshes. The finite box and finite strains also
affect comparison with half-space theory. No local refinement was enabled.

**Soft interfaces.** On initially adjacent active faces use one midpoint per intact cell face or
one per surviving opposing sub-sample pair. The higher instantaneous modulus supplies a predicted
obstacle for unilateral, frictionless rows. Their reactions return as opposite point loads in the
same tick. For contrasts below 1,000 to 1, relax the force by the stiffer share of the two moduli
until the maximum change is at most 10⁻¹⁰ N plus 0.001 times the peak row force (12 sweeps or
flag non-convergence). Larger contrasts use one prediction and correction. `layerResidualMm`
reports the actual change of the predicted normal displacement. These are paired rest faces,
so sliding into a new neighbour and contact between initially distant regions remain open.

Two 4 × 4 × 2 mm blocks at ν = 0 compressed by 0.1 mm gave 0.399005 mN against 0.400000
at 1 kPa each (three sweeps), and 0.796020 against 0.799989 at 70 MPa on 1 kPa (one sweep).
The largest penetration was 0.000497 mm and the largest splitting error 0.00000143 mm.
Separation gave zero transmitted force. The check also compares a restored, permuted run.
Vessel cells remain static. A deformable inclusion needs sourced wall moduli by vessel class,
calibre and wall thickness, a wall mask distinct from lumen, and a declared mapping into the
brain region's per-label moduli and tied nodes. Pressure and prestress need separate declarations.
The manifest supplies no measured wall stiffness for these vessels.

**Bridges and scalpel.** Amendment `q2GripsDec14` applies the prescribed displacement to the
ends of the two 10 mm bridges, with independent pins for free lateral contraction. The old
soft blocks caused the 2.36% excess. A severed clamp with exactly zero free right-hand side
could inherit a 2.37 × 10⁻¹⁵² N residual from projected history. Squaring it in CG lost precision.
The solver now checks every entry before taking the exact zero free solution on such a component.
At 40 and 80 Hz and 0.5 and 0.25 mm the forces were 3.6 N, 1.8 N and effectively zero, with
less than 0.000001 N from the first step after severing. Both the instantaneous grid cut and
the separate blade stroke pass. B2 gates the drawn scalpel at 30° and 45°. The literal wedge
remains a reported non-gating failure.

**Calibration strips.** The dura first tore at tick 114, 11.070% principal strain, and the scalp
at tick 198, 18.318%. Each began with eight cells. Maximum pre-tear mid-plane motion was
0.00172 mm and below 10⁻⁷ mm respectively. The strips used 23 and 4 extra rotation solves
over their whole runs. The post-tear stresses fell below 0.000001 MPa.

| Strip | Modulus vs reference, MPa | Strength vs reference, MPa | Gauge strain at peak vs reference | Largest change under dt/2, h/2, both |
| --- | ---: | ---: | ---: | ---: |
| Dura | 68.93 vs 70 | 7.013 vs 7 (+0.19%) | 10.17% vs 11% | 0.19%, 9.19%, 10.09% |
| Scalp | 22.23 vs 22.5 | 3.945 vs 3.2 (+23.27%) | 17.71% vs 18.3% | 0.001%, 1.77%, 1.77% |

The dura meets the baseline material limits, but the finer mesh gives 6.368 MPa at 9.25%
gauge strain. The 5% invariance requirement fails. The current pointwise threshold and rectangular
gripped gauge need a localization study, including the measured gauge geometry. The scalp meets
the strain and refinement limits but the linear law is too strong at that strain. Neither strength
was fitted. The status tests run the refinements for both strips.

**Puncture.** The assumed 10 mm aperture now contains 5.44 mm of base-fixed deformable brain.
A brain reaction persists after the sheet loses contact, so the 4 mm stroke peak is reported
separately from the first brain-only reaction. For 27G the stroke peak was 2.857 N and the
maximum normal interface load 22.32 mN. At half the timestep these fell to 0.604 N and
6.94 mN. The 25G and 27G half-mesh runs flagged 14 and 27 unconverged ticks. Their logged
peaks (20.87 and 23.25 N) are invalid. The scalp swap also failed to converge on 18 ticks. The first rupture on the baseline 27G and 25G occurred
before a positive hand reaction was reported. Event depths classify by the tip position and cannot
identify a rupturing layer once failure can occur away from a tool. These are diagnostic runs.
The porcine fixture, missing tip geometry and missing per-needle means still prevent qualification.

**Needle and stack.** The 2 mm/s needle reached 10 mm and returned. The 3.065 mN peak
cannot qualify a curve with 243 failed ticks out of 420. Runs with 80% and 120% of the modulus and
double diameter had 148, 158 and 156 failed ticks out of 210. At 10 mm/s, 76 of 84 ticks failed.
The 80 Hz insertion at 2 mm/s also failed on 283 of 420 ticks. The manifest asks for elements no larger
than 0.125 mm, four times finer than the diagnostic baseline. There is no qualifying
human reference. Probe runs resumed at complete tick boundaries after verifying the
restored snapshot byte for byte. The needle used two workers before the pause and four
after it. The merged result uses the completed `--fast --cases A1d` run. The 0.2 mm/s
run reached 6.53 mm (1,406 of 4,200 ticks, 486 unconverged) and the 0.25 mm mesh reached
3.95 mm (89 of 210 insertion ticks, 59 unconverged) before the time limit. Both are partial
diagnostics. No peak or refinement value is inferred from them.

In A5 the 2 mm flat probe alternated between losing contact and pushing against the
200 N driver limit. The maximum recorded depth was 4.057 mm in the scalp, with 166 of
380 ticks unconverged. The commanded stroke was 9 mm of the frozen 25 mm and the lateral
extent was 20 mm of 60 mm, matching the earlier diagnostic. The 256 active dura and
brain interface rows carried zero force because the probe never reached the skull.
A missing bone peak cannot support the attribution check. The probe driver and contact
need a joint equilibrium solve or a smaller-step study before interpreting these traces.

**Replay cost.** Whole native tick p50/p95 in ms, including publication, with the one-minute
load average in parentheses. The cut has 1,397 ticks and the 1440-a programme has 5,579.
The S5 build and the final Q2 build under the original laws give identical digests. Both workloads
used five alternating pairs of runs of the two builds, with load ranges shown. The combined
revision also used five replays per workload. Each intermediate revision used one replay per workload. Each law can change subsequent motion and cuts,
so differences between rows include those effects. Iterations sum the largest per-component
CG count in each reported round over regions and ticks. They exclude any unreported trial
rounds. The two default builds agree on every tick's iteration sequence in both workloads.

| Laws | Cut | Programme | CG iterations | Extra rotation solves | Failed ticks |
| --- | ---: | ---: | ---: | ---: | ---: |
| S5 | 5.06/13.94 (4.30–4.89) | 8.69/23.14 (4.36–5.93) | 13,191 / 89,540 | 0 / 0 | 0 / 0 |
| Q2 with S5 defaults | 4.98/13.97 (4.33–4.85) | 8.59/22.93 (4.72–7.68) | 13,191 / 89,540 | 0 / 0 | 0 / 0 |
| Soft 2 | 5.08/23.99 (3.11) | 7.19/38.48 (3.70) | 22,324 / 85,547 | 527 / 1681 | 2 / 8 |
| Soft 2 + contact 3 | 4.47/97.31 (6.29) | 12.53/55.16 (4.96) | 68,538 / 243,421 | 1639 / 3964 | 50 / 72 |
| Soft 3 + contact 3 | 4.48/130.07 (5.16) | 10.78/76.01 (4.68) | 158,672 / 181,377 | 4212 / 4100 | 279 / 97 |
| Soft 4 + contact 3 | 17.61/81.80 (5.52) | 11.06/69.02 (5.74) | 112,376 / 213,881 | 1506 / 3505 | 34 / 77 |

The last three columns give cut / programme counts. An earlier unpaired programme comparison
gave 8.99/25.48 ms (load 6.67) and 9.26/26.27 ms (5.76). The 0.038 ms cut p95 increase on the
default path is smaller than the spread within either build. The new laws **fail** the time budget. Even without a rotation correction the coupled
cut solves against layer rows. The cut has coupled faces on all 1,397 ticks and the programme
on 1,467. In the median-p95 replay, 430 and 1,263 ticks needed rotation corrections.
The cut's largest interface penetration was 0.0229 mm.
In a failed CUSA step the brain's maximum displacement reached 29.7 mm. These trajectories
are reproducibility and timing evidence only. They should not be used for force prediction.

The separate interface solve predicts the stiff side then applies the returned load. A fresh
unilateral set on the soft side can require several contact rounds even at an almost stationary
hold. Candidates for follow-up include starting from the previous active set, testing rest
under paired loads and using a line search for rotations near inversion. The reference
law remains the default. Opt-in replay copies were made with the matching `9654c966` build.
Long runs were split at complete tick boundaries using the native trace runner's restore path.
Each resumed world had to reserialize to identical bytes. Timing covers tick calls and excludes
checkpoint I/O. The load value is the one reported at completion. The opt-in cut and
programme were also replayed with restore at tick 751, two workers and permuted tasks.
Both final digests matched.

**Regression checks.** The seven requested suites on the rebuilt `f4ff567d` physics sources
gave 190 passes, 6 skips and 6 failures. Each failure also reproduced on the S5 sources
(`ac780b96`). They concern the prepared press against a fresh solve, the tool tear threshold,
and four incision depth checks (0° at 17 N/mm, 60° at 2.79 N/mm and 120° at both values).
The new tensile, interface, contact projection and fixture tests passed. No tolerance changed.

#### Q2 replay baselines

The original cut (S3 recording used by S4) and S5 programme archives are untouched.
Copies in `testcases/outputs/sandbox-20261214/q2/recordings/` retain the command logs and
history. Restore the original baseline, enable soft law 4 and contact law 3, then snapshot
the baseline again. The native trace runner’s `--rebaseline` records the expectation only
in the copy. The law declarations change archive bytes and the new forces change motion,
damage, detachment and rigid bodies. The verification build was `9654c966` at `ebb9f34a`.
The history writer records the shared checkout’s HEAD and dirty flag at run completion.
The isolated build matched all 44 committed native source hashes even during concurrent edits.

| Recording | S5 SHA-256 | Q2 opt-in SHA-256 |
| --- | --- | --- |
| workload | `1179844a9f144b2befb23ef18c4de3703e42bc07091e8712356dbb5a314c12ba` | `9a1b885ce8d7a1464cfb70b8cf8296e0bbc6b5942f0b89ec41e6c3a589876c4b` |
| t1440-a | `91f218986b1423808891c75179419d97d682e8cf6426095f41433a5e593cccdd` | `a7f3923c9b95f5b8de957a480fae50e3622cadf92583210fc88fcec56b8aa306` |
| t1440-b | `7dd14fe15275ee77637adcf8bb505eec2d6ac312d932ebece15361d29b5c7de5` | `368cb2891fa20091ad5ec304de997d1bb99427ba63748d2866e210a17e096d55` |
| t1050-a | `d510c8a6eab2cd000a3e8c3d83e47e66675abd3277635a9e9fc31d4e4b5855fa` | `9d65d7d813c8e177095632ae4e22fd17d75a67640076672528d931d7cb1e1c9a` |
| t1050-b | `83920972c350a07f8b683166b95641333db6dab12674a0ffcf78c5543c90c3e0` | `06785696f2909ba847a6b67c3230ceed452ad40058328f1326e501da777f84c6` |

With the original laws, the cut and both A runs reproduce S5 exactly. For both B runs,
only the fluid section differs. The S5 build reproduced their recorded expectations. A
diagnostic build of S5 with only the two fluid files from `5b1cf971` reproduced the full Q2
default digests below, isolating the difference to intervening fluid work. No fluid
baseline was changed by Q2. These builds predate the F4 displacement work.

- t1440-b `107b093b5d113c35317d60c8c3da3dd4ef78e6eb56301311b0c2d54d8af096fa`
- t1050-b `eeacca305d12bf030527fadee8b1a5545e6caddb659c1d067fad40d646763c91`

#### S15 solver qualification (December 20)

**Keep solver 1.** The [synchronous factor trial](rehearsal-performance.md#held-cut-contact-diagnosis-s15-december-20)
passed the one-tick comparisons from identical states. In independent
replays of `4c1647b9` at four workers the removal masks first differed
at tick 4615. Maximum displacement differences on like node lattices
reached 2.32 mm in dura and 1.24 mm in brain. The right hand's soft
reaction differed by up to 7.41 N. Both limits are 1e-6 in these units.
The brain node lattices differed on 1,688 ticks. Removal counts differed
on 288 ticks, totalling 16,009 samples for solver 1 and 16,209 for 4.
The lower iteration count on brain came on a different cut trajectory.
The other five recordings kept the same removal masks and node
lattices. Their every-tick maxima were 2.07e-7 mm and 1.80e-10 N
(rounded up), including nodal displacement, contact forces and both
hands' soft reactions. All six solver-4 final archives matched byte
for byte at 1, 2, 4 and 6 workers. Restore was at one quarter, half
and two thirds respectively for 1, 2 and 6, with reversed task order
for 2 and 6. The four-worker reference ran without restore.

With `scripts/physics_reference.py --fast` at `--solver-revision 1` and
`4`, all 17 rows agreed exactly except elapsed seconds. So did the
additional `--fast --cases B1,B2` and refined `--cases A2a,A3` runs.
Dura still fails refinement. Output for 4 goes in `solver-4/`.
The native trace at revision 4 counted zero Python
calls on the tick thread in 242 ticks. These checks do not qualify the
changed trajectory.

#### S11 solver qualification (December 18)

**Decision — keep solver revision 1.** [S11](rehearsal-performance.md#over-budget-ticks-s11-december-18)
introduces a separate linear solver revision, with the same material and contact
surfaces. Its deterministic replay and small algebraic residuals coexist with
a changed cut trajectory, increased penetration and a failed blade bridge.
This disqualifies revision 3 independently of timing.

Run `scripts/physics_reference.py --solver-revision 3` for output under
`solver-3/`. Run with 1 for the paired original. Both used build `9ec37d3c`
with the frozen surfaces. B1, B2 and IND ran in full. A1d, A2b and A5 use the
abbreviated `--fast` diagnostic protocol. One A5 run remained incomplete.
The local receipts and paired test driver are in `testcases/outputs/sandbox-20261214/s11/`.

**Indentation.** Each entry applies to both solvers at the displayed precision.
Signed force errors are percentages against `2aE*d` for the flat punch and
`(4/3)E*√R d³ᐟ²` for the Hertz sphere, with `E*` the effective modulus.
Both settle all 18 runs. Loads were 2.49 → 2.49 for 1 and 3.15 → 2.15 for 3.
The gate requires ≤5% force change at each halving.

| Tool and depth mm | Error at 2 / 1 / 0.5 mm, % | Absolute change on each halving, % | Error and change vs 1 | Refinement |
| --- | ---: | ---: | --- | --- |
| Flat 0.25 | +19.445 / +4.268 / −2.423 | 12.671 / 6.400 | equal | FAIL / FAIL |
| Flat 0.5 | +16.683 / +0.776 / −6.484 | 13.596 / 7.186 | equal | FAIL / FAIL |
| Flat 1 | +10.908 / −6.842 / −15.166 | 15.965 / 8.915 | equal | FAIL / FAIL |
| Sphere 0.25 | +12.226 / +8.798 / −3.583 | 3.052 / 11.369 | equal | PASS / FAIL |
| Sphere 0.5 | +3.073 / +4.310 / −14.382 | 1.198 / 17.899 | equal | PASS / FAIL |
| Sphere 1 | −2.106 / −16.367 / −29.696 | 14.545 / 15.917 | equal | FAIL / FAIL |

**Gate decisions.** Loads give one-minute start → end values, paired run
samples or ranges across episodes. The [per-episode tables](rehearsal-performance.md#over-budget-ticks-s11-december-18)
include the loads for every trajectory, penetration audit and speed comparison.

| Check | Revision 1 | Revision 3 | Comparison and gate | Load 1 / 3 |
| --- | --- | --- | --- | --- |
| Nodal difference ≤10⁻⁵ mm | baseline | 3.3135 mm on common sites, 2/6 inside | worse, FAIL | paired 1.63 → 3.59 at maximum |
| Hand reaction difference ≤10⁻⁶ N | baseline | 10.842 N, 5/6 inside | worse, FAIL | paired 1.63 → 3.59 at maximum |
| Unconverged ticks, true relative residual, wrong-side gap on recordings | 0, ≤10⁻⁸, 0 mm | 0, ≤10⁻⁸, 0 mm | equal at gate, PASS | 2.65–4.09 / 2.16–4.55 |
| Worst retained soft overlap ≤0.1 mm | 0.5067279 mm | 0.5368061 mm | worse, both FAIL | 3.63 / 2.92 |
| Worst stiff overlap ≤0.1 mm | 0.1638637 mm | 0.1638637 mm | equal, both FAIL | 3.63 / 2.92 |
| IND worst change | 17.899% | 17.899% | equal, both FAIL | 2.49 / 3.15 → 2.15 |
| A1d peak, unconverged ticks | 3.065 mN, 243/420 | 3.022 mN, 251/420 | more failures, both invalid, NOT MEASURED | 3.59 → 2.27 / 2.71 → 2.62 |
| A2b 27G / 25G peaks, unconverged ticks | 2.85661 / 20.87365 N, 0 / 14 | 2.85661 / 20.87364 N, 0 / 14 | equal counts, insufficient tip evidence, NOT MEASURED | 2.38 → 2.45 / 3.65 → 2.13 |
| A5 stack | 4.057 mm, 166/380 unconverged, zero interface load | incomplete | no comparison, NOT MEASURED | 2.53 → 2.42 / 3.64 → 1.16 |
| B1 prescribed cuts and blade | PASS | blade FAIL | worse, FAIL | 3.11 → 2.39 / 4.09 → 3.00 |
| B2 drawn / wedge | PASS / FAIL | PASS / FAIL | equal, wedge non-gating | 3.11 → 2.39 / 4.09 → 3.00 |
| Retractor load after relaxation, 2% | 18.18179835 mN | 18.18179806 mN | equal within band, PASS | 4.09 both |
| Resultant, moment and point–edge overlap | PASS | PASS | equal, PASS | 2.65 → 1.63 both |
| Worker and task order | identical | identical | equal, PASS in tests below | 2.65 → 1.63 both |
| Every-boundary restore and discarded tick | identical | identical | equal, PASS in three windows | 2.65 → 1.63 both |
| Focused tests | normal suite green | six forced-run failures | worse, FAIL | 2.65 → 1.63 / 1.75 → 1.41 |
| Episode p95 ≤25 ms | 5/6 inside, worst 43.56 ms | 1/6 inside, worst 61.85 ms | worse, FAIL | worst 3.47 / 3.06 |
| Worst modeled 10 s window ≥39.6 ticks/s | 1/6 inside, minimum 9.0 | 1/6 inside, minimum 0.3 | worse, FAIL | minima 3.47 / 3.06 |
| Whole app ≤8 GiB | replay RSS peak 764.1 MiB | replay RSS peak 1,060.9 MiB | replay higher, app NOT MEASURED | peaks 3.62 / 3.06 |

A5 revision 3 last reported tick 80 at 519.7 s and had not reached tick 120
of 380 after 3,059 s (load 3.64 → 1.16). The run was stopped at that point
to stay within the time box. The B1 prescribed control reads 3.6 → 1.8 N
and 6.07 × 10⁻¹¹% transmission from step three on both solvers (loads
3.11 → 2.39 / 4.09 → 3.00). The blade assertion fails under 3, so the case
is invalid despite those values. The 5 mm side press in `hold.py` after
1 s relaxation held for 20 s without yield or failed ticks on either solver.
Minimum displacement was 4.98928 mm and peak-to-peak load variation
0.000280% / 0.000267% (load 4.09 both).

**Checks.** The seven-file contact, soft, cutting, grasp, gravity, reference
and world suite passed 241 tests with six skips (load 2.65 → 1.63).
The translated sphere coupon compares nodal and hand force and moment at
10⁻¹² and reconstructs the shortest point–segment distance independently.
The schedule coupon compares 1–4 workers, alternating task order, restore
and rollback for 18 solved steps. A cut with a pending factor splits 16
elements and checks the restart. A deliberately omitted row tests enlargement.
The recording tests compare snapshot bytes after every step with and without
restore and with a discarded tick, over boundaries 320–420, 4330–4360 and
3925–3965. This coverage is windowed. Separately, each complete solver-3
replay compares four workers with reversed order on two and a midpoint restore.

`suite.sh opt` ran the six subsystem files with the environment override and
`revtest.py` selecting 3 for synthetic linear worlds. Explicit factor tests keep
their own selections. The twelve recording cases had already run in the regular
suite. **211 passed, six skipped, twelve deselected, six failed** (load 1.75 → 1.41).
The prepared press differed from a full solve by 2.693 × 10⁻⁵ against
1.0015 × 10⁻⁵ at step 49. The warm-start median was 2.05011836 × 10⁻⁵ against
2.05011776 × 10⁻⁵. The first B1 blade cut left 2.69397 N against 1.8 ± 0.018 N.
Three scalp incisions violated the 0.05 mm pass-to-pass depth allowance.
At 2.79 N/mm the depths were 4.68 → 4.08 → 6.77 mm at 0° (load 1.70) and
3.43 → 1.93 → 5.76 mm at 60° (2.70). At 17 N/mm they were
2.92 → 2.71 → 5.77 mm at 120° (2.82). The assertions and thresholds stand.

#### S10 contact qualification (December 16)

**Decision — keep revision 4 opt-in.** The mesh can carry a patch force with the correct
moment. It still fails the 5% refinement test and some analytic errors increase. The
[replay measurements](rehearsal-performance.md#over-budget-ticks-s10-december-16)
separate cost from this decision. No fixture, modulus, gate or default changed.

**Which contact.** In a native scene set `soft.contactRevision=4` or start a new episode
with `RESECTIONLAB_NATIVE_CONTACT=4`. It retains the Sandbox's centre samples. The
reference runner's `--contact-revision 4` keeps each comparison on its original surface,
bounded exposed faces (3) for the A probes and indentation, centres (1) for cutting.
It writes under `contact-4/`. Contact archive 4 stores both choices and Soft archive 13
stores the contact and solver revisions. Earlier archives retain their own formats.
Use `world.set_contact_revision(4, surface)` for a paired change on a restored start.

Group each tool's surface samples by connected element piece, nearest Hex8 corner
(largest shape weight), source cell for puncture ownership, and dominant signed normal
axis. Each patch uses area weights for the rest centroid, unit resultant normal and
mean undeformed tangent-plane gap. The solved gap adds the normal projection of
trilinear displacement at the centroid. A closed patch exerts −k times this gap
along the normal, distributed with those same shape functions. Their sum is one
and their first moment is the deformed centroid, where the opposite force acts.
The test translates all supports on an off-axis coupon and checks both balances
to 10⁻¹² against the nodal reactions, on both surfaces.

Summing the original sample stiffnesses gives k = 25 Eᵢₙₛₜ A/s in N/mm, with area A
(including s² per centre) and sample pitch s. This preserves the original compression
of a uniformly loaded footprint. Persistent planes and interior exclusion remain
per sample. Keep individual rows if the centroid crosses a cut, any normal opposes
the mean, any intercept differs from the mean by more than the existing plane
tolerance, or the centroid hides more than 0.1 mm of initial overlap. The latter
is a guard at entry. The post-step audit below tests the outcome independently.
The normal law remains frictionless. A placed retractor uses the same pressure
as a held one. Jaw springs, grasp, suction attachment, stiff and tool–tool laws
retain their own rules. There is no change to the search, region or row budget.

**Placed retractors and fixed stiff labels: a model limit (O1, December 21).** A retractor placed by G keeps loading the
tissue it displaced: held by the hand it sits at the placed pose and the hand's own soft rows load it; once the hand
takes another tool it is a kinematic obstacle at that pose, and the contact family still builds soft rows against it
every tick (`placedId`), with the holding force (5 N, assumed) as the limit at which it yields. It is not a released
tool: *Released tools do not load tissue* (body-soft revision 1) is about an instrument let go with L. What a placed
retractor cannot do is displace anything stiff. On PTNT_9458 the vessels and the tumour rim are stiff labels, fixed
anatomy with no soft rows. A retractor or a hand pressed against them stops after a fraction of a millimetre of cortex,
and the load it then carries is the stiff stop's, which a placed hold does not keep: on HEAD d4c1ec17 a blade driven in
with W carried 2.50 N against a vein and the tumour rim with the cortex 0.44 mm in, and the placed retractor afterwards
carried 2.3 mN, all the soft load there was. Whether the real vessels and rim would move under a retractor is UNKNOWN.
This is a limit of the model, not a measured property. It bears directly on retraction that changes what can be
reached: beside these labels the model allows almost none. The hand card says which (*stopped on Vein · 2.50 N*, then
*placed, resting on Vein · carrying no load*).

Before the first linear round, a forward and reverse sweep of local Newton updates
predicts pressure on anchored nodes, including dura loaded by anatomy. Each three-axis
step backtracks against one-sided energy and updates the gaps of incident rows.
The full global contact solve still checks the active set. Linear contact uses at
most 10⁻⁹ relative residual to control displacement error under concentrated loads.
Free components and Ogden skip the predictor.

**Two designs.** A scratch minimum-gap row per corner and normal sector used
25 Eᵢₙₛₜ A/h, h the element size. At load 1.62–1.82 its 20 s hold fell from 18.182
to 10.716 mN, with 0.84 mm tissue travel at the probe. Refinement from 2 to 1 mm
changed force by up to 12.58% and one sphere failed to settle. That trial also
used face sampling for the hold, so it cannot isolate the effect of the minimum.
In the area design, splitting patches at the current pressure sign initially left
three sphere runs unsettled (load 2.10–2.24). Using the plane profile for membership
settled all 18. Both designs failed qualification. No third design was attempted.

**Analytic forces.** Full `--cases IND`, linear brain, original / revision 4.
One-minute load 2.43–2.52 / 2.37–2.55. Signed errors are percentages against the
flat punch or Hertz expression at each achieved depth, in order h = 2, 1, 0.5 mm.
Changes are absolute percentages on each halving. B, E, W mean better, equal or
worse at the displayed precision, comparing magnitudes. Only the two shallow
sphere rows pass the first halving. No row passes both.

| Tool, depth mm | Original errors | Revision 4 errors | Error comparison | Original changes | Revision 4 changes | Change comparison |
| --- | --- | --- | --- | --- | --- | --- |
| Flat 0.25 | +19.445 / +4.268 / −2.423 | +18.448 / +2.662 / −2.851 | B B W | 12.671 / 6.400 | 13.291 / 5.356 | W B |
| Flat 0.5 | +16.683 / +0.776 / −6.484 | +15.731 / −0.834 / −6.899 | B W W | 13.596 / 7.186 | 14.276 / 6.101 | W B |
| Flat 1 | +10.908 / −6.842 / −15.166 | +10.026 / −8.361 / −15.543 | B W W | 15.965 / 8.915 | 16.671 / 7.819 | W B |
| Sphere 0.25 | +12.226 / +8.798 / −3.583 | +12.226 / +8.798 / −3.643 | E E W | 3.052 / 11.369 | 3.052 / 11.424 | E W |
| Sphere 0.5 | +3.073 / +4.310 / −14.382 | +3.073 / +4.310 / −14.389 | E E W | 1.198 / 17.899 | 1.198 / 17.906 | E W |
| Sphere 1 | −2.106 / −16.367 / −29.696 | −2.106 / −16.367 / −29.700 | E E W | 14.545 / 15.917 | 14.545 / 15.921 | E W |

**Decision table.** Original build `9c556704` and S10 build `1ed5775b` used the same
frozen fixtures. B and IND ran in full. A uses the Q2 diagnostic protocol (`--fast`),
including the 2 mm/s brain needle and 9 mm stack stroke. These are abbreviated
diagnostics. Do not infer accuracy from fewer failed ticks or a larger depth.
Loads are one-minute values at the ends of each run or start → finish.

| Check | Original | Revision 4 | Decision | Load, original / 4 |
| --- | --- | --- | --- | --- |
| IND maximum refinement | 17.899% | 17.906% | worse, FAIL | 2.43 → 2.52 / 2.55 → 2.37 |
| A1d peak, unconverged ticks | 3.065 mN, 243/420 | 2.737 mN, 217/420 | both invalid, NOT MEASURED | 3.03 → 2.68 / 3.03 → 3.90 |
| A2b 27G / 25G peaks, unconverged ticks | 2.857 / 20.874 N, 0 / 14 | 4.123 / 3.855 N, 0 / 3 | tip evidence insufficient, NOT MEASURED | 2.20 → 3.11 / 5.40 → 3.47 |
| A5 tip, unconverged ticks | 4.057 mm in scalp, 166/380 | 6.610 mm at bone, 158/380 | both invalid, no interface load, NOT MEASURED | 1.87 → 2.20 / 3.10 → 2.29 |
| B1 | PASS | FAIL | worse, blade stroke leaves 23.99% transmission against 1% | 2.52 → 1.87 / 2.84 → 2.69 |
| B2 drawn / transverse wedge | PASS / FAIL | PASS / FAIL | equal, wedge non-gating | 2.52 → 1.87 / 2.84 → 2.69 |
| 5 mm side press, 20 s after 1 s relaxation | 18.18179835 mN | 18.18179817 mN | equal within 2%, PASS | 2.55 / 2.55 |
| Force and torque balance | no paired legacy assertion | both surfaces pass | PASS | — / 1.77 → 2.55 |
| 1–4 workers, reversed order, full rebuild | identical | identical | PASS | 1.77 → 2.55 both |
| Every-tick restore and discarded-step rollback | identical | identical | PASS in all three recording windows | 2.85 → 1.99 both |

B1 still gives 3.6 and 1.8 N. The prescribed cuts in the refinement control unload
to 6.07 × 10⁻¹¹% from step three. The blade integration check instead removed
1,531 and 1,270 sub-samples and left 0.863732 N (suite load 3.48 → 3.55).
A converged solve does not establish that the second bridge was cut through.
The hold never yielded or lost convergence. Peak-to-peak load variation was
0.000280% / 0.000256%, minimum tissue displacement 4.98928 mm on both laws
(load 2.55).

The required seven-file suite passed 233 with six optional performance skips
(load 2.85 → 1.99). Repeating contact, soft, cutting, grasp and gravity with
`RESECTIONLAB_NATIVE_CONTACT=4` and a scratch pytest fixture selecting 4 on
synthetic worlds gave **184 passed, six skipped, four failed** (3.48 → 3.55).
Legacy archive checks and explicit revision comparisons retain their declarations.
Alongside B1, the 2 mm centre-sampled flat punch at 0.5 mm changed by −5.306%
when doubling penalty (5% limit), the relaxed viscoelastic force jumped by
1.003 mN (0.03 mN limit), and the 120° scalp incision at 2.79 N/mm went
4.70 → 3.70 → 6.76 mm deep (allowed drop 0.05 mm). No assertion was relaxed.
Local reproduction uses `s10/suite.sh`, `revtest.py`, `hold.py` and `qualification.sh`
under `testcases/outputs/sandbox-20261214/`, with `T` the absolute S10 directory
and `PY` the virtual environment Python.

**Overlap decision — FAIL.** The declared soft limit is 0.1 mm. In a separate
`--audit-penetration` replay, test the actual solids of tracked and parked tools
against all retained grid sample centres of every active Hex8 piece
after each step, including interior samples. Interpolate the deformed point
from the eight current corners and measure distance inside the solid independently
of posed contact rows. This tests the retained discrete field in the active mesh.
It cannot bound continuous inter-sample penetration or material outside that mesh.
The stiff column uses the existing final sweep depth against stiff anatomy for
each tracked hand, separate from tool–tool contact and rigid-body impact tests.

| Episode | Load original / 4 | Soft maximum mm, original → 4 (tick) | Stiff maximum mm, original → 4 | Soft decision |
| --- | --- | --- | --- | --- |
| `4c1647b9` | 3.61 / 3.20 | 0.50673 (4698) → 0.12748 (4235) | 0.16386 → 0.16386 | better, both FAIL |
| `02d3d177` | 3.13 / 4.45 | 0.03853 (4357) → 0.15693 (3857) | 0.04723 → 0.04723 | worse, FAIL |
| `cea67453` | 9.94 / 8.19 | 0.03853 (443) → 0.16123 (363) | 0.04996 → 0.04999 | worse, FAIL |
| `afa3872c` | 5.40 / 4.75 | 0.03852 (5161) → 0.14875 (360) | 0.05000 → 0.05000 | worse, FAIL |
| `bda8d72f` | 4.54 / 5.20 | 0.03850 (6554) → 0.13090 (6579) | 0.04999 → 0.04999 | worse, FAIL |
| `94347450` | 5.06 / 5.06 | 0.03455 (172) → 0.03455 (172) | 0.03124 → 0.03124 | equal, PASS |

All 31,686 steps on each law reported convergence. Soft maxima improved overall
but five sessions now exceed tolerance, up from one. Stiff depth exceeds 0.1 mm
on both laws at tick 4,583 of `4c1647b9`. The sweep permits existing overlap
at the start of a move. These results do not qualify rigid impact or soft contact.

#### Q4 regional Ogden brain (December 15)

**Default stays linear.** Select `materialLaw: "ogden-1"` and one `ogdenAlpha` per
label on a soft scene region, or set `RESECTIONLAB_NATIVE_BRAIN_LAW=ogden-1` for the
native episode's brain only. A scene with any nonlinear region writes soft input 3
and soft archive 11, including the regional selectors and their matching memories.
An all-linear scene retains input 1/2 and archive 9/10. The law is independent of
`lawRevision` (rotation, failure and layer interaction). No linear history is
reinterpreted as stress. The scene digest binds the parameters.

**Constitutive choice frozen in `c6670e6d`.** The [manifest](../manifests/physics-reference-cases-v1.json)
amendment `q4OgdenDec15` selects [Budday et al., Table 7 p.333](https://doi.org/10.1016/j.actbio.2016.10.036)
for all three modes. The simultaneous fits have no reported SD. For comparison the last
three columns give the separate per-specimen μ means ± SD (kPa, Tables 4–6). The
single-mode fits stay in `A1a.material.singleModeFits_Table7` and are never selected.

| Region | μ kPa | α | Shear | Compression | Tension |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cortex | 1.43 | −19.0 | 1.06 ± .36 | 1.63 ± .70 | 1.16 ± .43 |
| Corona radiata | .66 | −24.3 | .54 ± .21 | .86 ± .31 | .58 ± .20 |
| Basal ganglia | .70 | −18.7 | .56 ± .20 | .84 ± .24 | .64 ± .16 |
| Corpus callosum | .35 | −25.3 | .33 ± .18 | .47 ± .18 | .33 ± .14 |

For comparison, Table 7 gives these separate single-mode fits (μ in kPa, α).
The SDs above describe specimen scatter and do not apply to these fitted pairs.

| Region | Shear | Compression | Tension |
| --- | --- | --- | --- |
| Cortex | 1.06, −25.6 | 1.61, −16.6 | 1.20, −43.6 |
| Corona radiata | 0.54, −24.8 | 0.85, −20.5 | 0.61, −30.5 |
| Basal ganglia | 0.57, −21.7 | 0.83, −15.5 | 0.65, −32.5 |
| Corpus callosum | 0.32, −22.8 | 0.43, −22.8 | 0.35, −26.6 |

These are fits to postmortem third-cycle loading/unloading averages. Treating them as
equilibrium moduli is assumed. Named anatomy takes priority. White matter uses corona
radiata and remaining brain labels use cortex as proxies. Tumour uses cortical μ times
1038/866 and cortical α (assumed transfer from the v4 indentation ratio). A mixed piece
volume-averages μ and α separately and retains the existing stiffness fraction. Scalp
and dura keep their linear laws.

At each of the eight Gauss points let J = det F, sᵢ = λᵢ J^(−1/3).
Wiso = 2μ/α² (Σ sᵢ^α − 3). Bulk energy per reference volume is
κ (mean J − 1)²/2 with κ = 2μ(1+ν)/(3(1−2ν)), ν = .495 for brain.
The Hessian differentiates both the mean and its cofactors. In the singular frame
the off-diagonal divided difference of principal Kirchhoff stresses has limit
μ sᵢ^α / λᵢ² at repeated stretches. The geometric term includes history.

[Fung QLV in material stress, Berjamin et al., equations 4 and 17](https://arxiv.org/abs/2012.01811)
acts on S = 2 ∂Wiso/∂C. For branch b with ratio r and time τ, γ = τ/(τ+dt),
add γ r (S − μZ) to S and after the solve set Z ← γ Z + (1−γ) S/μ.
Thus P = F S_total + κ (mean J − 1) cof F. At infinitesimal strain S = 2μ dev ε,
so for identical ratios and times this is the existing backward Euler Maxwell law.
Keep (1, .3 s), (.5, 20 s) as assumed research values. The [separate viscoelastic
paper](https://doi.org/10.1016/j.jmbbm.2017.07.014) evolves branch elastic stretches
and fits different moduli. Its Table 3 lacks amplitudes. Neither its nonlinear
evolution nor its fitted parameters were used.

The same outer loop as the polar correction solves increments with PCG and the
piece-aware Galerkin hierarchy. The pressure set follows the actual gaps at each
iterate. Backtracking halves a trial through 1/4096, rejecting nonpositive Gauss
Jacobians and nonfinite states. The free force norm must fall to 1e−8 times the
largest initial norm among imbalance, fixed reactions and element forces. PCG's
forcing term shrinks with that residual. The default limit is 24 corrections.
`newtonResiduals` gives the unscaled norms in N and `invalidTrials` counts rejected
configurations. Increment counts use `rotationIterations`. A failed solve cannot
qualify a trace.

**Numerical checks** (native build `2ead2a9c` from `dfb85083`). The worst relative
Frobenius error against 24 centred force differences was 1.57e−10 across random
distortions, repeated stretches, histories and six α values. At ±1e−6 a centred
extraction of the linear force and tangent gave errors 9.02e−11 and 3.22e−12.
The literal one-sided 1e−9 equality at +1e−6 **fails** (7.34e−6 and 1.44e−6).
A quadratic stress term gives first-order relative error at finite strain. Switching
laws in a neighbourhood of zero would hide that term. The derivative at zero also
recovers each of the four shear moduli directly.

A sudden 3% compression initially stalled on indefinite curvature. On non-descent
or failed backtracking the next step uses the positive rest tangent as a search
metric. It still evaluates the full stress. The free residuals on the block were
.01337, 8.748e−4, 7.878e−5, 8.207e−7, 1.066e−10 N (last order 1.96).
The bonded 4 mm CR cube survived one-second ramps to −30%, +30% and .5 shear,
at 2 and 1 mm, 40 and 80 Hz in all combinations. All 720 ticks converged with
zero invalid trials. Forced inversion failed explicitly and kept the last valid
positions. The rest, rigid rotation, history and restore checks live in
[`test_physics_soft.py`](../tests/test_physics_soft.py).

**Reading the comparison.** The held-out modes share the paper and fitted
coefficients with calibration. Their points are derivatives of the fit.
Consequently even a pass on both would establish agreement with that published
curve only. The published peaks are homogeneous. The fixture has bonded plates,
a finite bulk modulus and Prony branches. The diagnostic homogeneous run changes
the constraints alone. The signed peak error divides by the absolute reference
peak, so positive compression error means too little force.

| Case and law | NRMSE % | Peak error % | dt/2, h/2, both changes % | Homogeneous NRMSE % | Status |
| --- | ---: | ---: | --- | ---: | --- |
| A1a compression, linear | 35.92 | +83.05 | .0026 / 2.33 / 2.32 | 37.57 | FAIL |
| A1a compression, Ogden | 42.48 | −106.25 | .0092 / 5.30 / 5.29 | 14.21 | FAIL |
| A1b tension, linear | 14.71 | −8.50 | .0067 / 1.35 / 1.35 | 23.28 | PASS |
| A1b tension, Ogden | 36.61 | +75.85 | .0058 / 1.58 / 1.57 | 15.03 | FAIL |
| A1c shear, linear | 44.45 | −88.35 | .0055 / 2.87 / 2.86 | 40.42 | FAIL |
| A1c shear, Ogden | 13.52 | −21.66 | .0049 / 7.22 / 7.22 | 13.61 | FAIL |

A1a is calibration. A1b and A1c each have one prior linear qualification (Q2 rows
reused) and **one** Ogden evaluation, including the three refinements and the
homogeneous diagnostic. Routine regression runs of the linear fixtures count
separately. No fit or threshold changed. All four bonded runs per mode converged on
every tick. The Ogden peaks were −1.5761, .2679 and .3822 kPa against −.7642,
.1523 and .4879 kPa. A1b used build `aea5fffa` (only the fluid timers of
`ee2ce121` changed in native code). All qualification receipts had empty
`staleSources`.

**Transfer only.** [Rashid et al.](https://doi.org/10.1016/j.jmbbm.2012.01.022)
report 8.83 ± 1.94, 12.8 ± 3.10 and 16.0 ± 1.41 kPa at 30% nominal compression
and 30, 60 and 90/s on lubricated porcine cylinders (15.1 × 5 mm). The cortical
model gave 102.62, 102.66 and 102.67 kPa on a homogeneous 5 mm block with roller
supports and no inertia, 30 increments each. It substantially overpredicts and
shows little rate dependence here. This extrapolates outside the fitted strain
and rate and changes species and fixture. It is a comparison outside the gates.
The [human measurements](tissue-mechanics-measurements.md) used for indentation
calibration and the earlier HBE development data cannot supply an independent
validation. The [existing split](tissue-mechanics-validation.md) was respected.
No sealed donor or torsion data were used.

**Coupling and controls.** In an imposed .05 shear hold on the 2 mm cortical
element, the nominal reaction fell from .17972 to .08783 kPa over 20 s at 40 Hz.
Maximum relative discrepancy was 3.44e−13% against the discrete update and .8160%
against the continuous exponential. This tests integration of the assumed branches.
A linear dura block on Ogden brain under .02 mm prescribed compression balanced
reactions to 1e−5 relative and restored exactly with three workers and reversed
tasks. A .5 mm spring retraction beside an excluded vessel row, anchored at the
bottom node plane (108 constrained degrees of freedom), retained 1.890 mN before
a neighbouring 256-subsample box cut, 1.850 mN just after and 1.750 mN at tick 80.
No failed ticks or rejected inversions. The [minipig MCA study](https://doi.org/10.1115/1.4053796)
gives an axial anisotropic fit with a 71 kPa matrix term. There is no verified human
wall assignment, loaded geometry, prestress or map from the vessel label to wall
and lumen. Vessels remain static. The box cut checks the mesh update only.

| Contact case | Q2 linear brain | Q4 Ogden brain | Status under either law |
| --- | --- | --- | --- |
| A1d, 2 mm/s | 243 of 420 ticks unconverged | 0 of 420, peak 6.53 mN, first rupture .85 mN at .10 mm. +20% E and doubled diameter had 1 and 5 failed ticks | NOT MEASURED |
| A2b, 27G | 2.857 N, dt/2 changed 78.86% | 2.909 N, .613 N at dt/2 (78.93%). At h/2 21 ticks failed, at 25G 16 failed and the scalp parameter swap had 15 failures | NOT MEASURED |
| A5, 9 mm stroke | stopped at 4.057 mm in scalp, 166 of 380 failed | unchanged, zero interface force, never reached brain | NOT MEASURED |
| Indentation | worst force changes 15.96% and 17.90% under successive mesh halvings | 10.67% and 5.77%, all 18 traces converged and settled | FAIL |

The 27G baseline transmitted up to .171 N through 748 paired rows, with peak
penetration .0315 mm. The backing alone bore the tool at 1.624 mm. Failed traces
do not establish forces. Q5's missing geometry and species limitations still
apply. A1d and A5 use the abbreviated Q2 diagnostic protocols (`--fast`).
Indentation uses the fixture's elastic material (no branches), 2, 1 and .5 mm
edges and unchanged contact quadrature. Flat-punch and Hertz formulas are
linear comparisons only. The residual mesh dependence includes contact error.
A1a and A1c also fail spatial refinement without a contact tool.

**Cost of the loop.** In Q2's cut trace the brain had 1,665 pressure rounds at
defaults, 2,240 with rotation, 5,044 with exposed-face pressure, 8,961 with
failure and 10,599 with layers. Of the last, 6,922 ended after three CG steps.
The paired solver wakes both sides each tick, starts face tractions at zero and
the linear rotation loop can restart pressure prediction. This raised reported
CG from 13,191 to 112,376 including dura. Ogden takes the current gap at each
Newton iterate and updates the active set in that loop. Linear regions retain
the original sequence to preserve replay. Layer trial CG is now reported
separately and included in `allCG`.

Run [the qualification script](../scripts/physics_reference.py) with
`--brain-law ogden-1 --cases STABILITY,TRANSFER,HOLD,VESSEL` for the additional
checks. `--brain-law both --cases A1d --fast` prints both laws. For recorded
zero-tick starts [the replay tool](../scripts/native_tick_trace.py) supports
`--replay --law-override rotation|ogden-1|ogden-1-layers`. These select soft
revision 2 linear, 2 Ogden or 4 Ogden (also region-wide failure). Recorded
tool contact stays unchanged. The nonlinear path starts with fresh material
memory and restores the recorded grid, including owners. A second replay uses
two workers, reversed order and midpoint restore. `--rebaseline REASON` writes
a separate `expected-LAW.json` only after matching the first digest.

**Replay cost.** Four workers, one unpaced pass, identical native binary
`2ead2a9c`. Cut is the S4 workload (`s3/recordings/workload`), programme is
`s5/recordings/t1440-a`. Idle and active split on a goal in the last second,
so active includes non-cutting motions. Time columns show p50 / p95 / max in
ms. Newton and CG columns give p50 / p95 / max per tick across regions, including
layer predictors. Slow counts are ticks above 25 ms. Last column attributes those
ticks to the largest timed family and, for soft tissue, its largest measured stage.
Setup includes spectral evaluation, tangent assembly and solver setup.
Other soft time includes paired predictors without a timing breakdown.

| Session and law | Phase | Tick ms | Soft ms | Newton | CG | Slow | Unconverged | Largest time on slow ticks |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| Cut default | all 1397 | 5.82/24.41/57.45 | 2.87/10.76/40.51 | — | 9/62/368 | 63 | 0 | cutting 50, CG 12, other soft 1 |
| Cut default | idle 585 | 5.28/6.40/50.37 | 2.39/3.35/30.27 | — | 5/11/23 | 1 | 0 | other soft 1 |
| Cut default | active 812 | 7.98/27.47/57.45 | 5.01/11.39/40.51 | — | 25/65/368 | 62 | 0 | cutting 50, CG 12 |
| Cut rotation | all 1397 | 5.34/32.37/98.97 | 2.54/21.03/83.72 | — | 9/98/386 | 189 | 2 | CG 176, cutting 12, other soft 1 |
| Cut rotation | idle 585 | 4.80/5.91/51.10 | 2.09/3.01/31.37 | — | 5/11/13 | 1 | 0 | other soft 1 |
| Cut rotation | active 812 | 8.16/37.17/98.97 | 5.07/23.06/83.72 | — | 29/104/386 | 188 | 2 | CG 176, cutting 12 |
| Cut Ogden | all 1397 | 17.09/52.62/172.61 | 14.49/37.12/165.99 | 2/5/10 | 62/140/378 | 383 | 0 | setup 282, CG 98, cutting 2, other soft 1 |
| Cut Ogden | idle 585 | 1.28/20.59/73.04 | 0.00/17.88/53.49 | 0/2/2 | 0/96/96 | 3 | 0 | CG 2, other soft 1 |
| Cut Ogden | active 812 | 23.54/59.69/172.61 | 19.84/43.16/165.99 | 3/6/10 | 72/150/378 | 380 | 0 | setup 282, CG 96, cutting 2 |
| Cut Ogden + layers | all 1397 | 23.47/69.97/154.21 | 22.12/56.76/114.88 | 2/7/13 | 192/377/530 | 471 | 0 | setup 246, CG 224, other soft 1 |
| Cut Ogden + layers | idle 585 | 22.71/25.29/89.83 | 21.63/23.77/69.73 | 2/2/4 | 184/195/203 | 39 | 0 | CG 36, setup 2, other soft 1 |
| Cut Ogden + layers | active 812 | 27.27/79.64/154.21 | 24.61/64.34/114.88 | 3/8/13 | 199/403/530 | 432 | 0 | setup 244, CG 188 |
| Programme default | all 5579 | 9.14/29.67/85.94 | 4.64/15.63/66.50 | — | 13/102/580 | 418 | 0 | CG 343, cutting 68, contact 5, attach 1, other soft 1 |
| Programme default | idle 2967 | 8.66/14.13/51.55 | 4.27/9.34/25.96 | — | 11/32/349 | 31 | 0 | CG 30, contact 1 |
| Programme default | active 2612 | 10.44/34.03/85.94 | 5.52/19.39/66.50 | — | 17/118/580 | 387 | 0 | CG 313, cutting 68, contact 4, attach 1, other soft 1 |
| Programme rotation | all 5579 | 7.44/42.80/160.46 | 3.04/28.39/147.04 | — | 6/148/736 | 570 | 8 | CG 559, contact 7, cutting 4 |
| Programme rotation | idle 2967 | 6.99/11.95/158.00 | 2.70/7.37/143.25 | — | 4/25/383 | 37 | 1 | CG 36, contact 1 |
| Programme rotation | active 2612 | 8.60/56.46/160.46 | 3.81/42.15/147.04 | — | 11/179/736 | 533 | 7 | CG 523, contact 6, cutting 4 |
| Programme Ogden | all 5579 | 20.39/60.16/190.84 | 16.13/45.94/177.72 | 2/5/14 | 36/197/765 | 1214 | 0 | setup 943, CG 270, contact 1 |
| Programme Ogden | idle 2967 | 4.56/28.61/116.63 | 0.01/24.24/101.19 | 0/2/7 | 0/56/363 | 251 | 0 | setup 141, CG 109, contact 1 |
| Programme Ogden | active 2612 | 21.15/71.04/190.84 | 16.82/56.86/177.72 | 2/5/14 | 38/256/765 | 963 | 0 | setup 802, CG 161 |
| Programme Ogden + layers | all 5579 | 20.69/72.54/227.66 | 16.98/60.12/209.48 | 2/5/16 | 40/374/1062 | 1358 | 0 | setup 771, CG 585, other soft 2 |
| Programme Ogden + layers | idle 2967 | 20.23/30.01/101.99 | 16.52/26.24/85.96 | 2/3/10 | 38/63/644 | 252 | 0 | CG 132, setup 119, other soft 1 |
| Programme Ogden + layers | active 2612 | 21.89/91.61/227.66 | 18.42/76.06/209.48 | 2/7/16 | 51/521/1062 | 1106 | 0 | setup 652, CG 453, other soft 1 |

Both Ogden configurations completed both workloads without an unconverged tick.
The 4 and 18 invalid trials on cut and programme (3 and 7 with coupling) were
rejected. The cut required 74,037 CG steps with Ogden and 265,826 with layers,
including 88,808 trial steps. Programme counts were 245,942 and 474,226 including
104,659 layer trial steps. Q2's attempt counters omitted those predictors.
The programme limit uses 1.2 × the measured default 29.67 ms p95. Even the
default missed the absolute 20 ms cut target in this run.

| Override | Cut SHA-256 | Programme SHA-256 |
| --- | --- | --- |
| rotation | `7c85cef1c65ea73d819ebb7c5bc4d88415c978f5fca485837a262d1720ce68cb` | `c3a67aec4a839f12c45df42c8d6a03f00f4c6c2e0c6302da72ce313ec3a59350` |
| ogden-1 | `e0d0a3478de47c32a00804665803e70ae06b4e1dbfb00fc35478660477560121` | `617ead98d4e464c26a9b48eab9eaddea75890db4c0506f1146d52759990e78ee` |
| ogden-1-layers | `7b4f4ea50e41b1173a515acf97b517a2e72fcbb3bf1fbb6a9424c3712d5296ce` | `1dfe4b566dadf9eb1cae85c67e746b64ae6e68530565e8d7feef73afdb4a9eaf` |

**Preservation.** Compared whole-archive SHA-256 values on the parent
`3b364347` (binary `2406f9fe`) and the Q4 native sources `dfb85083`
(`2ead2a9c`). Each build matched all 44 source hashes. **12/12 unchanged**
across Q4, including every family. This covers the S4 workload, two S4 app
captures, four S5 sessions and the five Q2 copies with rotation, pressure,
failure and coupled layers. The linear cut and programme digests on both builds
were `bf5e3c0ea51ca672e8240146822b3f98fc4efe3ec832d3616a67060b204edd56`
and `1fb78ce99f1ba058ce52c01eabcdbed58cb2b8ccc4193ea65d48ed601da926bc`.
Comparing either build to the older expectations instead still flags the material
grid on the cut, S5 and Q2 copies, plus fluid on S5's B sessions. Both S4 app
captures already differ from their original files in attachment, contact, cutting,
grid and soft. No existing expectation was overwritten. Local per-family records,
per-tick timings and fixture outputs are under
`testcases/outputs/sandbox-20261214/q4/` (`control/`, `*.json`, `ogden-1/`).

**Regression runs.** The Q4 binary passed 268 tests with 6 skipped in the
nine requested suites. Six failed, the same prepared press, puncture/tear and
four incision checks listed under Q2. All six failures reproduced on the
parent build (8 other focused controls passed). Both full runs also exercised
the linear fast cases, separate from the one qualification per law and mode.

A separate integration run on the later shared build `131dc38e` also gave
268 passes, 6 skips and 6 failures, with a different set of failures. That run
included newer cutting code and in-progress episode tests. It failed a real-start
press, the prepared press, grip slip and clamp limits, paused hand reset and
the tray test's unsupported fields check. Its results are separate from the
paired comparison.

**Decision on the Sandbox default**

| Required condition | Result | Basis |
| --- | --- | --- |
| Stability | PASS in specified block tests | 720/720 converged, exact rest, explicit inversion rejection. Needle and layer sensitivity runs still include failures. |
| Convergence | FAIL | A1a 5.30%, A1c 7.22% spatial change exceed 5%. A1b passes. |
| Independent physical validation | FAIL | A1b fails curve and peak. A1c passes curve but fails peak. The independent animal transfer substantially overpredicts. No independent human validation. |
| Real time | FAIL | Ogden p95 52.62 ms cut and 60.16 ms programme against 20 and 35.60 ms. With layers 69.97 and 72.54 ms. |

Keep the linear default. Investigate boundary-condition sensitivity on development
cases before obtaining independent data. For performance the largest costs are
tangent and hierarchy setup and iteration on coupled rows. Compare reuse of a
preconditioner with a fresh exact tangent, and a persistent face set, under the
same residual and digest checks. No new fit is justified by these comparisons.

#### Earlier diagnoses and options (Q1 and Q3)

The A and B diagnoses below describe Q1, including its 44.9% and 18.3% indentation changes.
The Q2 measurements above supersede the earlier tension, contact and bridge results.

- **A1a, A1c, brain law form.** The brain law is a corotational small-strain Hex8 with equilibrium moduli from
  intraoperative indentation (white 842 Pa, grey 866 Pa, ν 0.495) and assumed Prony terms (1.0 at 0.3 s, 0.5 at 20 s).
  At the manifest's 2 mm/min it is linear, while the Ogden fit (α ≈ −24) stiffens in compression and shear. Compression
  at −10 % reaches −0.130 kPa against −0.764 (−83 %), and shear at γ 0.2 reaches 0.057 kPa against 0.488 (−88 %). The
  bonded cube's free sides lower the shear further: the ideal homogeneous field gives 0.099 kPa, NRMSE 40 %. Tension
  passes (A1b, 14.7 %) for a reason that is not accuracy: α < 0 makes the reference soft in tension, and the bonded
  plates plus the 20 s Prony branch lift the linear law to its tangent. The ideal homogeneous tension field gives 23 %.
  The labelled calibration line chooses the existing law's `modulusScale` on A1a only: ×4.68 (white 3,937 Pa, grey
  4,049 Pa). A1a then reaches 10.5 %, but the held-out A1b becomes 175 % and A1c 21.7 %. One linear modulus cannot meet
  the tension–compression asymmetry. Options: (1) no change, report the brain as linear at small strain (the gate stays
  FAIL); (2) an opt-in versioned brain law, a one-term Ogden or a corotational law with a strain-stiffening modulus
  (`brainLawRevision`), with parameters chosen on A1a only; (3) a measured Prony series (Budday 2017 relaxation)
  instead of the assumed one. The defaults are the lead's decision.
- **A2a, A3, tensile strength not represented and a spurious state in tension.** The moduli match by construction
  (68.9 MPa against 70, 22.2 against 22.5; refinement ≤ 0.09 %). The tear law acts only on elements under a tool's
  contact rows (cutting family) or held in a grasp. A clamped strip therefore never fails, and strength and failure
  strain have no response. The declared tear strains imply 7.58 MPa (+8 %) for dura and 4.07 MPa (+27 %) for scalp if a
  tool were there. Separately, the native soft solve develops a spurious out-of-plane state in pure tension with no
  gravity. Its onset nominal strain is 0.068 (baseline), 0.130 (dt/2) and 0.163 (h/2) for the dura strip, and 0.147 and
  0.184 for scalp. The onset is independent of modulus and Poisson ratio and moves with the step and the mesh, which
  points to the corotational update's lagged rotations; the linear solve converges while the nonlinear state is
  wrong. Beyond the onset the curve is not a result, and the failure strains (11 and 18 %) lie in that range. Options:
  (1) smaller load steps per tick near tension (cheap, partial); (2) a rotation fixed-point or Newton iteration per
  tick, or the geometric stiffness term, as an opt-in `steppingRevision`; (3) a region-wide tensile failure criterion
  as an opt-in law revision.
- **B1 pre-cut +2.36 %, the fixture, not the solver.** The error does not scale with strain: +2.34 % at 0.2 % strain,
  +2.35 % at 1 %, +2.36 % at 2 % (0.5 mm), and +2.14 to 2.16 % at 0.25 mm. One bridge without the end blocks, under the
  same face constraints, is exact (0.000 % at both meshes and strains). The fixture's end blocks are part of the soft
  mesh and restrain the bridges' lateral contraction at the clamp planes (fully clamped faces give +4.52 %). This
  contradicts the earlier diagnosis in the B paragraph above (the solver's finite-strain response). Options: (1) make
  the blocks rigid (a non-soft label) so that the clamp plane is the bar's end; (2) state the analytic value for ends
  with restrained contraction. The severed attachment passes (0.0 %).
- **B2 (b), the literal wedge plows.** Dragged across its own plane, the 5 mm wedge only cuts by pushing. At Gc 2.79
  that needs about 15 N, against 5 N available. Interpretation (a), the scalpel drawn along its plane, passes, and its
  outcome and kerf depths do not change under dt/2 or h/2. Options: (1) read B2 as (a), the instrument as used (a
  manifest decision); (2) a wedge-splitting law for edges moved across their plane.
- **D1 and D2, the bone thrust law (Q3).** First evaluation (revision 1, a chip-load power law fitted on D2 with no
  point term): D2 −55 to +117 %, D1 11.50 N (+539 %). Second evaluation (revision 2, frozen on D2 in `95c519ea`: the
  edge force projected on the feed by the tool's profile, plus a drill point's indentation thrust; p = 1): D2 is within
  20 % at 11 of 12 readings (3.2 mm at 1 mm/s +20.6 %), and D1 is 1.376 N (−23.6 %, FAIL; the 4.07–6.55 mm thickness band
  gives 1.372–1.376 N). Refinement passes and the breakout count is now resolved. D1's chip load (0.75 µm per tooth)
  lies two decades below D2's, where a size effect exists (Zawadzki 2022) that the law does not represent. Options:
  (1) an edge-ploughing term calibrated on verified small-chip or high-speed burr thrust data (none verified; it must
  not be fitted on D1, now evaluated twice); (2) the D1 tool's geometry (Hollensteiner's discussion suggests a twist
  drill, whose chisel term would add 10–150 N under this law); (3) a new held-out human case.
- **E4b, not gateable (Q3).** The seal strength is now fitted on all three E4a groups (+4.4, +3.4, −8.9 %). E4b's
  dispersion is not readable and its means are not monotone in calibre, so it is a comparison: +148.9, −70.6, −72.3 %
  (first evaluation +138, −72, −74 %). Options: (1) read Harold 2003's full text for its SDs; (2) neurosurgical bipolar
  burst data on vessels below 1 mm (none found).
- **Indentation refinement, numerical.** Every force-depth result above depends on it. Moving from the Sandbox's 2 mm
  elements to 1 mm changes the force by up to 44.9 % (flat punch at 1 mm depth; sphere up to 12.0 %). Moving from 1 mm
  to 0.5 mm changes it by up to 18.3 % among settled runs. The convergence is not monotone, so no reachable resolution passes 5 %, and an
  extrapolation would not be honest. Errors against the analytic forces run from −38.7 to +20.8 %. The 0.5 mm flat punch at 1 mm depth did not settle to 0.1 % within 60 ticks and is not a result; the 18.3 % is the largest change among settled pairs.
  Options: (1) a contact-row area integral independent of the sub-sample count (the row force is pressure × the row's
  own area); (2) mortar or segment contact; (3) a finer region around the tool only.

**Not gated and why (Q1, before the [Q5 readings](#q5-evidence-amendment-december-15)).**
A1d and A5 have NOT MEASURED references. A2b is not eligible until per-needle means and tip
geometry exist. A4a's values were never read. For A4b the specimen width is not in the manifest; the rule gives
94.7 N per mm of width (the 638 N temporal median would need 6.7 mm). The rule's 98 MPa bending strength is also A4b's
own 2.5 m/s median, so A4b is no longer independent of that parameter. Elastic skull bending is not represented, since
bone is rigid until a failure rule removes it.

**Group A, first run.** The brain cubes are the manifest's bonded 5 mm cubes: 125 one-millimetre elements, three
load–unload cycles at 2 mm/min, and the third cycle's mean of loading and unloading (the paper's elastic curve). The
derivation of the reference curves was checked against the quoted strain-energy function and needed no correction
(manifest amendment `q1Dec14`). Where the law departs from the reference:

| Mode (region) | Simulated at the peak strain | Reference | Ideal homogeneous field, NRMSE |
| --- | ---: | ---: | ---: |
| Compression −10 % (CR, white 842 Pa) | −0.130 kPa | −0.764 kPa | 37.6 % |
| Tension +10 % (CR) | 0.139 kPa | 0.152 kPa | 23.3 % |
| Shear γ 0.2 (cortex, grey 866 Pa) | 0.057 kPa | 0.488 kPa | 40.4 % |

At small strain the reference tangent is 2.36 kPa in compression and 1.74 kPa in tension. The law's tangent is 1.68 and
1.69 kPa in the bonded cube at this rate. A1d (flat 1 mm needle, cortex block, 0.5 mm elements) gives a sawtooth of
punctures, 1 to 2.4 mN, from the solver and the puncture law. There is no repeated force value and no plateau. The peak
rises with speed (1.6, 2.4 and 4.5 mN at 0.2, 2 and 10 mm/s; Prony) and moves monotonically with E ±20 % (1.9 and
2.7 mN) and with doubled diameter (3.8 mN). On retraction the push decays to zero; the largest pull is 0.25 mN at
10 mm/s, and the rat friction stress is not represented. Refinement fails: dt/2 −16 % and h/2 −57 %, because the
puncture row pressure f/s² scales with the sub-sample area. A2b (27G and 25G round tips on a 0.68 mm sheet with the
human dura's numbers, pinned over a 10 mm opening) carries 0.61 N (27G) and 1.74 N (25G) until the tip is through at 1.1 and 1.4 mm. The paper's per-needle maxima are 0.66–1.0 N (pencil point) and 0.23–0.42 N (cutting) on porcine dura; the comparison is not gated. The first single-cell puncture comes at 0.11 N, and at h/2 it comes at first contact: the maximum becomes 4.04 N (+567 %). The same sheet with the scalp's numbers carries 0.41 N. Missing: tip geometry, per-needle means, porcine dura parameters and the opening's size.. A5 (frozen flat 2 mm probe at 1 mm/s, 0.5 mm cells, 20 × 20 mm instead of 60 × 60 for cost) crosses the scalp with 57 puncture and tear events. No force value repeats within a layer, so there is no plateau. The probe then stops on the outer table at 6.61 mm. A non-rotating probe has no failure law in bone (bone fails only by rotary cutting or the bending rule of a bridge between emptied cells), so skull breakthrough, dura and brain are not reached; the insertion was run to 9 mm instead of 25. The scalp's peak reaction moves with its modulus ±20 % (24.5, 39.4 and 61.3 N) while the bone's does not (47.8 N); its mean does not move monotonically (10.0, 14.0 and 12.8 N). Removing the scalp removes its events (bone at 0.11 mm). Giving the scalp the dura's numbers stops the probe inside it at 5.7 mm. Soft regions never load each other: each sees the others' labels as static supports. The stack is therefore a sequence of constituents, not a coupled stack, and a dura over a deformable brain cannot be expressed (the A2b sheet uses a rigid perforated support instead).

The manifest also records the discrepancies found against the named references (the
2020 scalp paper is about acellular scalp, with native tissue as its control) and the
three weakest points of this specification.
