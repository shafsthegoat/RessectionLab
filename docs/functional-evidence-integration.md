# Explicit population-prior sensitivity mode

`FunctionalEvidence` is an immutable, source-bound planning input. It carries
motor/language arrays, their separate atlas sampling coverage, physical RAS+
affine, original source/transform records, review status and frozen coherent
uncertainty. Its first version supports population-prior sensitivity only.
Absent evidence continues to select the existing structural-only path.

`population_prior_sensitivity(case, uncertainty=...)` explicitly copies the
already imported functional concordance proposals. The three language component
fields use a declared maximum aggregation and intersection of sampling coverage.
All original functional and structural proposals remain separately inspectable,
view-only and unreviewed. No import, engineering test or save operation confers
expert approval. Atlas support does not establish patient function, even where
the released map is zero. Patient tracts and vessels remain unassessed.

The selected evidence changes the case and planning identities. Historical
registration proposals retain a separate identity of their unchanged parent
inputs; changing the source image, labels, frame or provenance still invalidates
them. Portable cases preserve arrays and metadata without pickle. Reopening
checks their complete manifests. Existing cases without this field retain their
prior semantic identities.

Native planning receives the nominal fields, coverage and world generator.
Unknown atlas samples receive an explicit unit-upper-bound surrogate for
optimization, while raw maps and missingness remain available to independent
evaluation. This conservative research cost is not imputed patient function.
Sampled motor/language maps share one episode-fixed coherent transform. Unknown
coverage moves with that transform and is retained in removal reporting.

Native inspection and independent replay checks accept explicit `world_generator`,
`hard_exclusion` and `hard_exclusion_provenance`. The desktop uses the selected
case evidence. Expanded-axis inspection carries its fields and coverage into
fresh simulators. A different scenario requires a new source-bound evidence
case. An omitted vascular mask leaves vascular clearance unknown.

The [whole-tool evaluator](functional-event-evaluation.md) checks recorded
histories against the supplied evidence and frozen worlds. Counts, denominators,
coverage unknowns and surrogate costs describe the full sequence. The original
three-world sensitivity panel cannot establish clinical accuracy.

## Historical checkpoint evaluation

The original protocol sealed the candidate, source evidence, footprint and
event definitions before revealing the declared final worlds. A shared ledger
prevented another candidate from reusing revealed worlds. Optimization and
selection worlds were excluded. Preserve that seal and ledger with the run.

The [retired checkpoint operations](artifact-reproducibility.md#retired-training-entry-points)
no longer display or export a candidate. The [event tests](../tests/test_native_functional_evaluation.py)
cover independent remeasurement and rejection of altered counts on generated
examples without loading a checkpoint.

The local preparation helper `scripts/prepare_functional_sensitivity.py` creates
a new bundle and receipt from existing proposals with explicit sensitivity
scales. It performs no new registration, acquisition, expert review or training.
Uncertainty values are declared research scenarios, not measured patient errors.

The [bridge tests](../tests/test_functional_native_bridge.py) cover the effect
of a hard exclusion on a complete tool, preservation of evidence across a
case round trip and refusal of a training request without writing a run.
The earlier gradient and checkpoint trials used an analytical fixture. Those
trials also exposed a tuple/list mismatch in saved uncertainty values, which
canonical JSON records corrected.
