"""Analisis lanjutan Monte Carlo: konvergensi & distribusi selisih berpasangan."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

CONVERGENCE_COLUMNS = [
    "scenario",
    "metric",
    "n",
    "running_mean",
    "running_std",
    "running_ci95",
]
PAIRED_DIFF_COLUMNS = [
    "scenario",
    "seed",
    "metric",
    "baseline_value",
    "scenario_value",
    "diff",
    "diff_pct",
]

COVERAGE_COLUMNS = [
    "scenario",
    "coverage_threshold_m",
    "n_households",
    "n_within_threshold",
    "coverage_pct",
    "median_d_eff_tps",
    "n_within_median",
    "p_median_coverage_pct",
]

DEFAULT_COVERAGE_THRESHOLD_M = 50.0


def build_scenario_coverage(scenarios) -> pd.DataFrame:
    """Metrik coverage/p-median dari jarak efektif TPS per skenario.

    Untuk setiap skenario: rumah dengan ``d_eff_tps <= threshold`` dihitung
    (coverage), median ``d_eff_tps`` didefinisikan sebagai p-median dan
    rasio rumah di dalam median ikut dihitung.
    """
    rows: list[dict] = []
    for name, spec in (scenarios or {}).items():
        hh = getattr(spec, "households_spatial", None)
        if hh is None or hh.empty or "d_eff_tps" not in hh.columns:
            continue
        vals = pd.to_numeric(hh["d_eff_tps"], errors="coerce").dropna()
        arr = vals.to_numpy(dtype=float)
        arr = arr[np.isfinite(arr)]
        n = int(len(arr))
        threshold = float(DEFAULT_COVERAGE_THRESHOLD_M)
        within = int((arr <= threshold).sum()) if n else 0
        if n:
            median = float(np.median(arr))
            n_within_median = int((arr <= median).sum())
        else:
            median = float("nan")
            n_within_median = 0
        rows.append(
            {
                "scenario": str(name),
                "coverage_threshold_m": threshold,
                "n_households": n,
                "n_within_threshold": int(within),
                "coverage_pct": float(within / n * 100.0) if n else float("nan"),
                "median_d_eff_tps": float(median) if n else float("nan"),
                "n_within_median": int(n_within_median),
                "p_median_coverage_pct": float(n_within_median / n * 100.0)
                if n
                else float("nan"),
            }
        )
    return pd.DataFrame(rows, columns=COVERAGE_COLUMNS)


def _finite_values(values) -> np.ndarray:
    arr = pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype=float)
    return arr[np.isfinite(arr)]


def build_convergence_frame(
    runs_df: pd.DataFrame | None,
    metric: str = "total_waste_to_river_kg",
    scenario_names: list[str] | None = None,
) -> pd.DataFrame:
    """Running mean/std/CI95 sepanjang penambahan seed untuk tiap skenario."""
    if runs_df is None or runs_df.empty or "scenario" not in runs_df.columns:
        return pd.DataFrame(columns=CONVERGENCE_COLUMNS)
    if metric not in runs_df.columns:
        return pd.DataFrame(columns=CONVERGENCE_COLUMNS)
    names = (
        list(scenario_names)
        if scenario_names
        else sorted(runs_df["scenario"].astype(str).unique().tolist())
    )
    rows: list[dict] = []
    for scenario in names:
        sub = runs_df[runs_df["scenario"].astype(str) == str(scenario)]
        if "seed" in sub.columns:
            sub = sub.sort_values("seed", kind="mergesort")
        vals = pd.to_numeric(sub[metric], errors="coerce").to_numpy(dtype=float)
        vals = vals[np.isfinite(vals)]
        for n in range(1, len(vals) + 1):
            window = vals[:n]
            mean = float(np.mean(window))
            std = float(np.std(window, ddof=1)) if n > 1 else 0.0
            ci95 = float(1.96 * std / math.sqrt(n))
            rows.append(
                {
                    "scenario": str(scenario),
                    "metric": str(metric),
                    "n": int(n),
                    "running_mean": mean,
                    "running_std": std,
                    "running_ci95": ci95,
                }
            )
    return pd.DataFrame(rows, columns=CONVERGENCE_COLUMNS)


def build_paired_differences_frame(
    runs_df: pd.DataFrame | None,
    metric: str = "total_waste_to_river_kg",
    baseline_key: str | None = None,
) -> pd.DataFrame:
    """Selisih berpasangan per seed: baseline - skenario (positif = turun)."""
    if runs_df is None or runs_df.empty or "scenario" not in runs_df.columns:
        return pd.DataFrame(columns=PAIRED_DIFF_COLUMNS)
    if metric not in runs_df.columns:
        return pd.DataFrame(columns=PAIRED_DIFF_COLUMNS)
    scenarios = list(dict.fromkeys(runs_df["scenario"].astype(str).tolist()))
    base = baseline_key if baseline_key else ("S0" if "S0" in scenarios else scenarios[0])
    baseline_rows = runs_df[runs_df["scenario"].astype(str) == str(base)]
    if "seed" in baseline_rows.columns:
        baseline_by_seed = pd.to_numeric(
            baseline_rows.set_index("seed")[metric], errors="coerce"
        )
    else:
        baseline_by_seed = pd.Series(dtype=float)

    rows: list[dict] = []
    for scenario in scenarios:
        sub = runs_df[runs_df["scenario"].astype(str) == str(scenario)]
        if "seed" in sub.columns:
            sub = sub.sort_values("seed", kind="mergesort")
        seeds = sub["seed"].tolist() if "seed" in sub.columns else list(range(len(sub)))
        cur_vals = pd.to_numeric(sub[metric], errors="coerce").to_numpy(dtype=float)
        if "seed" in sub.columns:
            base_vals = sub["seed"].map(baseline_by_seed).to_numpy(dtype=float)
        else:
            base_vals = np.full(len(sub), np.nan, dtype=float)
        for seed, base_val, cur_val in zip(seeds, base_vals, cur_vals):
            if not (np.isfinite(base_val) and np.isfinite(cur_val)):
                diff = float("nan")
                diff_pct = float("nan")
            else:
                diff = float(base_val - cur_val)
                if base_val > 0.0:
                    diff_pct = float(diff / base_val * 100.0)
                elif base_val == 0.0 and cur_val == 0.0:
                    diff_pct = 0.0
                else:
                    diff_pct = float("nan")
            rows.append(
                {
                    "scenario": str(scenario),
                    "seed": seed,
                    "metric": str(metric),
                    "baseline_value": float(base_val) if np.isfinite(base_val) else float("nan"),
                    "scenario_value": float(cur_val) if np.isfinite(cur_val) else float("nan"),
                    "diff": diff,
                    "diff_pct": diff_pct,
                }
            )
    return pd.DataFrame(rows, columns=PAIRED_DIFF_COLUMNS)


def paired_diff_stats(
    runs_df: pd.DataFrame,
    scenario: str,
    baseline_series: pd.Series,
    metric: str = "total_waste_to_river_kg",
) -> tuple[float, float, float, float]:
    """(mean, std, median, ci95) selisih kg baseline - skenario untuk satu skenario."""
    sub = runs_df[runs_df["scenario"].astype(str) == str(scenario)]
    n = len(sub)
    if n == 0 or metric not in sub.columns:
        return 0.0, 0.0, 0.0, 0.0
    if len(baseline_series):
        base_vals = sub["seed"].map(baseline_series).to_numpy(dtype=float)
    else:
        base_vals = np.full(n, np.nan, dtype=float)
    cur_vals = pd.to_numeric(sub[metric], errors="coerce").to_numpy(dtype=float)
    finite = np.isfinite(base_vals) & np.isfinite(cur_vals)
    diffs = base_vals[finite] - cur_vals[finite]
    if len(diffs) == 0:
        return 0.0, 0.0, 0.0, 0.0
    mean = float(np.mean(diffs))
    std = float(np.std(diffs, ddof=1)) if len(diffs) > 1 else 0.0
    median = float(np.median(diffs))
    ci95 = float(1.96 * std / math.sqrt(len(diffs)))
    return mean, std, median, ci95
