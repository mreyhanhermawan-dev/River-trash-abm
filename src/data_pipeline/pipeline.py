"""Orkestrator Fase 1: AOI (+DEM) -> outputs di data/processed."""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import osmnx as ox
import pandas as pd
import yaml

from .cleaner import keep_largest_component, rivers_to_lines, segment_rivers, snap_points_to_graph
from .crs_utils import get_local_utm, prepare_dem, to_local_utm
from .elevation import attach_elevation_to_graph, graph_has_dem, sample_river_elevation
from .osm_fetcher import (
    DEFAULT_OCCUPANTS,
    configure_osm_cache,
    fetch_buildings,
    fetch_drains,
    fetch_rivers,
    load_aoi,
    load_or_fetch,
    load_or_fetch_roads,
    load_tps_layer,
)
from .schema import validate_layer

logger = logging.getLogger("data_pipeline")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "default_params.yaml"


def load_params(path=DEFAULT_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_pipeline(
    aoi_path,
    dem_path=None,
    raw_dir="data/raw",
    out_dir="data/processed",
    config_path=DEFAULT_CONFIG,
    river_step_m: float = 50.0,
) -> dict:
    params = load_params(config_path)
    max_snap = float(params["spatial"]["max_snap_distance_m"])
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. AOI & CRS UTM lokal
    aoi = load_aoi(aoi_path)
    utm = get_local_utm(aoi)
    aoi_utm = to_local_utm(aoi, utm)
    aoi_geom = aoi_utm.geometry.union_all()
    logger.info("CRS UTM lokal: %s", utm.to_string())

    # 2. Graf jalan -> UTM -> komponen terbesar
    configure_osm_cache(out_dir / "osm_cache")
    G = load_or_fetch_roads(raw_dir, aoi)
    G = ox.projection.project_graph(G, to_crs=utm)
    G = keep_largest_component(G)

    # 3. DEM opsional -> elevasi & grade
    dem_utm = None
    if dem_path is not None:
        if Path(dem_path).exists():
            dem_utm = prepare_dem(dem_path, utm, out_dir / "dem_utm.tif")
        else:
            logger.warning("File DEM tidak ditemukan (%s) -> fallback medan datar", dem_path)
    G = attach_elevation_to_graph(G, dem_utm)

    # 4. Bangunan -> snap
    buildings = load_or_fetch("buildings", raw_dir, aoi, fetch_buildings)
    validate_layer(buildings, "buildings")
    households = to_local_utm(buildings, utm)
    n_buildings = len(households)
    households = households[households.geometry.intersects(aoi_geom)].copy()
    if len(households) != n_buildings:
        logger.info("Bangunan di luar AOI dibuang: %d -> %d", n_buildings, len(households))
    households["est_occupants"] = (
        pd.to_numeric(households["est_occupants"], errors="coerce").fillna(DEFAULT_OCCUPANTS).astype(int)
    )
    households = snap_points_to_graph(households, G, max_snap, id_col="building_id")
    households = households[
        ["building_id", "est_occupants", "street_node", "snap_distance_m", "isolated", "geometry"]
    ]

    # 5. Sungai -> garis -> segmen -> elevasi/slope
    rivers = load_or_fetch("rivers", raw_dir, aoi, fetch_rivers)
    validate_layer(rivers, "rivers")
    rivers_utm = to_local_utm(rivers, utm)
    rivers_utm = rivers_utm.copy()
    rivers_utm["geometry"] = rivers_utm.geometry.intersection(aoi_geom)
    rivers_utm = rivers_utm[~rivers_utm.geometry.is_empty & rivers_utm.geometry.notna()]
    rivers_utm = rivers_utm.explode(index_parts=False).reset_index(drop=True)
    river_lines = rivers_to_lines(rivers_utm)
    min_seg_m = min(float(params["spatial"].get("min_river_segment_m", 5.0)), float(river_step_m))
    river_segments = segment_rivers(river_lines, step_m=river_step_m, min_segment_length_m=min_seg_m)
    river_segments = sample_river_elevation(river_segments, dem_utm)

    # 6. TPS (opsional)
    tps = load_tps_layer(raw_dir)
    validate_layer(tps, "tps_points")
    tps_utm = to_local_utm(tps, utm)
    n_tps = len(tps_utm)
    tps_utm = tps_utm[tps_utm.geometry.intersects(aoi_geom)].copy()
    if len(tps_utm) != n_tps:
        logger.info("TPS di luar AOI dibuang: %d -> %d", n_tps, len(tps_utm))
    tps = snap_points_to_graph(tps_utm, G, max_snap, id_col="tps_id")

    # 7. Drainase (opsional, PRD v2.3): waterway=drain|ditch; boleh kosong.
    drains = load_or_fetch("drains", raw_dir, aoi, fetch_drains)
    drains_utm = to_local_utm(drains, utm)
    if len(drains_utm):
        drains_utm = drains_utm.copy()
        drains_utm["geometry"] = drains_utm.geometry.intersection(aoi_geom)
        drains_utm = drains_utm[~drains_utm.geometry.is_empty & drains_utm.geometry.notna()]
    logger.info(
        "Drainase OSM: %d fitur%s",
        len(drains_utm),
        " (fallback proxy saat kosong)" if not len(drains_utm) else "",
    )

    # 8. Simpan
    ox.io.save_graphml(G, out_dir / "road_network.graphml")
    households.to_parquet(out_dir / "households.parquet")
    river_segments.to_parquet(out_dir / "river.parquet")
    tps.to_parquet(out_dir / "tps.parquet")
    drains_utm.to_parquet(out_dir / "drains.parquet")
    (out_dir / "aoi_utm.geojson").write_text(aoi_utm.to_json(), encoding="utf-8")

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "aoi_path": str(aoi_path),
        "utm_crs": utm.to_string(),
        "has_dem": graph_has_dem(G),
        "dem_source": str(dem_path) if dem_utm is not None else None,
        "counts": {
            "graph_nodes": G.number_of_nodes(),
            "graph_edges": G.number_of_edges(),
            "households": len(households),
            "isolated_households": int(households["isolated"].sum()),
            "river_segments": len(river_segments),
            "tps": len(tps),
            "isolated_tps": int(tps["isolated"].sum()) if len(tps) else 0,
            "drains": len(drains_utm),
        },
        "params": params,
    }
    (out_dir / "run_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    logger.info("Selesai: %s", json.dumps(meta["counts"]))
    return meta


def _parse_args():
    p = argparse.ArgumentParser(description="Fase 1: preprocessing data spasial")
    p.add_argument("--aoi", required=True, help="Path aoi.geojson")
    p.add_argument("--dem", default=None, help="Path dem.tif (opsional)")
    p.add_argument("--raw-dir", default="data/raw")
    p.add_argument("--out-dir", default="data/processed")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    p.add_argument("--river-step-m", type=float, default=50.0)
    return p.parse_args()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = _parse_args()
    run_pipeline(args.aoi, args.dem, args.raw_dir, args.out_dir, args.config, args.river_step_m)


if __name__ == "__main__":
    main()