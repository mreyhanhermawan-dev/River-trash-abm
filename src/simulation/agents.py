"""Agen ABM Fase 3: HouseholdAgent, TPSAgent, SanitationAgent (Mesa 3.5+)."""
from __future__ import annotations

import math

import mesa
import numpy as np
import pandas as pd

INF = float("inf")


def _as_float(value, default: float = 0.0) -> float:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return float(default)
    return val if np.isfinite(val) else float(default)


def _to_distance(value) -> float:
    """Normalisasi jarak: None/NaN -> inf; nilai hingga negatif di-clamp ke 0."""
    if value is None:
        return INF
    try:
        val = float(value)
    except (TypeError, ValueError):
        return INF
    if math.isnan(val):
        return INF
    if math.isinf(val):
        return INF
    return max(0.0, val)


def _clean_id(value) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    return text


class HouseholdAgent(mesa.Agent):
    """Agen rumah tangga (atau Super-Agent hasil clustering Fase 2)."""

    def __init__(
        self,
        model,
        row,
        neighbor_indices=None,
        attitude: float | None = None,
    ) -> None:
        super().__init__(model)

        self.building_id = str(row.get("building_id", self.unique_id))
        self.weight = _as_float(row.get("weight", 1.0), 1.0)
        if self.weight <= 0.0:
            self.weight = 1.0
        self.est_occupants = max(0.0, _as_float(row.get("est_occupants", 4.0), 4.0))

        self.d_eff_tps = _to_distance(row.get("d_eff_tps"))
        self.d_eff_sungai = _to_distance(row.get("d_eff_sungai"))
        self.nearest_tps_id = _clean_id(row.get("nearest_tps_id"))
        self.nearest_river_segment_id = _clean_id(row.get("nearest_river_segment_id"))

        if attitude is None:
            sampled = self.model.rng.normal(self.model.attitude_mean, self.model.attitude_std)
            attitude = float(np.clip(sampled, 0.0, 1.0))
        self.attitude = float(np.clip(attitude, 0.0, 1.0))
        self.subjective_norm = 0.5

        # est_occupants Super-Agent sudah dijumlahkan pada clustering Fase 2.
        self.daily_waste_kg = self.est_occupants * self.model.waste_per_occupant_kg
        self.storage_capacity_kg = self.model.default_storage_capacity_kg * self.weight
        self.current_waste_kg = 0.0
        self.last_action: str | None = None
        self.last_action_day: int | None = None
        self.penalty_steps_left = 0

        self.neighbor_indices = tuple(int(i) for i in (neighbor_indices or ()))
        self.total_waste_to_tps_kg = 0.0
        self.total_waste_to_river_kg = 0.0
        self.overflow_count = 0.0
        self.tps_disposal_count = 0.0
        self.river_disposal_count = 0.0

        geom = row.get("geometry") if hasattr(row, "get") else None
        if geom is not None and not getattr(geom, "is_empty", True):
            try:
                self.pos = (float(geom.x), float(geom.y))
            except (AttributeError, TypeError, ValueError):
                self.pos = None
        else:
            self.pos = None

    # ------------------------------------------------------------------ TPB
    def compute_pbc(self) -> float:
        """PBC_i(t) dengan guard lengkap untuk jarak ``inf`` / nol."""
        tps = self.model.get_tps(self.nearest_tps_id)
        s_tps = (
            tps.status_factor(self.model.near_full_ratio, self.model.full_ratio)
            if tps is not None
            else 0.0
        )

        d_tps = self.d_eff_tps
        d_river = self.d_eff_sungai
        if not math.isfinite(d_tps):
            pbc = 0.0
        elif not math.isfinite(d_river):
            pbc = 1.0 * s_tps
        else:
            total = d_tps + d_river
            if total == 0.0:
                pbc = 0.5 * s_tps
            else:
                pbc = (d_river / total) * s_tps

        if self.penalty_steps_left > 0:
            pbc *= self.model.pbc_penalty_multiplier

        if not math.isfinite(pbc):
            return 0.0
        if pbc <= 0.0:
            return 0.0
        if pbc >= 1.0:
            return 1.0
        return float(pbc)

    def compute_intention(self, pbc: float | None = None) -> float:
        """I_TPS = w1*ATT + w2*SN + w3*PBC."""
        if pbc is None:
            pbc = self.compute_pbc()
        weights = self.model.tpb_weights
        return float(
            weights["w1_attitude"] * self.attitude
            + weights["w2_norm"] * self.subjective_norm
            + weights["w3_pbc"] * pbc
        )

    def compute_disposal_probability(self, pbc: float | None = None) -> float:
        """P_TPS = sigmoid(k * (I_TPS - theta)) dengan eksponen terklip."""
        intention = self.compute_intention(pbc=pbc)
        exponent = -self.model.sigmoid_k * (intention - self.model.sigmoid_theta)
        exponent = min(60.0, max(-60.0, exponent))
        probability = 1.0 / (1.0 + math.exp(exponent))
        if not math.isfinite(probability):
            return 0.0
        if probability <= 0.0:
            return 0.0
        if probability >= 1.0:
            return 1.0
        return float(probability)

    # -------------------------------------------------------------- lifecycle
    def _dispose_to_tps(self, tps, waste_kg: float, is_fallback: bool = False) -> None:
        self.last_action = "tps"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_to_tps_kg += waste_kg
        self.tps_disposal_count += self.weight
        self.model.record_tps_disposal(
            self.weight,
            waste_kg,
            agent=self,
            tps_id=getattr(tps, "tps_id", None),
            is_fallback=is_fallback,
        )

    def _dispose_to_river(self, waste_kg: float, overflow: bool = False) -> None:
        self.last_action = "river"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_to_river_kg += waste_kg
        self.river_disposal_count += self.weight
        self.model.record_river_disposal(
            self.weight,
            waste_kg,
            self.nearest_river_segment_id,
            agent=self,
            is_overflow=overflow,
        )

    def _try_fallback_tps(self, waste_kg: float):
        """Coba TPS terdekat berikutnya bila TPS terdekat menolak (opsional)."""
        candidates_fn = getattr(self.model, "fallback_tps_candidates", None)
        if candidates_fn is None or not getattr(self.model, "fallback_next_tps", False):
            return None
        for candidate in candidates_fn(self):
            if candidate is None:
                continue
            if candidate.accept_waste(waste_kg):
                return candidate
        return None

    def step(self) -> None:
        was_penalized = self.penalty_steps_left > 0
        self.current_waste_kg += self.daily_waste_kg

        pbc = self.compute_pbc()
        p_tps = self.compute_disposal_probability(pbc=pbc)
        self.model.record_p_tps(p_tps)

        if self.current_waste_kg >= self.storage_capacity_kg:
            waste_kg = self.current_waste_kg
            roll = self.random.random()
            overflowed = False

            if roll <= p_tps:
                tps = self.model.get_tps(self.nearest_tps_id)
                if tps is not None and tps.accept_waste(waste_kg):
                    self._dispose_to_tps(tps, waste_kg)
                elif tps is not None:
                    fallback = self._try_fallback_tps(waste_kg)
                    if fallback is not None:
                        self._dispose_to_tps(fallback, waste_kg, is_fallback=True)
                    else:
                        # TPS terdekat & kandidat berikutnya penuh -> paksa ke sungai.
                        self._dispose_to_river(waste_kg, overflow=True)
                        self.overflow_count += self.weight
                        self.model.record_overflow(self.weight, waste_kg)
                        overflowed = True
                else:
                    # Tidak ada TPS sama sekali: tidak ada kapasitas yang bisa overflow.
                    self._dispose_to_river(waste_kg)
            else:
                self._dispose_to_river(waste_kg)

            self.current_waste_kg = 0.0

            # Penalti hanya dihitung per siklus pembuangan (bukan per hari).
            if overflowed:
                self.penalty_steps_left = int(self.model.penalty_duration_steps)
            elif was_penalized and self.penalty_steps_left > 0:
                self.penalty_steps_left -= 1


class TPSAgent(mesa.Agent):
    """Tempat Pembuangan Sementara dengan status kapasitas dan pengosongan berkala."""

    def __init__(
        self,
        model,
        tps_id,
        capacity_kg: float,
        pickup_interval: int,
        pos=None,
    ) -> None:
        super().__init__(model)
        self.tps_id = str(tps_id)
        capacity = _as_float(capacity_kg, float("nan"))
        if not np.isfinite(capacity) or capacity <= 0.0:
            capacity = float(model.default_tps_capacity_kg)
        self.capacity_kg = float(max(capacity, 1e-9))
        interval = int(_as_float(pickup_interval, float(model.default_pickup_interval_days)))
        self.pickup_interval = max(1, interval)
        self.pos = pos

        self.current_load_kg = 0.0
        self.overflow_events_total = 0
        self.total_accepted_kg = 0.0
        self.daily_accepted_kg = 0.0
        self.daily_rejected_count = 0
        self.emptied_today = False

    def reset_daily_stats(self) -> None:
        self.daily_accepted_kg = 0.0
        self.daily_rejected_count = 0
        self.emptied_today = False

    def status_label(self, near_full_ratio: float = 0.8, full_ratio: float = 1.0) -> str:
        ratio = self.utilization_ratio()
        if ratio >= float(full_ratio):
            return "full"
        if ratio >= float(near_full_ratio):
            return "near_full"
        return "normal"

    def status_factor(self, near_full_ratio: float = 0.8, full_ratio: float = 1.0) -> float:
        if self.capacity_kg <= 0.0:
            return 0.0
        ratio = self.current_load_kg / self.capacity_kg
        if ratio >= float(full_ratio):
            return 0.0
        if ratio >= float(near_full_ratio):
            return 0.2
        return 1.0

    def accept_waste(self, amount_kg: float) -> bool:
        amount = max(0.0, _as_float(amount_kg, 0.0))
        if self.current_load_kg + amount <= self.capacity_kg + 1e-9:
            self.current_load_kg += amount
            self.total_accepted_kg += amount
            self.daily_accepted_kg += amount
            return True
        self.overflow_events_total += 1
        self.daily_rejected_count += 1
        return False

    def empty(self) -> None:
        self.current_load_kg = 0.0

    def utilization_ratio(self) -> float:
        if self.capacity_kg <= 0.0:
            return 0.0
        return float(self.current_load_kg / self.capacity_kg)


class SanitationAgent(mesa.Agent):
    """Mengosongkan TPS sesuai ``pickup_interval`` pada setiap tick/hari."""

    def __init__(self, model) -> None:
        super().__init__(model)
        self.total_pickups = 0

    def step(self) -> None:
        day = int(getattr(self.model, "day", 0))
        if day <= 0:
            return
        for tps in self.model.tps_agents:
            if tps.pickup_interval > 0 and day % tps.pickup_interval == 0:
                tps.empty()
                tps.emptied_today = True
                self.total_pickups += 1
