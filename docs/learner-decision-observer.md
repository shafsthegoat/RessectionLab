# Recording decisions during deterministic replay

`rollout_policy(..., decision_observer=callback)` delivers a detached
`DecisionRecord` after action choice and before `simulator.step`. A callback
failure stops execution before that action. By default the observer is absent.
Recording reuses the same forward pass and observation. The former
`train_patient_policy` entry point [rejects calls](artifact-reproducibility.md#retired-training-entry-points).

`MaskedPatientPolicy.forward` has an optional `capture_inputs` keyword for this
implementation. It copies the arrays and tensors already used in that same call,
including FEATURE_UNITS transformed actor features. The normal return remains
`(logits, value)`. The public decision callback receives detached evidence only;
it receives neither a policy nor simulator reference. Source feature copies keep
their original dtype/shape. `action_features` and flattened `state_features` are
the actual float32 inputs; `actor_action_features` is the actual transformed tensor.
The mask is the actual boolean policy mask. Arrays have immutable backing bytes;
serialization additionally checks dtype, shape, strides and content to reject
mutable NumPy metadata changes. Changing a callback's copy cannot change training.

`DecisionRecord.to_dict()` exports schema `learner-decision-observer-v1`:

- `role`, completed-update count `update`, learner `episode`, selection `panel`,
  `seed`, and zero-based `step`.
- `inputs`: source features, actual policy features, transformed actor features,
  mask and ordered action IDs. Array descriptors retain dtype, shape and values.
- Already computed masked `logits`, state `value`, chosen index and action ID.
  Masked negative infinity is the explicit string `"-inf"` for strict JSON.
- `decision_rule`, `forced_reason` and `forward_evaluated`.

Rollouts record `deterministic_argmax`. A forced STOP at the step limit
skips the forward pass, as does the immediate STOP baseline. Those rows
retain the source observation and leave policy inputs, logits and value null.
The optional `DecisionContext` supplies labels. A label alone cannot establish
a partition.

Historical training receipts can contain `sampled_categorical` and forced
optimization STOP rows with already computed logits. Their `update` counts
completed gradient updates. Selection `episode` is the index within a panel,
and `panel` counts previously completed selection panels. An incomplete panel
does not carry a score.

## Native accounting integration

Call `accounting.enable_decision_recording()` before creating the recorded
simulator. Pass `accounting.observe_decision` to `rollout_policy` with the
matching seed and role. The wrapper checks the captured arrays against the
observation served by reset or step, including any declared actor transform.
Events of kind `decision` hold `decision_id`, accounting `instance`/`episode`,
role/seed, status and the serialized record under `payload`. The payload's
`episode` is the learner counter; the outer episode identifies the accounting
lifecycle. This distinction retains the zero-transition initialization reset
without pretending it is a completed optimization episode.

Each step requires a matching persisted decision, and its transition/failure event
carries the same `decision_id`. A successfully returned step marks the decision
`step_returned`; an authenticated commit followed by failure marks it
`executed_unreturned`. Failed or unverified execution remains explicit. A pending
record cannot be silently reset or replaced. Failed exports close the session;
in-memory receipts retain already committed work, as described in
[native accounting](native-axis-accounting.md). Accounting never publishes an
eligible candidate, including after incomplete decisions or selection panels.

Historical checkpoint identity depends on the original update count and
saved tensors. A decision does not independently certify a policy or record
action probabilities. Label any probabilities derived from logits accordingly.

The [paired rollout test](../tests/test_axis_decision_recording.py) checks
that recording preserves weights, RNG state, actions, rewards and transition
counts. [Failure tests](../tests/test_decision_observer_adversarial.py) cover
interrupted cuts, export errors, buffer mutation, forced STOP and mismatched
observations.
