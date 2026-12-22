"""Tes Fase 1: elevasi DEM ke graf & sungai."""

import geopandas as gpd
import networkx as nx
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import LineString

from src.data_pipeline.elevation import attach_elevation_to_graph, sample_river_elevation


def _graph():
    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node(1, x=500050.0, y=9999950.0)
    G.add_node(2, x=500150.0, y=9999950.0)
    G.add_edge(1, 2, length=100.0)
    G.add_edge(2, 1, length=100.0)
    return G


def _write_flat_dem(path, elev=50.0):
    transform = from_origin(500000, 10000000, 10, 10)
    with rasterio.open(
        path, "w", driver="GTiff", height=50, width=50, count=1,
        dtype="float32", crs="EPSG:32748", transform=transform,
    ) as dst:
        dst.write(np.full((50, 50), elev, dtype="float32"), 1)


def test_no_dem_fallback():
    G = attach_elevation_to_graph(_graph(), None)
    assert G.graph["has_dem"] is False
    assert set(nx.get_edge_attributes(G, "grade").values()) == {0.0}
    assert set(nx.get_node_attributes(G, "elevation").values()) == {0.0}


def test_flat_dem_gives_zero_grade(tmp_path):
    dem = tmp_path / "dem.tif"
    _write_flat_dem(dem)

    G = attach_elevation_to_graph(_graph(), dem)
    assert G.graph["has_dem"] is True
    assert all(abs(v) < 1e-9 for v in nx.get_edge_attributes(G, "grade").values())
    assert all(abs(v - 50.0) < 1e-6 for v in nx.get_node_attributes(G, "elevation").values())


def _segment():
    return gpd.GeoDataFrame(
        {"river_id": ["r1"], "segment_id": ["r1_0000"], "length_m": [100.0]},
        geometry=[LineString([(500000, 9999950), (500100, 9999950)])],
        crs=32748,
    )


def test_river_elevation_without_dem():
    out = sample_river_elevation(_segment(), None)
    assert out["slope"].isna().all()


def test_river_elevation_with_flat_dem(tmp_path):
    dem = tmp_path / "dem.tif"
    _write_flat_dem(dem)

    out = sample_river_elevation(_segment(), dem)
    assert np.isfinite(out["slope"].iloc[0])
    assert abs(out["slope"].iloc[0]) < 1e-9


def test_graph_has_dem_survives_graphml_roundtrip(tmp_path):
    import networkx as nx
    import osmnx as ox
    from src.data_pipeline.elevation import attach_elevation_to_graph, graph_has_dem

    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node(1, x=0.0, y=0.0)
    G.add_node(2, x=10.0, y=0.0)
    G.add_edge(1, 2, length=10.0)
    G = attach_elevation_to_graph(G, dem_path=None)

    out = tmp_path / "no_dem.graphml"
    ox.io.save_graphml(G, out)
    G2 = ox.io.load_graphml(out)
    assert graph_has_dem(G2) is False
    assert graph_has_dem(G2, metadata={"has_dem": "False"}) is False
