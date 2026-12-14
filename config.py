"""
Hotspot Detective Configuration
Central settings, thresholds, bounding boxes, model definitions, and guardrail limits.
"""

from pathlib import Path
import os
from dotenv import load_dotenv

# Load local environment if .env is present
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# 1. Geographic Grid Settings (Jaipur, Rajasthan, India)
CITY_NAME = "Jaipur"
# Bounding box in WGS84: [min_lon, min_lat, max_lon, max_lat]
BBOX_WGS84 = [75.65, 26.75, 75.95, 27.05]
# Local UTM Projection: UTM Zone 43N (covers Jaipur, Rajasthan)
TARGET_EPSG = 32643
CELL_SIZE_METERS = 300

# 2. Satellite Data Settings (Microsoft Planetary Computer)
DATE_RANGE = "2026-04-01/2026-06-15"
# Archive window is NOT used automatically in production; only when explicitly requested
ARCHIVE_DATE_RANGE = "2023-04-01/2023-06-15"
FALLBACK_DATE_RANGE = ARCHIVE_DATE_RANGE  # backwards-compatible alias
MAX_CLOUD_COVER = 10
LANDSAT_MAX_SCENES = 16
ALLOW_DATE_FALLBACK = False
ALLOW_SYNTHETIC_FALLBACK = False

# Quality Validation Thresholds (Production Dataset)
MAX_FEATURE_MISSING_PCT = 5.0
MIN_CELL_RETENTION_PCT = 90.0
LST_PLAUSIBLE_CELSIUS_RANGE = (10.0, 70.0)
ELEV_PLAUSIBLE_METERS_RANGE = (-100.0, 6000.0)

# Landsat Collection 2 Level-2
LANDSAT_COLLECTION = "landsat-c2-l2"
LANDSAT_PLATFORMS = ["landsat-8", "landsat-9"]
THERMAL_BAND = "lwir11"
RED_BAND = "red"
NIR_BAND = "nir08"
QA_BAND = "qa_pixel"

# USGS Landsat C2 L2 QA_PIXEL bits to mask:
# bit 0: Fill, bit 1: Dilated Cloud, bit 2: Cirrus, bit 3: Cloud, bit 4: Cloud Shadow, bit 5: Snow
LANDSAT_QA_MASK_BITS = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)
LANDSAT_DN_MIN = 1
LANDSAT_DN_MAX = 65535
LST_VALID_CELSIUS_RANGE = (-50.0, 85.0)
SR_VALID_RANGE = (0.0, 1.0)

# USGS Scale & Offset for Landsat C2 L2 Surface Temperature (ST_B10)
# (DN * 0.00341802 + 149.0) - 273.15 = Temperature in Celsius
LST_SCALE = 0.00341802
LST_OFFSET = 149.0
KELVIN_TO_CELSIUS = -273.15

# Surface Reflectance scale and offset for NDVI (SR_B4, SR_B5)
SR_SCALE = 0.0000275
SR_OFFSET = -0.2

# ESA WorldCover 10m
WORLDCOVER_COLLECTION = "esa-worldcover"
WORLDCOVER_ASSET = "map"
WORLDCOVER_PREFERRED_YEAR = "2021"
# Class IDs: Tree (10), Grass (30), Built-up (50), Bare/sparse (60), Water (80)
LANDCOVER_CLASSES = {
    "tree_frac": 10,
    "grass_frac": 30,
    "built_frac": 50,
    "bare_frac": 60,
    "water_frac": 80,
}

# Copernicus DEM GLO-30
DEM_COLLECTION = "cop-dem-glo-30"
DEM_ASSET = "data"

# Population Grid (WorldPop India 1km raster - ~18MB, safe for 4GB RAM)
WORLDPOP_1KM_URL = (
    "https://data.worldpop.org/GIS/Population_Density/Global_2000_2020_1km/2020/IND/ind_pd_2020_1km.tif"
)
WORLDPOP_LOCAL_FILE = BASE_DIR / "data" / "ind_pd_2020_1km.tif"

# 3. Model API Settings (Meta Model API)
META_API_BASE_URL = "https://api.meta.ai/v1"
MODEL_ENV_KEY_NAME = "MODEL_API_KEY"

# Allowed Meta models
MODEL_SPARK = "muse-spark-1.3"      # Primary agent loop model
MODEL_WONDER = "muse-wonder-1.0"    # Second-opinion critic model
ALLOWED_MODELS = [MODEL_SPARK, MODEL_WONDER]

# 4. Agent Guardrails & Limits
MAX_STEPS_PER_CELL = 8
MAX_TOKENS_PER_CELL = 15000
GLOBAL_COST_CAP_USD = 5.00
REQUEST_TIMEOUT_SECONDS = 45

# 5. Statistical Hypothesis Testing Thresholds
# Supported only if:
# 1) effect >= MIN_EFFECT_CELSIUS
# 2) p_value < MAX_P_VALUE (both cell-level and spatial-cluster sensitivity)
# 3) n_twins >= MIN_TWINS_COUNT and >= MIN_SPATIAL_CLUSTERS per group
# 4) post-match covariate balance eligibility: max |SMD| <= MAX_CONFOUNDER_SMD and mean |SMD| <= MEAN_CONFOUNDER_SMD
#    (Matches with 0.50 < max |SMD| <= 1.0 are explicitly flagged as 'marginal' in diagnostics & critic reviews;
#     tightening the hard rejection gate to 0.50/0.25 or 0.25/0.15 drops 25%-67% of cells due to 6-7D matching finite-sample spread.)
MIN_EFFECT_CELSIUS = 1.0
MAX_P_VALUE = 0.05
MIN_TWINS_COUNT = 8
MIN_SPATIAL_CLUSTERS = 3
MAX_CONFOUNDER_SMD = 1.0
MEAN_CONFOUNDER_SMD = 0.50
STRICT_CONFOUNDER_SMD = 0.50
STRICT_MEAN_CONFOUNDER_SMD = 0.25

# Priority Target Selection
TOP_HOTSPOTS_COUNT = 25
CRITIC_TOP_CELLS_COUNT = 10

# Paths
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
TRACES_DIR = BASE_DIR / "traces"
CELLS_PARQUET_PATH = BASE_DIR / "cells.parquet"
ARCHIVE_CELLS_PARQUET_PATH = DATA_DIR / "archive_hackathon_cells.parquet"
PROVENANCE_REPORT_PATH = DATA_DIR / "provenance_report.json"
LOCALITY_CACHE_PATH = DATA_DIR / "locality_cache.json"
LOCALITY_BOUNDARIES_CACHE_PATH = DATA_DIR / "jaipur_boundaries_cache.json"
DEMO_CELLS_PARQUET_PATH = DATA_DIR / "demo_cells.parquet"
DEMO_PROVENANCE_REPORT_PATH = DATA_DIR / "demo_provenance_report.json"
DEMO_HEAT_MAP_IMAGE_PATH = DATA_DIR / "demo_heat_map.png"
SAMPLE_CELLS_PARQUET_PATH = DATA_DIR / "sample_cells.parquet"
SAMPLE_PROVENANCE_REPORT_PATH = DATA_DIR / "sample_provenance_report.json"
CALLS_LOG_PATH = LOGS_DIR / "calls.jsonl"
HEAT_MAP_IMAGE_PATH = BASE_DIR / "heat_map.png"

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
TRACES_DIR.mkdir(parents=True, exist_ok=True)

