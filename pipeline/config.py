"""Shared settings. Every URL can be overridden with an environment variable so the
whole pipeline can be tested offline against sample files (see tests/make_sample_data.py)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Citi Bike live feed (GBFS). Covers NYC and Jersey City stations.
GBFS_ROOT = os.getenv("GBFS_ROOT", "https://gbfs.citibikenyc.com/gbfs/2.3/gbfs.json")

# Citi Bike monthly trip history (public S3 bucket).
TRIPS_BUCKET = os.getenv("TRIPS_BUCKET", "https://s3.amazonaws.com/tripdata")

# NOAA daily weather (no API key needed for this endpoint).
NOAA_URL = os.getenv("NOAA_URL", "https://www.ncei.noaa.gov/access/services/data/v1")
WEATHER_STATIONS = {"USW00094728": "Central Park, NY", "USW00014734": "Newark, NJ"}

MONTHS_TO_KEEP = int(os.getenv("MONTHS_TO_KEEP", "12"))      # trip history window
SNAPSHOT_DAYS_TO_KEEP = int(os.getenv("SNAPSHOT_DAYS", "30"))  # live-status history window

HEADERS = {"User-Agent": "citibike-ops portfolio project (github.com/hellolifenice/citibike-ops)"}
