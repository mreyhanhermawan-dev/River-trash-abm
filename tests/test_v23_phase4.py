"""Tes Tahap 4 v2.3: skenario S0-S7, agregasi MC, sensitivitas, benchmark."""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point

from src.experiments.monte_carlo import (
    V23_SUMMARY_METRICS,
    run_monte_carlo,
)
from src.experiments.sensitivity import (
    PARAMETER_SPECS,
    V23_PARAMETER_SPECS,
    _apply_parameter,
    run_sensitivity_analysis,
)
from src.simulation.model import WasteSimulationModel
from src.simulation.scenarios import ScenarioSpec, build_scenarios

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


def _params(model_version: str | None = "v2.3") -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        params = yaml.safe_load(f)
    if model_version is None:
        params.pop("model_version", None)
        params.pop("nested_softmax", None)
    else:
        params["model_version"] = model_version
    return params


def _line_graph(n_nodes: int = 5):
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(1, n_nodes + 1):
        G.add_node(i, x=float((i - 1) * 100.0), y=0.0)
    for i in range(1, n_nodes):
        G.add_edge(i, i + 1, length=100.0, grade=0.0)
        G.add_edge(i + 1, i, length=100.0, grade=0.0)
    return G


def _fixture():
    G = _line_graph(5)
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "nama_tps": ["TPS Eksisting"],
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
            "est_occupants": [4, 4, 4, 4],
            "street_node": [1, 2, 3, 4],
            "snap_distance_m": [0.0, 0.0, 0.0, 0.0],
            "isolated": [False, False, False, False],
            "weight": [1, 1, 1, 1],
            "is_super_agent": [False, False, False, False],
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


def test_build_scenarios_v23_returns_s0_to_s7():
    G, households, tps, river = _fixture()
    scenarios = build_scenarios(
        households, tps, river, G, _params("v2.3"), zone_type="dense", n_new_tps=1
    )
    assert list(scenarios.keys()) == ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]

    def rain(name):
        return scenarios[name].params.get("rain", {})

    assert rain("S0").get("mode", "off") == "off"
    assert rain("S1").get("mode", "off") == "off"
    assert rain("S2").get("mode", "off") == "off"
    assert rain("S3").get("mode", "off") == "off"
    assert (scenarios["S2"].tps["pickup_interval"] == 1).all()

    assert scenarios["S4"].params["door_to_door_coverage"] == pytest.approx(1.0)
    assert rain("S4")["mode"] == "off"
    assert float(rain("S4")["trash_rack_efficiency"]) == pytest.approx(0.0)

    assert rain("S5")["mode"] == "stochastic"
    assert scenarios["S5"].params["rain_mode"] == "stochastic"
    assert float(rain("S5")["trash_rack_efficiency"]) == pytest.approx(0.0)

    assert rain("S6")["mode"] == "stochastic"
    assert float(rain("S6")["trash_rack_efficiency"]) == pytest.approx(0.75)

    assert scenarios["S7"].params["door_to_door_coverage"] == pytest.approx(1.0)
    assert rain("S7")["mode"] == "stochastic"
    assert float(rain("S7")["trash_rack_efficiency"]) == pytest.approx(0.75)


def test_build_scenarios_legacy_v15_keeps_s0_to_s3():
    G, households, tps, river = _fixture()
    legacy = _params(None)
    scenarios = build_scenarios(
        households, tps, river, G, legacy, zone_type="dense", n_new_tps=1
    )
    assert list(scenarios.keys()) == ["S0", "S1", "S2", "S3"]


def test_v23_monte_carlo_aggregates_v23_metrics():
    G, households, tps, river = _fixture()
    params = _params("v2.3")
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense", n_new_tps=1
    )
    subset = {"S0": scenarios["S0"], "S5": scenarios["S5"]}
    result = run_monte_carlo(
        subset,
        zone_type="dense",
        n_runs=2,
        days=3,
        base_seed=42,
        backend="sequential",
    )
    summary = result["summary_df"]
    for metric in V23_SUMMARY_METRICS:
        assert f"{metric}_mean" in summary.columns
        assert f"{metric}_std" in summary.columns
    assert summary["max_mass_balance_error_kg_mean"].max() < 1e-6
    runs = result["runs_df"]
    assert set(runs["scenario"]) == {"S0", "S5"}
    assert len(runs) == 4


def test_v23_sensitivity_applies_all_parameters():
    from src.experiments.sensitivity import _V23_PARAM_PATHS

    base = _params("v2.3")
    for spec in V23_PARAMETER_SPECS:
        name = spec["name"]
        relative = bool(spec.get("relative", False))
        if "values" in spec:
            for value in spec["values"]:
                new_params, effective = _apply_parameter(
                    base,
                    "dense",
                    name,
                    delta=0.0,
                    value_override=float(value),
                    relative=relative,
                )
                assert effective == pytest.approx(float(value))
                assert name not in base or base[name] == pytest.approx(
                    base[name]
                )
                if name in _V23_PARAM_PATHS:
                    section, key, _ = _V23_PARAM_PATHS[name]
                    assert new_params[section][key] == pytest.approx(float(value))
                assert new_params[name] == pytest.approx(float(value))
                # Parameter yang diubah tidak boleh memodifikasi dict asli.
                assert base.get(name) == new_params.get(name) or base.get(name) is None
        else:
            delta = abs(float(spec["delta"]))
            for sign in (-1.0, 1.0):
                new_params, effective = _apply_parameter(
                    base, "dense", name, delta=sign * delta, relative=relative
                )
                assert np.isfinite(effective)
                assert new_params is not base
                if name == "door_to_door_coverage":
                    assert new_params["zone_profiles"]["dense"][
                        "door_to_door_coverage"
                    ] == pytest.approx(effective)
                else:
                    section, key, _ = _V23_PARAM_PATHS[name]
                    assert new_params[section][key] == pytest.approx(effective)
                assert new_params[name] == pytest.approx(effective)


def test_v23_sensitivity_run_includes_all_v23_params(tmp_path):
    G, households, tps, river = _fixture()
    params = _params("v2.3")
    result = run_sensitivity_analysis(
        households_spatial=households.iloc[[0]].copy(),
        tps=tps,
        river_bottleneck=river,
        params=params,
        zone_type="dense",
        n_runs=1,
        days=2,
        base_seed=42,
    )
    expected_rows = 1
    for spec in [*PARAMETER_SPECS, *V23_PARAMETER_SPECS]:
        expected_rows += len(spec["values"]) if "values" in spec else 2
    assert len(result) == expected_rows
    assert result.iloc[0]["parameter"] == "baseline"
    assert set(V23_PARAMETER_SPECS[0]["name"] for _ in [0]) <= set(result["parameter"])

    # Jalur legacy tetap hanya 7 parameter lama.
    legacy = run_sensitivity_analysis(
        households_spatial=households.iloc[[0]].copy(),
        tps=tps,
        river_bottleneck=river,
        params=_params(None),
        zone_type="dense",
        n_runs=1,
        days=1,
        base_seed=42,
    )
    assert len(legacy) == 1 + len(PARAMETER_SPECS) * 2


def test_v23_sensitivity_values_override_stored_in_section():
    base = _params("v2.3")
    new_params, effective = _apply_parameter(
        base, "dense", "washoff_base_rate", delta=0.20, relative=True
    )
    assert effective == pytest.approx(0.40 * 1.20)
    assert new_params["washoff_base_rate"] == pytest.approx(0.48)
    assert new_params["rain"]["washoff_base_rate"] == pytest.approx(0.48)


def test_v23_benchmark_30_runs_1000_agents_30_days():
    n = 1000
    cols = 50
    xs = np.tile(np.arange(cols, dtype=float) * 10.0, n // cols)
    ys = np.repeat(np.arange(n // cols, dtype=float) * 10.0, cols)
    idx = np.arange(n)
    households = gpd.GeoDataFrame(
        {
            "building_id": [f"H{i:04d}" for i in range(n)],
            "est_occupants": np.full(n, 4.0),
            "weight": np.ones(n),
            "is_super_agent": np.zeros(n, dtype=bool),
            "street_node": idx,
            "snap_distance_m": np.zeros(n),
            "isolated": np.zeros(n, dtype=bool),
            "d_eff_tps": 100.0 + (idx % 100) * 5.0,
            "d_eff_sungai": 200.0 + (idx % 80) * 4.0,
            "nearest_tps_id": ["TPS1"] * n,
            "nearest_river_segment_id": [f"SEG-{i % 10:02d}" for i in idx],
            "d_eff_selokan": np.full(n, 10.0),
            "drain_source": ["proxy"] * n,
            "drain_target_river_segment_id": [f"SEG-{i % 10:02d}" for i in idx],
            "drain_slope_proxy": np.zeros(n),
            "has_door_to_door": np.zeros(n, dtype=bool),
            "allow_burning": np.zeros(n, dtype=bool),
        },
        geometry=[Point(x, y) for x, y in zip(xs, ys)],
        crs=32748,
    )
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1e9],
            "pickup_interval": [2],
            "street_node": [0],
            "snap_distance_m": [0.0],
            "isolated": [False],
            "overflow_target_river_segment_id": ["SEG-00"],
        },
        geometry=[Point(0.0, 0.0)],
        crs=32748,
    )
    river = gpd.GeoDataFrame(
        {
            "segment_id": [f"SEG-{i:02d}" for i in range(10)],
            "downstream_segment_id": [
                f"SEG-{i + 1:02d}" if i < 9 else None for i in range(10)
            ],
            "is_bottleneck_candidate": [i % 2 == 0 for i in range(10)],
            "water_type": ["stream"] * 10,
        },
        geometry=[
            LineString([(i * 10.0, 0.0), ((i + 1) * 10.0, 0.0)]) for i in range(10)
        ],
        crs=32748,
    )
    spec = ScenarioSpec(
        name="S0",
        label="Baseline",
        description="Benchmark v2.3 1000 agen.",
        households_spatial=households,
        tps=tps,
        river_bottleneck=river,
        params=_params("v2.3"),
        recommended_tps=tps.iloc[0:0].copy(),
    )
    t0 = time.perf_counter()
    result = run_monte_carlo(
        {"S0": spec},
        zone_type="dense",
        n_runs=30,
        days=30,
        base_seed=42,
        backend="sequential",
        n_jobs=1,
    )
    elapsed = time.perf_counter() - t0
    assert len(result["runs_df"]) == 30
    assert result["backend"] == "sequential"
    assert result["n_jobs"] == 1
    assert result["duration_s"] < 30.0
    assert elapsed < 30.0


def test_monte_carlo_sequential_and_loky_deterministic_match():
    G, households, tps, river = _fixture()
    scenarios = build_scenarios(
        households, tps, river, G, _params("v2.3"), zone_type="dense", n_new_tps=1
    )
    common = dict(zone_type="dense", n_runs=4, days=5, base_seed=42)
    seq = run_monte_carlo({"S0": scenarios["S0"]}, backend="sequential", **common)
    par = run_monte_carlo(
        {"S0": scenarios["S0"]}, backend="loky", n_jobs=2, **common
    )
    assert seq["backend"] == "sequential"
    assert seq["n_jobs"] == 1
    assert par["backend"] == "loky"
    assert par["n_jobs"] == 2

    for key in ("summary_df", "runs_df"):
        left = seq[key].reset_index(drop=True)
        right = par[key].reset_index(drop=True)
        pd.testing.assert_frame_equal(left, right, check_exact=False, rtol=1e-12, atol=1e-12)
        num_cols = left.select_dtypes(include=[np.number]).columns
        assert np.allclose(
            left[num_cols].to_numpy(dtype=float),
            right[num_cols].to_numpy(dtype=float),
            equal_nan=True,
        )
