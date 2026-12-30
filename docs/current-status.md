# Current status and working entry points

The goal is one complete simulated resection in **Sandbox** with real-time input
and display. Both the complete procedure and sustained 40 Hz remain open.
The [integration checks](current-status/01-sandbox.md#integration-checks) cover
replay and the desktop. The [measured gates](current-status/01-sandbox.md#real-time-milestone-goal-of-december-26-2026-state-on-december-27)
describe the earlier attempts on specific builds and starting conditions.
An intact start includes the planned opening. A prepared exposure assumes the
opening has already been made.

- To operate, follow the [Sandbox controls](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate).
  The resident C++ world advances while both hands are idle. Rehearse and saved practice
  use the Python engine.
- To check a run, compare the [native session budget](agent-index.md#build-and-test)
  with the [post-take material ledger](desktop-workflow.md#score-material-after-a-native-take).
  A nominal 40 Hz clock alone cannot establish real-time performance.
- To change the implementation, use the [feature and test map](developer-guide.md#find-a-feature-and-its-tests).
  For missing cases, models or recordings, check the [storage ledger](local-storage-ledger.md).
  A clone does not include the owner's prepared patient data.

For scan preparation and geometric replay, see the [patient workflow](desktop-workflow.md#from-patient-scans-to-operative-steps)
and [recorded demonstrations](current-status/04-interactive-operative-practice.md).
The [EDEN2020 development cohort](eden2020-healthy-synthetic.md) contains 15 healthy baselines
and 120 simulated tumour scenarios. Keep those separate from acquired patient studies.

## Sections

Each section describes the revision and inputs it exercised.

| File | Covers |
| --- | --- |
| [01-sandbox](current-status/01-sandbox.md) | Sandbox controls, measured gates and limitations |
| [02-real-time-engine-work](current-status/02-real-time-engine-work.md) | Real-time engine work (November 30, 2026); Operative realism gap ledger |
| [03-solid-tissue-and-vessel-wall-inspection](current-status/03-solid-tissue-and-vessel-wall-inspection.md) | Solid tissue and vessel wall inspection |
| [04-interactive-operative-practice](current-status/04-interactive-operative-practice.md) | Interactive operative practice; Continuous operative rehearsal; Fixed-target procedure comparison; Acquired scan-to-procedure demonstration |
