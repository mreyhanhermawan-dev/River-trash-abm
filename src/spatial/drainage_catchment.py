"""Catchment drainase -> segmen sungai (proksi, PRD v2.3 §5.4).

`catchment_source`:
- "dem_elevation_proxy": ada DEM dan elevasi titik > elevasi sungai (proksi beda elevasi).
- "road_flat_proxy": tanpa DEM atau area datar (proksi jarak jaringan).
- "unconnected": tanpa sungai atau jarak > max_catchment_m.

Semua nilai adalah PROKSI jarak jaringan & beda elevasi — bukan bukti
konektivitas hidrolis gorong-gorong nyata.
"""
from __future__ import annotations

import logging

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd

from ..utils import as_bool as _as_bool, as_float as _as_float
from .network_analysis import (
    _is_missing_node,
    _multi_source_dijkstra_with_offsets,
    _resolve_node_map,
    _lookup_node,
    _to_effective_digraph,
)

logger = logging.getLogger(__name__)

CATCHMENT_SOURCES = ("dem_elevation_proxy", "road_flat_proxy", "unconnected")


def _empty_result(n: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "target_river_segment_id": pd.Series([None] * n, dtype="object"),
            "catchment_source": pd.Series(["unconnected"] * n, dtype="object"),
            "drain_slope_proxy": pd.Series([0.0] * n, dtype="float64"),
        }
    )


def map_drainage_catchment(
    G,
    points_gdf: gpd.GeoDataFrame,
    rivers_gdf: gpd.GeoDataFrame,
    has_dem: bool = False,
    max_catchment_m: float = 500.0,
    isolated_factor: float = 1.3,
    beta: float = 5.0,
) -> pd.DataFrame:
    """Petakan tiap titik (rumah/TPS) ke segmen sungai target (proksi <= max_catchment_m).

    Mengembalikan DataFrame sejajar `points_gdf` dengan kolom:
    `target_river_segment_id`, `catchment_source`, `drain_slope_proxy`.
    """
    points = points_gdf.reset_index(drop=True) if points_gdf is not None else None
    n = len(points) if points is not None else 0
    if n == 0:
        return _empty_result(0)

    rivers = rivers_gdf
    if rivers is not None and not rivers.empty:
        rivers = rivers.copy()
        if "water_type" in rivers.columns:
            wt = rivers["water_type"].fillna("").astype(str).str.lower()
            rivers = rivers[wt != "water"]
        geom = rivers.geometry
        valid = geom.notna() & ~geom.is_empty & (geom.length > 0)
        rivers = rivers[valid]
    if rivers is None or rivers.empty:
        logger.info("Tidak ada segmen sungai aliran -> semua titik unconnected")
        return _empty_result(n)

    # --- jarak jaringan titik -> segmen sungai (multi-source dari sungai) ---
    D = _to_effective_digraph(G, beta)
    graph_empty = D.number_of_nodes() == 0
    G_rev = D.reverse(copy=False) if not graph_empty else None

    mid = rivers.geometry.interpolate(0.5, normalized=True)
    graph_crs = G.graph.get("crs") if not graph_empty else None
    if graph_crs is not None and mid.crs is not None and mid.crs != graph_crs:
        mid = mid.to_crs(graph_crs)

    dist_map: dict = {}
    seg_by_node: dict = {}
    if not graph_empty and not mid.empty:
        nodes, dists = ox.distance.nearest_nodes(
            G, X=mid.geometry.x.to_numpy(), Y=mid.geometry.y.to_numpy(), return_dist=True
        )
        sources = []
        for (_, row), node, snap in zip(rivers.iterrows(), nodes, dists):
            seg_id = row.get("segment_id")
            if _is_missing_node(seg_id):
                seg_id = row.get("river_id", "")
            sources.append((node, str(seg_id), _as_float(snap, 0.0)))
        dist_map, seg_by_node = _multi_source_dijkstra_with_offsets(G_rev, sources)

    # resolusi node titik
    pt_nodes = [None] * n
    if "street_node" in points.columns:
        pmap = _resolve_node_map(points["street_node"].tolist(), G)
        pt_nodes = [_lookup_node(v, pmap) for v in points["street_node"].tolist()]

    iso = (
        points["isolated"].map(_as_bool).to_numpy()
        if "isolated" in points.columns
        else np.zeros(n, dtype=bool)
    )
    snaps = (
        pd.to_numeric(points.get("snap_distance_m", pd.Series(np.zeros(n))), errors="coerce")
        .fillna(0.0)
        .to_numpy()
        if n
        else np.zeros(0)
    )

    target_ids: list = [None] * n
    sources_out: list = ["unconnected"] * n
    slopes: list = [0.0] * n

    elev_field = "elevation"
    node_elev: dict = {}
    if has_dem and not graph_empty:
        node_elev = {
            n_: _as_float(d.get(elev_field, 0.0), 0.0) for n_, d in G.nodes(data=True)
        }

    river_geoms = list(rivers.geometry)

    for i in range(n):
        node = pt_nodes[i]
        if node is None or node not in dist_map:
            # fallback Euclidean * isolated_factor ke segmen sungai terdekat
            pt = points.geometry.iloc[i]
            if not river_geoms:
                continue
            dmin, seg_min = float("inf"), None
            for (_, row), geom2 in zip(rivers.iterrows(), river_geoms):
                d = float(pt.distance(geom2))
                if d < dmin:
                    dmin = d
                    seg_id = row.get("segment_id")
                    seg_min = None if _is_missing_node(seg_id) else str(seg_id)
            eff = dmin * (isolated_factor if iso[i] else 1.0)
            if not np.isfinite(eff) or eff > max_catchment_m:
                continue
            target_ids[i] = seg_min
            sources_out[i] = "road_flat_proxy"
            continue

        d_net = float(dist_map[node])
        d_net += float(snaps[i]) * (isolated_factor if iso[i] else 1.0)
        if d_net > max_catchment_m:
            continue
        seg = seg_by_node.get(node)
        target_ids[i] = seg
        if has_dem and node_elev:
            # elevasi node titik vs node segmen sungai (proksi beda elevasi)
            elev_pt = node_elev.get(node, 0.0)
            elev_riv = node_elev.get(_node_of_segment(seg, G, rivers), None)
            if elev_riv is None:
                elev_riv = _segment_mean_elevation(seg, rivers)
            if elev_pt > elev_riv:
                slopes[i] = max(0.0, (elev_pt - elev_riv) / max(d_net, 1.0))
                sources_out[i] = "dem_elevation_proxy"
            else:
                sources_out[i] = "road_flat_proxy"
        else:
            sources_out[i] = "road_flat_proxy"

    return pd.DataFrame(
        {
            "target_river_segment_id": pd.Series(target_ids, dtype="object"),
            "catchment_source": pd.Series(sources_out, dtype="object"),
            "drain_slope_proxy": pd.Series(slopes, dtype="float64"),
        }
    )


def _node_of_segment(seg_id, G, rivers_gdf):
    """Node graf terdekat ke centroid segmen sungai (untuk perbandingan elevasi)."""
    if seg_id is None:
        return None
    rows = rivers_gdf[rivers_gdf.get("segment_id", pd.Series(dtype="object")).astype(str) == str(seg_id)]
    if rows.empty:
        return None
    geom = rows.geometry.iloc[0]
    pt = geom.interpolate(0.5, normalized=True)
    try:
        node = ox.distance.nearest_nodes(G, X=[pt.x], Y=[pt.y])
        return node[0] if isinstance(node, (list, np.ndarray)) else node
    except Exception as exc:
        logger.debug("nearest_nodes untuk segmen %r gagal: %s", seg_id, exc)
        return None


def _segment_mean_elevation(seg_id, rivers_gdf):
    if seg_id is None:
        return 0.0
    col = "elev_up"
    if col not in rivers_gdf.columns:
        return 0.0
    rows = rivers_gdf[rivers_gdf.get("segment_id", pd.Series(dtype="object")).astype(str) == str(seg_id)]
    if rows.empty:
        return 0.0
    vals = pd.to_numeric(rows[col], errors="coerce").fillna(0.0)
    return float(vals.mean())
