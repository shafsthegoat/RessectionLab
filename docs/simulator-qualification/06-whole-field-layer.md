# Simulator qualification · A layer under the whole exposed field (January 2, 2027)

Part of [Simulator qualification](../simulator-qualification.md).

**Status: field revision 1 is built and off.** It is declared with
`RESECTIONLAB_NATIVE_FIELD=1` and stored in soft archive 22. It needs the
linear law and solver 1. It passes the checks below, but brief 21 is not
finished: see [open](#open). Nothing in a profile uses it.

## What it changes

Without it, only the fine cover around a tool is solved, and the edge of that
cover is pulled back to the scan. With it, a second region of the same tissue
on 4 mm elements lies under the cover. Its box reaches 24 mm beyond the
cover's centre, and grows when the centre comes within 16 mm of a side. The
stiffness of each element comes from the fine material inside it, and parts
that are separated inside one element get separate pieces. Labels, geometry
and the material grid are not touched.

**One displacement, counted once.** Each tick the cover passes the force
through its edge to the layer. Inside the cover the layer follows the cover's
own displacement in proportion to the material the cover stands for. The
cover's edge springs then lead to the layer instead of the scan and carry the
last force, so that they hold nothing back once the two agree. The papers use
one fixed mesh; this coupling between a fixed layer and a cover that moves is
ours.

- **Weight.** The scan was taken with the tissue already hanging under its own
  weight, so each element keeps the strain that carries it. Nothing moves until
  something acts. Tissue that is undercut later does sag.
- **Removal.** A force kept at the edge shrinks with the stiffness that is
  left there. Scaled by spring stiffness or by mass instead, it ran away after
  removal or was 12 to 20% wrong.
- **Parted nodes.** A kept force belongs to a sample of material, not to a
  lattice point. Shared out at a parted point, it pushed a sliver of 20
  samples 18 to 50 mm away.
- **Off the tick thread.** The layer is solved beside the rest of the world
  between two soft ticks. The result does not depend on workers or timing.
  `RESECTIONLAB_REFERENCE_PATHS=soft-inline-field` solves it on the tick thread
  with the same digests.

## Accuracy

The reference is the same engine with the whole slab in one fine cover: 20 mm
of tissue on bone, 40 mm wide, a 6 mm pad held for 60 ticks.

| Case | Cover alone | With the layer |
| --- | ---: | ---: |
| Press, force at the pad | −6.5% | +0.3% |
| Drag, force at the pad | +1.1% | +0.6% |
| Displacement beyond 9 mm, press / drag | not represented | 2% / 1% off |
| Largest motion at rest under gravity | 1.28 mm | 0 |
| Undercut flap held open, then let go: distance from where it hangs when never held | – | under 0.1 µm, of 6.1 mm |

On a block larger than the layer's box the force error was −3.5, +7.5 and
−5.1% for press, drag and blade. The size of the box matters more than that of
the elements: 4, 6 and 8 mm gave similar errors. These three were measured
before the last changes to weight and kept forces.

**A cut is not bridged.** One side of a slab is pulled 1 mm away from the
other. Uncut, the tissue beyond the line moves 0.39 mm where the cover reaches
it and 0.43 mm where only the layer does. After a 0.25 mm cut through the
middle of the layer's elements it moves 0.0 mm in both.

**It stays where it was left.** An undercut flap, 20 × 16 × 6 mm with the
brain's own creep, was held 3 mm open for 60 s, let go and watched for 180 s.

| After letting go | 1 s | 15 s | 80 s | 180 s |
| --- | ---: | ---: | ---: | ---: |
| Farthest from the same flap never held, mm | 4.2 | 2.1 | 0.26 | 0.03 |
| Farthest from the scan, mm | 20.7 | 22.9 | 24.7 | 24.9 |

Two runs gave the same digests. The whole block in one fine cover ends 0.2 mm
from its never-held rest and 29 mm from the scan. It carries no weight on the
scan, so the block sags as well.

The reference cases give the same passes and failures as without the layer.
One ungated number moved: IND's change under refinement, a case that fails
either way, from 17.9 to 22.4%.

**A1d.** The force of a 1 mm needle fell from 0.040 to 0.0034 N with the layer.
That is not an error of the layer. Without it the engine misses its solution on
21 ticks of this case, in six bursts of up to 40 mN. With it none are missed,
and the largest force is 3.4 mN. The median in the tissue is the same (2.6
and 2.5 mN).

## What is drawn

The display gets the layer's motion around the cover as it gets the cover's:
a displacement for each cell and each vertex of the pia, at the source's own
resolution. In the slab test 22,320 cells beyond the cover are drawn within
2 µm of where the layer has them. Only tissue around nodes that moved 1 µm
since it was last sent is sent again, and the differences add up to exactly
what a full publication says. On P1 the layer holds 94,000 displaced cells on
average and 28,000 of them change in a tick.

## Cost

P1 replayed at the rate of the live app, 25 ms a tick, 6 workers, no other
load. The recorded inputs go into a world that now moves differently, so the
columns do not solve the same tissue.

| P1 | Off | On |
| --- | ---: | ---: |
| Tick, mean | 6.5 | 6.0 |
| Tick, p95 | 11.4 | 12.0 |
| Slowest 3%, mean | 14.2 | 15.5 |
| Longest tick | 45 | 59 |
| Publishing, mean / p95 | 0.25 / 0.54 | 0.89 / 2.5 |
| The layer's solve, off the tick thread, mean | – | 3.5 |

H1, before the last change to growing: p95 13.2 off and 13.0 on.

- **The solve** took 6.8 ms. Stopping at 1e-5 instead of 1e-8 and three
  threads instead of two brought it to 3.5. That tolerance moves no node by
  more than 0.006 µm from a solve to 1e-11, when pressed, cut and let go.
  Single precision gained nothing.
- **Growing** stalled ticks for 85 to 227 ms. The larger box is now made beside
  the ticks from the material of the tick that asked for it, and takes over 12
  ticks later with the state the smaller one has by then. The asking tick pays
  about 16 ms. Saving, reopening and cutting while it is being made give the
  same digests.

## In the app

- **At rest** nothing moves. Five views at 1050 × 720 and 1440 × 900 taken
  twice differ only where the clock's digits are. Before this, the layer took
  over a 0.05 mm sag from the cover and spent seconds forgetting it, which
  moved 7,900 drawn cells. It now starts on the scan when nothing acts.
- **Stops do not change.** Three recordings replayed with the same hand
  commands (P1, H1, ten cuts; 17,670 ticks) stop each tool on the same kinds
  of structure on every tick. Tools stand at most 0.24 mm apart and the
  aspirator removes the same amount within 2%. The December 26 sites were not
  replayed themselves: their placements belong to an older start.
- **Under load** the surfaces are smooth at both sizes. The dark slits beside
  the cavity that the cover's cut-off motion leaves are not there.
- **The app is too slow with it.** Drawing falls from 43 to 24 frames a
  second. The page takes 28 ms to install an update instead of 5, because five
  steps walk all 150,000 displaced cells each time, although about 22,000
  changed. The operator of P1 then sees the tool late, overshoots each stroke
  and opens 248 to 266 mm³ instead of 171 to 227 (95 earlier runs). In none of
  three runs could the retractor then pass the folded scalp.

## Open

- **Do not switch it on in the app yet.** About 100,000 of those cells move by
  more than 10 µm under load, so leaving cells out is no cure. The layer has a
  few thousand nodes; the page should get those and let the graphics card
  interpolate. Until then a live session with the layer measures the page.
- **Two engine gates are missed narrowly.** The p95 of a P1 tick is 0.6 ms
  longer, which is the time to publish the larger field. The solve takes
  3.5 ms, and the brief asks for 3.

Run `.venv/bin/python -m pytest tests/test_physics_field.py -q -s`, and the
reference cases with `scripts/physics_reference.py --field-revision 1`.
