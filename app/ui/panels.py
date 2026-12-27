"""Panel KPI dinamis, aksi, progress TPS, dan banner peringatan dashboard."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.adapters import (
    collect_warning_banners,
    finite,
    fmt_num,
)

FLOW_METRICS = (
    "direct_river_waste_kg",
    "indirect_washoff_kg",
    "river_waste_total_kg",
    "waste_to_tps_official_kg",
    "tps_overflow_added_kg",
    "tps_overflow_collected_kg",
    "drain_disposed_kg",
    "trash_rack_captured_kg",
    "burned_waste_kg",
    "waste_to_tps_kg",
    "waste_to_river_kg",
    "overflow_waste_kg",
)
STOCK_METRICS = (
    "tps_overflow_pile_kg",
    "trapped_drain_stock_kg",
)
V23_METRIC_ALIASES = {
    "river_waste_total_kg": ("river_waste_total_kg", "waste_to_river_kg"),
    "direct_river_waste_kg": ("direct_river_waste_kg", "waste_to_river_kg"),
    "waste_to_tps_official_kg": ("waste_to_tps_official_kg", "waste_to_tps_kg"),
    "tps_overflow_added_kg": ("tps_overflow_added_kg", "overflow_waste_kg"),
}


def _resolve_daily_column(df: pd.DataFrame, base: str) -> str | None:
    for candidate in (f"{base}_mean", base):
        if candidate in df.columns:
            return candidate
    return None


def _numeric(series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def build_kpi_dynamic(
    daily_df: pd.DataFrame | None,
    scenario: str,
    day: int | None = None,
    mode: str = "cumulative",
) -> dict:
    """KPI harian / kumulatif s.d. hari t dari frame ``mc_daily`` atau ``sim_daily``."""
    result = {"mode": mode, "day": day, "metrics": {}, "available": False}
    if daily_df is None or not isinstance(daily_df, pd.DataFrame) or daily_df.empty:
        return result
    work = daily_df.copy()
    if "scenario" in work.columns:
        work = work[
            work["scenario"].astype(str).str.strip().str.upper() == str(scenario).upper()
        ]
    if work.empty or "day" not in work.columns:
        return result
    work["day"] = pd.to_numeric(work["day"], errors="coerce")
    work = work[work["day"].notna()]
    if work.empty:
        return result
    days = sorted(int(d) for d in work["day"].unique())
    selected_day = int(day) if day is not None and int(day) in days else days[-1]
    result["day"] = selected_day
    selected = work[work["day"] == selected_day]
    upto = work[work["day"] <= selected_day]
    if mode == "daily":
        scope = selected
    else:
        scope = upto

    metrics: dict[str, float] = {}
    for base in (
        "river_waste_total_kg",
        "direct_river_waste_kg",
        "indirect_washoff_kg",
        "waste_to_tps_official_kg",
        "tps_overflow_added_kg",
        "drain_disposed_kg",
        "trash_rack_captured_kg",
        "burned_waste_kg",
        "tps_overflow_collected_kg",
    ):
        col = None
        for alias in V23_METRIC_ALIASES.get(base, (base,)):
            col = _resolve_daily_column(scope, alias)
            if col:
                break
        if col is None:
            continue
        if mode == "daily":
            value = float(_numeric(scope[col]).mean())
        else:
            value = float(_numeric(scope[col]).sum())
        metrics[base] = value

    for base in STOCK_METRICS:
        col = _resolve_daily_column(selected, base)
        if col is None:
            continue
        if mode == "daily":
            value = float(_numeric(selected[col]).mean())
        else:
            value = float(_numeric(selected[col]).mean())
        metrics[base] = value

    rain_col = _resolve_daily_column(selected, "rain_intensity")
    if rain_col is not None:
        metrics["rain_intensity"] = float(_numeric(selected[rain_col]).mean())
    for sn_base in ("mean_p_formal", "mean_p_tps", "mean_sn_formal", "mean_sn_river", "mean_sn_drain"):
        col = _resolve_daily_column(selected, sn_base)
        if col is not None:
            metrics[sn_base] = float(_numeric(selected[col]).mean())

    result["metrics"] = metrics
    result["available"] = bool(metrics)
    result["days"] = days
    return result


def build_action_panel(
    daily_df: pd.DataFrame | None,
    scenario: str,
    day: int | None = None,
    mode: str = "cumulative",
) -> pd.DataFrame:
    """Ringkasan panel aksi (tps, tps_overflow, river, drain, burn) + porsi."""
    if (
        isinstance(daily_df, pd.DataFrame)
        and not daily_df.empty
        and {"action", "waste_kg"}.issubset(daily_df.columns)
        and not any(str(c).endswith("_mean") for c in daily_df.columns)
        and "direct_river_waste_kg" not in daily_df.columns
    ):
        # Frame event telemetry mentah: agregasi langsung per aksi.
        work = daily_df.copy()
        if "day" in work.columns:
            work["day"] = pd.to_numeric(work["day"], errors="coerce")
            work = work[work["day"].notna()]
            if day is not None and int(day) in set(work["day"].astype(int)):
                work = work[work["day"] <= int(day)] if mode != "daily" else work[work["day"] == int(day)]
        kg = work.groupby(work["action"].astype(str))["waste_kg"].sum()
        rows = [
            ("tps", "TPS resmi", float(kg.get("tps", 0.0))),
            ("tps_overflow", "Overflow TPS", float(kg.get("tps_overflow", 0.0) + kg.get("overflow", 0.0))),
            ("river", "Sungai (langsung)", float(kg.get("river", 0.0))),
            ("drain", "Selokan/drain", float(kg.get("drain", 0.0))),
            ("burn", "Dibakar", float(kg.get("burn", 0.0))),
        ]
        total = sum(v for _, _, v in rows)
        return pd.DataFrame(
            [
                {
                    "action": key,
                    "label": label,
                    "waste_kg": value,
                    "share": (value / total) if total > 0 else 0.0,
                }
                for key, label, value in rows
            ]
        )
    kpi = build_kpi_dynamic(daily_df, scenario, day=day, mode=mode)
    m = kpi.get("metrics", {})
    rows = [
        ("tps", "TPS resmi", float(m.get("waste_to_tps_official_kg", 0.0))),
        ("tps_overflow", "Overflow TPS", float(m.get("tps_overflow_added_kg", 0.0))),
        ("river", "Sungai (langsung)", float(m.get("direct_river_waste_kg", 0.0))),
        ("drain", "Selokan/drain", float(m.get("drain_disposed_kg", 0.0))),
        ("burn", "Dibakar", float(m.get("burned_waste_kg", 0.0))),
    ]
    total = sum(v for _, _, v in rows)
    return pd.DataFrame(
        [
            {
                "action": key,
                "label": label,
                "waste_kg": value,
                "share": (value / total) if total > 0 else 0.0,
            }
            for key, label, value in rows
        ]
    )


def build_tps_progress(
    tps_daily: pd.DataFrame | None,
    day: int | None = None,
) -> list[dict]:
    """Daftar status TPS (load, kapasitas, rasio utilisasi) untuk progress bar."""
    if tps_daily is None or not isinstance(tps_daily, pd.DataFrame) or tps_daily.empty:
        return []
    work = tps_daily.copy()
    if "day" in work.columns:
        work["day"] = pd.to_numeric(work["day"], errors="coerce")
        if day is not None and (work["day"] == int(day)).any():
            work = work[work["day"] == int(day)]
        else:
            last_day = work["day"].max()
            if pd.notna(last_day):
                work = work[work["day"] == last_day]
    rows = []
    for _, row in work.iterrows():
        load = finite(row.get("load_kg")) or 0.0
        cap = finite(row.get("capacity_kg")) or 0.0
        ratio = finite(row.get("utilization_ratio"))
        if ratio is None:
            ratio = (load / cap) if cap > 0 else 0.0
        rows.append(
            {
                "tps_id": str(row.get("tps_id", "")),
                "load_kg": load,
                "capacity_kg": cap,
                "utilization_ratio": float(min(1.0, max(0.0, ratio))),
                "status": str(row.get("status", "")),
            }
        )
    return rows


# --------------------------------------------------------------------- rendering
def render_kpis(
    kpis: dict,
    scenario: str,
    daily_df: pd.DataFrame | None = None,
    day: int | None = None,
) -> None:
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

    if daily_df is None or not isinstance(daily_df, pd.DataFrame) or daily_df.empty:
        return
    probe = build_kpi_dynamic(daily_df, scenario, day=day, mode="daily")
    if not probe.get("available"):
        return
    days = probe.get("days") or [1]
    st.markdown("**KPI Dinamis**")
    ctl1, ctl2 = st.columns([2, 1])
    with ctl1:
        mode_label = st.radio(
            "Mode KPI",
            ["Harian", "Kumulatif s.d. Hari t"],
            horizontal=True,
            key="kpi_dynamic_mode",
        )
    with ctl2:
        selected_day = st.selectbox("Hari", days, index=len(days) - 1, key="kpi_dynamic_day")
    mode = "daily" if mode_label == "Harian" else "cumulative"
    data = build_kpi_dynamic(daily_df, scenario, day=int(selected_day), mode=mode)
    m = data["metrics"]
    dyn_cols = st.columns(4)
    dyn_cols[0].metric(
        "Sampah ke Sungai (kg)",
        fmt_num(m.get("river_waste_total_kg"), 1),
        help="Langsung + wash-off",
    )
    dyn_cols[1].metric("Langsung (kg)", fmt_num(m.get("direct_river_waste_kg"), 1))
    dyn_cols[2].metric("Wash-off (kg)", fmt_num(m.get("indirect_washoff_kg"), 1))
    dyn_cols[3].metric(
        "Ke TPS resmi (kg)", fmt_num(m.get("waste_to_tps_official_kg"), 1)
    )
    dyn_cols2 = st.columns(4)
    dyn_cols2[0].metric(
        "Overflow TPS (kg)", fmt_num(m.get("tps_overflow_added_kg"), 1)
    )
    dyn_cols2[1].metric("Drain (kg)", fmt_num(m.get("drain_disposed_kg"), 1))
    dyn_cols2[2].metric("Dibakar (kg)", fmt_num(m.get("burned_waste_kg"), 1))
    dyn_cols2[3].metric(
        "Trash Rack (kg)", fmt_num(m.get("trash_rack_captured_kg"), 1)
    )
    st.caption(
        f"Mode {mode_label} · Hari {data['day']} · "
        f"stok drain={fmt_num(m.get('trapped_drain_stock_kg'), 1)} kg · "
        f"tumpukan overflow={fmt_num(m.get('tps_overflow_pile_kg'), 1)} kg · "
        f"hujan={fmt_num(m.get('rain_intensity'), 2)}"
    )


def render_action_panel(
    daily_df: pd.DataFrame | None,
    scenario: str,
    day: int | None = None,
    mode: str = "cumulative",
) -> None:
    panel = build_action_panel(daily_df, scenario, day=day, mode=mode)
    if panel.empty or not (panel["waste_kg"] > 0).any():
        st.caption("Panel aksi: belum ada data aksi pada periode terpilih.")
        return
    st.markdown("**Panel Aksi Pembuangan**")
    display = panel.copy()
    display["waste_kg"] = display["waste_kg"].round(2)
    display["share_pct"] = (display["share"] * 100.0).round(2)
    st.dataframe(
        display[["action", "label", "waste_kg", "share_pct"]],
        width="stretch",
        hide_index=True,
    )


def render_tps_progress(tps_daily: pd.DataFrame | None, day: int | None = None) -> None:
    rows = build_tps_progress(tps_daily, day=day)
    if not rows:
        return
    st.markdown("**Utilisasi TPS**")
    for row in rows[:20]:
        pct = int(round(row["utilization_ratio"] * 100.0))
        st.progress(
            row["utilization_ratio"],
            text=(
                f"{row['tps_id']} — {row['load_kg']:,.1f}/{row['capacity_kg']:,.1f} kg "
                f"({pct}%) {row['status']}"
            ),
        )
    if len(rows) > 20:
        st.caption(f"Menampilkan 20 dari {len(rows)} TPS.")


def render_live_result(result: dict) -> None:
    st.markdown("**Hasil Simulasi Live (di memori, tidak ditulis ke disk)**")
    summary = result.get("summary", {})
    eff = result.get("effective", {})
    cols = st.columns(4)
    cols[0].metric("Total Sampah (kg)", fmt_num(summary.get("total_waste_generated_kg"), 1))
    cols[1].metric("Sampah ke Sungai (kg)", fmt_num(summary.get("total_waste_to_river_kg"), 1))
    cols[2].metric("Overflow Events", fmt_num(summary.get("total_overflow_events"), 1))
    daily_share = finite(summary.get("river_disposal_share"))
    cols[3].metric(
        "Porsi ke Sungai",
        f"{fmt_num(daily_share * 100.0, 2)}%" if daily_share is not None else "N/A",
    )
    v23_metrics = [
        ("Sampah Langsung ke Sungai (kg)", "total_direct_river_waste_kg"),
        ("Wash-off ke Sungai (kg)", "total_indirect_washoff_kg"),
        ("Sampah ke Drain (kg)", "total_drain_disposed_kg"),
        ("Ditangkap Trash Rack (kg)", "total_trash_rack_captured_kg"),
        ("Overflow TPS Ditambah (kg)", "total_tps_overflow_added_kg"),
        ("Sampah Dibakar (kg)", "total_burned_waste_kg"),
    ]
    available = [(label, key) for label, key in v23_metrics if key in summary]
    if available:
        st.markdown("**Metrik v2.3**")
        v23_cols = st.columns(min(4, len(available)))
        for idx, (label, key) in enumerate(available):
            v23_cols[idx % len(v23_cols)].metric(
                label, fmt_num(summary.get(key), 1)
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


def render_warning_banners(in_dir, config=None) -> list[str]:
    """Tampilkan banner peringatan kualitas data/metadata pada panel utama."""
    banners = collect_warning_banners(in_dir, config)
    for text in banners:
        if text.startswith("⚠️"):
            st.warning(text)
        else:
            st.info(text)
    return banners


# Alias lama agar re-export dashboard tetap kompatibel.
_render_kpis = render_kpis
_render_live_result = render_live_result
