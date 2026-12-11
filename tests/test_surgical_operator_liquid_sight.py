"""Operator sight through liquid under fluid law revision 4 (generated grid, no engine)."""
from types import SimpleNamespace

import numpy as np

from resectionlab.surgical_operator_env import OperatorSurgicalEnv


def _env(shape=(1, 1, 6)):
    env = OperatorSurgicalEnv.__new__(OperatorSurgicalEnv)
    labels = np.ones(shape, np.int16)
    env.estimate = SimpleNamespace(labels=labels, shape=shape, voxel_mm3=1.0)
    env.operator = SimpleNamespace(view_axis=2, view_sign=1)  # viewer above, looking down -z
    return env


def _cells(env):
    return {int(np.ravel_multi_index((0, 0, k), env.estimate.shape)) for k in range(6)}


def test_without_liquid_every_removed_cell_of_an_open_column_is_seen():
    env = _env(); removed = _cells(env)
    assert env._visible(removed).sum() == 6
    assert env._visible(removed, {}).sum() == 6


def test_a_film_below_one_voxel_keeps_sight_and_one_voxel_of_liquid_stops_it():
    env = _env(); removed = _cells(env)
    bottom, top = (int(np.ravel_multi_index((0, 0, k), env.estimate.shape)) for k in (0, 5))
    assert env._visible(removed, {bottom: 0.4}).sum() == 6
    hidden = env._visible(removed, {bottom: 1.2})
    assert not hidden[bottom] and hidden.sum() == 5


def test_liquid_accumulates_along_the_view_axis():
    env = _env(); removed = _cells(env)
    cells = [int(np.ravel_multi_index((0, 0, k), env.estimate.shape)) for k in range(6)]
    seen = env._visible(removed, {cells[5]: 0.6, cells[4]: 0.6})
    assert seen[cells[5]] and not seen[cells[4]] and seen.sum() == 1
