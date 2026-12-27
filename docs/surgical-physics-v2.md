# Surgical research physics V2

V2 is an explicit, uncalibrated research surrogate for controlled simulator and RL experiments. It does not infer tissue properties, vessel caliber, perfusion, bone density, or patient prognosis from segmentation labels. Its parameters are declared assumptions, not measurements. Existing V1 scenes remain V1.

## Sections

Open the one file you need; each is a dated or topical part of this record.

| File | Covers |
| --- | --- |
| [01-opt-in-and-patient-identity](surgical-physics-v2/01-opt-in-and-patient-identity.md) | Opt-in and patient identity; Work-limited drilling; Coupled local deformation; Tissue mechanics revision 3; Tissue mechanics revision 4; Persistent tissue state and sub-cell force separation (Hex8 revision 4 options) |
| [02-tube-wall-indentation-tubecontactrevision-1-hex8](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md) | Tube-wall indentation (tubeContactRevision: 1, Hex8 revision 4); Revision 2: switched-off blunt instruments stop at contact (tubeContactRevision: 2, December 13); Tick cost with the tube in contact (December 11); staticLatticeRevision: 1: declaring over a displaced but static legacy lattice (December 11); Cut-boundary transport revision 1 |
| [03-one-material-boundary-and-one-transport-removal](surgical-physics-v2/03-one-material-boundary-and-one-transport-removal.md) | One material boundary and one transport (removal field revision 2); Passive dissector indentation on registered pia; Frazier open tube that stops at tissue and grips it (frazierContactRevision: 2, December 12); Embedded vessels and tensioned membranes |
| [04-vessel-damage-and-finite-fluid-supply](surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md) | Vessel damage and finite fluid supply; Shared grid, transitions, and RL use; Stepping revision 2: world clock and free flight; Resident world state and native field tick; Unchanged-world scopes, journaled rollback and forks; Stepping revision 3: the moving hand's contact on the motion clock, everything else on world ticks |
| [05-fluid-law-revision-2-hydrostatic-fill-and-spill](surgical-physics-v2/05-fluid-law-revision-2-hydrostatic-fill-and-spill.md) | Fluid law revision 2: hydrostatic fill-and-spill per body; Fluid law revision 3: local transport and an exterior outlet; Fluid law revision 4: the open space of the material field as container |
| [06-fluid-law-revision-5-revision-4-inside-the-bound](surgical-physics-v2/06-fluid-law-revision-5-revision-4-inside-the-bound.md) | Fluid law revision 5: revision 4 inside the boundaries of the known field; Vessel wall-loss breach (vesselWallLossRevision: 1, in surgical_vessel_lumen); Real-head approach to path-494 (CTRL_1277); Real-head end-to-end run (December 11; fluid law 5, wall-loss revision 1); Finite unknown space (fluidBoundaryRevision: 2) and wall-loss revision 2 (December 12); Patient run on this Mac (18 October 2026) |
| [07-generated-glioma-material-assignments](surgical-physics-v2/07-generated-glioma-material-assignments.md) | Generated glioma material assignments; Distributed source-bound vessel motion |
