"""Localization map and manual-start configuration."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OSM_CACHE_DIR = PROJECT_ROOT / "data" / "osm"

# Default test area: RV College of Engineering, Bengaluru.
AREA_CENTER = (12.9237, 77.4987)  # RVCE campus; latitude, longitude
AREA_RADIUS_M = 1000
AREA_NAME = "rvce_v1"

# Optional UI defaults; None leaves start selection to a map click.
INITIAL_POSITION = None
INITIAL_POSITION_UNCERTAINTY_M = 5.0
INITIAL_HEADING_DEG_FROM_EAST = None
