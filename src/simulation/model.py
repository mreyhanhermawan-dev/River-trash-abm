"""Model ABM Fase 3: WasteSimulationModel (TPB, overflow feedback, sungai)."""
from __future__ import annotations

import logging
import math

import geopandas as gpd
import mesa
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..utils import as_float as _as_float
from .agents import HouseholdAgent, SanitationAgent, TPSAgent, _clean_id
from .telemetry import (
    build_events_frame,
    build_river_daily_frame,
    build_tps_daily_frame,
)

logger = logging.getLogger(__name__)


def _as_int(value, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


def resolve_model_version(params: dict | None) -> str:
    """Deteksi versi perilaku model (PRD v2.3, keputusan #1).

    - Jika `model_version` eksplisit di params, pakai itu.
    - Jika ada blok `nested_softmax` tanpa `model_version`, anggap "v2.3".
    - Selain itu: "v1.5" (jalur legacy, backward-compatible).
    """
    if not isinstance(params, dict):
        return "v1.5"
    if "model_version" in params:
        return str(params["model_version"])
    if "nested_softmax" in params:
        return "v2.3"
    return "v1.5"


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
        telemetry: bool = True,
        burn_in_days: int | None = None,
    ) -> None:
        super().__init__(rng=seed)

        self.seed = seed
        self.params = params if isinstance(params, dict) else {}
        self.zone_type = str(zone_type) if zone_type else "dense"
        self.model_version = resolve_model_version(self.params)
        self.day = 0
        self.telemetry_enabled = bool(telemetry)
        self._telemetry_events: list[dict] = []
        self._tps_daily_rows: list[dict] = []
        self._river_daily_rows: list[dict] = []
        self._event_seq = 0
        self._initial_waste_total = 0.0

        self._load_params()
        if burn_in_days is not None:
            self.burn_in_days = max(0, _as_int(burn_in_days, 0))
        self._prepare_rain_schedule()

        self._reset_daily_metrics()
        self._in_burn_in = False
        self._burn_in_done = False

        self.spatial_crs = next(
            (
                getattr(frame, "crs", None)
                for frame in (households_spatial, tps, river_bottleneck)
                if getattr(frame, "crs", None) is not None
            ),
            None,
        )

        self.river_bottleneck = (
            river_bottleneck.copy()
            if river_bottleneck is not None
            else gpd.GeoDataFrame(geometry=gpd.GeoSeries([], crs=None))
        )
        self.river_crs = getattr(self.river_bottleneck, "crs", None)
        self.river_segment_ids: list[str] = []
        self.downstream_map: dict[str, str | None] = {}
        self.river_waste_local_kg: dict[str, float] = {}
        self.daily_river_local_kg: dict[str, float] = {}
        self.river_segment_centroids: dict[str, tuple[float, float]] = {}
        self._prepare_river_topology()

        self._reset_daily_metrics()

        # --- TPS & sanitasi ---
        self.tps_agents: list[TPSAgent] = []
        self.tps_agents_by_id: dict[str, TPSAgent] = {}
        if tps is not None and not tps.empty:
            tps_sorted = tps.copy()
            tps_sorted["tps_id"] = tps_sorted["tps_id"].astype(str)
            tps_sorted["_tps_key"] = tps_sorted["tps_id"]
            tps_sorted = tps_sorted.sort_values("_tps_key", kind="mergesort")
            for _, row in tps_sorted.iterrows():
                tps_id = str(row.get("tps_id"))
                if not tps_id or tps_id.lower() == "nan":
                    continue
                if "kapasitas_terbaca" in tps_sorted.columns and not bool(
                    row.get("kapasitas_terbaca", True)
                ):
                    logger.warning(
                        "Kapasitas TPS %s tidak terbaca (kapasitas_asli=%r); "
                        "menggunakan default %.0f kg",
                        tps_id,
                        row.get("kapasitas_asli"),
                        self.default_tps_capacity_kg,
                    )
                capacity = row.get("capacity_kg", self.default_tps_capacity_kg)
                interval = row.get("pickup_interval", self.default_pickup_interval_days)
                tps_pos = self._geometry_point(row.get("geometry"))
                overflow_target = None
                if "overflow_target_river_segment_id" in row:
                    overflow_target = row.get("overflow_target_river_segment_id")
                elif "drain_target_river_segment_id" in row:
                    overflow_target = row.get("drain_target_river_segment_id")
                agent = TPSAgent(
                    self,
                    tps_id,
                    capacity,
                    interval,
                    pos=tps_pos,
                    overflow_target_river_segment_id=overflow_target,
                )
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
            records = hh.to_dict("records")
            d2d_rng = (
                np.random.default_rng(int(self.seed) + 10_000)
                if self.model_version == "v2.3"
                else None
            )
            for idx, row in enumerate(records):
                if self.model_version == "v2.3":
                    # Sampling gerobak per agen via sub-RNG (tidak mengganggu RNG utama).
                    if "has_door_to_door" not in row or pd.isna(
                        row.get("has_door_to_door")
                    ):
                        row["has_door_to_door"] = bool(
                            d2d_rng.random() < self.door_to_door_coverage
                        )
                    if "allow_burning" not in row or pd.isna(
                        row.get("allow_burning")
                    ):
                        row["allow_burning"] = bool(self.allow_burning_default)
                agent = HouseholdAgent(
                    self,
                    row,
                    neighbor_indices=neighbor_lists[idx],
                )
                self.household_agents.append(agent)
            self._build_neighbor_cache()
            self._initial_waste_total = float(
                sum(float(agent.current_waste_kg) for agent in self.household_agents)
            )

        self._build_nearby_tps_cache()
        self._initialize_v23_ledger()
        self._sn_means_cache: dict[str, float] | None = None
        if self.model_version == "v2.3":
            self._refresh_sn_means_cache()

        # --- DataCollector metrik harian ---
        self.datacollector = self._make_datacollector()

    def _make_datacollector(self) -> mesa.DataCollector:
        reporters = {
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
        if self.model_version == "v2.3":
            reporters.update(
                {
                    "direct_river_waste_kg": lambda m: float(
                        m.daily_direct_river_waste_kg
                    ),
                    "indirect_washoff_kg": lambda m: float(
                        m.daily_indirect_washoff_kg
                    ),
                    "river_waste_total_kg": lambda m: float(
                        m.daily_direct_river_waste_kg
                        + m.daily_indirect_washoff_kg
                    ),
                    "waste_to_tps_official_kg": lambda m: float(
                        m.daily_waste_to_tps_kg
                    ),
                    "tps_overflow_added_kg": lambda m: float(
                        m.daily_tps_overflow_added_kg
                    ),
                    "tps_overflow_pile_kg": lambda m: float(
                        sum(t.tps_overflow_pile_kg for t in m.tps_agents)
                    ),
                    "tps_overflow_collected_kg": lambda m: float(
                        m.daily_tps_overflow_collected_kg
                    ),
                    "drain_disposed_kg": lambda m: float(
                        m.daily_drain_disposed_kg
                    ),
                    "trapped_drain_stock_kg": lambda m: float(
                        sum(a.drain_stock_kg for a in m.household_agents)
                    ),
                    "trash_rack_captured_kg": lambda m: float(
                        m.daily_trash_rack_captured_kg
                    ),
                    "burned_waste_kg": lambda m: float(m.daily_burned_waste_kg),
                    "rain_intensity": lambda m: float(m.rain_intensity_today),
                    "mean_p_formal": lambda m: m._mean_p_formal(),
                    "mean_sn": lambda m: m._mean_sn("sn_formal"),
                    "mean_sn_formal": lambda m: m._mean_sn("sn_formal"),
                    "mean_sn_river": lambda m: m._mean_sn("sn_river"),
                    "mean_sn_drain": lambda m: m._mean_sn("sn_drain"),
                }
            )
        return mesa.DataCollector(model_reporters=reporters)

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
        self.norm_action_memory_days = max(
            0.0, _as_float(spatial.get("norm_action_memory_days", 14.0), 14.0)
        )
        self.norm_decay_half_life_days = max(
            0.0, _as_float(spatial.get("norm_decay_half_life_days", 7.0), 7.0)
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
        self.fallback_next_tps = bool(
            overflow_cfg.get("fallback_next_tps", False)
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
        self.burn_in_days = max(
            0, _as_int(simulation.get("burn_in_days", 0), 0)
        )
        self.randomize_initial_storage = bool(
            self.params.get(
                "randomize_initial_storage",
                simulation.get("randomize_initial_storage", True),
            )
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

        # ---------------------------------------------------------- v2.3 params
        self.drain_access_enabled = bool(
            self.params.get("drain_access_enabled", True)
        )
        ns = self._section("nested_softmax")
        self.nested_softmax = {
            "softmax_tau": _as_float(ns.get("softmax_tau", 6.0), 6.0),
            "delta_sungai": _as_float(ns.get("delta_sungai", -0.05), -0.05),
            "delta_selokan": _as_float(ns.get("delta_selokan", -0.25), -0.25),
            "delta_bakar": _as_float(ns.get("delta_bakar", -0.25), -0.25),
            "d_max_river_m": _as_float(ns.get("d_max_river_m", 200.0), 200.0),
            "lambda_tps_m": _as_float(ns.get("lambda_tps_m", 250.0), 250.0),
            "lambda_river_m": _as_float(ns.get("lambda_river_m", 100.0), 100.0),
            "lambda_drain_m": _as_float(ns.get("lambda_drain_m", 50.0), 50.0),
        }
        self.lambda_tps_m = self.nested_softmax["lambda_tps_m"]
        self.d_max_river_m = self.nested_softmax["d_max_river_m"]

        drainage = self._section("drainage")
        self.proxy_drain_road_m = _as_float(
            self.params.get(
                "proxy_drain_road_m", drainage.get("proxy_drain_road_m", 10.0)
            ),
            10.0,
        )
        self.local_dirty_ref_kg = max(
            1e-9,
            _as_float(
                self.params.get(
                    "local_dirty_ref_kg", drainage.get("local_dirty_ref_kg", 50.0)
                ),
                50.0,
            ),
        )
        self.dirty_env_alpha = _as_float(
            self.params.get(
                "dirty_env_alpha",
                drainage.get(
                    "dirty_env_alpha", decision.get("dirty_river_alpha", 0.2)
                ),
            ),
            decision.get("dirty_river_alpha", 0.2),
        )
        self.dirty_ref_kg_per_segment = max(
            1e-9,
            _as_float(
                self.params.get(
                    "dirty_ref_kg_per_segment",
                    drainage.get(
                        "dirty_ref_kg_per_segment",
                        river_cfg.get("dirty_ref_kg_per_segment", 100.0),
                    ),
                ),
                river_cfg.get("dirty_ref_kg_per_segment", 100.0),
            ),
        )

        rain_cfg = self._section("rain")
        self.rain_mode = str(
            self.params.get("rain_mode", rain_cfg.get("mode", "off")) or "off"
        ).strip().lower()
        self.rain_probability_per_day = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "rain_probability_per_day",
                        rain_cfg.get("probability_per_day", 0.25),
                    ),
                    0.25,
                ),
            ),
        )
        self.rain_intensity_min = max(
            0.0,
            _as_float(
                self.params.get(
                    "rain_intensity_min", rain_cfg.get("intensity_min", 0.3)
                ),
                0.3,
            ),
        )
        self.rain_intensity_max = max(
            self.rain_intensity_min,
            _as_float(
                self.params.get(
                    "rain_intensity_max", rain_cfg.get("intensity_max", 1.0)
                ),
                1.0,
            ),
        )
        self.rain_default_intensity = max(
            0.0,
            _as_float(
                self.params.get(
                    "rain_default_intensity", rain_cfg.get("default_intensity", 0.0)
                ),
                0.0,
            ),
        )
        self.washoff_base_rate = max(
            0.0,
            _as_float(
                self.params.get(
                    "washoff_base_rate", rain_cfg.get("washoff_base_rate", 0.40)
                ),
                0.40,
            ),
        )
        self.washoff_slope_gain = max(
            0.0,
            _as_float(
                self.params.get(
                    "washoff_slope_gain", rain_cfg.get("washoff_slope_gain", 5.0)
                ),
                5.0,
            ),
        )
        self.overflow_washoff_rate = max(
            0.0,
            _as_float(
                self.params.get(
                    "overflow_washoff_rate", rain_cfg.get("overflow_washoff_rate", 0.25)
                ),
                0.25,
            ),
        )
        self.overflow_cleanup_ratio = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "overflow_cleanup_ratio",
                        rain_cfg.get("overflow_cleanup_ratio", 1.0),
                    ),
                    1.0,
                ),
            ),
        )
        self.trash_rack_efficiency = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "trash_rack_efficiency",
                        rain_cfg.get("trash_rack_efficiency", 0.0),
                    ),
                    0.0,
                ),
            ),
        )

        river_visual = self._section("river_visual")
        self.river_visual_flush_rate = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "river_visual_flush_rate",
                        river_visual.get("flush_rate", 0.15),
                    ),
                    0.15,
                ),
            ),
        )
        drainage_cleanup = self._section("drainage_cleanup")
        self.drain_cleanup_rate = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "drain_cleanup_rate", drainage_cleanup.get("rate", 0.0)
                    ),
                    0.0,
                ),
            ),
        )

        zone_profiles = self._section("zone_profiles")
        zprofile = zone_profiles.get(self.zone_type, {})
        if not isinstance(zprofile, dict):
            zprofile = {}
        self.door_to_door_coverage = max(
            0.0,
            min(
                1.0,
                _as_float(
                    self.params.get(
                        "door_to_door_coverage",
                        zprofile.get("door_to_door_coverage", 0.0),
                    ),
                    0.0,
                ),
            ),
        )
        self.allow_burning_default = bool(zprofile.get("allow_burning", False))

        adaptive = self._section("adaptive_attitude")
        self.adaptive_attitude_enabled = bool(adaptive.get("enabled", False))
        self.eta_att = max(0.0, _as_float(adaptive.get("eta_att", 0.02), 0.02))

    # ------------------------------------------------------------- v2.3 init
    def _prepare_rain_schedule(self) -> None:
        """Bangkitkan jadwal hujan harian via sub-RNG ``seed + 20_000``."""
        n_days = 10000
        schedule = np.zeros(n_days, dtype=float)
        if self.model_version == "v2.3":
            if self.rain_mode == "constant":
                schedule[:] = float(self.rain_default_intensity)
            elif self.rain_mode == "stochastic":
                rng = np.random.default_rng(int(self.seed) + 20_000)
                wet = rng.random(n_days) < self.rain_probability_per_day
                intensities = rng.uniform(
                    self.rain_intensity_min, self.rain_intensity_max, n_days
                )
                schedule = np.where(wet, intensities, 0.0)
        schedule[0] = 0.0
        self.rain_schedule = schedule

    def rain_intensity_for_day(self, day: int) -> float:
        if self.model_version != "v2.3":
            return 0.0
        try:
            idx = int(day)
        except (TypeError, ValueError):
            return 0.0
        if 0 <= idx < len(self.rain_schedule):
            return float(self.rain_schedule[idx])
        return 0.0

    def _build_nearby_tps_cache(self) -> None:
        """Pre-cache TPS dalam radius Euclidean <= neighbor_radius_m per agen."""
        radius = float(getattr(self, "neighbor_radius_m", 40.0))
        cache: list[tuple[TPSAgent, ...]] = []
        for agent in getattr(self, "household_agents", []):
            nearby: list[TPSAgent] = []
            apos = getattr(agent, "pos", None)
            for tps in getattr(self, "tps_agents", []):
                tpos = getattr(tps, "pos", None)
                if apos is None or tpos is None:
                    continue
                try:
                    dist = math.hypot(
                        float(apos[0]) - float(tpos[0]),
                        float(apos[1]) - float(tpos[1]),
                    )
                except (TypeError, ValueError, IndexError):
                    continue
                if math.isfinite(dist) and dist <= radius:
                    nearby.append(tps)
            cache.append(tuple(nearby))
        self._nearby_tps_cache = cache
        self._household_index = {
            id(agent): idx for idx, agent in enumerate(getattr(self, "household_agents", []))
        }

    def _initialize_v23_ledger(self) -> None:
        households = getattr(self, "household_agents", [])
        tps_agents = getattr(self, "tps_agents", [])
        self._initial_home_storage_kg = float(
            sum(float(a.current_waste_kg) for a in households)
        )
        self._initial_tps_bin_kg = float(
            sum(float(t.current_load_kg) for t in tps_agents)
        )
        self._initial_tps_overflow_pile_kg = float(
            sum(float(t.tps_overflow_pile_kg) for t in tps_agents)
        )
        self._initial_drain_stock_kg = float(
            sum(float(a.drain_stock_kg) for a in households)
        )
        self._initial_waste_total = self._initial_home_storage_kg
        self._gen_cum = 0.0
        self._tps_collected_cum = 0.0
        self._overflow_collected_cum = 0.0
        self._direct_river_cum = 0.0
        self._indirect_washoff_cum = 0.0
        self._trash_rack_captured_cum = 0.0
        self._burned_cum = 0.0
        self._drain_cleaned_cum = 0.0
        self._tps_overflow_added_cum = 0.0
        self.river_visual_load_kg = {
            str(sid): 0.0 for sid in getattr(self, "river_segment_ids", [])
        }
        self.mass_balance_error_daily: dict[int, float] = {}
        self.last_mass_balance_error: float = 0.0

    def mass_balance_error(self) -> float:
        """Selisih (LHS - RHS) neraca massa kumulatif PRD v2.3 §6.6."""
        households = getattr(self, "household_agents", [])
        tps_agents = getattr(self, "tps_agents", [])
        lhs = (
            float(getattr(self, "_initial_home_storage_kg", 0.0))
            + float(getattr(self, "_initial_tps_bin_kg", 0.0))
            + float(getattr(self, "_initial_tps_overflow_pile_kg", 0.0))
            + float(getattr(self, "_initial_drain_stock_kg", 0.0))
            + float(getattr(self, "_gen_cum", 0.0))
        )
        rhs = (
            float(getattr(self, "_tps_collected_cum", 0.0))
            + float(sum(float(t.current_load_kg) for t in tps_agents))
            + float(getattr(self, "_overflow_collected_cum", 0.0))
            + float(sum(float(t.tps_overflow_pile_kg) for t in tps_agents))
            + float(getattr(self, "_direct_river_cum", 0.0))
            + float(getattr(self, "_indirect_washoff_cum", 0.0))
            + float(getattr(self, "_trash_rack_captured_cum", 0.0))
            + float(getattr(self, "_drain_cleaned_cum", 0.0))
            + float(getattr(self, "_burned_cum", 0.0))
            + float(sum(float(a.current_waste_kg) for a in households))
            + float(sum(float(a.drain_stock_kg) for a in households))
        )
        return float(lhs - rhs)

    # ----------------------------------------------------------- river helper
    def _geometry_point(self, geom) -> tuple[float, float] | None:
        """Ambil titik representatif (x, y) dari geometri; None bila tidak valid."""
        if geom is None:
            return None
        try:
            if pd.isna(geom):
                return None
        except (TypeError, ValueError):
            pass
        try:
            if getattr(geom, "is_empty", False):
                return None
            point = geom if geom.geom_type == "Point" else geom.representative_point()
            x, y = float(point.x), float(point.y)
            if math.isfinite(x) and math.isfinite(y):
                return (x, y)
        except Exception as exc:
            logger.debug("Geometri sungai tidak bisa diambil titiknya: %s", exc)
            return None
        return None

    def _prepare_river_topology(self) -> None:
        self.river_segment_centroids = {}
        if self.river_bottleneck is None or len(self.river_bottleneck) == 0:
            if self.river_bottleneck is not None:
                self.river_bottleneck = self.river_bottleneck.copy()
            self.river_segment_ids = []
            self.downstream_map = {}
            self.river_waste_local_kg = {}
            self.daily_river_local_kg = {}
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
        geometry_values = (
            rb.geometry.tolist() if hasattr(rb, "geometry") else [None] * len(rb)
        )

        ids: list[str] = []
        downstream: dict[str, str | None] = {}
        for raw_sid, raw_down, geom in zip(
            seg_values, downstream_values, geometry_values
        ):
            sid = _clean_id(raw_sid)
            if sid is None:
                continue
            ids.append(sid)
            downstream[sid] = _clean_id(raw_down)
            point = self._geometry_point(geom)
            if point is not None:
                self.river_segment_centroids[sid] = point

        self.river_segment_ids = list(dict.fromkeys(ids))
        self.downstream_map = downstream
        self.river_waste_local_kg = {sid: 0.0 for sid in self.river_segment_ids}
        self.daily_river_local_kg = {sid: 0.0 for sid in self.river_segment_ids}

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
        self.daily_p_tps_weight_sum = 0.0
        self.daily_p_tps_weight_total = 0.0
        # --- metrik harian v2.3 ---
        self.daily_direct_river_waste_kg = 0.0
        self.daily_indirect_washoff_kg = 0.0
        self.daily_tps_overflow_added_kg = 0.0
        self.daily_tps_overflow_collected_kg = 0.0
        self.daily_tps_bin_collected_kg = 0.0
        self.daily_drain_disposed_kg = 0.0
        self.daily_burned_waste_kg = 0.0
        self.daily_trash_rack_captured_kg = 0.0
        self.daily_generated_kg = 0.0
        self.daily_drain_cleaned_kg = 0.0
        self.rain_intensity_today = 0.0
        self._daily_tps_overflow_collected_by_tps: dict[str, float] = {}
        self.daily_river_local_kg = {
            str(sid): 0.0 for sid in getattr(self, "river_segment_ids", [])
        }
        self.daily_direct_river_local_kg = {
            str(sid): 0.0 for sid in getattr(self, "river_segment_ids", [])
        }
        self.daily_indirect_river_local_kg = {
            str(sid): 0.0 for sid in getattr(self, "river_segment_ids", [])
        }
        self.daily_river_inflow_kg = {
            str(sid): 0.0 for sid in getattr(self, "river_segment_ids", [])
        }
        for tps in getattr(self, "tps_agents", ()):
            reset = getattr(tps, "reset_daily_stats", None)
            if callable(reset):
                reset()

    def get_tps(self, tps_id: str | None) -> TPSAgent | None:
        if tps_id is None:
            return None
        return self.tps_agents_by_id.get(str(tps_id))

    def record_p_tps(self, probability: float, weight: float = 1.0) -> None:
        self.daily_p_tps_sum += float(probability)
        self.daily_p_tps_count += 1
        w = float(weight) if weight and weight > 0.0 else 1.0
        self.daily_p_tps_weight_sum += float(probability) * w
        self.daily_p_tps_weight_total += w

    def record_generation(self, waste_kg: float) -> None:
        amount = max(0.0, float(waste_kg))
        self.daily_generated_kg += amount
        self._gen_cum += amount

    def record_tps_pickup(
        self, tps: TPSAgent, bin_collected_kg: float, overflow_collected_kg: float
    ) -> None:
        bin_kg = max(0.0, float(bin_collected_kg))
        overflow_kg = max(0.0, float(overflow_collected_kg))
        self._tps_collected_cum += bin_kg
        self._overflow_collected_cum += overflow_kg
        self.daily_tps_bin_collected_kg += bin_kg
        self.daily_tps_overflow_collected_kg += overflow_kg
        tid = str(getattr(tps, "tps_id", ""))
        self._daily_tps_overflow_collected_by_tps[tid] = (
            self._daily_tps_overflow_collected_by_tps.get(tid, 0.0) + overflow_kg
        )

    def _emit_event(
        self,
        *,
        action: str,
        weight: float,
        waste_kg: float,
        agent=None,
        target_type: str | None,
        target_id: str | None,
        target_xy=None,
        is_fallback: bool = False,
    ) -> None:
        if not (self.telemetry_enabled and not self._in_burn_in):
            return
        x = y = None
        if agent is not None:
            pos = getattr(agent, "pos", None)
            if pos is not None:
                try:
                    px, py = float(pos[0]), float(pos[1])
                    if math.isfinite(px) and math.isfinite(py):
                        x, y = px, py
                except (TypeError, ValueError, IndexError) as exc:
                    logger.debug("Koordinat agen telemetry tidak valid: %s", exc)
        tx = ty = None
        if target_xy is not None:
            try:
                px, py = float(target_xy[0]), float(target_xy[1])
                if math.isfinite(px) and math.isfinite(py):
                    tx, ty = px, py
            except (TypeError, ValueError, IndexError) as exc:
                logger.debug("Koordinat target telemetry tidak valid: %s", exc)
        self._event_seq += 1
        self._telemetry_events.append(
            {
                "day": int(self.day),
                "seq": int(self._event_seq),
                "agent_id": getattr(agent, "unique_id", None)
                if agent is not None
                else None,
                "building_id": getattr(agent, "building_id", None)
                if agent is not None
                else None,
                "weight": float(weight),
                "house_count": float(weight),
                "action": str(action),
                "waste_kg": float(waste_kg),
                "target_type": target_type,
                "target_id": _clean_id(target_id),
                "is_fallback": bool(is_fallback),
                "x": x,
                "y": y,
                "target_x": tx,
                "target_y": ty,
            }
        )

    def record_tps_disposal(
        self,
        weight: float,
        waste_kg: float,
        agent=None,
        tps_id: str | None = None,
        is_fallback: bool = False,
    ) -> None:
        self.daily_waste_to_tps_kg += float(waste_kg)
        self.daily_tps_disposals += float(weight)
        target_id = _clean_id(tps_id)
        target_xy = None
        tps = self.get_tps(target_id)
        if tps is not None:
            target_xy = getattr(tps, "pos", None)
        self._emit_event(
            action="tps",
            weight=weight,
            waste_kg=waste_kg,
            agent=agent,
            target_type="tps",
            target_id=target_id,
            target_xy=target_xy,
            is_fallback=is_fallback,
        )

    def record_river_disposal(
        self,
        weight: float,
        waste_kg: float,
        segment_id: str | None = None,
        agent=None,
        is_overflow: bool = False,
    ) -> None:
        amount = float(waste_kg)
        self.daily_waste_to_river_kg += amount
        self.daily_river_disposals += float(weight)
        if self.model_version == "v2.3":
            self._direct_river_cum += amount
            self.daily_direct_river_waste_kg += amount
        seg = _clean_id(segment_id)
        if seg is not None:
            self.river_waste_local_kg[seg] = self.river_waste_local_kg.get(seg, 0.0) + amount
            self.daily_river_local_kg[seg] = self.daily_river_local_kg.get(
                seg, 0.0
            ) + amount
            if self.model_version == "v2.3":
                self.daily_river_inflow_kg[seg] = (
                    self.daily_river_inflow_kg.get(seg, 0.0) + amount
                )
                self.daily_direct_river_local_kg[seg] = (
                    self.daily_direct_river_local_kg.get(seg, 0.0) + amount
                )
        target_xy = self.river_segment_centroids.get(seg) if seg is not None else None
        action = "overflow" if is_overflow else "river"
        self._emit_event(
            action=action,
            weight=weight,
            waste_kg=waste_kg,
            agent=agent,
            target_type="river",
            target_id=seg,
            target_xy=target_xy,
            is_fallback=False,
        )

    def record_overflow(self, weight: float, waste_kg: float) -> None:
        self.daily_overflow_events += float(weight)
        self.daily_overflow_waste_kg += float(waste_kg)

    def record_tps_overflow(
        self,
        weight: float,
        waste_kg: float,
        tps: TPSAgent | None = None,
        agent=None,
        segment_id: str | None = None,
    ) -> None:
        """Catat kelebihan kapasitas TPS sebagai tumpukan overflow (bukan sungai)."""
        amount = max(0.0, float(waste_kg))
        self.daily_tps_overflow_added_kg += amount
        self._tps_overflow_added_cum += amount
        self.daily_overflow_events += float(weight)
        self.daily_overflow_waste_kg += amount
        target_xy = getattr(tps, "pos", None) if tps is not None else None
        self._emit_event(
            action="tps_overflow",
            weight=weight,
            waste_kg=amount,
            agent=agent,
            target_type="tps",
            target_id=getattr(tps, "tps_id", None),
            target_xy=target_xy,
            is_fallback=False,
        )

    def record_drain_disposal(
        self,
        weight: float,
        waste_kg: float,
        agent=None,
        segment_id: str | None = None,
    ) -> None:
        amount = max(0.0, float(waste_kg))
        self.daily_drain_disposed_kg += amount
        target_id = _clean_id(segment_id)
        target_xy = (
            self.river_segment_centroids.get(target_id) if target_id is not None else None
        )
        self._emit_event(
            action="drain",
            weight=weight,
            waste_kg=amount,
            agent=agent,
            target_type="drain",
            target_id=target_id,
            target_xy=target_xy,
            is_fallback=False,
        )

    def record_burn_disposal(self, weight: float, waste_kg: float, agent=None) -> None:
        amount = max(0.0, float(waste_kg))
        self.daily_burned_waste_kg += amount
        self._burned_cum += amount
        self._emit_event(
            action="burn",
            weight=weight,
            waste_kg=amount,
            agent=agent,
            target_type="burn",
            target_id=None,
            target_xy=None,
            is_fallback=False,
        )

    def fallback_tps_candidates(self, agent) -> list[TPSAgent]:
        """Kandidat TPS lain diurutkan jarak posisi agent (deterministik)."""
        if not self.tps_agents:
            return []
        pos = getattr(agent, "pos", None)
        primary = _clean_id(getattr(agent, "nearest_tps_id", None))
        scored: list[tuple[float, int, TPSAgent]] = []
        for order, tps in enumerate(self.tps_agents):
            if primary is not None and str(tps.tps_id) == primary:
                continue
            distance = float("inf")
            tpos = getattr(tps, "pos", None)
            if pos is not None and tpos is not None:
                try:
                    dx = float(pos[0]) - float(tpos[0])
                    dy = float(pos[1]) - float(tpos[1])
                    value = math.hypot(dx, dy)
                    if math.isfinite(value):
                        distance = value
                except (TypeError, ValueError, IndexError):
                    distance = float("inf")
            scored.append((distance, int(order), tps))
        scored.sort(key=lambda item: (item[0], item[1]))
        return [tps for _, _, tps in scored]

    def _mean_p_tps(self) -> float:
        if self.daily_p_tps_count <= 0:
            return 0.0
        return float(self.daily_p_tps_sum / self.daily_p_tps_count)

    def _mean_p_formal(self) -> float:
        total = float(getattr(self, "daily_p_tps_weight_total", 0.0))
        if total > 0.0:
            return float(self.daily_p_tps_weight_sum / total)
        return self._mean_p_tps()

    def _refresh_sn_means_cache(self) -> None:
        agents = getattr(self, "household_agents", [])
        if not agents:
            self._sn_means_cache = {}
            return
        weight_total = 0.0
        totals = {"sn_formal": 0.0, "sn_river": 0.0, "sn_drain": 0.0, "sn_burn": 0.0}
        for agent in agents:
            w = float(getattr(agent, "weight", 1.0) or 1.0)
            weight_total += w
            totals["sn_formal"] += float(getattr(agent, "sn_formal", 0.0)) * w
            totals["sn_river"] += float(getattr(agent, "sn_river", 0.0)) * w
            totals["sn_drain"] += float(getattr(agent, "sn_drain", 0.0)) * w
            totals["sn_burn"] += float(getattr(agent, "sn_burn", 0.0)) * w
        if weight_total <= 0.0:
            self._sn_means_cache = {key: 0.0 for key in totals}
            return
        inv = 1.0 / weight_total
        self._sn_means_cache = {key: float(val * inv) for key, val in totals.items()}

    def _mean_sn(self, attr: str) -> float:
        cache = getattr(self, "_sn_means_cache", None)
        if cache is not None and attr in cache:
            return cache[attr]
        agents = getattr(self, "household_agents", [])
        if not agents:
            return 0.0
        weight_total = 0.0
        value_sum = 0.0
        for agent in agents:
            w = float(getattr(agent, "weight", 1.0) or 1.0)
            value_sum += float(getattr(agent, attr, 0.0)) * w
            weight_total += w
        if weight_total <= 0.0:
            return 0.0
        return float(value_sum / weight_total)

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
        except Exception as exc:
            logger.debug(
                "Ekstraksi koordinat vektor gagal, fallback per-geometri: %s", exc
            )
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

    def _build_neighbor_cache(self) -> None:
        """Cache daftar tetangga + bobotnya untuk update norma sosial."""
        n = len(self.household_agents)
        cache = []
        for agent in self.household_agents:
            neighbors = tuple(
                (self.household_agents[j], max(0.0, self.household_agents[j].weight))
                for j in agent.neighbor_indices
                if 0 <= j < n
            )
            total_weight = sum(weight for _, weight in neighbors)
            cache.append((neighbors, total_weight))
        self._neighbor_cache = cache

    # ------------------------------------------------- v2.3 norms & dirtiness
    def compute_c_sungai(self, agent) -> float:
        seg = getattr(agent, "nearest_river_segment_id", None)
        if seg is None:
            return 0.0
        load = float(self.river_visual_load_kg.get(str(seg), 0.0))
        ratio = load / self.dirty_ref_kg_per_segment
        return float(min(1.0, max(0.0, ratio)))

    def compute_local_dirty_load(self, agent) -> float:
        """W_lokal_i = drain_stock_i + tetangga<=40m + overflow pile TPS<=40m."""
        total = float(getattr(agent, "drain_stock_kg", 0.0))
        idx = getattr(self, "_household_index", {}).get(id(agent))
        if idx is not None:
            cache = getattr(self, "_neighbor_cache", [])
            if idx < len(cache):
                neighbors, _ = cache[idx]
                for nb, _weight in neighbors:
                    total += float(getattr(nb, "drain_stock_kg", 0.0))
            nearby_tps = getattr(self, "_nearby_tps_cache", [])
            if idx < len(nearby_tps):
                for tps in nearby_tps[idx]:
                    total += float(getattr(tps, "tps_overflow_pile_kg", 0.0))
        return float(max(0.0, total))

    def compute_c_lokal(self, agent) -> float:
        ratio = self.compute_local_dirty_load(agent) / self.local_dirty_ref_kg
        return float(min(1.0, max(0.0, ratio)))

    def _v23_active_informal_options(self, agent) -> list[str]:
        options = ["drain"]
        if (
            getattr(agent, "nearest_river_segment_id", None) is not None
            and math.isfinite(float(getattr(agent, "d_eff_sungai", float("inf"))))
            and float(getattr(agent, "d_eff_sungai", float("inf")))
            <= self.d_max_river_m
        ):
            options.append("river")
        if bool(getattr(agent, "allow_burning", False)):
            options.append("burn")
        return options

    def _update_subjective_norms_v23(self) -> None:
        agents = self.household_agents
        n = len(agents)
        if n == 0:
            return
        cache = getattr(self, "_neighbor_cache", None)
        if cache is None or len(cache) != n:
            self._build_neighbor_cache()
            cache = self._neighbor_cache

        alpha = self.dirty_env_alpha
        current_day = int(self.day)
        d_max = self.d_max_river_m
        memory_days = self.norm_action_memory_days
        half_life = self.norm_decay_half_life_days
        dirty_ref = self.dirty_ref_kg_per_segment
        local_ref = self.local_dirty_ref_kg
        loads = self.river_visual_load_kg
        adaptive = bool(getattr(self, "adaptive_attitude_enabled", False))
        eta = float(getattr(self, "eta_att", 0.02))

        drain = [float(a.drain_stock_kg) for a in agents]
        weights_arr = [max(0.0, float(a.weight)) for a in agents]
        last_days: list[int | None] = []
        has_shares: list[bool] = []
        sh_tps: list[float] = []
        sh_river: list[float] = []
        sh_drain: list[float] = []
        sh_burn: list[float] = []
        for a in agents:
            ld = a.last_action_day
            if ld is None:
                last_days.append(None)
            else:
                try:
                    last_days.append(int(ld))
                except (TypeError, ValueError):
                    last_days.append(0)
            shares = a.last_action_shares
            if shares:
                has_shares.append(True)
                sh_tps.append(float(shares.get("tps", 0.0)))
                sh_river.append(float(shares.get("river", 0.0)))
                sh_drain.append(float(shares.get("drain", 0.0)))
                sh_burn.append(float(shares.get("burn", 0.0)))
            else:
                has_shares.append(False)
                sh_tps.append(0.0)
                sh_river.append(0.0)
                sh_drain.append(0.0)
                sh_burn.append(0.0)

        # c_lokal precomputed sekali per update (O(n * derajat)).
        tps_index = {id(t): i for i, t in enumerate(self.tps_agents)}
        pile = [float(t.tps_overflow_pile_kg) for t in self.tps_agents]
        nearby = getattr(self, "_nearby_tps_cache", [])
        c_lokal_arr = [0.0] * n
        for idx, agent in enumerate(agents):
            total = drain[idx]
            for j in agent.neighbor_indices:
                if 0 <= j < n:
                    total += drain[j]
            if idx < len(nearby):
                for tps in nearby[idx]:
                    ti = tps_index.get(id(tps))
                    if ti is not None:
                        total += pile[ti]
            ratio = max(0.0, total) / local_ref
            c_lokal_arr[idx] = 1.0 if ratio >= 1.0 else (0.0 if ratio <= 0.0 else ratio)

        river_cache: dict[str, float] = {}
        for idx, agent in enumerate(agents):
            omega_total = 0.0
            w_tps = w_river = w_drain = w_burn = 0.0
            for j in agent.neighbor_indices:
                if j < 0 or j >= n:
                    continue
                last_day = last_days[j]
                if last_day is None or not has_shares[j]:
                    continue
                age = current_day - last_day
                if age < 0:
                    age = 0
                if memory_days > 0.0 and age > memory_days:
                    continue
                if half_life > 0.0 and age > 0:
                    decay = 0.5 ** (age / half_life)
                else:
                    decay = 1.0
                omega = weights_arr[j] * decay
                if omega <= 0.0:
                    continue
                omega_total += omega
                w_tps += omega * sh_tps[j]
                w_river += omega * sh_river[j]
                w_drain += omega * sh_drain[j]
                w_burn += omega * sh_burn[j]

            if omega_total > 0.0:
                inv = 1.0 / omega_total
                f_tps = w_tps * inv
                f_river = w_river * inv
                f_drain = w_drain * inv
                f_burn = w_burn * inv
            else:
                f_tps = 0.5
                f_river = f_drain = f_burn = 0.0
                options = ["drain"]
                d_river = float(agent.d_eff_sungai)
                if (
                    agent.nearest_river_segment_id is not None
                    and math.isfinite(d_river)
                    and d_river <= d_max
                ):
                    options.append("river")
                if agent.allow_burning:
                    options.append("burn")
                share = 0.5 / len(options)
                for key in options:
                    if key == "river":
                        f_river = share
                    elif key == "drain":
                        f_drain = share
                    elif key == "burn":
                        f_burn = share

            seg = agent.nearest_river_segment_id
            if seg is None:
                c_sungai = 0.0
            else:
                seg_key = str(seg)
                c_sungai = river_cache.get(seg_key)
                if c_sungai is None:
                    ratio = float(loads.get(seg_key, 0.0)) / dirty_ref
                    c_sungai = (
                        1.0 if ratio >= 1.0 else (0.0 if ratio <= 0.0 else ratio)
                    )
                    river_cache[seg_key] = c_sungai
            c_lokal = c_lokal_arr[idx]
            d_river = float(agent.d_eff_sungai)
            c_env = (
                (c_sungai if c_sungai >= c_lokal else c_lokal)
                if math.isfinite(d_river) and d_river <= d_max
                else c_lokal
            )
            sn_formal = f_tps - alpha * c_env
            sn_river = f_river + alpha * c_sungai
            sn_drain = f_drain + alpha * c_lokal
            sn_burn = f_burn
            sn_formal = 0.0 if sn_formal <= 0.0 else (1.0 if sn_formal >= 1.0 else sn_formal)
            sn_river = 0.0 if sn_river <= 0.0 else (1.0 if sn_river >= 1.0 else sn_river)
            sn_drain = 0.0 if sn_drain <= 0.0 else (1.0 if sn_drain >= 1.0 else sn_drain)
            sn_burn = 0.0 if sn_burn <= 0.0 else (1.0 if sn_burn >= 1.0 else sn_burn)
            agent.sn_formal = float(sn_formal)
            agent.sn_river = float(sn_river)
            agent.sn_drain = float(sn_drain)
            agent.sn_burn = float(sn_burn)
            agent.subjective_norm = float(sn_formal)
            if adaptive:
                agent.attitude = float(
                    min(1.0, max(0.0, agent.attitude + eta * (sn_formal - agent.attitude)))
                )
        self._refresh_sn_means_cache()

    def update_subjective_norms(self) -> None:
        """SN_i(t) = max(0, komponen tetangga berbobot - alpha * C_sungai)."""
        if self.model_version == "v2.3":
            self._update_subjective_norms_v23()
            return
        n = len(self.household_agents)
        if n == 0:
            return

        cache = getattr(self, "_neighbor_cache", None)
        if cache is None or len(cache) != n:
            self._build_neighbor_cache()
            cache = self._neighbor_cache

        cumulative = self.compute_cumulative_river_waste()
        dirty_ref = (
            self.dirty_ref_kg_per_segment
            if self.dirty_ref_kg_per_segment > 0.0
            else 100.0
        )
        alpha = self.dirty_river_alpha

        for idx, agent in enumerate(self.household_agents):
            neighbors, _total_weight = cache[idx]

            if not neighbors:
                neighbor_component = 0.5
            else:
                active_weight = 0.0
                tps_weight = 0.0
                current_day = int(self.day)
                for nb, weight in neighbors:
                    action = nb.last_action
                    if action not in ("tps", "river"):
                        continue
                    age = 0
                    last_day = getattr(nb, "last_action_day", None)
                    if last_day is not None:
                        try:
                            age = max(0, current_day - int(last_day))
                        except (TypeError, ValueError):
                            age = 0
                    if (
                        self.norm_action_memory_days > 0.0
                        and age > self.norm_action_memory_days
                    ):
                        continue
                    decay = 1.0
                    if self.norm_decay_half_life_days > 0.0 and age > 0:
                        decay = 0.5 ** (age / self.norm_decay_half_life_days)
                    effective_weight = float(weight) * float(decay)
                    if effective_weight <= 0.0:
                        continue
                    active_weight += effective_weight
                    if action == "tps":
                        tps_weight += effective_weight
                neighbor_component = (
                    tps_weight / active_weight if active_weight > 0.0 else 0.5
                )

            seg = agent.nearest_river_segment_id
            if seg is None:
                c_river = 0.0
            else:
                waste = float(cumulative.get(str(seg), 0.0))
                ratio = waste / dirty_ref
                if ratio <= 0.0:
                    c_river = 0.0
                elif ratio >= 1.0:
                    c_river = 1.0
                else:
                    c_river = ratio

            sn = neighbor_component - alpha * c_river
            if sn <= 0.0:
                sn = 0.0
            elif sn > 1.0:
                sn = 1.0
            agent.subjective_norm = float(sn)

    # ---------------------------------------------------- v2.3 rain & visual
    def _route_indirect_washoff(self, wash_kg: float, segment_id: str) -> None:
        amount = max(0.0, float(wash_kg))
        if amount <= 0.0:
            return
        captured = amount * self.trash_rack_efficiency
        indirect = amount - captured
        if captured > 0.0:
            self.daily_trash_rack_captured_kg += captured
            self._trash_rack_captured_cum += captured
        if indirect > 0.0:
            seg = str(segment_id)
            self.daily_indirect_washoff_kg += indirect
            self._indirect_washoff_cum += indirect
            self.daily_waste_to_river_kg += indirect
            self.river_waste_local_kg[seg] = (
                self.river_waste_local_kg.get(seg, 0.0) + indirect
            )
            self.daily_river_local_kg[seg] = (
                self.daily_river_local_kg.get(seg, 0.0) + indirect
            )
            self.daily_river_inflow_kg[seg] = (
                self.daily_river_inflow_kg.get(seg, 0.0) + indirect
            )
            self.daily_indirect_river_local_kg[seg] = (
                self.daily_indirect_river_local_kg.get(seg, 0.0) + indirect
            )

    def _apply_rain_washoff_v23(self) -> None:
        rain = float(getattr(self, "rain_intensity_today", 0.0) or 0.0)
        if rain <= 0.0:
            return
        for agent in getattr(self, "household_agents", []):
            stock = float(getattr(agent, "drain_stock_kg", 0.0))
            if stock <= 0.0:
                continue
            seg = getattr(agent, "drain_target_river_segment_id", None)
            if seg is None:
                continue
            slope = max(0.0, float(getattr(agent, "drain_slope_proxy", 0.0)))
            frac = self.washoff_base_rate * rain * (1.0 + self.washoff_slope_gain * slope)
            frac = min(1.0, max(0.0, frac))
            wash = stock * frac
            if wash <= 0.0:
                continue
            agent.drain_stock_kg = max(0.0, stock - wash)
            self._route_indirect_washoff(wash, str(seg))

        for tps in getattr(self, "tps_agents", []):
            pile = float(getattr(tps, "tps_overflow_pile_kg", 0.0))
            if pile <= 0.0:
                continue
            seg = getattr(tps, "overflow_target_river_segment_id", None)
            if seg is None:
                continue
            frac = min(1.0, max(0.0, self.overflow_washoff_rate * rain))
            wash = pile * frac
            if wash <= 0.0:
                continue
            tps.tps_overflow_pile_kg = max(0.0, pile - wash)
            self._route_indirect_washoff(wash, str(seg))

    def _update_river_visual_v23(self) -> None:
        flush = float(self.river_visual_flush_rate)
        for sid in self.river_segment_ids:
            prev = float(self.river_visual_load_kg.get(sid, 0.0))
            inflow = float(self.daily_river_inflow_kg.get(sid, 0.0))
            self.river_visual_load_kg[sid] = (1.0 - flush) * prev + inflow

    def _apply_drain_cleanup_v23(self) -> None:
        rate = float(self.drain_cleanup_rate)
        if rate <= 0.0:
            return
        for agent in getattr(self, "household_agents", []):
            stock = float(getattr(agent, "drain_stock_kg", 0.0))
            if stock <= 0.0:
                continue
            removed = stock * rate
            agent.drain_stock_kg = max(0.0, stock - removed)
            self.daily_drain_cleaned_kg += removed
            self._drain_cleaned_cum += removed

    def _verify_mass_balance_v23(self) -> None:
        error = self.mass_balance_error()
        self.last_mass_balance_error = float(error)
        self.mass_balance_error_daily[int(self.day)] = float(error)
        if abs(error) > 1e-6:
            logger.warning(
                "Mass balance error hari %d sebesar %.6g kg", int(self.day), error
            )

    # -------------------------------------------------------------- lifecycle
    def _record_daily_telemetry(self) -> None:
        day = int(self.day)
        for tps in self.tps_agents:
            self._tps_daily_rows.append(
                {
                    "day": day,
                    "tps_id": tps.tps_id,
                    "capacity_kg": float(tps.capacity_kg),
                    "load_kg": float(tps.current_load_kg),
                    "utilization_ratio": float(tps.utilization_ratio()),
                    "status": tps.status_label(self.near_full_ratio, self.full_ratio),
                    "accepted_kg": float(tps.daily_accepted_kg),
                    "rejected_events": int(tps.daily_rejected_count),
                    "pickup_events": int(1 if tps.emptied_today else 0),
                    "tps_overflow_pile_kg": float(tps.tps_overflow_pile_kg),
                    "tps_overflow_collected_kg": float(
                        getattr(tps, "daily_overflow_collected_kg", 0.0)
                    ),
                }
            )
        if self.river_segment_ids:
            cumulative = self.compute_cumulative_river_waste()
            for sid in self.river_segment_ids:
                self._river_daily_rows.append(
                    {
                        "day": day,
                        "segment_id": sid,
                        "local_waste_kg": float(
                            self.river_waste_local_kg.get(sid, 0.0)
                        ),
                        "local_waste_kg_daily": float(
                            self.daily_river_local_kg.get(sid, 0.0)
                        ),
                        "cumulative_waste_kg": float(cumulative.get(sid, 0.0)),
                        "direct_river_waste_kg": float(
                            self.daily_direct_river_local_kg.get(sid, 0.0)
                        ),
                        "indirect_washoff_kg": float(
                            self.daily_indirect_river_local_kg.get(sid, 0.0)
                        ),
                    }
                )

    def _advance_day(self) -> None:
        self.day += 1
        self.time = float(self.day)
        self._reset_daily_metrics()
        self.rain_intensity_today = self.rain_intensity_for_day(int(self.day))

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

        interval = self.norm_update_interval_days
        if self.model_version == "v2.3":
            # 3) Hujan & wash-off (hanya jika R_rain(day) > 0).
            self._apply_rain_washoff_v23()
            # 4) Visual decay sungai, cleanup drain, dan update norma berkala.
            self._update_river_visual_v23()
            self._apply_drain_cleanup_v23()
            if interval > 0 and self.day % interval == 0:
                self.update_subjective_norms()
            # 5) Verifikasi mass balance harian.
            self._verify_mass_balance_v23()
        else:
            # 3) Update norma sosial mingguan (jalur v1.5).
            if interval > 0 and self.day % interval == 0:
                self.update_subjective_norms()

        # Kumpulkan metrik harian (kecuali masa burn-in).
        if self._in_burn_in:
            return
        self.datacollector.collect(self)
        if self.telemetry_enabled:
            self._record_daily_telemetry()

    def _finish_burn_in(self) -> None:
        self._in_burn_in = False
        self._burn_in_done = True
        self.day = 0
        self.time = 0.0
        for agent in self.household_agents:
            agent.total_waste_to_tps_kg = 0.0
            agent.total_waste_to_river_kg = 0.0
            agent.total_waste_to_drain_kg = 0.0
            agent.total_waste_burned_kg = 0.0
            agent.total_tps_overflow_kg = 0.0
            agent.overflow_count = 0.0
            agent.tps_disposal_count = 0.0
            agent.river_disposal_count = 0.0
            agent.drain_disposal_count = 0.0
            agent.burn_disposal_count = 0.0
            agent.tps_overflow_count = 0.0
            if agent.last_action_day is not None:
                agent.last_action_day = 0
        for tps in self.tps_agents:
            tps.total_accepted_kg = 0.0
            tps.total_overflow_added_kg = 0.0
            tps.total_overflow_collected_kg = 0.0
            tps.overflow_events_total = 0
        self._event_seq = 0
        self._telemetry_events.clear()
        self._tps_daily_rows.clear()
        self._river_daily_rows.clear()
        self._initial_waste_total = float(
            sum(float(agent.current_waste_kg) for agent in self.household_agents)
        )
        self._reset_daily_metrics()
        if self.model_version == "v2.3":
            self._initialize_v23_ledger()
        self.datacollector = self._make_datacollector()

    def _run_burn_in(self) -> None:
        if self.burn_in_days <= 0:
            self._burn_in_done = True
            return
        self._in_burn_in = True
        try:
            for _ in range(int(self.burn_in_days)):
                self._advance_day()
        finally:
            self._finish_burn_in()

    def step(self) -> None:
        if self.burn_in_days > 0 and not self._burn_in_done and not self._in_burn_in:
            self._run_burn_in()
        self._advance_day()

    def run(self, days: int) -> "WasteSimulationModel":
        if self.burn_in_days > 0 and not self._burn_in_done and not self._in_burn_in:
            self._run_burn_in()
        for _ in range(max(0, int(days))):
            self.step()
        return self

    # -------------------------------------------------------------- telemetry
    def get_events_frame(self) -> pd.DataFrame:
        return build_events_frame(self._telemetry_events, crs=self.spatial_crs)

    def get_tps_daily_frame(self) -> pd.DataFrame:
        return build_tps_daily_frame(self._tps_daily_rows)

    def get_river_daily_frame(self) -> pd.DataFrame:
        return build_river_daily_frame(self._river_daily_rows)

    def get_telemetry_frames(self) -> dict[str, pd.DataFrame]:
        return {
            "events": self.get_events_frame(),
            "tps_daily": self.get_tps_daily_frame(),
            "river_daily": self.get_river_daily_frame(),
        }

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
        initial_total = float(getattr(self, "_initial_waste_total", 0.0))
        remaining = sum(agent.current_waste_kg for agent in self.household_agents)
        # Kasus isi awal tong: total tersedia = generated + isi awal.
        total_available = generated_total + initial_total

        summary = {
            "seed": int(self.seed),
            "model_version": str(self.model_version),
            "zone_type": self.zone_type,
            "days": int(self.day),
            "households": int(len(self.household_agents)),
            "tps_count": int(len(self.tps_agents)),
            "river_segments": int(len(self.river_segment_ids)),
            "total_waste_generated_kg": float(generated_total),
            "total_waste_initial_kg": float(initial_total),
            "total_waste_available_kg": float(total_available),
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
        if self.model_version == "v2.3":
            mean_sn_formal = self._mean_sn("sn_formal")
            errors = list(self.mass_balance_error_daily.values())
            summary.update(
                {
                    "total_direct_river_waste_kg": float(self._direct_river_cum),
                    "total_indirect_washoff_kg": float(self._indirect_washoff_cum),
                    "total_tps_overflow_added_kg": float(
                        self._tps_overflow_added_cum
                    ),
                    "total_tps_overflow_collected_kg": float(
                        self._overflow_collected_cum
                    ),
                    "total_tps_bin_collected_kg": float(self._tps_collected_cum),
                    "total_drain_disposed_kg": float(self.daily_drain_disposed_kg)
                    if self.day <= 0
                    else float(
                        sum(
                            a.total_waste_to_drain_kg
                            for a in self.household_agents
                        )
                    ),
                    "total_burned_waste_kg": float(self._burned_cum),
                    "total_trash_rack_captured_kg": float(
                        self._trash_rack_captured_cum
                    ),
                    "mean_sn": float(mean_sn_formal),
                    "mean_sn_formal": float(mean_sn_formal),
                    "mean_sn_river": float(self._mean_sn("sn_river")),
                    "mean_sn_drain": float(self._mean_sn("sn_drain")),
                    "max_mass_balance_error_kg": float(
                        max(abs(e) for e in errors) if errors else 0.0
                    ),
                }
            )
        return summary
