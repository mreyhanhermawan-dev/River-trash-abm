"""Orkestrator CLI Fase 3: menjalankan simulasi ABM TPB pada output Fase 2."""
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml
from shapely.geometry import Point

from .model import WasteSimulationModel

logger = logging.getLogger("simulation")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default_params.yaml"


def _json_default(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (set, tuple)):
        return list(value)
    return str(value)


def _read_zone_type(in_dir: Path) -> str:
    aoi_path = in_dir / "aoi_utm.geojson"
    if not aoi_path.exists():
        logger.warning("aoi_utm.geojson tidak ditemukan -> zone_type fallback 'dense'")
        return "dense"
    try:
        aoi = gpd.read_file(aoi_path)
        if "zone_type" in aoi.columns:
            values = [str(v).strip() for v in aoi["zone_type"].dropna().tolist() if str(v).strip()]
            if values:
                return values[0]
    except Exception as exc:  # pragma: no cover - tergantung file eksternal
        logger.warning("Gagal membaca zone_type dari aoi_utm.geojson: %s", exc)
    logger.warning("zone_type tidak ditemukan di AOI -> fallback 'dense'")
    return "dense"


def _households_to_geodataframe(
    model: WasteSimulationModel,
    crs,
) -> gpd.GeoDataFrame:
    records = []
    geometries = []
    for agent in model.household_agents:
        records.append(
            {
                "unique_id": int(agent.unique_id),
                "building_id": agent.building_id,
                "weight": float(agent.weight),
                "est_occupants": float(agent.est_occupants),
                "d_eff_tps": float(agent.d_eff_tps),
                "d_eff_sungai": float(agent.d_eff_sungai),
                "nearest_tps_id": agent.nearest_tps_id,
                "nearest_river_segment_id": agent.nearest_river_segment_id,
                "attitude": float(agent.attitude),
                "subjective_norm": float(agent.subjective_norm),
                "daily_waste_kg": float(agent.daily_waste_kg),
                "storage_capacity_kg": float(agent.storage_capacity_kg),
                "current_waste_kg": float(agent.current_waste_kg),
                "last_action": agent.last_action,
                "penalty_steps_left": int(agent.penalty_steps_left),
                "total_waste_to_tps_kg": float(agent.total_waste_to_tps_kg),
                "total_waste_to_river_kg": float(agent.total_waste_to_river_kg),
                "overflow_count": float(agent.overflow_count),
                "tps_disposal_count": float(agent.tps_disposal_count),
                "river_disposal_count": float(agent.river_disposal_count),
            }
        )
        if agent.pos is not None:
            geometries.append(Point(agent.pos[0], agent.pos[1]))
        else:
            geometries.append(None)

    if records:
        return gpd.GeoDataFrame(records, geometry=geometries, crs=crs)
    return gpd.GeoDataFrame(
        columns=[
            "unique_id",
            "building_id",
            "weight",
            "est_occupants",
            "d_eff_tps",
            "d_eff_sungai",
            "nearest_tps_id",
            "nearest_river_segment_id",
            "attitude",
            "subjective_norm",
            "daily_waste_kg",
            "storage_capacity_kg",
            "current_waste_kg",
            "last_action",
            "penalty_steps_left",
            "total_waste_to_tps_kg",
            "total_waste_to_river_kg",
            "overflow_count",
            "tps_disposal_count",
            "river_disposal_count",
            "geometry",
        ],
        geometry="geometry",
        crs=crs,
    )


def run_simulation(
    in_dir,
    days: int | None = None,
    seed: int = 42,
    config_path=DEFAULT_CONFIG,
) -> dict:
    in_dir = Path(in_dir)
    with open(config_path, encoding="utf-8") as f:
        params = yaml.safe_load(f) or {}

    households_spatial = gpd.read_parquet(in_dir / "households_spatial.parquet")
    tps = gpd.read_parquet(in_dir / "tps.parquet")
    river_bottleneck = gpd.read_parquet(in_dir / "river_bottleneck.parquet")
    zone_type = _read_zone_type(in_dir)

    sim_cfg = params.get("simulation", {}) if isinstance(params, dict) else {}
    configured_days = int(sim_cfg.get("simulation_days", 30))
    days_run = configured_days if days is None else int(days)
    seed = int(seed)

    logger.info(
        "Menjalankan simulasi: %d rumah, %d TPS, %d segmen sungai, %d hari, zone=%s, seed=%d",
        len(households_spatial),
        len(tps),
        len(river_bottleneck),
        days_run,
        zone_type,
        seed,
    )

    t0 = time.perf_counter()
    model = WasteSimulationModel(
        households_spatial=households_spatial,
        tps=tps,
        river_bottleneck=river_bottleneck,
        params=params,
        zone_type=zone_type,
        seed=seed,
    )
    model.run(days_run)
    duration_s = time.perf_counter() - t0

    daily = model.datacollector.get_model_vars_dataframe().reset_index(drop=True)
    households_out = _households_to_geodataframe(model, households_spatial.crs)
    river_out = model.get_river_results()

    daily.to_parquet(in_dir / "sim_daily.parquet", index=False)
    households_out.to_parquet(in_dir / "sim_households.parquet", index=False)
    river_out.to_parquet(in_dir / "sim_river_bottleneck.parquet", index=False)

    events_frame = model.get_events_frame()
    tps_daily_frame = model.get_tps_daily_frame()
    river_daily_frame = model.get_river_daily_frame()
    if not events_frame.empty:
        events_frame.to_parquet(in_dir / "sim_events.parquet", index=False)
    if not tps_daily_frame.empty:
        tps_daily_frame.to_parquet(in_dir / "sim_tps_daily.parquet", index=False)
    if not river_daily_frame.empty:
        river_daily_frame.to_parquet(in_dir / "sim_river_daily.parquet", index=False)

    summary = model.get_summary()
    summary["in_dir"] = str(in_dir)
    summary["days_requested"] = int(days_run)
    summary["duration_s"] = round(duration_s, 4)
    summary["outputs"] = {
        "daily": "sim_daily.parquet",
        "households": "sim_households.parquet",
        "river_bottleneck": "sim_river_bottleneck.parquet",
        "events": "sim_events.parquet",
        "tps_daily": "sim_tps_daily.parquet",
        "river_daily": "sim_river_daily.parquet",
    }
    (in_dir / "sim_summary.json").write_text(
        json.dumps(summary, indent=2, default=_json_default),
        encoding="utf-8",
    )

    logger.info(
        "Fase 3 selesai: %d hari, %.2f kg ke sungai (%.1f%%), %d overflow, %.2fs",
        days_run,
        summary["total_waste_to_river_kg"],
        100.0 * summary["river_disposal_share"],
        int(summary["total_overflow_events"]),
        duration_s,
    )
    return summary


def _parse_args():
    p = argparse.ArgumentParser(description="Fase 3: ABM Core Engine (TPB)")
    p.add_argument("--in-dir", required=True, help="Folder output Fase 2")
    p.add_argument("--days", type=int, default=None, help="Jumlah hari simulasi")
    p.add_argument("--seed", type=int, default=42, help="Random seed")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    return p.parse_args()


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _parse_args()
    run_simulation(
        in_dir=args.in_dir,
        days=args.days,
        seed=args.seed,
        config_path=args.config,
    )


if __name__ == "__main__":
    main()
