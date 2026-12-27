# Simulator qualification · Qualification status (Q1, December 14)

Part of [Simulator qualification](../simulator-qualification.md).

### Qualification status (Q1, December 14)

One runner, [`scripts/physics_reference.py`](../../scripts/physics_reference.py), reads the manifest and runs every
case the native world can express through its public binding. Groups B to E use their unit tests' fixtures; group A and
the contact family's indentation block are built in the runner. Per case it writes the response, the reference, the
manifest's metric, the status with its reason, the resolution, the change under dt/2 (80 Hz) and h/2, the parameters
with their evidence, and the experimental dispersion. The dispersion sits beside the error and never widens a gate.
Results go to `testcases/outputs/sandbox-20261214/q1/` (git-ignored); `--merge` assembles `results.json` and
`results.md`. [`tests/test_physics_reference.py`](../../tests/test_physics_reference.py) asserts today's status of the
fast cases and both tensile refinements. This table includes Q2 for groups A and B and indentation,
and Q3 for D1, D2, E4a and E4b. The original Q1 numbers and diagnoses remain below. Q1 used
`d9da6a23`. A5 and A1d also reproduced on two then-uncommitted builds (`29513dc4`, `2985d5f2`),
including an A5 run with the stale-source override. Q2 used matching builds without that override.
An unconverged trace is diagnostic only. None of these cases establishes clinical validity.
This table retains the linear brain results. [Q4](04-s11-solver-qualification.md#q4-regional-ogden-brain-december-15) compares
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
intact. The [experimental sheet](../rehearsal-performance/28-free-deformable-pieces-p3c.md#thin-stiff-layers-d2-december-20)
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
| Scalp flap and hinge | Along-flap stretch ≤ 8.78e−5 mm, torque error 0.0001% | **PASS** [gravity checks](../../tests/test_physics_gravity.py) |

The two non-gating probes (`--cases A2b,A5`) stay **NOT MEASURED**.
The 27G surrogate peak went from 2.857 to 3.124 N. Halving the step
changed it by 79.11%. The 25G and h/2 runs had 19 and 36 rejected
ticks. The A5 probe reached 6.60 mm in the 9 mm stroke but 324 of 380
baseline ticks failed (previously 166), with zero peak interface
load and no demonstrated layer specificity. Those are diagnostic
outputs. Neither the missing needle data nor the missing stack
reference is supplied by this experiment.

#### Brain-dura coupling and reduced soft problem (S16)

The [S16 record](../rehearsal-performance/31-combined-build-on-a-quiet-machine-i1.md#brain-dura-coupling-and-a-smaller-soft-problem-s16-december-21)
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

[Model, measurements and limits](../rehearsal-performance/33-contact-round-trip-on-the-default-renderer-r2.md#coupling-made-sound-s18-december-21).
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

Frozen December 20 separately from A–E. Run [gravity](../../tests/test_physics_gravity.py)
and [soft](../../tests/test_physics_soft.py) with `-k p3c`. Before implementation,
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
These are synthetic fixtures. [Two hidden attempts](../rehearsal-performance/28-free-deformable-pieces-p3c.md#free-deformable-pieces-p3c-december-20)
freed zero resolved brain elements. The ordinary-control demonstration
remains **FAIL**. The [mixed runs](../rehearsal-performance/28-free-deformable-pieces-p3c.md#p3c-promotion-gate)
also failed the time and convergence gates. Neither ordinary mixed
run stayed free of mobile dura, so no comparison without any mobile
soft component is available.

#### Released instruments and coupled impact (P3b)

**P3b2, December 20.** New worlds use `bodySoftRevision=1` (one-way
support by retained anatomy). The unchanged prepared drop slept after
0.1 s with 1.67e-12 mm depth. Cut cube, entry cube and fleck fell 1, 1
and 3 mm. The prepared CUSA press differed from the full solve by at
most 9.36e-7 and 4.51e-8 relative for contact 1 and 4 (limit 1e-6).
The new [edge test](../../tests/test_physics_contact.py) recovered within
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

The coupled block tests explicitly declare revisions 2, 3 and 4. The six earlier
failures and timings below describe revision 2, selected on
fresh Sandbox starts by `RESECTIONLAB_NATIVE_BODY_SOFT=2`.

For diagnosis, run [native_tick_trace.py](../../scripts/native_tick_trace.py)
with `RECORDING --replay --contact-history FIRST LAST --out REPORT.json`.
Tick numbers are inclusive. Each region records rebuilds, body and tissue
forces, changed row indices and gaps, friction on inactive rows, and CG
residuals by round, including trials. The [held cut](../rehearsal-performance/15-native-real-time-defects-s4.md#held-cut-contact-diagnosis-s15-december-20)
also uses each round's active rows, component CG coefficients and tool
origins (hand, placed id, cell, sub-sample or −1 for merged, interior).
`removedBits` lists the cell and newly cleared mask on this tick. Use a
separate run for budgets.
The [trace test](../../tests/test_physics_gravity.py) checks unchanged state.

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
the four [block checks](../../tests/test_physics_gravity.py) at their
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

With [sheet 2 on the same intact drops](../rehearsal-performance/28-free-deformable-pieces-p3c.md#thin-stiff-layers-d2-december-20),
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
[reference scan](../../src/resectionlab/reference_paths.py) is selectable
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

**Experimental revision 4, December 27** (`RESECTIONLAB_NATIVE_BODY_SOFT=4`, [rigid_soft.hpp](../../src/resectionlab/physics/rigid_soft.hpp)).
A heavy body is an unknown of the tissue's own implicit step, with contact rows no stiffer than its inertia warrants. Bone enters the
same step as fixed supports. Light bodies, and all bodies in a tick in which a hand reaches one, are moved by the collision pass
against the displaced surface, and every impulse that surface takes becomes the tissue's load in its next solve. Impact on tissue is
inelastic: a rebound shorter than the 25 ms step is not resolved. Friction 0.4 and e = 0 stay ASSUMED.

**PASS on blocks** ([tests](../../tests/test_physics_gravity.py), 40 Hz, 2 kPa brain). Row e of the table below at its original tolerances
(Hertz sphere 0.314 against 0.357 mm and 10.0 against 10.5 ms, refinement at most 2.3 %). A 10 g rod dropped or thrown at 0.3 m/s changes its momentum in every tick by its weight less the reported load (1e-9 N s),
never gains energy, overlaps the tissue by less than 0.1 mm and ends carried to 1 %. A rod half on bone loads the brain with its share. A bone flap on dura loads
it with its weight, sleeps, and falls when the dura is cut. A 1.9 mg fleck dents brain by less than 0.1 mm: it makes no tissue
deformable and loads what already is.

| Case on this block set, one Windows PC | Revision 2 | Revision 3 | Revision 4 |
| --- | --- | --- | --- |
| 30 g rod at rest on brain: load / weight, overlap mm, median tick ms | 0.99, 0.088, 494 | 0.20, 0.109, 180 | 1.00, 0.083, 120 |
| The same dropped 10 mm | 1.00, 0.106, 358 | 0.21, 0.123, 59 | 1.00, 0.087, 164 |
| The same dropped on dura over brain | falls through the block | 0.26, 0.125, 137 | 1.00, 0.002, 31 asleep |

**FAIL on the prepared start** (the start of a December 25 session, right handpiece let go 8 mm above its place, or the left retractor). Revisions 1 and 3
end with both tools asleep on tissue that stands like bone and carries no load. Under revision 4 the 165 g handpiece sinks through the brain, overlaps tissue by
0.98 mm (0.97 mm in the collision pass), and takes 745 ms per tick (p95 2.0 s). The 47 g retractor falls across the head, makes 21,392 elements
deformable and takes 102 s in one tick. With no free body the law costs nothing: a held handpiece
pressed 3 mm in takes 5.4 ms (p95 11.9).

**FAIL on a held block** (independent review, December 27; not reproduced by this unit). With revision 4 on, 256 of 256 sampled tissue
centres lay inside the held block on the first loaded tick, and 196 were still inside by up to 0.142 mm after settling, while the rigid
contact reported a depth of zero. That is over the 0.1 mm that the rods above keep, and the reported depth cannot be trusted to show it.
The cause is UNKNOWN.

Tick ms, median and p95, over up to 60 ticks from the first touch on a 64 × 64 mm brain block (25 ms gate). At revision 4 the 5 rods
ran 9 ticks and the 50 chips 3 before the 12 s limit of a case:

| Bodies | Revision 1 | Revision 3 | Revision 4 |
| --- | --- | --- | --- |
| 1, 5, 50 flecks of 1.9 mg | 0.01 / 0.2, 0.01 / 1.1, 0.01 / 9.9 | 22 / 40, 45 / 66, 249 / 326 | 0.01 / 0.2, 0.01 / 1.0, 0.03 / 12 (carried as by bone) |
| 1, 5, 50 bone chips of 0.4 g | 0.01 / 0.2, 0.01 / 0.9, 0.01 / 16 | 25 / 41, 84 / 113, 681 / 997 | 29 / 43, 184 / 289, 5,824 / 6,694 (0.73 mm overlap) |
| 1, 5 rods of 30 g | 0.01 / 0.1, 0.01 / 0.6 | 77 / 106, 377 / 555 | 108 / 138, 1,432 / 1,883 |

To become the default it needs both prepared drops within 0.1 mm and 25 ms. That takes a bound on how much tissue a long instrument
makes deformable (scalp on bone needs none), a cheaper joint solve (6 to 16 contact rounds against 3 for a held tool), and a brain that
fails under a concentrated load: on this elastic one nothing stops a handpiece standing on its tip. Recordings keep the revision they
carry.

**Original P3b measurements (coupled revision 2).**
Frozen separately from A–E in [rigid](../../tests/test_physics_rigid.py) and
[gravity](../../tests/test_physics_gravity.py) (`-k p3b`). Parts are additive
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

The [manifest](../../manifests/physics-reference-cases-v1.json) records the source tables and locators in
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

**Tool contact.** See also the [S10 patch comparison](04-s11-solver-qualification.md#s10-contact-qualification-december-16).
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

**Keep solver 1.** The [synchronous factor trial](../rehearsal-performance/15-native-real-time-defects-s4.md#held-cut-contact-diagnosis-s15-december-20)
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
