"""Telemetri harian ABM: event pembuangan, status TPS, dan akumulasi sungai.

Semua fungsi di sini aman untuk data kosong dan tidak mengubah RNG simulasi.
Koordinat ``x``/``y`` disimpan dalam CRS model (biasanya UTM lokal), lalu
ditambahkan kolom ``lon``/``lat`` (EPSG:4326) untuk visualisasi dashboard.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

RAW_EVENT_COLUMNS = [
    "day",
    "seq",
    "agent_id",
    "building_id",
    "weight",
    "house_count",
    "action",
    "waste_kg",
    "target_type",
    "target_id",
    "is_fallback",
    "x",
    "y",
    "target_x",
    "target_y",
]

EVENT_COLUMNS = RAW_EVENT_COLUMNS + [
    "lon",
    "lat",
    "target_lon",
    "target_lat",
]

TPS_DAILY_COLUMNS = [
    "day",
    "tps_id",
    "capacity_kg",
    "load_kg",
    "utilization_ratio",
    "status",
    "accepted_kg",
    "rejected_events",
    "pickup_events",
    "tps_overflow_pile_kg",
    "tps_overflow_collected_kg",
]

RIVER_DAILY_COLUMNS = [
    "day",
    "segment_id",
    "local_waste_kg",
    "local_waste_kg_daily",
    "cumulative_waste_kg",
    "direct_river_waste_kg",
    "indirect_washoff_kg",
]

# Aksi v2.3: tps, tps_overflow, river, drain, burn.
# "overflow" dipertahankan untuk kompatibilitas jalur legacy v1.5.
EVENT_ACTIONS = ("tps", "tps_overflow", "river", "drain", "burn", "overflow")


def _empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _to_wgs84_arrays(
    x_values, y_values, crs=None
) -> tuple[np.ndarray, np.ndarray]:
    x = pd.to_numeric(pd.Series(x_values), errors="coerce").to_numpy(dtype=float)
    y = pd.to_numeric(pd.Series(y_values), errors="coerce").to_numpy(dtype=float)
    n = max(len(x), len(y))
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)), constant_values=np.nan)
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)), constant_values=np.nan)
    lon = np.full(n, np.nan, dtype=float)
    lat = np.full(n, np.nan, dtype=float)
    if n == 0:
        return lon, lat
    finite = np.isfinite(x) & np.isfinite(y)
    if not finite.any():
        return lon, lat

    if crs is None:
        lon[finite] = x[finite]
        lat[finite] = y[finite]
        return lon, lat

    try:
        from pyproj import CRS, Transformer

        parsed = CRS.from_user_input(crs)
        if parsed.to_epsg() == 4326:
            lon[finite] = x[finite]
            lat[finite] = y[finite]
            return lon, lat
        transformer = Transformer.from_crs(parsed, "EPSG:4326", always_xy=True)
        lon_f, lat_f = transformer.transform(x[finite], y[finite])
        lon[finite] = np.asarray(lon_f, dtype=float)
        lat[finite] = np.asarray(lat_f, dtype=float)
    except Exception as exc:
        # Transformasi gagal: biarkan NaN agar tidak menampilkan koordinat salah.
        logger.debug("Transformasi koordinat CRS %r ke EPSG:4326 gagal: %s", crs, exc)
    return lon, lat


def add_lonlat_columns(
    df: pd.DataFrame | None,
    crs=None,
    x_col: str = "x",
    y_col: str = "y",
    lon_col: str = "lon",
    lat_col: str = "lat",
) -> pd.DataFrame:
    """Tambahkan/refresh kolom lon/lat dari kolom x/y (aman untuk frame kosong)."""
    if df is None:
        return pd.DataFrame()
    out = df.copy()
    if x_col not in out.columns or y_col not in out.columns:
        out[lon_col] = np.nan
        out[lat_col] = np.nan
        return out
    lon, lat = _to_wgs84_arrays(out[x_col].tolist(), out[y_col].tolist(), crs)
    out[lon_col] = lon
    out[lat_col] = lat
    return out


def build_events_frame(records, crs=None) -> pd.DataFrame:
    """Bangun DataFrame event lengkap dengan koordinat WGS84."""
    if not records:
        return _empty_frame(EVENT_COLUMNS)
    frame = pd.DataFrame(list(records))
    for col in RAW_EVENT_COLUMNS:
        if col not in frame.columns:
            frame[col] = np.nan
    frame = frame.reindex(columns=RAW_EVENT_COLUMNS)
    frame = add_lonlat_columns(
        frame, crs=crs, x_col="x", y_col="y", lon_col="lon", lat_col="lat"
    )
    frame = add_lonlat_columns(
        frame,
        crs=crs,
        x_col="target_x",
        y_col="target_y",
        lon_col="target_lon",
        lat_col="target_lat",
    )
    return frame.reindex(columns=EVENT_COLUMNS)


def ensure_events_coords(
    events_df: pd.DataFrame | None, crs=None
) -> pd.DataFrame:
    """Pastikan frame event (termasuk hasil baca parquet lama) punya lon/lat."""
    if events_df is None or events_df.empty:
        return _empty_frame(EVENT_COLUMNS)
    out = events_df.copy()
    for col in EVENT_COLUMNS:
        if col not in out.columns:
            out[col] = np.nan
    if not ({"lon", "lat"}.issubset(out.columns) and out["lon"].notna().any()):
        out = add_lonlat_columns(
            out, crs=crs, x_col="x", y_col="y", lon_col="lon", lat_col="lat"
        )
    if "target_lon" not in out.columns or out["target_lon"].isna().all():
        out = add_lonlat_columns(
            out,
            crs=crs,
            x_col="target_x",
            y_col="target_y",
            lon_col="target_lon",
            lat_col="target_lat",
        )
    return out.reindex(columns=EVENT_COLUMNS)


def build_tps_daily_frame(records) -> pd.DataFrame:
    if not records:
        return _empty_frame(TPS_DAILY_COLUMNS)
    frame = pd.DataFrame(list(records))
    for col in TPS_DAILY_COLUMNS:
        if col not in frame.columns:
            frame[col] = np.nan
    return frame.reindex(columns=TPS_DAILY_COLUMNS)


def build_river_daily_frame(records) -> pd.DataFrame:
    if not records:
        return _empty_frame(RIVER_DAILY_COLUMNS)
    frame = pd.DataFrame(list(records))
    for col in RIVER_DAILY_COLUMNS:
        if col not in frame.columns:
            frame[col] = np.nan
    return frame.reindex(columns=RIVER_DAILY_COLUMNS)
