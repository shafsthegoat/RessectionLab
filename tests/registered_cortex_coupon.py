"""A generated operative scene with a registered cortical coupon and its pial box (test support only)."""
from copy import deepcopy

import numpy as np

from resectionlab import surgical_cusa_v4 as cusa, surgical_host_rehearsal as host
from resectionlab import surgical_injury as injury, surgical_pial_boundary as pial
from resectionlab.surgical_scene import SurgicalScene
from scripts.generated_glioma_walkthrough_case import build_glioma_case

LO, HI = np.array([-11, 57, 80]), np.array([-5, 63, 84])


def registered_cortex(top=84.4, *, injury_mode=True, removal_field=None, slope=0.):
    """Cortex cells LO..HI (1 mm, RAS = index + origin); the pial box top lies at ``top`` mm.

    ``slope`` tilts the top face: z = top + slope * (x + 8) (x = -8 is the coupon's middle column).
    """
    _, generated, _ = build_glioma_case()
    labels = generated.labels.copy()
    core = {'id': max(r['id'] for r in generated.regions) + 1, 'name': 'Cortical coupon', 'material': 'soft_tissue'}
    regions = [*generated.regions, core]
    origin = np.asarray(generated.affine[:3, 3], dtype=int)
    slices = tuple(slice(a, b + 1) for a, b in zip(LO - origin, HI - origin, strict=True))
    assert not labels[slices].any()
    labels[slices] = core['id']
    properties = {'operativeExposureV1': deepcopy(generated.properties['operativeExposureV1']),
                  'tissuePhysicsV2': deepcopy(generated.properties['tissuePhysicsV2']),
                  cusa.PROPERTY: cusa.default_profile()}
    if injury_mode:
        properties[injury.PROPERTY] = injury.default_profile()
    if removal_field is not None:
        properties['removalFieldV1'] = removal_field
    properties['operativeExposureV1']['instrumentGeometryRevision'] = 3
    source = dict(generated.source, caseHash='sha256:' + 'a' * 64, sourcePialBoundaryBaseCaseHash='sha256:' + 'a' * 64)
    host_hash = 'sha256:' + 'b' * 64
    properties[host.PROPERTY] = {
        'schema': host.SCHEMA, 'sourceClass': 'generated', 'role': None, 'scope': 'cortical coupon',
        'hostCaseId': 'generated-cortical-coupon', 'hostCaseHash': host_hash, 'hostRevision': 1,
        'workingGrid': {'shape': list(labels.shape), 'affine': generated.affine.tolist()}, 'entry': {},
        'layers': [{'name': r['name'], 'role': 'cortex' if r['id'] == core['id'] else 'fixture'} for r in regions],
        'assumedLayers': [core['name']], 'freeSpaceMemberships': {}, 'overlayMemberships': {}, 'unknown': ['calibration']}
    legacy = SurgicalScene(labels, generated.affine, regions, source, properties)
    xy = [(LO[0] - .5, LO[1] - .5), (HI[0] + .5, LO[1] - .5), (HI[0] + .5, HI[1] + .5), (LO[0] - .5, HI[1] + .5)]
    points = np.array([(*point, z if z != top else top + slope * (point[0] + 8.)) for z in (LO[2] - .5, top)
                       for point in xy], dtype='<f4')
    faces = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                      [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]], dtype='<u4')
    cells = np.array([(*point, z) for z in (LO[2], HI[2])
                      for point in [(LO[0], LO[1]), (HI[0], LO[1]), (HI[0], HI[1]), (LO[0], HI[1])]])
    owners = np.ravel_multi_index((cells - origin).T, labels.shape).astype('<i4')
    arrays = {'positions': points, 'triangles': faces, 'ownerCells': owners}
    header = {'operativeCaseHash': source['caseHash'], 'hostCaseHash': host_hash,
              'workingGrid': {'shape': list(labels.shape), 'affine': generated.affine.tolist()},
              'surfaces': [{'name': 'pial', 'workingGridRegistration': {}, 'vertices': len(points), 'triangles': len(faces),
                            'arrays': {name: name for name in arrays},
                            'provenance': {'origin': 'estimated', 'sha256': 'c' * 64}}]}
    properties[pial.PROPERTY] = pial.declaration({'header': header, 'arrays': arrays}, legacy)
    return SurgicalScene(labels, generated.affine, regions, source, properties), core['id']
