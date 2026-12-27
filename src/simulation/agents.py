"""Agen ABM Fase 3: HouseholdAgent, TPSAgent, SanitationAgent (Mesa 3.5+)."""
from __future__ import annotations

import math

import mesa
import numpy as np
import pandas as pd

from ..utils import as_bool as _as_bool, as_float as _as_float

INF = float("inf")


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
        self._v23 = str(getattr(model, "model_version", "v1.5")) == "v2.3"

        self.building_id = str(row.get("building_id", self.unique_id))
        raw_weight = _as_float(row.get("weight", 1.0), 1.0)
        # PRD v2.3 keputusan #7: weight adalah jumlah KK (integer >= 1).
        self.weight = max(1, int(round(raw_weight))) if raw_weight > 0.0 else 1
        self.est_occupants = max(0.0, _as_float(row.get("est_occupants", 4.0), 4.0))

        self.d_eff_tps = _to_distance(row.get("d_eff_tps"))
        self.d_eff_sungai = _to_distance(row.get("d_eff_sungai"))
        self.nearest_tps_id = _clean_id(row.get("nearest_tps_id"))
        self.nearest_river_segment_id = _clean_id(row.get("nearest_river_segment_id"))
        tps_lookup = getattr(model, "tps_agents_by_id", None)
        self._tps_agent = (
            tps_lookup.get(self.nearest_tps_id)
            if isinstance(tps_lookup, dict) and self.nearest_tps_id is not None
            else None
        )

        # --- atribut v2.3 (drainase, gerobak, norma) ---
        self.d_eff_selokan = _to_distance(row.get("d_eff_selokan", 10.0))
        self.drain_source = str(row.get("drain_source", "proxy") or "proxy")
        self.drain_target_river_segment_id = (
            _clean_id(row.get("drain_target_river_segment_id"))
            or self.nearest_river_segment_id
        )
        self.drain_slope_proxy = max(
            0.0, _as_float(row.get("drain_slope_proxy", 0.0), 0.0)
        )
        self.has_door_to_door = _as_bool(row.get("has_door_to_door", False), False)
        self.allow_burning = _as_bool(row.get("allow_burning", False), False)
        self.drain_stock_kg = 0.0
        self.last_action_shares: dict[str, float] | None = None
        self.sn_formal = 0.5
        self.sn_river = 0.25
        self.sn_drain = 0.25
        self.sn_burn = 0.0

        if attitude is None:
            sampled = self.model.rng.normal(self.model.attitude_mean, self.model.attitude_std)
            attitude = float(np.clip(sampled, 0.0, 1.0))
        self.attitude = float(np.clip(attitude, 0.0, 1.0))
        self.subjective_norm = 0.5

        # est_occupants Super-Agent sudah dijumlahkan pada clustering Fase 2.
        self.daily_waste_kg = self.est_occupants * self.model.waste_per_occupant_kg
        self.storage_capacity_kg = self.model.default_storage_capacity_kg * self.weight
        # Isi awal tong: Uniform(0, kapasitas) bila randomize_initial_storage,
        # selain itu 0.0 (PRD v2.3 §6.5).
        if (
            getattr(self.model, "randomize_initial_storage", True)
            and self.storage_capacity_kg > 0.0
        ):
            self.current_waste_kg = float(
                self.model.rng.uniform(0.0, float(self.storage_capacity_kg))
            )
        else:
            self.current_waste_kg = 0.0
        self.last_action: str | None = None
        self.last_action_day: int | None = None
        self.penalty_steps_left = 0

        self.neighbor_indices = tuple(int(i) for i in (neighbor_indices or ()))
        self.total_waste_to_tps_kg = 0.0
        self.total_waste_to_river_kg = 0.0
        self.total_waste_to_drain_kg = 0.0
        self.total_waste_burned_kg = 0.0
        self.total_tps_overflow_kg = 0.0
        self.overflow_count = 0.0
        self.tps_disposal_count = 0.0
        self.river_disposal_count = 0.0
        self.drain_disposal_count = 0.0
        self.burn_disposal_count = 0.0
        self.tps_overflow_count = 0.0

        # Door-to-door v2.3: jarak jalan kaki ke TPS menjadi 0.
        if self._is_v23() and self.has_door_to_door:
            self.d_eff_tps = 0.0
        self._lambda_tps_m = float(getattr(model, "lambda_tps_m", 250.0))

        geom = row.get("geometry") if hasattr(row, "get") else None
        if geom is not None and not getattr(geom, "is_empty", True):
            try:
                self.pos = (float(geom.x), float(geom.y))
            except (AttributeError, TypeError, ValueError):
                self.pos = None
        else:
            self.pos = None

    # ------------------------------------------------------------------ TPB
    def _is_v23(self) -> bool:
        return self._v23

    def compute_pbc_formal(self, tps=None) -> float:
        """PBC jalur formal v2.3: akses TPS/gerobak x status TPS x penalti."""
        if not math.isfinite(self.d_eff_tps) or self.nearest_tps_id is None:
            return 0.0
        if tps is None:
            tps = self._tps_agent
        if tps is None:
            tps = self.model.get_tps(self.nearest_tps_id)
        if tps is None:
            return 0.0
        s_tps = tps.status_factor(self.model.near_full_ratio, self.model.full_ratio)
        rho_pen = (
            self.model.pbc_penalty_multiplier if self.penalty_steps_left > 0 else 1.0
        )
        if self.has_door_to_door:
            base = 1.0
        else:
            lam = self._lambda_tps_m
            base = math.exp(-self.d_eff_tps / lam) if lam > 0.0 else 0.0
        pbc = base * s_tps * rho_pen
        if not math.isfinite(pbc) or pbc <= 0.0:
            return 0.0
        return float(min(1.0, pbc))

    def compute_pbc(self) -> float:
        """PBC_i(t) dengan guard lengkap untuk jarak ``inf`` / nol."""
        if self._v23:
            return self.compute_pbc_formal()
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
        if self._v23:
            if pbc is None:
                pbc = self.compute_pbc_formal()
            weights = self.model.tpb_weights
            return float(
                weights["w1_attitude"] * self.attitude
                + weights["w2_norm"] * self.sn_formal
                + weights["w3_pbc"] * pbc
            )
        if pbc is None:
            pbc = self.compute_pbc()
        weights = self.model.tpb_weights
        return float(
            weights["w1_attitude"] * self.attitude
            + weights["w2_norm"] * self.subjective_norm
            + weights["w3_pbc"] * pbc
        )

    def compute_formal_probability(self) -> float:
        """P(Formal) v2.3 = sigmoid(k * (I_formal - theta))."""
        if not math.isfinite(self.d_eff_tps) or self.nearest_tps_id is None:
            return 0.0
        model = self.model
        tps = self._tps_agent
        if tps is None:
            tps = model.get_tps(self.nearest_tps_id)
        if tps is None:
            return 0.0
        s_tps = tps.status_factor(model.near_full_ratio, model.full_ratio)
        rho_pen = (
            model.pbc_penalty_multiplier if self.penalty_steps_left > 0 else 1.0
        )
        if self.has_door_to_door:
            base = 1.0
        else:
            lam = self._lambda_tps_m
            base = math.exp(-self.d_eff_tps / lam) if lam > 0.0 else 0.0
        pbc = base * s_tps * rho_pen
        if not math.isfinite(pbc) or pbc <= 0.0:
            pbc = 0.0
        elif pbc > 1.0:
            pbc = 1.0
        weights = model.tpb_weights
        intention = (
            weights["w1_attitude"] * self.attitude
            + weights["w2_norm"] * self.sn_formal
            + weights["w3_pbc"] * pbc
        )
        exponent = -model.sigmoid_k * (intention - model.sigmoid_theta)
        if exponent > 60.0:
            exponent = 60.0
        elif exponent < -60.0:
            exponent = -60.0
        probability = 1.0 / (1.0 + math.exp(exponent))
        if not math.isfinite(probability):
            return 0.0
        if probability <= 0.0:
            return 0.0
        if probability >= 1.0:
            return 1.0
        return float(probability)

    def compute_informal_probabilities(
        self, rain_intensity: float = 0.0
    ) -> dict[str, float]:
        """Softmax Tahap 2 v2.3 untuk opsi informal yang valid."""
        ns = getattr(self.model, "nested_softmax", {})
        tau = float(ns.get("softmax_tau", 6.0))
        if not math.isfinite(tau) or tau <= 0.0:
            tau = 6.0
        delta_river = float(ns.get("delta_sungai", -0.05))
        delta_drain = float(ns.get("delta_selokan", -0.25))
        delta_burn = float(ns.get("delta_bakar", -0.25))
        d_max = float(ns.get("d_max_river_m", 200.0))
        lam_river = float(ns.get("lambda_river_m", 100.0))
        lam_drain = float(ns.get("lambda_drain_m", 50.0))

        utilities: dict[str, float] = {}
        if (
            self.nearest_river_segment_id is not None
            and math.isfinite(self.d_eff_sungai)
            and self.d_eff_sungai <= d_max
        ):
            utilities["river"] = delta_river - (
                self.d_eff_sungai / lam_river if lam_river > 0.0 else 1e9
            )
        if math.isfinite(self.d_eff_selokan):
            utilities["drain"] = delta_drain - (
                self.d_eff_selokan / lam_drain if lam_drain > 0.0 else 1e9
            )
        else:
            utilities["drain"] = delta_drain - 1e9
        if self.allow_burning:
            # Asumsi cuaca: (1 - R_rain) menambah daya tarik membakar saat kering.
            utilities["burn"] = delta_burn + (1.0 - float(rain_intensity))

        if not utilities:
            return {"drain": 1.0}
        max_u = max(utilities.values())
        exps = {k: math.exp((v - max_u) / tau) for k, v in utilities.items()}
        total = sum(exps.values())
        if not math.isfinite(total) or total <= 0.0:
            return {"drain": 1.0}
        return {k: float(v / total) for k, v in exps.items()}

    def compute_disposal_probability(self, pbc: float | None = None) -> float:
        """P_TPS = sigmoid(k * (I_TPS - theta)) dengan eksponen terklip."""
        if self._v23:
            return self.compute_formal_probability()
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

    # -------------------------------------------------------- v2.3 lifecycle
    def _dispose_to_tps_v23(self, tps, waste_kg: float, house_count: float) -> None:
        self.last_action = "tps"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_to_tps_kg += waste_kg
        self.tps_disposal_count += house_count
        self.model.record_tps_disposal(
            house_count,
            waste_kg,
            agent=self,
            tps_id=getattr(tps, "tps_id", None),
            is_fallback=False,
        )

    def _dispose_tps_overflow_v23(
        self, tps, waste_kg: float, house_count: float
    ) -> None:
        self.last_action = "tps"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_tps_overflow_kg += waste_kg
        self.tps_overflow_count += house_count
        self.model.record_tps_overflow(
            house_count,
            waste_kg,
            tps,
            agent=self,
            segment_id=getattr(tps, "overflow_target_river_segment_id", None),
        )

    def _dispose_to_river_v23(self, waste_kg: float, house_count: float) -> None:
        self.last_action = "river"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_to_river_kg += waste_kg
        self.river_disposal_count += house_count
        self.model.record_river_disposal(
            house_count,
            waste_kg,
            self.nearest_river_segment_id,
            agent=self,
            is_overflow=False,
        )

    def _dispose_to_drain_v23(self, waste_kg: float, house_count: float) -> None:
        self.last_action = "drain"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_to_drain_kg += waste_kg
        self.drain_disposal_count += house_count
        self.drain_stock_kg += waste_kg
        self.model.record_drain_disposal(
            house_count,
            waste_kg,
            agent=self,
            segment_id=self.drain_target_river_segment_id,
        )

    def _dispose_to_burn_v23(self, waste_kg: float, house_count: float) -> None:
        self.last_action = "burn"
        self.last_action_day = int(getattr(self.model, "day", 0))
        self.total_waste_burned_kg += waste_kg
        self.burn_disposal_count += house_count
        self.model.record_burn_disposal(house_count, waste_kg, agent=self)

    def _step_v23(self) -> None:
        model = self.model
        was_penalized = self.penalty_steps_left > 0
        self.current_waste_kg += self.daily_waste_kg
        model.record_generation(self.daily_waste_kg)

        p_formal = self.compute_formal_probability()
        model.record_p_tps(p_formal, weight=float(self.weight))

        overflowed = False
        if (
            self.current_waste_kg > 0.0
            and self.current_waste_kg >= self.storage_capacity_kg
        ):
            waste = float(self.current_waste_kg)
            weight = int(self.weight)
            rng = model.rng
            n_formal = int(rng.binomial(weight, float(p_formal)))
            n_formal = max(0, min(weight, n_formal))
            shares: dict[str, float] = {}

            formal_kg = 0.0
            if n_formal > 0:
                formal_kg = waste * (n_formal / weight)
                shares["tps"] = n_formal / weight
                tps = self._tps_agent
                if tps is None:
                    tps = model.get_tps(self.nearest_tps_id)
                if tps is not None:
                    accepted, overflow_added = tps.accept_waste_v2(formal_kg)
                    if accepted > 0.0:
                        self._dispose_to_tps_v23(tps, accepted, n_formal)
                    if overflow_added > 0.0:
                        self._dispose_tps_overflow_v23(
                            tps, overflow_added, n_formal
                        )
                        overflowed = True
                        self.penalty_steps_left = int(
                            model.penalty_duration_steps
                        )
                else:
                    # TPS tidak tersedia: alihkan ke drain agar massa tetap terkonservasi.
                    self._dispose_to_drain_v23(formal_kg, n_formal)
                    shares["tps"] = n_formal / weight

            n_informal = weight - n_formal
            if n_informal > 0:
                informal_waste = waste - formal_kg
                rain_intensity = float(
                    getattr(model, "rain_intensity_today", 0.0) or 0.0
                )
                probs = self.compute_informal_probabilities(rain_intensity)
                keys = list(probs.keys())
                pvals = np.asarray([max(0.0, float(probs[k])) for k in keys], dtype=float)
                p_sum = float(pvals.sum())
                if not math.isfinite(p_sum) or p_sum <= 0.0:
                    pvals = np.asarray([1.0 if k == "drain" else 0.0 for k in keys])
                    if pvals.sum() <= 0.0:
                        pvals[0] = 1.0
                    p_sum = float(pvals.sum())
                pvals = pvals / p_sum
                counts = np.asarray(
                    rng.multinomial(n_informal, pvals.tolist()), dtype=int
                )
                nonzero = [(i, int(c)) for i, c in enumerate(counts) if int(c) > 0]
                remaining_kg = float(informal_waste)
                for pos, (idx, count) in enumerate(nonzero):
                    action = keys[idx]
                    if pos == len(nonzero) - 1:
                        kg = remaining_kg
                    else:
                        kg = informal_waste * (count / n_informal)
                        remaining_kg -= kg
                    if kg <= 0.0:
                        continue
                    shares[action] = shares.get(action, 0.0) + count / weight
                    if action == "river":
                        self._dispose_to_river_v23(kg, count)
                    elif action == "burn":
                        self._dispose_to_burn_v23(kg, count)
                    else:
                        self._dispose_to_drain_v23(kg, count)

            total_share = sum(shares.values())
            if total_share > 0.0:
                self.last_action_shares = {
                    k: float(v / total_share) for k, v in shares.items()
                }
            else:
                self.last_action_shares = {"drain": 1.0}
            self.current_waste_kg = 0.0

            if not overflowed and was_penalized and self.penalty_steps_left > 0:
                self.penalty_steps_left -= 1

    def step(self) -> None:
        if self._v23:
            self._step_v23()
            return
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
        overflow_target_river_segment_id=None,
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
        self.overflow_target_river_segment_id = _clean_id(
            overflow_target_river_segment_id
        )

        self.current_load_kg = 0.0
        self.tps_overflow_pile_kg = 0.0
        self.overflow_events_total = 0
        self.total_accepted_kg = 0.0
        self.total_overflow_added_kg = 0.0
        self.total_overflow_collected_kg = 0.0
        self.daily_accepted_kg = 0.0
        self.daily_overflow_collected_kg = 0.0
        self.daily_rejected_count = 0
        self.emptied_today = False

    def reset_daily_stats(self) -> None:
        self.daily_accepted_kg = 0.0
        self.daily_overflow_collected_kg = 0.0
        self.daily_rejected_count = 0
        self.emptied_today = False

    # ------------------------------------------------------------ v2.3 API
    def accept_waste_v2(self, waste_kg: float) -> tuple[float, float]:
        """Terima sampah formal; kelebihan kapasitas menjadi tumpukan overflow.

        Mengembalikan ``(accepted_official_kg, overflow_added_kg)``.
        """
        amount = max(0.0, _as_float(waste_kg, 0.0))
        available = max(0.0, self.capacity_kg - self.current_load_kg)
        accepted = min(amount, available)
        overflow = max(0.0, amount - accepted)
        if accepted > 0.0:
            self.current_load_kg += accepted
            self.total_accepted_kg += accepted
            self.daily_accepted_kg += accepted
        if overflow > 0.0:
            self.tps_overflow_pile_kg += overflow
            self.total_overflow_added_kg += overflow
            self.overflow_events_total += 1
            self.daily_rejected_count += 1
        return float(accepted), float(overflow)

    def empty_v2(self, cleanup_ratio: float = 1.0) -> tuple[float, float]:
        """Kosongkan bin resmi dan bersihkan sebagian tumpukan overflow.

        Mengembalikan ``(bin_collected_kg, overflow_collected_kg)``.
        """
        bin_collected = float(self.current_load_kg)
        self.current_load_kg = 0.0
        ratio = max(0.0, min(1.0, _as_float(cleanup_ratio, 1.0)))
        overflow_collected = float(self.tps_overflow_pile_kg * ratio)
        self.tps_overflow_pile_kg = max(
            0.0, float(self.tps_overflow_pile_kg - overflow_collected)
        )
        self.total_overflow_collected_kg += overflow_collected
        self.daily_overflow_collected_kg += overflow_collected
        return bin_collected, overflow_collected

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
        v23 = str(getattr(self.model, "model_version", "v1.5")) == "v2.3"
        for tps in self.model.tps_agents:
            if tps.pickup_interval > 0 and day % tps.pickup_interval == 0:
                if v23:
                    cleanup_ratio = float(
                        getattr(self.model, "overflow_cleanup_ratio", 1.0)
                    )
                    bin_kg, overflow_kg = tps.empty_v2(cleanup_ratio)
                    self.model.record_tps_pickup(
                        tps,
                        bin_kg,
                        overflow_kg,
                    )
                else:
                    tps.empty()
                tps.emptied_today = True
                self.total_pickups += 1
