"""The lesion masks and the comparison behind `scripts/unassisted_label_check.py`; the pictures themselves need the app."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_another_lesion_mask_keeps_the_brain_and_leaves_no_lesion_or_a_moved_one():
    relabel = _module(ROOT / 'desktop/tests/lesion-relabel/sitecustomize.py', 'lesion_relabel')
    grid = np.zeros((30, 12, 12), int)
    grid[2:28, 2:10, 2:7], grid[2:28, 2:10, 7:10] = 1, 2
    grid[6:12, 4:8, 4:8] = 3
    masks = {'White matter': grid == 1, 'Cortex': grid == 2, 'Tumour rim': grid == 3, 'Bone': grid == 0}
    kinds = {'White matter': 'brain', 'Cortex': 'brain', 'Tumour rim': 'lesion', 'Bone': None}
    for mode in ('emptied', 'shifted'):
        out = relabel.relabelled(masks, kinds, mode)
        assert set(out) == {'White matter', 'Cortex', 'Tumour rim'}
        np.testing.assert_array_equal(sum(m.astype(int) for m in out.values()), (grid > 0).astype(int))
    assert not relabel.relabelled(masks, kinds, 'emptied')['Tumour rim'].any()
    np.testing.assert_array_equal(relabel.relabelled(masks, kinds, 'shifted')['Tumour rim'], np.roll(grid == 3, 8, axis=0))


def test_only_what_a_repeat_changes_is_left_out_of_the_comparison():
    check = _module(ROOT / 'scripts/unassisted_label_check.py', 'unassisted_label_check')
    a = np.zeros((200, 200, 3), np.uint8)
    clock, leak = a.copy(), a.copy()
    clock[190:195, 190:195] = 200
    leak[4:6, 7:9] = 60
    leak[192, 192] = 90
    assert not check.restless([a, a]).any()
    ignore = check.restless([a, clock])
    assert ignore[180, 180] and not ignore[:160, :160].any()
    assert check.difference(a, clock, ignore)['any'] == 0
    row = check.difference(a, leak, ignore)
    assert (row['any'], row['over14'], row['largest'], row['box']) == (4, 4, 60, [7, 4, 8, 5])


def test_the_running_clock_is_left_out_wherever_a_run_drew_it():
    """Two stills taken in different seconds differ in the clock's digits, also where the repeat of the first run happened to show the same second."""
    check = _module(ROOT / 'scripts/unassisted_label_check.py', 'unassisted_label_check')
    a = np.zeros((200, 200, 3), np.uint8)
    b = a.copy()
    b[185:190, 170:180] = 200
    assert check.difference(a, b, check.restless([a, a]))['any'] == 50
    ignore = check.without_readouts(a.shape, [[165, 182, 195, 194], None, [160, 182, 195, 194]])
    assert check.difference(a, b, ignore)['any'] == 0
    assert ignore[190, 153] and not ignore[:170].any() and not ignore[:, :150].any()


def test_a_clock_recorded_at_half_size_is_refused():
    """A hidden window reports a pixel ratio of 1 and is captured at 2: the box then lay in the middle of the field, which went unread, and the clock was compared."""
    check = _module(ROOT / 'scripts/unassisted_label_check.py', 'unassisted_label_check')
    with pytest.raises(ValueError, match='lower right corner'):
        check.without_readouts((1556, 1424, 3), [[644, 744, 701, 767]])
    assert check.without_readouts((1556, 1424, 3), [[1288, 1488, 1402, 1534]])[1500, 1370]


def test_the_window_gets_the_other_mask_with_its_own_volume(tmp_path, monkeypatch):
    """The page refuses a case whose stated volume is not that of its array."""
    from types import SimpleNamespace
    monkeypatch.setenv('RESECTIONLAB_TEST_LESION_MASK_RECEIPT', str(tmp_path / 'mask.json'))
    relabel = _module(ROOT / 'desktop/tests/lesion-relabel/sitecustomize.py', 'lesion_relabel_wrap')
    relabel.MODE = 'emptied'
    lesion = np.zeros((8, 8, 8), bool)
    lesion[2:4, 2:4, 2:4] = True
    case = SimpleNamespace(metadata={}, compartments={'White matter': ~lesion, 'Tumour rim': lesion}, voxel_volume_mm3=2.)

    class Session:
        transfers = SimpleNamespace(array=lambda value, dtype: np.array(value, dtype))

        def _install_case(self, case):
            return {'compartments': [{'name': name, 'array': mask, 'sourceArray': mask, 'volumeMm3': 2. * mask.sum()}
                                     for name, mask in case.compartments.items()]}
    relabel._wrap(Session)
    rows = {row['name']: row for row in Session()._install_case(case)['compartments']}
    assert {name: row['volumeMm3'] for name, row in rows.items()} == {'White matter': 1024., 'Tumour rim': 0.}
    assert all(row['volumeMm3'] == 2. * row['array'].sum() for row in rows.values())
