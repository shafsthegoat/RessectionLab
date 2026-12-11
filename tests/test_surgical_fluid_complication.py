"""The end-to-end bleeding complication under the integrated declarations, on a generated pial coupon.

Generated engineering geometry only: the registered cortical coupon of
registered_cortex_coupon (pial box top 84.2 mm) with a generated wall vessel
(0.4 mm lumen along RAS x at y = 60, z = 81, vesselLumenV1 with an assumed
research pressure gradient) inside it. Declarations in the order of the integrated
practice configuration: removal field revision 2 with tip revision 3 and
``pia-clipped-v1``, Hex8 revision 4 (cut boundary, Frazier and passive contact),
CUSA passive contact, embedded vessels, the arachnoid record and fluid law 4.
The head is turned so that ``up`` is +z.

The opened field (scalp and dura reflected, bone parked) is a fixture state, as
in test_surgical_brain_shift: the opening is not part of this test. Save and
restore therefore go through the checkpoint path (the verified cache and live
practice start from a saved state), and replay is from that checkpoint.

Sequence: the CUSA carves a 3.6 x 3.2 mm pit to 0.2 mm above the vessel, full
amplitude above 82.3 mm and the sparing amplitude below; micro scissors carried
past the lumen with closing jaws transect it; blood fills the pit to the rim and
hides its floor; the Frazier takes it; bipolar seals both stumps; the Frazier
clears the pit.
"""
import json
import math
from copy import deepcopy

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from registered_cortex_coupon import HI, LO
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab import surgical_vascular_graph as graph
from resectionlab import surgical_vessel_bleeding as bleeding
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_resection_assessment import _visible_field
from resectionlab.surgical_scene import SurgicalScene
from scripts.prepare_host_vessel_lumens import RESEARCH_GRADIENT, assumed_hydraulics

VY, VZ = 60, 81
TOP, RIM = 84.2, 84.25
DOWN = [1., 0., 0., 0.]
SCISSORS = Rotation.from_matrix([[0, 1, 0], [1, 0, 0], [0, 0, -1]]).as_quat().tolist()   # blade plane across the vessel


def coupon_with_vessel():
    from resectionlab import surgical_cusa_v4 as cusa, surgical_host_rehearsal as host
    from resectionlab import surgical_injury as injury, surgical_pial_boundary as pial
    from resectionlab import surgical_suction_traction as traction
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    _, generated, _ = build_glioma_case()
    labels = generated.labels.copy()
    core = {'id': max(r['id'] for r in generated.regions) + 1, 'name': 'Cortical coupon', 'material': 'soft_tissue'}
    vessel = {'id': core['id'] + 1, 'name': 'Generated wall vessel', 'material': 'vessel'}
    regions = [*generated.regions, core, vessel]
    origin = np.asarray(generated.affine[:3, 3], dtype=int)
    slices = tuple(slice(a, b + 1) for a, b in zip(LO - origin, HI - origin, strict=True))
    assert not labels[slices].any()
    labels[slices] = core['id']
    xs = list(range(LO[0], HI[0] + 1))

    def index(x):
        return int(np.ravel_multi_index((x - origin[0], VY - origin[1], VZ - origin[2]), labels.shape))
    for x in xs:
        labels.flat[index(x)] = vessel['id']
    properties = {'operativeExposureV1': deepcopy(generated.properties['operativeExposureV1']),
                  'tissuePhysicsV2': deepcopy(generated.properties['tissuePhysicsV2']),
                  cusa.PROPERTY: cusa.default_profile(), injury.PROPERTY: injury.default_profile(),
                  traction.PROPERTY: {'schema': traction.SCHEMA},
                  bleeding.PROPERTY: bleeding.declare(labels, regions, generated.affine)}
    properties['operativeExposureV1']['instrumentGeometryRevision'] = 3
    source = dict(generated.source, caseHash='sha256:' + 'a' * 64, sourcePialBoundaryBaseCaseHash='sha256:' + 'a' * 64)
    host_hash = 'sha256:' + 'b' * 64
    properties[host.PROPERTY] = {
        'schema': host.SCHEMA, 'sourceClass': 'generated', 'role': None, 'scope': 'cortical coupon',
        'hostCaseId': 'generated-cortical-coupon', 'hostCaseHash': host_hash, 'hostRevision': 1,
        'workingGrid': {'shape': list(labels.shape), 'affine': generated.affine.tolist()}, 'entry': {},
        'layers': [{'name': r['name'], 'role': 'cortex' if r['id'] == core['id'] else 'fixture'} for r in regions],
        'assumedLayers': [core['name']], 'freeSpaceMemberships': {}, 'overlayMemberships': {}, 'unknown': ['calibration']}
    row = {'id': 'path-0', 'sourcePathIndex': 0, 'pointsRasMm': [[float(x), float(VY), float(VZ)] for x in (LO[0], -8, HI[0])],
           'lumenRadiiMm': [.4] * 3, 'wallThicknessMm': .15, 'kind': 'unknown', 'wallOwnerCells': [index(x) for x in xs],
           'sourceCells': [index(LO[0]), index(-8), index(HI[0])], 'flowEdgeId': None, 'hydraulicArcMm': None}
    plain = SurgicalScene(labels, generated.affine, regions, source, properties)
    properties[graph.PROPERTY] = assumed_hydraulics(plain, row, [index(-9), index(-8)], [.5, 5.5], RESEARCH_GRADIENT)
    properties[lumen.PROPERTY] = {'schema': lumen.SCHEMA, 'source': {'assetSha256': '1' * 64, 'centrelineSha256': '2' * 64,
                                  'calibreBasis': 'Generated round conduit', 'wallBasis': 'Generated wall'},
                                  'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0}, 'segments': [row]}
    legacy = SurgicalScene(labels, generated.affine, regions, source, properties)
    xy = [(LO[0] - .5, LO[1] - .5), (HI[0] + .5, LO[1] - .5), (HI[0] + .5, HI[1] + .5), (LO[0] - .5, HI[1] + .5)]
    points = np.array([(*point, z) for z in (LO[2] - .5, TOP) for point in xy], dtype='<f4')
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
    return SurgicalScene(labels, generated.affine, regions, source, properties)


def opened(engine):
    """Reflected scalp and dura with the bone flap parked: the state the opening reaches (fixture)."""
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = engine.scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')
    return engine


def pose(x, y, z, q=DOWN):
    return {'position': [float(x), float(y), float(z)], 'quaternion': q}


def declarations():
    removal = {**rf.default_declaration(rf.REVISION_2), 'cusaTipRevision': 3, 'materialBoundary': 'pia-clipped-v1',
               'suctionAcquisitionMaterial': 'material-boundary-v1'}
    return [{'slot': 'right', 'operation': 'configure', 'removalField': removal},
            {'slot': 'right', 'operation': 'position', 'position': {'preset': 'supine', 'headRotationRasDeg': [-90., 0., 0.]}},
            {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2, 'worldClockHz': 40,
             'tissueMechanics': hex4.default_declaration((-8., 60., 82.), half_width_mm=3., cells_per_element=2,
                                                         cutBoundaryRevision=1, frazierContactRevision=1,
                                                         passiveContactRevision=1)},
            {'slot': 'right', 'operation': 'configure', 'cusaPassiveContactRevision': 1},
            {'slot': 'right', 'operation': 'configure', 'embeddedVessels': {'revision': 1, 'paths': ['path-0'], 'marginMm': 6}},
            # The coupon's pia has eight vertices: a 7 mm radius takes its whole box.
            {'slot': 'right', 'operation': 'configure',
             'membranes': {'revision': 1, 'arachnoid': {'centerRasMm': [-8., 60., TOP], 'radiusMm': 7.}}},
            {'slot': 'right', 'operation': 'configure', 'fluidLawRevision': 4}]


def carve(floor=81.7, near=82.3):
    """CUSA columns at full amplitude to ``near``, then at the sparing amplitude (vessel wall spared) to ``floor``."""
    columns = [(x, y) for y in (59.2, 60.8) for x in (-8.8, -8., -7.2)]
    cut = {'amplitude': 1., 'aspiration': .5, 'irrigation': 2.}
    spare = {**cut, 'amplitude': .3}
    out = [{'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa'},
           {'slot': 'right', 'operation': 'place', 'pose': pose(*columns[0], 86.4)},
           {'slot': 'right', 'operation': 'activate', 'parameters': cut}]
    for x, y in columns:
        out.append({'slot': 'right', 'operation': 'move', 'pose': pose(x, y, 84.6)})
        for z in np.arange(84.2, floor - 1e-6, -.3):
            out.append({'slot': 'right', 'operation': 'apply', 'parameters': cut if z > near else spare,
                        'pose': pose(x, y, float(z))})
        out.append({'slot': 'right', 'operation': 'move', 'pose': pose(x, y, 84.6)})
    return out + [{'slot': 'right', 'operation': 'deactivate'},
                  {'slot': 'right', 'operation': 'move', 'pose': pose(*columns[-1], 86.4)},
                  {'slot': 'right', 'operation': 'withdraw'}]


def transect(x=-8.4):
    """Closing jaws carried 0.6 mm past the lumen centre: the embedded rod yields ahead of the blades."""
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': 'micro_scissors'},
            {'slot': 'right', 'operation': 'place', 'pose': pose(x, 60., 86., SCISSORS)},
            {'slot': 'right', 'operation': 'apply', 'duration': .3, 'pose': pose(x, 60., 80.4, SCISSORS),
             'parameters': {'jawOpeningMm': .4}},
            {'slot': 'right', 'operation': 'apply', 'parameters': {'jawOpeningMm': 1.5}},
            {'slot': 'right', 'operation': 'move', 'pose': pose(x, 60., 86., SCISSORS)},
            {'slot': 'right', 'operation': 'withdraw'}]


def frazier(z=83.):
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': 'frazier_suction'},
            {'slot': 'right', 'operation': 'place', 'pose': pose(-8., 60., 87.)},
            {'slot': 'right', 'operation': 'activate'},
            {'slot': 'right', 'operation': 'apply', 'duration': 1., 'pose': pose(-8., 60., z)},
            {'slot': 'right', 'operation': 'apply', 'duration': 1.},
            {'slot': 'right', 'operation': 'deactivate'},
            {'slot': 'right', 'operation': 'move', 'pose': pose(-8., 60., 87.)},
            {'slot': 'right', 'operation': 'withdraw'}]


def bipolar(points=((-9., 60.), (-8., 60.)), z=81.3):
    """Grasp each stump's wall owner cell (the wound ports' cells) and coagulate."""
    settings = {'jawOpeningMm': .12, 'power': 1.}
    out = [{'slot': 'right', 'operation': 'exchange', 'instrument': 'bipolar_forceps'}]
    for x, y in points:
        out += [{'slot': 'right', 'operation': 'place', 'pose': pose(x, y, 87.)},
                {'slot': 'right', 'operation': 'apply', 'pose': pose(x, y, z), 'parameters': settings},
                {'slot': 'right', 'operation': 'apply', 'duration': 2.2, 'parameters': settings},
                {'slot': 'right', 'operation': 'move', 'pose': pose(x, y, 87.)},
                {'slot': 'right', 'operation': 'withdraw'}]
    return out


def inspect(seconds):
    return [{'slot': 'left', 'operation': 'inspect', 'duration': seconds}]


def run(engine, actions):
    results = [engine.step({'duration': .1, **a}) for a in actions]
    assert all(r['status'] in ('accepted', 'partial') for r in results), [r.get('reason') for r in results]
    return results


def ledger(engine):
    row = hydrostatic.ledger_v4(engine)
    assert all(v >= 0. for v in [*row['inMm3'].values(), *row['outMm3'].values()])
    assert row['heldMm3'] == row['initialMm3'] + sum(row['inMm3'].values()) - sum(row['outMm3'].values())
    assert row['heldMm3'] == sum(engine.state['fluid'].values())
    assert row['conservation']['violations'] == 0 and row['diagnosticCount'] == 0, row['diagnostics']
    return row


def checkpoint(engine):
    """A new engine holding this state at this position, built as a verified-cache restore builds it."""
    record = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine(engine.scene)
    restored.state = record['checkpoint']['state']
    restored.actions = record['actions']
    return restored


@pytest.fixture(scope='module')
def carved():
    engine = opened(SurgicalEngine(coupon_with_vessel()))
    run(engine, declarations())
    assert np.allclose(hydrostatic.geometry(engine).up, [0., 0., 1.])
    run(engine, carve())
    return engine


def field_columns(scene):
    origin = np.asarray(scene.affine[:3, 3], int)
    return np.asarray([[np.ravel_multi_index((x - origin[0], y - origin[1], k), scene.shape) for k in range(scene.shape[2])]
                       for x in range(-9, -6) for y in range(59, 62)], np.int64)


def test_the_carved_pit_spares_the_wall_and_the_cusa_takes_its_own_irrigant(carved):
    engine = carved
    field = rf.state(engine)
    assert field['removedSubSamples'] / 64 > 30. and not engine.state['cusaV4']['sparedFailures']
    assert not engine.state[lumen.PROPERTY]['cuts'] and not engine.state['sources']
    row = ledger(engine)
    # Every deposited quantum is booked; the CUSA's own aperture took back all but a film in the pit floor.
    # Irrigation that found no open sleeve cell (the mouth buried in tissue) ran off the shaft before entering the field.
    tip = engine.state['cusaV4']
    assert row['inMm3']['cusaIrrigationQ'] + tip['irrigationEscapedMm3'] == pytest.approx(tip['irrigationAddedMm3'], abs=1e-4)
    assert row['outMm3']['cusaAspirationQ'] == pytest.approx(tip['fluidAspiratedMm3'], abs=1e-4)
    assert row['outMm3']['spilledQ'] == 0.
    assert row['heldMm3'] < .05 * row['inMm3']['cusaIrrigationQ']
    assert _visible_field(engine, field_columns(engine.scene), 0)['obscuredColumns'] == 0


def test_a_transected_wall_vessel_fills_the_pit_hides_its_floor_and_is_cleared_and_sealed(carved):
    engine = checkpoint(carved)
    start = len(engine.actions)
    columns = field_columns(engine.scene)
    cut = run(engine, transect())
    assert any(e['kind'] == 'vessel_lumen_transection' for e in cut[2]['events'])
    assert len(engine.state['sources']) == 2
    for _ in range(6):
        run(engine, inspect(1.))
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert body['levelMm'] == pytest.approx(RIM)                   # full to the material rim; the rest spills
    full = ledger(engine)
    assert full['inMm3']['woundQ'] > 60. and full['outMm3']['spilledQ'] > 20.
    hidden = _visible_field(engine, columns, 0)
    assert hidden['obscuredColumns'] == len(columns) and hidden['visibleColumns'] == 0
    run(engine, frazier())
    drained = ledger(engine)
    assert drained['outMm3']['suctionQ'] > 20. and engine.state[hydrostatic.FIELD]['bodies'][0]['levelMm'] < 83.5
    run(engine, bipolar())
    ports = graph.consequence_evidence(engine)['segments']['path-0']['wounds']
    assert [p['sealFraction'] for p in ports] == [1., 1.]
    sealed = ledger(engine)['inMm3']['woundQ']
    run(engine, frazier())
    run(engine, inspect(2.))
    after = ledger(engine)
    assert after['inMm3']['woundQ'] == sealed                          # no inflow once both stumps are sealed
    assert engine.state[hydrostatic.FIELD]['bodies'][0]['levelMm'] < 82.5
    assert _visible_field(engine, columns, 0)['visibleColumns'] > 0      # the floor shows again
    metrics = graph.metrics(engine)
    assert abs(metrics['conservationResidualMm3']) < 1e-9 and metrics['blockedOutletReservoirMm3'] == 0.
    ticks = engine.state[hydrostatic.FIELD]['ticks']
    assert after['inMm3']['woundQ'] == pytest.approx(metrics['emittedMm3'], abs=2 * ticks / hydrostatic.SCALE)
    # Save/restore through the checkpoint, and replay from the carved checkpoint, reproduce the state id.
    identity = engine.state_id
    assert checkpoint(engine).state_id == identity
    replayed = checkpoint(carved)
    run(replayed, engine.actions[start:])
    assert replayed.state_id == identity
