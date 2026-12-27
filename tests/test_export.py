"""Tes Fase 5: ekspor GIS, CLI, dashboard helpers, live override, upload & AppTest."""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import pytest
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.export.gis_exporter import (  # noqa: E402
    BOTTLENECK_CORE_COLUMNS,
    RECOMMENDED_TPS_COLUMNS,
    build_bottleneck_map,
    build_recommended_tps,
    build_risk_map,
    compute_tps_isochrones,
    export_all_gis,
    load_bottleneck_frame,
    sanitize_for_geojson,
    write_geojson,
)
from src.export.run_export import _parse_args, main as run_export_main, parse_distances  # noqa: E402
from src.spatial.network_analysis import (  # noqa: E402
    _multi_source_dijkstra_with_offsets,
    _to_effective_digraph,
)
import app.dashboard as dash  # noqa: E402

CONFIG_PATH = ROOT / "config" / "default_params.yaml"
PILOT_DENSE = ROOT / "data" / "processed_pilot_dense"
PILOT_RESI = ROOT / "data" / "processed_pilot_residential"
TANPA_DEM = ROOT / "data" / "processed_tanpa_dem"
PROCESSED = ROOT / "data" / "processed"


# --------------------------------------------------------------------------- helpers
def _strict_load(path: Path) -> dict:
    def _reject(token):
        raise ValueError(f"token JSON terlarang: {token}")

    data = json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=_reject)
    assert data["type"] == "FeatureCollection"
    return data


def _assert_finite_coords(obj) -> None:
    if isinstance(obj, (int, float)):
        assert math.isfinite(float(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            _assert_finite_coords(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            _assert_finite_coords(value)


def _all_finite_props(data: dict) -> None:
    for feature in data["features"]:
        assert feature["type"] == "Feature"
        for value in (feature.get("properties") or {}).values():
            if isinstance(value, float):
                assert math.isfinite(value)
        if feature.get("geometry") is not None:
            _assert_finite_coords(feature["geometry"].get("coordinates", []))


def _line_graph(
    n_nodes: int = 5,
    crs="EPSG:32748",
    grade: float = 0.0,
    with_geometry: bool = False,
    undirected: bool = False,
):
    G = nx.Graph(crs=crs) if undirected else nx.MultiDiGraph(crs=crs)
    for i in range(1, n_nodes + 1):
        G.add_node(i, x=float((i - 1) * 100.0), y=0.0)
    for i in range(1, n_nodes):
        geom = (
            LineString([((i - 1) * 100.0, 0.0), (i * 100.0, 0.0)])
            if with_geometry
            else None
        )
        attrs = {"length": 100.0, "grade": float(grade)}
        if geom is not None:
            attrs["geometry"] = geom
        G.add_edge(i, i + 1, **attrs)
        if not undirected:
            G.add_edge(i + 1, i, **attrs)
    return G


def _tps_gdf(rows, crs=32748):
    default_geom = [
        Point(float((int(r["street_node"]) - 1) * 100.0), 0.0)
        if isinstance(r.get("street_node"), (int, np.integer)) and int(r["street_node"]) <= 1000
        else Point(0.0, 0.0)
        for r in rows
    ]
    frame = gpd.GeoDataFrame(rows, geometry=default_geom, crs=crs)
    return frame


def _empty_geojson_bytes() -> bytes:
    gdf = gpd.GeoDataFrame(
        {
            "region_name": pd.Series(dtype="object"),
            "zone_type": pd.Series(dtype="object"),
        },
        geometry=gpd.GeoSeries([], crs=4326),
        crs=4326,
    )
    return gdf.to_json().encode("utf-8")


def _aoi_bytes() -> bytes:
    return (ROOT / "data" / "raw" / "aoi_kedaton.geojson").read_bytes()


# ------------------------------------------------------------------ 1. sanitize/write
def test_sanitize_and_write_geojson_handles_inf_nan_and_empty(tmp_path):
    gdf = gpd.GeoDataFrame(
        {
            "name": ["a", "b", "c"],
            "val": [1.5, np.inf, -np.inf],
            "nan_col": [np.nan, 2.0, 3.0],
            "flag": [True, False, True],
            "count": [1, 2, 3],
            "text": ["x", None, "z"],
        },
        geometry=[Point(0, 0), Point(100, 0), Point(200, 0)],
        crs=32748,
    )
    original_val = list(gdf["val"])
    clean = sanitize_for_geojson(gdf)

    assert clean.crs.to_epsg() == 4326
    assert gdf.crs.to_epsg() == 32748
    assert list(gdf["val"]) == original_val  # input tidak dimutasi
    vals = list(clean["val"])
    assert vals[0] == pytest.approx(1.5)
    assert vals[1] is None
    assert vals[2] is None
    assert list(clean["nan_col"])[0] is None
    assert list(clean["nan_col"])[1] == pytest.approx(2.0)
    assert clean["val"].dtype == object
    assert clean["flag"].tolist() == [True, False, True]
    assert clean["count"].tolist() == [1, 2, 3]

    out_path = write_geojson(gdf, tmp_path / "nested" / "points.geojson")
    assert out_path.is_file()
    text = out_path.read_text(encoding="utf-8")
    assert "Infinity" not in text
    assert "NaN" not in text
    data = _strict_load(out_path)
    assert len(data["features"]) == 3
    props = [f["properties"] for f in data["features"]]
    assert props[0]["val"] == pytest.approx(1.5)
    assert props[1]["val"] is None
    assert props[2]["val"] is None
    assert props[0]["nan_col"] is None
    assert props[1]["nan_col"] == pytest.approx(2.0)
    assert set(props[0].keys()) == {
        "name",
        "val",
        "nan_col",
        "flag",
        "count",
        "text",
    }
    _all_finite_props(data)

    # GeoDataFrame kosong -> FeatureCollection kosong valid.
    empty = gpd.GeoDataFrame(
        {"a": pd.Series(dtype="float64"), "b": pd.Series(dtype="object")},
        geometry=gpd.GeoSeries([], crs=4326),
        crs=4326,
    )
    empty_path = write_geojson(empty, tmp_path / "empty.geojson")
    empty_data = _strict_load(empty_path)
    assert empty_data["features"] == []

    no_crs = gpd.GeoDataFrame({"a": [1.0]}, geometry=[Point(0, 0)])
    with pytest.raises(ValueError):
        sanitize_for_geojson(no_crs)


# ---------------------------------------------------------------------- 2. risk map
def test_build_risk_map_guards_nonfinite_and_thresholds():
    gdf_totals = gpd.GeoDataFrame(
        {
            "bulan": ["ok", "nol", "critical"],
            "total_waste_to_river_kg": [30.0, 0.0, 100.0],
            "total_waste_to_tps_kg": [70.0, 0.0, 0.0],
        },
        geometry=[Point(0, 0), Point(10, 0), Point(20, 0)],
        crs=32748,
    )
    out = build_risk_map(gdf_totals)
    assert out.crs.to_epsg() == 4326
    assert "risk_score" not in gdf_totals.columns  # input tidak dimutasi
    assert out["risk_score"].tolist() == pytest.approx([0.3, 0.0, 1.0])
    assert out["risk_level"].tolist() == ["Medium", "Low", "Critical"]
    assert set(out["risk_source"]) == {"simulation_totals"}
    assert np.isfinite(out["risk_score"].to_numpy(dtype=float)).all()

    # Total tersedia (0,0) menang atas fallback jarak inf/finite.
    precedence = gpd.GeoDataFrame(
        {
            "total_waste_to_river_kg": [0.0],
            "total_waste_to_tps_kg": [0.0],
            "d_eff_tps": [np.inf],
            "d_eff_sungai": [10.0],
        },
        geometry=[Point(0, 0)],
        crs=32748,
    )
    out_prec = build_risk_map(precedence)
    assert out_prec["risk_score"].iloc[0] == 0.0

    # Fallback jarak: threshold + guard inf/keduanya nol.
    gdf_dist = gpd.GeoDataFrame(
        {
            "d_eff_tps": [20.0, 25.0, 50.0, 75.0, np.inf, 10.0, np.inf, 0.0],
            "d_eff_sungai": [80.0, 75.0, 50.0, 25.0, 10.0, np.inf, np.inf, 0.0],
        },
        geometry=[Point(i, 0) for i in range(8)],
        crs=32748,
    )
    out_dist = build_risk_map(gdf_dist)
    expected = [0.2, 0.25, 0.5, 0.75, 1.0, 0.0, 0.5, 0.5]
    assert out_dist["risk_score"].tolist() == pytest.approx(expected)
    assert out_dist["risk_level"].tolist() == [
        "Low",
        "Medium",
        "High",
        "Critical",
        "Critical",
        "Low",
        "High",
        "High",
    ]
    assert set(out_dist["risk_source"]) == {"distance_proxy"}
    assert np.isfinite(out_dist["risk_score"].to_numpy(dtype=float)).all()

    # Kolom hilang / kosong tetap aman dan ber-skema.
    only_geom = gpd.GeoDataFrame(
        {"building_id": ["H1"]}, geometry=[Point(1, 1)], crs=32748
    )
    out_missing = build_risk_map(only_geom)
    assert out_missing["risk_score"].iloc[0] == 0.0
    assert out_missing["risk_level"].iloc[0] == "Low"
    empty = gpd.GeoDataFrame(
        {"building_id": pd.Series(dtype="object")},
        geometry=gpd.GeoSeries([], crs=4326),
        crs=4326,
    )
    out_empty = build_risk_map(empty)
    assert out_empty.empty
    assert {"risk_score", "risk_level", "risk_source"}.issubset(out_empty.columns)
    none_out = build_risk_map(None)
    assert none_out.empty and none_out.crs.to_epsg() == 4326


# ------------------------------------------------------------- 3. recommended TPS
def test_build_recommended_tps_merges_and_handles_missing():
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS-01", "TPS-03"],
            "capacity_kg": [4000.0, 1000.0],
            "pickup_interval": [2, 2],
            "street_node": [10, 20],
            "snap_distance_m": [5.0, 0.0],
            "isolated": [False, True],
            "nama_tps": ["Lama A", "Lama B"],
        },
        geometry=[Point(0, 0), Point(100, 0)],
        crs=32748,
    )
    rec = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS-NEW-01"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [30],
            "snap_distance_m": [0.0],
            "isolated": [False],
            "is_recommended": [True],
            "hotspot_score": [12.5],
            "nama_tps": ["Rekomendasi"],
        },
        geometry=[Point(200, 0)],
        crs=32748,
    )

    for scenario, rec_active in (("S0", False), ("S1", True), ("S2", False), ("S3", True)):
        merged = build_recommended_tps(tps, rec, scenario=scenario)
        assert merged.crs.to_epsg() == 4326
        assert set(RECOMMENDED_TPS_COLUMNS).issubset(merged.columns)
        assert len(merged) == 3
        existing = merged[~merged["is_recommended"]]
        recommended = merged[merged["is_recommended"]]
        assert len(existing) == 2 and len(recommended) == 1
        assert existing["tps_type"].tolist() == ["existing", "existing"]
        assert existing["active_in_scenario"].all()
        assert existing["hotspot_score"].isna().all()
        assert recommended["tps_type"].tolist() == ["recommended"]
        assert bool(recommended["active_in_scenario"].iloc[0]) == rec_active
        assert recommended["hotspot_score"].iloc[0] == pytest.approx(12.5)
        assert recommended["nama_tps"].iloc[0] == "Rekomendasi"
        # nama_tps kosong untuk baris yang tidak punya nilainya.
        assert existing["nama_tps"].tolist() == ["Lama A", "Lama B"]

    no_rec = build_recommended_tps(tps, None, scenario="S1")
    assert no_rec.crs.to_epsg() == 4326
    assert len(no_rec) == 2
    assert (no_rec["tps_type"] == "existing").all()
    assert (no_rec["active_in_scenario"]).all()
    assert set(RECOMMENDED_TPS_COLUMNS).issubset(no_rec.columns)

    none_out = build_recommended_tps(None, None, scenario="S0")
    assert none_out.empty
    assert none_out.crs.to_epsg() == 4326
    assert set(RECOMMENDED_TPS_COLUMNS).issubset(none_out.columns)

    with pytest.raises(ValueError):
        build_recommended_tps(tps, rec, scenario="S9")


# ------------------------------------------------------------- 4. bottleneck map
def test_build_bottleneck_map_filters_scenario_and_normalizes(tmp_path):
    river = gpd.GeoDataFrame(
        {
            "scenario": ["S0", "S0", "S1"],
            "segment_id": ["SEG1", "SEG2", "SEG1"],
            "river_id": ["R1", "R1", "R1"],
            "part_id": [0, 1, 0],
            "segment_seq": [0, 1, 0],
            "length_m": [100.0, 100.0, 100.0],
            "river_name": ["Sungai", "Sungai", "Sungai"],
            "water_type": ["stream", "stream", "stream"],
            "is_bottleneck_candidate": [True, False, True],
            "bottleneck_enabled": [True, True, True],
            "bottleneck_risk_score_mean": [2.0, 8.0, 5.0],
            "bottleneck_risk_score_std": [0.1, 0.2, 0.3],
        },
        geometry=[
            LineString([(0, 0), (100, 0)]),
            LineString([(100, 0), (200, 0)]),
            LineString([(0, 50), (100, 50)]),
        ],
        crs=32748,
    )
    out = build_bottleneck_map(river, "S0")
    assert out.crs.to_epsg() == 4326
    assert len(out) == 2
    assert out["scenario"].tolist() == ["S0", "S0"]
    assert out["segment_id"].nunique() == 2
    assert out["risk_raw"].tolist() == pytest.approx([2.0, 8.0])
    assert out["risk_score"].tolist() == pytest.approx([0.25, 1.0])
    assert out["risk_level"].tolist() == ["Medium", "Critical"]
    assert set(out["risk_source"]) == {"monte_carlo"}
    assert "bottleneck_risk_score_mean" in out.columns  # kolom asli dipertahankan
    # Input tidak dimutasi
    assert "risk_score" not in river.columns

    all_zero = gpd.GeoDataFrame(
        {
            "scenario": ["S0", "S0"],
            "segment_id": ["A", "B"],
            "bottleneck_risk_score_mean": [0.0, 0.0],
        },
        geometry=[LineString([(0, 0), (10, 0)]), LineString([(10, 0), (20, 0)])],
        crs=32748,
    )
    out_zero = build_bottleneck_map(all_zero, "S0")
    assert out_zero["risk_score"].tolist() == [0.0, 0.0]
    assert out_zero["risk_level"].tolist() == ["Low", "Low"]

    missing_scenario = build_bottleneck_map(river, "S2")
    assert missing_scenario.empty
    assert missing_scenario.crs.to_epsg() == 4326
    assert set(BOTTLENECK_CORE_COLUMNS).issubset(missing_scenario.columns)

    # Fallback chain file: MC utama -> sim -> river_bottleneck.
    work = tmp_path / "fallback_mc_empty_scenario"
    work.mkdir()
    river.to_parquet(work / "mc_river_bottleneck.parquet")
    sim = gpd.GeoDataFrame(
        {
            "segment_id": ["SEG1"],
            "river_id": ["R1"],
            "bottleneck_risk_score": [4.0],
        },
        geometry=[LineString([(0, 0), (100, 0)])],
        crs=32748,
    )
    sim.to_parquet(work / "sim_river_bottleneck.parquet")
    # MC ada tetapi S2 kosong -> HARUS tetap kosong, bukan fallback ke sim.
    empty_mc = load_bottleneck_frame(work, "S2")
    assert empty_mc.empty
    assert set(BOTTLENECK_CORE_COLUMNS).issubset(empty_mc.columns)
    # Skenario yang ada di MC memakai kolom MC.
    mc_s1 = load_bottleneck_frame(work, "S1")
    assert len(mc_s1) == 1
    assert mc_s1["risk_source"].iloc[0] == "monte_carlo"

    work_sim = tmp_path / "fallback_sim"
    work_sim.mkdir()
    sim.to_parquet(work_sim / "sim_river_bottleneck.parquet")
    out_sim = load_bottleneck_frame(work_sim, "S0")
    assert len(out_sim) == 1
    assert out_sim["risk_source"].iloc[0] == "simulation"
    assert out_sim["risk_raw"].iloc[0] == pytest.approx(4.0)
    assert out_sim["risk_score"].iloc[0] == pytest.approx(1.0)

    work_rb = tmp_path / "fallback_rb"
    work_rb.mkdir()
    rb = gpd.GeoDataFrame(
        {
            "segment_id": ["SEG1", "SEG2"],
            "is_bottleneck_candidate": [True, False],
        },
        geometry=[
            LineString([(0, 0), (100, 0)]),
            LineString([(100, 0), (200, 0)]),
        ],
        crs=32748,
    )
    rb.to_parquet(work_rb / "river_bottleneck.parquet")
    out_rb = load_bottleneck_frame(work_rb, "S0")
    assert out_rb["risk_source"].tolist() == ["candidate", "candidate"]
    assert out_rb["risk_raw"].tolist() == pytest.approx([1.0, 0.0])
    assert out_rb["risk_score"].tolist() == pytest.approx([1.0, 0.0])
    assert out_rb["risk_level"].tolist() == ["Critical", "Low"]

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    out_none = load_bottleneck_frame(empty_dir, "S0")
    assert out_none.empty and out_none.crs.to_epsg() == 4326
    assert set(BOTTLENECK_CORE_COLUMNS).issubset(out_none.columns)


# --------------------------------------------------------------- 5. isochrones
def test_compute_tps_isochrones_crs_and_distances():
    G = _line_graph(6, grade=0.0, with_geometry=False)
    tps = _tps_gdf(
        [
            {
                "tps_id": "TPS1",
                "street_node": 6,
                "snap_distance_m": 0.0,
                "isolated": False,
            }
        ]
    )
    iso = compute_tps_isochrones(G, tps, distances_m=[50, 100, 200])
    assert iso.crs.to_epsg() == 4326
    assert iso["distance_m"].tolist() == [50, 100, 200]
    assert iso["tps_count"].tolist() == [1, 1, 1]
    assert {"distance_m", "tps_count", "geometry"}.issubset(iso.columns)
    projected = iso.to_crs(32748)
    areas = projected.area.tolist()
    assert all(a > 0 for a in areas)
    assert areas[2] >= areas[1] >= areas[0]
    assert areas[2] > areas[0]

    # Edge dengan geometri juga aman.
    G_geom = _line_graph(4, with_geometry=True)
    tps_geom = _tps_gdf(
        [{"tps_id": "T1", "street_node": 4, "snap_distance_m": 0.0, "isolated": False}]
    )
    iso_geom = compute_tps_isochrones(G_geom, tps_geom, distances_m="50,100")
    assert iso_geom["distance_m"].tolist() == [50, 100]
    assert all(iso_geom.geometry.notna() & ~iso_geom.geometry.is_empty)
    assert iso_geom.to_crs(32748).area.iloc[1] >= iso_geom.to_crs(32748).area.iloc[0]

    # Beta menanjak mengurangi jangkauan efektif.
    G_up = _line_graph(5, grade=0.2)
    tps_up = _tps_gdf(
        [{"tps_id": "T1", "street_node": 5, "snap_distance_m": 0.0, "isolated": False}]
    )
    iso_b0 = compute_tps_isochrones(G_up, tps_up, distances_m=[100], beta=0.0)
    iso_b5 = compute_tps_isochrones(G_up, tps_up, distances_m=[100], beta=5.0)
    assert len(iso_b0) == 1 and len(iso_b5) == 1
    area_b0 = iso_b0.to_crs(32748).area.iloc[0]
    area_b5 = iso_b5.to_crs(32748).area.iloc[0]
    assert area_b0 > area_b5

    # offset isolated memakai faktor 1.3 dari config (9 * 1.3 = 11.7 > 10 m).
    G2 = _line_graph(2)
    tps_iso = _tps_gdf(
        [{"tps_id": "T1", "street_node": 1, "snap_distance_m": 9.0, "isolated": True}]
    )
    tps_normal = _tps_gdf(
        [{"tps_id": "T1", "street_node": 1, "snap_distance_m": 9.0, "isolated": False}]
    )
    assert compute_tps_isochrones(G2, tps_iso, distances_m=[10]).empty
    iso_normal = compute_tps_isochrones(G2, tps_normal, distances_m=[10])
    assert len(iso_normal) == 1
    assert iso_normal["tps_count"].iloc[0] == 1

    # tps_count menghormati offset per threshold.
    tps_offsets = _tps_gdf(
        [
            {"tps_id": "T1", "street_node": 2, "snap_distance_m": 0.0, "isolated": False},
            {"tps_id": "T2", "street_node": 2, "snap_distance_m": 150.0, "isolated": False},
        ]
    )
    iso_off = compute_tps_isochrones(G2, tps_offsets, distances_m=[100, 200])
    assert iso_off["tps_count"].tolist() == [1, 2]

    # Node TPS tidak ditemukan -> skip tanpa crash.
    tps_bad = _tps_gdf(
        [
            {"tps_id": "BAD", "street_node": 999, "snap_distance_m": 0.0, "isolated": False},
            {"tps_id": "OK", "street_node": 2, "snap_distance_m": 0.0, "isolated": False},
        ]
    )
    iso_bad = compute_tps_isochrones(G2, tps_bad, distances_m=[100])
    assert len(iso_bad) == 1
    assert iso_bad["tps_count"].iloc[0] == 1

    # Graf undirected dua arah benar.
    G_und = _line_graph(3, undirected=True)
    tps_und = _tps_gdf(
        [{"tps_id": "T1", "street_node": 1, "snap_distance_m": 0.0, "isolated": False}]
    )
    iso_und = compute_tps_isochrones(G_und, tps_und, distances_m=[50, 100])
    assert len(iso_und) == 2
    assert iso_und.to_crs(32748).area.iloc[1] > iso_und.to_crs(32748).area.iloc[0]

    # _to_effective_digraph: dua arah untuk undirected & tidak memutasi G.
    D = _to_effective_digraph(G_und, beta=2.0)
    assert D.has_edge(1, 2) and D.has_edge(2, 1)
    assert "effective_length" not in G_und.edges[1, 2]
    assert all("effective_length" not in data for _, _, data in G_und.edges(data=True))

    # CRS dinamis dari tps.crs bila graf tidak mencantumkan crs (UTM lain, bukan 32748).
    G_other = nx.MultiDiGraph()
    G_other.add_node("a", x=500000.0, y=9300000.0)
    G_other.add_node("b", x=500100.0, y=9300000.0)
    G_other.add_edge("a", "b", length=100.0, grade=0.0)
    G_other.add_edge("b", "a", length=100.0, grade=0.0)
    tps_other = gpd.GeoDataFrame(
        {
            "tps_id": ["T1"],
            "street_node": ["a"],
            "snap_distance_m": [0.0],
            "isolated": [False],
        },
        geometry=[Point(500000.0, 9300000.0)],
        crs=32749,
    )
    iso_other = compute_tps_isochrones(G_other, tps_other, distances_m=[100])
    assert iso_other.crs.to_epsg() == 4326
    assert len(iso_other) == 1
    # Koordinat hasil reproyeksi masuk rentang lon/lat.
    minx, miny, maxx, maxy = iso_other.total_bounds
    assert -180 <= minx <= 180 and -90 <= miny <= 90

    # Graf geografis (EPSG:4326) -> estimasi UTM lokal.
    G_geo = nx.MultiDiGraph(crs="EPSG:4326")
    lon0, lat0 = 105.25, -5.38
    G_geo.add_node("a", x=lon0, y=lat0)
    G_geo.add_node("b", x=lon0 + 0.001, y=lat0)
    G_geo.add_edge("a", "b", length=110.0, grade=0.0)
    G_geo.add_edge("b", "a", length=110.0, grade=0.0)
    tps_geo = gpd.GeoDataFrame(
        {
            "tps_id": ["T1"],
            "street_node": ["a"],
            "snap_distance_m": [0.0],
            "isolated": [False],
        },
        geometry=[Point(lon0, lat0)],
        crs=4326,
    )
    iso_geo = compute_tps_isochrones(G_geo, tps_geo, distances_m=[50, 200])
    assert iso_geo.crs.to_epsg() == 4326
    assert iso_geo["distance_m"].tolist() == [50, 200]
    geo_areas = iso_geo.to_crs(iso_geo.estimate_utm_crs()).area.tolist()
    assert geo_areas[1] >= geo_areas[0] > 0

    # Edge case kosong/invalid.
    for bad_G, bad_tps in (
        (G, _tps_gdf([])),
        (G, None),
        (None, tps),
        (nx.MultiDiGraph(), tps),
        (G, tps.assign(street_node=999)),
    ):
        empty_iso = compute_tps_isochrones(bad_G, bad_tps, distances_m=[50, 100])
        assert empty_iso.empty
        assert empty_iso.crs.to_epsg() == 4326
        assert set(empty_iso.columns) >= {"distance_m", "tps_count", "geometry"}
    assert compute_tps_isochrones(G, tps, distances_m=[]).empty

    # Dijkstra cutoff berhenti di ambang.
    D_rev = _to_effective_digraph(_line_graph(4)).reverse(copy=False)
    dist_map, _ = _multi_source_dijkstra_with_offsets(
        D_rev, [(4, "T1", 0.0)], cutoff=150.0
    )
    assert 4 in dist_map and 3 in dist_map
    assert 2 not in dist_map and 1 not in dist_map


# -------------------------------------------------- 6. export pilot & tanpa_dem
def test_export_all_gis_pilot_dense_and_tanpa_dem(tmp_path):
    summaries = pd.read_csv(PILOT_DENSE / "mc_summary.csv")
    out_s0 = export_all_gis(PILOT_DENSE, out_dir=tmp_path / "pilot_S0", scenario="S0")
    assert set(out_s0.keys()) == {
        "risk_map",
        "recommended_tps",
        "bottleneck_map",
        "isochrones",
    }
    for path in out_s0.values():
        assert Path(path).is_file()
        data = _strict_load(Path(path))
        _all_finite_props(data)
        text = Path(path).read_text(encoding="utf-8")
        assert "Infinity" not in text and "NaN" not in text

    risk = _strict_load(Path(out_s0["risk_map"]))
    expected_households = len(gpd.read_parquet(PILOT_DENSE / "sim_households.parquet"))
    assert len(risk["features"]) == expected_households
    assert all(f["properties"]["risk_source"] == "simulation_totals" for f in risk["features"])
    assert all(
        math.isfinite(float(f["properties"]["risk_score"])) for f in risk["features"]
    )

    rec_s0 = _strict_load(Path(out_s0["recommended_tps"]))
    assert len(rec_s0["features"]) == 4
    rec_flags_s0 = [
        (f["properties"]["is_recommended"], f["properties"]["active_in_scenario"])
        for f in rec_s0["features"]
    ]
    assert sum(1 for is_rec, _ in rec_flags_s0 if not is_rec) == 2
    assert all(active is False for is_rec, active in rec_flags_s0 if is_rec)
    assert all(active is True for is_rec, active in rec_flags_s0 if not is_rec)

    bn_s0 = _strict_load(Path(out_s0["bottleneck_map"]))
    assert len(bn_s0["features"]) == 49
    seg_ids = [f["properties"]["segment_id"] for f in bn_s0["features"]]
    assert len(set(seg_ids)) == 49  # satu skenario saja, bukan 4x
    assert all(f["properties"]["scenario"] == "S0" for f in bn_s0["features"])
    assert all(
        0.0 <= float(f["properties"]["risk_score"]) <= 1.0
        for f in bn_s0["features"]
    )

    iso_s0 = _strict_load(Path(out_s0["isochrones"]))
    assert [f["properties"]["distance_m"] for f in iso_s0["features"]] == [50.0, 100.0, 200.0] or [
        float(f["properties"]["distance_m"]) for f in iso_s0["features"]
    ] == [50.0, 100.0, 200.0]
    assert all(f["geometry"] is not None for f in iso_s0["features"])

    # S1: rekomendasi aktif + isochrone mencakup 4 TPS.
    out_s1 = export_all_gis(PILOT_DENSE, out_dir=tmp_path / "pilot_S1", scenario="S1")
    rec_s1 = _strict_load(Path(out_s1["recommended_tps"]))
    assert all(f["properties"]["active_in_scenario"] for f in rec_s1["features"])
    opts_s1 = [
        f["properties"] for f in rec_s1["features"] if f["properties"]["is_recommended"]
    ]
    assert len(opts_s1) == 2 and all(p["active_in_scenario"] for p in opts_s1)
    bn_s1 = _strict_load(Path(out_s1["bottleneck_map"]))
    assert len(bn_s1["features"]) == 49
    assert all(f["properties"]["scenario"] == "S1" for f in bn_s1["features"])
    iso_s1 = _strict_load(Path(out_s1["isochrones"]))
    assert all(f["properties"]["tps_count"] == 4 for f in iso_s1["features"])
    assert iso_s1["features"][0]["properties"]["tps_count"] != iso_s0["features"][0][
        "properties"
    ]["tps_count"]

    # Pastikan folder pilot tidak mendapat folder exports dari test ini.
    assert not (PILOT_DENSE / "exports").exists()

    # Tanpa DEM: 4 file valid, risk map non-finite -> null, layer lain kosong.
    out_td = export_all_gis(TANPA_DEM, out_dir=tmp_path / "tanpa_dem", scenario="S0")
    assert len(out_td) == 4
    for path in out_td.values():
        assert Path(path).is_file()
        _strict_load(Path(path))
    risk_td = _strict_load(Path(out_td["risk_map"]))
    assert len(risk_td["features"]) == len(
        gpd.read_parquet(TANPA_DEM / "sim_households.parquet")
    )
    first_props = risk_td["features"][0]["properties"]
    assert first_props["d_eff_tps"] is None
    assert first_props["d_eff_sungai"] is None
    assert math.isfinite(float(first_props["risk_score"]))
    for key in ("recommended_tps", "bottleneck_map", "isochrones"):
        assert _strict_load(Path(out_td[key]))["features"] == []


# ------------------------------------------- 7. dashboard helpers & live override
def test_dashboard_helpers_weight_normalize_and_live_overrides(tmp_path):
    w = dash.normalize_tpb_weights(2.0, 1.0, 1.0)
    assert sum(w.values()) == pytest.approx(1.0)
    assert w == pytest.approx(
        {"w1_attitude": 0.5, "w2_norm": 0.25, "w3_pbc": 0.25}
    )
    w_custom = dash.normalize_tpb_weights(0, 0, 0, config={"tpb_weights": {"w1_attitude": 0.2, "w2_norm": 0.3, "w3_pbc": 0.5}})
    assert sum(w_custom.values()) == pytest.approx(1.0)
    assert w_custom == pytest.approx(
        {"w1_attitude": 0.2, "w2_norm": 0.3, "w3_pbc": 0.5}
    )
    # Nilai negatif/NaN tidak boleh membuat bobot negatif.
    w_neg = dash.normalize_tpb_weights(-1, 1, np.nan)
    assert sum(w_neg.values()) == pytest.approx(1.0)
    assert all(v >= 0 for v in w_neg.values())

    # Fixture live: graf menanjak + 1 TPS di node 5.
    G = _line_graph(5, grade=0.2)
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [5],
            "snap_distance_m": [0.0],
            "isolated": [False],
        },
        geometry=[Point(400.0, 0.0)],
        crs=32748,
    )
    households = gpd.GeoDataFrame(
        {
            "building_id": [f"H{i}" for i in range(1, 5)],
            "est_occupants": [4, 4, 4, 4],
            "street_node": [1, 2, 3, 4],
            "snap_distance_m": [0.0, 0.0, 0.0, 0.0],
            "isolated": [False, False, False, False],
            "weight": [1.0, 1.0, 1.0, 1.0],
            "is_super_agent": [False, False, False, False],
        },
        geometry=[Point((i - 1) * 100.0, 0.0) for i in range(1, 5)],
        crs=32748,
    )
    from src.spatial.network_analysis import compute_spatial_distances

    river_empty = gpd.GeoDataFrame(
        {
            "segment_id": pd.Series(dtype="str"),
            "downstream_segment_id": pd.Series(dtype="object"),
            "is_bottleneck_candidate": pd.Series(dtype="bool"),
            "water_type": pd.Series(dtype="str"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    households = compute_spatial_distances(
        households, tps, river_empty, G, beta=0.0
    )
    params = dash.load_config(CONFIG_PATH)

    prep_b0 = dash.prepare_live_scenario(
        "S0",
        households,
        tps,
        river_empty,
        G,
        params,
        zone_type="dense",
        w1=1.0,
        w2=1.0,
        w3=2.0,
        beta=0.0,
        capacity_scale=1.0,
        pickup_interval_days=2,
    )
    prep = dash.prepare_live_scenario(
        "S0",
        households,
        tps,
        river_empty,
        G,
        params,
        zone_type="dense",
        w1=2.0,
        w2=1.0,
        w3=1.0,
        beta=5.0,
        capacity_scale=0.5,
        pickup_interval_days=1,
    )
    assert prep["tpb_weights"] == pytest.approx(
        {"w1_attitude": 0.5, "w2_norm": 0.25, "w3_pbc": 0.25}
    )
    assert prep["params"]["tpb_weights"] == pytest.approx(prep["tpb_weights"])
    assert prep["params"]["topography"]["uphill_penalty_beta"] == pytest.approx(5.0)
    assert prep["tps"]["capacity_kg"].tolist() == pytest.approx([500.0])
    assert prep["tps"]["pickup_interval"].tolist() == [1]
    # Input asli tidak berubah.
    assert tps["capacity_kg"].tolist() == [1000.0]
    assert tps["pickup_interval"].tolist() == [2]
    # Beta memicu recompute jarak: 4 edge * 100m * (1 + beta*0.2).
    d_b0 = prep_b0["households_spatial"]["d_eff_tps"].iloc[0]
    d_b5 = prep["households_spatial"]["d_eff_tps"].iloc[0]
    assert d_b0 == pytest.approx(400.0)
    assert d_b5 == pytest.approx(800.0)
    assert d_b5 > d_b0

    # Base skenario S1/S3 memasukkan TPS rekomendasi; S3 turut membawa boost attitude.
    prep_s1 = dash.prepare_live_scenario(
        "S1",
        households,
        tps,
        river_empty,
        G,
        params,
        zone_type="dense",
        w1=0.3,
        w2=0.3,
        w3=0.4,
        beta=5.0,
        capacity_scale=1.0,
        pickup_interval_days=2,
    )
    assert len(prep_s1["tps"]) == 3
    assert set(prep_s1["tps"]["tps_id"]) >= {"TPS1", "TPS-NEW-01", "TPS-NEW-02"}
    prep_s3 = dash.prepare_live_scenario(
        "S3",
        households,
        tps,
        river_empty,
        G,
        params,
        zone_type="dense",
        w1=0.3,
        w2=0.3,
        w3=0.4,
        beta=5.0,
        capacity_scale=1.0,
        pickup_interval_days=2,
    )
    assert len(prep_s3["tps"]) == 3
    assert prep_s3["params"]["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.6)
    assert prep_s3["tps"]["pickup_interval"].tolist() == [2, 2, 2]

    # KPI & error bar.
    kpi_s1 = dash.compute_scenario_kpis(PILOT_DENSE, "S1", dash.load_config(CONFIG_PATH))
    assert kpi_s1["source"] == "monte_carlo"
    assert kpi_s1["mc_available"] is True
    row_s1 = pd.read_csv(PILOT_DENSE / "mc_summary.csv")
    row_s1 = row_s1[row_s1["scenario"] == "S1"].iloc[0]
    assert kpi_s1["waste_to_river_kg"] == pytest.approx(
        float(row_s1["total_waste_to_river_kg_mean"])
    )
    assert kpi_s1["river_reduction_pct"] == pytest.approx(
        float(row_s1["river_reduction_pct_mean"])
    )
    assert 0.0 < kpi_s1["river_reduction_pct"] < 100.0  # sudah persen
    assert kpi_s1["total_waste_kg"] == pytest.approx(41925.0)

    kpi_td = dash.compute_scenario_kpis(TANPA_DEM, "S0", dash.load_config(CONFIG_PATH))
    assert kpi_td["source"] == "simulation"
    assert kpi_td["mc_available"] is False
    assert kpi_td["river_reduction_pct"] is None
    assert kpi_td["waste_to_river_kg"] is not None

    summary_df = pd.read_csv(PILOT_DENSE / "mc_summary.csv")
    fig_std = dash.build_bar_figure(
        summary_df, "total_waste_to_river_kg", "std", title="x"
    )
    fig_ci = dash.build_bar_figure(
        summary_df, "total_waste_to_river_kg", "ci95", title="x"
    )
    ordered = summary_df.set_index("scenario").reindex(["S0", "S1", "S2", "S3"])
    assert np.allclose(
        list(fig_std.data[0].error_y.array),
        ordered["total_waste_to_river_kg_std"].to_numpy(dtype=float),
    )
    assert np.allclose(
        list(fig_ci.data[0].error_y.array),
        ordered["total_waste_to_river_kg_ci95"].to_numpy(dtype=float),
    )
    daily = pd.read_parquet(PILOT_DENSE / "mc_daily.parquet")
    daily_fig = dash.build_daily_figure(daily, selected_scenario="S1")
    assert len(daily_fig.data) >= 4

    # Sampling risk deterministik.
    gdf_many = gpd.GeoDataFrame(
        {"risk_score": np.arange(100, dtype=float)},
        geometry=[Point(i * 0.0001, 0.0) for i in range(100)],
        crs=4326,
    )
    sampled_a, total = dash.sample_risk_points(
        gdf_many, max_points=30, top_n=10, seed=42
    )
    sampled_b, _ = dash.sample_risk_points(gdf_many, max_points=30, top_n=10, seed=42)
    assert total == 100
    assert len(sampled_a) == 30
    assert set(sampled_a.index) == set(sampled_b.index)
    assert set(range(90, 100)).issubset(set(sampled_a["risk_score"].astype(int)))
    small, total_small = dash.sample_risk_points(gdf_many, max_points=200)
    assert total_small == 100 and len(small) == 100

    # Cache key berbasis (path, mtime_ns, size).
    cache_dir = tmp_path / "cache_probe"
    cache_dir.mkdir()
    dummy = cache_dir / "households_spatial.parquet"
    dummy.write_bytes(b"a")
    token1 = dash.folder_signature_token(cache_dir)
    dummy.write_bytes(b"bb")
    token2 = dash.folder_signature_token(cache_dir)
    os.utime(dummy, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    token3 = dash.folder_signature_token(cache_dir)
    assert token1 != token2 != token3


# ---------------------------------------------------- 8. live simulation (disk)
def test_live_simulation_does_not_write_disk(tmp_path):
    G = _line_graph(5, grade=0.2)
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [5],
            "snap_distance_m": [0.0],
            "isolated": [False],
        },
        geometry=[Point(400.0, 0.0)],
        crs=32748,
    )
    households = gpd.GeoDataFrame(
        {
            "building_id": [f"H{i}" for i in range(1, 5)],
            "est_occupants": [4, 4, 4, 4],
            "street_node": [1, 2, 3, 4],
            "snap_distance_m": [0.0, 0.0, 0.0, 0.0],
            "isolated": [False, False, False, False],
            "weight": [1.0, 1.0, 1.0, 1.0],
            "is_super_agent": [False, False, False, False],
        },
        geometry=[Point((i - 1) * 100.0, 0.0) for i in range(1, 5)],
        crs=32748,
    )
    river = gpd.GeoDataFrame(
        {
            "river_id": ["R1"],
            "part_id": [0],
            "segment_id": ["SEG1"],
            "segment_seq": [0],
            "river_name": ["Sungai Uji"],
            "water_type": ["stream"],
            "downstream_segment_id": [None],
            "is_bottleneck_candidate": [True],
            "bottleneck_enabled": [True],
        },
        geometry=[LineString([(0.0, 50.0), (400.0, 50.0)])],
        crs=32748,
    )
    from src.spatial.network_analysis import compute_spatial_distances

    households = compute_spatial_distances(households, tps, river, G)
    ox.io.save_graphml(G, tmp_path / "road_network.graphml")
    households.to_parquet(tmp_path / "households_spatial.parquet")
    tps.to_parquet(tmp_path / "tps.parquet")
    river.to_parquet(tmp_path / "river.parquet")
    river.to_parquet(tmp_path / "river_bottleneck.parquet")
    aoi = gpd.GeoDataFrame(
        {"region_name": ["uji"], "zone_type": ["residential"]},
        geometry=[Point(0, 0).buffer(1)],
        crs=32748,
    )
    aoi.to_file(tmp_path / "aoi_utm.geojson", driver="GeoJSON")

    before = sorted(p.name for p in tmp_path.iterdir())
    before_bytes = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    result = dash.run_live_simulation(
        tmp_path,
        "S0",
        w1=2.0,
        w2=1.0,
        w3=1.0,
        beta=5.0,
        capacity_scale=0.5,
        pickup_interval_days=1,
        days=2,
        seed=42,
        config_path=CONFIG_PATH,
    )
    after = sorted(p.name for p in tmp_path.iterdir())
    assert before == after
    assert all(p.read_bytes() == before_bytes[p.name] for p in tmp_path.iterdir())
    assert result["effective"]["tpb_weights"] == pytest.approx(
        {"w1_attitude": 0.5, "w2_norm": 0.25, "w3_pbc": 0.25}
    )
    assert result["effective"]["uphill_penalty_beta"] == pytest.approx(5.0)
    assert result["effective"]["pickup_interval_days"] == 1
    assert result["summary"]["tps_count"] == 1
    assert result["summary"]["households"] == 4
    assert result["summary"]["days"] == 2
    assert result["tps"]["capacity_kg"].tolist() == pytest.approx([500.0])


# ------------------------------------------------------------ 9. CLI & export
def test_run_export_cli(tmp_path):
    assert parse_distances("50,100,200") == [50.0, 100.0, 200.0]
    with pytest.raises(ValueError):
        parse_distances("50,abc")
    with pytest.raises(ValueError):
        parse_distances("-5,100")
    args = _parse_args(
        [
            "--in-dir",
            str(PILOT_DENSE),
            "--scenario",
            "S1",
            "--out-dir",
            str(tmp_path / "cli"),
            "--distances-m",
            "50,100",
            "--beta",
            "2.5",
        ]
    )
    assert args.scenario == "S1"
    assert args.distances_m == "50,100"
    assert args.beta == pytest.approx(2.5)

    out = run_export_main(
        [
            "--in-dir",
            str(PILOT_DENSE),
            "--scenario",
            "S0",
            "--out-dir",
            str(tmp_path / "cli_out"),
            "--distances-m",
            "50,100",
            "--beta",
            "2.5",
        ]
    )
    assert set(out.keys()) == {
        "risk_map",
        "recommended_tps",
        "bottleneck_map",
        "isochrones",
    }
    for path in out.values():
        assert Path(path).is_file()
        _strict_load(Path(path))
    iso = _strict_load(tmp_path / "cli_out" / "isochrones.geojson")
    assert [float(f["properties"]["distance_m"]) for f in iso["features"]] == [50.0, 100.0]
    bn = _strict_load(tmp_path / "cli_out" / "bottleneck_map.geojson")
    assert all(f["properties"]["scenario"] == "S0" for f in bn["features"])
    assert not (PILOT_DENSE / "exports").exists()

    with pytest.raises(SystemExit):
        run_export_main(
            [
                "--in-dir",
                str(tmp_path / "tidak_ada"),
                "--scenario",
                "S0",
                "--out-dir",
                str(tmp_path / "fail"),
            ]
        )


# ------------------------------------------------- 10. upload & orchestration
def _valid_tps_bytes() -> bytes:
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS-01"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
        },
        geometry=[Point(105.26, -5.38)],
        crs=4326,
    )
    return tps.to_json().encode("utf-8")


def _valid_dem_bytes() -> bytes:
    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            width=2,
            height=2,
            count=1,
            dtype="uint8",
            crs="EPSG:4326",
            transform=from_origin(105.0, -5.0, 0.01, 0.01),
        ) as ds:
            ds.write(np.ones((1, 2, 2), dtype="uint8"))
        return memfile.read()


def test_upload_orchestration_isolated(tmp_path, monkeypatch):
    aoi_bytes = _aoi_bytes()

    # Validasi & isolasi workspace.
    workspace = dash.prepare_upload_workspace(
        aoi_bytes=aoi_bytes,
        aoi_filename="aoi_baru.geojson",
        region_name="Wilayah Uji",
        zone_type="residential",
        dem_bytes=_valid_dem_bytes(),
        dem_filename="dem.tif",
        tps_bytes=_valid_tps_bytes(),
        tps_filename="tps_points.geojson",
        work_dir=tmp_path / "upload_work",
    )
    work = Path(workspace["work_dir"]).resolve()
    out_dir = Path(workspace["out_dir"]).resolve()
    raw_dir = Path(workspace["raw_dir"]).resolve()
    assert out_dir.parent == work and raw_dir.parent == work
    assert (ROOT / "data").resolve() not in out_dir.parents
    assert (ROOT / "data").resolve() not in raw_dir.parents
    assert Path(workspace["aoi_path"]).is_file()
    assert Path(workspace["dem_path"]).is_file()
    assert Path(workspace["tps_path"]).is_file()
    assert Path(workspace["tps_path"]).parent == raw_dir
    aoi_written = gpd.read_file(workspace["aoi_path"])
    assert set(aoi_written["region_name"]) == {"Wilayah Uji"}
    assert set(aoi_written["zone_type"]) == {"residential"}
    assert list(raw_dir.iterdir()) == [Path(workspace["tps_path"])]

    # Tanpa TPS -> raw_dir tidak mengambil TPS repo; folder upload unik.
    no_tps_ws = dash.prepare_upload_workspace(
        aoi_bytes=aoi_bytes,
        aoi_filename="aoi.geojson",
        region_name="Tanpa TPS",
        zone_type="dense",
        work_dir=tmp_path / "upload_no_tps",
    )
    assert no_tps_ws["tps_path"] is None
    assert no_tps_ws["dem_path"] is None
    assert list(Path(no_tps_ws["raw_dir"]).iterdir()) == []
    unique_a = dash.prepare_upload_workspace(
        aoi_bytes=aoi_bytes,
        aoi_filename="aoi.geojson",
        region_name="Unik A",
        zone_type="dense",
    )
    unique_b = dash.prepare_upload_workspace(
        aoi_bytes=aoi_bytes,
        aoi_filename="aoi.geojson",
        region_name="Unik B",
        zone_type="dense",
    )
    try:
        assert unique_a["work_dir"] != unique_b["work_dir"]
        assert Path(unique_a["work_dir"]).resolve() != Path(unique_b["work_dir"]).resolve()
        assert Path(tempfile.gettempdir()).resolve() in Path(unique_a["work_dir"]).resolve().parents
    finally:
        shutil.rmtree(unique_a["work_dir"], ignore_errors=True)
        shutil.rmtree(unique_b["work_dir"], ignore_errors=True)

    # Validasi input gagal informatif.
    with pytest.raises(ValueError):
        dash.prepare_upload_workspace(
            aoi_bytes=aoi_bytes,
            aoi_filename="aoi.geojson",
            region_name="",
            zone_type="dense",
            work_dir=tmp_path / "bad_region",
        )
    with pytest.raises(ValueError):
        dash.prepare_upload_workspace(
            aoi_bytes=aoi_bytes,
            aoi_filename="aoi.geojson",
            region_name="X",
            zone_type="industrial",
            work_dir=tmp_path / "bad_zone",
        )
    with pytest.raises(ValueError):
        dash.prepare_upload_workspace(
            aoi_bytes=b"not geojson",
            aoi_filename="aoi.geojson",
            region_name="X",
            zone_type="dense",
        )
    with pytest.raises(ValueError):
        dash.prepare_upload_workspace(
            aoi_bytes=aoi_bytes,
            aoi_filename="aoi.geojson",
            region_name="X",
            zone_type="dense",
            dem_bytes=b"bukan tiff",
            dem_filename="dem.tif",
        )
    bad_tps = gpd.GeoDataFrame(
        {"tps_id": ["T1"]}, geometry=[Point(105.26, -5.38)], crs=4326
    )
    with pytest.raises(ValueError):
        dash.prepare_upload_workspace(
            aoi_bytes=aoi_bytes,
            aoi_filename="aoi.geojson",
            region_name="X",
            zone_type="dense",
            tps_bytes=bad_tps.to_json().encode("utf-8"),
            tps_filename="tps_points.geojson",
        )

    # Mock orkestrasi Fase 1->4 via monkeypatch nama modul.
    calls = []
    progress = []

    def mock_pipeline(**kwargs):
        calls.append(("pipeline", kwargs))
        Path(kwargs["out_dir"]).mkdir(parents=True, exist_ok=True)
        (Path(kwargs["out_dir"]) / "stage1.txt").write_text("ok", encoding="utf-8")
        return {"stage": "pipeline", "out_dir": kwargs["out_dir"]}

    def mock_spatial(**kwargs):
        calls.append(("spatial", kwargs))
        return {"stage": "spatial", "in_dir": kwargs["in_dir"]}

    def mock_sim(**kwargs):
        calls.append(("simulation", kwargs))
        return {"stage": "simulation", "in_dir": kwargs["in_dir"]}

    def mock_exp(**kwargs):
        calls.append(("experiments", kwargs))
        return {"stage": "experiments", "in_dir": kwargs["in_dir"]}

    monkeypatch.setattr(dash, "run_pipeline", mock_pipeline)
    monkeypatch.setattr(dash, "run_spatial", mock_spatial)
    monkeypatch.setattr(dash, "run_simulation", mock_sim)
    monkeypatch.setattr(dash, "run_experiments", mock_exp)

    result = dash.orchestrate_upload_pipeline(
        workspace,
        n_runs=3,
        days=5,
        seed=7,
        config_path=CONFIG_PATH,
        progress_callback=progress.append,
    )
    assert [name for name, _ in calls] == [
        "pipeline",
        "spatial",
        "simulation",
        "experiments",
    ]
    p_kwargs = calls[0][1]
    assert p_kwargs["aoi_path"] == workspace["aoi_path"]
    assert p_kwargs["dem_path"] == workspace["dem_path"]
    assert p_kwargs["raw_dir"] == workspace["raw_dir"]
    assert p_kwargs["out_dir"] == workspace["out_dir"]
    assert p_kwargs["config_path"] == str(CONFIG_PATH)
    s_kwargs = calls[1][1]
    assert s_kwargs["in_dir"] == workspace["out_dir"]
    sim_kwargs = calls[2][1]
    assert sim_kwargs["days"] == 5 and sim_kwargs["seed"] == 7
    exp_kwargs = calls[3][1]
    assert exp_kwargs["n_runs"] == 3
    assert exp_kwargs["days"] == 5
    assert exp_kwargs["base_seed"] == 7
    assert exp_kwargs["backend"] == "sequential"
    assert exp_kwargs["n_jobs"] == 1
    assert exp_kwargs["config_path"] == str(CONFIG_PATH)
    assert (Path(workspace["out_dir"]) / "stage1.txt").is_file()
    assert result["out_dir"] == workspace["out_dir"]
    assert len(result["logs"]) >= 4
    assert any("Fase 4" in line for line in progress)
    # Tidak menulis ke data/processed repo.
    assert not (ROOT / "data" / "processed" / "stage1.txt").exists()

    # Guard menolak out_dir di folder output repo.
    bad_ws = dict(workspace)
    bad_ws["out_dir"] = str(ROOT / "data" / "processed")
    with pytest.raises(ValueError):
        dash.orchestrate_upload_pipeline(bad_ws)
    with pytest.raises(ValueError):
        dash.orchestrate_upload_pipeline(workspace, n_runs=0)
    bad_zone_ws = dict(workspace)
    bad_zone_ws["zone_type"] = "invalid"
    with pytest.raises(ValueError):
        dash.orchestrate_upload_pipeline(bad_zone_ws)


# ------------------------------------------------------------- 11. AppTest smoke
def test_dashboard_imports_cleanly():
    assert callable(dash.main)
    folders = dash.discover_folders()
    assert folders
    assert any("processed_pilot_dense" in f["path"] for f in folders)
    # Helper murni dapat dipanggil tanpa runtime Streamlit.
    assert dash.fmt_num(None) == "N/A"
    assert dash.validate_zone_type("DENSE") == "dense"
    with pytest.raises(ValueError):
        dash.validate_zone_type("industrial")
    assert dash.folder_signature_token(TANPA_DEM)


def test_dashboard_apptest_smoke():
    from streamlit.testing.v1 import AppTest

    app_path = str(ROOT / "app" / "dashboard.py")
    at = AppTest.from_file(app_path, default_timeout=180)
    at.run()
    assert not at.exception
    assert len(at.tabs) == 4
    # 5 layer checkbox + randomize_initial_storage (v2.3)
    assert len(at.sidebar.checkbox) == 6
    assert len(at.sidebar.slider) >= 9
    assert len(at.sidebar.selectbox) >= 3  # folder, skenario, rain_mode
    assert any("Parameter v2.3" in (el.value or "") for el in at.subheader)
    labels = [el.label for el in at.get("download_button")]
    assert any("risk_map.geojson" in label for label in labels)
    assert any("mc_summary.csv" in label for label in labels)

    # Folder dinamis sesuai discover_folders (urutan sama dengan options).
    folders = dash.discover_folders()
    idx_by_name = {
        Path(f["path"]).name: idx for idx, f in enumerate(folders)
    }

    # Tanpa DEM: fallback aman, MC belum tersedia.
    at.sidebar.selectbox[0].select_index(idx_by_name["processed_tanpa_dem"]).run()
    assert not at.exception
    infos = " ".join(el.value for el in at.info)
    assert "DEM tidak tersedia" in infos or "MC belum tersedia" in infos
    mc_buttons = [
        el for el in at.get("download_button") if "mc_summary.csv" in el.label
    ]
    assert mc_buttons and getattr(mc_buttons[0], "disabled", False) is True

    # Pilot + skenario S1.
    at.sidebar.selectbox[0].select_index(idx_by_name["processed_pilot_dense"]).run()
    at.sidebar.selectbox[1].select_index(1).run()
    assert not at.exception
    dl_labels = [el.label for el in at.get("download_button")]
    assert any("bottleneck_map.geojson" in label for label in dl_labels)
    assert any("isochrones.geojson" in label for label in dl_labels)

    # data/processed (hanya Fase 1–2, 44k risiko): tanpa crash, tanpa MC, unduhan MC nonaktif.
    # Matikan isochrone pada smoke test agar tetap cepat (layer tetap diuji di pilot).
    for cb in at.checkbox:
        if cb.label == "Isochrone 50/100/200 m":
            cb.set_value(False)
    at.sidebar.selectbox[0].select_index(idx_by_name["processed"]).run()
    assert not at.exception
    assert any("MC belum tersedia" in el.value for el in at.info)
    mc_buttons_proc = [
        el
        for el in at.get("download_button")
        if "mc_summary.csv" in el.label
    ]
    assert mc_buttons_proc and getattr(mc_buttons_proc[0], "disabled", False) is True

    # Pilot v2.3 (jika folder tersedia): S0-S7, KPI dinamis, panel v2.3.
    if "processed_pilot_dense_v2.3" in idx_by_name:
        at.sidebar.selectbox[0].select_index(
            idx_by_name["processed_pilot_dense_v2.3"]
        ).run()
        assert not at.exception
        scenario_opts = [opt for opt in at.sidebar.selectbox[1].options]
        assert any(str(opt).startswith("S7") for opt in scenario_opts)
        assert any("Parameter v2.3" in (el.value or "") for el in at.subheader)
        # Mode KPI dinamis tersedia untuk output v2.3.
        assert any(el.label == "Mode KPI" for el in at.radio)
