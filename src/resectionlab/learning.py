"""Inspect policy inputs and record deterministic rollouts on supplied simulators.

Legacy patient training and checkpoint loading still reject calls before
accessing a simulator, patient or file. Historical sources and receipts are
indexed in docs/artifact-reproducibility.md.
"""

from __future__ import annotations

import copy
import hashlib
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, NoReturn, Protocol

import numpy as np
import torch
from torch import nn

from .data_policy import DataPolicyError
from .policy_inputs import policy_input_profile


class Observation(Protocol):
    action_features: np.ndarray
    state_features: np.ndarray
    action_mask: np.ndarray
    action_ids: tuple[str, ...]


class Simulator(Protocol):
    decision_model_hash: str
    case_hash: str
    world_generator_fingerprint: str

    def reset(self, seed: int = 0) -> Observation: ...
    def step(self, action: int) -> Any: ...
    def metrics(self) -> dict[str, Any]: ...


def _decision_array(value: Any) -> np.ndarray:
    """Detached, bytes-backed observation evidence; callbacks cannot edit inputs."""
    array = value.detach().cpu().numpy() if isinstance(value, torch.Tensor) else np.asarray(value)
    return np.frombuffer(array.tobytes(), dtype=array.dtype).reshape(array.shape)


def _decision_array_identity(array: np.ndarray | None):
    return None if array is None else (array.shape, array.dtype.str, array.strides,
                                      hashlib.sha256(array.tobytes()).hexdigest())


@dataclass(frozen=True)
class DecisionContext:
    """Caller labels only; recording never grants a world an evaluation role."""

    role: str | None = None
    update: int | None = None
    episode: int | None = None
    panel: int | None = None


@dataclass(frozen=True)
class DecisionInputs:
    source_action_features: np.ndarray
    source_state_features: np.ndarray
    action_mask: np.ndarray
    action_ids: tuple[str, ...]
    action_features: np.ndarray | None
    state_features: np.ndarray | None
    actor_action_features: np.ndarray | None
    _identity: tuple = field(init=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "_identity", self._current_identity())

    def _current_identity(self):
        return tuple(_decision_array_identity(getattr(self, name)) for name in (
            "source_action_features", "source_state_features", "action_mask",
            "action_features", "state_features", "actor_action_features")) + (self.action_ids,)

    def assert_unchanged(self):
        if self._current_identity() != self._identity:
            raise ValueError("Recorded decision input array layout or content changed")


@dataclass(frozen=True)
class DecisionRecord:
    context: DecisionContext
    seed: int
    step: int
    inputs: DecisionInputs
    logits: np.ndarray | None
    value: float | None
    selected_index: int
    selected_action_id: str
    decision_rule: str
    forced_reason: str | None
    forward_evaluated: bool
    _logits_identity: Any = field(init=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "_logits_identity", _decision_array_identity(self.logits))

    def to_dict(self) -> dict[str, Any]:
        """Strict JSON; masked negative infinity is encoded as the string '-inf'."""
        self.inputs.assert_unchanged()
        if _decision_array_identity(self.logits) != self._logits_identity:
            raise ValueError("Recorded decision logits layout or content changed")
        inputs = {}
        for name in ("source_action_features", "source_state_features", "action_mask",
                     "action_features", "state_features", "actor_action_features"):
            array = getattr(self.inputs, name)
            inputs[name] = None if array is None else {
                "dtype": array.dtype.str, "shape": list(array.shape), "values": array.tolist()}
        inputs["action_ids"] = list(self.inputs.action_ids)
        logits = None if self.logits is None else {
            "dtype": self.logits.dtype.str, "shape": list(self.logits.shape),
            "values": ["-inf" if np.isneginf(value) else float(value) for value in self.logits]}
        return {"version": "learner-decision-observer-v1", **asdict(self.context),
                "seed": self.seed, "step": self.step, "inputs": inputs,
                "logits": logits, "value": self.value, "selected_index": self.selected_index,
                "selected_action_id": self.selected_action_id, "decision_rule": self.decision_rule,
                "forced_reason": self.forced_reason, "forward_evaluated": self.forward_evaluated}


DecisionObserver = Callable[[DecisionRecord], None]


def _emit_decision(observer: DecisionObserver, inputs: DecisionInputs,
                   logits: torch.Tensor | None, value: torch.Tensor | None, *,
                   context: DecisionContext, seed: int, step: int, action: int,
                   rule: str, forced_reason: str | None = None) -> None:
    copied_logits = None if logits is None else _decision_array(logits)
    copied_value = None if value is None else float(value.detach())
    if copied_logits is not None and (
            copied_logits.shape != inputs.action_mask.shape
            or not np.isfinite(copied_logits[inputs.action_mask]).all()
            or not np.all(np.isfinite(copied_logits) | np.isneginf(copied_logits))
            or copied_value is None or not math.isfinite(copied_value)):
        raise ValueError("Decision record contains invalid policy outputs")
    observer(DecisionRecord(copy.deepcopy(context), int(seed), step, inputs,
        copied_logits, copied_value, action, inputs.action_ids[action],
        rule, forced_reason, logits is not None))


def _unevaluated_inputs(observation: Observation) -> DecisionInputs:
    """A forced rollout STOP reads source evidence but performs no policy forward."""
    return DecisionInputs(_decision_array(observation.action_features),
        _decision_array(observation.state_features), _decision_array(observation.action_mask),
        tuple(observation.action_ids), None, None, None)


@dataclass(frozen=True)
class TrainingConfig:
    """Optimization-step and learner-wall limits, preserved across resume.

    Selection transitions are counted separately; ``max_environment_steps``
    limits optimization transitions, not a combined search/selection budget.
    """

    seed: int = 0
    max_environment_steps: int = 4096
    max_gradient_steps: int = 128
    max_wall_seconds: float = 60.0
    max_episode_steps: int = 64
    episodes_per_update: int = 4
    checkpoint_interval: int = 8
    hidden_features: int = 32
    learning_rate: float = 0.003
    gamma: float = 1.0
    entropy_weight: float = 0.01
    value_weight: float = 0.5
    max_gradient_norm: float = 5.0

    def __post_init__(self) -> None:
        for name in ("max_environment_steps", "max_gradient_steps", "max_episode_steps",
                     "episodes_per_update", "checkpoint_interval", "hidden_features"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.seed) is not int or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        for name in ("max_wall_seconds", "learning_rate", "max_gradient_norm"):
            if not math.isfinite(getattr(self, name)) or getattr(self, name) <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if not 0 < self.gamma <= 1:
            raise ValueError("gamma must be in (0, 1]")
        if any(not math.isfinite(x) or x < 0 for x in (self.entropy_weight, self.value_weight)):
            raise ValueError("loss weights must be finite and nonnegative")


@dataclass(frozen=True)
class PolicyRollout:
    actions: tuple[str, ...]
    total_reward: float
    environment_steps: int
    termination: str
    metrics: dict[str, Any]


class RolloutInterrupted(RuntimeError):
    """Partial rollouts retain their resource count but cannot rank a checkpoint."""

    def __init__(self, environment_steps: int):
        super().__init__("rollout interrupted by cancellation or wall-time limit")
        self.environment_steps = environment_steps


class MaskedPatientPolicy(nn.Module):
    """A shared candidate scorer permits variable action counts across cases."""

    def __init__(self, action_features: int, state_features: int, hidden: int = 32, *,
                 input_profile: str = "RAW"):
        super().__init__()
        self.dimensions = (action_features, state_features, hidden)
        self._input_profile = policy_input_profile(input_profile, action_features=action_features,
                                                  state_features=state_features)
        self.actor = nn.Sequential(nn.Linear(action_features + state_features, hidden),
                                   nn.Tanh(), nn.Linear(hidden, 1))
        self.value = nn.Sequential(nn.Linear(state_features, hidden), nn.Tanh(), nn.Linear(hidden, 1))
        if input_profile == "FEATURE_UNITS":
            self.register_buffer("action_divisors", torch.tensor(self._input_profile.action_divisors,
                                                                 dtype=torch.float32))

    @property
    def input_profile(self):
        return self._input_profile

    def checkpoint_profile(self) -> dict[str, Any]:
        return {"input_profile": self.input_profile.to_dict(),
                "input_profile_hash": self.input_profile.fingerprint}

    def actor_inputs(self, actions: torch.Tensor) -> torch.Tensor:
        """Fixed units only; identity mode performs no arithmetic at all."""
        if self.input_profile.profile_id == "RAW":
            if "action_divisors" in self._buffers:
                raise ValueError("RAW policy unexpectedly contains a feature transform")
            return actions
        expected = torch.tensor(self.input_profile.action_divisors, dtype=torch.float32,
                                device=self.action_divisors.device)
        if self.action_divisors.requires_grad or not torch.equal(self.action_divisors, expected):
            raise ValueError("Policy input divisor buffer changed")
        return actions / self.action_divisors

    def forward(self, observation: Observation, *,
                capture_inputs: Callable[[DecisionInputs], None] | None = None) -> tuple[torch.Tensor, torch.Tensor]:
        source_actions = np.array(observation.action_features, copy=True)
        actions = torch.as_tensor(source_actions, dtype=torch.float32)
        source_state = np.array(observation.state_features, copy=True)
        state = torch.as_tensor(source_state, dtype=torch.float32).flatten()
        mask = torch.as_tensor(np.array(observation.action_mask, copy=True), dtype=torch.bool)
        action_ids = observation.action_ids
        if (actions.ndim != 2 or mask.shape != (len(actions),)
                or actions.shape[1] != self.dimensions[0] or len(state) != self.dimensions[1]
                or len(action_ids) != len(actions)):
            raise ValueError("observation feature dimensions changed")
        if not torch.isfinite(actions).all() or not torch.isfinite(state).all():
            raise ValueError("nonfinite policy observation")
        if len(mask) == 0 or not bool(mask[0]) or observation.action_ids[0] != "STOP":
            raise ValueError("STOP must remain action zero and available")
        actor_actions = self.actor_inputs(actions)
        logits = self.actor(torch.cat((actor_actions, state.expand(len(actions), -1)), dim=1)).squeeze(-1)
        logits, value = logits.masked_fill(~mask, -torch.inf), self.value(state).squeeze(-1)
        if capture_inputs is not None:
            capture_inputs(DecisionInputs(_decision_array(source_actions), _decision_array(source_state),
                _decision_array(mask), tuple(action_ids), _decision_array(actions),
                _decision_array(state), _decision_array(actor_actions)))
        return logits, value


def policy_hash(policy_or_state: nn.Module | Mapping[str, torch.Tensor]) -> str:
    state = policy_or_state.state_dict() if isinstance(policy_or_state, nn.Module) else policy_or_state
    digest = hashlib.sha256()
    for name, tensor in sorted(state.items()):
        array = tensor.detach().cpu().contiguous().numpy()
        digest.update(name.encode())
        digest.update(str(array.dtype).encode())
        digest.update(str(array.shape).encode())
        digest.update(array.tobytes())
    return "sha256:" + digest.hexdigest()


def trainable_parameter_hash(policy: nn.Module) -> str:
    """Compare paired initialization tensors, not behavioral policy identity."""
    return policy_hash(dict(policy.named_parameters()))


def checkpoint_input_profile(state: Mapping[str, Any], *, expected_input_profile: str | None = None):
    """Validate registry metadata and every saved policy buffer before loading.

    Legacy checkpoints without profile metadata are identity-only. A coherent
    tensor checksum does not authorize arbitrary divisors or schema changes.
    """
    dimensions = state["dimensions"]
    metadata = state.get("input_profile")
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Checkpoint input profile metadata must be a registry record")
    profile_id = "RAW" if metadata is None else metadata.get("profile_id")
    profile = policy_input_profile(profile_id, action_features=dimensions[0], state_features=dimensions[1])
    if expected_input_profile is not None and profile_id != expected_input_profile:
        raise ValueError("Checkpoint policy input profile differs from requested profile")
    if metadata is None:
        if state.get("input_profile_hash") is not None:
            raise ValueError("Checkpoint input profile metadata is incomplete")
    elif metadata != profile.to_dict() or state.get("input_profile_hash") != profile.fingerprint:
        raise ValueError("Checkpoint input profile metadata differs from immutable registry")
    for key in ("policy", "selected_policy"):
        if key not in state:
            continue
        weights = state[key]
        buffer = weights.get("action_divisors")
        if profile_id == "RAW":
            if "action_divisors" in weights:
                raise ValueError("RAW checkpoint contains a divisor buffer")
        elif (not isinstance(buffer, torch.Tensor) or buffer.dtype != torch.float32
              or buffer.requires_grad or not torch.equal(buffer.cpu(), torch.tensor(profile.action_divisors, dtype=torch.float32))):
            raise ValueError("Checkpoint input divisor buffer differs from registered profile")
    return profile


def _validate_simulator_profile(simulator: Simulator, profile_id: str,
                                observation: Observation | None = None) -> dict[str, Any] | None:
    from .native_axis_accounting import _RecordedAxisSimulator
    from .native_axis_simulation import AxisColumnNativeSimulator
    from .native_axis_policy_schema import axis_observation_contract
    raw_axis = simulator
    if type(simulator) is _RecordedAxisSimulator:
        simulator.assert_model_frozen()
        if simulator._owner.input_profile.profile_id != profile_id:
            raise ValueError("Axis accounting policy profile differs from requested RAW/FEATURE_UNITS profile")
        raw_axis = simulator._raw
    if type(raw_axis) is AxisColumnNativeSimulator:
        if observation is None:
            if profile_id == "RAW":
                return None  # Preserve the pre-existing identity-only query.
            raise ValueError("FEATURE_UNITS requires an actual native axis observation supplied explicitly")
        policy_input_profile(profile_id)  # Only immutable registered profiles.
        return axis_observation_contract(raw_axis, observation)
    if profile_id == "RAW":
        return
    from .native_simulation import NATIVE_ACTION_FEATURE_NAMES, NativeSequentialSimulator
    from .procedural_learning import native_observation_schema
    if type(simulator) is not NativeSequentialSimulator:
        raise ValueError("FEATURE_UNITS requires actual native observation semantics")
    schema = native_observation_schema(simulator)
    profile = policy_input_profile(profile_id)
    if (tuple(NATIVE_ACTION_FEATURE_NAMES) != profile.action_feature_names
            or tuple(schema["action_feature_names"]) != profile.action_feature_names
            or tuple(schema["state_feature_names"]) != profile.state_feature_names):
        raise ValueError("Policy input profile native feature order or semantics changed")


def numerical_source_hashes() -> dict[str, str]:
    """Conservatively bind every headless module, including inherited geometry.

    Hashing only a simulator's class file misses imported transition helpers and
    inherited methods. GUI edits remain outside this numerical resume contract.
    """
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path(__file__).parent.glob("*.py"))}


def _partition_record(manifest: Any, expected_role: str) -> dict[str, Any]:
    role = getattr(manifest.role, "value", manifest.role)
    if role != expected_role:
        raise ValueError(f"expected {expected_role} worlds, received {role}")
    seeds = tuple(manifest.seeds)
    if not seeds or len(set(seeds)) != len(seeds) or any(type(seed) is not int or seed < 0 for seed in seeds):
        raise ValueError("world seeds must be distinct nonnegative integers")
    generator = manifest.generator
    generator_record = asdict(generator) if hasattr(generator, "__dataclass_fields__") else generator
    return {"role": role, "case_hash": manifest.case_hash, "seeds": list(seeds),
            "generator": generator_record, "partition_hash": manifest.partition_hash,
            "planning_hash": getattr(manifest, "planning_hash", None)}


def _validate_partitions(optimization: Any, selection: Any) -> dict[str, Any]:
    opt = _partition_record(optimization, "optimization")
    sel = _partition_record(selection, "selection")
    if opt["case_hash"] != sel["case_hash"] or opt["generator"] != sel["generator"]:
        raise ValueError("optimization and selection must use the same frozen case/world generator")
    if set(opt["seeds"]) & set(sel["seeds"]):
        raise ValueError("optimization and selection worlds overlap")
    return {"optimization": opt, "selection": sel}


def _assert_model(simulator: Simulator, expected: str) -> None:
    if hasattr(simulator, "assert_model_frozen"):
        simulator.assert_model_frozen()
    if simulator.decision_model_hash != expected:
        raise ValueError("decision model changed during optimization; start a new experiment")


def _assert_partition_binding(simulator: Simulator, manifest: Any) -> None:
    if getattr(simulator, "case_hash", None) != manifest.case_hash:
        raise ValueError("world partition case differs from actual simulator case")
    if getattr(simulator, "world_generator_fingerprint", None) != manifest.generator.fingerprint:
        raise ValueError("world partition generator differs from actual simulator sampler")


def load_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("WEIGHT_LINEAGE_UNVERIFIED", "load_policy")


def clone_checkpoint_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("WEIGHT_LINEAGE_UNVERIFIED", "load_policy")


def rollout_policy(policy: MaskedPatientPolicy | None, simulator: Simulator, *, seed: int,
                   max_steps: int = 64, expected_model_hash: str | None = None,
                   interrupt: Callable[[], bool] | None = None,
                   decision_observer: DecisionObserver | None = None,
                   decision_context: DecisionContext = DecisionContext()) -> PolicyRollout:
    """Deterministic replay; ``None`` is the explicit immediate-STOP baseline.

    This does not independently certify geometry or grant an evaluation role.
    Callers must retain the role of their world manifest in the saved evaluator.
    """
    if max_steps < 1:
        raise ValueError("max_steps must be positive")
    expected = expected_model_hash or simulator.decision_model_hash
    observation = simulator.reset(seed)
    _assert_model(simulator, expected)
    actions: list[str] = []
    total = 0.0
    for step in range(max_steps):
        if interrupt is not None and interrupt():
            raise RolloutInterrupted(len(actions))
        with torch.no_grad():
            if decision_observer is None:
                action = 0 if policy is None or step == max_steps - 1 else int(policy(observation)[0].argmax())
            elif policy is None or step == max_steps - 1:
                action = 0
                inputs = _unevaluated_inputs(observation)
                logits, value = None, None
                rule = "stop_baseline" if policy is None else "forced_stop"
                forced_reason = None if policy is None else "episode_step_limit"
            else:
                captured: list[DecisionInputs] = []
                logits, value = policy(observation, capture_inputs=captured.append)
                action = int(logits.argmax())
                inputs = captured[0]
                rule, forced_reason = "deterministic_argmax", None
        actions.append(observation.action_ids[action])
        if decision_observer is not None:
            if actions[-1] != inputs.action_ids[action]:
                raise ValueError("Observation action IDs changed during decision recording")
            _emit_decision(decision_observer, inputs, logits, value, context=decision_context,
                seed=seed, step=step, action=action, rule=rule, forced_reason=forced_reason)
        result = simulator.step(action)
        _assert_model(simulator, expected)
        if not math.isfinite(float(result.reward)):
            raise ValueError("nonfinite simulator reward")
        total += float(result.reward)
        observation = result.observation
        if result.terminated:
            return PolicyRollout(tuple(actions), total, len(actions),
                                 "STOP" if action == 0 else "environment_terminal", simulator.metrics())
    raise ValueError("simulator did not terminate after STOP")


def train_patient_policy(*args: Any, **kwargs: Any) -> NoReturn:
    raise DataPolicyError("RECORDED_EXPERIENCE_REQUIRED", "train_patient_policy")
