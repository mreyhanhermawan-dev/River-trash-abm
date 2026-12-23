"""Hitung d_eff_tps & d_eff_sungai (slope-weighted Dijkstra)."""
from __future__ import annotations

import ast
import heapq
import logging
import math

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd

logger = logging.getLogger(__name__)


def _as_bool(value) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return str(value).strip().lower() in ("true", "1", "yes")


def _as_float(value, default: float = 0.0) -> float:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return default
    return val if np.isfinite(val) else default


def _is_missing_node(value) -> bool:
    if value is None:
        return True
    if isinstance(value, (float, np.floating)):
        return bool(np.isnan(value))
    return False


def _canonical_node_key(node):
    """Kunci node yang stabil untuk int/np.int, float, tuple, list, atau string GraphML."""
    if isinstance(node, np.generic):
        node = node.item()
    if isinstance(node, str):
        s = node.strip()
        try:
            parsed = ast.literal_eval(s)
        except (ValueError, SyntaxError):
            return s
        if isinstance(parsed, (tuple, list)):
            return tuple(_canonical_node_key(x) for x in parsed)
        if isinstance(parsed, (int, float, str)):
            return _canonical_node_key(parsed)
        return s
    if isinstance(node, (tuple, list)):
        return tuple(_canonical_node_key(x) for x in node)
    if isinstance(node, float):
        if math.isnan(node):
            return ("__nan__",)
        return round(node, 7)
    return node


def _resolve_node_map(nodes, G) -> dict:
    """Map kunci kanonik node input -> node aktual di G (atau None bila tidak ada)."""
    index: dict = {}
    for n in G.nodes:
        index.setdefault(_canonical_node_key(n), n)

    resolved: dict = {}
    for raw in nodes:
        if _is_missing_node(raw):
            resolved[_canonical_node_key(raw) if raw is not None else None] = None
            continue
        key = _canonical_node_key(raw)
        node = None
        try:
            if raw in G:
                node = raw
        except TypeError:
            pass
        if node is None:
            node = index.get(key)
        resolved[key] = node
    return resolved


def _lookup_node(raw, node_map: dict):
    if _is_missing_node(raw):
        return None
    return node_map.get(_canonical_node_key(raw))


def add_effective_length(G, beta: float = 5.0):
    """Tambah atribut edge `effective_length` dengan penalti tanjakan."""
    for _, _, data in G.edges(data=True):
        grade = _as_float(data.get("grade", 0.0), 0.0)
        length = _as_float(data.get("length", 0.0), 0.0)
        if length < 0.0:
            length = 0.0
        data["effective_length"] = length * (1.0 + float(beta) * max(0.0, grade))
    return G


def _effective_length_of(data, beta: float = 5.0) -> float:
    grade = _as_float(data.get("grade", 0.0), 0.0)
    length = _as_float(data.get("length", 0.0), 0.0)
    if length < 0.0:
        length = 0.0
    return length * (1.0 + float(beta) * max(0.0, grade))


def _to_effective_digraph(G, beta: float = 5.0) -> nx.DiGraph:
    """Bangun DiGraph ringan tanpa memutasi ``G``.

    Edge paralel (u, v) memakai ``effective_length`` minimum. Graf undirected
    diperlakukan sebagai dua arah agar Dijkstra terbalik tetap benar.
    """
    D = nx.DiGraph()
    D.add_nodes_from(G.nodes(data=True))

    def _add(u, v, data):
        w = _effective_length_of(data, beta)
        if w < 0.0:
            return
        candidate = {"effective_length": w}
        if "geometry" in data:
            candidate["geometry"] = data["geometry"]
        if D.has_edge(u, v):
            if w < D[u][v]["effective_length"]:
                D[u][v].update(candidate)
        else:
            D.add_edge(u, v, **candidate)

    if G.is_directed():
        for u, v, data in G.edges(data=True):
            _add(u, v, data)
    else:
        for u, v, data in G.edges(data=True):
            _add(u, v, data)
            _add(v, u, data)
    return D


def _multi_source_dijkstra_with_offsets(
    G_rev,
    sources,
    weight: str = "effective_length",
    cutoff: float | None = None,
):
    """Multi-source Dijkstra dengan offset awal; return (dist_map, source_map).

    Jika ``cutoff`` diberikan, node dengan jarak > cutoff tidak dikembalikan.
    """
    max_dist = float("inf")
    if cutoff is not None:
        try:
            max_dist = float(cutoff)
        except (TypeError, ValueError):
            max_dist = float("inf")
        if math.isnan(max_dist):
            max_dist = float("inf")
        if max_dist < 0.0:
            return {}, {}

    dist_map: dict = {}
    source_map: dict = {}
    heap: list = []
    counter = 0
    for node, source_id, offset in sources:
        if _is_missing_node(node) or node not in G_rev:
            continue
        off = _as_float(offset, float("nan"))
        if not np.isfinite(off) or off > max_dist:
            continue
        if off < dist_map.get(node, float("inf")):
            dist_map[node] = off
            source_map[node] = source_id
            heapq.heappush(heap, (off, counter, node, source_id))
            counter += 1

    while heap:
        d, _, u, src = heapq.heappop(heap)
        if d > dist_map.get(u, float("inf")):
            continue
        if d > max_dist:
            break
        for _, v, data in G_rev.edges(u, data=True):
            w = _as_float(data.get(weight, 0.0), 0.0)
            if w < 0.0:
                continue
            nd = d + w
            if nd > max_dist + 1e-9:
                continue
            if nd < dist_map.get(v, float("inf")):
                dist_map[v] = nd
                source_map[v] = src
                heapq.heappush(heap, (nd, counter, v, src))
                counter += 1
    return dist_map, source_map


def _point_offset(row, isolated_factor: float = 1.3) -> float:
    """Offset snap titik; titik isolated dikali isolated_factor."""
    snap = _as_float(row.get("snap_distance_m", 0.0), 0.0)
    if _as_bool(row.get("isolated", False)):
        return snap * float(isolated_factor)
    return snap


def _empty_distances(g: gpd.GeoDataFrame, col_dist: str, col_id: str) -> gpd.GeoDataFrame:
    g[col_dist] = pd.Series([float("inf")] * len(g), index=g.index, dtype="float64")
    g[col_id] = pd.Series([None] * len(g), index=g.index, dtype="object")
    return g


def _distance_columns(g, hh_nodes, dist_map, source_map, col_dist, col_id, isolated_factor):
    d_vals, id_vals = [], []
    for i, (_, row) in enumerate(g.iterrows()):
        node = hh_nodes[i]
        if node is None or node not in dist_map:
            d_vals.append(float("inf"))
            id_vals.append(None)
        else:
            d_vals.append(float(dist_map[node]) + _point_offset(row, isolated_factor))
            id_vals.append(source_map[node])
    g[col_dist] = np.asarray(d_vals, dtype=float)
    g[col_id] = pd.Series(id_vals, index=g.index, dtype="object")
    return g


def compute_spatial_distances(
    households: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    rivers: gpd.GeoDataFrame,
    G,
    beta: float = 5.0,
    isolated_factor: float = 1.3,
) -> gpd.GeoDataFrame:
    """Tambah `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`."""
    g = households.copy().reset_index(drop=True)
    D = _to_effective_digraph(G, beta)

    if "isolated" in g.columns:
        n_iso = int(g["isolated"].map(_as_bool).sum())
        if n_iso:
            logger.warning("%d/%d rumah isolated=True -> offset Euclidean x%.1f", n_iso, len(g), isolated_factor)
    if tps is not None and not tps.empty and "isolated" in tps.columns:
        n_iso_tps = int(tps["isolated"].map(_as_bool).sum())
        if n_iso_tps:
            logger.warning("%d/%d TPS isolated=True -> offset Euclidean x%.1f", n_iso_tps, len(tps), isolated_factor)

    # Resolusi node (int/str/tuple GraphML) untuk rumah & TPS.
    hh_nodes = []
    if "street_node" in g.columns and len(g):
        hh_map = _resolve_node_map(g["street_node"].tolist(), G)
        hh_nodes = [_lookup_node(v, hh_map) for v in g["street_node"].tolist()]
        n_bad_hh = sum(1 for v, resolved in zip(g["street_node"], hh_nodes) if not _is_missing_node(v) and resolved is None)
        if n_bad_hh:
            logger.warning("%d rumah memiliki street_node yang tidak ditemukan di graf", n_bad_hh)
    else:
        hh_nodes = [None] * len(g)

    graph_empty = D.number_of_nodes() == 0
    if graph_empty:
        logger.warning("Graf jalan kosong -> semua jarak jaringan menjadi inf")
    G_rev = D.reverse(copy=False) if not graph_empty else None

    # --- Jarak ke TPS ---
    tps_dist_map: dict = {}
    tps_source_map: dict = {}
    if tps is None or tps.empty:
        logger.warning("TPS kosong -> d_eff_tps = inf")
    elif not graph_empty:
        tps_map = _resolve_node_map(tps["street_node"].tolist(), G) if "street_node" in tps.columns else {}
        tps_sources = []
        n_bad_tps = 0
        for _, row in tps.iterrows():
            raw_node = row.get("street_node")
            node = _lookup_node(raw_node, tps_map) if "street_node" in tps.columns else None
            if node is None:
                if not _is_missing_node(raw_node):
                    n_bad_tps += 1
                continue
            tps_sources.append((node, str(row.get("tps_id", "")), _point_offset(row, isolated_factor)))
        if n_bad_tps:
            logger.warning("%d TPS memiliki street_node yang tidak ditemukan di graf", n_bad_tps)
        tps_dist_map, tps_source_map = _multi_source_dijkstra_with_offsets(G_rev, tps_sources)

    if not tps_dist_map:
        g = _empty_distances(g, "d_eff_tps", "nearest_tps_id")
    else:
        g = _distance_columns(
            g, hh_nodes, tps_dist_map, tps_source_map, "d_eff_tps", "nearest_tps_id", isolated_factor
        )

    # --- Jarak ke sungai (hanya segmen aliran; water_type == 'water' dikecualikan) ---
    river_dist_map: dict = {}
    river_source_map: dict = {}
    rivers_use = rivers
    if rivers_use is not None and not rivers_use.empty:
        if "water_type" in rivers_use.columns:
            wt = rivers_use["water_type"].fillna("").astype(str).str.lower()
            rivers_use = rivers_use[wt != "water"].copy()
        geom = rivers_use.geometry
        valid = geom.notna() & ~geom.is_empty & (geom.length > 0)
        rivers_use = rivers_use[valid].copy()
    if rivers_use is None or rivers_use.empty:
        logger.warning("Tidak ada segmen sungai aliran -> d_eff_sungai = inf")
    elif not graph_empty:
        mid = rivers_use.geometry.interpolate(0.5, normalized=True)
        graph_crs = G.graph.get("crs")
        if graph_crs is not None and mid.crs is not None and mid.crs != graph_crs:
            mid = mid.to_crs(graph_crs)
        nodes, dists = ox.distance.nearest_nodes(
            G,
            X=mid.geometry.x.to_numpy(),
            Y=mid.geometry.y.to_numpy(),
            return_dist=True,
        )
        river_sources = []
        for (_, row), node, snap_dist in zip(rivers_use.iterrows(), nodes, dists):
            seg_id = row.get("segment_id")
            if _is_missing_node(seg_id):
                seg_id = row.get("river_id", "")
            river_sources.append((node, str(seg_id), _as_float(snap_dist, 0.0)))
        river_dist_map, river_source_map = _multi_source_dijkstra_with_offsets(G_rev, river_sources)

    if not river_dist_map:
        g = _empty_distances(g, "d_eff_sungai", "nearest_river_segment_id")
    else:
        g = _distance_columns(
            g,
            hh_nodes,
            river_dist_map,
            river_source_map,
            "d_eff_sungai",
            "nearest_river_segment_id",
            isolated_factor,
        )

    n_inf_tps = int(np.isinf(g["d_eff_tps"]).sum()) if len(g) else 0
    n_inf_riv = int(np.isinf(g["d_eff_sungai"]).sum()) if len(g) else 0
    if n_inf_tps:
        logger.warning("%d/%d rumah unreachable ke TPS -> d_eff_tps = inf", n_inf_tps, len(g))
    if n_inf_riv:
        logger.warning("%d/%d rumah unreachable ke sungai -> d_eff_sungai = inf", n_inf_riv, len(g))
    return g
