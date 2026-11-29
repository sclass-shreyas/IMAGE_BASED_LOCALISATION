# AR Teleop localization testing

**Current default:** experimental straight-start alignment and halt-on-jump are
OFF after field runs became stuck in `realignment_required`. Restarting a fresh
session with both unchecked uses the earlier axis-based adapter and rejects
individual jumps without permanently stopping subsequent motion. This rollback
does not resolve direction/scale errors. Do not recalibrate the phone mid-session:
an explicit calibration reset still requires a fresh localization session.

## Red trail and road checks

With OSM on, the thick red line displays only estimated segments that pass a
7 m centerline-corridor check, travel/heading consistency (within 60 degrees),
and same-edge or directly connected directed-edge checks. The entire connecting
segment must lie in the corridor. Unsupported segments and missing-motion
intervals create gaps, with a visible reason and rejected-segment count.
Up to two consecutive acceleration rejections may retain the drawing reference
when accepted measurements resume within 0.5 seconds of the last valid update.
The connecting segment still passes every road check. This is display
interpolation, not recovery of rejected motion. Longer rejection runs, pose
jumps, timeouts and realignment failures break the trail immediately.
This is conservative display validation, not a corrected route or a guarantee
of lane/road accuracy. The filter marker is unchanged. Enable **Unmodified
filter trail** to see all valid-motion estimates in dashed purple, including
off-road estimates. With OSM off, red shows the unconstrained estimate.
Restart the backend and refresh before starting a new session to use this.
The corridor reflects mapping/position tolerance; it is not a measured road width.

## Latest startup: straight-start direction alignment

Restart the backend and refresh the dashboard after this update. No ground
markers or camera homography calibration are involved.

1. Select the actual map start and initial heading (east 0, west 180).
2. Only for an experimental alignment test, enable **Align forward from first
   1.5 m straight movement** and **Stop accepting motion after a tracking jump**.
   Both default to off. Select OSM on/off before starting.
3. Keep the mount fixed and the device upright. Calibrate AR Teleop while still,
   start localization and Teleop, then move slowly straight along the entered
   heading. The first 1.5 m establishes a fixed horizontal frame alignment.
4. Wait for **ALIGNED** before turning. Its offset is reported explicitly. The
   initial segment is included once in the estimate, with no distance scaling.
5. If alignment fails or **TRACKING LOST** appears, finish the session. The
   system does not resume integrating from a jumped origin; start a fresh session.
6. Finish on the laptop before stopping Teleop. Red is the displayed trail;
   dashed amber is heading. The active session trail now survives page refresh
   while the backend stays running. Reset/backend restart clears this memory.

This alignment assumes the first segment really is straight and follows the
entered heading. It checks pose continuity, rotation, vertical movement and
line residuals, then holds the direction mapping fixed for subsequent motion.
It cannot validate distance scale, identify arbitrary device tilt/gravity, or
repair ARCore drift. A failed alignment is not permission to keep driving.
OSM is not used to manufacture the alignment or snap the trace to a road.

The software tests verify oblique-axis translation, a subsequent real turn,
bad alignment rejection, jump handling and browser trajectory API persistence.
They do not establish real vehicle accuracy. Old recordings were not collected
with this straight-start procedure; replay may reject them rather than align.

All PowerShell commands run from the repository root. Software tests use
synthetic poses and geometry; they are not vehicle performance results.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Test stages

### Next field check after the November 28 fixes

1. Restart the backend and hard-refresh the dashboard (Ctrl+F5).
2. Select **Upright portrait, rear camera forward** for that physical mount.
   Confirm forward `-Y`, right `-X`. Keep the phone secured and upright.
3. Select the map start and enter the direction you actually face: east `0`,
   west `180`. Leave **Apply OSM constraints** unchecked.
4. Let the phone track a textured, well-lit scene. Calibrate while stationary,
   click **Start localization**, then start Teleop. Do not recalibrate mid-run.
5. First do a separate 10-second stationary run. Click **Finish run / Stop**
   on the laptop before stopping Teleop on the phone. Save the displayed log path.
6. In a fresh session, move exactly 2 measured metres forward, keeping the same
   mount orientation. Finish on the laptop, then stop the phone. Record both
   accumulated distance and odometry net displacement, plus rejections.
7. Repeat the same test before increasing distance. Check backward movement
   and a measured left turn separately. Only compare OSM-on/off once motion is
   repeatable; use the same recorded motion with `replay_motion.py` where possible.

Stopping Teleop ends packets; a later `pose_timeout` is expected if the laptop
session is still running. It does not diagnose the quality of the earlier walk.
Missing-motion uncertainty can grow after the walk until the session is stopped.

The mount preset follows the app's documented tool axes. It does not fix tracking
drift or establish distance accuracy. Old logs used different axis settings and
cannot be compared with new ones as if only OSM had changed. No scale multiplier
is applied. Keep simulation/replay as the demo fallback if measured runs fail.

| Stage | Procedure | Record |
|---|---|---|
| UDP transport | Run `test_arcore.py --port 5005`, then send from the phone; stop the diagnostic before backend startup | Laptop IP, packet rate, dropped/malformed packet behavior, phone/network used |
| Stationary | Start a fresh localization session and leave the mounted phone stationary for 30 s | Raw translation/yaw, accepted/rejected updates, estimated drift, packet gaps |
| Translation axes | In a safe stationary area, move the mounted phone 1–2 m forward and backward, then sideways | Signs and magnitudes of forward/right deltas; vertical displacement should not appear as horizontal travel |
| Rotation axes | Rotate the phone left/right about 90° in place | Yaw sign and accumulated angle; left should be positive in east/CCW convention |
| Filter | Run synthetic integration tests and a route-free simulation | Position propagation, heading conversion, uncertainty, logs and evaluation output |
| OSM constraints | Repeat controlled simulation or measured movement with OSM disabled and enabled on cached graph coverage | Road hypotheses, off-road weighting, particle spread; compare the same input log where possible |
| Short physical route | Only after axis and stationary tests pass, use a secured mount in a traffic-free area with a stationary laptop operator | Independently measured distance/turns, raw AR poses, accepted motion, endpoint/trajectory error and OSM status |

Define acceptable error before reviewing each measured run. Keep the raw logs;
do not select a scale multiplier after seeing a result. AR Teleop tracking quality
is not sent in its packet, so accepted/rejected status is only the adapter's
plausibility check, not a confidence score.

## Commands

### Acceleration-window update (November 29)

**Rollback after further field testing:** `per_frame` is again the default
acceleration mode. On log `20261129T095020_5ee32954.jsonl`, the experimental
window yielded 38.32 m net displacement for a reported 19 m run; replay with
the earlier gate yielded 24.52 m. Neither is accurate. The raw phone horizontal
endpoint was already 28.95 m from its start. Do not interpret rollback as a
tracking fix. Keep further distance tests paused pending raw-pose investigation.
The window mode remains an explicit experimental API option:
`arcore_settings.acceleration_mode = "windowed"`. New session metadata records
all effective adapter settings. Earlier logs may omit the acceleration mode;
their original behavior must be established from the recorded diagnostics.

The experimental mode compares average velocities across adjacent sender-time windows
(default `acceleration_window_s=0.25`) instead of differentiating individual
frame speeds. Speed-jump, yaw-rate and timestamp checks remain active. The
window uses fixed calibrated-frame horizontal displacement vectors. Rejected
jumps reset its history. The acceleration check has a warm-up/detection delay;
it does not undo previously accepted increments or smooth the trajectory.

Raw packet replay (does not start hardware or modify the source log):

```powershell
.\.venv\Scripts\python.exe replay_arcore.py results\sessions\SESSION.jsonl --output results\adapter_replay.json
```

Comparison of saved runs, with the same axes and no scale multiplier:

| Run | Previous net / accumulated (m) | Windowed net / accumulated (m) |
|---|---|---|
| Stationary, d59ef7ce | 0.39 / 1.44 | 0.35 / 1.54 |
| Approximately 2 m, f5a025eb | 1.50 / 1.74 | 1.79 / 2.11 |
| Reported 9 m, 321be603 | 6.02 / 25.51 | 8.35 / 37.66 |

These are offline adapter replays, not successful field validation. The 9 m
recording still has a highly inconsistent path; its nearer endpoint must not be
treated as evidence of correct tracking. Stationary accumulated noise increases
slightly. This change reduces short-interval acceleration rejections but admits
more noise. Direction/frame interpretation and incoming tracking remain unresolved.
The full comparison is in `results/arcore_window_comparison.json` when generated.
Restart the backend to load the change; keep OSM off during motion diagnosis.

Start the receiver-only diagnostic (do not run it while backend owns port 5005):

```powershell
.\.venv\Scripts\python.exe test_arcore.py --port 5005
```

Run the backend/dashboard:

```powershell
.\.venv\Scripts\python.exe -m uvicorn particlefilterbackend.engine:app --host 127.0.0.1 --port 8000
```

Dashboard: `http://127.0.0.1:8000/`. API: `http://127.0.0.1:8000/docs`.
The current state and adapter/UDP diagnostics are at
`http://127.0.0.1:8000/api/localization/state`.

Evaluate a stopped session using the JSONL path shown in the dashboard:

```powershell
.\.venv\Scripts\python.exe evaluate_localization.py results\sessions\SESSION.jsonl --measured-distance-m 5 --output results\evaluation.json
.\.venv\Scripts\python.exe replay_motion.py results\sessions\SESSION.jsonl --disable-osm --output results\without_osm.jsonl
```

Reference CSV is `timestamp_s,lat,lon[,heading_deg]`. Use a shared time origin
or an explicit `--reference-offset-s`. Phone GPS is evaluation-only and itself
noisy; do not feed it to the filter.

## Troubleshooting

| Symptom | Check |
|---|---|
| `WinError 10048` / bind conflict | Stop the other `test_arcore.py` or backend process using UDP 5005. |
| No packets | Confirm app target is laptop LAN IPv4 (not localhost), UDP port 5005, same subnet, Windows Firewall and hotspot client isolation. |
| Packets arrive but pose is not updating | Check `play`, sender timestamp changes, malformed count and adapter status. A calibration event requires a fresh session. |
| Motion signs are reversed | Recheck the dashboard's forward/right axis choices with one-direction movement at a time. Axes must be perpendicular. |
| Rejections rise during normal movement | Inspect raw sender intervals and position/yaw deltas. Do not raise thresholds until a measured legitimate packet interval is known. |
| Sudden estimate jump | Check for AR Teleop recalibration, tracking-origin reset, phone movement in its mount or implausible pose jump. Start a new session after re-alignment. |
| Map unavailable | Check `src/osm_matching/config.py`, cached GraphML and map download status. Overpass 502 means retry later or use the existing cache. |
| No plausible road hypotheses | Confirm start point, heading, selected OSM area and that the graph covers the actual road. OSM constraints do not teleport the estimate to a road. |
| Estimate looks too precise | Particle spread is a model statistic, not measured accuracy. Preserve an independent measured route for evaluation. |

This prototype must not control a scooter. Use a secured mount, a controlled
traffic-free test area and a separate stationary monitoring operator.
