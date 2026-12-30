# Whole-tool functional sensitivity events

`functional_events.py` connects the existing frozen candidate evaluator to raw
`FunctionalEvidence` fields. It evaluates a supplied-map encounter, not loss of
patient function. Population priors remain unreviewed and uncalibrated.

For each route or independently certified native history, exact segment/box
distance intersects the complete active and shaft swept capsules with the
declared tissue cells. The union is deduplicated across the entire sequence;
external tool in air contributes no anatomical exposure. A touched cell's whole
volume is a conservative exposure surrogate, not an exact intersection volume,
and never counts as removed tissue. Continuous axial microsteps collapse to one
equivalent macro sweep. Reorientation and nonaxial motion fail explicitly.

Each world applies one shared inverse rigid transform to motor and language
maps. Linear sampling at the touched native cell centres defines a
piecewise-constant source-grid model. Every interpolation contributor with
nonzero weight must have coverage. The event occurs if any covered touched cell
is at or above the declared map threshold. A known hit remains true despite other
unknown cells; absence becomes unknown when any touched cell lacks coverage.
Zero supplied-map support does not mean absent patient function.

Reports preserve counts, total denominator, unknown worlds, Wilson intervals
conditional on the fixed generator, and mean/upper-tail CVaR of the map-weighted
contact surrogate. Incomplete coverage suppresses the total surrogate. Unknown
event outcomes suppress frequency; known positive hits can still establish
events despite partial coverage. Known-support lower bounds and unassessed
volume remain separate.
No sum of voxel values is presented as a probability. Independent geometry
failures remain rejected candidates without reassuring functional numbers.

Before freezing candidates, bind `functional_evidence_hash`,
`functional_event_config`, `tissue_support_hash`, and a `functional_footprint_hashes`
mapping in the decision model's geometry. Each footprint binds its full cell
content, source frame, sweep geometry, candidate and case hash. The existing
evaluator enforces unseen evaluation worlds and rejects changes after freeze.
Numeric transform uniqueness treats positive and negative zero as identical;
zero perturbations therefore cannot become robustness evidence through seeds.

Run `.venv/bin/python -m pytest -q tests/test_functional_events.py tests/test_native_functional_evaluation.py`
to check coverage and replay. The [native evaluation](../src/resectionlab/native_functional_evaluation.py)
tests use a fixed action on a simulated grid, with no learned weights. They
verify that a seal survives interruption and that a changed candidate, changed
evaluation seeds or forged outcomes are rejected. The
[checkpoint-based entry point](artifact-reproducibility.md#retired-training-entry-points) stays closed.
