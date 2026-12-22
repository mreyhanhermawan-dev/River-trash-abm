"""Tes Fase 1: topologi graf & snapping."""

import geopandas as gpd
import networkx as nx
import pytest
from shapely.geometry import LineString, Point, box

from src.data_pipeline.cleaner import (
    keep_largest_component,
    rivers_to_lines,
    segment_rivers,
    snap_points_to_graph,
)


def _graph():
    G = nx.MultiDiGraph(crs="EPSG:32748")
    coords = {0: (0, 0), 1: (100, 0), 2: (200, 0), 10: (1000, 1000), 11: (1100, 1000)}
    for node, (x, y) in coords.items():
        G.add_node(node, x=x, y=y)
    for u, v in [(0, 1), (1, 2), (10, 11)]:
        G.add_edge(u, v, length=100.0)
        G.add_edge(v, u, length=100.0)
    return G


def test_keep_largest_component():
    H = keep_largest_component(_graph())
    assert set(H.nodes) == {0, 1, 2}


def test_rivers_to_lines_polygon():
    rivers = gpd.GeoDataFrame(
        {"river_id": ["r1"], "river_name": ["Sungai"]},
        geometry=[box(0, 0, 100, 50)],
        crs=32748,
    )
    lines = rivers_to_lines(rivers)
    assert len(lines) >= 1
    assert (lines.geometry.geom_type == "LineString").all()
    assert lines.crs.to_epsg() == 32748


def test_segment_rivers():
    lines = gpd.GeoDataFrame(
        {"river_id": ["r1"], "river_name": ["Sungai"]},
        geometry=[LineString([(0, 0), (120, 0)])],
        crs=32748,
    )
    segs = segment_rivers(lines, step_m=50)
    assert len(segs) == 3
    assert segs["length_m"].sum() == pytest.approx(120.0)
    assert segs["segment_id"].is_unique


def test_snap_points_isolated():
    points = gpd.GeoDataFrame(
        {"building_id": ["dekat", "jauh"]},
        geometry=[Point(1, 1), Point(500, 500)],
        crs=32748,
    )
    out = snap_points_to_graph(points, _graph(), 50.0, id_col="building_id")
    assert out.loc[0, "street_node"] == 0
    assert not bool(out.loc[0, "isolated"])
    assert bool(out.loc[1, "isolated"])
    assert out.loc[1, "snap_distance_m"] > 50.0


def test_segment_rivers_unique_ids_and_sliver_filter():
    import geopandas as gpd
    from shapely.geometry import LineString
    from src.data_pipeline.cleaner import segment_rivers

    lines = gpd.GeoDataFrame(
        {
            "river_id": ["r1", "r1", "r1"],
            "river_name": ["Way A", "Way A", "Way A"],
        },
        geometry=[
            LineString([(0, 0), (80, 0)]),
            LineString([(100, 0), (160, 0)]),
            LineString([(200, 0), (202, 0)]),  # sliver < 5 m
        ],
        crs="EPSG:32748",
    )
    segs = segment_rivers(lines, step_m=50.0, min_segment_length_m=5.0)
    assert segs["segment_id"].is_unique
    assert set(segs["part_id"]) == {0, 1}
    assert (segs["river_name"] == "Way A").all()
