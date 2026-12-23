"""Analisis sensitivitas one-at-a-time untuk parameter kunci ABM."""
from __future__ import annotations

import copy
import math

import geopandas as gpd
import numpy as np
import pandas as pd

from ..simulation.model import WasteSimulationModel

SENSITIVITY_COLUMNS = [
    "parameter",
    "parameter_label",
    "value",
    "delta",
    "n_runs",
    "total_waste_to_river_kg_mean",
    "total_waste_to_river_kg_std",
    "total_overflow_events_mean",
    "total_overflow_events_std",
    "river_disposal_share_mean",
    "mean_p_tps_mean",
]

PARAMETER_SPECS = [
    {
        "name": "attitude_mean",
        "label": "Attitude mean (zona)",
        "delta": 0.10,
    },
    {
        "name": "sigmoid_theta",
        "label": "Ambang sigmoid (theta)",
        "delta": 0.10,
    },
    {
        "name": "w3_pbc",
        "label": "Bobot TPB w3 (PBC)",
        "delta": 0.10,
    },
]


def _zone_profile(params: dict, zone_type: str) -> dict:
    profiles = params.get("attitude_by_zone")
    if not isinstance(profiles, dict):
        profiles = {}
        params["attitude_by_zone"] = profiles
    profile = profiles.get(zone_type)
    if not isinstance(profile, dict):
        fallback = profiles.get("dense")
        profile = copy.deepcopy(fallback) if isinstance(fallback, dict) else {}
        profiles[zone_type] = profile
    return profile


def _apply_parameter(params: dict, zone_type: str, name: str, delta: float):
    """Kembalikan (params_baru, nilai_efektif)."""
    new_params = copy.deepcopy(params) if isinstance(params, dict) else {}
    if name == "attitude_mean":
        profile = _zone_profile(new_params, zone_type)
        default_mean = 0.45 if zone_type == "dense" else 0.65
        try:
            current = float(profile.get("mean", default_mean))
        except (TypeError, ValueError):
            current = default_mean
        value = float(np.clip(current + float(delta), 0.0, 1.0))
        profile["mean"] = value
        return new_params, value
    if name == "sigmoid_theta":
        decision = new_params.setdefault("decision_function", {})
        if not isinstance(decision, dict):
            decision = {}
            new_params["decision_function"] = decision
        try:
            current = float(decision.get("sigmoid_theta", 0.5))
        except (TypeError, ValueError):
            current = 0.5
        value = float(current + float(delta))
        decision["sigmoid_theta"] = value
        return new_params, value
    if name == "w3_pbc":
        weights = new_params.setdefault("tpb_weights", {})
        if not isinstance(weights, dict):
            weights = {}
            new_params["tpb_weights"] = weights
        defaults = {"w1_attitude": 0.3, "w2_norm": 0.3, "w3_pbc": 0.4}
        vals = {}
        for key, default in defaults.items():
            try:
                vals[key] = max(0.0, float(weights.get(key, default)))
            except (TypeError, ValueError):
                vals[key] = default
        vals["w3_pbc"] = max(0.0, vals["w3_pbc"] + float(delta))
        total = sum(vals.values())
        if total <= 0.0:
            vals = dict(defaults)
            total = 1.0
        for key in defaults:
            weights[key] = float(vals[key] / total)
        return new_params, float(weights["w3_pbc"])
    raise ValueError(f"parameter sensitivitas tidak dikenal: {name!r}")


def _safe_stats(values) -> tuple[float, float]:
    arr = pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    if len(finite) == 0:
        return 0.0, 0.0
    mean = float(np.mean(finite))
    std = float(np.std(finite, ddof=1)) if len(finite) > 1 else 0.0
    return mean, std


def _run_config(
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    river_bottleneck: gpd.GeoDataFrame,
    params: dict,
    zone_type: str,
    n_runs: int,
    days: int,
    base_seed: int,
) -> dict:
    river_vals: list[float] = []
    overflow_vals: list[float] = []
    share_vals: list[float] = []
    p_vals: list[float] = []
    for offset in range(int(n_runs)):
        model = WasteSimulationModel(
            households_spatial=households_spatial,
            tps=tps,
            river_bottleneck=river_bottleneck,
            params=copy.deepcopy(params),
            zone_type=zone_type,
            seed=int(base_seed) + offset,
            telemetry=False,
        )
        model.run(int(days))
        summary = model.get_summary()
        river_vals.append(float(summary.get("total_waste_to_river_kg", 0.0)))
        overflow_vals.append(float(summary.get("total_overflow_events", 0.0)))
        share_vals.append(float(summary.get("river_disposal_share", 0.0)))
        p_vals.append(float(summary.get("mean_p_tps", 0.0)))
    r_mean, r_std = _safe_stats(river_vals)
    o_mean, o_std = _safe_stats(overflow_vals)
    s_mean, _ = _safe_stats(share_vals)
    p_mean, _ = _safe_stats(p_vals)
    return {
        "n_runs": int(n_runs),
        "total_waste_to_river_kg_mean": r_mean,
        "total_waste_to_river_kg_std": r_std,
        "total_overflow_events_mean": o_mean,
        "total_overflow_events_std": o_std,
        "river_disposal_share_mean": s_mean,
        "mean_p_tps_mean": p_mean,
    }


def run_sensitivity_analysis(
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    river_bottleneck: gpd.GeoDataFrame,
    params: dict,
    zone_type: str = "dense",
    n_runs: int = 5,
    days: int = 30,
    base_seed: int = 42,
    parameter_specs: list[dict] | None = None,
) -> pd.DataFrame:
    """One-at-a-time sensitivity: baseline + delta negatif/positif tiap parameter."""
    n_runs = int(n_runs)
    days = int(days)
    if n_runs < 1:
        raise ValueError("n_runs harus >= 1")
    if days < 1:
        raise ValueError("days harus >= 1")
    specs = parameter_specs if parameter_specs is not None else PARAMETER_SPECS
    base_params = copy.deepcopy(params) if isinstance(params, dict) else {}

    baseline_stats = _run_config(
        households_spatial,
        tps,
        river_bottleneck,
        base_params,
        zone_type,
        n_runs,
        days,
        base_seed,
    )
    rows = [
        {
            "parameter": "baseline",
            "parameter_label": "Baseline",
            "value": float("nan"),
            "delta": 0.0,
            **baseline_stats,
        }
    ]
    for spec in specs:
        name = str(spec["name"])
        label = str(spec.get("label", name))
        delta_mag = abs(float(spec.get("delta", 0.1)))
        for delta in (-delta_mag, delta_mag):
            new_params, effective_value = _apply_parameter(
                base_params, zone_type, name, delta
            )
            stats = _run_config(
                households_spatial,
                tps,
                river_bottleneck,
                new_params,
                zone_type,
                n_runs,
                days,
                base_seed,
            )
            rows.append(
                {
                    "parameter": name,
                    "parameter_label": label,
                    "value": float(effective_value),
                    "delta": float(delta),
                    **stats,
                }
            )
    out = pd.DataFrame(rows)
    for col in SENSITIVITY_COLUMNS:
        if col not in out.columns:
            out[col] = np.nan
    return out[SENSITIVITY_COLUMNS]


def build_sensitivity_summary(sensitivity_df: pd.DataFrame | None) -> pd.DataFrame:
    """Ringkas dampak tiap parameter: rentang nilai river kg vs baseline."""
    if sensitivity_df is None or sensitivity_df.empty:
        return pd.DataFrame(
            columns=["parameter_label", "baseline_river_kg", "low_kg", "high_kg", "span_kg"]
        )
    base_rows = sensitivity_df[sensitivity_df["parameter"].astype(str) == "baseline"]
    baseline = (
        float(base_rows["total_waste_to_river_kg_mean"].iloc[0]) if len(base_rows) else math.nan
    )
    rows = []
    for param, grp in sensitivity_df[
        sensitivity_df["parameter"].astype(str) != "baseline"
    ].groupby("parameter", sort=False):
        vals = pd.to_numeric(
            grp["total_waste_to_river_kg_mean"], errors="coerce"
        ).dropna()
        if vals.empty:
            continue
        rows.append(
            {
                "parameter": param,
                "parameter_label": str(grp["parameter_label"].iloc[0]),
                "baseline_river_kg": baseline,
                "low_kg": float(vals.min()),
                "high_kg": float(vals.max()),
                "span_kg": float(vals.max() - vals.min()),
            }
        )
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values("span_kg", ascending=False, kind="mergesort")
    return out
