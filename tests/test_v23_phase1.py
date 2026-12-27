"""Tes Tahap 1 v2.3: konfigurasi & resolve_model_version (PRD v2.3)."""
from __future__ import annotations

from pathlib import Path

import yaml

from src.simulation.model import resolve_model_version

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


def _config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_v23_config_blocks_present():
    cfg = _config()
    for key in (
        "model_version",
        "drain_access_enabled",
        "nested_softmax",
        "drainage",
        "rain",
        "river_visual",
        "drainage_cleanup",
        "zone_profiles",
        "adaptive_attitude",
    ):
        assert key in cfg, f"blok config v2.3 hilang: {key}"


def test_v23_config_values():
    cfg = _config()
    ns = cfg["nested_softmax"]
    assert ns["softmax_tau"] == 6.0
    assert ns["d_max_river_m"] == 200.0
    assert ns["lambda_drain_m"] == 50.0

    d = cfg["drainage"]
    assert d["proxy_drain_road_m"] == 10.0
    assert d["osm_drain_coverage_threshold"] == 0.50

    r = cfg["rain"]
    assert r["mode"] == "off"
    assert r["washoff_base_rate"] == 0.40

    assert cfg["river_visual"]["flush_rate"] == 0.15
    assert cfg["zone_profiles"]["dense"]["door_to_door_coverage"] == 0.10


def test_default_config_stays_v15():
    # Default repo harus tetap jalur v1.5 agar 89 test lama tidak berubah perilaku.
    cfg = _config()
    assert cfg["model_version"] == "v1.5"
    assert resolve_model_version(cfg) == "v1.5"


def test_resolve_model_version_explicit():
    assert resolve_model_version({"model_version": "v2.3"}) == "v2.3"
    assert resolve_model_version({"model_version": "v1.5"}) == "v1.5"
    assert resolve_model_version(None) == "v1.5"
    assert resolve_model_version({}) == "v1.5"


def test_resolve_model_version_auto_detect_nested_softmax():
    params = {"nested_softmax": {"softmax_tau": 6.0}}
    assert resolve_model_version(params) == "v2.3"


def test_model_exposes_version_attr():
    import geopandas as gpd
    import pandas as pd

    empty_tps = gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    empty_river = gpd.GeoDataFrame(
        {
            "segment_id": pd.Series(dtype="str"),
            "downstream_segment_id": pd.Series(dtype="object"),
            "is_bottleneck_candidate": pd.Series(dtype="bool"),
        },
        geometry=gpd.GeoSeries([], crs=32748),
        crs=32748,
    )
    hh = gpd.GeoDataFrame(
        {
            "building_id": ["H1"],
            "est_occupants": [4],
            "weight": [1],
        },
        geometry=gpd.points_from_xy([0.0], [0.0]),
        crs=32748,
    )

    from src.simulation.model import WasteSimulationModel

    params = _config()
    m = WasteSimulationModel(hh, empty_tps, empty_river, params, zone_type="dense", seed=42)
    assert m.model_version == "v1.5"

    params_v23 = dict(params)
    params_v23["model_version"] = "v2.3"
    m2 = WasteSimulationModel(hh, empty_tps, empty_river, params_v23, zone_type="dense", seed=42)
    assert m2.model_version == "v2.3"
