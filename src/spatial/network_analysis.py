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

from ..utils import as_bool as _as_bool, as_float as _as_float

logger = logging.getLogger(__name__)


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


def compute_drain_distances(
    households: gpd.GeoDataFrame,
    drains: gpd.GeoDataFrame | None,
    G,
    drainage_params: dict | None = None,
    beta: float = 5.0,
    isolated_factor: float = 1.3,
) -> gpd.GeoDataFrame:
    """Tambah `d_eff_selokan` + `drain_source` (aturan per-wilayah, PRD v2.3 §5.2).

    - `drains` kosong atau `osm_drain_coverage < threshold` -> seluruh wilayah
      memakai proxy (`proxy_drain_road_m` / `proxy_drain_isolated_m`).
    - `osm_drain_coverage >= threshold` -> seluruh wilayah memakai jarak OSM
      (`d_eff_drain_osm`); hanya isolated/tak terjangkau yang fallback
      Euclidean * isolated_factor ke drain OSM terdekat.
    """
    params = drainage_params if isinstance(drainage_params, dict) else {}
    proxy_road = _as_float(params.get("proxy_drain_road_m", 10.0), 10.0)
    proxy_iso = _as_float(params.get("proxy_drain_isolated_m", 30.0), 30.0)
    max_osm = _as_float(params.get("max_osm_drain_distance_m", 50.0), 50.0)
    threshold = _as_float(params.get("osm_drain_coverage_threshold", 0.50), 0.50)
    if threshold <= 0.0:
        threshold = 0.50

    g = households.copy().reset_index(drop=True)
    n = len(g)
    d_vals = np.full(n, float(proxy_road), dtype=float)
    src_vals = np.full(n, "proxy", dtype=object)
    coverage = 0.0
    osm_mode = False
    g["d_eff_drain_osm"] = np.full(n, float("inf"), dtype=float)

    drains_use = drains
    if drains_use is not None and not drains_use.empty:
        drains_use = drains_use.copy()
        if "waterway" in drains_use.columns:
            wt = drains_use["waterway"].fillna("").astype(str).str.lower()
            drains_use = drains_use[wt.isin(["drain", "ditch"])]
        geom = drains_use.geometry
        valid = geom.notna() & ~geom.is_empty
        # LineString dipakai langsung; tipe lain (mis. titik) dibuang agar
        # interpolasi titik tengah aman.
        valid &= geom.geom_type.isin(["LineString", "MultiLineString"])
        drains_use = drains_use[valid]
    if drains_use is None or drains_use.empty:
        logger.info(
            "Layer drain OSM kosong -> region_drain_mode=proxy (d_eff_selokan=%.0f m)", proxy_road
        )
    else:
        D = _to_effective_digraph(G, beta)
        graph_empty = D.number_of_nodes() == 0
        G_rev = D.reverse(copy=False) if not graph_empty else None
        mids = drains_use.geometry.interpolate(0.5, normalized=True)
        graph_crs = G.graph.get("crs")
        if graph_crs is not None and mids.crs is not None and mids.crs != graph_crs:
            mids = mids.to_crs(graph_crs)
        if graph_empty or mids.empty:
            logger.info("Graf kosong / drain tanpa titik -> region_drain_mode=proxy")
        else:
            nodes, dists = ox.distance.nearest_nodes(
                G, X=mids.geometry.x.to_numpy(), Y=mids.geometry.y.to_numpy(), return_dist=True
            )
            drain_sources = []
            if "drain_id" in drains_use.columns:
                drain_ids = drains_use["drain_id"].astype(str).tolist()
            else:
                drain_ids = [f"DRAIN-{i + 1:05d}" for i in range(len(drains_use))]
            for node, drain_id, snap in zip(nodes, drain_ids, dists):
                if _is_missing_node(node):
                    continue
                drain_sources.append((node, str(drain_id), _as_float(snap, 0.0)))
            dist_map, _src = _multi_source_dijkstra_with_offsets(G_rev, drain_sources)

            d_osm = np.full(n, float("inf"), dtype=float)
            hh_nodes = [None] * n
            if "street_node" in g.columns and n:
                hh_map = _resolve_node_map(g["street_node"].tolist(), G)
                hh_nodes = [_lookup_node(v, hh_map) for v in g["street_node"].tolist()]
            iso_flags = (
                g["isolated"].map(_as_bool).to_numpy()
                if "isolated" in g.columns
                else np.zeros(n, dtype=bool)
            )
            non_iso_idx = np.where(~iso_flags)[0]

            snap_series = (
                pd.to_numeric(g.get("snap_distance_m", pd.Series(np.zeros(n))), errors="coerce")
                .fillna(0.0)
                .to_numpy(dtype=float)
                if n
                else np.zeros(0)
            )
            for i in range(n):
                node = hh_nodes[i]
                if node is None or node not in dist_map:
                    continue
                d_osm[i] = float(dist_map[node]) + float(snap_series[i])

            within = (d_osm <= max_osm) & np.isfinite(d_osm)
            n_non_iso = int(len(non_iso_idx))
            coverage = float(within[non_iso_idx].sum() / n_non_iso) if n_non_iso else 0.0

            if coverage >= threshold:
                # Mode OSM untuk seluruh wilayah (monoton, tanpa cutoff lompat ke proxy).
                osm_mode = True
                target_crs = getattr(g, "crs", None) or getattr(drains_use, "crs", None)
                drain_geoms = list(drains_use.geometry)
                if (
                    target_crs is not None
                    and getattr(drains_use, "crs", None) is not None
                    and drains_use.crs != target_crs
                ):
                    drain_geoms = list(drains_use.geometry.to_crs(target_crs))
                hh_geoms = g.geometry
                if (
                    target_crs is not None
                    and getattr(g, "crs", None) is not None
                    and g.crs != target_crs
                ):
                    hh_geoms = g.geometry.to_crs(target_crs)
                for i in range(n):
                    if np.isfinite(d_osm[i]):
                        d_vals[i] = float(d_osm[i])
                        src_vals[i] = "osm"
                    elif iso_flags[i] and drain_geoms:
                        # fallback Euclidean * isolated_factor ke drain terdekat
                        pt = hh_geoms.iloc[i]
                        dmin = min(pt.distance(geom2) for geom2 in drain_geoms)
                        d_vals[i] = float(min(dmin * isolated_factor, proxy_iso))
                        src_vals[i] = "proxy"
                    else:
                        d_vals[i] = float(proxy_road)
                        src_vals[i] = "proxy"
                logger.info(
                    "region_drain_mode=osm (coverage %.2f >= %.2f)", coverage, threshold
                )
            else:
                logger.info(
                    "region_drain_mode=proxy (coverage %.2f < %.2f)", coverage, threshold
                )
            # simpan jarak osm mentah untuk audit/sensitivitas
            g["d_eff_drain_osm"] = d_osm

    if "isolated" in g.columns:
        iso = g["isolated"].map(_as_bool).to_numpy()
    else:
        iso = np.zeros(n, dtype=bool)
    # Proxy & isolated: pastikan pakai nilai isolated (hanya mode proxy region).
    mask_proxy_iso = iso & (src_vals == "proxy") & (not osm_mode)
    if mask_proxy_iso.any():
        snaps = (
            pd.to_numeric(g.get("snap_distance_m", pd.Series(np.zeros(n))), errors="coerce")
            .fillna(0.0)
            .to_numpy()
        )
        d_vals[mask_proxy_iso] = np.minimum(snaps[mask_proxy_iso], proxy_iso)

    g["d_eff_selokan"] = d_vals
    g["drain_source"] = src_vals
    g["osm_drain_coverage"] = float(coverage)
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
            logger.debug("%d/%d rumah isolated=True -> offset Euclidean x%.1f", n_iso, len(g), isolated_factor)
    if tps is not None and not tps.empty and "isolated" in tps.columns:
        n_iso_tps = int(tps["isolated"].map(_as_bool).sum())
        if n_iso_tps:
            logger.debug("%d/%d TPS isolated=True -> offset Euclidean x%.1f", n_iso_tps, len(tps), isolated_factor)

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
        logger.debug("Tidak ada segmen sungai aliran -> d_eff_sungai = inf")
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
        logger.debug("%d/%d rumah unreachable ke sungai -> d_eff_sungai = inf", n_inf_riv, len(g))
    return g
