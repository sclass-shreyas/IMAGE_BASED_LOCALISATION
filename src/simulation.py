"""Route-free metric motion simulator for repeatable particle-filter checks."""
import math
import numpy as np


def wrap(angle):
    return (angle + np.pi) % (2 * np.pi) - np.pi


def parse_motion_sequence(value):
    """Parse `forward:10,left:90,forward:10`; turns are signed degrees."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Provide a motion sequence such as forward:10,left:90,forward:10")
    result = []
    for item in value.split(","):
        try:
            action, amount = item.strip().split(":", 1)
            amount = float(amount)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid simulation step {item!r}; use action:value") from exc
        action = action.lower().strip()
        if action not in {"forward", "reverse", "left", "right"} or not math.isfinite(amount) or amount <= 0:
            raise ValueError(f"Invalid simulation step {item!r}")
        if len(result) >= 100:
            raise ValueError("Simulation sequence is limited to 100 steps")
        result.append((action, amount))
    return result


class MotionSequenceSimulator:
    """Emit noisy metric deltas and separate synthetic reference positions."""
    def __init__(self, frame, start_lat, start_lon, heading_deg, sequence,
                 speed_mps=2.0, dt=0.1, noise_m=0.01, yaw_drift_rad_s=0.002, seed=1):
        self.frame = frame
        self.position = np.asarray(frame.xy(start_lat, start_lon), dtype=float)
        self.heading = math.radians(heading_deg)
        self.steps = parse_motion_sequence(sequence)
        self.speed, self.dt = speed_mps, dt
        self.noise_m, self.yaw_drift = noise_m, yaw_drift_rad_s
        self.rng = np.random.default_rng(seed)
        self.step_index, self.progress, self.timestamp, self.distance = 0, 0.0, 0.0, 0.0
        self.turn_rate = math.radians(90)

    def step(self):
        while self.step_index < len(self.steps):
            action, amount = self.steps[self.step_index]
            is_turn = action in {"left", "right"}
            rate = self.turn_rate if is_turn else self.speed
            duration = math.radians(amount) / rate if is_turn else amount / rate
            interval = min(self.dt, duration - self.progress)
            if interval <= 1e-9:
                self.step_index += 1
                self.progress = 0.0
                continue
            forward = 0.0
            yaw = 0.0
            if is_turn:
                yaw = interval * self.turn_rate * (1 if action == "left" else -1)
            else:
                forward = interval * self.speed * (1 if action == "forward" else -1)
                self.position += np.array([forward * math.cos(self.heading), forward * math.sin(self.heading)])
                self.distance += abs(forward)
            self.heading = float(wrap(self.heading + yaw))
            self.progress += interval
            self.timestamp += interval
            packet = dict(timestamp_s=self.timestamp, delta_time_s=interval, motion_valid=True,
                right_delta_m=float(self.rng.normal(0, self.noise_m)),
                forward_delta_m=forward + float(self.rng.normal(0, self.noise_m)),
                yaw_delta_rad=yaw + self.yaw_drift * interval, confidence=.9,
                source="simulation", status="ok", tracked_features=0, inlier_ratio=None)
            ll = self.frame.latlon(*self.position)
            reference = dict(lat=float(ll[0]), lon=float(ll[1]),
                heading_deg=float(math.degrees(self.heading) % 360), distance_m=self.distance,
                source="simulated_ground_truth")
            if self.progress >= duration - 1e-9:
                self.step_index += 1
                self.progress = 0.0
            return packet, reference
        return None
