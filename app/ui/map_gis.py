"""Peta Folium untuk inspeksi layer GIS dashboard."""
from __future__ import annotations

import logging
import math

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import mapping

from src.export.gis_exporter import RISK_COLORS
from app.ui.adapters import fmt_num

logger = logging.getLogger(__name__)

MAX_RISK_POINTS = 3000
TOP_RISK_POINTS = 1000
ISOCHRONE_COLORS = {50: "#1f77b4", 100: "#ff7f0e", 200: "#d62728"}


def sample_risk_points(
    gdf: gpd.GeoDataFrame | None,
    max_points: int = MAX_RISK_POINTS,
    top_n: int = TOP_RISK_POINTS,
    seed: int = 42,
) -> tuple[gpd.GeoDataFrame, int]:
    """Sampling deterministik: top-risk + sampel acak ber-seed bila > max_points."""
    if gdf is None:
        return gpd.GeoDataFrame(geometry=gpd.GeoSeries([], crs=4326), crs=4326), 0
    total = len(gdf)
    if total <= max_points:
        return gdf.copy(), total
    top_n = max(0, min(int(top_n), int(max_points)))
    work = gdf.copy()
    if "risk_score" in work.columns:
        score = pd.to_numeric(work["risk_score"], errors="coerce").fillna(-np.inf)
    else:
        score = pd.Series(0.0, index=work.index)
    ordered = work.assign(_sort_score=score).sort_values(
        "_sort_score", ascending=False, kind="mergesort"
    )
    top_idx = ordered.index[:top_n]
    remaining_idx = ordered.index[top_n:]
    need = int(max_points) - len(top_idx)
    if need > 0 and len(remaining_idx) > 0:
        rng = np.random.RandomState(int(seed))
        take = min(need, len(remaining_idx))
        chosen_pos = rng.choice(len(remaining_idx), size=take, replace=False)
        chosen_pos = np.sort(chosen_pos)
        sampled_idx = list(top_idx) + list(remaining_idx[chosen_pos])
    else:
        sampled_idx = list(top_idx)
    sampled = work.loc[sampled_idx].drop(columns=["_sort_score"], errors="ignore")
    order_scores = sampled["risk_score"] if "risk_score" in sampled.columns else None
    if order_scores is not None:
        sampled = sampled.assign(
            _s=pd.to_numeric(order_scores, errors="coerce").fillna(-np.inf)
        ).sort_values("_s", ascending=False, kind="mergesort").drop(columns=["_s"])
    return sampled.reset_index(drop=True), total


def _row_latlon(geom):
    if geom is None or getattr(geom, "is_empty", True):
        return None, None
    try:
        if geom.geom_type == "Point":
            x, y = float(geom.x), float(geom.y)
        else:
            c = geom.centroid
            x, y = float(c.x), float(c.y)
    except (AttributeError, TypeError, ValueError) as exc:
        logger.debug("Geometri baris tidak dapat diambil koordinatnya: %s", exc)
        return None, None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None, None
    return y, x


def _map_center(risk_map, recommended_map) -> tuple[float, float]:
    lats, lons = [], []
    for gdf in (risk_map, recommended_map):
        if gdf is None or len(gdf) == 0:
            continue
        try:
            minx, miny, maxx, maxy = gdf.total_bounds
            vals = [minx, miny, maxx, maxy]
            if all(math.isfinite(v) for v in vals):
                lons.extend([minx, maxx])
                lats.extend([miny, maxy])
                break
        except Exception as exc:
            logger.debug("total_bounds peta tidak valid: %s", exc)
            continue
    if lats and lons:
        return float(np.mean(lats)), float(np.mean(lons))
    return -5.38, 105.26


def build_folium_map(
    risk_map,
    recommended_map,
    bottleneck_map,
    isochrones,
    scenario: str,
    show_risk: bool = True,
    show_tps_existing: bool = True,
    show_tps_recommended: bool = True,
    show_bottleneck: bool = True,
    show_isochrones: bool = True,
    max_risk_points: int = MAX_RISK_POINTS,
    top_n: int = TOP_RISK_POINTS,
    seed: int = 42,
):
    """Bangun peta Folium dengan layer kontrol, legenda warna, dan sampling."""
    scenario = str(scenario).upper()
    center = _map_center(risk_map, recommended_map)
    fmap = folium.Map(location=list(center), zoom_start=14, tiles="OpenStreetMap")
    meta = {
        "risk_total": int(len(risk_map)) if risk_map is not None else 0,
        "risk_shown": 0,
        "tps_existing": 0,
        "tps_recommended": 0,
        "bottleneck": int(len(bottleneck_map)) if bottleneck_map is not None else 0,
        "isochrones": int(len(isochrones)) if isochrones is not None else 0,
    }

    # --- Risk map (baseline) ---
    risk_group = folium.FeatureGroup(name="Risk Map (baseline)", show=show_risk)
    if risk_map is not None and len(risk_map):
        sampled, total = sample_risk_points(
            risk_map, max_points=max_risk_points, top_n=top_n, seed=seed
        )
        for _, row in sampled.iterrows():
            geom = row.geometry
            lat, lon = _row_latlon(geom)
            if lat is None:
                continue
            level = str(row.get("risk_level", "Low"))
            color = RISK_COLORS.get(level, "#808080")
            score = row.get("risk_score")
            source = row.get("risk_source", "")
            popup = (
                f"Risk: {fmt_num(score, 3)} ({level})<br>"
                f"Sumber: {source}"
            )
            folium.CircleMarker(
                location=[lat, lon],
                radius=3,
                color=color,
                fill=True,
                fill_color=color,
                fill_opacity=0.65,
                weight=0.4,
                popup=folium.Popup(popup, max_width=250),
            ).add_to(risk_group)
        meta["risk_shown"] = int(len(sampled))
        meta["risk_total"] = int(total)
    risk_group.add_to(fmap)

    # --- TPS existing & recommended ---
    existing_group = folium.FeatureGroup(name="TPS Eksisting", show=show_tps_existing)
    rec_group = folium.FeatureGroup(name="TPS Rekomendasi", show=show_tps_recommended)
    if recommended_map is not None and len(recommended_map):
        for _, row in recommended_map.iterrows():
            geom = row.geometry
            lat, lon = _row_latlon(geom)
            if lat is None:
                continue
            is_rec = bool(row.get("is_recommended", False))
            active = bool(row.get("active_in_scenario", True))
            tps_id = str(row.get("tps_id", ""))
            cap = fmt_num(row.get("capacity_kg"), 1)
            pickup = row.get("pickup_interval")
            if is_rec:
                inactive_note = (
                    ""
                    if active
                    else f"<br><i>Referensi (tidak aktif di {scenario})</i>"
                )
                popup = (
                    f"<b>{tps_id}</b> (rekomendasi)<br>"
                    f"Kapasitas: {cap} kg<br>Jadwal angkut: {pickup} hari"
                    f"{inactive_note}"
                )
                folium.Marker(
                    location=[lat, lon],
                    tooltip=f"{tps_id} — rekomendasi"
                    + ("" if active else f" (tidak aktif di {scenario})"),
                    popup=folium.Popup(popup, max_width=280),
                    icon=folium.Icon(
                        color="green" if active else "gray",
                        icon="star",
                        prefix="fa",
                    ),
                ).add_to(rec_group)
                meta["tps_recommended"] += 1
            else:
                popup = (
                    f"<b>{tps_id}</b> (eksisting)<br>"
                    f"Kapasitas: {cap} kg<br>Jadwal angkut: {pickup} hari"
                )
                folium.Marker(
                    location=[lat, lon],
                    tooltip=f"{tps_id} — eksisting",
                    popup=folium.Popup(popup, max_width=280),
                    icon=folium.Icon(color="blue", icon="info-sign"),
                ).add_to(existing_group)
                meta["tps_existing"] += 1
    existing_group.add_to(fmap)
    rec_group.add_to(fmap)

    # --- Bottleneck ---
    bottleneck_group = folium.FeatureGroup(
        name="River Bottleneck", show=show_bottleneck
    )
    if bottleneck_map is not None and len(bottleneck_map):
        for _, row in bottleneck_map.iterrows():
            geom = row.geometry
            if geom is None or getattr(geom, "is_empty", True):
                continue
            level = str(row.get("risk_level", "Low"))
            color = RISK_COLORS.get(level, "#d62728")
            score = fmt_num(row.get("risk_score"), 3)
            seg_id = row.get("segment_id", "")
            source = row.get("risk_source", "")
            popup_html = (
                f"<b>{seg_id}</b><br>Skor risiko: {score} ({level})<br>"
                f"Sumber: {source}"
            )
            geoms = (
                list(geom.geoms)
                if hasattr(geom, "geoms") and geom.geom_type.startswith("Multi")
                else [geom]
            )
            for part in geoms:
                parts = (
                    [part]
                    if part.geom_type == "LineString"
                    else list(part.geoms)
                    if hasattr(part, "geoms")
                    else []
                )
                for line in parts:
                    if line.geom_type != "LineString":
                        continue
                    coords = [(float(y), float(x)) for x, y in line.coords]
                    if len(coords) < 2:
                        continue
                    folium.PolyLine(
                        locations=coords,
                        color=color,
                        weight=4,
                        opacity=0.8,
                        tooltip=f"{seg_id} — {level} ({score})",
                        popup=folium.Popup(popup_html, max_width=250),
                    ).add_to(bottleneck_group)
    bottleneck_group.add_to(fmap)

    # --- Isochrones ---
    iso_group = folium.FeatureGroup(name="Isochrone 50/100/200 m", show=show_isochrones)
    if isochrones is not None and len(isochrones):
        for _, row in isochrones.iterrows():
            geom = row.geometry
            if geom is None or getattr(geom, "is_empty", True):
                continue
            try:
                dist_val = float(row.get("distance_m", 0))
            except (TypeError, ValueError):
                dist_val = 0.0
            color = ISOCHRONE_COLORS.get(int(round(dist_val)), "#2ca02c")
            feature = {
                "type": "Feature",
                "properties": {
                    "distance_m": dist_val,
                    "tps_count": int(row.get("tps_count", 0)),
                },
                "geometry": mapping(geom),
            }
            folium.GeoJson(
                data=feature,
                style_function=lambda _f, c=color: {
                    "color": c,
                    "weight": 1.5,
                    "fillColor": c,
                    "fillOpacity": 0.12,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["distance_m", "tps_count"],
                    aliases=["Jarak (m):", "Jumlah TPS:"],
                ),
            ).add_to(iso_group)
    iso_group.add_to(fmap)

    folium.LayerControl(collapsed=False).add_to(fmap)
    return fmap, meta
