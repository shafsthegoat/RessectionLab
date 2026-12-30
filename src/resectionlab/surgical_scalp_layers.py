"""Opt-in scalp layers of the operative working grid: loose areolar tissue under the galea, pericranium on the bone.

Undeclared, the builder empties the deepest scalp cell under the planned flap in advance
(``subgaleal_plane``), so nothing joins scalp to bone there, and the empty cells trace the plan.
With the layers declared nothing is emptied. The scalp keeps the thickness the head model read on the
scan, and its two innermost cells take their own labels over the whole vault:

* pericranium: the cells on the bone;
* loose areolar tissue: the next cells out, the plane in which a scalp flap separates.

Neither is resolved by the scan and both are assumed. One cell (1 mm) each is the grid's smallest
thickness, not a measured one: human periosteum was measured at 0.258 +/- 0.027 mm (femur, histology,
four donors aged about 91; Front Bioeng Biotechnol 2022, PMC9627508), and no measured thickness of
human pericranium or of the areolar layer was found. A strength therefore belongs to the area of a
layer, not to its cells. Where the soft tissue is deeper than ``PLAIN_SCALP_MM`` it holds muscle
(the temporal region) and the plane cannot be placed: only the pericranium is labelled there. An
areolar cell always has ordinary scalp over it; where the scalp is too thin for that there is none.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

PROPERTY = 'scalpLayersV1'
SCHEMA = 'resectionlab.scalp-layers.v1'
# The names hold "galea" and "scalp": drawing and wall code sorts soft regions into scalp and brain by those words.
AREOLAR = 'Loose areolar tissue under the galea (assumed)'
PERICRANIUM = 'Pericranium under the scalp (assumed)'
ROWS = ((AREOLAR, 'soft_tissue', 'galea', '#d9c9bd', 'areolar', 'assumed'),
        (PERICRANIUM, 'soft_tissue', 'galea', '#cdb8a4', 'pericranium', 'assumed'))
# Soft tissue deeper than this below the skin is not scalp alone (adult scalp is about 5 to 8 mm thick).
PLAIN_SCALP_MM = 10.
# The vault: above the plane this far below the centroid of the cerebrum, which leaves out orbit, face and neck.
VAULT_BELOW_CENTROID_MM = 10.
_NEIGHBOURS = ndimage.generate_binary_structure(3, 2)


def correct(role, shape, affine):
    """Move the two inner scalp cells of the vault to their own roles; edits ``role`` and returns the declaration."""
    affine = np.asarray(affine, float)
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    scalp = role['skin'] | role['subcutaneous']
    bone = role['cortical_bone'] | role['cancellous_bone']
    cerebrum = np.argwhere(role['cortex'] | role['white'])
    floor = float(cerebrum.mean(axis=0) @ affine[2, :3] + affine[2, 3]) - VAULT_BELOW_CENTROID_MM
    i, j, k = np.ogrid[tuple(slice(n) for n in shape)]
    vault = affine[2, 0] * i + affine[2, 1] * j + affine[2, 2] * k + affine[2, 3] >= floor
    # Air outside the head: the free space reached from the outermost layer of the grid.
    free = ~np.any([mask for name, mask in role.items() if name not in ('csf', 'air')], axis=0) & ~role['csf']
    parts, _ = ndimage.label(free)
    outside = np.isin(parts, np.unique(parts[:, :, -1][free[:, :, -1]]))
    deep = ndimage.distance_transform_edt(~outside, sampling=spacing)
    on_bone = ndimage.binary_dilation(bone, _NEIGHBOURS)
    pericranium = role['subcutaneous'] & vault & on_bone
    next_out = role['subcutaneous'] & vault & ~pericranium & ndimage.binary_dilation(pericranium, _NEIGHBOURS)
    plain = next_out & (deep <= PLAIN_SCALP_MM)
    # Ordinary scalp stays over the plane: a cell of a scalp too thin for that remains galea.
    bare = plain & ndimage.binary_dilation(outside, _NEIGHBOURS)
    areolar = plain & ~bare
    role['pericranium'], role['areolar'] = pericranium, areolar
    role['subcutaneous'] = role['subcutaneous'] & ~pericranium & ~areolar
    return {'schema': SCHEMA, 'provenance': 'assumed layer', 'layers': [AREOLAR, PERICRANIUM],
            'thicknessCells': 1, 'thicknessMm': float(spacing.max()),
            'thicknessRule': 'the smallest the grid holds, not measured; take strength per area',
            'subgalealPlane': 'none: nothing is elevated before the operation',
            'scalpCells': int(scalp.sum()), 'pericraniumCells': int(pericranium.sum()), 'areolarCells': int(areolar.sum()),
            'cellsTooDeepForAPlane': int((next_out & ~plain).sum()),
            'cellsTooThinForAPlane': int(bare.sum()), 'columnsTooThinForAPlane': np.argwhere(bare.any(axis=2)).tolist(),
            'plainScalpMm': PLAIN_SCALP_MM,
            'skinCellsOnBone': int((role['skin'] & vault & on_bone).sum()), 'vaultFloorRasZMm': floor,
            'unknown': ['pericranial thickness', 'areolar thickness', 'pericranial adherence to the bone',
                        'the areolar plane over muscle']}
