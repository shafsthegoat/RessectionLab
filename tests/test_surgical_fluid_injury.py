"""Fluid law revision 4 driven by the real injury path: a lumen breach and tumour ooze inside a carved cavity.

Generated fixtures only; no acquired anatomy. The vessel-lumen control of
test_surgical_vessel_lumen (a 0.4 mm lumen along i at j = 5, k = 5 with an assumed
research pressure gradient, vesselLumenV1 + vascular graph) is embedded in generated
parenchyma, with a small generated tumour patch (vesselBleedingV1 ooze). The head is
turned so that ``up`` is +k. A cavity is carved with the removal field (n = 4) above
k = 4.75: cells k >= 6 are emptied, the k = 5 cells around the vessel keep their lowest
quarter (partial floor cells). The vessel is cut, bled, suctioned and sealed through
recorded engine actions.
"""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_effects as effects
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_vascular_graph as graph
from resectionlab import surgical_vessel_bleeding as bleeding
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_resection_assessment import _visible_field
from resectionlab.surgical_scene import SurgicalScene
from scripts.prepare_host_vessel_lumens import RESEARCH_GRADIENT, assumed_hydraulics

SHAPE = (15, 11, 11)
SCALE = hydrostatic.SCALE
UP_K = {'preset': 'supine', 'headRotationRasDeg': [-90., 0., 0.]}
DOWN_K = [1., 0., 0., 0.]          # local +z -> RAS -k
PARENCHYMA, TUMOUR = 4, 5


def cell(x, y=6, z=5):
    return int(np.ravel_multi_index((x, y, z), SHAPE))


def cavity_scene(vascular=True):
    labels = np.full(SHAPE, PARENCHYMA, dtype=np.uint16)
    labels[2:13, 5, 5] = 1
    labels[6, 5, 5] = 2
    labels[2:13, 6, 5] = 3
    labels[11:13, 4, 5:8] = TUMOUR
    regions = [{'id': 1, 'name': 'cortex', 'material': 'soft_tissue'}, {'id': 2, 'name': 'bone', 'material': 'bone'},
               {'id': 3, 'name': 'source vessel', 'material': 'vessel'},
               {'id': PARENCHYMA, 'name': 'generated parenchyma', 'material': 'soft_tissue'},
               {'id': TUMOUR, 'name': 'generated tumour', 'material': 'tumor', 'target': True}]

    def path(index, points, wall):
        return {'id': f'path-{index}', 'sourcePathIndex': index, 'pointsRasMm': points, 'lumenRadiiMm': [.4] * len(points),
                'wallThicknessMm': .15, 'kind': 'unknown', 'wallOwnerCells': [cell(x) for x in wall],
                'sourceCells': [cell(x) for x in wall[::2]], 'flowEdgeId': None, 'hydraulicArcMm': None}
    first = path(0, [[2., 5., 5.], [4., 5., 5.], [7., 5., 5.]], list(range(2, 8)))
    second = path(1, [[7., 5., 5.], [9., 5., 5.], [12., 5., 5.]], list(range(8, 13)))
    properties = {'tissuePhysicsV2': default_profile(), bleeding.PROPERTY: bleeding.declare(labels, regions, np.eye(4)),
                  v4.PROPERTY: {'schema': v4.SCHEMA}, rf.PROPERTY: {'schema': rf.SCHEMA, 'revision': rf.REVISION}}
    base = SurgicalScene(labels, np.eye(4), regions, {'caseId': 'generated-cavity-lumen-control'}, properties)
    if not vascular:
        return base
    properties[graph.PROPERTY] = assumed_hydraulics(base, first, [cell(4), cell(5)], [1., 4.5], RESEARCH_GRADIENT)
    properties[lumen.PROPERTY] = {
        'schema': lumen.SCHEMA, 'source': {'assetSha256': '1' * 64, 'centrelineSha256': '2' * 64,
                                           'calibreBasis': 'Generated round conduit', 'wallBasis': 'Generated wall'},
        'coverage': {'sourcePaths': 2, 'boundPaths': 2, 'excludedPaths': 0}, 'segments': [first, second]}
    return SurgicalScene(labels, np.eye(4), regions, base.source, properties)


def step(engine, slot='right', **action):
    result = engine.step({'slot': slot, 'duration': .3, **action})
    assert result['status'] == 'accepted', (action, result.get('reason'))
    return result


def carve_cavity(engine, lo=(1.5, 2.5, 4.75), hi=(13.5, 9.5, 11.5)):
    """Take parenchyma and tumour sub-samples whose centres lie in [lo, hi) (field packing and ledgers)."""
    field = rf.state(engine)
    frame = rf._frame(engine, 4)
    labels = engine.scene.labels
    removed = set(engine.state['removed'])
    for c in range(labels.size):
        if labels.flat[c] not in (PARENCHYMA, TUMOUR):
            continue
        centres = np.asarray(np.unravel_index(c, SHAPE), float) + frame.offsets
        take = np.all((centres >= lo) & (centres < hi), axis=1)
        if not take.any():
            continue
        label = str(int(labels.flat[c]))
        field['removedSubSamples'] += int(take.sum())
        field['removedByLabel'][label] = field['removedByLabel'].get(label, 0) + int(take.sum())
        if (~take).any():
            field['cells'][str(c)] = rf._pack(~take, frame.words)
        else:
            field['emptied'] = sorted(set(field['emptied']) | {c})
            removed.add(c)
    engine.state['removed'] = sorted(removed)
    rf.check_conservation(engine)


def cavity_engine(revision=4, vascular=True):
    engine = SurgicalEngine(cavity_scene(vascular))
    step(engine, operation='configure', clockRevision=1)
    step(engine, operation='position', position=UP_K)
    step(engine, operation='configure', steppingRevision=2, worldClockHz=20)
    step(engine, operation='configure', fluidLawRevision=revision)
    carve_cavity(engine)
    return engine


def over_vessel():
    ids = np.asarray([i * SHAPE[1] + j for i in range(3, 6) for j in range(4, 8)], dtype=np.int64)
    return ids[:, None] * SHAPE[2] + np.arange(SHAPE[2])


def pose(x, y, z, quaternion=DOWN_K):
    return {'position': [x, y, z], 'quaternion': quaternion}


def cut_vessel(engine):
    orientation = Rotation.from_matrix([[0, 1, 0], [1, 0, 0], [0, 0, -1]]).as_quat().tolist()
    step(engine, operation='exchange', instrument='micro_scissors')
    step(engine, operation='place', pose=pose(4.2, 5., 11., orientation))
    result = step(engine, operation='apply', pose=pose(4.2, 5., 5., orientation),
                  parameters={'jawOpeningMm': .4, 'radiusMm': .12})
    assert any(e['kind'] == 'vessel_lumen_transection' for e in result['events'])
    step(engine, operation='withdraw', pose=pose(4.2, 5., 11., orientation))


def aspirate(engine, instrument, x, y, z, parameters=None):
    extra = {'parameters': parameters} if parameters else {}
    step(engine, 'left', operation='exchange', instrument=instrument)
    step(engine, 'left', operation='place', pose=pose(x, y, 12.))
    step(engine, 'left', operation='activate', **extra)
    step(engine, 'left', operation='apply', duration=1., pose=pose(x, y, z), **extra)
    result = step(engine, 'left', operation='apply', duration=1., **extra)
    step(engine, 'left', operation='deactivate')
    step(engine, 'left', operation='move', pose=pose(x, y, 12.))
    step(engine, 'left', operation='withdraw')
    return result


def bipolar(engine, points, depth):
    step(engine, operation='exchange', instrument='bipolar_forceps')
    settings = {'jawOpeningMm': .12, 'radiusMm': .12, 'power': 1.}
    for x, y in points:
        above = pose(x, y, 11., [1., 0., 0., 0.])
        step(engine, operation='place', pose=above)
        step(engine, operation='apply', pose=pose(x, y, depth, [1., 0., 0., 0.]), parameters=settings)
        step(engine, operation='apply', duration=2.2, parameters=settings)
        step(engine, operation='withdraw', pose=above)


def ledger(engine):
    row = hydrostatic.ledger_v4(engine)
    assert all(v >= 0. for v in [*row['inMm3'].values(), *row['outMm3'].values()])
    assert row['heldMm3'] == row['initialMm3'] + sum(row['inMm3'].values()) - sum(row['outMm3'].values())
    assert row['heldMm3'] == sum(engine.state['fluid'].values())
    assert row['conservation']['violations'] == 0 and row['diagnosticCount'] == 0, row['diagnostics']
    return row


def test_a_lumen_breach_and_tumour_ooze_fill_the_carved_cavity_hide_the_wall_drain_and_stop_when_sealed():
    engine = cavity_engine()
    field = rf.state(engine)
    cavity = set(engine.state['removed']) | {int(c) for c in field['cells']}
    step(engine, 'left', operation='inspect', duration=.5)
    ooze = engine.state[bleeding.PROPERTY]['oozeCells']
    assert sorted(map(int, ooze)) == [cell(11, 4, 5), cell(12, 4, 5)]        # the partly carved tumour floor
    dry = _visible_field(engine, over_vessel(), 0)
    assert dry['visibleColumns'] == 12 and dry['obscuredColumns'] == 0
    cut_vessel(engine)
    assert len(engine.state['sources']) == 2
    levels = []
    for _ in range(6):
        step(engine, 'left', operation='inspect', duration=2.)
        body, = engine.state[hydrostatic.FIELD]['bodies']
        levels.append(body['levelMm'])
        # Every drop lies in the actual cavity: emptied cells or the open space of partly carved ones.
        assert {int(c) for c in engine.state['fluid']} <= cavity
    assert all(b > a for a, b in zip(levels, levels[1:])) and levels[0] > 5.5      # the pool rises
    wet = _visible_field(engine, over_vessel(), 0)
    assert wet['obscuredColumns'] == 12 and wet['surfaceRasMm'] is None             # the wall under it is hidden
    held = ledger(engine)['heldMm3']
    # Frazier aperture suction and CUSA aspiration (no vibration) take liquid from the pool.
    frazier = aspirate(engine, 'frazier_suction', 9., 7.5, 7.2)
    assert sum(e.get('fluid', 0.) for e in frazier['events'] if e['kind'] == 'aspiration') > 0.
    aspirate(engine, 'cusa', 11., 7.5, 7.0, {'amplitude': 0., 'aspiration': 1., 'irrigation': 0.})
    row = ledger(engine)
    assert row['outMm3']['suctionQ'] > 5. and row['outMm3']['cusaAspirationQ'] > 5.
    assert row['outMm3']['cusaAspirationQ'] == pytest.approx(engine.state['cusaV4']['fluidAspiratedMm3'], abs=1e-5)
    assert row['outMm3']['suctionQ'] + row['outMm3']['cusaAspirationQ'] == pytest.approx(
        engine.state['fluidRemovedMm3'], abs=1e-5)
    # The existing haemostasis actions seal both lumen stumps and both ooze faces.
    bipolar(engine, ((4., 5.35), (4.8, 5.4)), 5.)
    ports = graph.consequence_evidence(engine)['segments']['path-0']['wounds']
    assert [p['sealFraction'] for p in ports] == [1., 1.]
    bipolar(engine, ((11., 4.), (12., 4.)), 5.)
    assert all(entry[3] for entry in engine.state[bleeding.PROPERTY]['oozeCells'].values())
    before = ledger(engine)['inMm3']
    generated = graph.metrics(engine)['generatedMm3']
    step(engine, 'left', operation='inspect', duration=2.)
    after = ledger(engine)
    assert after['inMm3']['woundQ'] == before['woundQ'] and after['inMm3']['oozeQ'] == before['oozeQ']
    assert graph.metrics(engine)['generatedMm3'] == generated
    # The ledger kinds balance with the sources' own counters (whole quanta: at most half a quantum per deposit).
    metrics = graph.metrics(engine)
    ticks = engine.state[hydrostatic.FIELD]['ticks']
    deposited = metrics['emittedMm3'] - metrics['blockedOutletReservoirMm3']
    assert deposited > held > 50.
    assert after['inMm3']['woundQ'] == pytest.approx(deposited, abs=2 * ticks / SCALE)
    assert after['inMm3']['oozeQ'] == pytest.approx(engine.state[bleeding.PROPERTY]['depositedMm3'], abs=2 * ticks / SCALE)
    assert after['inMm3']['oozeQ'] > 0. and not engine.state[bleeding.PROPERTY]['wounds']
    assert abs(metrics['conservationResidualMm3']) < 1e-9


def test_a_declared_source_in_a_partly_carved_cell_deposits_into_its_open_space(monkeypatch):
    deposits = {}
    for revision in (2, 4):
        engine = cavity_engine(revision, vascular=False)
        source = cell(8, 3, 5)                       # a parenchyma floor cell: its upper three quarters are open
        assert str(source) in rf.state(engine)['cells'] and engine.occupancy()[source] != 0
        engine.state['sources'].append({'id': 'generated-leak', 'cell': source, 'rateMm3PerSecond': 2.,
                                        'coagulationExposure': 1e9, 'patent': True})
        with monkeypatch.context() as patch:
            patch.setattr(hydrostatic, 'tick', lambda engine, dt: None)       # the deposit itself, before settling
            effects.tick_fields(engine, .05)
        deposits[revision] = {int(k): v for k, v in engine.state['fluid'].items()}
    # (The tumour patch's ooze deposits into its own outlets, elsewhere.)
    assert deposits[4][cell(8, 3, 5)] == pytest.approx(.1) and cell(8, 3, 6) not in deposits[4]   # its own open space
    assert deposits[2][cell(8, 3, 6)] == pytest.approx(.1) and cell(8, 3, 5) not in deposits[2]   # revision 2: a free neighbour
