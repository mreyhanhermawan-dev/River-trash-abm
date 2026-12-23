# Implementation Plan: Fase 4 — Monte Carlo Runner & Skenario What-If

> **Status: SELESAI & TERVERIFIKASI (23 Desember 2026)** — seluruh 11 safeguard dan 5 saran opsional dalam dokumen ini sudah diimplementasikan. `pytest -q` -> **60 passed** (13 test Fase 4 di `tests/test_experiments.py`). Output pilot kini 6 file (termasuk `mc_river_bottleneck.parquet`), `mc_summary.csv` memuat `median` & `ci95`, config menambah `s1_min_distance_m: 100.0`, dan CLI mendukung `--s1-new-tps`, `--s1-capacity-kg`, serta `--s1-min-distance-m`.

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
    CLI --> OUT["mc_summary.csv<br/>mc_runs.parquet<br/>mc_daily.parquet<br/>recommended_tps.parquet<br/>experiments_metadata.json"]
```

---

## Keputusan Desain (Hasil `/grill-me`)

1. **Metode penempatan TPS baru (`S1`):** *Greedy iteratif* di atas graf jalan — pilih 1 hotspot rasio `d_eff_tps / d_eff_sungai` tertinggi, letakkan TPS baru di node jalan terdekatnya, jalankan ulang `compute_spatial_distances()` untuk memperbarui `d_eff_tps` & `nearest_tps_id`, lalu ulangi hingga `n_new_tps` terpenuhi.
2. **Jumlah & kapasitas TPS baru (`S1`):** default `n_new_tps = 2` (configurable), kapasitas = `default_tps_capacity_kg` (`1.000 kg`, dapat di-override via `new_tps_capacity_kg`), `pickup_interval` = default (`2` hari).
3. **Definisi `S2` & `S3`:** `S2` = `pickup_interval = 1` hari untuk semua TPS; `S3` = `S1 + S2 + Edukasi` (`attitude.mean + 0.15`, klip maks `1.0`).
4. **Paralelisasi & seed:** default `backend="threads"` (override: `"loky"`, `"sequential"`), seed deterministik `[base_seed + i for i in range(n_runs)]` (*paired comparison* antar-skenario S0–S3).
5. **Runner CLI:** `src/experiments/run_experiments.py` menyimpan `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `recommended_tps.parquet`, dan `experiments_metadata.json`.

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
7. **Division by zero saat menghitung `river_reduction_pct` (jika `S0` buang `0 kg` ke sungai):**
   - Di unit test sintetis atau skenario ideal di mana `S0.total_waste_to_river_kg == 0.0`, rumus `(s0 - sx) / s0 * 100` akan memicu `ZeroDivisionError` atau `NaN`.
   - **Fix:** jika `s0 == 0.0`, set `river_reduction_pct = 0.0` (bila `sx == 0.0`) atau `NaN` (bila `sx > 0.0`).
8. **Tipe kolom & `street_node` saat menggabungkan TPS eksisting + TPS baru (`pd.concat`):**
   - `tps.parquet` memiliki kolom ekstra metadata (`nama_tps`, `jenis`, `kecamatan`, `alamat`, `kapasitas_asli`, `kapasitas_terbaca`, `timbulan_asli`). Saat TPS baru ditambahkan, kolom tersebut perlu diisi nilai eksplisit (`is_recommended = False` untuk TPS eksisting, `True` untuk TPS baru) agar ekspor GeoJSON/Parquet tidak error atau bertipe `object` campur `bool`/`NaN`.
   - Saat `tps` eksisting kosong (kasus 0 TPS), pastikan `tps_combined` tetap mewarisi `crs = households_spatial.crs` dan tipe `street_node` sesuai node aktual `G`.
9. **Pemakaian `zone_type` di `S3` jika key belum ada di `attitude_by_zone`:**
   - Di `model.py`, jika `zone_type` tidak ada di `params["attitude_by_zone"]`, ia jatuh ke `dense`. Saat `S3` menaikkan `mean + boost`, pastikan ia membaca profil yang benar (`profiles.setdefault(zone_type, copy.deepcopy(fallback))`) agar `boost` selalu aktif.
10. **Jangan menumpuk ulang kolom `river_waste` atau mengubah `G` di luar fungsi:**
    - `compute_spatial_distances()` memanggil `add_effective_length(G, beta)` yang menulis atribut edge `effective_length` pada `G`. Itu aman di `S1` selama nilai `beta` sama, tetapi lebih bersih jika `G` diteruskan apa adanya dan tidak dipanggil paralel lintas thread saat `build_scenarios()` (pembuatan skenario selalu *sequential* sebelum `run_monte_carlo()` paralel).
11. **Kolom `recommended_tps.parquet` saat `n_new_tps == 0` atau semua node terpakai:**
    - Tetap kembalikan `GeoDataFrame` kosong berkolom lengkap (`tps_id`, `capacity_kg`, `pickup_interval`, `street_node`, `snap_distance_m`, `isolated`, `is_recommended`, `hotspot_score`, `geometry`) dengan `crs` UTM sehingga Fase 5 (Dashboard/QGIS) tidak crash.

---

## Saran Tambahan untuk Fase 4 (Opsional / Peningkatan Kualitas)

1. **Tambahkan `min_distance_m` opsional antar-TPS baru (mis. `100 m`):**
   - Walaupun *greedy iteratif* sudah menghitung ulang `d_eff_tps`, di kawasan dengan **tanjakan curam** atau **sungai paralel**, TPS baru ke-2 kadang masih bisa terpilih sangat dekat (mis. 1 node sebelah) dengan TPS baru ke-1. Menambah filter jarak minimum ringan (fallback jika tidak ada kandidat tersisa) membuat rekomendasi lebih realistis di lapangan.
2. **Simpan juga `mc_river_bottleneck.parquet` (rata-rata & std beban sampah per segmen sungai per skenario):**
   - Saat ini `mc_summary.csv` hanya menyimpan total global. Dengan menyimpan rata-rata `cumulative_waste_kg` dan `bottleneck_risk_score` per segmen sungai dari 30 run Monte Carlo, Fase 5 (`bottleneck_map.geojson` & Folium) bisa menampilkan **risiko sumbatan berbasis Monte Carlo** (bukan hanya 1 run tunggal).
3. **Laporkan juga `95% Confidence Interval` (`ci95`) / `median` di `mc_summary.csv`:**
   - Selain `mean` & `std`, kolom `river_reduction_pct_ci95 = 1.96 * std / sqrt(n_runs)` membuat tabel hasil untuk skripsi/laporan langsung lebih kuat secara statistik.
4. **Dukung argumen CLI `--s1-new-tps` & `--s1-capacity-kg` di `run_experiments.py`:**
   - Berguna khususnya untuk **Jagabaya II**, di mana kamu bisa langsung menguji dampak kapasitas berbeda (mis. `--s1-capacity-kg 3000`) tanpa mengedit `config/default_params.yaml`.
5. **Tambahkan `S0` vs `S1`–`S3` pada *unit test* `benchmark`:**
   - Pastikan log CLI mencetak durasi per backend (`threads`) serta *warning* jika melebihi target 30 detik.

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
- Menyimpan ke `--in-dir`: `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `recommended_tps.parquet`, dan `experiments_metadata.json`.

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

## Hasil Implementasi Perbaikan (23 Desember 2026)

### Safeguard (1-11)
1. **Skor hotspot aman `inf`:** `_hotspot_scores()` di `src/simulation/scenarios.py` memakai empat cabang safeguard (`d_eff_sungai` & `d_eff_tps` finite -> rasio; `d_eff_tps` non-finite -> `1e6 / max(d_eff_sungai, 1.0)`; `d_eff_sungai` non-finite -> `d_eff_tps`; keduanya non-finite -> `0.0`) dan `nan_to_num` akhir.
2. **Anti-duplikat node:** `used_nodes` menyimpan node TPS eksisting + TPS baru; kandidat fallback ke seluruh node hanya bila seluruh node belum-terpakai habis. Diuji `test_s1_greedy_adds_non_overlapping_tps` dan `test_s1_min_distance_and_fallback`.
3. **Reproducibility & mutasi params:** `copy.deepcopy(params)` per skenario (`build_scenarios`) dan per run Monte Carlo (`_run_single`); diuji `test_s2_and_s3_parameter_overrides` dan `test_monte_carlo_paired_seeds_and_aggregation`.
4. **Read-only GeoDataFrame antar-thread:** `WasteSimulationModel` tetap menyalin input; `backend="threads"` identik dengan `sequential` (diuji) dan `backend="loky"` teruji manual sukses (4 run + 196 baris `river_df`).
5. **Performa & benchmark:** benchmark 30 run x 1.000 agen x 30 hari (1 skenario, `threads`) = **9,02 s** (< 30 s); CLI mencatat durasi + backend dan memberi *warning* bila durasi MC > 30 s.
6. **Catatan Jagabaya II:** hasil tetap jujur seperti sebelumnya (S1 overflow 4.287,9 -> 3.374,8; reduksi sungai 8,41%; S3 reduksi 8,91% namun overflow 4.340,0).
7. **Division by zero `river_reduction_pct`:** `_paired_river_reduction()` mengembalikan `0.0` bila `S0 == 0` dan `sx == 0`, serta `NaN` bila `S0 == 0` dan `sx > 0`; agregasi mean/std/median/ci95 memakai nilai finite (semua `NaN` bila tidak ada nilai valid). Diuji `test_zero_baseline_river_reduction_safeguard`.
8. **Tipe kolom & `street_node` saat `pd.concat`:** `_build_new_tps_row()` mengisi seluruh kolom eksplisit (`nama_tps`, `jenis="Rekomendasi"`, `kecamatan`/`alamat`/`timbulan_asli=""`, `kapasitas_asli="<kapasitas> kg"`, `kapasitas_terbaca=True`, `is_recommended=True`), `_ensure_tps_frame()` menormalkan metadata, dan dtype kolom dipertahankan (StringDtype, bool, int32, int64 sesuai node graf `G`). Diuji `test_build_scenarios_empty_tps_dtypes_and_recommended_schema`.
9. **Fallback profil `zone_type` di S3:** bila `attitude_by_zone[zone_type]` tidak ada, `build_scenarios()` menyalin `copy.deepcopy(attitude_by_zone["dense"])` dengan `setdefault(zone_type, ...)` lalu menambahkan boost (klip `<= 1.0`); input `params` tidak termutasi. Diuji `test_s3_missing_zone_profile_uses_dense_fallback` (termasuk `WasteSimulationModel.attitude_mean` membaca 0,60).
10. **Graf & kolom sungai:** `compute_spatial_distances()` tidak menumpuk kolom sungai dan `add_effective_length(G, beta)` idempoten untuk `beta` sama; `build_scenarios()` sequential sebelum Monte Carlo paralel.
11. **Skema `recommended_tps` kosong:** `_ensure_recommended_frame()` menjamin kolom wajib (`tps_id`, `capacity_kg`, `pickup_interval`, `street_node`, `snap_distance_m`, `isolated`, `is_recommended`, `hotspot_score`, `geometry`) + CRS UTM saat `n_new_tps == 0`, tanpa TPS, atau semua node terpakai; diuji pada `test_build_scenarios_empty_tps_dtypes_and_recommended_schema` dan `test_monte_carlo_no_tps_no_river_edge_case`.

### Saran Opsional (1-5)
1. **`min_distance_m` antar-TPS baru:** default `100.0` m via `scenarios.s1_min_distance_m`; parameter `min_distance_m` di `select_new_tps_locations()`, `build_scenarios()`, dan CLI `--s1-min-distance-m`; fallback ke kandidat belum-terpakai bila semua terlalu dekat. Diuji `test_s1_min_distance_and_fallback`. Rekomendasi pilot tetap 2 node yang sama (jarak Kedaton ~1,44 km; Jagabaya II ~138,9 m).
2. **`mc_river_bottleneck.parquet`:** output baru berisi agregasi per `(scenario, segment_id)` untuk `local_waste_kg`, `cumulative_waste_kg`, `bottleneck_risk_score` (`_mean`/`_std`), atribut segmen, dan `geometry`; dihasilkan dari `model.get_river_results()` tiap run dan dikembalikan sebagai `result["river_df"]`. Ukuran: Kedaton 196 baris (4 x 49 segmen), Jagabaya II 52 baris (4 x 13 segmen), seluruh numerik finite.
3. **Median & CI95:** `mc_summary.csv` memuat `_mean`, `_std`, `_median`, `_ci95` (`1.96 * std / sqrt(n)`) untuk semua metrik ringkasan dan `river_reduction_pct`; diuji pada `test_monte_carlo_paired_seeds_and_aggregation`.
4. **Argumen CLI override:** `--s1-new-tps`, `--s1-capacity-kg`, `--s1-min-distance-m` diteruskan ke `build_scenarios()`; nilai override dicatat di `experiments_metadata.json` (`scenario_overrides`). Diuji `test_run_experiments_outputs_and_cli_overrides` (termasuk penulisan 6 output dan isi metadata).
5. **Logging & warning durasi:** CLI mencetak build duration, backend/`n_jobs`, durasi MC + total, dan *warning* jika durasi MC > 30 detik.

### Verifikasi Akhir
- `pytest -q -p no:cacheprovider` -> **60 passed** (47 test Fase 0-3 + 13 test Fase 4; 5 test lama + 5 test safeguard/opsi + 3 test hardening tambahan).
- Hardening tambahan (23 Desember 2026): std saat `--n-runs 1` dijamin `0.0` (bukan `NaN`) pada summary, daily, dan river; guard `households_spatial.empty` diuji; fallback koordinat `(geometry.x, geometry.y)` saat `street_node` tidak ditemukan di `G.nodes` diuji. Build pilot tetap menghasilkan 2 TPS rekomendasi yang sama (node, koordinat, skor identik).
- Pilot dijalankan ulang 30 run x 30 hari paired seeds 42-71 `backend="threads"`: Kedaton build 0,3009 s + MC 15,0719 s (total 16,0917 s); Jagabaya II build 1,1257 s + MC 72,2906 s (total 73,7208 s). Nilai $\mu \pm \sigma$ metrik utama identik dengan hasil sebelumnya; `mc_summary.csv` mendapat kolom median/ci95, `recommended_tps.parquet` metadata bertipe konsisten (`str`/`bool`/`int`), dan `mc_river_bottleneck.parquet` tersimpan di kedua pilot.
- Seluruh 6 output (`mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, `experiments_metadata.json`) tersimpan di `data/processed_pilot_dense/` dan `data/processed_pilot_residential/` tanpa `NaN`/`Inf` pada metrik utama.
