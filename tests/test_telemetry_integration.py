"""Tes integrasi telemetri, recency, fallback TPS, burn-in, regions, analysis & sensitivity."""
from __future__ import annotations

import copy
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point

from src.experiments.analysis import (
    build_convergence_frame,
    build_paired_differences_frame,
    build_scenario_coverage,
    paired_diff_stats,
)
from src.experiments.sensitivity import (
    SENSITIVITY_COLUMNS,
    run_sensitivity_analysis,
)
from src.regions import (
    list_aoi_regions,
    read_region_metadata,
    split_aoi_by_region,
    validate_tps_availability,
)
from src.simulation.model import WasteSimulationModel
from src.simulation.telemetry import EVENT_COLUMNS, RAW_EVENT_COLUMNS, RIVER_DAILY_COLUMNS, TPS_DAILY_COLUMNS

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "default_params.yaml"

import app.dashboard as dash  # noqa: E402


def _params() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _empty_tps():
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )


def _empty_river():
    return gpd.GeoDataFrame(
        {
            "segment_id": pd.Series(dtype="str"),
            "downstream_segment_id": pd.Series(dtype="object"),
            "is_bottleneck_candidate": pd.Series(dtype="bool"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )


def _households(rows, geoms):
    return gpd.GeoDataFrame(rows, geometry=geoms, crs=32748)


def _single_household(**overrides):
    row = {
        "building_id": "H1",
        "est_occupants": 4,
        "weight": 1,
        "d_eff_tps": 100.0,
        "d_eff_sungai": 200.0,
        "nearest_tps_id": "TPS1",
        "nearest_river_segment_id": "S1",
    }
    row.update(overrides)
    return _households([row], [Point(0.0, 0.0)])


def _single_tps(capacity=1000.0, pickup_interval=2, positions=None):
    if positions is None:
        positions = [Point(0.0, 0.0)]
    return gpd.GeoDataFrame(
        {
            "tps_id": [f"TPS{i + 1}" for i in range(len(positions))],
            "capacity_kg": [float(capacity)] * len(positions),
            "pickup_interval": [int(pickup_interval)] * len(positions),
        },
        geometry=positions,
        crs=32748,
    )


def _single_river():
    return gpd.GeoDataFrame(
        {
            "segment_id": ["S1"],
            "downstream_segment_id": [None],
            "is_bottleneck_candidate": [True],
        },
        geometry=[LineString([(0.0, 0.0), (10.0, 0.0)])],
        crs=32748,
    )


# --------------------------------------------------------------- telemetri model
def test_model_telemetry_frames_and_record_events():
    model = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _single_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    model.run(4)
    ev = model.get_events_frame()
    assert list(ev.columns) == EVENT_COLUMNS
    td = model.get_tps_daily_frame()
    assert list(td.columns) == TPS_DAILY_COLUMNS
    rd = model.get_river_daily_frame()
    assert list(rd.columns) == RIVER_DAILY_COLUMNS
    frames = model.get_telemetry_frames()
    assert set(frames.keys()) == {"events", "tps_daily", "river_daily"}
    if not ev.empty:
        assert set(ev["action"].dropna().unique()) <= {"tps", "river", "overflow"}
    if not td.empty:
        assert (td["day"] >= 1).all()

    model2 = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _single_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    model2.record_river_disposal(1, 5.0, "S1")
    model2.record_tps_disposal(1, 2.0, tps_id="TPS1")
    ev2 = model2.get_events_frame()
    assert list(ev2.columns) == EVENT_COLUMNS
    assert set(ev2["action"].unique()) == {"river", "tps"}
    assert set(ev2["target_id"].dropna().unique()) == {"S1", "TPS1"}
    assert set(ev2["target_type"].dropna().unique()) == {"river", "tps"}


def test_model_telemetry_disabled_has_no_rows(tmp_path):
    model = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _single_river(),
        _params(),
        zone_type="dense",
        seed=42,
        telemetry=False,
    )
    model.run(2)
    ev = model.get_events_frame()
    assert ev.empty
    assert list(ev.columns) == EVENT_COLUMNS
    assert model.get_tps_daily_frame().empty
    assert model.get_river_daily_frame().empty


# ------------------------------------------------------------------- recency
def test_initial_waste_in_range_and_summary_total():
    model = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _empty_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    agent = model.household_agents[0]
    cap = float(agent.storage_capacity_kg)
    assert 0.0 <= agent.current_waste_kg <= cap
    summary = model.get_summary()
    assert "total_waste_initial_kg" in summary
    assert summary["total_waste_initial_kg"] == pytest.approx(
        sum(float(a.current_waste_kg) for a in model.household_agents)
    )
# ------------------------------------------------------------------- recency
def test_update_subjective_norms_recency_decay():
    rows = [
        {
            "building_id": "H0",
            "est_occupants": 4,
            "weight": 1,
            "d_eff_tps": float("inf"),
            "d_eff_sungai": float("inf"),
            "nearest_tps_id": None,
            "nearest_river_segment_id": None,
        },
        {
            "building_id": "H1",
            "est_occupants": 4,
            "weight": 1,
            "d_eff_tps": float("inf"),
            "d_eff_sungai": float("inf"),
            "nearest_tps_id": None,
            "nearest_river_segment_id": None,
        },
        {
            "building_id": "H2",
            "est_occupants": 4,
            "weight": 1,
            "d_eff_tps": float("inf"),
            "d_eff_sungai": float("inf"),
            "nearest_tps_id": None,
            "nearest_river_segment_id": None,
        },
    ]
    households = _households(rows, [Point(0.0, 0.0), Point(10.0, 0.0), Point(0.0, 20.0)])
    params = _params()
    model = WasteSimulationModel(
        households, _empty_tps(), _empty_river(), params, zone_type="dense", seed=42
    )
    agents = {a.building_id: a for a in model.household_agents}
    agents["H1"].last_action = "tps"
    agents["H1"].last_action_day = 20  # current day
    agents["H2"].last_action = "river"
    agents["H2"].last_action_day = 6  # age 14 -> decay 0.5^(14/7)=0.25
    model.day = 20
    model.update_subjective_norms()
    # tps_eff=1, river_eff=0.25 -> 1/(1+0.25)=0.8
    assert agents["H0"].subjective_norm == pytest.approx(0.8)

    # Stale action (age > memory_days=14) diabaikan; komponen netral 0.5 bila semua stale.
    agents["H1"].last_action_day = 0
    agents["H2"].last_action_day = 0
    model.update_subjective_norms()
    assert agents["H0"].subjective_norm == pytest.approx(0.5)


# ------------------------------------------------------------------ fallback TPS
def test_fallback_tps_candidates_deterministic_order():
    tps = _single_tps(
        positions=[
            Point(0.0, 0.0),
            Point(50.0, 0.0),
            Point(100.0, 0.0),
        ]
    )
    model = WasteSimulationModel(
        _single_household(),
        tps,
        _single_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    agent = model.household_agents[0]
    candidates = model.fallback_tps_candidates(agent)
    assert [c.tps_id for c in candidates] == ["TPS2", "TPS3"]
    assert all(c.tps_id != "TPS1" for c in candidates)


# --------------------------------------------------------------------- burn-in
def test_burn_in_runs_without_telemetry_then_resets():
    params = _params()
    params["simulation"]["burn_in_days"] = 2
    model = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _single_river(),
        params,
        zone_type="dense",
        seed=42,
    )
    model.run(3)
    assert model.day == 3
    daily = model.datacollector.get_model_vars_dataframe()
    assert len(daily) == 3
    td = model.get_tps_daily_frame()
    assert len(td) == 3
    assert set(pd.to_numeric(td["day"]).dropna().tolist()) <= {1, 2, 3}
    ev = model.get_events_frame()
    if not ev.empty:
        assert set(pd.to_numeric(ev["day"]).dropna().tolist()) <= {1, 2, 3}


# --------------------------------------------------------------- run_sim outputs
def test_run_sim_writes_telemetry_parquet(tmp_path):
    households = _single_household()
    tps = _single_tps()
    river = _single_river()
    households.to_parquet(tmp_path / "households_spatial.parquet")
    tps.to_parquet(tmp_path / "tps.parquet")
    river.to_parquet(tmp_path / "river_bottleneck.parquet")
    from src.simulation.run_sim import run_simulation

    summary = run_simulation(tmp_path, days=4, seed=42, config_path=CONFIG_PATH)
    assert (tmp_path / "sim_events.parquet").is_file()
    assert (tmp_path / "sim_tps_daily.parquet").is_file()
    assert (tmp_path / "sim_river_daily.parquet").is_file()
    assert summary["outputs"]["events"] == "sim_events.parquet"
    ev = pd.read_parquet(tmp_path / "sim_events.parquet")
    assert list(ev.columns) == list(EVENT_COLUMNS)
    td = pd.read_parquet(tmp_path / "sim_tps_daily.parquet")
    assert list(td.columns) == list(TPS_DAILY_COLUMNS)


# --------------------------------------------------------------------- regions
def _aoi_geojson_bytes() -> bytes:
    aoi = gpd.GeoDataFrame(
        {
            "region_name": ["Kedaton", "Jaga"],
            "zone_type": ["dense", "residential"],
        },
        geometry=[Point(0, 0).buffer(1), Point(5, 5).buffer(1)],
        crs=4326,
    )
    return aoi.to_json().encode("utf-8")


def test_regions_list_and_split(tmp_path):
    data = _aoi_geojson_bytes()
    candidates = list_aoi_regions(data)
    assert len(candidates) >= 1
    parts = split_aoi_by_region(data)
    assert len(parts) >= 1
    for part in parts:
        gdf = gpd.read_file(__import__("io").BytesIO(part["aoi_bytes"]))
        assert "region_name" in gdf.columns
    with open(tmp_path / "run_metadata.json", "w", encoding="utf-8") as f:
        f.write('{"region_name": "uji", "zone_type": "dense", "counts": {"households": 3}}')
    meta = read_region_metadata(tmp_path)
    assert meta["region_name"] == "uji"
    assert meta["has_mc"] is False


def test_validate_tps_availability_requires_point_in_aoi():
    aoi = gpd.GeoDataFrame(
        {"zone_type": ["dense"]},
        geometry=[Point(0, 0).buffer(1)],
        crs=4326,
    )
    empty_tps = _empty_tps()
    with pytest.raises(ValueError):
        validate_tps_availability(aoi, empty_tps)
    tps_in = gpd.GeoDataFrame(
        {"tps_id": ["T1"], "capacity_kg": [100.0], "pickup_interval": [1]},
        geometry=[Point(0, 0)],
        crs=4326,
    )
    result = validate_tps_availability(aoi, tps_in)
    assert result["available"] is True


# ---------------------------------------------------------------- analysis
def test_build_scenario_coverage_pmedian_and_threshold():
    import types

    class FakeSpec:
        def __init__(self, values):
            self.households_spatial = gpd.GeoDataFrame(
                {"d_eff_tps": values}, geometry=gpd.GeoSeries([], crs=32748), crs=32748
            )

    spec = FakeSpec([10.0, 20.0, 60.0, 100.0, float("inf")])
    frame = build_scenario_coverage({"S0": spec})
    row = frame.iloc[0]
    assert row["n_households"] == 4
    assert row["n_within_threshold"] == 2  # 10, 20 <= 50
    assert row["coverage_pct"] == pytest.approx(50.0)
    assert row["median_d_eff_tps"] == pytest.approx(40.0)
    assert row["n_within_median"] == 2  # 10, 20 <= 40
    assert row["p_median_coverage_pct"] == pytest.approx(50.0)


def test_detect_bottleneck_candidates_preserves_cross_downstream():
    from src.spatial.bottleneck import detect_bottleneck_candidates

    rivers = gpd.GeoDataFrame(
        {
            "river_id": ["R1", "R2"],
            "part_id": [0, 0],
            "segment_id": ["A", "B"],
            "segment_seq": [0, 0],
            "length_m": [100.0, 100.0],
            "elev_start": [0.0, 0.0],
            "elev_end": [0.0, 0.0],
            "downstream_segment_id": ["B", None],
            "is_bottleneck_candidate": [False, False],
            "bottleneck_enabled": [True, True],
        },
        geometry=[
            LineString([(0, 0), (100, 0)]),
            LineString([(100, 0), (200, 0)]),
        ],
        crs=32748,
    )
    out = detect_bottleneck_candidates(rivers, has_dem=False, slope_threshold=0.01)
    down = dict(zip(out["segment_id"], out["downstream_segment_id"]))
    assert down["A"] == "B"
    assert pd.isna(down["B"]) or down["B"] is None


def test_build_convergence_and_paired_differences():
    runs_df = pd.DataFrame(
        {
            "scenario": ["S0", "S0", "S1", "S1"],
            "seed": [1, 2, 1, 2],
            "total_waste_to_river_kg": [10.0, 12.0, 8.0, 9.0],
        }
    )
    conv = build_convergence_frame(runs_df, metric="total_waste_to_river_kg")
    assert len(conv) == 4  # n=1 dan n=2 per skenario
    pairs = build_paired_differences_frame(
        runs_df, metric="total_waste_to_river_kg", baseline_key="S0"
    )
    assert len(pairs) == 4  # termasuk baris baseline S0
    assert len(pairs[pairs["scenario"] == "S1"]) == 2
    baseline = runs_df[runs_df["scenario"] == "S0"].set_index("seed")[
        "total_waste_to_river_kg"
    ]
    stats = paired_diff_stats(runs_df, "S1", baseline, metric="total_waste_to_river_kg")
    assert stats[0] == pytest.approx((10.0 + 12.0) / 2 - (8.0 + 9.0) / 2)
    assert len(pairs[pairs["scenario"] == "S1"]) == 2


# ---------------------------------------------------------------- sensitivity
def test_run_sensitivity_analysis_tiny():
    model_frames = (
        _single_household(),
        _single_tps(),
        _empty_river(),
    )
    result = run_sensitivity_analysis(
        households_spatial=model_frames[0],
        tps=model_frames[1],
        river_bottleneck=model_frames[2],
        params=_params(),
        zone_type="dense",
        n_runs=1,
        days=2,
        base_seed=42,
    )
    assert list(result.columns) == SENSITIVITY_COLUMNS
    assert len(result) == 1 + 7 * 2  # baseline + 7 parameter x 2 kondisi
    assert result.iloc[0]["parameter"] == "baseline"


def test_prepare_upload_workspace_splits_multi_region_aoi(tmp_path):
    data = _aoi_geojson_bytes()
    workspaces = dash.prepare_upload_workspace(
        aoi_bytes=data,
        aoi_filename="aoi.geojson",
        region_name="X",
        zone_type="dense",
        work_dir=tmp_path / "upload_multi_ws",
    )
    assert isinstance(workspaces, list)
    assert len(workspaces) == 2
    assert {w["region_name"] for w in workspaces} == {"Kedaton", "Jaga"}


def test_orchestrate_upload_pipeline_accepts_list_of_workspaces(tmp_path, monkeypatch):
    data = _aoi_geojson_bytes()
    ws_list = dash.prepare_upload_workspace(
        aoi_bytes=data,
        aoi_filename="aoi.geojson",
        region_name="X",
        zone_type="dense",
        work_dir=tmp_path / "upload_list",
    )
    assert isinstance(ws_list, list) and len(ws_list) == 2

    calls = []

    def mock_pipeline(**kwargs):
        calls.append("pipeline")
        Path(kwargs["out_dir"]).mkdir(parents=True, exist_ok=True)
        (Path(kwargs["out_dir"]) / "stage1.txt").write_text("ok", encoding="utf-8")
        return {"stage": "pipeline", "out_dir": kwargs["out_dir"]}

    def mock_spatial(**kwargs):
        calls.append("spatial")
        return {"stage": "spatial", "in_dir": kwargs["in_dir"]}

    def mock_sim(**kwargs):
        calls.append("simulation")
        return {"stage": "simulation", "in_dir": kwargs["in_dir"]}

    def mock_exp(**kwargs):
        calls.append("experiments")
        return {"stage": "experiments", "in_dir": kwargs["in_dir"]}

    monkeypatch.setattr(dash, "run_pipeline", mock_pipeline)
    monkeypatch.setattr(dash, "run_spatial", mock_spatial)
    monkeypatch.setattr(dash, "run_simulation", mock_sim)
    monkeypatch.setattr(dash, "run_experiments", mock_exp)

    result = dash.orchestrate_upload_pipeline(
        ws_list,
        n_runs=1,
        days=1,
        seed=1,
        config_path=CONFIG_PATH,
        progress_callback=None,
    )
    assert len(result["logs"]) == 16  # 8 log per wilayah x 2 wilayah
    assert result["out_dir"] is not None
    assert len(result["results"]["pipeline"]) == 2


# ------------------------------------------------------- dashboard helpers
def test_dashboard_day_activity_figure_and_region_frame():
    events = pd.DataFrame(
        {"day": [1, 1, 1], "action": ["tps", "river", "overflow"]}
    )
    fig = dash.get_day_activity_figure(events, 1)
    assert len(fig.data) == 1
    entries = [
        {
            "label": "Wilayah A",
            "summary_df": pd.DataFrame(
                {
                    "scenario": ["S0"],
                    "total_waste_to_river_kg_mean": [10.0],
                    "total_overflow_events_mean": [1.0],
                    "river_reduction_pct_mean": [0.0],
                }
            ),
            "meta": {},
            "path": Path("."),
        }
    ]
    frame = dash.build_region_comparison_frame(entries)
    assert not frame.empty
    assert "river_per_household_kg" in frame.columns


def test_dashboard_load_simulation_telemetry_missing(tmp_path):
    events, tps_daily, river_daily = dash.load_simulation_telemetry(tmp_path)
    assert events is None and tps_daily is None and river_daily is None
