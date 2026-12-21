"""Tes persiapan data Ina-Geoportal: gabung tile DEMNAS tanpa CRS + isi gap."""
import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from scripts.siapkan_data_tanahair import build_dem


def _write_tif(path, arr, west, north, res=0.001, crs=None):
    transform = from_origin(west, north, res, res)
    with rasterio.open(
        path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1],
        count=1, dtype="float32", crs=crs, transform=transform, nodata=np.nan,
    ) as dst:
        dst.write(arr.astype("float32"), 1)


def test_build_dem_merges_tiles_without_crs_and_fills_gap(tmp_path):
    base = tmp_path / "download"
    base.mkdir()
    # dua tile berdampingan, tanpa CRS (seperti unduhan DEMNAS asli)
    _write_tif(base / "DEMNAS_A.tif", np.full((20, 20), 10.0), 105.00, -5.00)
    _write_tif(base / "DEMNAS_B.tif", np.full((20, 20), 20.0), 105.02, -5.00)
    # DEM cadangan menutupi area termasuk selatan tile (baris di luar tile)
    fallback = tmp_path / "fallback.tif"
    _write_tif(fallback, np.full((50, 50), 5.0), 105.00, -5.00, res=0.001, crs="EPSG:4326")

    aoi = gpd.GeoDataFrame(
        {"region_name": ["uji"], "zone_type": ["dense"]},
        geometry=[box(105.005, -5.025, 105.035, -5.005)],
        crs=4326,
    )
    out = tmp_path / "dem_out.tif"
    stats = build_dem(base, aoi, out, fallback, buffer_deg=0.001)

    assert stats["tiles"] == ["DEMNAS_A.tif", "DEMNAS_B.tif"]
    assert stats["gap_pixels_filled"] > 0
    with rasterio.open(out) as ds:
        data = ds.read(1)
        assert ds.crs.to_epsg() == 4326
        assert np.isfinite(data).all()
        assert ds.bounds.left <= 105.005 and ds.bounds.right >= 105.035
        assert ds.bounds.bottom <= -5.025 and ds.bounds.top >= -5.005
        # bagian utara berasal dari tile DEMNAS (10/20 m), selatan dari fallback (5 m)
        r_north, c = ds.index(105.01, -5.008)
        assert data[r_north, c] in (10.0, 20.0)
        r_south, c2 = ds.index(105.02, -5.024)
        assert data[r_south, c2] == 5.0
