"""One-time planar frame alignment from an explicitly straight initial movement.

This uses the user's heading/straight-start assumption, not OSM or reference GPS.
It estimates orientation only; lengths remain in the sender's reported metres.
"""
import math
import numpy as np


class StraightStartAlignment:
    def __init__(self, forward, right, minimum_distance=1.5):
        self.forward, self.right = forward.copy(), right.copy()
        self.up = np.cross(right, forward)
        self.minimum_distance = minimum_distance
        self.points = []
        self.first = self.last = None
        self.failure = None

    def feed(self, packet):
        if self.failure:
            return {'status': self.failure, 'failed': True}
        if self.first is None:
            self.first = self.last = packet
            self.points.append(np.zeros(2))
            return {'status': 'alignment_walk_straight', 'progress_m': 0.0}
        dt = (packet['ts']-self.last['ts'])/1000
        step = packet['position']-self.last['position']
        delta = packet['position']-self.first['position']
        elapsed = (packet['ts']-self.first['ts'])/1000
        rotation = 2*math.acos(float(np.clip(abs(np.dot(
            packet['quaternion'], self.first['quaternion'])), 0, 1)))
        reason = None
        if dt <= 0 or dt > 1:
            reason = 'alignment_packet_gap'
        elif np.linalg.norm(step) > .5 or np.linalg.norm(step)/dt > 5:
            reason = 'alignment_pose_jump'
        elif elapsed > 30:
            reason = 'alignment_timeout'
        elif rotation > math.radians(12):
            reason = 'alignment_phone_rotated'
        elif abs(np.dot(delta, self.up)) > .4:
            reason = 'alignment_vertical_motion_check_mount'
        if reason:
            self.failure = reason
            return {'status': reason, 'failed': True}
        self.last = packet
        xy = np.array([np.dot(delta, self.forward), np.dot(delta, self.right)])
        if np.linalg.norm(xy-self.points[-1]) > .005:
            self.points.append(xy)
        distance = float(np.linalg.norm(xy))
        result = {'status': 'alignment_walk_straight', 'progress_m': distance,
                  'required_m': self.minimum_distance}
        if distance < self.minimum_distance:
            return result
        points = np.array(self.points)
        direction = xy/distance
        along = points@direction
        lateral = points@np.array([-direction[1], direction[0]])
        rms = float(np.sqrt(np.mean(lateral**2)))
        backwards = float(max(0, -np.min(np.diff(along)))) if len(along)>1 else 0
        if len(points)<8 or rms>.12 or np.max(np.abs(lateral))>.3 or backwards>.2:
            self.failure = 'alignment_not_straight_or_unstable'
            return {'status': self.failure, 'failed': True, 'lateral_rms_m': rms}
        forward = direction[0]*self.forward + direction[1]*self.right
        right = np.cross(forward, self.up)
        return {**result, 'status': 'aligned', 'ready': True,
                'forward_vector': forward.tolist(), 'right_vector': right.tolist(),
                'duration_s': elapsed, 'lateral_rms_m': rms,
                'alignment_offset_deg': math.degrees(math.atan2(direction[1],direction[0]))}
