import json
import math
import socket
import time

import numpy as np
import pytest

from src.arcore_receiver import (AdapterSettings, ArcoreMotionAdapter,
                                 ArcoreUdpReceiver, PacketError, decode_pose)


def packet(ts, p=(0, 0, 0), q=(0, 0, 0, 1), calibrate=False, play=True):
    return decode_pose(json.dumps(dict(ts=ts, tx=p[0], ty=p[1], tz=p[2],
        qx=q[0], qy=q[1], qz=q[2], qw=q[3], calibrate=calibrate,
        play=play, gripper=0)).encode())


def yaw_y(degrees):
    a=math.radians(degrees)/2
    return (0, math.sin(a), 0, math.cos(a))


def adapter(heading=0, **kwargs):
    # These analytical fixtures use the flat-phone tool frame.
    kwargs.setdefault('forward_axis', '+Z')
    return ArcoreMotionAdapter(heading, AdapterSettings(**kwargs))


def test_decode_validates_finite_values_and_normalizes_quaternion():
    p=packet(10,q=(0,0,0,2))
    assert np.linalg.norm(p['quaternion'])==pytest.approx(1)
    with pytest.raises(PacketError,match='non_finite'):
        decode_pose(b'{"ts":1,"tx":NaN,"ty":0,"tz":0,"qx":0,"qy":0,"qz":0,"qw":1}')
    with pytest.raises(PacketError,match='missing_pose'):
        decode_pose(b'{"ts":1}')


def test_decode_rejects_boolean_pose_numbers_and_invalid_control_flags():
    raw=dict(ts=1,tx=True,ty=0,tz=0,qx=0,qy=0,qz=0,qw=1,play=True,calibrate=False)
    with pytest.raises(PacketError,match='non_numeric'):
        decode_pose(json.dumps(raw).encode())
    raw['tx']=0
    raw['play']='false'
    with pytest.raises(PacketError,match='invalid_play'):
        decode_pose(json.dumps(raw).encode())


def test_first_packet_sets_zero_origin_then_forward_translation():
    a=adapter()
    m,d=a.process(packet(100,(0,0,0)),0.0)
    assert m is None and d['status']=='origin_set'
    m,d=a.process(packet(200,(0,0,1)),.1)
    assert m['motion_valid'] and m['source']=='arcore'
    assert m['forward_delta_m']==pytest.approx(1)
    assert m['right_delta_m']==pytest.approx(0)
    assert m['yaw_delta_rad']==pytest.approx(0)


def test_left_right_yaw_sign_and_wrap():
    a=adapter()
    a.process(packet(0,q=yaw_y(359)),0)
    m,_=a.process(packet(100,q=yaw_y(1)),.1)
    assert math.degrees(m['yaw_delta_rad'])==pytest.approx(2)
    a=adapter()
    a.process(packet(0),0)
    m,_=a.process(packet(100,q=yaw_y(-10)),.1)
    assert m['yaw_delta_rad']<0
    inverted=adapter(yaw_sign=-1)
    inverted.process(packet(0),0)
    m,_=inverted.process(packet(100,q=yaw_y(10)),.1)
    assert m['yaw_delta_rad']<0


def test_same_translation_with_changed_rotation_is_kept_and_quaternion_sign_is_equivalent():
    a=adapter()
    a.process(packet(0),0)
    m,d=a.process(packet(100,q=yaw_y(5)),.1)
    assert m['motion_valid'] and m['forward_delta_m']==0 and m['yaw_delta_rad']>0
    a=adapter()
    a.process(packet(0),0)
    m,d=a.process(packet(100,q=(0,0,0,-1)),.1)
    assert m is None and d['status']=='duplicate_pose'


def test_turn_composition_and_body_translation_after_left_turn():
    a=adapter()
    a.process(packet(0),0)
    turn,_=a.process(packet(1000,q=yaw_y(90)),1)
    assert turn['yaw_delta_rad']==pytest.approx(math.pi/2)
    # After left turn, tool-frame +X points left of initial heading = geographic north.
    move,_=a.process(packet(2000,p=(1,0,0),q=yaw_y(90)),2)
    assert move['forward_delta_m']==pytest.approx(1,abs=1e-7)
    assert move['right_delta_m']==pytest.approx(0,abs=1e-7)


def test_duplicate_and_out_of_order_timestamps_do_not_create_motion():
    a=adapter()
    a.process(packet(100),0)
    m,d=a.process(packet(100,p=(0,0,1)),.1)
    assert not m['motion_valid'] and d['status']=='duplicate_or_out_of_order_timestamp'
    m,d=a.process(packet(50,p=(0,0,1)),.2)
    assert not m['motion_valid']


def test_jump_is_rejected_then_adapter_recovers_from_new_baseline():
    a=adapter()
    a.process(packet(100),0)
    m,d=a.process(packet(117,p=(0,0,1)),.017)
    assert not m['motion_valid'] and d['status']=='pose_jump'
    m,d=a.process(packet(217,p=(0,0,1.2)),.117)
    assert m['motion_valid'] and m['forward_delta_m']==pytest.approx(.2)


def test_gap_and_calibration_reset_are_reported_without_applying_jump():
    a=adapter()
    a.process(packet(0),0)
    m,d=a.process(packet(1500,p=(0,0,5)),1.5)
    assert not m['motion_valid'] and d['status']=='pose_time_gap'
    a=adapter()
    a.process(packet(0),0)
    m,d=a.process(packet(100,calibrate=True),.1)
    assert not m['motion_valid'] and d['status']=='calibration_reset_realign_required'
    m,d=a.process(packet(200,p=(0,0,1)),.2)
    assert not m['motion_valid'] and d['status']=='realignment_required'


def test_udp_receiver_binds_receives_and_closes():
    probe=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    probe.bind(('127.0.0.1',0)); port=probe.getsockname()[1]; probe.close()
    receiver=ArcoreUdpReceiver(port).start()
    sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:
        sender.sendto(json.dumps(dict(ts=1,tx=0,ty=0,tz=0,qx=0,qy=0,qz=0,qw=1,play=True,calibrate=False)).encode(),('127.0.0.1',port))
        event=receiver.receive(2)
        assert event and event['packet']['ts']==1
        assert receiver.status()['packets_received']==1
    finally:
        sender.close(); receiver.close()
    assert receiver.status()['status']=='stopped'


def test_repeated_poses_preserve_elapsed_time_and_sender_order():
    a=adapter(max_speed_mps=2)
    a.process(packet(0),0)
    a.process(packet(90),.09)
    # Old code divided 0.1 metres by 0.01 s and falsely rejected this.
    m,_=a.process(packet(100,p=(0,0,.1)),.1)
    assert m['motion_valid']
    assert m['delta_time_s']==pytest.approx(.1)
    a.process(packet(190,p=(0,0,.1)),.19)
    m,_=a.process(packet(180,p=(0,0,.2)),.2)
    assert m['status']=='duplicate_or_out_of_order_timestamp'
    m,_=a.process(packet(200,p=(0,0,.2)),.21)
    assert m['motion_valid'] and m['delta_time_s']==pytest.approx(.1)


def test_small_steps_accumulate_and_long_gap_is_not_integrated():
    a=adapter()
    a.process(packet(0),0)
    assert a.process(packet(100,p=(0,0,.0006)),.1)[0] is None
    m,_=a.process(packet(200,p=(0,0,.0012)),.2)
    assert m['forward_delta_m']==pytest.approx(.0012)
    m,_=a.process(packet(2000,p=(0,0,1)),2)
    assert m['status']=='pose_time_gap' and not m['motion_valid']


def test_upright_default_forward_right_vertical_and_left_turn():
    a=ArcoreMotionAdapter(180)
    a.process(packet(0),0)
    m,_=a.process(packet(500,p=(0,-1,0)),.5)
    assert m['forward_delta_m']==pytest.approx(1)
    assert m['right_delta_m']==pytest.approx(0,abs=1e-8)
    m,_=a.process(packet(1000,p=(-1,-1,0)),1)
    assert m['right_delta_m']==pytest.approx(1)
    m,_=a.process(packet(1500,p=(-1,-1,.1)),1.5)
    assert m['vertical_delta_m']==pytest.approx(.1)
    assert m['forward_delta_m']==pytest.approx(0)
    angle=math.pi/4
    m,_=a.process(packet(2500,p=(-1,-1,.1),q=(0,0,math.sin(angle),math.cos(angle))),2.5)
    assert m['motion_valid'] and m['yaw_delta_rad']==pytest.approx(math.pi/2)


def test_yaw_spike_rebaselines_without_permanent_rejection():
    a=adapter()
    a.process(packet(0),0)
    m,_=a.process(packet(20,q=yaw_y(5)),.02)
    assert m['status']=='excessive_yaw_rate'
    m,_=a.process(packet(120,p=(0,0,.1),q=yaw_y(5)),.12)
    assert m['motion_valid'] and not a.needs_realign


def test_window_acceleration_preserves_jittery_constant_speed_motion():
    a=adapter(acceleration_mode='windowed')
    a.process(packet(0),0)
    distance=0
    for i in range(1,41):
        # Alternating 0.4/1.6 m/s pose increments used to fail acceleration.
        position=.05*i + (.03 if i % 2 else 0)
        m,_=a.process(packet(i*50,p=(0,0,position)),i*.05)
        assert m['motion_valid']
        distance+=m['forward_delta_m']
    assert distance==pytest.approx(2)


def test_window_acceleration_rejects_sustained_velocity_change_and_recovers():
    a=adapter(acceleration_mode='windowed')
    a.process(packet(0),0)
    position=0
    for i in range(1,11):
        position += .05 if i<=5 else .30
        m,_=a.process(packet(i*50,p=(0,0,position)),i*.05)
    assert m['status']=='excessive_acceleration'
    m,_=a.process(packet(550,p=(0,0,position+.05)),.55)
    assert m['motion_valid']


def test_acceleration_window_validation():
    for value in [0, -1, float('nan')]:
        with pytest.raises(ValueError,match='acceleration_window_s'):
            adapter(acceleration_window_s=value)


def test_default_restores_conservative_acceleration_gate():
    a=adapter()
    assert a.settings.acceleration_mode=='per_frame'
    a.process(packet(0),0)
    first,_=a.process(packet(100,p=(0,0,.1)),.1)
    assert first['motion_valid']
    second,_=a.process(packet(200,p=(0,0,.6)),.2)
    assert second['status']=='excessive_acceleration'
    with pytest.raises(ValueError,match='acceleration_mode'):
        adapter(acceleration_mode='unknown')
