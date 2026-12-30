"""The recorded population cohort counts groups separately from patients."""
from dataclasses import replace

import pytest

from resectionlab.population_learning import PopulationIdentity, _cohort_record


def test_distinct_development_groups_are_required_and_do_not_count_as_patients():
    first = PopulationIdentity("synthetic-a", "synthetic:primary")
    second = PopulationIdentity("synthetic-b", "synthetic:secondary")
    excluded = PopulationIdentity("synthetic-c", "synthetic:heldout", outer_split="final_evaluation")
    result = _cohort_record((first, second), (excluded,))
    assert result["synthetic_group_count"] == 2 and result["independent_patient_count"] == 0
    with pytest.raises(ValueError, match="Repeat visits"):
        _cohort_record((first, replace(second, aliases=(first.group_id,))), (excluded,))
    with pytest.raises(ValueError, match="Duplicate development case"):
        _cohort_record((first, first), (excluded,))


def test_final_groups_cannot_enter_the_development_cohort():
    first = PopulationIdentity("synthetic-a", "synthetic:primary")
    excluded = PopulationIdentity("synthetic-b", "synthetic:heldout", outer_split="final_evaluation")
    with pytest.raises(ValueError, match="only use outer-development"):
        _cohort_record((first, excluded), (excluded,))


def test_cohort_identity_cannot_count_patient_data_as_synthetic():
    with pytest.raises(ValueError, match="explicit synthetic group"):
        PopulationIdentity("observed-patient", "synthetic:group")
    with pytest.raises(ValueError, match="Clinical population"):
        PopulationIdentity("synthetic-a", "synthetic:group", source_kind="clinical")
