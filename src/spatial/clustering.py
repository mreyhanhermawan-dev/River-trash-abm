"""Super-agent clustering jika bangunan > 5.000."""
from __future__ import annotations

import logging

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point

from ..data_pipeline.cleaner import snap_points_to_graph

logger = logging.getLogger(__name__)


def cluster_households(
    households: gpd.GeoDataFrame,
    G,
    max_agents: int = 5000,
    radius_m: float = 25.0,
    max_snap_distance_m: float = 50.0,
) -> gpd.GeoDataFrame:
    """Gabungkan rumah berdekatan menjadi Super-Agent (greedy KDTree) bila > max_agents."""
    if households.empty:
        out = households.copy().reset_index(drop=True)
        out["weight"] = pd.Series(dtype="int64")
        out["is_super_agent"] = pd.Series(dtype="bool")
        return out

    if len(households) <= max_agents:
        out = households.copy().reset_index(drop=True)
        out["weight"] = 1
        out["is_super_agent"] = False
        return out

    g = households.copy().reset_index(drop=True)
    order = g["building_id"].astype(str).sort_values(kind="mergesort").index.to_numpy()
    coords = np.column_stack([g.geometry.x.to_numpy(), g.geometry.y.to_numpy()])
    tree = cKDTree(coords)

    claimed = np.zeros(len(g), dtype=bool)
    records = []
    cluster_idx = 0
    for idx in order:
        if claimed[idx]:
            continue
        neighbors = tree.query_ball_point(coords[idx], r=float(radius_m))
        members = sorted(
            (j for j in neighbors if not claimed[j]),
            key=lambda j: str(g.at[j, "building_id"]),
        )
        if not members:
            members = [int(idx)]
        claimed[members] = True
        cx = float(np.mean(coords[members, 0]))
        cy = float(np.mean(coords[members, 1]))
        occupants = (
            pd.to_numeric(g.loc[members, "est_occupants"], errors="coerce").fillna(0).sum()
            if "est_occupants" in g.columns
            else 0
        )
        records.append(
            {
                "building_id": f"CL-{cluster_idx:05d}",
                "est_occupants": int(occupants),
                "weight": len(members),
                "is_super_agent": True,
                "geometry": Point(cx, cy),
            }
        )
        cluster_idx += 1

    out = gpd.GeoDataFrame(records, geometry="geometry", crs=households.crs)
    out = snap_points_to_graph(out, G, max_snap_distance_m, id_col="building_id")
    logger.info(
        "Clustering %d rumah -> %d Super-Agent (radius %.1f m)",
        len(households),
        len(out),
        radius_m,
    )
    if len(out) > max_agents:
        logger.warning(
            "Hasil clustering masih %d Super-Agent (> batas %d); pertimbangkan memperbesar radius clustering",
            len(out),
            max_agents,
        )
    return out
