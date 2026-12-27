"""Tes Tahap 5 v2.3: modularisasi dashboard (adapters, sidebar, map_anim, map_gis, panels)."""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

import app.dashboard as dash
from app.ui import adapters, map_anim, map_gis, panels, sidebar


def test_dashboard_reexports_public_api():
    for name in (
        "main",
        "load_config",
        "discover_folders",
        "fmt_num",
        "validate_zone_type",
        "compute_scenario_kpis",
        "build_bar_figure",
        "build_daily_figure",
        "prepare_live_scenario",
        "run_live_simulation",
        "load_simulation_telemetry",
        "get_day_activity_figure",
        "sample_risk_points",
        "build_folium_map",
        "normalize_tpb_weights",
        "prepare_upload_workspace",
        "orchestrate_upload_pipeline",
        "folder_signature_token",
    ):
        assert hasattr(dash, name), name
        assert callable(getattr(dash, name))


def test_adapters_normalize_legacy_v15_tables():
    daily = pd.DataFrame(
        {
            "day": [1, 2],
            "waste_to_tps_kg": [10.0, 12.0],
            "waste_to_river_kg": [2.0, 3.0],
            "overflow_waste_kg": [0.5, 0.7],
            "mean_p_tps": [0.4, 0.5],
            "mean_sn": [0.3, 0.35],
        }
    )
    events = pd.DataFrame({"action": ["tps", "overflow"], "weight": [2, 3]})
    summary = {
        "total_waste_to_river_kg": 5.0,
        "total_waste_to_tps_kg": 22.0,
        "total_overflow_waste_kg": 1.2,
        "mean_sn": 0.32,
    }
    d_out, e_out, s_out = adapters.normalize_legacy_v15_tables(daily, events, summary)
    for col in adapters.V23_DAILY_COLUMNS:
        assert col in d_out.columns
    assert d_out["river_waste_total_kg"].tolist() == [2.0, 3.0]
    assert d_out["direct_river_waste_kg"].tolist() == [2.0, 3.0]
    assert d_out["indirect_washoff_kg"].tolist() == [0.0, 0.0]
    assert e_out["house_count"].tolist() == [2.0, 3.0]
    assert e_out["action"].tolist() == ["tps", "tps_overflow"]
    assert s_out["total_direct_river_waste_kg"] == 5.0
    assert s_out["mean_sn_formal"] == 0.32
    assert "direct_river_waste_kg" not in daily.columns  # input tidak dimutasi


def test_adapters_leave_v23_outputs_untouched():
    daily = pd.DataFrame(
        {
            "day": [1],
            "direct_river_waste_kg": [1.5],
            "indirect_washoff_kg": [0.5],
            "river_waste_total_kg": [2.0],
        }
    )
    d_out, _, _ = adapters.normalize_legacy_v15_tables(daily, None, None)
    assert d_out["direct_river_waste_kg"].tolist() == [1.5]
    assert d_out["indirect_washoff_kg"].tolist() == [0.5]
    assert "waste_to_river_kg" not in d_out.columns


def test_adapters_detect_version_rain_and_warning_banners(tmp_path):
    (tmp_path / "experiments_metadata.json").write_text(
        json.dumps(
            {
                "model_version": "v2.3",
                "scenarios": {"S0": {"rain_mode": "off"}, "S5": {"rain_mode": "stochastic"}},
            }
        ),
        encoding="utf-8",
    )
    hh = gpd.GeoDataFrame(
        {"drain_source": ["proxy", "osm"]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs=4326,
    )
    hh.to_parquet(tmp_path / "households_spatial.parquet")
    tps = gpd.GeoDataFrame(
        {"tps_id": ["T1", "T2"], "kapasitas_terbaca": [True, False]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs=4326,
    )
    tps.to_parquet(tmp_path / "tps.parquet")

    cfg = {"model_version": "v1.5"}
    assert adapters.detect_model_version(tmp_path, cfg) == "v2.3"
    assert adapters.detect_rain_mode(tmp_path, cfg) == "mixed"
    banners = adapters.collect_warning_banners(tmp_path, cfg)
    joined = " ".join(banners)
    assert "kapasitas tidak terbaca" in joined
    assert "drain proxy" in joined
    assert "model_version" in joined
    assert "rain_mode" in joined


def test_panels_dynamic_kpi_action_and_tps_progress():
    daily = pd.DataFrame(
        {
            "scenario": ["S0", "S0", "S0", "S0"],
            "day": [1, 1, 2, 2],
            "direct_river_waste_kg_mean": [2.0, 4.0, 3.0, 1.0],
            "direct_river_waste_kg_std": [0.0, 0.0, 0.0, 0.0],
            "indirect_washoff_kg_mean": [1.0, 1.0, 2.0, 2.0],
            "indirect_washoff_kg_std": [0.0, 0.0, 0.0, 0.0],
            "river_waste_total_kg_mean": [3.0, 5.0, 5.0, 3.0],
            "river_waste_total_kg_std": [0.0, 0.0, 0.0, 0.0],
            "waste_to_tps_official_kg_mean": [10.0, 10.0, 8.0, 8.0],
            "waste_to_tps_official_kg_std": [0.0, 0.0, 0.0, 0.0],
            "tps_overflow_added_kg_mean": [1.0, 1.0, 0.5, 0.5],
            "tps_overflow_added_kg_std": [0.0, 0.0, 0.0, 0.0],
            "drain_disposed_kg_mean": [0.0, 0.0, 1.0, 1.0],
            "drain_disposed_kg_std": [0.0, 0.0, 0.0, 0.0],
            "burned_waste_kg_mean": [0.0, 0.0, 0.0, 0.0],
            "burned_waste_kg_std": [0.0, 0.0, 0.0, 0.0],
            "trash_rack_captured_kg_mean": [0.0, 0.0, 0.5, 0.5],
            "trash_rack_captured_kg_std": [0.0, 0.0, 0.0, 0.0],
            "tps_overflow_pile_kg_mean": [0.5, 0.5, 1.0, 1.0],
            "tps_overflow_pile_kg_std": [0.0, 0.0, 0.0, 0.0],
            "trapped_drain_stock_kg_mean": [2.0, 2.0, 3.0, 3.0],
            "trapped_drain_stock_kg_std": [0.0, 0.0, 0.0, 0.0],
            "rain_intensity_mean": [0.0, 0.0, 0.5, 0.5],
            "rain_intensity_std": [0.0, 0.0, 0.0, 0.0],
        }
    )
    harian = panels.build_kpi_dynamic(daily, "S0", day=2, mode="daily")
    assert harian["available"] is True
    # Daily = rata-rata antar seed pada hari terpilih.
    assert harian["metrics"]["river_waste_total_kg"] == pytest.approx(4.0)
    assert harian["metrics"]["direct_river_waste_kg"] == pytest.approx(2.0)
    assert harian["metrics"]["trapped_drain_stock_kg"] == pytest.approx(3.0)

    kum = panels.build_kpi_dynamic(daily, "S0", day=2, mode="cumulative")
    assert kum["metrics"]["river_waste_total_kg"] == pytest.approx(16.0)
    assert kum["metrics"]["waste_to_tps_official_kg"] == pytest.approx(36.0)
    assert kum["metrics"]["trapped_drain_stock_kg"] == pytest.approx(3.0)

    action = panels.build_action_panel(daily, "S0", day=2, mode="cumulative")
    assert set(action["action"]) == {"tps", "tps_overflow", "river", "drain", "burn"}
    assert action["waste_kg"].sum() == pytest.approx(36 + 3 + 10 + 2 + 0)
    assert action["share"].sum() == pytest.approx(1.0)

    tps_daily = pd.DataFrame(
        {
            "day": [1, 1],
            "tps_id": ["T1", "T2"],
            "load_kg": [80.0, 20.0],
            "capacity_kg": [100.0, 100.0],
            "utilization_ratio": [0.8, 0.2],
            "status": ["ok", "ok"],
        }
    )
    rows = panels.build_tps_progress(tps_daily, day=1)
    assert len(rows) == 2
    assert rows[0]["utilization_ratio"] == pytest.approx(0.8)
    assert panels.build_tps_progress(None) == []


def test_map_anim_stratified_sampling_and_frames():
    rows = []
    for day in (1, 2):
        for action in ("tps", "river", "drain"):
            for i in range(450):
                rows.append(
                    {
                        "day": day,
                        "seq": i,
                        "agent_id": f"A{i}",
                        "action": action,
                        "waste_kg": 1.0,
                        "lon": 105.0 + i * 1e-4,
                        "lat": -5.3 + i * 1e-4,
                    }
                )
    events = pd.DataFrame(rows)
    sampled, total = map_anim.stratified_sample_events(events, max_points=400, seed=42)
    assert total == len(events)
    counts = sampled.groupby(["day", "action"]).size()
    assert int(counts.max()) <= 400
    assert len(sampled) == 2 * 3 * 400
    # Deterministik untuk seed yang sama.
    sampled2, _ = map_anim.stratified_sample_events(events, max_points=400, seed=42)
    pd.testing.assert_frame_equal(sampled, sampled2)

    fig = map_anim.build_animated_event_map(events, max_points=50, seed=42)
    assert len(fig.frames) == 2
    assert fig.layout.updatemenus
    assert fig.layout.sliders
    assert any(tr.mode == "markers" for tr in fig.data)
    # Frame 1: 3 aksi * 50 titik.
    assert sum(len(tr.x) for tr in fig.frames[0].data) == 150

    empty = map_anim.build_animated_event_map(pd.DataFrame())
    assert len(empty.data) == 0


def test_map_gis_sampling_and_folium(tmp_path):
    n = 50
    gdf = gpd.GeoDataFrame(
        {
            "risk_score": list(range(n)),
            "risk_level": ["Low"] * n,
            "risk_source": ["test"] * n,
        },
        geometry=[Point(105.0 + i * 0.001, -5.3 + i * 0.001) for i in range(n)],
        crs=4326,
    )
    sampled, total = map_gis.sample_risk_points(gdf, max_points=20, top_n=5, seed=42)
    assert total == n and len(sampled) == 20
    assert sampled["risk_score"].iloc[0] == n - 1

    fmap, meta = map_gis.build_folium_map(
        gdf,
        None,
        None,
        None,
        scenario="S0",
        max_risk_points=20,
        top_n=5,
    )
    assert meta["risk_total"] == n
    assert meta["risk_shown"] == 20
    assert fmap is not None


def test_sidebar_scenario_options(tmp_path):
    assert sidebar.scenario_options_for(tmp_path, {"model_version": "v1.5"}) == (
        "S0", "S1", "S2", "S3",
    )
    assert sidebar.scenario_options_for(tmp_path, {"model_version": "v2.3"}) == (
        "S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7",
    )
    # Folder dengan metadata v2.3 terdeteksi tanpa config.
    (tmp_path / "run_metadata.json").write_text(
        json.dumps({"model_version": "v2.3"}), encoding="utf-8"
    )
    assert len(sidebar.scenario_options_for(tmp_path)) == 8
    assert "S7" in dash.SCENARIO_LABELS
