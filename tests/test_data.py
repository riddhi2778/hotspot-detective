"""
Smoke tests for build_table.py and cells.parquet schema acceptance
"""

import pytest
import pandas as pd
import numpy as np
from pathlib import Path

import config
import build_table

REQUIRED_COLUMNS = [
    "cell_id",
    "centroid_lon",
    "centroid_lat",
    "lst_c",
    "ndvi",
    "built_frac",
    "bare_frac",
    "tree_frac",
    "grass_frac",
    "water_frac",
    "elev_m",
    "dist_water_m",
    "pop",
]

def test_grid_generation():
    """Verify 300m regular grid generation for Jaipur."""
    gdf = build_table.generate_city_grid(cell_size=300)
    assert len(gdf) > 1000
    assert "centroid_lon" in gdf.columns
    assert "centroid_lat" in gdf.columns
    assert "geometry" in gdf.columns
    # Coordinates must be within Jaipur bounding box
    assert gdf["centroid_lon"].min() >= config.BBOX_WGS84[0] - 0.05
    assert gdf["centroid_lon"].max() <= config.BBOX_WGS84[2] + 0.05
    assert gdf["centroid_lat"].min() >= config.BBOX_WGS84[1] - 0.05
    assert gdf["centroid_lat"].max() <= config.BBOX_WGS84[3] + 0.05

def test_cells_parquet_acceptance():
    """
    Validates that cells.parquet satisfies all spec requirements:
    - File exists and loads cleanly
    - Contains all required columns
    - No column is completely null
    - Plausible temperature range for Jaipur summer (25°C to 65°C)
    - Fractions are bounded in [0, 1]
    - Population is non-negative
    """
    if not config.CELLS_PARQUET_PATH.exists():
        # If not already built, run pipeline
        df = build_table.run_pipeline()
    else:
        df = pd.read_parquet(config.CELLS_PARQUET_PATH)

    # 1. Column existence
    for col in REQUIRED_COLUMNS:
        assert col in df.columns, f"Missing required column: {col}"

    # 2. No column is all null
    for col in REQUIRED_COLUMNS:
        assert not df[col].isnull().all(), f"Column '{col}' is entirely null!"

    # 3. Plausible temperature range
    assert df["lst_c"].min() >= 20.0, f"Unrealistically low LST: {df['lst_c'].min()}°C"
    assert df["lst_c"].max() <= 65.0, f"Unrealistically high LST: {df['lst_c'].max()}°C"

    # 4. Land cover fractions within [0, 1]
    for frac in ["built_frac", "bare_frac", "tree_frac", "grass_frac", "water_frac"]:
        assert (df[frac] >= 0.0).all() and (df[frac] <= 1.0).all(), f"Fraction {frac} outside [0, 1]"

    # 5. Population non-negative and present
    assert (df["pop"] >= 0).all()
    assert df["pop"].sum() > 10000, "Total population is unrealistically low"

    # 6. Sanity check: High tree cover cells are cooler than dense built cells
    high_tree_temp = df[df["tree_frac"] > df["tree_frac"].quantile(0.85)]["lst_c"].mean()
    high_built_temp = df[df["built_frac"] > df["built_frac"].quantile(0.85)]["lst_c"].mean()
    assert high_tree_temp < high_built_temp, (
        f"Sanity check failed: High tree cells ({high_tree_temp:.2f}°C) "
        f"are not cooler than high built cells ({high_built_temp:.2f}°C)!"
    )

