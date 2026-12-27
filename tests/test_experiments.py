"""Tes Fase 4: skenario what-if, Monte Carlo paired seeds, agregasi, & performa."""
from __future__ import annotations

import copy
import json
import math
import sys
import time
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point, box

from src.experiments.monte_carlo import _aggregate_summary, run_monte_carlo
from src.experiments.run_experiments import _parse_args, run_experiments
from src.simulation.model import WasteSimulationModel
from src.simulation.scenarios import (
    RECOMMENDED_TPS_REQUIRED_COLUMNS,
    ScenarioSpec,
    build_scenarios,
    select_new_tps_locations,
)
from src.spatial.network_analysis import compute_spatial_distances

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "default_params.yaml"


def _params() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _line_graph(n_nodes: int = 5):
    G = nx.MultiDiGraph(crs="EPSG:32748")
    for i in range(1, n_nodes + 1):
        G.add_node(i, x=float((i - 1) * 100.0), y=0.0)
    for i in range(1, n_nodes):
        G.add_edge(i, i + 1, length=100.0, grade=0.0)
        G.add_edge(i + 1, i, length=100.0, grade=0.0)
    return G


def _empty_tps(crs=32748):
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
            "street_node": pd.Series(dtype="object"),
            "snap_distance_m": pd.Series(dtype="float64"),
            "isolated": pd.Series(dtype="bool"),
        },
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _empty_river(crs=32748):
    return gpd.GeoDataFrame(
        {
            "segment_id": pd.Series(dtype="str"),
            "downstream_segment_id": pd.Series(dtype="object"),
            "is_bottleneck_candidate": pd.Series(dtype="bool"),
            "water_type": pd.Series(dtype="str"),
        },
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _fixture(with_river: bool = True):
    """Graf jalan 5 node garis, 4 rumah, 1 TPS di node 5, sungai opsional."""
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
        },
        geometry=[Point((i - 1) * 100.0, 0.0) for i in range(1, 5)],
        crs=32748,
    )
    if with_river:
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
    else:
        river = _empty_river()
    households = compute_spatial_distances(households, tps, river, G)
    return G, households, tps, river


def test_s1_greedy_adds_non_overlapping_tps():
    G, households, tps, river = _fixture()
    params = _params()
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense"
    )
    s0 = scenarios["S0"]
    s1 = scenarios["S1"]

    assert len(s1.tps) == len(s0.tps) + 2
    assert len(s1.recommended_tps) == 2
    assert set(s1.recommended_tps["tps_id"]) == {"TPS-NEW-01", "TPS-NEW-02"}
    assert s1.recommended_tps["is_recommended"].all()
    assert (s1.recommended_tps["snap_distance_m"] == 0.0).all()
    assert not s1.recommended_tps["isolated"].any()

    existing_nodes = {5}
    new_nodes = [int(n) for n in s1.recommended_tps["street_node"]]
    assert len(set(new_nodes)) == 2
    assert set(new_nodes).isdisjoint(existing_nodes)

    # Rata-rata d_eff_tps turun setelah 2 TPS baru ditambahkan.
    mean_before = float(s0.households_spatial["d_eff_tps"].mean())
    mean_after = float(s1.households_spatial["d_eff_tps"].mean())
    assert math.isfinite(mean_before) and math.isfinite(mean_after)
    assert mean_after < mean_before
    # nearest_tps_id pada rumah terdekat ikut terbarui ke TPS baru.
    assert set(s1.households_spatial["nearest_tps_id"].dropna()).issubset(
        set(s1.tps["tps_id"].astype(str))
    )
    # S0 tidak berubah karena S1.
    assert len(s0.tps) == 1
    assert s0.tps["tps_id"].tolist() == ["TPS1"]


def test_s2_and_s3_parameter_overrides():
    G, households, tps, river = _fixture()
    params = _params()
    params_before = copy.deepcopy(params)
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense"
    )

    # Params input tidak termutasi.
    assert params == params_before
    assert all(spec.params is not params for spec in scenarios.values())

    s0, s1, s2, s3 = (scenarios[k] for k in ("S0", "S1", "S2", "S3"))
    assert (s0.tps["pickup_interval"] == 2).all()
    assert (s2.tps["pickup_interval"] == 1).all()
    assert (s1.recommended_tps["pickup_interval"] == 2).all()
    assert len(s3.tps) == len(s1.tps)
    assert (s3.tps["pickup_interval"] == 1).all()
    assert len(s3.recommended_tps) == 2

    # S3 memakai data spasial S1 + pickup S2 + attitude boost 0.15.
    assert np.allclose(
        s3.households_spatial["d_eff_tps"].to_numpy(dtype=float),
        s1.households_spatial["d_eff_tps"].to_numpy(dtype=float),
    )
    assert s3.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.60)
    assert s0.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)
    assert s1.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)
    assert s2.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)

    # Mutasi params S3 tidak memengaruhi skenario lain.
    s3.params["attitude_by_zone"]["dense"]["mean"] = 0.99
    assert s0.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)
    assert s1.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)
    assert s2.params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.45)

    # Boost attitude diklip maksimum 1.0.
    params_clip = copy.deepcopy(params_before)
    params_clip["attitude_by_zone"]["dense"]["mean"] = 0.95
    scenarios_clip = build_scenarios(
        households, tps, river, G, params_clip, zone_type="dense"
    )
    assert scenarios_clip["S3"].params["attitude_by_zone"]["dense"]["mean"] == pytest.approx(1.0)
    assert params_clip["attitude_by_zone"]["dense"]["mean"] == pytest.approx(0.95)


def test_monte_carlo_paired_seeds_and_aggregation():
    G, households, tps, river = _fixture()
    params = _params()
    params["attitude_by_zone"]["dense"]["mean"] = 0.30
    params["decision_function"]["sigmoid_theta"] = 0.65
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense"
    )

    common = dict(
        zone_type="dense",
        n_runs=4,
        days=12,
        base_seed=42,
    )
    seq = run_monte_carlo(scenarios, backend="sequential", **common)
    seq2 = run_monte_carlo(scenarios, backend="sequential", n_jobs=1, **common)

    runs_seq = seq["runs_df"]
    runs_thr = seq2["runs_df"]
    assert seq["seeds"] == [42, 43, 44, 45]
    assert seq2["seeds"] == [42, 43, 44, 45]
    assert seq["backend"] == "sequential"
    assert seq2["backend"] == "sequential"
    assert seq["n_jobs"] == 1 and seq2["n_jobs"] == 1
    assert len(runs_seq) == 4 * 4
    assert len(runs_thr) == 4 * 4

    # Paired deterministic seeds: eksekusi sequential identik antar pemanggilan.
    assert runs_seq["scenario"].tolist() == runs_thr["scenario"].tolist()
    assert runs_seq["seed"].tolist() == runs_thr["seed"].tolist()
    for scenario in scenarios:
        group = runs_seq[runs_seq["scenario"] == scenario]
        assert group["seed"].tolist() == [42, 43, 44, 45]
    num_cols = runs_seq.select_dtypes(include=[np.number]).columns
    assert np.allclose(
        runs_seq[num_cols].to_numpy(dtype=float),
        runs_thr[num_cols].to_numpy(dtype=float),
        equal_nan=True,
    )

    # Agregasi summary mean/std sesuai runs_df.
    summary = seq["summary_df"].set_index("scenario")
    metrics = [
        "total_waste_to_river_kg",
        "total_waste_to_tps_kg",
        "river_disposal_share",
        "total_overflow_events",
        "mean_p_tps",
    ]
    for scenario in scenarios:
        group = runs_seq[runs_seq["scenario"] == scenario]
        assert summary.loc[scenario, "n_runs"] == 4
        for metric in metrics:
            assert summary.loc[scenario, f"{metric}_mean"] == pytest.approx(
                group[metric].mean()
            )
            assert summary.loc[scenario, f"{metric}_std"] == pytest.approx(
                group[metric].std(ddof=1)
            )

    # Reduksi sampah ke sungai terhadap S0 dihitung paired per seed.
    baseline = (
        runs_seq[runs_seq["scenario"] == "S0"]
        .set_index("seed")["total_waste_to_river_kg"]
    )
    for scenario in scenarios:
        group = runs_seq[runs_seq["scenario"] == scenario]
        if scenario == "S0":
            expected = np.zeros(len(group))
        else:
            base_vals = group["seed"].map(baseline).to_numpy(dtype=float)
            cur_vals = group["total_waste_to_river_kg"].to_numpy(dtype=float)
            expected = np.where(
                base_vals > 0.0,
                (base_vals - cur_vals) / base_vals * 100.0,
                0.0,
            )
        assert summary.loc[scenario, "river_reduction_pct_mean"] == pytest.approx(
            float(np.mean(expected))
        )
        assert summary.loc[scenario, "river_reduction_pct_std"] == pytest.approx(
            float(np.std(expected, ddof=1))
        )
    assert summary.loc["S0", "river_reduction_pct_mean"] == pytest.approx(0.0)
    assert summary.loc["S0", "river_reduction_pct_std"] == pytest.approx(0.0)

    # Agregasi harian: mean & std per (scenario, day), konsisten dengan summary.
    daily = seq["daily_df"]
    assert len(daily) == len(scenarios) * common["days"]
    for col in ("waste_to_river_kg_mean", "waste_to_river_kg_std", "mean_p_tps_mean"):
        assert col in daily.columns
    assert np.isfinite(daily.select_dtypes(include=[np.number]).to_numpy(dtype=float)).all()
    for scenario in scenarios:
        day_rows = daily[daily["scenario"] == scenario]
        assert len(day_rows) == common["days"]
        assert day_rows["waste_to_river_kg_mean"].sum() == pytest.approx(
            summary.loc[scenario, "total_waste_to_river_kg_mean"]
        )
        assert day_rows["mean_p_tps_mean"].mean() == pytest.approx(
            summary.loc[scenario, "mean_p_tps_mean"]
        )

    assert len(seq["recommended_tps"]) == 2
    assert len(seq2["recommended_tps"]) == 2
    assert seq["duration_s"] >= 0.0
    assert seq2["duration_s"] >= 0.0

    # Tambahan PERBAIKAN: median & CI95 pada summary.
    for scenario in scenarios:
        group = runs_seq[runs_seq["scenario"] == scenario]
        for metric in metrics:
            assert summary.loc[scenario, f"{metric}_median"] == pytest.approx(
                group[metric].median()
            )
            expected_ci95 = (
                1.96 * group[metric].std(ddof=1) / math.sqrt(len(group))
            )
            assert summary.loc[scenario, f"{metric}_ci95"] == pytest.approx(
                expected_ci95
            )
        expected_r_ci95 = (
            1.96 * summary.loc[scenario, "river_reduction_pct_std"]
            / math.sqrt(len(group))
        )
        assert summary.loc[scenario, "river_reduction_pct_ci95"] == pytest.approx(
            expected_r_ci95
        )

    # Tambahan PERBAIKAN: agregasi beban sungai per segmen (mc_river_bottleneck).
    river_df = seq["river_df"]
    assert len(river_df) == len(scenarios)  # 1 segmen sungai x 4 skenario
    assert set(river_df["scenario"]) == set(scenarios)
    for col in (
        "local_waste_kg_mean",
        "local_waste_kg_std",
        "cumulative_waste_kg_mean",
        "cumulative_waste_kg_std",
        "bottleneck_risk_score_mean",
        "bottleneck_risk_score_std",
    ):
        assert col in river_df.columns
        assert np.isfinite(pd.to_numeric(river_df[col]).to_numpy(dtype=float)).all()
    assert "geometry" in river_df.columns
    assert river_df.geometry.notna().all()
    assert np.allclose(
        river_df["local_waste_kg_mean"].to_numpy(dtype=float),
        river_df["cumulative_waste_kg_mean"].to_numpy(dtype=float),
    )  # hanya 1 segmen sungai


def test_monte_carlo_no_tps_no_river_edge_case():
    households = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2", "H3"],
            "est_occupants": [4, 4, 4],
            "street_node": [1, 2, 3],
            "snap_distance_m": [0.0, 0.0, 0.0],
            "isolated": [False, False, False],
            "weight": [1, 1, 1],
            "is_super_agent": [False, False, False],
            "d_eff_tps": [float("inf")] * 3,
            "d_eff_sungai": [float("inf")] * 3,
            "nearest_tps_id": [None, None, None],
            "nearest_river_segment_id": [None, None, None],
        },
        geometry=[Point(0.0, 0.0), Point(100.0, 0.0), Point(200.0, 0.0)],
        crs=32748,
    )
    tps = _empty_tps()
    river = _empty_river()
    params = _params()
    spec = ScenarioSpec(
        name="S0",
        label="Baseline",
        description="Tanpa TPS dan tanpa sungai.",
        households_spatial=households,
        tps=tps,
        river_bottleneck=river,
        params=params,
        recommended_tps=tps.iloc[0:0].copy(),
    )
    result = run_monte_carlo(
        {"S0": spec},
        zone_type="dense",
        n_runs=2,
        days=6,
        base_seed=42,
        backend="sequential",
    )

    runs_df = result["runs_df"]
    summary_df = result["summary_df"]
    daily_df = result["daily_df"]
    assert len(runs_df) == 2
    assert np.isfinite(
        runs_df.select_dtypes(include=[np.number]).to_numpy(dtype=float)
    ).all()
    assert np.isfinite(
        summary_df.select_dtypes(include=[np.number]).to_numpy(dtype=float)
    ).all()
    assert np.isfinite(
        daily_df.select_dtypes(include=[np.number]).to_numpy(dtype=float)
    ).all()
    assert summary_df.loc[0, "scenario"] == "S0"
    assert summary_df.loc[0, "river_reduction_pct_mean"] == pytest.approx(0.0)
    assert summary_df.loc[0, "river_reduction_pct_std"] == pytest.approx(0.0)
    assert result["recommended_tps"].empty
    assert "geometry" in result["recommended_tps"].columns
    assert set(RECOMMENDED_TPS_REQUIRED_COLUMNS).issubset(
        set(result["recommended_tps"].columns)
    )
    river_df = result["river_df"]
    assert river_df.empty
    assert {
        "cumulative_waste_kg_mean",
        "cumulative_waste_kg_std",
        "bottleneck_risk_score_mean",
        "bottleneck_risk_score_std",
    }.issubset(set(river_df.columns))
    assert "geometry" in river_df.columns
    # Tanpa TPS -> seluruh sampah tercatat ke sungai, tanpa overflow.
    assert (runs_df["total_overflow_events"] == 0.0).all()
    assert (runs_df["total_waste_to_tps_kg"] == 0.0).all()
    assert np.allclose(
        runs_df["river_disposal_share"].to_numpy(dtype=float), 1.0
    )


def test_monte_carlo_speed_1000_agents():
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
        description="Benchmark 1000 agen.",
        households_spatial=households,
        tps=tps,
        river_bottleneck=river,
        params=_params(),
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


def test_monte_carlo_rejects_threads_backend():
    G, households, tps, river = _fixture()
    scenarios = build_scenarios(
        households, tps, river, G, _params(), zone_type="dense"
    )
    with pytest.raises(ValueError, match="threads"):
        run_monte_carlo(
            scenarios,
            zone_type="dense",
            n_runs=1,
            days=2,
            base_seed=42,
            backend="threads",
            n_jobs=2,
        )


def test_s1_min_distance_and_fallback():
    G, households, tps, river = _fixture()
    params = _params()
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense"
    )
    rec = scenarios["S1"].recommended_tps
    assert len(rec) == 2
    p0, p1 = rec.geometry.iloc[0], rec.geometry.iloc[1]
    distance = math.hypot(p0.x - p1.x, p0.y - p1.y)
    assert distance >= params["scenarios"]["s1_min_distance_m"]

    # Jika jarak minimum melebihi diameter graf, fallback tetap memilih node
    # belum-terpakai yang berbeda (tidak error / berhenti sebelum n_new).
    scenarios_far = build_scenarios(
        households, tps, river, G, params, zone_type="dense", min_distance_m=1000.0
    )
    rec_far = scenarios_far["S1"].recommended_tps
    assert len(rec_far) == 2
    assert rec_far["street_node"].nunique() == 2
    assert set(rec_far["street_node"]).isdisjoint({5})


def test_s3_missing_zone_profile_uses_dense_fallback():
    G, households, tps, river = _fixture()
    params = _params()
    params["attitude_by_zone"].pop("residential", None)
    params_before = copy.deepcopy(params)

    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="residential"
    )
    assert params == params_before
    assert "residential" not in scenarios["S0"].params["attitude_by_zone"]

    profile = scenarios["S3"].params["attitude_by_zone"]["residential"]
    assert profile["mean"] == pytest.approx(0.45 + 0.15)
    assert profile["std"] == pytest.approx(0.15)

    model = WasteSimulationModel(
        households,
        tps,
        river,
        params=scenarios["S3"].params,
        zone_type="residential",
        seed=42,
    )
    assert model.attitude_mean == pytest.approx(profile["mean"])


def test_zero_baseline_river_reduction_safeguard():
    rows = []
    river_by_scenario = {
        "S0": [0.0, 0.0, 0.0, 0.0],
        "S1": [0.0, 0.0, 0.0, 0.0],
        "S2": [10.0, 20.0, 30.0, 40.0],
    }
    for scenario, values in river_by_scenario.items():
        for seed, value in zip([42, 43, 44, 45], values):
            rows.append(
                {
                    "scenario": scenario,
                    "seed": seed,
                    "total_waste_to_river_kg": value,
                }
            )
    summary = _aggregate_summary(
        pd.DataFrame(rows), ["S0", "S1", "S2"]
    ).set_index("scenario")

    assert summary.loc["S0", "river_reduction_pct_mean"] == pytest.approx(0.0)
    assert summary.loc["S1", "river_reduction_pct_mean"] == pytest.approx(0.0)
    assert summary.loc["S1", "river_reduction_pct_std"] == pytest.approx(0.0)
    for col in (
        "river_reduction_pct_mean",
        "river_reduction_pct_std",
        "river_reduction_pct_median",
        "river_reduction_pct_ci95",
    ):
        assert math.isnan(summary.loc["S2", col])


def _empty_tps_with_metadata(crs=32748):
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int32"),
            "nama_tps": pd.Series(dtype="str"),
            "jenis": pd.Series(dtype="str"),
            "kecamatan": pd.Series(dtype="str"),
            "alamat": pd.Series(dtype="str"),
            "kapasitas_asli": pd.Series(dtype="str"),
            "kapasitas_terbaca": pd.Series(dtype="bool"),
            "timbulan_asli": pd.Series(dtype="str"),
            "street_node": pd.Series(dtype="int64"),
            "snap_distance_m": pd.Series(dtype="float64"),
            "isolated": pd.Series(dtype="bool"),
        },
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def test_build_scenarios_empty_tps_dtypes_and_recommended_schema():
    G, households, _, river = _fixture()
    tps_empty = _empty_tps_with_metadata()
    households = compute_spatial_distances(households, tps_empty, river, G)
    params = _params()

    scenarios = build_scenarios(
        households,
        tps_empty,
        river,
        G,
        params,
        zone_type="dense",
        n_new_tps=1,
        new_tps_capacity_kg=1500.0,
    )
    s1 = scenarios["S1"]
    assert len(s1.tps) == 1
    assert s1.tps.crs == households.crs
    assert pd.api.types.is_integer_dtype(s1.tps["street_node"].dtype)
    for col in (
        "nama_tps",
        "jenis",
        "kecamatan",
        "alamat",
        "kapasitas_asli",
        "timbulan_asli",
    ):
        assert pd.api.types.is_string_dtype(s1.tps[col].dtype)
        assert pd.notna(s1.tps[col].iloc[0])
    assert pd.api.types.is_bool_dtype(s1.tps["kapasitas_terbaca"].dtype)
    assert bool(s1.tps["kapasitas_terbaca"].iloc[0]) is True
    assert bool(s1.tps["is_recommended"].iloc[0]) is True

    rec = s1.recommended_tps
    assert len(rec) == 1
    assert set(RECOMMENDED_TPS_REQUIRED_COLUMNS).issubset(set(rec.columns))
    assert "geometry" in rec.columns
    assert rec.crs == households.crs
    assert rec["capacity_kg"].iloc[0] == pytest.approx(1500.0)
    assert rec["kapasitas_asli"].iloc[0] == "1500 kg"
    assert rec["jenis"].iloc[0] == "Rekomendasi"
    assert pd.api.types.is_bool_dtype(rec["is_recommended"].dtype)
    assert pd.api.types.is_float_dtype(rec["hotspot_score"].dtype)
    assert math.isfinite(float(rec["hotspot_score"].iloc[0]))
    assert pd.api.types.is_integer_dtype(rec["street_node"].dtype)

    # n_new_tps == 0 -> recommended_tps kosong tetapi skema lengkap + CRS.
    scenarios_zero = build_scenarios(
        households,
        tps_empty,
        river,
        G,
        params,
        zone_type="dense",
        n_new_tps=0,
    )
    for name in ("S0", "S1", "S2", "S3"):
        rec_zero = scenarios_zero[name].recommended_tps
        assert rec_zero.empty
        assert set(RECOMMENDED_TPS_REQUIRED_COLUMNS).issubset(
            set(rec_zero.columns)
        )
        assert "geometry" in rec_zero.columns
        assert rec_zero.crs == households.crs


def test_run_experiments_outputs_and_cli_overrides(tmp_path, monkeypatch):
    G, households, tps, river = _fixture()
    in_dir = tmp_path / "pilot"
    in_dir.mkdir()
    ox.io.save_graphml(G, in_dir / "road_network.graphml")
    households.to_parquet(in_dir / "households_spatial.parquet", index=False)
    tps.to_parquet(in_dir / "tps.parquet", index=False)
    river.to_parquet(in_dir / "river_bottleneck.parquet", index=False)
    aoi = gpd.GeoDataFrame(
        {"zone_type": ["dense"]},
        geometry=[box(0.0, 0.0, 500.0, 100.0)],
        crs=32748,
    )
    aoi.to_file(in_dir / "aoi_utm.geojson", driver="GeoJSON")

    result = run_experiments(
        in_dir,
        n_runs=1,
        days=3,
        base_seed=42,
        backend="sequential",
        n_new_tps=1,
        new_tps_capacity_kg=1500.0,
    )

    for filename in (
        "mc_summary.csv",
        "mc_runs.parquet",
        "mc_daily.parquet",
        "mc_river_bottleneck.parquet",
        "recommended_tps.parquet",
        "experiments_metadata.json",
    ):
        assert (in_dir / filename).exists()

    summary = pd.read_csv(in_dir / "mc_summary.csv")
    assert {"river_reduction_pct_median", "river_reduction_pct_ci95"}.issubset(
        set(summary.columns)
    )
    rec = gpd.read_parquet(in_dir / "recommended_tps.parquet")
    assert len(rec) == 1
    assert rec["capacity_kg"].iloc[0] == pytest.approx(1500.0)
    assert set(RECOMMENDED_TPS_REQUIRED_COLUMNS).issubset(set(rec.columns))
    assert bool(rec["is_recommended"].all()) is True

    river_agg = gpd.read_parquet(in_dir / "mc_river_bottleneck.parquet")
    assert len(river_agg) == 4
    assert "cumulative_waste_kg_mean" in river_agg.columns
    assert "geometry" in river_agg.columns

    metadata = json.loads(
        (in_dir / "experiments_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["outputs"]["river_bottleneck"] == "mc_river_bottleneck.parquet"
    assert metadata["scenario_overrides"]["s1_new_tps_count"] == 1
    assert metadata["scenario_overrides"]["s1_new_tps_capacity_kg"] == 1500.0
    assert metadata["recommended_tps_ids"] == rec["tps_id"].tolist()
    assert len(result["river_df"]) == 4

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_experiments",
            "--in-dir",
            str(in_dir),
            "--s1-new-tps",
            "3",
            "--s1-capacity-kg",
            "3000",
            "--s1-min-distance-m",
            "50",
        ],
    )
    args = _parse_args()
    assert args.s1_new_tps == 3
    assert args.s1_capacity_kg == pytest.approx(3000.0)
    assert args.s1_min_distance_m == pytest.approx(50.0)


def test_monte_carlo_single_run_std_zero_not_nan():
    G, households, tps, river = _fixture()
    params = _params()
    scenarios = build_scenarios(
        households, tps, river, G, params, zone_type="dense"
    )
    result = run_monte_carlo(
        scenarios,
        zone_type="dense",
        n_runs=1,
        days=3,
        base_seed=42,
        backend="sequential",
    )

    summary = result["summary_df"]
    assert len(summary) == 4
    for col in (c for c in summary.columns if c.endswith(("_std", "_ci95"))):
        vals = summary[col].to_numpy(dtype=float)
        assert np.isfinite(vals).all()
        assert np.allclose(vals, 0.0)

    daily = result["daily_df"]
    assert len(daily) == 4 * 3
    for col in (c for c in daily.columns if c.endswith("_std")):
        vals = daily[col].to_numpy(dtype=float)
        assert np.isfinite(vals).all()
        assert np.allclose(vals, 0.0)

    river_df = result["river_df"]
    assert len(river_df) == 4
    for col in (c for c in river_df.columns if c.endswith("_std")):
        vals = river_df[col].to_numpy(dtype=float)
        assert np.isfinite(vals).all()
        assert np.allclose(vals, 0.0)


def test_select_new_tps_empty_households_guard():
    G, households, tps, river = _fixture()
    empty_households = households.iloc[0:0].copy()
    params = _params()

    tps_out, hh_out = select_new_tps_locations(
        empty_households, tps, river, G, n_new=2
    )
    assert len(tps_out) == len(tps)
    assert hh_out.empty
    assert tps_out.crs == empty_households.crs

    scenarios = build_scenarios(
        empty_households, tps, river, G, params, zone_type="dense"
    )
    for name in ("S0", "S1", "S2", "S3"):
        rec = scenarios[name].recommended_tps
        assert rec.empty
        assert set(RECOMMENDED_TPS_REQUIRED_COLUMNS).issubset(set(rec.columns))
        assert "geometry" in rec.columns
        assert rec.crs == empty_households.crs
    assert len(scenarios["S1"].tps) == len(tps)


def test_invalid_street_node_falls_back_to_geometry(monkeypatch):
    G = _line_graph(5)

    def _raise(*args, **kwargs):
        raise RuntimeError("nearest_nodes unavailable")

    monkeypatch.setattr(
        "src.simulation.scenarios.ox.distance.nearest_nodes", _raise
    )

    households = gpd.GeoDataFrame(
        {
            "building_id": ["H1", "H2"],
            "est_occupants": [4, 4],
            "street_node": [999999, 888888],
            "snap_distance_m": [0.0, 0.0],
            "isolated": [False, False],
            "weight": [1, 1],
            "is_super_agent": [False, False],
            "d_eff_tps": [100.0, 80.0],
            "d_eff_sungai": [400.0, 100.0],
            "nearest_tps_id": ["TPS1", "TPS1"],
            "nearest_river_segment_id": ["SEG1", "SEG1"],
        },
        geometry=[Point(123.0, 45.0), Point(300.0, 60.0)],
        crs=32748,
    )
    tps = _empty_tps(crs=32748)
    river = _empty_river(crs=32748)

    tps_out, hh_out = select_new_tps_locations(
        households, tps, river, G, n_new=1, min_distance_m=0.0
    )
    assert len(hh_out) == 2
    assert len(tps_out) == 1
    rec = tps_out[tps_out["is_recommended"].astype(bool)]
    assert len(rec) == 1
    geom = rec.geometry.iloc[0]
    assert geom.x == pytest.approx(300.0)
    assert geom.y == pytest.approx(60.0)
