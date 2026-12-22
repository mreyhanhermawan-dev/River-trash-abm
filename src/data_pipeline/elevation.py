"""Ekstraksi elevasi DEMNAS/SRTM ke node jalan & sungai."""
from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import rasterio
from scipy.spatial import cKDTree

logger = logging.getLogger(__name__)


def _parse_bool(val) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "yes")


def graph_has_dem(G, metadata: dict | None = None) -> bool:
    """Baca status has_dem secara aman (GraphML/metadata bisa menyimpan bool sebagai string)."""
    if metadata is not None and "has_dem" in metadata:
        return _parse_bool(metadata["has_dem"])
    return _parse_bool(G.graph.get("has_dem", False))


def attach_elevation_to_graph(G, dem_path=None):
    """Tambah atribut `elevation` (node) & `grade` (edge). Tanpa DEM -> grade 0."""
    if dem_path is None or not Path(dem_path).exists():
        nx.set_node_attributes(G, 0.0, name="elevation")
        nx.set_edge_attributes(G, 0.0, name="grade")
        nx.set_edge_attributes(G, 0.0, name="grade_abs")
        G.graph["has_dem"] = False
        logger.warning("DEM tidak tersedia -> fallback medan datar (grade = 0.0)")
        return G

    # cpus=1 menghindari masalah multiprocessing di Windows/pytest
    G = ox.elevation.add_node_elevations_raster(G, str(dem_path), cpus=1)

    elev = nx.get_node_attributes(G, "elevation")
    valid = np.array([e for e in elev.values() if e is not None and np.isfinite(e)], dtype=float)
    missing = [n for n, e in elev.items() if e is None or not np.isfinite(e)]
    if missing:
        fill = float(np.median(valid)) if valid.size else 0.0
        logger.warning("%d node di luar cakupan DEM -> elevasi diisi %.1f m", len(missing), fill)
        for n in missing:
            G.nodes[n]["elevation"] = fill

    G = ox.elevation.add_edge_grades(G)  # menambah `grade` (per arah) & `grade_abs`
    G.graph["has_dem"] = True
    logger.info("Elevasi & grade terpasang pada %d node / %d edge", G.number_of_nodes(), G.number_of_edges())
    return G


def _sample_raster_points(dem_path, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    with rasterio.open(dem_path) as src:
        vals = np.array([v[0] for v in src.sample(zip(xs, ys), 1)], dtype=float)
        if src.nodata is not None and not np.isnan(src.nodata):
            vals[vals == src.nodata] = np.nan
    nan_mask = ~np.isfinite(vals)
    if nan_mask.any():
        valid = ~nan_mask
        if not valid.any():
            logger.warning("Semua titik sungai di luar cakupan DEM -> NaN")
            return vals
        tree = cKDTree(np.column_stack([xs[valid], ys[valid]]))
        _, idx = tree.query(np.column_stack([xs[nan_mask], ys[nan_mask]]))
        vals[nan_mask] = vals[valid][idx]
    return vals


def sample_river_elevation(segments: gpd.GeoDataFrame, dem_path=None) -> gpd.GeoDataFrame:
    """Tambah elev_start, elev_end, slope pada tiap segmen sungai (geometri LineString UTM)."""
    g = segments.copy().reset_index(drop=True)
    if g.empty:
        for col in ("elev_start", "elev_end", "slope"):
            g[col] = pd.Series(dtype="float64")
        return g
    if dem_path is None:
        g["elev_start"] = np.nan
        g["elev_end"] = np.nan
        g["slope"] = np.nan
        logger.warning("DEM tidak tersedia -> elevasi/slope sungai NaN, bottleneck nonaktif")
        return g

    starts = [ls.coords[0] for ls in g.geometry]
    ends = [ls.coords[-1] for ls in g.geometry]
    xs = np.array([p[0] for p in starts] + [p[0] for p in ends])
    ys = np.array([p[1] for p in starts] + [p[1] for p in ends])
    vals = _sample_raster_points(dem_path, xs, ys)
    n = len(g)
    g["elev_start"] = vals[:n]
    g["elev_end"] = vals[n:]
    g["slope"] = (g["elev_end"] - g["elev_start"]) / g["length_m"].replace(0, np.nan)
    return g