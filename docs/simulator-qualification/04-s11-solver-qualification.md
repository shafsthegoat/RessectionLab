# Simulator qualification · S11 solver qualification (December 18)

Part of [Simulator qualification](../simulator-qualification.md).

#### S11 solver qualification (December 18)

**Decision — keep solver revision 1.** [S11](../rehearsal-performance/16-over-budget-ticks-s11.md#over-budget-ticks-s11-december-18)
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
samples or ranges across episodes. The [per-episode tables](../rehearsal-performance/16-over-budget-ticks-s11.md#over-budget-ticks-s11-december-18)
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
[replay measurements](../rehearsal-performance/16-over-budget-ticks-s11.md#over-budget-ticks-s10-december-16)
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

**Constitutive choice frozen in `c6670e6d`.** The [manifest](../../manifests/physics-reference-cases-v1.json)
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
[`test_physics_soft.py`](../../tests/test_physics_soft.py).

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
The [human measurements](../tissue-mechanics-measurements.md) used for indentation
calibration and the earlier HBE development data cannot supply an independent
validation. The [existing split](../tissue-mechanics-validation.md) was respected.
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

Run [the qualification script](../../scripts/physics_reference.py) with
`--brain-law ogden-1 --cases STABILITY,TRANSFER,HOLD,VESSEL` for the additional
checks. `--brain-law both --cases A1d --fast` prints both laws. For recorded
zero-tick starts [the replay tool](../../scripts/native_tick_trace.py) supports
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

#### Elastic Ogden brain and hand probes

The linear default and the original `ogden-1` remain selectable. For a **new**
native scene use `RESECTIONLAB_NATIVE_BRAIN_LAW=ogden-elastic-1`. The digest
covers the region's `brainLaw` in `provenanceJson`, its moduli, exponents, ν
and empty Prony list. Old recordings keep their own inputs. One Ogden energy
acts in all directions. The selector uses the existing native `ogden-1` kernel.

[Budday et al. 2017, Table 7 and §2.6](https://doi.org/10.1016/j.actbio.2016.10.036)
fit the cycle-three elastic mean under homogeneous kinematics. Cortex, basal
ganglia and corpus callosum keep their simultaneous fits. CR μ alone has a
factor of 0.7192866085, calibrated on A1a. White uses CR as a proxy. Tumour
uses the assumed cortex ratio 1038/866. At each assumed ν in .45, .49, .495
and .499 the CR multiplier was the least-squares scale on the 11 A1a strains
(20 loading increments, 1 mm, no relaxation). The lowest A1a error among
those below 5% spatial change selected common ν .49. The law makes no
prediction of stress relaxation. Neither variant establishes a rupture load.

Run `scripts/physics_reference.py --brain-law ogden-elastic-1 --cases A1a,A1b,A1c --out DIR`.
The original `both` comparison is unchanged. Mac e2852f2c, binary 49e19298,
solver 1, three cycles, 40 and 80 Hz at 1 and 0.5 mm, zero failed bonded ticks.

| Case | NRMSE | Peak magnitude low | h/2 | Gate |
| --- | ---: | ---: | ---: | --- |
| A1a, calibration | 0.47% | 0.13% | 4.43% | PASS |
| A1b, held out | 3.44% | 2.12% | 1.47% | PASS |
| A1c, held out | 17.83% | 38.43% | 6.82% | FAIL |

Bonded A1c reaches 0.3004 kPa. Affine boundary motion gives 0.4879 kPa by
construction, matching the homogeneous reference. On 125 elements the
diagnostic fails three unloaded turns with solver 1. The runner preserves
the bonded score and reports a failed diagnostic without imputing missing reactions.
The two checks answer different questions. See also
[Budday et al. 2019, Fig. 2](https://doi.org/10.1002/pamm.201900269).

Run `scripts/physics_brain_manipulation.py --out FRESH_DIR` for 40 Hz
cortex coupons with ordinary instrument goals, a fixed base and 2 mm elements.
Add `--scale 1` to omit the half and double moduli. Add `--force-mn 50`
(also 100 or 200) to command each hand from its reported reaction. Check
actual loads, convergence, stroke limits and parting before interpreting
opening. A split ends the servo. A tongue marker stops when the tissue parts.
`reachMm` is the greatest rest distance to the nearest initial tip among nodes
displaced at least 0.5 mm. A coupon boundary can truncate this distance.
For a zero-tick recording use `scripts/native_tick_trace.py RECORDING --replay
--law-override ogden-elastic-1 --out RESULT.json`. This rebuilds the soft
family, preserving the recorded stepping and failure revisions. An override
has no prior expected digest unless separately recorded. Do not rebaseline
an original recording to its result.

For an independent, opt-in solver experiment declare
`RESECTIONLAB_NATIVE_SOFT_SOLVER=5` on a new Ogden scene, or add
`--solver-revision 5` to the elastic reference run and `--solver 5 --law
ogden-elastic-1` to the hand probes. The scene fixes this revision. It accepts
a finite Newton imbalance at most 1e−15 N across the whole free vector
(ASSUMED numerical floor), or the original relative tolerance. The report
retains the relative value even when the denominator nearly vanishes.
The 125-element homogeneous shear diagnostic then converges on all 7,200 ticks.
The bonded scores above remain the original solver's results.

A finite velocity predictor can overshoot recoil. Solver 5 retries a failed
prediction once from the entering free field with unchanged constraints and
loads. `coldRestarts` counts this attempt. The report retains both histories
and includes the cost of both. An infeasible boundary still fails and policy
7 still restores the entering field and stops velocity. On twist tick 47 the
floor alone leaves a failed 3.46e7 N trial. The retry reaches 8.93e−14 N in
four more corrections. This can exceed 25 ms even on the small coupon.

For inversion checks add `--audit-inversions` to `scripts/native_tick_trace.py
RECORDING --replay --out RESULT.json`. This optional read takes place after
the timed tick. Use `invertedTicks` for the affected ticks and each
`perTick[].gaussAudit` for counts by region. The minimum includes all eight
Gauss points per retained piece, even for a partially filled cell. Its location
is in rest RAS mm. A negative determinant indicates a folded element mapping.
It does not establish material occupancy at that point. Check occupancy
separately. An empty region has no minimum. Audit and replay equality answer
separate questions, so the audit does not change the digest check's exit code.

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

**Not gated and why (Q1, before the [Q5 readings](03-qualification-status-q1.md#q5-evidence-amendment-december-15)).**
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

#### Ogden region growth

Declare `RESECTIONLAB_NATIVE_SOFT_SOLVER=6` when creating a new Ogden
scene. The elastic reference and manipulation probes take
`--solver-revision 6` and `--solver 6` respectively. As with revision 5,
the scene digest binds the revision. Existing worlds retain their solver.
The absolute floor and the single retry of revision 5 still apply.

A growing region can bring in nodes beside a displaced edge. Starting them
at rest can fold an element or leave the linearized solve without a useful
direction. Revision 6 retains the inherited nodal motion exactly and
initializes new displacement and velocity from connected piece edges in
successive layers. Eight half-weight Jacobi sweeps smooth only the new
values. This interpolation is an assumed numerical boundary treatment.
A new component with no predecessor starts at rest. A hold retains its
target and the step embeds it on the updated mesh.

If a linear solve fails in one component, another may still supply a small
descending direction. Revision 6 requests a safeguarded step in that case.
For elastic Ogden this step projects negative eigenvalues of the local
material tangent to zero. The actual constitutive force, line search,
contact constraints, convergence test and failure policy stay in effect.

Run `tests/test_physics_reference.py -k "ogden_held_region or ogden_rest_region or ogden_pending_growth"`.
The held test widens a region on a 4 × 12 × 12 mm tongue attached to a fixed
bed. One move brings the grip 1 mm across and 1 mm up. A second moves 2 mm
across. Both test the 168 to 312 element transition and a restore on the
preceding tick. A second test also restores the pending asynchronous
installation while the jaws hold tissue. This is a numerical regression. It does not calibrate tissue
or establish a frame-time bound.
