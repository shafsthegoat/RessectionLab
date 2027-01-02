# Simulator qualification · Cuts without a width (January 2, 2027)

Part of [Simulator qualification](../simulator-qualification.md).

**Edge split revision 2 is built and off.** It is declared with
`RESECTIONLAB_NATIVE_EDGE_SPLIT=2` for every instrument with a sharp edge: the
scalpel, the dural scissors and the micro-scissors. An instrument stores the
choice as `edgeSplitRevision`. Without it the edge clears a groove as before,
and every earlier recording replays to its digest. Tools that remove tissue
(CUSA, suction, drill, punch) are not affected.

## What changes

The energy balance still decides whether and how far the blade advances
([section 1 of `cutting.hpp`](../../src/resectionlab/physics/cutting.hpp)). What
it then does is different:

- **Groove (revision 1).** Every sub-sample under the blade's cover is removed.
- **Split (revision 2).** Every sample stays. The links between samples that
  the blade's mid-surface passed through are cut. Each cut link records where
  between the two samples the blade crossed, and the blade's normal there.

Pieces form from what is still linked, exactly as they did. The two lips carry
their own nodes, and contact between them acts on the recorded crossing, not
on the sample's faces. The wedge pushes the lips apart while it is in the cut.
Grid archive 5 stores the links; stream FIELD 24 publishes them.

Five rules keep a cut whole and in one plane:

1. A stroke within 0.5 mm of an open cut continues it.
2. A chip of at most 256 samples inside one bond group stays with the lip it
   mostly lies in, joined by one link. A crumb a later tear frees is tied to
   the neighbour that is nearest now, until it hangs on more than a crumb. It
   never ties a lip that has been turned away back to the other side.
3. When no uncut link is left at the edge, the hand's spare load pays for
   links still whole inside the blade's body. A blade loaded against bone also
   parts the last film within one sample ahead of it.
4. A neck beside a split that tears parts by its links. Nothing is removed.
5. A hole of at most six links (0.4 mm²) in the middle of a cut is closed. The
   blade shivers sideways from tick to tick, and a sample at its plane can
   change sides after the edge has passed. The hand pays for these links. A
   sample that would hang on nothing is left alone.

## One 10 mm stroke

| | Groove | Split |
| --- | --- | --- |
| Scalp, 0/45/90/180°: samples removed | 800–1,580 | 0 |
| Scalp: width of the track | 1.6–1.8 mm | lips closed, 0.000 mm |
| Scalp: 0.5 mm intervals covered | all | all; at 90° all but the last 1 mm |
| Exposed cortex, 45°/90°: samples removed | 497/765 | 0/0 |
| Exposed cortex: intervals covered of 20 | 19 | 18–19 |
| Cortex: mean tick at 0/45/90° | 5.1/7.6/9.3 ms | 4.5/8.0/9.1 ms |

The cortex was exposed for this test through a 22 mm window in the intact
patient head. At 0° the line runs into a sulcus and neither law holds its
depth there (1 of 20 intervals).

Most of the groove's loss is not the blade's thickness: it comes from the
puncture rule, which clears the whole cover at the tip.

## Scissors and thin layers

**Scissors** use the same mechanism. Both edges cut in the plane midway between
them, under the grip's own energy balance, where the tissue now is. A 3 mm
strip comes apart in two pieces, 0 samples removed, for 3.3 mm² charged against
a section of 3.0 mm² (the groove: 138 samples and 3.1–3.6 mm²). A 1 mm vessel
is cut through for the same work as before, within 15%. At the declared
toughness of dura, closing scissors still do not cut it at 2 N: that limit
belongs to the energy law and did not change.

**The dura and the scalp use this mechanism too, not the membrane section.**
The section says how thick a sheet of one cell is. It does not say how a cut
is made, and the two work together. Dural scissors closed on a sheet of one
cell, with and without a declared thickness:

| Declared thickness | Load passed to the other side, before | After | Removed |
| --- | ---: | ---: | ---: |
| none (1 mm cell) | 19% | under 1% | 0 |
| 0.68 mm | 56% | 0.001% | 0 |
| 0.35 mm | 80% | 0.001% | 0 |

The price of a cut follows the layers of samples a sheet keeps, not its
declared thickness: 2.1 mm² for a true section of 1.05 mm² at 0.35 mm. The
groove's rows are charged the same way.

## Ten cuts in a row

| Replay of the same recorded hand | Groove | Split |
| --- | --- | --- |
| Samples removed | 30,898 | 0 |
| Mean tick | 5.30 ms | 3.93 ms |
| p95 tick | 18.61 ms | 11.45 ms |
| Solver iterations in slow ticks | 105 | 36 |

The split is faster because it leaves no thin ribs between neighbouring
grooves. This is an offline replay. Live timing is in
[record 35](../rehearsal-performance/35-realtime-rehearsal.md).

## Checks

| Check | Result |
| --- | --- |
| Severed attachment (B1), limit 1% | 0.00% |
| 24 mm scalp cut, blade lifted out | lips 0.00 mm apart |
| The same cut, one lip pushed aside with 6 N | 0.33 mm apart at most; replays to its digest |
| Lips pass through each other | p95 30 µm, worst 80 µm |
| Area paid for, static coupon | up to 5% more than the groove: it also parts the last 0.25 mm over the plate |
| Blade bridge, strip pressed and peeled at 11 offsets, blade of the Rehearse profile | scalp 11, dura 10 (groove 11 and 11). Nothing removed |
| 120 strokes in 12 live takes, replayed | 117 through over their whole length; 3 keep a thread in the first or last 0.5 mm of the line |
| Six recordings made with the groove | same digests |
| Split runs repeated | same digests |

In the dura strip that fails, the cut itself is whole. As the near lip lifts it
presses on the far one, which comes off the bone at 38°. With the older blade
revision, 1 scalp and 4 dura strips of 11 fail: three of those stay joined in
the corner that the bench drags into its own plate, where it has no contact.

**Exactness.** The same stroke was solved to 1e-8 and to 1e-10. At 2 mm depth
and 5 mm/s the path differs by at most 0.24 mm and the depth by 0.48 mm
(medians under 0.05 mm). With the groove it is 0.04 and 0.07 mm. Proposed
bound: path within 0.25 mm, depth within 0.5 mm, for strokes within the hand's
strength. The bound was chosen after seeing these numbers. A stroke near the
hand's force limit (3 mm, 8 mm/s) differs by 1.3 mm in depth, because one of
the two runs reaches the limit and the other does not.

## Picture

The same hand path was played in the app with the groove and with the split,
at 1050 × 720 and 1440 × 900 (views 45, 16 and 20 mm wide). The path: a 24 mm
stroke, then the blade goes back into its cut and pushes one lip aside.

- **Groove:** a trench 1.5–2 mm wide with a ragged floor. The second push
  cuts a side branch.
- **Split:** one hairline. It stands open 0.6 mm at the blade, with smooth
  lips and cut faces, and is closed elsewhere.

- **Ten cuts side by side**, recorded live: the groove leaves ten ragged
  trenches with ribs between them, the split ten whole hairlines.

A closed cut shows a raw edge 0.03 mm wide on each lip. It is a colour, not a
groove. Without it the cut could not be seen at all. How it is drawn:
[viewer notes](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md).

## Open

- On the patient's scalp the blade moves sideways from tick to tick by
  0.24–0.30 mm (p95), with the groove as with the split. The split draws it
  as a slightly uneven line; the groove hides it. The cause is not known.
- A cut in the dura or the brain is not drawn: those surfaces are posed by whole
  cells, so two lips at the same place cannot part in the picture.
- A cut without a width beside tissue that was removed (suction, CUSA), and
  the **Inspect cut** view of a split, were not checked in the picture.

## New here

Cutting links between sub-samples on a voxel grid, with the crossing and the
normal kept on each link, so that contact and drawing use the blade's own
path instead of the grid. Splitting along faces and duplicating nodes are
published (Dick 2011, Molino 2004).
