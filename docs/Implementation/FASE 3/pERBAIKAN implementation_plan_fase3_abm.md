# Implementation Plan: Fase 3 — ABM Core Engine (TPB / Mesa 3.5.4)

## Goal Description

Mengimplementasikan **Fase 3** (`src/simulation/agents.py`, `src/simulation/model.py`, `src/simulation/run_sim.py`, serta unit test `tests/test_abm.py`) sesuai keputusan `/grill-me`, PRD v1.5, dan kompatibilitas **Mesa 3.5.4**.

> **Status: SELESAI & TERVERIFIKASI** (`pytest -q` -> 47 passed). Seluruh keputusan desain dan 9 butir audit/perbaikan (termasuk butir 8) sudah diterapkan: `penalty_steps_left` hanya dikurangi pada siklus pembuangan (`current_waste_kg >= storage_capacity_kg`), `TPSAgent.status_factor()` menjaga `capacity_kg <= 0 -> 0.0`, dan `C_sungai` menjaga `dirty_ref_kg_per_segment <= 0` (fallback 100 kg). Verifikasi pilot 30 hari seed 42: Kedaton 559 agen (0,9507 s; 66,1% ke sungai), Jagabaya II 2.629 agen (3,5715 s; 94,9% ke sungai; 4.239 overflow berbobot rumah), dan `data/processed_tanpa_dem` 358 agen (0,4993 s; 100% ke sungai; PBC 0,0 tanpa `NaN`).

### Keputusan Desain (Hasil `/grill-me`)

1. **Timbulan sampah harian (`daily_waste_kg`):** dihitung dari **`est_occupants × waste_per_occupant_kg`** (default `0.625 kg/orang/hari` di `config/default_params.yaml`, sehingga untuk data default `est_occupants = 4` tetap `2.5 kg/hari`). Data penduduk asli bisa langsung dipakai nanti hanya dengan mengganti kolom `est_occupants`.
2. **Status kapasitas TPS `S_TPS(t) ∈ {1.0, 0.2, 0.0}`:**
   - `< 80%` penuh → `1.0`
   - `80% – 99.9%` penuh → `0.2`
   - `≥ 100%` penuh / *overflow* → `0.0`
3. **Akumulasi sampah sungai untuk skor *bottleneck*:** **kumulatif hulu → hilir** mengikuti `downstream_segment_id` dari `river_bottleneck.parquet` (dengan *visited/cycle guard*).
4. **Update norma sosial (`SN_i(t)`):** setiap **`norm_update_interval_days: 7`** hari (configurable di `config/default_params.yaml`, selaras literatur Scalco et al. agar tidak berosilasi akibat *noise* harian); sebelum hari ke-7 / bila belum ada tetangga yang bertindak, komponen tetangga bernilai netral `0.5`.
5. **Runner CLI:** buat **`src/simulation/run_sim.py`** untuk menjalankan & memverifikasi 1 simulasi Fase 3 pada output Fase 2.

---

## Audit Potensi Bug Fase 3 & Pencegahan

1. **[Tinggi] `inf / inf = NaN` pada `PBC` (kasus `data/processed_tanpa_dem`):**
   - Jika `not np.isfinite(d_eff_tps)` → **`PBC = 0.0`** (tanpa pembagian).
   - Else jika `not np.isfinite(d_eff_sungai)` → **`PBC = 1.0 * s_tps`**.
   - Else jika `d_eff_tps + d_eff_sungai == 0` → **`PBC = 0.5 * s_tps`**.
   - Else → **`PBC = (d_eff_sungai / (d_eff_sungai + d_eff_tps)) * s_tps`**.
2. **[Tinggi] Kompatibilitas API Mesa 3.5.4:**
   - `RandomActivation` / `TimeActivation` sudah dihapus di Mesa 3.x.
   - Gunakan `super().__init__(rng=seed)` (API Mesa 3.5+) dan penjadwalan eksplisit per tipe agen (pengangkutan oleh `SanitationAgent`, update `HouseholdAgent` secara acak via `shuffle_do`, lalu update `SN` mingguan & pengumpulan metrik `DataCollector`).
3. **[Tinggi] Konservasi `weight` pada *Super-Agent* (`weight > 1`):**
   - `daily_waste_kg = est_occupants * waste_per_occupant_kg` (karena `est_occupants` sudah dijumlahkan saat clustering Fase 2!).
   - `storage_capacity_kg = default_storage_capacity_kg * weight`.
   - Voting tetangga pada `SN_i(t)` menggunakan bobot `neighbor.weight`.
   - Statistik `overflow_events` & `tps_disposals` / `river_disposals` dicatat dalam satuan rumah (`weight`) dan `kg`.
4. **[Sedang] `Overflow` pada fungsi sigmoid:**
   - Klip eksponen `-k * (I_tps - theta)` ke `[-60.0, 60.0]` sebelum `math.exp()`.
5. **[Sedang] Siklus pada propagasi `downstream_segment_id`:**
   - Gunakan *cycle guard* (`visited` set) saat menjumlahkan beban sampah lokal dari hulu ke hilir.
6. **[Sedang] `C_sungai` saat `nearest_river_segment_id is None`:**
   - Kembalikan `0.0` secara bersih tanpa `KeyError`.
7. **[Sedang] Performa (< 5 detik untuk 1.000 agen × 30 hari):**
   - Bangun daftar tetangga KDTree (`radius = 40.0 m`) **satu kali** saat `__init__`, jangan membangun ulang KDTree tiap hari.
8. **[Sedang] `penalty_duration_steps` & `capacity_kg <= 0`:**
   - `penalty_steps_left` hanya boleh dikurangi pada **siklus pembuangan** (saat `current_waste_kg >= storage_capacity_kg`, bukan tiap hari), karena rumah baru membuang sampah setiap ~3 hari.
   - `TPSAgent.status_factor()` wajib menjaga `capacity_kg <= 0` → return `0.0` (hindari *division by zero*), dan `C_sungai` wajib menjaga `dirty_ref_kg_per_segment <= 0`.
9. **[Catatan Data] Kapasitas TPS Jagabaya II:**
   - `2.629 × 2,5 = 6.572,5 kg/hari` vs `TPS Kali Raman` `1.000 kg` default → *overflow* akan sering terjadi di baseline `S0`. Ini sesuai data aktual dan akan tercatat jelas di metrik `overflow_events` & `waste_to_river_kg`.

---

## Proposed Changes

### 1. Konfigurasi (`config/default_params.yaml`)
#### [MODIFY] [default_params.yaml](file:///d:/ILKOM/project%20abm%20sampah/config/default_params.yaml)
Tambahkan kunci berikut agar tidak ada angka *hardcoded*:
```yaml
spatial:
  # ... existing keys ...
  norm_update_interval_days: 7

waste_model:
  waste_per_occupant_kg: 0.625

tps_status_thresholds:
  near_full_ratio: 0.8
  full_ratio: 1.0
```

---

### 2. Agen ABM (`src/simulation/agents.py`)
#### [MODIFY] [agents.py](file:///d:/ILKOM/project%20abm%20sampah/src/simulation/agents.py)
- **`HouseholdAgent(mesa.Agent)`**:
  - Atribut: `building_id`, `pos`, `weight`, `est_occupants`, `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`, `attitude`, `subjective_norm` (init `0.5`), `daily_waste_kg`, `storage_capacity_kg`, `current_waste_kg`, `last_action` (`None` / `"tps"` / `"river"`), `penalty_steps_left`, `neighbor_indices`, `total_waste_to_tps_kg`, `total_waste_to_river_kg`, `overflow_count`.
  - Metode `compute_pbc()`, `compute_disposal_probability()`, dan `step()`:
    1. Tambah `current_waste_kg += daily_waste_kg`.
    2. Jika `current_waste_kg >= storage_capacity_kg`: hitung `P_tps`, undi `r = self.random.random()`.
    3. Jika `r <= P_tps` dan TPS terdekat tersedia & cukup menampung → buang ke TPS (`last_action = "tps"`).
    4. Jika `r <= P_tps` namun TPS penuh/overflow → paksa buang ke sungai, tambah `overflow_count`, aktifkan penalti `penalty_steps_left = penalty_duration_steps`, `last_action = "river"`.
    5. Jika `r > P_tps` → buang ke sungai (`last_action = "river"`).
    6. Reset `current_waste_kg = 0.0`.
- **`TPSAgent(mesa.Agent)`**:
  - Atribut: `tps_id`, `capacity_kg`, `pickup_interval`, `current_load_kg`, `overflow_events_total`, `total_accepted_kg`.
  - Metode `status_factor(near_full_ratio=0.8, full_ratio=1.0) -> float` (`1.0` / `0.2` / `0.0`).
  - Metode `accept_waste(amount_kg) -> bool` (terima bila `current_load_kg + amount_kg <= capacity_kg`, jika tidak return `False` & catat `overflow`).
  - Metode `empty()` → reset `current_load_kg = 0.0`.
- **`SanitationAgent(mesa.Agent)`**:
  - Setiap tick memeriksa semua `TPSAgent`; jika `day > 0 and day % tps.pickup_interval == 0`, panggil `tps.empty()`.

---

### 3. Model Orkestrasi (`src/simulation/model.py`)
#### [MODIFY] [model.py](file:///d:/ILKOM/project%20abm%20sampah/src/simulation/model.py)
- **`WasteSimulationModel(mesa.Model)`**:
  - Menerima `households_spatial`, `tps`, `river_bottleneck`, `params`, `zone_type="dense"`, `seed=42`.
  - Membangun indeks tetangga KDTree sekali di `__init__`.
  - Menyimpan `river_waste_local_kg` (dict `{segment_id: float}`).
  - Fungsi `compute_cumulative_river_waste() -> dict[str, float]` untuk propagasi hulu → hilir mengikuti `downstream_segment_id` dengan *cycle guard*.
  - Fungsi `update_subjective_norms()` (dipanggil setiap kelipatan `norm_update_interval_days`).
  - `DataCollector` mencatat metrik harian: `waste_to_tps_kg`, `waste_to_river_kg`, `overflow_events`, `mean_p_tps`, `river_disposal_share`, `tps_utilization_mean`.
  - Metode `run(days: int)` dan `get_summary() -> dict` + `get_river_results() -> gpd.GeoDataFrame` (menambahkan kolom `local_waste_kg`, `cumulative_waste_kg`, dan `bottleneck_risk_score`).

---

### 4. Orkestrator CLI (`src/simulation/run_sim.py`)
#### [NEW] [run_sim.py](file:///d:/ILKOM/project%20abm%20sampah/src/simulation/run_sim.py)
- CLI:
  ```powershell
  .\.venv\Scripts\python.exe -m src.simulation.run_sim --in-dir data/processed_pilot_dense --days 30 --seed 42
  ```
- Membaca `households_spatial.parquet`, `tps.parquet`, `river_bottleneck.parquet`, `aoi_utm.geojson` (untuk `zone_type`), dan `config/default_params.yaml`.
- Menyimpan `sim_daily.parquet`, `sim_households.parquet`, `sim_river_bottleneck.parquet`, dan `sim_summary.json` ke `--in-dir`.

---

### 5. Unit Tests (`tests/test_abm.py`)
#### [NEW] [test_abm.py](file:///d:/ILKOM/project%20abm%20sampah/tests/test_abm.py)
- `test_tpb_math_and_sigmoid_bounds`: verifikasi `I_tps`, `P_tps` dalam `[0, 1]`, tanpa `OverflowError`.
- `test_no_tps_and_no_river_edge_case`: `d_eff_tps = inf` dan `d_eff_sungai = inf` → `PBC == 0.0`, bebas `NaN`.
- `test_overflow_feedback`: TPS penuh memaksa buang ke sungai, `overflow_count > 0`, dan `penalty_steps_left > 0`.
- `test_isolated_neighbor_and_super_agent_weight`: rumah tanpa tetangga memakai `SN = 0.5`; `Super-Agent` `weight=3` menghasilkan sampah `3×` lipat.
- `test_cumulative_river_waste_and_cycle_guard`: propagasi hulu→hilir akurat dan aman terhadap siklus `downstream_segment_id`.
- `test_simulation_speed_1000_agents`: 1.000 agen × 30 hari selesai dalam `< 5 detik`.

---

## Verification Plan

### Automated Tests
```powershell
.\.venv\Scripts\pytest.exe -q
```

### Manual Verification
Jalankan simulasi baseline pada kedua lokasi pilot dan `data/processed_tanpa_dem`:
```powershell
.\.venv\Scripts\python.exe -m src.simulation.run_sim --in-dir data/processed_pilot_dense --days 30 --seed 42
.\.venv\Scripts\python.exe -m src.simulation.run_sim --in-dir data/processed_pilot_residential --days 30 --seed 42
.\.venv\Scripts\python.exe -m src.simulation.run_sim --in-dir data/processed_tanpa_dem --days 30 --seed 42
```

---

## Bukti Penyelesaian Perbaikan Fase 3

* `penalty_steps_left` tidak berkurang pada hari tanpa siklus pembuangan dan berkurang 1 langkah pada siklus pembuangan tanpa overflow; overflow mengaktifkan ulang penalti (`penalty_duration_steps`). **Bukti:** `test_overflow_feedback` lulus.
* `TPSAgent.status_factor()` mengembalikan `0.0` saat `capacity_kg <= 0` (dan `utilization_ratio()` mengembalikan `0.0`). **Bukti:** `test_tpb_math_and_sigmoid_bounds` lulus.
* `C_sungai` tetap hingga saat `dirty_ref_kg_per_segment <= 0` (fallback 100 kg). **Bukti:** `test_tpb_math_and_sigmoid_bounds` lulus.
* Verifikasi manual 30 hari seed 42 (setelah perbaikan):
  - Pilot Kedaton (`data/processed_pilot_dense`): 559 agen, 14.205 kg ke TPS, 27.720 kg ke sungai (66,1%), 0 overflow, `mean_p_tps` 0,3430, durasi 0,9507 s.
  - Pilot Jagabaya II (`data/processed_pilot_residential`): 2.629 agen, 9.975 kg ke TPS, 187.200 kg ke sungai (94,9%), 4.239 kejadian overflow berbobot rumah, `mean_p_tps` 0,2814, durasi 3,5715 s.
  - Tanpa DEM (`data/processed_tanpa_dem`): 358 agen, 0 TPS, 0 segmen sungai, 26.850 kg tercatat ke sungai (100%), 0 overflow, tanpa `NaN`/crash, durasi 0,4993 s.
* `pytest -q` -> 47 passed.
