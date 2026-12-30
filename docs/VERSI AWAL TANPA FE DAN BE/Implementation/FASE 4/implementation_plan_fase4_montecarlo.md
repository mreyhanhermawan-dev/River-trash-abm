# Implementation Plan: Fase 4 — Monte Carlo Runner & Skenario What-If

> **Status: SELESAI & TERVERIFIKASI** (`pytest -q` -> **60 passed**; 13 test di `tests/test_experiments.py`, termasuk perbaikan safeguard, saran opsional, dan hardening edge case dari `PERBAIKAN_implementation_plan_fase4_montecarlo.md`). Implementasi mencakup blok `scenarios` di `config/default_params.yaml` (`s1_min_distance_m: 100.0`), `ScenarioSpec`/`select_new_tps_locations`/`build_scenarios` di `src/simulation/scenarios.py`, Monte Carlo paired seeds dengan backend `threads`/`loky`/`sequential` + `copy.deepcopy(params)` per run di `src/experiments/monte_carlo.py`, CLI `src/experiments/run_experiments.py` (`--s1-new-tps`, `--s1-capacity-kg`, `--s1-min-distance-m`), serta 6 output (`mc_summary.csv` dengan `median`/`ci95`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, `experiments_metadata.json`) di kedua pilot. Benchmark 30 run x 1.000 agen x 30 hari (1 skenario, `threads`) = **9,02 s** (< 30 s).

## Goal Description

Mengimplementasikan **Fase 4** (`src/simulation/scenarios.py`, `src/experiments/monte_carlo.py`, `src/experiments/run_experiments.py`, dan `tests/test_experiments.py`) untuk:
1. Membangun 4 skenario standar (*What-If*):
   - **`S0` (Baseline):** data dan parameter eksisting tanpa perubahan.
   - **`S1` (Tambah TPS):** menambahkan `n_new_tps` (default `2`, configurable) TPS baru secara **greedy iteratif** di atas graf jalan pada hotspot rasio `d_eff_tps / d_eff_sungai` tertinggi, kapasitas `new_tps_capacity_kg` (default `default_tps_capacity_kg = 1000.0 kg`), `pickup_interval` default (`2` hari).
   - **`S2` (Percepat Angkut):** mengubah `pickup_interval = 1` hari (harian) untuk seluruh TPS.
   - **`S3` (Kombinasi + Edukasi):** `S1 + S2 + Edukasi` (menaikkan `attitude_by_zone[zone_type].mean` sebesar `+0.15`, diklip maksimum `1.0`).
2. Menjalankan **Monte Carlo (`n_runs = 30`)** per skenario dengan **paired deterministic seeds** (`[base_seed + i for i in range(n_runs)]`) dan default **`backend="threads"`** (dapat di-override ke `"loky"` / `"sequential"`).
3. Mengagregasi metrik **Mean ($\mu$)**, **Standard Deviation ($\sigma$)**, serta **persentase reduksi sampah ke sungai terhadap `S0`**.
4. Menyediakan runner CLI **`src/experiments/run_experiments.py`** yang menyimpan hasil eksperimen untuk konsumsi Fase 5 (Dashboard & Ekspor QGIS).

```mermaid
flowchart LR
    IN["Output Fase 1 & 2<br/>road_network.graphml, households_spatial.parquet,<br/>tps.parquet, river_bottleneck.parquet, aoi_utm.geojson"] --> SC["scenarios.py<br/>S0, S1 (greedy iteratif + re-compute d_eff_tps),<br/>S2 (pickup=1), S3 (S1+S2+edukasi)"]
    SC --> MC["monte_carlo.py<br/>30 runs/skenario (paired seeds)<br/>joblib threads/loky/sequential"]
    MC --> CLI["run_experiments.py (CLI)"]
    CLI --> OUT["mc_summary.csv (mean/std/median/ci95)<br/>mc_runs.parquet<br/>mc_daily.parquet<br/>mc_river_bottleneck.parquet<br/>recommended_tps.parquet<br/>experiments_metadata.json"]
```

---

## Keputusan Desain (Hasil `/grill-me`)

1. **Metode penempatan TPS baru (`S1`):** *Greedy iteratif* di atas graf jalan — pilih 1 hotspot rasio `d_eff_tps / d_eff_sungai` tertinggi, letakkan TPS baru di node jalan terdekatnya, jalankan ulang `compute_spatial_distances()` untuk memperbarui `d_eff_tps` & `nearest_tps_id`, lalu ulangi hingga `n_new_tps` terpenuhi.
2. **Jumlah & kapasitas TPS baru (`S1`):** default `n_new_tps = 2` (configurable), kapasitas = `default_tps_capacity_kg` (`1.000 kg`, dapat di-override via `new_tps_capacity_kg`), `pickup_interval` = default (`2` hari).
3. **Definisi `S2` & `S3`:** `S2` = `pickup_interval = 1` hari untuk semua TPS; `S3` = `S1 + S2 + Edukasi` (`attitude.mean + 0.15`, klip maks `1.0`).
4. **Paralelisasi & seed:** default `backend="threads"` (override: `"loky"`, `"sequential"`), seed deterministik `[base_seed + i for i in range(n_runs)]` (*paired comparison* antar-skenario S0–S3).
5. **Runner CLI:** `src/experiments/run_experiments.py` menyimpan `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, dan `experiments_metadata.json`.

---

## Safeguard Potensi Bug Fase 4

1. **Skor hotspot saat `d_eff_tps == inf` atau `d_eff_sungai == 0` / `inf`:**
   - Untuk menghindari `inf / 0 = inf` atau `inf / inf = NaN`, hitung skor hotspot secara aman:
     - Jika `d_eff_sungai` tidak *finite* → skor berdasarkan `d_eff_tps` (`d_eff_tps` besar atau `0` jika sama-sama `inf`).
     - Else jika `d_eff_tps` tidak *finite* → beri prioritas tertinggi berbasis jarak dekat ke sungai (`1e6 / max(d_eff_sungai, 1.0)`).
     - Else → `d_eff_tps / max(d_eff_sungai, 1.0)`.
2. **Hindari TPS baru menumpuk di node yang sama:**
   - Simpan `used_nodes` (set `street_node` dari TPS eksisting & TPS baru yang sudah dipilih) agar iterasi berikutnya selalu memilih node jalan baru yang belum memiliki TPS (kecuali seluruh node sudah terpakai).
3. **Reproducibility & mutasi `params`:**
   - Gunakan `copy.deepcopy(params)` di setiap skenario dan setiap run Monte Carlo agar `S3` tidak memodifikasi `params` milik `S0`/`S1`/`S2`.
4. **Konservasi `weight` & *read-only* GeoDataFrame antar-thread:**
   - Saat memakai `backend="threads"`, `WasteSimulationModel` tidak memodifikasi `households_spatial`, `tps`, atau `river_bottleneck` input (sudah melakukan `.copy()` di `__init__`).
5. **Target performa `< 30 detik` untuk 30 runs (1.000 agen × 30 hari):**
   - Benchmark otomatis di unit test / CLI untuk memverifikasi `threads` vs `loky` di Windows.
6. **Catatan kasus Jagabaya II:**
   - Dengan kapasitas default `1.000 kg` per TPS baru, 2 TPS baru di `S1` menambah `2.000 kg` kapasitas — *overflow* akan berkurang dibanding `S0`, namun belum seluruhnya nol karena timbulan `6.572,5 kg/hari`. Semua akan tercermin jujur di `mc_summary.csv`.

---

## Proposed Changes

### 1. Konfigurasi (`config/default_params.yaml`)
#### [MODIFY] [default_params.yaml](file:///d:/ILKOM/project%20abm%20sampah/config/default_params.yaml)
Tambahkan blok `scenarios` (tidak mengubah nilai parameter Fase 0–3):
```yaml
scenarios:
  s1_new_tps_count: 2
  s1_new_tps_capacity_kg: 1000.0
  s1_min_distance_m: 100.0
  s2_pickup_interval_days: 1
  s3_attitude_boost: 0.15
```

---

### 2. Definisi Skenario & Optimasi TPS (`src/simulation/scenarios.py`)
#### [MODIFY] [scenarios.py](file:///d:/ILKOM/project%20abm%20sampah/src/simulation/scenarios.py)
- Dataclass `ScenarioSpec(name, label, description, households_spatial, tps, river_bottleneck, params, recommended_tps)`.
- `select_new_tps_locations(households_spatial, tps, river_bottleneck, G, n_new=2, capacity_kg=1000.0, pickup_interval=2, beta=5.0, isolated_factor=1.3) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]`:
  - Menjalankan *greedy iteratif* hingga `n_new` TPS baru (`tps_id = "TPS-NEW-01"`, dst.; `is_recommended = True`; `hotspot_score`, `street_node`, `snap_distance_m = 0.0`, `isolated = False`, `geometry = Point(x_node, y_node)`).
  - Setiap iterasi memanggil `compute_spatial_distances()` agar `d_eff_tps` & `nearest_tps_id` diperbarui di atas graf jalan.
  - Mengembalikan `(tps_combined, households_updated)`.
- `build_scenarios(households_spatial, tps, river_bottleneck, G, params, zone_type="dense", n_new_tps=None, new_tps_capacity_kg=None, s2_pickup_interval=None, s3_attitude_boost=None) -> dict[str, ScenarioSpec]`:
  - Menghasilkan `{"S0": ..., "S1": ..., "S2": ..., "S3": ...}`.
  - `S3` memakai hasil spasial `S1` + `pickup_interval` `S2` + `attitude_by_zone[zone_type]["mean"] = min(1.0, mean + boost)`.

---

### 3. Monte Carlo Engine (`src/experiments/monte_carlo.py`)
#### [MODIFY] [monte_carlo.py](file:///d:/ILKOM/project%20abm%20sampah/src/experiments/monte_carlo.py)
- `_run_single(scenario, days, seed, zone_type) -> tuple[dict, pd.DataFrame]`:
  - Menjalankan `WasteSimulationModel(...).run(days)`.
  - Mengembalikan ringkasan run (tanpa nested dict `params` besar) dan dataframe harian bertanda `scenario` & `seed`.
- `run_monte_carlo(scenarios, zone_type="dense", n_runs=30, days=30, base_seed=42, backend="threads", n_jobs=-1) -> dict`:
  - Seed: `[base_seed + i for i in range(n_runs)]`.
  - Mendukung `backend`: `"threads"` (`joblib.Parallel(n_jobs=n_jobs, prefer="threads")`), `"loky"` (`backend="loky"`), atau `"sequential"`.
  - Mengembalikan:
    - `runs_df`: 1 baris per `(scenario, seed)`.
    - `daily_df`: agregasi mean & std harian per `(scenario, day)`.
    - `summary_df`: mean & std per skenario untuk `total_waste_to_river_kg`, `total_waste_to_tps_kg`, `river_disposal_share`, `total_overflow_events`, `mean_p_tps`, plus `river_reduction_pct_mean` & `river_reduction_pct_std` relatif terhadap `S0` (paired per seed).
    - `recommended_tps`: GeoDataFrame TPS baru dari `S1`/`S3`.
    - `duration_s` & `backend`.

---

### 4. Orkestrator CLI (`src/experiments/run_experiments.py`)
#### [NEW] [run_experiments.py](file:///d:/ILKOM/project%20abm%20sampah/src/experiments/run_experiments.py)
- CLI:
  ```powershell
  .\.venv\Scripts\python.exe -m src.experiments.run_experiments --in-dir data/processed_pilot_dense --n-runs 30 --days 30 --backend threads
  ```
- Membaca `road_network.graphml`, `households_spatial.parquet`, `tps.parquet`, `river_bottleneck.parquet`, `aoi_utm.geojson` (`zone_type`), dan `config/default_params.yaml`.
- Menyimpan ke `--in-dir`: `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, dan `experiments_metadata.json`.
- Argumen override opsional: `--s1-new-tps`, `--s1-capacity-kg`, `--s1-min-distance-m` (dicatat di metadata `scenario_overrides`).

---

### 5. Unit Tests (`tests/test_experiments.py`)
#### [NEW] [test_experiments.py](file:///d:/ILKOM/project%20abm%20sampah/tests/test_experiments.py)
- `test_s1_greedy_adds_non_overlapping_tps`: pastikan `S1` menambah `n_new_tps` TPS di node berbeda dan rata-rata `d_eff_tps` turun dibanding `S0`.
- `test_s2_and_s3_parameter_overrides`: pastikan `S2` mengubah `pickup_interval = 1`, `S3` menggabungkan `S1 + S2 + attitude boost` (diklip ≤ 1.0) tanpa memutasi `params` `S0`.
- `test_monte_carlo_paired_seeds_and_aggregation`: jalankan `n_runs=4` pada `backend="sequential"` dan `"threads"`, pastikan hasil seed sama dan agregasi `mean`/`std` serta `river_reduction_pct` akurat.
- `test_monte_carlo_no_tps_no_river_edge_case`: tidak error/`NaN` saat `tps` & `river` kosong.
- `test_monte_carlo_speed_1000_agents`: 30 run Monte Carlo (1.000 agen × 30 hari, 1 skenario) selesai dalam `< 30 detik`.

---

## Verification Plan

### Automated Tests
```powershell
.\.venv\Scripts\pytest.exe -q
```

### Manual Verification
Jalankan eksperimen lengkap S0–S3 (30 run × 30 hari) pada kedua lokasi pilot:
```powershell
.\.venv\Scripts\python.exe -m src.experiments.run_experiments --in-dir data/processed_pilot_dense --n-runs 30 --days 30 --backend threads
.\.venv\Scripts\python.exe -m src.experiments.run_experiments --in-dir data/processed_pilot_residential --n-runs 30 --days 30 --backend threads
```
Pastikan `mc_summary.csv` menunjukkan perbandingan `S0`–`S3` ($\mu \pm \sigma$) yang masuk akal dan `recommended_tps.parquet` berisi 2 titik TPS baru per pilot.

---

## Hasil Implementasi & Bukti Verifikasi (23 Desember 2026)

### Ringkasan Implementasi
- **Konfigurasi:** blok `scenarios` (`s1_new_tps_count=2`, `s1_new_tps_capacity_kg=1000.0`, `s1_min_distance_m=100.0`, `s2_pickup_interval_days=1`, `s3_attitude_boost=0.15`) ditambahkan tanpa mengubah nilai parameter Fase 0-3.
- **Skenario (`src/simulation/scenarios.py`):**
  - `select_new_tps_locations()` greedy iteratif: skor hotspot aman terhadap `inf` (`d_eff_sungai` non-finite -> berbasis `d_eff_tps`; `d_eff_tps` non-finite -> `1e6 / max(d_eff_sungai, 1.0)`; keduanya non-finite -> `0.0`), menolak node TPS duplikat via `used_nodes`, jarak minimum opsional `min_distance_m` (default 100 m, fallback bila semua kandidat terlalu dekat), menempatkan TPS di node graf terdekat, lalu memanggil ulang `compute_spatial_distances()` setiap iterasi untuk memperbarui `d_eff_tps` dan `nearest_tps_id`.
  - `build_scenarios()` menghasilkan `S0` (baseline), `S1` (2 TPS baru), `S2` (`pickup_interval=1`), dan `S3` (`S1 + S2 + attitude boost` klip `<= 1.0`); seluruh `params` di-`copy.deepcopy` per skenario; profil `zone_type` yang belum ada menyalin fallback `dense` agar boost tetap aktif.
  - TPS baru memakai `tps_id = TPS-NEW-01`, `TPS-NEW-02`; `is_recommended=True`; metadata kolom eksplisit (StringDtype/`bool`/kapasitas), `hotspot_score`, `street_node`, `snap_distance_m=0.0`, `isolated=False`, `geometry=Point(x_node, y_node)`; `recommended_tps` kosong selalu berskema lengkap + CRS.
- **Monte Carlo (`src/experiments/monte_carlo.py`):** paired seeds `[base_seed + i for i in range(n_runs)]` untuk seluruh skenario, `copy.deepcopy(params)` per run, dukungan `threads`/`loky`/`sequential`, agregasi `runs_df`, `daily_df`, `summary_df` (mean/std/median/ci95 + `river_reduction_pct` paired vs `S0` dengan safeguard pembagi nol), `river_df` (mean/std beban per segmen sungai), `recommended_tps`, `duration_s`, dan `backend`.
- **CLI (`src/experiments/run_experiments.py`):** membaca input Fase 2 + `zone_type` dari `aoi_utm.geojson` + config, mendukung `--s1-new-tps`, `--s1-capacity-kg`, `--s1-min-distance-m`, mencatat durasi/backend + warning >30 s, lalu menulis 6 output ke `--in-dir`.
- **Optimasi hot-path Fase 3 (tanpa perubahan perilaku):** mengganti `np.clip`/`np.isfinite` pada loop agen dengan `math`/`min`-`max`, cache daftar tetangga berbobot, dan iterasi `to_dict("records")`. Hasil seed 42 untuk ketiga dataset identik dengan output Fase 3 (0 selisih pada metrik utama); durasi simulasi tunggal turun menjadi 0,185 s (Kedaton), 0,7408 s (Jagabaya II), dan 0,0983 s (tanpa DEM).

### Hasil Pilot (30 run x 30 hari, paired seeds 42-71, `backend="threads"`)

**1. Kel. Kedaton (padat, `data/processed_pilot_dense`)**

| Skenario | Sampah ke sungai (kg, μ ± σ) | Sampah ke TPS (kg, μ ± σ) | River disposal share (μ ± σ) | Overflow events (μ ± σ) | mean_p_tps (μ ± σ) | Reduksi sungai vs S0 (%, μ ± σ) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| S0 | 27.672,75 ± 389,89 | 14.252,25 ± 389,89 | 0,6601 ± 0,0093 | 0 ± 0 | 0,3470 ± 0,0044 | 0 |
| S1 | 25.133,25 ± 378,89 | 16.791,75 ± 378,89 | 0,5995 ± 0,0090 | 0 ± 0 | 0,4069 ± 0,0050 | 9,18 ± 0,57 |
| S2 | 27.672,75 ± 389,89 | 14.252,25 ± 389,89 | 0,6601 ± 0,0093 | 0 ± 0 | 0,3470 ± 0,0044 | 0 |
| S3 | 21.537,50 ± 416,05 | 20.387,50 ± 416,05 | 0,5137 ± 0,0099 | 0 ± 0 | 0,4908 ± 0,0049 | 22,17 ± 0,93 |

- S2 identik dengan S0 karena TPS eksisting (2 x 4.000 kg) belum pernah mendekati ambang *near-full* sehingga `pickup_interval` 1 vs 2 hari tidak mengubah status TPS.
- Durasi (run verifikasi 23 Desember 2026 setelah perbaikan): build skenario 0,3009 s; Monte Carlo 15,0719 s; total 16,0917 s. `mc_runs.parquet` 120 baris, `mc_daily.parquet` 120 baris (4 x 30 hari), `mc_river_bottleneck.parquet` 196 baris (4 x 49 segmen), seluruh nilai numerik finite.

**2. Kel. Jagabaya II (perumahan, `data/processed_pilot_residential`)**

| Skenario | Sampah ke sungai (kg, μ ± σ) | Sampah ke TPS (kg, μ ± σ) | River disposal share (μ ± σ) | Overflow events (μ ± σ) | mean_p_tps (μ ± σ) | Reduksi sungai vs S0 (%, μ ± σ) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| S0 | 187.200,00 ± 0,00 | 9.975,00 ± 0,00 | 0,9494 ± 0,0000 | 4.287,9 ± 67,0 | 0,2826 ± 0,0008 | 0 |
| S1 | 171.461,00 ± 183,44 | 25.714,00 ± 183,44 | 0,8696 ± 0,0009 | 3.374,8 ± 60,3 | 0,3231 ± 0,0009 | 8,41 ± 0,10 |
| S2 | 187.200,00 ± 0,00 | 9.975,00 ± 0,00 | 0,9494 ± 0,0000 | 4.287,9 ± 67,0 | 0,3002 ± 0,0008 | 0 |
| S3 | 170.529,25 ± 185,88 | 26.645,75 ± 185,88 | 0,8649 ± 0,0009 | 4.340,0 ± 68,7 | 0,3899 ± 0,0009 | 8,91 ± 0,10 |

- Catatan jujur sesuai safeguard 6: S1 menurunkan overflow dari 4.287,9 menjadi 3.374,8 kejadian berbobot rumah dan menurunkan sampah ke sungai 8,41%; S3 menurunkan sungai 8,91% (sampah diterima TPS naik menjadi 26.645,75 kg), tetapi kejadian overflow sedikit lebih tinggi dari S1 (4.340,0) karena tambahan 2 x 1.000 kg kapasitas belum menutupi timbulan 6.572,5 kg/hari dan edukasi meningkatkan percobaan buang ke TPS.
- Durasi (run verifikasi 23 Desember 2026 setelah perbaikan): build skenario 1,1257 s; Monte Carlo 72,2906 s; total 73,7208 s. `mc_runs.parquet` dan `mc_daily.parquet` masing-masing 120 baris, `mc_river_bottleneck.parquet` 52 baris (4 x 13 segmen), seluruh nilai numerik finite.

**3. Rekomendasi TPS baru (`recommended_tps.parquet`, 2 titik per pilot)**

| Pilot | `tps_id` | `street_node` | `hotspot_score` | Koordinat UTM 48S (x; y) |
| :--- | :--- | ---: | ---: | :--- |
| Kedaton | TPS-NEW-01 | 6128889769 | 17,1217 | 528163,767; 9404834,648 |
| Kedaton | TPS-NEW-02 | 6731310681 | 13,5100 | 529601,385; 9404746,729 |
| Jagabaya II | TPS-NEW-01 | 6128239720 | 8,8713 | 529519,058; 9402567,957 |
| Jagabaya II | TPS-NEW-02 | 6128089534 | 4,5471 | 529528,801; 9402706,549 |

### Unit Test Fase 4 (`tests/test_experiments.py`, 13 test)
- `test_s1_greedy_adds_non_overlapping_tps`: 2 TPS baru di node berbeda (tidak menumpuk dengan TPS eksisting), `d_eff_tps` rata-rata turun, `nearest_tps_id` terbarui, S0 tidak berubah.
- `test_s2_and_s3_parameter_overrides`: S2 `pickup_interval=1`, S3 = S1 + S2 + attitude boost (klip `<= 1.0`), params input & S0 tidak termutasi.
- `test_monte_carlo_paired_seeds_and_aggregation`: `n_runs=4`, hasil `sequential` == `threads` per seed, agregasi mean/std/median/ci95 dan `river_reduction_pct` vs S0 akurat, konsistensi `daily_df`, serta `river_df` per segmen.
- `test_monte_carlo_no_tps_no_river_edge_case`: tanpa TPS & sungai tetap berjalan tanpa error/`NaN`, share sungai 100%, `river_df` kosong dengan skema lengkap.
- `test_monte_carlo_speed_1000_agents`: 30 run x 1.000 agen x 30 hari (1 skenario, `threads`) = **9,02 s** (< 30 s).
- `test_s1_min_distance_and_fallback`: jarak minimum antar-TPS baru dipatuhi; fallback tetap menambah `n_new` TPS berbeda saat semua kandidat terlalu dekat.
- `test_s3_missing_zone_profile_uses_dense_fallback`: profil zona hilang menyalin `dense`, boost aktif, params input tidak termutasi, model membaca mean hasil boost.
- `test_zero_baseline_river_reduction_safeguard`: baseline 0 kg -> 0% jika target 0 dan `NaN` jika target > 0.
- `test_build_scenarios_empty_tps_dtypes_and_recommended_schema`: TPS eksisting kosong -> metadata & dtype konsisten, `street_node` sesuai tipe node `G`, skema `recommended_tps` lengkap + CRS untuk `n_new=0`.
- `test_run_experiments_outputs_and_cli_overrides`: CLI menulis 6 output, override `--s1-new-tps`/`--s1-capacity-kg`/`--s1-min-distance-m` dihormati dan tercatat di metadata.
- `test_monte_carlo_single_run_std_zero_not_nan`: `n_runs=1` menghasilkan seluruh `_std`/`_ci95` = `0.0` finite pada summary, daily, dan river.
- `test_select_new_tps_empty_households_guard`: `households_spatial` kosong tidak error; TPS tidak berubah; `recommended_tps` kosong tetap berskema lengkap + CRS.
- `test_invalid_street_node_falls_back_to_geometry`: `street_node` tidak ditemukan di `G.nodes` dan `nearest_nodes` gagal -> TPS baru tetap ditempatkan di koordinat geometri rumah tanpa `KeyError`.
- Verifikasi tambahan: `backend="loky"` berjalan sukses pada uji manual (identik dengan `sequential`); `pytest -q` -> **60 passed**.
