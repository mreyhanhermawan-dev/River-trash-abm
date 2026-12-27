"""Analisis sensitivitas one-at-a-time untuk parameter kunci ABM."""
from __future__ import annotations

import copy
import math

import geopandas as gpd
import numpy as np
import pandas as pd

from ..simulation.model import WasteSimulationModel, resolve_model_version
from ..utils import as_float as _as_float, safe_mean_std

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
    {
        "name": "waste_per_occupant_kg",
        "label": "Timbulan per orang (kg)",
        "delta": 0.125,
    },
    {
        "name": "storage_capacity_kg",
        "label": "Kapasitas tong default (kg)",
        "delta": 1.5,
    },
    {
        "name": "tps_capacity_kg",
        "label": "Kapasitas TPS (rel. %)",
        "delta": 10.0,
    },
    {
        "name": "uphill_penalty_beta",
        "label": "Beta tanjakan",
        "delta": 0.5,
    },
]

# Parameter sensitivitas tambahan v2.3 (PRD v2.3 §8.2).
# `relative: True` berarti delta adalah fraksi relatif (mis. 0.20 = ±20%).
V23_PARAMETER_SPECS = [
    {"name": "softmax_tau", "label": "Softmax tau", "delta": 0.5},
    {
        "name": "proxy_drain_road_m",
        "label": "Jarak drain proxy jalan (m)",
        "values": [10.0, 50.0, 150.0],
    },
    {
        "name": "d_max_river_m",
        "label": "Cutoff jarak sungai (m)",
        "values": [136.0, 200.0, 300.0],
    },
    {
        "name": "door_to_door_coverage",
        "label": "Cakupan gerobak door-to-door",
        "delta": 0.20,
    },
    {
        "name": "washoff_base_rate",
        "label": "Laju wash-off dasar",
        "delta": 0.20,
        "relative": True,
    },
    {
        "name": "overflow_washoff_rate",
        "label": "Laju wash-off overflow TPS",
        "delta": 0.20,
        "relative": True,
    },
    {
        "name": "trash_rack_efficiency",
        "label": "Efisiensi trash rack",
        "delta": 0.20,
    },
    {
        "name": "river_visual_flush_rate",
        "label": "Laju flush visual sungai",
        "delta": 0.05,
    },
    {
        "name": "lambda_drain_m",
        "label": "Lambda jarak drain (m)",
        "values": [25.0, 50.0, 100.0],
    },
    {"name": "dirty_env_alpha", "label": "Alpha kekotoran lingkungan", "delta": 0.10},
    {
        "name": "dirty_ref_kg_per_segment",
        "label": "Referensi kotor sungai (kg)",
        "delta": 0.20,
        "relative": True,
    },
    {
        "name": "local_dirty_ref_kg",
        "label": "Referensi kotor lokal (kg)",
        "delta": 0.20,
        "relative": True,
    },
    {
        "name": "rain_probability_per_day",
        "label": "Probabilitas hujan harian",
        "values": [0.15, 0.25, 0.35],
    },
    {
        "name": "rain_intensity_min",
        "label": "Intensitas hujan minimum",
        "values": [0.2, 0.3, 0.4],
    },
    {
        "name": "rain_intensity_max",
        "label": "Intensitas hujan maksimum",
        "values": [0.8, 1.0, 1.2],
    },
]

# Pemetaan parameter v2.3 -> (section, key di section, default).
_V23_PARAM_PATHS = {
    "softmax_tau": ("nested_softmax", "softmax_tau", 6.0),
    "d_max_river_m": ("nested_softmax", "d_max_river_m", 200.0),
    "lambda_drain_m": ("nested_softmax", "lambda_drain_m", 50.0),
    "proxy_drain_road_m": ("drainage", "proxy_drain_road_m", 10.0),
    "dirty_env_alpha": ("drainage", "dirty_env_alpha", 0.2),
    "dirty_ref_kg_per_segment": (
        "river_pollution",
        "dirty_ref_kg_per_segment",
        100.0,
    ),
    "local_dirty_ref_kg": ("drainage", "local_dirty_ref_kg", 50.0),
    "washoff_base_rate": ("rain", "washoff_base_rate", 0.40),
    "overflow_washoff_rate": ("rain", "overflow_washoff_rate", 0.25),
    "trash_rack_efficiency": ("rain", "trash_rack_efficiency", 0.0),
    "river_visual_flush_rate": ("river_visual", "flush_rate", 0.15),
    "rain_probability_per_day": ("rain", "probability_per_day", 0.25),
    "rain_intensity_min": ("rain", "intensity_min", 0.3),
    "rain_intensity_max": ("rain", "intensity_max", 1.0),
}

# Batas aman nilai parameter v2.3 (min, max).
_V23_PARAM_BOUNDS = {
    "softmax_tau": (0.01, 100.0),
    "d_max_river_m": (1.0, 5000.0),
    "lambda_drain_m": (1.0, 5000.0),
    "proxy_drain_road_m": (0.0, 1000.0),
    "dirty_env_alpha": (0.0, 1.0),
    "dirty_ref_kg_per_segment": (1e-3, 1e7),
    "local_dirty_ref_kg": (1e-3, 1e7),
    "washoff_base_rate": (0.0, 5.0),
    "overflow_washoff_rate": (0.0, 5.0),
    "trash_rack_efficiency": (0.0, 1.0),
    "river_visual_flush_rate": (0.0, 1.0),
    "rain_probability_per_day": (0.0, 1.0),
    "rain_intensity_min": (0.0, 10.0),
    "rain_intensity_max": (0.0, 10.0),
}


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


def _apply_parameter(
    params: dict,
    zone_type: str,
    name: str,
    delta: float,
    value_override: float | None = None,
    relative: bool = False,
):
    """Kembalikan (params_baru, nilai_efektif)."""
    new_params = copy.deepcopy(params) if isinstance(params, dict) else {}
    if name in _V23_PARAM_PATHS or name == "door_to_door_coverage":
        if name == "door_to_door_coverage":
            zone_profiles = new_params.setdefault("zone_profiles", {})
            if not isinstance(zone_profiles, dict):
                zone_profiles = {}
                new_params["zone_profiles"] = zone_profiles
            profile = zone_profiles.setdefault(zone_type, {})
            if not isinstance(profile, dict):
                profile = {}
                zone_profiles[zone_type] = profile
            fallback = 0.10 if zone_type == "dense" else 0.70
            current = _as_float(
                new_params.get(
                    "door_to_door_coverage",
                    profile.get("door_to_door_coverage", fallback),
                ),
                fallback,
            )
            if value_override is not None:
                value = float(value_override)
            else:
                value = current + float(delta)
            value = float(np.clip(value, 0.0, 1.0))
            new_params["door_to_door_coverage"] = value
            profile["door_to_door_coverage"] = value
            return new_params, value
        section, key, default = _V23_PARAM_PATHS[name]
        section_cfg = new_params.setdefault(section, {})
        if not isinstance(section_cfg, dict):
            section_cfg = {}
            new_params[section] = section_cfg
        current = _as_float(
            new_params.get(name, section_cfg.get(key, default)), default
        )
        if value_override is not None:
            value = float(value_override)
        elif relative:
            value = current * (1.0 + float(delta))
        else:
            value = current + float(delta)
        lo, hi = _V23_PARAM_BOUNDS[name]
        value = float(np.clip(value, lo, hi))
        if name == "rain_intensity_max":
            min_val = _as_float(
                new_params.get("rain_intensity_min", 0.3), 0.3
            )
            value = max(value, min_val)
        new_params[name] = value
        section_cfg[key] = value
        return new_params, value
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
    if name == "waste_per_occupant_kg":
        waste_cfg = new_params.setdefault("waste_model", {})
        if not isinstance(waste_cfg, dict):
            waste_cfg = {}
            new_params["waste_model"] = waste_cfg
        current = _as_float(waste_cfg.get("waste_per_occupant_kg", 0.625), 0.625)
        value = float(np.clip(current + float(delta), 0.01, 10.0))
        waste_cfg["waste_per_occupant_kg"] = value
        return new_params, value
    if name == "storage_capacity_kg":
        simulation_cfg = new_params.setdefault("simulation", {})
        if not isinstance(simulation_cfg, dict):
            simulation_cfg = {}
            new_params["simulation"] = simulation_cfg
        current = _as_float(
            simulation_cfg.get("default_storage_capacity_kg", 7.5), 7.5
        )
        value = float(np.clip(current + float(delta), 1.0, 1000.0))
        simulation_cfg["default_storage_capacity_kg"] = value
        return new_params, value
    if name == "uphill_penalty_beta":
        topo_cfg = new_params.setdefault("topography", {})
        if not isinstance(topo_cfg, dict):
            topo_cfg = {}
            new_params["topography"] = topo_cfg
        current = _as_float(topo_cfg.get("uphill_penalty_beta", 5.0), 5.0)
        value = float(np.clip(current + float(delta), 0.0, 20.0))
        topo_cfg["uphill_penalty_beta"] = value
        return new_params, value
    if name == "tps_capacity_kg":
        simulation_cfg = new_params.setdefault("simulation", {})
        if not isinstance(simulation_cfg, dict):
            simulation_cfg = {}
            new_params["simulation"] = simulation_cfg
        current = _as_float(
            simulation_cfg.get("default_tps_capacity_kg", 1000.0), 1000.0
        )
        value = float(np.clip(current * (1.0 + float(delta) / 100.0), 1.0, 1e7))
        simulation_cfg["default_tps_capacity_kg"] = value
        return new_params, value
    raise ValueError(f"parameter sensitivitas tidak dikenal: {name!r}")


def _scale_tps_capacity(tps, factor: float):
    """Uji kapasitas TPS dengan mengalikan kolom capacity_kg per factor."""
    if tps is None or "capacity_kg" not in tps.columns:
        return tps
    out = tps.copy()
    caps = pd.to_numeric(out["capacity_kg"], errors="coerce").fillna(0.0)
    out["capacity_kg"] = caps.to_numpy(dtype=float) * float(factor)
    return out


def _run_config(
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame,
    river_bottleneck: gpd.GeoDataFrame,
    params: dict,
    zone_type: str,
    n_runs: int,
    days: int,
    base_seed: int,
    capacity_factor: float = 1.0,
) -> dict:
    tps = _scale_tps_capacity(tps, capacity_factor)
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
    r_mean, r_std = safe_mean_std(river_vals)
    o_mean, o_std = safe_mean_std(overflow_vals)
    s_mean, _ = safe_mean_std(share_vals)
    p_mean, _ = safe_mean_std(p_vals)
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
    base_params = copy.deepcopy(params) if isinstance(params, dict) else {}
    if parameter_specs is not None:
        specs = parameter_specs
    elif resolve_model_version(base_params) == "v2.3":
        specs = [*PARAMETER_SPECS, *V23_PARAMETER_SPECS]
    else:
        specs = PARAMETER_SPECS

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
        relative = bool(spec.get("relative", False))
        if "values" in spec:
            points = [
                (float(v), None, float(v))
                for v in spec.get("values", [])
            ]
        else:
            delta_mag = abs(float(spec.get("delta", 0.1)))
            points = []
            for delta in (-delta_mag, delta_mag):
                _, effective = _apply_parameter(
                    base_params, zone_type, name, delta, relative=relative
                )
                points.append((delta, effective, None))
        for delta, _effective_value, override in points:
            new_params, effective = _apply_parameter(
                base_params,
                zone_type,
                name,
                delta,
                value_override=override,
                relative=relative,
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
                capacity_factor=(
                    1.0 + float(delta) / 100.0
                    if name == "tps_capacity_kg"
                    else 1.0
                ),
            )
            rows.append(
                {
                    "parameter": name,
                    "parameter_label": label,
                    "value": float(effective),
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
