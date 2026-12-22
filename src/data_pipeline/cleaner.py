"""Topologi graf, pembersihan sungai, segmentasi, & snapping."""
from __future__ import annotations

import logging

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import LineString
from shapely.ops import substring

logger = logging.getLogger(__name__)


def keep_largest_component(G):
    """Ambil komponen terlemah-terhubung terbesar (sebelum snapping!)."""
    comps = list(nx.weakly_connected_components(G))
    if len(comps) <= 1:
        return G
    largest = max(comps, key=len)
    dropped = G.number_of_nodes() - len(largest)
    logger.warning("Graf punya %d komponen; ambil terbesar (%d node, buang %d node)", len(comps), len(largest), dropped)
    return G.subgraph(largest).copy()


def rivers_to_lines(rivers: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Konversi polygon sungai ke garis batas (boundary) lalu explode jadi LineString."""
    if rivers.empty:
        return rivers.copy()
    g = rivers.copy()
    g["geometry"] = g.geometry.apply(
        lambda geom: geom.boundary if geom.geom_type in ("Polygon", "MultiPolygon") else geom
    )
    g = g.explode(index_parts=False).reset_index(drop=True)
    g = g[g.geometry.notna() & g.geometry.geom_type.isin(["LineString", "MultiLineString"])].copy()

    def _to_line(geom):
        if geom.geom_type == "LineString":
            return geom
        return LineString([c for part in geom.geoms for c in part.coords])

    g["geometry"] = g.geometry.apply(_to_line)
    return g.set_geometry("geometry").set_crs(rivers.crs, allow_override=True)


def segment_rivers(
    lines: gpd.GeoDataFrame,
    step_m: float = 50.0,
    min_segment_length_m: float = 5.0,
) -> gpd.GeoDataFrame:
    """Potong tiap garis sungai per ±step_m meter dengan segment_id unik per part."""
    rows = []
    part_counters: dict[str, int] = {}
    has_name = "river_name" in lines.columns
    has_type = "water_type" in lines.columns

    for _, row in lines.iterrows():
        line = row.geometry
        if line is None or line.is_empty or line.length < min_segment_length_m:
            continue
        rid = str(row["river_id"])
        part_idx = part_counters.get(rid, 0)
        part_counters[rid] = part_idx + 1

        n = max(1, int(np.ceil(line.length / step_m)))
        cuts = np.linspace(0.0, line.length, n + 1)
        seq = 0
        for i in range(n):
            seg = substring(line, cuts[i], cuts[i + 1])
            if seg.is_empty or seg.length == 0:
                continue
            item = {
                "river_id": rid,
                "part_id": part_idx,
                "segment_id": f"{rid}_p{part_idx:02d}_{seq:04d}",
                "segment_seq": seq,
                "length_m": float(seg.length),
                "geometry": seg,
            }
            if has_name:
                item["river_name"] = "" if pd.isna(row["river_name"]) else str(row["river_name"])
            if has_type:
                item["water_type"] = "" if pd.isna(row["water_type"]) else str(row["water_type"])
            rows.append(item)
            seq += 1

    cols = ["river_id", "part_id", "segment_id", "segment_seq", "length_m"]
    if has_name:
        cols.append("river_name")
    if has_type:
        cols.append("water_type")
    cols.append("geometry")
    if not rows:
        return gpd.GeoDataFrame(columns=cols, geometry="geometry", crs=lines.crs)
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=lines.crs)[cols]


def snap_points_to_graph(points: gpd.GeoDataFrame, G, max_snap_distance_m: float, id_col: str) -> gpd.GeoDataFrame:
    """Snap titik (UTM) ke node graf terdekat; tandai isolated jika > radius."""
    g = points.copy().reset_index(drop=True)
    if g.empty:
        for col, dtype in (("street_node", "int64"), ("snap_distance_m", "float64"), ("isolated", "bool")):
            if col not in g.columns:
                g[col] = pd.Series(dtype=dtype)
        return g

    nodes, dists = ox.distance.nearest_nodes(G, X=g.geometry.x.to_numpy(), Y=g.geometry.y.to_numpy(), return_dist=True)
    g["street_node"] = nodes
    g["snap_distance_m"] = dists.astype(float)
    g["isolated"] = g["snap_distance_m"] > float(max_snap_distance_m)
    n_iso = int(g["isolated"].sum())
    if n_iso:
        logger.warning("%d/%d %s berjarak > %.0f m dari jalan (isolated)", n_iso, len(g), id_col, max_snap_distance_m)
    return g