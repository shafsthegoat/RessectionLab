"""How soon a requested tool is answered and seen: each Bring key or tray button, from the operator's event.

Two clocks. The answer: the first painted page on which a hand card says what the engine decided (the tool is arriving, the new tool is in
the hand, or why not). The tool: the input's own response in the meter, a completed frame with the tip in the picture.
"""
import json
import sys
from pathlib import Path

from . import native_session_budget as budget

WINDOW_MS = 8000.
PRESS_MS = 250.    # a click comes this long after the press it belongs to, at most


def answered(before, hands):
    """The hand whose card newly carries an engine decision, and which one; None while it only says that something was asked."""
    for name, hand in hands.items():
        old = (before or {}).get(name) or {}
        if (hand.get('progress') or '').endswith('arriving…') and not (old.get('progress') or '').endswith('arriving…'):
            return name, 'arriving'
        if hand.get('stopped') and hand['stopped'] != old.get('stopped'):
            return name, 'refused'
        if hand.get('tool') and old.get('tool') and hand['tool'] != old['tool']:
            return name, 'exchanged'
    return None


def arrivals(trace):
    """One row per request that reached the engine. A request without an answer in time keeps ``answerMs`` None."""
    asks, answers = trace.get('asks') or [], trace.get('answers') or []
    rows = []
    for i, ask in enumerate(asks):
        # The meter's own row of a tray exchange starts at the press; both clocks run from there.
        seen = next((r for r in reversed(trace['inputs']) if r['inputAt'] == ask['at'] or
                     r.get('kind') == ask['kind'] == 'exchange' and ask['at'] - PRESS_MS <= r['inputAt'] < ask['at']), None)
        if seen:
            ask = {**ask, 'at': seen['inputAt']}
        until = min(ask['at'] + WINDOW_MS, asks[i+1]['at'] if i+1 < len(asks) else float('inf'))
        row = dict(at=ask['at'], kind=ask['kind'], tool=ask.get('tool'), answer=None, answerMs=None, ringMs=None, refusedMs=None, toolMs=None)
        before = next((a['hands'] for a in reversed(answers) if a['at'] < ask['at']), None)
        for answer in answers:
            if not ask['at'] <= answer['at'] < until:
                continue
            found = answered(before, answer['hands'])
            if found and row['answer'] is None:
                row.update(slot=found[0], answer=found[1], answerMs=answer['at'] - ask['at'])
            if found and found[1] == 'refused' and row['refusedMs'] is None:
                row['refusedMs'] = answer['at'] - ask['at']
            if row['ringMs'] is None and any(h.get('ring') for h in answer['hands'].values()):
                row['ringMs'] = answer['at'] - ask['at']
            before = answer['hands']
        if seen and budget.finite(seen.get('ms')):
            row['toolMs'] = seen['ms']
        rows.append(row)
    return rows


def summary(rows):
    def of(name, of_rows):
        values = [r[name] for r in of_rows if r[name] is not None]
        return dict(n=len(values), mean=sum(values)/len(values) if values else None, p95=budget.rank(values, .95))
    came = [r for r in rows if r['refusedMs'] is None]
    return dict(requests=len(rows), unanswered=sum(r['answer'] is None for r in rows), refused=len(rows) - len(came),
                answerMs=of('answerMs', rows), ringMs=of('ringMs', came), toolMs=of('toolMs', came), rows=rows)


if __name__ == '__main__':
    for path in sys.argv[1:]:
        result = summary(arrivals(budget.read_trace(Path(path), full_ticks=True)))
        print(Path(path).name, json.dumps({k: v for k, v in result.items() if k != 'rows'}))
        for row in result['rows']:
            print('  ', {k: round(v, 1) if isinstance(v, float) else v for k, v in row.items()})
