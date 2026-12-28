# Simulator qualification · Sandbox reference cases A to E (frozen December 14, 2026)

Part of [Simulator qualification](../simulator-qualification.md).

## Sandbox reference cases A to E (frozen December 14, 2026)

For the later readings of A2b, A4a, A4b and E4b and the separate burr and seal comparisons,
see the [December 15 evidence amendment](03-qualification-status-q1.md#q5-evidence-amendment-december-15).

The [frozen manifest](../../manifests/physics-reference-cases-v1.json)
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
[the measurements record](../tissue-mechanics-measurements.md). No human brain, cranial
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
[Q2](03-qualification-status-q1.md#q2-solver-and-contact-measurements) applies the displacement at the rigid grips.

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

**D, bone. P4a, December 14.** The [manifest amendment](../../manifests/physics-reference-cases-v1.json)
records the source excerpts, fit, frozen parameter digest, all 400 baseline force and torque samples
and the refinement matrix. The original split and criteria are unchanged. The
[tests](../../tests/test_physics_bone.py) reproduce the non-human calibration. D1 is opt-in
(`RESECTIONLAB_P4A_D1=1`, `test_d1_frozen_reference`). The frozen evaluation was run once,
before adding heat transport and island failure. Neither feeds back on the coupon's rotary parameters.

The [rotary law](../../src/resectionlab/physics/rotary.cpp) integrates the active working capsule's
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

**Heat.** The cutting family archives [sparse cell energies and doses](../../src/resectionlab/physics/thermal.cpp)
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
by 1.010 and 1.116 N. The [bridge search](../../src/resectionlab/physics/bridge.cpp) considers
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

**Guard pressure.** On a tool declaring `rotaryRevision=3`, pressure and tensile failure use the nearest
part at the tissue contact. Earlier revisions treated the whole powered instrument as turning. The post,
foot, chuck and rounded ends of a side cutter retain the label's blunt response. A pressure overload remains
in the injury ledger even where it removes no samples. `test_a_powered_guard_can_overload_without_puncturing`
presses the foot alone into a soft block and checks both laws.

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
The current rigid solver can push an unbacked piece. In `test_router_foot_pushes_a_free_fleck_but_stops_at_a_backed_one`
the guard moves a 1 or 5 mm³ piece 4.41 mm in zero gravity. Against a rigid backing the same stroke stops at
contact (x = 9.41 mm). A piece wedged in a real hole may still block the tool.

**Powered contact at breakthrough (opt-in).** `RESECTIONLAB_NATIVE_ROTARY=3` sets `rotaryRevision=3` on
the scene's rotary instruments. Replay reads the recorded scene. New scenes still use revision 2 without
the switch. In revision 2 the edge could spend the whole elastic offset at up to 15 mm/s as the last layer
gave way. In revision 3, while recovering that deflection, the edge may advance by the new command's travel
plus the contact law's passive recovery (assumed 2 mm/s), subject to the existing drive limits. Continuing
to feed after breakthrough can cut the next layer. The projected force coefficients and D1 target are unchanged.

Only the cylindrical span of a side flute cuts. Its rounded ends, post and foot remain contact solids.
The foot can push active soft tissue and load a rigid obstacle. There is no automatic stripping of an
adherent interface. Orient the post behind the feed, enter a through hole with power off, and maintain
clearance under the table while feeding sideways. A flute alongside underlying tissue can still cut it.
Use `python -m pytest tests/test_physics_bone.py -k "breakthrough or side_edge or powered_guard"` for
the spring, two-layer sweep and guard pressure controls. Both the recovery speed and the extent of the
sharpened surface require independent validation before changing defaults.

**Rotary unloading (opt-in).** Set `RESECTIONLAB_NATIVE_ROTARY_UNLOAD=2` to record
`rotaryUnloadRevision=2` on the rotary instruments. The powered front can hold the tool behind the
hand command even when its previous contact is already gone. As power is removed the remaining
deflection can then unwind in one tick. Revision 2 applies the same hand recovery bound in that gap
as on a stiff obstacle. In air the unloaded spring drops its remaining offset. The held command,
the blade and the detached body keep their ordinary contact rules. See the `power_off` test in
[test_physics_bone.py](../../tests/test_physics_bone.py). Passive recovery is an assumed speed.

**Support across a partial cut (opt-in).** `RESECTIONLAB_NATIVE_SUPPORT=3` selects `supportRevision=3` in the
episode's initial attach snapshot. Direct native tests use `world.attach.set_parameters({'supportRevision': 3})`.
Revision 2 can stop a search at the support limit with part of a connected component still unexplored. Its
visited samples then block a second search, which can mistake an attached piece for a free one. Revision 3 keeps
the same support limits. It remembers which starting samples the search reached and lets each new rigid search
traverse the entire retained material. New worlds still default to 2 and restore reads the archived revision.
Run `python -m pytest tests/test_physics_bone.py -k stopped_flood`. Two bridges join unequal parts of a plate.
The smaller part must remain attached after the first cut and come free with all 288 cells after the second.

**Loose tissue (opt-in, X4).** `RESECTIONLAB_NATIVE_SEPARATION=4`, `RESECTIONLAB_NATIVE_SUPPORT=4` and
`RESECTIONLAB_NATIVE_GRIP=3` answer the defects a review of the earlier revisions found. The
[checks](../../tests/test_physics_loose_material.py) read published poses and masks and do their own geometry:
a piece pulled or thrown at bone plates 1 to 7 mm thick stops with bone no deeper in it than a sixth of its
thickness, a gap that it fits lets it pass, it rests on flat and curved bone, support agrees with an independent
flood for stems of one and two samples, and attached and loose layers between jaws open them by their summed thickness.
The allowance of one sixth is ASSUMED. The [stream contract](../episode-stream-contract.md) describes each declaration.

The bending check in [bridge.cpp](../../src/resectionlab/physics/bridge.cpp) can reject a candidate neck
as soon as it finds another path between its sides. Only a separated island needs the full load calculation.
`RESECTIONLAB_REFERENCE_PATHS=bridge-full-flood` keeps the complete search. The `bridge_search` test in
`test_physics_bone.py` compares the two archives after each edit, including the last bridge.

The compact heat sweep reuses its fit while a new wall stays inside the cached halo and computes
the dry cooling factor once per sweep. Select `RESECTIONLAB_REFERENCE_PATHS=cutting-refit-deposits`
to refit the entire warm inventory on every insertion and compute dry cooling per cell.
The [thermal checks](../../tests/test_physics_thermal_box.py) compare the state after each tick.

`RESECTIONLAB_REFERENCE_PATHS=rigid-hand-parts` scans all parts of a moving instrument against a
loose piece on every collision pass. The local search retains a conservative list in the tool
frame for that tick. The ragged cavity test in [test_physics_rigid.py](../../tests/test_physics_rigid.py)
compares the two archives after each tick and after restore.

**Rigid cup purchase (opt-in).** Set `RESECTIONLAB_NATIVE_CUP_SEAT=2` before building the Sandbox scene.
`physics_world._instrument_input` records `cupSeatRevision=2` on tools with two gripping cups. A scene without it
keeps the original jaw sweep, including the zero opening it could display while holding a rigid piece.
In [grasp.cpp](../../src/resectionlab/physics/grasp.cpp) the retained samples must lie between the closing tips
on the same free body. [RigidBody::pad_travel](../../src/resectionlab/physics/rigid.cpp) sweeps each round tip
against that body's posed boxes. Each load must be inside the contact's friction cone. At first contact the other
cup must be within half a sub-sample of its purchase along its travel, a discretization assumption. A flat top
offers no opposed purchase. The hand keeps the seated centre distance while the grip carries the load.
The friction, clamp and tolerance are research assumptions. There is no measured cup force for this tool.
Run `python -m pytest tests/test_physics_bone.py -k opposed_cups` with the native build. The 2 mm coupon seats
two 0.54 mm tips at 3.08 mm, misses when off centre and keeps its opening after restore.

**A loaded cup on one side (opt-in).** `RESECTIONLAB_NATIVE_CUP_SEAT=3` records `cupSeatRevision=3`.
The first round tip to meet a free piece arrests closure. If its load is within the friction cone,
the remaining stroke can press the piece from that side. The substep impulse is limited by the
grip force and the effective mass at the contact point, including rotation. The opposite impulse
loads the hand. Both cups still need opposed contact to retain the piece. There is no snap to an edge
and no purchase by vertical pressure on a flat top. The drive speed bound uses the hand's maximum
steering speed as an assumption. The tip model, clamp load and contact tolerance need independent
validation. A blocked purchase can still move the piece without capturing it.

**Cup release (opt-in).** With `RESECTIONLAB_NATIVE_CUP_RELEASE=2`, tools with two gripping cups
record `cupReleaseRevision=2`. Releasing a rigid grip with G removes the clamp and leaves at least
the seated aperture. Previously the implicit release could close a wide grip to the tool's 2 mm
default, starting the next collision sweep inside the piece. Explicit opening commands still set
their own target. Scenes without this declaration retain the previous release. The `opposed_cups`
test checks both defaults and an explicit opening after restoring the loaded grip.

The `lower_cup` and `dissector_levers` tests in [test_physics_bone.py](../../tests/test_physics_bone.py)
use an exposed edge on a 4 mm plate. The dissector raises one side through contact below the lip.
For pickup, approach horizontally with one cup under the plate and one above it. The lower cup can
raise the plate against the other cup as the jaws close. The bed can block motion in the other direction.
These tests start with room under the edge. They do not establish access through an arbitrary kerf.

**Opening and pickup checks.** Run `python -m pytest -s tests/test_physics_bone.py -k "tray_opens or router_foot or guard_enters"`.
The [plate test](../../tests/test_physics_bone.py) starts with a 4 mm solid table and 2 mm clearance underneath.
It drills two shallow seats 6 mm apart, drills four through holes and joins them with the long router, post trailing.
The 36 × 30 mm outline stays attached with the final bridge present. Closing the kerf frees one 7.44 g body.
The flat-top attempt fails. The holder's tips enter the two seats at 6 mm opening, close on the ridge between them,
carry the weight (0.073 N), move the piece 45 mm sideways clear of the opening and release it onto the table.
The test checks the resting height and sleep after the holder leaves. The carried path has clearance throughout.

With rotary 3 and cup seating 3, starting the closing stroke 1.40 mm above the resting centre
meets the sloping shoulder of the seats. The cups stop without taking the plate. The same stroke
started at 1.65 mm meets opposed faces and takes it. Seating 2 can appear to succeed at the lower
height by pushing the plate into its bed before checking the grip again. That legacy result is a
contact error. The comparison uses the known pose of this fixture and does not establish a
placement tolerance for an operator.

For a continuous retry, run `python -m pytest tests/test_physics_bone.py -k reopen_and_retry`.
The same tray opens a fresh table. The first squeeze misses. With no grip reported, back out
with the jaws open, approach the same ridge with the tips level with its crest and close again.
On this fixture the second approach starts 0.60 mm higher. The test checks capture without a
reset or a restored checkpoint, then more than 11 mm of lift. It uses fixed example targets
and does not demonstrate reliable placement by eye on the patient.

The two PTNT_9458 checks require the local intact start. A development edit removes only overlying skin and
subcutaneous tissue. The drill and unpowered guard enter from air with automatic soft regions. The trial measures
55 powered side-feed ticks and reports removal by label, including underlying tissue. Entry and some bone removal
are the assertions here. They establish neither protection of the tissue underneath nor a complete patient opening.

**E, fluid.** Conservation is exact but cannot qualify bleeding. Pressure-flow and
suction are analytic references; a measured Frazier flow-versus-vacuum curve, cortical
bleeding rate and neurosurgical sealing data were not found. The sealing references
come from large-vessel surgical sealers.

**E, wet field. P5a, December 14.** The [fluid family](../../src/resectionlab/physics/fluid.hpp) is qualified by
[its tests](../../tests/test_physics_fluid.py); the parameters, with their evidence levels, are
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
([tests](../../tests/test_physics_fluid.py), `test_f6_*`). Expected values come from the analytic laws, with the numbers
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

**Vessel wall cutting (F6c, December 20).** The checks were frozen before the law ([tests](../../tests/test_physics_cutting.py),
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
  with the same bytes as the full rebuild ([record](../rehearsal-performance/26-main-thread-work-proportional-to-change-a12.md#bleeding-supply-and-steady-flow-f6-december-20)).
- **F6 check e** passed without measuring its graph clause. It is now e1, a bounded work check that passes, and e2,
  a strict expected failure until a `graphBuilds` counter and the reuse exist.
