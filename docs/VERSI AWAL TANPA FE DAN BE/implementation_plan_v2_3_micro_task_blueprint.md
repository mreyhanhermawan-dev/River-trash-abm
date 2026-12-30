# Implementation Plan: River Waste ABM & TPS Optimization (v2.3)

Dokumen ini adalah **Micro-Task Blueprint** untuk meng-upgrade sistem dari v2.2 ke v2.3. Semua keputusan mengacu pada PRD v2.3.

**Aturan Emas Eksekusi:**
1. Jangan timpa folder pilot v1.5 *tracked* (`data/processed_pilot_dense/`, `data/processed_pilot_residential/`). Seluruh output v2.3 ditulis ke folder baru (`data/processed_pilot_dense_v2.3/`, `data/processed_pilot_residential_v2.3/`).
2. Kerjakan **1 tahap per sesi/commit**, jangan menggabungkan banyak tahap sekaligus.
3. Setiap tahap berakhir dengan `pytest -q` untuk memastikan tidak ada regresi.

---

## Tahap 1: Konfigurasi v2.3

**Tujuan:** menambahkan parameter baru tanpa menghapus kunci lama.

### File 1.1: `config/default_params.yaml`

Tambahkan blok baru (jangan hapus kunci v1.5 yang masih dibutuhkan oleh jalur v2.3):

```yaml
drain_access_enabled: true

nested_softmax:
  softmax_tau: 6.0
  delta_sungai: -0.05
  delta_selokan: -0.25
  delta_bakar: -0.25
  d_max_river_m: 200.0
  lambda_tps_m: 250.0
  lambda_river_m: 100.0
  lambda_drain_m: 50.0

drainage:
  max_osm_drain_distance_m: 50.0
  proxy_drain_road_m: 10.0
  proxy_drain_isolated_m: 30.0
  max_drain_catchment_m: 500.0
  local_dirty_ref_kg: 50.0
  dirty_env_alpha: 0.2
  dirty_ref_kg_per_segment: 100.0

rain:
  mode: "off"
  probability_per_day: 0.25
  intensity_min: 0.3
  intensity_max: 1.0
  default_intensity: 0.0

river_visual:
  flush_rate: 0.15

drainage_cleanup:
  rate: 0.0

simulation:
  randomize_initial_storage: true
  # ... nilai lama ...
```

`drain_access_enabled: true` mengaktifkan pemakaian `d_eff_drain_osm` untuk wilayah dengan `osm_drain_coverage >= 0.50`; bila `false`, seluruh wilayah memakai proxy.

### Verifikasi Tahap 1
* `pytest -q` tetap lulus (baseline).

---

## Tahap 2: Audit OSM Drain & Spatial Pipeline (drain per wilayah)

**Tujuan:** temukan `waterway=drain|ditch` di Kedaton & Jagabaya II, lalu implementasikan aturan region-level.

### File 2.1: `src/data_pipeline/schema.py`
* Tambahkan skema validasi opsional untuk `drains`: kolom wajib `["drain_id", "waterway", "geometry"]`.
* Pertahankan `ZONE_TYPES = {"dense", "residential"}`.

### File 2.2: `src/data_pipeline/osm_fetcher.py` & `src/data_pipeline/pipeline.py`
* Tambah `fetch_drains(aoi_polygon) -> gpd.GeoDataFrame`.
* Query OSM tags: `{"waterway": ["drain", "ditch"]}`.
* Jika kosong, kembalikan GeoDataFrame kosong dengan kolom `["drain_id", "waterway", "geometry"]`, CRS EPSG:4326.
* Di pipeline: reproyeksi ke UTM lokal, clip ke AOI, simpan sebagai `drains.parquet`.

### File 2.3: `src/spatial/network_analysis.py`
Tambah `compute_drain_distances(...)`:
1. Snap titik drain ke node graf; jalankan Multi-Source Dijkstra ke rumah.
2. Untuk rumah non-isolated, dapatkan `d_eff_drain_osm`.
3. Hitung `osm_drain_coverage = proporsi rumah non-isolated dengan `d_eff_drain_osm <= 50 m`.
4. Jika `drains.parquet` kosong atau `osm_drain_coverage < 0.50` → seluruh wilayah pakai proxy (`10 m` untuk non-isolated, `min(snap, 30 m)` untuk isolated).
5. Jika `>= 0.50` → pakai `d_eff_drain_osm` langsung; rumah isolated/tak terjangkau fallback ke `Euclidean * 1.3`.

### File 2.4: `src/spatial/drainage_catchment.py` (baru)
Mengembalikan untuk rumah dan TPS:
- `target_river_segment_id`
- `catchment_source` dengan nilai `dem_elevation_proxy`, `road_flat_proxy`, `unconnected`
- `drain_slope_proxy`

Logika (disalin dari v2.2, dengan nama source baru):
1. Jika `rivers_gdf` kosong → semua `(None, "unconnected", 0.0)`.
2. Hitung jarak jaringan (atau Euclidean ×1.3 untuk isolated) menuju node segmen sungai terdekat.
3. Jika jarak >500 m → `(None, "unconnected", 0.0)`.
4. Jika `has_dem == True` dan `elev_point > elev_river` → `(seg_id, "dem_elevation_proxy", slope)`.
5. Selainnya → `(seg_id, "road_flat_proxy", 0.0)`.

### File 2.5: `src/spatial/run_spatial.py`
* Panggil `compute_drain_distances()` dan `map_drainage_catchment()` untuk rumah & TPS.
* Simpan kolom `d_eff_selokan`, `drain_source`, `drain_target_river_segment_id`, `catchment_source`, `drain_slope_proxy` di `households_spatial.parquet` dan output TPS.
* Catat ringkasan `drain_source_summary` di `spatial_metadata.json`.

### Verifikasi Tahap 2
* Test di `tests/test_spatial.py`:
  * `test_drain_fallback_per_agent` (jika `osm_drain_coverage < 0.50`, semua agen pakai proxy).
  * `test_drain_region_mode_osm` (jika `osm_drain_coverage >= 0.50`, agen non-isolated pakai `d_eff_drain_osm`).
  * `test_drainage_catchment_three_modes` (sumber `dem_elevation_proxy`, `road_flat_proxy`, `unconnected`).
* Jalankan: `pytest -q`.

---

## Tahap 3: ABM v2.3 Core

**Tujuan:** implementasi keputusan v2.3 tanpa merusak perilaku lama (jalur v1.5 tetap ada).

### File 3.1: `src/simulation/agents.py`
1. Validasi `weight = max(1, int(round(weight)))`.
2. Atribut baru di `HouseholdAgent`:
   - `d_eff_selokan`, `drain_source`, `drain_target_river_segment_id`, `drain_slope_proxy`
   - `has_door_to_door`
   - `drain_stock_kg: float = 0.0`
   - `last_action_shares: dict[str, float] | None = None`
   - `sn_formal`, `sn_river`, `sn_drain`, `sn_burn`
3. Atribut baru di `TPSAgent`:
   - `overflow_target_river_segment_id: str | None`
   - `tps_overflow_pile_kg: float = 0.0`
   - Method `accept_waste_v2(waste_kg) -> tuple[float, float]`: mengembalikan `(accepted_official_kg, overflow_added_kg)`.
   - Method `empty_v2(cleanup_ratio: float = 1.0) -> tuple[float, float]`: mengembalikan `(bin_collected_kg, overflow_collected_kg)`.
4. Pada `last_action_shares`, gabungkan aksi `tps` dan `tps_overflow` ke kunci `"tps"`. Dalam telemetri event, tetap pisah: `"tps"` vs `"tps_overflow"`.

### File 3.2: `src/simulation/model.py`
1. Inisialisasi:
   - `initial_home_storage_kg = sum(a.current_waste_kg)`; setiap rumah menginisialisasi `current_waste_kg` dari `Uniform(0, storage_capacity_kg)` jika `randomize_initial_storage: True`, else 0.0.
   - `initial_tps_bin = initial_tps_overflow_pile = initial_drain_stock = 0.0`.
   - Pre-cache TPS dalam radius 40 m per agen.
   - Sampling `has_door_to_door` per agen via sub-RNG `seed + 10_000`.
   - Bangkitkan `rain_schedule` (mode off/stochastic/constant) via sub-RNG `seed + 20_000`.
2. Urutan `step()` untuk v2.3 (sesuai PRD):
   1. Pickup TPS pagi.
   2. Disposal agen (2-tahap decision, Binomial/Multinomial untuk super-agent).
   3. Hujan & wash-off (jika `R_rain(day) > 0`).
   4. Visual decay & update norma (termasuk `river_visual_flush_rate`, `drain_cleanup_rate` jika >0).
   5. Verifikasi mass balance & catat telemetri.
3. `C_lokal_i(t) = clip(W_lokal_i(t) / local_dirty_ref_kg, 0, 1)` dengan `W_lokal_i(t)` didefinisikan di PRD.
4. `river_visual_load_kg[s]` diupdate dengan `V_s(t) = (1 - river_visual_flush_rate) * V_s(t-1) + W_river_in_s(t)`.

### File 3.3: `src/simulation/telemetry.py`
* Extend kolom `sim_events.parquet` dengan `house_count`, `waste_kg`; aksi tetap `tps`, `tps_overflow`, `river`, `drain`, `burn`.
* Extend `sim_tps_daily.parquet` dengan `tps_overflow_pile_kg`, `tps_overflow_collected_kg`.
* Extend `sim_river_daily.parquet` dengan `direct_river_waste_kg`, `indirect_washoff_kg`.
* `sim_daily`/`mc_daily` sesuai tabel kontrak PRD v2.3.

### Verifikasi Tahap 3
* `tests/test_abm_v2.py` wajib mencakup:
  * mass balance harian `< 1e-6` untuk kombinasi `weight > 1`, `no_tps`, `no_river`, `tanpa_dem`, `rain_enabled=False`, `rain_enabled=True` (+ trash rack 0.75).
  * cutoff sungai >200 m → `direct_river_waste_kg == 0`.
  * `tps_overflow` masuk `tps_overflow_pile_kg`, bukan sungai langsung; `last_action_shares` menggabungkan tps/tps_overflow.
  * visual flush `C_sungai` mengikuti `river_visual_flush_rate`.
  * drain stock & `C_lokal` sesuai formula W_lokal.
* Jalankan: `pytest -q`.

---

## Tahap 4: Skenario S0–S7, Telemetri, MC, Sensitivitas

**Tujuan:** memperluas eksperimen tanpa mengubah perilaku v1.5.

### File 4.1: `src/simulation/scenarios.py`
Tambahkan skenario:
- `S0`: baseline kering
- `S1`: + TPS heuristik greedy, kering
- `S2`: angkut harian, kering
- `S3`: S1 + S2 + edukasi, kering
- `S4`: perluasan gerobak saja, kering
- `S5`: baseline + hujan (`rain_mode="stochastic"`)
- `S6`: baseline + hujan + trash rack 0.75
- `S7`: gerobak + trash rack + hujan

### File 4.2: `src/experiments/monte_carlo.py`, `run_experiments.py`
* Agregasi semua metrik v2.3 (sesuai tabel output PRD).
* Pastikan `record_events=False` saat batch run untuk performa.
* Pertahankan alias v1.5 bila dijalankan di jalur legacy; untuk v2.3 gunakan kolom baru.

### File 4.3: `src/experiments/sensitivity.py`
Tambahkan semua parameter dari tabel sensitivitas PRD v2.3:
- `proxy_drain_road_m`: 10 / 50 / 150 m
- `d_max_river_m`: 136 / 200 / 300 m
- `door_to_door_coverage`: ±0.20
- `washoff_base_rate`, `overflow_washoff_rate`: ±20%
- `trash_rack_efficiency`: ±0.20
- `river_visual_flush_rate`: ±0.05
- `lambda_drain_m`: 25 / 50 / 100 m
- `dirty_env_alpha`, `dirty_ref_kg_per_segment`, `local_dirty_ref_kg`: ± nilai
- `rain_probability_per_day`: 0.15 / 0.25 / 0.35
- `rain_intensity_min`: 0.2 / 0.3 / 0.4
- `rain_intensity_max`: 0.8 / 1.0 / 1.2
* Tetap pertahankan 7 parameter lama (attitude, theta, w3_pbc, waste per occupant, storage capacity, default TPS capacity, beta).

### Verifikasi Tahap 4
* `pytest -q`.
* Benchmark 30 runs × 1000 agen × 30 hari < 30 detik.

---

## Tahap 5: UI, Modularisasi & Overhaul Dashboard

**Tujuan:** pecah `app/dashboard.py` dan adaptasi ke v2.3.

### File 5.1: `app/dashboard.py` (pindah ke `app/ui/`)
Buat modul:
* `app/ui/adapters.py`: `normalize_legacy_v15_tables(...)` untuk membaca output v1.5; untuk v2.3 gunakan kolom baru langsung.
* `app/ui/sidebar.py`: kelompokkan kontrol; tambahkan `rain_mode`, `proxy_drain_road_m` (untuk sensasi), `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`.
* `app/ui/map_anim.py`: Plotly `animation_frame="day"` untuk peta; stratified sampling max 400 titik/hari per aksi.
* `app/ui/map_gis.py`: Folium untuk inspeksi layer GIS.
* `app/ui/panels.py`: KPI dinamis (`Harian` | `Kumulatif s.d. Hari t`), panel aksi, progress bar TPS, banner peringatan (TPS kapasitas tidak terbaca, proporsi drain proxy, perbedaan metadata model_version/rain_mode).

`app/dashboard.py` menjadi orkestrator tipis dan **wajib me-reexport** fungsi publik lama agar test lama tidak rusak.

### Verifikasi Tahap 5
* Update `tests/test_export.py` AppTest sesuai struktur UI baru.
* Jalankan: `pytest -q`.

---

## Tahap 6: Studi Kasus 2 Pilot v2.3

**Tujuan:** output v2.3 di folder terpisah.

### Perintah Eksekusi
1. Kedaton:
   - `python -m src.data_pipeline.pipeline --aoi data/raw/aoi_kedaton.geojson --dem data/raw/demnas_bandar_lampung.tif --out-dir data/processed_pilot_dense_v2.3`
   - `python -m src.spatial.run_spatial --in-dir data/processed_pilot_dense_v2.3`
   - `python -m src.experiments.run_experiments --in-dir data/processed_pilot_dense_v2.3 --config config/default_params_v2_3.yaml --n-runs 30 --days 30 --backend sequential`
   - `python -m src.export.run_export --in-dir data/processed_pilot_dense_v2.3`
2. Jagabaya II: ulang dengan `aoi_jagabaya_ii.geojson` dan `--out-dir data/processed_pilot_residential_v2.3`.

### Verifikasi Akhir
* `git status` memastikan folder pilot v1.5 tidak berubah.
* `pytest -q` lulus 100%.
* Dashboard berjalan di pilot v1.5, pilot v2.3, `tanpa_dem`, dan AOI besar.
