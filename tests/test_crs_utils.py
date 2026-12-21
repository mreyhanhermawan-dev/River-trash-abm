"""Tes Fase 1: auto-CRS vektor & DEM."""

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from src.data_pipeline.crs_utils import get_local_utm, prepare_dem, to_local_utm


def _aoi():
    return gpd.GeoDataFrame(
        {"region_name": ["uji"], "zone_type": ["dense"]},
        geometry=[box(105.270, -5.425, 105.275, -5.420)],
        crs=4326,
    )


def test_bandar_lampung_utm_and_meters():
    aoi = _aoi()
    crs = get_local_utm(aoi)
    assert crs.to_epsg() == 32748

    projected = to_local_utm(aoi, crs)
    assert projected.crs.to_epsg() == 32748
    width_m = projected.total_bounds[2] - projected.total_bounds[0]
    assert 400 < width_m < 700


def test_to_local_utm_requires_crs():
    g = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)])
    with pytest.raises(ValueError, match="CRS"):
        to_local_utm(g)


def test_prepare_dem_fills_nodata(tmp_path):
    src_path = tmp_path / "dem_src.tif"
    arr = np.full((20, 20), 100.0, dtype="float32")
    arr[5:10, 5:10] = -9999.0
    transform = from_origin(105.27, -5.42, 0.0001, 0.0001)
    with rasterio.open(
        src_path, "w", driver="GTiff", height=20, width=20, count=1,
        dtype="float32", crs="EPSG:4326", transform=transform, nodata=-9999,
    ) as dst:
        dst.write(arr, 1)

    out = prepare_dem(src_path, "EPSG:32748", tmp_path / "dem_utm.tif")
    assert out is not None and out.exists()

    with rasterio.open(out) as ds:
        data = ds.read(1)
        assert ds.crs.to_epsg() == 32748
    assert np.isfinite(data).all()
