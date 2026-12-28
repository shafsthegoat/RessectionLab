"""Debrief instrumentation of the sub-cell removal field: tissue swept and removed per action.

Analysis only. It wraps ``surgical_cusa_v4.apply`` for one in-process engine
and reads state before and after each CUSA substep; it never writes engine
state (the replay check of a run proves this: every recorded state id
reproduces without the wrapper). Never read by the operator's decisions.

Per action it records, in mm3:

* ``sweptMm3``: fragmentable tissue still present within the tip radius plus
  0.5 mm of each substep's tip segment (sub-samples of the field's grid,
  counted once per action), the definition of docs/cusa-contact-model.md;
* ``removedMm3``: what the field carved; ``removedOutsideTipMm3``: the part of
  it farther than the 1.5 mm tip radius from the segment (inside the
  fragmentation margin); ``removedOutsideMarginMm3``: farther than tip plus
  margin (zero by construction of the law; recorded as a check).

Swept tissue is read from the field's own read-only substep plan
(``surgical_removal_field.plan``: present sub-samples of fragmentable tissue and
their distances to the tip segment in millimetres).
"""
from __future__ import annotations

import numpy as np


class RemovalDebrief:
    def __init__(self, engine):
        from resectionlab import surgical_cusa_v4 as v4
        from resectionlab import surgical_removal_field as rf
        self.engine, self.v4, self.rf = engine, v4, rf
        field = rf.state(engine)
        self.n = field['declaration']['subSamplesPerAxis']
        self.margin = float(field['declaration']['fragmentationMarginMm'])
        self.unit = rf.sub_volume_mm3(engine)
        self.totals = {'sweptMm3': 0., 'removedMm3': 0., 'removedOutsideTipMm3': 0., 'removedOutsideMarginMm3': 0.,
                       'activeSubsteps': 0}
        self.last = None
        self._swept = None
        self._row = None
        original = v4.apply
        self._original = original

        def apply(engine_, cells, dt, params, *, position=None, active=True, key=None):
            # engine.step may run on a working copy of the engine: match by scene, read the copy.
            if engine_.scene is not self.engine.scene or self._swept is None:
                return original(engine_, cells, dt, params, position=position, active=active, key=key)
            try:
                previous = np.asarray(engine_.state['slots'][key]['position'], dtype=float)
                self._sweep(engine_, previous, np.asarray(position, dtype=float))
            except Exception as error:  # Analysis must never change the run; record and continue.
                self._row['errors'] = self._row.get('errors', 0) + 1
                self._row['error'] = repr(error)[:160]
            events = original(engine_, cells, dt, params, position=position, active=active, key=key)
            self._carved(engine_, events)
            return events
        v4.apply = apply

    def _sweep(self, engine, start, end):
        # The field's own read-only substep plan: present sub-samples of fragmentable tissue near the segment.
        planned = self.rf.plan(engine, start, end)
        if not planned.sources.size:
            return
        radius = self.v4.TIP_RADIUS_MM + .5
        inside = planned.masks & (planned.distance <= radius * radius)
        rows, columns = np.nonzero(inside)
        self._swept.update((planned.sources[rows] * self.n ** 3 + columns).tolist())

    def _carved(self, engine, events):
        contact = next((e for e in events if e.get('kind') == 'cusa_contact'), None)
        if contact is None:
            return
        self._row['activeSubsteps'] += 1
        carved = float((contact.get(self.rf.PROPERTY) or {}).get('carvedMm3', 0.))
        if carved <= 0.:
            return
        last = engine.__dict__.get('_removal_field_last')
        self._row['removedMm3'] += carved
        if last is not None and len(last['distanceSquared']):
            d = np.sqrt(np.asarray(last['distanceSquared'], dtype=float))
            radius = self.v4.TIP_RADIUS_MM
            self._row['removedOutsideTipMm3'] += float((d > radius + 1e-12).sum()) * self.unit
            self._row['removedOutsideMarginMm3'] += float((d > radius + self.margin + 1e-12).sum()) * self.unit

    def begin_action(self):
        self._swept = set()
        self._row = {'sweptMm3': 0., 'removedMm3': 0., 'removedOutsideTipMm3': 0., 'removedOutsideMarginMm3': 0.,
                     'activeSubsteps': 0}

    def end_action(self):
        row, self._row = self._row, None
        row['sweptMm3'] = len(self._swept) * self.unit
        self._swept = None
        for key in self.totals:
            self.totals[key] += row[key]
        self.last = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()} if (
            row['activeSubsteps'] or row['sweptMm3']) else None
        return row
