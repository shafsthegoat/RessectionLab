"""Metadata for validating motion supervision in saved public TRAIN protocols."""
import re

VERSION = 'public_nominal_motion_gap_ranking_v1'


def supervision_record(corpus_hash):
    if not isinstance(corpus_hash, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', corpus_hash):
        raise ValueError('Exact frozen public score corpus digest required')
    return {'version': VERSION, 'corpus_hash': corpus_hash, 'state_count': 29,
            'motion_states': 25, 'STOP_states': 4}
