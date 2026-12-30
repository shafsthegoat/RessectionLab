# Accounting for native axis transitions

[AxisTrainingAccounting](../src/resectionlab/native_axis_accounting.py)
records individual transitions on the [axis adapter](native-axis-adapter-design.md).
It preserves a cut even when preparing the next observation fails. The
[original review](native-axis-learner-review.md) describes why counts based on
returned steps alone miss committed work. Legacy training is
[closed](artifact-reproducibility.md#retired-training-entry-points).

## API and required receipts

Construct `AxisTrainingAccounting` with a factory, optimization and selection
manifests, receipt path and expected model hash. Declare the
[actor input profile](native-axis-input-profiles.md) before creating a simulator.
The default is RAW. To join each transition to its decision, call
`enable_decision_recording()` first, then `recorded_factory()`. Supply the
[decision observer](learner-decision-observer.md) and matching context to
`rollout_policy`. See [the deterministic example](../tests/test_decision_observer_adversarial.py).

For earlier runs, compare the generic learner directory with the separate
accounting receipt. Only the latter includes native transitions committed before
a failed return. The receipt always sets `candidate_eligible: false`. Independent
geometry and clinical interpretation are outside its scope.

Constructor observations have no experimental role. Only explicit resets using
validated, disjoint optimization/selection seeds bind episodes. Source, sampler
and frozen decision-model identities must agree. Resetting records a new episode;
previous histories remain in the journal. A failed reset does not overwrite the
status of a previously completed episode. Factory reuse and valid transitions
performed outside the wrapper are rejected.

## Transition meaning and interruption

Each role separately reports executed transitions, steps returned to the learner,
native commits, committed-but-unreturned transitions and executed reward. An
explicit successful STOP counts as one transition and zero native commits. Native
cuts count only after authentication against sealed adapter history, native
history ancestry, cavity integrity, exact requested action, reward delta and
removed-cell accounting. Authentication runs no additional geometry previews.
An exception's `committed` flag alone is never sufficient evidence.
If a real authenticated cut is followed by false reported reward or history,
the receipt keeps the actual cut and reward, records the protocol mismatch, and
fails the run. Incorrect reported metadata cannot erase already executed work.

The wrapper re-raises the original `CommittedTransitionInterrupted` object after
recording its authenticated cut. It synthesizes no next observation, performs no
rollback, and cannot continue that session. Precommit cancellation counts no
transition. An unauthenticated state change sets `counts_complete: false` globally
and for the affected role; numerical totals then mean verified lower bounds. Raw
before/after state and the verification failure remain inspectable.

Every complete JSON export uses a temporary file, flushed file contents and atomic
replacement. If exporting fails after a real cut, the cut remains committed. The
session closes with `AccountingReceiptError`; its `receipt` and
`axis_accounting_receipt` attributes, plus `accounting.snapshot()`, retain the
in-memory evidence. If an original transition exception already exists, that same
exception is re-raised with `axis_accounting_receipt` and an export-failure note.
The last durable file can predate this failure and must not be treated as proof of
completion. A generic learner result produced before a failed final accounting
export also cannot stand alone as a complete combined run.

## Cost and validation scope

Accounting adds history copies, counts, JSON serialization/file flushing and one
full provider integrity scan after each attempted step. Provider counters include
that scan; it does not generate an inventory or independently recertify geometry.
Live-instance reuse checks use weak references, allowing completed simulators and
their volume copies to be released. Receipt histories still grow with executed
work and must be included in later bounded resource measurements.
Historical version 1 receipts included tiny RAW optimizer runs. Version 2
added separate RAW and FEATURE_UNITS profiles. The current [accounting
checks](../tests/test_native_axis_accounting.py) cover successful cuts, STOP,
cancellation before and after commit, export failures and refusal of legacy
training. The [input tests](../tests/test_native_axis_input_profiles_review.py)
exercise transformed arrays and profile mismatches without patient data.
