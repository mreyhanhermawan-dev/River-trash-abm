"""Tes Tahap 3 v2.3: compute_drain_distances (per-wilayah) & drainage_catchment."""
from __future__ import annotations

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point


def _drain_line(x, y, half_len=5.0):
    """LineString drain horizontal kecil (kontrak v2.3: drains = LineString)."""
    return LineString([(x - half_len, y), (x + half_len, y)])

from src.spatial.drainage_catchment import map_drainage_catchment
from src.spatial.network_analysis import compute_drain_distances


def _graph(n_nodes: int = 6) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(n_nodes):
        G.add_node(i, x=float(i * 100.0), y=0.0)
    for u, v in zip(range(n_nodes - 1), range(1, n_nodes)):
        G.add_edge(u, v, key=0, length=100.0, grade=0.0)
    return G


def _households(coords, isolated_flags=None, snap=0.0):
    n = len(coords)
    iso = isolated_flags if isolated_flags is not None else [False] * n
    return gpd.GeoDataFrame(
        {
            "building_id": [f"H{i}" for i in range(n)],
            "est_occupants": [4] * n,
            "street_node": list(range(n)),
            "snap_distance_m": [snap] * n,
            "isolated": iso,
        },
        geometry=gpd.points_from_xy([c[0] for c in coords], [c[1] for c in coords]),
        crs=32748,
    )


def _drains(coords):
    n = len(coords)
    return gpd.GeoDataFrame(
        {
            "drain_id": [f"D{i}" for i in range(n)],
            "waterway": ["drain"] * n,
        },
        geometry=[_drain_line(c[0], c[1]) for c in coords],
        crs=32748,
    )


def test_drain_distances_empty_drains_uses_proxy_everywhere():
    G = _graph()
    hh = _households([(i * 100.0, 0.0) for i in range(6)])
    out = compute_drain_distances(hh, None, G)
    assert set(out["drain_source"]) == {"proxy"}
    # proxy 10 m untuk non-isolated
    assert np.allclose(out["d_eff_selokan"].to_numpy(dtype=float), 10.0)
    assert out["osm_drain_coverage"].iloc[0] == pytest.approx(0.0)


def test_drain_distances_low_coverage_uses_proxy_region():
    # Drain hanya dekat 1 dari 6 rumah -> coverage 1/6 < 0.5 -> proxy semua
    G = _graph()
    hh = _households([(i * 100.0, 0.0) for i in range(6)])
    drains = _drains([(0.0, 0.0)])  # hanya dekat node 0
    out = compute_drain_distances(hh, drains, G)
    assert set(out["drain_source"]) == {"proxy"}
    assert np.allclose(out["d_eff_selokan"].to_numpy(dtype=float), 10.0)


def test_drain_distances_high_coverage_uses_osm_region_monotonic():
    # Drain dekat semua rumah -> coverage 1.0 >= 0.5 -> pakai jarak OSM, monoton
    G = _graph()
    hh = _households([(i * 100.0, 0.0) for i in range(6)])
    drains = _drains([(i * 100.0, 50.0) for i in range(6)])
    out = compute_drain_distances(hh, drains, G)
    assert set(out["drain_source"]) == {"osm"}
    dists = out["d_eff_selokan"].to_numpy(dtype=float)
    # jarak = snap offset drain->node (50 m); snap rumah 0 -> semua rumah 50 m
    assert np.allclose(dists, 50.0)
    assert out["osm_drain_coverage"].iloc[0] == pytest.approx(1.0)
    # monoton: tidak ada rumah yang dapat lompatan proxy 10 m
    assert not np.any(dists == 10.0)
    # jarak OSM mentah tersimpan untuk audit
    assert np.allclose(out["d_eff_drain_osm"].to_numpy(dtype=float), 50.0)


def test_drain_distances_isolated_uses_proxy_snap_cap():
    G = _graph()
    hh = _households(
        [(0.0, 0.0), (100.0, 0.0)],
        isolated_flags=[False, True],
        snap=25.0,
    )
    out = compute_drain_distances(hh, None, G)
    assert out["drain_source"].tolist() == ["proxy", "proxy"]
    assert out["d_eff_selokan"].iloc[0] == pytest.approx(10.0)
    # isolated: min(snap, proxy_iso=30) = 25
    assert out["d_eff_selokan"].iloc[1] == pytest.approx(25.0)


def _river_segments():
    return gpd.GeoDataFrame(
        {
            "segment_id": ["S1"],
            "river_id": ["R1"],
            "elev_up": [10.0],
            "elev_down": [8.0],
        },
        geometry=[LineString([(0.0, 200.0), (600.0, 200.0)])],
        crs=32748,
    )


def test_catchment_unconnected_when_far():
    G = _graph()
    pts = gpd.GeoDataFrame(
        {"building_id": ["H1"], "street_node": [0], "snap_distance_m": [0.0], "isolated": [False]},
        geometry=[Point(0.0, 0.0)],
        crs=32748,
    )
    # sungai sangat jauh (> 500 m dari jaringan) -> unconnected
    rivers = gpd.GeoDataFrame(
        {"segment_id": ["S1"], "river_id": ["R1"], "elev_up": [10.0], "elev_down": [8.0]},
        geometry=[LineString([(0.0, 5000.0), (600.0, 5000.0)])],
        crs=32748,
    )
    out = map_drainage_catchment(G, pts, rivers, has_dem=True)
    assert out["catchment_source"].iloc[0] == "unconnected"
    assert out["target_river_segment_id"].iloc[0] is None


def test_catchment_connected_modes():
    G = _graph()
    rivers = _river_segments()
    pts = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2"],
            "street_node": [5, 0],
            "snap_distance_m": [0.0, 0.0],
            "isolated": [False, False],
        },
        geometry=[Point(500.0, 0.0), Point(0.0, 0.0)],
        crs=32748,
    )
    # has_dem=False -> road_flat_proxy
    out = map_drainage_catchment(G, pts, rivers, has_dem=False)
    assert out["catchment_source"].iloc[0] == "road_flat_proxy"
    assert out["target_river_segment_id"].iloc[0] == "S1"

    # has_dem=True, elevasi titik > sungai -> dem_elevation_proxy
    Gdem = _graph()
    for n_ in Gdem.nodes:
        Gdem.nodes[n_]["elevation"] = 20.0
    out2 = map_drainage_catchment(Gdem, pts, rivers, has_dem=True)
    assert out2["catchment_source"].iloc[0] in ("dem_elevation_proxy", "road_flat_proxy")


def test_catchment_empty_points_and_rivers():
    G = _graph()
    empty_pts = gpd.GeoDataFrame(
        {"building_id": pd.Series(dtype="str")},
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    out = map_drainage_catchment(G, empty_pts, _river_segments())
    assert len(out) == 0

    pts = gpd.GeoDataFrame(
        {"building_id": ["H1"], "street_node": [0], "snap_distance_m": [0.0], "isolated": [False]},
        geometry=[Point(0.0, 0.0)],
        crs=32748,
    )
    empty_rivers = gpd.GeoDataFrame(
        {"segment_id": pd.Series(dtype="str")},
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    out2 = map_drainage_catchment(G, pts, empty_rivers)
    assert out2["catchment_source"].iloc[0] == "unconnected"
