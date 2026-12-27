"""Animasi Plotly aktivitas pembuangan harian (v1.5 & v2.3)."""
from __future__ import annotations

import hashlib
import math

import pandas as pd
import plotly.graph_objects as go

V23_ACTIONS = ("tps", "tps_overflow", "river", "drain", "burn")
LEGACY_ACTIONS = ("tps", "river", "overflow")
ACTION_COLORS = {
    "tps": "#2ca02c",
    "tps_overflow": "#ff7f0e",
    "river": "#1f77b4",
    "drain": "#9467bd",
    "burn": "#d62728",
    "overflow": "#ff7f0e",
}


def _actions_in(frame: pd.DataFrame) -> list[str]:
    present = set(frame.get("action", pd.Series(dtype=str)).dropna().astype(str))
    ordered = [
        a for a in (*V23_ACTIONS, "overflow") if a in present
    ]
    if not ordered:
        ordered = list(LEGACY_ACTIONS)
    return ordered


def build_day_activity_figure(events_df, day: int):
    """Bar aktivitas untuk satu hari; mendukung aksi v2.3 dan legacy."""
    fig = go.Figure()
    if events_df is None or (isinstance(events_df, pd.DataFrame) and events_df.empty):
        fig.update_layout(title=f"Hari {day}: tidak ada event")
        return fig
    sub = events_df[events_df["day"] == int(day)]
    if sub is None or sub.empty:
        fig.update_layout(title=f"Hari {day}: tidak ada event")
        return fig
    actions = _actions_in(sub)
    counts = {a: 0 for a in actions}
    for a in sub["action"].dropna().astype(str):
        if a in counts:
            counts[a] += 1
        elif a == "overflow" and "tps_overflow" in counts:
            counts["tps_overflow"] += 1
    fig.add_trace(
        go.Bar(
            x=actions,
            y=[counts[a] for a in actions],
            marker_color=[ACTION_COLORS.get(a, "#7f7f7f") for a in actions],
            name="Event per action",
        )
    )
    fig.update_layout(
        title=f"Day {day}: {len(sub)} event",
        xaxis_title="Aksi",
        yaxis_title="Jumlah event",
        margin=dict(l=20, r=20, t=50, b=40),
    )
    return fig


def _stable_group_seed(seed: int, day: object, action: object) -> int:
    """Seed stabil lintas-proses (tidak bergantung pada ``PYTHONHASHSEED``)."""
    payload = f"{int(seed)}|{day}|{action}".encode("utf-8")
    digest = hashlib.blake2b(payload, digest_size=8).digest()
    return int.from_bytes(digest, "little") % (2**32)


def stratified_sample_events(
    events_df: pd.DataFrame,
    max_points: int = 400,
    seed: int = 42,
) -> tuple[pd.DataFrame, int]:
    """Sampling deterministik maksimal ``max_points`` per (hari, aksi)."""
    if events_df is None or events_df.empty:
        return pd.DataFrame(columns=getattr(events_df, "columns", [])), 0
    work = events_df.copy()
    if "day" not in work.columns or "action" not in work.columns:
        return work.head(0), int(len(work))
    work = work[work["lon"].notna() & work["lat"].notna()] if {"lon", "lat"}.issubset(work.columns) else work
    if work.empty:
        return work, int(len(events_df))
    max_points = max(1, int(max_points))
    if "seq" in work.columns:
        work = work.sort_values(["day", "action", "seq"], kind="mergesort")
    elif "agent_id" in work.columns:
        work = work.sort_values(["day", "action", "agent_id"], kind="mergesort")
    parts = []
    for (day, action), group in work.groupby(["day", "action"], sort=True):
        if len(group) <= max_points:
            parts.append(group)
        else:
            # Seed stabil per (hari, aksi) agar animasi reproducible lintas-proses.
            key = _stable_group_seed(seed, day, action)
            parts.append(group.sample(n=max_points, random_state=key))
    sampled = pd.concat(parts, ignore_index=True) if parts else work.head(0)
    return sampled, int(len(events_df))


def build_animated_event_map(
    events_df: pd.DataFrame,
    max_points: int = 400,
    seed: int = 42,
):
    """Plotly scatter animasi dengan ``animation_frame='day'``.

    Titik disampling stratified maksimal ``max_points`` per aksi per hari.
    """
    fig = go.Figure()
    if events_df is None or getattr(events_df, "empty", True):
        fig.update_layout(title="Animasi peta: belum ada event telemetry")
        return fig
    if not {"lon", "lat", "day", "action"}.issubset(events_df.columns):
        fig.update_layout(title="Animasi peta: kolom event tidak lengkap")
        return fig
    frame_events = events_df[events_df["lon"].notna() & events_df["lat"].notna()]
    if frame_events.empty:
        fig.update_layout(title="Animasi peta: koordinat event tidak tersedia")
        return fig
    sampled, _ = stratified_sample_events(
        frame_events, max_points=max_points, seed=seed
    )
    if sampled.empty:
        fig.update_layout(title="Animasi peta: tidak ada titik valid")
        return fig
    days = sorted(
        int(d)
        for d in pd.to_numeric(sampled["day"], errors="coerce").dropna().unique().tolist()
    )
    if not days:
        fig.update_layout(title="Animasi peta: hari tidak valid")
        return fig
    actions = _actions_in(sampled)
    first_day = days[0]
    first = sampled[sampled["day"] == first_day]

    def _traces_for(day):
        sub = sampled[sampled["day"] == day]
        traces = []
        for action in actions:
            act = sub[sub["action"].astype(str) == action]
            traces.append(
                go.Scattergl(
                    x=act["lon"].tolist(),
                    y=act["lat"].tolist(),
                    mode="markers",
                    name=action,
                    marker=dict(
                        size=5,
                        color=ACTION_COLORS.get(action, "#7f7f7f"),
                        opacity=0.75,
                    ),
                    text=[
                        f"{action} · {float(w):.2f} kg"
                        if _is_finite(w)
                        else action
                        for w in act.get("waste_kg", pd.Series([math.nan] * len(act)))
                    ],
                    hoverinfo="text+x+y",
                )
            )
        return traces

    for trace in _traces_for(first_day):
        fig.add_trace(trace)
    frames = [
        go.Frame(data=_traces_for(day), name=str(day)) for day in days
    ]
    fig.frames = frames
    fig.update_layout(
        title="Animasi Peta Aktivitas Pembuangan per Hari",
        xaxis_title="Longitude",
        yaxis_title="Latitude",
        margin=dict(l=20, r=20, t=50, b=40),
        updatemenus=[
            {
                "type": "buttons",
                "showactive": False,
                "x": 0.0,
                "y": 1.15,
                "buttons": [
                    {
                        "label": "▶ Play",
                        "method": "animate",
                        "args": [
                            None,
                            {
                                "frame": {"duration": 600, "redraw": True},
                                "fromcurrent": True,
                            },
                        ],
                    },
                    {
                        "label": "❚❚ Pause",
                        "method": "animate",
                        "args": [
                            [None],
                            {
                                "frame": {"duration": 0, "redraw": False},
                                "mode": "immediate",
                            },
                        ],
                    },
                ],
            }
        ],
        sliders=[
            {
                "active": 0,
                "steps": [
                    {
                        "label": str(day),
                        "method": "animate",
                        "args": [
                            [str(day)],
                            {
                                "frame": {"duration": 0, "redraw": True},
                                "mode": "immediate",
                            },
                        ],
                    }
                    for day in days
                ],
            }
        ],
    )
    fig.update_xaxes(range=[sampled["lon"].min(), sampled["lon"].max()])
    fig.update_yaxes(range=[sampled["lat"].min(), sampled["lat"].max()])
    return fig


def _is_finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False
