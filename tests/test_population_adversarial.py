"""Check historical group identity and leakage without training a shared actor."""
import pytest

from resectionlab.population_learning import PopulationIdentity, _cohort_record


@pytest.mark.parametrize("target_alias", ["synthetic:patient-a", "dataset:visit-a"])
def test_group_and_alias_names_connect_transitively_before_split_check(target_alias):
    development = (
        PopulationIdentity("synthetic-case-a", "synthetic:patient-a", ("dataset:visit-a",)),
        PopulationIdentity("synthetic-case-b", "synthetic:patient-b"),
    )
    bridge = PopulationIdentity("synthetic-unscored-visit", "synthetic:bridge", (target_alias, "dataset:later-visit"), "excluded")
    target = PopulationIdentity("synthetic-heldout", "synthetic:heldout", ("dataset:later-visit",), "final_evaluation")
    with pytest.raises(ValueError, match="overlaps"):
        _cohort_record(development, (bridge, target))


def test_identity_snapshots_alias_input_before_caller_mutation():
    aliases = ["source:preoperative"]
    identity = PopulationIdentity("synthetic-example", "synthetic:example", aliases)
    before = identity.tokens
    aliases.append("source:postoperative")
    assert identity.aliases == ("source:preoperative",)
    assert identity.tokens == before
