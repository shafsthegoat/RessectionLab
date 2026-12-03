# Tissue mechanics revision 4, December 3, 2026

Revision 4 is an opt-in, versioned declaration of the engine's local Hex8 patch.
It is described in [surgical physics V2](../../docs/surgical-physics-v2.md#tissue-mechanics-revision-4),
and its controls are listed in the
[validation contract](../../docs/tissue-mechanics-validation.md#controls-of-the-engines-local-hex8-patch-revision-4-december-3-2026).
This is a research prototype record. No value here is validated against surgical
force or displacement measurements.

Scripts, logs and JSON are on the owner's drive under
`qc/engine-continuation-20261203/hex8-revision4/`, with a `SHA256SUMS` file. Collaborators do not have that drive.

## Legacy identity

All runs used a snapshot of HEAD plus only the revision-4 files.

| Check | Result |
| --- | --- |
| `engine_segment_bench.py`, workload A: 120 actions from source | 120/120 ids equal |
| Workload B: 15 actions from position 1,184 | 15/15 |
| Workload D: 15 actions from position 1,513 | 15/15 |
| Registered revision-3 suffix: law-3 standoff, actions 276–293 | 12/12 recorded ids equal (276–285, 292, 293) |
| Law-2 CUSA cut at position 276 | `sha256:0ad7cfc4…546e` equal |

## Real case: registered CTRL_1277, revision 3 against revision 4

Both arms fork the same December 3 checkpoints:

* **Frazier grip.** Grip at position 283, then two recorded 0.25 mm draws, a
  reverse to the first draw pose, vacuum release and 1 s of rest.
* **Passive CUSA indentation.** Normal-contact proof: indent, hold for 0.3 s,
  release, recover for 0.6 s.

The revision-4 arms replace the patch with a fresh revision-4 state at the same
centre. The revision-3 checkpoint already carries a posture displacement of
36 µm median and 510 µm maximum in its patch (gravity counted a second time in
the patch). Revision 4 starts at zero local displacement because posture is
only in the brain-shift map. Displacements are source-cell magnitudes. "Median
at r mm" is over cells within ±0.5 mm of that radius from the tool tip.

**Frazier grip (6 mm patch).**

| Phase | Measure | Revision 3 | Revision 4 |
| --- | --- | --- | --- |
| Draw 1 | Reaction, mN | 1.54 | 0.31 |
| Draw 2 | Reaction, mN | 3.00 | 0.60 |
| Draw 2 | Held-patch displacement, µm | 377 | 163 |
| Draw 2 | Median displacement at 2 / 4 / 8 mm, µm | 114.5 / 44.7 / 4.4 (grip: 36.0 / 25.8 / 2.0) | 77.5 / 37.7 / 12.0 |
| Reverse | Reaction, mN | 1.19 | 0.28 |
| Release | Median at 2 mm, µm | 30.1 | 9.7 |
| After 1 s rest | Median / max at 2 mm, µm | 34.9 / 510 (posture) | 1.7 / 5.4 |
| Draw 2 | Peak strain (tensile / held near-field) | not computed | 0.032 / 0.244 (tear threshold 0.34) |
| Whole run | Injury events | 12 → 12 | 12 → 14 (see below) |
| All phases | Status | all accepted | all accepted |
| All phases | Hex ms per tick | 3.5–7.7 | 4.4–9.9 |
| All phases | World-tick wall ms (40 Hz real-time ratio) | 28–41 (0.61–0.89) | 29–39 (0.64–0.86) |

The revision-4 Frazier hold stiffness is 1.79 mN/mm: the flat punch
2aE/(1 − ν²) scaled by the retained fraction. Local admission stopped no node
in any phase.

**Passive CUSA indentation, 0.149 mm demand.**

| Half-width | Revision 3 force (indent / hold), mN | Revision 4 force, mN | Revision 3 max at 2 / 4 / 8 mm, µm | Revision 4 max at 2 / 4 / 8 mm, µm |
| --- | --- | --- | --- | --- |
| 6 mm | 1.378 / 1.085 | 0.1368 / 0.1308 | 125.7 / 62.6 / 15.5 | 17.8 / 10.1 / 5.9 |
| 9 mm | 0.987 / 0.766 | 0.1373 / 0.1308 | 133.0 / 81.8 / 63.3 | 17.7 / 10.2 / 6.5 |
| 12 mm | 0.842 / 0.646 | 0.1374 / 0.1307 | 135.8 / 93.0 / 76.2 | 17.7 / 10.2 / 6.5 |
| Spread over 6–12 mm | 50 % | 0.4 % | | 0.6 % at 2 mm, 1 % at 4 mm |

For the revision-4 force, Boussinesq's point load on a half-space
(E = 866 Pa, ν = 0.495) predicts 19.0, 9.5 and 4.8 µm at 2, 4 and 8 mm. The
real surface is not a half-space.

* **Contact.** The tip contact is resolved as a Hertz contact of radius
  0.26 mm. Of the 0.149 mm demand, 0.142 mm is Hertz depth and the rest is
  far-field patch compliance. Mean contact strain is 0.11.
* **Residual after recovery.** The 2 mm median is 46–74 µm under revision 3
  and 0.8–0.9 µm under revision 4.
* **Tick cost.** The first revision-4 contact tick costs 182 ms once, for the
  surface Green's-function calibration. After that, hold ticks cost 16.7 ms
  at 6 mm; revision 3 hold ticks cost 14.5 ms.

**Patch size and real time.** On the grip draw 2, revision-4 reactions at 6,
9 and 12 mm are 0.604, 0.617 and 0.618 mN (2.2 % spread). Medians at 2 mm are
77.5, 70.9 and 70.5 µm (10 %). At 8 mm they are 12.0, 14.4 and 15.1 µm, because
the 6 mm box truncates that shell. Hex ticks cost 33–52 ms at 9 mm and
48–95 ms at 12 mm. So only the 6 mm patch is inside the 25 ms budget of a
40 Hz tick. Neither revision makes the whole engine tick real time: about
30 ms of each tick is outside the mechanics.

Hex tick cost per world tick in a separate timing run: median / p95 ms, all
ticks of each arm, the one-time contact calibration included in the indent max.

| Arm | Revision 3, 6 mm | Revision 4, 6 mm | Revision 4, 9 mm | Revision 4, 12 mm |
| --- | --- | --- | --- | --- |
| Grip, 92 ticks | 4.7 / 7.4 | 6.6 / 10.3 | 29.3 / 55.0 | 48.5 / 91.4 |
| Indent, 44 ticks | 5.3 / 15.9 | 14.1 / 15.8 (max 520) | 50.3 / 74.8 | 78.9 / 113.8 |

**Material sensitivity (grip draw 2, 6 mm).**

| Variant | Reaction, mN | Hold stiffness, mN/mm | Displacement change |
| --- | --- | --- | --- |
| E − 1 SD (587 Pa) | 0.410 | 1.21 | < 1e-9 |
| E (866 Pa) | 0.604 | 1.79 | |
| E + 1 SD (1,145 Pa) | 0.799 | 2.36 | < 1e-9 |
| ν = 0.499 | 0.608 (+0.5 %) | 1.80 | < 0.3 % |

The grip is displacement-driven, so displacement does not depend on the
modulus and the reaction scales with it. The healthy-cortex SD of ±32 % passes
straight into every force. The tumour SD (±71 %) would do the same for glioma.

No retraction was run, because none of the December 3 checkpoints carries a
retractor scene.

**Injuries.** In injury mode, no strain consequence fired on the real case.
Peak continuum strain was 0.03 and the held near-field strain 0.25, against
0.21 for contusion and 0.34 for tearing. By linear scaling, the Frazier patch
would tear at a draw of about 0.7 mm. The two extra revision-4 grip events are
existing raster `RETAINED_TISSUE_COLLISION` contusions of one cortical cell
each, at draw 1 and at the reverse. Under revision 4 the held tissue follows
the tool less (163 µm against 377 µm), so the Frazier shaft enters a retained
cell that revision 3 had moved out of its way. Both revisions record the same
three-cell dissector contusion at release of the indentation.
