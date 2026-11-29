import json
import socket
import time
import pytest
from fastapi.testclient import TestClient
from particlefilterbackend.engine import app
from particlefilterbackend.motion_api import runtime
from src.simulation import MotionSequenceSimulator, parse_motion_sequence
from particlefilterbackend.road_filter import RoadParticleFilter
from test_motion_localization import small_network


def test_simulation_api_without_hardware(monkeypatch):
    runtime.stop()
    monkeypatch.setattr(runtime,'network',small_network())
    with TestClient(app) as client:
        assert client.post('/api/localization/start',json={'mode':'simulation'}).status_code==422
        response=client.post('/api/localization/start',json=dict(mode='simulation',lat=12.,lon=77.,
            simulation_sequence='forward:10,left:90,forward:10',heading_deg=0,playback_rate=30,simulation_speed_mps=12,
            filter_settings={'particles':100}))
        assert response.status_code==200
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            state=client.get('/api/localization/state').json()
            if state['status'] in ('completed','failed'):
                break
            time.sleep(.05)
        assert state['status']=='completed',state
        assert state['sequence']>20
        assert state['vehicle'] and state['reference'] and state['baseline']
        assert state['mode']=='simulation'
        assert state['diagnostics']['road_status']=='weighted'
        log=[json.loads(line) for line in open(state['log_path'])]
        assert 'never passed to filter' in log[0]['config']['reference_policy']
        from evaluate_localization import evaluate
        metrics,_=evaluate(state['log_path'])
        assert metrics['paired_reference_samples']>20
        assert metrics['rmse_m']>=0
        assert client.get('/').status_code==200
        assert client.get('/docs').status_code==200
        assert client.post('/api/localization/reset').json()['vehicle'] is None


def test_simulation_sequence_moves_forward_and_turns_without_route_or_destination():
    from src.road_network import LocalFrame
    simulator=MotionSequenceSimulator(LocalFrame(12,77),12,77,0,
        'forward:3,left:90,forward:2',speed_mps=2,noise_m=0,yaw_drift_rad_s=0)
    pf=RoadParticleFilter(12,77,0,position_sigma_m=.2,heading_sigma_deg=1,
        network=None,enable_osm=False)
    while True:
        sample=simulator.step()
        if sample is None:
            break
        packet,reference=sample
        pf.step(packet)
    state=pf.state()
    assert state['vehicle']['lat']>12
    assert state['vehicle']['lon']>77
    assert 80<state['vehicle']['heading_deg']<100
    assert state['baseline']['lat']==pytest.approx(reference['lat'],abs=1e-6)
    assert state['distance_m']==pytest.approx(5)
    assert state['baseline']['net_displacement_m']==pytest.approx(13**.5)
    assert parse_motion_sequence('forward:2,left:45')==[('forward',2),('left',45)]
    with pytest.raises(ValueError):
        parse_motion_sequence('destination:1')


def test_arcore_udp_api_updates_shared_filter_and_logs_raw_packets():
    from particlefilterbackend.motion_api import arcore_runtime
    arcore_runtime.stop()
    probe=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    probe.bind(('127.0.0.1',0));port=probe.getsockname()[1];probe.close()
    def payload(ts,z):
        return json.dumps(dict(ts=ts,tx=0,ty=-z,tz=0,qx=0,qy=0,qz=0,qw=1,
                               play=True,calibrate=False)).encode()
    with TestClient(app) as client:
        response=client.post('/api/localization/start',json=dict(mode='arcore',lat=12.,lon=77.,
            heading_deg=0,enable_osm=False,udp_port=port,
            filter_settings={'particles':100}))
        assert response.status_code==200,response.text
        sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            sender.sendto(payload(1000,0),('127.0.0.1',port))
            sender.sendto(payload(1100,1),('127.0.0.1',port))
            deadline=time.monotonic()+3
            state={}
            while time.monotonic()<deadline:
                state=client.get('/api/localization/state').json()
                if state.get('sequence',0)>=1:
                    break
                time.sleep(.03)
        finally:
            sender.close()
        assert state['sequence']==1,state
        assert state['motion']['source']=='arcore'
        assert state['motion']['forward_delta_m']==pytest.approx(1)
        assert state['vehicle']['lon']>77
        assert len(state['trajectory'])==2
        assert len(state['baseline_trajectory'])==2
        assert state['trajectory'][0]==[12.,77.]
        log_path=state['log_path']
        stopped=client.post('/api/localization/stop').json()
        assert stopped['status']=='stopped'
        final=client.get('/api/localization/state').json()
        assert final['trajectory']==state['trajectory']
        assert final['stream']['accepted_pose_updates']==1
        rows=[json.loads(line) for line in open(log_path,encoding='utf-8')]
        assert sum(row.get('type')=='raw_pose' for row in rows)==2
        assert any(row.get('type')=='update' for row in rows)


def test_arcore_api_stays_responsive_when_phone_is_silent():
    from particlefilterbackend.motion_api import arcore_runtime
    arcore_runtime.stop()
    probe=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    probe.bind(('127.0.0.1',0));port=probe.getsockname()[1];probe.close()
    with TestClient(app) as client:
        response=client.post('/api/localization/start',json=dict(mode='arcore',lat=12.,lon=77.,
            enable_osm=False,udp_port=port,filter_settings={'particles':100}))
        assert response.status_code==200
        time.sleep(.15)
        tick=time.monotonic()
        state=client.get('/api/localization/state')
        assert state.status_code==200
        assert time.monotonic()-tick<.5
        assert state.json()['stream']['status']=='listening'
        assert client.post('/api/localization/stop').status_code==200
