# AR Teleop branch implementation summary

## Retained components

- `particlefilterbackend/road_filter.py`: metric particle state, motion prediction,
  OSM soft weighting, connected-edge transition logic, resampling and uncertainty.
- `src/road_network.py`: local metric projection, GraphML cache/download, road
  geometry and topology. Route planning is no longer part of the application UI.
- `evaluate_localization.py`, `replay_motion.py`: timestamped log evaluation and
  OSM-on/off replay.
- Leaflet dashboard and the map cache under `data/osm`.

## New or adapted components

- `src/arcore_receiver.py`: UDP JSON validation, bounded latest-packet queue,
  packet statistics and local AR pose to metric motion adapter.
- `particlefilterbackend/arcore_runtime.py`: UDP session lifecycle, shared PF,
  packet/update logging, timeout handling and diagnostics.
- `particlefilterbackend/motion_runtime.py`, `src/simulation.py`: synthetic
  metric motion sequences without a destination or route planner.
- `particlefilterbackend/motion_api.py`, `engine.py`, frontend: AR Teleop default,
  manual start pose, axis selection, OSM toggle and live adapter telemetry.
- `test_arcore.py`: standalone receiver diagnostic using the same decoder as the
  backend.

## Removed from this branch

The camera stream, optical flow, ground-plane homography/calibration, OCR engines,
text-to-OSM matching, legacy OCR API/dashboard, camera input controls and route-
destination simulation were removed from the ARCore branch. The `latest-version`
branch preserves the earlier project line. The OSM name-matching package contents
were removed except its shared configuration module used by the road graph.

## Not yet demonstrated

Automated tests verify packet decoding, adapter math, lifecycle, simulation,
particle filtering and API logging. They cannot verify the physical AR Teleop
coordinate frame, phone calibration semantics, Wi-Fi behavior, AR tracking drift
or scooter accuracy. Those require the staged controlled tests in
`docs/testing.md`; axis mapping remains provisional until then.
