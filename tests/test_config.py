"""Tes Fase 0: validasi config/default_params.yaml."""

from pathlib import Path

import pytest
import yaml

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"

REQUIRED_SECTIONS = {
    "tpb_weights",
    "decision_function",
    "topography",
    "spatial",
    "simulation",
}


@pytest.fixture(scope="module")
def config():
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_config_file_exists():
    assert CONFIG_PATH.is_file()


def test_config_loads_and_has_required_sections(config):
    assert isinstance(config, dict)
    assert REQUIRED_SECTIONS.issubset(config)


def test_tpb_weights_valid(config):
    w = config["tpb_weights"]
    assert set(w) == {"w1_attitude", "w2_norm", "w3_pbc"}
    assert all(0.0 <= v <= 1.0 for v in w.values())
    assert sum(w.values()) == pytest.approx(1.0)


def test_decision_function_defaults(config):
    d = config["decision_function"]
    assert d["sigmoid_k"] == 6.0
    assert d["sigmoid_theta"] == 0.5
    assert d["dirty_river_alpha"] == 0.2


def test_topography_defaults(config):
    t = config["topography"]
    assert t["uphill_penalty_beta"] == 5.0
    assert t["bottleneck_slope_threshold"] == 0.01


def test_spatial_defaults(config):
    s = config["spatial"]
    assert s["neighbor_radius_m"] == 40.0
    assert s["max_snap_distance_m"] == 50.0
    assert s["max_agents_before_cluster"] == 5000
    assert s["cluster_radius_m"] == 25.0


def test_simulation_defaults(config):
    s = config["simulation"]
    assert s["simulation_days"] == 30
    assert s["monte_carlo_runs"] == 30
    assert s["default_daily_waste_kg"] == 2.5
    assert s["default_storage_capacity_kg"] == 7.5
    assert s["default_tps_capacity_kg"] == 1000.0
    assert s["default_pickup_interval_days"] == 2
