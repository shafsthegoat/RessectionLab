"""Focus selection for the public target-ray proposal catalog."""
import pytest

from resectionlab.native_proposals import _target_ray_group_order, _focused_goal_order


def test_crowded_focus_prioritizes_exact_set_then_v3_fill_and_keeps_co_blockers():
    cells=[(i,0,0) for i in range(26)];eligible=set(cells[1:]);focus=set(cells[18:26])
    order,groups=_target_ray_group_order(cells,[((0,0),cells[:18]),((1,0),cells[18:])],eligible,set(),16)
    result,rows,selected=_focused_goal_order(order,focus,eligible,groups,16)
    assert result[:8]==cells[18:26] and focus<=selected and len(selected)==16
    assert result[8:]==[c for c in order if c not in focus]
    assert len(set(result))==len(cells) and cells[0] not in selected
    assert rows[0]['unselected_co_blockers'] and rows[1]['all_retained_co_blockers_selected']
    assert _focused_goal_order(order,set(),eligible,groups,16)[:2]==(order,groups)
    with pytest.raises(ValueError):_focused_goal_order(order,{(999,0,0)},eligible,groups,16)
