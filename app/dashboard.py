"""Dashboard Streamlit Fase 5: peta interaktif, grafik skenario, perbandingan pilot & upload.

Jalankan dari root proyek:
    .\\.venv\\Scripts\\streamlit.exe run app/dashboard.py
"""
from __future__ import annotations

import atexit
import copy
import hashlib
import json
import math
import shutil
import sys
import tempfile
import time
from pathlib import Path

# Bootstrap root repo agar `streamlit run app/dashboard.py` selalu bisa import `src.*`.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import folium  # noqa: E402
import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import osmnx as ox  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import rasterio  # noqa: E402
import streamlit as st  # noqa: E402
import yaml  # noqa: E402
from shapely.geometry import mapping  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from src.data_pipeline.pipeline import run_pipeline  # noqa: E402
from src.data_pipeline.schema import validate_layer  # noqa: E402
from src.experiments.run_experiments import run_experiments  # noqa: E402
from src.export.gis_exporter import (  # noqa: E402
    RISK_COLORS,
    build_bottleneck_map,
    build_recommended_tps,
    build_risk_map,
    compute_tps_isochrones,
    export_all_gis,
    load_bottleneck_frame,
)
from src.simulation.model import WasteSimulationModel  # noqa: E402
from src.simulation.run_sim import run_simulation  # noqa: E402
from src.simulation.scenarios import build_scenarios  # noqa: E402
from src.spatial.network_analysis import compute_spatial_distances  # noqa: E402
from src.spatial.run_spatial import run_spatial
from src.regions import DEFAULT_REGIONS_ROOT, read_region_metadata, split_aoi_by_region
from src.simulation.telemetry import ensure_events_coords  # noqa: E402

CONFIG_PATH = PROJECT_ROOT / "config" / "default_params.yaml"
DATA_DIR = PROJECT_ROOT / "data"
VALID_SCENARIOS = ("S0", "S1", "S2", "S3")
SCENARIO_LABELS = {
    "S0": "S0 — Baseline",
    "S1": "S1 — Tambah TPS",
    "S2": "S2 — Percepat Angkut",
    "S3": "S3 — Kombinasi + Edukasi",
}
ZONE_TYPES = ("dense", "residential")
MAX_RISK_POINTS = 3000
TOP_RISK_POINTS = 1000
LARGE_FOLDER_THRESHOLD = 5000
ISOCHRONE_COLORS = {50: "#1f77b4", 100: "#ff7f0e", 200: "#d62728"}


# --------------------------------------------------------------------------- utils
def load_config(path=CONFIG_PATH) -> dict:
    """Baca config default; return {} bila gagal/tidak ada."""
    try:
        with Path(path).open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _finite(value) -> float | None:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def fmt_num(value, digits: int = 1) -> str:
    val = _finite(value)
    if val is None:
        return "N/A"
    return f"{val:,.{digits}f}"


def _short_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def _file_sig(path) -> tuple[str, int, int] | None:
    try:
        p = Path(path)
        if not p.is_file():
            return None
        stat = p.stat()
        return (str(p.resolve()), int(stat.st_mtime_ns), int(stat.st_size))
    except OSError:
        return None


def _sig_parts(sig):
    if not sig:
        return None
    return (sig[0], sig[1], sig[2])


def folder_signature_token(in_dir) -> tuple:
    """Token cache berbasis (path, mtime_ns, size) untuk seluruh artefak penting."""
    in_dir = Path(in_dir)
    names = (
        "sim_households.parquet",
        "households_spatial.parquet",
        "tps.parquet",
        "recommended_tps.parquet",
        "river.parquet",
        "river_bottleneck.parquet",
        "sim_river_bottleneck.parquet",
        "mc_river_bottleneck.parquet",
        "mc_summary.csv",
        "mc_daily.parquet",
        "mc_runs.parquet",
        "sim_summary.json",
        "sim_daily.parquet",
        "sim_events.parquet",
        "sim_tps_daily.parquet",
        "sim_river_daily.parquet",
        "road_network.graphml",
        "run_metadata.json",
        "spatial_metadata.json",
        "experiments_metadata.json",
        "aoi_utm.geojson",
    )
    parts = [_file_sig(in_dir / name) for name in names]
    return (str(in_dir.resolve()) if in_dir.exists() else str(in_dir), tuple(parts))


# ----------------------------------------------------------------------- cache IO
@st.cache_data(show_spinner=False)
def _read_gdf_cached(path_str: str, mtime_ns: int, size: int):
    return gpd.read_parquet(path_str)


@st.cache_data(show_spinner=False)
def _read_csv_cached(path_str: str, mtime_ns: int, size: int):
    return pd.read_csv(path_str)


@st.cache_data(show_spinner=False)
def _read_json_cached(path_str: str, mtime_ns: int, size: int):
    with open(path_str, encoding="utf-8") as f:
        return json.load(f)


@st.cache_resource(show_spinner=False)
def _read_graph_cached(path_str: str, mtime_ns: int, size: int):
    return ox.io.load_graphml(path_str)


def load_gdf(path):
    sig = _file_sig(path)
    if sig is None:
        return None
    try:
        return _read_gdf_cached(*sig)
    except Exception:
        return None


def load_csv(path):
    sig = _file_sig(path)
    if sig is None:
        return None
    try:
        return _read_csv_cached(*sig)
    except Exception:
        return None


def load_json_file(path):
    sig = _file_sig(path)
    if sig is None:
        return None
    try:
        return _read_json_cached(*sig)
    except Exception:
        return None


def load_graph(path):
    sig = _file_sig(path)
    if sig is None:
        return None
    try:
        return _read_graph_cached(*sig)
    except Exception:
        return None


@st.cache_data(show_spinner=False)
def _risk_map_cached(in_dir_str: str, source_name: str, sig_tuple):
    data = _read_gdf_cached(*sig_tuple)
    return build_risk_map(data)


@st.cache_data(show_spinner=False)
def _recommended_map_cached(
    in_dir_str: str, scenario: str, tps_sig, rec_sig
):
    tps = _read_gdf_cached(*tps_sig) if tps_sig else None
    rec = _read_gdf_cached(*rec_sig) if rec_sig else None
    return build_recommended_tps(tps, rec, scenario=scenario)


@st.cache_data(show_spinner=False)
def _bottleneck_map_cached(in_dir_str: str, scenario: str, token: str):
    return load_bottleneck_frame(in_dir_str, scenario)


@st.cache_data(show_spinner=False)
def _isochrones_cached(
    in_dir_str: str,
    scenario: str,
    graph_sig,
    tps_sig,
    rec_sig,
    config_sig,
):
    graph = _read_graph_cached(*graph_sig) if graph_sig else None
    tps = _read_gdf_cached(*tps_sig) if tps_sig else None
    rec = _read_gdf_cached(*rec_sig) if rec_sig else None
    recommended_map = build_recommended_tps(tps, rec, scenario=scenario)
    if len(recommended_map) and "active_in_scenario" in recommended_map.columns:
        active = recommended_map[
            recommended_map["active_in_scenario"].astype(bool)
        ].copy()
    else:
        active = recommended_map.iloc[0:0].copy()
    config_path = config_sig[0] if config_sig else CONFIG_PATH
    return compute_tps_isochrones(graph, active, config_path=config_path)


# ------------------------------------------------------------------ data helpers
def folder_status(in_dir) -> dict:
    in_dir = Path(in_dir)
    meta = load_json_file(in_dir / "run_metadata.json")
    has_dem = meta.get("has_dem") if isinstance(meta, dict) else None
    return {
        "has_mc": (in_dir / "mc_summary.csv").is_file(),
        "has_sim": (in_dir / "sim_summary.json").is_file(),
        "has_dem": has_dem,
        "has_graph": (in_dir / "road_network.graphml").is_file(),
        "has_recommended": (in_dir / "recommended_tps.parquet").is_file(),
        "has_risk_sim": (in_dir / "sim_households.parquet").is_file(),
        "has_risk_proxy": (in_dir / "households_spatial.parquet").is_file(),
        "has_tps": (in_dir / "tps.parquet").is_file(),
        "has_mc_river": (in_dir / "mc_river_bottleneck.parquet").is_file(),
        "has_river_bottleneck": (in_dir / "river_bottleneck.parquet").is_file(),
    }


def discover_folders(extra_folders=None, repo_root=PROJECT_ROOT) -> list[dict]:
    """Daftar folder wilayah standar + folder upload sesi aktif."""
    repo_root = Path(repo_root)
    base_defs = [
        ("Kedaton (Pilot Dense)", repo_root / "data" / "processed_pilot_dense"),
        (
            "Jagabaya II (Pilot Residential)",
            repo_root / "data" / "processed_pilot_residential",
        ),
        ("Tanpa DEM (Fallback)", repo_root / "data" / "processed_tanpa_dem"),
        ("Bandar Lampung (Fase 1–2)", repo_root / "data" / "processed"),
    ]
    candidates: list[tuple[str, Path]] = list(base_defs)
    # Folder wilayah permanen (data/regions) yang memiliki metadata.
    regions_root = DEFAULT_REGIONS_ROOT
    if regions_root.is_dir():
        for sub in sorted(regions_root.iterdir()):
            if not sub.is_dir():
                continue
            if not (sub / "run_metadata.json").is_file():
                continue
            try:
                meta = read_region_metadata(sub)
            except Exception:
                continue
            if not meta.get("region_name"):
                continue
            label = f"{meta.get('display_name') or meta.get('region_name')} (Wilayah)"
            candidates.append((label, sub))
    for item in extra_folders or []:
        if isinstance(item, dict):
            label = str(item.get("label") or item.get("path"))
            path = Path(item.get("path"))
        else:
            path = Path(item)
            label = f"Upload: {path.name}"
        candidates.append((label, path))

    seen: set[str] = set()
    folders: list[dict] = []
    for label, path in candidates:
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        if key in seen or not path.is_dir():
            continue
        seen.add(key)
        status = folder_status(path)
        mc_badge = "MC ✓" if status["has_mc"] else "MC —"
        if status["has_dem"] is True:
            dem_badge = "DEM ✓"
        elif status["has_dem"] is False:
            dem_badge = "DEM —"
        else:
            dem_badge = "DEM ?"
        folders.append(
            {
                "label": f"{label}  ·  {mc_badge}  ·  {dem_badge}",
                "short_label": label,
                "path": str(path),
                "status": status,
            }
        )
    return folders


def risk_source_info(in_dir) -> tuple[str | None, str, str]:
    """Return (nama_file, label UI, jenis sumber) untuk risk map."""
    in_dir = Path(in_dir)
    if (in_dir / "sim_households.parquet").is_file():
        return (
            "sim_households.parquet",
            "Baseline Fase 3 (single-run, bukan per-skenario MC)",
            "simulation",
        )
    if (in_dir / "households_spatial.parquet").is_file():
        return (
            "households_spatial.parquet",
            "Proxy jarak Fase 2 (Fase 3 belum dijalankan)",
            "distance_proxy",
        )
    return None, "Risk map tidak tersedia", "none"


def load_risk_map(in_dir):
    source_name, label, _ = risk_source_info(in_dir)
    if source_name is None:
        return None, label
    sig = _file_sig(Path(in_dir) / source_name)
    if sig is None:
        return None, label
    try:
        return _risk_map_cached(str(in_dir), source_name, sig), label
    except Exception:
        return None, label


def has_nonfinite_distances(gdf) -> bool:
    if gdf is None or len(gdf) == 0:
        return False
    for col in ("d_eff_tps", "d_eff_sungai"):
        if col in gdf.columns:
            vals = pd.to_numeric(gdf[col], errors="coerce").to_numpy(dtype=float)
            if np.isinf(vals).any() or np.isnan(vals).any():
                return True
    return False


def load_recommended_map(in_dir, scenario: str):
    in_dir = Path(in_dir)
    tps_sig = _file_sig(in_dir / "tps.parquet")
    rec_sig = _file_sig(in_dir / "recommended_tps.parquet")
    try:
        return _recommended_map_cached(
            str(in_dir), scenario, _sig_parts(tps_sig), _sig_parts(rec_sig)
        )
    except Exception:
        return build_recommended_tps(None, None, scenario=scenario)


def load_bottleneck_map(in_dir, scenario: str):
    token = _short_hash(str(folder_signature_token(in_dir)))
    try:
        return _bottleneck_map_cached(str(in_dir), scenario, token)
    except Exception:
        return build_bottleneck_map(None, scenario)


def bottleneck_source_label(in_dir, scenario: str, result=None) -> str:
    in_dir = Path(in_dir)
    counts = None
    if result is not None:
        counts = len(result)
    if (in_dir / "mc_river_bottleneck.parquet").is_file():
        if counts == 0:
            return "Monte Carlo (tidak ada baris untuk skenario ini)"
        return "Monte Carlo (agregasi run)"
    if (in_dir / "sim_river_bottleneck.parquet").is_file():
        if counts == 0:
            return "Simulasi baseline Fase 3 (kosong)"
        return "Simulasi baseline Fase 3"
    if (in_dir / "river_bottleneck.parquet").is_file():
        if counts == 0:
            return "Kandidat bottleneck Fase 2 (kosong)"
        return "Kandidat bottleneck Fase 2"
    return "Tidak tersedia"


def load_isochrones(in_dir, scenario: str):
    in_dir = Path(in_dir)
    graph_sig = _file_sig(in_dir / "road_network.graphml")
    if graph_sig is None:
        return compute_tps_isochrones(None, None)
    tps_sig = _file_sig(in_dir / "tps.parquet")
    rec_sig = _file_sig(in_dir / "recommended_tps.parquet")
    config_sig = _file_sig(CONFIG_PATH)
    try:
        return _isochrones_cached(
            str(in_dir),
            scenario,
            _sig_parts(graph_sig),
            _sig_parts(tps_sig),
            _sig_parts(rec_sig),
            _sig_parts(config_sig),
        )
    except Exception:
        return compute_tps_isochrones(None, None)


# ------------------------------------------------------------------------ KPI/Chart
def compute_scenario_kpis(in_dir, scenario: str, config=None) -> dict:
    """KPI skenario sesuai aturan MC -> fallback single-run."""
    in_dir = Path(in_dir)
    result = {
        "scenario": scenario,
        "source": "none",
        "mc_available": False,
        "sim_available": False,
        "total_waste_kg": None,
        "total_waste_std": None,
        "waste_to_river_kg": None,
        "waste_to_river_std": None,
        "waste_to_river_ci95": None,
        "river_reduction_pct": None,
        "river_reduction_std": None,
        "river_reduction_ci95": None,
        "overflow_events": None,
        "overflow_std": None,
        "overflow_ci95": None,
        "n_runs": None,
    }
    summary_df = load_csv(in_dir / "mc_summary.csv")
    summary_row = None
    if summary_df is not None and not summary_df.empty and "scenario" in summary_df.columns:
        match = summary_df[
            summary_df["scenario"].astype(str).str.strip().str.upper()
            == str(scenario).upper()
        ]
        if not match.empty:
            summary_row = match.iloc[0]

    if summary_row is not None:
        result["mc_available"] = True
        result["source"] = "monte_carlo"
        result["n_runs"] = _finite(summary_row.get("n_runs"))
        result["waste_to_river_kg"] = _finite(
            summary_row.get("total_waste_to_river_kg_mean")
        )
        result["waste_to_river_std"] = _finite(
            summary_row.get("total_waste_to_river_kg_std")
        )
        result["waste_to_river_ci95"] = _finite(
            summary_row.get("total_waste_to_river_kg_ci95")
        )
        result["river_reduction_pct"] = _finite(
            summary_row.get("river_reduction_pct_mean")
        )
        result["river_reduction_std"] = _finite(
            summary_row.get("river_reduction_pct_std")
        )
        result["river_reduction_ci95"] = _finite(
            summary_row.get("river_reduction_pct_ci95")
        )
        result["overflow_events"] = _finite(
            summary_row.get("total_overflow_events_mean")
        )
        result["overflow_std"] = _finite(summary_row.get("total_overflow_events_std"))
        result["overflow_ci95"] = _finite(summary_row.get("total_overflow_events_ci95"))

        total_mean = None
        total_std = None
        runs_df = load_gdf_like_parquet(in_dir / "mc_runs.parquet")
        if runs_df is not None and len(runs_df) and "scenario" in runs_df.columns:
            runs_match = runs_df[
                runs_df["scenario"].astype(str).str.strip().str.upper()
                == str(scenario).upper()
            ]
            if len(runs_match) and "total_waste_generated_kg" in runs_match.columns:
                arr = pd.to_numeric(
                    runs_match["total_waste_generated_kg"], errors="coerce"
                ).to_numpy(dtype=float)
                finite = arr[np.isfinite(arr)]
                if len(finite):
                    total_mean = float(np.mean(finite))
                    total_std = (
                        float(np.std(finite, ddof=1)) if len(finite) > 1 else 0.0
                    )
        if total_mean is None:
            river = result["waste_to_river_kg"]
            tps = _finite(summary_row.get("total_waste_to_tps_kg_mean"))
            if river is not None and tps is not None:
                total_mean = river + tps
                stds = [
                    s
                    for s in (
                        result["waste_to_river_std"],
                        _finite(summary_row.get("total_waste_to_tps_kg_std")),
                    )
                    if s is not None
                ]
                if stds:
                    total_std = float(math.sqrt(sum(s * s for s in stds)))
        if total_mean is None:
            sim_summary = load_json_file(in_dir / "sim_summary.json")
            if isinstance(sim_summary, dict):
                total_mean = _finite(sim_summary.get("total_waste_generated_kg"))
        result["total_waste_kg"] = total_mean
        result["total_waste_std"] = total_std
        return result

    sim_summary = load_json_file(in_dir / "sim_summary.json")
    if isinstance(sim_summary, dict):
        result["sim_available"] = True
        result["source"] = "simulation"
        result["total_waste_kg"] = _finite(sim_summary.get("total_waste_generated_kg"))
        result["waste_to_river_kg"] = _finite(sim_summary.get("total_waste_to_river_kg"))
        result["overflow_events"] = _finite(sim_summary.get("total_overflow_events"))
        result["river_reduction_pct"] = None
    return result


def load_gdf_like_parquet(path):
    """Baca parquet non-spasial (mis. mc_runs.parquet) dengan cache yang sama."""
    path = Path(path)
    sig = _file_sig(path)
    if sig is None:
        return None
    try:
        return _read_gdf_cached(*sig)
    except Exception:
        try:
            return pd.read_parquet(path)
        except Exception:
            return None


def build_bar_figure(
    summary_df,
    metric_base: str,
    error_type: str = "std",
    title: str = "",
    y_label: str = "",
):
    """Grafik batang S0–S3 dengan error bar setengah lebar (std/ci95)."""
    fig = go.Figure()
    if summary_df is None or summary_df.empty or "scenario" not in summary_df.columns:
        fig.update_layout(title=title or "Data tidak tersedia", annotations=[dict(text="Data MC belum tersedia", showarrow=False)])
        return fig
    df = summary_df.copy()
    df["scenario"] = df["scenario"].astype(str).str.strip().str.upper()
    order = [s for s in VALID_SCENARIOS if s in set(df["scenario"])]
    extras = sorted(set(df["scenario"]) - set(order))
    order.extend(extras)
    df = df.set_index("scenario").reindex(order).reset_index()

    mean_col = f"{metric_base}_mean"
    err_type = "ci95" if str(error_type).lower() == "ci95" else "std"
    err_col = f"{metric_base}_{err_type}"
    if mean_col in df.columns:
        raw_means = pd.to_numeric(df[mean_col], errors="coerce").to_numpy(dtype=float)
        means = [float(v) if math.isfinite(v) else None for v in raw_means]
    else:
        means = [None] * len(df)
    if err_col in df.columns:
        raw_errs = pd.to_numeric(df[err_col], errors="coerce").to_numpy(dtype=float)
        errs = [abs(float(v)) if math.isfinite(v) else 0.0 for v in raw_errs]
    else:
        errs = [0.0] * len(df)

    colors = {
        "S0": "#7f7f7f",
        "S1": "#2ca02c",
        "S2": "#1f77b4",
        "S3": "#9467bd",
    }
    bar_colors = [colors.get(sc, "#ff7f0e") for sc in df["scenario"]]
    fig.add_trace(
        go.Bar(
            x=df["scenario"].tolist(),
            y=means,
            name=metric_base,
            marker_color=bar_colors,
            error_y=dict(type="data", array=errs, visible=True, thickness=1.5, width=6),
            text=[fmt_num(v, 2) for v in means],
            textposition="auto",
            hovertemplate="%{x}: %{y:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=title,
        xaxis_title="Skenario",
        yaxis_title=y_label,
        showlegend=False,
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig


def build_daily_figure(daily_df, selected_scenario: str | None = None):
    """Grafik garis harian mean ± std (MC) atau single-run."""
    fig = go.Figure()
    if daily_df is None or daily_df.empty or "day" not in daily_df.columns:
        fig.update_layout(title="Data harian tidak tersedia")
        return fig
    if "waste_to_river_kg_mean" in daily_df.columns:
        mean_col, std_col = "waste_to_river_kg_mean", "waste_to_river_kg_std"
    elif "waste_to_river_kg" in daily_df.columns:
        mean_col, std_col = "waste_to_river_kg", None
    else:
        fig.update_layout(title="Kolom metrik harian tidak ditemukan")
        return fig
    colors = {"S0": "#7f7f7f", "S1": "#2ca02c", "S2": "#1f77b4", "S3": "#9467bd"}
    df = daily_df.copy()
    if "scenario" in df.columns:
        df["scenario"] = df["scenario"].astype(str).str.strip().str.upper()
        groups = [(str(name), grp) for name, grp in df.groupby("scenario", sort=True)]
    else:
        groups = [(str(selected_scenario or "baseline"), df)]
    for name, grp in groups:
        grp = grp.sort_values("day")
        x = pd.to_numeric(grp["day"], errors="coerce").to_numpy(dtype=float)
        y = pd.to_numeric(grp[mean_col], errors="coerce").to_numpy(dtype=float)
        y_list = [float(v) if math.isfinite(v) else None for v in y]
        width = 3.2 if selected_scenario and name == str(selected_scenario).upper() else 1.8
        color = colors.get(name, "#ff7f0e")
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y_list,
                mode="lines",
                name=f"{name} (mean)",
                line=dict(color=color, width=width),
                hovertemplate="Hari %{x}: %{y:,.2f} kg<extra></extra>",
            )
        )
        if std_col and std_col in grp.columns:
            std = pd.to_numeric(grp[std_col], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            std = np.abs(std)
            upper = [
                (float(m) + float(s)) if math.isfinite(m) and math.isfinite(s) else None
                for m, s in zip(y, std)
            ]
            lower = [
                (float(m) - float(s)) if math.isfinite(m) and math.isfinite(s) else None
                for m, s in zip(y, std)
            ]
            fig.add_trace(
                go.Scatter(
                    x=x,
                    y=upper,
                    mode="lines",
                    line=dict(width=0),
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=x,
                    y=lower,
                    mode="lines",
                    line=dict(width=0),
                    fill="tonexty",
                    fillcolor=color,
                    opacity=0.12,
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
    fig.update_layout(
        title="Sampah Harian ke Sungai (kg)",
        xaxis_title="Hari",
        yaxis_title="kg / hari",
        legend=dict(orientation="h"),
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig


def build_region_comparison_frame(region_entries) -> pd.DataFrame:
    """Tabel perbandingan dinamis: metrik absolut + normalisasi per rumah."""
    rows: list[dict] = []
    for entry in region_entries or []:
        meta = entry.get("meta") or {}
        scale = None
        try:
            from src.regions import read_region_scale

            scale = read_region_scale(entry.get("path"))
        except Exception:
            scale = None
        households = None
        if isinstance(scale, dict):
            hh = scale.get("households")
            if hh is not None:
                try:
                    households = float(hh)
                except (TypeError, ValueError):
                    households = None
        s = entry.get("summary_df")
        if s is None or s.empty or "scenario" not in s.columns:
            continue
        for _, row in s.iterrows():
            label = entry.get("label", str(entry.get("path")))
            scenario = str(row.get("scenario", ""))
            river = _finite(row.get("total_waste_to_river_kg_mean"))
            ov = _finite(row.get("total_overflow_events_mean"))
            red = _finite(row.get("river_reduction_pct_mean"))
            row_out = {"label": label, "scenario": scenario}
            row_out["total_waste_to_river_kg_mean"] = river
            row_out["total_overflow_events_mean"] = ov
            row_out["river_reduction_pct_mean"] = red
            if households is not None and households > 0:
                row_out["river_per_household_kg"] = (
                    river / households if river is not None else None
                )
                row_out["overflow_per_100_hh"] = (
                    ov / (households / 100.0) if ov is not None else None
                )
            else:
                row_out["river_per_household_kg"] = None
                row_out["overflow_per_100_hh"] = None
            rows.append(row_out)
    cols = [
        "label",
        "scenario",
        "total_waste_to_river_kg_mean",
        "total_overflow_events_mean",
        "river_reduction_pct_mean",
        "river_per_household_kg",
        "overflow_per_100_hh",
    ]
    return pd.DataFrame(rows, columns=cols)


def build_comparison_figures(summary_dense, summary_resi):
    """Dua grafik perbandingan pilot: absolut (sungai & overflow) dan persen reduksi."""
    fig_abs = go.Figure()
    fig_pct = go.Figure()
    pilots = [
        ("Kedaton", summary_dense, "#1f77b4"),
        ("Jagabaya II", summary_resi, "#ff7f0e"),
    ]
    for label, df, color in pilots:
        if df is None or df.empty or "scenario" not in df.columns:
            continue
        cur = df.copy()
        cur["scenario"] = cur["scenario"].astype(str).str.strip().str.upper()
        cur = cur.set_index("scenario").reindex(list(VALID_SCENARIOS)).reset_index()
        vals = pd.to_numeric(
            cur.get("total_waste_to_river_kg_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        stds = pd.to_numeric(
            cur.get("total_waste_to_river_kg_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_abs.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in vals],
                name=f"{label} — sungai (kg)",
                marker_color=color,
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in stds],
                    visible=True,
                ),
            )
        )
        ov = pd.to_numeric(
            cur.get("total_overflow_events_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        ov_std = pd.to_numeric(
            cur.get("total_overflow_events_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_abs.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in ov],
                name=f"{label} — overflow",
                marker_color=color,
                marker_pattern_shape="/",
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in ov_std],
                    visible=True,
                ),
                visible="legendonly",
            )
        )
        red = pd.to_numeric(
            cur.get("river_reduction_pct_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        red_std = pd.to_numeric(
            cur.get("river_reduction_pct_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_pct.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in red],
                name=label,
                marker_color=color,
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in red_std],
                    visible=True,
                ),
            )
        )
    fig_abs.update_layout(
        title="Perbandingan Absolut: Sampah ke Sungai (kg) & Overflow",
        barmode="group",
        xaxis_title="Skenario",
        yaxis_title="Nilai",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    fig_pct.update_layout(
        title="Perbandingan Persentase: Reduksi Sampah ke Sungai (%)",
        barmode="group",
        xaxis_title="Skenario",
        yaxis_title="Reduksi (%)",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig_abs, fig_pct


def build_region_comparison_figures(region_entries) -> tuple:
    """Grafik perbandingan lintas wilayah (2+): absolut & persentase reduksi."""
    fig_abs = go.Figure()
    fig_pct = go.Figure()
    regions = [r for r in (region_entries or []) if isinstance(r, dict)]
    if not regions:
        return fig_abs, fig_pct
    for idx, entry in enumerate(regions):
        label = str(entry.get("label", f"Wilayah {idx + 1}"))
        df = entry.get("summary_df")
        if df is None or df.empty or "scenario" not in df.columns:
            continue
        color = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"][idx % 5]
        cur = df.copy()
        cur["scenario"] = cur["scenario"].astype(str).str.strip().str.upper()
        cur = cur.set_index("scenario").reindex(list(VALID_SCENARIOS)).reset_index()
        vals = pd.to_numeric(
            cur.get("total_waste_to_river_kg_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        stds = pd.to_numeric(
            cur.get("total_waste_to_river_kg_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_abs.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in vals],
                name=f"{label} — sungai (kg)",
                marker_color=color,
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in stds],
                    visible=True,
                ),
            )
        )
        ov = pd.to_numeric(
            cur.get("total_overflow_events_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        ov_std = pd.to_numeric(
            cur.get("total_overflow_events_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_abs.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in ov],
                name=f"{label} — overflow",
                marker_color=color,
                marker_pattern_shape="/",
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in ov_std],
                    visible=True,
                ),
                visible="legendonly",
            )
        )
        red = pd.to_numeric(
            cur.get("river_reduction_pct_mean", pd.Series(np.nan, index=cur.index)),
            errors="coerce",
        ).to_numpy(dtype=float)
        red_std = pd.to_numeric(
            cur.get("river_reduction_pct_std", pd.Series(0.0, index=cur.index)),
            errors="coerce",
        ).fillna(0.0).to_numpy(dtype=float)
        fig_pct.add_trace(
            go.Bar(
                x=cur["scenario"].tolist(),
                y=[float(v) if math.isfinite(v) else None for v in red],
                name=label,
                marker_color=color,
                error_y=dict(
                    type="data",
                    array=[abs(float(v)) if math.isfinite(v) else 0.0 for v in red_std],
                    visible=True,
                ),
            )
        )
    fig_abs.update_layout(
        title="Perbandingan Absolut: Sampah ke Sungai (kg) & Overflow",
        barmode="group",
        xaxis_title="Skenario",
        yaxis_title="Nilai",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    fig_pct.update_layout(
        title="Perbandingan Persentase: Reduksi Sampah ke Sungai (%)",
        barmode="group",
        xaxis_title="Skenario",
        yaxis_title="Reduksi (%)",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig_abs, fig_pct


# ------------------------------------------------------------------------ live sim
def normalize_tpb_weights(w1, w2, w3, config=None) -> dict:
    """Normalisasi bobot TPB ke jumlah 1.0; fallback config bila total <= 0."""
    cfg = config if isinstance(config, dict) else load_config()
    defaults = cfg.get("tpb_weights", {}) if isinstance(cfg.get("tpb_weights"), dict) else {}

    def _default(key, fallback):
        val = _finite(defaults.get(key))
        return max(0.0, val) if val is not None else fallback

    values = []
    for raw in (w1, w2, w3):
        val = _finite(raw)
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


def _detect_zone_type(in_dir) -> str:
    in_dir = Path(in_dir)
    aoi_path = in_dir / "aoi_utm.geojson"
    if aoi_path.is_file():
        try:
            aoi = gpd.read_file(aoi_path)
            if "zone_type" in aoi.columns:
                values = [
                    str(v).strip()
                    for v in aoi["zone_type"].dropna().tolist()
                    if str(v).strip()
                ]
                if values and values[0] in ZONE_TYPES:
                    return values[0]
        except Exception:
            pass
    return "dense"


def prepare_live_scenario(
    scenario_name: str,
    households_spatial: gpd.GeoDataFrame,
    tps: gpd.GeoDataFrame | None,
    river_bottleneck: gpd.GeoDataFrame | None,
    G,
    params: dict,
    zone_type: str = "dense",
    w1=0.3,
    w2=0.3,
    w3=0.4,
    beta=5.0,
    capacity_scale=1.0,
    pickup_interval_days=2,
    river_for_distance: gpd.GeoDataFrame | None = None,
):
    """Terapkan override live (bobot TPB, beta, kapasitas, jadwal) pada skenario dasar."""
    name = str(scenario_name).strip().upper()
    if name not in VALID_SCENARIOS:
        raise ValueError(f"scenario tidak dikenal: {scenario_name!r}")
    params_base = copy.deepcopy(params) if isinstance(params, dict) else {}
    sim_cfg = (
        params_base.get("simulation", {})
        if isinstance(params_base.get("simulation"), dict)
        else {}
    )
    spatial_cfg = (
        params_base.get("spatial", {})
        if isinstance(params_base.get("spatial"), dict)
        else {}
    )
    topo_cfg = (
        params_base.get("topography", {})
        if isinstance(params_base.get("topography"), dict)
        else {}
    )
    beta_val = _finite(beta)
    if beta_val is None:
        beta_val = _finite(topo_cfg.get("uphill_penalty_beta"))
    if beta_val is None:
        beta_val = 5.0
    beta_val = max(0.0, float(beta_val))
    isolated_factor = _finite(spatial_cfg.get("isolated_euclidean_factor"))
    if isolated_factor is None:
        isolated_factor = 1.3
    default_capacity = _finite(sim_cfg.get("default_tps_capacity_kg"))
    if default_capacity is None:
        default_capacity = 1000.0
    default_pickup = _finite(sim_cfg.get("default_pickup_interval_days"))
    if default_pickup is None:
        default_pickup = 2

    scale = _finite(capacity_scale)
    if scale is None or scale <= 0.0:
        scale = 1.0
    pickup_val = _finite(pickup_interval_days)
    if pickup_val is None:
        pickup_val = default_pickup
    pickup_val = max(1, int(round(float(pickup_val))))

    # Bangun skenario dasar (termasuk rekomendasi S1/S3 dan boost attitude S3).
    build_params = copy.deepcopy(params_base)
    topo_build = build_params.setdefault("topography", {})
    if isinstance(topo_build, dict):
        topo_build["uphill_penalty_beta"] = beta_val
    scenarios = build_scenarios(
        households_spatial.copy(),
        tps.copy() if tps is not None else None,
        river_bottleneck.copy() if river_bottleneck is not None else None,
        G,
        build_params,
        zone_type=zone_type,
    )
    spec = scenarios[name]

    tps_live = spec.tps.copy()
    if tps_live is not None and "capacity_kg" in tps_live.columns:
        cap = pd.to_numeric(tps_live["capacity_kg"], errors="coerce").fillna(
            default_capacity
        )
        tps_live["capacity_kg"] = (cap * scale).astype(float)
    else:
        tps_live["capacity_kg"] = pd.Series(
            [float(default_capacity) * scale] * len(tps_live),
            index=tps_live.index,
            dtype="float64",
        )
    tps_live["pickup_interval"] = pd.Series(
        [pickup_val] * len(tps_live), index=tps_live.index, dtype="int64"
    )

    weights = normalize_tpb_weights(w1, w2, w3, build_params)
    params_live = copy.deepcopy(spec.params)
    params_live["tpb_weights"] = dict(weights)
    topo_live = params_live.setdefault("topography", {})
    if not isinstance(topo_live, dict):
        topo_live = {}
        params_live["topography"] = topo_live
    topo_live["uphill_penalty_beta"] = beta_val

    households_live = spec.households_spatial.copy()
    river_dist = river_for_distance
    if river_dist is None:
        river_dist = spec.river_bottleneck
    if G is not None:
        households_live = compute_spatial_distances(
            households_live,
            tps_live,
            river_dist,
            G.copy(),
            beta=beta_val,
            isolated_factor=float(isolated_factor),
        )

    return {
        "name": name,
        "label": spec.label,
        "tps": tps_live,
        "households_spatial": households_live,
        "river_bottleneck": spec.river_bottleneck.copy(),
        "river_for_distance": river_dist,
        "params": params_live,
        "recommended_tps": spec.recommended_tps.copy()
        if spec.recommended_tps is not None
        else None,
        "tpb_weights": dict(weights),
        "beta": beta_val,
        "capacity_scale": float(scale),
        "pickup_interval_days": int(pickup_val),
        "isolated_factor": float(isolated_factor),
    }


def run_live_simulation(
    in_dir,
    scenario_name: str,
    w1=0.3,
    w2=0.3,
    w3=0.4,
    beta=5.0,
    capacity_scale=1.0,
    pickup_interval_days=2,
    days: int = 30,
    seed: int = 42,
    config_path=CONFIG_PATH,
) -> dict:
    """Jalankan 1 simulasi live di memori; tidak menulis file ke disk."""
    in_dir = Path(in_dir)
    cfg = load_config(config_path)
    households = gpd.read_parquet(in_dir / "households_spatial.parquet")
    tps = gpd.read_parquet(in_dir / "tps.parquet")
    river_bottleneck = gpd.read_parquet(in_dir / "river_bottleneck.parquet")
    river_path = in_dir / "river.parquet"
    river_for_distance = (
        gpd.read_parquet(river_path) if river_path.is_file() else river_bottleneck
    )
    G = load_graph(in_dir / "road_network.graphml")
    zone_type = _detect_zone_type(in_dir)
    prepared = prepare_live_scenario(
        scenario_name=scenario_name,
        households_spatial=households,
        tps=tps,
        river_bottleneck=river_bottleneck,
        G=G,
        params=cfg,
        zone_type=zone_type,
        w1=w1,
        w2=w2,
        w3=w3,
        beta=beta,
        capacity_scale=capacity_scale,
        pickup_interval_days=pickup_interval_days,
        river_for_distance=river_for_distance,
    )
    t0 = time.perf_counter()
    model = WasteSimulationModel(
        households_spatial=prepared["households_spatial"],
        tps=prepared["tps"],
        river_bottleneck=prepared["river_bottleneck"],
        params=prepared["params"],
        zone_type=zone_type,
        seed=int(seed),
    )
    model.run(int(days))
    summary = model.get_summary()
    daily = model.datacollector.get_model_vars_dataframe().reset_index(drop=True)
    duration_s = time.perf_counter() - t0
    households_live = prepared["households_spatial"]
    d_eff_mean = None
    if "d_eff_tps" in households_live.columns and len(households_live):
        arr = pd.to_numeric(households_live["d_eff_tps"], errors="coerce").to_numpy(dtype=float)
        finite = arr[np.isfinite(arr)]
        if len(finite):
            d_eff_mean = float(np.mean(finite))
    tps_live = prepared["tps"]
    cap_mean = None
    if "capacity_kg" in tps_live.columns and len(tps_live):
        vals = pd.to_numeric(tps_live["capacity_kg"], errors="coerce").dropna()
        if len(vals):
            cap_mean = float(vals.mean())
    events_frame = model.get_events_frame()
    tps_daily_frame = model.get_tps_daily_frame()
    river_daily_frame = model.get_river_daily_frame()
    return {
        "folder": str(in_dir),
        "scenario": str(scenario_name).upper(),
        "summary": summary,
        "daily": daily,
        "duration_s": round(duration_s, 4),
        "days": int(days),
        "seed": int(seed),
        "zone_type": zone_type,
        "events_frame": events_frame,
        "tps_daily_frame": tps_daily_frame,
        "river_daily_frame": river_daily_frame,
        "effective": {
            "tpb_weights": prepared["tpb_weights"],
            "uphill_penalty_beta": prepared["beta"],
            "capacity_scale": prepared["capacity_scale"],
            "pickup_interval_days": prepared["pickup_interval_days"],
            "tps_count": int(len(tps_live)),
            "households_count": int(len(households_live)),
            "tps_capacity_mean_kg": cap_mean,
            "d_eff_tps_mean_m": d_eff_mean,
        },
        "tps": tps_live,
        "params": prepared["params"],
    }


# ------------------------------------------------------------------ animation helpers
def load_simulation_telemetry(in_dir):
    """Baca frame telemetry (sim_events/sim_tps_daily/sim_river_daily) jika ada."""
    in_dir = Path(in_dir)
    events = None
    tps_daily = None
    river_daily = None
    events_path = in_dir / "sim_events.parquet"
    if events_path.is_file():
        try:
            events = pd.read_parquet(events_path)
            crs = None
            hh_path = in_dir / "households_spatial.parquet"
            if hh_path.is_file():
                hh = load_gdf(hh_path)
                if hh is not None:
                    crs = getattr(hh, "crs", None)
            events = ensure_events_coords(events, crs=crs)
        except Exception:
            events = None
    tps_path = in_dir / "sim_tps_daily.parquet"
    if tps_path.is_file():
        try:
            tps_daily = pd.read_parquet(tps_path)
        except Exception:
            tps_daily = None
    river_path = in_dir / "sim_river_daily.parquet"
    if river_path.is_file():
        try:
            river_daily = pd.read_parquet(river_path)
        except Exception:
            river_daily = None
    return events, tps_daily, river_daily


def run_representative_telemetry(in_dir, days: int = 1, seed: int = 42) -> tuple:
    """Jalankan 1 run representatif (seed 42) untuk folder tanpa frame telemetry."""
    import yaml

    from src.simulation.model import WasteSimulationModel

    in_dir = Path(in_dir)
    hh_path = in_dir / "households_spatial.parquet"
    tps_path = in_dir / "tps.parquet"
    river_path = in_dir / "river_bottleneck.parquet"
    if not (hh_path.is_file() and tps_path.is_file() and river_path.is_file()):
        return None, None, None
    households = load_gdf(hh_path)
    tps = load_gdf(tps_path)
    river = load_gdf(river_path)
    if households is None or tps is None or river is None:
        return None, None, None
    params = load_config(CONFIG_PATH)
    model = WasteSimulationModel(
        households_spatial=households,
        tps=tps,
        river_bottleneck=river,
        params=params,
        zone_type="dense",
        seed=int(seed),
    )
    model.run(int(days))
    return model.get_events_frame(), model.get_tps_daily_frame(), model.get_river_daily_frame()


def get_day_activity_figure(events_df, day: int):
    """Bar aktivitas (tps/river/overflow) untuk satu hari dari frame event."""
    import plotly.graph_objects as go

    fig = go.Figure()
    sub = events_df[events_df["day"] == int(day)]
    if sub is None or sub.empty:
        fig.update_layout(title=f"Hari {day}: tidak ada event")
        return fig
    actions = ["tps", "river", "overflow"]
    counts = {a: 0 for a in actions}
    for a in sub["action"].dropna().astype(str):
        if a in counts:
            counts[a] += 1
    fig.add_trace(
        go.Bar(x=actions, y=[counts[a] for a in actions], name="Event per action")
    )
    fig.update_layout(
        title=f"Day {day}: {len(sub)} event",
        xaxis_title="Aksi",
        yaxis_title="Jumlah event",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig


# ------------------------------------------------------------------------ map/folium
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
    except Exception:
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
        except Exception:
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


# --------------------------------------------------------------------- upload flow
def validate_region_name(region_name) -> str:
    value = str(region_name or "").strip()
    if not value:
        raise ValueError("region_name wajib diisi (tidak boleh kosong)")
    return value


def validate_zone_type(zone_type) -> str:
    value = str(zone_type or "").strip().lower()
    if value not in ZONE_TYPES:
        raise ValueError(
            f"zone_type tidak dikenal: {zone_type!r}; pilih 'dense' atau 'residential'"
        )
    return value


def _write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def _split_multi_region_workspace(
    aoi_bytes,
    aoi_filename,
    zone_type,
    dem_bytes=None,
    dem_filename=None,
    tps_bytes=None,
    tps_filename=None,
    work_dir=None,
) -> list[dict]:
    """PECah AOI multi-kelurahan menjadi workspace per wilayah."""
    parts = split_aoi_by_region(aoi_bytes)
    workspaces: list[dict] = []
    for part in parts:
        ws = prepare_upload_workspace(
            aoi_bytes=part["aoi_bytes"],
            aoi_filename=aoi_filename,
            region_name=part["region_name"],
            zone_type=zone_type,
            dem_bytes=dem_bytes,
            dem_filename=dem_filename,
            tps_bytes=tps_bytes,
            tps_filename=tps_filename,
            work_dir=work_dir,
        )
        ws["region_name"] = part["region_name"]
        workspaces.append(ws)
    return workspaces


def prepare_upload_workspace(
    aoi_bytes: bytes | None,
    aoi_filename: str | None,
    region_name: str,
    zone_type: str,
    dem_bytes: bytes | None = None,
    dem_filename: str | None = None,
    tps_bytes: bytes | None = None,
    tps_filename: str | None = None,
    work_dir=None,
) -> dict:
    """Validasi & tulis upload ke folder sementara unik yang terisolasi."""
    region = validate_region_name(region_name)
    zone = validate_zone_type(zone_type)
    if aoi_bytes is None or not aoi_bytes:
        raise ValueError("File AOI wajib diunggah")
    aoi_name = str(aoi_filename or "").lower()
    if not aoi_name.endswith((".geojson", ".json")):
        raise ValueError("AOI harus berupa file .geojson/.json")

    created = work_dir is None
    work = Path(work_dir) if work_dir is not None else Path(tempfile.mkdtemp(prefix="abm_upload_"))
    try:
        raw_dir = work / "raw"
        out_dir = work / "processed"
        input_dir = work / "input"
        for directory in (work, raw_dir, out_dir, input_dir):
            directory.mkdir(parents=True, exist_ok=True)

        aoi_path = input_dir / "aoi_upload.geojson"
        _write_bytes(aoi_path, aoi_bytes)
        try:
            aoi = gpd.read_file(aoi_path)
        except Exception as exc:
            raise ValueError(f"AOI tidak dapat dibaca sebagai GeoJSON: {exc}") from exc
        if aoi.crs is None:
            raise ValueError("AOI tidak punya CRS; sertakan CRS (mis. EPSG:4326)")
        if aoi.empty:
            raise ValueError("AOI kosong (tidak ada fitur)")
        aoi = aoi[aoi.geometry.notna() & ~aoi.geometry.is_empty].copy()
        if aoi.empty:
            raise ValueError("AOI tidak memiliki geometri valid")
        if not aoi.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).any():
            raise ValueError("AOI harus berisi geometri Polygon/MultiPolygon")
        region_col = None
        for col in ("region_name", "kelurahan", "nama_kelurahan", "name", "nama"):
            if col in aoi.columns:
                region_col = col
                break
        if region_col is not None:
            values = aoi[region_col].dropna().astype(str).str.strip()
            if values.nunique() > 1:
                return _split_multi_region_workspace(
                    aoi_bytes=aoi_bytes,
                    aoi_filename=aoi_filename,
                    zone_type=zone,
                    dem_bytes=dem_bytes,
                    dem_filename=dem_filename,
                    tps_bytes=tps_bytes,
                    tps_filename=tps_filename,
                    work_dir=work_dir,
                )
        aoi["region_name"] = region
        aoi["zone_type"] = zone
        try:
            validate_layer(aoi, "aoi")
        except ValueError as exc:
            raise ValueError(f"AOI tidak valid: {exc}") from exc
        try:
            aoi.to_file(aoi_path, driver="GeoJSON")
        except Exception as exc:
            raise ValueError(f"Gagal menulis AOI tervalidasi: {exc}") from exc

        dem_path = None
        if dem_bytes:
            if not str(dem_filename or "").lower().endswith((".tif", ".tiff")):
                raise ValueError("DEM harus berupa file .tif/.tiff")
            dem_path = input_dir / "dem_upload.tif"
            _write_bytes(dem_path, dem_bytes)
            try:
                with rasterio.open(dem_path) as src:
                    if src.crs is None:
                        raise ValueError("DEM tidak punya CRS")
                    if src.width < 1 or src.height < 1:
                        raise ValueError("DEM tidak memiliki piksel valid")
                    _ = src.read(1, masked=True)
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError(f"DEM tidak valid / gagal dibaca rasterio: {exc}") from exc

        tps_path = None
        if tps_bytes:
            if not str(tps_filename or "").lower().endswith((".geojson", ".json")):
                raise ValueError("TPS harus berupa file .geojson/.json")
            tps_path = raw_dir / "tps_points.geojson"
            _write_bytes(tps_path, tps_bytes)
            try:
                tps = gpd.read_file(tps_path)
            except Exception as exc:
                raise ValueError(f"File TPS tidak dapat dibaca: {exc}") from exc
            try:
                validate_layer(tps, "tps_points")
            except ValueError as exc:
                raise ValueError(f"Layer TPS tidak valid: {exc}") from exc

        return {
            "work_dir": str(work),
            "input_dir": str(input_dir),
            "raw_dir": str(raw_dir),
            "out_dir": str(out_dir),
            "aoi_path": str(aoi_path),
            "dem_path": str(dem_path) if dem_path is not None else None,
            "tps_path": str(tps_path) if tps_path is not None else None,
            "region_name": region,
            "zone_type": zone,
        }
    except Exception:
        if created:
            shutil.rmtree(work, ignore_errors=True)
        raise


def _guard_isolated_repo_path(path: Path) -> None:
    """Tolak penulisan ke folder output/raw repo (kecuali folder sementara luar)."""
    try:
        resolved = Path(path).resolve()
    except OSError:
        return
    data_root = (PROJECT_ROOT / "data").resolve()
    protected = [
        data_root / "processed",
        data_root / "processed_pilot_dense",
        data_root / "processed_pilot_residential",
        data_root / "processed_tanpa_dem",
        data_root / "raw",
    ]
    for target in protected:
        target_res = target.resolve()
        if resolved == target_res or target_res in resolved.parents:
            raise ValueError(
                f"Path upload tidak terisolasi: {resolved} berada di dalam {target_res}"
            )


def orchestrate_upload_pipeline(
    workspace: dict,
    n_runs: int = 30,
    days: int = 30,
    seed: int = 42,
    config_path=CONFIG_PATH,
    progress_callback=None,
    pipeline_runner=None,
    spatial_runner=None,
    simulation_runner=None,
    experiments_runner=None,
) -> dict:
    """Jalankan Fase 1 -> 2 -> 3 -> 4 pada folder sementara terisolasi."""
    if isinstance(workspace, list):
        merged = {
            "workspace": workspace,
            "out_dir": None,
            "raw_dir": None,
            "results": {},
            "logs": [],
        }
        for ws in workspace:
            res = orchestrate_upload_pipeline(
                ws,
                n_runs=n_runs,
                days=days,
                seed=seed,
                config_path=config_path,
                progress_callback=progress_callback,
            )
            for key in res.get("results", {}):
                merged["results"].setdefault(key, []).append(res["results"][key])
            merged["logs"].extend(res.get("logs", []))
            merged["out_dir"] = res["out_dir"]
            merged["raw_dir"] = res["raw_dir"]
        return merged
    if not isinstance(workspace, dict):
        raise ValueError("workspace harus dict hasil prepare_upload_workspace")
    validate_region_name(workspace.get("region_name"))
    validate_zone_type(workspace.get("zone_type"))
    n_runs = int(n_runs)
    days = int(days)
    seed = int(seed)
    if n_runs < 1:
        raise ValueError("n_runs harus >= 1")
    if days < 1:
        raise ValueError("days harus >= 1")
    raw_dir = Path(workspace["raw_dir"])
    out_dir = Path(workspace["out_dir"])
    work_dir = Path(workspace["work_dir"])
    aoi_path = Path(workspace["aoi_path"])
    dem_path = workspace.get("dem_path")
    _guard_isolated_repo_path(raw_dir)
    _guard_isolated_repo_path(out_dir)
    try:
        if work_dir.resolve() not in out_dir.resolve().parents and work_dir.resolve() != out_dir.resolve():
            raise ValueError("out_dir harus berada di dalam folder kerja sementara upload")
    except OSError:
        pass

    runner_pipeline = pipeline_runner or run_pipeline
    runner_spatial = spatial_runner or run_spatial
    runner_sim = simulation_runner or run_simulation
    runner_exp = experiments_runner or run_experiments
    logs: list[str] = []

    def emit(stage: str, message: str) -> None:
        line = f"[{stage}] {message}"
        logs.append(line)
        if progress_callback is not None:
            try:
                progress_callback(line)
            except Exception:
                pass

    results: dict = {}
    try:
        emit("Fase 1", f"Preprocessing AOI {aoi_path.name} (DEM: {'ada' if dem_path else 'tidak ada'})...")
        results["pipeline"] = runner_pipeline(
            aoi_path=str(aoi_path),
            dem_path=str(dem_path) if dem_path else None,
            raw_dir=str(raw_dir),
            out_dir=str(out_dir),
            config_path=str(config_path),
        )
        emit("Fase 1", "Selesai.")

        emit("Fase 2", "Menghitung jarak jaringan, klaster, dan kandidat bottleneck...")
        results["spatial"] = runner_spatial(
            in_dir=str(out_dir), config_path=str(config_path)
        )
        emit("Fase 2", "Selesai.")

        emit("Fase 3", f"Menjalankan simulasi baseline {days} hari (seed={seed})...")
        results["simulation"] = runner_sim(
            in_dir=str(out_dir),
            days=days,
            seed=seed,
            config_path=str(config_path),
        )
        emit("Fase 3", "Selesai.")

        emit(
            "Fase 4",
            f"Menjalankan Monte Carlo {n_runs} run x {days} hari (backend=sequential)...",
        )
        results["experiments"] = runner_exp(
            in_dir=str(out_dir),
            n_runs=n_runs,
            days=days,
            base_seed=seed,
            backend="sequential",
            n_jobs=1,
            config_path=str(config_path),
        )
        emit("Fase 4", "Selesai.")
    except Exception as exc:
        emit("ERROR", str(exc))
        raise

    return {
        "workspace": workspace,
        "out_dir": str(out_dir),
        "raw_dir": str(raw_dir),
        "results": results,
        "logs": logs,
    }


def _register_temp_cleanup(path_str: str) -> None:
    try:
        atexit.register(shutil.rmtree, path_str, ignore_errors=True)
    except Exception:
        pass


# ------------------------------------------------------------------------- UI/App
def _render_kpis(kpis: dict, scenario: str) -> None:
    st.markdown(f"**KPI Skenario {scenario}**")
    cols = st.columns(4)
    source = kpis.get("source")
    with cols[0]:
        caption = "Mean MC"
        if kpis.get("total_waste_std") is not None and source == "monte_carlo":
            caption = f"± {fmt_num(kpis['total_waste_std'], 1)}"
        st.metric("Total Sampah (kg)", fmt_num(kpis.get("total_waste_kg"), 1), help=caption)
    with cols[1]:
        cap = "kg"
        if kpis.get("waste_to_river_std") is not None:
            cap = f"± {fmt_num(kpis['waste_to_river_std'], 1)} kg (std)"
        st.metric("Sampah ke Sungai (kg)", fmt_num(kpis.get("waste_to_river_kg"), 1), help=cap)
    with cols[2]:
        red = kpis.get("river_reduction_pct")
        red_text = f"{fmt_num(red, 2)}%" if red is not None else "N/A"
        st.metric("% Reduksi vs S0", red_text)
    with cols[3]:
        st.metric("Overflow Events", fmt_num(kpis.get("overflow_events"), 1))
    if source == "monte_carlo":
        st.caption(
            f"Sumber KPI: Monte Carlo ({int(kpis['n_runs']) if kpis.get('n_runs') else '?'} run). "
            "Error bar memakai std/ci95 sebagai setengah lebar; % reduksi sudah dalam persen."
        )
    elif source == "simulation":
        st.caption(
            "Sumber KPI: simulasi baseline single-run Fase 3 (MC belum tersedia); "
            "% Reduksi = N/A."
        )
    else:
        st.caption("Sumber KPI: belum ada output simulasi/MC untuk folder ini.")


def _render_live_result(result: dict) -> None:
    st.markdown("**Hasil Simulasi Live (di memori, tidak ditulis ke disk)**")
    summary = result.get("summary", {})
    eff = result.get("effective", {})
    cols = st.columns(4)
    cols[0].metric("Total Sampah (kg)", fmt_num(summary.get("total_waste_generated_kg"), 1))
    cols[1].metric("Sampah ke Sungai (kg)", fmt_num(summary.get("total_waste_to_river_kg"), 1))
    cols[2].metric("Overflow Events", fmt_num(summary.get("total_overflow_events"), 1))
    daily_share = _finite(summary.get("river_disposal_share"))
    cols[3].metric(
        "Porsi ke Sungai",
        f"{fmt_num(daily_share * 100.0, 2)}%" if daily_share is not None else "N/A",
    )
    weights = eff.get("tpb_weights", {})
    st.caption(
        f"Folder: {result.get('folder')} · Skenario: {result.get('scenario')} · "
        f"bobot efektif: w1={fmt_num(weights.get('w1_attitude'), 3)}, "
        f"w2={fmt_num(weights.get('w2_norm'), 3)}, w3={fmt_num(weights.get('w3_pbc'), 3)} · "
        f"β={fmt_num(eff.get('uphill_penalty_beta'), 2)} · "
        f"skala kapasitas={fmt_num(eff.get('capacity_scale'), 2)} · "
        f"pickup={eff.get('pickup_interval_days')} hari · "
        f"d_eff_tps mean={fmt_num(eff.get('d_eff_tps_mean_m'), 2)} m"
    )


def _prepare_export_paths(in_dir: Path, scenario: str) -> dict:
    """Ekspor 4 layer ke folder temp sesi (tidak menimpa folder pilot)."""
    export_root = Path(
        st.session_state.setdefault(
            "export_root", tempfile.mkdtemp(prefix="abm_exports_")
        )
    )
    _register_temp_cleanup(str(export_root))
    folder_key = _short_hash(str(in_dir.resolve()))
    out_dir = export_root / folder_key / scenario
    return export_all_gis(
        in_dir=str(in_dir),
        out_dir=str(out_dir),
        scenario=scenario,
        config_path=str(CONFIG_PATH),
    )


def main() -> None:
    st.set_page_config(
        page_title="Simulasi Sampah Sungai & Optimasi TPS",
        page_icon="🗺️",
        layout="wide",
    )
    st.title("Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi TPS")
    st.caption(
        "Dashboard Fase 5 — ekspor GIS, analisis skenario Monte Carlo, perbandingan pilot, "
        "simulasi live, dan upload AOI/DEM terisolasi."
    )
    flash_success = st.session_state.pop("flash_success", None)
    if flash_success:
        st.success(flash_success)
    config = load_config(CONFIG_PATH)
    sim_cfg = config.get("simulation", {}) if isinstance(config.get("simulation"), dict) else {}
    topo_cfg = config.get("topography", {}) if isinstance(config.get("topography"), dict) else {}
    tpb_cfg = config.get("tpb_weights", {}) if isinstance(config.get("tpb_weights"), dict) else {}
    default_days = int(_finite(sim_cfg.get("simulation_days")) or 30)
    default_runs = int(_finite(sim_cfg.get("monte_carlo_runs")) or 30)
    default_beta = float(_finite(topo_cfg.get("uphill_penalty_beta")) or 5.0)
    default_pickup = int(_finite(sim_cfg.get("default_pickup_interval_days")) or 2)
    default_w1 = float(_finite(tpb_cfg.get("w1_attitude")) or 0.3)
    default_w2 = float(_finite(tpb_cfg.get("w2_norm")) or 0.3)
    default_w3 = float(_finite(tpb_cfg.get("w3_pbc")) or 0.4)

    # ---------------------------------------------------------------- sidebar
    uploaded_folders = st.session_state.setdefault("uploaded_folders", [])
    folders = discover_folders(uploaded_folders)
    if not folders:
        st.error("Tidak ada folder data yang ditemukan di data/processed*.")
        return
    folder_by_path = {str(Path(f["path"])): f for f in folders}
    paths = list(folder_by_path.keys())
    labels = {p: folder_by_path[p]["label"] for p in paths}

    pending = st.session_state.pop("pending_folder", None)
    if pending:
        try:
            pending_str = str(Path(pending))
        except Exception:
            pending_str = str(pending)
        if pending_str in folder_by_path:
            st.session_state["folder_select"] = pending_str
    if st.session_state.get("folder_select") not in folder_by_path:
        st.session_state["folder_select"] = paths[0]

    st.sidebar.header("Wilayah & Skenario")
    selected_path = st.sidebar.selectbox(
        "Folder wilayah",
        paths,
        format_func=lambda p: labels.get(p, p),
        key="folder_select",
    )
    in_dir = Path(selected_path)
    st.session_state["_selected_in_dir"] = str(in_dir)
    scenario = st.sidebar.selectbox(
        "Skenario peta & ekspor",
        list(VALID_SCENARIOS),
        format_func=lambda s: SCENARIO_LABELS.get(s, s),
        key="scenario_select",
    )
    status = folder_status(in_dir)

    st.sidebar.subheader("Layer Peta")
    show_risk = st.sidebar.checkbox("Risk Map (baseline)", value=True, key="layer_risk")
    show_tps_existing = st.sidebar.checkbox("TPS Eksisting", value=True, key="layer_tps_existing")
    show_tps_recommended = st.sidebar.checkbox(
        "TPS Rekomendasi", value=True, key="layer_tps_recommended"
    )
    show_bottleneck = st.sidebar.checkbox(
        "River Bottleneck", value=True, key="layer_bottleneck"
    )
    show_isochrones = st.sidebar.checkbox(
        "Isochrone 50/100/200 m", value=True, key="layer_isochrones"
    )

    st.sidebar.subheader("Simulasi Live")
    w1_raw = st.sidebar.slider("w1_attitude", 0.0, 1.0, default_w1, 0.05, key="live_w1")
    w2_raw = st.sidebar.slider("w2_norm", 0.0, 1.0, default_w2, 0.05, key="live_w2")
    w3_raw = st.sidebar.slider("w3_pbc", 0.0, 1.0, default_w3, 0.05, key="live_w3")
    eff_weights = normalize_tpb_weights(w1_raw, w2_raw, w3_raw, config)
    if (w1_raw + w2_raw + w3_raw) <= 0:
        st.sidebar.warning("Total bobot TPB <= 0 → memakai fallback bobot config.")
    st.sidebar.caption(
        f"Bobot efektif (dinormalisasi): w1={eff_weights['w1_attitude']:.3f}, "
        f"w2={eff_weights['w2_norm']:.3f}, w3={eff_weights['w3_pbc']:.3f} "
        f"(total={sum(eff_weights.values()):.2f})"
    )
    beta_live = st.sidebar.slider(
        "uphill_penalty_beta (β)",
        0.0,
        20.0,
        float(min(20.0, max(0.0, default_beta))),
        0.5,
        key="live_beta",
    )
    capacity_scale = st.sidebar.slider(
        "tps_capacity_scale", 0.25, 3.0, 1.0, 0.05, key="live_capacity_scale"
    )
    pickup_live = st.sidebar.slider(
        "pickup_interval_days", 1, 7, int(min(7, max(1, default_pickup))), 1, key="live_pickup"
    )
    days_live = st.sidebar.number_input(
        "Jumlah hari (live)", 1, 120, int(default_days), 1, key="live_days"
    )
    run_live_clicked = st.sidebar.button(
        "Jalankan Simulasi Ulang", key="run_live_button", type="primary"
    )
    if run_live_clicked:
        if not status.get("has_risk_proxy") and not status.get("has_risk_sim"):
            st.sidebar.error("Folder ini tidak memiliki households_spatial.parquet/sim_households.parquet.")
        elif not status.get("has_graph") or not status.get("has_tps"):
            st.sidebar.error("Folder ini belum memiliki road_network.graphml/tps.parquet untuk simulasi live.")
        else:
            try:
                hh_probe = load_gdf(in_dir / "households_spatial.parquet")
                if hh_probe is not None and len(hh_probe) > 10000:
                    st.sidebar.warning(
                        f"AOI besar ({len(hh_probe):,} agen): simulasi live dapat memakan waktu."
                    )
            except Exception:
                pass
            try:
                with st.sidebar.spinner("Menjalankan simulasi live (tidak menulis ke disk)..."):
                    live_result = run_live_simulation(
                        in_dir=in_dir,
                        scenario_name=scenario,
                        w1=w1_raw,
                        w2=w2_raw,
                        w3=w3_raw,
                        beta=beta_live,
                        capacity_scale=capacity_scale,
                        pickup_interval_days=pickup_live,
                        days=int(days_live),
                        seed=42,
                        config_path=CONFIG_PATH,
                    )
                st.session_state["live_result"] = live_result
                st.sidebar.success(
                    f"Live selesai ({scenario}): sungai="
                    f"{fmt_num(live_result['summary'].get('total_waste_to_river_kg'), 1)} kg"
                )
            except Exception as exc:
                st.sidebar.error(f"Simulasi live gagal: {exc}")

    # ------------------------------------------------------------------ tabs
    tab_map, tab_scenario, tab_compare, tab_upload = st.tabs(
        [
            "1 · Peta Interaktif",
            "2 · Analisis Skenario",
            "3 · Perbandingan Dinamis",
            "4 · Upload AOI/DEM & Unduh",
        ]
    )

    # Data bersama untuk tab peta & unduh
    risk_map, risk_label = load_risk_map(in_dir)
    recommended_map = load_recommended_map(in_dir, scenario)
    bottleneck_map = load_bottleneck_map(in_dir, scenario)
    isochrones_map = (
        load_isochrones(in_dir, scenario) if show_isochrones else None
    )
    bottleneck_source = bottleneck_source_label(in_dir, scenario, bottleneck_map)
    risk_source_name, _, risk_source_kind = risk_source_info(in_dir)

    # ---------------------------------------------------------- Tab 1: Peta
    with tab_map:
        st.subheader(f"Peta Interaktif — {scenario} ({SCENARIO_LABELS[scenario]})")
        badges = []
        if status.get("has_dem") is False:
            badges.append("⚠️ DEM tidak tersedia — bottleneck nonaktif (fallback medan datar)")
        elif status.get("has_dem") is True:
            badges.append("✅ DEM aktif")
        if not status.get("has_mc"):
            badges.append("ℹ️ MC belum tersedia — KPI memakai simulasi baseline")
        if badges:
            st.info(" · ".join(badges))

        # risk source data untuk peringatan inf
        risk_source_gdf = None
        if risk_source_name:
            risk_source_gdf = load_gdf(in_dir / risk_source_name)
        if has_nonfinite_distances(risk_source_gdf):
            st.warning(
                "Terdapat nilai jarak tak hingga (inf) pada data risiko. "
                "Nilai non-finite disanitasi menjadi null di GeoJSON ekspor."
            )

        kpis = compute_scenario_kpis(in_dir, scenario, config)
        _render_kpis(kpis, scenario)
        st.caption(
            f"Risk map: {risk_label} · Bottleneck: {bottleneck_source} · "
            f"TPS: {len(recommended_map)} baris (aktif sesuai skenario {scenario})"
        )

        live_result = st.session_state.get("live_result")
        if live_result:
            with st.expander("Hasil Simulasi Live", expanded=False):
                _render_live_result(live_result)

        # Animasi Level 1: aktivitas pembuangan per hari (event tps/river/overflow).
        st.subheader("Animasi Aktivitas Harian (Level 1)")
        live_result_anim = st.session_state.get("live_result")
        events_frame = None
        if live_result_anim is not None:
            events_frame = live_result_anim.get("events_frame")
        if events_frame is None:
            events_frame, _, _ = load_simulation_telemetry(in_dir)
        if events_frame is None or events_frame.empty:
            events_frame, _, _ = run_representative_telemetry(in_dir, days=1)
        if events_frame is not None and not events_frame.empty:
            days_avail = sorted(
                int(d) for d in pd.to_numeric(events_frame["day"], errors="coerce").dropna().tolist()
            )
            if days_avail:
                day_sel = st.selectbox("Pilih hari", days_avail, key="anim_day")
                fig_day = get_day_activity_figure(events_frame, int(day_sel))
                st.plotly_chart(fig_day, key="chart_anim_day")
            else:
                st.info("Frame event tersedia tetapi tidak ada baris.")
        else:
            st.info(
                "Frame event telemetry tidak tersedia; simulasi live (jika dijalankan) "
                "akan menampilkan aktivitas per hari."
            )

        fmap, meta = build_folium_map(
            risk_map=risk_map,
            recommended_map=recommended_map,
            bottleneck_map=bottleneck_map,
            isochrones=isochrones_map,
            scenario=scenario,
            show_risk=show_risk,
            show_tps_existing=show_tps_existing,
            show_tps_recommended=show_tps_recommended,
            show_bottleneck=show_bottleneck,
            show_isochrones=show_isochrones and isochrones_map is not None,
        )
        if meta["risk_total"] > MAX_RISK_POINTS:
            st.warning(
                f"Risk map berisi {meta['risk_total']:,} titik (> {MAX_RISK_POINTS:,}). "
                f"Ditampilkan {meta['risk_shown']:,} titik: {TOP_RISK_POINTS:,} risiko tertinggi "
                "+ sampel acak deterministik (seed 42). File ekspor tetap memuat seluruh data."
            )
        elif meta["risk_total"] == 0:
            st.info("Risk map kosong/tidak tersedia untuk folder ini.")
        if meta["bottleneck"] == 0:
            st.info(f"Layer bottleneck kosong untuk skenario {scenario}.")
        if show_isochrones and meta["isochrones"] == 0:
            st.info("Layer isochrone kosong (TPS/graf belum tersedia).")

        legend = (
            "<div style='font-size:0.85rem; line-height:1.5'>"
            "<b>Legenda:</b> "
            + " ".join(
                f"<span style='color:{RISK_COLORS[level]}'>■</span> {level}"
                for level in ("Low", "Medium", "High", "Critical")
            )
            + " &nbsp;|&nbsp; <span style='color:#2ca02c'>★</span> TPS rekomendasi (aktif) "
            "<span style='color:#808080'>★</span> referensi nonaktif "
            "&nbsp;|&nbsp; <span style='color:#1f77b4'>■</span> TPS eksisting "
            "&nbsp;|&nbsp; isochrone: <span style='color:#1f77b4'>50 m</span> "
            "<span style='color:#ff7f0e'>100 m</span> "
            "<span style='color:#d62728'>200 m</span>"
            "</div>"
        )
        st.markdown(legend, unsafe_allow_html=True)
        st_folium(
            fmap,
            key="peta_utama",
            height=560,
            returned_objects=[],
            use_container_width=True,
        )

    # -------------------------------------------------- Tab 2: Analisis skenario
    with tab_scenario:
        st.subheader("Analisis Skenario S0–S3")
        summary_df = load_csv(in_dir / "mc_summary.csv")
        daily_mc = load_gdf_like_parquet(in_dir / "mc_daily.parquet")
        if summary_df is not None and not summary_df.empty and "scenario" in summary_df.columns:
            exp_meta = load_json_file(in_dir / "experiments_metadata.json")
            n_runs_text = (
                f" ({exp_meta.get('n_runs')} run × {exp_meta.get('days')} hari)"
                if isinstance(exp_meta, dict)
                else ""
            )
            st.caption(
                f"Monte Carlo tersedia{n_runs_text}. Error bar memakai std/ci95 sebagai "
                "setengah lebar; `river_reduction_pct` sudah dalam persen."
            )
            error_choice = st.radio(
                "Metrik error bar",
                ["std", "ci95"],
                horizontal=True,
                key="error_bar_choice",
            )
            st.plotly_chart(
                build_bar_figure(
                    summary_df,
                    "total_waste_to_river_kg",
                    error_choice,
                    title="Sampah ke Sungai per Skenario (kg)",
                    y_label="kg",
                ),
                key="chart_river_bar",
            )
            st.plotly_chart(
                build_bar_figure(
                    summary_df,
                    "river_reduction_pct",
                    error_choice,
                    title="Reduksi Sampah ke Sungai vs S0 (%)",
                    y_label="%",
                ),
                key="chart_reduction_bar",
            )
            st.markdown("**Tabel ringkas `mc_summary.csv`**")
            display_cols = [
                c
                for c in (
                    "scenario",
                    "n_runs",
                    "total_waste_to_river_kg_mean",
                    "total_waste_to_river_kg_std",
                    "river_reduction_pct_mean",
                    "river_reduction_pct_std",
                    "total_overflow_events_mean",
                    "total_overflow_events_std",
                    "mean_p_tps_mean",
                )
                if c in summary_df.columns
            ]
            st.dataframe(summary_df[display_cols], width="stretch", hide_index=True)
            if daily_mc is not None and not daily_mc.empty:
                st.plotly_chart(
                    build_daily_figure(daily_mc, selected_scenario=scenario),
                    key="chart_daily_mc",
                )
            else:
                st.info("`mc_daily.parquet` tidak tersedia.")
        else:
            st.info(
                "MC belum tersedia untuk folder ini. Menampilkan fallback simulasi "
                "baseline single-run bila ada."
            )
            sim_summary = load_json_file(in_dir / "sim_summary.json")
            if isinstance(sim_summary, dict):
                cols = st.columns(4)
                cols[0].metric(
                    "Total Sampah (kg)",
                    fmt_num(sim_summary.get("total_waste_generated_kg"), 1),
                )
                cols[1].metric(
                    "Sampah ke Sungai (kg)",
                    fmt_num(sim_summary.get("total_waste_to_river_kg"), 1),
                )
                cols[2].metric(
                    "Overflow Events",
                    fmt_num(sim_summary.get("total_overflow_events"), 1),
                )
                share = _finite(sim_summary.get("river_disposal_share"))
                cols[3].metric(
                    "Porsi ke Sungai",
                    f"{fmt_num(share * 100.0, 2)}%" if share is not None else "N/A",
                )
                st.caption(
                    f"Simulasi baseline: {sim_summary.get('days')} hari, "
                    f"{sim_summary.get('households')} agen, {sim_summary.get('tps_count')} TPS. "
                    "% Reduksi = N/A."
                )
                sim_daily = load_gdf_like_parquet(in_dir / "sim_daily.parquet")
                if sim_daily is not None and not sim_daily.empty:
                    st.plotly_chart(
                        build_daily_figure(sim_daily, selected_scenario=scenario),
                        key="chart_daily_sim",
                    )
            else:
                st.warning(
                    "Belum ada output simulasi/MC di folder ini (hanya Fase 1–2)."
                )

    # ---------------------------------------------- Tab 3: Perbandingan dinamis
    with tab_compare:
        st.subheader("Perbandingan Dinamis Wilayah (2+ wilayah)")
        region_entries: list[dict] = []
        meta_keys = ("days", "n_runs", "base_seed", "zone_type")
        meta_values: dict[str, tuple] = {}
        for f in discover_folders():
            try:
                meta = read_region_metadata(f["path"])
            except Exception:
                continue
            if not meta or not meta.get("region_name"):
                continue
            s = load_csv(Path(f["path"]) / "mc_summary.csv")
            if s is None or s.empty or "scenario" not in s.columns:
                continue
            key = str(meta.get("region_name"))
            meta_values.setdefault(key, tuple(meta.get(k) for k in meta_keys))
            region_entries.append(
                {
                    "label": str(meta.get("display_name") or meta.get("region_name")),
                    "summary_df": s,
                    "meta": meta,
                    "path": Path(f["path"]),
                }
            )
        if len(region_entries) >= 2:
            warnings = []
            for key, values in meta_values.items():
                for other_key, other in meta_values.items():
                    if other_key <= key:
                        continue
                    if values != other:
                        warnings.append(
                            f"Wilayah {key!r} dan {other_key!r} berbeda pada "
                            f"{', '.join(meta_keys)}: {values} vs {other}"
                        )
            if warnings:
                st.warning("Metadata berbeda antar wilayah:\n" + "\n".join(warnings))
        if len(region_entries) < 2:
            st.info(
                "Perbandingan dinamis memerlukan minimal 2 wilayah dengan `mc_summary.csv`."
            )
        else:
            for entry in region_entries:
                st.caption(
                    f"{entry['label']}: {len(entry['summary_df'])} skenario "
                    f"(days={entry['meta'].get('days')}, n_runs={entry['meta'].get('n_runs')}, "
                    f"zone_type={entry['meta'].get('zone_type')})"
                )
            comparison_df = build_region_comparison_frame(region_entries)
            if not comparison_df.empty:
                st.markdown("**Tabel perbandingan dinamis (dengan normalisasi per rumah)**")
                st.dataframe(comparison_df, width="stretch", hide_index=True)
            fig_abs, fig_pct = build_region_comparison_figures(region_entries)
            st.plotly_chart(fig_abs, key="chart_compare_abs")
            st.plotly_chart(fig_pct, key="chart_compare_pct")
            st.caption(
                "Catatan: metrik dihitung per wilayah (skala & baseline masing-masing); "
                "persentase reduksi dihitung terhadap baseline S0 masing-masing wilayah."
            )
        if not region_entries:
            st.info(
                "Tidak ada wilayah dengan `mc_summary.csv` untuk perbandingan dinamis."
            )

    # --------------------------------------------- Tab 4: Upload & unduh
    with tab_upload:
        st.subheader("Upload AOI / DEM Baru (folder sementara terisolasi)")
        st.caption(
            "Semua artefak upload diproses di folder sementara unik (bukan di data/processed* repo). "
            "AOI wajib memiliki atribut region_name & zone_type; isi form di bawah bila perlu."
        )
        with st.form("upload_form", clear_on_submit=False):
            aoi_file = st.file_uploader(
                "AOI (.geojson, wajib)", type=["geojson", "json"], key="upload_aoi"
            )
            dem_file = st.file_uploader(
                "DEM (.tif, opsional)", type=["tif", "tiff"], key="upload_dem"
            )
            tps_file = st.file_uploader(
                "TPS points (.geojson, opsional)", type=["geojson", "json"], key="upload_tps"
            )
            col_form1, col_form2 = st.columns(2)
            with col_form1:
                region_name = st.text_input("region_name", value="", key="upload_region_name")
                zone_type = st.selectbox(
                    "zone_type", list(ZONE_TYPES), index=0, key="upload_zone_type"
                )
            with col_form2:
                upload_runs = st.number_input(
                    "n_runs Monte Carlo", 1, 100, int(min(100, default_runs)), 1, key="upload_runs"
                )
                upload_days = st.number_input(
                    "days", 1, 120, int(default_days), 1, key="upload_days"
                )
                upload_seed = st.number_input(
                    "seed", 0, 100000, 42, 1, key="upload_seed"
                )
            upload_submitted = st.form_submit_button("Jalankan Pipeline Fase 1→4")

        if upload_submitted:
            if aoi_file is None:
                st.error("AOI wajib diunggah (file .geojson).")
            else:
                status_box = st.status(
                    "Menyiapkan workspace upload terisolasi...", expanded=True
                )
                work_dir_str = None
                try:
                    workspace = prepare_upload_workspace(
                        aoi_bytes=aoi_file.getvalue(),
                        aoi_filename=aoi_file.name,
                        region_name=region_name,
                        zone_type=zone_type,
                        dem_bytes=dem_file.getvalue() if dem_file is not None else None,
                        dem_filename=dem_file.name if dem_file is not None else None,
                        tps_bytes=tps_file.getvalue() if tps_file is not None else None,
                        tps_filename=tps_file.name if tps_file is not None else None,
                    )
                    work_dir_str = workspace["work_dir"]
                    _register_temp_cleanup(work_dir_str)
                    status_box.write(f"Workspace: `{work_dir_str}`")

                    def _progress(line: str):
                        status_box.write(line)

                    orchestration = orchestrate_upload_pipeline(
                        workspace,
                        n_runs=int(upload_runs),
                        days=int(upload_days),
                        seed=int(upload_seed),
                        config_path=CONFIG_PATH,
                        progress_callback=_progress,
                    )
                    out_dir_str = orchestration["out_dir"]
                    label_base = f"Upload: {workspace['region_name']} ({workspace['zone_type']})"
                    existing_labels = {
                        item.get("label") for item in st.session_state.get("uploaded_folders", [])
                    }
                    label = label_base
                    suffix = 2
                    while label in existing_labels:
                        label = f"{label_base} #{suffix}"
                        suffix += 1
                    st.session_state.setdefault("uploaded_folders", []).append(
                        {
                            "label": label,
                            "path": out_dir_str,
                            "work_dir": work_dir_str,
                            "region_name": workspace["region_name"],
                            "zone_type": workspace["zone_type"],
                            "n_runs": int(upload_runs),
                            "days": int(upload_days),
                            "seed": int(upload_seed),
                        }
                    )
                    status_box.update(
                        label="Pipeline Fase 1→4 selesai.", state="complete", expanded=False
                    )
                    st.session_state["flash_success"] = (
                        f"Upload selesai dan terisolasi di `{out_dir_str}`. "
                        "Folder upload dipilih otomatis."
                    )
                    st.session_state["pending_folder"] = out_dir_str
                    st.session_state["cache_epoch"] = int(
                        st.session_state.get("cache_epoch", 0)
                    ) + 1
                    st.session_state.pop("live_result", None)
                    st.session_state.pop("export_cache", None)
                    st.cache_data.clear()
                    st.cache_resource.clear()
                    st.rerun()
                except Exception as exc:
                    status_box.update(label="Pipeline upload gagal.", state="error")
                    st.error(f"Gagal memproses upload: {exc}")
                    if work_dir_str:
                        # Pertahankan log sementara di UI; folder tetap dibersihkan saat proses keluar.
                        st.caption(f"Workspace sementara: {work_dir_str}")

        if st.session_state.get("uploaded_folders"):
            with st.expander("Daftar folder upload sesi ini", expanded=False):
                for item in st.session_state["uploaded_folders"]:
                    st.write(
                        f"- **{item.get('label')}** → `{item.get('path')}` "
                        f"(region={item.get('region_name')}, zone={item.get('zone_type')}, "
                        f"{item.get('n_runs')} run × {item.get('days')} hari)"
                    )

        st.divider()
        st.subheader("Unduh Hasil Ekspor & Monte Carlo")
        st.caption(
            f"Folder aktif: `{in_dir}` · Skenario aktif: **{scenario}**. "
            "File ekspor GeoJSON dibuat di folder sementara sesi, bukan di folder pilot."
        )
        risk_count = len(risk_map) if risk_map is not None else 0
        if risk_count == 0:
            risk_gdf_probe = load_gdf(in_dir / "households_spatial.parquet")
            risk_count = len(risk_gdf_probe) if risk_gdf_probe is not None else 0
        is_large_folder = risk_count > LARGE_FOLDER_THRESHOLD
        token = folder_signature_token(in_dir)
        epoch = int(st.session_state.get("cache_epoch", 0))
        export_key = f"{str(in_dir)}|{scenario}|{epoch}|{_short_hash(repr(token))}"
        export_cache = st.session_state.setdefault("export_cache", {})
        cached = export_cache.get(export_key)
        cached_valid = (
            isinstance(cached, dict)
            and all(Path(p).is_file() for p in cached.values())
        )
        preparation_error = None
        if not cached_valid and not is_large_folder:
            try:
                with st.spinner("Menyiapkan 4 layer GeoJSON untuk skenario terpilih..."):
                    cached = _prepare_export_paths(in_dir, scenario)
                export_cache[export_key] = cached
                cached_valid = isinstance(cached, dict) and all(
                    Path(p).is_file() for p in cached.values()
                )
            except Exception as exc:
                preparation_error = str(exc)
                cached = None
        if preparation_error:
            st.error(f"Persiapan ekspor gagal: {preparation_error}")
        if is_large_folder and not cached_valid:
            st.info(
                f"Folder ini cukup besar ({risk_count:,} titik risiko). "
                "Ekspor GeoJSON dapat memakan waktu; klik tombol untuk menyiapkan file."
            )
            if st.button("Siapkan File Ekspor (4 GeoJSON)", key="prepare_export_button"):
                try:
                    with st.spinner("Mengekspor 4 layer GeoJSON..."):
                        cached = _prepare_export_paths(in_dir, scenario)
                    export_cache[export_key] = cached
                    cached_valid = True
                except Exception as exc:
                    st.error(f"Ekspor gagal: {exc}")
                    cached = None

        if cached_valid and cached:
            layer_names = {
                "risk_map": "risk_map.geojson",
                "recommended_tps": "recommended_tps.geojson",
                "bottleneck_map": "bottleneck_map.geojson",
                "isochrones": "isochrones.geojson",
            }
            key_tag = _short_hash(export_key)
            dl_cols = st.columns(2)
            for idx, (layer, filename) in enumerate(layer_names.items()):
                path = Path(cached[layer])
                if not path.is_file():
                    continue
                dl_cols[idx % 2].download_button(
                    f"⬇ {filename}",
                    data=path.read_bytes(),
                    file_name=filename,
                    mime="application/geo+json",
                    key=f"download_{layer}_{scenario}_{key_tag}",
                    width="stretch",
                )
            st.caption(
                f"Ekspor memakai skenario {scenario}: bottleneck & isochrone mengikuti skenario; "
                "risk_map adalah baseline single-run."
            )
        else:
            st.caption("File GeoJSON akan tersedia setelah ekspor disiapkan/di-cache.")

        mc_path = in_dir / "mc_summary.csv"
        if mc_path.is_file():
            st.download_button(
                "⬇ mc_summary.csv",
                data=mc_path.read_bytes(),
                file_name="mc_summary.csv",
                mime="text/csv",
                key=f"download_mc_summary_{_short_hash(str(in_dir))}_{epoch}",
                width="stretch",
            )
        else:
            st.download_button(
                "⬇ mc_summary.csv (MC belum tersedia)",
                data=b"",
                file_name="mc_summary.csv",
                mime="text/csv",
                disabled=True,
                key=f"download_mc_summary_disabled_{_short_hash(str(in_dir))}_{epoch}",
                width="stretch",
                help="Jalankan Fase 4 / upload AOI baru untuk menghasilkan output Monte Carlo.",
            )


if __name__ == "__main__":
    main()
