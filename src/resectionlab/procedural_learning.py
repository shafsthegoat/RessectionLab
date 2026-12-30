"""Inspect recorded procedural transfer declarations and world partitions.

Only the source, feature and partition checks are available. Legacy fixture
construction, checkpoint loading and training reject calls at the boundary.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, NoReturn

from .data_policy import DataPolicyError
from . import learning
from .policy_inputs import policy_input_profile
from .native_resection import NATIVE_RESECTION_VERSION
from .native_simulation import NATIVE_ACTION_FEATURE_NAMES, NATIVE_ADAPTER_VERSION, NativeSequentialSimulator
from .worlds import WorldPartitionManifest, content_hash

SCOPE = "procedural_native_to_patient_development"
DECLARATION_HASH = "sha256:3abf10162ed9d096a7e21ec84a87c1a88ebf12bb074345a78040dfdebb828ac9"
DECLARATION_PATH = Path(__file__).resolve().parents[2] / "manifests/experiments/procedural-native-to-ucsf-v1.json"
FEATURE_STUDY_ID = "procedural-native-feature-units-v1"
FEATURE_DECLARATION_HASH = "sha256:b19aac85f9241e37b98ae53d539ad923f3258bf42a106d67e520f37abcf6a237"


def _plain(value: Any) -> Any:
    return json.loads(json.dumps(value, default=lambda item: asdict(item) if hasattr(item, "__dataclass_fields__")
                               else item.tolist(), allow_nan=False))


def _declaration() -> dict[str, Any]:
    record = json.loads(DECLARATION_PATH.read_text())
    if (record.get("declaration_content_hash") != DECLARATION_HASH
            or content_hash({key: value for key, value in record.items() if key != "declaration_content_hash"}) != DECLARATION_HASH):
        raise ValueError("Procedural preregistration changed; declare a separate study")
    return record


def _study_binding(input_profile: str = "RAW", study_id: str | None = None) -> dict[str, Any]:
    """Bind a named input intervention separately from physical anatomy/worlds."""
    profile = policy_input_profile(input_profile)
    if study_id is None or study_id == "procedural-native-to-ucsf-v1":
        if input_profile != "RAW":
            raise ValueError("Original procedural study requires RAW inputs; declare the feature-unit study")
        identifier, digest, scope = "procedural-native-to-ucsf-v1", DECLARATION_HASH, SCOPE
    elif study_id == FEATURE_STUDY_ID:
        path = DECLARATION_PATH.with_name(FEATURE_STUDY_ID + ".json")
        record = json.loads(path.read_text())
        digest = content_hash({key: value for key, value in record.items() if key != "declaration_content_hash"})
        if record.get("declaration_content_hash") != FEATURE_DECLARATION_HASH or digest != FEATURE_DECLARATION_HASH:
            raise ValueError("Feature-unit study declaration changed")
        if record["reference_design"]["declaration_content_hash"] != DECLARATION_HASH:
            raise ValueError("Feature-unit physical source declaration differs")
        expected = {**profile.to_dict(), "profile_content_hash": profile.fingerprint}
        if record["profiles"].get(input_profile) != expected:
            raise ValueError("Feature-unit registry differs from the registered profile")
        identifier, scope = study_id, record["scope"]
    else:
        raise ValueError("Unknown procedural transfer study")
    return {"study_id": identifier, "study_declaration_hash": digest, "study_scope": scope,
            "input_profile": profile.to_dict(), "input_profile_hash": profile.fingerprint}


@dataclass(frozen=True)
class TransferTarget:
    case_hash: str
    planning_hash: str
    group_id: str
    aliases: tuple[str, ...] = ()
    source_kind: str = "public_patient_structural_mirror"
    outer_split: str = "development"
    excluded_from_pretraining: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", tuple(self.aliases))
        if (not all(isinstance(value, str) and value for value in (self.case_hash, self.planning_hash, self.group_id))
                or ":" not in self.group_id
                or any(not isinstance(value, str) or ":" not in value for value in self.aliases)
                or len(set(self.aliases)) != len(self.aliases)):
            raise ValueError("Transfer target requires immutable, distinct namespaced identities")
        if self.source_kind not in ("public_patient_structural_mirror", "procedural_test_only"):
            raise ValueError("Unsupported procedural transfer target domain")
        if self.outer_split != "development" or self.excluded_from_pretraining is not True:
            raise ValueError("Transfer targets must be development cases excluded from pretraining")


def make_procedural_test_target(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("SYNTHETIC_CASE_DISABLED", "make_procedural_test_target")


def _registered_target(target: TransferTarget) -> dict[str, Any]:
    if not isinstance(target, TransferTarget):
        raise ValueError("Transfer target must carry typed source and exclusion provenance")
    if target.source_kind == "procedural_test_only":
        raise DataPolicyError("SYNTHETIC_CASE_DISABLED", "make_procedural_test_target")
    declared = _declaration()["target"]
    expected = TransferTarget(declared["semantic_hash"], declared["planning_hash"], declared["group_id"],
                              tuple(declared["aliases"]), declared["source_kind"])
    if target != expected:
        raise ValueError("Transfer target case/group/aliases/domain differs from its declared exclusion")
    return declared


def make_native_procedural_fixture(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("SYNTHETIC_CASE_DISABLED", "make_native_procedural_fixture")


def native_observation_schema(simulator: Any) -> dict[str, Any]:
    """Name actual units and transforms; anatomy provenance lives separately."""
    if type(simulator) is not NativeSequentialSimulator:
        raise ValueError("Procedural transfer requires the exact native observation backend")
    simulator.assert_model_frozen()
    observation = simulator.observation()
    if observation.action_features.shape[1] != 15 or observation.state_features.shape != (6,):
        raise ValueError("Native observation dimensions differ from the 15+6 contract")
    return _plain({"version": "native-15x6-actual-semantics-v1", "action_feature_names": NATIVE_ACTION_FEATURE_NAMES,
        "action_feature_units": ["binary", "mm3", "mm3", "spatial_surrogate_mm3", "spatial_surrogate_mm3",
            "mm", "mm", "mm", "binary", "fraction_of_action_budget", "fraction", "fraction", "mm3",
            "spatial_surrogate_mm3", "spatial_surrogate_mm3"],
        "state_feature_names": ["remaining_target_fraction", "action_budget_fraction_used", "removed_tissue_fraction",
            "nominal_severed_edge_fraction", "motor_evidence_available", "language_evidence_available"],
        "state_feature_units": ["fraction", "fraction", "fraction", "fraction", "binary", "binary"],
        "scaling": "identity; raw physical volumes/distances and existing fractions; no learned normalization",
        "depth_semantics": "historical name; completed nonSTOP actions / max_steps; not physical depth",
        "actor_evidence": "nominal fields and actual cavity only; hidden world excluded",
        "adapter_version": NATIVE_ADAPTER_VERSION, "removal_version": NATIVE_RESECTION_VERSION,
        "reward": asdict(simulator.config.reward), "partial_contact_weight": simulator.partial_contact_weight,
        "tools": [asdict(tool) for tool in simulator.native_config.tools],
        "max_steps": simulator.config.max_steps, "max_actions": simulator.config.max_actions,
        "evidence_available": simulator.config.evidence_available,
        "world_generator": asdict(simulator.config.world_generator),
        "removal_semantics": "fully contained exterior-connected native cells only; partial cells retained and costed"})


def _validate_budget(config: learning.TrainingConfig, target: TransferTarget, *, online: bool,
                     input_profile: str = "RAW", study_id: str | None = None) -> None:
    _study_binding(input_profile, study_id)
    _registered_target(target)
    declaration = _declaration()
    key = "online_scratch_and_adapted_each_seed" if online else "offline_training"
    expected = dict(declaration["budgets"][key])
    if online:
        if config.seed not in declaration["policy"]["optimization_seeds_online"]:
            raise ValueError("Online seed differs from procedural preregistration")
        expected["seed"] = config.seed
    if asdict(config) != expected:
        raise ValueError("Procedural training budget/settings differ from the registered experiment")


def train_procedural_native_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("RECORDED_EXPERIENCE_REQUIRED", "train_procedural_native_policy")


def _validate_target_simulator(target: TransferTarget, simulator: NativeSequentialSimulator) -> None:
    expected = _registered_target(target)
    if type(simulator) is not NativeSequentialSimulator or simulator.case_hash != target.case_hash:
        raise ValueError("Transfer target does not match actual native simulator source")
    learning._assert_model(simulator, expected["decision_model_hash"])
    if simulator.native_config.fingerprint != expected["native_config_hash"]:
        raise ValueError("Target native anatomy/tool/window differs from declared model")


def validate_procedural_checkpoint(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("GENERATED_POLICY_INELIGIBLE", "validate_procedural_checkpoint")


def load_frozen_procedural_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("GENERATED_POLICY_INELIGIBLE", "load_frozen_procedural_policy")


def validate_procedural_world_panels(target: TransferTarget, optimization: WorldPartitionManifest,
                                     selection: WorldPartitionManifest) -> dict[str, Any]:
    """Check complete recorded panels independently of a checkpoint.

    JSON stores immutable generator vectors as arrays, while typed manifests
    retain tuples. Canonical serialization preserves every key and exact value
    while making those two representations comparable. Nothing is rounded or
    omitted: roles, ordered seeds, identities and generator fields all bind.
    """
    learning._validate_partitions(optimization, selection)
    expected = _registered_target(target)["world_partitions"]
    for role, panel in (("optimization", optimization), ("selection", selection)):
        if content_hash(panel.to_dict()) != content_hash(expected[role]):
            raise ValueError(f"Procedural {role} worlds differ from the complete registered panel")
    return {"declaration_hash": DECLARATION_HASH, "target_case_hash": target.case_hash,
            "optimization_partition_hash": optimization.partition_hash,
            "selection_partition_hash": selection.partition_hash, "final_worlds_used": False}


def validate_procedural_target_worlds(target, simulator, optimization, selection, config, *,
        input_profile: str = "RAW", study_id: str | None = None) -> dict[str, Any]:
    """Check the recorded source, schema, budget and world partitions."""
    _validate_target_simulator(target, simulator)
    study = _study_binding(input_profile, study_id)
    learning._validate_simulator_profile(simulator, input_profile)
    _validate_budget(config, target, online=True, input_profile=input_profile, study_id=study_id)
    learning._assert_partition_binding(simulator, optimization)
    learning._assert_partition_binding(simulator, selection)
    receipt = validate_procedural_world_panels(target, optimization, selection)
    return {**receipt, **study, "decision_model_hash": simulator.decision_model_hash,
            "training_config_hash": content_hash(asdict(config))}


def train_procedural_adapted_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("RECORDED_EXPERIENCE_REQUIRED", "train_procedural_adapted_policy")
