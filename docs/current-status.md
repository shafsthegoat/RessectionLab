# Current status and working entry points

Repository upkeep follows the [maintenance policy](../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

The maintained application is Electron/React/TypeScript with the Python engine,
an optional compiled C++ backend and, since November 30, 2026, a second optional
extension for the revision-2 world tick. The next section describes the
real-time engine work from November 30 through December 3. The rest of this overview was written on
November 21, 2026: that tree combined the November 16 structure-aware harm and
canonical endpoint work (`b80d2e9e`, PR #20), repository cleanup and archive
restoration support, and the completed
[EDEN2020 segmented synthetic cohort](eden2020-healthy-synthetic.md).

The EDEN collection contains 15 segmented healthy baselines and 120 organic
tumor scenarios, all DEVELOPMENT. Native checks cover all 135 packages; actual
hidden packaged-app checks cover representative synthetic and healthy cases.
Prepared datasets, model assets and detailed receipts remain on Shafrir's
optional personal HDD and are unavailable to collaborators through a clone.
The [storage ledger](local-storage-ledger.md) records discovery and access limits.

Native patient studies accept scans together in Cases. Prepare anatomy
uses the available modalities and records an outcome for each stage.
The patient reconstruction combines aligned sources while preserving native
slices for review. A selected geometric approach can now be replayed from
bone flap through modeled aspiration wherever corresponding tissue exists.
The acquired BITE-09 MRI and its supplied tumor mask exercised all four stages
at 1440 × 900 and 1050 × 720. A fresh app process reopened the saved route.
The reviewed BITE-09 demonstration removes 39 source-checked peripheral components
across seven SIAM estimates. The supplied tumor, vascular estimates and all route-local
label values match the original study. A representative sheet within the estimated
dural band illustrates opening. The 0.3125 mm display grid samples MRI acquired at
1 × 0.547 × 0.547 mm and model inference at 0.75 mm.
See the [scan-to-rehearsal workflow](desktop-workflow.md#from-patient-scans-to-operative-steps).
Plan & compare binds an explicitly selected lesion to its source and revision.
Hidden desktop runs exercised supplied UCSF glioma labels and a meningioma
model candidate through geometric comparison, portable save and cold reopen.
The migrated CTA opens for source and label inspection. The migrated EDEN
study keeps eight synthetic targets separate from its healthy anatomy.
[Use the native workbench](patient-anatomy-workbench.md#prepare-a-patient-study) ·
[Reproduce the desktop checks](fresh-patient-reproduction.md#desktop-workflow-and-smoke-test) ·
[Resume the versioned migration](data-rebuild.md#native-study-migration).

## Sections

Open the one file you need; each is a dated or topical part of this record.

| File | Covers |
| --- | --- |
| [01-sandbox](current-status/01-sandbox.md) | Sandbox (December 13, 2026) |
| [02-real-time-engine-work](current-status/02-real-time-engine-work.md) | Real-time engine work (November 30, 2026); Operative realism gap ledger |
| [03-solid-tissue-and-vessel-wall-inspection](current-status/03-solid-tissue-and-vessel-wall-inspection.md) | Solid tissue and vessel wall inspection |
| [04-interactive-operative-practice](current-status/04-interactive-operative-practice.md) | Interactive operative practice; Continuous operative rehearsal; Fixed-target procedure comparison; Acquired scan-to-procedure demonstration |
