"""Conservative display validation; never alters or snaps a filter estimate."""
import math
import numpy as np
from shapely.geometry import LineString
from shapely.ops import unary_union


class RoadTrail:
    def __init__(self, network, corridor_m=7.0):
        self.network = network
        self.corridor_m = corridor_m
        self.corridor = unary_union([LineString(e['xy']).buffer(corridor_m) for e in network.edges])
        self.segments = []
        self.previous = None
        self.contiguous = False
        self.rejected = 0
        self.status = 'waiting_for_motion'
        self.last_valid_time = None
        self.acceleration_rejections = 0

    def break_path(self, reason='motion_missing'):
        self.previous = None
        self.contiguous = False
        self.status = reason
        self.acceleration_rejections = 0

    def reject_motion(self, reason, timestamp_s):
        """Hold through at most two transient rejects, never a tracking gap."""
        self.acceleration_rejections += 1
        age = (timestamp_s - self.last_valid_time
               if self.last_valid_time is not None else float('inf'))
        if (reason == 'excessive_acceleration' and self.previous is not None
                and self.acceleration_rejections <= 2 and 0 <= age <= .5):
            self.status = 'holding_after_acceleration_rejection'
            return
        self.break_path(reason)

    def add(self, lat, lon, heading_deg, timestamp_s=None):
        if self.acceleration_rejections and timestamp_s is not None:
            age = timestamp_s - self.last_valid_time
            if not 0 <= age <= .5:
                self.break_path('motion_gap')
        self.acceleration_rejections = 0
        self.last_valid_time = timestamp_s
        current = (np.asarray(self.network.frame.xy(lat, lon)), [lat,lon])
        if self.previous is None:
            self.previous = current
            return
        old = self.previous
        delta = current[0]-old[0]
        # Accumulate very small endpoint changes before checking travel direction.
        if np.linalg.norm(delta)<.2:
            return
        self.previous = current
        bearing = math.atan2(delta[1],delta[0])
        heading = math.radians(heading_deg)
        angle = abs(math.atan2(math.sin(bearing-heading),math.cos(bearing-heading)))
        match = self.network.match(np.array([old[0],current[0]]),np.array([bearing,bearing]))
        ids = match['edge_ids']
        e0,e1 = (self.network.edges[int(i)] for i in ids)
        connected = ids[0]==ids[1] or e0['v']==e1['u']
        directions = np.abs(np.arctan2(np.sin(bearing-match['headings']),np.cos(bearing-match['headings'])))
        reason = None
        if angle>math.pi/3:
            reason='heading_motion_conflict'
        elif np.any(match['distance']>self.corridor_m) or not self.corridor.covers(LineString([old[0],current[0]])):
            reason='outside_road_corridor'
        elif not connected:
            reason='unconfirmed_road_transition'
        elif np.any(directions>math.pi/3):
            reason='road_direction_conflict'
        if reason:
            self.rejected+=1
            self.contiguous=False
            self.status=reason
            return
        if self.contiguous and self.segments:
            self.segments[-1].append(current[1])
        else:
            self.segments.append([old[1],current[1]])
        self.contiguous=True
        self.status='road_corridor_checked'
        # Bound memory without connecting separately validated pieces.
        while sum(len(s) for s in self.segments)>5000:
            self.segments.pop(0)

    def state(self):
        return dict(segments=[list(s) for s in self.segments], status=self.status,
                    rejected_segments=self.rejected, corridor_m=self.corridor_m,
                    policy='Display check only; gaps are unsupported motion, not a reconstructed route')
