"""Orkestrator CLI Fase 4: Monte Carlo S0-S3 & skenario What-If."""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import osmnx as ox
import yaml

from ..regions import read_zone_type
from ..simulation.scenarios import build_scenarios
from ..simulation.model import resolve_model_version
from ..utils import json_default as _json_default
from .monte_carlo import run_monte_carlo
from .analysis import build_scenario_coverage
from .sensitivity import build_sensitivity_summary, run_sensitivity_analysis

logger = logging.getLogger("experiments")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default_params.yaml"
V23_CONFIG = PROJECT_ROOT / "config" / "default_params_v2_3.yaml"


def run_experiments(
    in_dir,
    n_runs: int = 30,
    days: int = 30,
    base_seed: int = 42,
    backend: str = "sequential",
    n_jobs: int = 1,
    config_path=DEFAULT_CONFIG,
    n_new_tps: int | None = None,
    new_tps_capacity_kg: float | None = None,
    min_distance_m: float | None = None,
    run_sensitivity: bool = False,
    n_sensitivity_runs: int = 3,
) -> dict:
    """Bangun S0-S3, jalankan Monte Carlo, dan simpan seluruh output Fase 4."""
    in_dir = Path(in_dir)
    with open(config_path, encoding="utf-8") as f:
        params = yaml.safe_load(f) or {}

    G = ox.io.load_graphml(in_dir / "road_network.graphml")
    households_spatial = gpd.read_parquet(in_dir / "households_spatial.parquet")
    tps = gpd.read_parquet(in_dir / "tps.parquet")
    river_bottleneck = gpd.read_parquet(in_dir / "river_bottleneck.parquet")
    zone_type = read_zone_type(in_dir)

    logger.info(
        "Fase 4: %d rumah, %d TPS, %d segmen sungai, zone=%s, %d run x %d hari, backend=%s",
        len(households_spatial),
        len(tps),
        len(river_bottleneck),
        zone_type,
        int(n_runs),
        int(days),
        backend,
    )

    t_total = time.perf_counter()
    t_build = time.perf_counter()
    scenarios = build_scenarios(
        households_spatial=households_spatial,
        tps=tps,
        river_bottleneck=river_bottleneck,
        G=G,
        params=params,
        zone_type=zone_type,
        n_new_tps=n_new_tps,
        new_tps_capacity_kg=new_tps_capacity_kg,
        min_distance_m=min_distance_m,
    )
    build_duration_s = time.perf_counter() - t_build
    logger.info(
        "Skenario (%d) dibangun dalam %.2f s; menjalankan Monte Carlo backend=%s n_jobs=%d",
        len(scenarios),
        build_duration_s,
        backend,
        int(n_jobs),
    )

    result = run_monte_carlo(
        scenarios,
        zone_type=zone_type,
        n_runs=n_runs,
        days=days,
        base_seed=base_seed,
        backend=backend,
        n_jobs=n_jobs,
    )

    summary_df = result["summary_df"]
    runs_df = result["runs_df"]
    daily_df = result["daily_df"]
    river_df = result["river_df"]
    recommended_tps = result["recommended_tps"]
    if not isinstance(recommended_tps, gpd.GeoDataFrame):
        recommended_tps = gpd.GeoDataFrame(recommended_tps)
    if not isinstance(river_df, gpd.GeoDataFrame):
        river_df = gpd.GeoDataFrame(river_df)

    summary_df.to_csv(in_dir / "mc_summary.csv", index=False)
    runs_df.to_parquet(in_dir / "mc_runs.parquet", index=False)
    daily_df.to_parquet(in_dir / "mc_daily.parquet", index=False)
    river_df.to_parquet(in_dir / "mc_river_bottleneck.parquet", index=False)
    recommended_tps.to_parquet(in_dir / "recommended_tps.parquet", index=False)

    coverage_frame = build_scenario_coverage(scenarios)
    if not coverage_frame.empty:
        coverage_frame.to_parquet(in_dir / "scenario_coverage.parquet", index=False)

    convergence_frame = result.get("convergence_frame")
    if convergence_frame is not None:
        convergence_frame.to_parquet(in_dir / "mc_convergence.parquet", index=False)
    paired_diffs_frame = result.get("paired_diffs_frame")
    if paired_diffs_frame is not None:
        paired_diffs_frame.to_parquet(in_dir / "mc_paired_diffs.parquet", index=False)

    sensitivity_frame = None
    sensitivity_summary = None
    if run_sensitivity:
        sensitivity_frame = run_sensitivity_analysis(
            households_spatial=households_spatial,
            tps=tps,
            river_bottleneck=river_bottleneck,
            params=params,
            zone_type=zone_type,
            n_runs=max(1, int(n_sensitivity_runs)),
            days=int(days),
            base_seed=int(base_seed),
        )
        sensitivity_summary = build_sensitivity_summary(sensitivity_frame)
        sensitivity_frame.to_csv(in_dir / "sensitivity.csv", index=False)
        if not sensitivity_summary.empty:
            sensitivity_summary.to_csv(in_dir / "sensitivity_summary.csv", index=False)

    scenario_metadata = {}
    for name, spec in scenarios.items():
        rain_cfg = spec.params.get("rain", {}) if isinstance(spec.params, dict) else {}
        if not isinstance(rain_cfg, dict):
            rain_cfg = {}
        scenario_metadata[name] = {
            "label": spec.label,
            "description": spec.description,
            "tps_count": int(len(spec.tps)),
            "recommended_tps_count": int(len(spec.recommended_tps)),
            "model_version": str(spec.params.get("model_version", "")),
            "rain_mode": str(rain_cfg.get("mode", "off")),
            "trash_rack_efficiency": float(rain_cfg.get("trash_rack_efficiency", 0.0) or 0.0),
        }

    metadata = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "in_dir": str(in_dir),
        "config": str(config_path),
        "zone_type": zone_type,
        "model_version": str(resolve_model_version(params)),
        "n_runs": int(n_runs),
        "days": int(days),
        "base_seed": int(base_seed),
        "seeds": result["seeds"],
        "backend": result["backend"],
        "n_jobs": int(result.get("n_jobs", 1)),
        "duration_s": result["duration_s"],
        "scenario_build_duration_s": round(build_duration_s, 4),
        "duration_total_s": round(time.perf_counter() - t_total, 4),
        "scenarios": scenario_metadata,
        "recommended_tps_ids": (
            [str(x) for x in recommended_tps["tps_id"].tolist()]
            if "tps_id" in recommended_tps.columns
            else []
        ),
        "scenario_overrides": {
            "s1_new_tps_count": n_new_tps,
            "s1_new_tps_capacity_kg": new_tps_capacity_kg,
            "s1_min_distance_m": min_distance_m,
        },
        "counts": {
            "households": int(len(households_spatial)),
            "tps_original": int(len(tps)),
            "river_segments": int(len(river_bottleneck)),
        },
        "outputs": {
            "summary": "mc_summary.csv",
            "runs": "mc_runs.parquet",
            "daily": "mc_daily.parquet",
            "river_bottleneck": "mc_river_bottleneck.parquet",
            "recommended_tps": "recommended_tps.parquet",
            "convergence": "mc_convergence.parquet",
            "paired_diffs": "mc_paired_diffs.parquet",
            "scenario_coverage": "scenario_coverage.parquet",
            "sensitivity": "sensitivity.csv",
            "sensitivity_summary": "sensitivity_summary.csv",
        },
    }
    (in_dir / "experiments_metadata.json").write_text(
        json.dumps(metadata, indent=2, default=_json_default),
        encoding="utf-8",
    )

    if not summary_df.empty:
        for _, row in summary_df.iterrows():
            logger.info(
                "  %s: river=%.2f±%.2f kg, overflow=%.1f±%.1f, reduksi=%.1f%%",
                row.get("scenario"),
                row.get("total_waste_to_river_kg_mean", 0.0),
                row.get("total_waste_to_river_kg_std", 0.0),
                row.get("total_overflow_events_mean", 0.0),
                row.get("total_overflow_events_std", 0.0),
                row.get("river_reduction_pct_mean", 0.0),
            )
    logger.info(
        "Fase 4 selesai: %d skenario x %d run, backend=%s n_jobs=%d, durasi MC %.2fs (total %.2fs)",
        len(scenarios),
        int(n_runs),
        result["backend"],
        int(result.get("n_jobs", 1)),
        result["duration_s"],
        metadata["duration_total_s"],
    )
    if result["duration_s"] > 30.0:
        logger.warning(
            "Durasi Monte Carlo %.2f s melebihi target < 30 detik untuk %d run x %d agen",
            result["duration_s"],
            int(n_runs),
            len(households_spatial),
        )
    metadata["summary_df"] = summary_df
    metadata["runs_df"] = runs_df
    metadata["daily_df"] = daily_df
    metadata["river_df"] = river_df
    metadata["recommended_tps"] = recommended_tps
    return metadata


def _parse_args():
    p = argparse.ArgumentParser(
        description="Fase 4: Monte Carlo Runner & Skenario What-If (S0-S3)"
    )
    p.add_argument("--in-dir", required=True, help="Folder output Fase 2")
    p.add_argument("--n-runs", type=int, default=30, help="Jumlah run per skenario")
    p.add_argument("--days", type=int, default=30, help="Jumlah hari per run")
    p.add_argument("--base-seed", type=int, default=42, help="Seed dasar (paired seeds)")
    p.add_argument(
        "--backend",
        type=str,
        default="sequential",
        choices=["sequential", "loky"],
        help=(
            "Backend eksekusi Monte Carlo: 'sequential' (default, stabil) "
            "atau 'loky' (multi-proses)."
        ),
    )
    p.add_argument(
        "--n-jobs",
        type=int,
        default=1,
        help="Jumlah worker untuk backend 'loky' (diabaikan saat 'sequential').",
    )
    p.add_argument(
        "--s1-new-tps",
        type=int,
        default=None,
        help="Override jumlah TPS baru S1 (default dari config)",
    )
    p.add_argument(
        "--s1-capacity-kg",
        type=float,
        default=None,
        help="Override kapasitas TPS baru S1 dalam kg (default dari config)",
    )
    p.add_argument(
        "--s1-min-distance-m",
        type=float,
        default=None,
        help="Override jarak minimum antar TPS baru S1 dalam meter",
    )
    p.add_argument("--config", default=str(V23_CONFIG))
    p.add_argument(
        "--run-sensitivity",
        action="store_true",
        help="Jalankan analisis sensitivitas satu parameter (default off)",
    )
    p.add_argument(
        "--sensitivity-runs",
        type=int,
        default=3,
        help="Jumlah run untuk analisis sensitivitas",
    )
    return p.parse_args()


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("MESA").setLevel(logging.WARNING)
    args = _parse_args()
    run_experiments(
        in_dir=args.in_dir,
        n_runs=args.n_runs,
        days=args.days,
        base_seed=args.base_seed,
        backend=args.backend,
        n_jobs=args.n_jobs,
        config_path=args.config,
        n_new_tps=args.s1_new_tps,
        new_tps_capacity_kg=args.s1_capacity_kg,
        min_distance_m=args.s1_min_distance_m,
        run_sensitivity=args.run_sensitivity,
        n_sensitivity_runs=args.sensitivity_runs,
    )


if __name__ == "__main__":
    main()
