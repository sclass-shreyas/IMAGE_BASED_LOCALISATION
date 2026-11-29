# Research Handover: AR Teleop, OpenStreetMap, and Particle-Filter Localization

**Prepared from the final `today_latest` repository, its available local session logs, project documentation, Git history, and the development conversation.**

This is a research handover, not a paper draft. It records implementation and development evidence without asserting validated localization accuracy or research novelty.

## Evidence labels

- **VERIFIED IN FINAL CODE** — directly checked in the current repository.
- **DOCUMENTED IN DEVELOPMENT CONVERSATION** — reported by a developer during implementation; the repository may not independently verify it.
- **EXPERIMENTALLY OBSERVED** — appears in a preserved runtime log or a reported physical test. It is not necessarily a controlled or ground-truth-referenced result.
- **REQUIRES DEVELOPER CONFIRMATION** — the paper team should confirm the event, setup, interpretation, or measurement with the developers.
- **ABANDONED APPROACH** — developed or tested earlier, but removed from the current branch's main system.
- **UNVERIFIED HYPOTHESIS** — plausible interpretation that was not established from the available evidence.

## 1. Project overview

### Original problem statement

**DOCUMENTED IN DEVELOPMENT CONVERSATION.** The initial stated research problem was to develop a map-based vehicle localization system using OpenStreetMap (OSM) and a particle filter, especially for urban settings where GPS may be noisy, unreliable, or temporarily unavailable. The early proposed formulation combined OSM road-network information, simulated vehicle motion, noisy position measurements, and probabilistic particle filtering.

The first practical prototype did not implement that formulation literally. It explored camera OCR of signs and place names, fuzzy matching to OSM features, and particle-filter updates from those matches. Later, the team recognized that this depends on visible, mapped text and does not provide continuous movement between landmarks.

### Final problem addressed by this branch

**VERIFIED IN FINAL CODE.** The `today_latest` branch accepts metric relative poses from an Android AR Teleop/ARCore application over UDP, converts pose differences into local vehicle-frame motion, and feeds those increments into a particle filter initialized with a manually selected map position and heading. A cached OSM drivable-road graph supplies probabilistic spatial, directional, and connectivity constraints. The dashboard displays the estimate, uncertainty, particle set, raw baseline and a separately road-checked red trail.

This is a **locally initialized, GNSS-denied motion-localization prototype**. The estimator does not continuously consume GPS. It does not solve global localization from an unknown start: an operator supplies a starting latitude/longitude and heading, while AR Teleop supplies relative motion.

### Objectives and achieved scope

| Objective | Status in final branch |
|---|---|
| Receive live Android pose updates | **VERIFIED IN FINAL CODE:** UDP JSON receiver on configurable port (default 5005), packet validation, bounded queue, status and raw-packet logging. Real reception is also evidenced by local logs. |
| Convert relative phone pose to vehicle motion | **VERIFIED IN FINAL CODE:** translation and quaternion processing, selectable perpendicular axes, yaw sign, plausibility checks. **Physical coordinate mapping remains unvalidated.** |
| Initialize position and heading manually | **VERIFIED IN FINAL CODE:** dashboard map click and heading input; initial prior uses configurable position and heading spread. |
| Predict position with particles | **VERIFIED IN FINAL CODE:** 600 particles by default, position/heading uncertainty, weighted estimate, ESS and resampling. |
| Constrain estimates with OSM roads | **VERIFIED IN FINAL CODE:** local metric road graph, road-distance/heading likelihood and topology penalty. This is soft weighting, not a guarantee that the posterior mean follows the road. |
| Display a continuous, road-validating path | **PARTIALLY VERIFIED IN FINAL CODE:** dashboard draws the raw estimate and a red trail whose individual displayed segments pass separate corridor, heading, direction and connectivity checks. Unsupported gaps are omitted. This display check does not alter the filter estimate. |
| Operate without continuous GNSS | **VERIFIED IN FINAL CODE:** no GPS input in the ARCore estimator. Optional reference CSVs are evaluation/visualization inputs. Manual start-pose entry is still required. |
| Demonstrate real-world use | **DOCUMENTED IN DEVELOPMENT CONVERSATION:** the user states that development and a real-world demonstration are complete. **REQUIRES DEVELOPER CONFIRMATION:** the repository contains no demonstration video or independent ground-truth data; its README and audit still say physical accuracy has not been established. |

### Scope and restrictions

- The current primary input is an existing Android AR Teleop application; this repository does not include a custom Android/ARCore app.
- The map area defaults to approximately RV College of Engineering, Bengaluru, centered at `12.876952, 77.534370`, with a 1,000 m radius. The area can be changed through the dashboard/API.
- A local GraphML drive graph is preferred. Cached graph availability is required for OSM weighting; the dashboard's public basemap tiles separately need internet access.
- Motion, position, road and heading uncertainty values are model outputs. They are not empirical confidence bounds until compared with an independent reference.
- It is a research prototype, not a safety-rated localization system. Do not use it to control a scooter or vehicle.

### Final system flow

```text
Android AR Teleop local pose (position + quaternion + timestamp)
  -> UDP JSON receiver and raw-packet log
  -> pose validation, duplicate/gap/jump checks, phone-axis projection
  -> metric forward/right/yaw increment
  -> particle prediction and uncertainty propagation
  -> periodic soft weighting against OSM drivable geometry/topology
  -> dashboard: PF mean, uncertainty, particles, baseline, and checked red trail
```

## 2. Evolution of the project

Dates below are based on available Git history and conversation chronology. The branch lineage is more reliable for code state than conversational descriptions of a feature.

| Phase | Earlier approach and problem | Change and reason | Outcome / status |
|---|---|---|---|
| **1. Initial OSM and particle-filter prototype (October 2026)** | The original project formulation used noisy motion/position observations and road constraints, but the team also explored camera OCR as a landmark source. | Developed a Python OSM matching pipeline and particle-filter branch structure. | Foundation for OSM data and PF work. Git history includes `person-4-particle-filter`, `person2-osm-matching`, `integration` and related commits. |
| **2. OCR-to-OSM localization** | Tesseract/OpenVINO OCR detected text, then normalization/fuzzy matching searched OSM names. Generic fragments produced false candidates; OCR confidence and OSM feature-name mismatch meant useful text might not match. A single candidate could dominate or appear to freeze location; multiple-cue fusion was questioned. OSM tile 403 blocking also obscured the map in one dashboard run. | Improved query parsing and multiword/combinatorial matching while preserving a previously working OCR stage; changed map presentation/tiles and camera preview behavior. | **ABANDONED APPROACH on current branch.** The user reported OCR and some named-cue localization worked (e.g. Mechanical Block, MM Foods, Library), but text dependence was judged too restrictive for continuous localization. Legacy work remains in earlier Git history/branches, not in `today_latest`. |
| **3. Motion estimation discussion** | A particle filter alone cannot infer travel between visual landmarks. A phone IMU can provide turns/acceleration but double integration drifts; a monocular camera provides image motion but pixel change alone is not metric distance. | Explored IMU, wheel speed, GNSS-assisted references, visual odometry, and trajectory/distance evaluation. The user explicitly wanted to avoid continuous GNSS inputs. | Established the distinction between motion prediction and map/landmark correction. No wheel encoder or other external odometer was added. |
| **4. Monocular ground-plane visual odometry (November 2026)** | Camera optical flow and calibrated ground-plane homography were developed to turn tracked image points into metre-scale motion. It required a rigid mount, fixed resolution and flat visible ground; camera pitch, vibration, slopes, motion blur and network stream latency were concerns. | Added calibration capture/calibration code and metric VO integration (Git commit `1f961b9`, Nov. 24). Six user-marked points produced a reported fit RMS of 0.026 m. | **ABANDONED APPROACH on current branch.** The RMS was a calibration fit residual, not travel-distance accuracy. The user observed large motion-distance errors and explored an unvalidated `×2.4` display comparison. The current branch removes this camera/VO pipeline. |
| **5. Existing AR Teleop/ARCore input selected** | Monocular VO needed calibration and gave unstable metric motion in the field. Phone IMU alone was also considered unreliable for long-term distance. | The user identified an existing AR Teleop test/app as the intended sensor source and authorized development around it. A phone's visual-inertial local pose stream replaces laptop camera processing. | Main architecture became UDP phone-pose ingestion and an ARCore adapter; no custom Android app is present in this repo. |
| **6. ARCore adapter and road-filter integration** | Sender local axes/quaternion are not geographic axes. Repeated UDP packets are not necessarily new poses; calibration resets and gaps can look like movement. | Added normalized quaternion decoding, pose differencing, configurable axis mapping, duplicate suppression, plausibility checks, logs, manual map start pose and shared PF updates. Added GraphML OSM drive graph and simulation mode. | Present in final branch. Physical frame/heading agreement and scale remain uncertain despite software tests. |
| **7. Alignment and acceleration experiments** | Repeated discontinuities, false acceleration, and disagreement between expected and estimated direction/distance led to attempts to learn a horizontal direction from the first straight segment and to compare acceleration across windows. | Implemented optional straight-start alignment (1.5 m minimum in UI) and optional halt-on-jump, plus `windowed` acceleration mode. | **Experimental, OFF by default.** Alignment failures (`realignment_required`, vertical-motion checks) led to disabling it by default. Windowed acceleration reduced rejections but admitted drift in saved-log comparisons; `per_frame` was restored as the default. No arbitrary distance multiplier is part of the filter. |
| **8. Road-checked display trail** | A raw trace could be visually misleading/off-road. Conversely, the conservative path logic broke the red line after rejected motion, so small accepted increments often failed to reach the 0.2 m line-drawing threshold. | Added a separate red display trail with a 7 m geometry corridor, heading/direction checks and connected-edge test. Latest change (`01974d3`) preserves the drawing anchor through at most two acceleration rejects if valid motion resumes within 0.5 s. | Present in final branch. This only changes line continuity. Every bridged segment still passes checks; pose jumps, timeouts and longer gaps break the trail. It does not recover rejected travel or correct the PF state. |

## 3. Engineering design decisions

### Sensor and motion source

- **AR Teleop local visual-inertial pose chosen over laptop webcam VO.** The phone app provides pose position and orientation, avoiding the ground-plane homography and frame-rate/scale calibration path. Trade-off: the developers rely on the app's internal tracking and must correctly transform its local frame. Its tracking confidence is not included in the consumed packet.
- **Existing Android application chosen over custom app development.** This reduced implementation scope. The repository therefore cannot control or verify app internals, calibration semantics, camera selection, tracking reset behavior, or version-specific frame conventions.
- **No continuous GNSS in the estimator.** A manual initial map position and heading align local motion to geography. GPS may be recorded separately for evaluation; it must not be fed into the GNSS-denied estimate. This is relative localization after manual initialization, not self-contained global localization.
- **Camera stream, laptop webcam, prerecorded video and visual calibration are not final estimator inputs.** They were explored earlier, but this branch's API modes are ARCore/AR Teleop and simulated metric motion.

### Coordinate systems and units

- `src/arcore_receiver.py` expects JSON fields `ts, tx, ty, tz, qx, qy, qz, qw`, with optional `play`/`calibrate`. It normalizes the quaternion and interprets it as an active rotation in **xyzw** order.
- Packet translations are assumed to be metres. This is an interface assumption derived from the sender; no independent unit calibration is implemented.
- Tool axes are mapped to vehicle forward/right by two perpendicular signed axes. Current default: `forward_axis=-Y`, `right_axis=-X`, `yaw_sign=+1`. A third vertical axis is formed from their cross product; vertical translation is reported diagnostically and omitted from horizontal motion.
- Heading is counter-clockwise from east: east 0°, north 90°, west 180°, south 270°. Compass bearing is converted by `(90 - compass_bearing) % 360`.
- Body motion is composed into east/north using the particle heading. For a local increment:

  ```text
  east  = forward*cos(heading) + right*sin(heading)
  north = forward*sin(heading) - right*cos(heading)
  ```

- `LocalFrame` in `src/road_network.py` projects WGS84 coordinates to a local azimuthal-equidistant metric frame around the configured origin. OSM distances are not computed directly from latitude/longitude degrees.
- **Unresolved physical issue:** selecting axis labels and yaw sign does not prove that the installed AR Teleop version reports those axes/rotation in that convention. Recent field logs show lateral/heading disagreement; root cause has not been established.

### Motion validation and filtering

- Default `AdapterSettings`: maximum sender interval 1 s, speed 15 m/s, acceleration 12 m/s², yaw rate 3.5 rad/s; stationary epsilons 0.001 m/rad. These are plausibility gates, not learned sensor-noise parameters.
- Duplicate timestamps and unchanged poses do not create motion. Longer gaps, jumps and excessive acceleration/yaw can reject increments and rebaseline. Rebaseline prevents a single jump from being integrated as travel, but may omit real displacement.
- Acceleration defaults to `per_frame`. `windowed` remains an explicit experimental alternative; it compares adjacent average-velocity windows (`0.25 s` default) and may delay rejection. It does not retroactively smooth or undo emitted motion.
- `ArcoreRuntime` emits timeout motion updates after the stream is quiet. The PF expands its uncertainty in missing intervals. Therefore, stop the localization session promptly after a test; leaving it active can make its uncertainty enormous and can make the final row unrelated to the motion interval.
- The PF has state `(x, y, heading)` per particle. Defaults: 600 particles, road-distance sigma 7 m, road-heading sigma 0.65 rad, missing-motion spread coefficient 2 m/√s, motion noise fraction 0.08, resample threshold 0.5 ESS fraction. Values are code defaults, not empirically fitted from the field data.
- Valid motion propagates particles; missing motion adds random spread and does not reweight against roads. OSM weighting runs after about 0.5 m of valid motion. Systematic resampling occurs below the ESS threshold; small rejuvenation noise is added without snapping particles to road centerlines.
- The reported PF position is a weighted mean and heading a circular mean. `uncertainty_meters`, covariance and `radius95_m` summarize the particle distribution under the model. They are not observed error bounds.

### OSM use and path presentation

- OSMnx downloads a drivable graph (`network_type="drive"`) and caches GraphML using center/radius in the filename. The default graph area is 1 km around the configured RVCE point.
- Road distance and orientation create a soft particle likelihood. Connectivity is represented using directed edges and a bounded graph-search penalty for implausible transitions. It is not a strict route planner and does not force the vehicle to follow a selected destination route.
- A legacy GeoPackage fallback is labeled `legacy_geometry_bidirectional`; it rebuilds a bidirectional geometry graph and loses OSM direction restrictions. For one-way evaluation, verify `network_source == "osm_drive_graph"`.
- Dashboard red trail is a separate display validation, not the filter's motion correction. Purple dashed filter trail can show unmodified estimates; grey is baseline; amber is heading. The marker remains the PF estimate.
- OSM tile-provider blocking is separate from local road geometry. Public basemap tiles may fail while cached graph data remains usable. An earlier 403 was a tile usage block, not evidence that candidate matching or graph loading was broken.

### Initialization and timing

- Initial latitude/longitude is manually selected on the map; heading is typed/derived from the known direction. Defaults for initial spread in the UI/API are position sigma 3 m and heading sigma 10° (verify specific sessions in their metadata).
- AR Teleop calibration must occur while stationary and before the localization interval. Its origin is local. Recalibrating mid-session changes the reference frame; a fresh localization session is required.
- The phone and laptop need network reachability (same Wi-Fi/hotspot or routing that permits UDP). Receiver defaults to port 5005 and binds all host interfaces; the dashboard is on local port 8000. Running standalone `test_arcore.py` concurrently can occupy the UDP port.
- Start pose, initial heading, selected axis preset, calibration state, packet timing, and correct cached map coverage are prerequisites. A plausible map point alone does not globally anchor ARCore.

## 4. Technical challenges and resolutions

| Challenge and symptom | Established cause / attempts | Current resolution and remaining limit |
|---|---|---|
| OCR text detected but no OSM candidate, or one candidate seemed to dominate | OCR fragments and place names do not always match OSM naming/tags; generic text and confidence thresholds rejected observations. Multi-cue fusion behavior was questioned. | Parsing/search was improved in the earlier branch. OCR is removed from `today_latest`; this issue is no longer in the main pipeline. |
| OSM map background showed repeated 403 “Access blocked” tiles | Public OSM tile server blocked the usage pattern; this was a basemap issue, not an OSM query or PF failure. | Tile/map display changes and cached graph support were pursued. Current geometry graph is local, but public tiles still require normal access. |
| Camera stream unreliable; metric output depended on calibration and lag | Network phone video, frame drops and homography calibration made continuous VO difficult; the camera model assumed rigid mount and flat plane. | Replaced the main motion input with AR Teleop pose packets. Old VO result/calibration is not evidence for current method. |
| UDP socket conflict (`WinError 10048`) | More than one process attempted to bind port 5005 (diagnostic and backend) or a prior backend held a port. | Stop the process that owns the port; run only one receiver. Backend binds synchronously and returns a conflict. HTTP port 8000 can also be occupied by a prior Uvicorn process. |
| Same-axis selections failed request validation | Forward and right vectors must be perpendicular; a submitted `+X,+X` pair violated this invariant. | API validation rejects invalid axes. UI offers perpendicular signed axis choices. This prevents malformed basis selection but does not verify correct physical axes. |
| Motion direction/scale disagreed with physical movement | Field logs and user-reported runs show inconsistent direction and distance; quaternion interpretation, app frame, phone axes, calibration, tracking drift or mount movement could contribute. | Axis options and provisional alignment exist; defaults for alignment/halt remain off after failures. **No definitive root cause or validated physical fix is established.** |
| Windowed acceleration reduced rejections but enlarged drift | Saved-log replay admitted more noisy increments. On one reported 9 m log: previous gate gave net 6.02 m / accumulated 25.51 m; windowed gave 8.35 m / 37.66 m. The nearer endpoint did not make the path correct. | Default restored to conservative `per_frame`. Windowed mode stays experimental. No accepted scale multiplier is used. |
| Straight-start alignment trapped sessions in failure states | Alignment assumes the first 1.5 m is straight and along entered heading; failed vertical, mount rotation, packet gap or stability checks caused `realignment_required`. | Optional alignment and halt-on-jump are off by default. Tests verify synthetic cases only; physical use remains unverified. |
| Red path disappeared despite movement | Earlier trail logic cleared its anchor on each rejected packet. Frequent acceleration rejects prevented accepted increments from reaching the 0.2 m display threshold. | Latest `RoadTrail` preserves the anchor through up to two acceleration rejects if valid motion resumes within 0.5 s. It still breaks on gaps/jumps/timeouts and applies the road checks. This alters display continuity only. |
| OSM seemed not to constrain the displayed estimate | PF road likelihood is soft and intermittent; missing/rejected motion is not road-reweighted. The baseline trace is explicitly unconstrained. The red line is post-estimate segment validation, not the PF state itself. | Dashboard exposes road status/hypotheses and optional raw trail. A red segment's existence does not prove the PF posterior mean is on-road or accurate. |
| Uncertainty ballooned after Teleop stopped | Runtime continues periodic invalid `pose_timeout` updates; filter deliberately increases spread during missing motion. | Stop localization before stopping/after completing motion. In analysis, distinguish last valid motion from later timeout rows. This lifecycle behavior is in current code, not a sensor failure diagnosis. |

### Coordinate-frame caution

The adapter's mathematics is explicit, but physical interpretation is provisional. It rotates selected tool axes with the packet quaternion, projects forward vectors into a chosen horizontal plane to estimate yaw, projects translation into forward/right/up axes, maps calibrated-frame translation through the initial geographic heading, then supplies local metric increments to the PF. There are several conventions at this boundary: sender axis handedness, quaternion active/passive interpretation, start-heading convention, yaw sign, and phone mount orientation. Software unit tests establish internal consistency for chosen conventions; they do not establish that AR Teleop emits the assumed convention on the developers' phone.

In particular, a recorded 9 m attempt (described as straight by the user) had a baseline endpoint only 6.02 m from start; raw sender endpoint displacement was about 10 m in 3D, with a substantial vertical component. This is consistent with frame/tracking or setup problems, but does not by itself identify which one.

## 5. Final implementation verification

The repository on branch `today_latest` at handover was clean and at commit `01974d3` (`Preserve road trail across brief acceleration rejections`), following snapshot commit `8a67b8e` and metric-VO commit `1f961b9`. The Git history contains earlier OCR/OSM work and separate branches. The current working tree, not earlier plans, is authoritative for the implementation list below.

| Feature | Final status |
|---|---|
| AR Teleop UDP JSON receiver, schema validation, bounded queue, packet counters and raw packet logging | **VERIFIED IN FINAL CODE** — `src/arcore_receiver.py`, `ArcoreUdpReceiver`, `decode_pose`. |
| Relative pose-to-motion adapter; axis/yaw settings; thresholds; duplicate/gap/jump handling | **VERIFIED IN FINAL CODE** — `ArcoreMotionAdapter`, `AdapterSettings`. Physical axes and metrics are not validated by unit tests. |
| ARCore runtime/session lifecycle and JSONL logging | **VERIFIED IN FINAL CODE** — `particlefilterbackend/arcore_runtime.py`. |
| Road particle filter, missing-motion spread, OSM soft likelihood, topology penalty, ESS/resampling | **VERIFIED IN FINAL CODE** — `particlefilterbackend/road_filter.py`, `src/road_network.py`. |
| Manual start position/heading, OSM toggle, source selection, telemetry and map | **VERIFIED IN FINAL CODE** — `particlefilterfrontend/index.html`, `dashboard.js`, API in `motion_api.py`. |
| Route-free metric motion simulation and evaluation/replay scripts | **VERIFIED IN FINAL CODE** — simulation is a fallback/software test, not physical evidence. |
| Red road-checked display trail and transient acceleration-reject bridging | **VERIFIED IN FINAL CODE** — `src/road_trail.py`, called from `ArcoreRuntime`; regression tests. The checked trail does not replace the PF estimate. |
| Straight-start alignment and halt-on-jump | **VERIFIED AS OPTIONAL CODE; EXPERIMENTAL.** Both default false in `AdapterSettings`; dashboard can opt in. Earlier attempts failed in field use. |
| OSM route planner/destination-guided route | **REMOVED / NOT PRESENT IN THIS BRANCH.** Simulation is route-free; roads are constraints, not a planned route. |
| OCR, Tesseract/OpenVINO pipeline, fuzzy name matching, OCR observation updates | **REMOVED FROM CURRENT BRANCH.** Earlier Git branches preserve the old project line. |
| Live camera stream, webcam optical flow, calibrated ground-plane VO, capture calibration UI | **REMOVED FROM CURRENT BRANCH.** Earlier code/history and local calibration artifacts may remain outside tracked files. |
| Phone IMU samples as separate sensor observations | **NOT PRESENT AS A DISTINCT INPUT.** AR Teleop pose may internally be visual-inertial, but this code receives pose packets only; it does not separately ingest accelerometer/gyroscope samples. |
| Continuous GNSS correction | **NOT PRESENT.** Optional evaluation reference CSV/overlay is separate. |
| Demonstrated accuracy, calibrated sensor covariance, proven scale, robust arbitrary phone-mount alignment | **NOT VERIFIED.** No truth-linked physical benchmark is in the repository. |
| Automated tests | The earlier development session ran `pytest -q` with **39 passed** (one Starlette/httpx deprecation warning). Tests are synthetic/software integration tests; rerun on the paper team's checked-out commit if citing current status. |

### Conversation/repository contradictions

1. The user's latest instruction says the real-world demonstration is complete. The current README says no physical scooter accuracy has been established, and `docs/upgrade_audit.md` says the ARCore physical frame and scooter accuracy were not demonstrated. Those docs appear stale relative to the user's final statement, but the repository contains no video or independent physical-reference dataset to resolve the contradiction. Treat “a demo was performed” as developer-reported and ask for the artifacts/details; do not state validated accuracy.
2. Earlier plans proposed mobile streaming, interactive ground-plane calibration, camera VO, OCR removal, IMU, GNSS reference, and broad evaluation tools. The final branch actually uses AR Teleop local pose; many camera/VO/OCR features were removed. The final files and branch audit establish this.
3. Earlier user-visible screenshots sometimes said OSM was on while dashboard details displayed `OSM OFF`, and vice versa. Determine OSM status from the session metadata (`enable_osm`) and `network_source`, not recollection or a cropped image.
4. Red path was at times described as road constraints “being followed.” In final code it is a display validation, whereas PF road weighting is a separate operation and can be skipped during missing motion.

## 6. Research-relevant assumptions and limitations

### Implemented assumptions

- AR Teleop pose `tx,ty,tz` is metric, timestamp-monotonic and belongs to a stable calibrated local origin.
- Quaternion values are a normalized xyzw active rotation and represent the phone/camera frame as interpreted by the adapter.
- Selected forward/right axes match the phone's physical mount, and initial compass heading is correctly converted to east-CCW convention.
- Motion between accepted samples is adequately represented by one local translation and yaw increment; vertical translation is discarded.
- A locally planar road map and OSM graph geometry/connectivity approximate traversable roads. The model's 7 m likelihood scale and 0.65 rad heading scale represent tolerances, not surveyed road widths/errors.
- The manually selected initial position and heading prior are meaningful. The PF does not estimate them globally from sensor/map data.
- Missing-motion uncertainty growth is a reasonable conservative response. It is model spread, not a calibrated probability distribution unless statistically validated.

### Experimentally observed limitations

- Motion logs contain many `excessive_acceleration`, `pose_jump`, `pose_time_gap` and `pose_timeout` statuses; which of these correspond to sensor error versus true abrupt motion is not established.
- Distance and net displacement can diverge greatly. Accumulated distance may inflate from jitter; endpoint displacement can still be wrong in direction.
- Reported straight walks/rides showed lateral, vertical or heading mismatch. The exact origin (axis convention, sensor tracking, mount, app calibration, route measurement) is unresolved.
- OSM does not reweight when there is no accepted motion. Extended timeouts can grow 95% model radius to hundreds of metres even after the physical movement has stopped.
- Straight-start alignment caused failure/rejection states in earlier attempts and is disabled by default.
- The external video-stream era had network lag/frame drops and lighting concerns; it is abandoned in the final method. Night conditions may have affected camera VO, but that is not evidence about current AR Teleop performance.

### Theoretical / suspected limitations

- **UNVERIFIED HYPOTHESIS:** quaternion frame handedness or active/passive interpretation may differ from the current assumption.
- **UNVERIFIED HYPOTHESIS:** ARCore tracking can drift/reset with low texture, low light, rapid motion, vibration, leaning, or occlusion; observed symptoms cannot isolate these factors.
- A road graph cannot distinguish parallel roads reliably when the initial prior and motion are broad, and road geometry may be incomplete or offset.
- Along-road position is weakly observable from “being near a road” alone. Roads constrain cross-track position and direction more directly than distance along a straight segment.
- Soft weighting may leave multiple hypotheses or allow an off-road weighted mean between road modes.
- `pose_timeout` spread continues indefinitely at runtime update cadence. The dashboard can look less certain over time despite no new physical movement.
- No independent scale calibration or inertial/encoder fusion corrects local pose scale/drift.

## 7. Experimental evidence

### Evidence policy

Do not combine displayed displacement, physical route length, and the old experimental `×2.4` value as if they were the same measurement. The `×2.4` value belonged to the abandoned visual-odometry experiment and was explicitly an unvalidated comparison; it is not used in the AR Teleop filter. No session log examined here contained timestamp-aligned GPS/survey truth (`reference` fields were absent). User-reported route lengths are valuable context but are not independently verified by the log.

### Conversation-reported physical attempts

| Attempt | Developer-reported setup/reference | Observed system output | Interpretation |
|---|---|---|---|
| Ground-plane fit (camera-VO phase) | User placed six measured ground points on a flat surface. | Calibration script reported RMS 0.026 m. | **EXPERIMENTALLY OBSERVED, abandoned method.** Fit residual only; no held-out validation and no implication of odometry accuracy. |
| Approx. 3 m camera-VO movement | User said vehicle moved exactly 3 m. | Dashboard/session result discussed as about 1.20 m estimated movement; rejection and stream quality issues were present. | Reported large short-run discrepancy; this was before AR Teleop became the main approach. Exact session/link should be confirmed. |
| Repeated 5 m camera-VO tests | User said one run was 5 m; Wi-Fi/source changed between runs. | One screen showed raw 0.73 m and comparison 1.75 m; later runs showed raw 1.78 m (`×2.4=4.27 m`) and 1.96 m (`×2.4=4.71 m`). | **DOCUMENTED/EXPERIMENTALLY OBSERVED.** The multiplier was selected experimentally and not validated; runs used changing conditions. Do not claim a calibrated 5 m accuracy. |
| Reported 9 m AR Teleop walk (straight) | User later said it was about 9 m, straight, phone facing forward. | Dashboard/session log `321be603`: 25.51 m accumulated, 6.02 m net, 20% rejection in the display; later analysis of raw pose endpoint found a substantial vertical component and inconsistent horizontal direction. | Strong evidence of inconsistency, not a valid 9 m result. Exact physical route and phone handling need confirmation. |
| Reported 19 m AR Teleop run, acceleration-window experiment | Docs associate run with `20261129T095020_5ee32954.jsonl`; OSM off in metadata; user reported about 19 m. | Windowed recorded run: baseline net 38.32 m; replay under earlier gate: 24.52 m; raw phone horizontal endpoint 28.95 m (documented in `docs/testing.md`). | Clear overestimate under both processing choices. Replaying one log isolates adapter behavior but remains dependent on the sender pose; neither value is ground truth. |
| Reported ~20 m run with OSM on | User supplied dashboard screenshot and described a vehicle run. | Screen showed accumulated 32.38 m, baseline net displacement 24.00 m, rejected 28.1%, OSM ON, one road hypothesis, and `not_reweighted_without_motion` at the captured state. | **EXPERIMENTALLY OBSERVED**, but screenshot state may include post-motion timeout. No independent endpoint reference. Demonstrates live map/filter output, not improved accuracy due to OSM. |

### Preserved local logs inspected at handover

The `results/` directory is excluded by `.gitignore`; the following logs are **local evidence, not tracked artifacts guaranteed to be in a GitHub clone**. Raw pose logs can be large. Preserve a copy for the paper team if permitted, along with checksums and a short metadata extract. Session file times use UTC in the filename; the application writes host-relative timestamps for motion.

| Session log | Metadata and motion summary | Important caveat |
|---|---|---|
| `results/sessions/20261129T092312_d59ef7ce.jsonl` | OSM off, heading east. 577 accepted `ok`, 6 acceleration rejects, 212 timeouts; accumulated 1.44 m, net 0.39 m. | Documented as stationary comparison; no reference. Long timeout tail increases final spread. |
| `results/sessions/20261129T092658_f5a025eb.jsonl` | OSM off, heading east. 129 accepted, 16 acceleration rejects, 1 pose jump; accumulated 1.74 m, net 1.50 m. Windowed replay: 2.11 m accumulated, 1.79 m net. | Docs label approximately 2 m; endpoint direction and actual movement reference were not recorded in the log. |
| `results/sessions/20261129T091455_321be603.jsonl` | OSM off, heading east. 673 accepted, 148 acceleration rejects, 7 jumps, 13 timeout updates; 25.51 m accumulated and 6.02 m net. Windowed replay: 37.66 m accumulated, 8.35 m net. | Described in docs/conversation as about 9 m straight. The packet path is inconsistent; endpoint closeness alone does not validate the trajectory. |
| `results/sessions/20261129T095020_5ee32954.jsonl` | OSM off, heading east. Documented experimental window-mode run associated with reported 19 m; see comparison above. | Confirm exact physical route and ensure old replay settings are captured before publication. |
| `results/sessions/20261129T120024_da324837.jsonl` | OSM on, heading west, default axes `-Y/-X`, alignment off. 130 raw packets, 61 accepted and 11 acceleration rejects; 57 duplicates. Valid interval lasted about 2.7 s. Accumulated 1.78 m, net 1.71 m; followed by 17 timeouts. | Local endpoint was roughly 0.79 m west and 1.52 m south, inconsistent with the entered west heading. Physical route length/direction for this particular log is not confirmed. |
| `results/sessions/20261129T120513_257e26e6.jsonl` | OSM on, initial heading east, axes `-Y/-X`, alignment off. 1,119 accepted, 470 acceleration rejects, 19 jumps and 2 time gaps. Accumulated 113.48 m; baseline net 19.05 m. PF OSM weighting occurred in 398 updates; 1,247 updates were not reweighted without motion. | Could correspond to a longer field run, but exact route length is not linked in metadata. Accumulation is grossly larger than endpoint displacement. No external reference. |
| `results/sessions/20261129T131628_078d9933.jsonl` | OSM on, initial heading west; 1,345 accepted, 429 acceleration rejects, 16 jumps, 102 timeouts. Accumulated 67.25 m; net 23.28 m. At the final valid pose, endpoint was about 4.8 m east and 22.8 m north from start; last file row radius was 42 m after timeout. | No linked measured route. Direction differs substantially from initial west; final timeout rows are not a continued movement path. |
| `results/sessions/20261129T131907_025ec386.jsonl` | OSM on, same initial location/heading and axes as prior row. 1,201 accepted, 349 acceleration rejects, 13 jumps, then over 3,500 timeout updates. Valid poses ended at 67.7 s; log continued past 7,500 s. Accumulated 53.13 m; net 18.55 m; 95% model radius exceeded 400 m by the end of the timeout tail. | Illustrates why the runtime should be stopped promptly and why final log rows can misrepresent the movement interval. No field distance linked. |

**Interpretive boundary:** these logs prove that packets were received and that the software produced motion/PF/OSM outputs. They do not prove the physical estimates were accurate. Session duration, route, motion mode (walk/scooter), mount, direction, lighting, network and ground-truth endpoints should be linked to each file by the developers before including quantitative results.

### Software evidence

- The development session ran the test suite with **39 passed** and one Starlette/httpx deprecation warning. The tests cover packet parsing, receiver lifecycle, synthetic pose transforms, filter composition, road matching, API lifecycle/logging, simulation, alignment failures and road-trail rules. They do not test Android tracking or physical vehicle accuracy.
- `results/arcore_window_comparison.json` records adapter-only replays for stationary, approximately 2 m, and reported 9 m logs. The script states it applies no OSM/PF correction and is not ground truth.
- `evaluate_localization.py` supports a time-aligned external CSV with `timestamp_s,lat,lon[,heading_deg]`; it interpolates across gaps up to a configurable threshold (default 2 s). Its metric output can include mean error/RMSE only when a reference exists. No paired reference file was found in the available tracked/project artifacts.
- `replay_motion.py` reruns recorded motion through the PF with OSM on/off. This is useful for controlled algorithm comparison on identical input; it is not a new physical experiment.
- No video file was found in the repository's listed project artifacts during this handover. **REQUIRES DEVELOPER CONFIRMATION:** the demonstration video may be stored elsewhere.

## 8. Repository navigation guide

| File | Responsibility | Paper sections supported | Key classes/functions |
|---|---|---|---|
| `README.md` | Current project architecture, startup, initialization, limitations | System, scope, reproducibility | Setup and operational instructions |
| `docs/upgrade_audit.md` | Notes retained/new/removed modules and testing caveats | Evolution, implementation verification | Current-branch audit; parts are stale vs final user statement |
| `docs/testing.md` | Physical procedures, settings, replay results, known problems | Methods, limitations, experimental context | Acceleration comparison; test matrix; troubleshooting |
| `src/arcore_receiver.py` | UDP decoding, quaternion/axis transform, motion gates | Sensor interface, motion estimation, coordinate transforms | `decode_pose`, `AdapterSettings`, `ArcoreMotionAdapter`, `ArcoreUdpReceiver` |
| `src/arcore_alignment.py` | Optional straight-start planar direction alignment | Experimental methods / ablations | `StraightStartAlignment.feed` |
| `particlefilterbackend/arcore_runtime.py` | Session control, packet processing, timeouts, logs and API state | System integration, runtime behavior | `ArcoreRuntime.start`, `_run`, `_publish_motion`, `state` |
| `particlefilterbackend/road_filter.py` | Metric particle filter, prediction, uncertainty, OSM update | Localization algorithm | `advance_pose`, `FilterSettings`, `RoadParticleFilter.step`, `_weight_roads`, `state` |
| `src/road_network.py` | OSMnx GraphML, local metric projection, directed edge matching and transitions | Map model and geographic constraints | `LocalFrame`, `download_graph`, `load_graph`, `RoadNetwork.match`, `transition_penalty` |
| `src/road_trail.py` | Separate road/heading validation for red dashboard line | Visualization / display policy | `RoadTrail.add`, `reject_motion`, `break_path`, `state` |
| `src/simulation.py` | Synthetic route-free metric inputs and held-out simulated truth | Software verification method | `parse_motion_sequence`, `MotionSequenceSimulator.step` |
| `particlefilterbackend/motion_api.py` | Pydantic request validation and HTTP localization endpoints | API/system integration | `SessionRequest`, `/start`, `/stop`, `/pause`, `/state`, map download endpoints |
| `particlefilterbackend/engine.py` | FastAPI lifecycle and dashboard serving | Deployment | `app`, lifespan stop hooks |
| `particlefilterfrontend/index.html`, `dashboard.js` | Map, controls, estimates, trails, reference overlay | Demonstration interface | `request`, `poll`, map click initialization |
| `evaluate_localization.py` | Compare logs to external reference CSV/simulation truth | Evaluation protocol | `evaluate` |
| `replay_arcore.py` | Reprocess raw packets through adapter | Motion adapter analysis | `replay` |
| `replay_motion.py` | Reprocess logged increments through PF with optional OSM off | OSM/PF ablation | `main` |
| `tests/test_arcore_receiver.py` | Adapter/receiver unit tests | Software validation | Tests listed in file |
| `tests/test_motion_localization.py` | PF and road-network synthetic tests | Algorithm verification | `small_network`, motion/filter tests |
| `tests/test_motion_integration.py` | API/simulation/live receiver integration tests | Integration validation | TestClient sessions/logging |
| `tests/test_arcore_alignment.py` | Alignment and discontinuity unit tests | Experimental option validation | `aligned_adapter`, synthetic failures |
| `tests/test_road_trail.py` | Red-trail display rule tests | Dashboard output validation | `RoadTrail` regression tests |
| `test_arcore.py` | Standalone receiver diagnostic | Setup/debugging only | CLI UDP receiver; cannot share port 5005 with backend |
| `requirements.txt` | Python runtime/test dependencies | Reproducibility | FastAPI, Uvicorn, NumPy, SciPy, NetworkX, Shapely, pyproj, OSMnx, GeoPandas, pandas, pytest |

## 9. Research claims and evidence

| Potential claim | Supporting evidence | Evidence strength | More validation required? |
|---|---|---|---|
| The repository implements a live AR Teleop-to-PF-to-OSM localization pipeline. | Final source modules, API, dashboard, automated integration tests, local raw/update session logs. | **Strong for implementation; not for accuracy.** | No for describing code; yes for any performance assertion. |
| The estimator does not use continuous GNSS. | Final code input schema, session metadata `reference_policy`, evaluator separation. | **Strong in code.** | Confirm no external/manual GPS correction occurred in demonstration. |
| OSM geometry/topology probabilistically affects particle weights. | `RoadParticleFilter._weight_roads`, `RoadNetwork.match/transition_penalty`, tests and logs reporting OSM source/road status. | **Strong for implementation; weak for field benefit.** | Paired, controlled OSM-on/off experiments on identical motion and independent truth. |
| Road constraints improve localization accuracy. | No controlled, ground-truth-linked OSM-on/off evaluation was located; screenshots show estimates/road hypotheses only. | **Unsupported by present evidence.** | Yes; repeated paired runs with same start, route, reference and motion quality. |
| The system supports online phone pose reception and dashboard display. | Receiver/API and session logs with raw UDP packets and live updates. | **Moderate to strong for operation on the tested setup.** | Document phone model, app version, Wi-Fi, run duration, and repeatability. |
| The system accurately estimates distance/heading on a scooter. | Conversation includes physical-distance statements and inconsistent displayed estimates; logs show discrepancies and no reference trajectory. | **Weak / contradictory.** | Yes; independent surveyed distances/heading, repeated stationary/straight/turn tests, predeclared error limits. |
| Particle uncertainty reflects actual position error. | PF covariance and spread calculation only; no calibration of predicted uncertainty against empirical errors. | **Unsupported.** | Yes; reliability/coverage analysis over many reference-aligned runs. |
| Red trail follows road constraints. | Separate `RoadTrail` code checks geometry/direction/connectivity and tests; screenshot displays red trail. | **Moderate for checked display segments.** | Confirm actual OSM graph coverage and trace in each demo; do not equate it with PF correction or accuracy. |
| The method is novel. | No literature review or systematic comparison is included in repository or conversation. | **No evidence.** | Yes; comprehensive related-work review and precise contribution statement. |
| Simulation demonstrates software consistency. | Deterministic simulation separates synthetic truth from estimator; API and PF tests. | **Strong for synthetic behavior within tested assumptions.** | Not for physical tracking; field validation is separate. |

## 10. Missing information and developer questions

The paper authors should interview the two developers and capture answers before writing quantitative claims:

1. What is the exact final demonstration video/file and where is it stored? Does it show the live dashboard and physical movement in one continuous recording?
2. Which phone model, Android version, AR Teleop app/version, camera, frame/tracking settings and calibration sequence were used?
3. Was the phone handheld or in a scooter holder for each run? For mounted tests, specify portrait/landscape, rear-camera direction, tilt, holder rigidity, mounting point, and whether a person pushed the scooter or used its motor.
4. What exactly was the final real-world demonstration: walk, pushed scooter, powered scooter, route length, route geometry, turns, speed, start/end, surface, lighting and number of repetitions?
5. Which session-log filenames correspond to each physical attempt, and which listed local logs were automated/simulation tests rather than field data?
6. How were nominal distances measured (tape, surveyed points, map distance, wheel count, or estimate)? What was the measurement uncertainty? Were endpoint coordinates measured independently?
7. Was any phone GNSS logged or visible during a demonstration? If yes, confirm it never entered the estimator and identify exactly how it was used for evaluation.
8. Which runs had OSM enabled? Use the JSONL metadata, not a remembered/cropped dashboard screenshot. Was the loaded source the GraphML `osm_drive_graph` or legacy bidirectional GeoPackage?
9. Did any run use `align_forward_on_start=true`, `halt_on_pose_jump=true`, `acceleration_mode="windowed"`, nondefault axes, or altered thresholds? Match each result to recorded session metadata.
10. Did developers observe low-light, vibration, phone-mount rotation, scooter lean, road slopes, phone tracking resets, Wi-Fi loss, app calibration reset, or transport stalls? Which are directly observed versus suspected?
11. Were the red trail and particle marker visible in the final video? Did the red line include gaps, and was the purple raw filter trail enabled?
12. What error limits were acceptable before testing, and were they set in advance? If not, describe evaluation as exploratory rather than a benchmark.
13. Is the current branch/commit exactly the version used in the final demo? The user stated demo completion, but repository documentation has not been updated to reconcile that claim with its older “not demonstrated” notes.
14. Can the ignored local JSONL logs and OSM graph be retained/shared with the paper team? Results are excluded from Git, and raw logs may be several megabytes each.
15. What are the intended research contribution and comparison baseline? A novelty claim requires a literature review beyond the software history in this handover.

## Suggested paper framing

Until independent measurements are assembled, a defensible description is: **“We implemented and demonstrated a prototype that integrates manually initialized AR Teleop relative pose, a metric particle filter, and soft OSM drivable-road constraints, and evaluated its software behavior with synthetic tests and exploratory field runs.”**

Do not substitute “accurately localizes autonomous vehicles in urban GPS-denied environments” for that statement without controlled, reference-based experiments. Report separately: packet reception, accepted motion, accumulated distance, endpoint displacement, OSM hypothesis behavior, model uncertainty, and independent position error. State explicitly that only the last quantity measures localization accuracy against a reference.

---

**Source snapshot:** current local checkout `today_latest`, commit `01974d3`, plus developer conversation through 29 November 2026. Local session logs were inspected but are ignored by Git. Recheck the branch and generated artifacts before the paper submission.
