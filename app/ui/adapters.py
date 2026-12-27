"""Adapter data & helper bersama untuk dashboard v2.3.

Modul ini membaca output v1.5 dan v2.3. Output v2.3 memakai kolom baru
langsung; output v1.5 dinormalisasi ke skema v2.3 untuk keperluan tampilan
tanpa mengubah file asli.
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default_params_v2_3.yaml"

V23_DAILY_COLUMNS = (
    "day",
    "direct_river_waste_kg",
    "indirect_washoff_kg",
    "river_waste_total_kg",
    "waste_to_tps_official_kg",
    "tps_overflow_added_kg",
    "tps_overflow_pile_kg",
    "tps_overflow_collected_kg",
    "drain_disposed_kg",
    "trapped_drain_stock_kg",
    "trash_rack_captured_kg",
    "burned_waste_kg",
    "rain_intensity",
    "mean_p_formal",
    "mean_sn_formal",
    "mean_sn_river",
    "mean_sn_drain",
)

V23_HOUSEHOLD_COLUMNS = (
    "d_eff_selokan",
    "drain_source",
    "drain_target_river_segment_id",
    "catchment_source",
    "drain_slope_proxy",
)


def finite(value) -> float | None:
    if isinstance(value, bool) or type(value).__name__ == "bool_":
        return None
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def finite_or(value, default: float) -> float:
    """Return ``finite(value)``; hanya ``None``/non-finite yang memakai default."""
    parsed = finite(value)
    return float(default) if parsed is None else parsed


def fmt_num(value, digits: int = 1) -> str:
    val = finite(value)
    if val is None:
        return "N/A"
    return f"{val:,.{digits}f}"


def load_config_dict(path, default_path=None) -> dict:
    import yaml

    target = Path(path) if path is not None else Path(default_path or DEFAULT_CONFIG_PATH)
    try:
        with target.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as exc:
        logger.debug("Gagal membaca config %s: %s", target, exc)
        return {}
    return data if isinstance(data, dict) else {}


def normalize_tpb_weights(w1, w2, w3, config=None) -> dict:
    """Normalisasi bobot TPB ke jumlah 1.0; fallback config bila total <= 0."""
    cfg = config if isinstance(config, dict) else load_config_dict(None)
    defaults = cfg.get("tpb_weights", {}) if isinstance(cfg.get("tpb_weights"), dict) else {}

    def _default(key, fallback):
        val = finite(defaults.get(key))
        return max(0.0, val) if val is not None else fallback

    values = []
    for raw in (w1, w2, w3):
        val = finite(raw)
        values.append(max(0.0, val) if val is not None else 0.0)
    total = sum(values)
    if total <= 0.0:
        values = [
            _default("w1_attitude", 0.3),
            _default("w2_norm", 0.3),
            _default("w3_pbc", 0.4),
        ]
        total = sum(values)
        if total <= 0.0:
            values, total = [0.3, 0.3, 0.4], 1.0
    return {
        "w1_attitude": float(values[0] / total),
        "w2_norm": float(values[1] / total),
        "w3_pbc": float(values[2] / total),
    }


def _has_v23_columns(frame) -> bool:
    if frame is None or not hasattr(frame, "columns"):
        return False
    cols = set(str(c) for c in frame.columns)
    return "direct_river_waste_kg" in cols or "drain_source" in cols


def normalize_legacy_v15_tables(daily_df=None, events_df=None, summary=None):
    """Lengkapi kolom v2.3 untuk output v1.5; output v2.3 dibiarkan apa adanya.

    Mengembalikan ``(daily_df, events_df, summary)``. Tidak memutasi input.
    """
    daily_out = daily_df.copy() if isinstance(daily_df, pd.DataFrame) else daily_df
    events_out = events_df.copy() if isinstance(events_df, pd.DataFrame) else events_df
    summary_out = dict(summary) if isinstance(summary, dict) else summary

    if isinstance(daily_out, pd.DataFrame) and not daily_out.empty:
        if not _has_v23_columns(daily_out):
            legacy_to_river = (
                pd.to_numeric(daily_out.get("waste_to_river_kg"), errors="coerce").fillna(0.0)
                if "waste_to_river_kg" in daily_out.columns
                else pd.Series(0.0, index=daily_out.index)
            )
            defaults = {
                "direct_river_waste_kg": legacy_to_river,
                "indirect_washoff_kg": 0.0,
                "river_waste_total_kg": legacy_to_river,
                "waste_to_tps_official_kg": (
                    pd.to_numeric(daily_out.get("waste_to_tps_kg"), errors="coerce").fillna(0.0)
                    if "waste_to_tps_kg" in daily_out.columns
                    else 0.0
                ),
                "tps_overflow_added_kg": (
                    pd.to_numeric(daily_out.get("overflow_waste_kg"), errors="coerce").fillna(0.0)
                    if "overflow_waste_kg" in daily_out.columns
                    else 0.0
                ),
                "tps_overflow_pile_kg": 0.0,
                "tps_overflow_collected_kg": 0.0,
                "drain_disposed_kg": 0.0,
                "trapped_drain_stock_kg": 0.0,
                "trash_rack_captured_kg": 0.0,
                "burned_waste_kg": 0.0,
                "rain_intensity": 0.0,
                "mean_p_formal": (
                    pd.to_numeric(daily_out.get("mean_p_tps"), errors="coerce").fillna(0.0)
                    if "mean_p_tps" in daily_out.columns
                    else 0.0
                ),
                "mean_sn_formal": (
                    pd.to_numeric(daily_out.get("mean_sn"), errors="coerce").fillna(0.0)
                    if "mean_sn" in daily_out.columns
                    else 0.0
                ),
                "mean_sn_river": 0.0,
                "mean_sn_drain": 0.0,
            }
            for col, value in defaults.items():
                if col not in daily_out.columns:
                    daily_out[col] = value

    if isinstance(events_out, pd.DataFrame) and not events_out.empty:
        if "house_count" not in events_out.columns:
            if "weight" in events_out.columns:
                events_out["house_count"] = pd.to_numeric(
                    events_out["weight"], errors="coerce"
                ).fillna(1.0)
            else:
                events_out["house_count"] = 1.0
        if "action" in events_out.columns:
            events_out["action"] = (
                events_out["action"].astype(str).replace({"overflow": "tps_overflow"})
            )

    if isinstance(summary_out, dict):
        if "total_direct_river_waste_kg" not in summary_out:
            summary_out["total_direct_river_waste_kg"] = summary_out.get(
                "total_waste_to_river_kg", 0.0
            )
        for legacy_key, v23_key in (
            ("total_indirect_washoff_kg", 0.0),
            ("total_tps_overflow_added_kg", summary_out.get("total_overflow_waste_kg", 0.0)),
            ("total_tps_overflow_collected_kg", 0.0),
            ("total_tps_bin_collected_kg", summary_out.get("total_waste_to_tps_kg", 0.0)),
            ("total_drain_disposed_kg", 0.0),
            ("total_burned_waste_kg", 0.0),
            ("total_trash_rack_captured_kg", 0.0),
            ("mean_sn_formal", summary_out.get("mean_sn", 0.0)),
            ("mean_sn_river", 0.0),
            ("mean_sn_drain", 0.0),
            ("max_mass_balance_error_kg", 0.0),
        ):
            summary_out.setdefault(legacy_key, v23_key)
        summary_out.setdefault("mean_sn", summary_out.get("mean_sn_formal", 0.0))

    return daily_out, events_out, summary_out


def read_json_file(path) -> dict | None:
    try:
        with Path(path).open(encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError) as exc:
        logger.debug("Gagal membaca JSON %s: %s", path, exc)
        return None


def read_folder_metadata(in_dir) -> dict:
    """Gabungkan metadata run/spasial/eksperimen folder bila tersedia."""
    in_dir = Path(in_dir)
    merged: dict = {}
    for name in (
        "experiments_metadata.json",
        "run_metadata.json",
        "spatial_metadata.json",
    ):
        data = read_json_file(in_dir / name)
        if data:
            for key, value in data.items():
                merged.setdefault(key, value)
    return merged


def _parquet_columns(path: Path) -> set[str]:
    import pyarrow.parquet as pq

    return set(pq.read_schema(path).names)


def _infer_data_version_from_files(in_dir: Path) -> str | None:
    """Inferensi versi dari bukti kolom/berkas data aktual (bukan metadata/config)."""
    in_dir = Path(in_dir)
    has_v23_signal = False
    has_v15_signal = False

    hh_path = in_dir / "households_spatial.parquet"
    if hh_path.is_file():
        try:
            if any(col in _parquet_columns(hh_path) for col in V23_HOUSEHOLD_COLUMNS):
                has_v23_signal = True
        except Exception as exc:
            logger.warning("Gagal membaca skema %s: %s", hh_path, exc)

    for name in ("mc_daily.parquet", "sim_daily.parquet"):
        path = in_dir / name
        if not path.is_file():
            continue
        try:
            cols = _parquet_columns(path)
        except Exception as exc:
            logger.warning("Gagal membaca skema %s: %s", path, exc)
            continue
        if any(
            col in cols
            for col in (
                "direct_river_waste_kg",
                "direct_river_waste_kg_mean",
                "indirect_washoff_kg",
                "indirect_washoff_kg_mean",
                "rain_intensity",
                "drain_disposed_kg",
            )
        ):
            has_v23_signal = True
        elif "waste_to_river_kg" in cols or "waste_to_river_kg_mean" in cols:
            has_v15_signal = True

    summary_path = in_dir / "mc_summary.csv"
    if summary_path.is_file():
        try:
            summary = pd.read_csv(summary_path)
        except Exception as exc:
            logger.warning("Gagal membaca %s: %s", summary_path, exc)
        else:
            cols = set(summary.columns)
            if any(
                col in cols
                for col in (
                    "total_direct_river_waste_kg_mean",
                    "total_indirect_washoff_kg_mean",
                    "total_drain_disposed_kg_mean",
                )
            ):
                has_v23_signal = True
            if "scenario" in cols:
                scenarios = set(summary["scenario"].astype(str).str.upper())
                if scenarios & {"S4", "S5", "S6", "S7"}:
                    has_v23_signal = True
                elif scenarios:
                    has_v15_signal = True

    if has_v23_signal:
        return "v2.3"
    if has_v15_signal:
        return "v1.5"
    return None


def detect_model_version(in_dir, config=None) -> str:
    """Deteksi versi model folder (metadata, bukti data, lalu fallback config)."""
    in_dir = Path(in_dir)
    meta = read_folder_metadata(in_dir)
    meta_version = meta.get("model_version")
    if meta_version:
        return str(meta_version)
    data_version = _infer_data_version_from_files(in_dir)
    if data_version:
        return data_version
    cfg = config if isinstance(config, dict) else {}
    version = cfg.get("model_version")
    if version:
        return str(version)
    if isinstance(cfg.get("nested_softmax"), dict):
        return "v2.3"
    return "v1.5"


def detect_rain_mode(in_dir, config=None) -> str:
    meta = read_folder_metadata(in_dir)
    scenarios = meta.get("scenarios")
    if isinstance(scenarios, dict) and scenarios:
        modes = {
            str(v.get("rain_mode"))
            for v in scenarios.values()
            if isinstance(v, dict) and v.get("rain_mode") is not None
        }
        if len(modes) == 1:
            return next(iter(modes))
        if len(modes) > 1:
            return "mixed"
    cfg = config if isinstance(config, dict) else {}
    rain_cfg = cfg.get("rain") if isinstance(cfg.get("rain"), dict) else {}
    return str(cfg.get("rain_mode", rain_cfg.get("mode", "off")))


def collect_warning_banners(in_dir, config=None) -> list[str]:
    """Banner peringatan: TPS kapasitas tidak terbaca, drain proxy, metadata."""
    import geopandas as gpd

    in_dir = Path(in_dir)
    warnings: list[str] = []
    tps_path = in_dir / "tps.parquet"
    if tps_path.is_file():
        try:
            tps = gpd.read_parquet(tps_path)
            if "kapasitas_terbaca" in tps.columns:
                col = tps["kapasitas_terbaca"]
                if col.dtype == bool:
                    unread = int((~col.fillna(False)).sum())
                else:
                    unread = int((col.astype(str).str.lower() == "false").sum())
                if unread > 0:
                    warnings.append(
                        f"⚠️ {unread} TPS memiliki kapasitas tidak terbaca "
                        "(memakai default config; perlu validasi lapangan)."
                    )
        except Exception as exc:
            logger.warning("Gagal membaca kapasitas TPS dari %s: %s", tps_path, exc)
    hh_path = in_dir / "households_spatial.parquet"
    if hh_path.is_file():
        try:
            schema_names = _parquet_columns(hh_path)
            if "drain_source" in schema_names:
                drain_col = pd.read_parquet(hh_path, columns=["drain_source"])[
                    "drain_source"
                ]
                if len(drain_col) > 0:
                    proxy_share = float((drain_col.astype(str) == "proxy").mean())
                    if proxy_share > 0.0:
                        warnings.append(
                            f"ℹ️ {proxy_share * 100.0:.0f}% agen memakai drain proxy "
                            "(bukan konektivitas hidrolis nyata)."
                        )
        except Exception as exc:
            logger.warning(
                "Gagal membaca kolom drain_source dari %s: %s", hh_path, exc
            )
    meta_version = str(read_folder_metadata(in_dir).get("model_version", "") or "")
    data_version = _infer_data_version_from_files(in_dir)
    if meta_version and data_version and meta_version != data_version:
        warnings.append(
            f"ℹ️ Inkonsistensi folder: metadata mencatat versi {meta_version}, "
            f"tetapi kolom data aktual menunjukkan {data_version}."
        )
    cfg_version = ""
    if isinstance(config, dict):
        cfg_version = str(config.get("model_version", "") or "")
    if meta_version and cfg_version and meta_version != cfg_version:
        warnings.append(
            f"ℹ️ Metadata model_version folder ({meta_version}) berbeda dengan "
            f"config dashboard ({cfg_version})."
        )
    meta_rain = detect_rain_mode(in_dir, config)
    if meta_rain == "mixed":
        warnings.append(
            "ℹ️ Metadata rain_mode bervariasi antar skenario (campuran off/hujan)."
        )
    return warnings
