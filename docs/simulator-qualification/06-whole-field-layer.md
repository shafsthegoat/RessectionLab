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
the elements: 4, 6 and 8 mm gave similar errors. In a separate 60 s retraction
of a viscous flap the tissue came within 35 µm of its never-held rest after
120 s, 5.8 mm from the scan, with the same digests in two runs.
This paragraph was measured before the last changes to weight and kept
forces, and has to be repeated.

The reference cases give the same passes and failures as without the layer.
Two ungated numbers moved: IND's change under refinement (a case that fails
either way) from 17.9 to 22.4%, and the force of a 1 mm needle in A1d from
0.040 to 0.0034.

## Cost

| Recording, 6 workers | Tick p95 ms, off → on | Slowest 3%, mean | Layer's solve, mean / p95 | Largest stall when the box grows |
| --- | ---: | ---: | ---: | ---: |
| P1 | 9.1 → 8.6 | 12.2 → 16.6 | 6.8 / 12.4 | 227 |
| H1 | 10.3 → 9.8 | 13.2 → 16.2 | 0.05 / 0 | 85 |

The recorded inputs are replayed into a world that now moves differently, so
the two columns do not solve the same tissue.

## Open

- A1d's force fell by a factor of twelve. The cause is not known.
- The box grows on the tick thread. That stalls it for 85 to 227 ms.
- The layer's solve takes 6.8 ms on P1, and the brief asks for 3.
- The force check across a cut, drawing the tissue around the cover, and the
  three access sites have not been done. The reference views have not been
  compared.

Run `.venv/bin/python -m pytest tests/test_physics_field.py -q -s`, and the
reference cases with `scripts/physics_reference.py --field-revision 1`.
