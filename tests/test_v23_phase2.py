"""Tes Tahap 2 v2.3: fetch_drains, skema drains, pipeline menyimpan drains.parquet."""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString, Polygon

from src.data_pipeline.osm_fetcher import fetch_drains, load_or_fetch
from src.data_pipeline.schema import validate_layer


def _aoi_wgs84():
    return gpd.GeoDataFrame(
        {"region_name": ["Uji"], "zone_type": ["dense"]},
        geometry=[Polygon([(105.10, -5.10), (105.11, -5.10), (105.11, -5.09), (105.10, -5.09)])],
        crs=4326,
    )


def test_fetch_drains_empty_aoi_handles_no_features():
    """AOI di laut lepas -> OSM balas kosong -> harus kembali GeoDataFrame kosong berskema."""
    aoi = gpd.GeoDataFrame(
        {"region_name": ["Laut"], "zone_type": ["dense"]},
        geometry=[Polygon([(100.0, -10.0), (100.01, -10.0), (100.01, -9.99), (100.0, -9.99)])],
        crs=4326,
    )
    drains = fetch_drains(aoi)
    assert isinstance(drains, gpd.GeoDataFrame)
    assert {"drain_id", "waterway"} <= set(drains.columns)
    assert drains.empty or set(drains["waterway"]) <= {"drain", "ditch"}


def test_validate_layer_accepts_drains():
    g = gpd.GeoDataFrame(
        {"drain_id": ["D1"], "waterway": ["drain"]},
        geometry=[LineString([(0, 0), (1, 1)])],
        crs=32748,
    )
    validate_layer(g, "drains")  # tidak boleh raise


def test_validate_layer_rejects_drains_missing_columns():
    g = gpd.GeoDataFrame(
        {"waterway": ["drain"]},
        geometry=[LineString([(0, 0), (1, 1)])],
        crs=32748,
    )
    with pytest.raises(ValueError):
        validate_layer(g, "drains")


def test_load_or_fetch_prefers_local_drains_file(tmp_path, monkeypatch):
    local = tmp_path / "drains.geojson"
    gpd.GeoDataFrame(
        {"drain_id": ["D-LOCAL"], "waterway": ["ditch"]},
        geometry=[LineString([(105.10, -5.10), (105.105, -5.095)])],
        crs=4326,
    ).to_file(local, driver="GeoJSON")

    def _should_not_fetch(aoi):
        raise AssertionError("fetch tidak boleh dipanggil bila file lokal ada")

    drains = load_or_fetch("drains", tmp_path, _aoi_wgs84(), _should_not_fetch)
    assert list(drains["drain_id"]) == ["D-LOCAL"]
