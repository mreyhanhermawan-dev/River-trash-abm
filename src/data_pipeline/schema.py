"""Validasi data contract input (PRD v1.5 bagian 4.2)."""
from __future__ import annotations

import geopandas as gpd

REQUIRED_COLUMNS = {
    "aoi": {"region_name", "zone_type"},
    "buildings": {"building_id", "est_occupants"},
    "roads": {"road_id", "highway", "length_m"},
    "rivers": {"river_id", "river_name"},
    "tps_points": {"tps_id", "capacity_kg", "pickup_interval"},
    "drains": {"drain_id", "waterway"},
}

ZONE_TYPES = {"dense", "residential"}


def validate_layer(gdf: gpd.GeoDataFrame, layer: str) -> None:
    if gdf.crs is None:
        raise ValueError(f"Layer '{layer}' tidak punya CRS")
    missing = REQUIRED_COLUMNS[layer] - set(gdf.columns)
    if missing:
        raise ValueError(f"Layer '{layer}' tidak punya kolom wajib: {sorted(missing)}")
    if layer == "aoi":
        bad = set(gdf["zone_type"].dropna().astype(str)) - ZONE_TYPES
        if bad:
            raise ValueError(f"zone_type tidak dikenal: {sorted(bad)}; pakai 'dense' atau 'residential'")