"""Tes Tahap 3 v2.3: ABM core (nested decision, mass balance, wash-off, visual)."""
from __future__ import annotations

import copy
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point

from src.simulation.model import WasteSimulationModel
from src.simulation.telemetry import EVENT_COLUMNS, RIVER_DAILY_COLUMNS, TPS_DAILY_COLUMNS

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


def _params_v23() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        params = yaml.safe_load(f)
    params["model_version"] = "v2.3"
    params["zone_profiles"]["dense"]["door_to_door_coverage"] = 0.0
    params["zone_profiles"]["dense"]["allow_burning"] = False
    params["simulation"]["randomize_initial_storage"] = True
    return params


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


def _tps(rows=None, geoms=None, capacity=1000.0, interval=2):
    if rows is None:
        rows = [
            {
                "tps_id": "TPS1",
                "capacity_kg": float(capacity),
                "pickup_interval": int(interval),
                "overflow_target_river_segment_id": "S1",
            }
        ]
        geoms = [Point(0.0, 0.0)]
    return gpd.GeoDataFrame(rows, geometry=geoms, crs=32748)


def _river():
    return gpd.GeoDataFrame(
        {
            "segment_id": ["S1"],
            "downstream_segment_id": [None],
            "is_bottleneck_candidate": [True],
        },
        geometry=[LineString([(0.0, 0.0), (10.0, 0.0)])],
        crs=32748,
    )


def _household_row(**overrides):
    row = {
        "building_id": "H1",
        "est_occupants": 4,
        "weight": 1,
        "d_eff_tps": 100.0,
        "d_eff_sungai": 250.0,  # > cutoff 200 m -> tidak ada direct river
        "nearest_tps_id": "TPS1",
        "nearest_river_segment_id": "S1",
        "d_eff_selokan": 10.0,
        "drain_source": "proxy",
        "drain_target_river_segment_id": "S1",
        "drain_slope_proxy": 0.01,
        "has_door_to_door": False,
        "allow_burning": False,
    }
    row.update(overrides)
    return row


def _households(rows, geoms=None):
    if geoms is None:
        geoms = [Point(float(i) * 10.0, 0.0) for i in range(len(rows))]
    return gpd.GeoDataFrame(rows, geometry=geoms, crs=32748)


def _assert_mass_balance(model, expected_days):
    errors = model.mass_balance_error_daily
    assert len(errors) == expected_days
    for day, err in errors.items():
        assert abs(err) < 1e-6, f"mass balance error hari {day}: {err}"
    assert abs(model.mass_balance_error()) < 1e-6


# --------------------------------------------------------------- mass balance
@pytest.mark.parametrize(
    "scenario",
    [
        "weight_gt_1",
        "no_tps",
        "no_river",
        "tanpa_dem",
        "rain_off",
        "rain_on_trash_rack",
    ],
)
def test_v23_daily_mass_balance(scenario):
    params = _params_v23()
    row = _household_row()
    tps = _tps(capacity=50.0, interval=3)
    river = _river()
    days = 12

    if scenario == "weight_gt_1":
        row["weight"] = 4
    elif scenario == "no_tps":
        row["nearest_tps_id"] = None
        row["d_eff_tps"] = float("inf")
        tps = _empty_tps()
    elif scenario == "no_river":
        row["nearest_river_segment_id"] = None
        row["drain_target_river_segment_id"] = None
        row["d_eff_sungai"] = float("inf")
        river = _empty_river()
    elif scenario == "tanpa_dem":
        row.pop("drain_slope_proxy", None)
        row.pop("catchment_source", None)
        params.pop("topography", None)
    elif scenario == "rain_off":
        params["rain"]["mode"] = "off"
    elif scenario == "rain_on_trash_rack":
        params["rain"]["mode"] = "constant"
        params["rain"]["default_intensity"] = 1.0
        params["rain"]["trash_rack_efficiency"] = 0.75
        row["weight"] = 3
        tps = _tps(capacity=5.0, interval=4)

    model = WasteSimulationModel(
        _households([row]),
        tps,
        river,
        params,
        zone_type="dense",
        seed=7,
    )
    model.run(days)
    _assert_mass_balance(model, days)

    if scenario == "rain_on_trash_rack":
        daily = model.datacollector.get_model_vars_dataframe()
        assert float(daily["indirect_washoff_kg"].sum()) > 0.0
        assert float(daily["trash_rack_captured_kg"].sum()) > 0.0
        captured = float(daily["trash_rack_captured_kg"].sum())
        indirect = float(daily["indirect_washoff_kg"].sum())
        assert captured / (captured + indirect) == pytest.approx(0.75, rel=1e-6)


def test_v23_no_river_has_no_river_waste():
    params = _params_v23()
    row = _household_row(
        nearest_river_segment_id=None,
        drain_target_river_segment_id=None,
        d_eff_sungai=float("inf"),
    )
    model = WasteSimulationModel(
        _households([row]),
        _empty_tps(),
        _empty_river(),
        params,
        zone_type="dense",
        seed=11,
    )
    model.run(6)
    daily = model.datacollector.get_model_vars_dataframe()
    assert float(daily["direct_river_waste_kg"].sum()) == 0.0
    assert float(daily["indirect_washoff_kg"].sum()) == 0.0
    assert float(daily["drain_disposed_kg"].sum()) > 0.0
    _assert_mass_balance(model, 6)


# ------------------------------------------------------------------- cutoff
def test_v23_river_cutoff_over_200m_zero_direct():
    params = _params_v23()
    row = _household_row(d_eff_sungai=250.0, nearest_river_segment_id="S1")
    model = WasteSimulationModel(
        _households([row]),
        _empty_tps(),
        _river(),
        params,
        zone_type="dense",
        seed=5,
    )
    model.run(15)
    daily = model.datacollector.get_model_vars_dataframe()
    assert float(daily["direct_river_waste_kg"].sum()) == 0.0
    assert float(daily["drain_disposed_kg"].sum()) > 0.0
    _assert_mass_balance(model, 15)


# ---------------------------------------------------------------- overflow
def test_tps_agent_accept_waste_v2_and_empty_v2():
    params = _params_v23()
    model = WasteSimulationModel(
        _households([_household_row()]),
        _tps(capacity=10.0, interval=2),
        _river(),
        params,
        zone_type="dense",
        seed=1,
    )
    tps = model.tps_agents[0]
    tps.current_load_kg = 8.0
    accepted, overflow = tps.accept_waste_v2(5.0)
    assert accepted == pytest.approx(2.0)
    assert overflow == pytest.approx(3.0)
    assert tps.current_load_kg == pytest.approx(10.0)
    assert tps.tps_overflow_pile_kg == pytest.approx(3.0)

    bin_collected, overflow_collected = tps.empty_v2(cleanup_ratio=0.5)
    assert bin_collected == pytest.approx(10.0)
    assert overflow_collected == pytest.approx(1.5)
    assert tps.current_load_kg == pytest.approx(0.0)
    assert tps.tps_overflow_pile_kg == pytest.approx(1.5)


def test_v23_tps_overflow_pile_not_river_and_last_action_shares_merge():
    params = _params_v23()
    params["decision_function"]["sigmoid_theta"] = -50.0  # p_formal ~ 1.0
    row = _household_row(weight=3, has_door_to_door=True, d_eff_tps=0.0)
    model = WasteSimulationModel(
        _households([row]),
        _tps(capacity=1.0, interval=5),
        _river(),
        params,
        zone_type="dense",
        seed=3,
    )
    model.run(15)
    daily = model.datacollector.get_model_vars_dataframe()
    assert float(daily["tps_overflow_added_kg"].sum()) > 0.0
    assert float(daily["direct_river_waste_kg"].sum()) == 0.0
    assert float(daily["indirect_washoff_kg"].sum()) == 0.0

    agent = model.household_agents[0]
    assert agent.last_action_shares is not None
    assert "tps" in agent.last_action_shares
    assert "tps_overflow" not in agent.last_action_shares
    assert sum(agent.last_action_shares.values()) == pytest.approx(1.0)

    events = model.get_events_frame()
    assert list(events.columns) == EVENT_COLUMNS
    assert "tps_overflow" in set(events["action"].unique())
    assert set(events["action"].unique()) <= {
        "tps",
        "tps_overflow",
        "river",
        "drain",
        "burn",
    }
    assert list(model.get_tps_daily_frame().columns) == TPS_DAILY_COLUMNS
    assert list(model.get_river_daily_frame().columns) == RIVER_DAILY_COLUMNS
    _assert_mass_balance(model, 15)


# ------------------------------------------------------------- visual flush
def test_v23_river_visual_flush_and_c_sungai():
    params = _params_v23()
    params["river_visual"]["flush_rate"] = 0.15
    params["river_pollution"]["dirty_ref_kg_per_segment"] = 100.0
    model = WasteSimulationModel(
        _households([_household_row()]),
        _tps(),
        _river(),
        params,
        zone_type="dense",
        seed=1,
    )
    model.daily_river_inflow_kg["S1"] = 10.0
    model._update_river_visual_v23()
    assert model.river_visual_load_kg["S1"] == pytest.approx(10.0)
    assert model.compute_c_sungai(model.household_agents[0]) == pytest.approx(0.10)

    model.daily_river_inflow_kg["S1"] = 0.0
    model._update_river_visual_v23()
    assert model.river_visual_load_kg["S1"] == pytest.approx(8.5)
    assert model.compute_c_sungai(model.household_agents[0]) == pytest.approx(0.085)

    # Tanpa segmen sungai -> C_sungai = 0.
    agent = model.household_agents[0]
    agent.nearest_river_segment_id = None
    assert model.compute_c_sungai(agent) == 0.0


# --------------------------------------------------------- drain & C_lokal
def test_v23_local_dirty_load_and_c_lokal_formula():
    params = _params_v23()
    params["drainage"]["local_dirty_ref_kg"] = 50.0
    rows = [
        _household_row(building_id="H0"),
        _household_row(building_id="H1"),
        _household_row(building_id="H2"),
    ]
    geoms = [Point(0.0, 0.0), Point(20.0, 0.0), Point(100.0, 0.0)]
    model = WasteSimulationModel(
        _households(rows, geoms),
        _tps(rows=[
            {
                "tps_id": "TPS1",
                "capacity_kg": 1000.0,
                "pickup_interval": 2,
                "overflow_target_river_segment_id": "S1",
            }
        ], geoms=[Point(0.0, 0.0)]),
        _river(),
        params,
        zone_type="dense",
        seed=1,
    )
    a0, a1, a2 = model.household_agents
    a0.drain_stock_kg = 10.0
    a1.drain_stock_kg = 5.0
    a2.drain_stock_kg = 7.0
    model.tps_agents[0].tps_overflow_pile_kg = 3.0

    assert model.compute_local_dirty_load(a0) == pytest.approx(18.0)
    assert model.compute_local_dirty_load(a1) == pytest.approx(18.0)
    assert model.compute_local_dirty_load(a2) == pytest.approx(7.0)
    assert model.compute_c_lokal(a0) == pytest.approx(18.0 / 50.0)
    assert model.compute_c_lokal(a2) == pytest.approx(7.0 / 50.0)


def test_v23_drain_stock_and_washoff_target():
    params = _params_v23()
    params["rain"]["mode"] = "constant"
    params["rain"]["default_intensity"] = 1.0
    params["rain"]["trash_rack_efficiency"] = 0.0
    params["rain"]["washoff_base_rate"] = 0.5
    params["rain"]["washoff_slope_gain"] = 0.0
    model = WasteSimulationModel(
        _households([_household_row()]),
        _empty_tps(),
        _river(),
        params,
        zone_type="dense",
        seed=1,
    )
    agent = model.household_agents[0]
    agent.drain_stock_kg = 10.0
    model.rain_intensity_today = 1.0
    model._apply_rain_washoff_v23()
    assert agent.drain_stock_kg == pytest.approx(5.0)
    assert model.daily_indirect_washoff_kg == pytest.approx(5.0)
    assert model.daily_river_inflow_kg["S1"] == pytest.approx(5.0)
    assert model.river_waste_local_kg["S1"] == pytest.approx(5.0)


# ----------------------------------------------------------- super-agent
def test_v23_super_agent_weight_validation_and_shares():
    params = _params_v23()
    row = _household_row(weight=2.6)
    model = WasteSimulationModel(
        _households([row]),
        _tps(),
        _river(),
        params,
        zone_type="dense",
        seed=1,
    )
    agent = model.household_agents[0]
    assert agent.weight == 3
    model.run(20)
    assert agent.last_action_shares is not None
    assert sum(agent.last_action_shares.values()) == pytest.approx(1.0)
    _assert_mass_balance(model, 20)
