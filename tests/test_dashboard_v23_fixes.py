"""Tes regresi audit dashboard v2.3 & ekspor S4–S7."""
from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.dashboard as dash  # noqa: E402
from app.ui import panels, sidebar  # noqa: E402
from src.export.gis_exporter import (  # noqa: E402
    DEFAULT_CONFIG,
    V23_CONFIG,
    _resolve_config_path,
    export_all_gis,
)
from src.export.run_export import build_parser, parse_distances  # noqa: E402
from src.spatial.network_analysis import compute_drain_distances  # noqa: E402


def _line_graph(n_nodes: int = 5):
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(1, n_nodes + 1):
        G.add_node(i, x=float((i - 1) * 100.0), y=0.0)
    for i in range(1, n_nodes):
        G.add_edge(i, i + 1, length=100.0, grade=0.0)
        G.add_edge(i + 1, i, length=100.0, grade=0.0)
    return G


def _model_fixture():
    G = _line_graph(5)
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "street_node": [5],
            "snap_distance_m": [0.0],
            "isolated": [False],
            "overflow_target_river_segment_id": ["SEG1"],
            "catchment_source": ["road_flat_proxy"],
            "drain_slope_proxy": [0.0],
        },
        geometry=[Point(400.0, 0.0)],
        crs=32748,
    )
    households = gpd.GeoDataFrame(
        {
            "building_id": [f"H{i}" for i in range(1, 5)],
            "est_occupants": [4] * 4,
            "street_node": [1, 2, 3, 4],
            "snap_distance_m": [0.0] * 4,
            "isolated": [False] * 4,
            "weight": [1] * 4,
            "is_super_agent": [False] * 4,
            "d_eff_tps": [400.0, 300.0, 200.0, 100.0],
            "d_eff_sungai": [50.0, 150.0, 250.0, 350.0],
            "nearest_tps_id": ["TPS1"] * 4,
            "nearest_river_segment_id": ["SEG1"] * 4,
            "d_eff_selokan": [10.0] * 4,
            "drain_source": ["proxy"] * 4,
            "drain_target_river_segment_id": ["SEG1"] * 4,
            "drain_slope_proxy": [0.0] * 4,
            "has_door_to_door": [False] * 4,
            "allow_burning": [False] * 4,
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
    return G, households, tps, river


def test_export_all_gis_accepts_s4_to_s7_and_resolves_config(tmp_path):
    pilot_v23 = ROOT / "data" / "processed_pilot_dense_v2.3"
    if not pilot_v23.is_dir():
        pytest.skip("folder pilot v2.3 tidak tersedia")
    assert _resolve_config_path(pilot_v23) == V23_CONFIG
    assert _resolve_config_path(ROOT / "data" / "processed_pilot_dense") == DEFAULT_CONFIG
    for scenario in ("S4", "S5", "S6", "S7"):
        outputs = export_all_gis(
            pilot_v23,
            out_dir=tmp_path / scenario,
            scenario=scenario,
            distances_m=[50],
        )
        assert set(outputs) == {
            "risk_map",
            "recommended_tps",
            "bottleneck_map",
            "isochrones",
        }
        assert all(Path(path).is_file() for path in outputs.values())
        rec = gpd.read_file(outputs["recommended_tps"])
        recommended_rows = rec[rec["is_recommended"].astype(bool)]
        assert not recommended_rows["active_in_scenario"].astype(bool).any()


def test_export_cli_s7_and_finite_distances():
    args = build_parser().parse_args(["--in-dir", "x", "--scenario", "S7"])
    assert args.scenario == "S7"
    with pytest.raises(ValueError):
        parse_distances("inf")
    with pytest.raises(ValueError):
        parse_distances("50,nan")


def test_orchestrate_upload_list_forwards_runners(tmp_path):
    calls = []

    def make_runner(kind):
        def runner(**kwargs):
            calls.append((kind, kwargs))
            if kind == "pipeline":
                out = Path(kwargs["out_dir"])
                out.mkdir(parents=True, exist_ok=True)
                (out / "ok.txt").write_text("ok", encoding="utf-8")
            return {"kind": kind}

        return runner

    workspaces = []
    for idx, region in enumerate(("Kelurahan A", "Kelurahan B"), start=1):
        work = tmp_path / f"work{idx}"
        raw = work / "raw"
        out = work / "processed"
        inp = work / "input"
        for directory in (raw, out, inp):
            directory.mkdir(parents=True, exist_ok=True)
        aoi = inp / "aoi.geojson"
        aoi.write_text("{}", encoding="utf-8")
        workspaces.append(
            {
                "work_dir": str(work),
                "raw_dir": str(raw),
                "out_dir": str(out),
                "input_dir": str(inp),
                "aoi_path": str(aoi),
                "dem_path": None,
                "tps_path": None,
                "region_name": region,
                "zone_type": "dense",
            }
        )

    result = dash.orchestrate_upload_pipeline(
        workspaces,
        n_runs=1,
        days=1,
        seed=1,
        config_path=dash.CONFIG_PATH,
        pipeline_runner=make_runner("pipeline"),
        spatial_runner=make_runner("spatial"),
        simulation_runner=make_runner("simulation"),
        experiments_runner=make_runner("experiments"),
    )
    assert len(result["workspaces"]) == 2
    assert [entry["region_name"] for entry in result["workspaces"]] == [
        "Kelurahan A",
        "Kelurahan B",
    ]
    assert [entry["out_dir"] for entry in result["workspaces"]] == [
        ws["out_dir"] for ws in workspaces
    ]
    assert [kind for kind, _ in calls].count("pipeline") == 2
    assert all(
        (Path(entry["out_dir"]) / "ok.txt").is_file()
        for entry in result["workspaces"]
    )
    assert len(result["logs"]) == 16


def test_live_result_matches_folder_and_scenario(tmp_path):
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    res = {"folder": str(folder_a), "scenario": "S0"}
    assert dash.live_result_matches(res, folder_a, "S0")
    assert not dash.live_result_matches(res, folder_b, "S0")
    assert not dash.live_result_matches(res, folder_a, "S1")
    assert not dash.live_result_matches(None, folder_a, "S0")


def test_available_event_days_deduplicates():
    frame = pd.DataFrame({"day": [1, 1, 2, 2, 2, 3]})
    assert dash.available_event_days(frame) == [1, 2, 3]
    assert dash.available_event_days(None) == []


def test_prepare_live_scenario_recomputes_drain_proxy():
    G, households, tps, river = _model_fixture()
    params = dash.load_config(dash.CONFIG_PATH)
    params["drainage"] = dict(
        params.get("drainage", {}),
        proxy_drain_road_m=40.0,
        proxy_drain_isolated_m=30.0,
    )
    low = dash.prepare_live_scenario(
        scenario_name="S0",
        households_spatial=households.copy(),
        tps=tps.copy(),
        river_bottleneck=river.copy(),
        G=G,
        params=params,
        zone_type="dense",
        drains=None,
    )
    assert np.allclose(
        low["households_spatial"]["d_eff_selokan"].to_numpy(dtype=float), 40.0
    )
    params_high = dash.load_config(dash.CONFIG_PATH)
    params_high["drainage"] = dict(
        params_high.get("drainage", {}),
        proxy_drain_road_m=85.0,
        proxy_drain_isolated_m=30.0,
    )
    high = dash.prepare_live_scenario(
        scenario_name="S0",
        households_spatial=households.copy(),
        tps=tps.copy(),
        river_bottleneck=river.copy(),
        G=G,
        params=params_high,
        zone_type="dense",
        drains=None,
    )
    values = high["households_spatial"]["d_eff_selokan"].to_numpy(dtype=float)
    assert np.allclose(values, 85.0)
    assert not np.allclose(
        low["households_spatial"]["d_eff_selokan"].to_numpy(dtype=float), values
    )


def test_drain_distances_osm_isolated_fallback_not_overwritten():
    G = _line_graph(4)
    drains = gpd.GeoDataFrame(
        {"drain_id": ["D0", "D1", "D2"], "waterway": ["drain"] * 3},
        geometry=[
            LineString([(-5, 0), (5, 0)]),
            LineString([(95, 0), (105, 0)]),
            LineString([(295, 0), (305, 0)]),
        ],
        crs=32748,
    )
    hh = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2", "H3", "ISO"],
            "street_node": [1, 2, 3, 999],
            "snap_distance_m": [0.0, 0.0, 0.0, 100.0],
            "isolated": [False, False, False, True],
        },
        geometry=[
            Point(0.0, 0.0),
            Point(100.0, 0.0),
            Point(300.0, 0.0),
            Point(301.0, 2.0),
        ],
        crs=32748,
    )
    out = compute_drain_distances(
        hh,
        drains,
        G,
        drainage_params={"proxy_drain_isolated_m": 30.0},
        beta=0.0,
    )
    assert out["drain_source"].iloc[:3].eq("osm").all()
    assert out["d_eff_selokan"].iloc[3] == pytest.approx(2.0 * 1.3)
    assert np.isinf(out["d_eff_drain_osm"].iloc[3])
    empty = compute_drain_distances(hh, None, G)
    assert "d_eff_drain_osm" in empty.columns
    assert np.isinf(empty["d_eff_drain_osm"]).all()
    missing_id = compute_drain_distances(
        hh, drains.drop(columns=["drain_id"]), G, beta=0.0
    )
    assert set(missing_id["drain_source"]).issubset({"osm", "proxy"})


def test_comparison_frame_rounding_and_sidebar_default():
    entries = [
        {
            "label": "Wilayah A (v2.3)",
            "summary_df": pd.DataFrame(
                {
                    "scenario": ["S0"],
                    "total_waste_to_river_kg_mean": [10.123456],
                    "total_overflow_events_mean": [1.987654],
                    "river_reduction_pct_mean": [0.0],
                }
            ),
            "meta": {"households": 100},
            "path": ROOT / "data" / "processed_pilot_dense_v2.3",
        }
    ]
    frame = dash.build_region_comparison_frame(entries)
    assert frame["total_waste_to_river_kg_mean"].iloc[0] == pytest.approx(10.12)
    assert frame["total_overflow_events_mean"].iloc[0] == pytest.approx(1.99)
    legacy = str(ROOT / "data" / "processed_pilot_dense")
    v23 = str(ROOT / "data" / "processed_pilot_dense_v2.3")
    assert sidebar._default_folder_path([legacy, v23]) == v23


def test_scenario_colors_cover_s0_to_s7():
    summary = pd.DataFrame(
        {
            "scenario": list("S0 S1 S2 S3 S4 S5 S6 S7".split()),
            "total_waste_to_river_kg_mean": [1.0] * 8,
            "total_waste_to_river_kg_std": [0.1] * 8,
        }
    )
    bar = dash.build_bar_figure(summary, "total_waste_to_river_kg")
    bar_colors = list(bar.data[0].marker.color)
    assert len(set(bar_colors)) == 8
    daily = pd.DataFrame(
        {
            "day": [1] * 8,
            "scenario": list("S0 S1 S2 S3 S4 S5 S6 S7".split()),
            "waste_to_river_kg_mean": [1.0] * 8,
        }
    )
    fig = dash.build_daily_figure(daily)
    line_colors = [
        trace.line.color for trace in fig.data if trace.name and "(mean)" in trace.name
    ]
    assert len(set(line_colors)) == 8


def test_render_live_result_shows_v23_metrics(monkeypatch):
    rendered = []

    class DummyCol:
        def metric(self, label, value):
            rendered.append((label, value))

    class DummySt:
        def markdown(self, *args, **kwargs):
            rendered.append(("markdown", args[0] if args else ""))

        def caption(self, *args, **kwargs):
            return None

        def columns(self, n):
            return [DummyCol() for _ in range(n)]

    monkeypatch.setattr(panels, "st", DummySt())
    panels.render_live_result(
        {
            "folder": str(ROOT / "data" / "processed_pilot_dense_v2.3"),
            "scenario": "S5",
            "summary": {
                "total_waste_generated_kg": 100.0,
                "total_waste_to_river_kg": 10.0,
                "total_overflow_events": 2.0,
                "river_disposal_share": 0.1,
                "total_direct_river_waste_kg": 4.0,
                "total_indirect_washoff_kg": 6.0,
                "total_drain_disposed_kg": 3.0,
                "total_trash_rack_captured_kg": 1.5,
            },
            "effective": {"tpb_weights": {}},
        }
    )
    labels = [label for label, _ in rendered]
    assert "Sampah Langsung ke Sungai (kg)" in labels
    assert "Wash-off ke Sungai (kg)" in labels
    assert "Sampah ke Drain (kg)" in labels
    assert "Ditangkap Trash Rack (kg)" in labels
