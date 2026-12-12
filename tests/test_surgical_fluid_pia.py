"""Fluid law revision 4 under the pia-clipped material boundary (``materialBoundary: 'pia-clipped-v1'``).

Generated engineering geometry only: the registered cortical coupon of
test_surgical_material_boundary, whose pial box top (84.2 mm) lies inside the top
layer of cell boxes (84.5 mm). The head is turned so that ``up`` is +k (RAS z). Its
material is clipped at the pia, so each top cell's top sub-sample layer (centres at
84.375) is open exterior space; the material top (the rim of any pit) is the
sub-sample boundary 84.25 mm.
"""
import numpy as np
import pytest

from registered_cortex_coupon import HI, LO, registered_cortex
from resectionlab import surgical_fluid_container as container
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine

TOP, RIM = 84.2, 84.25
SCALE = hydrostatic.SCALE
DOWN = [1., 0., 0., 0.]


@pytest.fixture(scope='module')
def coupon():
    return registered_cortex(TOP)


def carved(scene):
    engine = SurgicalEngine(scene)

    def step(name, z=None, **extra):
        action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
        if z is not None:
            action['pose'] = {'position': [-8., 60., z], 'quaternion': DOWN}
        result = engine.step(action)
        assert result['status'] in ('accepted', 'partial'), result
        return result
    step('configure', removalField={**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1'})
    step('exchange', instrument='cusa')
    step('place', 86.4)
    step('position', position={'preset': 'supine', 'headRotationRasDeg': [-90., 0., 0.]})
    step('configure', steppingRevision=2, worldClockHz=20)
    step('configure', fluidLawRevision=4)
    assert np.allclose(hydrostatic.geometry(engine).up, [0., 0., 1.])
    step('activate')
    step('apply', 82., duration=.5, parameters={'amplitude': 1., 'aspiration': .2, 'irrigation': 0.})
    step('deactivate')
    step('withdraw')
    return engine


def grid_cell(scene, x, y, z):
    origin = np.asarray(scene.affine[:3, 3], dtype=int)
    return int(np.ravel_multi_index(tuple(np.array([x, y, z]) - origin), scene.shape))


def irrigate(engine, c, amount):
    engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + amount
    hydrostatic.note_inflow(engine.state, c, amount, 'irrigant')
    for _ in range(60):
        hydrostatic.tick(engine, .05)


def balanced(engine):
    row = hydrostatic.ledger_v4(engine)
    assert row['heldMm3'] == row['initialMm3'] + sum(row['inMm3'].values()) - sum(row['outMm3'].values())
    assert row['heldMm3'] == sum(engine.state['fluid'].values())
    assert row['conservation']['violations'] == 0 and row['diagnosticCount'] == 0, row['diagnostics']
    return row


def test_a_pit_cut_to_the_pia_holds_its_volume_below_the_rim_and_spills_at_the_rim(coupon):
    scene, _ = coupon
    engine = carved(scene)
    lookup = container.container_lookup(engine)
    # A never-edited top cell beside the free space holds its outside-pia quarter; the cell below holds nothing.
    corner = grid_cell(scene, LO[0], LO[1], HI[2])
    assert str(corner) not in rf.state(engine)['cells']
    assert lookup.capacities([corner, corner - 1]).tolist() == [SCALE // 4, 0]
    _, ze, te, ce = lookup.elements([corner])
    assert ze.tolist() == pytest.approx([84.375]) and te.tolist() == pytest.approx([.25])
    # The pit: open sub-samples of the edited cells below the rim.
    frame = rf._frame(engine, 4)
    edited = sorted(int(c) for c in rf.state(engine)['cells'])
    assert edited
    below = 0
    for c in edited:
        z = scene.points([c])[0][2] + frame.offsets[:, 2]
        below += int((lookup.partial[c][3] & (z < RIM)).sum())
    pit = below / 64.
    start = balanced(engine)['heldMm3']
    centre = edited[len(edited) // 2]
    irrigate(engine, centre, pit / 2)
    row = balanced(engine)
    body = max(engine.state[hydrostatic.FIELD]['bodies'], key=lambda b: b['volumeQ'])
    assert row['outMm3']['spilledQ'] == 0. and body['volumeQ'] / SCALE == pytest.approx(pit / 2, abs=1e-6)
    assert body['levelMm'] < RIM and set(body['cells']) <= set(edited)
    exported = container.export_body(container.container_lookup(engine), hydrostatic.geometry(engine), body,
                                     engine.state[hydrostatic.FIELD]['capacityQ'], 4)
    assert exported['heldAtLevelMm3'] == pytest.approx(pit / 2, abs=len(body['cells']) / SCALE)
    # Overfilled: the level stops at the rim (the sub-sample saddle) and exactly the excess spills.
    irrigate(engine, centre, pit)
    row = balanced(engine)
    body = max(engine.state[hydrostatic.FIELD]['bodies'], key=lambda b: b['volumeQ'])
    assert body['levelMm'] == pytest.approx(RIM, abs=1e-9)
    assert body['volumeQ'] / SCALE == pytest.approx(pit, abs=1e-6)
    assert row['outMm3']['spilledQ'] == pytest.approx(pit / 2 + start, abs=1e-5)


def test_pia_extension_reuses_positive_and_negative_raster_answers(coupon, monkeypatch):
    from resectionlab import reference_paths

    scene, _ = coupon
    engine = carved(scene)
    corner = grid_cell(scene, LO[0], LO[1], HI[2])
    geo, occupied = hydrostatic.geometry(engine), engine.occupancy()
    args = (engine, occupied, hydrostatic.object_cells(engine), geo, SCALE)
    first = container.ContainerLookup(*args)
    expected = [first._extend_on_miss(cell) for cell in (corner, corner - 1)]
    assert expected[0] is not None and expected[1] is None

    def unexpected(*args, **kwargs):
        pytest.fail('repeated raster extension despite cached positive and negative answers')

    with monkeypatch.context() as forbid_extension:
        forbid_extension.setattr(container, 'exterior_open', unexpected)
        fast = container.ContainerLookup(*args)
        assert [fast._extend_on_miss(cell) for cell in (corner, corner - 1) * 2] == expected * 2
        assert fast.capacities([corner, corner - 1]).tolist() == [SCALE // 4, 0]
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS',
                        reference_paths.REFERENCE_PATHS | {container.EXTEND_REFERENCE})
    reference = container.ContainerLookup(*args)
    assert [reference._extend_on_miss(cell) for cell in (corner, corner - 1) * 2] == expected * 2


def test_batch_exterior_faces_keep_input_order_and_stop_at_grid_edges():
    shape = (2, 3, 4)
    clipped = [21, 3, 11, 7, 0, 13, 5, 21]
    free_cells = np.array([2, 4, 16, 20])
    free = np.column_stack(np.unravel_index(free_cells, shape))
    positions = np.column_stack(np.unravel_index(clipped, shape))
    distance = np.abs(positions[:, None] - free).sum(axis=2)
    expected = [cell for cell, adjacent in zip(clipped, (distance == 1).any(axis=1)) if adjacent]

    def free_raster(cells):
        assert np.all((cells >= 0) & (cells < np.prod(shape)))
        return np.isin(cells, free_cells)

    assert container._exterior_adjacent(clipped, shape, free_raster) == expected
