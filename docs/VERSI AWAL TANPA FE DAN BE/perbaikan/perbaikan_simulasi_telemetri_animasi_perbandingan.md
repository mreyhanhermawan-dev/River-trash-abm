# Perbaikan simulasi: telemetri harian, recency, fallback TPS, burn-in, & perbandingan dinamis

Dokumen sinkron dari implementasi perbaikan simulasi & dashboard (Fase 3–5).

## 1. Telemetri harian (event pembuangan, status TPS, akumulasi sungai)

Model `WasteSimulationModel` (konstruktor arg `telemetry=True` default; Monte Carlo & sensitivity memakai `telemetry=False` agar iterasi tidak terbebani) kini merekam:

- **Event pembuangan** (`sim_events.parquet`, frame `sim_events.parquet`): satu baris per siklus pembuangan rumah tangga, dengan kolom `day`, `seq`, `agent_id`, `building_id`, `weight`, `action` (`tps`/`river`/`overflow`), `waste_kg`, `target_type`, `target_id`, `is_fallback`, koordinat asal (`x`,`y`) dan target (`target_x`,`target_y`), plus konversi `lon`/`lat` (WGS84) melalui `src/simulation/telemetry.py`.
- **Status TPS harian** (`sim_tps_daily.parquet`): per hari × TPS — `capacity_kg`, `load_kg`, `utilization_ratio`, `status` (`normal`/`near_full`/`full`), `accepted_kg`, `rejected_events`, `pickup_events`.
- **Akumulasi sungai harian** (`sim_river_daily.parquet`): per hari × segmen sungai — `local_waste_kg`, `local_waste_kg_daily`, `cumulative_waste_kg`.

Akses di model: `get_events_frame()`, `get_tps_daily_frame()`, `get_river_daily_frame()`, `get_telemetry_frames()`. `run_sim.py` menulis ketiga file di atas dan mendaftarkannya di `summary["outputs"]`. `run_live_simulation` (dashboard) mengembalikan `events_frame`, `tps_daily_frame`, `river_daily_frame`.

Helper transformasi frame (empty-safe, UTM→WGS84) ada di `src/simulation/telemetry.py`: `build_events_frame`, `build_tps_daily_frame`, `build_river_daily_frame`, `ensure_events_coords`.

## 2. Recency norma sosial

- `HouseholdAgent.last_action_day` diisi di `_dispose_to_tps` / `_dispose_to_river`.
- `update_subjective_norms` mengabaikan aksi tetangga yang terlalu lama (`spatial.norm_action_memory_days`, default 14 hari) dan mendecay bobot aksi dengan nilai `0.5 ** (age / spatial.norm_decay_half_life_days)` (default half-life 7 hari).

Konfigurasi baru di `config/default_params.yaml`:
```yaml
spatial:
  norm_action_memory_days: 14
  norm_decay_half_life_days: 7
overflow_feedback:
  fallback_next_tps: false
simulation:
  burn_in_days: 0
```

## 3. Fallback TPS

- `overflow_feedback.fallback_next_tps: true` mengaktifkan `WasteSimulationModel.fallback_tps_candidates(agent)`: kandidat TPS lain (kecualal TPS terdekat utama) diurutkan jarak posisi; agen mencoba `accept_waste`, dan disposal ke TPS lain dicatat dengan `is_fallback=True`.

## 4. Burn-in

- `simulation.burn_in_days` (atau arg `burn_in_days` di konstruktor model) menjalankan beberapa hari "warmup" sebelum horizon terukur: hari burn-in tidak memakai datacollector/telemetri, lalu counter hari & event/telemetry direset; state dinamik (penyalahgunaan, norma sosial, TPS, river) dipertahankan.

## 5. Analisis Monte Carlo lanjutan

`src/experiments/analysis.py` + integrasi di `run_monte_carlo`:

- `mc_convergence.parquet` (`build_convergence_frame`): running mean/std/CI95 per seed menambah.
- `mc_paired_diffs.parquet` (`build_paired_differences_frame`): selisih berpasangan baseline vs skenario per seed.

`src/experiments/sensitivity.py` (one-at-a-time: attitude mean, sigmoid theta, w3_pbc ±0.10):

- CLI `run_experiments --run-sensitivity [--sensitivity-runs N]` → `sensitivity.csv` + `sensitivity_summary.csv`.

## 6. Wilayah (regions) & perbandingan dinamis

- `src/regions.py`: `read_region_metadata`, `region_display_name`, `prettify_region_name`, `read_region_scale`, `list_aoi_regions`, `select_aoi_frame`, `filter_aoi_geojson`, `split_aoi_by_region`, `count_tps_in_aoi`, `validate_tps_availability`, `persist_region_result` (simpan wilayah baru ke `data/regions/<slug>/`).
- `discover_folders` (dashboard) juga memindai folder `data/regions` yang memiliki metadata.
- AOI upload multi-kelurahan dipecah per `region_name` menjadi beberapa workspace terisolasi (`prepare_upload_workspace` → list; `orchestrate_upload_pipeline` menerima list).
- Tab 3 "Perbandingan Dinamis Wilayah": memilih minimal 2 wilayah ber-`mc_summary.csv`, menampilkan tabel dengan normalisasi per rumah (`river_per_household_kg`, `overflow_per_100_hh`) serta peringatan bila `days`/`n_runs`/`base_seed`/`zone_type` berbeda antar wilayah.

## 7. Animasi Level 1 (aktivitas harian)

- Dashboard membaca frame telemetry (`sim_events.parquet`, `sim_tps_daily.parquet`, `sim_river_daily.parquet`) lewat `load_simulation_telemetry`; untuk folder tanpa event, satu run representatif (seed 42, 1 hari) dijalankan lewat `run_representative_telemetry`.
- Tab peta menampilkan selector hari dan bar aktivitas (`tps`, `river`, `overflow`) lewat `get_day_activity_figure`.
- Animasi rute fisik (graf jalan) ditunda.

---

## Update terakhir: koneksi antar river_id & metrik coverage/p-median

- `detect_bottleneck_candidates` sekarang mempertahankan `downstream_segment_id` asli
  (termasuk link lintas `river_id`); link yang kosong diisi dengan urutan segmen berikutnya
  dalam rantai yang sama.
- `run_experiments` menulis `scenario_coverage.parquet` (kolom: `scenario`,
  `coverage_threshold_m`, `n_households`, `n_within_threshold`, `coverage_pct`,
  `median_d_eff_tps`, `n_within_median`, `p_median_coverage_pct`) — coverage di
  threshold 50 m dan p-median dari `d_eff_tps` per skenario.
