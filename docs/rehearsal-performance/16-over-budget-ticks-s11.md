# Rehearsal performance · Over-budget ticks, S11 (December 18)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### Over-budget ticks, S11 (December 18)

**Solver revision 3 stays opt-in.** The [qualification and decision](../simulator-qualification/04-s11-solver-qualification.md#s11-solver-qualification-december-18)
fail even though the recorded steps converge. On the hard recording the cut
trajectory diverges and penetration increases. B1 also fails. The timing tables
measure the cost of these different trajectories. They cannot establish a speedup
at equivalent accuracy.

**Sources and implementation.** S11 follows the dynamic tangent (5), free motion and
contact correction (10–14), preconditioner (16–18) and approximate compliance
(19–21 and Algorithm 1) in [Courtecuisse et al., Medical Image Analysis, 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC6485523/).
Here the unknown is displacement. Form the existing corotated, linear Hex8
effective tangent A including mass/dt², damping, the effective Prony stiffness
and bilateral springs. Eliminate prescribed degrees of freedom. Factor a previous
A as LLᵀ and use forward and backward substitution as the preconditioner for CG
on today's operator. `soft_factor.cpp` recursively separates each connected lattice
component along its longest axis, eliminates the interior of each side, then
eliminates the shared separator. It retains dense Cholesky panels. The CPU path
uses the unwarped factor. There is no GPU solve or explicit inverse.

[SOFA's asynchronous solver](https://sofa-framework.github.io/doc/components/linearsolver/direct/asyncsparseldlsolver/)
and its [implementation](https://github.com/sofa-framework/sofa/blob/master/Sofa/Component/LinearSolver/Direct/src/sofa/component/linearsolver/direct/AsyncSparseLDLSolver.inl)
informed the separation of assembly, background factorization, exchange and
structure reset. In S11 each region numbers committed dynamic solves from zero.
On the first linear round of steps 0, 8, 16, … an async job takes an immutable
copy. At steps 4, 12, 20, … the solve must use that factor, waiting if necessary.
The previous factor remains live until exchange. The first four steps use
multigrid. Idle time, static settlement and provisional layer solves do not
advance the schedule. Pending and live tangent block values, fixed masks and
phase enter Soft archive 14. Restore rebuilds the graph from the ordered pieces
and relaunches the required jobs. Readiness, wait times and thread count never
enter the state.

An edit to the region's pieces, sub-cell occupancy, anchors or fixed mask
invalidates both inputs. Cancel and join any pending build and restart at step
zero with full multigrid on the changed region. An unchanged install preserves
the schedule. This implements the fallback option for cuts. Section 6's local
low-rank update remains untested. A nonpositive pivot, a front wider than
8,192 or panels exceeding 1 GiB per factor also select multigrid. These guards
leave the active domain intact. [StiffGIPC](https://kemenghuang.github.io/img/stiff_gipc.pdf)
§4 and supplementary §2 describe connectivity-aware multilevel Schwarz.
The factor already respects the separated pieces. No Schwarz hierarchy or
partitioner was added.

**Contact and acceptance.** Solve A u_free = b with the available factor.
J maps nodal displacement to the normal gaps of the existing embedded tool,
hold and anatomy rows, including layer rows on the committed solve. Use the
archived displacement to reconstruct near contact on the new candidates.
Include active rows and those at gap ≤ 0.0001 mm, retaining additions throughout
the solve. There is no cross-tick dependence on a cache of row indices.
Compute Z = L⁻¹Jᵀ through reached panels, omit unreachable degrees of freedom
in W = ZᵀZ, and set M = W + K⁻¹ for the existing positive row stiffnesses K.
With q = g₀ + J u_free, seek λ ≥ 0 and s = q + Mλ ≥ 0 with λᵀs = 0.
Projected Gauss–Seidel updates λᵢ ← max(0, λᵢ − sᵢ/Mᵢᵢ) in row order until
maxᵢ Mᵢᵢ |Δλᵢ| ≤ tolerance or 64 predictor sweeps. Apply L⁻ᵀZ Δλ. On another
projection subtract the prior reaction's compliance from the gap first.

The predictor cannot accept the step. For active rows S solve the **current**
(A + JₛᵀKₛJₛ) u = b − JₛᵀKₛg₀ₛ with preconditioner
L⁻ᵀ(I − Zₛ Mₛₛ⁻¹ Zₛᵀ)L⁻¹. Reapply the current operator and check the worst
component's relative residual on free degrees of freedom against 10⁻⁸.
Check the signs on **all** candidates. An outside violation enlarges the set
and repeats projection. Inside it, wrong signs select the next semismooth
active set directly and require another current solve. This uses the active-set
idea in [Kratos contact](https://github.com/KratosMultiphysics/Kratos/tree/master/applications/ContactStructuralMechanicsApplication)
with the existing gap derivative. It does not implement mortar integration.
The reported complementarity defect is the largest positive active gap or
negated inactive gap, in mm, with the existing floating-fragment roundoff
exception. The force remains −k min(g,0). Tangential, attachment and tool laws
retain their previous meaning.

Without a usable factor, with floating modes, after a failed free solve or when
n(d + 2n) exceeds 2²⁶ doubles for n rows and d degrees of freedom, use the full
primal row loop. The scratch check is on this estimate alone.
Exhaustion of the existing round or CG limits remains flagged. The old path
is selectable via `RESECTIONLAB_REFERENCE_PATHS=soft-contact-rounds`.
[IPC Toolkit distance routines](https://github.com/ipc-sim/ipc-toolkit/tree/main/src/ipc/distance)
provided the independent point–edge convention for the translated coupon test.
No external code, headers, numerical library or runtime dependency were added
to the final solver. In particular SOFA's LGPL code was only read.

**Two attempts.** With system dense kernels and repeated stale projection
(build `383c6018`), the app window disagreed on restore at tick 4331 (load
3.22 → 1.97). On the hard replay the altered worker order changed the digest
and 11 region reports failed convergence, reaching the 24-round limit (load
3.41). Repeated triangular operations also differed in low bits. The second
attempt uses fixed-order tile reductions and the current sign correction above.
It restored agreement. The remaining failures below are the stopping point.

**Reproduction.** Select `soft.solverRevision=3` in the native scene or
`RESECTIONLAB_NATIVE_SOFT_SOLVER=3` at episode creation, linear regions only.
`world.set_solver_revision(3)` pairs Soft 14 with Contact 5. The default stays 1.
Use `scripts/native_tick_trace.py RUN --replay --law-override solver-3 --out R.json`
on the recorded start, retaining the clock even when resumed. Establish
`expected-solver-3.json` with `--rebaseline REASON` separately from the original.
Omit the override for the original. Time `--repeat 3` separately from
`--audit-penetration`. For the audit enable `RESECTIONLAB_REFERENCE_PATHS=soft-audit-residual`
to reapply the original operator as well. All heavy jobs used
`scripts/dev_job.py run --kind replay --wait` on the M2 Pro. The local evidence
is under `testcases/outputs/sandbox-20261214/s11/`. `bench.sh` drives the
six `lead/clean2/recordings/full*` episodes. `accuracy.py` runs both worlds
in lockstep and `audit-table.py` checks both endpoints against the separate
audits. Matching native builds `e7e94641` and `9ec37d3c` span a shared change
to wall publication. The solver is identical. No stale-source bypass was used.
All loads are one-minute averages, either start → end or the replay report's sample.

**Accuracy before timing.** Use S8's 10⁻⁵ mm nodal and 10⁻⁶ N force bands.
Maxima are over every tick. Compare displacement vectors in lattice order.
When the lattices differ, only unique common sites can be paired. The resulting
maximum is a lower bound. Hand force is the norm of the difference between
soft reaction vectors. For diagnosis also compare equal-length arrays of row
forces by index and sums of scalar row forces per region. Changed contacts can
invalidate index correspondence and the scalar sum is not a resultant.

| Episode | Load | Max Δu mm | Max Δhand N | Δrow / Δsum N | Region steps with different lattices / row counts |
| --- | --- | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1.63–3.59 | 3.3135 | 10.842 | 0.20129 / 222.93 | 2735 / 2048 |
| `02d3d177` | 1.41–3.49 | 7.9406e-05 | 1.7287e-09 | 9.7348e-10 / 1.4633e-09 | 0 / 0 |
| `cea67453` | 4.00–4.07 | 2.8982e-05 | 2.0312e-09 | 4.8537e-10 / 2.2686e-09 | 0 / 0 |
| `afa3872c` | 3.05–4.31 | 1.3309e-06 | 3.6832e-10 | 1.5455e-10 / 1.1812e-10 | 0 / 0 |
| `bda8d72f` | 3.97–4.98 | 5.4043e-05 | 1.2144e-09 | 5.1902e-10 / 1.7996e-09 | 0 / 0 |
| `94347450` | 2.14–2.53 | 8.3417e-08 | 1.5458e-11 | 2.1044e-11 / 6.8561e-11 | 0 / 0 |

At load 1.63 → 3.59 the hard episode's maximum hand difference occurs at tick
4631 and displacement at 4632. Only two episodes pass both bands. All region
reports in the six pairs are converged. The soft overlap audit measures
retained samples after motion, independently of contact-plane complementarity.

| Episode | Solver | Load | Unconverged ticks | True residual, accepted / all | Sign defect mm, accepted / all | Worst soft / stiff overlap mm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1 | 3.63 | 0 | 9.9994e-09 / 9.9994e-09 | 0 / 0 | 0.5067279 / 0.1638637 |
| `4c1647b9` | 3 | 2.92 | 0 | 9.9992e-09 / 9.9992e-09 | 0 / 0 | 0.5368061 / 0.1638637 |
| `02d3d177` | 1 | 4.09 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0385271 / 0.0472309 |
| `02d3d177` | 3 | 3.71 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0385271 / 0.0472309 |
| `cea67453` | 1 | 2.72 | 0 | 9.9996e-09 / 9.9996e-09 | 0 / 0 | 0.0385286 / 0.0499606 |
| `cea67453` | 3 | 4.55 | 0 | 9.9983e-09 / 9.9983e-09 | 0 / 0 | 0.0385286 / 0.0499606 |
| `afa3872c` | 1 | 3.65 | 0 | 9.9998e-09 / 9.9998e-09 | 0 / 0 | 0.0385152 / 0.0499998 |
| `afa3872c` | 3 | 3.18 | 0 | 9.9992e-09 / 9.9992e-09 | 0 / 0 | 0.0385152 / 0.0499998 |
| `bda8d72f` | 1 | 3.64 | 0 | 9.9997e-09 / 9.9997e-09 | 0 / 0 | 0.0385046 / 0.0499899 |
| `bda8d72f` | 3 | 3.14 | 0 | 9.9986e-09 / 9.9986e-09 | 0 / 0 | 0.0385046 / 0.0499899 |
| `94347450` | 1 | 2.65 | 0 | 9.9948e-09 / 9.9948e-09 | 0 / 0 | 0.0345502 / 0.0312356 |
| `94347450` | 3 | 2.16 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0345502 / 0.0312356 |

**Unpaced whole ticks.** Build `9ec37d3c`, four workers, three runs each.
Use the median of each statistic over runs. As in S9, schedule tick i from
zero at max(25i ms, previous finish), add its measured duration, and count
finishes in each trailing 10 s window ending at a finish. The minimum count
divided by ten models the paced rate. The replay itself never sleeps or drops
a step. `tables.py` uses S9's classifier and window function. Counts are
per tick over all regions. Rounds count current primal round attempts,
CG sums component iterations including free motion, dual counts constraint
passes including sign corrections, and PGS counts predictor sweeps.

| Episode | Solver | Load | Ticks | p50 / p95 / max ms | Over 25 ms | Mean rounds / CG / dual / PGS | Worst ticks/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1 | 3.47 | 6,313 | 3.61 / 43.56 / 201.25 | 794 | 1.59 / 37.90 / 0.00 / 0.00 | 9.0 |
| `4c1647b9` | 3 | 3.06 | 6,313 | 4.61 / 61.85 / 4098.36 | 1,055 | 1.34 / 31.03 / 0.69 / 16.53 | 0.3 |
| `02d3d177` | 1 | 3.58 | 4,546 | 4.04 / 22.41 / 51.50 | 141 | 1.35 / 27.68 / 0.00 / 0.00 | 39.4 |
| `02d3d177` | 3 | 5.55 | 4,546 | 5.89 / 29.77 / 266.37 | 473 | 1.35 / 25.19 / 0.49 / 13.39 | 25.3 |
| `cea67453` | 1 | 3.72 | 4,469 | 2.68 / 21.77 / 73.07 | 143 | 1.25 / 28.01 / 0.00 / 0.00 | 39.3 |
| `cea67453` | 3 | 4.08 | 4,469 | 2.84 / 29.39 / 197.70 | 329 | 1.24 / 25.62 / 0.53 / 18.87 | 36.7 |
| `afa3872c` | 1 | 3.62 | 8,227 | 2.17 / 19.75 / 59.61 | 245 | 1.08 / 22.83 / 0.00 / 0.00 | 36.3 |
| `afa3872c` | 3 | 2.96 | 8,227 | 1.73 / 29.70 / 162.02 | 504 | 0.97 / 11.60 / 0.17 / 2.81 | 9.7 |
| `bda8d72f` | 1 | 3.27 | 7,194 | 2.68 / 19.82 / 58.04 | 157 | 1.13 / 20.63 / 0.00 / 0.00 | 39.5 |
| `bda8d72f` | 3 | 3.00 | 7,194 | 2.71 / 29.74 / 188.49 | 747 | 1.09 / 16.50 / 0.06 / 1.82 | 36.4 |
| `94347450` | 1 | 2.86 | 937 | 1.47 / 6.37 / 23.67 | 0 | 0.65 / 12.67 / 0.00 / 0.00 | 40.0 |
| `94347450` | 3 | 2.56 | 937 | 0.87 / 7.55 / 23.89 | 0 | 0.64 / 7.44 / 0.23 / 1.23 | 40.0 |

**Per solve.** Divide summed component iterations by round attempts plus
one free solve per region step using the dual. This includes early restarts.
The last column restricts both numerator and denominator to dual region steps.
A lower count can still be slower because of factor traffic and dense work.

| Episode | Load 1 / 3 | CG per solve 1 / 3 | CG per solve 3, dual steps |
| --- | --- | ---: | ---: |
| `4c1647b9` | 3.47 / 3.06 | 23.85 / 15.88 | 10.76 |
| `02d3d177` | 3.58 / 5.55 | 20.51 / 14.04 | 7.25 |
| `cea67453` | 3.72 / 4.08 | 22.42 / 14.79 | 6.26 |
| `afa3872c` | 3.62 / 2.96 | 21.12 / 11.30 | 4.36 |
| `bda8d72f` | 3.27 / 3.00 | 18.19 / 14.43 | 7.92 |
| `94347450` | 2.86 / 2.56 | 19.59 / 8.58 | 4.66 |

**Where time went.** Entries are ticks / over 25 ms / summed excess ms /
p95 ms. Loads span the episode samples in the headings. Classify installs
first, then split cuts by topology change. The four “All” rows include installs
and overlap the main table. The changed trajectories alter class membership.
Medians of pooled counts need not sum across rows.

| Situation | Solver 1, load 2.86–3.72 | Solver 3, load 2.56–5.55 |
| --- | ---: | ---: |
| hold/cut edit | 905 / 482 / 10,529 / 89.89 | 850 / 601 / 15,750 / 82.25 |
| hold/cut stable | 300 / 79 / 1,578 / 53.73 | 303 / 109 / 3,685 / 50.76 |
| hold/free | 2,350 / 50 / 592 / 19.26 | 2,352 / 98 / 1,195 / 23.06 |
| hold/indent | 1,490 / 259 / 5,547 / 41.62 | 1,550 / 613 / 119,706 / 262.35 |
| hold/irrigate | 109 / 0 / 0 / 11.58 | 114 / 46 / 555 / 36.01 |
| hold/still | 1,845 / 5 / 25 / 17.66 | 1,844 / 11 / 42 / 20.25 |
| install | 325 / 159 / 4,767 / 97.33 | 311 / 154 / 4,705 / 97.31 |
| none/cut edit | 1,414 / 339 / 2,346 / 35.80 | 1,414 / 724 / 9,630 / 62.19 |
| none/cut stable | 316 / 20 / 95 / 26.36 | 316 / 42 / 878 / 43.51 |
| none/free | 6,112 / 32 / 144 / 6.40 | 6,112 / 112 / 4,562 / 6.43 |
| none/indent | 3,476 / 25 / 117 / 12.02 | 3,475 / 139 / 3,017 / 22.85 |
| none/irrigate | 124 / 0 / 0 / 2.60 | 124 / 0 / 0 / 6.15 |
| none/still | 12,920 / 32 / 113 / 3.66 | 12,921 / 459 / 6,419 / 18.37 |
| total | 31,686 / 1,479 / 25,863 / 24.32 | 31,686 / 3,112 / 170,066 / 34.19 |
| All hold/cut +edit | 961 / 538 / 12,900 / 97.96 | 889 / 640 / 17,719 / 93.45 |
| All hold/cut -edit | 300 / 79 / 1,578 / 53.73 | 303 / 109 / 3,685 / 50.76 |
| All hold/indent +edit | 346 / 102 / 2,953 / 75.22 | 372 / 174 / 7,499 / 100.15 |
| All hold/indent -edit | 1,168 / 179 / 3,360 / 34.77 | 1,206 / 471 / 113,141 / 706.02 |

**Factor and contact work, solver 3.** Factor time is elapsed helper work
observed on swap or cancellation, summed per reporting region step. A job
still pending at the end has no completion time. This work can overlap ticks.
Wait counts are ticks with at least one unfinished job at join, including
discard. Wait duration sums those joins. Compliance time includes building
columns and the dense matrix, projection and active preconditioning setup.
Rows and sweeps are p50 / p95 / max of the largest selected set and total
sweeps per region step with a constraint pass. Repeats count region steps
needing more than one pass. Time statistics and waits are medians of three.
Peak live MiB sums reported panel entries and indices across touched regions
in a tick. This excludes sleeping regions, pending factors, tangent copies,
fronts and contact scratch.

| Episode | Load | Launch / discard | Factor p50 / p95 ms | Σ factor / compliance ms | Wait ticks / Σ ms | Peak live MiB | Dual steps / repeats | Rows | Sweeps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 3.06 | 1115 / 596 | 24.36 / 140.81 | 45,112 / 49,231 | 474 / 6066.1 | 53.2 | 3885 / 259 | 3 / 67 / 1408 | 21 / 64 / 256 |
| `02d3d177` | 5.55 | 1094 / 714 | 19.83 / 46.45 | 22,240 / 7,746 | 626 / 2694.8 | 26.4 | 2025 / 133 | 43 / 56 / 380 | 28 / 64 / 128 |
| `cea67453` | 4.08 | 957 / 624 | 16.75 / 43.50 | 18,257 / 3,335 | 568 / 2450.2 | 22.7 | 2209 / 73 | 16 / 24 / 463 | 41 / 64 / 128 |
| `afa3872c` | 2.96 | 1184 / 633 | 25.63 / 39.06 | 24,773 / 16,320 | 795 / 6205.5 | 19.3 | 458 / 278 | 267 / 486 / 486 | 64 / 64 / 128 |
| `bda8d72f` | 3.00 | 1341 / 757 | 30.79 / 41.59 | 35,960 / 820 | 1135 / 13885.7 | 23.7 | 377 / 32 | 22 / 56 / 100 | 29 / 64 / 145 |
| `94347450` | 2.56 | 80 / 13 | 2.78 / 13.44 | 509 / 84 | 3 / 0.6 | 5.6 | 210 / 2 | 1 / 3 / 25 | 2 / 11 / 119 |

Peak replay RSS across the timed jobs was 1,060.9 MiB for solver 3 on
`4c1647b9` (load 3.06) and 764.1 MiB for 1 on `afa3872c` (3.62).
The 8 GiB whole-app limit remains unmeasured here.

**Hard interval.** For ticks 4300–4800 (loads 3.47 / 3.06), brain took
1,848 → 1,455 rounds and 33,170 → 44,287 component iterations over 501 steps.
Only 228 steps used the dual, with 321 passes. On those steps the free solve
took 25 iterations at the median and 361 at maximum. The mean correction
took 35.77 iterations. The under-ten target fails here. Dura went from 2,075
rounds over 215 steps to 1,203 over 210, with 304 passes on 126 dual steps.
At tick 4717 the original brain needed six 3-iteration predictors followed by
69, 57, 36 and 37 iterations. The changed trajectory used a primal 3 and 24.
Dura at that tick took 8 free and 2 correction iterations on 120 selected rows.

The worst tick in all three solver-3 runs was **4820**, a held indentation.
In the representative run (load 3.06) dura had 33 tool and 2,048 anatomy rows.
The selected set reached 1,408 rows. One free solve took 12 iterations,
64 sweeps predicted pressure and eight corrections took 5, 5, 4, 4, 4, 3, 4
and 2 iterations. Compliance alone took 3,967.1 ms of 4,098.4 ms with zero
factor wait. The repeated dense construction dominates this stall. Faster
factorization alone cannot meet the gate. The next comparisons worth isolating
are a fixed-trajectory cut and blade audit, reuse of reached columns and
principal submatrices during sign changes, and the paper's local topology
update and rotation warping. A different contact discretization such as mortar
would need its own physical validation. No further tuning or default change
was made.

**Replay identities.** Each of the three endpoints matched its own expected
digest. All six original expectations were left intact. Each revision 3 run
also matched the reverse-order two-worker replay with midpoint restore.
The two right columns give full SHA-256 values.

| Episode | Load 1 / 3 | Original | Separate solver-3 expectation |
| --- | --- | --- | --- |
| `4c1647b9` | 3.47 / 3.06 | `93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | `5caa40144287440f57fb5b95133615ffd4a3b063837b7db6a91fd6baee22b505` |
| `02d3d177` | 3.58 / 5.55 | `1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | `3ce967f15506e8eeddb4b6a3f81ad562bb09de9e9520e6641fad449f763766fd` |
| `cea67453` | 3.72 / 4.08 | `1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | `1724a0640b2ef146e47d886a432aaeb923daffa01d1f743577c74a16c70620e7` |
| `afa3872c` | 3.62 / 2.96 | `c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | `0ab0ac237711ad5be1e48730f7dadf18a9407707bfbc8ecdc1de121ab06c4346` |
| `bda8d72f` | 3.27 / 3.00 | `3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | `4d85c965459cb83563ebee7251e8d831cff5de4ccede4d99c9881bb649c50c53` |
| `94347450` | 2.86 / 2.56 | `c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | `42fca1c9a4e47e5d251567def674d555782198fa33fd3dec7a3de4c525a6ebd2` |

##### Over-budget ticks, S10 (December 16)

**Which rows change.** Before changing contact, a scratch copy of the native build
(`7971a742`, one-minute load 1.79 → 3.08, no timings inferred) traced every committed
active-set update and each row's embedding on ticks 4,300–4,800 inclusive. The unpaced
`4c1647b9` replay matched its recorded digest. Per-tick rows and round vectors are in
`s10/probe/stats.json` beside the ordinary replay (`0s` left, `3s` right, `i` interior,
`-1s` anatomy). Counts are for solves only, excluding resting reports.

| Region and source | Posed | Active at solution | Median posed / active on ticks present |
| --- | ---: | ---: | ---: |
| Brain, left placed retractor | 87,079 | 3,749 | 175 / 8 |
| Brain, right surface | 381,929 | 22,285 | 1,146 / 47 |
| Brain, right interior | 5,861 | 1,522 | 2 / 1 |
| Dura, right surface | 9,456 | 242 | 51 / 1 |
| Dura, right interior | 65 | 17 | 3 / 0 |
| Dura, static anatomy | 137,560 | 25,606 | 335 / 73 |

On the brain, right surface samples cluster at 28.9 per nearest corner (largest
Hex8 weight, ties in corner order), 16.2 per element piece, medians of per-tick ratios.
They touch 166 distinct nodes at the median. A row has 0.01621875 N/mm on brain,
437.5 N/mm on dura. Against a full cube of maximum instantaneous modulus the ratios
are 3.125 and 6.25 (25 s/h). Against each occupied piece's equilibrium E h,
E = 9 K μ / (3 K + μ) from its volume-weighted moduli, they span 7.81–4,794 and
6.25–400. These ratios measure stiffness scales only.

Brain had 1,347 changing rounds in 1,848 (median 3 rounds per tick, p95 8).
73 of 95 changes after the six predictors affected at most three rows. Tick 4,716
used irrigation beside the hold. Its 2,394 brain rows included 246
interior rows and 333 active rows overall. Changes by round were
429, 189, 72, 29, 17, 12, 3, 3, 0 and iterations were six threes then 60, 55, 28.
Tick 4,717 changed 272, 114, 60, 25, 13, 10, 2, 2, 1, 2, 0 with six threes then
69, 57, 36, 37, 37. In contrast, tick 4,400's bipolar changed just one row then
none (3, 27 iterations). Dura had 1,860 changing rounds in 2,075 on 215 solves,
median 9 rounds. Its anatomy rows already sample only the corners of source cells.
Reducing tool rows alone cannot remove that cost.

**Decision — FAIL, default unchanged.** [Contact revision 4](../simulator-qualification/04-s11-solver-qualification.md#s10-contact-qualification-december-16)
preserves the 20 s hold load but regresses B1 and four tests in the opt-in suite,
still misses mesh refinement and exceeds 0.1 mm soft overlap on five recordings.
After the minimum and area designs failed, work stopped at the comparison.
The area revision is opt-in only. In particular, a change in where the blade
loads tissue changes what gets cut, so a faster trajectory can represent
different work.

**Method.** Native build `1ed5775b`, four workers, same six clean recordings
as S9, serial unpaced `scripts/dev_job.py run --kind replay --wait` jobs.
Run `scripts/native_tick_trace.py RECORDING --replay --repeat 3 --out R.json`
with and without `--law-override contact-4`. The audit passes used
`--audit-penetration` separately. Each speed statistic is the median of three,
using S9's interpolated NumPy percentiles on each `tickMsByRun` series
(the runner's compact summary uses nearest rank). The window is S9's 25 ms
paced model with backlog and no discarded ticks, minimum completions in a
rolling 10 s divided by ten. The model estimates throughput from unpaced execution.
One-minute load is sampled at the end of the three passes. Rounds and CG
iterations are means per tick, summed over regions including idle zeros.

| Episode | Law | Load | Ticks | Tick p50 / p95 / max ms | Over 25 ms | Rounds / CG | Worst ticks/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `4c1647b9` | 1 | 4.37 | 6,313 | 3.81 / 46.76 / 224.57 | 880 | 1.59 / 37.90 | 8.5 |
| `4c1647b9` | 4 | 4.00 | 6,313 | 4.13 / 38.68 / 209.63 | 796 | 1.54 / 35.40 | 15.1 |
| `02d3d177` | 1 | 3.63 | 4,546 | 4.15 / 23.42 / 56.05 | 165 | 1.35 / 27.68 | 39.2 |
| `02d3d177` | 4 | 5.12 | 4,546 | 4.61 / 24.40 / 72.02 | 200 | 1.32 / 31.90 | 38.8 |
| `cea67453` | 1 | 4.79 | 4,469 | 2.78 / 22.34 / 73.24 | 159 | 1.25 / 28.01 | 39.2 |
| `cea67453` | 4 | 4.69 | 4,469 | 2.98 / 22.95 / 73.25 | 159 | 1.23 / 33.44 | 39.4 |
| `afa3872c` | 1 | 3.41 | 8,227 | 2.16 / 19.81 / 60.84 | 246 | 1.08 / 22.83 | 36.3 |
| `afa3872c` | 4 | 3.50 | 8,227 | 2.04 / 20.17 / 57.36 | 272 | 1.03 / 24.99 | 35.0 |
| `bda8d72f` | 1 | 3.30 | 7,194 | 2.70 / 20.29 / 57.25 | 167 | 1.13 / 20.63 | 39.4 |
| `bda8d72f` | 4 | 4.13 | 7,194 | 2.46 / 19.76 / 54.98 | 163 | 0.94 / 19.89 | 39.5 |
| `94347450` | 1 | 3.78 | 937 | 1.51 / 6.42 / 24.02 | 0 | 0.65 / 12.67 | 40.0 |
| `94347450` | 4 | 4.84 | 937 | 1.57 / 7.52 / 25.20 | 1 | 0.66 / 13.60 | 40.0 |

**Classes.** Each entry gives ticks / over 25 ms / total excess ms / p95 ms.
Loads 3.30–4.79 on law 1 and 3.50–5.12 on law 4 apply to this and the decision
table. S9 takes installs first and splits cut by topology change in any region.
The last four rows regroup all held cuts and indents, including installs, by
that same topology flag. Medians of separate totals need not add.

| Class | Law 1 | Law 4 |
| --- | --- | --- |
| hold/cut edit | 905 / 512 / 11,987 / 98.00 | 855 / 487 / 7,500 / 57.73 |
| hold/cut stable | 300 / 82 / 1,841 / 60.74 | 303 / 81 / 776 / 39.64 |
| hold/free | 2,350 / 59 / 751 / 20.44 | 2,341 / 31 / 463 / 18.97 |
| hold/indent | 1,490 / 297 / 6,488 / 44.56 | 1,565 / 332 / 6,884 / 50.66 |
| hold/irrigate | 109 / 0 / 0 / 11.94 | 113 / 4 / 97 / 15.68 |
| hold/still | 1,845 / 13 / 45 / 18.38 | 1,854 / 4 / 51 / 17.69 |
| install | 325 / 162 / 5,240 / 103.15 | 293 / 132 / 2,841 / 70.71 |
| none/cut edit | 1,414 / 363 / 2,597 / 36.65 | 1,409 / 363 / 2,338 / 35.33 |
| none/cut stable | 316 / 24 / 106 / 27.44 | 305 / 22 / 101 / 27.44 |
| none/free | 6,112 / 33 / 145 / 6.49 | 6,111 / 37 / 440 / 6.49 |
| none/indent | 3,476 / 28 / 134 / 12.38 | 3,493 / 38 / 191 / 13.61 |
| none/irrigate | 124 / 0 / 0 / 2.62 | 124 / 0 / 0 / 2.63 |
| none/still | 12,920 / 32 / 111 / 3.92 | 12,920 / 42 / 260 / 4.17 |
| total | 31,686 / 1,624 / 29,678 / 25.29 | 31,686 / 1,580 / 21,856 / 24.98 |
| All hold/cut +edit | 961 / 568 / 14,602 / 106.52 | 878 / 510 / 8,262 / 58.77 |
| All hold/cut -edit | 300 / 82 / 1,841 / 60.74 | 303 / 81 / 776 / 39.64 |
| All hold/indent +edit | 346 / 109 / 3,319 / 79.85 | 340 / 101 / 1,505 / 49.98 |
| All hold/indent -edit | 1,168 / 213 / 4,017 / 38.44 | 1,253 / 259 / 6,131 / 51.56 |

| Gate | Law 1 | Law 4 | Decision |
| --- | --- | --- | --- |
| Every rolling window ≥39.6 ticks/s | 1/6 episodes | 1/6 | FAIL |
| Whole-tick p95 ≤25 ms per episode | 5/6 | 5/6 | FAIL |
| Hold + indent / cut without topology change, zero over budget | 213 / 82 | 259 / 81 | FAIL |
| Hold + indent / cut with topology change, p95 ≤25 ms | 79.85 / 106.52 | 49.98 / 58.77 | FAIL |
| Preserve all original digests, separate repeatable new baselines | 6/6 | 6/6 | PASS |
| No accuracy regression | [original checks](../simulator-qualification/04-s11-solver-qualification.md#s10-contact-qualification-december-16) | B1 and other regressions | FAIL |

**What changed.** In `4c1647b9` at loads 4.37 / 4.00, ticks 4,300–4,800,
only 26,187 of 498,169 right-hand candidates reaching the patch stage merged
away (5.3%). Neither hand hit the row budget. Curved and interior support
often stays pointwise. The retractor merged none. The changed motion and
cut field produced *more* brain rows at the median, 873 → 1,086. Brain
rounds fell from 3 / 8 to 2 / 6 (median / p95) and iterations from 49 / 206
to 35 / 118. Dura solved on 215 → 232 ticks and rose from 9 / 18.3 rounds to
12 / 19, with median iterations 190 → 308.5. These comparisons cannot isolate
the predictor from a changed trajectory.

Across all six at the class loads, 162 → 132 installs exceeded budget, with
5,240 → 2,841 ms excess. For 288 → 269 dura installs, median / p95 rounds
were 5 / 11 → 5 / 8. In the median-p95 runs, over-budget installs still spent
a median 25.13 → 21.56 ms in Soft and 10.81 → 10.68 ms in Contact. CG
dominated 121 revision 4 install overruns and 293 held indentation overruns.
Cutting dominated 48 unedited held cut overruns. Reducing tool rows alone
cannot pay for all three.

**Temperature.** In separate audit passes on the last 100 ticks of
`4c1647b9` (loads 3.61 / 3.20), the actual thermal writer into an empty
scratch publication took 0.339 / 0.353 ms on law 1 and 0.347 / 0.360 ms
on law 4 (p50 / p95), at median field sizes 30,967 and 31,078 cells.
The whole native publish stage was 3.772 / 3.962 and 3.775 / 4.002 ms.
The isolated measurement includes row assembly and replacement, excludes
downstream delivery and runs outside the timed tick. It does not establish
the savings from deltas. No publication path changed.

**Baselines.** Every original SHA-256 matched the recorded final bytes on
all three passes. The opt-in baselines in `expected-contact-4.json` also matched
a separate two-worker, reversed-order replay with midpoint restore for each
episode. The original expectations are untouched. `4c1647b9` resumes at world
tick 4,469, so the override preserves its actual clock, deformation and history
and switches future contact only. Tick labels above are relative to replay start.

| Recording | Load 1 / 4 | Original | Contact 4 |
| --- | --- | --- | --- |
| `4c1647b9` | 4.37 / 4.00 | `93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | `3f124530ee51952b04a2a8eab965f1cb5578fb768a6744804b5db1edf1f4255d` |
| `02d3d177` | 3.63 / 5.12 | `1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | `846383ef5afa14c8be540ec19372561144df16040471619a3f3241f84d6322a7` |
| `cea67453` | 4.79 / 4.69 | `1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | `d4c562b0af4cd99fbfd24320332f0cf51c7bb2f45135e5dae73ff6481abd15a1` |
| `afa3872c` | 3.41 / 3.50 | `c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | `a3e95e96f5ee0a78a7b9a5c64aa313cd7b28911e0cdc7887bec56eef50880298` |
| `bda8d72f` | 3.30 / 4.13 | `3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | `dd92b908b7c158b1762c501b59775b2676640596cacdf6e4c1324296ecfeae1d` |
| `94347450` | 3.78 / 4.84 | `c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | `689f14975fd95ef3b4751656b5a2545df4be0a2f72f58c525f0840d990d68f40` |

The local `s10/` output under `testcases/outputs/sandbox-20261214/` has
`speed-1/`, `speed-4/`, the matching `audit-*` data, `tables.py` (imports
S9's classifier and windows), `stages.py` and `heat.py`. Options for a future
unit are to integrate only the compressed part of a moving footprint with
the same force and moment on the mesh, and to solve the dura's anatomy
constraints separately in a coupled preconditioner. Test on identical
prescribed paths first, including the blade stroke and force cap. Profile
cutting and end-to-end thermal delivery independently.

##### Over-budget ticks, S9 (December 15)

**Benchmark rule.** Measure the tick gate on recordings made with the current default laws. Earlier recordings replay
under the law revisions they recorded, so they predate Cutting revisions 7–9, Attach 3 and Grasp 5. Keep them only
to check that digests are preserved. From S9, the benchmark is the lead's clean session of December 15
(`lead/clean2/recordings/`): six episodes of 937 to 8,227 ticks at 1440 × 900 and 1050 × 720. One unpaced pass per
episode was used.

**What ran under a placed hold.** From the retractor's placement at tick 3,940 of `4c1647b9`, every tick was slow.
The cost was the cutting family's tissue heat field, `Thermal::advance`, not failure or separation evaluation:

| Cutting-family step, ticks 4,000 to 6,313 | Total (s) | p50 (ms) |
| --- | ---: | ---: |
| Heat field | 26.6 | 12.9 |
| Failure, including 1.9 s of puncture | 2.3 | 0.07 |
| Fragmentation | 1.0 | — |

The bipolar heats tissue. The diffusion follows every cell to 1e-5 K above ambient, and the cells cool with a
50 s time constant, so the warm field grew from 8,400 cells at tick 4,500 to 31,263 at tick 6,300. Each cell paid
seven ordered-map insertions per tick, about 0.32 µs per warm cell.

**Heat field fix (`c549a400`).** Each face offset's contributions arrive already sorted by target cell. A seven-way merge
therefore adds each cell's contributions in source order, which is the map's order, and walks the keys in ascending
order. Sums, running totals and maxima are the same doubles. The cutting family fell to 9.4 ms at tick 6,000
(18.7 before).

The law, not the solve, keeps the remaining cost proportional to the warm cells. A coarser tracking threshold or a
sparse-to-dense switch would be a declared revision. The temperature publication also rewrites every warm cell each tick
(about 7 ms of publish at tick 6,300); a delta publication belongs to the publication path.

**Spikes.**

- **Attach, ticks 4,586 and 4,716 (238 and 119 ms).** A dura edit beside the hold flooded 137,000 sub-samples
  globally to prove the pieces still reach the far field. Nothing was freed. The global flood visited one sample at a
  time, with a hash lookup per sample and face. `c549a400` keeps the same traversal and early stop, with each cell's
  lookups made once per cell: 238 → 33 ms and 119 → 21 ms. A word-level global flood would not be byte-identical:
  floods share their `seen` set, and an early stop leaves it order-dependent.
- **Cutting at 550 and 204 ms, with publish 101 ms (ticks 6,310 and 6,311).** These do not reproduce in replay:
  19–20 ms before, 10 ms after. Every family was slow at once in the lead's run, so the cause was the machine.
- **Soft beside the hold.** Tick 4,400 had 1,167 rows, 972 of them from the bipolar. Ticks 4,716 and 4,717 had
  2,570 elements, 9–11 rounds and 60–69-iteration full rounds. This is the linear solve, unchanged. S7 and S8 found
  no byte-identical lever there, and S8's solver revision 2 was not faster.

**Class table.** Ticks over 25 ms / summed excess ms over the six episodes, one pass each. Before used the old paths
(`cutting-map-heat,attach-hash-flood`) on the same build. Loads were 3.8–5.1 before and 3.3–6.1 after. All 12 digests
are exact.

| Situation | Before | After | Stage |
| --- | ---: | ---: | --- |
| Hold + cut, edit | 508/12,761 | 519/12,477 | CG (cutting 2,832 → 1,537, attach 318 → 36) |
| Hold + indent | 395/7,492 | 271/6,242 | CG |
| Region install | 165/5,398 | 166/5,196 | CG |
| Cut, edit | 399/3,045 | 362/2,729 | CG, cutting |
| Hold + cut, no edit | 85/2,101 | 87/1,763 | CG |
| Hold + free motion | 189/1,389 | 80/786 | CG (was cutting) |
| Hold alone | 148/359 | 13/64 | — |
| Other | 122/559 | 119/616 | CG |
| Total | 2,011/33,105 | 1,617/29,872 | CG |

| Episode | Ticks | Before: p50/p95/max ms, over 25 | After: p50/p95/max ms, over 25 | Worst paced rolling 10 s |
| --- | ---: | --- | --- | --- |
| `4c1647b9` | 6,313 | 3.6/51.9/291, 1,231 | 4.0/47.1/241, 853 | 8.5 → 8.3/s |
| `02d3d177` | 4,546 | 4.4/23.2/59, 172 | 4.3/23.6/60, 182 | 38.8 → 39.1/s |
| `cea67453` | 4,469 | 2.7/22.0/73, 152 | 2.9/22.8/75, 166 | 39.3 → 39.1/s |
| `afa3872c` | 8,227 | 2.2/20.0/60, 258 | 2.2/20.1/63, 259 | 36.2 → 35.3/s |
| `bda8d72f` | 7,194 | 2.7/20.9/67, 198 | 2.7/19.7/58, 157 | 39.3 → 39.4/s |
| `94347450` | 937 | 1.5/6.7/25, 0 | 1.5/6.4/24, 0 | 40/s |

`test_restore_at_every_tick_of_a_recorded_session` now also spans the hold's placement (`4c1647b9` ticks 3,925–3,965,
solver revisions 1 and 2): 49 passed. Cutting, fluid, grasp, gravity, bone, contact and reference tests: 223 passed.

**Remaining over budget.** The worst window of `4c1647b9` (8.3/s) is the soft solve beside the hold. A cut or the
bipolar works next to it with 1,000 to 2,400 contact rows, 6 to 11 rounds and 50 to 70 iterations per full round on
2,500 elements. Hold at rest, in the heat field, is no longer a class.

Options for the remaining cost:

1. Fewer contact rounds for the bipolar's many rows, which is a declared law or solver change.
2. A faster contraction per iteration (S8), also a declared revision.
3. A thermal tracking threshold, a declared Cutting revision.
4. A delta temperature publication, in the publication path.

##### Over-budget ticks, S8 (December 15)

Same recordings, runner and median-p95 convention as S7; scratch in `s8/`.

**Restore at any tick (stage 0).** A replay that restores before every tick differed first at tick 4,345 of the A4
full1050 episode, in the fluid family only. The fluid's tissue intrusion (the capacity displaced tissue takes from each
liquid cell) was not archived and a restore cleared it. The next tick then saw the intrusion change, woke the pool and
settled cells the uninterrupted run left alone. `370e3b16` archives it as fluid version 3, written only while it is not
empty, so every recorded digest is unchanged.

Every tick's archive is identical across S4 cut, S5 programme ticks 800–1,400 and A4 for both tested restores:
restore before the tick, and a discarded tick followed by a restore. Recorded final digests are reproduced.
`test_restore_at_every_tick_of_a_recorded_session` covers cut ticks 320–420 and A4 ticks 4,330–4,360 under both solver
revisions.

**Cutting family (stage 2).** On the programme's 249 over-budget cut ticks with an edit, the family took 1,361 ms:

| Step | ms |
| --- | ---: |
| `failure()` | 1,262 |
| jaws and fragmentation | 52 |
| bridges | 47 |
| thermal | 0 |
| readout | 0.2 |

`failure()` computed a polar decomposition, strain and eigenvalues for every piece of each region. Its tear test reads
only pieces under a contact row, so the same commit computes only those
(`RESECTIONLAB_REFERENCE_PATHS=cutting-all-strains` restores the former path). Cutting-family totals fell
6,337 → 3,732 ms on the programme, 2,748 → 1,881 on A4 and 2,648 → 2,114 on the cut. Cut ticks with an edit fell
3,049 → 2,666 ms on the programme: removal and kerf booking remain. All digests are unchanged.

**Solver revision 2 (stage 1).** `solverRevision` is a soft parameter (archive version 12, linear law only). It is
declared through the scene input (`RESECTIONLAB_NATIVE_SOFT_SOLVER=2` in `physics_world.soft_input`) and replayed with
`native_tick_trace.py --law-override solver-2`, whose separate baseline is `expected-solver-2.json`.

Revision 1 archives, recordings and digests are unchanged. A rest state is kept when only the solver changes.

Revision 2 has two parts:

- **(a) Deciding rounds.** A probe recorded, in every contact round, the residual at which the round's final set change
  first became visible. Converged full rounds whose set then changed held 8,077 programme iterations and 14,142 A4 iterations.
  Breaking at 1e-3 would save up to 6,606 and 9,295 iterations, with 49 and 26 false alarms. Testing at every decade
  instead was worse (+12 % iterations, +81 % rounds on 500 cut ticks). So rounds without the fixed-iteration predictor
  test their set once, at a relative residual of 1e-3. The step still ends only on a solve converged to 1e-8 whose set
  `update(true)` leaves unchanged; otherwise it is flagged as before.
- **(c) Single-precision V-cycle.** Float copies of the non-coarsest level blocks are summed in double. Outer CG,
  residuals and convergence tests remain double.
- **(b) Krylov recycling: not built.** After a round's set change, the residual is local to the changed rows. The
  previous round's Krylov space was built for another residual, and the [3, 3, 3, 22] pattern leaves 9 short
  predictor directions for most edit ticks.

`soft-solver2-exact-rounds` and `soft-solver2-double-cycle` in `RESECTIONLAB_REFERENCE_PATHS` remove (a) or (c).

Ticks over 25 ms / summed excess ms. Revision 1 and (a)+(c) are median-p95 of three; single parts are one pass. Real-start tests under revision 2 used `RESECTIONLAB_NATIVE_SOFT_SOLVER=2`; synthetic coupons stay on revision 1.
Loads (cut, programme, A4):

- revision 1: 7.73/5.92/4.52
- (a)+(c): 4.75/5.04/4.94
- (a): 6.21/6.48/5.68
- (c): 4.11/3.61/3.17

| Situation | Revision 1 | (a)+(c) | (a) | (c) |
| --- | ---: | ---: | ---: | ---: |
| Cut, edit | 315/1721 | 366/2618 | 316/1746 | 333/2081 |
| Region install | 46/995 | 48/1136 | 48/1032 | 47/1083 |
| Hold + cut, edit | 42/310 | 44/402 | 42/332 | 42/363 |
| Moving without soft rows | 58/296 | 63/380 | 59/322 | 59/381 |
| Hold + free motion | 18/182 | 18/251 | 16/171 | 18/231 |
| Other | 40/190 | 55/264 | 40/186 | 46/240 |
| Total | 519/3694 | 594/5053 | 521/3788 | 545/4379 |

Per recording, p50/p95/max ms and ticks over 25 ms:

| Recording | Revision 1 | (a)+(c) | (a) |
| --- | --- | --- | --- |
| Cut | 4.34/21.54/49.78, 31 | 4.58/22.84/68.37, 44 | 4.43/22.02/50.15, 36 |
| Programme | 7.62/25.72/77.21, 308 | 7.95/27.17/116.41, 348 | 7.74/25.88/80.84, 303 |
| A4 | 2.80/17.58/85.02, 180 | 2.92/18.42/96.36, 202 | 2.82/17.59/93.13, 182 |

CG iterations:

| Recording | Revision 1 | (a)+(c) | (a) |
| --- | ---: | ---: | ---: |
| Cut | 27,260 | 28,122 | 27,275 |
| Programme | 140,053 | 138,457 | 135,729 |
| A4 | 171,520 | 175,283 | 171,393 |

Brain cut ticks with an edit averaged 74.1 → 78.0 → 74.0 iterations and 3.68 → 3.71 → 3.71 rounds on the programme.
The paced A4 model's worst rolling 10 s window was 387 ticks (38.7/s) under revision 1 and 381 (38.1/s) under (a)+(c),
both ending at tick 410.

**Accuracy evidence (revision 2, two worlds in lockstep on every tick).**

| Recording | Max displacement difference (largest displacement) | Max row-force difference (largest force) |
| --- | --- | --- |
| Cut | 3.0e-7 mm (6.44 mm) | 1.4e-10 N |
| Programme | 1.6e-6 mm (5.54 mm) | 1.8e-10 N (2.9e-3 N) |
| A4 | 2.9e-6 mm (5.94 mm) | 1.7e-10 N (2.7e-3 N) |

- Declared band: 1e-5 mm and 1e-6 N, well below one sub-sample (0.17 mm) and the force resolution of the rows.
- The contact rows were identical on every tick.
- Every revision 1 and revision 2 solve reached the declared 1e-8 relative residual (worst 9.9997e-9 and 9.9998e-9).
  The step-acceptance criterion applies unchanged, with zero unconverged ticks under both revisions.
- Revision 2 gives one digest across three passes, two workers, reversed task order and a mid-session restore on each
  recording.

**Decision.** Revision 2 should not become the default:

| Row | Result |
| --- | --- |
| Accuracy in the band | PASS |
| Determinism (1–4 workers, order, restore) | PASS |
| Every-tick restore | PASS |
| Tests under revision 2 | FAIL: 153 passed, 1 failed (`test_intact_start_off_plan_scalp_incisions_pass_by_pass[120.0-2.79]`: the second scalpel pass ends 1.8 mm shallower than the first; it passes under revision 1) |
| Edit tick toward an ordinary tick (about 12 iterations, one round) | FAIL: 74 → 78 (a+c), 74 (a) |
| Excess at most half of 4,006 ms | FAIL: 5,053 (a+c), 3,788 (a) |
| Programme p95 ≤ 25 ms | FAIL: 27.17 (a+c), 25.88 (a) |
| No paced rolling window below 39.6/s | FAIL: 38.1/s |

(a) is neutral: 3 % fewer iterations on the programme only. (c) alone (545/4,379; iterations 28,176, 142,781 and 175,381; worst rolling window 38.6/s) is a net loss: per-round float copies and conversion cost
more than the halved block traffic saves; blocks of these regions stay cache-resident.

**Installs (stage 3).** Under (a) the dura's install ticks are unchanged (48/1,032 against 46/995 ms). Its full rounds
mostly change their set only at the converged end, where no earlier test can see the change. The 79 ms first settle is
unchanged.

**Remaining over budget, with options:**

- Brain cut ticks with an edit: about 74 iterations over 3.7 rounds on the programme, and the cutting family's remaining
  removal step.
- Installs.
- Hold ticks.

All are CG time per iteration × iterations. A faster contraction is left (S7 measured 0.59 per iteration):

- a stronger smoother, such as Chebyshev degree 3–4 or one Gauss-Seidel sweep on the finest level;
- exact level-1 Galerkin products in place of the rotated reference projections.

Each of these would itself be a declared revision measured by `--law-override`.

##### Over-budget ticks, S7 (December 15)

Same recordings, runner and median-p95 convention as S6; scratch in `s7/`. The S6 baseline reran on `cd536c9c`
at loads 4.33/4.82/5.03 to 573 ticks over 25 ms and 4,760 excess ms (S6: 559/4,603), with all digests equal.

**Cut with a topology change.** A probe build timed each V-cycle level and setup part on these ticks (S5 programme,
257 ticks, 9,313 iterations). The preconditioner is not weaker after an edit:

- The contraction per iteration matches ordinary single-round solves (log10 −0.23 to −0.25 against −0.22 to −0.24).
- So does the cost: about 0.31 ms per iteration at 3,300 nodes. Level-0 products already stream their blocks at about 165 GB/s.
- The Chebyshev bound 8 lies 12 % above λmax(D⁻¹A) = 7.14 (60 power steps). A rigorous block-Gershgorin bound exceeds 8 on every level.
- One worker costs 1.4–2.2× more per iteration, so synchronisation is not the cost either.

An edit tick costs more because its solve starts further from the solution: initial relative residual 0.04–0.7
after the warm start against 1e-4 to 1e-5. It also runs more rounds: about 4 per tick, of which about 3 are three-iteration predictor
restarts, then one or two full solves of 16–41 iterations. That is about 36 iterations per tick, against 12 on an ordinary tick.
Fewer iterations would change the bytes and need a declared solver revision; see options below.

What an edit tick spent outside the solve was the soft-row scan: 4.8 ms per tick (1,245 ms over 257 ticks). Any edit
inside the active elements' box, and any tool motion, rescanned the whole box. `f0b068e4` visits only the voxel box of the
capsules' reach (the eight corners of each capsule's RAS box, plus one cell), with the same cells in the same order.

**Moving without soft rows.** `f0b068e4` also culls each sweep substep's admissibility test exactly:

- Clearance is 1-Lipschitz, and a pose is a rigid image of a reference pose. A sample can therefore fail only once the tool's
  motion bound |dx| + θ(|p − x_R| + |dx|) reaches its slack at the reference (CULL_EPS_MM = 1e-6).
- Only 3.5 % of sample tests still need a clearance evaluation. The reference is renewed when more than a quarter do.

What remained was fresh gathers (about 950 of 1,055 ms). A tool sliding within a chunk of its target gathered afresh
for every chunk. S6's cover is exact for any travel up to a chunk, and `332348bd` reads it on every chunk after the first.
Substep and sample counts are unchanged.

Old paths: `RESECTIONLAB_REFERENCE_PATHS=contact-full-scan,contact-full-admissible,contact-long-cover` (the app episode
with all three replays to its digest).

Ticks over 25 ms / summed excess ms, median-p95 pass. Loads (cut, programme, app):
4.33/4.82/5.03 → 4.19/3.73/3.55 → 2.68/4.27/3.87 → 4.39/4.17/4.45.

| Situation | Baseline | Scan | Sweep cull | Cover | Main stage |
| --- | ---: | ---: | ---: | ---: | --- |
| Cut, edit | 329/1963 | 329/1792 | 321/1737 | 326/1766 | CG, cutting |
| Region install | 45/1012 | 45/1005 | 46/979 | 45/1187 | CG (dura rounds), dura first settle |
| Moving without soft rows | 88/995 | 88/1001 | 83/657 | 61/366 | Stiff sweep, CG |
| Hold + cut, edit | 42/333 | 42/319 | 42/311 | 44/332 | CG |
| Hold + free motion | 24/247 | 17/156 | 16/158 | 16/163 | CG |
| Hold alone | 12/71 | 12/63 | 11/61 | 12/70 | CG |
| Other | 33/139 | 28/133 | 28/111 | 30/123 | CG |
| Total | 573/4760 | 561/4469 | 547/4013 | 534/4006 | CG |

Over 25 ms by recording: 34/331/208 → 38/309/187. Summed iterations and rounds are unchanged; all 12 digests match.
The install row's last column includes one noisy 226 ms instance of tick 917. The paced model of the app episode
misses the first fixed 10 s window by one tick (395). Its worst rolling window holds 387 ticks (38.7/s), ending at tick 410:
302 of 369 excess ms are brain cut ticks with a topology change.

**Remaining over budget, with options:**

- **Cut ticks with a topology change (CG, cutting family 7 ms):** cutting is outside this unit. Solver options all need a
  declared, opt-in solver revision replayed by override:
  - a single-precision copy of the level matrices for the V-cycle (about 72 % of CG streams them);
  - Krylov recycling across contact rounds (round systems differ by a few rank terms);
  - inexact solves of the full rounds until the active set settles, with a final round to 1e-8.
- **Installs:** the dura's 6–10 full contact rounds of about 45 iterations on 200–300 elements, and its first settle
  (79 ms on two ticks).
- **Holds:** CG.
