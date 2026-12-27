"""Sidebar dashboard terkelompok (wilayah, layer, simulasi live, parameter v2.3)."""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from app.ui.adapters import (
    detect_model_version,
    finite_or,
    normalize_tpb_weights,
)

LEGACY_SCENARIOS = ("S0", "S1", "S2", "S3")
V23_SCENARIOS = ("S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7")
SCENARIO_LABELS = {
    "S0": "S0 — Baseline",
    "S1": "S1 — Tambah TPS",
    "S2": "S2 — Percepat Angkut",
    "S3": "S3 — Kombinasi + Edukasi",
    "S4": "S4 — Perluasan Gerobak",
    "S5": "S5 — Baseline + Hujan",
    "S6": "S6 — Hujan + Trash Rack",
    "S7": "S7 — Gerobak + Trash Rack + Hujan",
}
RAIN_MODES = ("off", "stochastic", "constant")


def scenario_options_for(in_dir, config=None) -> tuple[str, ...]:
    version = detect_model_version(in_dir, config)
    return V23_SCENARIOS if version == "v2.3" else LEGACY_SCENARIOS


def _default_folder_path(paths: list[str]) -> str:
    """Prefer folder pilot v2.3 sebagai default dashboard."""
    for path in paths:
        if "_v2.3" in Path(path).name:
            return path
    return paths[0] if paths else ""


def render_sidebar(
    folders: list[dict],
    config: dict,
    status_by_path: dict[str, dict] | None = None,
    default_days: int = 30,
    default_runs: int = 30,
    config_for_folder=None,
) -> dict:
    """Render seluruh kontrol sidebar dan kembalikan kamus nilai kontrol."""
    st.sidebar.header("Wilayah & Skenario")
    folder_by_path = {str(Path(f["path"])): f for f in folders}
    paths = list(folder_by_path.keys())
    labels = {p: folder_by_path[p]["label"] for p in paths}

    if st.session_state.get("folder_select") not in folder_by_path:
        st.session_state["folder_select"] = _default_folder_path(paths)
    selected_path = st.sidebar.selectbox(
        "Folder wilayah",
        paths,
        format_func=lambda p: labels.get(p, p),
        key="folder_select",
    )
    in_dir = Path(selected_path)
    if callable(config_for_folder):
        try:
            folder_config = config_for_folder(in_dir)
        except Exception:
            folder_config = None
        if isinstance(folder_config, dict) and folder_config:
            config = folder_config
    st.session_state["_selected_in_dir"] = str(in_dir)
    scenarios = scenario_options_for(in_dir, config)
    current_scenario = st.session_state.get("scenario_select")
    if current_scenario not in scenarios:
        st.session_state["scenario_select"] = scenarios[0]
    scenario = st.sidebar.selectbox(
        "Skenario peta & ekspor",
        list(scenarios),
        format_func=lambda s: SCENARIO_LABELS.get(s, s),
        key="scenario_select",
    )

    st.sidebar.subheader("Layer Peta")
    show_risk = st.sidebar.checkbox("Risk Map (baseline)", value=True, key="layer_risk")
    show_tps_existing = st.sidebar.checkbox(
        "TPS Eksisting", value=True, key="layer_tps_existing"
    )
    show_tps_recommended = st.sidebar.checkbox(
        "TPS Rekomendasi", value=True, key="layer_tps_recommended"
    )
    show_bottleneck = st.sidebar.checkbox(
        "River Bottleneck", value=True, key="layer_bottleneck"
    )
    show_isochrones = st.sidebar.checkbox(
        "Isochrone 50/100/200 m", value=True, key="layer_isochrones"
    )

    sim_cfg = config.get("simulation", {}) if isinstance(config.get("simulation"), dict) else {}
    topo_cfg = (
        config.get("topography", {}) if isinstance(config.get("topography"), dict) else {}
    )
    tpb_cfg = (
        config.get("tpb_weights", {}) if isinstance(config.get("tpb_weights"), dict) else {}
    )
    default_beta = float(finite_or(topo_cfg.get("uphill_penalty_beta"), 5.0))
    default_pickup = int(finite_or(sim_cfg.get("default_pickup_interval_days"), 2))
    default_w1 = float(finite_or(tpb_cfg.get("w1_attitude"), 0.3))
    default_w2 = float(finite_or(tpb_cfg.get("w2_norm"), 0.3))
    default_w3 = float(finite_or(tpb_cfg.get("w3_pbc"), 0.4))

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
        "pickup_interval_days",
        1,
        7,
        int(min(7, max(1, default_pickup))),
        1,
        key="live_pickup",
    )
    days_live = st.sidebar.number_input(
        "Jumlah hari (live)", 1, 120, int(default_days), 1, key="live_days"
    )

    # ------------------------------------------------------------------ v2.3
    st.sidebar.subheader("Parameter v2.3")
    rain_cfg = config.get("rain", {}) if isinstance(config.get("rain"), dict) else {}
    drain_cfg = (
        config.get("drainage", {}) if isinstance(config.get("drainage"), dict) else {}
    )
    visual_cfg = (
        config.get("river_visual", {}) if isinstance(config.get("river_visual"), dict) else {}
    )
    cleanup_cfg = (
        config.get("drainage_cleanup", {})
        if isinstance(config.get("drainage_cleanup"), dict)
        else {}
    )
    default_rain = str(config.get("rain_mode", rain_cfg.get("mode", "off")))
    rain_index = RAIN_MODES.index(default_rain) if default_rain in RAIN_MODES else 0
    rain_mode = st.sidebar.selectbox(
        "rain_mode", list(RAIN_MODES), index=rain_index, key="v23_rain_mode"
    )
    proxy_default = float(finite_or(drain_cfg.get("proxy_drain_road_m"), 10.0))
    proxy_drain_road_m = st.sidebar.slider(
        "proxy_drain_road_m (sensitivitas)",
        1.0,
        200.0,
        float(min(200.0, max(1.0, proxy_default))),
        1.0,
        key="v23_proxy_drain_road_m",
    )
    flush_default = float(finite_or(visual_cfg.get("flush_rate"), 0.15))
    river_visual_flush_rate = st.sidebar.slider(
        "river_visual_flush_rate",
        0.0,
        1.0,
        float(min(1.0, max(0.0, flush_default))),
        0.01,
        key="v23_river_visual_flush_rate",
    )
    cleanup_default = float(finite_or(cleanup_cfg.get("rate"), 0.0))
    drain_cleanup_rate = st.sidebar.slider(
        "drain_cleanup_rate",
        0.0,
        1.0,
        float(min(1.0, max(0.0, cleanup_default))),
        0.01,
        key="v23_drain_cleanup_rate",
    )
    randomize_initial_storage = st.sidebar.checkbox(
        "randomize_initial_storage",
        value=bool(sim_cfg.get("randomize_initial_storage", True)),
        key="v23_randomize_initial_storage",
    )
    with st.sidebar.expander("Info parameter v2.3"):
        st.caption(
            "Kontrol v2.3 hanya berpengaruh pada folder/model v2.3. "
            "Nilai diterapkan saat Simulasi Live dijalankan."
        )

    run_live_clicked = st.sidebar.button(
        "Jalankan Simulasi Ulang", key="run_live_button", type="primary"
    )

    return {
        "in_dir": in_dir,
        "selected_path": selected_path,
        "scenario": scenario,
        "scenarios": scenarios,
        "show_risk": show_risk,
        "show_tps_existing": show_tps_existing,
        "show_tps_recommended": show_tps_recommended,
        "show_bottleneck": show_bottleneck,
        "show_isochrones": show_isochrones,
        "w1": w1_raw,
        "w2": w2_raw,
        "w3": w3_raw,
        "eff_weights": eff_weights,
        "beta": beta_live,
        "capacity_scale": capacity_scale,
        "pickup_interval_days": pickup_live,
        "days": int(days_live),
        "rain_mode": rain_mode,
        "proxy_drain_road_m": proxy_drain_road_m,
        "river_visual_flush_rate": river_visual_flush_rate,
        "drain_cleanup_rate": drain_cleanup_rate,
        "randomize_initial_storage": randomize_initial_storage,
        "run_live_clicked": run_live_clicked,
        "default_days": default_days,
        "default_runs": default_runs,
    }
