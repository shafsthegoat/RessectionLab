# Mechanics and geometry core evaluation, November 30, 2026

This is the evidence behind the architecture decision on branch
`shaf/the-game-engine-branch`: which parts of the engine's discretization limit
realism on the real case, and which do not. It is a research prototype record,
not a medical device claim.

The experiments were bounded prototypes that wrote no production code. They ran
on saved states of the EDEN2020 CTRL_1277 operation (run 8 and run 9). Scripts,
`results.json` (keys `E1`–`E6_*`) and figures are archived on the owner's drive
as `qc/engine-speed-20261130/mechanics-eval.tar`; collaborators do not have that
drive. Materials are uncalibrated in every model compared, no C++ timings were
measured, and the brain-shift field remains an assumed 5 mm.

## Decision

- The current engine stays the bit-exact reference path for existing recordings.
- New physics arrives as opt-in, versioned declarations, in this order: a
  sub-cell removal and contact field (built: `removalFieldV1`), the repository's
  hex continuum in place of the lattice law (not built), then render embedding
  against a fine rest-space field of the source surface (not built).
- XPBD is not adopted and SOFA is not a dependency.

## Measurements

| Subsystem | Measured limitation of the current engine | Alternative, as measured | Verdict |
| --- | --- | --- | --- |
| Tissue deformation | The lattice law is wrong as a law, not as a grid (diagonal against axis differs by 1.5%). Against the hex continuum on a 24 mm patch: rms displacement error 54% in compression, 61% in shear, 55% under gravity (sag 0.14 mm against 0.48 mm); volume change p95 0.20 against 0.034. | XPBD small steps: 4.0% and 5.5% at 64 substeps per tick, 18% at 32, fails at 8 (161%); about 41 s per simulated second per 10,000 tetrahedra in NumPy. Hex continuum: the reference; one factorization of 65,000 unknowns took 19 s. | Fundamental limit. Replace the law with the hex continuum, not XPBD. |
| Adaptive resolution | The brain is 805,769 cells at 1 mm. A uniform 4 mm mesh gives 84% error at the tool. | A 20 mm fine zone in a 4 mm cage: 3.8% error at the tool, 11% at 5–8 mm, 25% beyond 8 mm, with 16% of the unknowns. | Undecided; fails its own 20% far-field limit. |
| Removal and contact | Over 264 recorded CUSA strokes (2,276 mm³), 72% of the removed volume lies outside the swept tip and removed volume is 3.7 times the tissue swept. Raster contact: 6.3% false contacts (gap p95 0.82 mm), 2.3% missed (penetration to 0.50 mm). | Sub-cell field: volume ledger within 0.49% p95 per stroke, exact integer conservation; wall 0.12 mm p95 from analytic at 0.5 mm, 0.16 mm at 1 mm (0.1 mm was the target). | Fundamental limit. Replace geometry and contact; keep cells as identity carriers. |
| Dura and sharp cuts | The dura is 869 one-millimetre cells that open only along 88 pre-authored seams and then rotate rigidly. | A shell with virtual-node cuts opens under tension with identities kept; XPBD cannot hold physical dura stiffness (edge-length jitter 3.1% median). | Representation is a limit; solver undecided. |
| Render and physics coupling | The cortex is drawn 1.94 mm p95 from the collision surface (2.65 mm after shift), up to 13–17 mm in sulci the grid fills. | A shared 0.5 mm rest-space distance field of the source surface: 0.12 mm p95, 0.25 mm maximum, unchanged under deformation. | Fundamental limit of raster registration. |

## Where the alternatives were not better

- XPBD collapses volume when under-substepped, has an absolute error floor of
  about 0.05 mm (worse than the lattice in relative terms for small loads) and
  did not handle stiff membranes.
- The sub-cell field prototype missed its 0.1 mm wall target and was marginal
  on time at 1 mm.
- The hex reference itself differs by 3–6% globally between 1 mm and 2 mm, and
  by 35% in a local retraction.

## What followed on the branch

`removalFieldV1` was built and compared on the real case in
[the CUSA contact model](../../docs/cusa-contact-model.md). The local hex
continuum is available from a quiescent start through the opt-in
[tissue mechanics revision 3](../../docs/surgical-physics-v2.md#tissue-mechanics-revision-3).
The December 1 exposed-field control drew from the acquired CTRL_1277
rehearsal at action 267. The owner drive holds the bound replay script,
execution log and verified hashes in
`qc/engine-speed-20261130/mechanics-v3-exposed-coupon/`. The log records the
isolated 11:18:58–11:19:05 EST run (PID 4135). The state of every gate is in the
[exit-gates table](../../docs/operative-rehearsal-resume.md#exit-gates-for-the-engine-speed-and-real-time-work-set-november-30-2026).
