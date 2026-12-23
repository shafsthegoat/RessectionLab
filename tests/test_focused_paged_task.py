"""Generated public focus, catalog-owned packets and complete native replay."""
from pathlib import Path
import pytest
from resectionlab.core import semantic_digest
from resectionlab.native_proposals import _target_ray_group_order, _focused_goal_order

ROOT=next(p for p in Path(__file__).resolve().parents if (p/'src/resectionlab').is_dir())
HERE=Path(__file__).resolve().parents[1]




def page(task, focus=None):
    if focus is not None:task.set_focus(focus)
    task._activate(0)
    return task

def same_physics_and_reward(authoritative, nominal):
    assert len(authoritative)==len(nominal)
    for a,b in zip(authoritative,nominal):
        if a['action_id']=='STOP':
            assert 'outcome_scope' not in a and 'outcome_scope' not in b
        else:
            assert a['outcome_scope']=='separate_evaluator_reference'
            assert b['outcome_scope']=='permitted_nominal_model'
        assert {k:v for k,v in a.items() if k!='outcome_scope'}=={k:v for k,v in b.items() if k!='outcome_scope'}

def resign(row):
    row={k:v for k,v in row.items() if k!='seal'}
    return {**row,'seal':semantic_digest(row)}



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











