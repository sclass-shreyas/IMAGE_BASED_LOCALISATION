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


def test_transient_acceleration_preserves_small_motion_anchor():
    trail = RoadTrail(small_network())
    trail.add(12, 77.0001, 0, 0)
    trail.add(12, 77.000101, 0, .1)
    trail.reject_motion('excessive_acceleration', .15)
    trail.add(12, 77.000103, 0, .2)
    assert len(trail.segments) == 1


def test_long_or_repeated_rejection_breaks_anchor():
    for times in [[.1, .2, .3], [.6]]:
        trail = RoadTrail(small_network())
        trail.add(12, 77.0001, 0, 0)
        for t in times:
            trail.reject_motion('excessive_acceleration', t)
        assert trail.previous is None
    trail.add(12, 77.0001, 0, 1)
    trail.reject_motion('excessive_acceleration', 1.1)
    trail.add(12, 77.0002, 0, 1.6)
    assert trail.segments == []


def test_tracking_failures_always_break_anchor():
    for reason in ['pose_jump', 'pose_timeout', 'pose_time_gap', 'realignment_required']:
        trail = RoadTrail(small_network())
        trail.add(12, 77.0001, 0, 0)
        trail.reject_motion(reason, .1)
        trail.add(12, 77.0002, 0, .2)
        assert trail.segments == []


def test_transient_rejection_does_not_bypass_road_checks():
    trail = RoadTrail(small_network())
    trail.add(12, 77.0002, 90, 0)
    trail.reject_motion('excessive_acceleration', .1)
    trail.add(12.0003, 77.0002, 90, .2)
    assert trail.segments == []
    assert trail.rejected == 1
