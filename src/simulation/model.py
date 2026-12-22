"""Model ABM Fase 3: WasteSimulationModel (TPB, overflow feedback, sungai)."""
from __future__ import annotations

import logging

import geopandas as gpd
import mesa
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .agents import HouseholdAgent, SanitationAgent, TPSAgent, _as_float, _clean_id

logger = logging.getLogger(__name__)


def _as_int(value, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


class WasteSimulationModel(mesa.Model):
    """Model simulasi pembuangan sampah rumah tangga berbasis TPB & topografi."""

    def __init__(
        self,
        households_spatial: gpd.GeoDataFrame,
        tps: gpd.GeoDataFrame,
        river_bottleneck: gpd.GeoDataFrame,
        params: dict | None = None,
        zone_type: str = "dense",
        seed: int = 42,
    ) -> None:
        super().__init__(rng=seed)

        self.seed = seed
        self.params = params if isinstance(params, dict) else {}
        self.zone_type = str(zone_type) if zone_type else "dense"
        self.day = 0

        self._load_params()

        self.river_bottleneck = (
            river_bottleneck.copy()
            if river_bottleneck is not None
            else gpd.GeoDataFrame(geometry=gpd.GeoSeries([], crs=None))
        )
        self.river_crs = getattr(self.river_bottleneck, "crs", None)
        self.river_segment_ids: list[str] = []
        self.downstream_map: dict[str, str | None] = {}
        self.river_waste_local_kg: dict[str, float] = {}
        self._prepare_river_topology()

        self._reset_daily_metrics()

        # --- TPS & sanitasi ---
        self.tps_agents: list[TPSAgent] = []
        self.tps_agents_by_id: dict[str, TPSAgent] = {}
        if tps is not None and not tps.empty:
            tps_sorted = tps.copy()
            tps_sorted["_tps_key"] = tps_sorted["tps_id"].astype(str)
            tps_sorted = tps_sorted.sort_values("_tps_key", kind="mergesort")
            for _, row in tps_sorted.iterrows():
                tps_id = str(row.get("tps_id"))
                if not tps_id or tps_id.lower() == "nan":
                    continue
                capacity = row.get("capacity_kg", self.default_tps_capacity_kg)
                interval = row.get("pickup_interval", self.default_pickup_interval_days)
                agent = TPSAgent(self, tps_id, capacity, interval)
                self.tps_agents.append(agent)
                self.tps_agents_by_id[tps_id] = agent

        self.sanitation_agent = SanitationAgent(self)

        # --- Rumah tangga & tetangga (KDTree dibangun sekali) ---
        self.household_agents: list[HouseholdAgent] = []
        if households_spatial is not None and not households_spatial.empty:
            hh = households_spatial.copy()
            if "building_id" not in hh.columns:
                hh["building_id"] = [f"HH-{i:05d}" for i in range(len(hh))]
            hh["_building_key"] = hh["building_id"].astype(str)
            hh = hh.sort_values("_building_key", kind="mergesort").reset_index(drop=True)

            coords = self._extract_coords(hh)
            self._household_coords = coords
            neighbor_lists = self._build_neighbor_lists(coords)
            for idx, row in hh.iterrows():
                agent = HouseholdAgent(
                    self,
                    row,
                    neighbor_indices=neighbor_lists[int(idx)],
                )
                self.household_agents.append(agent)

        # --- DataCollector metrik harian ---
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "day": lambda m: int(m.day),
                "waste_to_tps_kg": lambda m: float(m.daily_waste_to_tps_kg),
                "waste_to_river_kg": lambda m: float(m.daily_waste_to_river_kg),
                "overflow_events": lambda m: float(m.daily_overflow_events),
                "overflow_waste_kg": lambda m: float(m.daily_overflow_waste_kg),
                "mean_p_tps": lambda m: m._mean_p_tps(),
                "river_disposal_share": lambda m: m._daily_river_disposal_share(),
                "tps_utilization_mean": lambda m: m.tps_utilization_mean(),
                "tps_disposals": lambda m: float(m.daily_tps_disposals),
                "river_disposals": lambda m: float(m.daily_river_disposals),
            }
        )

    # ------------------------------------------------------------- parameters
    def _section(self, name: str) -> dict:
        section = self.params.get(name, {})
        return section if isinstance(section, dict) else {}

    def _load_params(self) -> None:
        tpb = self._section("tpb_weights")
        self.tpb_weights = {
            "w1_attitude": _as_float(tpb.get("w1_attitude", 0.3), 0.3),
            "w2_norm": _as_float(tpb.get("w2_norm", 0.3), 0.3),
            "w3_pbc": _as_float(tpb.get("w3_pbc", 0.4), 0.4),
        }

        decision = self._section("decision_function")
        self.sigmoid_k = _as_float(decision.get("sigmoid_k", 6.0), 6.0)
        self.sigmoid_theta = _as_float(decision.get("sigmoid_theta", 0.5), 0.5)
        self.dirty_river_alpha = _as_float(decision.get("dirty_river_alpha", 0.2), 0.2)

        spatial = self._section("spatial")
        self.neighbor_radius_m = _as_float(spatial.get("neighbor_radius_m", 40.0), 40.0)
        self.norm_update_interval_days = _as_int(
            spatial.get("norm_update_interval_days", 7), 7
        )

        waste_cfg = self._section("waste_model")
        self.waste_per_occupant_kg = _as_float(
            waste_cfg.get("waste_per_occupant_kg", 0.625), 0.625
        )

        thresholds = self._section("tps_status_thresholds")
        self.near_full_ratio = _as_float(thresholds.get("near_full_ratio", 0.8), 0.8)
        self.full_ratio = _as_float(thresholds.get("full_ratio", 1.0), 1.0)

        overflow_cfg = self._section("overflow_feedback")
        self.pbc_penalty_multiplier = _as_float(
            overflow_cfg.get("pbc_penalty_multiplier", 0.5), 0.5
        )
        self.penalty_duration_steps = max(
            0, _as_int(overflow_cfg.get("penalty_duration_steps", 3), 3)
        )

        river_cfg = self._section("river_pollution")
        self.dirty_ref_kg_per_segment = _as_float(
            river_cfg.get("dirty_ref_kg_per_segment", 100.0), 100.0
        )

        simulation = self._section("simulation")
        self.default_daily_waste_kg = _as_float(
            simulation.get("default_daily_waste_kg", 2.5), 2.5
        )
        self.default_storage_capacity_kg = _as_float(
            simulation.get("default_storage_capacity_kg", 7.5), 7.5
        )
        self.default_tps_capacity_kg = _as_float(
            simulation.get("default_tps_capacity_kg", 1000.0), 1000.0
        )
        self.default_pickup_interval_days = max(
            1, _as_int(simulation.get("default_pickup_interval_days", 2), 2)
        )

        profiles = self._section("attitude_by_zone")
        profile = profiles.get(self.zone_type)
        if not isinstance(profile, dict):
            profile = profiles.get("dense", {})
        if not isinstance(profile, dict):
            profile = {}
        default_mean = 0.45 if self.zone_type == "dense" else 0.65
        self.attitude_mean = _as_float(profile.get("mean", default_mean), default_mean)
        self.attitude_std = max(0.0, _as_float(profile.get("std", 0.15), 0.15))

    # ----------------------------------------------------------- river helper
    def _prepare_river_topology(self) -> None:
        if self.river_bottleneck is None or len(self.river_bottleneck) == 0:
            if self.river_bottleneck is not None:
                self.river_bottleneck = self.river_bottleneck.copy()
            self.river_segment_ids = []
            self.downstream_map = {}
            self.river_waste_local_kg = {}
            return

        rb = self.river_bottleneck
        if "segment_id" in rb.columns:
            seg_values = rb["segment_id"].tolist()
        else:
            seg_values = [f"SEG-{i:05d}" for i in range(len(rb))]

        downstream_values = (
            rb["downstream_segment_id"].tolist()
            if "downstream_segment_id" in rb.columns
            else [None] * len(rb)
        )

        ids: list[str] = []
        downstream: dict[str, str | None] = {}
        for raw_sid, raw_down in zip(seg_values, downstream_values):
            sid = _clean_id(raw_sid)
            if sid is None:
                continue
            ids.append(sid)
            downstream[sid] = _clean_id(raw_down)

        self.river_segment_ids = list(dict.fromkeys(ids))
        self.downstream_map = downstream
        self.river_waste_local_kg = {sid: 0.0 for sid in self.river_segment_ids}

    def compute_cumulative_river_waste(self) -> dict[str, float]:
        """Akumulasi lokal -> kumulatif hulu ke hilir dengan cycle guard."""
        local = {str(k): float(v) for k, v in self.river_waste_local_kg.items()}
        segments = list(dict.fromkeys([*self.river_segment_ids, *local.keys()]))
        cumulative = {sid: local.get(sid, 0.0) for sid in segments}

        for start in segments:
            amount = float(local.get(start, 0.0))
            if amount == 0.0:
                continue
            visited = {start}
            current = self.downstream_map.get(start)
            while current is not None and current not in visited:
                visited.add(current)
                cumulative[current] = cumulative.get(current, 0.0) + amount
                current = self.downstream_map.get(current)

        return cumulative

    # -------------------------------------------------------------- metrics
    def _reset_daily_metrics(self) -> None:
        self.daily_waste_to_tps_kg = 0.0
        self.daily_waste_to_river_kg = 0.0
        self.daily_tps_disposals = 0.0
        self.daily_river_disposals = 0.0
        self.daily_overflow_events = 0.0
        self.daily_overflow_waste_kg = 0.0
        self.daily_p_tps_sum = 0.0
        self.daily_p_tps_count = 0

    def get_tps(self, tps_id: str | None) -> TPSAgent | None:
        if tps_id is None:
            return None
        return self.tps_agents_by_id.get(str(tps_id))

    def record_p_tps(self, probability: float) -> None:
        self.daily_p_tps_sum += float(probability)
        self.daily_p_tps_count += 1

    def record_tps_disposal(self, weight: float, waste_kg: float) -> None:
        self.daily_waste_to_tps_kg += float(waste_kg)
        self.daily_tps_disposals += float(weight)

    def record_river_disposal(
        self,
        weight: float,
        waste_kg: float,
        segment_id: str | None = None,
    ) -> None:
        self.daily_waste_to_river_kg += float(waste_kg)
        self.daily_river_disposals += float(weight)
        seg = _clean_id(segment_id)
        if seg is not None:
            self.river_waste_local_kg[seg] = self.river_waste_local_kg.get(seg, 0.0) + float(
                waste_kg
            )

    def record_overflow(self, weight: float, waste_kg: float) -> None:
        self.daily_overflow_events += float(weight)
        self.daily_overflow_waste_kg += float(waste_kg)

    def _mean_p_tps(self) -> float:
        if self.daily_p_tps_count <= 0:
            return 0.0
        return float(self.daily_p_tps_sum / self.daily_p_tps_count)

    def _daily_river_disposal_share(self) -> float:
        total = self.daily_waste_to_tps_kg + self.daily_waste_to_river_kg
        if total <= 0.0:
            return 0.0
        return float(self.daily_waste_to_river_kg / total)

    def tps_utilization_mean(self) -> float:
        if not self.tps_agents:
            return 0.0
        ratios = [tps.utilization_ratio() for tps in self.tps_agents]
        return float(np.mean(ratios)) if ratios else 0.0

    # ------------------------------------------------------- neighbors & SN
    def _extract_coords(self, households: gpd.GeoDataFrame) -> np.ndarray:
        n = len(households)
        if n == 0:
            return np.zeros((0, 2), dtype=float)
        xs = np.zeros(n, dtype=float)
        ys = np.zeros(n, dtype=float)
        try:
            xs = households.geometry.x.to_numpy(dtype=float)
            ys = households.geometry.y.to_numpy(dtype=float)
        except Exception:
            for i, geom in enumerate(households.geometry):
                if geom is not None and not geom.is_empty:
                    pt = geom if geom.geom_type == "Point" else geom.centroid
                    xs[i] = float(pt.x)
                    ys[i] = float(pt.y)
        bad = ~(np.isfinite(xs) & np.isfinite(ys))
        if bad.any():
            xs[bad] = 0.0
            ys[bad] = 0.0
        return np.column_stack([xs, ys])

    def _build_neighbor_lists(self, coords: np.ndarray) -> list[tuple[int, ...]]:
        n = len(coords)
        if n == 0:
            return []
        if self.neighbor_radius_m <= 0.0:
            return [tuple() for _ in range(n)]

        tree = cKDTree(coords)
        raw_neighbors = tree.query_ball_point(coords, r=float(self.neighbor_radius_m))
        result: list[tuple[int, ...]] = []
        for idx, neighbors in enumerate(raw_neighbors):
            cleaned = tuple(sorted({int(j) for j in neighbors if int(j) != idx}))
            result.append(cleaned)
        return result

    def update_subjective_norms(self) -> None:
        """SN_i(t) = max(0, komponen tetangga berbobot - alpha * C_sungai)."""
        n = len(self.household_agents)
        if n == 0:
            return

        cumulative = self.compute_cumulative_river_waste()
        dirty_ref = (
            self.dirty_ref_kg_per_segment
            if self.dirty_ref_kg_per_segment > 0.0
            else 100.0
        )

        for agent in self.household_agents:
            neighbors = [
                self.household_agents[j]
                for j in agent.neighbor_indices
                if 0 <= j < n
            ]

            if not neighbors:
                neighbor_component = 0.5
            else:
                total_weight = sum(max(0.0, nb.weight) for nb in neighbors)
                if total_weight <= 0.0:
                    neighbor_component = 0.5
                elif not any(nb.last_action in ("tps", "river") for nb in neighbors):
                    neighbor_component = 0.5
                else:
                    tps_weight = sum(
                        max(0.0, nb.weight)
                        for nb in neighbors
                        if nb.last_action == "tps"
                    )
                    neighbor_component = tps_weight / total_weight

            seg = agent.nearest_river_segment_id
            if seg is None:
                c_river = 0.0
            else:
                waste = float(cumulative.get(str(seg), 0.0))
                c_river = float(np.clip(waste / dirty_ref, 0.0, 1.0))

            sn = max(0.0, neighbor_component - self.dirty_river_alpha * c_river)
            agent.subjective_norm = float(min(1.0, sn))

    # -------------------------------------------------------------- lifecycle
    def step(self) -> None:
        self.day += 1
        self.time = float(self.day)
        self._reset_daily_metrics()

        # 1) Pengangkutan/pengosongan TPS oleh SanitationAgent.
        self.sanitation_agent.step()

        # 2) Update seluruh HouseholdAgent dalam urutan acak (Mesa AgentSet).
        if self.household_agents:
            agentset = self.agents_by_type.get(HouseholdAgent)
            if agentset is not None:
                agentset.shuffle_do("step")
            else:
                for agent in self.household_agents:
                    agent.step()

        # 3) Update norma sosial mingguan.
        interval = self.norm_update_interval_days
        if interval > 0 and self.day % interval == 0:
            self.update_subjective_norms()

        # 4) Kumpulkan metrik harian.
        self.datacollector.collect(self)

    def run(self, days: int) -> "WasteSimulationModel":
        for _ in range(max(0, int(days))):
            self.step()
        return self

    # --------------------------------------------------------------- outputs
    def get_river_results(self) -> gpd.GeoDataFrame:
        """Tambahkan local/cumulative waste & bottleneck_risk_score per segmen."""
        if self.river_bottleneck is None or len(self.river_bottleneck) == 0:
            empty = self.river_bottleneck.copy() if self.river_bottleneck is not None else None
            if empty is None:
                empty = gpd.GeoDataFrame(
                    {"geometry": gpd.GeoSeries([], crs=self.river_crs)},
                    geometry="geometry",
                    crs=self.river_crs,
                )
            if "geometry" not in empty.columns:
                empty = gpd.GeoDataFrame(
                    empty,
                    geometry=gpd.GeoSeries([None] * len(empty), crs=self.river_crs),
                    crs=self.river_crs,
                )
            empty["local_waste_kg"] = np.array([], dtype=float)
            empty["cumulative_waste_kg"] = np.array([], dtype=float)
            empty["bottleneck_risk_score"] = np.array([], dtype=float)
            return empty

        out = self.river_bottleneck.copy().reset_index(drop=True)
        local = self.river_waste_local_kg
        cumulative = self.compute_cumulative_river_waste()

        if "segment_id" in out.columns:
            seg_ids = [_clean_id(v) for v in out["segment_id"].tolist()]
        else:
            seg_ids = [None] * len(out)

        local_values = [
            float(local.get(sid, 0.0)) if sid is not None else 0.0 for sid in seg_ids
        ]
        cumulative_values = [
            float(cumulative.get(sid, 0.0)) if sid is not None else 0.0
            for sid in seg_ids
        ]

        if "is_bottleneck_candidate" in out.columns:
            candidate = out["is_bottleneck_candidate"].fillna(False).astype(bool).to_numpy()
        else:
            candidate = np.zeros(len(out), dtype=bool)

        risk = np.asarray(cumulative_values, dtype=float) * np.where(
            candidate, 1.0, 0.25
        )

        out["local_waste_kg"] = np.asarray(local_values, dtype=float)
        out["cumulative_waste_kg"] = np.asarray(cumulative_values, dtype=float)
        out["bottleneck_risk_score"] = np.asarray(risk, dtype=float)
        return out

    def get_summary(self) -> dict:
        daily = self.datacollector.get_model_vars_dataframe()
        if daily is None or daily.empty:
            total_tps_kg = 0.0
            total_river_kg = 0.0
            total_overflow_events = 0.0
            total_overflow_kg = 0.0
            total_tps_disposals = 0.0
            total_river_disposals = 0.0
            mean_p_tps = 0.0
            mean_tps_util = 0.0
        else:
            total_tps_kg = float(daily["waste_to_tps_kg"].sum())
            total_river_kg = float(daily["waste_to_river_kg"].sum())
            total_overflow_events = float(daily["overflow_events"].sum())
            total_overflow_kg = float(daily["overflow_waste_kg"].sum())
            total_tps_disposals = float(daily["tps_disposals"].sum())
            total_river_disposals = float(daily["river_disposals"].sum())
            mean_p_tps = float(daily["mean_p_tps"].mean())
            mean_tps_util = float(daily["tps_utilization_mean"].mean())

        disposed_total = total_tps_kg + total_river_kg
        river_share = total_river_kg / disposed_total if disposed_total > 0.0 else 0.0
        generated_total = (
            sum(agent.daily_waste_kg for agent in self.household_agents) * self.day
        )
        remaining = sum(agent.current_waste_kg for agent in self.household_agents)

        return {
            "seed": int(self.seed),
            "zone_type": self.zone_type,
            "days": int(self.day),
            "households": int(len(self.household_agents)),
            "tps_count": int(len(self.tps_agents)),
            "river_segments": int(len(self.river_segment_ids)),
            "total_waste_generated_kg": float(generated_total),
            "total_waste_to_tps_kg": float(total_tps_kg),
            "total_waste_to_river_kg": float(total_river_kg),
            "total_overflow_events": float(total_overflow_events),
            "total_overflow_waste_kg": float(total_overflow_kg),
            "total_tps_disposals": float(total_tps_disposals),
            "total_river_disposals": float(total_river_disposals),
            "river_disposal_share": float(river_share),
            "mean_p_tps": float(mean_p_tps),
            "tps_utilization_mean": float(mean_tps_util),
            "tps_utilization_final": float(self.tps_utilization_mean()),
            "waste_remaining_in_storage_kg": float(remaining),
            "params": self.params,
        }
