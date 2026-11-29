"""Simulation-only runtime sharing the AR Teleop metric motion/filter path."""
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Event, RLock, Thread
import time
import uuid

from src.road_network import LocalFrame, RoadNetwork, load_graph
from src.osm_matching import config
from src.simulation import MotionSequenceSimulator
from .road_filter import FilterSettings, RoadParticleFilter


class MotionRuntime:
    def __init__(self):
        self.lock = RLock()
        self.stop_event = Event()
        self.thread = None
        self.paused = False
        self.network = None
        self.area_center, self.area_radius = config.AREA_CENTER, config.AREA_RADIUS_M
        self.latest = {"status": "idle", "mode": "simulation", "vehicle": None}

    def get_network(self):
        with self.lock:
            if self.network is not None:
                return self.network
            center, radius = self.area_center, self.area_radius
        network = RoadNetwork(load_graph(center, radius), center)
        with self.lock:
            self.network = network
        return network

    def start(self, request):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError("Stop the current session before starting another")
            self.stop_event.clear()
            self.paused = False
            session_id = str(uuid.uuid4())
            self.latest = {"status": "starting", "mode": "simulation", "vehicle": None,
                           "session_id": session_id, "sequence": 0}
            self.thread = Thread(target=self._run, args=(dict(request),),
                                 name="motion-simulation", daemon=True)
            self.thread.start()
            return dict(self.latest)

    def _run(self, request):
        log = None
        try:
            network = self.get_network() if request["enable_osm"] else None
            lat, lon, heading = request["lat"], request["lon"], request["heading_deg"]
            frame = network.frame if network else LocalFrame(lat, lon)
            simulator = MotionSequenceSimulator(frame, lat, lon, heading,
                request["simulation_sequence"], request["simulation_speed_mps"],
                noise_m=request["simulation_noise_m"],
                yaw_drift_rad_s=request["simulation_yaw_drift"], seed=request["seed"])
            pf = RoadParticleFilter(lat, lon, heading, request["position_sigma_m"],
                request["heading_sigma_deg"], network, request["enable_osm"],
                FilterSettings(**request["filter_settings"]), request["seed"])
            started = time.monotonic()
            session_id = self.latest["session_id"]
            logdir = config.PROJECT_ROOT / "results" / "sessions"
            logdir.mkdir(parents=True, exist_ok=True)
            logpath = logdir / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{session_id[:8]}.jsonl"
            log = logpath.open("w", encoding="utf-8")
            metadata = dict(request)
            metadata.update(schema_version=3, session_id=session_id,
                input_source="synthetic_metric_motion",
                initial_pose=[lat, lon, heading],
                map_area=dict(center=self.area_center, radius_m=self.area_radius),
                reference_policy="synthetic truth is evaluation only; never passed to filter")
            log.write(json.dumps({"type": "metadata", "config": metadata}) + "\n")
            log.flush()
            with self.lock:
                self.latest.update(status="running", log_path=str(logpath),
                    enable_osm=request["enable_osm"],
                    network_source=network.source if network else None,
                    initialization="manual start pose; synthetic metric motion sequence",
                    stream={"status": "simulation"})
                self.latest.update(pf.state())

            while not self.stop_event.is_set():
                if self.paused:
                    self.stop_event.wait(.1)
                    continue
                sample = simulator.step()
                if sample is None:
                    break
                motion, reference = sample
                result = pf.step(motion)
                reference_xy = pf.frame.xy(reference["lat"], reference["lon"])
                estimate_xy = pf.frame.xy(result["vehicle"]["lat"], result["vehicle"]["lon"])
                baseline_xy = pf.frame.xy(result["baseline"]["lat"], result["baseline"]["lon"])
                sequence = self.latest.get("sequence", 0) + 1
                result.update(reference=reference,
                    position_error_m=float(((estimate_xy-reference_xy)**2).sum()**.5),
                    baseline_error_m=float(((baseline_xy-reference_xy)**2).sum()**.5),
                    timestamp_s=motion["timestamp_s"], sequence=sequence,
                    processing_ms=0.0, processing_fps=sequence/max(time.monotonic()-started,1e-6),
                    status="running", mode="simulation", session_id=session_id,
                    log_path=str(logpath), enable_osm=request["enable_osm"],
                    network_source=network.source if network else None,
                    stream={"status": "simulation"})
                with self.lock:
                    self.latest.update(result)
                log.write(json.dumps({"type": "update", **{k:v for k,v in result.items()
                    if k != "particles"}}, allow_nan=False) + "\n")
                if sequence % 10 == 0:
                    log.flush()
                self.stop_event.wait(simulator.dt/request["playback_rate"])
            with self.lock:
                self.latest["status"] = "stopped" if self.stop_event.is_set() else "completed"
            log.flush()
        except Exception as exc:
            with self.lock:
                self.latest.update(status="failed", error=str(exc))
        finally:
            if log:
                log.close()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=4)
        with self.lock:
            if self.thread and self.thread.is_alive():
                self.latest["status"] = "stopping"
            elif self.latest.get("status") not in ("failed", "completed"):
                self.latest["status"] = "stopped"
            return dict(self.latest)

    def pause(self, paused):
        self.paused = bool(paused)
        with self.lock:
            self.latest["status"] = "paused" if paused else "running"
        return self.state()

    def reset(self):
        self.stop()
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError("Worker is still stopping")
            self.latest = {"status": "idle", "mode": "simulation", "vehicle": None}
        return self.state()

    def state(self):
        with self.lock:
            return dict(self.latest)
