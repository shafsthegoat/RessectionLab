"""Check group and alias exclusions in historical population cohorts.

The former training, fixture and checkpoint APIs remain closed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, NoReturn, Sequence

from .data_policy import DataPolicyError
from .cohort import OUTER_SPLITS


@dataclass(frozen=True)
class PopulationIdentity:
    case_hash: str
    group_id: str
    aliases: tuple[str, ...] = ()
    outer_split: str = "development"
    source_kind: str = "analytic_synthetic"

    def __post_init__(self) -> None:
        if (not isinstance(self.case_hash, str) or not self.case_hash.startswith("synthetic-")
                or not isinstance(self.group_id, str) or not self.group_id.startswith("synthetic:")):
            raise ValueError("Synthetic population identities require an explicit synthetic group")
        object.__setattr__(self, "aliases", tuple(self.aliases))
        if self.source_kind != "analytic_synthetic":
            raise ValueError("Clinical population pretraining is not implemented by this synthetic protocol")
        if self.outer_split not in OUTER_SPLITS:
            raise ValueError("Unsupported outer cohort split")
        if (any(not isinstance(alias, str) or not alias or ":" not in alias for alias in self.aliases)
                or len(set(self.aliases)) != len(self.aliases)):
            raise ValueError("Aliases must be distinct nonempty namespaced identities")

    @property
    def tokens(self) -> frozenset[str]:
        return frozenset(("case:" + self.case_hash, "identity:" + self.group_id,
                          *("identity:" + value for value in self.aliases)))


def _cohort_record(members: Sequence[PopulationIdentity], exclusions: Sequence[PopulationIdentity]) -> dict[str, Any]:
    if len(members) < 2 or not exclusions:
        raise ValueError("Shared pretraining requires two development groups and explicit target exclusions")
    if any(member.outer_split != "development" for member in members):
        raise ValueError("Population updates may only use outer-development groups")
    if len({member.case_hash for member in members}) != len(members):
        raise ValueError("Duplicate development case or derivative must not count twice")
    # Connected alias components bind repeat visits and derivatives, including
    # transitive aliases. Even a reported overlap is grouped conservatively.
    components: list[set[str]] = []
    for record in (*members, *exclusions):
        merged = set(record.tokens)
        for component in list(components):
            if merged & component:
                merged |= component
                components.remove(component)
        components.append(merged)
    for component in components:
        if any(member.tokens & component for member in members) and any(excluded.tokens & component for excluded in exclusions):
            raise ValueError("Development/excluded patient group, alias or case overlaps")
    development_groups = {index for index, component in enumerate(components)
                          if any(member.tokens & component for member in members)}
    if len(development_groups) < 2:
        raise ValueError("Repeat visits/derivatives do not establish two development groups")
    return {"development": [asdict(member) for member in members],
            "exclusions": [asdict(record) for record in exclusions],
            "identity_components": [sorted(value) for value in components],
            "synthetic_group_count": len(development_groups), "independent_patient_count": 0}


def validate_population_checkpoint(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("GENERATED_POLICY_INELIGIBLE", "validate_population_checkpoint")


def load_frozen_population_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("GENERATED_POLICY_INELIGIBLE", "load_frozen_population_policy")


def train_population_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("RECORDED_EXPERIENCE_REQUIRED", "train_population_policy")


def make_analytic_population_fixture(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("SYNTHETIC_CASE_DISABLED", "make_analytic_population_fixture")
