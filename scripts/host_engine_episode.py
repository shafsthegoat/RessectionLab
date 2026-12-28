"""An in-process host episode over a SurgicalEngine with the desktop episode interface.

The desktop bridge's practice step is ``engine.step(action)``. This adapter
submits the same table-frame actions to an engine directly, so a driver stage
can be developed or tested on a clone without a bridge process. Saved files
and the reopen checks still come from the desktop bridge.
"""
from __future__ import annotations

import numpy as np


class EngineEpisode:
    """The DesktopEpisode surface the host operator uses: scene, view, step, command, save, rows."""

    def __init__(self, engine, *, case_hash='sha256:' + '0' * 64, phase='treatment', rows=None):
        from host_rehearsal_frame import TableFrame, TableScene, _lists
        self.engine = engine
        self.case_hash = case_hash
        self.phase = phase
        self.rows = list(rows or [])
        self.attempts = list(self.rows)
        self.resume = None
        self.saved = {}
        self.frame = TableFrame(engine.scene)
        self.scene = TableScene(engine.scene, self.frame)
        self._lists = _lists
        self._view = None
        self._raw = None

    @property
    def raw_view(self):
        if self._raw is None:
            self._raw = self.engine.view(include_history=False)
        return self._raw

    @property
    def view(self):
        if self._view is None:
            self._view = self._lists(self.frame.table(self.raw_view))
        return self._view

    @property
    def last(self):
        return {'position': len(self.engine.actions), 'view': self.view}

    def step(self, label, action, *, allowed_partial=()):
        before = self.engine.state_id
        request = self.frame.ras_action(action)
        outcome = self.engine.step(request)
        self._view = self._raw = None
        row = {'index': len(self.engine.actions), 'phase': self.phase, 'label': label, 'action': request,
               'status': outcome['status'], 'reason': outcome.get('reason'), 'stateBefore': before,
               'stateAfter': self.engine.state_id, 'events': outcome['events'],
               'completedFraction': outcome['completedFraction'],
               'elapsedSeconds': self.engine.state['elapsedSeconds']}
        self.attempts.append(row)
        if outcome['status'] == 'rejected':
            raise ValueError(f"{label}: {outcome['reason']}")
        if self.engine.actions[-1] != request:
            row['requestedAction'], row['action'] = request, self.engine.actions[-1]
        self.rows.append(row)
        if outcome['status'] == 'partial' and (outcome.get('reasonCode') or outcome['reason']) not in allowed_partial:
            raise ValueError(f"{label}: unexpected partial: {outcome['reason']}")
        return self._lists(self.frame.table(outcome))

    def command(self, name, **arguments):
        if name != 'preview':
            raise ValueError('Only preview is available in the in-process episode')
        result = self.engine.preview(self.frame.ras_action(arguments['action']), include_view=False)
        return self._lists(self.frame.table(result))

    def save(self, name):
        self.saved[name] = self.engine.clone()


def table_episode(engine, **kwargs):
    """An EngineEpisode already in the table frame (it is its own table adapter)."""
    episode = EngineEpisode(engine, **kwargs)
    return episode


def accepted_state_ids(episode):
    return [row['stateAfter'] for row in episode.rows]


def removal(engine):
    """Removed volume by tissue class, from the full (debrief) state."""
    scene = engine.scene
    labels = scene.labels.ravel()
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    by = {}
    for region in scene.regions:
        count = int(np.count_nonzero(labels[removed] == region['id'])) if len(removed) else 0
        if count:
            by[region['name']] = count * scene.voxel_mm3
    return by
