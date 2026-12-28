# DO NOT DELETE — patient-to-surgery work is paused

**Keep this file, the branch `shaf/its-not-rocket-surgery`, and its archived evidence.**
Work paused on December 12, 2026 at the owner's request. We will finish it
at a later date. Leave the pull request in draft and keep the branch available
for continuation. **The research workflow is NOT QUALIFIED.**

## What changed on this branch

- **Cases, Scans and Anatomy** now exercise fresh scan intake separately
  from opening an existing reconstruction. Alignment warnings and missing
  vessel evidence remain visible. Supported exploration can proceed without
  angiography, with vessels marked UNKNOWN.
- **Plan** shows the proposed and prepared windows, projected reach,
  visible cortex and shaft clearance. Preparation checks the full instrument
  path. A blocked opening remains inspectable with both hands withdrawn.
- **Rehearse** connects the desktop controls to the persistent engine
  episode, frames the operative opening, keeps inserted tools visible and
  restores source surfaces on reopen. Recorded cases demonstrate cutting,
  withdrawal, idle, return and continuation after a save.
- **Engine and evidence** work includes native material storage and updates,
  replay checks, synchronized tissue display, per-hand input and GPU timing,
  and a two-approach comparison protocol. The experimental Hex8 background
  shift remains opt-in. The comparison sweep remains paused.

## Where to resume

1. Read the [gate table and evidence](docs/patient-to-surgery-gates.md)
   and [storage ledger](docs/local-storage-ledger.md). Restore the working
   packages from `workspace.tar.zst` on the owner's verified HDD. The source
   scans and recordings are private and stay outside Git.
2. Check the final rim, working tip and uncovered-cut changes in Electron.
   The last recordings **predate** those edits. Inspect contact, the cut
   after both withdrawals, idle, return, and matched saved and reopened
   fields. Repeat full-resolution motion review independently at both sizes.
3. Finish end-to-end intake and QC, then qualify PTNT_9458 and CTRL_1686
   on one configuration. Keep the original timing, boundary, replay and
   scientific requirements. Resume the two-approach comparison after
   interactive surgery is stable. Obtain independent PR review before merging.

The last review found weak contact, a jagged cavity and residual jumps in
the field. Real-time response, full-length sessions and boundary agreement
remain open. Simulator estimates do not establish clinical outcomes.
