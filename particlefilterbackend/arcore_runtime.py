"""AR Teleop receiver session feeding the shared metric road particle filter."""
from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Event, Lock, RLock, Thread
import time
import uuid

import numpy as np

from src.arcore_receiver import ArcoreMotionAdapter, ArcoreUdpReceiver, AdapterSettings
from src.road_network import RoadNetwork, load_graph
from src.road_trail import RoadTrail
from src.osm_matching import config
from .road_filter import RoadParticleFilter, FilterSettings


class ArcoreRuntime:
    def __init__(self):
        self.lock = RLock()
        self.log_lock = Lock()
        self.stop_event = Event()
        self.thread = None
        self.receiver = None
        self.log = None
        self.network = None
        self.area_center, self.area_radius = config.AREA_CENTER, config.AREA_RADIUS_M
        self.latest = {"status": "idle", "vehicle": None}
        self.paused = False
        self.started_at = None
        self.unique_times = deque()
        self.last_valid_receive = None
        self.last_missing_update = None
        self.last_update_monotonic = None
        self.trajectory = deque(maxlen=5000)
        self.baseline_trajectory = deque(maxlen=5000)
        self.road_trail = None

    def _write(self, row):
        if self.log:
            with self.log_lock:
                self.log.write(json.dumps(row, allow_nan=False) + "\n")
                self.log_rows += 1
                if row.get("type") == "update" or self.log_rows % 120 == 0:
                    self.log.flush()

    def start(self, request):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError("Stop the current session before starting another")
        if request["enable_osm"]:
            if self.network is None:
                self.network = RoadNetwork(load_graph(self.area_center, self.area_radius), self.area_center)
            network = self.network
        else:
            network = None
        pf = RoadParticleFilter(request["lat"], request["lon"], request["heading_deg"],
            request["position_sigma_m"], request["heading_sigma_deg"], network,
            request["enable_osm"], FilterSettings(**request["filter_settings"]), request["seed"])
        self.road_trail = RoadTrail(network) if network is not None else None
        if self.road_trail:
            self.road_trail.add(request['lat'],request['lon'],request['heading_deg'])
        session_id = str(uuid.uuid4())
        logdir = config.PROJECT_ROOT / "results" / "sessions"
        logdir.mkdir(parents=True, exist_ok=True)
        logpath = logdir / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{session_id[:8]}.jsonl"
        log = logpath.open("w", encoding="utf-8")
        metadata = dict(request)
        # Record effective defaults so later replays can identify the algorithm
        # used even if the dashboard omitted adapter options.
        metadata['arcore_settings'] = vars(AdapterSettings(**request['arcore_settings'])).copy()
        metadata.update(schema_version=2, session_id=session_id, input_source="ar_teleop_udp",
                        initial_pose=[request["lat"], request["lon"], request["heading_deg"]],
                        map_area=dict(center=self.area_center, radius_m=self.area_radius),
                        reference_policy="no GNSS input; raw AR Teleop packets retained")
        log.write(json.dumps({"type": "metadata", "config": metadata}) + "\n")
        log.flush()
        settings = AdapterSettings(**request["arcore_settings"])
        adapter = ArcoreMotionAdapter(request["heading_deg"], settings)
        self.log = log
        self.log_rows = 1
        self.stop_event.clear()
        self.paused = False
        self.started_at = time.monotonic()
        self.trajectory.clear()
        self.baseline_trajectory.clear()
        self.trajectory.append([request['lat'], request['lon']])
        self.baseline_trajectory.append([request['lat'], request['lon']])
        self.unique_times.clear()
        self.last_valid_receive = None
        self.last_missing_update = None
        self.last_update_monotonic = None
        self.latest = dict(status="starting", mode="arcore", session_id=session_id,
                           sequence=0, log_path=str(logpath), vehicle=None, stream={},
                           enable_osm=request["enable_osm"],
                           network_source=network.source if network else None)
        # Bind synchronously so port conflicts are reported by the start API.
        try:
            self.receiver = ArcoreUdpReceiver(request["udp_port"], on_raw=self._raw_packet).start()
        except Exception:
            log.close()
            self.log = None
            raise
        self.pf, self.adapter, self.request = pf, adapter, request
        self.thread = Thread(target=self._run, name="arcore-localization", daemon=True)
        self.thread.start()
        return dict(self.latest)

    def _raw_packet(self, event):
        host_s = max(0.0, event["host_receive_monotonic"] - (self.started_at or event["host_receive_monotonic"]))
        self._write({"type": "raw_pose", "host_receive_s": host_s,
                     "sender": event.get("sender"), "raw_text": event.get("raw_text"),
                     "parse_error": event.get("error")})

    def _publish_motion(self, motion, adapter_status):
        now = max(0.0, time.monotonic() - self.started_at)
        if motion is None:
            with self.lock:
                self.latest.update(adapter=adapter_status, stream=self._stream_state())
            return
        motion["timestamp_s"] = max(now, (self.pf.last_timestamp or 0.0) + 1e-6)
        result = self.pf.step(motion)
        with self.lock:
            self.latest.update(result)
            self.latest['alignment'] = self.adapter.alignment_result
            if motion.get('motion_valid'):
                self.trajectory.append([result['vehicle']['lat'],result['vehicle']['lon']])
                self.baseline_trajectory.append([result['baseline']['lat'],result['baseline']['lon']])
                if self.road_trail:
                    v=result['vehicle']
                    self.road_trail.add(v['lat'],v['lon'],v['heading_deg'],motion['timestamp_s'])
            elif self.road_trail:
                self.road_trail.reject_motion(motion.get('status','motion_missing'),motion['timestamp_s'])
            self.latest.update(status="paused" if self.paused else "running",
                mode="arcore", session_id=self.latest["session_id"],
                log_path=self.latest["log_path"], enable_osm=self.request["enable_osm"],
                network_source=self.network.source if self.network else None,
                sequence=self.latest.get("sequence", 0) + 1,
                timestamp_s=motion["timestamp_s"], motion=motion, adapter=adapter_status,
                stream=self._stream_state(), paused=self.paused)
            if self.last_update_monotonic is not None:
                self.latest["particle_filter_rate_hz"] = 1.0/max(1e-6, time.monotonic()-self.last_update_monotonic)
            self.last_update_monotonic = time.monotonic()
            result_state = dict(self.latest)
        result_state.pop("particles", None)
        self._write({"type": "update", **result_state})

    def _stream_state(self):
        if not self.receiver:
            return {**self.latest.get('stream', {}), "status": "stopped"}
        stream = self.receiver.status()
        now = time.monotonic()
        while self.unique_times and now-self.unique_times[0] > 1.0:
            self.unique_times.popleft()
        stream["unique_pose_rate_hz"] = len(self.unique_times)
        stream["particle_filter_rate_hz"] = self.latest.get("particle_filter_rate_hz", 0.0)
        if hasattr(self, "adapter"):
            stream["accepted_pose_updates"] = self.adapter.accepted_updates
            stream["rejected_pose_updates"] = self.adapter.rejected
            stream["duplicate_poses"] = self.adapter.duplicate_poses
            stream["discontinuities"] = self.adapter.discontinuities
        return stream

    def _run(self):
        try:
            self.latest.update(self.pf.state())
            self.latest.update(status="running", initialization="waiting for first AR Teleop pose")
            while not self.stop_event.is_set():
                event = self.receiver.receive(0.1) if self.receiver else None
                now = time.monotonic()
                if event is None:
                    if (self.pf.last_timestamp is not None and self.last_valid_receive is not None
                            and now-self.last_valid_receive >= 0.5 and not self.paused
                            and (self.last_missing_update is None or now-self.last_missing_update >= 0.5)):
                        host_s = now - self.started_at
                        motion = dict(timestamp_s=host_s, delta_time_s=now-self.last_valid_receive,
                                      forward_delta_m=0., right_delta_m=0., yaw_delta_rad=0.,
                                      motion_valid=False, confidence=0., source="arcore",
                                      status="pose_timeout")
                        self._publish_motion(motion, {"status": "pose_timeout", "unique_pose": False})
                        self.last_missing_update = now
                    with self.lock:
                        self.latest["stream"] = self._stream_state()
                    continue
                if event["packet"] is None:
                    with self.lock:
                        self.latest.update(adapter={"status": event["error"]}, stream=self._stream_state())
                    continue
                packet = event["packet"]
                self.last_valid_receive = event["host_receive_monotonic"]
                host_s = max(0.0, event["host_receive_monotonic"] - self.started_at)
                if packet["calibrate"]:
                    motion, diagnostics = self.adapter.process(packet, host_s)
                    with self.lock:
                        self.latest.update(adapter=diagnostics, stream=self._stream_state())
                    if motion is not None:
                        self._publish_motion(motion, diagnostics)
                    continue
                if not packet["play"]:
                    self.adapter.previous = None
                    with self.lock:
                        self.latest.update(adapter={"status": "waiting_for_play", "unique_pose": False},
                                           stream=self._stream_state())
                    continue
                if self.paused:
                    # Keep receiving/logging, but don't advance adapter heading
                    # while the filter is paused. Resume will take a fresh origin.
                    self.adapter.previous = None
                    with self.lock:
                        self.latest.update(adapter={"status": "paused_discarding_pose"},
                                           stream=self._stream_state())
                    continue
                motion, diagnostics = self.adapter.process(packet, host_s)
                if diagnostics.get("unique_pose"):
                    self.unique_times.append(event["host_receive_monotonic"])
                    while self.unique_times and event["host_receive_monotonic"]-self.unique_times[0] > 1:
                        self.unique_times.popleft()
                if motion is not None:
                    self._publish_motion(motion, diagnostics)
                else:
                    with self.lock:
                        self.latest.update(adapter=diagnostics, stream=self._stream_state())
            self.latest["status"] = "stopped"
        except Exception as exc:
            with self.lock:
                self.latest.update(status="failed", error=str(exc))
        finally:
            if self.receiver:
                self.receiver.close()
                self.receiver = None
            if self.log:
                with self.log_lock:
                    self.log.flush()
                    self.log.close()
                self.log = None

    def stop(self):
        self.stop_event.set()
        if self.receiver:
            self.receiver.close()
        if self.thread:
            self.thread.join(timeout=2)
        with self.lock:
            if self.thread and self.thread.is_alive():
                self.latest["status"] = "stopping"
            elif self.latest.get("status") != "failed":
                self.latest["status"] = "stopped"
            return dict(self.latest)

    def pause(self, paused):
        self.paused = bool(paused)
        if not paused and self.receiver:
            # Require a fresh baseline after an interval we deliberately skipped.
            self.adapter.previous = None
        with self.lock:
            self.latest["status"] = "paused" if paused else "running"
            self.latest["paused"] = self.paused
        return self.state()

    def reset(self):
        self.stop()
        with self.lock:
            self.latest = {"status": "idle", "vehicle": None, "mode": "arcore"}
            self.trajectory.clear()
            self.baseline_trajectory.clear()
            self.road_trail = None
        return self.state()

    def state(self):
        with self.lock:
            result = dict(self.latest)
            result['trajectory'] = list(self.trajectory)
            result['baseline_trajectory'] = list(self.baseline_trajectory)
            result['road_trail'] = self.road_trail.state() if self.road_trail else None
        result["stream"] = self._stream_state()
        return result
