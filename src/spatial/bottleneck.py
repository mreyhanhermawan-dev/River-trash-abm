"""Analisis arah aliran & titik rawan sumbatan sungai."""
from __future__ import annotations

import logging

import geopandas as gpd
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

OUTPUT_COLUMNS = [
    "river_id",
    "part_id",
    "segment_id",
    "segment_seq",
    "length_m",
    "river_name",
    "water_type",
    "flow_order",
    "elev_up",
    "elev_down",
    "flow_slope",
    "downstream_segment_id",
    "is_bottleneck_candidate",
    "bottleneck_enabled",
]


def _parse_bool(value) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    return str(value).strip().lower() in ("true", "1", "yes")


def _to_float(value) -> float:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return float("nan")
    return val if np.isfinite(val) else float("nan")


def _empty_output(rivers: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    out = rivers.copy()
    if "geometry" not in out.columns:
        out = gpd.GeoDataFrame(out, geometry=gpd.GeoSeries([], crs=rivers.crs), crs=rivers.crs)
    defaults = {
        "part_id": pd.Series(dtype="int64"),
        "segment_seq": pd.Series(dtype="int64"),
        "length_m": pd.Series(dtype="float64"),
        "river_name": pd.Series(dtype="object"),
        "water_type": pd.Series(dtype="object"),
        "elev_start": pd.Series(dtype="float64"),
        "elev_end": pd.Series(dtype="float64"),
        "slope": pd.Series(dtype="float64"),
        "flow_order": pd.Series(dtype="int64"),
        "elev_up": pd.Series(dtype="float64"),
        "elev_down": pd.Series(dtype="float64"),
        "flow_slope": pd.Series(dtype="float64"),
        "downstream_segment_id": pd.Series(dtype="object"),
        "is_bottleneck_candidate": pd.Series(dtype="bool"),
        "bottleneck_enabled": pd.Series(dtype="bool"),
    }
    for col, default in defaults.items():
        if col not in out.columns:
            out[col] = default
    return out


def detect_bottleneck_candidates(
    rivers: gpd.GeoDataFrame,
    has_dem: bool,
    slope_threshold: float = 0.01,
) -> gpd.GeoDataFrame:
    """Orientasikan aliran hulu->hilir per (river_id, part_id) & tandai kandidat bottleneck."""
    has_dem = _parse_bool(has_dem)
    if rivers is None or rivers.empty:
        out = _empty_output(rivers if rivers is not None else gpd.GeoDataFrame(geometry=[]))
        out["is_bottleneck_candidate"] = out["is_bottleneck_candidate"].astype(bool)
        out["bottleneck_enabled"] = out["bottleneck_enabled"].astype(bool)
        return out

    g = rivers.copy().reset_index(drop=True)
    if "water_type" in g.columns:
        water = g["water_type"].fillna("").astype(str).str.lower()
        g = g[water != "water"].copy()
    if g.empty:
        return _empty_output(g)

    if "part_id" not in g.columns:
        g["part_id"] = 0
    if "segment_seq" not in g.columns:
        g["segment_seq"] = np.arange(len(g))

    if not has_dem:
        logger.warning("DEM tidak tersedia -> kandidat bottleneck dinonaktifkan")

    frames = []
    for _, sub in g.groupby(["river_id", "part_id"], sort=False, dropna=False):
        sub = sub.sort_values("segment_seq", kind="mergesort").copy()
        reverse = False
        if has_dem:
            elev_start_part = _to_float(sub.iloc[0].get("elev_start", np.nan))
            elev_end_part = _to_float(sub.iloc[-1].get("elev_end", np.nan))
            if np.isfinite(elev_start_part) and np.isfinite(elev_end_part) and elev_end_part > elev_start_part:
                reverse = True

        if reverse:
            sub = sub.iloc[::-1].copy()

        n = len(sub)
        elev_start = (
            pd.to_numeric(sub["elev_start"], errors="coerce").to_numpy(dtype=float)
            if "elev_start" in sub.columns
            else np.full(n, np.nan)
        )
        elev_end = (
            pd.to_numeric(sub["elev_end"], errors="coerce").to_numpy(dtype=float)
            if "elev_end" in sub.columns
            else np.full(n, np.nan)
        )
        length = (
            pd.to_numeric(sub["length_m"], errors="coerce").to_numpy(dtype=float)
            if "length_m" in sub.columns
            else np.full(n, np.nan)
        )
        if reverse:
            elev_up, elev_down = elev_end, elev_start
        else:
            elev_up, elev_down = elev_start, elev_end

        dz = elev_down - elev_up
        with np.errstate(divide="ignore", invalid="ignore"):
            flow_slope = np.where(
                np.isfinite(dz) & np.isfinite(length) & (length > 0),
                dz / length,
                np.nan,
            )

        sub["flow_order"] = np.arange(n, dtype=int)
        sub["elev_up"] = elev_up
        sub["elev_down"] = elev_down
        sub["flow_slope"] = flow_slope

        if "segment_id" in sub.columns:
            seg_ids = sub["segment_id"].astype(str).tolist()
        else:
            rid = str(sub.iloc[0].get("river_id", ""))
            seg_ids = [f"{rid}_{i}" for i in range(n)]
        # Pertahankan downstream asli (bisa merangkai lintas river_id); untuk
        # yang kosong, pakai urutan segmen berikutnya dalam rantai ini.
        if "downstream_segment_id" in sub.columns:
            orig_down = sub["downstream_segment_id"].tolist()
            downstream: list = []
            for i, sid in enumerate(seg_ids):
                nxt = seg_ids[i + 1] if i + 1 < len(seg_ids) else None
                raw = orig_down[i] if i < len(orig_down) else None
                if raw is not None and not pd.isna(raw):
                    downstream.append(raw)
                else:
                    downstream.append(nxt)
        else:
            downstream = seg_ids[1:] + [None]
        sub["downstream_segment_id"] = pd.Series(downstream, index=sub.index, dtype="object")

        if has_dem:
            finite = np.isfinite(flow_slope)
            len_ok = np.isfinite(length) & (length >= 50.0)
            cand = np.where(
                finite & len_ok & (np.abs(flow_slope) < float(slope_threshold)),
                True,
                False,
            )
            sub["is_bottleneck_candidate"] = cand.astype(bool)
            sub["bottleneck_enabled"] = True
        else:
            sub["is_bottleneck_candidate"] = False
            sub["bottleneck_enabled"] = False
        frames.append(sub)

    out = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), geometry="geometry", crs=rivers.crs)
    for col in OUTPUT_COLUMNS:
        if col not in out.columns:
            out[col] = None
    return out
