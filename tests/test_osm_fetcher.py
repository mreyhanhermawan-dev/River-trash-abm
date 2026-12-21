"""Tes pemecahan AOI besar agar query Overpass tidak timeout + pesan AOI hilang."""
import pytest
from shapely.geometry import box

from src.data_pipeline.osm_fetcher import _area_km2, _split_polygon, load_aoi


def test_area_km2_sekitar_equator():
    luas = _area_km2(box(0, 0, 0.01, 0.01))
    assert 1.20 < luas < 1.26


def test_split_polygon_memecah_dan_menjaga_luas():
    poly = box(105.0, -5.2, 105.2, -5.0)
    parts = _split_polygon(poly, max_area_km2=40.0)
    assert len(parts) > 1
    assert abs(sum(_area_km2(p) for p in parts) - _area_km2(poly)) < 1.0
    assert all(_area_km2(p) <= 45.0 for p in parts)


def test_load_aoi_missing_menyebut_file_dan_daftar_tersedia():
    with pytest.raises(FileNotFoundError) as exc:
        load_aoi("data/raw/aoi_tidak_ada.geojson")
    msg = str(exc.value)
    assert "aoi_tidak_ada.geojson" in msg
    assert "tersedia" in msg
