# Smartphone Vehicle Localization with ARCore, OpenStreetMap, and a Particle Filter

This repository contains a real-time localization prototype built around a practical question: **when a phone has a known starting location but no continuous GNSS input, can its motion estimate and a road map help maintain a useful vehicle position estimate?**

The prototype receives ARCore-derived phone poses through AR Teleop, transforms valid pose changes into vehicle motion, and propagates a cloud of possible positions with a particle filter. OpenStreetMap (OSM) can softly favor particles that fit nearby roads and their connectivity. The dashboard displays the estimate, uncertainty, motion diagnostics, and a separate odometry baseline.

It is an experimental demonstrator, not a navigation or vehicle-control system. It requires a manually selected initial position and heading. The reported particle spread is model uncertainty, not measured position accuracy.

## System at a glance

![System architecture: ARCore pose acquisition, validation and motion conversion feed an odometry baseline and a particle filter; OSM road geometry influences particle weights, and the dashboard displays the result.](docs/images/architecture.png)

*Architecture figure reproduced from the project manuscript. The implementation details and defaults below are checked against this repository.*

### Processing flow

1. **Initialize:** choose a start location, heading, and uncertainty in the dashboard.
2. **Receive phone motion:** AR Teleop sends timestamped translation and orientation-quaternion poses over UDP.
3. **Validate and transform:** the backend checks timestamps and motion plausibility, maps the phone axes to vehicle forward/right/yaw, and reports rejected or missing updates.
4. **Predict possible locations:** the default 600 particles move using each accepted metric motion increment, with noise to represent uncertainty.
5. **Apply optional road evidence:** the directed OSM graph affects particle weights at the configured distance interval. Distance to roads, heading agreement, and road connectivity contribute soft likelihoods. The filter does not snap particles to a road centerline.
6. **Estimate and display:** the weighted particle distribution produces a geographic position, heading, and covariance. A parallel odometry baseline integrates motion without OSM weighting.

Internal heading is degrees counter-clockwise from east: east `0 deg`, north `90 deg`, west `180 deg`, south `270 deg`. Convert compass bearing (clockwise from north) using `(90 - compass_bearing) % 360`.

## What the experiments show

The plots below are estimator outputs relative to each manually initialized start. Their axes have independent limits. They are not independently surveyed vehicle tracks or ground truth.

![Recorded processed odometry and particle-filter mean trajectories for the three short demonstrations and one RVCE campus run.](docs/images/field_trajectories.png)

### Recorded field demonstrations

The manuscript reports three original short runs (E1-E3) and an additional campus run (E4). The recorded prefixes were selected by accepted-update counts to exclude later timeout tails.

| Run | Setup | Reference path | OSM in recorded run | Reference net displacement | Particle-filter net displacement |
|---|---|---:|---|---:|---:|
| E1 | Handheld, straight walk | 20 m | Off | 20 m | 17.28 m |
| E2 | Handheld walk with a right-angle turn | about 40 m | Off | about 28.28 m* | 8.95 m |
| E3 | Scooter-mounted, straight | 20 m | On | 20 m | 24.24 m |
| E4 | RVCE campus route | about 75 m | On | Not independently surveyed | about 72 m estimated net displacement** |

These are values reported in the supplied project manuscript, not newly computed here. E2's reference net displacement assumes two perpendicular 20 m legs. For E4, the manuscript reports an odometry-baseline net displacement of 72.26 m and 92.50 m of accumulated accepted motion; the particle-filter endpoint had 9.73 m reported spread. No independent geographic reference trajectory was recorded, so these values do not establish absolute localization accuracy.

### Offline OSM ablation

The three E1-E3 motion prefixes were replayed with OSM weighting enabled and disabled. Within each pair, the manuscript reports the same motion observations, initialization, particle count, filter settings, random seed, cached road graph, and projection. Both arms use the particle filter; **OSM off is not a raw-odometry-only baseline**. Invalid-motion events were retained. Only one random seed was evaluated.

![Paired replay results: mean distance to mapped roads, final particle spread, and endpoint displacement with OSM weighting off and on.](docs/images/osm_ablation.png)

| Run | Mean distance to roads, OSM off to on | PF endpoint displacement, OSM off to on | Reference net |
|---|---:|---:|---:|
| E1 | 1.573 to 0.721 m | 17.28 to 18.64 m | 20 m |
| E2 | 2.238 to 0.974 m | 8.95 to 3.39 m | about 28.28 m* |
| E3 | 2.597 to 0.811 m | 22.99 to 24.24 m | 20 m |

In these replays, OSM reduced mean distance to mapped roads by approximately 54-69% and final particle spread by approximately 18-42%. Endpoint displacement moved closer to the reference magnitude in E1 but farther away in E2 and E3. **Better agreement with OSM and a narrower particle cloud do not by themselves demonstrate a more accurate geographic position.** The comparison also has limits: a single seed, a small number of recorded routes, and no independent reference trajectory.

### Simulation results

The manuscript reports lower position RMSE for the OSM-enabled particle filter in two of three simulated scenarios, but worse results in the short turning scenario.

| Simulated scenario | Route length | Processed odometry RMSE | Particle-filter RMSE |
|---|---:|---:|---:|
| S1 | 217.81 m | 1.895 m | 0.707 m |
| S2 | 116.97 m | 0.860 m | 0.195 m |
| S3, turn | 20 m | 0.073 m | 2.062 m |

These are simulation results against simulated reference paths, not field accuracy results. The odometry-versus-particle-filter comparison changes more than road weighting, so it does not isolate the OSM effect.

## Run it on Windows

Commands below run in PowerShell from the repository root. Python 3.10 or newer is recommended.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Prepare OSM data

The default download area is RV College of Engineering (RVCE), Bengaluru, centered at `12.9237, 77.4987` with a 1,000 m radius (`src/osm_matching/config.py`). Download a directed drivable graph while connected to the internet:

```powershell
.\.venv\Scripts\python.exe -m src.road_network --download
```

The generated `data/osm/drive_*.graphml` graph cache is local and ignored by Git. A fresh clone needs its graph downloaded before OSM weighting can use that area. `data/osm/rvce_selected_road.osm` supplies one explicitly selected campus road while retaining its OSM tags and two-way direction; `data/osm/rvce_area.osm` is an archived raw extract, not loaded directly at runtime. OSM data is subject to the Open Database License (ODbL); credit OpenStreetMap contributors when redistributing it. The road graph can be cached locally; background map tiles require internet access.

### Start the dashboard

```powershell
.\.venv\Scripts\python.exe -m uvicorn particlefilterbackend.engine:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

### Connect AR Teleop

1. Put the phone and laptop on the same Wi-Fi network or hotspot.
2. Find the laptop's IPv4 address with `ipconfig`.
3. In AR Teleop, set the UDP destination to the laptop's address and port `5005`. Permit inbound UDP on that port through Windows Firewall if needed. The phone must not send to `127.0.0.1`.
4. Secure the phone in the intended mounting orientation and calibrate AR Teleop while stationary. Do not recalibrate during a localization session.
5. To check packets before the backend starts, run:

   ```powershell
   .\.venv\Scripts\python.exe test_arcore.py --port 5005
   ```

   Stop the packet diagnostic with Ctrl+C before starting the backend; only one process can bind the UDP port at a time.
6. In the dashboard, choose **AR Teleop UDP**, select the map start location, set heading and uncertainty, verify phone-axis mapping, choose whether to enable OSM, and start localization. Start AR Teleop after the session is ready.
7. Stop the localization session from the dashboard before stopping the phone stream.

The current adapter defaults to forward `-Y`, right `-X`, and left-turn yaw sign `+1` (`src/arcore_receiver.py`). Verify these directions with the actual phone mount before interpreting any run. Straight-start alignment and halt-on-jump are experimental options and default off.

## Simulation, logs, and evaluation

Simulation uses the same particle-filter runtime without a phone. For example, `forward:15,left:90,forward:10` describes 15 m forward, a 90 deg left turn in place, then 10 m forward. Simulated truth is an evaluation reference and must not be fed back into the estimator.

Live sessions write JSON Lines under `results/sessions/`. Logs can include session configuration, received AR Teleop packet events, adapter and motion diagnostics, filter estimates, uncertainty, and OSM state. These files are local and ignored by Git; copy them elsewhere before cleaning a workspace.

```powershell
.\.venv\Scripts\python.exe evaluate_localization.py results\sessions\SESSION.jsonl --output results\evaluation.json
.\.venv\Scripts\python.exe replay_motion.py results\sessions\SESSION.jsonl --disable-osm --output results\without_osm.jsonl
```

The evaluator accepts a reference CSV with `timestamp_s,lat,lon` and optional `heading_deg`, plus `--reference-offset-s` to align time origins. GNSS reference data is for evaluation only; keep it out of the estimator and describe it as approximate unless independently surveyed.

## Tests and documentation

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests cover software behavior using synthetic packets and geometry; they do not validate phone tracking or vehicle accuracy. See [docs/testing.md](docs/testing.md) for staged tests and troubleshooting, and [RESEARCH_HANDOVER.md](RESEARCH_HANDOVER.md) for the research evidence inventory and caveats.

## Code map

| Path | Role |
|---|---|
| `particlefilterbackend/engine.py` | FastAPI application and dashboard hosting |
| `particlefilterbackend/motion_api.py` | Session configuration and HTTP endpoints |
| `particlefilterbackend/arcore_runtime.py` | UDP ingestion, ARCore motion processing, JSONL logging |
| `particlefilterbackend/motion_runtime.py` | Simulation session and filter runtime |
| `particlefilterbackend/road_filter.py` | Particle prediction, OSM weighting, resampling, and estimates |
| `src/arcore_receiver.py` | UDP decoding, phone-axis mapping, validation, motion conversion |
| `src/arcore_alignment.py` | Optional experimental straight-start alignment |
| `src/road_network.py` | OSM graph loading, metric projection, geometry, and connectivity |
| `src/road_trail.py` | Road-screened display trail; does not change filter estimates |
| `src/simulation.py` | Synthetic motion and reference trajectory |
| `particlefilterfrontend/` | Live dashboard and vendored Leaflet assets |
| `evaluate_localization.py`, `replay_motion.py`, `replay_arcore.py` | Evaluation and offline replay |
| `docs/testing.md`, `RESEARCH_HANDOVER.md` | Test procedures and research handover |
| `tests/` | Unit and integration tests |

## Limitations and safe use

- ARCore supplies relative motion, not a global start position. Start position and heading are entered manually.
- Phone mounting, coordinate axes, tracking continuity, and motion scale affect the result. Vibration, lean, slopes, and rejected pose changes can cause errors or drift.
- OSM road coverage, geometry, and direction data may be incomplete. Parallel roads and along-road position can remain ambiguous.
- The particle cloud is an internal uncertainty model, not a validated confidence interval. No independent geographic reference trajectory was available for the reported field runs.
- Do not use this prototype to control a vehicle. Use a secure phone mount, a controlled traffic-free test area, and a stationary laptop operator.

## Figure provenance

The three figures in `docs/images/` are crops of Figures 1-3 from the supplied project manuscript `OSM_LOCALISATION_FINAL.pdf`. The source PDF is not needed to run the software. See the manuscript for the complete methodology and experimental details.
