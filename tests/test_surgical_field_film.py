from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import surgical_field_film as film
from resectionlab.surgical_occupancy import MaterialOccupancy
from resectionlab.surgical_scene import SurgicalScene


def fixture(monkeypatch, *, rotation=None, canopy=False, ambiguous=False, moved=False):
    affine = np.eye(4)
    if rotation is not None:
        affine[:3, :3] = rotation
    labels = np.zeros((3, 3, 4), dtype=np.uint16)
    labels[1, 1, 1] = 1
    if canopy:
        labels[1, 1, 3] = 1
    if moved or ambiguous:
        labels[1, 2, 1] = 1
    scene = SurgicalScene(labels, affine, [{'id': 1, 'name': 'Cortex', 'material': 'soft_tissue'}], {}, {})
    cell = int(np.ravel_multi_index((1, 1, 2), scene.shape))
    alternate = int(np.ravel_multi_index((1, 2, 1), scene.shape))
    moved_owners = {cell - 1: alternate + 1} if moved else {}
    members = {cell - 1: [cell - 1, alternate]} if ambiguous else {}
    occupancy = MaterialOccupancy(scene.labels, {alternate} if moved else (), moved_owners, members)
    state = {'patientPosition': {}, 'fluid': {str(cell): .1}, 'slots': {}, 'operativeExposureV1': {'objects': []}}
    engine = SimpleNamespace(scene=scene, state=state, occupancy=lambda: occupancy, by_label={1: scene.regions[0]})
    monkeypatch.setattr(film, 'describe_position', lambda _: {'gravityRasMPerS2': -affine[:3, 2] * 9.81})
    return engine, cell, alternate


@pytest.mark.parametrize('rotation', [None, [[0., 0., 1.], [1., 0., 0.], [0., 1., 0.]]])
def test_projection_binds_current_owner_and_rotated_physical_gravity(monkeypatch, rotation):
    engine, cell, source = fixture(monkeypatch, rotation=rotation, moved=True)
    answer = film.view(engine, 'accepted')['fieldFilmSupportV1']
    assert answer['stateId'] == 'accepted' and answer['sceneId'] == engine.scene.identity
    assert answer['outwardRas'] == list(engine.scene.affine[:3, 2])
    assert answer['cells'] == [[cell, source, 'supported']]
    # State is read only. Older bound views still detach each returned packet.
    answer['cells'][0][1] = 'changed caller data'
    assert film.view(engine, 'accepted')['fieldFilmSupportV1']['cells'] == [[cell, source, 'supported']]
    assert engine.state['fluid'] == {str(cell): .1}


@pytest.mark.parametrize('variant,reason', [('canopy', 'canopy'), ('ambiguous', 'ambiguous-owner')])
def test_hidden_and_ambiguous_owners_are_not_certified(monkeypatch, variant, reason):
    engine, cell, _ = fixture(monkeypatch, **{variant: True})
    assert film.view(engine, 'accepted')['fieldFilmSupportV1']['cells'] == [[cell, None, reason]]


def test_field_checks_total_column_amount_and_interior_hardware_margin(monkeypatch):
    engine, cell, _ = fixture(monkeypatch)
    engine.state['fluid'][str(cell + 1)] = .95
    assert film.view(engine, 'overfilled')['fieldFilmSupportV1']['cells'] == [
        [cell, None, 'overflow'], [cell + 1, None, 'overflow']]
    engine.state['fluid'].pop(str(cell + 1))
    engine.state['operativeExposureV1']['objects'] = [{'id': 'fixture-pad', 'status': 'placed'}]
    # A patch near the edge intersects the cell's circumscribed footprint,
    # although a center-only axial ray would miss it.
    monkeypatch.setattr(film, 'object_envelopes', lambda *_: [(np.array([1.5, 1., 3.]),
                                                              np.array([1.5, 1., 3.]), .1, 'body')])
    assert film.view(engine, 'covered')['fieldFilmSupportV1']['cells'] == [[cell, None, 'hardware']]
    monkeypatch.setattr(film, 'describe_position', lambda _: {'gravityRasMPerS2': [-3., 0., -9.]})
    assert film.view(engine, 'unsupported-gravity') == {}
    engine.state['fluid'].clear()
    assert film.view(engine, 'dry') == {}


def test_pleated_sheet_uses_finite_width_and_blocks_covered_footprint(monkeypatch):
    engine, cell, _ = fixture(monkeypatch)
    engine.state['operativeExposureV1']['objects'] = [
        {'id': 'fixture-strip', 'kind': 'hemostat', 'status': 'placed', 'fieldDressingRevision': 2}]
    position = np.array([1., 2.41, 2.5])
    monkeypatch.setattr(film.surgical_topical_sheet, 'parts',
                        lambda *_: [(position, np.eye(3), np.asarray([1.4, .9, .125]))])
    assert film.view(engine, 'strip-beside')['fieldFilmSupportV1']['cells'] == [[cell, cell - 1, 'supported']]
    position[1] = 2.39
    assert film.view(engine, 'strip-covering')['fieldFilmSupportV1']['cells'] == [[cell, None, 'hardware']]
    position[2] = 1.25
    assert film.view(engine, 'strip-below')['fieldFilmSupportV1']['cells'] == [[cell, cell - 1, 'supported']]
