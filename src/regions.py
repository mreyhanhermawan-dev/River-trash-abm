"""Utilitas wilayah: metadata, multi-kelurahan AOI, validasi TPS & persistensi."""
from __future__ import annotations

import io
import json
import logging
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .data_pipeline.schema import ZONE_TYPES as SCHEMA_ZONE_TYPES

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGIONS_ROOT = PROJECT_ROOT / "data" / "regions"
DEFAULT_TPS_PATH = PROJECT_ROOT / "data" / "raw" / "tps_points.geojson"

ZONE_TYPES = ("dense", "residential")
AOI_REGION_COLUMNS = (
    "region_name",
    "kelurahan",
    "nama_kelurahan",
    "name",
    "nama",
    "NAMOBJ",
    "DESA",
)

KNOWN_REGION_DISPLAY = {
    "kedaton": "Kedaton",
    "jagabaya_ii": "Jagabaya II",
    "uji_kecil_bandar_lampung": "Uji Kecil Bandar Lampung",
    "kota_bandar_lampung": "Bandar Lampung",
}


def _read_json(path: Path) -> dict:
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_zone_type(aoi_path, default: str = "dense") -> str:
    """Baca & validasi ``zone_type`` dari GeoJSON AOI; fallback + warning."""
    path = Path(aoi_path)
    if path.is_dir():
        path = path / "aoi_utm.geojson"
    if not path.is_file():
        logger.warning(
            "File AOI tidak ditemukan di %s; fallback zone_type='%s'.", path, default
        )
        return default
    try:
        gdf = gpd.read_file(path)
    except Exception as exc:
        logger.warning(
            "Gagal membaca AOI %s (%s); fallback zone_type='%s'.", path, exc, default
        )
        return default
    if gdf.empty or "zone_type" not in gdf.columns:
        logger.warning(
            "Kolom 'zone_type' absen di %s; fallback zone_type='%s'.", path, default
        )
        return default
    val = str(gdf["zone_type"].iloc[0]).strip().lower()
    if val not in SCHEMA_ZONE_TYPES:
        logger.warning(
            "Nilai zone_type='%s' tidak valid (valid: %s); fallback '%s'.",
            val,
            sorted(SCHEMA_ZONE_TYPES),
            default,
        )
        return default
    return val


def _first_text(values) -> str | None:
    for value in values:
        if value is None:
            continue
        try:
            if pd.isna(value):
                continue
        except (TypeError, ValueError):
            pass
        text = str(value).strip()
        if text and text.lower() not in {"nan", "none", "null"}:
            return text
    return None


def slugify_region_name(region_name) -> str:
    """Slug aman untuk nama folder (lowercase, underscore)."""
    text = str(region_name or "").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return slug[:64] if slug else "wilayah"


def prettify_region_name(raw_name: str | None, fallback: str = "Wilayah") -> str:
    text = str(raw_name or "").strip()
    if not text:
        return fallback
    key = text.lower()
    if key in KNOWN_REGION_DISPLAY:
        return KNOWN_REGION_DISPLAY[key]
    if re.fullmatch(r"[a-z0-9_\-]+", text):
        pretty = text.replace("_", " ").replace("-", " ").title()
        # Perbaiki angka Romawi umum (Ii -> II, Iv -> IV).
        pretty = re.sub(r"\bIi\b", "II", pretty)
        pretty = re.sub(r"\bIv\b", "IV", pretty)
        return pretty
    return text


def _aoi_attributes(in_dir: Path) -> tuple[str | None, str | None]:
    aoi_utm = in_dir / "aoi_utm.geojson"
    if not aoi_utm.is_file():
        return None, None
    try:
        aoi = gpd.read_file(aoi_utm, columns=None)
    except Exception as exc:
        logger.debug("Gagal membaca atribut AOI %s: %s", aoi_utm, exc)
        return None, None
    if aoi.empty:
        return None, None
    region = None
    zone = None
    if "region_name" in aoi.columns:
        region = _first_text(aoi["region_name"].tolist())
    if "zone_type" in aoi.columns:
        zone = _first_text(aoi["zone_type"].tolist())
        if zone is not None:
            zone = zone.lower()
    return region, zone


def read_region_metadata(in_dir) -> dict:
    """Baca metadata wilayah yang toleran terhadap folder lama/tanpa metadata."""
    in_dir = Path(in_dir)
    run_meta = _read_json(in_dir / "run_metadata.json")
    exp_meta = _read_json(in_dir / "experiments_metadata.json")
    sim_summary = _read_json(in_dir / "sim_summary.json")
    region_meta = _read_json(in_dir / "region_metadata.json")
    aoi_region, aoi_zone = _aoi_attributes(in_dir)

    region_raw = (
        _first_text([region_meta.get("region_name")])
        or _first_text([run_meta.get("region_name")])
        or aoi_region
        or in_dir.name
    )
    zone_raw = (
        _first_text([region_meta.get("zone_type")])
        or _first_text([exp_meta.get("zone_type")])
        or _first_text([run_meta.get("zone_type")])
        or aoi_zone
    )
    zone = zone_raw.lower() if zone_raw else None
    if zone not in ZONE_TYPES:
        zone = None

    run_counts = run_meta.get("counts") if isinstance(run_meta.get("counts"), dict) else {}
    exp_counts = exp_meta.get("counts") if isinstance(exp_meta.get("counts"), dict) else {}

    def _int_or_none(value):
        try:
            if value is None:
                return None
            val = int(float(value))
            return val if val >= 0 else None
        except (TypeError, ValueError):
            return None

    days = _int_or_none(exp_meta.get("days"))
    if days is None:
        days = _int_or_none(sim_summary.get("days"))
    n_runs = _int_or_none(exp_meta.get("n_runs"))
    base_seed = _int_or_none(exp_meta.get("base_seed"))
    if base_seed is None:
        base_seed = _int_or_none(sim_summary.get("seed"))

    households = _int_or_none(sim_summary.get("households"))
    if households is None:
        households = _int_or_none(exp_counts.get("households"))
    if households is None:
        households = _int_or_none(run_counts.get("households"))

    tps_count = _int_or_none(sim_summary.get("tps_count"))
    if tps_count is None:
        tps_count = _int_or_none(run_counts.get("tps"))

    river_segments = _int_or_none(sim_summary.get("river_segments"))
    if river_segments is None:
        river_segments = _int_or_none(run_counts.get("river_segments"))

    return {
        "region_name": str(region_raw) if region_raw else in_dir.name,
        "display_name": prettify_region_name(region_raw, fallback=in_dir.name),
        "slug": slugify_region_name(region_raw),
        "zone_type": zone,
        "days": days,
        "n_runs": n_runs,
        "base_seed": base_seed,
        "households": households,
        "tps_count": tps_count,
        "river_segments": river_segments,
        "has_mc": (in_dir / "mc_summary.csv").is_file(),
        "has_sim": (in_dir / "sim_summary.json").is_file(),
        "has_dem": run_meta.get("has_dem") if isinstance(run_meta, dict) else None,
        "has_events": (in_dir / "sim_events.parquet").is_file(),
    }


def read_region_scale(in_dir) -> dict:
    """Hitung skala wilayah (rumah terwakili & populasi) dari households_spatial."""
    in_dir = Path(in_dir)
    meta = read_region_metadata(in_dir)
    path = in_dir / "households_spatial.parquet"
    households = None
    population = None
    agents = None
    if path.is_file():
        try:
            import pyarrow.parquet as pq

            schema_cols = set(pq.read_schema(path).names)
            cols = [c for c in ("weight", "est_occupants") if c in schema_cols]
            df = pd.read_parquet(path, columns=cols) if cols else None
            if df is not None:
                agents = int(len(df))
                if "weight" in df.columns:
                    w = pd.to_numeric(df["weight"], errors="coerce").to_numpy(dtype=float)
                    finite = w[np.isfinite(w)]
                    if len(finite):
                        households = float(finite.sum())
                if "est_occupants" in df.columns:
                    occ = pd.to_numeric(
                        df["est_occupants"], errors="coerce"
                    ).to_numpy(dtype=float)
                    finite = occ[np.isfinite(occ)]
                    if len(finite):
                        population = float(finite.sum())
        except Exception as exc:
            logger.warning("Gagal membaca skala wilayah dari %s: %s", path, exc)
    if households is None:
        households = float(meta["households"]) if meta.get("households") else None
    if agents is None:
        agents = meta.get("households")
    return {
        "households": households,
        "population": population,
        "agents": agents,
    }


# ------------------------------------------------------------------ AOI helpers
def _read_aoi_bytes(aoi_bytes: bytes) -> gpd.GeoDataFrame:
    if not aoi_bytes:
        raise ValueError("AOI kosong")
    try:
        aoi = gpd.read_file(io.BytesIO(aoi_bytes))
    except Exception as exc_first:
        logger.debug("AOI bytes gagal dibaca langsung, mencoba decode UTF-8: %s", exc_first)
        try:
            aoi = gpd.read_file(io.StringIO(aoi_bytes.decode("utf-8")))
        except Exception as exc:
            raise ValueError(f"AOI tidak dapat dibaca sebagai GeoJSON: {exc}") from exc
    if aoi.crs is None:
        raise ValueError("AOI tidak punya CRS; sertakan CRS (mis. EPSG:4326)")
    return aoi


def _region_column(aoi: gpd.GeoDataFrame, region_column: str | None = None) -> str | None:
    if region_column and region_column in aoi.columns:
        return region_column
    for col in AOI_REGION_COLUMNS:
        if col in aoi.columns:
            values = aoi[col].dropna().astype(str).str.strip()
            if not values.empty and values.ne("").any():
                return col
    return None


def list_aoi_regions(aoi_bytes: bytes, region_column: str | None = None) -> list[dict]:
    """Deteksi kandidat kelurahan/fitur pada AOI GeoJSON multi-fitur."""
    try:
        aoi = _read_aoi_bytes(aoi_bytes)
    except ValueError:
        return []
    valid = aoi[aoi.geometry.notna() & ~aoi.geometry.is_empty].copy()
    if valid.empty:
        return []
    col = _region_column(valid, region_column)
    candidates: list[dict] = []
    if col is not None:
        values = valid[col].where(valid[col].notna(), "").astype(str).str.strip()
        counts = values.value_counts()
        for value in sorted(counts.index.tolist()):
            count = int(counts[value])
            label = value if value else "(tanpa nama)"
            candidates.append(
                {
                    "kind": "column",
                    "column": col,
                    "value": value,
                    "label": f"{label} ({count} fitur)" if len(valid) > 1 else label,
                    "region_name": value or "wilayah",
                    "feature_count": count,
                }
            )
    if not candidates:
        for idx in range(len(valid)):
            candidates.append(
                {
                    "kind": "index",
                    "column": None,
                    "value": idx,
                    "label": f"Fitur {idx + 1}",
                    "region_name": f"fitur_{idx + 1}",
                    "feature_count": 1,
                }
            )
    return candidates


def select_aoi_frame(
    aoi: gpd.GeoDataFrame,
    selected_region: str | None = None,
    selected_index: int | None = None,
    region_column: str | None = None,
) -> gpd.GeoDataFrame:
    """Filter satu wilayah dari AOI multi-fitur; tanpa pilihan kembalikan salinan."""
    if selected_index is None and selected_region is None:
        return aoi.copy()
    valid = aoi[aoi.geometry.notna() & ~aoi.geometry.is_empty].copy()
    if selected_index is not None:
        try:
            idx = int(selected_index)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Index fitur AOI tidak valid: {selected_index!r}") from exc
        if idx < 0 or idx >= len(valid):
            raise ValueError(
                f"Index fitur AOI di luar rentang (0..{max(len(valid) - 1, 0)})"
            )
        return valid.iloc[[idx]].copy()
    col = _region_column(valid, region_column)
    target = str(selected_region).strip()
    if col is None:
        # Fallback: cocokkan label "Fitur N".
        match = re.fullmatch(r"fitur\s+(\d+)", target.lower())
        if match:
            idx = int(match.group(1)) - 1
            if 0 <= idx < len(valid):
                return valid.iloc[[idx]].copy()
        raise ValueError(
            f"Kolom wilayah tidak ditemukan untuk memfilter '{selected_region}'"
        )
    mask = valid[col].fillna("").astype(str).str.strip() == target
    if not mask.any():
        raise ValueError(
            f"Wilayah '{selected_region}' tidak ditemukan pada kolom '{col}'"
        )
    return valid[mask].copy()


def split_aoi_by_region(
    aoi_bytes: bytes, region_column: str | None = None
) -> list[dict]:
    """Pecah AOI multi-kelurahan menjadi beberapa GeoJSON per wilayah."""
    aoi = _read_aoi_bytes(aoi_bytes)
    valid = aoi[aoi.geometry.notna() & ~aoi.geometry.is_empty].copy()
    if valid.empty:
        raise ValueError("AOI tidak memiliki geometri valid")
    col = _region_column(valid, region_column)
    parts: list[dict] = []
    if col is not None:
        values = valid[col].where(valid[col].notna(), "").astype(str).str.strip()
        for value in sorted(set(values.tolist())):
            subset = valid[values == value].copy()
            name = value or f"fitur_{len(parts) + 1}"
            subset["region_name"] = name
            parts.append(
                {
                    "region_name": name,
                    "label": value or f"(tanpa nama) {len(parts) + 1}",
                    "feature_count": int(len(subset)),
                    "aoi_bytes": subset.to_json().encode("utf-8"),
                }
            )
    else:
        for idx in range(len(valid)):
            subset = valid.iloc[[idx]].copy()
            name = f"fitur_{idx + 1}"
            subset["region_name"] = name
            parts.append(
                {
                    "region_name": name,
                    "label": f"Fitur {idx + 1}",
                    "feature_count": 1,
                    "aoi_bytes": subset.to_json().encode("utf-8"),
                }
            )
    return parts


def count_tps_in_aoi(aoi: gpd.GeoDataFrame, tps: gpd.GeoDataFrame | None) -> int:
    if aoi is None or aoi.empty or tps is None or tps.empty:
        return 0
    if aoi.crs is None or tps.crs is None:
        return 0
    try:
        aoi_wgs = aoi.to_crs(4326)
        tps_wgs = tps.to_crs(4326)
        geom = aoi_wgs.geometry.union_all()
        tps_wgs = tps_wgs[tps_wgs.geometry.notna() & ~tps_wgs.geometry.is_empty]
        return int(tps_wgs.geometry.intersects(geom).sum())
    except Exception as exc:
        logger.debug("Gagal menghitung TPS di dalam AOI: %s", exc)
        return 0


def validate_tps_availability(
    aoi: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame | None,
    source_label: str = "TPS",
    allow_no_tps: bool = False,
) -> dict:
    """Pastikan minimal satu TPS berada di dalam AOI (kecuali diizinkan)."""
    if allow_no_tps:
        return {"available": True, "tps_in_aoi": count_tps_in_aoi(aoi, tps), "allowed_empty": True}
    total = int(len(tps)) if tps is not None else 0
    inside = count_tps_in_aoi(aoi, tps)
    if total == 0:
        raise ValueError(
            f"{source_label} tidak tersedia (0 titik). Unggah tps_points.geojson "
            "untuk wilayah baru atau aktifkan opsi tanpa TPS."
        )
    if inside == 0:
        raise ValueError(
            f"Tidak ada {source_label} di dalam AOI ({total} titik di luar AOI). "
            "Unggah tps_points.geojson yang mencakup wilayah ini atau perluas AOI."
        )
    return {"available": True, "tps_in_aoi": inside, "allowed_empty": False}
