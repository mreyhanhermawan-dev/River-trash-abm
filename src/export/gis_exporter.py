"""Ekspor ``risk_map``, ``recommended_tps``, ``bottleneck_map`` & ``isochrones`` GeoJSON.

Semua layer keluaran diproyeksikan ke ``EPSG:4326``, dibersihkan dari nilai
``NaN``/``Infinity`` (menjadi JSON ``null``), dan ditulis sebagai GeoJSON strict
yang dapat dibaca QGIS/Folium.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import yaml
from pyproj import CRS
from shapely.geometry import LineString, Point, mapping
from shapely.ops import unary_union

from ..spatial.network_analysis import (
    _lookup_node,
    _multi_source_dijkstra_with_offsets,
    _point_offset,
    _resolve_node_map,
    _to_effective_digraph,
)
from ..utils import json_default as _json_default

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default_params.yaml"
V23_CONFIG = PROJECT_ROOT / "config" / "default_params_v2_3.yaml"

VALID_SCENARIOS = ("S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7")
ACTIVE_RECOMMENDED_SCENARIOS = {"S1", "S3"}

RISK_LEVELS = ("Low", "Medium", "High", "Critical")
RISK_COLORS = {
    "Low": "#2ca02c",
    "Medium": "#ff7f0e",
    "High": "#d62728",
    "Critical": "#7f0000",
}

BOTTLENECK_CORE_COLUMNS = [
    "segment_id",
    "river_id",
    "part_id",
    "segment_seq",
    "length_m",
    "river_name",
    "water_type",
    "is_bottleneck_candidate",
    "bottleneck_enabled",
    "risk_raw",
    "risk_score",
    "risk_level",
    "risk_source",
]

RECOMMENDED_TPS_COLUMNS = [
    "tps_id",
    "capacity_kg",
    "pickup_interval",
    "street_node",
    "snap_distance_m",
    "isolated",
    "is_recommended",
    "hotspot_score",
    "tps_type",
    "active_in_scenario",
]

TPS_METADATA_COLUMNS = [
    "nama_tps",
    "jenis",
    "kecamatan",
    "alamat",
    "kapasitas_asli",
    "kapasitas_terbaca",
    "timbulan_asli",
]


# --------------------------------------------------------------------------- utils
def _resolve_config_path(in_dir, config_path=None) -> Path:
    """Config folder v2.3 otomatis; fallback legacy v1.5 untuk kompatibilitas."""
    if config_path is not None:
        return Path(config_path)
    folder = Path(in_dir)
    for name in ("experiments_metadata.json", "region_metadata.json"):
        try:
            data = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if str(data.get("model_version", "")).strip() == "v2.3":
            return V23_CONFIG if V23_CONFIG.exists() else DEFAULT_CONFIG
    try:
        import pyarrow.parquet as pq

        cols = set(pq.read_schema(folder / "households_spatial.parquet").names)
        if "drain_source" in cols or "d_eff_selokan" in cols:
            return V23_CONFIG if V23_CONFIG.exists() else DEFAULT_CONFIG
    except Exception as exc:
        logger.debug("Deteksi versi folder %s gagal: %s", folder, exc)
    return DEFAULT_CONFIG


def _load_config(config_path=DEFAULT_CONFIG) -> dict:
    path = Path(config_path)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, dict) else {}


def _validate_scenario(scenario: str) -> str:
    value = str(scenario).strip().upper()
    if value not in VALID_SCENARIOS:
        raise ValueError(
            f"scenario tidak dikenal: {scenario!r}; pilih salah satu {VALID_SCENARIOS}"
        )
    return value


def _empty_gdf(columns, crs=4326) -> gpd.GeoDataFrame:
    data = {}
    for col in columns:
        if col == "geometry":
            continue
        data[col] = pd.Series(dtype="object")
    return gpd.GeoDataFrame(
        data,
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _as_geodataframe(obj, crs=None) -> gpd.GeoDataFrame:
    if obj is None:
        return gpd.GeoDataFrame(
            {"geometry": gpd.GeoSeries([], crs=crs)},
            geometry="geometry",
            crs=crs,
        )
    if isinstance(obj, gpd.GeoDataFrame):
        return obj.copy()
    gdf = gpd.GeoDataFrame(obj)
    if gdf.crs is None and crs is not None:
        gdf = gdf.set_crs(crs)
    return gdf


def _geometry_name(gdf: gpd.GeoDataFrame) -> str:
    try:
        return gdf.geometry.name
    except (AttributeError, TypeError, ValueError) as exc:
        logger.debug("Nama kolom geometri tidak ditemukan, fallback 'geometry': %s", exc)
        return "geometry"


def _ensure_geometry(gdf: gpd.GeoDataFrame, crs=None) -> gpd.GeoDataFrame:
    out = _as_geodataframe(gdf, crs=crs)
    geom_name = _geometry_name(out)
    if geom_name not in out.columns:
        geom = gpd.GeoSeries([None] * len(out), crs=crs)
        out = gpd.GeoDataFrame(out, geometry=geom, crs=crs)
    elif out.crs is None and crs is not None:
        out = out.set_crs(crs)
    return out


def _reproject_4326(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    out = _ensure_geometry(gdf)
    geom_name = _geometry_name(out)
    if out.crs is None:
        out = out.set_crs(4326)
    elif out.crs != CRS.from_epsg(4326):
        out = out.to_crs(4326)
    if geom_name != "geometry":
        out = out.rename_geometry("geometry")
    return out


def _clean_scalar(value):
    """Ubah nilai Python/numpy/pandas menjadi tipe JSON-safe (non-finite -> None)."""
    if value is None:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        val = float(value)
        return val if math.isfinite(val) else None
    if isinstance(value, np.generic):
        return _clean_scalar(value.item())
    if isinstance(value, str):
        return value
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_clean_scalar(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _clean_scalar(v) for k, v in value.items()}
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def _validate_strict_json(path: Path) -> None:
    def _reject_constant(token):
        raise ValueError(f"Token JSON tidak valid ditemukan: {token!r}")

    text = Path(path).read_text(encoding="utf-8")
    json.loads(text, parse_constant=_reject_constant)


def _read_parquet_if_exists(path: Path) -> gpd.GeoDataFrame | None:
    if not path.exists():
        return None
    try:
        return gpd.read_parquet(path)
    except Exception as exc:  # pragma: no cover - tergantung file rusak
        logger.warning("Gagal membaca %s: %s", path, exc)
        return None


# ------------------------------------------------------------------ public API
def sanitize_for_geojson(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Kembalikan salinan GDF dalam EPSG:4326 bebas ``NaN``/``Inf``.

    Nilai non-finite pada kolom numerik diubah menjadi ``None`` pada kolom
    object, sehingga tidak kembali menjadi ``NaN`` seperti assignment biasa
    pada kolom ``float64``.
    """
    if not isinstance(gdf, gpd.GeoDataFrame):
        gdf = _as_geodataframe(gdf)
    if gdf.crs is None:
        raise ValueError("GeoDataFrame tidak punya CRS; set CRS sebelum sanitasi/write GeoJSON")
    out = _reproject_4326(gdf)
    geom_name = _geometry_name(out)

    for col in list(out.columns):
        if col == geom_name:
            continue
        series = out[col]
        if pd.api.types.is_bool_dtype(series.dtype):
            cleaned = [_clean_scalar(v) for v in series.tolist()]
            if any(v is None for v in cleaned):
                out[col] = pd.Series(cleaned, index=series.index, dtype=object)
            continue
        if pd.api.types.is_integer_dtype(series.dtype) and not pd.api.types.is_bool_dtype(
            series.dtype
        ):
            # Nullable integer bisa mengandung pd.NA.
            cleaned = [_clean_scalar(v) for v in series.tolist()]
            if any(v is None for v in cleaned):
                out[col] = pd.Series(cleaned, index=series.index, dtype=object)
            continue
        if pd.api.types.is_numeric_dtype(series.dtype):
            cleaned = [_clean_scalar(v) for v in series.tolist()]
            if any(v is None for v in cleaned):
                out[col] = pd.Series(cleaned, index=series.index, dtype=object)
            else:
                out[col] = pd.Series(
                    [float(v) for v in cleaned], index=series.index, dtype="float64"
                )
            continue
        # object / string / datetime
        cleaned = [_clean_scalar(v) for v in series.tolist()]
        if any(v is None for v in cleaned) or series.dtype == object:
            out[col] = pd.Series(cleaned, index=series.index, dtype=object)
    return out


def write_geojson(gdf: gpd.GeoDataFrame, out_path) -> Path:
    """Tulis GeoJSON valid (termasuk FeatureCollection kosong) secara strict."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clean = sanitize_for_geojson(gdf)
    geom_name = _geometry_name(clean)
    features = []
    for _, row in clean.iterrows():
        geom = row[geom_name]
        try:
            if geom is None or geom.is_empty:
                geom_json = None
            else:
                geom_json = mapping(geom)
        except Exception as exc:
            logger.debug("Geometri fitur dilewati karena gagal dimapping: %s", exc)
            geom_json = None
        props = {}
        for col in clean.columns:
            if col == geom_name:
                continue
            props[str(col)] = _clean_scalar(row[col])
        features.append(
            {"type": "Feature", "properties": props, "geometry": geom_json}
        )

    payload = {
        "type": "FeatureCollection",
        "name": out_path.stem,
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
        },
        "features": features,
    }
    text = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        default=_json_default,
    )
    out_path.write_text(text, encoding="utf-8")
    _validate_strict_json(out_path)
    return out_path


def classify_risk_scores(scores) -> np.ndarray:
    """Klasifikasikan skor 0–1 menjadi Low/Medium/High/Critical."""
    arr = np.asarray(pd.to_numeric(pd.Series(scores), errors="coerce"), dtype=float)
    arr = np.where(np.isfinite(arr), arr, 0.0)
    return np.select(
        [arr < 0.25, arr < 0.50, arr < 0.75],
        ["Low", "Medium", "High"],
        default="Critical",
    )


def build_risk_map(households_df: gpd.GeoDataFrame | None) -> gpd.GeoDataFrame:
    """Bangun layer risiko rumah tangga (0–1) dari output Fase 3 atau proxy Fase 2."""
    if households_df is None:
        columns = ["building_id", "risk_raw", "risk_score", "risk_level", "risk_source"]
        return _empty_gdf(columns, crs=4326)

    out = _ensure_geometry(households_df)
    if len(out) == 0:
        for col, default in (
            ("risk_raw", []),
            ("risk_score", []),
            ("risk_level", []),
            ("risk_source", []),
        ):
            if col not in out.columns:
                out[col] = pd.Series(default, dtype="object")
        return _reproject_4326(out)

    n = len(out)
    scores = np.full(n, np.nan, dtype=float)
    raw_values = np.zeros(n, dtype=float)
    sources = np.full(n, "none", dtype=object)
    resolved = np.zeros(n, dtype=bool)

    has_totals = (
        "total_waste_to_river_kg" in out.columns
        and "total_waste_to_tps_kg" in out.columns
    )
    if has_totals:
        river_vals = pd.to_numeric(
            out["total_waste_to_river_kg"], errors="coerce"
        ).to_numpy(dtype=float)
        tps_vals = pd.to_numeric(
            out["total_waste_to_tps_kg"], errors="coerce"
        ).to_numpy(dtype=float)
        finite_both = np.isfinite(river_vals) & np.isfinite(tps_vals)
        denom = river_vals + tps_vals
        positive = finite_both & (denom > 0.0)
        if positive.any():
            ratio = np.clip(river_vals[positive] / denom[positive], 0.0, 1.0)
            scores[positive] = ratio
            raw_values[positive] = ratio
            sources[positive] = "simulation_totals"
            resolved[positive] = True
        zero = finite_both & (denom == 0.0)
        if zero.any():
            scores[zero] = 0.0
            raw_values[zero] = 0.0
            sources[zero] = "simulation_totals"
            resolved[zero] = True

    missing_mask = ~resolved
    if missing_mask.any():
        has_distance = (
            "d_eff_tps" in out.columns or "d_eff_sungai" in out.columns
        )
        d_tps_raw = (
            pd.to_numeric(out["d_eff_tps"], errors="coerce").to_numpy(dtype=float)
            if "d_eff_tps" in out.columns
            else np.full(n, np.inf)
        )
        d_riv_raw = (
            pd.to_numeric(out["d_eff_sungai"], errors="coerce").to_numpy(dtype=float)
            if "d_eff_sungai" in out.columns
            else np.full(n, np.inf)
        )
        d_tps = np.where(np.isfinite(d_tps_raw), np.maximum(d_tps_raw, 0.0), np.inf)
        d_riv = np.where(np.isfinite(d_riv_raw), np.maximum(d_riv_raw, 0.0), np.inf)
        finite_tps = np.isfinite(d_tps)
        finite_riv = np.isfinite(d_riv)
        fallback = np.zeros(n, dtype=float)
        if has_distance:
            both = finite_tps & finite_riv
            total = d_tps + d_riv
            pos = both & (total > 0.0)
            fallback[pos] = d_tps[pos] / total[pos]
            zero_both = both & (total == 0.0)
            fallback[zero_both] = 0.5
            fallback[~finite_tps & finite_riv] = 1.0
            fallback[finite_tps & ~finite_riv] = 0.0
            fallback[~finite_tps & ~finite_riv] = 0.5
            fallback = np.clip(fallback, 0.0, 1.0)
            fallback_source = "distance_proxy"
        else:
            fallback[:] = 0.0
            fallback_source = "default"
        scores[missing_mask] = fallback[missing_mask]
        raw_values[missing_mask] = fallback[missing_mask]
        sources[missing_mask] = fallback_source
        resolved[missing_mask] = True

    scores = np.where(np.isfinite(scores), np.clip(scores, 0.0, 1.0), 0.0)
    out["risk_raw"] = raw_values.astype(float)
    out["risk_score"] = scores.astype(float)
    out["risk_level"] = classify_risk_scores(scores)
    out["risk_source"] = sources
    return _reproject_4326(out)


def _normalize_tps_source(
    frame: gpd.GeoDataFrame | None,
    *,
    recommended: bool,
    scenario: str,
    base_crs,
    extra_columns: list[str],
) -> gpd.GeoDataFrame:
    if frame is None:
        frame = gpd.GeoDataFrame(
            {"geometry": gpd.GeoSeries([], crs=base_crs)},
            geometry="geometry",
            crs=base_crs,
        )
    out = _ensure_geometry(frame, crs=base_crs)
    if out.crs is None:
        out = out.set_crs(base_crs or 4326)
    if base_crs is not None and out.crs != base_crs:
        out = out.to_crs(base_crs)
    geom_name = _geometry_name(out)
    if geom_name != "geometry" and len(out) > 0:
        out = out.rename_geometry("geometry")

    n = len(out)
    if "tps_id" not in out.columns:
        prefix = "TPS-NEW" if recommended else "TPS"
        out["tps_id"] = [f"{prefix}-{i + 1:02d}" for i in range(n)]
    out["tps_id"] = out["tps_id"].astype(str)
    if "capacity_kg" not in out.columns:
        out["capacity_kg"] = pd.Series(np.nan, index=out.index, dtype="float64")
    out["capacity_kg"] = pd.to_numeric(out["capacity_kg"], errors="coerce").astype(float)
    if "pickup_interval" not in out.columns:
        out["pickup_interval"] = pd.Series(2, index=out.index, dtype="int64")
    out["pickup_interval"] = (
        pd.to_numeric(out["pickup_interval"], errors="coerce")
        .fillna(2)
        .round()
        .clip(lower=1)
        .astype(int)
    )
    if "street_node" not in out.columns:
        out["street_node"] = pd.Series([None] * n, index=out.index, dtype="object")
    else:
        out["street_node"] = pd.Series(
            out["street_node"].tolist(), index=out.index, dtype="object"
        )
    if "snap_distance_m" not in out.columns:
        out["snap_distance_m"] = 0.0
    out["snap_distance_m"] = (
        pd.to_numeric(out["snap_distance_m"], errors="coerce").fillna(0.0).astype(float)
    )
    if "isolated" not in out.columns:
        out["isolated"] = False
    out["isolated"] = out["isolated"].fillna(False).astype(bool)
    out["is_recommended"] = bool(recommended)
    if recommended:
        if "hotspot_score" not in out.columns:
            out["hotspot_score"] = np.nan
        out["hotspot_score"] = pd.to_numeric(
            out["hotspot_score"], errors="coerce"
        ).astype(float)
    else:
        out["hotspot_score"] = np.nan
    out["tps_type"] = "recommended" if recommended else "existing"
    active = (not recommended) or (scenario in ACTIVE_RECOMMENDED_SCENARIOS)
    out["active_in_scenario"] = bool(active)

    for col in extra_columns:
        if col not in out.columns:
            if col in TPS_METADATA_COLUMNS:
                out[col] = ""
            else:
                out[col] = np.nan
    return out


def build_recommended_tps(
    tps: gpd.GeoDataFrame | None,
    recommended_tps: gpd.GeoDataFrame | None,
    scenario: str = "S0",
) -> gpd.GeoDataFrame:
    """Gabungkan TPS eksisting + rekomendasi dengan skema seragam."""
    scenario = _validate_scenario(scenario)
    base_crs = None
    for frame in (tps, recommended_tps):
        if frame is not None and getattr(frame, "crs", None) is not None:
            base_crs = frame.crs
            break
    if base_crs is None:
        base_crs = 4326
    if isinstance(base_crs, str):
        try:
            base_crs = CRS.from_user_input(base_crs)
        except Exception as exc:
            logger.debug("CRS string %r tidak valid, memakai apa adanya: %s", base_crs, exc)

    source_frames = []
    for frame in (tps, recommended_tps):
        if frame is not None:
            source_frames.append(frame)
    extra_cols: list[str] = []
    for frame in source_frames:
        for col in getattr(frame, "columns", []):
            if col in ("geometry", *RECOMMENDED_TPS_COLUMNS):
                continue
            if col not in extra_cols:
                extra_cols.append(col)

    existing = _normalize_tps_source(
        tps,
        recommended=False,
        scenario=scenario,
        base_crs=base_crs,
        extra_columns=extra_cols,
    )
    recommended = _normalize_tps_source(
        recommended_tps,
        recommended=True,
        scenario=scenario,
        base_crs=base_crs,
        extra_columns=extra_cols,
    )

    columns = [*RECOMMENDED_TPS_COLUMNS]
    for col in extra_cols:
        if col not in columns:
            columns.append(col)
    data_frames = []
    for frame in (existing, recommended):
        if len(frame) == 0:
            continue
        for col in columns:
            if col not in frame.columns:
                frame[col] = ""
        data_frames.append(frame[columns + ["geometry"]])

    if data_frames:
        merged = pd.concat(data_frames, ignore_index=True, sort=False)
        out = gpd.GeoDataFrame(merged, geometry="geometry", crs=base_crs)
    else:
        empty_data = {}
        for col in columns:
            if col in ("is_recommended", "active_in_scenario", "isolated"):
                empty_data[col] = pd.Series(dtype="bool")
            elif col in ("capacity_kg", "hotspot_score", "snap_distance_m"):
                empty_data[col] = pd.Series(dtype="float64")
            elif col == "pickup_interval":
                empty_data[col] = pd.Series(dtype="int64")
            else:
                empty_data[col] = pd.Series(dtype="object")
        out = gpd.GeoDataFrame(
            empty_data,
            geometry=gpd.GeoSeries([], crs=base_crs),
            crs=base_crs,
        )
    out = out[columns + ["geometry"]]
    return _reproject_4326(out)


def build_bottleneck_map(
    river_df: gpd.GeoDataFrame | None,
    scenario: str = "S0",
) -> gpd.GeoDataFrame:
    """Filter skenario + normalisasi skor bottleneck menjadi ``risk_score`` 0–1."""
    scenario = _validate_scenario(scenario)
    if river_df is None:
        return _empty_gdf(BOTTLENECK_CORE_COLUMNS, crs=4326)

    out = _ensure_geometry(river_df)
    source_crs = out.crs
    if len(out) == 0:
        empty = _empty_gdf(BOTTLENECK_CORE_COLUMNS, crs=source_crs or 4326)
        if "scenario" in out.columns:
            empty["scenario"] = pd.Series(dtype="object")
        empty["risk_source"] = pd.Series(dtype="object")
        return _reproject_4326(empty)

    if "scenario" in out.columns:
        out = out[
            out["scenario"].astype(str).str.strip().str.upper() == scenario
        ].copy()
    out = out.reset_index(drop=True)
    if len(out) == 0:
        empty = _empty_gdf(BOTTLENECK_CORE_COLUMNS, crs=source_crs or 4326)
        if "scenario" in river_df.columns or "scenario" in out.columns:
            empty["scenario"] = pd.Series(dtype="object")
        return _reproject_4326(empty)

    n = len(out)
    if "bottleneck_risk_score_mean" in out.columns:
        raw_all = pd.to_numeric(
            river_df["bottleneck_risk_score_mean"], errors="coerce"
        ).to_numpy(dtype=float)
        raw = pd.to_numeric(
            out["bottleneck_risk_score_mean"], errors="coerce"
        ).to_numpy(dtype=float)
        source_label = "monte_carlo"
    elif "bottleneck_risk_score" in out.columns:
        raw_all = pd.to_numeric(
            river_df["bottleneck_risk_score"], errors="coerce"
        ).to_numpy(dtype=float)
        raw = pd.to_numeric(
            out["bottleneck_risk_score"], errors="coerce"
        ).to_numpy(dtype=float)
        source_label = "simulation"
    elif "is_bottleneck_candidate" in out.columns:
        raw_all = (
            river_df["is_bottleneck_candidate"]
            .fillna(False)
            .astype(bool)
            .to_numpy(dtype=float)
        )
        raw = (
            out["is_bottleneck_candidate"]
            .fillna(False)
            .astype(bool)
            .to_numpy(dtype=float)
        )
        source_label = "candidate"
    else:
        raw_all = np.zeros(len(river_df), dtype=float)
        raw = np.zeros(n, dtype=float)
        source_label = "none"

    raw_all = np.where(np.isfinite(raw_all), np.maximum(raw_all, 0.0), 0.0)
    raw = np.where(np.isfinite(raw), np.maximum(raw, 0.0), 0.0)
    max_raw = float(np.max(raw_all)) if len(raw_all) else 0.0
    if max_raw > 0.0:
        scores = np.clip(raw / max_raw, 0.0, 1.0)
    else:
        scores = np.zeros(n, dtype=float)

    out["risk_raw"] = raw.astype(float)
    out["risk_score"] = scores.astype(float)
    out["risk_level"] = classify_risk_scores(scores)
    out["risk_source"] = source_label
    return _reproject_4326(out)


def _graph_crs(g) -> CRS | None:
    raw = getattr(g, "graph", {}).get("crs") if g is not None else None
    if raw is None:
        return None
    try:
        return CRS.from_user_input(raw)
    except Exception as exc:
        logger.debug("CRS graf %r tidak valid: %s", raw, exc)
        return None


def _resolve_crs_context(g, tps) -> tuple[CRS, CRS]:
    """Kembalikan (graph_crs, working_projected_crs)."""
    graph_crs = _graph_crs(g)
    tps_crs = None
    try:
        if tps is not None and getattr(tps, "crs", None) is not None:
            tps_crs = CRS.from_user_input(tps.crs)
    except Exception as exc:
        logger.debug("CRS TPS tidak valid: %s", exc)
        tps_crs = None

    if graph_crs is None:
        xs, ys = [], []
        for _, data in g.nodes(data=True):
            try:
                x, y = float(data.get("x")), float(data.get("y"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(x) and math.isfinite(y):
                xs.append(x)
                ys.append(y)
        if xs and all(-180.0 <= x <= 180.0 for x in xs) and all(
            -90.0 <= y <= 90.0 for y in ys
        ):
            graph_crs = CRS.from_epsg(4326)
        elif tps_crs is not None:
            graph_crs = tps_crs
        else:
            graph_crs = CRS.from_epsg(4326)

    if not graph_crs.is_geographic:
        return graph_crs, graph_crs

    # Graf masih geografis: estimasi UTM lokal dari node atau TPS.
    pts = []
    for _, data in g.nodes(data=True):
        try:
            x, y = float(data.get("x")), float(data.get("y"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            pts.append(Point(x, y))
    if not pts and tps is not None and len(tps) > 0:
        try:
            pts = [
                Point(float(geom.x), float(geom.y))
                for geom in tps.geometry
                if geom is not None and not geom.is_empty
            ]
            if tps_crs is not None and tps_crs != graph_crs:
                gs = gpd.GeoSeries(pts, crs=tps_crs).to_crs(graph_crs)
                pts = list(gs)
        except Exception as exc:
            logger.debug("Reproyeksi geometri TPS gagal: %s", exc)
            pts = []
    try:
        if pts:
            working = gpd.GeoSeries(pts, crs=graph_crs).estimate_utm_crs()
            if working is not None:
                return graph_crs, CRS.from_user_input(working)
    except Exception as exc:  # pragma: no cover - fallback ekstrem
        logger.debug("estimate_utm_crs gagal, memakai AEQD fallback: %s", exc)
    # Fallback terakhir: lokal AEQD di titik pertama (tetap satuan meter).
    lon, lat = (pts[0].x, pts[0].y) if pts else (0.0, 0.0)
    working = CRS.from_proj4(
        f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs"
    )
    return graph_crs, working


def _empty_isochrones() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "distance_m": pd.Series(dtype="float64"),
            "tps_count": pd.Series(dtype="int64"),
        },
        geometry=gpd.GeoSeries([], crs=4326),
        crs=4326,
    )


def compute_tps_isochrones(
    G,
    tps: gpd.GeoDataFrame | None,
    distances_m=None,
    beta: float | None = None,
    buffer_m: float = 15.0,
    isolated_factor: float | None = None,
    config_path=DEFAULT_CONFIG,
) -> gpd.GeoDataFrame:
    """Hitung zona jangkauan TPS dari graf berbobot tanjakan (Dijkstra terbalik)."""
    cfg = _load_config(config_path)
    spatial_cfg = cfg.get("spatial", {}) if isinstance(cfg.get("spatial"), dict) else {}
    topo_cfg = cfg.get("topography", {}) if isinstance(cfg.get("topography"), dict) else {}

    if distances_m is None:
        raw_distances = spatial_cfg.get("isochrone_distances_m", [50, 100, 200])
    elif isinstance(distances_m, str):
        raw_distances = [part.strip() for part in distances_m.split(",") if part.strip()]
    else:
        raw_distances = distances_m
    distances = []
    for value in raw_distances or []:
        try:
            val = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val) and val > 0.0:
            distances.append(val)
    distances = sorted(set(distances))
    if not distances:
        return _empty_isochrones()

    if beta is None:
        beta = float(topo_cfg.get("uphill_penalty_beta", 5.0))
    if isolated_factor is None:
        isolated_factor = float(spatial_cfg.get("isolated_euclidean_factor", 1.3))
    try:
        buffer_m = max(0.0, float(buffer_m))
    except (TypeError, ValueError):
        buffer_m = 15.0

    if G is None or getattr(G, "number_of_nodes", lambda: 0)() == 0:
        return _empty_isochrones()
    if tps is None or len(tps) == 0 or "street_node" not in tps.columns:
        return _empty_isochrones()

    graph_crs, working_crs = _resolve_crs_context(G, tps)

    # Koordinat node dalam CRS proyeksi lokal.
    node_xy: dict = {}
    raw_nodes = []
    raw_points = []
    for node, data in G.nodes(data=True):
        try:
            x, y = float(data.get("x")), float(data.get("y"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            raw_nodes.append(node)
            raw_points.append(Point(x, y))
    if raw_points:
        try:
            if graph_crs != working_crs:
                projected = gpd.GeoSeries(raw_points, crs=graph_crs).to_crs(working_crs)
            else:
                projected = gpd.GeoSeries(raw_points, crs=working_crs)
            for node, point in zip(raw_nodes, projected):
                node_xy[node] = point
        except Exception as exc:
            logger.debug("Reproyeksi node graf gagal, memakai koordinat asli: %s", exc)
            for node, point in zip(raw_nodes, raw_points):
                node_xy[node] = point

    node_map = _resolve_node_map(tps["street_node"].tolist(), G)
    valid_sources = []
    for idx, row in tps.iterrows():
        raw_node = row.get("street_node")
        node = _lookup_node(raw_node, node_map)
        if node is None:
            continue
        offset = _point_offset(row, isolated_factor)
        if not math.isfinite(offset) or offset < 0.0:
            continue
        source_id = row.get("tps_id", idx)
        if source_id is None or (isinstance(source_id, float) and math.isnan(source_id)):
            source_id = f"TPS-{idx}"
        valid_sources.append((node, str(source_id), float(offset)))
    if not valid_sources:
        return _empty_isochrones()

    D = _to_effective_digraph(G, beta)
    if D.number_of_nodes() == 0:
        return _empty_isochrones()
    D_rev = D.reverse(copy=False)
    max_dist = max(distances)
    dist_map, _ = _multi_source_dijkstra_with_offsets(
        D_rev, valid_sources, cutoff=max_dist
    )
    if not dist_map:
        return _empty_isochrones()

    # Edge D (arah asli) dengan geometri dalam CRS proyeksi lokal.
    edge_records = []
    pending_edges = []
    pending_geoms = []
    for u, v, data in D.edges(data=True):
        geom = data.get("geometry")
        if geom is not None and not getattr(geom, "is_empty", True):
            if graph_crs != working_crs:
                edge_records.append((u, v, None))
                pending_edges.append(len(edge_records) - 1)
                pending_geoms.append(geom)
                continue
            edge_records.append((u, v, geom))
        else:
            edge_records.append((u, v, None))
    if pending_geoms:
        try:
            transformed = gpd.GeoSeries(pending_geoms, crs=graph_crs).to_crs(
                working_crs
            )
            for idx, geom in zip(pending_edges, transformed):
                u, v, _ = edge_records[idx]
                edge_records[idx] = (u, v, geom)
        except Exception as exc:
            logger.debug("Reproyeksi batch geometri edge gagal: %s", exc)
    for idx, (u, v, work_geom) in enumerate(edge_records):
        if work_geom is None or getattr(work_geom, "is_empty", True):
            if u in node_xy and v in node_xy:
                try:
                    work_geom = LineString(
                        [(node_xy[u].x, node_xy[u].y), (node_xy[v].x, node_xy[v].y)]
                    )
                except Exception as exc:
                    logger.debug("Pembuatan LineString fallback gagal: %s", exc)
                    work_geom = None
            edge_records[idx] = (u, v, work_geom)

    rows = []
    for threshold in distances:
        reached = {
            node for node, dist in dist_map.items() if np.isfinite(dist) and dist <= threshold + 1e-9
        }
        if not reached:
            continue
        parts = []
        for node in reached:
            point = node_xy.get(node)
            if point is not None:
                parts.append(point)
        for u, v, geom in edge_records:
            if u in reached and v in reached and geom is not None:
                parts.append(geom)
        if not parts:
            continue
        linework = unary_union(parts)
        if linework is None or linework.is_empty:
            continue
        # buffer(A ∪ B) = buffer(A) ∪ buffer(B): buffer sekali jauh lebih cepat.
        merged = linework.buffer(buffer_m) if buffer_m > 0.0 else linework
        if merged is None or merged.is_empty:
            continue
        tps_count = sum(
            1 for _, _, offset in valid_sources if offset <= threshold + 1e-9
        )
        dist_value = int(threshold) if float(threshold).is_integer() else float(threshold)
        rows.append(
            {"distance_m": dist_value, "tps_count": int(tps_count), "geometry": merged}
        )

    if not rows:
        return _empty_isochrones()
    out = gpd.GeoDataFrame(rows, geometry="geometry", crs=working_crs)
    out = out[["distance_m", "tps_count", "geometry"]].to_crs(4326)
    out["distance_m"] = pd.to_numeric(out["distance_m"])
    out["tps_count"] = out["tps_count"].astype(int)
    return out


def load_bottleneck_frame(in_dir, scenario: str = "S0") -> gpd.GeoDataFrame:
    """Baca sumber bottleneck terbaik dengan fallback yang menjaga konsistensi skenario."""
    scenario = _validate_scenario(scenario)
    in_dir = Path(in_dir)
    candidates = (
        "mc_river_bottleneck.parquet",
        "sim_river_bottleneck.parquet",
        "river_bottleneck.parquet",
    )
    for order, filename in enumerate(candidates):
        path = in_dir / filename
        if not path.exists():
            continue
        try:
            frame = gpd.read_parquet(path)
        except Exception as exc:  # pragma: no cover - file rusak
            logger.warning("Gagal membaca %s: %s", path, exc)
            continue
        result = build_bottleneck_map(frame, scenario)
        if order == 0:
            # MC ada tetapi skenario kosong bukan alasan fallback diam-diam.
            return result
        if not result.empty:
            return result
    return build_bottleneck_map(None, scenario)


def export_all_gis(
    in_dir,
    out_dir=None,
    scenario: str = "S0",
    config_path=None,
    distances_m=None,
    beta: float | None = None,
) -> dict[str, Path]:
    """Ekspor 4 layer GeoJSON dari output pipeline Fase 1–4."""
    scenario = _validate_scenario(scenario)
    in_dir = Path(in_dir)
    if not in_dir.exists():
        raise FileNotFoundError(f"Folder input tidak ditemukan: {in_dir}")
    config_path = _resolve_config_path(in_dir, config_path)
    if out_dir is None:
        out_dir = in_dir / "exports"
    else:
        out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    households = _read_parquet_if_exists(in_dir / "sim_households.parquet")
    if households is None:
        households = _read_parquet_if_exists(in_dir / "households_spatial.parquet")
    risk_map = build_risk_map(households)

    tps = _read_parquet_if_exists(in_dir / "tps.parquet")
    recommended = _read_parquet_if_exists(in_dir / "recommended_tps.parquet")
    recommended_map = build_recommended_tps(tps, recommended, scenario=scenario)
    if len(recommended_map) and "active_in_scenario" in recommended_map.columns:
        active_tps = recommended_map[
            recommended_map["active_in_scenario"].astype(bool)
        ].copy()
    else:
        active_tps = recommended_map.iloc[0:0].copy()

    bottleneck_map = load_bottleneck_frame(in_dir, scenario)

    G = None
    graph_path = in_dir / "road_network.graphml"
    if graph_path.exists():
        try:
            G = ox.io.load_graphml(graph_path)
        except Exception as exc:  # pragma: no cover - graph rusak
            logger.warning("Gagal membaca graph %s: %s", graph_path, exc)
            G = None
    isochrones = compute_tps_isochrones(
        G,
        active_tps,
        distances_m=distances_m,
        beta=beta,
        config_path=config_path,
    )

    outputs = {
        "risk_map": write_geojson(risk_map, out_dir / "risk_map.geojson"),
        "recommended_tps": write_geojson(
            recommended_map, out_dir / "recommended_tps.geojson"
        ),
        "bottleneck_map": write_geojson(
            bottleneck_map, out_dir / "bottleneck_map.geojson"
        ),
        "isochrones": write_geojson(
            isochrones, out_dir / "isochrones.geojson"
        ),
    }
    return outputs
