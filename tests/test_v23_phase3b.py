"""Tes Tahap 3b v2.3: integrasi run_spatial menghasilkan kolom drainase."""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from src.spatial.run_spatial import run_spatial

CONFIG = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


def _make_inputs(tmp_path: Path):
    in_dir = tmp_path / "processed"
    in_dir.mkdir(parents=True, exist_ok=True)

    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(6):
        G.add_node(i, x=float(i * 100.0), y=0.0, elevation=10.0 + i)
    for u, v in zip(range(5), range(1, 6)):
        G.add_edge(u, v, key=0, length=100.0, grade=0.0)
    ox.io.save_graphml(G, in_dir / "road_network.graphml")

    households = gpd.GeoDataFrame(
        {
            "building_id": [f"H{i}" for i in range(6)],
            "est_occupants": [4] * 6,
            "street_node": list(range(6)),
            "snap_distance_m": [0.0] * 6,
            "isolated": [False] * 6,
        },
        geometry=gpd.points_from_xy([i * 100.0 for i in range(6)], [0.0] * 6),
        crs=32748,
    )
    households.to_parquet(in_dir / "households.parquet")

    rivers = gpd.GeoDataFrame(
        {
            "river_id": ["R1"] * 2,
            "part_id": [0, 0],
            "segment_id": ["S0", "S1"],
            "segment_seq": [0, 1],
            "length_m": [100.0, 100.0],
            "river_name": ["Uji"] * 2,
            "water_type": ["stream"] * 2,
            "flow_order": [0, 1],
            "elev_start": [16.0, 15.0],
            "elev_end": [15.0, 14.0],
            "slope": [-0.01, -0.01],
            "downstream_segment_id": ["S1", None],
            "elev_up": [16.0, 15.0],
            "elev_down": [15.0, 14.0],
            "flow_slope": [-0.01, -0.01],
            "is_bottleneck_candidate": [False, False],
            "bottleneck_enabled": [True, True],
        },
        geometry=[LineString([(0.0, 300.0), (100.0, 300.0)]), LineString([(100.0, 300.0), (200.0, 300.0)])],
        crs=32748,
    )
    rivers.to_parquet(in_dir / "river.parquet")

    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["T1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [0],
            "snap_distance_m": [0.0],
            "isolated": [False],
        },
        geometry=[Point(0.0, 0.0)],
        crs=32748,
    )
    tps.to_parquet(in_dir / "tps.parquet")

    # drains kosong berskema (region_drain_mode = proxy)
    drains = gpd.GeoDataFrame(
        {"drain_id": pd.Series(dtype="str"), "waterway": pd.Series(dtype="str")},
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    drains.to_parquet(in_dir / "drains.parquet")

    meta = {
        "has_dem": True,
        "counts": {"households": 6, "tps": 1},
    }
    (in_dir / "run_metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return in_dir


def test_run_spatial_integration_adds_drainage_columns(tmp_path):
    in_dir = _make_inputs(tmp_path)
    out_meta = run_spatial(in_dir, CONFIG)

    hh = gpd.read_parquet(in_dir / "households_spatial.parquet")
    for col in (
        "d_eff_selokan",
        "drain_source",
        "drain_target_river_segment_id",
        "catchment_source",
        "drain_slope_proxy",
    ):
        assert col in hh.columns, f"kolom {col} hilang"

    # drains kosong -> seluruh wilayah proxy 10 m
    assert set(hh["drain_source"]) == {"proxy"}
    assert np.allclose(hh["d_eff_selokan"].to_numpy(dtype=float), 10.0)

    tps = gpd.read_parquet(in_dir / "tps.parquet")
    assert "overflow_target_river_segment_id" in tps.columns
    assert "catchment_source" in tps.columns

    meta = json.loads((in_dir / "spatial_metadata.json").read_text(encoding="utf-8"))
    assert meta["drain_source_summary"] == {"proxy": 6}


def test_run_spatial_without_drains_file_still_works(tmp_path):
    in_dir = _make_inputs(tmp_path)
    (in_dir / "drains.parquet").unlink()
    run_spatial(in_dir, CONFIG)
    hh = gpd.read_parquet(in_dir / "households_spatial.parquet")
    assert set(hh["drain_source"]) == {"proxy"}
