# Two corridors under sampled hidden truth, CTRL_1277 (November 30, 2026)

Protocol: `manifests/experiments/approach-comparison-uncertainty-v1.json`, frozen
in commit `924e5101` before any comparison outcome was computed. Script:
`scripts/compare_approaches_under_uncertainty.py`; tests:
`tests/test_compare_approaches_under_uncertainty.py`. Raw per-run records
(action lists, truth samples, final state ids) and `summary.json` /
`summary.md` are in the git-ignored
`testcases/outputs/approach-comparison-20261130/study/` (79 MB in total with the
source checkpoint). Research comparison of simulated consequences; no clinical
claim, no deficit probability, no recommendation.

## Limits

- **One host.** EDEN2020 CTRL_1277: healthy volunteer head, generated right
  frontal tumour 02 (13,696 mm³), estimated skull, cortex, vessels and tracts,
  assumed dura. **Held-out host: NOT RUN.** The only scripted opening
  (`rehearse_host_glioma.py run … --through dura`) was refused on CTRL_0866-02
  (`Footplate course leaves its window`, bone stage) and CTRL_0933-02 (`Seat the
  guarded foot in the burr hole: unexpected partial: SHAFT_COLLISION`) before
  the protocol was frozen. No substitute was chosen.
- **Post-exposure, one craniotomy.** Both arms start from the recorded
  operation at action 374 (state `sha256:250aa94e…`, then one shared surface
  survey, state `sha256:161af314…`): scalp, bone and dura open, the recorded
  corticotomy made, 8 mm³ of tumour removed. Both corridors go through the same
  22 mm bone and 18 mm dural opening, so the entries are 12.2 mm apart (a 25 mm
  alternative does not fit inside this dural opening). A second opening was
  not simulated; its cost is UNKNOWN. Arm A inherits the recorded corticotomy;
  arm B makes its own.
- **Short horizon.** 200 engine actions per arm (about 1.5–3 simulated
  minutes). The 600 s and 3,000 mm³ caps were never reached. Each arm removed
  0–3.5 % of the tumour (at most 486 mm³). This compares how each corridor *starts* the
  debulking, not a complete resection.
- **Assumed error.** `surgical_operator_env.TruthDistribution` reused
  unchanged: lesion and tract estimates shifted by −1, 0 or +1 mm along the
  depth axis (p = .25/.5/.25 each), rigid registration error N(0, 1.5 mm) per
  axis clipped at 3 mm. Labelled assumed-research, not a measured error
  model. The engine runs on the case as built; the controller plans from the
  shifted estimates and steers by navigation offset by the sampled error.
  Vessel estimates are used as segmented (their error is not modelled).
- **Legacy physics** (no `removalFieldV1`) in every run. The engine sources were
  being changed by other agents during the day; each record carries a digest
  of `src/resectionlab/*.py`. Arms A, B and their controls ran in one
  continuous 69-minute window.

## Approaches (selection rule frozen, computed on the nominal estimate)

| | A: entry-column corridor | B: tract-distal offset corridor |
| --- | --- | --- |
| Cortical entry (RAS mm) | 41.1, 37.5, 31.3 (recorded corticotomy column) | 34.4, 36.2, 41.4 (12.2 mm from A, 4 mm inside the dural rim) |
| Axis | outward normal, straight down | 15° from vertical toward the lesion centroid (39° uncapped) |
| Why | the shortest convexity corridor the scene was built on | of 27 admissible entries ≥ 12 mm from A, the corridor farthest from the outside-lesion tract estimate (≥ 4.9 mm), no vessel estimate within 4.5 mm |
| Nominal plan | 104 fan lines, lesion roof 6.5 mm along the axis | 100 fan lines, lesion roof 6.5 mm along the axis |

Same controller, budgets, stop rules and margins for both: pivot fan ring by
ring (0–42°), lines kept 2 mm inside the estimated extent (estimated lesion
beyond 3 mm of the outside-lesion tract estimate), tips 2.4 mm from vessel
estimates, sparing amplitude within 4.5 mm, stop on a vessel wall event, a
line ends where the shaft meets the exposure, instrument always withdrawn
(32 of 32 withdrawn). Planned extent (as the recorded operator defines it):
9,329 mm³.

## Outcomes (8 paired truth samples, seeds 1–8; median [IQR] worst)

"Worst" is the minimum for resection and the maximum for harm. The negative
control runs each arm again on disjoint seeds 9–16. "Chance spread" is, over
both arms, the larger of the shift in medians between the two seed sets and
the interquartile bound of their seed-by-seed differences; ★ marks a paired
B − A median beyond it.

| Outcome | A | B | B − A paired | Chance spread |
| --- | ---: | ---: | ---: | ---: |
| Tumour removed, mm³ | 191.5 [146–288] 122 | 75.0 [33–146] 0 | −76.5 [−253 to −8] | ±255.8 |
| Planned-extent residual, mm³ | 9,142 [9,041–9,197] 9,244 | 9,248 [9,194–9,292] 9,321 | +91.5 [−3 to +245] | ±282.8 |
| Non-target removed, mm³ | 72.0 [67–114] 132 | 184.5 [161–210] 251 | +89.0 [+73 to +137] | ±106.8 |
| of which cortex, mm³ | 69.0 [60–107] 118 | 162.5 [150–188] 220 | +80.5 [+68 to +116] | ±67.2 ★ |
| of which white matter, mm³ | 2.5 [1–7] 15 | 15.0 [10–24] 37 | +7.5 [+6 to +18] | ±51.0 |
| Language-family tract membership inside lesion, mm³ | 21.5 [12–36] 81 | 0.0 [0–8] 37 | −14.5 [−36 to −6] | ±57.5 |
| Language-family tract membership outside lesion, mm³ | 0.0 [0–1] 5 | 0.0 [0–0] 4 | 0.0 | ±6.2 |
| Motor and unclassified tract membership, mm³ | 0 | 0 | 0 | 0 |
| Vessel wall events (runs with any) | 2 of 8 | 0 of 8 | — | 2 of 8 in A's control |
| Modelled blood loss, mm³ | 77.6 [38–195] 623 | 27.7 [18–44] 58 | −39.9 [−184 to −2] | ±259.5 |
| Lacerated cells | 1.5 [1–4] 10 | 3.0 [1–6] 81 | +0.5 | ±6.5 |
| Lines stopped by the exposure | 0 [0–0] 0 | 4.5 [1–10] 43 | +4.5 | ±7.5 |
| Brain before lesion on executed axis, mm | 3.8 [2.2–4.0] 5.0 | 4.5 [4.1–6.5] 8.5 | +3.0 | ±4.1 |
| Deepest tip below entry, mm | 13.4 [9.6–17.4] 26.6 | 9.1 [9.0–9.6] 10.1 | −3.6 | ±14.8 |
| Simulated time, s | 105.8 [98–146] 175 | 99.8 [95–108] 112 | +0.3 | ±35.0 |
| Stop reasons | 6 action budget, 2 vascular risk | 8 action budget | | |

Pooled over all 16 seeds per approach (same approach, both seed sets): A
stopped for a vessel wall event in 4 of 16 runs, left an open vessel wound in
3 and modelled more than 100 mm³ of blood loss in 9 (worst 703 mm³); B had no
vessel event, no open wound and at most 58 mm³. B's shaft met the cranial
layer in 11 of 16 runs, and in 2 runs B removed no tumour at all. Median tumour
removed over 16 runs: A 275 mm³, B 36.5 mm³. Whole-tumour residual stayed above
13,200 mm³ in every run.

## Negative control

The same approach on two disjoint truth-sample sets moved its median tumour
removal by +156 mm³ (A) and −53 mm³ (B), its blood loss median by +110 mm³ (A),
and its language-tract-inside-lesion median by +51.5 mm³ (A). Eight samples of
this distribution are not enough to separate resection, blood loss or tract
membership between these two corridors. Only the cortex removed by B's new
corticotomy exceeds the conservative spread. Under the looser reading (shift
in medians only), non-target removal, lines stopped by the exposure, lines
worked and brain crossed before the lesion also exceed it. The 4-of-16 versus
0-of-16 vessel-event count is suggestive, not established (two-sided Fisher
exact p ≈ 0.10).

## Tradeoffs in plain language

- **A (recorded column)** starts in an existing corticotomy, so it reaches
  tumour immediately and goes deeper (median 13 mm, up to 27 mm). It removed
  more tumour in this window, but the difference is inside chance. It also
  passes through the intratumoural arcuate estimate (about 22 mm³ of
  language-family membership inside the lesion, none outside) and, in a
  quarter of the runs, met a vessel and stopped, once with an open wound and
  623 mm³ of modelled loss.
- **B (offset 12 mm, 15° tilt)** stays away from the tract and vessel
  estimates in its first minutes, with almost no intratumoural tract removal
  and no vessel event. The price is a second corticotomy (about 80 mm³ more
  cortex: the one robust difference) and an access problem: 4 mm inside the
  dural rim, registration errors of 1–3 mm toward the rim put the shaft on the
  cranial layer, ending most lines in 11 of 16 runs, so it removed little
  tumour in this window.
- Neither corridor came near the planned extent within the budget; what each
  does over a whole resection was not simulated.

## Unknown

Functional outcome of any tract-membership removal; vascular territory and
perfusion consequences of a vessel event; the true vessel positions (estimate
error not modelled); exposure cost of any opening other than the recorded one;
tissue mechanics calibration (assumed sag 5 mm, observed 5.0 mm); behaviour
beyond 200 actions; a second host.

## Cost

Engine wall time: 69 minutes for the 32 comparison runs (median 2.2 min per
run), plus 6 minutes of pilots (seed 0, excluded) and 2.5 minutes for the two
refused held-out openings. Peak RSS under 1 GB per process.
