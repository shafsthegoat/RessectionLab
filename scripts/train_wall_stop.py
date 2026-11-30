#!/usr/bin/env python3
"""Bounded wall-sector continue/stop skill experiment (generated anatomy, operator observations only).

  declare  write the frozen experiment declaration once, before any training
  run      --mode smoke: one seed, tiny budgets, proves the pipeline end to end
           --mode full:  the declared three-seed run (the lead schedules it as the single heavy job)

Run heavy modes through the machine-wide lock, for example:

  .venv/bin/python scripts/dev_job.py run --name wall-stop-full --kind replay --wait -- \\
      .venv/bin/python scripts/train_wall_stop.py run --mode full \\
      --declaration manifests/experiments/wall-stop-skill-v1.json --output testcases/outputs/wall-stop-skill-v1

The learner reuses the sequential milestone's Selector (32-unit candidate
actor and value critic, masked categorical, episodic actor-critic). Features
are operator-only (surgical_wall_stop_task.WallStopEnv.features). Privileged
baselines (one-step oracle, beam search) execute macros in forks and read the
true reward; they are labelled upper bounds, never comparators for a claim.
Torch is used from .venv; stable-baselines3 is not used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import torch  # noqa: E402
from torch import nn  # noqa: E402

from resectionlab import surgical_wall_stop_task as task  # noqa: E402

SEEDS = (17, 43, 71)
SOURCE_FILES = ('src/resectionlab/surgical_wall_stop_task.py', 'src/resectionlab/surgical_operator_env.py',
                'src/resectionlab/surgical_action_contract.py', 'src/resectionlab/surgical_rl_env.py',
                'src/resectionlab/surgical_rl_rewards.py', 'src/resectionlab/surgical_functional_mapping.py',
                'scripts/train_wall_stop.py')
BUDGETS = {
    'full': {'seeds': list(SEEDS), 'epochs': 6, 'trainParents': list(task.SPLIT['train']), 'truthsPerTrainParent': 1,
             'validationParents': list(task.SPLIT['validation']), 'truthsPerValidationParent': 2,
             'heldoutParents': list(task.SPLIT['heldout']), 'truthsPerHeldoutParent': 2,
             'beam': {'depth': 2, 'width': 2}, 'maxWallSeconds': 3 * 3600, 'maxPrimitiveTransitions': 400_000,
             'leakagePairs': 16},
    'smoke': {'seeds': [17], 'epochs': 1, 'trainParents': [0, 1], 'truthsPerTrainParent': 1,
              'validationParents': [32], 'truthsPerValidationParent': 1,
              'heldoutParents': [40], 'truthsPerHeldoutParent': 1,
              'beam': {'depth': 2, 'width': 2}, 'maxWallSeconds': 300, 'maxPrimitiveTransitions': 20_000,
              'leakagePairs': 1},
}
NEGATIVE_RESULT = [
    'Mean held-out paired difference (learned minus scripted 3 mm band) in total revision-2 reward is <= 0, or its '
    'paired bootstrap 95% interval (2,000 resamples, seed 0) includes 0.',
    'The learned selector beats the scripted rule (seed-mean paired difference > 0) in fewer than 2 of 3 seeds.',
    'Learned mean tract-membership removal (intratumoural included) exceeds the scripted rule: any reward gain is '
    'then reported as bought with tract harm, not as a safer stopping skill.',
    'Learned constraint-failure (damage budget) rate exceeds the scripted rule.',
    'controller_leakage reports a leak for any selected checkpoint on the declared counterfactual pairs: the run is '
    'invalid, not merely negative.',
    'No parameter sweep, no best-seed selection; checkpoints are selected on validation only and held-out truths '
    'never select anything.']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True, allow_nan=False))


class Selector(nn.Module):
    """Architecture of scripts/run_sequential_milestone.py Selector on the wall-stop operator features."""

    def __init__(self):
        super().__init__()
        self.actor = nn.Sequential(nn.Linear(task.FEATURE_COUNT, 32), nn.Tanh(), nn.Linear(32, 1))
        self.critic = nn.Sequential(nn.Linear(task.FEATURE_COUNT, 32), nn.Tanh(), nn.Linear(32, 1))

    def select(self, features, mask, stochastic=False):
        x = torch.as_tensor(features); logits = self.actor(x).squeeze(-1)
        logits = logits.masked_fill(~torch.as_tensor(mask), -1.e9)
        distribution = torch.distributions.Categorical(logits=logits)
        index = distribution.sample() if stochastic else logits.argmax()
        value = self.critic(x.mean(dim=0)).squeeze()
        return int(index), dict(logprob=distribution.log_prob(index), entropy=distribution.entropy(), value=value)


def learned_policy(model):
    def policy(env):
        with torch.no_grad():
            return model.select(env.features(), env.mask())[0]
    return policy


class Meter:
    def __init__(self, budget):
        self.started = time.monotonic(); self.budget = budget; self.primitives = 0; self.engine_seconds = 0.

    def charge(self, env, seconds):
        self.primitives += sum(h['primitives'] for h in env.history); self.engine_seconds += seconds

    def exhausted(self):
        return (time.monotonic() - self.started >= self.budget['maxWallSeconds'] or
                self.primitives >= self.budget['maxPrimitiveTransitions'])


def episode(parent, policy, truth_seed, meter, *, gradient=None):
    env = task.make_env(parent)
    started = time.perf_counter()
    env.reset(truth_seed)
    samples = []
    while not env.done:
        if gradient is not None:
            index, record = gradient.select(env.features(), env.mask(), stochastic=True)
            samples.append(record)
        else:
            index = policy(env)
        _, reward, _, _ = env.step(index)
        if gradient is not None:
            samples[-1]['reward'] = reward
    seconds = time.perf_counter() - started
    meter.charge(env, seconds)
    row = {'parent': parent, 'truthSeed': truth_seed, **env.evaluation(),
           'macros': [h['macro'] for h in env.history], 'primitives': sum(h['primitives'] for h in env.history),
           'wallSeconds': seconds}
    return row, samples


def update(model, optimizer, samples):
    returns, value = [], 0.
    for sample in reversed(samples):
        value = sample['reward'] + value; returns.append(value)
    terms = []
    for sample, target in zip(samples, reversed(returns)):
        target = torch.as_tensor(target, dtype=torch.float32)
        advantage = target - sample['value']
        terms.append(-sample['logprob'] * advantage.detach() + .5 * nn.functional.smooth_l1_loss(sample['value'], target)
                     - .02 * sample['entropy'])
    if terms:
        optimizer.zero_grad(); loss = torch.stack(terms).mean(); loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.); optimizer.step()
        return float(loss)
    return None


def truths(split, parent, count):
    return [task.TRUTH_SEED_BASE[split] + parent * 10 + j for j in range(count)]


def declaration_record():
    return {**task.declaration(), 'budgets': BUDGETS, 'negativeResultCriteria': NEGATIVE_RESULT,
            'learner': {'architecture': 'Selector: candidate actor F->32->1 tanh, critic F->32->1 on mean features',
                        'features': task.FEATURE_COUNT, 'optimizer': 'Adam lr 0.003', 'entropyWeight': .02,
                        'valueLoss': 'smooth L1 x 0.5', 'gradientClip': 1., 'discount': 1., 'warmStart': None},
            'baselines': {'scripted-band': 'operator features; 3 mm band (host_staged_operation STOP_BAND_MM)',
                          'observation-greedy': 'operator features; probe before advancing near the estimated tract',
                          'privileged-oracle': 'PRIVILEGED one-step fork on the true reward (upper bound)',
                          'privileged-beam': 'PRIVILEGED beam search over forks (upper bound)'},
            'selection': 'Validation mean total reward; ties by fewer constraint failures; held-out never selects.',
            'primaryComparison': 'learned (each seed) minus scripted-band, paired by held-out (parent, truth seed)',
            'sourceSha256': {path: sha(ROOT / path) for path in SOURCE_FILES if path != 'scripts/train_wall_stop.py'}}


def declare(path):
    path = Path(path)
    if path.exists():
        raise SystemExit('Declaration already frozen: ' + str(path))
    save(path, declaration_record())
    print(path)


def frozen(path):
    record = json.loads(Path(path).read_text())
    current = declaration_record()
    differing = sorted(k for k in set(record) | set(current) if record.get(k) != current.get(k))
    if differing:
        raise SystemExit('Frozen declaration differs from the current code or budgets: ' + ', '.join(differing))
    return record


def evaluate_methods(parents, count, split, meter, models, budget):
    beam = budget['beam']
    methods = {'scripted-band': task.scripted_band, 'observation-greedy': task.observation_greedy,
               'privileged-oracle': task.privileged_oracle,
               'privileged-beam': lambda env: task.privileged_beam(env, depth=beam['depth'], width=beam['width'])}
    methods.update({f'learned-{seed}': learned_policy(model) for seed, model in models.items()})
    rows = []
    for parent in parents:
        for truth in truths(split, parent, count):
            for name, policy in methods.items():
                if meter.exhausted():
                    return rows, True
                row, _ = episode(parent, policy, truth, meter)
                rows.append({'method': name, **row})
    return rows, False


def run(mode, declaration, output):
    budget = BUDGETS[mode]
    record = frozen(declaration) if mode == 'full' else declaration_record()
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise SystemExit('Choose a new output directory')
    meter = Meter(budget); models = {}; log = []
    for seed in budget['seeds']:
        torch.manual_seed(seed); rng = np.random.default_rng(seed)
        model = Selector(); optimizer = torch.optim.Adam(model.parameters(), lr=.003)
        best, updates, selected = None, 0, None
        output.mkdir(parents=True, exist_ok=True)
        torch.save(model.state_dict(), output / f'seed-{seed}-initial.pt')
        for epoch in range(budget['epochs']):
            for parent in rng.permutation(budget['trainParents']):
                for truth in range(budget['truthsPerTrainParent']):
                    if meter.exhausted():
                        break
                    truth_seed = task.TRUTH_SEED_BASE['train'] + (seed * 100 + epoch) * 1000 + int(parent) * 10 + truth
                    row, samples = episode(int(parent), None, truth_seed, meter, gradient=model)
                    loss = update(model, optimizer, samples); updates += loss is not None
                    log.append({'seed': seed, 'epoch': epoch, 'parent': int(parent), 'reward': row['totalReward'],
                                'loss': loss, 'primitives': row['primitives']})
            validation = []
            for parent in budget['validationParents']:
                for truth in truths('validation', parent, budget['truthsPerValidationParent']):
                    if meter.exhausted():
                        break
                    validation.append(episode(parent, learned_policy(model), truth, meter)[0])
            score = (float(np.mean([r['totalReward'] for r in validation])) if validation else -1e9,
                     -float(np.mean([r['constraintFailure'] for r in validation])) if validation else -1e9)
            if best is None or score > best:
                best, selected = score, epoch
                torch.save(model.state_dict(), output / f'seed-{seed}-selected.pt')
            save(output / f'seed-{seed}-validation-{epoch:02d}.json', validation)
        model.load_state_dict(torch.load(output / f'seed-{seed}-selected.pt'))
        models[seed] = model
        log.append({'seed': seed, 'selectedEpoch': selected, 'validationScore': list(best), 'updates': updates})
    rows, truncated = evaluate_methods(budget['heldoutParents'], budget['truthsPerHeldoutParent'], 'heldout',
                                       meter, models, budget)
    leakage = []
    for seed, model in models.items():
        for parent in budget['heldoutParents'][:budget['leakagePairs']]:
            seeds = truths('heldout', parent, 2)
            leakage.append({'seed': seed, 'parent': parent,
                            **task.controller_leakage(task.make_env, learned_policy(model), parent, *seeds)})
    summary = {}
    for name in sorted({r['method'] for r in rows}):
        group = [r for r in rows if r['method'] == name]
        summary[name] = {key: float(np.mean([r[key] for r in group])) for key in
                         ('totalReward', 'targetRemovedMm3', 'tractMembershipRemovedMm3', 'healthyRemovedMm3',
                          'constraintFailure', 'stopped', 'primitives', 'wallSeconds')}
        summary[name]['episodes'] = len(group)
    wall = time.monotonic() - meter.started
    result = {'schema': 'resectionlab.wall-stop-run.v1', 'mode': mode, 'declaration': str(declaration),
              'declarationSha256': sha(declaration) if Path(declaration).exists() else None,
              'trainingLabel': 'smoke pipeline check; not a result' if mode == 'smoke' else 'declared run',
              'budget': budget, 'truncatedByBudget': truncated or meter.exhausted(), 'wallSeconds': wall,
              'primitiveTransitions': meter.primitives, 'engineEpisodeSeconds': meter.engine_seconds,
              'primitiveStepsPerSecond': meter.primitives / meter.engine_seconds if meter.engine_seconds else None,
              'summary': summary, 'leakage': leakage, 'log': log,
              'hardware': {'platform': platform.platform(), 'torch': torch.__version__, 'threads': torch.get_num_threads(),
                           'backend': os.environ.get('RESSECTIONLAB_NUMERICAL_BACKEND', 'auto')}}
    save(output / 'heldout-rows.json', rows)
    save(output / 'result.json', result)
    print(json.dumps({k: result[k] for k in ('mode', 'wallSeconds', 'primitiveTransitions', 'primitiveStepsPerSecond',
                                             'truncatedByBudget')}, indent=1))
    print(json.dumps(summary, indent=1))
    print(json.dumps(leakage))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    d = commands.add_parser('declare'); d.add_argument('--output', type=Path, required=True)
    r = commands.add_parser('run'); r.add_argument('--mode', choices=('smoke', 'full'), required=True)
    r.add_argument('--declaration', type=Path, required=True); r.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.command == 'declare':
        declare(args.output)
    else:
        run(args.mode, args.declaration, args.output)


if __name__ == '__main__':
    main()
