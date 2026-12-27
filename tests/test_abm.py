"""Tes Fase 3: ABM Core Engine (TPB, overflow feedback, sungai, performa)."""
from __future__ import annotations

import copy
import math
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point

from src.simulation.model import WasteSimulationModel

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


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


def _single_tps(capacity=1000.0, pickup_interval=2):
    return gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [float(capacity)],
            "pickup_interval": [int(pickup_interval)],
        },
        geometry=[Point(0.0, 0.0)],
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


def test_tpb_math_and_sigmoid_bounds():
    model = WasteSimulationModel(
        _single_household(),
        _single_tps(),
        _single_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    agent = model.household_agents[0]
    agent.attitude = 0.8
    agent.subjective_norm = 0.4

    pbc = agent.compute_pbc()
    assert pbc == pytest.approx(200.0 / 300.0)
    intention = 0.3 * 0.8 + 0.3 * 0.4 + 0.4 * (200.0 / 300.0)
    assert agent.compute_intention() == pytest.approx(intention)

    expected_p = 1.0 / (1.0 + math.exp(-6.0 * (intention - 0.5)))
    probability = agent.compute_disposal_probability()
    assert probability == pytest.approx(expected_p)
    assert 0.0 <= probability <= 1.0

    # Eksponen ekstrem tidak boleh OverflowError dan tetap dalam [0, 1].
    model.sigmoid_k = 1e9
    model.sigmoid_theta = -1e6
    p_low = agent.compute_disposal_probability()
    assert math.isfinite(p_low) and 0.0 <= p_low <= 1.0
    model.sigmoid_theta = 1e6
    p_high = agent.compute_disposal_probability()
    assert math.isfinite(p_high) and 0.0 <= p_high <= 1.0

    # Ambang status kapasitas TPS: <80% = 1.0, 80-99.9% = 0.2, >=100% = 0.0.
    tps = model.tps_agents[0]
    tps.current_load_kg = 0.79 * tps.capacity_kg
    assert tps.status_factor() == 1.0
    tps.current_load_kg = 0.80 * tps.capacity_kg
    assert tps.status_factor() == 0.2
    tps.current_load_kg = 0.999 * tps.capacity_kg
    assert tps.status_factor() == 0.2
    tps.current_load_kg = tps.capacity_kg
    assert tps.status_factor() == 0.0

    # Guard kapasitas TPS <= 0 (hindari division by zero).
    tps.capacity_kg = 0.0
    assert tps.status_factor() == 0.0
    assert tps.utilization_ratio() == 0.0
    tps.capacity_kg = 1000.0

    # Guard dirty_ref_kg_per_segment <= 0 pada C_sungai.
    model.record_river_disposal(1, 100.0, "S1")
    model.dirty_ref_kg_per_segment = 0.0
    model.update_subjective_norms()
    assert math.isfinite(agent.subjective_norm)


def test_no_tps_and_no_river_edge_case():
    households = _households(
        [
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
        ],
        [Point(0.0, 0.0), Point(10.0, 0.0)],
    )
    model = WasteSimulationModel(
        households,
        _empty_tps(),
        _empty_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    model.run(5)

    for agent in model.household_agents:
        assert agent.compute_pbc() == 0.0
        for value in (agent.compute_intention(), agent.compute_disposal_probability()):
            assert math.isfinite(value)
            assert not math.isnan(value)

    daily = model.datacollector.get_model_vars_dataframe()
    assert not daily.empty
    numeric_cols = [c for c in daily.columns if c != "day"]
    assert np.isfinite(daily[numeric_cols].to_numpy(dtype=float)).all()

    river_out = model.get_river_results()
    assert river_out.empty
    for col in ("local_waste_kg", "cumulative_waste_kg", "bottleneck_risk_score"):
        assert col in river_out.columns

    summary = model.get_summary()
    for key in (
        "total_waste_to_tps_kg",
        "total_waste_to_river_kg",
        "total_overflow_events",
        "river_disposal_share",
        "mean_p_tps",
        "tps_utilization_mean",
    ):
        assert math.isfinite(float(summary[key]))


def test_overflow_feedback():
    params = copy.deepcopy(_params())
    params["simulation"]["default_storage_capacity_kg"] = 2.5
    params["decision_function"]["sigmoid_k"] = 60.0
    params["decision_function"]["sigmoid_theta"] = -1.0

    model = WasteSimulationModel(
        _single_household(),
        _single_tps(capacity=10.0),
        _single_river(),
        params,
        zone_type="dense",
        seed=42,
    )
    tps = model.tps_agents[0]
    tps.current_load_kg = tps.capacity_kg
    assert tps.status_factor() == 0.0

    agent = model.household_agents[0]
    # Isi awal tong sekarang berosilasi; reset agar nilai eksplisit tetap 2.5 kg.
    agent.current_waste_kg = 0.0
    model.run(1)

    assert agent.last_action == "river"
    assert agent.overflow_count > 0
    assert agent.penalty_steps_left == 3
    assert tps.overflow_events_total >= 1
    assert agent.total_waste_to_river_kg == pytest.approx(2.5)

    daily = model.datacollector.get_model_vars_dataframe()
    assert daily["overflow_events"].iloc[0] == pytest.approx(1.0)
    assert daily["waste_to_river_kg"].iloc[0] == pytest.approx(2.5)
    assert math.isfinite(float(daily["mean_p_tps"].iloc[0]))

    # Penalti PBC aktif selama penalty_steps_left > 0.
    tps.current_load_kg = 0.0
    base_pbc = 200.0 / 300.0
    assert agent.compute_pbc() == pytest.approx(base_pbc * params["overflow_feedback"]["pbc_penalty_multiplier"])

    # Hari tanpa siklus pembuangan tidak mengurangi penalty_steps_left.
    agent.storage_capacity_kg = 100.0
    agent.current_waste_kg = 0.0
    model.step()
    assert agent.current_waste_kg == pytest.approx(2.5)
    assert agent.penalty_steps_left == 3

    # Satu siklus pembuangan tanpa overflow mengurangi penalti 1 langkah.
    tps.capacity_kg = 1000.0
    tps.current_load_kg = 0.0
    agent.current_waste_kg = 100.0
    model.step()
    assert agent.last_action == "tps"
    assert agent.penalty_steps_left == 2

    agent.penalty_steps_left = 0
    assert agent.compute_pbc() == pytest.approx(base_pbc)


def test_isolated_neighbor_and_super_agent_weight():
    households = _households(
        [
            {
                "building_id": "A_CENTER",
                "est_occupants": 4,
                "weight": 1,
                "d_eff_tps": float("inf"),
                "d_eff_sungai": float("inf"),
                "nearest_tps_id": None,
                "nearest_river_segment_id": None,
            },
            {
                "building_id": "B_NEIGHBOR",
                "est_occupants": 4,
                "weight": 1,
                "d_eff_tps": float("inf"),
                "d_eff_sungai": float("inf"),
                "nearest_tps_id": None,
                "nearest_river_segment_id": None,
            },
            {
                "building_id": "C_SUPER",
                "est_occupants": 12,
                "weight": 3,
                "d_eff_tps": float("inf"),
                "d_eff_sungai": float("inf"),
                "nearest_tps_id": None,
                "nearest_river_segment_id": None,
            },
            {
                "building_id": "D_ISOLATED",
                "est_occupants": 4,
                "weight": 1,
                "d_eff_tps": float("inf"),
                "d_eff_sungai": float("inf"),
                "nearest_tps_id": None,
                "nearest_river_segment_id": None,
            },
        ],
        [Point(0.0, 0.0), Point(10.0, 0.0), Point(0.0, 10.0), Point(1000.0, 0.0)],
    )
    model = WasteSimulationModel(
        households,
        _empty_tps(),
        _empty_river(),
        _params(),
        zone_type="dense",
        seed=42,
    )
    agents = {a.building_id: a for a in model.household_agents}
    center = agents["A_CENTER"]
    neighbor = agents["B_NEIGHBOR"]
    super_agent = agents["C_SUPER"]
    isolated = agents["D_ISOLATED"]

    assert set(center.neighbor_indices) == {
        model.household_agents.index(neighbor),
        model.household_agents.index(super_agent),
    }
    assert isolated.neighbor_indices == tuple()

    # Super-Agent (est_occupants sudah dijumlahkan Fase 2) = 3x rumah biasa.
    assert super_agent.daily_waste_kg == pytest.approx(3.0 * neighbor.daily_waste_kg)
    assert super_agent.storage_capacity_kg == pytest.approx(3.0 * neighbor.storage_capacity_kg)

    neighbor.last_action = "tps"
    super_agent.last_action = "river"
    model.update_subjective_norms()

    # Voting tetangga berbobot: TPS 1 / (1 + 3) = 0.25 (bukan 0.5).
    assert center.subjective_norm == pytest.approx(0.25)
    # Rumah tanpa tetangga memakai komponen netral 0.5.
    assert isolated.subjective_norm == pytest.approx(0.5)


def test_cumulative_river_waste_and_cycle_guard():
    rivers = gpd.GeoDataFrame(
        {
            "segment_id": ["A", "B", "C", "X", "Y"],
            "downstream_segment_id": ["B", "C", None, "Y", "X"],
            "is_bottleneck_candidate": [False, True, True, False, True],
        },
        geometry=[
            LineString([(0, 0), (10, 0)]),
            LineString([(10, 0), (20, 0)]),
            LineString([(20, 0), (30, 0)]),
            LineString([(0, 10), (10, 10)]),
            LineString([(10, 10), (0, 10)]),
        ],
        crs=32748,
    )
    households = gpd.GeoDataFrame(
        {
            "building_id": pd.Series(dtype="str"),
            "est_occupants": pd.Series(dtype="float64"),
            "weight": pd.Series(dtype="float64"),
            "d_eff_tps": pd.Series(dtype="float64"),
            "d_eff_sungai": pd.Series(dtype="float64"),
            "nearest_tps_id": pd.Series(dtype="object"),
            "nearest_river_segment_id": pd.Series(dtype="object"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    model = WasteSimulationModel(
        households, _empty_tps(), rivers, _params(), zone_type="dense", seed=42
    )

    model.record_river_disposal(1, 10.0, "A")
    model.record_river_disposal(2, 5.0, "B")
    model.record_river_disposal(3, 2.0, "C")
    model.record_river_disposal(1, 7.0, "X")
    model.record_river_disposal(1, 3.0, "Y")

    cumulative = model.compute_cumulative_river_waste()
    assert cumulative["A"] == pytest.approx(10.0)
    assert cumulative["B"] == pytest.approx(15.0)
    assert cumulative["C"] == pytest.approx(17.0)
    # Siklus X <-> Y tidak infinite loop dan setiap segmen menerima total siklus.
    assert cumulative["X"] == pytest.approx(10.0)
    assert cumulative["Y"] == pytest.approx(10.0)
    assert all(math.isfinite(v) for v in cumulative.values())

    results = model.get_river_results().set_index("segment_id")
    assert results.loc["A", "local_waste_kg"] == pytest.approx(10.0)
    assert results.loc["B", "cumulative_waste_kg"] == pytest.approx(15.0)
    assert results.loc["C", "cumulative_waste_kg"] == pytest.approx(17.0)
    assert results.loc["C", "bottleneck_risk_score"] == pytest.approx(17.0)
    assert results.loc["X", "bottleneck_risk_score"] == pytest.approx(10.0 * 0.25)
    assert (results["bottleneck_risk_score"] >= 0.0).all()


def test_simulation_speed_1000_agents():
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
            "d_eff_tps": 100.0 + (idx % 100) * 5.0,
            "d_eff_sungai": 200.0 + (idx % 80) * 4.0,
            "nearest_tps_id": ["TPS1"] * n,
            "nearest_river_segment_id": [f"SEG-{i % 10:02d}" for i in idx],
        },
        geometry=[Point(x, y) for x, y in zip(xs, ys)],
        crs=32748,
    )
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1e9],
            "pickup_interval": [2],
        },
        geometry=[Point(0.0, 0.0)],
        crs=32748,
    )
    river = gpd.GeoDataFrame(
        {
            "segment_id": [f"SEG-{i:02d}" for i in range(10)],
            "downstream_segment_id": [f"SEG-{i + 1:02d}" if i < 9 else None for i in range(10)],
            "is_bottleneck_candidate": [i % 2 == 0 for i in range(10)],
        },
        geometry=[LineString([(i * 10.0, 0.0), ((i + 1) * 10.0, 0.0)]) for i in range(10)],
        crs=32748,
    )

    t0 = time.perf_counter()
    model = WasteSimulationModel(
        households,
        tps,
        river,
        _params(),
        zone_type="dense",
        seed=42,
    )
    model.run(30)
    elapsed = time.perf_counter() - t0

    assert model.day == 30
    assert len(model.datacollector.get_model_vars_dataframe()) == 30
    assert elapsed < 5.0, f"Simulasi 1.000 agen x 30 hari terlalu lambat: {elapsed:.2f}s"
