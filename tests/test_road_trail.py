from src.road_trail import RoadTrail
from test_motion_localization import small_network


def test_road_trail_accepts_eastbound_and_breaks_on_missing_motion():
    trail=RoadTrail(small_network())
    trail.add(12,77.0001,0)
    trail.add(12,77.0002,0)
    assert len(trail.state()['segments'])==1
    trail.break_path()
    trail.add(12,77.0003,0)
    trail.add(12,77.0004,0)
    assert len(trail.state()['segments'])==2


def test_road_trail_rejects_heading_conflict_without_snapping():
    trail=RoadTrail(small_network())
    trail.add(12,77.0001,180)
    trail.add(12,77.0002,180)
    assert trail.state()['segments']==[]
    assert trail.state()['status']=='heading_motion_conflict'


def test_road_trail_does_not_draw_off_road_segment():
    trail=RoadTrail(small_network())
    trail.add(12,77.0002,90)
    trail.add(12.0003,77.0002,90)
    assert trail.state()['segments']==[]
    assert trail.state()['rejected_segments']==1
