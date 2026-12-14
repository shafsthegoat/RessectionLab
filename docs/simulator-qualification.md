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
| D2 cortical drilling | bovine bone thrust and temperature ([Ein-Afshar 2020](https://doi.org/10.22038/abjs.2020.45014.2233)); values NOT READ | design only | calibration (planned) |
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
flanks, and is no thicker than the part's cover. The hand drives through its capped coupling spring. The tool takes the
displacement that minimises ½|D − d|²_K + W(d), D being the command offset, so f · d = W exactly. A push therefore needs
Gc × the outline's width. A draw cuts to the depth where the force along it equals Gc × depth, and an inclined edge sinks only
while the normal force pays for it. An edge resting in an existing kerf costs nothing. Motion out of the blade plane is left to
the contact family. On static material the tool goes where the law cut to; on soft-active tissue the contact admittance moves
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

B1, with free lateral contraction at the clamps: the retained bridge carries 1.842 N (+2.3 %) and the severed one 0.0 %
(PASS). The pre-cut force is +2.36 % above analytic (FAIL against the 1 % gate). Clamped faces gave +4.5 %. A free bar of the
same law is +2.0–2.2 % at 0.5 and 0.25 mm meshes, so the remainder is the solver's finite-strain response at 2 % stretch, not
the boundary.

On PTNT_9458's intact start, the scalpel was drawn 10 mm per pass, pressed with 4 N, under its own 10 N cap:

- At Gc 2.79 it reaches the bone in 4 passes in all three orientations, at depths of 1.1–2.2, 2.6–3.5, 4.3–4.5 and 5.5–5.8 mm.
  The hand force is 5.3–7.0 N and the bone is never cut.
- At Gc 17 it cannot enter the scalp (entry needs about 17 × the 0.6 mm tip outline, about 10 N, against 4 N pressed). Only a
  wound edge already open at 120° goes 1.5 mm.
- A cortical incision on the prepared start separates 394 sub-samples by the edge law and 106 by puncture or tear.

Limits:

- A tool placed already embedded in static material is not separated from material the edge swept, so its first step clears
  what it holds.
- The literal wedge's plowing relies on frictionless contact.
- No resolution study has been run.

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

**D, bone.** Only the maximum axial insertion force is published (1.8 ± 0.5 N, range
0.74–4.34 N; two autoclaved, frozen-stored parietal bones, the same human data in 2017
and 2018). Torque, breakthrough, kerf, work and heat are NOT MEASURED, and no verified
human cranial cutting-energy or temperature data exist here. D1 stays held out until a
calibration source (D2) is read.

**E, fluid.** Conservation is exact but cannot qualify bleeding. Pressure-flow and
suction are analytic references; a measured Frazier flow-versus-vacuum curve, cortical
bleeding rate and neurosurgical sealing data were not found. The sealing references
come from large-vessel surgical sealers.

The manifest also records the discrepancies found against the named references (the
2020 scalp paper is about acellular scalp, with native tissue as its control) and the
three weakest points of this specification.
