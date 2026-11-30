"""Selected-action film uses its live window size and preserves observed motion."""
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from encode_surgical_walkthrough import dimensions, encode, frame_schedule
from plan_glioma_walkthrough import aim_treatment_shots, pair_microscope_sweeps
from verify_surgical_walkthrough_movie import inspect


def capture(directory, size, planning=False, microscope=False):
    source = directory / 'fixture.ressectionlab'
    source.write_bytes(b'film encoder fixture')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    captions = [{'stateAfter': str(n), 'text': 'Test movement'} for n in range(1, 6)]
    chapters = [{'first': 0, 'last': 1, 'title': 'First pass'}, {'first': 2, 'last': 4, 'title': 'Last pass'}]
    plan = {'actions': captions, 'captureActions': [2, 5], 'presentationSeconds': 4, 'windowSize': size,
            'chapters': chapters, 'anatomyLabel': 'Test fixture', 'sourceFileSha256': digest, 'branchId': 'main'}
    frames, actions = [], []
    tools = {s: {'instrument': 'probe', 'inserted': not microscope} for s in ('left', 'right')}
    microscope_fields = {'active':{'left':False,'right':False}, 'fieldMm':22,
                         'fieldPresentation':{'label':'Opaque microscope'}}
    def camera(degree):
        angle = math.radians(degree)
        return {'target':[0,0,0], 'position':[160*math.sin(angle),0,160*math.cos(angle)], 'up':[0,1,0]}
    if microscope:
        plan.update(caseHash='registered-case', presentationSeconds=9, pairedMicroscopeSweep={
            'before':{'action':2,'stateId':'2'}, 'after':{'action':5,'stateId':'5'}, 'focusRasMm':[0,0,0]})
    with (directory / 'frames.mjpg').open('wb') as spool:
        def append(image=None, **fields):
            if image is None:
                image = Image.new('RGB', (176, 96), '#103050')
                x = 10 + len(frames)*12
                ImageDraw.Draw(image).ellipse((x, 25, x+20, 45), fill='#e1bf92')
            stream = io.BytesIO()
            image.save(stream, format='JPEG')
            frames.append({**fields, 'tools': tools, 'offset': spool.tell(), 'bytes': len(stream.getvalue())})
            spool.write(stream.getvalue())

        append(overview=True, stateId='0', time=0)
        if planning:
            plan.update(filmPreoperativeSection=True,caseHash='registered-case')
            still = directory/'preoperative-source-layers.png'
            source_window = Image.new('RGB',tuple(size),'#548384')
            ImageDraw.Draw(source_window).rectangle((20,20,260,210),fill='#443349')
            source_window.save(still)
            sha = hashlib.sha256(still.read_bytes()).hexdigest()
            focus = {'name':'Fixture band','depthMm':'20–30'}
            append(source_window,preoperativeSection=True,chapter=-1,boundary=0,time=0,stateId='0',branchId='main',
                   caseHash='registered-case',camera={},focusBand=focus,gpuSerial=3,sourceSurfaces={'visibleTriangles':4},
                   sourceStill=still.name,sourceStillSha256=sha)
        for chapter, position in enumerate([1, 4]):
            for i, state in enumerate([str(position), 'interior', str(position+1)]):
                append(position=position, chapter=chapter, stateId=state, frameCount=3, frameIndex=i,
                       renderedFrame={'position': position, 'frameIndex': i, 'branchId': 'main'},
                       time=position+i*.1,
                       **({**microscope_fields,'camera':camera(0),'gpuSerial':len(frames)+1} if microscope else {}))
            actions.append({'position': position, 'stateId': state, 'lastCaptured': len(frames)-1, 'time': position+.2,
                            'native': {'stateBefore': str(position), 'stateAfter': state}})
            if microscope:
                actions[-1]['native'].update(status='accepted',
                                             action={'operation':'inspect','bedSiteRasMm':[0,0,0]})
                end = frames[-1]
                for degree in range(1,21):
                    append(Image.new('RGB',(176,96),(20+degree*5,55,90)), chapter=chapter, stateId=state,
                           caseHash='registered-case', branchId='main', renderedFrame=end['renderedFrame'],
                           time=end['time'], camera=camera(degree), gpuSerial=len(frames)+1, **microscope_fields,
                           microscopeSweep={'boundary':position+1, 'angleDeg':degree, 'azimuthDeg':-135})
    report = {'passed': True, 'windowEverVisible': False, 'windowSize': size, 'plan': plan, 'chapters': chapters,
              'sourceFileSha256': digest, 'caseFile': str(source), 'branchId': 'main', 'steps': 5,
              'frames': frames, 'completeEpisode': False, 'actions': actions}
    if planning:
        report.update(origin='0',sourceCaseHash='registered-case',preoperativeSection={'stateId':'0','camera':{},
            'focusBand':focus,'keyFileSha256':sha,'keyGpuSerial':3,'restoredOpaqueCamera':True})
    if microscope:
        report.update(sourceCaseHash='registered-case')
    (directory / 'capture.json').write_text(json.dumps(report))


@pytest.mark.parametrize('size', [[1050, 720], [1440, 900]])
@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='movie codecs unavailable')
def test_encoded_excerpts_match_window_and_decode_to_rendered_motion(tmp_path, size):
    capture(tmp_path, size)
    encode(tmp_path)
    checked = tmp_path / 'decoded'
    inspect(tmp_path, checked, None, partial=True)
    result = json.loads((checked / 'decoded-review.json').read_text())
    assert [result['actualStream'][k] for k in ('width', 'height')] == size
    assert [row['sample'] for row in result['samples']] == [
        'Overview', 'Action 2 interior', 'Action 2', 'Action 5 interior', 'Action 5']
    with pytest.raises(ValueError, match='Unexpected delivered movie format or duration|excerpt film'):
        inspect(tmp_path, checked, None)
    with pytest.raises(ValueError, match='committed action'):
        inspect(tmp_path, checked, [3], partial=True)


def test_default_size_and_source_window_mismatch():
    assert dimensions({'plan': {}}) == (1920, 1080)
    with pytest.raises(ValueError, match='mismatched'):
        dimensions({'plan': {'windowSize': [1050, 720]}, 'windowSize': [1440, 900]})


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='movie codecs unavailable')
def test_static_planning_chapter_decodes_to_its_sealed_window_at_boundary_zero(tmp_path):
    capture(tmp_path,[1050,720],planning=True)
    encode(tmp_path)
    metadata=json.loads((tmp_path/'movie.json').read_bytes())
    assert metadata['nativeObservations']==6 and metadata['preoperativeScreens']==1
    checked=tmp_path/'decoded'
    inspect(tmp_path,checked,None,partial=True)
    review=json.loads((checked/'decoded-review.json').read_bytes())
    assert review['samples'][1]['sample']=='Preoperative source MRI · static'
    (tmp_path/'movie.json').write_text(json.dumps({**metadata,'nativeObservations':7}))
    with pytest.raises(ValueError,match='native observations and static'):
        inspect(tmp_path,checked,None,partial=True)
    (tmp_path/'movie.json').write_text(json.dumps(metadata))
    (tmp_path/'preoperative-source-layers.png').write_bytes(b'substituted window')
    with pytest.raises(ValueError,match='boundary-zero window'):
        inspect(tmp_path,checked,None,partial=True)


def test_focus_on_recorded_bed_or_preceding_tip_while_instruments_are_withdrawn():
    history = {'actions': [
        {'phase':'treatment','status':'partial','stateAfter':'a','action':{'operation':'apply'},
         'acceptedPose':{'position':[20.,14.,3.]}},
        {'phase':'treatment','status':'accepted','stateAfter':'b','action':{'operation':'inspect','bedSiteRasMm':[22.,12.,1.]},
         'acceptedPose':{'position':[70.,0.,50.]}},
        {'phase':'treatment','status':'accepted','stateAfter':'c','action':{'operation':'withdraw'}},
        {'phase':'treatment','status':'accepted','stateAfter':'d','action':{'operation':'assessResection'}}]}
    plan = {'captureActions':[1,2,3,4],'chapters':[{'phase':'treatment','first':i,'last':i} for i in range(4)]}
    aim_treatment_shots(plan,history,[(1,1),(2,2),(3,1),(4,2)])
    assert [s['focusPoint'] for s in plan['chapters']] == [[20.,14.,3.],[22.,12.,1.],[20.,14.,3.],[22.,12.,1.]]
    assert [s['focusSourceState'] for s in plan['chapters']] == ['a','b','a','b']
    assert [(s['fieldMm'], s['angleDeg']) for s in plan['chapters']] == [(30,15),(22,0),(22,0),(22,0)]
    with pytest.raises(ValueError,match='in-field'):
        aim_treatment_shots(plan,history,[(3,3)])


def test_microscope_sweep_derives_the_aim_from_an_accepted_public_inspection():
    history = {'actions': [
        {'phase':'treatment','status':'accepted','stateAfter':'a',
         'action':{'operation':'inspect','bedSiteRasMm':[22.,12.,1.]}},
        {'phase':'treatment','status':'accepted','stateAfter':'b',
         'action':{'operation':'inspect','bedSiteRasMm':[23.,13.,2.]}}]}
    plan = {'captureActions':[1,2]}
    pair_microscope_sweeps(plan,history,1,2)
    assert plan['pairedMicroscopeSweep'] == {
        'before':{'action':1,'stateId':'a'},'after':{'action':2,'stateId':'b'},'focusRasMm':[22.,12.,1.]}
    assert plan['stills'] == [0,1]
    history['actions'][0]['action'].pop('bedSiteRasMm')
    with pytest.raises(ValueError,match='public bed site'):
        pair_microscope_sweeps(plan,history,1,2)


def test_optical_frames_are_inserted_after_native_ends_without_moving_the_clocks(tmp_path):
    capture(tmp_path,[1050,720],microscope=True)
    report=json.loads((tmp_path/'capture.json').read_bytes())
    schedule=frame_schedule(report)
    assert len(schedule)==270
    native=[i for i,frame in enumerate(report['frames']) if 'position' in frame]
    assert len(native)==6
    for row in report['actions']:
        i=row['lastCaptured']
        assert list(dict.fromkeys(schedule))[
            list(dict.fromkeys(schedule)).index(i)+1:][:20]==list(range(i+1,i+21))
    report['frames'][report['actions'][0]['lastCaptured']+2]['time']+=.1
    with pytest.raises(ValueError,match='preserve accepted.*time'):
        frame_schedule(report)


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='movie codecs unavailable')
def test_decoded_film_preserves_both_optical_sweeps(tmp_path):
    capture(tmp_path,[1050,720],microscope=True)
    encode(tmp_path)
    metadata=json.loads((tmp_path/'movie.json').read_bytes())
    assert metadata['nativeObservations']==6 and metadata['microscopeSweepFrames']==40
    cuts=[span for span in metadata['spans'] if 'microscopeCut' in span]
    assert sum(span['frames'] for span in cuts)==15
    assert all(span['microscopeCut']=={'fromAction':2,'fromTime':1.2} for span in cuts)
    checked=tmp_path/'decoded'
    inspect(tmp_path,checked,None,partial=True)
    review=json.loads((checked/'decoded-review.json').read_bytes())
    assert [row['sample'] for row in review['samples'] if 'microscope tilt' in row['sample']] == [
        f'Action {boundary} microscope tilt {degree}°' for boundary in (2,5) for degree in (1,10,20)]
    assert [chapter for chapter in review['chapters'] if 'Microscope second look' in chapter] == [
        'Microscope second look · first inspection', 'Microscope second look · repeat inspection']
