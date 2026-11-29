"""AR Teleop UDP packet receiver and vehicle-frame motion adapter.

The mapping from phone tool axes to vehicle axes must be verified on the mounted
device. The adapter deliberately requires forward and right axis choices.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import queue
import socket
from threading import Event, Lock, Thread
import time

import numpy as np
from src.arcore_alignment import StraightStartAlignment


POSE_FIELDS = ("ts", "tx", "ty", "tz", "qx", "qy", "qz", "qw")


class PacketError(ValueError):
    pass


def decode_pose(data: bytes) -> dict:
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PacketError("invalid_json") from exc
    if not isinstance(raw, dict) or any(k not in raw for k in POSE_FIELDS):
        raise PacketError("missing_pose_fields")
    try:
        if any(isinstance(raw[k], bool) for k in POSE_FIELDS):
            raise ValueError("boolean is not a pose number")
        values = {k: float(raw[k]) for k in POSE_FIELDS}
    except (TypeError, ValueError, OverflowError) as exc:
        raise PacketError("non_numeric_pose") from exc
    if not all(math.isfinite(v) for v in values.values()):
        raise PacketError("non_finite_pose")
    if values["ts"] < 0 or values["ts"] > 9e15:
        raise PacketError("invalid_sender_timestamp")
    position = np.array([values["tx"], values["ty"], values["tz"]])
    if np.max(np.abs(position)) > 1e5:
        raise PacketError("position_out_of_range")
    q = np.array([values["qx"], values["qy"], values["qz"], values["qw"]])
    norm = float(np.linalg.norm(q))
    if not 1e-6 <= norm <= 1e3:
        raise PacketError("invalid_quaternion_norm")
    q /= norm
    values.update(position=position, quaternion=q,
                  play=_strict_flag(raw.get("play", False), "play"),
                  calibrate=_strict_flag(raw.get("calibrate", False), "calibrate"), raw=raw)
    return values


def _strict_flag(value, name):
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    raise PacketError(f"invalid_{name}_flag")


_AXIS = {"+X": np.array([1., 0., 0.]), "-X": np.array([-1., 0., 0.]),
         "+Y": np.array([0., 1., 0.]), "-Y": np.array([0., -1., 0.]),
         "+Z": np.array([0., 0., 1.]), "-Z": np.array([0., 0., -1.])}


@dataclass
class AdapterSettings:
    forward_axis: str = "-Y"
    right_axis: str = "-X"
    yaw_sign: int = 1
    max_interval_s: float = 1.0
    max_speed_mps: float = 15.0
    max_acceleration_mps2: float = 12.0
    acceleration_window_s: float = 0.25
    acceleration_mode: str = "per_frame"
    max_yaw_rate_rad_s: float = 3.5
    stationary_position_epsilon_m: float = 0.001
    stationary_yaw_epsilon_rad: float = 0.001
    align_forward_on_start: bool = False
    halt_on_pose_jump: bool = False

    def axes(self):
        if self.forward_axis not in _AXIS or self.right_axis not in _AXIS:
            raise ValueError("forward/right axes must be one of +/-X, +/-Y, +/-Z")
        forward, right = _AXIS[self.forward_axis], _AXIS[self.right_axis]
        if abs(float(np.dot(forward, right))) > 1e-9:
            raise ValueError("forward and right axes must be perpendicular")
        up = np.cross(right, forward)
        return forward, right, up


def _rotate(q, v):
    # Unit quaternion in xyzw order, interpreted as an active rotation.
    qv, qw = q[:3], q[3]
    return v + 2.0 * np.cross(qv, np.cross(qv, v) + qw * v)


def _wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


class ArcoreMotionAdapter:
    """Convert calibrated-origin pose differences to local vehicle deltas."""
    def __init__(self, initial_heading_deg: float, settings: AdapterSettings | None = None):
        if not math.isfinite(initial_heading_deg):
            raise ValueError("initial heading must be finite")
        self.settings = settings or AdapterSettings()
        if self.settings.acceleration_mode not in {"per_frame", "windowed"}:
            raise ValueError("acceleration_mode must be per_frame or windowed")
        if not math.isfinite(self.settings.acceleration_window_s) or self.settings.acceleration_window_s <= 0:
            raise ValueError("acceleration_window_s must be finite and positive")
        self.forward_axis, self.right_axis, self.up_axis = self.settings.axes()
        self.nominal_heading = math.radians(initial_heading_deg)
        self._initial_heading = self.nominal_heading
        self.previous = None
        self.last_sender_timestamp = None
        self.previous_speed = None
        self._reset_acceleration()
        self.needs_realign = False
        self.duplicate_poses = 0
        self.unique_poses = 0
        self.accepted_updates = 0
        self.rejected = 0
        self.discontinuities = 0
        self.alignment = (StraightStartAlignment(self.forward_axis, self.right_axis)
                          if self.settings.align_forward_on_start else None)
        self.alignment_result = None

    def _reset_acceleration(self):
        self._window_dt = 0.0
        self._window_displacement = np.zeros(2)
        self._previous_window = None

    def _window_acceleration(self, forward_cal, right_cal, dt):
        """Compare average velocities of adjacent sender-time windows.

        Fixed calibrated-frame vectors avoid treating body-axis rotation as
        acceleration. This is a delayed plausibility check, not pose smoothing:
        previously emitted motion is never retroactively changed.
        """
        # Restore the earlier conservative gate by default: field-log replay
        # showed that the experimental window admitted substantially more drift.
        if self.settings.acceleration_mode == "per_frame":
            if self.previous_speed is None or dt <= 0.03:
                return None
            speed = math.hypot(forward_cal, right_cal) / dt
            return abs(speed-self.previous_speed) / dt
        self._window_dt += dt
        self._window_displacement += (forward_cal, right_cal)
        if self._window_dt + 1e-9 < self.settings.acceleration_window_s:
            return None
        velocity = self._window_displacement / self._window_dt
        acceleration = None
        if self._previous_window is not None:
            old_velocity, old_dt = self._previous_window
            acceleration = float(np.linalg.norm(velocity-old_velocity) /
                                 (0.5*(old_dt+self._window_dt)))
        self._previous_window = (velocity.copy(), self._window_dt)
        self._window_dt = 0.0
        self._window_displacement.fill(0)
        return acceleration

    def _invalid(self, packet, host_s, reason, dt=0.0, rebaseline=False):
        self.rejected += 1
        if reason in {"pose_jump", "excessive_acceleration", "excessive_yaw_rate"}:
            self.discontinuities += 1
        if self.settings.halt_on_pose_jump and reason in {'pose_jump', 'pose_time_gap', 'excessive_yaw_rate'}:
            self.needs_realign = True
        if rebaseline:
            self.previous = packet
            self.previous_speed = None
            self._reset_acceleration()
        return dict(timestamp_s=host_s, delta_time_s=max(dt, 0.0),
                    forward_delta_m=0.0, right_delta_m=0.0, yaw_delta_rad=0.0,
                    motion_valid=False, confidence=0.0, source="arcore", status=reason,
                    sender_timestamp_ms=packet["ts"])

    def process(self, packet: dict, host_s: float):
        """Return (motion-or-None, diagnostics). None motion means exact duplicate."""
        if not math.isfinite(host_s) or host_s < 0:
            raise ValueError("host_s must be finite and nonnegative")
        # Packet cadence can exceed pose cadence. Validate arrival ordering
        # separately from the timestamp of the last integrated pose.
        if self.last_sender_timestamp is not None and packet["ts"] <= self.last_sender_timestamp:
            return self._invalid(packet, host_s, "duplicate_or_out_of_order_timestamp"), {
                "status": "duplicate_or_out_of_order_timestamp", "unique_pose": False}
        self.last_sender_timestamp = packet["ts"]
        if packet.get("calibrate"):
            if self.previous is None and (self.alignment is None or self.alignment.first is None):
                if self.alignment is not None:
                    return None, self.alignment.feed(packet)
                self.previous = packet
                return None, {"status": "origin_set", "unique_pose": True}
            self.previous = packet
            self.previous_speed = None
            self.needs_realign = True
            return self._invalid(packet, host_s, "calibration_reset_realign_required", rebaseline=True), {
                "status": "calibration_reset_realign_required", "unique_pose": True}
        if self.needs_realign:
            self.previous = packet
            return self._invalid(packet, host_s, "realignment_required", rebaseline=True), {
                "status": "realignment_required", "unique_pose": True}
        if self.alignment is not None and self.alignment_result is None:
            alignment = self.alignment.feed(packet)
            if alignment.get('failed'):
                self.needs_realign = True
                return self._invalid(packet, host_s, alignment['status'], rebaseline=True), alignment
            if not alignment.get('ready'):
                return None, {**alignment, 'unique_pose': False}
            self.alignment_result = alignment
            self.forward_axis = np.array(alignment['forward_vector'])
            self.right_axis = np.array(alignment['right_vector'])
            # The first segment is explicitly assumed straight along the user's
            # initial heading. Include its measured length exactly once.
            q0, q1 = self.alignment.first['quaternion'], packet['quaternion']
            f0, f1 = _rotate(q0, self.forward_axis), _rotate(q1, self.forward_axis)
            f0 -= self.up_axis*np.dot(f0,self.up_axis)
            f1 -= self.up_axis*np.dot(f1,self.up_axis)
            yaw = self.settings.yaw_sign*math.atan2(float(np.dot(self.up_axis,np.cross(f0,f1))),float(np.dot(f0,f1)))
            self.previous = packet
            self.previous_speed = alignment['progress_m']/alignment['duration_s']
            self.nominal_heading = _wrap(self.nominal_heading+yaw)
            self.accepted_updates += 1
            self.unique_poses += 1
            motion = dict(timestamp_s=host_s, delta_time_s=alignment['duration_s'],
                          forward_delta_m=alignment['progress_m'], right_delta_m=0.,
                          yaw_delta_rad=yaw, motion_valid=True, confidence=0.,
                          source='arcore', status='aligned_initial_segment',
                          sender_timestamp_ms=packet['ts'], alignment=alignment)
            return motion, {**alignment, 'unique_pose': True}
        if self.previous is None:
            self.previous = packet
            self.unique_poses += 1
            return None, {"status": "origin_set", "unique_pose": True}

        prev = self.previous
        dt = (packet["ts"] - prev["ts"]) / 1000.0
        if dt <= 0:
            return self._invalid(packet, host_s, "duplicate_or_out_of_order_timestamp"), {
                "status": "duplicate_or_out_of_order_timestamp", "unique_pose": False}

        dp = packet["position"] - prev["position"]
        q0, q1 = prev["quaternion"], packet["quaternion"]
        f0, f1 = _rotate(q0, self.forward_axis), _rotate(q1, self.forward_axis)
        f0 -= self.up_axis * np.dot(f0, self.up_axis)
        f1 -= self.up_axis * np.dot(f1, self.up_axis)
        n0, n1 = np.linalg.norm(f0), np.linalg.norm(f1)
        if n0 < 1e-6 or n1 < 1e-6:
            self.previous = packet
            self.needs_realign = True
            return self._invalid(packet, host_s, "orientation_projection_failed", dt, True), {
                "status": "orientation_projection_failed", "unique_pose": True}
        f0, f1 = f0/n0, f1/n1
        yaw = self.settings.yaw_sign * math.atan2(
            float(np.dot(self.up_axis, np.cross(f0, f1))),
            float(np.clip(np.dot(f0, f1), -1, 1)))
        # Translation is expressed in the calibrated tool frame. Ignore the
        # component along vehicle-up; retain it for diagnostics only.
        forward_cal = float(np.dot(dp, self.forward_axis))
        right_cal = float(np.dot(dp, self.right_axis))
        vertical = float(np.dot(dp, self.up_axis))
        moved = np.linalg.norm(dp) > self.settings.stationary_position_epsilon_m
        turned = abs(yaw) > self.settings.stationary_yaw_epsilon_rad
        if not moved and not turned:
            self.duplicate_poses += 1
            return None, {"status": "duplicate_pose", "unique_pose": False,
                          "vertical_delta_m": vertical, "sender_dt_s": dt}
        # Keep the previous pose through repeated/sub-threshold packets. This
        # preserves both elapsed time and small increments until measurable.
        self.previous = packet
        self.unique_poses += 1
        if dt > self.settings.max_interval_s:
            return self._invalid(packet, host_s, "pose_time_gap", dt, True), {
                "status": "pose_time_gap", "unique_pose": True, "vertical_delta_m": vertical}

        # Convert absolute displacement in the calibrated start frame into E/N,
        # then into body coordinates at the previous estimated heading.
        h0 = self.nominal_heading
        # _initial_heading is fixed so calibrated-frame translations and
        # accumulated AR orientation share one geographic reference.
        east = forward_cal * math.cos(self._initial_heading) + right_cal * math.sin(self._initial_heading)
        north = forward_cal * math.sin(self._initial_heading) - right_cal * math.cos(self._initial_heading)
        forward = east * math.cos(h0) + north * math.sin(h0)
        right = east * math.sin(h0) - north * math.cos(h0)
        distance = math.hypot(forward, right)
        speed = distance / dt
        if speed > self.settings.max_speed_mps:
            return self._invalid(packet, host_s, "pose_jump", dt, True), {
                "status": "pose_jump", "unique_pose": True, "implied_speed_mps": speed,
                "vertical_delta_m": vertical}
        if abs(yaw) / dt > self.settings.max_yaw_rate_rad_s:
            # Treat an isolated orientation jump as a bad increment, not a
            # permanent tracking failure. _invalid(..., rebaseline=True)
            # makes this pose the new reference and clears previous_speed;
            # the next fresh pose can then produce motion normally.
            return self._invalid(packet, host_s, "excessive_yaw_rate", dt, True), {
                "status": "excessive_yaw_rate_rebaselined", "unique_pose": True,
                "vertical_delta_m": vertical}
        acceleration = self._window_acceleration(forward_cal, right_cal, dt)
        if acceleration is not None and acceleration > self.settings.max_acceleration_mps2:
            return self._invalid(packet, host_s, "excessive_acceleration", dt, True), {
                "status": "excessive_acceleration", "unique_pose": True,
                "implied_speed_mps": speed, "window_acceleration_mps2": acceleration,
                "acceleration_window_s": self.settings.acceleration_window_s,
                "acceleration_mode": self.settings.acceleration_mode,
                "vertical_delta_m": vertical}
        self.previous_speed = speed
        self.nominal_heading = _wrap(h0 + yaw)
        motion = dict(timestamp_s=host_s, delta_time_s=dt,
                      forward_delta_m=forward, right_delta_m=right,
                      yaw_delta_rad=yaw, motion_valid=True,
                      # AR Teleop does not send a tracking-quality score.
                      confidence=0.0,
                      source="arcore", sender_timestamp_ms=packet["ts"],
                      vertical_delta_m=vertical, status="ok")
        self.accepted_updates += 1
        return motion, {"status": "ok", "unique_pose": True,
                        "window_acceleration_mps2": acceleration,
                        "acceleration_window_s": self.settings.acceleration_window_s,
                        "acceleration_mode": self.settings.acceleration_mode,
                        "implied_speed_mps": speed, "vertical_delta_m": vertical,
                        "accepted": self.accepted_updates, "rejected": self.rejected,
                        "duplicates": self.duplicate_poses,
                        "discontinuities": self.discontinuities}


class ArcoreUdpReceiver:
    """Non-blocking API UDP receiver; queue is bounded and drops stale backlog."""
    def __init__(self, port=5005, on_raw=None, queue_size=512):
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("UDP port must be from 1 to 65535")
        self.port = port
        self.on_raw = on_raw
        self.queue = queue.Queue(maxsize=queue_size)
        self.stop_event = Event()
        self.thread = None
        self.sock = None
        self.lock = Lock()
        self.stats = dict(status="idle", packets_received=0, malformed_packets=0,
                          queue_overflows=0, last_receive_s=None, last_error=None)
        self._receive_times = []

    def start(self):
        if self.thread and self.thread.is_alive():
            raise RuntimeError("AR Teleop receiver is already running")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.1)
        try:
            sock.bind(("0.0.0.0", self.port))
        except OSError:
            sock.close()
            raise
        self.sock = sock
        self.stop_event.clear()
        with self.lock:
            self.stats.update(status="listening", packets_received=0, malformed_packets=0,
                              queue_overflows=0, last_receive_s=None, last_error=None)
        self.thread = Thread(target=self._run, name="arcore-udp", daemon=True)
        self.thread.start()
        return self

    def _run(self):
        while not self.stop_event.is_set():
            try:
                data, address = self.sock.recvfrom(8192)
            except socket.timeout:
                continue
            except OSError as exc:
                if not self.stop_event.is_set():
                    with self.lock:
                        self.stats.update(status="error", last_error=str(exc))
                break
            now = time.monotonic()
            try:
                packet = decode_pose(data)
                event = dict(packet=packet, host_receive_monotonic=now,
                             sender=address[0], raw_text=data.decode("utf-8", errors="replace"))
            except PacketError as exc:
                event = dict(packet=None, error=str(exc), host_receive_monotonic=now,
                             sender=address[0], raw_text=data.decode("utf-8", errors="replace"))
            with self.lock:
                self.stats["packets_received"] += 1
                self.stats["last_receive_s"] = now
                if event["packet"] is None:
                    self.stats["malformed_packets"] += 1
                self._receive_times.append(now)
                self._receive_times = [t for t in self._receive_times if now - t <= 1.0]
            if self.on_raw:
                try:
                    self.on_raw(event)
                except Exception as exc:
                    with self.lock:
                        self.stats["last_error"] = f"raw logger: {exc}"
            try:
                self.queue.put_nowait(event)
            except queue.Full:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    pass
                with self.lock:
                    self.stats["queue_overflows"] += 1
                try:
                    self.queue.put_nowait(event)
                except queue.Full:
                    pass
        with self.lock:
            if self.stats["status"] != "error":
                self.stats["status"] = "stopped"

    def receive(self, timeout=0.1):
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def status(self):
        with self.lock:
            now = time.monotonic()
            self._receive_times = [t for t in self._receive_times if now - t <= 1.0]
            result = dict(self.stats)
            result["packet_rate_hz"] = len(self._receive_times)
            last = result["last_receive_s"]
            age = None if last is None else max(0.0, now - last)
            result["last_packet_age_s"] = age
            if result["status"] == "listening" and age is not None:
                result["status"] = "stale" if age > 1.5 else "receiving"
            return result

    def close(self):
        self.stop_event.set()
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        if self.thread:
            self.thread.join(timeout=1.0)
        self.sock = None
