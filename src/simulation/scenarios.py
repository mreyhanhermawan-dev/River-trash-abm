"""Definisi skenario What-If & optimasi titik TPS (Fase 4)."""
from __future__ import annotations

import copy
import logging
import math
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import Point

from ..spatial.network_analysis import (
    _canonical_node_key,
    _is_missing_node,
    compute_spatial_distances,
)
from ..utils import as_float as _as_float
from .model import resolve_model_version

logger = logging.getLogger(__name__)


RECOMMENDED_TPS_REQUIRED_COLUMNS = [
    "tps_id",
    "capacity_kg",
    "pickup_interval",
    "street_node",
    "snap_distance_m",
    "isolated",
    "is_recommended",
    "hotspot_score",
]


@dataclass
class ScenarioSpec:
    """Spesifikasi satu skenario simulasi (data spasial + parameter)."""

    name: str
    label: str
    description: str
    households_spatial: gpd.GeoDataFrame
    tps: gpd.GeoDataFrame
    river_bottleneck: gpd.GeoDataFrame
    params: dict
    recommended_tps: gpd.GeoDataFrame


def _graph_node_dtype(G):
    """Tipe kolom ``street_node`` yang sesuai dengan node aktual graf ``G``."""
    if G is None:
        return np.dtype("object")
    try:
        nodes = list(G.nodes())
    except Exception as exc:
        logger.debug("Gagal membaca node graf untuk dtype street_node: %s", exc)
        nodes = []
    if not nodes:
        return np.dtype("object")
    try:
        return pd.Series(nodes).dtype
    except Exception as exc:
        logger.debug("Gagal menentukan dtype node graf: %s", exc)
        return np.dtype("object")


def _normalize_metadata_columns(out: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Pastikan kolom metadata TPS eksplisit & tidak bercampur ``None``/bool."""
    string_metadata = (
        "nama_tps",
        "jenis",
        "kecamatan",
        "alamat",
        "kapasitas_asli",
        "timbulan_asli",
    )
    for col in string_metadata:
        if col not in out.columns:
            continue
        series = out[col]
        if pd.api.types.is_string_dtype(series.dtype):
            out[col] = series.fillna("")
        elif series.dtype == object:
            out[col] = series.fillna("").astype("str")
    if "kapasitas_terbaca" in out.columns:
        out["kapasitas_terbaca"] = (
            out["kapasitas_terbaca"].fillna(False).astype(bool)
        )
    return out


def _empty_tps_frame(crs=None, G=None) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
            "street_node": pd.Series(dtype=_graph_node_dtype(G)),
            "snap_distance_m": pd.Series(dtype="float64"),
            "isolated": pd.Series(dtype="bool"),
            "is_recommended": pd.Series(dtype="bool"),
            "hotspot_score": pd.Series(dtype="float64"),
        },
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _ensure_tps_frame(
    tps: gpd.GeoDataFrame | None,
    crs=None,
    G=None,
) -> gpd.GeoDataFrame:
    """Pastikan TPS GeoDataFrame memiliki kolom minimum & CRS yang konsisten."""
    if tps is None:
        return _empty_tps_frame(crs=crs, G=G)

    out = tps.copy()
    if out.crs is None and crs is not None:
        out = out.set_crs(crs)
    if out.geometry.name not in out.columns:
        out = gpd.GeoDataFrame(
            out,
            geometry=gpd.GeoSeries([None] * len(out), crs=out.crs),
            crs=out.crs,
        )
    n = len(out)
    if "tps_id" not in out.columns:
        out["tps_id"] = [f"TPS-{i + 1:02d}" for i in range(n)]
    if "capacity_kg" not in out.columns:
        out["capacity_kg"] = pd.Series(np.full(n, np.nan), index=out.index, dtype="float64")
    if "pickup_interval" not in out.columns:
        out["pickup_interval"] = pd.Series(np.full(n, 2), index=out.index, dtype="int64")
    if "street_node" not in out.columns:
        out["street_node"] = pd.Series(
            [None] * n, index=out.index, dtype=_graph_node_dtype(G)
        )
    elif n == 0 and G is not None:
        out["street_node"] = pd.Series(
            dtype=_graph_node_dtype(G), index=out.index
        )
    if "snap_distance_m" not in out.columns:
        out["snap_distance_m"] = 0.0
    if "isolated" not in out.columns:
        out["isolated"] = False
    if "is_recommended" not in out.columns:
        out["is_recommended"] = False
    else:
        out["is_recommended"] = out["is_recommended"].fillna(False).astype(bool)
    if "hotspot_score" not in out.columns:
        out["hotspot_score"] = np.nan
    out = _normalize_metadata_columns(out)
    return out


def _empty_recommended_tps(crs=None, G=None) -> gpd.GeoDataFrame:
    """GeoDataFrame kosong berkolom lengkap untuk ``recommended_tps``."""
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
            "street_node": pd.Series(dtype=_graph_node_dtype(G)),
            "snap_distance_m": pd.Series(dtype="float64"),
            "isolated": pd.Series(dtype="bool"),
            "is_recommended": pd.Series(dtype="bool"),
            "hotspot_score": pd.Series(dtype="float64"),
        },
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _ensure_recommended_frame(
    rec: gpd.GeoDataFrame | None,
    crs=None,
    G=None,
) -> gpd.GeoDataFrame:
    """Normalisasi ``recommended_tps`` agar selalu punya kolom wajib & CRS."""
    if rec is None:
        return _empty_recommended_tps(crs=crs, G=G)

    out = rec.copy() if isinstance(rec, gpd.GeoDataFrame) else gpd.GeoDataFrame(rec)
    if out.crs is None and crs is not None:
        out = out.set_crs(crs)

    if len(out) == 0:
        base = _empty_recommended_tps(crs=out.crs or crs, G=G)
        try:
            geom_name = out.geometry.name
        except Exception as exc:
            logger.debug("Nama kolom geometri TPS rekomendasi tidak ditemukan: %s", exc)
            geom_name = "geometry"
        # Pertahankan kolom metadata tambahan (bila ada) dengan dtype aslinya.
        for col in out.columns:
            if col in base.columns or col == geom_name:
                continue
            base[col] = pd.Series(dtype=out[col].dtype)
        return base

    for col, default in (
        ("tps_id", ""),
        ("capacity_kg", np.nan),
        ("pickup_interval", 2),
        ("street_node", None),
        ("snap_distance_m", 0.0),
        ("isolated", False),
        ("is_recommended", True),
        ("hotspot_score", np.nan),
    ):
        if col not in out.columns:
            if col == "tps_id":
                out[col] = [f"TPS-NEW-{i + 1:02d}" for i in range(len(out))]
            elif col == "street_node":
                out[col] = pd.Series(
                    [default] * len(out),
                    index=out.index,
                    dtype="object",
                )
            else:
                out[col] = default
    if "is_recommended" in out.columns:
        out["is_recommended"] = out["is_recommended"].fillna(True).astype(bool)
    if "hotspot_score" in out.columns:
        out["hotspot_score"] = pd.to_numeric(
            out["hotspot_score"], errors="coerce"
        ).astype(float)
    if "street_node" in out.columns and len(out) and G is not None:
        node_dtype = _graph_node_dtype(G)
        try:
            out["street_node"] = out["street_node"].astype(node_dtype)
        except (TypeError, ValueError) as exc:
            logger.debug("Gagal konversi street_node ke dtype graf: %s", exc)
    return out


def _hotspot_scores(households: gpd.GeoDataFrame) -> np.ndarray:
    """Skor hotspot aman terhadap ``inf``/``NaN`` (rumus safeguard Fase 4)."""
    if households is None or len(households) == 0:
        return np.zeros(0, dtype=float)

    n = len(households)
    d_tps = (
        pd.to_numeric(households["d_eff_tps"], errors="coerce").to_numpy(dtype=float)
        if "d_eff_tps" in households.columns
        else np.full(n, np.inf)
    )
    d_riv = (
        pd.to_numeric(households["d_eff_sungai"], errors="coerce").to_numpy(dtype=float)
        if "d_eff_sungai" in households.columns
        else np.full(n, np.inf)
    )
    finite_tps = np.isfinite(d_tps)
    finite_riv = np.isfinite(d_riv)

    scores = np.zeros(n, dtype=float)
    # sungai finite & TPS finite -> rasio d_eff_tps / max(d_eff_sungai, 1)
    mask = finite_tps & finite_riv
    scores[mask] = np.maximum(d_tps[mask], 0.0) / np.maximum(d_riv[mask], 1.0)
    # sungai finite & TPS tidak finite -> prioritas tertinggi berbasis dekat sungai
    mask = (~finite_tps) & finite_riv
    scores[mask] = 1e6 / np.maximum(d_riv[mask], 1.0)
    # sungai tidak finite & TPS finite -> berbasis d_eff_tps
    mask = finite_tps & (~finite_riv)
    scores[mask] = np.maximum(d_tps[mask], 0.0)
    # keduanya tidak finite -> 0.0
    scores[~(finite_tps | finite_riv)] = 0.0
    return np.nan_to_num(scores, nan=0.0, posinf=0.0, neginf=0.0)


def _resolve_household_nodes(households: gpd.GeoDataFrame, G) -> list:
    """Resolve ``street_node`` rumah ke node aktual graf (fallback nearest node)."""
    if households is None or len(households) == 0:
        return []
    node_index: dict = {}
    if G is not None:
        for node in G.nodes:
            node_index.setdefault(_canonical_node_key(node), node)

    raw_nodes = (
        households["street_node"].tolist()
        if "street_node" in households.columns
        else [None] * len(households)
    )
    result: list = []
    for i, raw in enumerate(raw_nodes):
        node = None
        if not _is_missing_node(raw):
            node = node_index.get(_canonical_node_key(raw))
            if node is None:
                try:
                    if raw in G:
                        node = raw
                except TypeError as exc:
                    logger.debug("street_node %r tidak dapat dicek pada graf: %s", raw, exc)
                    node = None
        if node is None and G is not None and G.number_of_nodes() > 0:
            geom = households.geometry.iloc[i]
            if geom is not None and not geom.is_empty:
                try:
                    node = ox.distance.nearest_nodes(G, X=float(geom.x), Y=float(geom.y))
                except Exception as exc:
                    logger.debug("nearest_nodes gagal untuk rumah %d: %s", i, exc)
                    node = None
        result.append(node)
    return result


def _node_xy(node, G, fallback_geom=None) -> tuple[float, float, bool]:
    """Ambil koordinat node graf; return (x, y, valid)."""
    if node is not None and G is not None:
        try:
            attrs = G.nodes[node]
            x = attrs.get("x")
            y = attrs.get("y")
            if x is not None and y is not None:
                fx, fy = float(x), float(y)
                if np.isfinite(fx) and np.isfinite(fy):
                    return fx, fy, True
        except (KeyError, TypeError, ValueError) as exc:
            logger.debug("Koordinat node %r tidak valid: %s", node, exc)
    if fallback_geom is not None and not fallback_geom.is_empty:
        try:
            pt = fallback_geom if fallback_geom.geom_type == "Point" else fallback_geom.centroid
            fx, fy = float(pt.x), float(pt.y)
            if np.isfinite(fx) and np.isfinite(fy):
                return fx, fy, True
        except (AttributeError, TypeError, ValueError) as exc:
            logger.debug("Koordinat geometri fallback tidak valid: %s", exc)
    return 0.0, 0.0, False


def _build_new_tps_row(
    tps_combined: gpd.GeoDataFrame,
    geom_col: str,
    *,
    tps_id: str,
    seq_label: int,
    capacity_kg: float,
    pickup_interval: int,
    node,
    hotspot_score: float,
) -> dict:
    """Baris TPS baru dengan nilai eksplisit untuk seluruh kolom (safeguard 8)."""
    string_defaults = {
        "nama_tps": f"TPS Rekomendasi {seq_label:02d}",
        "jenis": "Rekomendasi",
        "kecamatan": "",
        "alamat": "",
        "kapasitas_asli": f"{float(capacity_kg):g} kg",
        "timbulan_asli": "",
    }
    bool_defaults = {
        "isolated": False,
        "is_recommended": True,
        "kapasitas_terbaca": True,
    }
    explicit = {
        "tps_id": tps_id,
        "capacity_kg": float(capacity_kg),
        "pickup_interval": int(pickup_interval),
        "street_node": node,
        "snap_distance_m": 0.0,
        "isolated": False,
        "is_recommended": True,
        "hotspot_score": float(hotspot_score),
    }
    row: dict = {}
    for col in tps_combined.columns:
        if col == geom_col:
            continue
        if col in explicit:
            row[col] = explicit[col]
        elif col in string_defaults:
            row[col] = string_defaults[col]
        elif col in bool_defaults:
            row[col] = bool_defaults[col]
        else:
            dtype = tps_combined[col].dtype
            if pd.api.types.is_bool_dtype(dtype):
                row[col] = False
            elif pd.api.types.is_integer_dtype(dtype):
                row[col] = 0
            elif pd.api.types.is_float_dtype(dtype):
                row[col] = np.nan
            elif pd.api.types.is_string_dtype(dtype):
                row[col] = ""
            else:
                row[col] = ""
    return row


def select_new_tps_locations(
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    river_bottleneck: gpd.GeoDataFrame,
    G,
    n_new: int = 2,
    capacity_kg: float = 1000.0,
    pickup_interval: int = 2,
    beta: float = 5.0,
    isolated_factor: float = 1.3,
    min_distance_m: float = 100.0,
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Tambah ``n_new`` TPS secara greedy iteratif di hotspot rasio jarak.

    Setiap iterasi memilih rumah dengan skor ``d_eff_tps / d_eff_sungai``
    tertinggi (dengan safeguard ``inf``/nol), menempatkan TPS baru di node
    jalan terdekat, lalu menghitung ulang ``compute_spatial_distances`` agar
    ``d_eff_tps`` dan ``nearest_tps_id`` terbarui. Node yang sudah dipakai TPS
    tidak dipilih lagi kecuali seluruh node sudah terpakai. Bila
    ``min_distance_m > 0``, TPS baru dijaga berjarak minimum dari TPS baru
    sebelumnya (fallback ke kandidat belum terpakai bila tidak ada yang lolos).
    """
    base_crs = (
        getattr(tps, "crs", None)
        or getattr(households_spatial, "crs", None)
        or (G.graph.get("crs") if G is not None else None)
    )
    tps_combined = _ensure_tps_frame(tps, crs=base_crs, G=G)
    if tps_combined.crs is None and base_crs is not None:
        tps_combined = tps_combined.set_crs(base_crs)
    households_updated = (
        households_spatial.copy().reset_index(drop=True)
        if households_spatial is not None
        else gpd.GeoDataFrame(
            {"building_id": pd.Series(dtype="str")},
            geometry=gpd.GeoSeries([], crs=base_crs),
            crs=base_crs,
        )
    )
    if tps_combined.crs is None and households_updated.crs is not None:
        tps_combined = tps_combined.set_crs(households_updated.crs)

    n_new = max(0, int(n_new))
    min_distance_m = max(0.0, _as_float(min_distance_m, 0.0))
    if n_new == 0 or households_updated.empty or G is None or G.number_of_nodes() == 0:
        return tps_combined, households_updated

    # Kolom penanda rekomendasi untuk TPS eksisting & baru.
    if "is_recommended" not in tps_combined.columns:
        tps_combined["is_recommended"] = False
    if "hotspot_score" not in tps_combined.columns:
        tps_combined["hotspot_score"] = np.nan

    node_index = {_canonical_node_key(node): node for node in G.nodes}
    used_nodes: set = set()
    if "street_node" in tps_combined.columns:
        for raw in tps_combined["street_node"].tolist():
            if not _is_missing_node(raw):
                key = _canonical_node_key(raw)
                if key in node_index:
                    used_nodes.add(key)
    existing_ids = set(tps_combined["tps_id"].astype(str).tolist())

    hh_nodes = _resolve_household_nodes(households_updated, G)
    next_seq = 1
    geom_col = tps_combined.geometry.name
    tps_crs = tps_combined.crs
    new_tps_xy: list[tuple[float, float]] = []
    used_fallback_idx: set[int] = set()

    def _hh_geom(idx: int):
        try:
            return households_updated.geometry.iloc[idx]
        except (IndexError, AttributeError) as exc:
            logger.debug("Geometri rumah index %d tidak tersedia: %s", idx, exc)
            return None

    def _hh_xy(idx: int) -> tuple[float, float, bool]:
        # Node yang tidak ada di G.nodes -> fallback ke koordinat geometri rumah.
        return _node_xy(hh_nodes[idx], G, _hh_geom(idx))

    for _ in range(n_new):
        scores = _hotspot_scores(households_updated)
        if len(scores) == 0:
            break

        # Kandidat: node belum dipakai TPS; fallback ke semua node bila habis;
        # terakhir fallback ke geometri rumah bila street_node tak ditemukan.
        candidate_idx = [
            i
            for i, node in enumerate(hh_nodes)
            if node is not None
            and _canonical_node_key(node) not in used_nodes
            and _hh_xy(i)[2]
        ]
        if not candidate_idx:
            candidate_idx = [
                i
                for i, node in enumerate(hh_nodes)
                if node is not None and _hh_xy(i)[2]
            ]
        if not candidate_idx:
            candidate_idx = [
                i
                for i, node in enumerate(hh_nodes)
                if i not in used_fallback_idx and _hh_xy(i)[2]
            ]
        if not candidate_idx:
            break

        if min_distance_m > 0.0 and new_tps_xy:
            filtered_idx = []
            for i in candidate_idx:
                xi, yi, valid_i = _hh_xy(i)
                if not valid_i:
                    continue
                if all(
                    math.hypot(xi - px, yi - py) >= min_distance_m
                    for px, py in new_tps_xy
                ):
                    filtered_idx.append(i)
            if filtered_idx:
                candidate_idx = filtered_idx
            # Jika seluruh kandidat terlalu dekat, fallback ke kandidat
            # belum-terpakai semula agar skenario tetap bisa dibangun.

        best_idx = None
        best_score = -float("inf")
        best_key = ""
        for i in candidate_idx:
            sc = float(scores[i]) if np.isfinite(scores[i]) else 0.0
            bid = str(households_updated.iloc[i].get("building_id", i))
            if (
                best_idx is None
                or sc > best_score
                or (sc == best_score and bid < best_key)
            ):
                best_idx = i
                best_score = sc
                best_key = bid

        if best_idx is None:
            break
        node = hh_nodes[best_idx]
        node_key = _canonical_node_key(node) if node is not None else None
        x_node, y_node, valid = _hh_xy(best_idx)
        if not valid:
            break

        while f"TPS-NEW-{next_seq:02d}" in existing_ids:
            next_seq += 1
        new_id = f"TPS-NEW-{next_seq:02d}"
        seq_label = next_seq
        next_seq += 1
        existing_ids.add(new_id)

        new_row = _build_new_tps_row(
            tps_combined,
            geom_col,
            tps_id=new_id,
            seq_label=seq_label,
            capacity_kg=capacity_kg,
            pickup_interval=pickup_interval,
            node=node,
            hotspot_score=float(best_score),
        )
        new_data = {
            col: [new_row[col]]
            for col in tps_combined.columns
            if col != geom_col
        }
        new_tps = gpd.GeoDataFrame(
            new_data,
            geometry=gpd.GeoSeries([Point(x_node, y_node)], crs=tps_crs),
            crs=tps_crs,
        )
        if geom_col != "geometry":
            new_tps = new_tps.rename_geometry(geom_col)
        new_tps = new_tps[tps_combined.columns.tolist()]
        for col in tps_combined.columns:
            if col == geom_col:
                continue
            try:
                new_tps[col] = new_tps[col].astype(tps_combined[col].dtype)
            except (TypeError, ValueError) as exc:
                logger.debug(
                    "Gagal menyesuaikan dtype kolom TPS baru %r: %s", col, exc
                )
        tps_combined = gpd.GeoDataFrame(
            pd.concat([tps_combined, new_tps], ignore_index=True),
            geometry=geom_col,
            crs=tps_crs,
        )
        if node_key is not None:
            used_nodes.add(node_key)
        else:
            used_fallback_idx.add(best_idx)
        new_tps_xy.append((x_node, y_node))

        # Perbarui jarak & TPS terdekat di atas graf jalan.
        households_updated = compute_spatial_distances(
            households_updated,
            tps_combined,
            river_bottleneck,
            G,
            beta=beta,
            isolated_factor=isolated_factor,
        )

    return tps_combined, households_updated


def _set_pickup_interval(tps: gpd.GeoDataFrame, interval: int) -> gpd.GeoDataFrame:
    out = tps.copy()
    if "pickup_interval" not in out.columns:
        out["pickup_interval"] = int(interval)
    else:
        out["pickup_interval"] = int(interval)
    return out


def build_scenarios(
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    river_bottleneck: gpd.GeoDataFrame,
    G,
    params: dict,
    zone_type: str = "dense",
    n_new_tps: int | None = None,
    new_tps_capacity_kg: float | None = None,
    s2_pickup_interval: int | None = None,
    s3_attitude_boost: float | None = None,
    min_distance_m: float | None = None,
) -> dict[str, ScenarioSpec]:
    """Bangun 4 skenario standar S0 (Baseline) sampai S3 (Kombinasi + Edukasi)."""
    base_params = copy.deepcopy(params) if isinstance(params, dict) else {}
    scenarios_cfg = base_params.get("scenarios", {})
    if not isinstance(scenarios_cfg, dict):
        scenarios_cfg = {}
    simulation_cfg = base_params.get("simulation", {})
    if not isinstance(simulation_cfg, dict):
        simulation_cfg = {}
    topography_cfg = base_params.get("topography", {})
    if not isinstance(topography_cfg, dict):
        topography_cfg = {}
    spatial_cfg = base_params.get("spatial", {})
    if not isinstance(spatial_cfg, dict):
        spatial_cfg = {}

    n_new = int(
        n_new_tps
        if n_new_tps is not None
        else scenarios_cfg.get("s1_new_tps_count", 2)
    )
    n_new = max(0, n_new)
    capacity_kg = float(
        new_tps_capacity_kg
        if new_tps_capacity_kg is not None
        else scenarios_cfg.get(
            "s1_new_tps_capacity_kg",
            simulation_cfg.get("default_tps_capacity_kg", 1000.0),
        )
    )
    default_pickup = int(simulation_cfg.get("default_pickup_interval_days", 2))
    pickup_interval_s2 = int(
        s2_pickup_interval
        if s2_pickup_interval is not None
        else scenarios_cfg.get("s2_pickup_interval_days", 1)
    )
    attitude_boost = float(
        s3_attitude_boost
        if s3_attitude_boost is not None
        else scenarios_cfg.get("s3_attitude_boost", 0.15)
    )
    min_tps_distance = max(
        0.0,
        _as_float(
            min_distance_m
            if min_distance_m is not None
            else scenarios_cfg.get("s1_min_distance_m", 100.0),
            100.0,
        ),
    )
    beta = float(topography_cfg.get("uphill_penalty_beta", 5.0))
    isolated_factor = float(spatial_cfg.get("isolated_euclidean_factor", 1.3))

    base_crs = (
        getattr(households_spatial, "crs", None)
        or getattr(tps, "crs", None)
        or getattr(river_bottleneck, "crs", None)
    )
    base_households = (
        households_spatial.copy()
        if households_spatial is not None
        else gpd.GeoDataFrame(
            {"building_id": pd.Series(dtype="str")},
            geometry=gpd.GeoSeries([], crs=base_crs),
            crs=base_crs,
        )
    )
    base_tps = _ensure_tps_frame(tps, crs=base_crs, G=G)
    base_river = (
        river_bottleneck.copy()
        if river_bottleneck is not None
        else gpd.GeoDataFrame(
            {"segment_id": pd.Series(dtype="str")},
            geometry=gpd.GeoSeries([], crs=base_crs),
            crs=base_crs,
        )
    )

    # --- S0: Baseline ---
    tps_s0 = base_tps.copy()
    s0 = ScenarioSpec(
        name="S0",
        label="Baseline",
        description="Data dan parameter eksisting tanpa perubahan.",
        households_spatial=base_households.copy(),
        tps=tps_s0,
        river_bottleneck=base_river.copy(),
        params=copy.deepcopy(base_params),
        recommended_tps=_ensure_recommended_frame(
            tps_s0.iloc[0:0].copy(), crs=base_crs, G=G
        ),
    )

    # --- S1: Tambah TPS greedy iteratif ---
    tps_s1, hh_s1 = select_new_tps_locations(
        base_households.copy(),
        base_tps.copy(),
        base_river.copy(),
        G,
        n_new=n_new,
        capacity_kg=capacity_kg,
        pickup_interval=default_pickup,
        beta=beta,
        isolated_factor=isolated_factor,
        min_distance_m=min_tps_distance,
    )
    recommended_s1 = (
        _ensure_recommended_frame(
            tps_s1[tps_s1["is_recommended"].fillna(False).astype(bool)]
            .copy()
            .reset_index(drop=True),
            crs=base_crs,
            G=G,
        )
        if "is_recommended" in tps_s1.columns
        else _ensure_recommended_frame(tps_s1.iloc[0:0].copy(), crs=base_crs, G=G)
    )
    s1 = ScenarioSpec(
        name="S1",
        label="Tambah TPS",
        description=(
            f"Penambahan {n_new} TPS baru secara greedy iteratif di hotspot "
            f"d_eff_tps/d_eff_sungai (kapasitas {capacity_kg:g} kg, "
            f"jarak minimum {min_tps_distance:g} m)."
        ),
        households_spatial=hh_s1.copy(),
        tps=tps_s1.copy(),
        river_bottleneck=base_river.copy(),
        params=copy.deepcopy(base_params),
        recommended_tps=recommended_s1.copy(),
    )

    # --- S2: Percepat angkut ---
    tps_s2 = _set_pickup_interval(base_tps, pickup_interval_s2)
    s2 = ScenarioSpec(
        name="S2",
        label="Percepat Angkut",
        description=(
            f"Pickup interval seluruh TPS menjadi {pickup_interval_s2} hari."
        ),
        households_spatial=base_households.copy(),
        tps=tps_s2,
        river_bottleneck=base_river.copy(),
        params=copy.deepcopy(base_params),
        recommended_tps=_ensure_recommended_frame(
            tps_s2.iloc[0:0].copy(), crs=base_crs, G=G
        ),
    )

    # --- S3: Kombinasi S1 + S2 + Edukasi ---
    tps_s3 = _set_pickup_interval(tps_s1, pickup_interval_s2)
    params_s3 = copy.deepcopy(base_params)
    attitude_cfg = params_s3.get("attitude_by_zone")
    if not isinstance(attitude_cfg, dict):
        attitude_cfg = {}
        params_s3["attitude_by_zone"] = attitude_cfg
    zone_cfg = attitude_cfg.get(zone_type)
    if not isinstance(zone_cfg, dict):
        # Samakan fallback dengan model (profil dense) agar boost selalu aktif.
        fallback_profile = attitude_cfg.get("dense")
        zone_cfg = (
            copy.deepcopy(fallback_profile)
            if isinstance(fallback_profile, dict)
            else {}
        )
        attitude_cfg.setdefault(zone_type, zone_cfg)
    default_mean = 0.45 if zone_type == "dense" else 0.65
    current_mean = _as_float(
        zone_cfg.get("mean", default_mean),
        default_mean,
    )
    zone_cfg["mean"] = float(min(1.0, current_mean + attitude_boost))

    s3 = ScenarioSpec(
        name="S3",
        label="Kombinasi + Edukasi",
        description=(
            f"S1 + S2 + kenaikan attitude mean zona '{zone_type}' sebesar "
            f"+{attitude_boost:g} (diklip maksimum 1.0)."
        ),
        households_spatial=hh_s1.copy(),
        tps=tps_s3.copy(),
        river_bottleneck=base_river.copy(),
        params=params_s3,
        recommended_tps=_ensure_recommended_frame(
            recommended_s1.copy(), crs=base_crs, G=G
        ),
    )

    scenarios = {"S0": s0, "S1": s1, "S2": s2, "S3": s3}

    # Skenario S4-S7 hanya untuk jalur v2.3 (PRD v2.3 §8.1); jalur legacy v1.5
    # tetap mengembalikan S0-S3 agar backward-compatible.
    if resolve_model_version(base_params) != "v2.3":
        return scenarios

    def _params_with_door_for(source_params: dict, coverage: float | None) -> dict:
        out = copy.deepcopy(source_params)
        if coverage is not None:
            zp = out.setdefault("zone_profiles", {})
            if not isinstance(zp, dict):
                zp = {}
                out["zone_profiles"] = zp
            prof = zp.setdefault(zone_type, {})
            if not isinstance(prof, dict):
                prof = {}
                zp[zone_type] = prof
            prof["door_to_door_coverage"] = float(coverage)
            out["door_to_door_coverage"] = float(coverage)
        return out

    def _params_with_rain(rain_mode: str, trash_rack: float | None) -> dict:
        out = copy.deepcopy(base_params)
        rain_cfg = out.setdefault("rain", {})
        if not isinstance(rain_cfg, dict):
            rain_cfg = {}
            out["rain"] = rain_cfg
        rain_cfg["mode"] = str(rain_mode)
        out["rain_mode"] = str(rain_mode)
        if trash_rack is not None:
            rain_cfg["trash_rack_efficiency"] = float(trash_rack)
        return out

    empty_rec = _ensure_recommended_frame(
        base_tps.iloc[0:0].copy(), crs=base_crs, G=G
    )

    # S4: perluasan gerobak saja, kering, tanpa trash rack.
    params_s4 = _params_with_rain("off", 0.0)
    params_s4 = _params_with_door_for(params_s4, 1.0)
    s4 = ScenarioSpec(
        name="S4",
        label="Perluasan Gerobak",
        description=(
            "Cakupan layanan gerobak door-to-door 100%, baseline kering, "
            "tanpa trash rack."
        ),
        households_spatial=base_households.copy(),
        tps=base_tps.copy(),
        river_bottleneck=base_river.copy(),
        params=params_s4,
        recommended_tps=_ensure_recommended_frame(empty_rec.copy(), crs=base_crs, G=G),
    )

    # S5: baseline + hujan stokastik.
    params_s5 = _params_with_rain("stochastic", 0.0)
    s5 = ScenarioSpec(
        name="S5",
        label="Baseline + Hujan",
        description="Baseline kering diganti hujan stokastik tanpa trash rack.",
        households_spatial=base_households.copy(),
        tps=base_tps.copy(),
        river_bottleneck=base_river.copy(),
        params=params_s5,
        recommended_tps=_ensure_recommended_frame(empty_rec.copy(), crs=base_crs, G=G),
    )

    # S6: baseline + hujan + trash rack 0.75.
    params_s6 = _params_with_rain("stochastic", 0.75)
    s6 = ScenarioSpec(
        name="S6",
        label="Baseline + Hujan + Trash Rack",
        description=(
            "Baseline dengan hujan stokastik dan trash rack efficiency 0.75."
        ),
        households_spatial=base_households.copy(),
        tps=base_tps.copy(),
        river_bottleneck=base_river.copy(),
        params=params_s6,
        recommended_tps=_ensure_recommended_frame(empty_rec.copy(), crs=base_crs, G=G),
    )

    # S7: gerobak + trash rack + hujan.
    params_s7 = _params_with_rain("stochastic", 0.75)
    params_s7 = _params_with_door_for(params_s7, 1.0)
    s7 = ScenarioSpec(
        name="S7",
        label="Gerobak + Trash Rack + Hujan",
        description=(
            "Cakupan gerobak door-to-door 100%, hujan stokastik, dan trash "
            "rack efficiency 0.75."
        ),
        households_spatial=base_households.copy(),
        tps=base_tps.copy(),
        river_bottleneck=base_river.copy(),
        params=params_s7,
        recommended_tps=_ensure_recommended_frame(empty_rec.copy(), crs=base_crs, G=G),
    )

    scenarios.update({"S4": s4, "S5": s5, "S6": s6, "S7": s7})
    return scenarios
