import numpy as np
import pytest
import networkx as nx
from shapely.geometry import LineString

from src.road_network import RoadNetwork
from particlefilterbackend.road_filter import RoadParticleFilter, advance_pose


def small_network():
    graph = nx.MultiDiGraph(crs="EPSG:4326")
    nodes = {0:(77.,12.),1:(77.001,12.),2:(77.002,12.),3:(77.001,12.001),
             4:(77.,12.0003),5:(77.002,12.0003)}
    for node,(lon,lat) in nodes.items():
        graph.add_node(node,x=lon,y=lat)
    for a,b in [(0,1),(1,2),(1,3),(4,5)]:
        coords=[(nodes[n][0],nodes[n][1]) for n in (a,b)]
        graph.add_edge(a,b,geometry=LineString(coords))
    return RoadNetwork(graph,(12.,77.))


def test_local_frame_composition_across_turn():
    pose=np.zeros(3)
    advance_pose(pose,dict(right_delta_m=0,forward_delta_m=10,yaw_delta_rad=np.pi/2))
    advance_pose(pose,dict(right_delta_m=0,forward_delta_m=5,yaw_delta_rad=0))
    np.testing.assert_allclose(pose,[10,5,np.pi/2],atol=1e-8)


def test_road_heading_and_disconnected_transition():
    net=small_network()
    xy=net.frame.xy([12.,12.,12.0006],[77.0005]*3)
    match=net.match(xy,np.array([0,np.pi,0]))
    assert match['loglike'][0]>match['loglike'][1]
    penalties=net.transition_penalty(np.array([0]),np.array([3]),np.array([50.]),np.array([50.]),2)
    assert penalties[0]<.1


def test_filter_missing_motion_expands_uncertainty_and_rejects_duplicate_time():
    pf=RoadParticleFilter(12.,77.,0,position_sigma_m=.1,heading_sigma_deg=0,enable_osm=False)
    before=pf.state()['vehicle']['uncertainty_meters']
    pf.step(dict(timestamp_s=1,delta_time_s=1,motion_valid=False))
    assert pf.state()['vehicle']['uncertainty_meters']>before+1
    with pytest.raises(ValueError,match='increase'):
        pf.step(dict(timestamp_s=1,motion_valid=False))


def test_filter_soft_road_constraint_keeps_connected_turn_possible():
    net=small_network()
    pf=RoadParticleFilter(12.,77.0005,0,network=net)
    for i in range(15):
        pf.step(dict(timestamp_s=i+1,delta_time_s=1,motion_valid=True,confidence=.5,
                     forward_delta_m=2,right_delta_m=0,yaw_delta_rad=0))
    state=pf.state()
    assert state['diagnostics']['road_status']=='weighted'
    assert np.isfinite(pf.weights).all() and pf.weights.sum()==pytest.approx(1)
    assert state['distance_m']==pytest.approx(30)
