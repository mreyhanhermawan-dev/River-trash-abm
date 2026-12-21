"""Tes Fase 1: validasi data contract."""

import geopandas as gpd
import pytest
from shapely.geometry import box

from src.data_pipeline.schema import validate_layer


def _aoi(**props):
    return gpd.GeoDataFrame({k: [v] for k, v in props.items()}, geometry=[box(0, 0, 1, 1)], crs=4326)


def test_aoi_requires_columns():
    with pytest.raises(ValueError, match="zone_type"):
        validate_layer(_aoi(region_name="x"), "aoi")


def test_aoi_rejects_unknown_zone_type():
    with pytest.raises(ValueError, match="zone_type"):
        validate_layer(_aoi(region_name="x", zone_type="kota"), "aoi")


def test_aoi_valid():
    validate_layer(_aoi(region_name="x", zone_type="dense"), "aoi")

def test_layer_without_crs_rejected():
    g = gpd.GeoDataFrame({"region_name": ["x"], "zone_type": ["dense"]}, geometry=[box(0, 0, 1, 1)])
    with pytest.raises(ValueError, match="CRS"):
        validate_layer(g, "aoi")
