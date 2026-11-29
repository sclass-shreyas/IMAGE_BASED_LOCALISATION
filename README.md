# AR Teleop + OSM localization prototype

This branch replaces camera optical flow and OCR with metric poses from the
existing Android AR Teleop app. A Python UDP receiver converts pose differences
to vehicle motion; the existing particle filter applies OSM road geometry and
connectivity as soft constraints. The dashboard requires a manually selected
start point and heading. Continuous GPS is not an estimator input.

This is an experimental prototype. AR Teleop's coordinate axes and quaternion
interpretation must be verified with the mounted phone before a route result is
meaningful. No physical scooter accuracy has yet been established. Do not use
the estimate to control a vehicle.

## Setup

Run in Windows PowerShell from the repository root:

```powershell
cd C:\Users\shrey\OneDrive\Desktop\grace
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Download the local drivable road graph once for the configured area if there is
no cached GraphML:

```powershell
.\.venv\Scripts\python.exe -m src.road_network --download
```

The default area and map radius are in `src/osm_matching/config.py`. The cached
graph is used offline for localization; the Leaflet background tiles need
internet access.

## Connect AR Teleop

1. Connect the phone and laptop to the same Wi-Fi or hotspot. In PowerShell run
   `ipconfig` and note the laptop's IPv4 address on that network. Do not use
   `127.0.0.1` as the phone's destination.
2. In AR Teleop, set its UDP destination to that laptop IPv4 address and port
   `5005`. Allow inbound UDP 5005 in Windows Firewall if the packets do not
   arrive. A hotspot may block traffic between clients.
3. Before starting localization, perform AR Teleop's calibration while the
   phone is stationary and mounted in its intended orientation. Calibration
   resets its local origin; do not recalibrate midway through a localization
   session. Position and orientation are relative to that local origin.
4. Verify transport with the standalone diagnostic:

   ```powershell
   .\.venv\Scripts\python.exe test_arcore.py --port 5005
   ```

   You should see the packet rate and pose updates. Press **Ctrl+C** before
   starting the backend; only one process can bind UDP port 5005 at a time.
5. Start the dashboard backend:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn particlefilterbackend.engine:app --host 127.0.0.1 --port 8000
   ```

   Open **http://127.0.0.1:8000/**. The backend receives phone UDP packets on
   `0.0.0.0:5005`; the dashboard itself is local to the laptop.

## Start a localization session

**Latest dashboard:** experimental alignment and halt-on-jump default to OFF
after field failures. You may explicitly enable **Align forward from first
1.5 m straight movement** to test a fixed horizontal direction mapping from your explicitly
straight start along the entered heading. Move slowly with the mount fixed;
wait for **ALIGNED** before turning. This is an orientation-only assumption,
not scale calibration or validated tracking. If alignment fails or tracking
jumps, stop and start a fresh session. See [the current procedure](docs/testing.md).
The active session trajectory survives browser refresh while the backend runs;
red shows the displayed path and dashed amber shows heading. With OSM on,
unsupported red segments are omitted with warnings; enable the purple unmodified
filter trail to inspect all estimates. See the road-display checks in the test guide.

1. Securely mount the phone, keep the scooter still and upright, and open the
   dashboard. Select the start point by clicking the map.
2. Enter the vehicle's initial compass heading converted to the filter's
   convention: east `0°`, north `90°`, west `180°`, south `270°`. Conversion:
   `heading = (90 - compass_bearing) % 360`.
3. Select the phone mount preset. For upright portrait with the rear camera
   facing forward, use `forward -Y`, `right -X` (the default). For a flat phone
   with screen up and top edge forward, use `forward +Z`, `right -X`.
   Calibrate on the phone while stationary in that orientation, before starting
   the session. Leave **Apply OSM constraints** unchecked for motion checks.
4. Click **Start localization**, then start/play the AR Teleop stream. The first
   valid pose establishes the motion origin; it should not move the estimate.
   The dashboard should show UDP packet rate, unique-pose rate, particle-filter
   update rate, packet age, malformed packets, queue drops and adapter status.
5. Click **Finish run / Stop** on the laptop first, then stop Teleop on the
   phone. Each run writes a JSONL file under
   `results/sessions`; its path is shown in the dashboard. Raw phone packets are
   logged separately from filter updates.

Start with OSM disabled for axis checks. Once axes and scale are verified, repeat
with OSM enabled on a route covered by the cached drive graph. OSM is a soft
constraint; it can reduce off-road hypotheses, but it cannot fix wrong motion,
parallel-road ambiguity or along-road drift by itself.

## Verify axes before a vehicle run

Use a safe stationary test area. Keep the phone mounted in the exact orientation
that will be used later. Watch the dashboard's **Motion quality** and the JSON
state at `http://127.0.0.1:8000/api/localization/state`.

1. Start with the phone still for 10 seconds. Expect near-zero forward/right
deltas and yaw, without repeated jumps or `pose_time_gap` errors.
2. Move the mounted phone 1 to 2 metres straight forward, then backward. Expect
positive `forward_delta_m`, then negative, with lateral delta near zero.
3. Turn the phone left about 90 degrees without translating. Expect positive yaw
near `+1.57 rad`; right should be negative. Do not test while riding.
4. If signs are wrong, stop and verify the physical mount and calibration
orientation against the selected preset before changing axes. Other tilted
mounts may need a full rotation calibration; axis selectors alone do not
represent an arbitrary tilt. Verify yaw with a measured turn as well.
5. A pose jump, calibration reset, long packet gap or invalid timestamp is
rejected and shown in diagnostics. Stop and start a new session after
recalibrating AR Teleop so a fresh pose origin is used.

The adapter reads `tx,ty,tz` as metric position and `qx,qy,qz,qw` as a normalized
xyzw quaternion. It provisionally interprets the quaternion as an active
rotation. AR Teleop sends no tracking-confidence score, so accepted motion is
only a plausibility check. Compare it against measured movement and inspect the
raw-packet log.

[AR Teleop's coordinate conventions](https://github.com/Kassra-sinaei/ArTeleop#coordinate-conventions)
define tool +X toward the screen's left edge, +Y out of the screen, and +Z
toward its top edge. Translations are relative to the calibrated origin in
that tool frame. They are not automatically geographic east/north.
Keep the initial heading consistent with the vehicle direction at calibration.

The dashboard distinguishes accumulated accepted distance from odometry net
displacement from the start. Noise and backtracking increase accumulated
distance; neither value is ground truth. Repeated poses retain the previous
motion timestamp, so a faster UDP send rate does not inflate inferred speed.

## Simulation, logs and evaluation

Select **Simulation** to test the same metric particle-filter API without any
hardware. Example sequence:

```text
forward:10,left:90,forward:5
```

Forward/reverse values are metres; left/right values are turn degrees. Turns
are simulated in place. Synthetic truth is evaluation-only, never fed to the
filter. Simulation verifies software wiring, not ARCore or vehicle accuracy.

Evaluate a recorded session:

```powershell
.\.venv\Scripts\python.exe evaluate_localization.py results\sessions\SESSION.jsonl --output results\evaluation.json
.\.venv\Scripts\python.exe replay_motion.py results\sessions\SESSION.jsonl --disable-osm --output results\without_osm.jsonl
```

Compare measured path distance by adding `--measured-distance-m <measured metres>`
to `evaluate_localization.py`. GPS can be logged separately as approximate
reference; it must not be fed to the GNSS-denied estimator.

## Known limits

- AR Teleop is a local visual-inertial tracker, not a global position sensor.
  Manual start location and heading align its local track to the map.
- Axis mapping, handedness, calibration behavior and yaw sign require physical
  verification with this app version and phone mount.
- Tracking can drift or reset; vertical motion is discarded. Scooter vibration,
  leaning and slopes may affect the app's tracking.
- The particle cloud is model uncertainty, not experimentally validated accuracy.
- OSM drive graphs may be incomplete and standard road centerlines are not
  lane-level maps. Download/cache the correct area before the test.
- Use a secure mount, closed traffic-free test area, a stationary laptop operator,
  and a separate person driving. This prototype is not safety-rated.

See [staged test checklist](docs/testing.md) for the physical verification plan.
