# Rehearsal performance · Free deformable pieces (P3c, December 20)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Free deformable pieces (P3c, December 20)

**FAIL on the exposed PTNT_9458 start.** Two hidden, ordinary-control
CUSA attempts around the cortex at voxel (80, 78, 95.48), with free
soft 2. First a square sweep and an undercut, then opposed tilted
channels and a crosscut. Both used the session harness with a local
key and tray programme, including a press with drive off, withdrawal,
and tumor forceps. Neither formed a lasting grip. The second hold
reported loss of material. Both sessions stopped cleanly. Neither is
a full mixed programme (the standard verifier exited 2). The first
used 6902efef and the second 06170332, including the newer stroke query.

Native tick p50 / p95 / max in ms from the complete aligned traces.
Exchange is part of the grasp interval. Load is the one-minute reading
at session start and end. Swap stayed at 887.31 MiB.

| Phase | 1440 × 900, load 2.72 → 6.10 | 1050 × 720, load 9.58 → 9.10 |
| --- | --- | --- |
| Before | 0.35 / 0.48 / 0.76 | 0.39 / 0.59 / 1.06 |
| Perimeter or channels | 16.19 / 37.41 / 71.93 | 7.68 / 22.36 / 63.04 |
| Undercut or crosscut | 26.96 / 74.56 / 137.31 | 6.67 / 12.48 / 39.50 |
| Settle interval | 17.27 / 31.83 / 43.66 | 5.61 / 6.50 / 6.64 |
| Press | 16.52 / 30.25 / 35.30 | 4.52 / 6.76 / 8.58 |
| Withdraw | 18.04 / 41.75 / 126.55 | 20.63 / 23.37 / 34.39 |
| Exchange | 4.36 / 30.13 / 43.57 | 20.67 / 23.83 / 39.65 |
| Grasp attempt | 19.64 / 32.08 / 49.09 | 21.06 / 49.09 / 79.62 |
| Lift and extraction | NOT MEASURED | NOT MEASURED |

Exact replays counted 7,517 and 4,853 removed sub-samples in the
outcomes, respectively. Neither had a mobile brain element on any
of 1,596 or 1,845 ticks. Inspected field stills in the optional HDD
archive `qc/sandbox-20261220/p3c/` include `p3-settle-field-1440x900.png`
and `p6-forceps-field-1440x900.png` (jagged rim and a red floor),
`p2-crosscut-field-1050x720.png`, `p4-press-field-1050x720.png`
and `p6-forceps-field-1050x720.png` (two openings, thin stretched
strip, angular edges, tip obscured). No visible free-piece recovery,
hanging or transport could be judged. A further attempt needs a
verified remaining bridge and a reachable stroke under it. The display
also lacks a displacement per virtual piece in a shared cell. The
[producer](../../src/resectionlab/physics/soft.cpp) selects the most
occupied piece for one cell-centre displacement. The
[viewer](../../desktop/src/viewer/nativeWorld.ts) interpolates across
neighbours. A separated face needs piece-specific ownership and
interpolation confined to that side.

Separate native gate, same start with six scripted box cuts isolating
one 2 mm cortical element before launch (`RESECTIONLAB_NATIVE_START_EDITS`).
`native_tick_trace.py --native` passed at load 5.57 → 5.00, swap
887.31 MiB, 241 ticks, 1.08 / 6.66 / 16.83 ms, zero tick-thread Python
calls or entries. Exact replay retained the element throughout, no
failed brain solves, final zero rounds, peak reported penetration
0.0000104 mm. This only verifies the staged case.

#### P3c promotion gate

**FAIL.** Keep `RESECTIONLAB_NATIVE_FREE_SOFT=2` experimental. Matched
source exports of 06170332 with the same renderer, using the pre-P3c
physics files from cb59a3bc for the controls. Hidden 120 s mixed
sessions, seed 20261203, swap 887.31 MiB throughout. Count aligned
ticks in the first 120 s after the harness exclusions. The last column
uses every complete active 10 s interval outside `hold-cut`. No
post-hoc cuts around slow ticks. High loads make these results
indicative. The first control at 1440 lacked the source file the
trace aggregator imports, so it was discarded and repeated.

| Start and viewport | One-minute load | ticks/s | Tick p50 / p95 / max, ms | Worst outside held cut, ticks/s |
| --- | --- | ---: | --- | ---: |
| Control 1440 × 900 | 4.05 → 3.03 | 40.00 | 2.34 / 14.23 / 64.55 | 39.7 |
| Opt-in 1440 × 900 | 5.25 → 4.39 | 37.03 | 3.35 / 54.48 / 103.18 | 15.7 |
| Control 1050 × 720 | 5.18 → 4.06 | 39.78 | 2.72 / 16.65 / 115.46 | 37.0 |
| Opt-in 1050 × 720 | 4.18 → 5.08 | 14.38 | 15.25 / 328.05 / 564.62 | 2.2 |
| Scripted free element 1050 × 720 | 5.67 → 7.97 | 10.93 | 28.16 / 513.32 / 2549.94 | 1.1 |

**No-piece comparison NOT MEASURED.** In exact replays of both ordinary
opt-in sessions there was no free brain or scalp piece, but as many
as 22 / 20 mobile dura element keys. The two shorter cutting attempts
also activated dura (15 / 22 keys). Those counts include entry on box
growth. They do not prove a new detachment from an operation. Different
actions and runtimes preclude attributing the whole slowdown to a
single change.

**Time advancement FAIL.** In the ordinary smaller run the dura region
reported a failed solve on ticks 1546–2011, with 24 rounds on 465
of those 466 ticks. With the scripted element, the brain region
failed on 250 of 1441 recorded ticks, dura on five. Peak reported
dura penetration was 0.10274 mm on a failed tick (0.02635 mm peak
on converged ticks with mobile dura). These are whole-region readings.
A failed trial does not commit its displacement, but after the retry
limit the world clock can advance past unfinished regional time.
Even a successful first substep can precede a failed second half.
The 39.6 ticks/s gate fails. Next investigate the active rows on those
ticks, a descent check for changing pressure sets and an atomic failure
path for the entire tick. Contact discovery still needs moving surfaces
for separated pieces, including the geometry seen by fluid.

The requested tests including fast reference cases gave 417 passed,
seven skipped (six optional performance cases and the older
persistence start), one failed. At 120° and 2.79 N/mm the third scalp
incision lost 0.57 mm of depth against a 0.05 mm allowance. Repeated
on both builds with the default law, both gave depths 3.74, 4.77,
4.20, 4.75 and 5.77 mm (loads 2.53 → 2.68 and 2.68 → 2.77).
All 33 reference tests passed. Eight frozen recordings matched
exactly at four workers, 49,266 ticks (load 4.09–5.18). See the
[fixture table](../simulator-qualification/03-qualification-status-q1.md#free-deformable-pieces-p3c).

### Thin stiff layers (D2, December 20)

**Measured before changing the law.** Replayed the original commands at
four workers. At each step recorded source and nearest retained sample
(cell and sub-sample), label, ties on the embedding piece and every
change of side within the solve. All four final digests matched. These
are counts from instrumented runs, separate from performance timings.
Probe and summaries under local `testcases/outputs/sandbox-20261220/d2/`.
The production trace already records round changes and gaps.

All four use soft law 1. An attached bone face contributes four
bilateral three-axis springs until released. A cut through the active
box has a far-field spring where material continues. Neither changes
side during a solve. No sliding faces on the two layers and no paired
moving interfaces (those require soft 4). The unilateral rows are
tool samples, moving bodies, mobile faces swept across retained cells
in free-soft 2, or corners against the nearest **rest** sample of
another material, including brain. A bone sample can also occur on a
tied piece. Counts below average over all ticks. Each entry gives
rows assembled for the first dynamic solve / changes within it.
Rest contributes zero work. Ties count faces. Brain includes tumour.

| Recording and range | Layer | Ties | Bone | Brain | Vessel | Tool | Body or swept |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Held cut 4583–4864 | Dura | 11.6 | 15 / 7.6 | 615 / 588 | 5.1 / 0.06 | 39 / 2.8 | 0 |
| Held cut | Scalp | 8.6 | 16.7 / 2.6 | 0 | 0 | 0 | 0 |
| Suction 279–283 | Dura | 47.6 | 146 / 76 | 2,392 / 2,335 | 494 / 247 | 0 | 245 / 533 |
| Suction | Scalp | 229 | 4,377 / 8,662 | 0 | 0 | 0 | 1,196 / 2,546 |
| Bipolar 2737–4124 | Dura | 0 | 0 | 879 / 31 | 2.1 / 0 | 0.12 / 0 | 0 |
| Bipolar | Scalp | 0 | 0 | 0 | 0 | 0 | 0 |
| P3c 1546–2011 | Dura | 0 | 0 | 67.5 / 39.3 | 11.6 / 9.6 | 3 / 0 | 313 / 413 |
| P3c | Scalp | 0 | 0 | 0 | 0 | 0 | 0 |

* **4c1647b9.** The 227 dura solves cost 2,345 rounds and 72,568
  component CG iterations. The nearest sample is chosen once per solve.
  Its tangent plane starts active for negative clearance at the current
  deformation. Rebuilding does not count as a change. Of 167,842 anatomy
  changes, 137,240 retained the previous pair, 25,238 switched nearest
  target and only 2,183 involved a tied piece. None within 1e−14 mm of
  zero and 416 within 1e−10. Only 23,190 net state changes. Simultaneous
  activation and unloading repeatedly reverse as the sheet equilibrates
  against the stiff penalties (25 E s). Tick 4589 went from 787 active to
  862, 729, 610 and ultimately 361 in 21 rounds including seven damped
  steps. The search stayed fixed throughout.
* **82812962.** By the fifth tick after release the dura had 1,225 body
  rows. Both layers ran out of rounds. Of 43,310 scalp bone changes
  across this impact, 36,865 involved tied pieces.
* **db01df8b.** All 466 steps failed with 20 mobile pieces. Including
  retries, 13,515 attempts and 2,760,152 flips of swept rows. On 453
  final attempts one such row still changed in round 24 despite a
  linear residual under 1e−8. Tick 1547 repeated tick 1546's final
  violation of 7.225e−8 mm.
* **830c7a06.** 1,041 solves in 1,388 bipolar ticks, 3.37 rounds and
  194 CG iterations per tick. The rounded zero is 0.48 external rows
  per tick, genuinely zero after 3100. At 3300 there are 1,184 internal
  rows and a four-tick cycle
  (378/390/380/391 active). 37–47 nearest targets change between ticks
  3298–3310. Four ticks back the targets match and the field differs
  by less than 4e−14 mm. Travel 1.048e−5 mm exceeds
  the 1e−5 rest threshold. Two ticks back differs by 1.55e−7 mm
  (threshold 1e−9). The 43,107 changes are all against brain or tumour.

**Spectrum.** Captured the final dura tangent and applied one V-cycle B
to every unit vector. At 4589, 4610, 4789 and 3300 the spectral condition
numbers (thousands) with active rows were 351, 77, 102, 28.6 and without
them 1,289, 1,238, 148, 153 (mass and bilateral terms retained). Active
rows stiffen weak modes. The standalone cycle has spectral radius
ρ(I−BA) 0.981, 0.981, 0.976, 0.984 respectively, κ(BA) 52, 55, 42, 63.
Aggregation doubles pitch on all three axes, including the single
element thickness (4589 went from 1,198 to 431 nodes).

**Bending.** The frozen [cantilever check](../../tests/test_physics_soft.py)
compares the signed mean end deflection under a transverse load and
a pure couple with [Purdue ME 323, cases 3 and 1, PL³/(3EI) and ML²/(2EI)](https://www.purdue.edu/freeform/me323/wp-content/uploads/sites/2/2023/10/Exam2-Equations-_Superposition_Fall-2023_10_27_2023.pdf#page=2).
A 20 × 2 × 1 mm strip at 70 MPa and ν = 0.45 gives 1.345 and
1.347 µm against 1 µm. With two then four elements through thickness
the ratios are 0.964/0.967 and 0.977/0.980, also for geometrically
similar scalp. Transverse shear takes 50%, 9.6%, 3.1% of the energy.
The one-element strip also loses essentially all bulk energy (centre
dilatation vanishes in bending). With ν = 0 its first ratio is 0.927.
There is parasitic shear but the net error at ν = 0.45 is excessive
compliance. Frozen A2a starts at two elements. At h/2 the first tear
moves to within 0.085 mm of the clamp at 8.98% gauge strain vs 10.17%
at h, with midplane motion below 2e−8 mm at h/2. Its earlier failure
is sensitive to a local peak near the clamp even without bending.

**Sheet revision 2, experimental.** Select `RESECTIONLAB_NATIVE_SHEET=2`
on creation, `--law-override sheet-2` for replay or `--sheet-revision 2`
for reference cases. The original law remains revision 1. Only the
elastic regions named dura and scalp change. The single-element bending
error calls for correcting both missing dilatation and spurious shear.
[Wilson's nine incompatible modes, equations 6.14–15](https://edwilson.neocities.org/bookshelf/2005/2005%20Chapter%206.pdf#page=8)
enrich each affine brick by three vector displacements proportional to
1−ξ², 1−η² and 1−ζ². Integrate the full elastic energy at eight points
and eliminate those amplitudes locally, once per reference geometry.
Orthogonality of the gradients reduces the local inverse to three
acoustic tensors. The original solver, mass, corotation, nodal
kinematics, embeddings, centre strains and tear rule remain. Solver 1
only. No relaxation branches on the sheets.

The contact surface uses a separating plane of the grid-aligned
sample boxes. A slide along a face preserves its normal and offset.
Each material corner remembers its retained partner and face and uses
the last converged active flag for that pair. Nearest-centre search
still checks for erased material and closer obstacles, preferring the
previous partner on a tie. At most one archived pair per tested corner
(8 per cell). For a counterface declared in another soft region,
the static contact pressure uses its compliance in series with the sheet's
(`1/k = 1/k_A + 1/k_B`, each from the original contact scale). A rigid
counterface adds no compliance. The counterface still stays at rest
under soft law 1. This cannot transfer motion across the interface.
The separate swept free-piece law retains its penetration check. Ties are compliant springs and only 1.3% of held-cut
changes involved tied pieces, so bone rows remain on tied pieces too.

**Checkpoint diagnostics, not promotion gates.** Force and couple
ratios at one, two and four elements become 0.980/0.986,
0.979/0.985 and 0.983/0.988. From just before tick 4582, using the
sheet stiffness alone for all counterfaces left 3/282 dura failures
(56, 7 and 1 changes on the final round). With series compliance,
0/282, mean tick 27.36 ms, p95 58.93 ms, mean dura step 8.54 ms.
The price is substantial indentation into the static proxy (median
0.0049 mm, p95 0.141 mm, peak 1.191 mm). From 3281 the bipolar cycle
stops with either law. Both fail all five P3c probes from 1546.
Load 8.69→4.96, swap 4194→4194 MiB on the second run. No solver or
round limit changed. The swept mobile faces and motion of both
sides of the interface still need work.

**Which difference would matter at the field?** A surgeon needs to
elevate the attached sheet, cut it and reflect a flap far enough to get
both tools past the edge. Excess sag can show a corridor where the
support should obstruct it. Penetration can conceal resistance. These
are consequences to test, not patient-specific predictions. The source
geometry is patient-specific. The [tension references](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026)
are population estimates (dura modulus 70 ± 44 MPa, scalp 22.5 ± 5.1).
They do not establish bending, adhesion or interface pressure in this patient.

| Candidate | Observable and decision | Cheaper substitute and evidence | Tick cost and decision |
| --- | --- | --- | --- |
| Attached tension membrane alone | A cut releases tension and permits reflection. The free edge also needs bending resistance during access. | Existing compliant ties already constrain the sheet until release. A tension-only membrane with no pretension has no linear bending stiffness under the frozen end couple. Hard attachment would lose the compliance and addresses only 1.3% of held-cut changes. | Not timed. Fails the couple mechanically, so retain the ties and finite thickness. |
| Condensed modes and persistent planes | Deflection under a tool affects how much edge clears its shaft. Sliding over a flat face should permit rest. | The original brick gives 35% excess bending at one element. The same nodal solve with local condensation gives about 2% error against beam theory. No independent evidence yet for interface force. | No added global unknowns. Dura step 8.54 ms in the checkpoint test. Worth keeping for comparison only given penetration. |
| More layers or a shell with bending and through-thickness coupling | More detail in edge curvature and load transfer could alter exposure under retraction. | Two ordinary bricks through thickness already bring the beam error under 4%. Condensation achieves that check without remeshing cuts, grips and fluid boundaries. No independent evidence the extra detail would change access. | Not timed. Two layers double element integrations at fixed in-plane pitch. A separate shell would require new cut and surface mappings. Defer. |
| New sheet preconditioner or a larger exact factor | Smoother response during a held cut, no intended change to flap mechanics. | [S15](15-native-real-time-defects-s4.md#held-cut-contact-diagnosis-s15-december-20) saved 0.32 s over 282 ticks (1.13 ms/tick) with small factors and failed field equivalence. A larger factor still has to follow changing pressures. | A larger factor is unmeasured. Even free dura solves leave 26.62 ms of brain work per held tick. Defer. |

**Where to spend the next tick budget.** In the uninstrumented bipolar
stretch, the dura averaged 17.86 ms solving plus 3.85 ms assembling
anatomy, brain 2.67 ms (load 7.27→5.66, swap 4335→4327 MiB).
Reusing a verified equilibrium after solving the contact cycle has
priority. Wake on changed support, loading, fluid, topology or adjacent
motion. Lack of a tool alone cannot establish equilibrium. In the
held cut the brain solved 282/282 times (load 6.50→6.60, swap
4383→4367 MiB). Test a smaller finely resolved zone around **both**
tools, held and newly cut faces, with adaptive refinement at high
strain. Carry the distant tissue response by a condensed or reduced
elastic boundary operator, rebuilding it when load paths change.
Check reactions, far-field motion, vessel positions and corridor
clearance before trusting a smaller region. Restrict any expensive
nonlinear corrections to where strain warrants testing them. Neither a
fixed outer clamp moved inward nor a fixed global basis is justified
by these measurements. No model or reference path was retired.

**Atomic failure policy.** A new world used failure revision 3 when this was written
(now [revision 7](31-combined-build-on-a-quiet-machine-i1.md)).
Soft 18 wraps the model archive and stores the policy and per-region
`fallbackTicks` and `rejectedSettles`. Revision 1 remains readable
for historical replay, including accepted failed fields or incomplete
free-piece steps. Replay the policy alone with `--law-override atomic-3`
or together with the new element with `--law-override sheet-2`. The
first atomic policy remains selectable with `--law-override atomic-2`.
Each override has its own expectation. The old `unconvergedTicks`
also counts rejected substeps, so use `fallback` for actual stops.

* A failed initialization, including a stalled or exhausted fixed-point
  iteration, discards all passes. Restoring a submerged brain alone
  left dry sag equal to wet sag (0.059 and 0.027 mm on the two starts).
  Retry one proximal gravity load from the entering state with the first
  pass's inertia term M/dt². Only a converged, non-inverted result can
  replace that starting geometry. Count the rejection either way,
  advance no time or dose and leave the region awake for dynamics.
  A guarded impact may still retry on its backing.
* Revision 3 adds one cold restart before arrest, only on a failed
  ordinary linear solve with solver 1 and an unchanged pressure set.
  A shallow hierarchy can underestimate the spectral edge. Use the
  same eight-node upper bound as on deep grids. Start the free DOFs
  at zero so a severed, unloaded piece starts at its exact solution.
  Reapply the operator and require the true residual and recurrence
  to pass the original tolerance. Both attempts count in CG work.
  The two unchanged [cutting checks](../../tests/test_physics_cutting.py)
  exposed this regression at `2a62a277`. Restoring just the old policy
  in that build accepted 9 failed indentation and 12 failed B1 steps.
  At indentation tick 72 the original recurrence stopped at 0.333 in
  4 iterations. With the retry it took 56 total to reach 9.08e−9.
  At B1 tick 255 the unloaded component ran 1,000 iterations to
  1.51e42. With the retry it took 1,047 total to reach 8.05e−9.
  Nodal motion and cut decisions matched through ticks 71 and 254.
  All 80 and 489 steps converged. Indentation reached 3.85 mm with
  no clearing (reaction below 0.00005 N). B1 carried 3.6, 1.8 then
  0 N. Counts include no relaxed tolerance or accepted failed state.
* A dynamic failure after all retries triggers a fully inelastic stop
  at the entering deformation on the current topology. No velocity or
  trial pressure survives. An external constraint supplies the stopping
  impulse, so this loses momentum and kinetic energy. No work is done
  during the ensuing hold. This is an ASSUMED numerical safety measure,
  not tissue behavior. Maxwell memories relax for the whole dt with
  the existing backward Euler law. Strain dose accrues on the held
  field. No material tear is inferred from the rejected trial.
* Only a transaction that can commit in stages needs a checkpoint.
  Both halves of a free-piece step and all partners of a layer solve
  succeed or roll back together, including history, strain dose,
  relaxation and cached pairs. A failed region stays awake.
  [Runner statistics](../episode-stream-contract.md) count stops even
  when intermediate frames are skipped.

With only the failure policy changed, zero dynamic stops in 49,266
ticks on the eight recordings, also zero in the extra 6,836 bipolar
recording ticks. Peak archived rejected-initialization counts for dura
in recording order were 1, 5, 5, 3, 5, 8, 5, 20 and 4. Scalp had one
in the held cut, brain none. After the bounded retry the two starts
sagged 1.244 and 0.654 mm dry and remained awake. Forced failures
covered the last active-set change, an inverted Ogden trial, held
stress relaxation, a layer pair and the second half of free fall.

**Blunt aperture check.** A bipolar must stop with tissue between its
electrodes so the operator can apply power at that opening. Closing
straight through the bed changes whether the tool can seal a wound.
Try one squeeze calculation per patch before introducing more
coupled solves. Repeating the full volume solve per aperture increment
might predict lateral extrusion, but the moving interface already
exceeds 25 ms in the held cut and there is no independent jaw force
curve to justify that cost. The simple check isolates closure and
sealing. It cannot validate expulsion of fluid or tissue.

Select `RESECTIONLAB_NATIVE_APERTURE=2` on creation. Move the tool at
its old opening, then sweep the closing parts in steps of at most half
a sub-sample and a quarter radius. Retained material between their
inside faces resists closure. For each slice of initial thickness w
and remaining fraction λ, the ASSUMED squeeze energy is
`k w² (λ² + 2/λ − 3) / 6` weighted by slice area. The existing whole
grip defaults are ASSUMED (k = 0.1 N/mm, force cap 1 N). Keep the
last admitted opening, including at the next command and after restore.
This local law omits lateral flow and does not solve a second tissue
field. Cutting edges retain their own law.

On the [clamped bleeding bed](../../tests/test_physics_contact.py) with
tips 0.5 mm deep, closing from 6 mm stopped at 2.85 mm (0.962 N).
Six 25 ms ticks at 5 W delivered 0.75 J with seal share 1. From 4 mm
the tips stopped at 1.778 mm (0.905 N), delivered 0.625 J and sealed.
The smaller patch had no cell below the desiccation threshold on tick
six. Both matched electrodes held at those distances. Half the force
cap stopped the same closures at 3.6 and 2.222 mm. Blunt forceps also
grasped at their admitted opening. This is a fixture, with no measured
jaw response or patient calibration.

**D2 addendum, the intact opening.** The long pause during the
off-plan scalpel pass is a search for anatomy around one isolated
scalp cell. Four workers, 1-minute load 4.69 → 3.71, swap 3,362 MiB.
In B1's checksummed `a16cf20e` (recorded digest `f2ea3dab`), ticks
17,561–17,665 take 386.76 ms mean, including 383.82 ms in scalp
anatomy and 2.09 ms in the solve. The first slow tick still has the
same 589 elements and 2,203 anatomical rows. At 17,560, eight nodes
of the brick containing cell 2887432 (label 2, the other seven cells
are label 4) move as much as 136.63 mm in one step. The only tool row
belongs to cell 3214785 and has zero force. The peak displacement
then reaches 138.88 mm. The linear residual passes (9.75e−9).
This is a nonphysical motion, even if the search can be made fast.

By 17,562 all eight nodes are held fixed for lack of support. The
existing massive-piece rule retains their velocity. At 17,562–17,565
the displacements are bitwise stationary, but eight interpolated
velocities still demand search radii of 60–101 voxels/tick, centred
around voxel (172, 8, 182) in a 157 × 157 × 189 grid. For each radius
the ring loop scans the entire cube to find its shell. Without early
termination those eight queries visit 908 million loop positions.
The stale velocity persists through 17,665. The scene's declared
scalp ties to labels 4 and 5 do not guarantee a surviving tie on this
piece. On switching to sheet 2 at tick 17,543 the same commands to
17,561 instead peak at 11.20 mm displacement. This local comparison
does not establish stability on a whole opening.

The drill probe with scalp cleared over the flap (B1's
`prof_drill.py`, 160 ticks, sheet 1 then 2, four workers) hit
2,342 dura anatomy rows on step 60. Sheet 1 soft p50/p95/max was
3.76/39.22/68.69 ms. Sheet 2 gave 5.10/7.83/63.16 ms. Whole ticks
went from 8.08/42.43/84.57 to 8.80/12.89/79.04 ms. A short spike
remains when the drill reaches the inner table. Load 3.6–3.7,
swap 3,362 MiB. This fixture does not time the desktop.

The [strip runner](../../scripts/physics_reference.py) stops on a
rejected step. An absent reaction cannot count as zero load after
a cut. It reports the accepted prefix and the stopped runs and
fails the case. For sheet 2, dura h/2 stopped after tearing on step
111 with relative residual 0.00814.

**Anatomy search repair.** The recorded off-plan scalpel pass now
runs at 40.0 ticks/s over every modelled 10 s window inside ticks
17,500–17,999. Four workers, load 2.94–3.21, swap 3,909 MiB.
Over the 105 slow ticks, mean/p95/max are 20.04/21.45/33.15 ms,
two over 25 ms. Anatomy averages 17.15 ms. The entire 29,454-tick
opening has p95 18.29 ms and still has a 35.7 ticks/s window elsewhere.
The original digest `f2ea3dab` is unchanged, including the unrealistic
displacement. This performance change is independent of sheet revision.

For radii greater than two voxels, intersect the original query cube
with the image and bisect its longest side, visiting the nearer half
first. A lower bound on the distance to any retained sample is the
distance in voxels to the box of possible centres times the smallest
singular value of the affine's linear part. Prune boxes beyond the row
margin plus travel and sample radius, or strictly farther than the best
sample. The same eligibility and tie tests still decide every row.
The traversal uses logarithmic stack space and no cache. Select the
original nested rings with `RESECTIONLAB_REFERENCE_PATHS=soft-anatomy-rings`.
[Both sheet laws](../../tests/test_physics_soft.py) compare every digest
through a sweep out of the image and back past an edited surface.

For repeated long searches against static anatomy, keep up to 64
results. Reuse requires the same source region, other-layer policy,
grid revision, point and travel. Moving sheets and paired queries
continue to search. Within a source cell, a retained centre can win
without scanning its neighbours only when a strict affine lower
bound excludes every other centre. Otherwise scan in canonical order.
Select the preceding box traversal with
`RESECTIONLAB_REFERENCE_PATHS=soft-anatomy-boxes`.
The [partial edit and restore check](../../tests/test_physics_soft.py)
compares both sheet laws and worker orders. For the blade's inverse
map, bins one search radius wide replace half-radius bins. Select
`cutting-fine-buckets` for the original search and run the
[deformed draw comparison](../../tests/test_physics_cutting.py)
with `-k draw_on_deformed_sheet` to check every tick.

**The drill jumping on the next command.** D1's unpowered drill can
leave the head between a touch and the operator stopping. The
four-worker replay of `cafb93a8` with `--restore-at 7829` reproduced
`15188e4025e2`. At revision 7829 the solver reported 117.553 N and
the hand had no stiffness estimate yet. With a 2 N/mm hand spring,
the next normal equilibrium was 58.78 mm from the command. The 10 N
hand cap applied only after the sweep. The accepted tip travelled
57.233 mm to (−13.762, 1.736, 127.738) mm on the stop at revision 7830.
Applying Contact 8 from the identical state gave the same result.
It limits the return of an already deflected hand after a stiff stop,
tool contact or grasp. It does not limit this new soft reaction.

Select `RESECTIONLAB_NATIVE_PROJECTION=2` for the experimental Contact 11
law. Bound the motion driven by the last soft or body reaction **before**
the obstacle sweep. At excess load the limit is the commanded travel
plus the declared recovery distance. Within the force envelope allow
at least the existing steering speed of 15 mm/s in that bound. This
uses the hand's kinematic limits as an ASSUMED response to pressure.
It does not measure recoil or fix the underlying contact pressure.
The aperture law is independently selectable.

From the identical 7829 state this gave 0.175 mm of travel (0.125 mm
command plus 0.050 mm passive recovery) and the tip stayed in contact.
Limiting only the excess load had left 4.43 mm jumps during the
approach. Keeping a spring offset on loss of contact still caused a
1.24 mm jump back on the next tick. Contact 11 releases the spring
when the projected tip leaves the tissue. Replaying the approach
from 7089 through 7900 with restore at 7829, the largest movement
was 0.375 mm. The stop itself moved 0.086 mm. Load 2.98 and swap
2,691 MiB. [Probe tests](../../tests/test_physics_contact.py) cover
40 and 80 Hz, both sides of the cap, restore and release into air.

A new world takes Contact 12 (projection 3) since December 23. It keeps the
bound and adds the four rules of the [stream contract](../episode-stream-contract.md),
found in recorded operations of the app. Largest step of a tool in one tick,
from the recorded states:

| What happened | Before | Contact 12 |
| --- | --- | --- |
| Retractor drawn out past a loose piece that had stopped it for six ticks | 2.32 mm | 0.42 mm |
| Cutter pressed on tissue against the held retractor, out and back every other tick (336 mm in 175 ticks) | 4.93 mm | 0.13 mm (4.6 mm in 175 ticks) |
| Cutter pulled back after it had leaned on the retractor | 1.53 mm sideways | 0.18 mm |

The 14 frozen recordings, which carry the earlier law, still reach their
recorded digests. The reference statuses are unchanged. The layered needle
case A5 (no gate, reference NOT MEASURED) does change, because its earlier
number was a throw of the needle, tick by tick under the same 1 mm/s command:

| A5 | Earlier law | Contact 12 |
| --- | --- | --- |
| Largest step in a tick | 63.9 mm | 0.375 mm |
| Deepest tip | 5.38 mm, reached by a 3.15 mm step in tick 234 | 4.23 mm |
| What follows | tick 235 throws it 58.5 mm out of the head with 199.6 N, and it hangs in air to the end | it stays in the scalp |
| Peak force | 199.6 N at the throw, 67 N in the scalp | 105 N in the scalp |
| Unconverged ticks | 13 (nothing is touched after tick 235) | 86 |

Contact 11 gives nearly the same (4.13 mm, 108 N, 91 ticks), so the bound on
motion makes the difference, not the four new rules. Above 60 N the needle
still steps 0.375 mm in and out under Contact 12 (9 ticks over 0.1 mm); a
held retractor carries about 0.06 N.

Two results are worse under Contact 12, the bound again and not the four rules;
both [gravity tests](../../tests/test_physics_gravity.py) keep the earlier law's
case and expect the default's to fail:

- **A blade through a small piece floating free** (24 mg, nothing behind it).
  It can leave the blade before the last strip is cut. Two halves at 40 Hz:

  | Blade speed, mm/s | 1 | 2 | 4 | 8 | 15 |
  | --- | --- | --- | --- | --- | --- |
  | Projection 1 | yes | no | yes | yes | yes |
  | Contact 12 | yes | no | no | no | yes |

  At 640 Hz both laws leave one piece at 2, 4 and 8 mm/s and two at 15, so the
  earlier law's halves at 4 and 8 came from its long ticks. Failure revision 7
  leaves one piece at 4 mm/s under projection 1 too, so that test case declares
  failure revision 6.
- **Forceps on a scalp flap 9 mm thick.** The grasp ends with `GRIP_TEAR` in all
  14 placements, at once in 13 and after one tick in the other. The earlier law
  did not lift it either: of the same 14 it held two, one after throwing the
  forceps 4.99 mm out as they closed, and raised the flap 0.53 mm at most.

**D2 promotion gates.** The operator can finish the bipolar stretch
and the off-plan incision inside the replay timing budget. Cutting
beside a loaded retractor still stalls. The experimental sheet also
worsens the scalp strength error on the [frozen checks](../simulator-qualification/03-qualification-status-q1.md#thin-stiff-layers-d2-december-20).
Keep sheet 1 for new worlds.

The following are four-worker unpaced replays. Each pair is whole-run
tick p95 in ms / minimum modelled ticks per second over all 10 s windows.
The gates require ≤25 ms and ≥39.6. The [native replay budget](15-native-real-time-defects-s4.md#native-replay-budget-december-20)
uses the full sequence of measured ticks. All ten original SHA-256 digests
match after the anatomy search change. The third column uses the
unchanged log with `--law-override sheet-2`, solver 1 and failure policy 3,
with its own separate expected digest. Digest prefixes are hexadecimal.

| Recording | Recorded | Sheet 2 | Recorded / sheet 2 digest | Sheet 2 timing |
| --- | --- | --- | --- | --- |
| `4c1647b9` | 30.84 / 11.6 | 20.32 / 34.6 | `93f1938e8ba7` / `01c031fba01b` | FAIL |
| `cea67453` | 12.33 / 39.7 | 12.24 / 39.8 | `1f0512dce9a7` / `0a239893f718` | PASS |
| `02d3d177` | 12.87 / 39.8 | 12.80 / 39.8 | `1e624a95ac47` / `51b652a06080` | PASS |
| `94347450` | 4.78 / 39.9 | 4.80 / 39.9 | `c7b0d883a4bf` / `57be79f278c1` | PASS |
| `bda8d72f` | 12.16 / 39.7 | 12.11 / 39.7 | `3b1edce23661` / `09932cd376f2` | PASS |
| `afa3872c` | 13.17 / 39.7 | 10.02 / 39.8 | `c2a73c18a9fb` / `5d2bbdeeb948` | PASS |
| `cafb93a8` | 12.16 / 39.0 | 15.85 / 29.4 | `15188e4025e2` / `8e91a31bbf0e` | FAIL |
| `c61b8715` | 17.12 / 22.8 | 16.20 / 34.7 | `f9872c3cdfcc` / `6014ae6dfbba` | FAIL |
| `830c7a06` | 33.79 / 29.1 | 13.26 / 37.5 | `96225e068fb3` / `519e0edc9e19` | FAIL |
| `a16cf20e` | 18.29 / 35.7 | 19.83 / 39.1 | `f2ea3dab5c80` / `600c94c3e32a` | FAIL |

Load and swap in MiB at run boundaries for rows 1–9 were 3.86–7.26
and 3,909 recorded, 2.56–4.02 and 2,917–2,925 sheet 2. Row 10 had
load 2.92–3.21 and swap 3,909 for both. Rows 1–9 on sheet 2 preceded
the anatomy search speed change. The recorded and sheet 2 runs were
separate, so small timing differences are inconclusive. The large
regression on `cafb93a8` fails the no-slowdown gate.

* **Held cut FAIL.** For 4583–4864, mean/p95 59.46/129.47 →
  27.25/57.96 ms. Dura consumed 42.7% of the new mean (8.47 ms step
  and 3.17 ms anatomy), still comparable to brain (8.47 ms step).
  Dura took 1,069 rounds and 26,340 CG iterations in 240 solves.
  Peak penetration of the stationary proxy was 1.191 mm. Faster
  convergence alone does not establish a credible interface.
* **Bipolar stretch PASS.** Ticks 2737–4124 went from p95 36.75 to
  13.21 ms, worst 29.1 to 39.8 ticks/s. Dura dropped from 1,041 solves
  to 18 (35 rounds, 2,380 CG iterations). Its step plus anatomy fell
  from 20.04 to 0.171 ms per tick, 76.8% to 2.3%. No dynamic stops.
* **Off-plan incision PASS on p95 and rate.** Ticks 17,561–17,665
  under sheet 2 had mean/p95/max 16.90/20.46/27.35 ms. Two were over
  budget. Scalp anatomy averaged 10.34 ms and the step 5.61 ms.
  The enclosing 500 ticks modelled at least 40.0 ticks/s. Peak scalp
  penetration was 0.250 mm there and 2.056 mm across the opening.
  The [burr probe](#thin-stiff-layers-d2-december-20) also met the
  p95 target, with an isolated 79.04 ms tick remaining.

**Hidden mixed sessions, FAIL.** Hidden Electron harness, native 40 Hz,
seed 20261203, `--mixed-session`. All four sessions completed. The tick
traces cover every revision and the session clocks align to ≤0.25 ms.
The full active time omits the harness's pause and Reset intervals.
The slowest windows below remain the slowest when the held cuts are
also excluded. Column 5 gives their start in seconds since session
start. Dynamic stops are ticks that used the whole-step fallback.
The load is the one-minute average and swap is in MiB, at launch
and exit. These are measurements of different interactions.

| Sheet 2 session | Tick p50/p95/p99 ms | Stops | Worst 10 s, ticks/s | Start and activity | Load | Swap |
| --- | --- | --- | --- | --- | --- | --- |
| Free-soft 2, 120 s, 1440×900 | 12.28/50.10/251.90 | 128 | 2.6 | 69.00, cutting and probing | 10.91→5.60 | 3,901 |
| Free-soft 2, 120 s, 1050×720 | 9.90/65.32/119.89 | 1 | 9.9 | 49.55, exchange and fluid | 5.60→9.09 | 3,901→3,893 |
| Sheet only, 240 s, 1440×900 | 3.50/19.03/40.38 | 0 | 37.0 | 210.37, exchange and bleeding | 9.09→3.18 | 3,893→2,851 |
| Sheet only, 240 s, 1050×720 | 4.16/22.33/46.07 | 0 | 36.6 | 147.52, bone approach, impact and drilling | 3.18→4.43 | 2,851 |

The two sheet-only runs averaged 40.00 and 40.01 ticks/s but reached
28 and 49 ticks behind. P3c reached 1,391 and 690 behind. The latter
runs fail both the zero-fallback and the outside-hold rate gates.
The 33 stroke reads across four runs delayed 10 ticks by 18.84 ms
in total. The longest single read took 9.24 ms. Boundary reads cannot
account for the sustained stalls.

**Determinism and tick boundary PASS.** Each sheet digest above
matched at 1, 2, 4 and 6 workers. Two workers reversed task order
and restored halfway. The one- and six-worker runs restored at other
revisions, including 4587/4810 in the held cut, 3299/2833 in the
bipolar stretch and 10223/24010 during the opening. Six workers
reversed task order too. These are sampled restores. The
[fixture](../../tests/test_physics_soft.py) checks pair release on
separation. Solver 1 used zero factor bytes. Persistent contact
holds at most eight pairs per cell, rebuilt on successful steps.
The stroke cache retains one scene. The native trace with sheet 2
counted zero tick-thread Python calls in 243 ticks, zero Python
symbols in the physics objects (`f9a4dd40` build).

**Failure handling.** With only `--law-override atomic-3`, zero dynamic
stops in the eight frozen recordings and `830c7a06`. Rejected initial
settles were the same as reported above. Both free-soft episodes with
stops replayed exactly on four workers. Every stop was in the dura.
At 1440×900, revisions 2840–2967 of `ce23417f` needed 76–83 rounds
and 2,565–2,945 CG iterations per tick across retries, final linear
residuals below 1e−10. At 1050×720, revision 1192 of `95f18c32` took
71 rounds and 1,567 iterations. Neither the linear tolerance nor the
round limit was relaxed. These failures still point to the swept
contact of mobile material. They persist with the new element and
an accurate linear solve. Check an implicit two-sided interface
under a moving tool before spending more on linear preconditioning.

The [omitted-section test](../../tests/test_physics_rigid.py) now constructs
the Contact 7 byte layout explicitly, omitting Contact 9's recovery
speed. The [second-half free-fall test](../../tests/test_physics_gravity.py)
requires the original rollback and publication checks for both failure
policies 2 and 3, with 3 required on creation.

**D2, December 21. Released instruments still fail on intact scalp.**
Replayed the three [P3b2 drops](../simulator-qualification/03-qualification-status-q1.md#released-instruments-and-coupled-impact-p3b)
from their recorded starts and inputs with the same coupled impact
law 3, sheet 2, failure policy 3, solver 1 and four workers. Timing
includes publication preparation. Phase counts are flight / contact
/ asleep after release, with a positive soft load or a rigid contact
impulse counting as contact on an awake tool. The end check poses
every part against retained sample centres, including displaced active
tissue. A gap or no candidate within reach gives zero overlap.
The limits are 25 ms p95 per phase and 0.1 mm at the end.

| Tool | Phase counts | Phase p95 ms | End soft / hard mm | 1 min load | Swap MiB |
| --- | --- | --- | --- | --- | --- |
| Suction | 1 / 22 / 21 | 1.70 / 28.52 / 29.47 | 0.125 / 0 | 4.13→3.96 | 4,060 |
| Forceps | 3 / 4 / 0 | 1,112 / 1,496 / — | 0 / 0 | 3.96→3.80 | 4,060 |
| Drill | 3 / 4 / 0 | 1,157 / 2,122 / — | 0 / 0 | 3.80→4.00 | 4,060→4,012 |

The suction alternated awake and asleep. All three were awake at the
end. None needed the whole-step stop. The drill rejected two impact
trials. This short, unpaced check does not show stable support or
lifting and recovery. The solver 1 held-cut experiment is the 282-tick
comparison above. Both experiments still fail. Leave the impact law
and the sheet opt-in. The next contact experiment should distribute
the load between moving regions and check recoil and penetration
together, before optimizing one region in isolation.

Verification on the D2 build covered 653 distinct passing cases,
8 skipped and 11 expected failures across the runs. The first run
had 650 passes and the two outdated fixtures described above. After
their repair all 125 rigid, gravity and selected cutting cases
passed, including both failure policies. Desktop checks on the
shared tree passed 470 main, 1,110 renderer and 889 viewer tests,
TypeScript and the production build. Local receipts are under
`testcases/outputs/sandbox-20261220/d2`. The external data root's
`qc/sandbox-20261220/d2` holds the large recordings and traces.
`hdd-manifest.json` lists sizes and verified SHA-256 digests.
