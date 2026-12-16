# Smartphone Vehicle Localization with ARCore and OpenStreetMap

This research prototype estimates a vehicle's geographic position from smartphone motion and a manually selected start pose. AR Teleop sends local phone poses over UDP. A Python adapter converts accepted pose changes into vehicle motion. A particle filter propagates possible positions and can use OpenStreetMap (OSM) roads to favor plausible road hypotheses.

The estimator does not consume continuous GNSS positions. The starting location and heading are selected manually. This is an experimental demonstrator, not a navigation or vehicle-control system; no lane-level or safety-critical accuracy is claimed.

## How it works

1. **Initialize:** select a map location, heading, and uncertainty in the dashboard.
2. **Measure movement:** AR Teleop sends timestamped translation and quaternion packets. The backend validates them and converts accepted changes into forward, right, and yaw increments.
3. **Predict:** 600 default particles represent possible east/north positions and headings. Each accepted movement advances the particles with configurable motion noise.
4. **Use the road map (optional):** in a local metric projection, OSM road distance, heading, and directed connectivity affect particle weights. The filter uses soft likelihoods; it does not snap the estimate to the nearest road. Road weighting is attempted after each 0.5 m of accepted movement.
5. **Estimate:** the weighted mean gives position, a circular mean gives heading, and covariance describes model spread. Spread is not measured position error.

Internal heading is degrees counter-clockwise from east: east 0, north 90, west 180, south 270. Convert a compass bearing (clockwise from north) with `(90 - compass_bearing) % 360`.

## Setup (Windows PowerShell)

Use Python 3.10 or newer. Run these commands from the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The main dependencies include FastAPI/Uvicorn, NumPy/SciPy, NetworkX, Shapely, pyproj, OSMnx, GeoPandas, and pandas.

### Prepare the OSM graph

The default area in `src/osm_matching/config.py` is RV College of Engineering (RVCE), Bengaluru, centered at `12.9237, 77.4987`, with a 1,000 m radius. Download a directed drivable graph while online:

```powershell
.\.venv\Scripts\python.exe -m src.road_network --download
```

Generated `data/osm/drive_*.graphml` caches are ignored by Git. Download the graph again on a fresh clone before enabling OSM. For this RVCE area, `data/osm/rvce_selected_road.osm` adds one explicitly selected campus road while preserving its OSM tags and direction. `data/osm/rvce_area.osm` is an archived raw extract and is not loaded directly at runtime. OSM-derived data is subject to the Open Database License (ODbL); credit OpenStreetMap contributors when redistributing it. Map geometry can be loaded from cache offline; Leaflet background tiles need internet access.

### Start the dashboard

```powershell
.\.venv\Scripts\python.exe -m uvicorn particlefilterbackend.engine:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The same server hosts the API. Interactive API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

### Connect an Android phone with AR Teleop

1. Connect the phone and laptop to the same Wi-Fi network or hotspot.
2. Find the laptop's IPv4 address on that network using `ipconfig`.
3. In AR Teleop, set the UDP destination to that laptop address and port `5005`. Allow inbound UDP on this port through Windows Firewall if packets do not arrive. Do not use `127.0.0.1` as the phone destination.
4. Mount the phone in its experiment orientation and calibrate AR Teleop while stationary. Do not recalibrate during a localization session.
5. Optionally check packet reception before starting the backend:

   ```powershell
   .\.venv\Scripts\python.exe test_arcore.py --port 5005
   ```

   Stop the diagnostic with Ctrl+C before starting the backend; they cannot bind the same UDP port simultaneously.
6. In the dashboard, choose **AR Teleop UDP**, click the map to set the start location, enter the initial heading and uncertainties, verify phone-axis mapping, choose whether to enable OSM, then start localization. Start AR Teleop once the session is ready.
7. Stop the localization session in the dashboard before stopping the phone stream.

The adapter defaults to forward `-Y`, right `-X`, and left-turn yaw sign `+1`. These axes are provisional. Verify forward/backward and turn signs with the mounted phone before interpreting a route. Straight-start alignment and halt-on-jump are experimental options and default off.

## Simulation, logs, and evaluation

The dashboard's **Simulation** mode exercises the same filter without a phone. For example, `forward:15,left:90,forward:10` means move 15 m, turn left 90 degrees in place, then move 10 m. Simulated truth is for evaluation and is not fed back to correct the estimate. Simulation validates software behavior, not field accuracy.

Live sessions write JSON Lines logs under `results/sessions/`. Logs include session metadata, raw AR Teleop packet events, adapter and motion diagnostics, filter updates, uncertainty, and OSM state. Results are local and ignored by Git by default; preserve files separately for analysis.

Evaluate a run or replay it with OSM disabled:

```powershell
.\.venv\Scripts\python.exe evaluate_localization.py results\sessions\SESSION.jsonl --output results\evaluation.json
.\.venv\Scripts\python.exe replay_motion.py results\sessions\SESSION.jsonl --disable-osm --output results\without_osm.jsonl
```

The evaluator accepts `--reference-csv` with `timestamp_s,lat,lon` and optional `heading_deg`; use `--reference-offset-s` to align time origins. A GNSS reference must remain separate from estimator input and should be described as approximate unless independently surveyed.

## API and configuration

| Endpoint | Purpose |
|---|---|
| `GET /api/localization/config` | Current map area and start defaults |
| `POST /api/localization/start` | Start an ARCore or simulation session |
| `POST /api/localization/pause?paused=true` | Pause or resume |
| `POST /api/localization/stop` | Stop and close the session log |
| `POST /api/localization/reset` | Reset session state |
| `GET /api/localization/state` | Estimate, particle sample, diagnostics, and stream state |
| `GET /api/localization/map` | Road graph as GeoJSON |
| `POST /api/localization/map/download` | Download a graph for a selected area |

The dashboard sends the session configuration to these endpoints. ARCore mode listens on UDP port 5005 by default; set `ARCORE_UDP_PORT` to change it. Session metadata records the requested OSM setting and effective map source.

## Tests

Run the software tests from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use synthetic packets and geometry; passing them does not establish phone, scooter, or field accuracy. See [docs/testing.md](docs/testing.md) for staged hardware checks and troubleshooting.

## Repository guide

| Path | Responsibility |
|---|---|
| `particlefilterbackend/engine.py` | FastAPI app and static dashboard hosting |
| `particlefilterbackend/motion_api.py` | Session configuration and HTTP endpoints |
| `particlefilterbackend/arcore_runtime.py` | UDP ingestion, ARCore motion, JSONL logging |
| `particlefilterbackend/motion_runtime.py` | Simulation session and filter runtime |
| `particlefilterbackend/road_filter.py` | Particle prediction, OSM weighting, resampling, estimates |
| `src/arcore_receiver.py` | UDP decoding, axis mapping, validation, motion conversion |
| `src/arcore_alignment.py` | Optional experimental straight-start alignment |
| `src/road_network.py` | OSM graph loading, metric projection, geometry and connectivity |
| `src/road_trail.py` | Road-screened display trail; it does not change the filter estimate |
| `src/simulation.py` | Synthetic motion and reference trajectory |
| `particlefilterfrontend/` | Live dashboard and vendored Leaflet |
| `evaluate_localization.py`, `replay_motion.py`, `replay_arcore.py` | Evaluation and offline replay tools |
| `docs/testing.md` | Field test plan and troubleshooting |
| `RESEARCH_HANDOVER.md` / `.pdf` | Research handover and evidence caveats |
| `tests/` | Unit and integration tests |

## Limitations and safe use

- AR Teleop provides relative local pose, not global location. The start point and heading are manual.
- Axis conventions, mount orientation, tracking continuity, and scale require physical verification. ARCore motion can drift or jump.
- The filter assumes approximately planar motion. Vibration, leaning, slopes, braking, and tracking resets can degrade pose estimates.
- OSM coverage and directionality may be incomplete. Road agreement is not independent ground truth; parallel-road and along-road ambiguity remain.
- Particle spread and covariance describe model uncertainty, not experimentally calibrated confidence bounds.
- This prototype must not control a vehicle. Use a secure phone mount, a controlled traffic-free test area, and a stationary laptop operator.
