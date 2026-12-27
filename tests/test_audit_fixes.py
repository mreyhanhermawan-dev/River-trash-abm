"""Tes regresi audit Batch 0–2: config folder, telemetri, seed, sidebar, versi."""
from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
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
from app.ui import adapters, sidebar  # noqa: E402
from src.regions import read_region_scale, read_zone_type  # noqa: E402
from src.spatial.network_analysis import compute_spatial_distances  # noqa: E402


def _line_graph(n_nodes: int = 5):
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(1, n_nodes + 1):
        G.add_node(i, x=float((i - 1) * 100.0), y=0.0)
    for i in range(1, n_nodes):
        G.add_edge(i, i + 1, length=100.0, grade=0.0)
        G.add_edge(i + 1, i, length=100.0, grade=0.0)
    return G


def _minimal_layers():
    G = _line_graph(5)
    tps = gpd.GeoDataFrame(
        {
            "tps_id": ["TPS1"],
            "capacity_kg": [1000.0],
            "pickup_interval": [2],
            "nama_tps": ["TPS Uji"],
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
    households = compute_spatial_distances(households, tps, river, G)
    return G, households, tps, river


def _write_pipeline_folder(folder: Path, *, zone_type: str = "residential", version: str = "v2.3"):
    _G, households, tps, river = _minimal_layers()
    folder.mkdir(parents=True, exist_ok=True)
    households.to_parquet(folder / "households_spatial.parquet")
    tps.to_parquet(folder / "tps.parquet")
    river.to_parquet(folder / "river_bottleneck.parquet")
    aoi = gpd.GeoDataFrame(
        {"region_name": ["Uji"], "zone_type": [zone_type]},
        geometry=[Point(0.0, 0.0).buffer(50.0)],
        crs=32748,
    )
    aoi.to_file(folder / "aoi_utm.geojson", driver="GeoJSON")
    (folder / "run_metadata.json").write_text(
        json.dumps(
            {
                "model_version": version,
                "region_name": "Uji",
                "zone_type": zone_type,
            }
        ),
        encoding="utf-8",
    )


def test_no_config_mismatch_banner_on_v23_pilots():
    assert dash.CONFIG_PATH.name == "default_params_v2_3.yaml"
    assert (
        dash.config_path_for_folder(ROOT / "data" / "processed_pilot_dense")
        == dash.LEGACY_CONFIG_PATH
    )
    for name in ("processed_pilot_dense_v2.3", "processed_pilot_residential_v2.3"):
        folder = ROOT / "data" / name
        assert dash.config_path_for_folder(folder) == dash.CONFIG_PATH
        config = dash.load_config_for_folder(folder)
        assert config.get("model_version") == "v2.3"
        banners = adapters.collect_warning_banners(folder, config)
        assert not any("berbeda dengan config dashboard" in b for b in banners), (
            name,
            banners,
        )


def test_representative_telemetry_uses_folder_config_zone_and_scenario(
    tmp_path, monkeypatch
):
    _write_pipeline_folder(tmp_path, zone_type="residential", version="v2.3")
    assert not (tmp_path / "sim_events.parquet").exists()
    captured: dict = {}

    class FakeModel:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def run(self, days):
            captured["days"] = days

        def get_events_frame(self):
            return pd.DataFrame({"day": [1], "action": ["river"]})

        def get_tps_daily_frame(self):
            return pd.DataFrame({"day": [1], "tps_id": ["TPS1"]})

        def get_river_daily_frame(self):
            return pd.DataFrame({"day": [1]})

    monkeypatch.setattr(dash, "WasteSimulationModel", FakeModel)
    events, tps_daily, river_daily = dash.run_representative_telemetry(
        tmp_path, days=1, seed=7, scenario="S6"
    )
    assert len(events) == 1
    assert len(tps_daily) == 1
    assert len(river_daily) == 1
    assert captured["zone_type"] == "residential"
    assert captured["seed"] == 7
    assert captured["days"] == 1
    params = captured["params"]
    assert params["model_version"] == "v2.3"
    assert params["rain"]["mode"] == "stochastic"
    assert params["rain"]["trash_rack_efficiency"] == pytest.approx(0.75)


def test_stratified_sampling_deterministic_across_pythonhashseed():
    script = """
import json
import pandas as pd
from app.ui.map_anim import stratified_sample_events

rows = [
    {
        "day": 1,
        "seq": i,
        "agent_id": f"A{i:03d}",
        "action": "river",
        "waste_kg": 1.0,
        "lon": 105.0 + i * 1e-4,
        "lat": -5.3 + i * 1e-4,
    }
    for i in range(60)
]
events = pd.DataFrame(rows)
sampled, total = stratified_sample_events(events, max_points=5, seed=42)
print(json.dumps({"seq": sampled["seq"].tolist(), "total": total}))
"""

    def run_with_hashseed(hashseed: str) -> dict:
        env = os.environ.copy()
        env["PYTHONHASHSEED"] = hashseed
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        return json.loads(lines[-1])

    out_a = run_with_hashseed("1")
    out_b = run_with_hashseed("99999")
    assert out_a == out_b
    assert out_a["total"] == 60
    assert len(out_a["seq"]) == 5


def test_finite_or_and_sidebar_preserve_zero(tmp_path, monkeypatch):
    assert adapters.finite(0.0) == 0.0
    assert adapters.finite(True) is None
    assert adapters.finite_or(0.0, 9.0) == 0.0
    assert adapters.finite_or(0, 9.0) == 0.0
    assert adapters.finite_or(float("nan"), 9.0) == 9.0
    assert adapters.finite_or(True, 9.0) == 9.0

    recorded: dict = {}

    class DummySidebar:
        def header(self, *args, **kwargs):
            return None

        def subheader(self, *args, **kwargs):
            return None

        def selectbox(self, label, options, index=0, key=None, **kwargs):
            opts = list(options)
            value = opts[index] if index is not None and 0 <= index < len(opts) else opts[0]
            if key:
                recorded[key] = value
            return value

        def slider(
            self, label, min_value, max_value, value, step=None, key=None, **kwargs
        ):
            if key:
                recorded[key] = value
            return value

        def checkbox(self, label, value=False, key=None, **kwargs):
            if key:
                recorded[key] = value
            return value

        def number_input(
            self, label, min_value, max_value, value, step=None, key=None, **kwargs
        ):
            if key:
                recorded[key] = value
            return value

        def button(self, *args, **kwargs):
            return False

        def expander(self, *args, **kwargs):
            return contextlib.nullcontext()

        def caption(self, *args, **kwargs):
            return None

        def warning(self, *args, **kwargs):
            return None

    class DummySt:
        def __init__(self):
            self.sidebar = DummySidebar()
            self.session_state = {}

        def caption(self, *args, **kwargs):
            return None

    monkeypatch.setattr(sidebar, "st", DummySt())
    config = {
        "model_version": "v2.3",
        "simulation": {
            "default_pickup_interval_days": 2,
            "randomize_initial_storage": False,
        },
        "topography": {"uphill_penalty_beta": 0.0},
        "tpb_weights": {"w1_attitude": 0.0, "w2_norm": 0.0, "w3_pbc": 0.0},
        "river_visual": {"flush_rate": 0.0},
        "drainage_cleanup": {"rate": 0.0},
    }
    state = sidebar.render_sidebar(
        [{"path": str(tmp_path), "label": "Uji"}],
        config,
        default_days=30,
        default_runs=30,
    )
    assert recorded["live_beta"] == 0.0
    assert recorded["live_w1"] == 0.0
    assert recorded["v23_river_visual_flush_rate"] == 0.0
    assert recorded["v23_drain_cleanup_rate"] == 0.0
    assert state["beta"] == 0.0


def test_prepare_live_scenario_legacy_missing_scenario_raises_value_error():
    G, households, tps, river = _minimal_layers()
    params = dash.load_config(dash.LEGACY_CONFIG_PATH)
    assert params.get("model_version") == "v1.5"
    with pytest.raises(ValueError, match="tidak tersedia"):
        dash.prepare_live_scenario("S6", households, tps, river, G, params)


def test_read_zone_type_fallback_warns_and_metadata_data_mismatch_banner(
    tmp_path, caplog
):
    aoi = gpd.GeoDataFrame(
        {"region_name": ["Uji"], "zone_type": ["tidak_valid"]},
        geometry=[Point(0.0, 0.0).buffer(10.0)],
        crs=32748,
    )
    aoi.to_file(tmp_path / "aoi_utm.geojson", driver="GeoJSON")
    with caplog.at_level(logging.WARNING, logger="src.regions"):
        assert read_zone_type(tmp_path) == "dense"
    assert any("tidak valid" in rec.getMessage() for rec in caplog.records)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="src.regions"):
        assert read_zone_type(tmp_path / "missing.geojson", default="residential") == "residential"
    assert any("tidak ditemukan" in rec.getMessage() for rec in caplog.records)

    mismatch_dir = tmp_path / "mismatch"
    mismatch_dir.mkdir()
    (mismatch_dir / "run_metadata.json").write_text(
        json.dumps({"model_version": "v1.5"}), encoding="utf-8"
    )
    hh = gpd.GeoDataFrame(
        {"drain_source": ["proxy"]},
        geometry=[Point(0.0, 0.0)],
        crs=4326,
    )
    hh.to_parquet(mismatch_dir / "households_spatial.parquet")
    banners = adapters.collect_warning_banners(
        mismatch_dir, {"model_version": "v1.5"}
    )
    joined = " ".join(banners)
    assert "Inkonsistensi folder" in joined
    assert "v1.5" in joined and "v2.3" in joined
    assert "berbeda dengan config dashboard" not in joined


def test_read_region_scale_pilot_v23_no_isfinite_error(caplog):
    folder = ROOT / "data" / "processed_pilot_dense_v2.3"
    assert (folder / "households_spatial.parquet").is_file()
    with caplog.at_level(logging.WARNING, logger="src.regions"):
        scale = read_region_scale(folder)
    assert not any("Gagal membaca skala wilayah" in rec.getMessage() for rec in caplog.records)
    assert not any("has no attribute 'isfinite'" in rec.getMessage() for rec in caplog.records)
    households = scale.get("households")
    agents = scale.get("agents")
    assert households is not None and np.isfinite(households) and households > 0
    assert agents is not None and int(agents) > 0
    population = scale.get("population")
    if population is not None:
        assert np.isfinite(population) and population > 0
