# Simulator qualification · Slivers between neighbouring cuts (January 1, 2027)

Part of [Simulator qualification](../simulator-qualification.md).

**Decision: strand revision 1 passes the accuracy checks below and stays
off.** It is declared with `RESECTIONLAB_NATIVE_STRANDS=1` and stored in
soft archive 21. It enters a profile only on the owner's word. The timing
is in [what grows with each cut](../rehearsal-performance/35-realtime-rehearsal.md#what-grows-with-each-cut).

## What slows the solver after many cuts

Nine exported systems of a ten-cut recording were taken apart. Every slow
motion, with an eigenvalue of the preconditioned system under 0.1, belongs
to one strand: three to five pieces, one element wide, left between two
cuts and hanging from firm tissue. Such a piece has 0.2 to 8% of its full
stiffness. A slow motion moves 12 to 20 nodes within 2 to 5 mm. None is a
motion of the flap as a whole.

- The first coarse level cannot follow them: it misses 99 to 100% of their
  energy. Solving that level exactly changes nothing.
- Four smoothing passes on the fine level halve the iterations, so the fine
  level is where the remedy belongs. Tighter bounds of the smoother save
  only 10%.

## The remedy

The smoother treats one node at a time. Revision 1 finds the connected
groups of nodes whose pieces are all below one eighth of the region's
firmest modulus, and solves each group exactly in the smoother. The groups
and the remaining single nodes still divide the nodes among them, so an
element still meets at most eight blocks and the smoother's bound holds as
before. Equations, tolerance and contact rules are unchanged. The groups
are found again at every setup, so a moving region carries nothing over.

Each group is factored in minimum-degree order. Slivers are chains and
trees, and this order adds almost no fill. A stored inverse and an envelope
factor were both slower. A group is capped at 192 nodes. With a limit of a
quarter instead of an eighth, groups passed the cap, were split, and the
iterations rose again to 20 to 25. At one eighth they stayed at 15 to 19 in
every take.

The idea of smoothing by patches is published. Choosing the patches from
the stiffness a cut leaves behind is ours.

## A rejected candidate

Deflation keeps the slow motions of earlier ticks and removes them from the
next solve. Twelve vectors took the tenth pass from 49 to 34 iterations and
forty vectors to 22 to 26. Projecting them cost 8 to 9 ms per tick, so the
p95 rose from 19 to 31 ms. The slow motions are many and local, which is the
wrong case for it. The code was removed. Coarse levels that see the cut, the
second method considered, were not built: the coarse level is not where the
loss is.

## Accuracy

| Check | Result |
| --- | --- |
| Comb of slivers (`tests/test_physics_soft.py`) | 141 → 35 iterations, error against a 10⁻¹² solve 1.5e-10 → 1.1e-11 mm |
| Reference cases, paired | A1b, B1, B2(a), C1–C4 and E1–E4a pass with both. A1a, A1c, A2a, A3, IND, B2(b) and D2 fail with both, as before. A1d, A2b and A5 were run short and give no verdict. |
| Numbers inside those cases | 28 of them differ, by at most 3.5 parts in a million |
| 77 sampled ticks of ten cuts, each solved both ways | largest difference 0.07 µm and 0.14 mN |
| Same ticks, same contact set | error 30 to 70 times smaller than today's |
| Contact set | differs in up to 20 rows on 40 of the 77 ticks. All are rows within the existing 0.1 µm rule |
| Penetration over the replay, max | 0.313 → 0.171 mm. Controls with today's solver at tighter tolerances: 0.321 |
| Recordings without the declaration | P1 (12,012 ticks), H1 (2,231) and ten cuts replay to their digests |

A long recording does not follow the same path. The first removed cell that
differs is at tick 747. Today's solver with its tolerance tightened from
10⁻⁸ to 10⁻⁹ also leaves its own path, at tick 781. Material removed over
the ten cuts was 13,686 samples today, 13,460 with strands and 12,991 to
13,434 in the controls. A cut is decided by contacts that turn on the last
bits, so these numbers describe the spread of one plan, not an error.

D1 was not run, and A4 and E4b give no verdict on either path. A5 was stopped
after twenty minutes on its finest grid.

Run `scripts/physics_reference.py --strand-revision 1` for output under
`strands-1/`.
