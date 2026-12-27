"""Monte Carlo runner Fase 4: 30-50x iterasi paired seeds + agregasi mean/std."""
from __future__ import annotations

import copy
import logging
import time

import geopandas as gpd
import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from ..simulation.model import WasteSimulationModel
from ..simulation.scenarios import _ensure_recommended_frame
from ..utils import safe_stats as _safe_stats
from .analysis import build_convergence_frame, build_paired_differences_frame

logger = logging.getLogger(__name__)

# Backend eksekusi Monte Carlo yang valid. "threads" sengaja dihapus: simulasi
# Mesa berbasis Python bersifat CPU-bound sehingga thread hanya menambah
# kontensi GIL; paralelisme sejati memakai multi-proses "loky".
VALID_BACKENDS = ("sequential", "loky")

SUMMARY_METRICS = [
    "total_waste_to_river_kg",
    "total_waste_to_tps_kg",
    "river_disposal_share",
    "total_overflow_events",
    "mean_p_tps",
]

# Metrik tambahan v2.3 (PRD v2.3 §7). Hanya diagregasi bila kolomnya ada di
# runs_df, sehingga jalur legacy v1.5 tidak berubah.
V23_SUMMARY_METRICS = [
    "total_direct_river_waste_kg",
    "total_indirect_washoff_kg",
    "total_tps_overflow_added_kg",
    "total_tps_overflow_collected_kg",
    "total_tps_bin_collected_kg",
    "total_drain_disposed_kg",
    "total_burned_waste_kg",
    "total_trash_rack_captured_kg",
    "mean_sn_formal",
    "mean_sn_river",
    "mean_sn_drain",
    "max_mass_balance_error_kg",
]

RIVER_METRICS = [
    "local_waste_kg",
    "cumulative_waste_kg",
    "bottleneck_risk_score",
]


def _run_single(scenario, days: int, seed: int, zone_type: str):
    """Jalankan satu simulasi untuk satu (skenario, seed)."""
    model = WasteSimulationModel(
        households_spatial=scenario.households_spatial,
        tps=scenario.tps,
        river_bottleneck=scenario.river_bottleneck,
        params=copy.deepcopy(scenario.params),
        zone_type=zone_type,
        seed=int(seed),
        telemetry=False,
    )
    model.run(int(days))

    summary = model.get_summary()
    summary.pop("params", None)
    summary["scenario"] = scenario.name
    summary["seed"] = int(seed)

    daily = model.datacollector.get_model_vars_dataframe().reset_index(drop=True)
    daily = daily.copy()
    daily.insert(0, "scenario", scenario.name)
    daily.insert(1, "seed", int(seed))

    river = model.get_river_results().reset_index(drop=True)
    river = river.copy()
    if len(river) > 0 and "segment_id" not in river.columns:
        river["segment_id"] = [f"SEG-{i:05d}" for i in range(len(river))]
    river.insert(0, "scenario", scenario.name)
    river.insert(1, "seed", int(seed))
    return summary, daily, river


def _safe_mean_std(values) -> tuple[float, float]:
    mean, std, _, _ = _safe_stats(values)
    if not np.isfinite(mean):
        return 0.0, 0.0
    return mean, std


def _aggregate_daily(dailies: list[pd.DataFrame], n_runs: int) -> pd.DataFrame:
    if not dailies:
        return pd.DataFrame(columns=["scenario", "day"])
    daily_all = pd.concat(dailies, ignore_index=True)
    if daily_all.empty:
        return pd.DataFrame(columns=["scenario", "day"])

    metric_cols = [
        col for col in daily_all.columns if col not in ("scenario", "seed", "day")
    ]
    grouped = daily_all.groupby(["scenario", "day"], sort=True)[metric_cols]
    daily_df = grouped.agg(["mean", "std"])
    daily_df.columns = [f"{metric}_{stat}" for metric, stat in daily_df.columns]
    daily_df = daily_df.reset_index()

    ordered_cols = ["scenario", "day"]
    for metric in metric_cols:
        ordered_cols.extend([f"{metric}_mean", f"{metric}_std"])
    daily_df = daily_df[ordered_cols]
    # n_runs == 1 (atau grup dengan 1 observasi) -> std pandas NaN; set 0.0
    # agar agregasi harian konsisten dengan summary & river (std=0, bukan NaN).
    for col in ordered_cols:
        if col.endswith("_std"):
            daily_df[col] = pd.to_numeric(
                daily_df[col], errors="coerce"
            ).fillna(0.0)
    return daily_df


def _paired_river_reduction(
    sub: pd.DataFrame,
    baseline_series: pd.Series,
) -> np.ndarray:
    """Reduksi (%) paired per seed; safeguard bila baseline S0 == 0."""
    n = len(sub)
    if n == 0:
        return np.zeros(0, dtype=float)
    if len(baseline_series):
        base_vals = sub["seed"].map(baseline_series).to_numpy(dtype=float)
    else:
        base_vals = np.full(n, np.nan, dtype=float)
    cur_vals = pd.to_numeric(
        sub.get("total_waste_to_river_kg", pd.Series(np.nan, index=sub.index)),
        errors="coerce",
    ).to_numpy(dtype=float)

    reduction = np.full(n, np.nan, dtype=float)
    finite_both = np.isfinite(base_vals) & np.isfinite(cur_vals)
    positive_base = finite_both & (base_vals > 0.0)
    reduction[positive_base] = (
        (base_vals[positive_base] - cur_vals[positive_base])
        / base_vals[positive_base]
        * 100.0
    )
    # Safeguard 7: baseline 0 kg -> 0% jika target juga 0, selain itu NaN.
    zero_base = finite_both & (base_vals == 0.0)
    reduction[zero_base & (cur_vals == 0.0)] = 0.0
    return reduction


def _aggregate_summary(
    runs_df: pd.DataFrame,
    scenario_names: list[str],
) -> pd.DataFrame:
    if runs_df.empty:
        return pd.DataFrame(columns=["scenario", "n_runs"])

    baseline_key = "S0" if "S0" in scenario_names else scenario_names[0]
    baseline = runs_df[runs_df["scenario"] == baseline_key]
    baseline_series = (
        baseline.set_index("seed")["total_waste_to_river_kg"]
        if "total_waste_to_river_kg" in baseline.columns
        else pd.Series(dtype=float)
    )

    rows = []
    for name in scenario_names:
        sub = runs_df[runs_df["scenario"] == name]
        row: dict = {"scenario": name, "n_runs": int(len(sub))}
        for metric in SUMMARY_METRICS:
            if metric in sub.columns and len(sub) > 0:
                mean, std, median, ci95 = _safe_stats(sub[metric])
            else:
                mean = std = median = ci95 = 0.0
            row[f"{metric}_mean"] = mean
            row[f"{metric}_std"] = std
            row[f"{metric}_median"] = median
            row[f"{metric}_ci95"] = ci95
        for metric in V23_SUMMARY_METRICS:
            if metric not in runs_df.columns:
                continue
            if len(sub) > 0:
                mean, std, median, ci95 = _safe_stats(sub[metric])
            else:
                mean = std = median = ci95 = float("nan")
            row[f"{metric}_mean"] = mean
            row[f"{metric}_std"] = std
            row[f"{metric}_median"] = median
            row[f"{metric}_ci95"] = ci95

        # Reduksi (%) sampah ke sungai relatif terhadap S0, paired per seed.
        if name == baseline_key:
            reduction = np.zeros(len(sub), dtype=float)
        else:
            reduction = _paired_river_reduction(sub, baseline_series)

        if len(reduction) > 0:
            r_mean, r_std, r_median, r_ci95 = _safe_stats(reduction)
        else:
            r_mean = r_std = r_median = r_ci95 = 0.0
        row["river_reduction_pct_mean"] = r_mean
        row["river_reduction_pct_std"] = r_std
        row["river_reduction_pct_median"] = r_median
        row["river_reduction_pct_ci95"] = r_ci95
        rows.append(row)

    return pd.DataFrame(rows)


def _empty_river_df(crs=None) -> gpd.GeoDataFrame:
    data = {
        "scenario": pd.Series(dtype="str"),
        "segment_id": pd.Series(dtype="str"),
    }
    for metric in RIVER_METRICS:
        data[f"{metric}_mean"] = pd.Series(dtype="float64")
        data[f"{metric}_std"] = pd.Series(dtype="float64")
    return gpd.GeoDataFrame(
        data,
        geometry=gpd.GeoSeries([], crs=crs),
        crs=crs,
    )


def _aggregate_river(rivers: list[pd.DataFrame]) -> gpd.GeoDataFrame:
    """Agregasi mean/std beban sampah per segmen sungai per skenario."""
    non_empty = [r for r in rivers if r is not None and len(r) > 0]
    if not non_empty:
        crs = None
        for frame in rivers:
            crs = getattr(frame, "crs", None)
            if crs is not None:
                break
        return _empty_river_df(crs=crs)

    first = non_empty[0]
    crs = getattr(first, "crs", None)
    try:
        geom_name = first.geometry.name
    except Exception as exc:
        logger.debug("Nama kolom geometri sungai tidak ditemukan: %s", exc)
        geom_name = "geometry" if "geometry" in first.columns else None

    frames = []
    for frame in non_empty:
        f = frame.copy()
        if "segment_id" not in f.columns:
            f["segment_id"] = [f"SEG-{i:05d}" for i in range(len(f))]
        for metric in RIVER_METRICS:
            if metric not in f.columns:
                f[metric] = np.nan
        frames.append(f)

    if geom_name is None:
        geom_name = "geometry"
        for f in frames:
            f[geom_name] = None

    all_river = gpd.GeoDataFrame(
        pd.concat(frames, ignore_index=True),
        geometry=geom_name,
        crs=crs,
    )
    attr_cols = [
        c
        for c in all_river.columns
        if c not in ("scenario", "seed", "segment_id", geom_name, *RIVER_METRICS)
    ]

    rows = []
    for (scenario, seg_id), grp in all_river.groupby(
        ["scenario", "segment_id"], sort=True, dropna=False
    ):
        row: dict = {
            "scenario": str(scenario),
            "segment_id": "" if pd.isna(seg_id) else str(seg_id),
        }
        for col in attr_cols:
            row[col] = grp[col].iloc[0]
        for metric in RIVER_METRICS:
            vals = pd.to_numeric(grp[metric], errors="coerce").to_numpy(dtype=float)
            finite = vals[np.isfinite(vals)]
            if len(finite):
                row[f"{metric}_mean"] = float(np.mean(finite))
                row[f"{metric}_std"] = (
                    float(np.std(finite, ddof=1)) if len(finite) > 1 else 0.0
                )
            else:
                row[f"{metric}_mean"] = 0.0
                row[f"{metric}_std"] = 0.0
        row[geom_name] = grp[geom_name].iloc[0]
        rows.append(row)

    if not rows:
        return _empty_river_df(crs=crs)
    out = gpd.GeoDataFrame(rows, geometry=geom_name, crs=crs)
    ordered_cols = ["scenario", "segment_id", *attr_cols]
    for metric in RIVER_METRICS:
        ordered_cols.extend([f"{metric}_mean", f"{metric}_std"])
    ordered_cols.append(geom_name)
    out = out[ordered_cols]
    return out.reset_index(drop=True)


def _collect_recommended_tps(scenarios: dict) -> gpd.GeoDataFrame:
    first = next(iter(scenarios.values()), None)
    crs = None
    if first is not None:
        crs = getattr(getattr(first, "households_spatial", None), "crs", None)
        if crs is None:
            crs = getattr(getattr(first, "tps", None), "crs", None)

    for key in ("S1", "S3"):
        spec = scenarios.get(key)
        rec = getattr(spec, "recommended_tps", None) if spec is not None else None
        if rec is not None and len(rec) > 0:
            return _ensure_recommended_frame(rec, crs=crs)
    for spec in scenarios.values():
        rec = getattr(spec, "recommended_tps", None)
        if rec is not None and len(rec) > 0:
            return _ensure_recommended_frame(rec, crs=crs)

    if first is not None:
        rec = getattr(first, "recommended_tps", None)
        if rec is not None:
            return _ensure_recommended_frame(rec.iloc[0:0].copy(), crs=crs)
        tps = getattr(first, "tps", None)
        if tps is not None:
            return _ensure_recommended_frame(tps.iloc[0:0].copy(), crs=crs)
    return _ensure_recommended_frame(None, crs=crs)


def run_monte_carlo(
    scenarios: dict,
    zone_type: str = "dense",
    n_runs: int = 30,
    days: int = 30,
    base_seed: int = 42,
    backend: str = "sequential",
    n_jobs: int = 1,
) -> dict:
    """Jalankan Monte Carlo paired seeds untuk semua skenario & agregasi hasil."""
    if backend not in VALID_BACKENDS:
        raise ValueError(
            f"Backend '{backend}' tidak didukung. Gunakan salah satu dari "
            f"{VALID_BACKENDS} (backend 'threads' dihapus karena kontensi GIL "
            "Python)."
        )
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("scenarios harus dict berisi minimal satu ScenarioSpec")
    n_runs = int(n_runs)
    days = int(days)
    if n_runs < 1:
        raise ValueError("n_runs harus >= 1")
    base_seed = int(base_seed)
    seeds = [base_seed + i for i in range(n_runs)]
    scenario_names = list(scenarios.keys())

    tasks = [
        (scenarios[name], days, seed, zone_type)
        for name in scenario_names
        for seed in seeds
    ]

    t0 = time.perf_counter()
    if backend == "sequential" or n_jobs == 1:
        effective_backend = "sequential"
        effective_n_jobs = 1
        results = [_run_single(*task) for task in tasks]
    else:
        effective_backend = "loky"
        effective_n_jobs = n_jobs
        results = Parallel(n_jobs=effective_n_jobs, backend="loky")(
            delayed(_run_single)(*task) for task in tasks
        )
    duration_s = time.perf_counter() - t0

    summaries = [item[0] for item in results]
    dailies = [item[1] for item in results]
    rivers = [item[2] for item in results]

    runs_df = pd.DataFrame(summaries)
    if not runs_df.empty:
        front = ["scenario", "seed"]
        rest = [c for c in runs_df.columns if c not in front]
        runs_df = runs_df[front + rest]
    runs_df = runs_df.reset_index(drop=True)

    daily_df = _aggregate_daily(dailies, n_runs=n_runs)
    summary_df = _aggregate_summary(runs_df, scenario_names)
    river_df = _aggregate_river(rivers)
    recommended_tps = _collect_recommended_tps(scenarios)

    convergence_frame = build_convergence_frame(runs_df, metric="total_waste_to_river_kg")
    paired_diffs_frame = build_paired_differences_frame(
        runs_df, metric="total_waste_to_river_kg"
    )

    return {
        "runs_df": runs_df,
        "daily_df": daily_df,
        "summary_df": summary_df,
        "river_df": river_df,
        "recommended_tps": recommended_tps,
        "convergence_frame": convergence_frame,
        "paired_diffs_frame": paired_diffs_frame,
        "duration_s": round(float(duration_s), 4),
        "backend": effective_backend,
        "n_jobs": int(effective_n_jobs),
        "n_runs": n_runs,
        "days": days,
        "base_seed": base_seed,
        "seeds": seeds,
        "zone_type": zone_type,
    }
