"""
Controlled unit tests for build_table.py geospatial pipeline (Phase 2).
Uses small synthetic GeoTIFF fixtures with known ground-truth values and mocks
to verify CRS transformations, raster sampling, LST/NDVI formulas, WorldCover
zonal fractions, WorldPop density->count conversion, and strict failure on missing data.
"""

from pathlib import Path
from unittest.mock import MagicMock
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling

import config
import build_table


def _write_test_geotiff(
    path: Path,
    array: np.ndarray,
    transform: rasterio.Affine,
    crs: str,
    nodata: float | int | None = None,
) -> Path:
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=array.shape[0],
        width=array.shape[1],
        count=1,
        dtype=array.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
    ) as dst:
        dst.write(array, 1)
    return path


def test_point_sampling_transforms_crs_and_checks_bounds(tmp_path: Path):
    """WGS84 points sampled against a UTM EPSG:32643 raster transform properly and reject OOB."""
    utm_crs = "EPSG:32643"
    # 4x4 grid at 30m starting at (580000, 2978000)
    data = np.arange(1, 17, dtype=np.float32).reshape(4, 4)
    data[0, 0] = -9999.0  # nodata
    tif = _write_test_geotiff(
        tmp_path / "utm_raster.tif",
        data,
        from_origin(580000.0, 2978000.0, 30.0, 30.0),
        utm_crs,
        nodata=-9999.0,
    )

    # Convert known UTM pixel centers to WGS84:
    # row=0, col=0 -> (580015, 2977985) [nodata -> NaN]
    # row=1, col=2 -> (580075, 2977955) [value = 7]
    # far outside -> (500000, 2500000) [OOB -> NaN]
    xs_utm = np.array([580015.0, 580075.0, 500000.0])
    ys_utm = np.array([2977985.0, 2977955.0, 2500000.0])
    lons, lats = build_table.transform_coords(xs_utm, ys_utm, utm_crs, "EPSG:4326")

    with rasterio.open(tif) as src:
        vals = build_table.sample_raster_points_with_crs(src, lons, lats, "EPSG:4326")

    assert np.isnan(vals[0]), "Nodata pixel must return NaN"
    assert np.isclose(vals[1], 7.0), f"Expected 7.0, got {vals[1]}"
    assert np.isnan(vals[2]), "Out-of-bounds point must return NaN"


def test_subgrid_aggregation_aligns_cell_ids_exact(tmp_path: Path):
    """Verify north-up raster subgrid aggregation aligns 1-to-1 with cell_id = ix * ny + iy."""
    gdf = build_table.generate_city_grid(
        bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
        cell_size=300,
        target_epsg=32643,
    )
    spec = gdf.attrs["grid_spec"]
    nx, ny, cell_size = spec["nx"], spec["ny"], spec["cell_size"]
    north = spec["ymin"] + ny * cell_size

    # Build a synthetic 30m raster where every pixel inside cell(ix, iy) has value = cell_id
    factor = 10
    sub_res = cell_size / factor
    arr = np.zeros((ny * factor, nx * factor), dtype=np.float32)
    for ix in range(nx):
        for iy in range(ny):
            cid = ix * ny + iy
            r_top = (ny - 1 - iy) * factor
            c_left = ix * factor
            arr[r_top : r_top + factor, c_left : c_left + factor] = float(cid)

    tif = _write_test_geotiff(
        tmp_path / "cell_align.tif",
        arr,
        from_origin(spec["xmin"], north, sub_res, sub_res),
        "EPSG:32643",
        nodata=-9999.0,
    )
    with rasterio.open(tif) as src:
        warped, ok = build_table.read_reprojected_window(
            src,
            "EPSG:32643",
            from_origin(spec["xmin"], north, sub_res, sub_res),
            nx * factor,
            ny * factor,
            Resampling.nearest,
            dst_dtype=np.float32,
            dst_nodata=np.nan,
        )
    assert ok
    agg = build_table.aggregate_subgrid_to_cells(warped, nx, ny, factor, reducer="mean")
    assert np.allclose(agg, gdf["cell_id"].to_numpy(dtype=float))


def test_landsat_lst_scaling_and_qa_masking():
    """Verify ST_B10 DN -> °C conversion and QA_PIXEL cloud/shadow/fill/water handling."""
    # Target temperature: 45.0°C -> Kelvin = 318.15 -> DN = (318.15 - 149.0) / 0.00341802 ≈ 49487.7
    dn_45c = round((45.0 - config.KELVIN_TO_CELSIUS - config.LST_OFFSET) / config.LST_SCALE)
    lwir = np.array([[dn_45c, dn_45c, dn_45c, 0]], dtype=np.uint16)
    # QA bits:
    # [0,0] clear (0) -> valid
    # [0,1] cloud bit 3 (8) -> masked
    # [0,2] water bit 7 (128) -> kept (clear water)
    # [0,3] nodata DN=0 -> masked
    qa = np.array([[0, 1 << 3, 1 << 7, 0]], dtype=np.uint16)

    lst = build_table.compute_landsat_lst_celsius(lwir, qa, nodata=0)
    assert np.isclose(lst[0, 0], 45.0, atol=0.01)
    assert np.isnan(lst[0, 1]), "Cloud pixel must be masked"
    assert np.isclose(lst[0, 2], 45.0, atol=0.01), "Clear water pixel should not be masked"
    assert np.isnan(lst[0, 3]), "Zero nodata pixel must be masked"


def test_landsat_ndvi_applies_surface_reflectance_scaling():
    """Verify SR_SCALE and SR_OFFSET are applied before computing NDVI=(NIR-Red)/(NIR+Red)."""
    # Desired SR: Red = 0.10, NIR = 0.40 -> NDVI = (0.40 - 0.10) / (0.40 + 0.10) = 0.60
    # Note: raw DN ratio without scaling would be (21818 - 10909)/(21818 + 10909) = 0.3333 (WRONG!)
    red_dn_val = round((0.10 - config.SR_OFFSET) / config.SR_SCALE)   # 10909
    nir_dn_val = round((0.40 - config.SR_OFFSET) / config.SR_SCALE)   # 21818

    red = np.array([[red_dn_val, red_dn_val]], dtype=np.uint16)
    nir = np.array([[nir_dn_val, nir_dn_val]], dtype=np.uint16)
    qa = np.array([[0, 1 << 4]], dtype=np.uint16)  # second pixel is cloud shadow

    ndvi = build_table.compute_landsat_ndvi(red, nir, qa, red_nodata=0, nir_nodata=0)
    assert np.isclose(ndvi[0, 0], 0.60, atol=0.002), f"Expected scaled NDVI 0.60, got {ndvi[0, 0]}"
    assert np.isnan(ndvi[0, 1]), "Cloud shadow pixel must be masked"


def test_worldcover_fractions_exact_areal_proportions():
    """Verify 30x30 (900-pixel) WorldCover sub-grid produces exact class fractions excluding nodata."""
    nx, ny, factor = 1, 1, 30
    wc = np.zeros((30, 30), dtype=np.uint8)
    # 10 rows (300 px) built=50, 5 rows (150 px) tree=10, 5 rows (150 px) bare=60, 10 rows nodata=0
    # Valid count = 600 -> built=0.50, tree=0.25, bare=0.25, grass=0.0, water=0.0
    wc[0:10, :] = 50
    wc[10:15, :] = 10
    wc[15:20, :] = 60

    fracs = build_table.compute_worldcover_fractions(wc, nx, ny, factor)
    assert np.isclose(fracs["built_frac"][0], 0.50)
    assert np.isclose(fracs["tree_frac"][0], 0.25)
    assert np.isclose(fracs["bare_frac"][0], 0.25)
    assert np.isclose(fracs["grass_frac"][0], 0.0)
    assert np.isclose(fracs["water_frac"][0], 0.0)


def test_worldpop_density_to_cell_count_with_crs_transform(tmp_path: Path):
    """Verify WorldPop persons/km^2 in EPSG:4326 converts cleanly to 300m cell population (0.09 km^2)."""
    gdf = build_table.generate_city_grid(
        bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
        cell_size=300,
        target_epsg=32643,
    )
    # Uniform density of 10,000 persons/km^2 over the bbox in EPSG:4326
    # Expected 300m cell population = 10,000 * 0.09 = 900.0
    pop_arr = np.full((20, 20), 10000.0, dtype=np.float32)
    tif = _write_test_geotiff(
        tmp_path / "worldpop_wgs84.tif",
        pop_arr,
        from_origin(75.75, 26.95, 0.0083333, 0.0083333),
        "EPSG:4326",
        nodata=-99999.0,
    )

    out_gdf, prov = build_table.attach_population(gdf, tif, allow_synthetic_fallback=False)
    assert prov["data_mode"] == "observed"
    assert np.allclose(out_gdf["pop"].to_numpy(), 900.0, atol=1.0)


def test_production_mode_fails_explicitly_without_synthetic_fallback(tmp_path: Path, monkeypatch):
    """Production mode must raise PipelineDataError rather than synthesizing missing sources."""
    gdf = build_table.generate_city_grid(
        bbox_wgs84=[75.80, 26.90, 75.805, 26.905],
        cell_size=300,
        target_epsg=32643,
    )

    # 1. Missing WorldPop raster must raise PipelineDataError
    with pytest.raises(build_table.PipelineDataError) as exc_info:
        build_table.attach_population(gdf, tmp_path / "missing_worldpop.tif", allow_synthetic_fallback=False)
    assert exc_info.value.source == "worldpop"

    # 2. Empty Landsat search result must raise PipelineDataError (and NOT silently fall back to 2023)
    empty_search = MagicMock()
    empty_search.items.return_value = []
    mock_catalog = MagicMock()
    mock_catalog.search.return_value = empty_search
    monkeypatch.setattr(build_table.pystac_client.Client, "open", lambda *a, **kw: mock_catalog)

    with pytest.raises(build_table.PipelineDataError) as ls_exc:
        build_table.build_satellite_features(gdf, allow_date_fallback=False, allow_synthetic_fallback=False)
    assert ls_exc.value.source == "landsat-c2-l2"
    # Ensure only 1 STAC search call happened (no silent fallback date search)
    assert mock_catalog.search.call_count == 1


def test_demo_and_production_path_isolation():
    """Demo mode must write only to demo paths and refuse overwriting production or archive files."""
    with pytest.raises(ValueError):
        build_table.run_pipeline(
            bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
            output_path=config.CELLS_PARQUET_PATH,
            mode="demo",
            skip_plot=True,
        )

    with pytest.raises(ValueError):
        build_table.run_pipeline(
            bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
            provenance_path=config.PROVENANCE_REPORT_PATH,
            mode="demo",
            skip_plot=True,
        )

    with pytest.raises(ValueError):
        build_table.run_pipeline(
            bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
            output_path=config.DEMO_CELLS_PARQUET_PATH,
            mode="production",
            skip_plot=True,
        )


def test_demo_mode_writes_isolated_demo_outputs(tmp_path: Path, monkeypatch):
    """Demo mode writes simulated outputs strictly to data/demo_* without touching production."""
    demo_parquet = tmp_path / "demo_cells.parquet"
    demo_prov = tmp_path / "demo_provenance_report.json"
    monkeypatch.setattr(config, "DEMO_CELLS_PARQUET_PATH", demo_parquet)
    monkeypatch.setattr(config, "DEMO_PROVENANCE_REPORT_PATH", demo_prov)

    df = build_table.run_pipeline(
        bbox_wgs84=[75.80, 26.90, 75.81, 26.91],
        mode="demo",
        skip_plot=True,
    )
    assert demo_parquet.exists()
    assert demo_prov.exists()
    assert set(df["data_mode"].unique()) == {"simulated"}

    import json
    import pyarrow.parquet as pq
    prov = json.loads(demo_prov.read_text(encoding="utf-8"))
    assert prov["data_mode"] == "simulated"
    assert prov["pipeline_mode"] == "demo"
    meta = pq.read_metadata(demo_parquet).metadata
    assert meta[b"data_mode"] == b"simulated"


def test_validate_production_dataset_rejects_bad_data():
    """Quality validation must fail loudly on invalid values, duplicates, sum>1, or simulated rows."""
    import pandas as pd
    base_df = pd.DataFrame({
        "cell_id": [0, 1],
        "centroid_lon": [75.81, 75.82],
        "centroid_lat": [26.91, 26.92],
        "pop": [500.0, 600.0],
        "lst_c": [42.0, 44.0],
        "ndvi": [0.25, 0.20],
        "tree_frac": [0.20, 0.10],
        "grass_frac": [0.10, 0.05],
        "built_frac": [0.50, 0.70],
        "bare_frac": [0.10, 0.10],
        "water_frac": [0.00, 0.00],
        "elev_m": [420.0, 430.0],
        "dist_water_m": [1200.0, 1500.0],
        "geometry_wkt": [
            "POLYGON ((580000 2977000, 580300 2977000, 580300 2977300, 580000 2977300, 580000 2977000))",
            "POLYGON ((580300 2977000, 580600 2977000, 580600 2977300, 580300 2977300, 580300 2977000))",
        ],
        "data_mode": ["observed", "observed"],
    })
    obs_sources = {"landsat_c2_l2": {"data_mode": "observed"}}
    bbox = [75.80, 26.90, 75.85, 26.95]

    # Clean case passes
    report = build_table.validate_production_dataset(base_df, bbox, 2, obs_sources)
    assert report["status"] == "passed"

    # Simulated contamination rejected
    bad_sim = base_df.copy()
    bad_sim.loc[0, "data_mode"] = "simulated"
    with pytest.raises(build_table.PipelineDataError, match="data_mode"):
        build_table.validate_production_dataset(bad_sim, bbox, 2, obs_sources)

    # Duplicate cell_id rejected
    bad_dup = base_df.copy()
    bad_dup.loc[1, "cell_id"] = 0
    with pytest.raises(build_table.PipelineDataError, match="duplicate"):
        build_table.validate_production_dataset(bad_dup, bbox, 2, obs_sources)

    # Land-cover sum > 1 rejected
    bad_lc = base_df.copy()
    bad_lc.loc[0, "built_frac"] = 0.90
    with pytest.raises(build_table.PipelineDataError, match="sum inconsistent"):
        build_table.validate_production_dataset(bad_lc, bbox, 2, obs_sources)

    # Negative population rejected
    bad_pop = base_df.copy()
    bad_pop.loc[0, "pop"] = -5.0
    with pytest.raises(build_table.PipelineDataError, match="negative"):
        build_table.validate_production_dataset(bad_pop, bbox, 2, obs_sources)

    # Out-of-range NDVI rejected
    bad_ndvi = base_df.copy()
    bad_ndvi.loc[0, "ndvi"] = 1.5
    with pytest.raises(build_table.PipelineDataError, match="ndvi out of bounds"):
        build_table.validate_production_dataset(bad_ndvi, bbox, 2, obs_sources)


def test_controlled_stac_pipeline_provenance_honesty(tmp_path: Path, monkeypatch):
    """End-to-end controlled raster fixture test verifying honest STAC provenance metadata."""
    bbox = [75.80, 26.90, 75.806, 26.906]
    gdf = build_table.generate_city_grid(bbox_wgs84=bbox, cell_size=300, target_epsg=32643)
    spec = gdf.attrs["grid_spec"]
    nx, ny, cs = spec["nx"], spec["ny"], spec["cell_size"]
    north = spec["ymin"] + ny * cs

    # Create local GeoTIFF fixtures for all 4 sources
    pop_tif = _write_test_geotiff(
        tmp_path / "pop.tif",
        np.full((20, 20), 5000.0, dtype=np.float32),
        from_origin(75.78, 26.93, 0.0083333, 0.0083333),
        "EPSG:4326",
        nodata=-99999.0,
    )
    dn_44c = round((44.0 - config.KELVIN_TO_CELSIUS - config.LST_OFFSET) / config.LST_SCALE)
    red_dn = round((0.12 - config.SR_OFFSET) / config.SR_SCALE)
    nir_dn = round((0.36 - config.SR_OFFSET) / config.SR_SCALE)
    ls_tf = from_origin(spec["xmin"] - 300, north + 300, 30.0, 30.0)
    ls_shape = (ny * 10 + 20, nx * 10 + 20)
    lwir_tif = _write_test_geotiff(tmp_path / "lwir.tif", np.full(ls_shape, dn_44c, dtype=np.uint16), ls_tf, "EPSG:32643", nodata=0)
    red_tif = _write_test_geotiff(tmp_path / "red.tif", np.full(ls_shape, red_dn, dtype=np.uint16), ls_tf, "EPSG:32643", nodata=0)
    nir_tif = _write_test_geotiff(tmp_path / "nir.tif", np.full(ls_shape, nir_dn, dtype=np.uint16), ls_tf, "EPSG:32643", nodata=0)
    qa_tif = _write_test_geotiff(tmp_path / "qa.tif", np.zeros(ls_shape, dtype=np.uint16), ls_tf, "EPSG:32643", nodata=None)

    wc_arr = np.full((200, 200), 50, dtype=np.uint8)
    wc_arr[80:90, 60:70] = 80  # water patch inside bbox [75.80..75.806, 26.90..26.906]
    wc_tf = from_origin(75.79, 26.92, 0.0002, 0.0002)
    wc_tif = _write_test_geotiff(tmp_path / "wc.tif", wc_arr, wc_tf, "EPSG:4326", nodata=0)
    dem_tif = _write_test_geotiff(
        tmp_path / "dem.tif",
        np.full((200, 200), 430.0, dtype=np.float32),
        from_origin(75.79, 26.92, 0.00027778, 0.00027778),
        "EPSG:4326",
        nodata=-9999.0,
    )

    def _asset(path: Path):
        a = MagicMock()
        a.href = str(path)
        return a

    ls_item = MagicMock()
    ls_item.id = "LC09_L2SP_147041_20260516_02_T1"
    ls_item.collection_id = "landsat-c2-l2"
    ls_item.properties = {
        "datetime": "2026-05-16T05:24:51.432330Z",
        "platform": "landsat-9",
        "eo:cloud_cover": 0.0,
        "landsat:wrs_path": "147",
        "landsat:wrs_row": "041",
    }
    ls_item.assets = {
        config.THERMAL_BAND: _asset(lwir_tif),
        config.RED_BAND: _asset(red_tif),
        config.NIR_BAND: _asset(nir_tif),
        config.QA_BAND: _asset(qa_tif),
    }

    wc_item = MagicMock()
    wc_item.id = "ESA_WorldCover_10m_2021_v200_N24E075"
    wc_item.collection_id = "esa-worldcover"
    wc_item.properties = {
        "datetime": None,
        "start_datetime": "2021-01-01T00:00:00.000000Z",
        "end_datetime": "2021-12-31T23:59:59.000000Z",
        "created": "2023-04-06T16:15:05.464128Z",
        "esa_worldcover:product_version": "2.0.0",
    }
    wc_item.assets = {config.WORLDCOVER_ASSET: _asset(wc_tif)}

    dem_item = MagicMock()
    dem_item.id = "Copernicus_DSM_COG_10_N26_00_E075_00_DEM"
    dem_item.collection_id = "cop-dem-glo-30"
    dem_item.properties = {"datetime": "2021-04-22T00:00:00Z"}
    dem_item.assets = {config.DEM_ASSET: _asset(dem_tif)}

    class _MockCatalog:
        def search(self, collections, **kwargs):
            s = MagicMock()
            col = collections[0]
            if col == config.LANDSAT_COLLECTION:
                s.items.return_value = [ls_item]
            elif col == config.WORLDCOVER_COLLECTION:
                s.items.return_value = [wc_item]
            elif col == config.DEM_COLLECTION:
                s.items.return_value = [dem_item]
            else:
                s.items.return_value = []
            return s

    monkeypatch.setattr(build_table.pystac_client.Client, "open", lambda *a, **kw: _MockCatalog())
    monkeypatch.setattr(build_table.pc, "sign_url", lambda href: href)
    monkeypatch.setattr(build_table, "ensure_population_raster", lambda **kw: pop_tif)

    out_pq = tmp_path / "sample.parquet"
    out_prov = tmp_path / "sample_prov.json"
    df = build_table.run_pipeline(
        bbox_wgs84=bbox,
        output_path=out_pq,
        provenance_path=out_prov,
        mode="production",
        allow_sample_output=True,
        skip_plot=True,
    )

    assert np.allclose(df["lst_c"].to_numpy(), 44.0, atol=0.05)
    expected_ndvi = (0.36 - 0.12) / (0.36 + 0.12)  # 0.50
    assert np.allclose(df["ndvi"].to_numpy(), expected_ndvi, atol=0.01)
    assert np.allclose(df["elev_m"].to_numpy(), 430.0, atol=0.1)
    assert np.allclose(df["pop"].to_numpy(), 450.0, atol=1.0)

    import json
    prov = json.loads(out_prov.read_text(encoding="utf-8"))
    assert prov["sources"]["esa_worldcover"]["acquisition_dates"] == [None]
    assert prov["sources"]["esa_worldcover"]["product_release_dates"] == ["2023-04-06T16:15:05.464128Z"]
    assert prov["sources"]["cop_dem_glo_30"]["acquisition_dates"] is None
    assert prov["sources"]["worldpop"]["acquisition_dates"] is None
    assert prov["sources"]["worldpop"]["reference_year"] == 2020
    assert "UNadj" not in prov["sources"]["worldpop"]["collection_or_product"]
    assert prov["dataset_version"] == build_table.compute_dataset_version(df, "observed")
    assert build_table.read_dataset_version(out_pq) == prov["dataset_version"]


def test_deterministic_content_based_dataset_version():
    """Dataset version depends strictly on DataFrame content & data_mode, never wall-clock time."""
    import pandas as pd
    df1 = pd.DataFrame({"cell_id": [1, 2], "lst_c": [42.5, 45.1], "data_mode": ["observed", "observed"]})
    df2 = df1.copy()
    df3 = df1.copy()
    df3.loc[0, "lst_c"] = 42.6

    v1 = build_table.compute_dataset_version(df1, "observed")
    v2 = build_table.compute_dataset_version(df2, "observed")
    v3 = build_table.compute_dataset_version(df3, "observed")
    v_sim = build_table.compute_dataset_version(df1, "simulated")

    assert v1 == v2
    assert v1 != v3
    assert v1 != v_sim
    assert v1.startswith("observed-")


