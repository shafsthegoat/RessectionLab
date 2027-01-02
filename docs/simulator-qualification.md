# Simulator qualification before physiological planning

The qualification runner preserves the current engine and recordings while
checking what an episode can support. Its frozen
[contract](../manifests/experiments/simulator-qualification-v1.json) specifies a
post-exposure, finite-CUSA development task, mechanism gaps, validation questions
and numerical tolerances. It grants no held-out payload access, training
admission, physiological calibration or clinical outcome claim.

`scripts/qualify_surgical_simulator.py` inventories native-study metadata without
decoding image arrays. Patient versions remain separate. Series/layer identity,
declared units/affines, registration status, source hashes, review status,
vascular modality and typed labels are inspectable. Missing layer units remain
unknown even when the reference image declares millimetres. Diffusion and
diagnostic tensor scalars do not establish functional pathways. This inventory
does not requalify absent historical catalogs or legacy-only bundles.

An optional baseline replay admits the entire frozen archive by SHA-256 before
loading any primary or auxiliary payload. It reconstructs public actions from
intact source anatomy and compares the full final state. An independent checker
counts original source labels, checks uniqueness/ownership/monotonic removal
after every action, and reports exposure, setup, finite work and cleanup costs.
The historical authored opening remains a cost and an explicit assumption.
It is not a measured or clinically planned exposure.

Run with existing local data and a new ignored output directory:

```sh
.venv/bin/python scripts/qualify_surgical_simulator.py \
  --native-root "$CASE_ROOT" --native-root "$LEGACY_NATIVE_ROOT" \
  --case "$FROZEN_BASELINE_ARCHIVE" --mechanics \
  --output "$NEW_OUTPUT_UNDER_TESTCASES"
```

The local `testcases/README.md` points to exact case paths, commands, report
versions and test logs. Outputs are compact JSON; the runner copies no patient
datasets or workspaces. `coverage.json`, `baseline.json`, `mechanics.json` and
`validation-suite.json` distinguish numerical passes, partial evidence, failed
grid invariance and unvalidated physical mechanisms. A baseline pass applies
only to canonical replay and source accounting. An episode with zero active
deformation substeps has not exercised deformation, even if all diagnostic
residuals are zero.

## Sections

Open the one file you need; each is a dated or topical part of this record.

| File | Covers |
| --- | --- |
| [01-observing-the-existing-lattice](simulator-qualification/01-observing-the-existing-lattice.md) | Observing the existing lattice; What the human measurements support |
| [02-sandbox-reference-cases-a-to-e-frozen](simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md) | Sandbox reference cases A to E (frozen December 14, 2026) |
| [03-qualification-status-q1](simulator-qualification/03-qualification-status-q1.md) | Qualification status (Q1, December 14); Thin stiff layers (D2, December 20); Brain-dura coupling and reduced soft problem (S16); Joint brain-dura interface (S18, December 21); Free deformable pieces (P3c); Released instruments and coupled impact (P3b); Q5 evidence amendment, December 15 |
| [04-s11-solver-qualification](simulator-qualification/04-s11-solver-qualification.md) | S11 solver qualification (December 18); S10 contact qualification (December 16); Q4 regional Ogden brain (December 15); Earlier diagnoses and options (Q1 and Q3) |
| [05-slivers-between-cuts](simulator-qualification/05-slivers-between-cuts.md) | Strand revision 1 (January 1, 2027): why the solver slows after many cuts, the remedy, a rejected one, and its accuracy |
| [06-whole-field-layer](simulator-qualification/06-whole-field-layer.md) | Field revision 1 (January 2, 2027): a coarse layer under the brain's cover, its accuracy, cost and open points |
| [07-cuts-without-a-width](simulator-qualification/07-cuts-without-a-width.md) | Edge split revision 2 (January 2, 2027): a blade parts tissue without removing any, its checks and limits |
