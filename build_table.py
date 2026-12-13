"""
Hotspot Detective: Data Table Builder (build_table.py)
Constructs the 300m regular grid for Jaipur in UTM Zone 43N (EPSG:32643),
ingests real Earth Observation datasets (Landsat 8/9 C2 L2, ESA WorldCover 10m,
Copernicus GLO-30 DEM, and WorldPop 1km population density), computes zonal
aggregations with strict CRS transforms and QA/nodata masking, and exports
the dataset alongside a machine-readable provenance report.
"""

import os
import sys
import math
import json
import hashlib
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

# Isolate environment from system PROJ collisions (e.g. PostgreSQL/PostGIS)
os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import geopandas as gpd
from shapely.geometry import box
from shapely import wkt as shapely_wkt
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree
import rasterio
from rasterio.transform import from_origin, array_bounds
from rasterio.windows import from_bounds, Window
from rasterio.warp import transform_bounds, reproject, Resampling
import pystac_client
import planetary_computer as pc
import matplotlib.pyplot as plt

import config


class PipelineDataError(RuntimeError):
    """Raised when required real-world observational data cannot be retrieved or validated."""

    def __init__(self, source: str, reason: str):
        self.source = source
        self.reason = reason
        super().__init__(f"[{source}] {reason}")


def log(msg: str):
    print(f"[{pd.Timestamp.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# -----------------------------------------------------------------------------
# 1. CRS & Geospatial Sampling Helpers
# -----------------------------------------------------------------------------
def transform_coords(
    xs: np.ndarray,
    ys: np.ndarray,
    src_crs: Any,
    dst_crs: Any,
) -> Tuple[np.ndarray, np.ndarray]:
    """Transform 1D coordinate arrays from src_crs to dst_crs using (x, y) order."""
    xs_arr = np.asarray(xs, dtype=float)
    ys_arr = np.asarray(ys, dtype=float)
    c_src = CRS.from_user_input(src_crs)
    c_dst = CRS.from_user_input(dst_crs)
    if c_src == c_dst:
        return xs_arr.copy(), ys_arr.copy()
    transformer = Transformer.from_crs(c_src, c_dst, always_xy=True)
    tx, ty = transformer.transform(xs_arr, ys_arr)
    return np.asarray(tx, dtype=float), np.asarray(ty, dtype=float)


def bounds_overlap(
    b1: Tuple[float, float, float, float],
    b2: Tuple[float, float, float, float],
) -> bool:
    """Return True if two (left, bottom, right, top) bounding boxes intersect with positive area."""
    return (b1[0] < b2[2]) and (b1[2] > b2[0]) and (b1[1] < b2[3]) and (b1[3] > b2[1])


def sample_raster_points_with_crs(
    src: rasterio.DatasetReader,
    xs: np.ndarray,
    ys: np.ndarray,
    coords_crs: Any,
    band: int = 1,
) -> np.ndarray:
    """
    Sample raster values at points (xs, ys) given in coords_crs.
    Transforms coordinates into src.crs, verifies raster bounds, masks nodata to NaN.
    """
    tx, ty = transform_coords(xs, ys, coords_crs, src.crs)
    left, bottom, right, top = src.bounds
    in_bounds = (
        np.isfinite(tx)
        & np.isfinite(ty)
        & (tx >= left)
        & (tx <= right)
        & (ty >= bottom)
        & (ty <= top)
    )

    out = np.full(len(tx), np.nan, dtype=float)
    if not np.any(in_bounds):
        return out

    valid_idx = np.where(in_bounds)[0]
    coords_in = list(zip(tx[valid_idx].tolist(), ty[valid_idx].tolist()))
    sampled = np.array([v[0] for v in src.sample(coords_in, indexes=band)], dtype=float)

    nodata = src.nodata
    if nodata is not None:
        if np.isnan(nodata):
            sampled[np.isnan(sampled)] = np.nan
        else:
            sampled[np.isclose(sampled, float(nodata))] = np.nan
    sampled[~np.isfinite(sampled)] = np.nan
    out[valid_idx] = sampled
    return out


def sample_raster_windowed(
    raster_url: str,
    target_bounds_wgs84: List[float],
    sign: bool = True,
) -> Tuple[np.ndarray, rasterio.Affine, Any]:
    """
    Read only the bounding box window overlapping target_bounds_wgs84 from a GeoTIFF.
    Raises PipelineDataError if the target bounds do not overlap the raster.
    """
    signed_url = pc.sign_url(raster_url) if sign else raster_url
    with rasterio.open(signed_url) as src:
        r_bounds = transform_bounds("EPSG:4326", src.crs, *target_bounds_wgs84, densify_pts=21)
        if not bounds_overlap(r_bounds, tuple(src.bounds)):
            raise PipelineDataError("raster_window", "Target bounds do not overlap raster bounds.")
        window = from_bounds(*r_bounds, transform=src.transform)
        window = window.intersection(Window(0, 0, src.width, src.height))
        if window.width <= 0 or window.height <= 0:
            raise PipelineDataError("raster_window", "Clipped raster window has zero size.")
        data = src.read(1, window=window)
        win_transform = src.window_transform(window)
        return data, win_transform, src.crs


def read_reprojected_window(
    src: rasterio.DatasetReader,
    dst_crs: Any,
    dst_transform: rasterio.Affine,
    dst_width: int,
    dst_height: int,
    resampling: Resampling,
    dst_dtype: Any = np.float32,
    dst_nodata: Any = np.nan,
    band: int = 1,
    explicit_src_nodata: Optional[float] = None,
) -> Tuple[np.ndarray, bool]:
    """
    Read only the overlapping window from src (reprojected from dst bounds into src.crs)
    and warp it onto the destination sub-grid. Returns (array, has_overlap).
    """
    dst_bounds = array_bounds(dst_height, dst_width, dst_transform)
    src_req_bounds = transform_bounds(dst_crs, src.crs, *dst_bounds, densify_pts=21)
    if not bounds_overlap(src_req_bounds, tuple(src.bounds)):
        return np.full((dst_height, dst_width), dst_nodata, dtype=dst_dtype), False

    raw_win = from_bounds(*src_req_bounds, transform=src.transform)
    # Pad window by 2 pixels inside image boundaries for resampling kernel support
    padded_win = Window(
        col_off=math.floor(raw_win.col_off) - 2,
        row_off=math.floor(raw_win.row_off) - 2,
        width=math.ceil(raw_win.width) + 4,
        height=math.ceil(raw_win.height) + 4,
    ).intersection(Window(0, 0, src.width, src.height))

    if padded_win.width <= 0 or padded_win.height <= 0:
        return np.full((dst_height, dst_width), dst_nodata, dtype=dst_dtype), False

    src_arr = src.read(band, window=padded_win)
    src_win_transform = src.window_transform(padded_win)
    src_nd = explicit_src_nodata if explicit_src_nodata is not None else src.nodata

    if np.issubdtype(np.dtype(dst_dtype), np.floating):
        src_work = src_arr.astype(np.float32, copy=True)
        if src_nd is not None and not np.isnan(src_nd):
            src_work[src_work == float(src_nd)] = np.nan
        src_work[~np.isfinite(src_work)] = np.nan
        effective_src_nd = np.nan
    else:
        src_work = src_arr
        effective_src_nd = src_nd if src_nd is not None else 0

    dst_arr = np.full((dst_height, dst_width), dst_nodata, dtype=dst_dtype)
    reproject(
        source=src_work,
        destination=dst_arr,
        src_transform=src_win_transform,
        src_crs=src.crs,
        src_nodata=effective_src_nd,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=dst_nodata,
        resampling=resampling,
    )
    return dst_arr, True


def aggregate_subgrid_to_cells(
    sub_arr: np.ndarray,
    nx: int,
    ny: int,
    factor: int,
    reducer: str = "mean",
    min_valid_fraction: float = 0.2,
) -> np.ndarray:
    """
    Aggregate a (ny*factor, nx*factor) sub-grid ordered top-to-bottom (north-up)
    into a 1D array of length (nx * ny) matching cell_id = ix * ny + iy order.
    """
    expected_shape = (ny * factor, nx * factor)
    if sub_arr.shape != expected_shape:
        raise ValueError(f"Expected subgrid shape {expected_shape}, got {sub_arr.shape}")

    # Reshape to (ny_top_to_bottom, factor, nx, factor), flip y to bottom-to-top
    blocks = sub_arr.reshape(ny, factor, nx, factor)[::-1, :, :, :]
    # Reorder axes to (nx, ny, factor, factor) -> cell_id = ix * ny + iy
    cells_flat = blocks.transpose(2, 0, 1, 3).reshape(nx * ny, factor * factor)

    valid_mask = np.isfinite(cells_flat)
    valid_counts = np.sum(valid_mask, axis=1)
    min_count = max(1, int(np.ceil(factor * factor * min_valid_fraction)))

    out = np.full(nx * ny, np.nan, dtype=float)
    sufficient = valid_counts >= min_count
    if not np.any(sufficient):
        return out

    sub_cells = cells_flat[sufficient]
    if reducer == "median":
        out[sufficient] = np.nanmedian(sub_cells, axis=1)
    elif reducer == "mean":
        out[sufficient] = np.nanmean(sub_cells, axis=1)
    else:
        raise ValueError(f"Unsupported reducer: {reducer}")
    return out


def compute_worldcover_fractions(
    wc_sub_arr: np.ndarray,
    nx: int,
    ny: int,
    factor: int,
    class_map: Dict[str, int] = config.LANDCOVER_CLASSES,
) -> Dict[str, np.ndarray]:
    """
    Compute per-300m-cell areal class proportions from a 10m ESA WorldCover sub-grid.
    Class 0 (nodata) is excluded from the denominator.
    """
    blocks = wc_sub_arr.reshape(ny, factor, nx, factor)[::-1, :, :, :]
    cells_flat = blocks.transpose(2, 0, 1, 3).reshape(nx * ny, factor * factor)

    valid_mask = cells_flat > 0
    valid_counts = np.sum(valid_mask, axis=1).astype(float)
    has_valid = valid_counts > 0

    fractions: Dict[str, np.ndarray] = {}
    for col_name, class_id in class_map.items():
        frac = np.full(nx * ny, np.nan, dtype=float)
        class_counts = np.sum(cells_flat == class_id, axis=1).astype(float)
        frac[has_valid] = np.round(class_counts[has_valid] / valid_counts[has_valid], 4)
        fractions[col_name] = frac
    return fractions


# -----------------------------------------------------------------------------
# 2. Grid Generation (300m in EPSG:32643)
# -----------------------------------------------------------------------------
def _compute_grid_spec(
    bbox_wgs84: List[float],
    cell_size: int,
    target_epsg: int,
) -> Tuple[float, float, int, int]:
    """Compute UTM grid origin and cell counts covering bbox_wgs84."""
    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    xmin, ymin, xmax, ymax = transform_bounds(
        "EPSG:4326", f"EPSG:{target_epsg}", min_lon, min_lat, max_lon, max_lat, densify_pts=21
    )
    x_coords = np.arange(xmin, xmax, cell_size)
    y_coords = np.arange(ymin, ymax, cell_size)
    return float(xmin), float(ymin), len(x_coords), len(y_coords)


def generate_city_grid(
    bbox_wgs84: List[float] = config.BBOX_WGS84,
    cell_size: int = config.CELL_SIZE_METERS,
    target_epsg: int = config.TARGET_EPSG,
) -> gpd.GeoDataFrame:
    """
    Create a regular square grid of cell_size (300m) in local UTM projection.
    Computes centroids in projected UTM CRS before converting to WGS84.
    """
    log(f"Generating {cell_size}m grid for {config.CITY_NAME} in EPSG:{target_epsg}...")
    xmin, ymin, nx, ny = _compute_grid_spec(bbox_wgs84, cell_size, target_epsg)
    x_coords = xmin + np.arange(nx) * cell_size
    y_coords = ymin + np.arange(ny) * cell_size

    polygons = []
    cell_ids = []
    cid = 0
    for x in x_coords:
        for y in y_coords:
            polygons.append(box(float(x), float(y), float(x + cell_size), float(y + cell_size)))
            cell_ids.append(cid)
            cid += 1

    utm_crs = f"EPSG:{target_epsg}"
    gdf = gpd.GeoDataFrame({"cell_id": cell_ids, "geometry": polygons}, crs=utm_crs)

    # Compute centroids in projected UTM first, then transform to WGS84
    centroids_utm = gdf.geometry.centroid
    centroids_wgs84 = gpd.GeoSeries(centroids_utm, crs=utm_crs).to_crs("EPSG:4326")
    gdf["centroid_lon"] = centroids_wgs84.x.round(6)
    gdf["centroid_lat"] = centroids_wgs84.y.round(6)

    gdf.attrs["grid_spec"] = {
        "xmin": xmin,
        "ymin": ymin,
        "nx": nx,
        "ny": ny,
        "cell_size": cell_size,
        "target_epsg": target_epsg,
    }

    log(f"Created {len(gdf)} cells ({nx} x {ny}).")
    return gdf


def _get_or_infer_grid_spec(gdf: gpd.GeoDataFrame) -> Dict[str, Any]:
    if "grid_spec" in gdf.attrs:
        return gdf.attrs["grid_spec"]
    bounds = gdf.total_bounds  # minx, miny, maxx, maxy
    first_box = gdf.geometry.iloc[0].bounds
    cell_size = int(round(first_box[2] - first_box[0]))
    nx = int(round((bounds[2] - bounds[0]) / cell_size))
    ny = int(round((bounds[3] - bounds[1]) / cell_size))
    epsg = gdf.crs.to_epsg() or config.TARGET_EPSG
    return {
        "xmin": float(bounds[0]),
        "ymin": float(bounds[1]),
        "nx": nx,
        "ny": ny,
        "cell_size": cell_size,
        "target_epsg": epsg,
    }


# -----------------------------------------------------------------------------
# 3. Landsat Pixel Scaling, QA Masking & NDVI Calculations
# -----------------------------------------------------------------------------
def compute_landsat_lst_celsius(
    lwir_dn: np.ndarray,
    qa_pixel: np.ndarray,
    nodata: Optional[float] = 0.0,
) -> np.ndarray:
    """
    Convert Landsat C2 L2 ST_B10 (lwir11) DN to Land Surface Temperature (°C),
    applying USGS scale/offset, QA_PIXEL bitmasking, and physical bounds checks.
    """
    dn = np.asarray(lwir_dn, dtype=float)
    qa = np.asarray(qa_pixel, dtype=np.uint16)

    qa_clear = (qa & config.LANDSAT_QA_MASK_BITS) == 0
    valid = qa_clear & np.isfinite(dn) & (dn >= config.LANDSAT_DN_MIN) & (dn <= config.LANDSAT_DN_MAX)
    if nodata is not None and not np.isnan(nodata):
        valid &= (dn != float(nodata))

    lst_c = np.full(dn.shape, np.nan, dtype=np.float32)
    kelvin = dn[valid] * config.LST_SCALE + config.LST_OFFSET
    celsius = kelvin + config.KELVIN_TO_CELSIUS
    min_c, max_c = config.LST_VALID_CELSIUS_RANGE
    in_phys = (celsius >= min_c) & (celsius <= max_c)

    valid_idx = np.where(valid)
    lst_c[valid_idx[0][in_phys], valid_idx[1][in_phys]] = celsius[in_phys].astype(np.float32)
    return lst_c


def compute_landsat_ndvi(
    red_dn: np.ndarray,
    nir_dn: np.ndarray,
    qa_pixel: np.ndarray,
    red_nodata: Optional[float] = 0.0,
    nir_nodata: Optional[float] = 0.0,
) -> np.ndarray:
    """
    Compute NDVI from Landsat C2 L2 Surface Reflectance bands (red, nir08)
    after scaling DNs via SR_SCALE / SR_OFFSET and masking QA_PIXEL & invalid pixels.
    """
    red = np.asarray(red_dn, dtype=float)
    nir = np.asarray(nir_dn, dtype=float)
    qa = np.asarray(qa_pixel, dtype=np.uint16)

    qa_clear = (qa & config.LANDSAT_QA_MASK_BITS) == 0
    valid = (
        qa_clear
        & np.isfinite(red)
        & np.isfinite(nir)
        & (red >= config.LANDSAT_DN_MIN)
        & (red <= config.LANDSAT_DN_MAX)
        & (nir >= config.LANDSAT_DN_MIN)
        & (nir <= config.LANDSAT_DN_MAX)
    )
    if red_nodata is not None and not np.isnan(red_nodata):
        valid &= (red != float(red_nodata))
    if nir_nodata is not None and not np.isnan(nir_nodata):
        valid &= (nir != float(nir_nodata))

    ndvi = np.full(red.shape, np.nan, dtype=np.float32)
    red_sr = red[valid] * config.SR_SCALE + config.SR_OFFSET
    nir_sr = nir[valid] * config.SR_SCALE + config.SR_OFFSET

    sr_min, sr_max = config.SR_VALID_RANGE
    denom = nir_sr + red_sr
    good_sr = (
        (red_sr >= sr_min)
        & (red_sr <= sr_max)
        & (nir_sr >= sr_min)
        & (nir_sr <= sr_max)
        & (denom > 1e-6)
    )

    ndvi_vals = np.clip((nir_sr[good_sr] - red_sr[good_sr]) / denom[good_sr], -1.0, 1.0)
    valid_idx = np.where(valid)
    ndvi[valid_idx[0][good_sr], valid_idx[1][good_sr]] = ndvi_vals.astype(np.float32)
    return ndvi


# -----------------------------------------------------------------------------
# 4. WorldPop Population Fetcher & Aggregator
# -----------------------------------------------------------------------------
def ensure_population_raster(
    dest: Path = config.WORLDPOP_LOCAL_FILE,
    allow_synthetic_fallback: bool = False,
) -> Path:
    """
    Ensure the 1 km WorldPop India raster (~18 MB) is available locally.
    Raises PipelineDataError on download failure unless allow_synthetic_fallback is True.
    """
    if dest.exists() and dest.stat().st_size > 10_000_000:
        log(f"Found existing WorldPop raster at {dest} ({dest.stat().st_size / 1e6:.1f} MB).")
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"Downloading WorldPop India 1km raster (~18 MB) from {config.WORLDPOP_1KM_URL}...")
    try:
        req = urllib.request.Request(
            config.WORLDPOP_1KM_URL,
            headers={"User-Agent": "HotspotDetective/1.0"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out_file:
            total_size = int(resp.headers.get("Content-Length", 18800000))
            downloaded = 0
            block_size = 1024 * 64
            while True:
                chunk = resp.read(block_size)
                if not chunk:
                    break
                out_file.write(chunk)
                downloaded += len(chunk)
                percent = int(downloaded * 100 / max(1, total_size))
                if downloaded % (block_size * 20) == 0:
                    sys.stdout.write(f"\rDownloading: {percent}% ({downloaded / 1e6:.1f} MB)")
                    sys.stdout.flush()
        print()
        if dest.stat().st_size < 10_000_000:
            raise PipelineDataError("worldpop", f"Downloaded file too small ({dest.stat().st_size} bytes).")
        log(f"WorldPop raster downloaded successfully: {dest.stat().st_size / 1e6:.1f} MB.")
        return dest
    except PipelineDataError:
        raise
    except Exception as e:
        if dest.exists():
            dest.unlink(missing_ok=True)
        if allow_synthetic_fallback:
            log(f"Demo mode fallback triggered for WorldPop: {e}")
            return dest
        raise PipelineDataError("worldpop", f"Failed to download WorldPop raster: {e}") from e


def attach_population(
    gdf: gpd.GeoDataFrame,
    pop_raster_path: Path,
    allow_synthetic_fallback: bool = False,
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """
    Sample WorldPop 1 km population density (persons/km²) with explicit CRS
    transformation and convert to per-cell population counts (density * cell_area_km²).
    Raises PipelineDataError in production if the raster is unavailable or invalid.
    """
    log("Attaching WorldPop population density per cell...")
    spec = _get_or_infer_grid_spec(gdf)
    cell_area_km2 = (spec["cell_size"] * spec["cell_size"]) / 1_000_000.0

    if not pop_raster_path.exists() or pop_raster_path.stat().st_size <= 1000:
        if allow_synthetic_fallback:
            return _attach_synthetic_demo_population(gdf), {
                "provider": "synthetic_demo",
                "product": "synthetic_population",
                "data_mode": "simulated",
            }
        raise PipelineDataError("worldpop", f"Population raster missing or empty: {pop_raster_path}")

    try:
        with rasterio.open(pop_raster_path) as src:
            north = spec["ymin"] + spec["ny"] * spec["cell_size"]
            dst_transform = from_origin(spec["xmin"], north, spec["cell_size"], spec["cell_size"])
            dst_crs = f"EPSG:{spec['target_epsg']}"

            pop_density, has_overlap = read_reprojected_window(
                src=src,
                dst_crs=dst_crs,
                dst_transform=dst_transform,
                dst_width=spec["nx"],
                dst_height=spec["ny"],
                resampling=Resampling.bilinear,
                dst_dtype=np.float32,
                dst_nodata=np.nan,
            )
            if not has_overlap:
                raise PipelineDataError("worldpop", "Grid bounds do not overlap WorldPop raster.")

            density_per_cell = aggregate_subgrid_to_cells(
                pop_density, spec["nx"], spec["ny"], factor=1, reducer="mean", min_valid_fraction=1.0
            )
            density_per_cell = np.where(np.isfinite(density_per_cell) & (density_per_cell >= 0), density_per_cell, np.nan)
            if np.all(np.isnan(density_per_cell)):
                raise PipelineDataError("worldpop", "All sampled WorldPop cells are nodata/NaN.")

            gdf = gdf.copy()
            gdf["pop"] = np.round(density_per_cell * cell_area_km2, 1)
            provenance = {
                "provider": "WorldPop",
                "collection_or_product": "Global_2000_2020_1km Population Density (2020 IND, ind_pd_2020_1km.tif)",
                "scene_or_asset_ids": [str(config.WORLDPOP_1KM_URL)],
                "acquisition_dates": None,
                "reference_year": 2020,
                "temporal_note": (
                    "Historical supporting dataset (WorldPop 2020 1 km population density, "
                    "Global_2000_2020_1km; not a contemporaneous 2026 measurement)."
                ),
                "native_crs": str(src.crs),
                "target_crs": dst_crs,
                "spatial_resolution": f"{src.res[0]:.6f} x {src.res[1]:.6f} (native units)",
                "processing_and_aggregation_method": (
                    f"Windowed bilinear reprojection to {spec['cell_size']}m {dst_crs} grid; "
                    f"multiplied persons/km^2 density by cell area ({cell_area_km2:.4f} km^2)"
                ),
                "qa_and_nodata_handling": f"Masked src.nodata ({src.nodata}) and negative values to NaN",
                "data_mode": "observed",
                "coverage_stats": {
                    "total_cells": int(len(gdf)),
                    "valid_cells": int(gdf["pop"].notna().sum()),
                    "null_cells": int(gdf["pop"].isna().sum()),
                },
            }
            log(f"Population attached ({provenance['coverage_stats']['valid_cells']}/{len(gdf)} valid cells).")
            return gdf, provenance
    except PipelineDataError:
        raise
    except Exception as e:
        raise PipelineDataError("worldpop", f"Error reading WorldPop raster: {e}") from e


# -----------------------------------------------------------------------------
# 5. Planetary Computer Pipeline (Landsat 8/9, ESA WorldCover, Copernicus DEM)
# -----------------------------------------------------------------------------
def _read_landsat_scene_to_subgrid(
    item: Any,
    dst_crs: str,
    dst_transform: rasterio.Affine,
    nx: int,
    ny: int,
    factor: int,
) -> Optional[Dict[str, Any]]:
    """
    Read qa_pixel, lwir11, red, and nir08 for a single Landsat 8/9 scene,
    apply native-CRS QA bitmasking & physical scaling, and warp onto the 30m UTM sub-grid.
    Returns None only if the scene has zero spatial overlap with the target grid.
    """
    required_assets = [config.THERMAL_BAND, config.RED_BAND, config.NIR_BAND, config.QA_BAND]
    for asset_key in required_assets:
        if asset_key not in item.assets:
            raise PipelineDataError(
                "landsat-c2-l2",
                f"Scene {item.id} is missing required asset '{asset_key}'.",
            )

    dst_w = nx * factor
    dst_h = ny * factor
    dst_bounds = array_bounds(dst_h, dst_w, dst_transform)

    with (
        rasterio.open(pc.sign_url(item.assets[config.QA_BAND].href)) as src_qa,
        rasterio.open(pc.sign_url(item.assets[config.THERMAL_BAND].href)) as src_lwir,
        rasterio.open(pc.sign_url(item.assets[config.RED_BAND].href)) as src_red,
        rasterio.open(pc.sign_url(item.assets[config.NIR_BAND].href)) as src_nir,
    ):
        src_req_bounds = transform_bounds(dst_crs, src_lwir.crs, *dst_bounds, densify_pts=21)
        if not bounds_overlap(src_req_bounds, tuple(src_lwir.bounds)):
            return None

        raw_win = from_bounds(*src_req_bounds, transform=src_lwir.transform)
        padded_win = Window(
            col_off=math.floor(raw_win.col_off) - 2,
            row_off=math.floor(raw_win.row_off) - 2,
            width=math.ceil(raw_win.width) + 4,
            height=math.ceil(raw_win.height) + 4,
        ).intersection(Window(0, 0, src_lwir.width, src_lwir.height))

        if padded_win.width <= 0 or padded_win.height <= 0:
            return None

        # Verify aligned scene geometry across bands; read same window
        if (
            src_qa.transform != src_lwir.transform
            or src_red.transform != src_lwir.transform
            or src_nir.transform != src_lwir.transform
        ):
            raise PipelineDataError(
                "landsat-c2-l2",
                f"Scene {item.id} bands do not share identical transform/grid.",
            )

        qa_arr = src_qa.read(1, window=padded_win)
        lwir_arr = src_lwir.read(1, window=padded_win)
        red_arr = src_red.read(1, window=padded_win)
        nir_arr = src_nir.read(1, window=padded_win)
        win_transform = src_lwir.window_transform(padded_win)

        lst_native = compute_landsat_lst_celsius(lwir_arr, qa_arr, nodata=src_lwir.nodata)
        ndvi_native = compute_landsat_ndvi(
            red_arr, nir_arr, qa_arr, red_nodata=src_red.nodata, nir_nodata=src_nir.nodata
        )

        # Warp masked continuous grids to target UTM sub-grid
        lst_sub = np.full((dst_h, dst_w), np.nan, dtype=np.float32)
        ndvi_sub = np.full((dst_h, dst_w), np.nan, dtype=np.float32)

        reproject(
            source=lst_native,
            destination=lst_sub,
            src_transform=win_transform,
            src_crs=src_lwir.crs,
            src_nodata=np.nan,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        reproject(
            source=ndvi_native,
            destination=ndvi_sub,
            src_transform=win_transform,
            src_crs=src_red.crs,
            src_nodata=np.nan,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )

        return {
            "scene_id": item.id,
            "collection_id": item.collection_id,
            "datetime": item.properties.get("datetime"),
            "platform": item.properties.get("platform"),
            "cloud_cover": item.properties.get("eo:cloud_cover"),
            "native_crs": str(src_lwir.crs),
            "asset_refs": {
                k: item.assets[k].href.split("?")[0]
                for k in (config.THERMAL_BAND, config.RED_BAND, config.NIR_BAND, config.QA_BAND)
            },
            "lst_sub": lst_sub,
            "ndvi_sub": ndvi_sub,
        }


def build_satellite_features(
    gdf: gpd.GeoDataFrame,
    date_range: str = config.DATE_RANGE,
    allow_date_fallback: bool = config.ALLOW_DATE_FALLBACK,
    max_landsat_scenes: int = config.LANDSAT_MAX_SCENES,
    allow_synthetic_fallback: bool = config.ALLOW_SYNTHETIC_FALLBACK,
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """
    Fetch real satellite observations via Microsoft Planetary Computer STAC and aggregate
    LST, NDVI, ESA WorldCover fractions, Copernicus DEM elevation, and distance to water
    onto each 300m grid cell. Never silently falls back to synthetic data in production.
    """
    if allow_synthetic_fallback:
        return _build_synthetic_demo_features(gdf)

    spec = _get_or_infer_grid_spec(gdf)
    nx, ny, cell_size, epsg = spec["nx"], spec["ny"], spec["cell_size"], spec["target_epsg"]
    dst_crs = f"EPSG:{epsg}"
    north = spec["ymin"] + ny * cell_size

    # Grid bounding box in WGS84 for STAC search
    search_bbox = list(transform_bounds(dst_crs, "EPSG:4326", spec["xmin"], spec["ymin"], spec["xmin"] + nx * cell_size, north, densify_pts=21))

    log("Connecting to Microsoft Planetary Computer STAC API...")
    try:
        catalog = pystac_client.Client.open(
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            modifier=pc.sign_inplace,
        )
    except Exception as e:
        raise PipelineDataError("planetary_computer", f"Failed to open STAC catalog: {e}") from e

    provenance: Dict[str, Any] = {}
    gdf = gdf.copy()

    # -------------------------------------------------------------------------
    # 1. Landsat 8/9 Collection 2 Level-2 (LST & NDVI)
    # -------------------------------------------------------------------------
    log(f"Searching Landsat 8/9 C2 L2 ({date_range}, cloud < {config.MAX_CLOUD_COVER}%)...")
    try:
        search = catalog.search(
            collections=[config.LANDSAT_COLLECTION],
            bbox=search_bbox,
            datetime=date_range,
            query={
                "eo:cloud_cover": {"lt": config.MAX_CLOUD_COVER},
                "platform": {"in": config.LANDSAT_PLATFORMS},
            },
        )
        items = list(search.items())
    except Exception as e:
        raise PipelineDataError("landsat-c2-l2", f"STAC search failed: {e}") from e

    used_date_range = date_range
    if len(items) == 0:
        if allow_date_fallback:
            used_date_range = config.ARCHIVE_DATE_RANGE
            log(f"Explicit fallback enabled: searching {used_date_range}...")
            search = catalog.search(
                collections=[config.LANDSAT_COLLECTION],
                bbox=search_bbox,
                datetime=used_date_range,
                query={
                    "eo:cloud_cover": {"lt": config.MAX_CLOUD_COVER},
                    "platform": {"in": config.LANDSAT_PLATFORMS},
                },
            )
            items = list(search.items())

        if len(items) == 0:
            raise PipelineDataError(
                "landsat-c2-l2",
                f"No Landsat 8/9 scenes found for bbox={search_bbox} in {used_date_range} "
                f"(cloud < {config.MAX_CLOUD_COVER}%).",
            )

    # Sort scenes by cloud cover ascending and balance selection across WRS path/row tiles
    items.sort(key=lambda it: (float(it.properties.get("eo:cloud_cover", 100.0)), it.id))
    by_tile: Dict[str, List[Any]] = {}
    for it in items:
        wrs_key = f"{it.properties.get('landsat:wrs_path', '')}_{it.properties.get('landsat:wrs_row', '')}"
        by_tile.setdefault(wrs_key, []).append(it)
    selected_items: List[Any] = []
    tile_queues = list(by_tile.values())
    while tile_queues and len(selected_items) < max_landsat_scenes:
        next_queues = []
        for q in tile_queues:
            if q and len(selected_items) < max_landsat_scenes:
                selected_items.append(q.pop(0))
            if q:
                next_queues.append(q)
        tile_queues = next_queues

    ls_factor = 10  # 30m sub-pixels per 300m cell
    ls_transform = from_origin(spec["xmin"], north, cell_size / ls_factor, cell_size / ls_factor)

    lst_cell_stack: List[np.ndarray] = []
    ndvi_cell_stack: List[np.ndarray] = []
    ls_scene_records: List[Dict[str, Any]] = []

    for item in selected_items:
        log(f"Processing Landsat scene {item.id} ({item.properties.get('datetime')})...")
        scene_out = _read_landsat_scene_to_subgrid(item, dst_crs, ls_transform, nx, ny, ls_factor)
        if scene_out is None:
            continue
        lst_cells = aggregate_subgrid_to_cells(
            scene_out["lst_sub"], nx, ny, ls_factor, reducer="median", min_valid_fraction=0.2
        )
        ndvi_cells = aggregate_subgrid_to_cells(
            scene_out["ndvi_sub"], nx, ny, ls_factor, reducer="mean", min_valid_fraction=0.2
        )
        if np.all(np.isnan(lst_cells)) and np.all(np.isnan(ndvi_cells)):
            continue
        lst_cell_stack.append(lst_cells)
        ndvi_cell_stack.append(ndvi_cells)
        ls_scene_records.append({
            "scene_id": scene_out["scene_id"],
            "collection_id": scene_out["collection_id"],
            "acquisition_datetime": scene_out["datetime"] or "unknown",
            "platform": scene_out["platform"] or "unknown",
            "cloud_cover_pct": scene_out["cloud_cover"],
            "native_crs": scene_out["native_crs"],
            "asset_refs": scene_out["asset_refs"],
            "valid_lst_cells": int(np.sum(np.isfinite(lst_cells))),
            "valid_ndvi_cells": int(np.sum(np.isfinite(ndvi_cells))),
        })

    if not lst_cell_stack:
        raise PipelineDataError(
            "landsat-c2-l2",
            "Landsat scenes were returned by STAC, but none produced valid unmasked pixels overlapping the grid.",
        )

    lst_matrix = np.vstack(lst_cell_stack)
    ndvi_matrix = np.vstack(ndvi_cell_stack)

    lst_final = np.full(len(gdf), np.nan, dtype=float)
    valid_lst_cols = np.any(np.isfinite(lst_matrix), axis=0)
    lst_final[valid_lst_cols] = np.round(np.nanmedian(lst_matrix[:, valid_lst_cols], axis=0), 3)

    ndvi_final = np.full(len(gdf), np.nan, dtype=float)
    valid_ndvi_cols = np.any(np.isfinite(ndvi_matrix), axis=0)
    ndvi_final[valid_ndvi_cols] = np.round(np.nanmean(ndvi_matrix[:, valid_ndvi_cols], axis=0), 4)

    gdf["lst_c"] = lst_final
    gdf["ndvi"] = ndvi_final

    provenance["landsat_c2_l2"] = {
        "provider": "USGS / Microsoft Planetary Computer",
        "collection_or_product": config.LANDSAT_COLLECTION,
        "date_range_queried": used_date_range,
        "scene_or_asset_ids": [r["scene_id"] for r in ls_scene_records],
        "acquisition_dates": [r["acquisition_datetime"] for r in ls_scene_records],
        "scenes_detail": ls_scene_records,
        "native_crs": sorted({r["native_crs"] for r in ls_scene_records}),
        "target_crs": dst_crs,
        "spatial_resolution": "30m native -> 300m grid cell zonal aggregation",
        "processing_and_aggregation_method": (
            "ST_B10 (lwir11) converted via DN*0.00341802+149.0-273.15, cell median across pixels & scenes; "
            "SR_B4/SR_B5 scaled via DN*0.0000275-0.2 prior to NDVI=(NIR-Red)/(NIR+Red), cell mean across pixels & scenes"
        ),
        "qa_and_nodata_handling": (
            "Masked QA_PIXEL bits 0-5 (fill, dilated cloud, cirrus, cloud, cloud shadow, snow), "
            "DN<=0/nodata, LST outside [-50, 85]°C, and SR outside [0, 1]; min 20% valid pixels per cell"
        ),
        "data_mode": "observed",
        "coverage_stats": {
            "total_cells": int(len(gdf)),
            "valid_lst_cells": int(gdf["lst_c"].notna().sum()),
            "valid_ndvi_cells": int(gdf["ndvi"].notna().sum()),
        },
    }

    # -------------------------------------------------------------------------
    # 2. ESA WorldCover 10m (True cell proportions + observed water mask)
    # -------------------------------------------------------------------------
    log("Fetching ESA WorldCover 10m tiles...")
    try:
        wc_search = catalog.search(
            collections=[config.WORLDCOVER_COLLECTION],
            bbox=search_bbox,
            datetime="2020-01-01/2021-12-31",
        )
        wc_all_items = list(wc_search.items())
    except Exception as e:
        raise PipelineDataError("esa-worldcover", f"STAC search failed: {e}") from e

    # Prefer consistent latest version (2021 v200 via explicit product_version/start_datetime metadata)
    wc_items = [
        it
        for it in wc_all_items
        if it.properties.get("esa_worldcover:product_version") == "2.0.0"
        or str(it.properties.get("start_datetime", "")).startswith(config.WORLDCOVER_PREFERRED_YEAR)
    ]
    if not wc_items:
        wc_items = wc_all_items
    if not wc_items:
        raise PipelineDataError("esa-worldcover", f"No ESA WorldCover tiles found for bbox={search_bbox}.")

    wc_factor = 30  # 10m sub-pixels per 300m cell
    wc_transform = from_origin(spec["xmin"], north, cell_size / wc_factor, cell_size / wc_factor)
    wc_merged = np.zeros((ny * wc_factor, nx * wc_factor), dtype=np.uint8)
    wc_tiles_used: List[Dict[str, Any]] = []

    for it in wc_items:
        if config.WORLDCOVER_ASSET not in it.assets:
            raise PipelineDataError("esa-worldcover", f"Tile {it.id} missing asset '{config.WORLDCOVER_ASSET}'.")
        href = it.assets[config.WORLDCOVER_ASSET].href
        with rasterio.open(pc.sign_url(href)) as src_wc:
            tile_arr, has_overlap = read_reprojected_window(
                src=src_wc,
                dst_crs=dst_crs,
                dst_transform=wc_transform,
                dst_width=nx * wc_factor,
                dst_height=ny * wc_factor,
                resampling=Resampling.nearest,
                dst_dtype=np.uint8,
                dst_nodata=0,
            )
            if has_overlap and np.any(tile_arr > 0):
                fill_mask = (wc_merged == 0) & (tile_arr > 0)
                wc_merged[fill_mask] = tile_arr[fill_mask]
                wc_tiles_used.append({
                    "scene_id": it.id,
                    "collection_id": it.collection_id,
                    "acquisition_datetime": it.properties.get("datetime"),
                    "start_datetime": it.properties.get("start_datetime"),
                    "end_datetime": it.properties.get("end_datetime"),
                    "product_release_date": it.properties.get("created"),
                    "product_version": it.properties.get("esa_worldcover:product_version"),
                    "asset_ref": href.split("?")[0],
                    "native_crs": str(src_wc.crs),
                })

    if not wc_tiles_used or not np.any(wc_merged > 0):
        raise PipelineDataError("esa-worldcover", "WorldCover tiles had zero valid pixels overlapping grid.")

    wc_fractions = compute_worldcover_fractions(wc_merged, nx, ny, wc_factor, config.LANDCOVER_CLASSES)
    for col_name, frac_arr in wc_fractions.items():
        gdf[col_name] = frac_arr

    provenance["esa_worldcover"] = {
        "provider": "ESA / Microsoft Planetary Computer",
        "collection_or_product": config.WORLDCOVER_COLLECTION,
        "scene_or_asset_ids": [t["scene_id"] for t in wc_tiles_used],
        "acquisition_dates": [t["acquisition_datetime"] for t in wc_tiles_used],
        "temporal_coverage_periods": [
            {"start_datetime": t["start_datetime"], "end_datetime": t["end_datetime"]}
            for t in wc_tiles_used
        ],
        "product_release_dates": [t["product_release_date"] for t in wc_tiles_used],
        "product_versions": [t["product_version"] for t in wc_tiles_used],
        "asset_refs": [t["asset_ref"] for t in wc_tiles_used],
        "temporal_note": (
            "Historical supporting dataset (ESA WorldCover 10m annual composite from Sentinel-1/2; "
            "STAC item datetime is null). Not a contemporaneous 2026 observation."
        ),
        "native_crs": sorted({t["native_crs"] for t in wc_tiles_used}),
        "target_crs": dst_crs,
        "spatial_resolution": "10m native -> 300m grid cell areal proportions",
        "processing_and_aggregation_method": (
            "Nearest-neighbor warp onto 10m UTM sub-grid; exact per-cell class pixel fraction "
            "over all valid (non-zero) 10m pixels within each 300m cell"
        ),
        "qa_and_nodata_handling": "Class 0 (nodata) excluded from cell denominator",
        "data_mode": "observed",
        "coverage_stats": {
            "total_cells": int(len(gdf)),
            "valid_cells": int(gdf["built_frac"].notna().sum()),
        },
    }

    # -------------------------------------------------------------------------
    # 3. Copernicus DEM GLO-30 (Elevation in meters)
    # -------------------------------------------------------------------------
    log("Fetching Copernicus DEM GLO-30 tiles...")
    try:
        dem_search = catalog.search(
            collections=[config.DEM_COLLECTION],
            bbox=search_bbox,
        )
        dem_items = list(dem_search.items())
    except Exception as e:
        raise PipelineDataError("cop-dem-glo-30", f"STAC search failed: {e}") from e

    if not dem_items:
        raise PipelineDataError("cop-dem-glo-30", f"No Copernicus DEM tiles found for bbox={search_bbox}.")

    dem_factor = 10  # 30m sub-pixels per 300m cell
    dem_transform = from_origin(spec["xmin"], north, cell_size / dem_factor, cell_size / dem_factor)
    dem_merged = np.full((ny * dem_factor, nx * dem_factor), np.nan, dtype=np.float32)
    dem_tiles_used: List[Dict[str, Any]] = []

    for it in dem_items:
        if config.DEM_ASSET not in it.assets:
            raise PipelineDataError("cop-dem-glo-30", f"Tile {it.id} missing asset '{config.DEM_ASSET}'.")
        href = it.assets[config.DEM_ASSET].href
        with rasterio.open(pc.sign_url(href)) as src_dem:
            tile_arr, has_overlap = read_reprojected_window(
                src=src_dem,
                dst_crs=dst_crs,
                dst_transform=dem_transform,
                dst_width=nx * dem_factor,
                dst_height=ny * dem_factor,
                resampling=Resampling.bilinear,
                dst_dtype=np.float32,
                dst_nodata=np.nan,
            )
            if has_overlap and np.any(np.isfinite(tile_arr)):
                fill_mask = np.isnan(dem_merged) & np.isfinite(tile_arr)
                dem_merged[fill_mask] = tile_arr[fill_mask]
                dem_tiles_used.append({
                    "scene_id": it.id,
                    "collection_id": it.collection_id,
                    "stac_datetime": it.properties.get("datetime"),
                    "asset_ref": href.split("?")[0],
                    "native_crs": str(src_dem.crs),
                })

    if not dem_tiles_used or np.all(np.isnan(dem_merged)):
        raise PipelineDataError("cop-dem-glo-30", "DEM tiles had zero valid pixels overlapping grid.")

    elev_cells = aggregate_subgrid_to_cells(
        dem_merged, nx, ny, dem_factor, reducer="mean", min_valid_fraction=0.2
    )
    gdf["elev_m"] = np.round(elev_cells, 1)

    provenance["cop_dem_glo_30"] = {
        "provider": "ESA Copernicus / Microsoft Planetary Computer",
        "collection_or_product": config.DEM_COLLECTION,
        "scene_or_asset_ids": [t["scene_id"] for t in dem_tiles_used],
        "acquisition_dates": None,
        "product_release_dates": [t["stac_datetime"] for t in dem_tiles_used],
        "asset_refs": [t["asset_ref"] for t in dem_tiles_used],
        "temporal_note": (
            "Static historical digital surface model (Copernicus GLO-30 / TanDEM-X); "
            "STAC item datetime reflects catalog publication date, not a 2026 acquisition."
        ),
        "native_crs": sorted({t["native_crs"] for t in dem_tiles_used}),
        "target_crs": dst_crs,
        "spatial_resolution": "30m native -> 300m grid cell mean",
        "processing_and_aggregation_method": "Bilinear reprojection onto 30m UTM sub-grid; zonal cell mean",
        "qa_and_nodata_handling": "Nodata and non-finite pixels masked to NaN; min 20% valid pixels per cell",
        "data_mode": "observed",
        "coverage_stats": {
            "total_cells": int(len(gdf)),
            "valid_cells": int(gdf["elev_m"].notna().sum()),
        },
    }

    # -------------------------------------------------------------------------
    # 4. Euclidean Distance to Observed WorldCover Water Pixels (meters in UTM)
    # -------------------------------------------------------------------------
    log("Computing Euclidean distance to observed WorldCover water pixels in UTM meters...")
    water_rows, water_cols = np.where(wc_merged == config.LANDCOVER_CLASSES["water_frac"])
    centroids_utm = gdf.geometry.centroid
    cx = centroids_utm.x.to_numpy(dtype=float)
    cy = centroids_utm.y.to_numpy(dtype=float)

    if len(water_rows) > 0:
        sub_res = cell_size / wc_factor
        wx = spec["xmin"] + (water_cols + 0.5) * sub_res
        wy = north - (water_rows + 0.5) * sub_res
        tree = cKDTree(np.column_stack([wx, wy]))
        dists_m, _ = tree.query(np.column_stack([cx, cy]))
        gdf["dist_water_m"] = np.round(dists_m, 1)
        water_note = f"Exact UTM Euclidean distance from cell centroids to {len(water_rows):,} observed WorldCover class-80 pixels."
    else:
        gdf["dist_water_m"] = np.nan
        water_note = "No ESA WorldCover class-80 water pixels observed inside this grid extent; set to NaN."

    provenance["water_distance"] = {
        "provider": "Derived from ESA WorldCover 10m",
        "collection_or_product": "esa-worldcover class 80 (Permanent Water Bodies)",
        "scene_or_asset_ids": [t["scene_id"] for t in wc_tiles_used],
        "acquisition_dates": [t["acquisition_datetime"] for t in wc_tiles_used],
        "temporal_coverage_periods": [
            {"start_datetime": t["start_datetime"], "end_datetime": t["end_datetime"]}
            for t in wc_tiles_used
        ],
        "temporal_note": "Derived from historical ESA WorldCover water class (2021 composite).",
        "native_crs": dst_crs,
        "target_crs": dst_crs,
        "spatial_resolution": "10m water pixel centers -> exact Euclidean meters",
        "processing_and_aggregation_method": water_note,
        "qa_and_nodata_handling": "Derived strictly from observed class-80 pixels; NaN if none present",
        "data_mode": "observed",
        "coverage_stats": {
            "water_pixels_found": int(len(water_rows)),
            "valid_cells": int(gdf["dist_water_m"].notna().sum()),
        },
    }

    return gdf, provenance


# -----------------------------------------------------------------------------
# 6. Explicitly Separated Demo / Simulated Mode (Never Called in Production)
# -----------------------------------------------------------------------------
def _attach_synthetic_demo_population(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    rng = np.random.default_rng(42)
    gdf = gdf.copy()
    center_lon, center_lat = 75.82, 26.92
    dists = np.sqrt((gdf["centroid_lon"] - center_lon) ** 2 + (gdf["centroid_lat"] - center_lat) ** 2) * 111.0
    gdf["pop"] = np.maximum(20.0, np.round(10000.0 * np.exp(-dists / 6.0) + rng.uniform(10, 80, len(gdf)), 1))
    return gdf


def _build_synthetic_demo_features(gdf: gpd.GeoDataFrame) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    rng = np.random.default_rng(42)
    gdf = gdf.copy()
    dist_core = np.sqrt((gdf["centroid_lon"] - 75.82) ** 2 + (gdf["centroid_lat"] - 26.92) ** 2) * 111.0
    gdf["built_frac"] = np.clip(0.85 * np.exp(-dist_core / 8.0) + rng.uniform(0.05, 0.15, len(gdf)), 0.02, 0.95).round(3)
    gdf["bare_frac"] = np.clip(0.70 * (1.0 - np.exp(-dist_core / 10.0)) * rng.uniform(0.3, 0.8, len(gdf)), 0.02, 0.85).round(3)
    gdf["tree_frac"] = np.clip(rng.beta(1.5, 8.0, len(gdf)) * 0.35, 0.01, 0.40).round(3)
    gdf["grass_frac"] = np.clip(rng.beta(1.2, 10.0, len(gdf)) * 0.25, 0.01, 0.30).round(3)
    dist_jalmahal = np.sqrt((gdf["centroid_lon"] - 75.84) ** 2 + (gdf["centroid_lat"] - 26.95) ** 2) * 111.0
    gdf["water_frac"] = np.where(dist_jalmahal < 1.2, 0.85, 0.005).round(3)
    elev = 410.0 + (gdf["centroid_lat"] - 26.85) * 450.0 + rng.normal(0, 8.0, len(gdf))
    gdf["elev_m"] = np.clip(elev, 360.0, 610.0).round(1)
    gdf["dist_water_m"] = (dist_jalmahal * 1000.0).round(1)
    gdf["ndvi"] = np.clip(
        gdf["tree_frac"] * 0.7 + gdf["grass_frac"] * 0.4 - gdf["built_frac"] * 0.15 + rng.normal(0, 0.03, len(gdf)),
        -0.1,
        0.75,
    ).round(3)
    gdf["lst_c"] = (
        41.5
        + gdf["built_frac"] * 4.5
        + gdf["bare_frac"] * 5.0
        - gdf["tree_frac"] * 6.5
        - gdf["water_frac"] * 8.0
        - (gdf["elev_m"] - 410.0) * 0.015
        - gdf["ndvi"] * 3.5
        + rng.normal(0, 0.45, len(gdf))
    ).round(2)
    return gdf, {
        "demo_mode": {
            "provider": "synthetic_demo_generator",
            "data_mode": "simulated",
            "warning": "NOT REAL OBSERVATIONS. Generated strictly in explicit demo mode.",
        }
    }


# -----------------------------------------------------------------------------
# 7. Dataset Quality Validation, Atomic Export & Provenance Report
# -----------------------------------------------------------------------------
REQUIRED_EXPORT_COLUMNS = [
    "cell_id",
    "centroid_lon",
    "centroid_lat",
    "pop",
    "lst_c",
    "ndvi",
    "tree_frac",
    "grass_frac",
    "built_frac",
    "bare_frac",
    "water_frac",
    "elev_m",
    "dist_water_m",
    "geometry_wkt",
    "data_mode",
]


def validate_production_dataset(
    df: pd.DataFrame,
    bbox_wgs84: List[float],
    total_cells_generated: int,
    sources_provenance: Dict[str, Any],
    allow_missing_water_dist: bool = False,
) -> Dict[str, Any]:
    """
    Validate all required analytical features and provenance consistency before export.
    Raises PipelineDataError with a full diagnostic report if any quality check fails.
    """
    errors: List[str] = []

    missing_cols = [c for c in REQUIRED_EXPORT_COLUMNS if c not in df.columns]
    if missing_cols:
        raise PipelineDataError("validation", f"Missing required columns: {missing_cols}")

    if len(df) == 0:
        raise PipelineDataError("validation", "Dataset contains zero rows.")

    # Compute missing percentages for every column
    missing_pct_by_col = {
        col: round(float(df[col].isna().mean() * 100.0), 4) for col in df.columns
    }

    # Retention check
    retention_pct = (len(df) / max(1, total_cells_generated)) * 100.0
    if retention_pct < config.MIN_CELL_RETENTION_PCT:
        errors.append(
            f"Cell retention {retention_pct:.2f}% ({len(df)}/{total_cells_generated}) "
            f"is below minimum {config.MIN_CELL_RETENTION_PCT:.1f}%."
        )

    # 1. LST checks
    if missing_pct_by_col["lst_c"] > 0.0:
        errors.append(f"lst_c contains {missing_pct_by_col['lst_c']}% missing values.")
    lst_vals = df["lst_c"].dropna().to_numpy(dtype=float)
    if not np.all(np.isfinite(lst_vals)):
        errors.append("lst_c contains non-finite values.")
    min_lst, max_lst = config.LST_PLAUSIBLE_CELSIUS_RANGE
    if len(lst_vals) > 0 and (lst_vals.min() < min_lst or lst_vals.max() > max_lst):
        errors.append(
            f"lst_c out of plausible range [{min_lst}, {max_lst}]°C: "
            f"[{lst_vals.min():.2f}, {lst_vals.max():.2f}]°C."
        )

    # 2. NDVI checks
    if missing_pct_by_col["ndvi"] > config.MAX_FEATURE_MISSING_PCT:
        errors.append(
            f"ndvi missing {missing_pct_by_col['ndvi']}% exceeds threshold {config.MAX_FEATURE_MISSING_PCT}%."
        )
    ndvi_vals = df["ndvi"].dropna().to_numpy(dtype=float)
    if not np.all(np.isfinite(ndvi_vals)):
        errors.append("ndvi contains non-finite values.")
    if len(ndvi_vals) > 0 and (ndvi_vals.min() < -1.0 or ndvi_vals.max() > 1.0):
        errors.append(f"ndvi out of bounds [-1, 1]: [{ndvi_vals.min():.4f}, {ndvi_vals.max():.4f}].")

    # 3. Population checks
    if missing_pct_by_col["pop"] > config.MAX_FEATURE_MISSING_PCT:
        errors.append(
            f"pop missing {missing_pct_by_col['pop']}% exceeds threshold {config.MAX_FEATURE_MISSING_PCT}%."
        )
    pop_vals = df["pop"].dropna().to_numpy(dtype=float)
    if not np.all(np.isfinite(pop_vals)) or np.any(pop_vals < 0.0):
        errors.append("pop contains non-finite or negative values.")

    # 4. Elevation checks
    if missing_pct_by_col["elev_m"] > config.MAX_FEATURE_MISSING_PCT:
        errors.append(
            f"elev_m missing {missing_pct_by_col['elev_m']}% exceeds threshold {config.MAX_FEATURE_MISSING_PCT}%."
        )
    elev_vals = df["elev_m"].dropna().to_numpy(dtype=float)
    if not np.all(np.isfinite(elev_vals)):
        errors.append("elev_m contains non-finite values.")
    min_el, max_el = config.ELEV_PLAUSIBLE_METERS_RANGE
    if len(elev_vals) > 0 and (elev_vals.min() < min_el or elev_vals.max() > max_el):
        errors.append(
            f"elev_m out of plausible range [{min_el}, {max_el}]m: [{elev_vals.min():.1f}, {elev_vals.max():.1f}]m."
        )

    # 5 & 6. Land-cover fraction bounds [0, 1] and sum <= 1 consistency
    frac_cols = ["tree_frac", "grass_frac", "built_frac", "bare_frac", "water_frac"]
    for col in frac_cols:
        if missing_pct_by_col[col] > config.MAX_FEATURE_MISSING_PCT:
            errors.append(
                f"{col} missing {missing_pct_by_col[col]}% exceeds threshold {config.MAX_FEATURE_MISSING_PCT}%."
            )
        vals = df[col].dropna().to_numpy(dtype=float)
        if not np.all(np.isfinite(vals)) or np.any(vals < 0.0) or np.any(vals > 1.0):
            errors.append(f"{col} has non-finite values or values outside [0, 1].")

    frac_sums = df[frac_cols].sum(axis=1, skipna=False).dropna()
    if len(frac_sums) > 0 and (frac_sums.max() > 1.005 or frac_sums.min() < 0.0):
        errors.append(
            f"Land-cover 5-class sum inconsistent with WorldCover proportions: "
            f"range [{frac_sums.min():.4f}, {frac_sums.max():.4f}] (must be <= 1.0)."
        )

    # Distance to water check
    if not allow_missing_water_dist and missing_pct_by_col["dist_water_m"] > config.MAX_FEATURE_MISSING_PCT:
        errors.append(
            f"dist_water_m missing {missing_pct_by_col['dist_water_m']}% exceeds threshold {config.MAX_FEATURE_MISSING_PCT}%."
        )
    dw_vals = df["dist_water_m"].dropna().to_numpy(dtype=float)
    if not np.all(np.isfinite(dw_vals)) or np.any(dw_vals < 0.0):
        errors.append("dist_water_m contains non-finite or negative values.")

    # 7. Duplicate cell_id check
    dup_count = int(df["cell_id"].duplicated().sum())
    if dup_count > 0:
        errors.append(f"Found {dup_count} duplicate cell_id values.")

    # 8. Coordinate and geometry validity checks
    lons = df["centroid_lon"].to_numpy(dtype=float)
    lats = df["centroid_lat"].to_numpy(dtype=float)
    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    margin = 0.03
    if (
        not np.all(np.isfinite(lons))
        or not np.all(np.isfinite(lats))
        or np.any(lons < max(-180.0, min_lon - margin))
        or np.any(lons > min(180.0, max_lon + margin))
        or np.any(lats < max(-90.0, min_lat - margin))
        or np.any(lats > min(90.0, max_lat + margin))
    ):
        errors.append("centroid_lon/centroid_lat contain invalid or out-of-bbox coordinates.")

    if df["geometry_wkt"].isna().any():
        errors.append("geometry_wkt contains null geometries.")
    else:
        invalid_geom_count = 0
        for wkt_str in df["geometry_wkt"].iloc[:: max(1, len(df) // 200)]:
            geom = shapely_wkt.loads(wkt_str)
            if not geom.is_valid or geom.is_empty:
                invalid_geom_count += 1
        if invalid_geom_count > 0:
            errors.append(f"Sampled geometry_wkt check found {invalid_geom_count} invalid/empty geometries.")

    # 9. Zero synthetic contamination check
    modes = set(df["data_mode"].dropna().astype(str).unique())
    if modes != {"observed"}:
        errors.append(f"Production dataset must have data_mode={{'observed'}}, found {modes}.")
    for src_name, src_info in sources_provenance.items():
        if src_info.get("data_mode") != "observed":
            errors.append(f"Source '{src_name}' data_mode is '{src_info.get('data_mode')}', expected 'observed'.")

    if errors:
        report = "Production dataset failed quality validation:\n- " + "\n- ".join(errors)
        raise PipelineDataError("validation", report)

    return {
        "status": "passed",
        "thresholds": {
            "max_feature_missing_pct": config.MAX_FEATURE_MISSING_PCT,
            "min_cell_retention_pct": config.MIN_CELL_RETENTION_PCT,
            "lst_plausible_celsius_range": list(config.LST_PLAUSIBLE_CELSIUS_RANGE),
            "elev_plausible_meters_range": list(config.ELEV_PLAUSIBLE_METERS_RANGE),
        },
        "cell_retention_pct": round(retention_pct, 3),
        "duplicate_cell_ids": dup_count,
        "missing_pct_by_column": missing_pct_by_col,
    }


def compute_dataset_version(df: pd.DataFrame, data_mode: str) -> str:
    """Compute a deterministic, content-based dataset version from DataFrame values and data_mode."""
    h = hashlib.sha256()
    h.update(data_mode.encode("utf-8"))
    cols = sorted(df.columns)
    for col in cols:
        h.update(col.encode("utf-8"))
        h.update(str(df[col].dtype).encode("utf-8"))
    row_hashes = pd.util.hash_pandas_object(df[cols], index=False).to_numpy(dtype=np.uint64)
    h.update(row_hashes.tobytes())
    return f"{data_mode}-{h.hexdigest()[:12]}"


def read_dataset_version(parquet_path: Path = config.CELLS_PARQUET_PATH) -> Optional[str]:
    """Read dataset_version from Parquet metadata, falling back to content hash if absent."""
    if not parquet_path.exists():
        return None
    meta = pq.read_metadata(parquet_path).metadata or {}
    if b"dataset_version" in meta:
        return meta[b"dataset_version"].decode("utf-8")
    df = pd.read_parquet(parquet_path)
    mode = str(df["data_mode"].iloc[0]) if "data_mode" in df.columns and len(df) > 0 else "unknown"
    return compute_dataset_version(df, mode)


def _atomic_write_parquet(df: pd.DataFrame, path: Path, metadata: Dict[str, str]):
    """Write DataFrame with embedded Parquet metadata atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    table = pa.Table.from_pandas(df, preserve_index=False)
    existing_meta = table.schema.metadata or {}
    merged_meta = {
        **existing_meta,
        **{k.encode("utf-8"): str(v).encode("utf-8") for k, v in metadata.items()},
    }
    table = table.replace_schema_metadata(merged_meta)
    try:
        pq.write_table(table, tmp_path)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _atomic_write_json(payload: Dict[str, Any], path: Path):
    """Write JSON payload atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def plot_heat_map(df: pd.DataFrame, output_path: Path):
    """Save a diagnostic plot of the Jaipur heat map."""
    log(f"Generating heat map plot at {output_path}...")
    plt.figure(figsize=(9, 8))
    scatter = plt.scatter(
        df["centroid_lon"],
        df["centroid_lat"],
        c=df["lst_c"],
        cmap="inferno",
        s=14,
        alpha=0.9,
    )
    cbar = plt.colorbar(scatter)
    cbar.set_label("Land Surface Temperature (°C)", fontsize=11)
    plt.title(
        f"Jaipur Urban Heat Distribution (300m Grid)\n"
        f"Range: {df['lst_c'].min():.1f}°C to {df['lst_c'].max():.1f}°C",
        fontsize=12,
    )
    plt.xlabel("Longitude")
    plt.ylabel("Latitude")
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.tight_layout()
    plt.savefig(output_path, dpi=200)
    plt.close()
    log(f"Heat map plot saved: {output_path}")


def _resolve_and_guard_paths(
    mode: str,
    output_path: Optional[Path],
    provenance_path: Optional[Path],
    plot_path: Optional[Path],
    allow_sample_output: bool,
) -> Tuple[Path, Path, Optional[Path]]:
    """Enforce strict separation between production, demo, and archived hackathon paths."""
    prod_parquet = config.CELLS_PARQUET_PATH.resolve()
    prod_prov = config.PROVENANCE_REPORT_PATH.resolve()
    demo_parquet = config.DEMO_CELLS_PARQUET_PATH.resolve()
    demo_prov = config.DEMO_PROVENANCE_REPORT_PATH.resolve()
    archive_parquet = config.ARCHIVE_CELLS_PARQUET_PATH.resolve()

    if mode == "demo":
        resolved_out = (output_path or config.DEMO_CELLS_PARQUET_PATH).resolve()
        resolved_prov = (provenance_path or config.DEMO_PROVENANCE_REPORT_PATH).resolve()
        resolved_plot = (plot_path if plot_path is not None else config.DEMO_HEAT_MAP_IMAGE_PATH)
        if resolved_out != demo_parquet:
            raise ValueError(
                f"Demo mode must write only to '{config.DEMO_CELLS_PARQUET_PATH}', got '{output_path}'."
            )
        if resolved_prov != demo_prov:
            raise ValueError(
                f"Demo provenance must write only to '{config.DEMO_PROVENANCE_REPORT_PATH}', got '{provenance_path}'."
            )
        if resolved_plot is not None and Path(resolved_plot).resolve() == config.HEAT_MAP_IMAGE_PATH.resolve():
            raise ValueError("Demo mode cannot overwrite production heat_map.png.")
        return Path(resolved_out), Path(resolved_prov), (Path(resolved_plot) if resolved_plot is not None else None)

    # Production mode
    resolved_out = (output_path or config.CELLS_PARQUET_PATH).resolve()
    resolved_prov = (provenance_path or config.PROVENANCE_REPORT_PATH).resolve()
    resolved_plot = plot_path if plot_path is not None else config.HEAT_MAP_IMAGE_PATH

    if resolved_out in (demo_parquet, archive_parquet) or resolved_prov == demo_prov:
        raise ValueError("Production mode cannot write to demo or archived hackathon paths.")
    if not allow_sample_output and (resolved_out != prod_parquet or resolved_prov != prod_prov):
        raise ValueError(
            f"Production mode must write only to '{config.CELLS_PARQUET_PATH}' and '{config.PROVENANCE_REPORT_PATH}'."
        )
    return Path(resolved_out), Path(resolved_prov), (Path(resolved_plot) if resolved_plot is not None else None)


def run_pipeline(
    bbox_wgs84: List[float] = config.BBOX_WGS84,
    output_path: Optional[Path] = None,
    provenance_path: Optional[Path] = None,
    plot_path: Optional[Path] = None,
    mode: str = "production",
    date_range: str = config.DATE_RANGE,
    allow_date_fallback: bool = config.ALLOW_DATE_FALLBACK,
    max_landsat_scenes: int = config.LANDSAT_MAX_SCENES,
    allow_sample_output: bool = False,
    skip_plot: bool = False,
) -> pd.DataFrame:
    """
    Execute the full data pipeline from grid creation to parquet & provenance export.
    In 'production' mode (default), any missing real-data source or quality failure
    raises PipelineDataError, and writes strictly to cells.parquet (unless allow_sample_output=True).
    In 'demo' mode, writes strictly to data/demo_cells.parquet & data/demo_provenance_report.json.
    """
    if mode not in ("production", "demo"):
        raise ValueError(f"Unsupported mode '{mode}'. Must be 'production' or 'demo'.")

    is_demo = mode == "demo"
    out_path, prov_path, resolved_plot = _resolve_and_guard_paths(
        mode=mode,
        output_path=output_path,
        provenance_path=provenance_path,
        plot_path=None if skip_plot else plot_path,
        allow_sample_output=allow_sample_output,
    )
    if skip_plot:
        resolved_plot = None

    log(f"=== STARTING HOTSPOT DETECTIVE DATA PIPELINE (mode={mode}) ===")

    # 1. Grid
    gdf = generate_city_grid(bbox_wgs84=bbox_wgs84)

    # 2. Population (strictly for ranking, never a heat feature)
    pop_raster = ensure_population_raster(allow_synthetic_fallback=is_demo)
    gdf, pop_prov = attach_population(gdf, pop_raster, allow_synthetic_fallback=is_demo)

    # 3. Satellite features
    gdf, sat_prov = build_satellite_features(
        gdf,
        date_range=date_range,
        allow_date_fallback=allow_date_fallback,
        max_landsat_scenes=max_landsat_scenes,
        allow_synthetic_fallback=is_demo,
    )

    # 4. Drop rows missing essential heat observation
    initial_count = len(gdf)
    gdf = gdf.dropna(subset=["lst_c"])
    dropped = initial_count - len(gdf)
    if dropped > 0:
        log(f"Dropped {dropped} cells with missing LST observation.")
    if len(gdf) == 0:
        raise PipelineDataError("pipeline", "Zero valid cells remained after filtering missing LST.")

    data_mode = "simulated" if is_demo else "observed"
    export_df = pd.DataFrame(gdf.drop(columns=["geometry"]))
    export_df["geometry_wkt"] = gdf.geometry.to_wkt()
    export_df["data_mode"] = data_mode

    sources_prov = {"worldpop": pop_prov, **sat_prov}

    # 5. Strict validation for production datasets
    if not is_demo:
        quality_report = validate_production_dataset(
            export_df,
            bbox_wgs84=bbox_wgs84,
            total_cells_generated=initial_count,
            sources_provenance=sources_prov,
        )
    else:
        quality_report = {
            "status": "simulated_demo_not_validated_as_observations",
            "missing_pct_by_column": {
                col: round(float(export_df[col].isna().mean() * 100.0), 4) for col in export_df.columns
            },
        }

    # 6. Build provenance report & deterministic content-based dataset version
    dataset_version = compute_dataset_version(export_df, data_mode)
    provenance_report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipeline_mode": mode,
        "data_mode": data_mode,
        "dataset_version": dataset_version,
        "bbox_wgs84": bbox_wgs84,
        "cell_size_meters": config.CELL_SIZE_METERS,
        "target_crs": f"EPSG:{config.TARGET_EPSG}",
        "output_parquet": str(out_path),
        "total_cells_generated": int(initial_count),
        "total_cells_exported": int(len(export_df)),
        "dropped_missing_lst_cells": int(dropped),
        "quality_validation": quality_report,
        "sources": sources_prov,
    }

    # 7. Atomic Parquet & Provenance Export
    _atomic_write_parquet(
        export_df,
        out_path,
        metadata={
            "data_mode": data_mode,
            "pipeline_mode": mode,
            "dataset_version": dataset_version,
            "provenance_path": str(prov_path),
        },
    )
    log(f"Saved {len(export_df)} cells atomically to {out_path} (version={dataset_version})")

    _atomic_write_json(provenance_report, prov_path)
    log(f"Saved provenance report atomically to {prov_path}")

    # 8. Diagnostic heat map plot (optional)
    if resolved_plot is not None:
        plot_heat_map(export_df, resolved_plot)

    return export_df


if __name__ == "__main__":
    run_pipeline()
