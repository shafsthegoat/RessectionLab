"""Contact point messages describe a tick without changing its save or replay."""
from types import SimpleNamespace

import pytest

from resectionlab import surgical_state_stream as stream


def test_contact_witnesses_and_left_instruments_share_the_tail():
    common = dict(position=[0.,0.,0.], quaternion=[0.,0.,0.,1.], inserted=True, jawOpeningMm=.25,
                  softReactionN=.2, stopForceN=1., stiffForceN=.8, instrument='cusa')
    state = dict(slots={
        'left': dict(common, stopBodies=[2,0,0,7], stopPoints=[(5.,6.,4.,6,False),None,None,(4.,3.,12.,0,True)]),
        'right': dict(common, stopBodies=[0,5,0,0], stopPoints=[None,(-8.25,2.,11.,18,True),None,None],tableAngleDeg=0.)},
        left=[dict(common, id=91, index=2)])
    def frame():
        return stream.pose_payload(SimpleNamespace(state=state), {'stateId': 'sha256:' + '12'*32})
    raw = frame()
    assert len(raw) == 88 + 2*112 + 3*16 + 36
    decoded = stream.decode_pose(raw)
    left, right = decoded['slots']['left'], decoded['slots']['right']
    assert left['stopPoints']['stopTip'] == dict(point=[5.,6.,4.],label=6,shaft=False)
    assert left['stopPoints']['instrumentShaft'] == dict(point=[4.,3.,12.],label=0,shaft=True)
    assert right['stopPoints'] == dict(stopShaft=dict(point=[-8.25,2.,11.],label=18,shaft=True))
    assert right['stopShaft'] == 'vein' and right['tableAngleDeg'] == 0.
    assert decoded['left'][0]['id'] == 91 and decoded['left'][0]['index'] == 2
    state['slots']['right']['stopBodies'][1] = 0
    with pytest.raises(ValueError, match='POSE_POINT'):
        frame()
    for hand in state['slots'].values():
        del hand['stopPoints']
    old = frame()
    assert len(old) == 88 + 2*112 + 36
    assert 'stopPoints' not in stream.decode_pose(old)['slots']['left']


def test_static_mask_packet_matches_native_positive_samples_even_with_holes():
    import base64
    import numpy as np
    from resectionlab.physics_episode import _rest_sample_masks

    pia = np.zeros((4, 64), np.int8)
    pia[0, [0, 31, 32, 63]] = 1
    pia[1, :] = 1
    pia[2, :] = -1
    pia[3, :4] = [1, 0, -2, 127]
    source = dict(subSamplesPerAxis=4, piaCells=np.array([1, 5, 7, 8]), piaValues=pia)
    packet = _rest_sample_masks(source)
    rows = np.frombuffer(base64.b64decode(packet), '<u4').reshape(-1,3)
    assert rows.tolist() == [[1, 0x80000001, 0x80000001], [7, 0, 0], [8, 9, 0]]
    assert _rest_sample_masks(None) is None
    assert _rest_sample_masks(dict(source, piaCells=[])) is None
