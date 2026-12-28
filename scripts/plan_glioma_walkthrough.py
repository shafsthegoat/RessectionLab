"""Build optical chapters from the saved policy's accepted actions and source seal."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path


# A cue changes the camera after the named recorded action starts. The hand is
# resolved from that action, so swapping hands in a new policy remains valid.
# Subsequent ordinary approach/withdrawal actions retain the last field.
PHASES = {
    'inspection': ('Inspect the operative field', 55, 30, 60, 'opening'),
    'approach': ('Establish the operative approach', 49, 26, 20, 'opening'),
    'scalp': ('Scalp exposure', 50, 37, 65, 'opening'),
    'bone': ('Prepare the bone opening', 47, 31, 70, 'opening'),
    'dura': ('Dural exposure', 36, 32, 65, 'opening'),
    'treatment': ('Inspect the exposed cortex', 31, 22, 75, 'opening'),
    'closure': ('Restore the exposed layers', 53, 33, 65, 'opening'),
}
CUES = [
    ('Engage scalp edge', 'Engage the scalp edge', 18, 45, 90, 'hand'),
    ('Incise scalp', 'Scalp incision', 49, 36, -65, 'opening'),
    ('Clip the incised scalp margin', 'Scalp hemostasis', 18, 42, 70, 'hand'),
    ('Grasp scalp material', 'Scalp grasp', 23, 43, -80, 'hand'),
    ('Reflect scalp about', 'Reflect the attached scalp', 64, 35, -80, 'opening'),
    ('Release supported scalp', 'Supported scalp', 64, 35, -80, 'opening'),
    ('Retrieve the scalp retaining stay', 'Scalp stay retrieval', 48, 34, -80, 'opening'),
    ('Secure the reflected scalp', 'Support the reflected scalp', 64, 35, -80, 'opening'),
    ('Perforate local', 'Open a pilot through the bone', 25, 37, 80, 'hand'),
    ('Seat guarded foot in the actual perforation', 'Guarded cutter entry', 27, 30, 70, 'hand'),
    ('Cut the guarded circumferential kerf', 'Guarded craniotomy', 48, 31, 65, 'opening'),
    ('Return the guarded cutter through the completed kerf', 'Withdraw the guarded cutter', 52, 28, -35, 'opening'),
    ('Retire the opposite instrument clear of the bone transfer', 'Completed bone opening', 56, 30, -35, 'opening'),
    ('Grasp freed bone flap', 'Grasp the freed bone flap', 32, 38, 70, 'hand'),
    ('Carry held flap to its exterior', 'Transfer the held flap to its support', 80, 32, -80, 'opening'),
    ('Release parked bone flap', 'Parked bone flap', 80, 32, -80, 'opening'),
    ('Release replaced bone flap', 'Restored bone seat', 55, 32, -75, 'opening'),
    ('Engage dura edge', 'Position the dural scissors', 28, 36, 70, 'hand'),
    ('Engage both dural cutting edges', 'Engage both dural cutting edges', 19, 37, 70, 'hand'),
    ('Divide the dural attachment under', 'Dural incision', 37, 29, 70, 'opening'),
    ('Grasp dura material', 'Grasp the dural edge', 21, 36, -80, 'hand'),
    ('Reflect dura about', 'Reflect the grasped dura', 52, 32, -80, 'opening'),
    ('Secure the reflected dura', 'Dural retention', 47, 32, -80, 'opening'),
    ('Release supported dura', 'Supported dura', 45, 30, -75, 'opening'),
    ('Retrieve the dura retaining stay', 'Dural stay retrieval', 43, 30, -75, 'opening'),
    ('Place the counted protective cottonoid', 'Protect the operative field', 28, 23, 65, 'hand'),
    ('Map the exposed', 'Inspect functional evidence', 24, 20, 70, 'hand'),
    ('Seat the retractor', 'Support the exposed cortex', 32, 24, 70, 'hand'),
    ('Release the visible specimen attachment', 'Dissect under supported retraction', 32, 24, 70, 'opening'),
    ('Divide the exposed specimen', 'Divide the specimen attachment', 23, 27, 75, 'hand'),
    ('Grasp the detached local specimen', 'Retrieve the local specimen', 29, 26, 75, 'hand'),
    ('Transfer the specimen at the exterior', 'Specimen transfer', 47, 29, -45, 'opening'),
    ('Approximate the bipolar tips on', 'Bipolar contact', 22, 27, 65, 'hand'),
    ('Deliver local bipolar', 'Coagulate the recorded wound source', 22, 27, 65, 'hand'),
    ('Approach the planned superficial debulking', 'Debulk through the exposed corridor', 30, 21, 70, 'opening'),
    ('Irrigate the operative bed', 'Irrigate the operative bed', 27, 23, 75, 'opening'),
    ('Aspirate the visible irrigation pool', 'Clear the free fluid and debris', 27, 23, 75, 'opening'),
    ('Place the intended-retained hemostatic dressing', 'Local hemostatic dressing', 26, 23, 70, 'hand'),
    ('Retrieve the counted cottonoid', 'Cottonoid retrieval', 29, 23, 70, 'hand'),
    ('Review cavity', 'Review the cavity and field materials', 33, 21, 70, 'opening'),
    ('Return dura about', 'Return the supported dura', 47, 34, 70, 'opening'),
    ('Approximate dura margins', 'Approximate the dural margins', 33, 32, 70, 'opening'),
    ('Bring suction to the visible pilot-rim debris', 'Suction at the pilot rim', 23, 36, 75, 'hand'),
    ('Clear loose bone debris', 'Clear the bone-cutting debris', 23, 36, 75, 'hand'),
    ('Grasp parked bone flap', 'Re-grasp the parked bone', 32, 36, 75, 'hand'),
    ('Carry held flap to its original seat', 'Replace the supported flap', 80, 32, -80, 'opening'),
    ('Fix bone margins', 'Fix the replaced bone', 44, 30, 75, 'opening'),
    ('Return scalp about', 'Return the reflected scalp', 64, 35, -80, 'opening'),
    ('Regrasp supported scalp', 'Re-grasp the supported scalp', 26, 37, 75, 'hand'),
    ('Regrasp supported dura', 'Re-grasp the supported dura', 26, 34, 70, 'hand'),
    ('Regrasp temporary scalp hemostasis clip', 'Scalp clip retrieval', 24, 38, 65, 'hand'),
    ('Approximate bipolar tips on the previously clipped', 'Contact the reopened scalp source', 23, 35, 65, 'hand'),
    ('Seal the scalp stump after clip retrieval', 'Scalp hemostasis after clip retrieval', 23, 35, 65, 'hand'),
    ('Approximate scalp margins', 'Approximate the scalp layers', 43, 34, 75, 'opening'),
    ('Review fixation', 'Review closure and the final count', 55, 28, 65, 'opening'),
]


def plan(history, seconds):
    rows = history['actions']
    if not rows or len(rows) != history['position']:
        raise ValueError('A contiguous native accepted history is required.')
    chapters = []
    phase = current = None
    captions = []
    stills = set()
    holds = {}
    for zero, row in enumerate(rows):
        if zero + 1 != row['index'] or (zero and row['stateBefore'] != rows[zero - 1]['stateAfter']):
            raise ValueError('The action-state chain is discontinuous.')
        description = row['label'].replace('_', ' ')
        if row['phase'] == 'dura' and 'operativeBodies' in row:
            actual = row['operativeBodies']['dura']['cutCount']
            prior = rows[zero-1].get('operativeBodies', {}).get('dura', {}).get('cutCount', 0) if zero else 0
            if actual == prior == 0 and row['action']['operation'] == 'apply':
                description = 'Scissor contact · no dural attachment divided'
        captions.append({'stateAfter': row['stateAfter'], 'text': description})
        if row['phase'] != phase:
            phase = row['phase']
            current = PHASES[phase]
        cue = next((c[1:] for c in CUES if row['label'].startswith(c[0])), None)
        if cue:
            title, fov, tilt, azimuth, focus = cue
            if phase == 'closure' and row['label'].startswith('Retire the opposite instrument clear of the bone transfer'):
                title = 'Clear the flap replacement corridor'
            current = (title, fov, tilt, azimuth, row['action']['slot'] if focus == 'hand' else focus)
        title, fov, tilt, azimuth, focus = current
        if not chapters or title != chapters[-1]['title'] or phase != chapters[-1]['phase']:
            if chapters:
                stills.add(zero - 1)
            chapter = {'first': zero, 'last': zero, 'title': title, 'fieldMm': fov, 'angleDeg': tilt,
                       'azimuthDeg': azimuth, 'phase': phase, 'clearParked': True}
            chapter['focus' if focus == 'opening' else 'focusHand'] = focus
            if focus in ('left', 'right') and row.get('acceptedPose'):
                chapter['focusPoint'] = row['acceptedPose']['position']
                chapter['focusSourceState'] = row['stateAfter']
            chapters.append(chapter)
            stills.add(zero)
            if cue:
                holds[str(zero + 1)] = .70 if focus in ('left', 'right') else .42
        chapters[-1]['last'] = zero
        if row.get('acceptedPose') and row['action']['operation'] == 'withdraw':
            chapters[-1].setdefault('withdrawnPoses', {})[row['action']['slot']] = row['acceptedPose']
        # Include the recorded, held tissue's path so a fixed lens still fits
        # the moving grip at the *end* of a fold or rigid flap transfer.
        if row.get('acceptedPose') and row['label'].startswith(('Reflect ', 'Return scalp about', 'Return dura about', 'Carry held flap')):
            chapters[-1].setdefault('workingPoints', []).append(row['acceptedPose']['position'])
            chapters[-1]['offsetMm'] = 7 if phase != 'bone' else 3
    stills.add(len(rows) - 1)
    return {'caseHash': history['caseHash'], 'branchId': history['branchId'], 'sourceFileSha256': history['sha256'],
            'anatomyLabel': 'Generated glioma research case  /  Assigned anatomy and mechanics',
            'overviewLabel': 'Generated head with intact scalp and an external three-pad bone-flap rest',
            'requireOpaqueOverview': True, 'requirePresentation': True, 'presentationSeconds': seconds,
            'approachZoom': {'fromMm': 108}, 'chapters': chapters, 'stills': sorted(stills),
            'holdSecondsAtAction': holds, 'actions': captions,
            'phaseWeights': {'approach': 5, 'scalp': 18, 'bone': 19, 'dura': 14, 'treatment': 26, 'closure': 17, 'inspection': 1}}


def aim_treatment_shots(plan, history, pairs):
    """Aim an excerpt at its observed bed site or a named, accepted contact pose."""
    selected = plan.get('captureActions', [])
    seen = set()
    for boundary, reference in pairs:
        if boundary not in selected or boundary in seen or not 1 <= reference <= boundary:
            raise ValueError('Choose one earlier or current focal action per selected treatment shot')
        seen.add(boundary)
        shot = next(c for c in plan['chapters'] if c['first'] <= boundary-1 <= c['last'])
        if shot['phase'] != 'treatment' or sum(shot['first'] <= n-1 <= shot['last'] for n in selected) != 1:
            raise ValueError('The treatment close field needs its own optical chapter')
        row = history['actions'][reference-1]
        if row['phase'] != 'treatment' or row['status'] not in ('accepted', 'partial'):
            raise ValueError('The focal action must be a recorded treatment action')
        point = row['action'].get('bedSiteRasMm')
        origin = 'inspected field site'
        if point is None:
            if row['action']['operation'] not in ('apply', 'move'):
                raise ValueError('Choose an inspected bed site or an accepted in-field contact or movement')
            point = (row.get('acceptedPose') or {}).get('position')
            origin = 'accepted instrument tip'
        if not isinstance(point, list) or len(point) != 3 or not all(type(v) in (float, int) and math.isfinite(v) for v in point):
            raise ValueError('The recorded focal action has no finite physical location')
        # Look down the open corridor for inspection. Obliquity is useful for the
        # active shaft but can put the cortical lip in front of a deep bed site.
        inspection = history['actions'][boundary-1]['action']['operation'] in ('inspect', 'withdraw', 'assessResection')
        shot.update(focusPoint=point, focusSourceState=row['stateAfter'], focusAction=reference,
                    focusSource=origin, fieldMm=22 if inspection else 30,
                    angleDeg=0 if inspection else 15, azimuthDeg=45, clearParked=True)
        shot.pop('focus', None)
        shot.pop('focusHand', None)


def pair_microscope_sweeps(plan, history, before, after):
    """Keep both looks centred on the earlier operator-inspected bed site."""
    positions = (before, after)
    if not 1 <= before < after <= len(history['actions']):
        raise ValueError('Choose two ordered inspection boundaries in the saved history')
    if plan.get('captureActions') and not all(n in plan['captureActions'] for n in positions):
        raise ValueError('Include both inspection boundaries in the selected film actions')
    boundaries = []
    for n in positions:
        row = history['actions'][n - 1]
        point = row['action'].get('bedSiteRasMm')
        if (row['phase'] != 'treatment' or row['status'] != 'accepted'
                or row['action']['operation'] != 'inspect' or not isinstance(point, list)
                or len(point) != 3 or not all(type(v) in (float, int) and math.isfinite(v) for v in point)):
            raise ValueError('Both boundaries must be accepted treatment inspections with a public bed site')
        boundaries.append({'action': n, 'stateId': row['stateAfter']})
    plan['pairedMicroscopeSweep'] = {
        'before': boundaries[0], 'after': boundaries[1],
        'focusRasMm': history['actions'][before - 1]['action']['bedSiteRasMm'],
    }
    plan['stills'] = sorted(set(plan.get('stills', ())) | {before - 1, after - 1})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('history', type=Path, help='The episode policy JSON stored beside the .ressectionlab')
    parser.add_argument('output', type=Path)
    parser.add_argument('--seconds', type=float, default=96)
    parser.add_argument('--landmarks', type=Path, help='Optional source-specific physical camera landmarks')
    parser.add_argument('--preoperative-section', action='store_true',
                        help='Save a separate normal-UI longitudinal MRI inspection on the registered entry-to-target axis')
    parser.add_argument('--film-preoperative-section', action='store_true',
                        help='Also include the actual registered boundary-zero planning window as a static film chapter')
    parser.add_argument('--decision-actions', type=int, nargs='+',
                        help='Also save the normal assessment panel at these recorded decision boundaries')
    parser.add_argument('--window-size', type=int, nargs=2, metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--capture-actions', type=int, nargs='+', help='Film every observed microstep of these one-based actions')
    parser.add_argument('--site-focus', type=int, nargs=2, action='append', default=[],
                        metavar=('SHOT_ACTION','FOCAL_ACTION'), help='Centre the microscope on the recorded inspection site or accepted tip')
    parser.add_argument('--paired-microscope-sweep', type=int, nargs=2, metavar=('BEFORE_INSPECT', 'AFTER_INSPECT'),
                        help='Film matched opaque camera sweeps at two accepted public inspection boundaries')
    parser.add_argument('--match-before', type=Path, help='An earlier verified native review directory')
    parser.add_argument('--match-boundaries', type=int, nargs='+', default=[21,144])
    args = parser.parse_args()
    if (args.preoperative_section or args.film_preoperative_section) and not args.landmarks:
        parser.error('A registered source landmark file is required for the section')
    history = json.loads(args.history.read_text())
    result = plan(history, args.seconds)
    if args.decision_actions:
        for n in args.decision_actions:
            if not 1 <= n <= history['position'] or history['actions'][n-1]['action']['operation'] != 'assessResection':
                parser.error('Each decision boundary must be a recorded margin assessment')
        result['decisionActions'] = args.decision_actions
    if args.window_size:
        if tuple(args.window_size) not in {(1920, 1080), (1440, 900), (1050, 720)}:
            parser.error('Choose a supported film window')
        result['windowSize'] = args.window_size
    if args.capture_actions:
        selected = args.capture_actions
        if sorted(set(selected)) != selected or selected[0] < 1 or selected[-1] > history['position']:
            parser.error('Choose recorded actions in strictly increasing order')
        result['captureActions'] = selected
        result['stills'] = [n-1 for n in selected]
    if args.landmarks:
        landmarks = json.loads(args.landmarks.read_text())
        if landmarks['caseHash'] != result['caseHash']:
            raise ValueError('The field and the external support must be registered to the same case.')
        if args.preoperative_section or args.film_preoperative_section:
            result['preoperativeSection'] = {'entryRasMm': landmarks['entryCenterRasMm'],
                                             'targetRasMm': landmarks['targetRasMm']}
            if args.film_preoperative_section:
                result['filmPreoperativeSection'] = True
        if 'sourceCaseId' in landmarks and 'tumourMm3' in landmarks:
            result.update(anatomyLabel=landmarks['sourceCaseId'], requireSourceSurfaces=True,
                          overviewLabel='Acquired host head, generated tumour and assumed dura')
            if args.capture_actions:
                # Keep the opening centred between excerpts. Use the accepted action label
                # for each shot, even when the next cut skips forward within a stage.
                result.pop('approachZoom', None)
                result.pop('holdSecondsAtAction', None)
                result.pop('phaseWeights', None)
                ends = [n-1 for n in args.capture_actions]
                result['chapters'] = [
                    {'first': ends[i-1]+1 if i else 0, 'last': end, 'phase': row['phase'],
                     'title': row['label'].replace('_', ' '), 'focus': 'opening',
                     'angleDeg': 20, 'azimuthDeg': 20,
                     'fieldMm': 52 if row['phase'] == 'treatment' else 72}
                    for i, end in enumerate(ends) for row in [history['actions'][end]]
                ]
        entry, rest = landmarks['entryCenterRasMm'], landmarks['boneParkRasMm']
        for c in result['chapters']:
            if c['title'] in ('Transfer the held flap to its support', 'Parked bone flap', 'Replace the supported flap'):
                c['focusPoint'] = [(x+y)/2 for x,y in zip(entry, rest, strict=True)]
                c['offsetMm'] = 2
                c['workingPoints'] = [entry, rest, *c.get('workingPoints', [])]
                c['azimuthDeg'] = -35
                c['fieldMm'] = 66
                c['supportPair'] = [entry, rest]
    aim_treatment_shots(result, history, args.site_focus)
    if args.paired_microscope_sweep:
        pair_microscope_sweeps(result, history, *args.paired_microscope_sweep)
    if args.match_before:
        previous = json.loads((args.match_before / 'capture.json').read_text())
        if not previous['passed'] or previous['sourceCaseHash'] != result['caseHash']:
            raise ValueError('The comparison requires an earlier verified capture from the same native source.')
        result['matchBefore'] = {}
        for boundary in args.match_boundaries:
            old = next(row for row in previous['review'] if row['boundary'] == boundary)
            if old['stateId'] != history['actions'][boundary-1]['stateAfter']:
                raise ValueError('The historical camera proof has a different committed state.')
            shot = next(c for c in previous['chapters'] if c['first'] <= boundary-1 <= c['last'])
            before = (args.match_before / f'action-{boundary:03}.png').resolve(strict=True)
            result['matchBefore'][boundary] = {'stateId': old['stateId'], 'caseHash': result['caseHash'],
                'shot': {**shot, 'clearParked': False}, 'fieldMm': old['fieldMm'], 'camera': old['camera'],
                'beforeFile': os.path.relpath(before, args.output.parent.resolve()), 'beforeSha256': hashlib.sha256(before.read_bytes()).hexdigest(),
                'beforeRenderer': previous['rendererAsset']}
    args.output.write_text(json.dumps(result, indent=2) + '\n')
