"""Encode a source-bound desktop capture at its recorded window size and 30 fps."""
from __future__ import annotations

from collections import defaultdict

import argparse
import hashlib
import io
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FPS = 30


def dimensions(report):
    size = tuple(report.get('windowSize', [1920, 1080]))
    if size not in {(1050, 720), (1440, 900), (1920, 1080)} or tuple(report['plan'].get('windowSize', size)) != size:
        raise ValueError('Unsupported or mismatched recorded window size')
    return size


def fonts(scale):
    for regular, bold in (
        ('/System/Library/Fonts/Supplemental/Arial.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf'),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
    ):
        if Path(regular).is_file() and Path(bold).is_file():
            return {name: ImageFont.truetype(bold if name == 'heading' else regular, round(size*scale))
                    for name, size in [('heading', 39), ('label', 23), ('tool', 28)]}
    raise RuntimeError('Install an Arial or DejaVu Sans regular/bold pair for the caption bands.')


def balance_chapter_lengths(actions, frames, amounts, minimum):
    """Keep short named views legible within each phase's original time budget."""
    phases = defaultdict(dict)
    for index, (native, _, _, _, phase) in enumerate(actions):
        chapter = frames[native[-1]]['chapter']
        phases[phase].setdefault(chapter, []).append(index)
    for chapters in phases.values():
        lengths = {name: sum(amounts[i] + actions[i][3] for i in group)
                   for name, group in chapters.items()}
        floor = min(FPS, sum(lengths.values()) // len(chapters))
        for name in sorted(chapters, key=lengths.get):
            while lengths[name] < floor:
                donors = [other for other, group in chapters.items()
                          if lengths[other] > floor and any(amounts[i] > minimum for i in group)]
                if not donors:
                    break
                donor = max(donors, key=lengths.get)
                # Keep every committed boundary and authored contact hold. Resample
                # available native motion from the longest shot in this phase.
                remove = max(chapters[donor], key=lambda i: amounts[i])
                add = max(chapters[name], key=lambda i: actions[i][1] / amounts[i])
                amounts[remove] -= 1
                amounts[add] += 1
                lengths[donor] -= 1
                lengths[name] += 1


def frame_schedule(report):
    plan, frames = report['plan'], report['frames']
    seconds = float(plan.get('presentationSeconds', 90))
    if not 4 <= seconds <= 120:
        raise ValueError('Choose a four- to 120-second presentation (60–120 seconds for the final film).')
    total = round(seconds * FPS)
    intro = min(90, total // 7)
    outro = min(45, total // 10)
    overview = [i for i, f in enumerate(frames) if f.get('overview')]
    transition = [i for i, f in enumerate(frames) if f.get('opticalTransition')]
    if not overview:
        raise ValueError('A real source overview is required.')
    schedule = [overview[0]] * (intro - (intro // 2 if transition else 0))
    if plan.get('filmPreoperativeSection'):
        planning = [i for i, frame in enumerate(frames) if frame.get('preoperativeSection')]
        if len(planning) != 1:
            raise ValueError('The requested preoperative film view needs one actual boundary-zero source window.')
        schedule += planning * min(5*FPS, total // 5)
    if transition:
        schedule.extend(transition[min(len(transition)-1, j*len(transition)//(intro//2))] for j in range(intro//2))

    by_position = defaultdict(list)
    for index, frame in enumerate(frames):
        if 'position' in frame:
            by_position[frame['position']].append(index)
    actions = []
    phase_totals = defaultdict(float)
    for row in report['actions']:
        pos = row['position']
        selected = by_position[pos]
        assert selected and [frames[i]['frameIndex'] for i in selected] == list(range(len(selected)))
        assert frames[selected[-1]]['stateId'] == row['stateId'] == row['native']['stateAfter']
        assert frames[selected[0]]['stateId'] == row['native']['stateBefore']
        duration = max(0., frames[selected[-1]]['time'] - frames[selected[0]]['time'])
        chapter = plan['chapters'][frames[selected[-1]]['chapter']]
        hold = float(plan.get('holdSecondsAtAction', {}).get(str(pos + 1), 0.))
        if not 0 <= hold <= 3:
            raise ValueError('A presentation hold must be between zero and three seconds.')
        cost = chapter.get('weight', 1.) * (duration + .08)
        if plan.get('captureActions'):
            cost = min(3., 1. + duration)
        phase = chapter.get('phase')
        actions.append((selected, duration, cost, round(hold * FPS), phase))
        phase_totals[phase] += cost
    available = total - len(schedule) - outro - sum(a[3] for a in actions)
    # Every action retains a presentation boundary. Faster intervals may sample
    # fewer native microsteps; the origin, endpoint, and full archive stay exact.
    phase_weights = plan.get('phaseWeights')
    if phase_weights:
        actions = [(ids, duration, phase_weights[phase] * cost / phase_totals[phase], hold, phase)
                   for ids, duration, cost, hold, phase in actions]
    minimum = min(1 if phase_weights else 3, available // len(actions))
    if minimum < 1:
        raise ValueError('Presentation is too short to include every committed action.')
    weighted = available - minimum * len(actions)
    weight = sum(a[2] for a in actions)
    cumulative = assigned = 0
    amounts = []
    for _, _, cost, _, _ in actions:
        cumulative += cost
        amount = minimum + round(weighted * cumulative / weight) - assigned
        assigned += amount - minimum
        amounts.append(amount)
    if phase_weights:
        balance_chapter_lengths(actions, frames, amounts, minimum)
    for amount, (indices, duration, _, hold, _) in zip(amounts, actions, strict=True):
        begin = frames[indices[0]]['time']
        step = 0
        for j in range(amount):
            t = begin + duration * j / max(1, amount-1)
            while step+1 < len(indices) and frames[indices[step+1]]['time'] <= t+1e-9:
                step += 1
            schedule.append(indices[-1] if j+1 == amount else indices[step])
        schedule.extend([indices[-1]] * hold)
    schedule += [actions[-1][0][-1]] * outro
    assert len(schedule) == total
    assert all(a <= b for a, b in zip(schedule,schedule[1:]))
    return schedule


def chapter_title(frame, plan):
    if frame.get('preoperativeSection'):
        return 'Preoperative source MRI · static inspection'
    if frame.get('overview'):
        return plan.get('overviewTitle','Anatomical overview')
    if frame.get('opticalTransition'):
        return 'Operative approach'
    return plan['chapters'][frame['chapter']]['title']


def render(photo, frame, plan, font, instruments, movie_second, size):
    width, height = size
    scale = width / 1920
    top, bottom = round(112*scale), height-round(84*scale)
    left = round(38*scale)
    canvas = Image.new('RGB', size, '#0d191d')
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, top, width, bottom), fill='#030708')
    drawing = photo.convert('RGB')
    factor = min(width/drawing.width, (bottom-top)/drawing.height)
    drawing = drawing.resize((round(drawing.width*factor),round(drawing.height*factor)), Image.Resampling.LANCZOS)
    canvas.paste(drawing, ((width-drawing.width)//2, top+(bottom-top-drawing.height)//2))
    overview = frame.get('overview') or frame.get('opticalTransition')
    planning = frame.get('preoperativeSection')
    name = chapter_title(frame, plan)
    draw.text((left,round(14*scale)),plan['anatomyLabel'],fill='#a7ccbd',font=font['label'])
    draw.text((left,round(48*scale)),name,fill='#f4f4e9',font=font['heading'])
    t=frame['time']
    clock = 'Recorded boundary 0 · static view' if planning else (f'Excerpt  ·  Action {frame["position"]+1} / {len(plan["actions"])}'
             if plan.get('captureActions') and not overview else f'Offline replay  ·  Movie {movie_second//60:02}:{movie_second%60:02}')
    draw.text((width-left,round(20*scale)),clock,anchor='ra',fill='#c1d0ce',font=font['label'])
    draw.text((width-left,round(60*scale)),f'Simulation   {int(t)//60:02}:{t%60:04.1f}',anchor='ra',fill='#d9e7e2',font=font['tool'])
    if planning:
        band = frame['focusBand']
        draw.text((left,bottom+round(26*scale)),f"Registered entry-to-target axis · {band['name']} at the focus · {band['depthMm']} mm from skin",
                  fill='#e0e7dd',font=font['tool'])
    elif overview:
        draw.text((left,bottom+round(26*scale)),plan.get('overviewLabel','Registered anatomy before intervention'),fill='#e0e7dd',font=font['tool'])
    else:
        for x,hand in ((left,'left'),(round(1000*scale),'right')):
            tool=frame['tools'][hand]
            display=instruments.get(tool['instrument']) or tool['instrument'].replace('_',' ').capitalize()
            state='withdrawn' if not tool['inserted'] else ('active' if frame.get('active',{}).get(hand) else 'positioned')
            for name, body in (frame.get('exposure') or {}).get('bodies', {}).items():
                if body['heldBy'] == hand:
                    state = 'holding ' + name
                    break
            draw.text((x,bottom+round(11*scale)),hand.title(),fill='#a7ccbd',font=font['label'])
            draw.text((x+round(79*scale),bottom+round(7*scale)),f'{display}  ·  {state}',fill='#eef1e7',font=font['tool'])
        if plan.get('actions'):
            description=plan['actions'][frame['position']]['text']
            if plan.get('captureActions'):
                index, count = frame['frameIndex'] + 1, frame['frameCount']
                if index == count:
                    description = plan.get('endpointNotes', {}).get(str(frame['position'] + 1), 'Committed action boundary')
                else:
                    description = f'Observed action motion  ·  Sample {index} of {count}'
            draw.text((left,bottom+round(48*scale)),description,fill='#adbfba',font=font['label'])
    stream=io.BytesIO();canvas.save(stream,format='JPEG',quality=94,subsampling=0)
    return stream.getvalue()


def encode(directory):
    report=json.loads((directory/'capture.json').read_text())
    assert report['passed'] and not report['windowEverVisible']
    if hashlib.sha256(Path(report['caseFile']).read_bytes()).hexdigest()!=report['sourceFileSha256']:
        raise ValueError('Saved source no longer matches the captured episode.')
    size=dimensions(report)
    schedule=frame_schedule(report)
    target=directory/'operative-walkthrough.mp4'
    if target.exists():
        raise FileExistsError(target)
    font=fonts(size[0]/1920); spans=[]
    for i,selected in enumerate(schedule):
        if not spans or spans[-1]['captureFrame']!=selected or i % FPS == 0:
            spans.append({'captureFrame':selected,'firstVideoFrame':i,'frames':0})
        spans[-1]['frames']+=1
    with tempfile.TemporaryDirectory(dir=directory) as scratch:
        take=Path(scratch)/'encode.mp4'
        chapter_file=Path(scratch)/'chapters.txt'
        entries=[]
        for n,frame_index in enumerate(schedule):
            row=report['frames'][frame_index]
            title=chapter_title(row,report['plan'])
            if not entries or entries[-1][1]!=title:entries.append((n,title))
        chapters=[';FFMETADATA1']
        for i,(start,title) in enumerate(entries):
            end=entries[i+1][0] if i+1<len(entries) else len(schedule)
            escaped=title.replace('\\','\\\\').replace('=','\\=').replace(';','\\;').replace('#','\\#').replace('\n',' ')
            chapters.extend(['[CHAPTER]',f'TIMEBASE=1/{FPS}',f'START={start}',f'END={end}','title='+escaped])
        chapter_file.write_text('\n'.join(chapters)+'\n')
        command=['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','image2pipe','-vcodec','mjpeg','-framerate',str(FPS),
                 '-i','pipe:0','-f','ffmetadata','-i',str(chapter_file),'-map','0:v','-map_chapters','1','-an','-c:v','libx264',
                 '-preset','veryfast','-crf','18','-threads','3','-pix_fmt','yuv420p','-movflags','+faststart',str(take)]
        proc=subprocess.Popen(command,stdin=subprocess.PIPE)
        try:
            with (directory/'frames.mjpg').open('rb') as source:
                for span in spans:
                    row=report['frames'][span['captureFrame']]
                    source.seek(row['offset']);data=source.read(row['bytes']);assert len(data)==row['bytes']
                    with Image.open(io.BytesIO(data)) as scene:frame=render(scene,row,report['plan'],font,report.get('instruments', {}),span['firstVideoFrame']//FPS,size)
                    for _ in range(span['frames']):proc.stdin.write(frame)
            proc.stdin.close()
            if proc.wait():raise RuntimeError('FFmpeg failed to encode the checked observations.')
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
        checked=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
          'stream=width,height,codec_name,r_frame_rate,nb_frames,duration','-of','json',str(take)]))['streams'][0]
        assert (checked['width'],checked['height'],checked['codec_name'],checked['r_frame_rate'])==(*size,'h264','30/1')
        assert int(checked['nb_frames'])==len(schedule)
        take.rename(target)
    result={'sourcePackageSha256':report['sourceFileSha256'],'branchId':report['branchId'],'captureFileSha256':hashlib.sha256((directory/'capture.json').read_bytes()).hexdigest(),
            'completeEpisode':report['completeEpisode'],'simulatedSeconds':report['actions'][-1]['time'],'stream':checked,
            'nativeObservations':sum('position' in f for f in report['frames']),
            'preoperativeScreens':sum(bool(f.get('preoperativeSection')) for f in report['frames']),
            'actions':len(report['actions']),'method':'Offline presentation of GPU-completed native desktop observations. No geometry or tool-pose interpolation. Time labels are native simulation time. Repeated frames preserve a displayed state.',
            'videoSha256':hashlib.sha256(target.read_bytes()).hexdigest(),'spans':spans}
    (directory/'movie.json').write_text(json.dumps(result,indent=2)+'\n')
    print(target,checked['duration'],result['actions'],result['nativeObservations'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('directory',type=Path)
    encode(parser.parse_args().directory)
