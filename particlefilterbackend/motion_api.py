"""AR Teleop and route-free simulation localization API."""
import math
import os
from threading import Thread

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.arcore_receiver import AdapterSettings
from src.osm_matching import config
from src.road_network import download_graph
from src.simulation import parse_motion_sequence
from .arcore_runtime import ArcoreRuntime
from .motion_runtime import MotionRuntime
from .road_filter import FilterSettings

router = APIRouter(prefix="/api/localization")
runtime = MotionRuntime()
arcore_runtime = ArcoreRuntime()
download_status = {"status": "idle"}


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: str = "arcore"
    lat: float | None = Field(default=None, ge=-85, le=85)
    lon: float | None = Field(default=None, ge=-180, le=180)
    heading_deg: float = Field(default=0, ge=0, lt=360)
    position_sigma_m: float = Field(default=3, ge=0, le=500)
    heading_sigma_deg: float = Field(default=10, ge=0, le=180)
    enable_osm: bool = True
    simulation_sequence: str = "forward:15,left:90,forward:10"
    simulation_speed_mps: float = Field(default=2, gt=0, le=12)
    simulation_noise_m: float = Field(default=.01, ge=0, le=1)
    simulation_yaw_drift: float = Field(default=.002, ge=-.2, le=.2)
    playback_rate: float = Field(default=1, gt=0, le=30)
    seed: int = 0
    filter_settings: dict = Field(default_factory=dict)
    udp_port: int = Field(default_factory=lambda: int(os.getenv("ARCORE_UDP_PORT", "5005")), ge=1, le=65535)
    arcore_settings: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_request(self):
        if self.mode not in {"arcore", "simulation"}:
            raise ValueError("mode must be 'arcore' or 'simulation'")
        if self.lat is None or self.lon is None:
            raise ValueError("Select the initial position on the map")
        if self.mode == "simulation":
            parse_motion_sequence(self.simulation_sequence)
        settings = AdapterSettings(**self.arcore_settings)
        settings.axes()
        if type(settings.align_forward_on_start) is not bool or type(settings.halt_on_pose_jump) is not bool:
            raise ValueError('Alignment and discontinuity options must be boolean')
        if settings.yaw_sign not in (-1, 1):
            raise ValueError("yaw_sign must be either 1 or -1")
        if not (0 < settings.max_interval_s <= 10 and 0 < settings.max_speed_mps <= 100
                and 0 < settings.max_acceleration_mps2 <= 100
                and 0 < settings.max_yaw_rate_rad_s <= 20):
            raise ValueError("Invalid AR Teleop motion-validation thresholds")
        pf = FilterSettings(**self.filter_settings)
        if (not isinstance(pf.particles, int) or not 50 <= pf.particles <= 5000
                or min(pf.road_sigma_m, pf.road_heading_sigma_rad,
                       pf.missing_sigma_m_sqrt_s) <= 0):
            raise ValueError("Invalid filter settings")
        if not all(isinstance(v, (float, int)) and math.isfinite(v)
                   for v in vars(pf).values()):
            raise ValueError("Filter settings must be finite numbers")
        if pf.motion_noise_fraction < 0 or not 0 < pf.resample_fraction <= 1:
            raise ValueError("Invalid filter noise or resampling threshold")
        return self


@router.get("/config")
def configuration():
    return dict(area_center=runtime.area_center, area_radius_m=runtime.area_radius,
                initial_position=config.INITIAL_POSITION,
                initial_heading_deg=config.INITIAL_HEADING_DEG_FROM_EAST,
                arcore_udp_port=int(os.getenv("ARCORE_UDP_PORT", "5005")))


@router.post("/start")
def start(request: SessionRequest):
    try:
        if download_status["status"] == "downloading":
            raise ValueError("Wait for the map download to finish before starting a session")
        runtime.stop()
        arcore_runtime.stop()
        payload = request.model_dump()
        if request.mode == "arcore":
            runtime.reset()
            return arcore_runtime.start(payload)
        arcore_runtime.reset()
        return runtime.start(payload)
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc


def active_runtime():
    state = arcore_runtime.state()
    return arcore_runtime if state.get("mode") == "arcore" and state.get("status") != "idle" else runtime


@router.post("/stop")
def stop():
    return active_runtime().stop()


@router.post("/reset")
def reset():
    try:
        selected = active_runtime()
        result = selected.reset()
        (runtime if selected is arcore_runtime else arcore_runtime).reset()
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/pause")
def pause(paused: bool = True):
    return active_runtime().pause(paused)


@router.get("/state")
def state():
    return active_runtime().state()


@router.get("/map")
def road_map():
    try:
        network = runtime.get_network()
        return dict(source=network.source, geojson=network.geojson())
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


class AreaRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    radius_m: float = Field(default=1000, ge=100, le=5000)


@router.post("/map/download")
def map_download(area: AreaRequest):
    if download_status["status"] == "downloading":
        raise HTTPException(409, "Map download already running")
    if ((runtime.thread and runtime.thread.is_alive())
            or (arcore_runtime.thread and arcore_runtime.thread.is_alive())):
        raise HTTPException(409, "Stop localization before changing the map area")
    download_status.clear()
    download_status.update(status="downloading")

    def work():
        try:
            path = download_graph((area.lat, area.lon), area.radius_m)
            for instance in (runtime, arcore_runtime):
                with instance.lock:
                    instance.area_center = (area.lat, area.lon)
                    instance.area_radius = area.radius_m
                    instance.network = None
            download_status.update(status="complete", path=str(path))
        except Exception as exc:
            download_status.update(status="failed", error=str(exc))

    Thread(target=work, daemon=True).start()
    return dict(download_status)


@router.get("/map/download")
def map_download_status():
    return dict(download_status)
