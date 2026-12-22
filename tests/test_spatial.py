"""Tes Fase 2: clustering, jarak jaringan berbobot slope, & bottleneck sungai."""
from __future__ import annotations

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from src.spatial.bottleneck import detect_bottleneck_candidates
from src.spatial.clustering import cluster_households
from src.spatial.network_analysis import compute_spatial_distances


def _two_node_graph():
    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node(1, x=0.0, y=0.0)
    G.add_node(2, x=100.0, y=0.0)
    # 1 -> 2 menanjak (grade +0.1), 2 -> 1 menurun (grade -0.1)
    G.add_edge(1, 2, length=100.0, grade=0.1)
    G.add_edge(2, 1, length=100.0, grade=-0.1)
    return G


def _households(node=1, snap=0.0, isolated=False, geometry=None):
    if geometry is None:
        geometry = [Point(0.0, 0.0)]
    return gpd.GeoDataFrame(
        {
            "building_id": ["H1"],
            "est_occupants": [3],
            "street_node": [node],
            "snap_distance_m": [float(snap)],
            "isolated": [bool(isolated)],
        },
        geometry=geometry,
        crs=32748,
    )


def _tps(node=2, snap=0.0, isolated=False):
    return gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [node],
            "snap_distance_m": [float(snap)],
            "isolated": [bool(isolated)],
        },
        geometry=[Point(100.0, 0.0)],
        crs=32748,
    )


def _empty_rivers():
    return gpd.GeoDataFrame(
        {
            "river_id": pd.Series(dtype="str"),
            "part_id": pd.Series(dtype="int64"),
            "segment_id": pd.Series(dtype="str"),
            "segment_seq": pd.Series(dtype="int64"),
            "length_m": pd.Series(dtype="float64"),
            "river_name": pd.Series(dtype="str"),
            "water_type": pd.Series(dtype="str"),
            "elev_start": pd.Series(dtype="float64"),
            "elev_end": pd.Series(dtype="float64"),
            "slope": pd.Series(dtype="float64"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )


def test_slope_weighting_direction_and_parallel_edges():
    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node(1, x=0.0, y=0.0)
    G.add_node(2, x=100.0, y=0.0)
    # Edge paralel 1 -> 2: menanjak (eff 150) vs datar (eff 200) -> pilih 150.
    G.add_edge(1, 2, length=100.0, grade=0.1)
    G.add_edge(1, 2, length=200.0, grade=0.0)
    # Edge paralel 2 -> 1: menurun (eff 100) vs datar (eff 200) -> pilih 100.
    G.add_edge(2, 1, length=100.0, grade=-0.1)
    G.add_edge(2, 1, length=200.0, grade=0.0)

    # Rumah di node 1, TPS di node 2: perjalanan 1->2 menanjak -> kena penalti.
    out_up = compute_spatial_distances(
        _households(node=1), _tps(node=2), _empty_rivers(), G, beta=5.0
    )
    assert out_up["d_eff_tps"].iloc[0] == pytest.approx(150.0)
    assert out_up["d_eff_tps"].iloc[0] > 100.0

    # Rumah di node 2, TPS di node 1: perjalanan 2->1 menurun -> tanpa penalti.
    out_down = compute_spatial_distances(
        _households(node=2), _tps(node=1), _empty_rivers(), _two_node_graph(), beta=5.0
    )
    assert out_down["d_eff_tps"].iloc[0] == pytest.approx(100.0)


def test_dijkstra_tie_breaker_same_node():
    from src.spatial.network_analysis import _multi_source_dijkstra_with_offsets, _to_effective_digraph

    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node("a", x=0.0, y=0.0)
    G.add_node("b", x=100.0, y=0.0)
    G.add_edge("a", "b", length=100.0, grade=0.0)
    G.add_edge("a", "b", length=50.0, grade=0.0)
    G_rev = _to_effective_digraph(G).reverse(copy=False)
    dist, src = _multi_source_dijkstra_with_offsets(
        G_rev,
        [("b", "A", 0.0), ("b", "B", 0.0), ("b", None, 0.0)],
    )
    assert dist["b"] == pytest.approx(0.0)
    assert src["b"] in {"A", "B", None}
    assert dist["a"] == pytest.approx(50.0)

    # Dua TPS pada node & offset identik juga tidak boleh error.
    tps2 = pd.concat([_tps(node=2), _tps(node=2)], ignore_index=True)
    tps2["tps_id"] = ["TPS1", "TPS2"]
    tps2 = gpd.GeoDataFrame(tps2, geometry="geometry", crs=32748)
    out = compute_spatial_distances(_households(node=1), tps2, _empty_rivers(), _two_node_graph())
    assert out["d_eff_tps"].iloc[0] == pytest.approx(150.0)
    assert out["nearest_tps_id"].iloc[0] in {"TPS1", "TPS2"}


def test_no_tps_and_no_river_edge_case():
    out = compute_spatial_distances(
        _households(node=1), _tps().iloc[0:0].copy(), _empty_rivers(), _two_node_graph()
    )
    assert np.isinf(out["d_eff_tps"].iloc[0])
    assert out["nearest_tps_id"].iloc[0] is None
    assert np.isinf(out["d_eff_sungai"].iloc[0])
    assert out["nearest_river_segment_id"].iloc[0] is None
    assert not np.isnan(out["d_eff_tps"].iloc[0])
    assert not np.isnan(out["d_eff_sungai"].iloc[0])

    # Sungai yang seluruhnya badan air tertutup juga dianggap kosong.
    water_only = _demo_rivers().iloc[[2]].copy()
    out_water = compute_spatial_distances(
        _households(node=1), _tps(node=1), water_only, _two_node_graph()
    )
    assert np.isinf(out_water["d_eff_sungai"].iloc[0])
    assert out_water["nearest_river_segment_id"].iloc[0] is None


def test_isolated_hybrid_offset():
    out_isolated = compute_spatial_distances(
        _households(node=1, snap=10.0, isolated=True),
        _tps(node=1, snap=0.0),
        _empty_rivers(),
        _two_node_graph(),
        isolated_factor=1.3,
    )
    assert out_isolated["d_eff_tps"].iloc[0] == pytest.approx(13.0)

    out_normal = compute_spatial_distances(
        _households(node=1, snap=10.0, isolated=False),
        _tps(node=1, snap=0.0),
        _empty_rivers(),
        _two_node_graph(),
        isolated_factor=1.3,
    )
    assert out_normal["d_eff_tps"].iloc[0] == pytest.approx(10.0)

    # TPS isolated juga kena faktor 1.3 (10*1.3 + 10*1.3 = 26).
    out_both = compute_spatial_distances(
        _households(node=1, snap=10.0, isolated=True),
        _tps(node=1, snap=10.0, isolated=True),
        _empty_rivers(),
        _two_node_graph(),
        isolated_factor=1.3,
    )
    assert out_both["d_eff_tps"].iloc[0] == pytest.approx(26.0)


def test_clustering_above_threshold(caplog):
    import logging

    G = nx.MultiDiGraph(crs="EPSG:32748")
    G.add_node(1, x=0.0, y=0.0)
    G.add_node(2, x=100.0, y=0.0)
    G.add_edge(1, 2, length=100.0, grade=0.0)
    G.add_edge(2, 1, length=100.0, grade=0.0)

    households = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2", "H3", "H4"],
            "est_occupants": [1, 2, 3, 4],
            "street_node": [1, 1, 2, 2],
            "snap_distance_m": [0.0, 0.0, 0.0, 0.0],
            "isolated": [False, False, False, False],
        },
        geometry=[Point(0, 0), Point(5, 0), Point(100, 0), Point(105, 0)],
        crs=32748,
    )
    out = cluster_households(households, G, max_agents=2, radius_m=25.0, max_snap_distance_m=50.0)
    assert len(out) == 2
    assert out["is_super_agent"].all()
    assert out["weight"].sum() == 4
    assert out["est_occupants"].sum() == 10
    assert list(out["building_id"]) == ["CL-00000", "CL-00001"]
    assert all(out["street_node"].notna())

    # Deterministik: urutan input diacak tetap menghasilkan ID & weight sama.
    shuffled = households.iloc[[2, 0, 3, 1]].reset_index(drop=True)
    out2 = cluster_households(shuffled, G, max_agents=2, radius_m=25.0, max_snap_distance_m=50.0)
    assert list(out2["building_id"]) == list(out["building_id"])
    assert list(out2["weight"]) == list(out["weight"])

    # Di bawah threshold -> tidak dikelompokkan.
    plain = cluster_households(households, G, max_agents=10, radius_m=25.0)
    assert len(plain) == 4
    assert (plain["weight"] == 1).all()
    assert not plain["is_super_agent"].any()

    # Hasil masih di atas max_agents -> warning log.
    with caplog.at_level(logging.WARNING, logger="src.spatial.clustering"):
        cluster_households(households, G, max_agents=1, radius_m=25.0, max_snap_distance_m=50.0)
    assert "masih" in caplog.text and "Super-Agent" in caplog.text


def _demo_rivers():
    rows = [
        {
            "river_id": "R1",
            "part_id": 0,
            "segment_id": "s0",
            "segment_seq": 0,
            "length_m": 100.0,
            "river_name": "Sungai A",
            "water_type": "river",
            "elev_start": 80.0,
            "elev_end": 80.5,
            "slope": 0.005,
            "geometry": LineString([(0, 0), (100, 0)]),
        },
        {
            "river_id": "R1",
            "part_id": 0,
            "segment_id": "s1",
            "segment_seq": 1,
            "length_m": 100.0,
            "river_name": "Sungai A",
            "water_type": "river",
            "elev_start": 80.5,
            "elev_end": 81.0,
            "slope": 0.005,
            "geometry": LineString([(100, 0), (200, 0)]),
        },
        {
            "river_id": "R1",
            "part_id": 0,
            "segment_id": "w0",
            "segment_seq": 2,
            "length_m": 100.0,
            "river_name": "Kolam",
            "water_type": "water",
            "elev_start": 81.0,
            "elev_end": 81.5,
            "slope": 0.005,
            "geometry": LineString([(200, 0), (300, 0)]),
        },
    ]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=32748)


def test_bottleneck_orientation_flat_and_water_only():
    rivers = _demo_rivers()
    # Tambah part datar (e0 == e1) dengan 2 segmen.
    flat = gpd.GeoDataFrame(
        [
            {
                "river_id": "R2",
                "part_id": 0,
                "segment_id": "f0",
                "segment_seq": 0,
                "length_m": 100.0,
                "river_name": "Sungai B",
                "water_type": "stream",
                "elev_start": 50.0,
                "elev_end": 50.2,
                "slope": 0.002,
                "geometry": LineString([(0, 10), (100, 10)]),
            },
            {
                "river_id": "R2",
                "part_id": 0,
                "segment_id": "f1",
                "segment_seq": 1,
                "length_m": 100.0,
                "river_name": "Sungai B",
                "water_type": "stream",
                "elev_start": 50.2,
                "elev_end": 50.0,
                "slope": -0.002,
                "geometry": LineString([(100, 10), (200, 10)]),
            },
        ],
        geometry="geometry",
        crs=32748,
    )
    rivers = gpd.GeoDataFrame(pd.concat([rivers, flat], ignore_index=True), geometry="geometry", crs=32748)

    out = detect_bottleneck_candidates(rivers, has_dem=True, slope_threshold=0.01)

    # water_type == water dikecualikan
    assert "w0" not in set(out["segment_id"])
    assert set(out["segment_id"]) == {"s0", "s1", "f0", "f1"}

    part_r1 = out[out["river_id"] == "R1"].reset_index(drop=True)
    # Urutan aliran harus dibalik: elevasi naik dari s0 -> s1, jadi hulu (s1) -> hilir (s0)
    assert list(part_r1["segment_id"]) == ["s1", "s0"]
    assert list(part_r1["flow_order"]) == [0, 1]
    assert list(part_r1["elev_up"]) == pytest.approx([81.0, 80.5])
    assert list(part_r1["elev_down"]) == pytest.approx([80.5, 80.0])
    assert list(part_r1["flow_slope"]) == pytest.approx([-0.005, -0.005])
    assert list(part_r1["downstream_segment_id"]) == ["s0", None]
    assert part_r1["is_bottleneck_candidate"].all()
    assert part_r1["bottleneck_enabled"].all()

    part_r2 = out[out["river_id"] == "R2"].reset_index(drop=True)
    # Part datar: urutan asli dipertahankan, slope dihitung dari elev_down - elev_up.
    assert list(part_r2["segment_id"]) == ["f0", "f1"]
    assert list(part_r2["flow_order"]) == [0, 1]
    assert list(part_r2["flow_slope"]) == pytest.approx([0.002, -0.002])
    assert list(part_r2["downstream_segment_id"]) == ["f1", None]
    assert part_r2["is_bottleneck_candidate"].all()

    # Tanpa DEM: kandidat bottleneck dinonaktifkan
    out_no_dem = detect_bottleneck_candidates(rivers, has_dem=False, slope_threshold=0.01)
    assert not out_no_dem["is_bottleneck_candidate"].any()
    assert not out_no_dem["bottleneck_enabled"].any()

    # Input yang seluruhnya water_type == "water" -> output kosong lengkap.
    from src.spatial.bottleneck import OUTPUT_COLUMNS

    water_only = _demo_rivers().iloc[[2]].copy()
    out_water = detect_bottleneck_candidates(water_only, has_dem=True)
    assert out_water.empty
    for col in OUTPUT_COLUMNS:
        assert col in out_water.columns


def test_bottleneck_empty_input_has_full_columns():
    from src.spatial.bottleneck import OUTPUT_COLUMNS

    out = detect_bottleneck_candidates(_empty_rivers(), has_dem=True)
    assert out.empty
    for col in OUTPUT_COLUMNS:
        assert col in out.columns


def test_river_distance_multi_source_chain():
    # Graf garis: 1 -- 2 -- 3, sungai dekat node 3, rumah di node 1 dan 2.
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for n, x in [(1, 0.0), (2, 100.0), (3, 200.0)]:
        G.add_node(n, x=x, y=0.0)
    G.add_edge(1, 2, length=100.0, grade=0.0)
    G.add_edge(2, 1, length=100.0, grade=0.0)
    G.add_edge(2, 3, length=100.0, grade=0.0)
    G.add_edge(3, 2, length=100.0, grade=0.0)

    rivers = gpd.GeoDataFrame(
        {
            "river_id": ["R1", "W1"],
            "part_id": [0, 0],
            "segment_id": ["seg1", "w0"],
            "segment_seq": [0, 0],
            "length_m": [10.0, 10.0],
            "river_name": ["S", "Kolam"],
            "water_type": ["river", "water"],
            "elev_start": [0.0, 0.0],
            "elev_end": [0.0, 0.0],
            "slope": [0.0, 0.0],
        },
        geometry=[LineString([(200, 0), (200, 10)]), LineString([(0, 0), (0, 10)])],
        crs=32748,
    )
    households = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2"],
            "est_occupants": [2, 2],
            "street_node": [1, 2],
            "snap_distance_m": [0.0, 0.0],
            "isolated": [False, False],
        },
        geometry=[Point(0, 0), Point(100, 0)],
        crs=32748,
    )
    out = compute_spatial_distances(households, _tps(), rivers, G)
    # Midpoint sungai (200,5) snap ke node 3 (jarak 5 m), lalu 3->2=100, 3->1=200.
    assert out["nearest_river_segment_id"].tolist() == ["seg1", "seg1"]
    assert out["d_eff_sungai"].iloc[0] == pytest.approx(205.0)
    assert out["d_eff_sungai"].iloc[1] == pytest.approx(105.0)



def test_node_normalization_mixed_types():
    # Graph node int, household street_node berupa string "1".
    out_int = compute_spatial_distances(
        _households(node="1"), _tps(node="2"), _empty_rivers(), _two_node_graph()
    )
    assert out_int["nearest_tps_id"].iloc[0] == "TPS1"
    assert out_int["d_eff_tps"].iloc[0] == pytest.approx(150.0)

    # Graph node tuple koordinat (gaya roads.geojson lokal), street_node string ala GraphML.
    G = nx.MultiDiGraph(crs="EPSG:32748")
    n1 = (105.2, -5.4)
    n2 = (105.3, -5.4)
    G.add_node(n1, x=0.0, y=0.0)
    G.add_node(n2, x=100.0, y=0.0)
    G.add_edge(n1, n2, length=100.0, grade=0.0)
    G.add_edge(n2, n1, length=100.0, grade=0.0)
    out_tuple = compute_spatial_distances(
        _households(node="(105.2, -5.4)"),
        _tps(node="(105.3, -5.4)"),
        _empty_rivers(),
        G,
    )
    assert out_tuple["nearest_tps_id"].iloc[0] == "TPS1"
    assert out_tuple["d_eff_tps"].iloc[0] == pytest.approx(100.0)
