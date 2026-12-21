"""Auto-deteksi & konversi vektor/raster ke UTM lokal."""
from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from pyproj import CRS
from rasterio.warp import Resampling, calculate_default_transform, reproject
from scipy import ndimage

logger = logging.getLogger(__name__)


def get_local_utm(aoi_gdf: gpd.GeoDataFrame) -> CRS:
    """Tentukan CRS UTM lokal dari centroid AOI (input EPSG:4326)."""
    if aoi_gdf.crs is None:
        raise ValueError("AOI tidak punya CRS")
    return aoi_gdf.to_crs(4326).estimate_utm_crs()


def to_local_utm(gdf: gpd.GeoDataFrame, crs: CRS | str | None = None) -> gpd.GeoDataFrame:
    if gdf.crs is None:
        raise ValueError("GeoDataFrame tidak punya CRS; set dulu (mis. EPSG:4326)")
    target = CRS.from_user_input(crs) if crs is not None else gdf.estimate_utm_crs()
    return gdf.to_crs(target)


def _fill_nearest(arr: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Isi piksel tidak valid dengan nilai piksel valid terdekat."""
    if valid_mask.all():
        return arr
    _, idx = ndimage.distance_transform_edt(~valid_mask, return_indices=True)
    return arr[tuple(idx)]


def prepare_dem(dem_path, dst_crs, out_path, fill_nodata: bool = True) -> Path | None:
    """Bersihkan NoData + reproyeksi DEM ke UTM. Return None jika DEM tak valid."""
    dem_path, out_path = Path(dem_path), Path(out_path)
    dst_crs = CRS.from_user_input(dst_crs)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(dem_path) as src:
        if src.crs is None:
            raise ValueError(f"DEM {dem_path} tidak punya CRS")
        data = src.read(1, masked=True)
        valid = ~np.ma.getmaskarray(data)
        if not valid.any():
            logger.warning("DEM %s seluruhnya NoData -> fallback medan datar", dem_path)
            return None
        arr = np.asarray(data.filled(np.nan), dtype="float32")
        if fill_nodata:
            arr = _fill_nearest(arr, valid)

        transform, width, height = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds
        )
        profile = src.profile.copy()
        profile.update(
            crs=dst_crs, transform=transform, width=width, height=height,
            dtype="float32", count=1, nodata=np.nan,
        )
        with rasterio.open(out_path, "w", **profile) as dst:
            reproject(
                source=arr,
                destination=rasterio.band(dst, 1),
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=transform,
                dst_crs=dst_crs,
                src_nodata=np.nan,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )

    # piksel tepi hasil reproyeksi bisa NaN -> isi ulang
    with rasterio.open(out_path) as ds:
        arr2 = ds.read(1)
        profile2 = ds.profile.copy()
    valid2 = np.isfinite(arr2)
    if not valid2.any():
        logger.warning("Hasil reproyeksi DEM seluruhnya NaN -> fallback medan datar")
        return None
    if fill_nodata and not valid2.all():
        arr2 = _fill_nearest(arr2, valid2)
    profile2.update(dtype="float32", nodata=np.nan)
    with rasterio.open(out_path, "w", **profile2) as dst:
        dst.write(arr2.astype("float32"), 1)
    logger.info("DEM siap (UTM): %s", out_path)
    return out_path