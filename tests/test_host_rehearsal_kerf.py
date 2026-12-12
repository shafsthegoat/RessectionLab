"""Guarded kerf of the host rehearsal operator: course radius from the declared flap, previewed seating (no patient data)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'scripts')]

import host_rehearsal_actions as actions  # noqa: E402


def test_the_course_radius_follows_the_declared_flap_and_reproduces_23_2_exactly():
    assert actions.kerf_radius({'boneRadiusMm': 22.}) == 23.2           # every earlier recording: bit-identical
    assert actions.kerf_radius({'boneRadiusMm': 22}) == 23.2
    assert actions.kerf_radius({}) == actions.DEFAULT_KERF_RADIUS_MM == 23.2
    assert actions.kerf_radius({'boneRadiusMm': 26.}) == pytest.approx(27.2)


def test_the_rule_kerf_cuts_the_declared_radius_and_legacy_uses_its_default(monkeypatch):
    seen = {}
    monkeypatch.setattr(actions, 'anatomical_course', lambda scene, radius: seen.setdefault('radius', radius) and ['c'])
    monkeypatch.setattr(actions, 'cut_kerf', lambda live, hand, course=None, **kw: seen.setdefault('course', course))
    monkeypatch.setattr(actions, '_pilot_bounds', lambda scene: (None, 1., 0.))
    monkeypatch.setattr(actions, '_clear_guard_pilot', lambda *args: seen.setdefault('clearPort', True))
    live = SimpleNamespace(scene=None)
    actions._kerf(live, {'boneRadiusMm': 24.}, None, None)
    assert seen == {'course': None}
    seen.clear()
    actions._kerf(live, {'boneRadiusMm': 24., 'openingRule': {'schema': actions.OPENING_RULE_SCHEMA}}, None, None)
    assert seen['radius'] == pytest.approx(25.2) and seen['course'] == ['c'] and seen['clearPort']


class _Hand:
    side = 'right'

    def __init__(self):
        self.slot = {'position': [0., 0., 20.]}
        self.recorded = []

    def prepare(self, *args, **kwargs):
        self.recorded.append(('prepare', args[0]))

    def contact(self, label, target, orientation, duration):
        self.recorded.append(('contact', label, list(target), list(orientation), duration))

    def action(self, label, operation, duration, path):
        self.recorded.append(('action', label, operation, duration, len(path)))


def _live(statuses):
    previews = []

    def command(name, action):
        previews.append(action)
        status = statuses[min(len(previews) - 1, len(statuses) - 1)]
        return {'status': status, 'reason': status, 'reasonCode': None if status == 'accepted' else 'SHAFT_COLLISION'}
    scene = SimpleNamespace(properties={'operativeExposureV1': {'bodies': {'bone': {'pilotCenterMm': [1., 2., 3.]}}}})
    return SimpleNamespace(scene=scene, command=command, previews=previews)


def test_an_accepted_straight_seat_records_the_same_contact_as_before():
    course = [[0., 0., 0.], [1., 0., 0.]]
    hand, live = _Hand(), _live(['accepted'])
    actions._deploy_kerf(live, hand, course, fit_height=True)
    first = actions.edge_quaternion(course[1], course[0])
    assert hand.recorded == [('prepare', 'craniotome'),
                             ('contact', 'Seat the guarded foot in the burr hole', course[0], list(first), 1.)]
    assert len(live.previews) == 1


def test_a_previewed_shaft_collision_tries_the_declared_rolls_and_reports_when_none_clears():
    course = [[0., 0., 0.], [1., 0., 0.]]
    hand, live = _Hand(), _live(['refused', 'refused', 'accepted'])
    actions._deploy_kerf(live, hand, course, fit_height=True)
    assert hand.recorded[-1][:3] == ('action', 'Seat the guarded foot with a previewed deployment roll', 'apply')
    hand, live = _Hand(), _live(['refused'])
    with pytest.raises(ValueError, match='No previewed guarded cutter seating path clears the declared burr port'):
        actions._deploy_kerf(live, hand, course, fit_height=True)
    assert len(live.previews) == 1 + 9 * 5
    assert np.isfinite(np.asarray(live.previews[1]['path'][0]['position'])).all()


def test_rule_flap_purchase_verifies_a_stationary_grasp(monkeypatch):
    monkeypatch.setattr(actions, 'first_contact', lambda *args: np.array([0., 0., 1.]))
    attempts = []

    def preview(name, action):
        attempts.append(action)
        if action['operation'] == 'apply':
            return {'status': 'accepted'}
        return {'status': 'accepted', 'events': [{'kind': 'exposure_body_grasped', 'sourceCells': [2]}]}

    class Hand(_Hand):
        def action(self, label, operation, duration, **kwargs):
            self.recorded.append((operation, kwargs))

    hand = Hand()
    live = SimpleNamespace(command=preview, scene=SimpleNamespace(spacing=[1., 1., 1.]))
    actions._grasp_rule_flap(live, hand, {'gripMm': [0., 0., 0.], 'centersMm': [[0., 0., 0.]]})
    assert [operation for operation, _ in hand.recorded] == ['apply', 'grasp']
    assert 'pose' not in attempts[-1] and 'path' not in attempts[-1]
    assert 'at' not in hand.recorded[-1][1]


def test_anatomical_foot_window_closes_when_the_inner_table_curves_into_the_guard():
    labels = np.zeros((25, 25, 26), dtype=int)
    labels[:, :, 8] = 2
    labels[:, :, 12:17] = 1
    scene = SimpleNamespace(labels=labels, shape=labels.shape, spacing=np.ones(3), affine=np.eye(4))
    points, back = np.array([[10., 10.], [18., 18.]]), np.array([[1., 0.], [1., 0.]])
    flat = actions._anatomical_foot_windows(scene, points, back, {1}, {2})
    assert (flat[:, 1] > flat[:, 0]).all()
    labels[11, 10, 9:12] = 1
    curved = actions._anatomical_foot_windows(scene, points, back, {1}, {2})
    assert curved[0, 1] < curved[0, 0]
    assert np.array_equal(curved[1], flat[1])


def test_pilot_preflight_rejects_a_burr_that_overlaps_retained_bone():
    labels = np.zeros((16, 16, 20), dtype=int)
    labels[7, 7, 10:14] = 1
    port = np.flatnonzero(labels).tolist()
    scene = SimpleNamespace(labels=labels, shape=labels.shape, spacing=np.ones(3), affine=np.eye(4),
                            regions=[{'id': 1, 'material': 'bone'}],
                            points=lambda cells: np.array(np.unravel_index(cells, labels.shape)).T,
                            properties={'operativeExposureV1': {'bodies': {
                                'bone': {'pilotCenterMm': [7., 7., 11.5], 'portCells': port}}}})
    actions.check_pilot_sweep(scene)
    labels[8, 7, 11] = 1
    with pytest.raises(ValueError, match='PILOT_SWEEP_OUTSIDE_PORT: 1 retained bone cell'):
        actions.check_pilot_sweep(scene)


def test_accepted_motion_with_laceration_is_not_a_stand_off():
    from rehearse_host_glioma import stand_off_refusal

    baseline = {'targetRemovedMm3': 0., 'nonTargetRemovedMm3': 2.}
    event = {'kind': 'laceration', 'code': 'RETAINED_TISSUE_COLLISION', 'cells': 3}
    accepted = {'status': 'accepted', 'events': [event], 'metrics': baseline}
    assert stand_off_refusal(accepted, baseline) == 'RETAINED_TISSUE_COLLISION'
    assert stand_off_refusal({**accepted, 'events': []}, baseline) is None
    masked_effect = {**accepted, 'events': [], 'metrics': {**baseline, 'nonTargetRemovedMm3': 5.}}
    assert stand_off_refusal(masked_effect, baseline) == 'CUSA_STANDOFF_REMOVED_TISSUE'


def test_kerf_preflight_checks_flute_stock_at_the_side_and_above_the_tip():
    labels = np.zeros((16, 16, 24), dtype=int)
    labels[7, 7, 16] = 1
    cell = np.ravel_multi_index((7, 7, 16), labels.shape)
    scene = SimpleNamespace(labels=labels, shape=labels.shape, affine=np.eye(4))
    points = np.array([[6., 7., 9.], [6.2, 7., 9.]])
    port = {'cells': [], 'bladeCorridorCells': [cell], 'portCells': []}
    actions._check_working_kerf_stock(scene, points, {1}, port)
    port['bladeCorridorCells'].clear()
    with pytest.raises(ValueError, match='FLUTE_SWEEP_OUTSIDE_KERF'):
        actions._check_working_kerf_stock(scene, points, {1}, port)


def test_footplate_prefers_a_level_path_where_clearance_windows_overlap():
    travel = np.arange(4.)
    windows = np.array([[0., 3.], [1., 4.], [0., 3.], [1., 4.]])
    heights = actions._fit_footplate_heights(travel, travel, windows, smooth=True)
    assert np.max(np.abs(np.diff(heights))) < 1e-8
    assert np.all((windows[:, 0] < heights) & (heights < windows[:, 1]))
