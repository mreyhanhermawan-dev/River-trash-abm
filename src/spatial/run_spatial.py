"""Orkestrator CLI Fase 2: Spatial Network & Bottleneck Engine."""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import yaml

from ..data_pipeline.elevation import graph_has_dem
from .bottleneck import detect_bottleneck_candidates
from .clustering import cluster_households
from .drainage_catchment import map_drainage_catchment
from .network_analysis import compute_drain_distances, compute_spatial_distances

logger = logging.getLogger("spatial")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default_params.yaml"


def run_spatial(in_dir, config_path=DEFAULT_CONFIG) -> dict:
    in_dir = Path(in_dir)
    with open(config_path, encoding="utf-8") as f:
        params = yaml.safe_load(f)

    G = ox.io.load_graphml(in_dir / "road_network.graphml")
    households = gpd.read_parquet(in_dir / "households.parquet")
    rivers = gpd.read_parquet(in_dir / "river.parquet")
    tps = gpd.read_parquet(in_dir / "tps.parquet")
    meta = json.loads((in_dir / "run_metadata.json").read_text(encoding="utf-8"))
    has_dem = graph_has_dem(G, meta)

    spatial_cfg = params.get("spatial", {})
    topo_cfg = params.get("topography", {})
    max_agents = int(spatial_cfg.get("max_agents_before_cluster", 5000))
    radius_m = float(spatial_cfg.get("cluster_radius_m", 25.0))
    max_snap = float(spatial_cfg.get("max_snap_distance_m", 50.0))
    isolated_factor = float(spatial_cfg.get("isolated_euclidean_factor", 1.3))
    beta = float(topo_cfg.get("uphill_penalty_beta", 5.0))
    slope_threshold = float(topo_cfg.get("bottleneck_slope_threshold", 0.01))

    t0 = time.perf_counter()
    households_spatial = cluster_households(
        households,
        G,
        max_agents=max_agents,
        radius_m=radius_m,
        max_snap_distance_m=max_snap,
    )
    households_spatial = compute_spatial_distances(
        households_spatial,
        tps,
        rivers,
        G,
        beta=beta,
        isolated_factor=isolated_factor,
    )
    # --- v2.3: drainase (jarak selokan per-wilayah + catchment proksi) ---
    drains_path = in_dir / "drains.parquet"
    drains = gpd.read_parquet(drains_path) if drains_path.exists() else None
    drain_access_enabled = bool(params.get("drain_access_enabled", True))
    if drain_access_enabled:
        households_spatial = compute_drain_distances(
            households_spatial,
            drains,
            G,
            drainage_params=params.get("drainage", {}),
            beta=beta,
            isolated_factor=isolated_factor,
        )
    else:
        households_spatial["d_eff_selokan"] = float("inf")
        households_spatial["drain_source"] = "disabled"
        households_spatial["osm_drain_coverage"] = 0.0

    max_catchment_m = float(
        params.get("drainage", {}).get("max_drain_catchment_m", 500.0)
    )
    hh_catch = map_drainage_catchment(
        G,
        households_spatial,
        rivers,
        has_dem=has_dem,
        max_catchment_m=max_catchment_m,
        isolated_factor=isolated_factor,
        beta=beta,
    )
    households_spatial["drain_target_river_segment_id"] = hh_catch[
        "target_river_segment_id"
    ].to_numpy()
    households_spatial["catchment_source"] = hh_catch["catchment_source"].to_numpy()
    households_spatial["drain_slope_proxy"] = hh_catch["drain_slope_proxy"].to_numpy()

    tps_catch = map_drainage_catchment(
        G,
        tps,
        rivers,
        has_dem=has_dem,
        max_catchment_m=max_catchment_m,
        isolated_factor=isolated_factor,
        beta=beta,
    )
    if len(tps):
        tps["overflow_target_river_segment_id"] = tps_catch[
            "target_river_segment_id"
        ].to_numpy()
        tps["catchment_source"] = tps_catch["catchment_source"].to_numpy()
        tps["drain_slope_proxy"] = tps_catch["drain_slope_proxy"].to_numpy()

    river_bottleneck = detect_bottleneck_candidates(
        rivers,
        has_dem=has_dem,
        slope_threshold=slope_threshold,
    )
    duration_s = time.perf_counter() - t0

    households_spatial.to_parquet(in_dir / "households_spatial.parquet")
    river_bottleneck.to_parquet(in_dir / "river_bottleneck.parquet")
    if len(tps):
        tps.to_parquet(in_dir / "tps.parquet")

    drain_source_summary = {"osm": 0, "proxy": 0}
    if "drain_source" in households_spatial.columns and len(households_spatial):
        counts = households_spatial["drain_source"].astype(str).value_counts().to_dict()
        drain_source_summary = {str(k): int(v) for k, v in counts.items()}

    isolated_tps = int(tps["isolated"].sum()) if len(tps) and "isolated" in tps.columns else 0
    max_tps_snap_m = None
    if len(tps) and "snap_distance_m" in tps.columns:
        vals = pd.to_numeric(tps["snap_distance_m"], errors="coerce").dropna()
        if len(vals) and np.isfinite(vals.max()):
            max_tps_snap_m = float(vals.max())

    unreachable_tps = (
        int((~np.isfinite(households_spatial["d_eff_tps"].to_numpy(dtype=float))).sum())
        if len(households_spatial)
        else 0
    )
    unreachable_river = (
        int((~np.isfinite(households_spatial["d_eff_sungai"].to_numpy(dtype=float))).sum())
        if len(households_spatial)
        else 0
    )
    bottleneck_candidates = (
        int(river_bottleneck["is_bottleneck_candidate"].sum()) if len(river_bottleneck) else 0
    )

    out_meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "in_dir": str(in_dir),
        "has_dem": bool(has_dem),
        "households_before": int(len(households)),
        "households_after": int(len(households_spatial)),
        "clustered": bool(len(households) > max_agents),
        "super_agents": int(households_spatial["is_super_agent"].sum()) if len(households_spatial) else 0,
        "isolated_households": int(households_spatial["isolated"].sum()) if len(households_spatial) else 0,
        "isolated_tps": isolated_tps,
        "max_tps_snap_m": max_tps_snap_m,
        "unreachable_tps_households": unreachable_tps,
        "unreachable_river_households": unreachable_river,
        "river_segments": int(len(river_bottleneck)),
        "bottleneck_candidates": bottleneck_candidates,
        "bottleneck_enabled": bool(has_dem),
        "drain_source_summary": drain_source_summary,
        "duration_s": round(duration_s, 4),
        "counts": {
            "households_before_clustering": int(len(households)),
            "households_after_clustering": int(len(households_spatial)),
            "super_agents": int(households_spatial["is_super_agent"].sum()) if len(households_spatial) else 0,
            "isolated_households": int(households_spatial["isolated"].sum()) if len(households_spatial) else 0,
            "isolated_tps": isolated_tps,
            "river_segments": int(len(river_bottleneck)),
            "bottleneck_candidates": bottleneck_candidates,
        },
        "params": {
            "max_agents_before_cluster": max_agents,
            "cluster_radius_m": radius_m,
            "max_snap_distance_m": max_snap,
            "isolated_euclidean_factor": isolated_factor,
            "uphill_penalty_beta": beta,
            "bottleneck_slope_threshold": slope_threshold,
        },
    }
    (in_dir / "spatial_metadata.json").write_text(json.dumps(out_meta, indent=2), encoding="utf-8")
    logger.info(
        "Fase 2 selesai: %d -> %d agen, %d kandidat bottleneck, %.2fs",
        out_meta["households_before"],
        out_meta["households_after"],
        out_meta["bottleneck_candidates"],
        duration_s,
    )
    return out_meta


def _parse_args():
    p = argparse.ArgumentParser(description="Fase 2: Spatial Network & Bottleneck Engine")
    p.add_argument("--in-dir", required=True, help="Folder output Fase 1")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    return p.parse_args()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = _parse_args()
    run_spatial(args.in_dir, args.config)


if __name__ == "__main__":
    main()
