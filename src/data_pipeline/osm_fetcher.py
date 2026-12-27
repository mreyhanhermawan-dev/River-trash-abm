"""Ambil / muat layer spasial (OSM via OSMnx atau file lokal)."""
from __future__ import annotations

import logging
import math
import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import box

from .schema import validate_layer

try:
    from osmnx._errors import InsufficientResponseError, ResponseStatusCodeError
except ImportError:  # pragma: no cover
    InsufficientResponseError = Exception
    ResponseStatusCodeError = Exception

logger = logging.getLogger(__name__)

DEFAULT_OCCUPANTS = 4
RIVER_TAGS = {
    "waterway": ["river", "stream", "canal", "riverbank"],
    "natural": "water",
}
LINEAR_WATERWAYS = {"river", "stream", "canal"}
# Overpass membatasi ukuran respons; query area besar dipecah per grid.
FETCH_MAX_AREA_KM2 = 25.0
FETCH_MIN_AREA_KM2 = 2.0
# mirror .de sering lambat/timeout dari jaringan ini; bisa dioverride via OSM_OVERPASS_URL
DEFAULT_OVERPASS_URL = "https://overpass.openstreetmap.fr/api"


def configure_osm_cache(cache_folder) -> None:
    Path(cache_folder).mkdir(parents=True, exist_ok=True)
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(cache_folder)
    ox.settings.requests_timeout = 120
    ox.settings.overpass_url = os.environ.get("OSM_OVERPASS_URL", DEFAULT_OVERPASS_URL).rstrip("/")


def load_aoi(path) -> gpd.GeoDataFrame:
    if not Path(path).exists():
        raw = Path(__file__).resolve().parents[2] / "data" / "raw"
        avail = sorted(p.name for p in raw.glob("aoi*.geojson")) if raw.exists() else []
        msg = f"File AOI tidak ditemukan: {path}"
        if avail:
            msg += "\nAOI yang tersedia di data/raw: " + ", ".join(avail)
        raise FileNotFoundError(msg)
    aoi = gpd.read_file(path)
    if aoi.crs is None:
        aoi = aoi.set_crs(4326)
    aoi = aoi.to_crs(4326)
    validate_layer(aoi, "aoi")
    return aoi


def _polygon_of(aoi_wgs84: gpd.GeoDataFrame):
    geom = aoi_wgs84.geometry.union_all()
    if geom.geom_type == "Polygon":
        return geom
    polys = [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon"]
    if not polys:
        raise ValueError("AOI tidak mengandung Polygon")
    if len(polys) > 1:
        logger.warning("AOI MultiPolygon (%d bagian); query OSM memakai poligon terbesar", len(polys))
    return max(polys, key=lambda p: p.area)


def _polygon_parts(geom) -> list:
    """Flatten Polygon/MultiPolygon/GeometryCollection menjadi list Polygon."""
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom] if geom.area > 0 else []
    if hasattr(geom, "geoms"):
        parts = []
        for g in geom.geoms:
            parts.extend(_polygon_parts(g))
        return parts
    return []


def _area_km2(poly) -> float:
    """Luas poligon (EPSG:4326) dalam km2 via UTM lokal."""
    gs = gpd.GeoSeries([poly], crs=4326)
    return float(gs.to_crs(gs.estimate_utm_crs()).area.iloc[0] / 1e6)


def _split_polygon(poly, max_area_km2: float = FETCH_MAX_AREA_KM2) -> list:
    """Pecah poligon menjadi grid agar tiap query Overpass cukup kecil."""
    bbox = box(*poly.bounds)
    bbox_area = _area_km2(bbox)
    if bbox_area <= max_area_km2:
        return [poly]
    # hitung n dari luas bounding box supaya tiap sel grid <= max_area_km2
    n = max(2, int(math.ceil(math.sqrt(bbox_area / max_area_km2))))
    minx, miny, maxx, maxy = poly.bounds
    dx, dy = (maxx - minx) / n, (maxy - miny) / n
    parts = []
    for i in range(n):
        for j in range(n):
            cell = box(minx + i * dx, miny + j * dy, minx + (i + 1) * dx, miny + (j + 1) * dy)
            parts.extend(_polygon_parts(poly.intersection(cell)))
    return parts


def _split_in_half(poly) -> list:
    minx, miny, maxx, maxy = poly.bounds
    if (maxx - minx) >= (maxy - miny):
        mid = (minx + maxx) / 2
        halves = [box(minx, miny, mid, maxy), box(mid, miny, maxx, maxy)]
    else:
        mid = (miny + maxy) / 2
        halves = [box(minx, miny, maxx, mid), box(minx, mid, maxx, maxy)]
    parts = []
    for h in halves:
        parts.extend(_polygon_parts(poly.intersection(h)))
    return parts


def _fetch_features_once(poly, tags: dict) -> gpd.GeoDataFrame:
    """Fetch fitur OSM; jika timeout, pecah area jadi 2 dan coba lagi."""
    try:
        return ox.features.features_from_polygon(poly, tags=tags)
    except InsufficientResponseError:
        return gpd.GeoDataFrame()
    except (requests.exceptions.RequestException, ResponseStatusCodeError, TimeoutError, OSError) as exc:
        # 429 = rate limit; memecah area tidak membantu, teruskan error
        if "429" in str(exc):
            raise
        area = _area_km2(poly)
        if area <= FETCH_MIN_AREA_KM2:
            logger.error("Fetch OSM gagal pada area %.1f km2; berhenti: %s", area, exc)
            raise
        logger.warning("Fetch OSM gagal (%.1f km2: %s: %s) -> pecah area & coba ulang",
                       area, type(exc).__name__, str(exc)[:80].replace("\n", " "))
        frames = []
        for part in _split_in_half(poly):
            f = _fetch_features_once(part, tags)
            if not f.empty:
                frames.append(f)
        return pd.concat(frames) if frames else gpd.GeoDataFrame()


def _fetch_features_chunked(poly, tags: dict, max_area_km2: float = FETCH_MAX_AREA_KM2) -> gpd.GeoDataFrame:
    frames = []
    for part in _split_polygon(poly, max_area_km2=max_area_km2):
        f = _fetch_features_once(part, tags)
        if not f.empty:
            frames.append(f)
    if not frames:
        return gpd.GeoDataFrame()
    raw = pd.concat(frames)
    return raw[~raw.index.duplicated(keep="first")]


def _fetch_road_graph_once(poly, network_type: str = "walk", max_retries: int = 3):
    import networkx as nx

    for attempt in range(1, max_retries + 1):
        try:
            return ox.graph.graph_from_polygon(poly, network_type=network_type)
        except InsufficientResponseError:
            return nx.MultiDiGraph(crs="EPSG:4326")
        except (requests.exceptions.RequestException, ResponseStatusCodeError, TimeoutError, OSError) as exc:
            if "429" in str(exc):
                raise
            if attempt < max_retries:
                logger.warning("Fetch jalan gagal (percobaan %d/%d: %s) -> coba ulang", attempt, max_retries, type(exc).__name__)
                continue
            area = _area_km2(poly)
            if area <= FETCH_MIN_AREA_KM2:
                raise
            logger.warning("Fetch jalan gagal persisten (%.1f km2) -> pecah area & coba ulang", area)
            subgraphs = [_fetch_road_graph_once(p, network_type=network_type, max_retries=1) for p in _split_in_half(poly)]
            non_empty = [sg for sg in subgraphs if sg.number_of_nodes() > 0]
            return nx.compose_all(non_empty) if non_empty else nx.MultiDiGraph(crs="EPSG:4326")


def fetch_road_graph(aoi_wgs84, network_type: str = "walk", max_retries: int = 3):
    logger.info("Mengambil jaringan jalan (OSM, network_type=%s)...", network_type)
    return _fetch_road_graph_once(_polygon_of(aoi_wgs84), network_type=network_type, max_retries=max_retries)


def load_or_fetch_roads(raw_dir, aoi_wgs84, network_type: str = "walk"):
    """Pakai data/raw/roads.(geojson|gpkg|shp) jika ada (dipotong ke AOI, diasumsikan sudah noded di persimpangan); kalau tidak, fetch dari OSM."""
    import networkx as nx

    local = _find_local_vector(raw_dir, "roads")
    if local is None:
        return fetch_road_graph(aoi_wgs84, network_type=network_type)

    logger.info("Memakai jaringan jalan lokal: %s", local)
    g = gpd.read_file(local)
    if g.crs is None:
        g = g.set_crs(4326)
    g = g.to_crs(4326)
    validate_layer(g, "roads")

    aoi_geom = aoi_wgs84.to_crs(4326).geometry.union_all()
    n_before = len(g)
    g = g[g.geometry.notna() & g.geometry.intersects(aoi_geom)].copy()
    if len(g) != n_before:
        logger.info("Jalan lokal di luar AOI dibuang: %d -> %d", n_before, len(g))
    g = g[g.geometry.geom_type.isin(["LineString", "MultiLineString"])].copy()
    if g.empty:
        return nx.MultiDiGraph(crs="EPSG:4326")

    # Potong geometri yang melintasi batas AOI, lalu pecah MultiLineString menjadi bagian garis.
    g["geometry"] = g.geometry.intersection(aoi_geom)
    g = g[g.geometry.notna() & ~g.geometry.is_empty].copy()
    g = g.explode(index_parts=False).reset_index(drop=True)
    g = g[g.geometry.geom_type == "LineString"].copy()
    if g.empty:
        return nx.MultiDiGraph(crs="EPSG:4326")

    # Panjang edge dihitung dari geometri hasil clipping dalam UTM lokal (meter).
    utm_crs = g.estimate_utm_crs()
    g["length_m"] = g.geometry.to_crs(utm_crs).length.astype(float)

    G = nx.MultiDiGraph(crs="EPSG:4326")
    for _, row in g.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        lines = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        for ls in lines:
            coords = list(ls.coords)
            if len(coords) < 2:
                continue
            u, v = (round(coords[0][0], 7), round(coords[0][1], 7)), (round(coords[-1][0], 7), round(coords[-1][1], 7))
            G.add_node(u, x=coords[0][0], y=coords[0][1])
            G.add_node(v, x=coords[-1][0], y=coords[-1][1])
            length = float(row["length_m"])
            G.add_edge(u, v, road_id=str(row["road_id"]), highway=str(row["highway"]), length=length)
            G.add_edge(v, u, road_id=str(row["road_id"]), highway=str(row["highway"]), length=length)
    return G


def fetch_buildings(aoi_wgs84, default_occupants: int = DEFAULT_OCCUPANTS) -> gpd.GeoDataFrame:
    logger.info("Mengambil bangunan dari OSM...")
    empty = gpd.GeoDataFrame(
        {"building_id": pd.Series(dtype="str"), "est_occupants": pd.Series(dtype="int64")},
        geometry=gpd.GeoSeries([], crs=4326), crs=4326,
    )
    try:
        raw = _fetch_features_chunked(_polygon_of(aoi_wgs84), {"building": True})
    except InsufficientResponseError:
        logger.warning("OSM tidak mengembalikan bangunan untuk AOI ini")
        return empty
    if raw.empty:
        return empty

    raw = raw.reset_index()
    raw = raw[raw.geometry.notna() & raw.geometry.geom_type.isin(["Polygon", "MultiPolygon", "Point"])].copy()
    if raw.empty:
        return empty
    raw["geometry"] = raw.geometry.apply(
        lambda g: g.representative_point() if g.geom_type in ("Polygon", "MultiPolygon") else g
    )
    ids = raw["id"].astype(str) if "id" in raw.columns else pd.Series([f"b{i}" for i in range(len(raw))], index=raw.index)
    occ = (
        pd.to_numeric(raw["est_occupants"], errors="coerce")
        if "est_occupants" in raw.columns
        else pd.Series(np.nan, index=raw.index)
    )
    out = gpd.GeoDataFrame(
        {
            "building_id": ids.values,
            "est_occupants": occ.fillna(default_occupants).astype(int).values,
        },
        geometry=gpd.GeoSeries(raw.geometry.values), crs=4326,
    )
    logger.info("Ditemukan %d bangunan", len(out))
    return out


def fetch_rivers(aoi_wgs84) -> gpd.GeoDataFrame:
    logger.info("Mengambil sungai/badan air dari OSM...")
    poly = _polygon_of(aoi_wgs84)
    try:
        g = _fetch_features_chunked(poly, RIVER_TAGS)
    except InsufficientResponseError:
        g = gpd.GeoDataFrame()

    if g.empty:
        logger.warning("OSM tidak mengembalikan sungai untuk AOI ini")
        return gpd.GeoDataFrame(
            {"river_id": pd.Series(dtype="str"), "river_name": pd.Series(dtype="str"), "water_type": pd.Series(dtype="str")},
            geometry=gpd.GeoSeries([], crs=4326), crs=4326,
        )

    g = g.reset_index()
    g = g[
        g.geometry.notna()
        & g.geometry.geom_type.isin(["LineString", "MultiLineString", "Polygon", "MultiPolygon"])
    ].copy()
    ids = g["id"].astype(str) if "id" in g.columns else pd.Series([f"r{i}" for i in range(len(g))], index=g.index)
    names = g["name"].fillna("").astype(str) if "name" in g.columns else pd.Series([""] * len(g), index=g.index)
    if "waterway" in g.columns:
        wtype = g["waterway"].apply(
            lambda v: str(v) if pd.notna(v) and str(v) in LINEAR_WATERWAYS else "water"
        )
    elif "natural" in g.columns:
        wtype = pd.Series(["water"] * len(g), index=g.index)
    else:
        wtype = pd.Series(["river"] * len(g), index=g.index)
    out = gpd.GeoDataFrame(
        {"river_id": ids.values, "river_name": names.values, "water_type": wtype.values},
        geometry=gpd.GeoSeries(g.geometry.values), crs=4326,
    )
    logger.info("Ditemukan %d fitur sungai/badan air", len(out))
    return out


DRAIN_TAGS = {"waterway": ["drain", "ditch"]}


def fetch_drains(aoi_wgs84) -> gpd.GeoDataFrame:
    """Ambil selokan/drainase (waterway=drain|ditch) dari OSM (PRD v2.3).

    Mengembalikan GeoDataFrame kosong berskema bila OSM tidak punya data
    (termasuk InsufficientResponseError) — sistem lalu memakai proxy.
    """
    logger.info("Mengambil drainase (waterway=drain|ditch) dari OSM...")
    empty = gpd.GeoDataFrame(
        {
            "drain_id": pd.Series(dtype="str"),
            "waterway": pd.Series(dtype="str"),
        },
        geometry=gpd.GeoSeries([], crs=4326),
        crs=4326,
    )
    poly = _polygon_of(aoi_wgs84)
    try:
        g = _fetch_features_chunked(poly, DRAIN_TAGS)
    except InsufficientResponseError:
        g = gpd.GeoDataFrame()

    if g.empty:
        logger.warning("OSM tidak mengembalikan drainase untuk AOI ini (fallback proxy)")
        return empty

    g = g.reset_index()
    g = g[
        g.geometry.notna()
        & g.geometry.geom_type.isin(["LineString", "MultiLineString"])
    ].copy()
    if g.empty:
        return empty
    ids = g["id"].astype(str) if "id" in g.columns else pd.Series(
        [f"d{i}" for i in range(len(g))], index=g.index
    )
    wtype = (
        g["waterway"].fillna("drain").astype(str)
        if "waterway" in g.columns
        else pd.Series(["drain"] * len(g), index=g.index)
    )
    out = gpd.GeoDataFrame(
        {"drain_id": ids.values, "waterway": wtype.values},
        geometry=gpd.GeoSeries(g.geometry.values),
        crs=4326,
    )
    logger.info("Ditemukan %d fitur drainase", len(out))
    return out


def _find_local_vector(raw_dir, stem: str) -> Path | None:
    """Cari file vektor lokal dengan urutan prioritas: .geojson, .gpkg, .shp."""
    base = Path(raw_dir)
    for ext in (".geojson", ".gpkg", ".shp"):
        candidate = base / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    return None


def load_or_fetch(layer: str, raw_dir, aoi_wgs84, fetch_fn) -> gpd.GeoDataFrame:
    """Pakai data/raw/<layer>.(geojson|gpkg|shp) jika ada; kalau tidak, fetch dari OSM."""
    local = _find_local_vector(raw_dir, layer)
    if local is not None:
        logger.info("Memakai file lokal: %s", local)
        g = gpd.read_file(local)
        if g.crs is None:
            g = g.set_crs(4326)
        return g.to_crs(4326)
    return fetch_fn(aoi_wgs84)


def load_tps_layer(raw_dir) -> gpd.GeoDataFrame:
    local = _find_local_vector(raw_dir, "tps_points")
    if local is not None:
        logger.info("Memakai file lokal: %s", local)
        g = gpd.read_file(local)
        if g.crs is None:
            g = g.set_crs(4326)
        return g.to_crs(4326)
    logger.warning("tps_points.geojson tidak ada -> lanjut tanpa TPS (edge case 0 TPS)")
    return gpd.GeoDataFrame(
        {
            "tps_id": pd.Series(dtype="str"),
            "capacity_kg": pd.Series(dtype="float64"),
            "pickup_interval": pd.Series(dtype="int64"),
        },
        geometry=gpd.GeoSeries([], crs=4326), crs=4326,
    )