"""Tes pemecahan AOI besar agar query Overpass tidak timeout + pesan AOI hilang."""
import pytest
from shapely.geometry import box

from src.data_pipeline.osm_fetcher import _area_km2, _split_polygon, load_aoi


def test_area_km2_sekitar_equator():
    luas = _area_km2(box(0, 0, 0.01, 0.01))
    assert 1.20 < luas < 1.26


def test_split_polygon_memecah_dan_menjaga_luas():
    poly = box(105.0, -5.2, 105.2, -5.0)
    parts = _split_polygon(poly, max_area_km2=40.0)
    assert len(parts) > 1
    assert abs(sum(_area_km2(p) for p in parts) - _area_km2(poly)) < 1.0
    assert all(_area_km2(p) <= 45.0 for p in parts)


def test_load_aoi_missing_menyebut_file_dan_daftar_tersedia():
    with pytest.raises(FileNotFoundError) as exc:
        load_aoi("data/raw/aoi_tidak_ada.geojson")
    msg = str(exc.value)
    assert "aoi_tidak_ada.geojson" in msg
    assert "tersedia" in msg


def test_load_or_fetch_roads_clips_to_aoi(tmp_path):
    import geopandas as gpd
    from shapely.geometry import LineString, box
    from src.data_pipeline.osm_fetcher import load_or_fetch_roads

    aoi = gpd.GeoDataFrame(
        {"region_name": ["test"], "zone_type": ["dense"]},
        geometry=[box(0.0, 0.0, 1.0, 1.0)],
        crs="EPSG:4326",
    )
    roads = gpd.GeoDataFrame(
        {"road_id": ["in", "out"], "highway": ["residential", "residential"], "length_m": [100.0, 100.0]},
        geometry=[LineString([(0.2, 0.2), (0.8, 0.8)]), LineString([(5.0, 5.0), (6.0, 6.0)])],
        crs="EPSG:4326",
    )
    roads.to_file(tmp_path / "roads.geojson", driver="GeoJSON")
    G = load_or_fetch_roads(tmp_path, aoi)
    assert G.number_of_edges() == 2  # 1 jalan bolak-balik (u->v, v->u)
    road_ids = {d["road_id"] for _, _, d in G.edges(data=True)}
    assert road_ids == {"in"}


def test_load_or_fetch_roads_clips_crossing_line(tmp_path):
    import geopandas as gpd
    from shapely.geometry import LineString, box
    from src.data_pipeline.osm_fetcher import load_or_fetch_roads

    aoi = gpd.GeoDataFrame(
        {"region_name": ["test"], "zone_type": ["dense"]},
        geometry=[box(0.0, 0.0, 1.0, 1.0)],
        crs="EPSG:4326",
    )
    roads = gpd.GeoDataFrame(
        {"road_id": ["cross"], "highway": ["residential"], "length_m": [100.0]},
        geometry=[LineString([(-0.5, 0.5), (0.5, 0.5)])],
        crs="EPSG:4326",
    )
    roads.to_file(tmp_path / "roads.geojson", driver="GeoJSON")
    G = load_or_fetch_roads(tmp_path, aoi)
    assert G.number_of_edges() == 2
    for node, data in G.nodes(data=True):
        assert -1e-9 <= data["x"] <= 1.0 + 1e-9
        assert -1e-9 <= data["y"] <= 1.0 + 1e-9
    xs = sorted(data["x"] for _, data in G.nodes(data=True))
    assert xs[0] == pytest.approx(0.0, abs=1e-6)
    assert xs[-1] == pytest.approx(0.5, abs=1e-6)
    # length_m dihitung ulang dari geometri hasil clipping (meter), bukan 100.0 dari file asal
    for _, _, data in G.edges(data=True):
        assert data["length"] > 1000.0


def test_fetch_rivers_water_type_classification(monkeypatch):
    import geopandas as gpd
    from shapely.geometry import LineString, Polygon, box
    from src.data_pipeline import osm_fetcher

    aoi = gpd.GeoDataFrame(
        {"region_name": ["test"], "zone_type": ["dense"]},
        geometry=[box(0.0, 0.0, 1.0, 1.0)],
        crs="EPSG:4326",
    )
    fake_raw = gpd.GeoDataFrame(
        {
            "id": ["1", "2", "3"],
            "name": ["Way A", "Kolam", "Dock"],
            "waterway": ["river", None, "boatyard"],
            "natural": [None, "water", "water"],
        },
        geometry=[
            LineString([(0.1, 0.1), (0.5, 0.5)]),
            Polygon([(0.2, 0.2), (0.3, 0.2), (0.3, 0.3), (0.2, 0.3)]),
            Polygon([(0.4, 0.4), (0.5, 0.4), (0.5, 0.5), (0.4, 0.5)]),
        ],
        crs="EPSG:4326",
    )
    monkeypatch.setattr(osm_fetcher, "_fetch_features_chunked", lambda *a, **kw: fake_raw)
    out = osm_fetcher.fetch_rivers(aoi)
    assert list(out["water_type"]) == ["river", "water", "water"]


def test_fetch_road_graph_retry_mocked(monkeypatch):
    import geopandas as gpd
    import networkx as nx
    import requests
    from shapely.geometry import box
    from src.data_pipeline import osm_fetcher

    aoi = gpd.GeoDataFrame(
        {"region_name": ["test"], "zone_type": ["dense"]},
        geometry=[box(105.2, -5.4, 105.21, -5.39)],
        crs="EPSG:4326",
    )
    calls = {"n": 0}

    def fake_graph_from_polygon(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] < 2:
            raise requests.exceptions.Timeout("timeout")
        G = nx.MultiDiGraph(crs="EPSG:4326")
        G.add_node(1, x=105.2, y=-5.4)
        return G

    monkeypatch.setattr(osm_fetcher.ox.graph, "graph_from_polygon", fake_graph_from_polygon)
    G = osm_fetcher.fetch_road_graph(aoi, max_retries=3)
    assert calls["n"] == 2
    assert G.number_of_nodes() == 1
