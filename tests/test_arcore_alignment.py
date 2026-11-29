import math
import numpy as np
import pytest

from src.arcore_receiver import ArcoreMotionAdapter, AdapterSettings
from test_arcore_receiver import packet
from particlefilterbackend.road_filter import advance_pose


def aligned_adapter():
    return ArcoreMotionAdapter(0, AdapterSettings(align_forward_on_start=True,
                                                 halt_on_pose_jump=True))


def test_oblique_straight_start_maps_forward_then_preserves_a_real_turn():
    a=aligned_adapter()
    forward=np.array([-.6,-.8,0.])  # Deliberately not a preset tool axis.
    pose=np.zeros(3)
    a.process(packet(0,calibrate=True),0)
    for i in range(1,21):
        m,d=a.process(packet(i*100,p=forward*i*.1),i*.1)
        if m:
            assert m['motion_valid']
            advance_pose(pose,m)
        else:
            assert d['status']=='alignment_walk_straight'
    assert pose[:2]==pytest.approx([2,0],abs=1e-8)
    assert a.alignment_result['ready']
    # Freeze the learned mapping. A subsequent left turn must NOT be forced east.
    q=(0,0,math.sin(math.pi/4),math.cos(math.pi/4))
    m,_=a.process(packet(3000,p=forward*2,q=q),3)
    assert m['motion_valid']
    advance_pose(pose,m)
    left=np.cross(a.up_axis,forward)
    m,_=a.process(packet(3500,p=forward*2+left*.5,q=q),3.5)
    assert m['motion_valid']
    advance_pose(pose,m)
    assert pose[:2]==pytest.approx([2,.5],abs=1e-8)
    assert pose[2]==pytest.approx(math.pi/2)


@pytest.mark.parametrize('position,ts,reason',[
    ((2,0,0),100,'alignment_pose_jump'),
    ((0,0,.41),500,'alignment_vertical_motion_check_mount'),
    ((0,-.1,0),1500,'alignment_packet_gap'),
])
def test_bad_alignment_never_generates_valid_motion(position,ts,reason):
    a=aligned_adapter();a.process(packet(0),0)
    m,d=a.process(packet(ts,p=position),ts/1000)
    assert not m['motion_valid'] and m['status']==reason
    m,_=a.process(packet(ts+100,p=position),ts/1000+.1)
    assert m['status']=='realignment_required'


def test_curved_initial_path_is_not_presented_as_straight():
    a=aligned_adapter();a.process(packet(0),0)
    for i in range(1,21):
        position=(-.5*math.sin(math.pi*i/20),-i*.1,0)
        m,d=a.process(packet(i*100,p=position),i*.1)
        if m:
            assert not m['motion_valid']
            assert m['status']=='alignment_not_straight_or_unstable'
            break
    else:
        pytest.fail('Curved path was not rejected')


def test_jump_halts_instead_of_silently_continuing_from_new_origin():
    a=ArcoreMotionAdapter(0,AdapterSettings(halt_on_pose_jump=True))
    a.process(packet(0),0)
    m,_=a.process(packet(20,p=(0,-2,0)),.02)
    assert m['status']=='pose_jump'
    m,_=a.process(packet(120,p=(0,-2.1,0)),.12)
    assert not m['motion_valid'] and m['status']=='realignment_required'
