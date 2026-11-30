"""Verify a saved walkthrough receipt through two independent desktop bridge sessions."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from rehearse_glioma_walkthrough import dump, file_hash
from resectionlab.core import semantic_digest
from resectionlab.desktop_bridge import BridgeSession, _Request


def _verify_chain(engine, view, snapshot, witness):
    branch, cursor, terminal = witness['branchId'], witness['position'], witness['finalId']
    parent = witness['parent']
    history = engine.history
    if (view['caseHash'] != witness['caseHash'] or view['branchId'] != branch or view['position'] != cursor
            or view['view']['stateId'] != terminal or view['practiceEpisode']['episodeId'] != branch
            or engine.state_id != terminal or len(history) != cursor or len(view['timeline']) != cursor
            or engine.snapshot() != snapshot):
        raise ValueError('Published branch, cursor, terminal identity or native snapshot differs from the receipt')
    origin = view['practiceEpisode']['parent']
    if any(origin[k] != parent[k] for k in ('branchId', 'position', 'stateId')):
        raise ValueError('Reopened practice origin differs from the receipt')
    if not 0 <= parent['position'] <= cursor or len(witness['actions']) != cursor - parent['position']:
        raise ValueError('Operation receipt does not cover the claimed action interval')
    intact = history[0]['stateBefore'] if history else terminal
    origin_id = history[parent['position'] - 1]['stateAfter'] if parent['position'] else intact
    if origin_id != parent['stateId']:
        raise ValueError('Authoritative action chain differs at the saved origin')
    previous = intact
    for index, (row, action, boundary) in enumerate(zip(history, snapshot['actions'], view['timeline'], strict=True), 1):
        if (row['action'] != action or row['stateBefore'] != previous
                or any(boundary[k] != row[k] for k in ('stateBefore', 'stateAfter'))):
            raise ValueError(f'Archived action or state chain differs at boundary {index}')
        if index > parent['position']:
            expected = witness['actions'][index - parent['position'] - 1]
            if expected['index'] != index or any(row[k] != expected[k] for k in
                    ('stateBefore', 'stateAfter', 'action', 'events', 'status', 'completedFraction')):
                raise ValueError(f'Operation receipt differs from authoritative history at boundary {index}')
        previous = row['stateAfter']
    if previous != terminal:
        raise ValueError('Authoritative action chain differs at the terminal state')
    return semantic_digest(history)


def _reopen(phase, package, cache_root, receipt_sha):
    receipt = package.with_suffix('.json').read_bytes()
    if hashlib.sha256(receipt).hexdigest() != receipt_sha:
        raise ValueError('Checkpoint receipt changed during verification')
    witness = json.loads(receipt)
    del receipt
    if witness['schema'] != 'resectionlab.glioma-walkthrough-history.v1' or file_hash(package) != witness['sha256']:
        raise ValueError('Checkpoint package SHA-256 or walkthrough receipt schema differs')
    if (phase == 'cold' and (cache_root.exists() or cache_root.is_symlink())
            or phase == 'warm' and not (cache_root / 'verified').is_dir()):
        raise ValueError(f'Unexpected verified cache state before {phase} reopening')
    replay = []

    def progress(_fraction, _message, detail=None):
        if isinstance(detail, dict) and 'replayVerified' in detail:
            replay.append((detail['replayVerified'], detail['replayTotal']))

    with TemporaryDirectory() as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        bridge.surgical_cache_root = cache_root  # Development bridge sessions otherwise use a shared default.
        start = perf_counter()
        loaded = bridge.execute('loadCase', {'path': str(package)}, _Request('reopen-load'), progress)
        loaded_at = perf_counter()
        view = bridge.execute('surgicalRehearsal', {'caseHash': loaded['caseHash'], 'command': 'inspect',
                              'practiceHistory': 'selected'}, _Request('reopen-inspect'), progress)
        opened_at = perf_counter()
        cache = bridge.surgical_replay_cache.verified_cache
        if cache is None or cache.directory.resolve() != cache_root / 'verified':
            raise ValueError('Desktop bridge used an unexpected verified cache')
        stats = cache.statistics
        count = witness['position']
        if phase == 'cold':
            admitted = bool(stats['misses'] >= 1 and stats['publications'] == 1 and replay
                            and replay[0] == (0, count) and replay[-1] == (count, count))
        else:
            admitted = stats['hits'] >= 1 and not stats['misses'] and not stats['publications'] and not replay
        _, engine, record, *_ = bridge.surgical_sessions[loaded['caseHash']]
        digest = _verify_chain(engine, view, record['branches'][view['branchId']], witness)
        if file_hash(package) != witness['sha256']:
            raise ValueError('Checkpoint package changed during reopening')
        return {'phase': phase, 'verifiedAdmission': admitted, 'pid': os.getpid(),
                'caseHash': loaded['caseHash'], 'stage': witness['stage'],
                'packageSha256': witness['sha256'], 'branchId': view['branchId'], 'position': view['position'],
                'terminalStateId': engine.state_id, 'authoritativeHistorySha256': digest,
                'verifiedCacheDirectory': str(cache.directory), 'cache': stats, 'publicationDetail': cache.last_skip,
                'canonicalReplayFirst': replay[0] if replay else None, 'canonicalReplayLast': replay[-1] if replay else None,
                'loadCaseSeconds': loaded_at - start, 'surgicalInspectSeconds': opened_at - loaded_at,
                'loadAndInspectSeconds': opened_at - start, 'evidenceCheckSeconds': perf_counter() - opened_at}


def verify_reopening(package, output):
    package = Path(package).resolve(strict=True)
    receipt_sha = file_hash(package.with_suffix('.json'))
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = output / 'reopen.json'
    phases = []
    evidence = {'schema': 'resectionlab.host-reopen.v1', 'package': str(package), 'receiptSha256': receipt_sha,
                'timingScope': 'Fresh Python desktop bridge processes. Timings cover saved-case reopening.',
                'status': 'incomplete', 'phases': phases}
    dump(report, evidence)
    for phase in ('cold', 'warm'):
        start = perf_counter()
        try:
            worker = subprocess.run([sys.executable, str(Path(__file__).resolve()), phase, str(package),
                                     str(output / 'cache'), receipt_sha], check=True, text=True, stdout=subprocess.PIPE)
            result = json.loads(worker.stdout)
            result['processWallSeconds'] = perf_counter() - start
            phases.append(result)
            if not result['verifiedAdmission']:
                raise ValueError(f'{phase} reopening failed its replay and signed cache checks')
            if phase == 'warm':
                if phases[0]['authoritativeHistorySha256'] != result['authoritativeHistorySha256']:
                    raise ValueError('Cold and warm authoritative histories differ')
                evidence['status'] = 'verified'
        except (ValueError, subprocess.CalledProcessError) as error:
            evidence.update(status='failed', failedPhase=phase, error=str(error))
            raise
        finally:
            dump(report, evidence)
    return report


if __name__ == '__main__':
    phase, package, root, digest = sys.argv[1:]
    if phase not in ('cold', 'warm'):
        raise ValueError('Expected cold or warm worker')
    print(json.dumps(_reopen(phase, Path(package), Path(root), digest), allow_nan=False))
