# Implementation Plan: River Waste ABM & TPS Optimization

Dokumen ini adalah panduan implementasi teknis (*AI-Ready & Developer-Friendly Blueprint*) untuk membangun sistem **Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial & Kontur (DEMNAS)** sesuai spesifikasi pada `docs/prd_spesifikasi_teknis_simulasi_sampah_sungai_optimasi_tps_v1.5.md` (Versi 1.5).

**Status implementasi:** Fase 0, Fase 1, Fase 2, Fase 3, Fase 4, dan Fase 5 **selesai & terverifikasi**; Fase 6 belum dikerjakan.

**Riwayat revisi:** Revisi 2 (22 Desember 2026) — diselaraskan dengan implementasi Fase 0–1: struktur file aktual, data resmi Ina-Geoportal, penanganan DEMNAS, chunking/cache OSM, aturan clipping AOI, bukti output, dan pemetaan fase PRD v1.5. Revisi 3 (23 Desember 2026) — penyelarasan Fase 2–4: struktur file aktual, hasil pilot, output Monte Carlo & skenario what-if, serta bukti verifikasi 52 test. Revisi 4 (23 Desember 2026) — penyelarasan Fase 5: exporter GIS 4 layer + isochrone, CLI ekspor, dashboard 4 tab + live simulation + upload terisolasi, bukti ekspor 4 folder, dan total suite 72 passed.

## 1. Struktur Direktori Proyek

Struktur aktual (file bertanda ✅ sudah ada, ⬜ belum diisi implementasi Fase 6):

```text
project abm sampah/
├── config/
│   └── default_params.yaml       ✅ Parameter global TPB, bobot tanjakan, & batas performa
├── data/
│   ├── data download/            # Unduhan Ina-Geoportal (diabaikan git): GDB batas, tile DEMNAS, Excel TPS
│   ├── raw/
│   │   ├── aoi_bandar_lampung.geojson  ✅ AOI resmi Kota Bandar Lampung (region_name=kota_bandar_lampung)
│   │   ├── aoi.geojson                 ✅ Salinan AOI aktif
│   │   ├── aoi_kedaton.geojson         ✅ AOI pilot padat
│   │   ├── aoi_jagabaya_ii.geojson     ✅ AOI pilot perumahan
│   │   ├── aoi_uji_kecil.geojson       ✅ AOI uji kecil (uji tanpa DEM)
│   │   ├── demnas_bandar_lampung.tif   ✅ DEMNAS gabungan + tambalan selatan (siap pakai, EPSG:4326)
│   │   ├── dem_bandar_lampung.tif      ✅ DEM cadangan Copernicus GLO-30
│   │   └── tps_points.geojson          ✅ 75 TPS (hasil konversi Excel)
│   ├── processed/                ✅ Output pipeline AOI kota (lihat daftar output di Fase 1)
│   ├── processed_pilot_dense/    ✅ Output pilot Kel. Kedaton
│   ├── processed_pilot_residential/ ✅ Output pilot Kel. Jagabaya II
│   ├── processed_tanpa_dem/      ✅ Output uji fallback tanpa DEM
│   └── processed/osm_cache/      ✅ Cache respons OSMnx/Overpass (satu cache per out-dir)
├── scripts/
│   ├── siapkan_data_tanahair.py  ✅ GDB batas → AOI + DEMNAS merge/crop/tambal → DEM siap pakai
│   └── import_tps_xlsx.py        ✅ Excel TPS → tps_points.geojson
├── src/
│   ├── data_pipeline/            ✅ Fase 1 selesai
│   │   ├── pipeline.py           ✅ Orkestrator CLI + run_metadata.json + clipping AOI
│   │   ├── schema.py             ✅ Validasi data contract
│   │   ├── crs_utils.py          ✅ prepare_dem, get_local_utm, to_local_utm
│   │   ├── osm_fetcher.py        ✅ Fetch OSM (chunking ≤25 km², cache, mirror) + load lokal
│   │   ├── elevation.py          ✅ Elevasi/grade graf + elevasi/slope segmen sungai
│   │   └── cleaner.py            ✅ Largest component, rivers_to_lines, segment_rivers, snap
│   ├── spatial/                  ✅ Fase 2 selesai (network_analysis, bottleneck, clustering, run_spatial)
│   ├── simulation/               ✅ Fase 3-4 selesai (agents, model, run_sim, scenarios)
│   ├── experiments/              ✅ Fase 4 selesai (monte_carlo, run_experiments)
│   └── export/                   ✅ Fase 5 selesai (gis_exporter, run_export)
├── app/
│   └── dashboard.py              ✅ Fase 5 selesai (Streamlit + Folium, 4 tab)
├── tests/                        ✅ 72 test lulus (Fase 0-5; test Fase 6 menyusul)
├── requirements.txt              ✅ Versi terpin
└── README.md                     ✅ Termasuk alur data resmi Ina-Geoportal
```

## 2. Fase 0: Setup Environment & Konfigurasi ✅ SELESAI

**Tujuan:** Menyiapkan *environment* Python yang terisolasi dan file konfigurasi terpusat agar tidak ada angka *hardcoded* di dalam kode.

### Tugas

1. **Inisialisasi Virtual Environment & Dependencies**
   * Gunakan **Python 3.12** (venv proyek: `.venv`, Python 3.12.10).
   * Isi `requirements.txt` dengan versi terpin aktual:
     ```text
     osmnx>=2.2,<3
     networkx>=3.7,<4
     geopandas>=1.2,<2
     shapely>=2.1,<3
     rasterio>=1.5,<2
     mesa>=3.5,<4
     numpy>=1.26,<3
     pandas>=2.2,<4
     scipy>=1.12,<3
     pyyaml>=6.0,<7
     openpyxl>=3.1,<4
     joblib>=1.4,<2
     pyarrow>=15,<30
     streamlit>=1.35,<2
     folium>=0.16,<1
     streamlit-folium>=0.20,<1
     plotly>=5.20,<8
     pytest>=8.0,<10
     ```
     (`openpyxl` untuk impor Excel TPS, `pyarrow` untuk parquet, `joblib` untuk Monte Carlo paralel.)

2. **Buat `config/default_params.yaml`**
   * Definisikan seluruh parameter default simulasi dan topografi:
     ```yaml
     tpb_weights:
       w1_attitude: 0.3
       w2_norm: 0.3
       w3_pbc: 0.4
     decision_function:
       sigmoid_k: 6.0
       sigmoid_theta: 0.5
       dirty_river_alpha: 0.2
     topography:
       uphill_penalty_beta: 5.0          # Penalti jalan menanjak pada jarak efektif
       bottleneck_slope_threshold: 0.01  # Kemiringan sungai < 1% dianggap landai/rawan sumbatan
     spatial:
       neighbor_radius_m: 40.0
       max_snap_distance_m: 50.0
       max_agents_before_cluster: 5000
       cluster_radius_m: 25.0
     simulation:
       simulation_days: 30
       monte_carlo_runs: 30
       default_daily_waste_kg: 2.5
       default_storage_capacity_kg: 7.5
       default_tps_capacity_kg: 1000.0
       default_pickup_interval_days: 2
     scenarios:
       s1_new_tps_count: 2
       s1_new_tps_capacity_kg: 1000.0
       s1_min_distance_m: 100.0
       s2_pickup_interval_days: 1
       s3_attitude_boost: 0.15
     ```
     (File aktual `config/default_params.yaml` juga memuat blok `attitude_by_zone`, `overflow_feedback`, `river_pollution`, `waste_model`, `tps_status_thresholds`, serta `spatial.isolated_euclidean_factor`, `spatial.min_river_segment_m`, dan `spatial.norm_update_interval_days`.)

### Kriteria Verifikasi (Definition of Done)

* [x] `pip install -r requirements.txt` berhasil tanpa konflik dependensi (termasuk `rasterio`).
* [x] `config/default_params.yaml` dapat dimuat oleh Python menggunakan `yaml.safe_load` (bukti: `tests/test_config.py` lulus; `pytest -q` → 72 passed).

## 3. Fase 1: Data Ingestion, Elevasi (DEMNAS), & Preprocessing Pipeline ✅ SELESAI

**Target File:** `src/data_pipeline/crs_utils.py`, `osm_fetcher.py`, `elevation.py`, `cleaner.py`, `pipeline.py`, `schema.py`, `scripts/siapkan_data_tanahair.py`, `scripts/import_tps_xlsx.py`

### Tugas (sesuai implementasi aktual)

1. **Persiapan Data Resmi Ina-Geoportal (`scripts/siapkan_data_tanahair.py`, `scripts/import_tps_xlsx.py`)**
   * Membaca batas wilayah dari FileGDB `BATASWILAYAH_*` yang terekstrak bertingkat; level `kabkota`/`kecamatan`/`desa`, pencocokan persis `WADMKK = 'Kota Bandar Lampung'`; opsi `--list` untuk daftar nama resmi.
   * Menulis AOI GeoJSON dengan `region_name` & `zone_type` (divalidasi `schema.validate_layer`), reproyeksi ke `EPSG:4326`, mendukung `Polygon`/`MultiPolygon`.
   * Menggabungkan tile `DEMNAS_*.tif` tanpa CRS (di-assign `EPSG:4326`), memotong ke bbox AOI + buffer, menambal area di luar cakupan tile dengan DEM cadangan (Copernicus GLO-30) via `rasterio.warp.reproject`, mengisi sisa `NaN` dengan tetangga terdekat, menulis GeoTIFF `float32` ber-CRS `EPSG:4326`.
   * Mengonversi `Profil_TPS_Bandar_Lampung.xlsx` → `data/raw/tps_points.geojson` (duplikat persis dibuang, kapasitas "N Ton" → kg, non-ton memakai default 1.000 kg + flag `kapasitas_terbaca=false`).
2. **Auto-UTM Projection (`crs_utils.py`)**
   * `get_local_utm(aoi)` memakai `estimate_utm_crs()` (Bandar Lampung → `EPSG:32748`); `to_local_utm(gdf, utm)` memproyeksikan layer ke meter.
   * `prepare_dem(dem_path, utm, out_path)` memvalidasi CRS raster, mengisi `NoData` dari piksel valid terdekat, me-reproject ke UTM, dan menulis `data/processed/dem_utm.tif` (atau `<out-dir>/dem_utm.tif`).
3. **Ekstraksi Data Spasial (`osm_fetcher.py`)**
   * `load_aoi`: membaca & memvalidasi AOI; jika file tidak ada memberi pesan berisi daftar `aoi*.geojson` yang tersedia.
   * `load_or_fetch(layer, raw_dir, aoi, fetch_fn)`: memprioritaskan `data/raw/<layer>.(geojson|gpkg|shp)`; jika tidak ada, fetch OSM.
   * `load_or_fetch_roads` / `fetch_road_graph`: memprioritaskan `roads.(geojson|gpkg|shp)` lokal (dipotong ke AOI, diasumsikan sudah *noded*), atau fetch `ox.graph.graph_from_polygon(polygon, network_type='walk')` dengan retry & fallback `_split_in_half` + `nx.compose_all`; poligon AOI yang multipart memakai bagian terbesar (`_polygon_of`) dengan warning log.
   * `fetch_buildings`: tag `{'building': True}`, poligon → titik representatif, kolom `building_id`, `est_occupants` (default 4).
   * `fetch_rivers`: tag `waterway=river|stream|canal|riverbank` + `natural=water`.
   * **Ketahanan Overpass:** `_split_polygon` memecah area menjadi grid dengan luas sel ≤25 km²; `_fetch_features_once` memecah lagi ke sub-grid bila timeout/HTTP 413; hasil digabung dan dideduplikasi. Cache OSMnx di `<out-dir>/osm_cache`; endpoint mirror diatur via `OSM_OVERPASS_URL` (default `https://overpass.openstreetmap.fr/api`), `requests_timeout=120`.
4. **Integrasi Elevasi & Kemiringan (`elevation.py`)**
   * `attach_elevation_to_graph(G, dem_path=None)`: parameter `dem_path` adalah path raster UTM hasil `prepare_dem`. Jika ada: `ox.elevation.add_node_elevations_raster(G, str(dem_path), cpus=1)`, node non-finite diisi median elevasi valid, lalu `ox.elevation.add_edge_grades(G)` (atribut `grade`, `grade_abs`); `G.graph['has_dem'] = True`.
   * Jika `dem_path` kosong: semua node `elevation = 0`, edge `grade = grade_abs = 0.0`, `has_dem = False`, warning log.
   * `sample_river_elevation(segments, dem_path=None)`: menerima GeoDataFrame segmen sungai UTM; mengambil elevasi titik awal & akhir segmen (`rasterio.sample`), mengisi NaN dari titik valid terdekat (KDTree), lalu `slope = (elev_end − elev_start) / length_m`; tanpa DEM → `elev_start/elev_end/slope = NaN` (bottleneck nonaktif). Penentuan arah hulu→hilir dilakukan di Fase 2.
5. **Data Cleaning & Edge Cases (`cleaner.py`)**
   * **Disconnected Graph:** `keep_largest_component` mengambil komponen terlemah-terhubung terbesar (`weakly_connected_components`).
   * **Snapping:** `snap_points_to_graph` menghubungkan titik bangunan & TPS ke node jalan terdekat (`ox.distance.nearest_nodes`), mencatat `street_node`, `snap_distance_m`, dan `isolated = snap_distance_m > max_snap_distance_m` (default 50 m). Fallback Euclidean ×1,3 untuk `isolated` dipakai di Fase 2/3.
   * **Sungai:** poligon → garis tepi (`rivers_to_lines`), lalu `segment_rivers` memotong tiap garis per ±`--river-step-m` (default 50 m) menjadi `part_id`, `segment_id` unik (`{river_id}_p{part_id:02d}_{seq:04d}`), `segment_seq`, `length_m`, `river_name`, `water_type`.
   * **Clipping AOI (`pipeline.py` & `osm_fetcher.py`):** bangunan, jalan lokal, & TPS difilter dengan `intersects`; geometri sungai di-`intersection` dengan AOI lalu di-explode; seluruh layer lokal dipotong ke AOI sebelum diproses.
6. **Orkestrator (`pipeline.py`)**
   * CLI: `python -m src.data_pipeline.pipeline --aoi ... --dem ... [--raw-dir data/raw] [--out-dir data/processed] [--river-step-m 50]`.
   * Output: `road_network.graphml`, `households.parquet` (`building_id`, `est_occupants`, `street_node`, `snap_distance_m`, `isolated`, `geometry`), `river.parquet` (`river_id`, `part_id`, `segment_id`, `segment_seq`, `length_m`, `river_name`, `water_type`, `elev_start`, `elev_end`, `slope`, `geometry`), `tps.parquet`, `dem_utm.tif`, `aoi_utm.geojson`, `run_metadata.json` (mencatat `isolated_tps`).
   * `run_metadata.json` mencatat `generated_at`, `aoi_path`, `utm_crs`, `has_dem`, `dem_source`, `counts` (graph nodes/edges, households, isolated, river segments, tps), dan `params`.

### Bukti Output Aktual

| Run | AOI | Household | Graf (node/edge) | Segmen sungai | TPS | Catatan |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| Kota + DEMNAS | `data/raw/aoi_bandar_lampung.geojson` | 146.249 (23.977 isolated) | 30.644 / 77.184 | 1.309 (63,51 km) | 75 | `has_dem=true`, elevasi node −1,2 s.d. 505,2 m; mean `|grade|` 0,0285; 525 segmen `|slope|<0,01` |
| Pilot padat | `data/raw/aoi_kedaton.geojson` | 559 (118 isolated) | 328 / 766 | 49 (1,924 km) | 2 | `data/processed_pilot_dense/` |
| Pilot perumahan | `data/raw/aoi_jagabaya_ii.geojson` | 2.629 (368 isolated) | 251 / 610 | 13 (439 m) | 1 | `data/processed_pilot_residential/` |
| Tanpa DEM | `data/raw/aoi_uji_kecil.geojson` | 358 | 34 / 72 | 0 | 0 | `has_dem=false`; seluruh 72 edge `grade=0.0`; `data/processed_tanpa_dem/` |

### Kriteria Verifikasi (Definition of Done)

* [x] Memasukkan `aoi.geojson` + `dem.tif` berhasil menghasilkan `road_network.graphml` (dengan atribut `elevation` dan `grade`), `households.parquet`, dan `river.parquet` di `data/processed/`. **Bukti:** run kota + 2 pilot di tabel atas; `river.parquet` 1.309 segmen tanpa `NaN` pada `slope`; `run_metadata.json` `has_dem: true`.
* [x] Jika `dem.tif` tidak diberikan, sistem tetap berjalan lancar dengan `grade = 0.0`. **Bukti:** `data/processed_tanpa_dem/run_metadata.json` → `has_dem: false`, `dem_source: null`, 72 edge dengan nilai unik `grade = 0.0`.
* [x] Test unit Fase 0-1 lulus: `pytest -q` → **72 passed** (total suite hingga Fase 5; `test_config`, `test_schema`, `test_crs_utils`, `test_cleaner`, `test_elevation`, `test_osm_fetcher`, `test_prep_tanahair`; termasuk test clipping geometri `roads` lokal yang melintasi AOI, klasifikasi `water_type`, dan retry fetch graf jalan).

## 4. Fase 2: Spatial Network & Bottleneck Engine - SELESAI

**Target File:** `src/spatial/network_analysis.py`, `src/spatial/bottleneck.py`, `src/spatial/clustering.py`, `src/spatial/run_spatial.py`, `tests/test_spatial.py`

### Interface dari Fase 1 (siap dikonsumsi)

* `road_network.graphml` (UTM): node `x`, `y`, `elevation`; edge `length`, `grade`, `grade_abs`; atribut graf `has_dem`.
* `households.parquet` (UTM): `building_id`, `est_occupants`, `street_node` (node graf hasil snap), `snap_distance_m`, `isolated`, `geometry` (titik).
* `tps.parquet` (UTM): `tps_id`, `capacity_kg`, `pickup_interval`, kolom metadata TPS, `street_node`, `snap_distance_m`, `isolated`, `geometry`.
* `river.parquet` (UTM): `river_id`, `part_id`, `segment_id`, `segment_seq`, `length_m`, `river_name`, `water_type`, `elev_start`, `elev_end`, `slope`, `geometry` (`LineString`). `slope` mengikuti arah geometri (belum tentu hulu→hilir).
* `run_metadata.json`: `has_dem` untuk memutuskan apakah layer bottleneck aktif.

### Tugas

1. **Spatial Clustering Fallback (`clustering.py`)**
   * Jika `len(households) > 5000`, gabungkan rumah berdekatan dalam radius $25\text{ m}$ menjadi *Super-Agent* dengan atribut `weight`, `est_occupants`, dan `is_super_agent`; urutan deterministik berdasarkan `building_id`.
   * Greedy `cKDTree` hanya memproses titik yang belum diklaim; re-snap centroid via `snap_points_to_graph()`.
   * Catat *warning log* jika hasil clustering masih `> max_agents` (AOI kota: 146.249 -> 44.440 Super-Agent); pilot Kedaton (559) & Jagabaya II (2.629) berada di bawah ambang.
2. **Perhitungan Jarak Efektif Berbobot Tanjakan (`network_analysis.py`)**
   * Untuk setiap ruas jalan (*edge*) $e$, hitung bobot jarak efektif:
     $$L_{\text{eff}}(e) = L_e \cdot \left(1 + \beta \cdot \max(0, \text{grade}_e)\right)$$
     *(Jalan menanjak diberi penalti $\beta$, jalan menurun tetap menggunakan panjang asli $L_e$; `length`/`grade` non-finite divalidasi).*
   * Bangun `DiGraph` ringan via `_to_effective_digraph()` dengan bobot `effective_length` minimum di antara edge paralel `(u, v)`, lalu jalankan Multi-Source Dijkstra berbasis `heapq` dengan tuple `(dist, tie_idx, node, source_id)` pada `G.reverse(copy=False)` agar arah bobot sesuai perjalanan **rumah -> TPS/sungai**.
   * Normalisasi `street_node` via `_resolve_node_map()` untuk node `int`, `str`, atau tuple GraphML (jalan lokal); node tidak ditemukan/unreachable menghasilkan `inf`/`None` + warning log.
   * Konsistensi filter sungai (Opsi A): `water_type == "water"` dan geometri kosong/0-panjang dikecualikan sebelum `d_eff_sungai` & `nearest_river_segment_id`, sama seperti `bottleneck.py`.
   * Gunakan `street_node`/`snap_distance_m` hasil Fase 1; untuk `isolated = True` (rumah maupun 18/75 TPS kota), terapkan *fallback* jarak Euclidean x `isolated_euclidean_factor` (1,3) + warning log.
   * *Edge Case:* Jika belum ada TPS/sungai atau graf kosong, set `d_eff_tps`/`d_eff_sungai = float('inf')` dan `nearest_* = None` tanpa `NaN`.
3. **Deteksi Titik Rawan Sumbatan Sungai (`bottleneck.py`)**
   * Segmen sungai +-50 m sudah dihasilkan Fase 1 (`segment_rivers`).
   * Tangani `rivers.empty` maupun kondisi kosong setelah filter `water_type != "water"`; orientasikan segmen hulu->hilir per `(river_id, part_id)` dari `elev_start` segmen pertama vs `elev_end` segmen terakhir (jika `elev_end_part > elev_start_part` balik urutan; jika sama/flat pertahankan urutan asli).
   * Tetapkan kolom eksplisit `flow_order`, `elev_up`, `elev_down`, `flow_slope = (elev_down - elev_up) / length_m`, `downstream_segment_id`, `is_bottleneck_candidate = abs(flow_slope) < bottleneck_slope_threshold`, dan `bottleneck_enabled`.
   * Jika `has_dem` bernilai `False`: log *warning*, set `is_bottleneck_candidate = False`, `bottleneck_enabled = False`. Setelah simulasi ABM selesai, gabungkan dengan total volume sampah yang masuk di hulu/segmen tersebut untuk menghitung skor risiko sumbatan.
4. **Orkestrator CLI (`run_spatial.py`)**
   * CLI `python -m src.spatial.run_spatial --in-dir <folder_output_fase1>` membaca output Fase 1 + `config/default_params.yaml` dan memakai `graph_has_dem(G, meta)`.
   * Menjalankan `cluster_households()` -> `compute_spatial_distances()` -> `detect_bottleneck_candidates()`.
   * Menyimpan `households_spatial.parquet`, `river_bottleneck.parquet`, dan `spatial_metadata.json` (mencatat `counts`, `isolated_tps`, `max_tps_snap_m`, `unreachable_tps_households`, `unreachable_river_households`, `duration_s`, `has_dem`).

### Kriteria Verifikasi (Definition of Done)

* [x] Rute menanjak menghasilkan `d_eff_tps` yang lebih besar dibandingkan panjang jalan 2D. **Bukti:** `test_slope_weighting_direction` (150 m vs 100 m); pilot padat 559, perumahan 2.629, tanpa DEM 358 household (inf/None bersih) berhasil dihitung.
* [x] Setiap rumah tangga memiliki nilai `d_eff_tps`, `d_eff_sungai`, dan `nearest_river_segment_id` bebas `NaN`. **Bukti:** `households_spatial.parquet` kedua pilot 0 `NaN`/`Inf`; 19 & 6 kandidat bottleneck; filter `water_type == water` sinkron dengan `river_bottleneck.parquet`.
* [x] Waktu eksekusi untuk $1.000$ agen selesai dalam $\le 20\text{ detik}$. **Bukti:** `spatial_metadata.json` 0,5547 s (559 agen), 1,0011 s (2.629 agen), dan 0,0323 s (tanpa DEM).

## 5. Fase 3: ABM Core Engine (Theory of Planned Behavior) - SELESAI

**Target File:** `src/simulation/agents.py`, `src/simulation/model.py`, `src/simulation/run_sim.py`, `tests/test_abm.py`

### Interface dari Fase 2 (siap dikonsumsi)

* `households_spatial.parquet`: `building_id`, `est_occupants`, `weight`, `is_super_agent`, `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`, `isolated`, `geometry`.
* `tps.parquet` (kosong diperbolehkan): `tps_id`, `capacity_kg`, `pickup_interval`, `geometry`.
* `river_bottleneck.parquet` (kosong diperbolehkan): `segment_id`, `downstream_segment_id`, `is_bottleneck_candidate`, `bottleneck_enabled`, `flow_slope`, `geometry`.
* `aoi_utm.geojson`: kolom `zone_type` (`dense`/`residential`) untuk profil distribusi sikap.

### Tugas

1. **Konfigurasi (`config/default_params.yaml`)**
   * Tambah `spatial.norm_update_interval_days: 7`, `waste_model.waste_per_occupant_kg: 0.625`, dan `tps_status_thresholds` (`near_full_ratio: 0.8`, `full_ratio: 1.0`). Seluruh parameter lain memakai kunci yang sudah ada (bobot TPB, `sigmoid_k`, `sigmoid_theta`, `dirty_river_alpha`, `overflow_feedback`, `river_pollution`, `simulation`, `attitude_by_zone`).
2. **Agen (`agents.py`, Mesa 3.5.4)**
   * **`HouseholdAgent`**: atribut `building_id`, `pos`, `weight`, `est_occupants`, `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`, `attitude` (normal terklip `[0,1]` sesuai zona), `subjective_norm` (init `0.5`), `daily_waste_kg`, `storage_capacity_kg`, `current_waste_kg`, `last_action` (`None`/`"tps"`/`"river"`), `penalty_steps_left`, `neighbor_indices`, `total_waste_to_tps_kg`, `total_waste_to_river_kg`, `overflow_count`, `tps_disposal_count`, `river_disposal_count`.
     * `daily_waste_kg = est_occupants * waste_per_occupant_kg` (`est_occupants` Super-Agent sudah dijumlahkan pada clustering Fase 2); `storage_capacity_kg = default_storage_capacity_kg * weight`.
     * `compute_pbc()` menerapkan guard: `d_eff_tps` tidak hingga -> `0.0`; `d_eff_sungai` tidak hingga -> `1.0 * S_TPS`; jumlah nol -> `0.5 * S_TPS`; selain itu `(d_eff_sungai / (d_eff_sungai + d_eff_tps)) * S_TPS`. Penalti overflow mengalikan PBC dengan `pbc_penalty_multiplier` selama `penalty_steps_left > 0`; `penalty_steps_left` hanya dikurangi pada siklus pembuangan (`current_waste_kg >= storage_capacity_kg`), bukan tiap hari.
     * `compute_disposal_probability()` menghitung sigmoid dengan eksponen `-k*(I_TPS - theta)` terklip ke `[-60, 60]` sebelum `math.exp()`.
     * `step()`: akumulasi sampah harian; saat `current_waste_kg >= storage_capacity_kg`, undi `r`; `r <= P_TPS` -> TPS terdekat (bila tersedia & `accept_waste()` berhasil); TPS penuh/overflow -> paksa sungai, `overflow_count += weight`, penalti `penalty_duration_steps`; `r > P_TPS` -> sungai; reset `current_waste_kg = 0.0`.
   * **`TPSAgent`**: `tps_id`, `capacity_kg`, `pickup_interval`, `current_load_kg`, `overflow_events_total`, `total_accepted_kg`; `status_factor()` (`<80% -> 1.0`, `80-99.9% -> 0.2`, `>=100% -> 0.0`; guard `capacity_kg <= 0 -> 0.0`); `accept_waste()` menolak & mencatat overflow bila kapasitas tidak cukup; `empty()` mereset muatan.
   * **`SanitationAgent`**: mengosongkan TPS saat `day > 0 and day % pickup_interval == 0`.
3. **Model (`model.py`, Mesa 3.5+ `super().__init__(rng=seed)`)**
   * Menerima `households_spatial`, `tps`, `river_bottleneck`, `params`, `zone_type`, `seed`; membangun KDTree tetangga radius `spatial.neighbor_radius_m` (40 m) **sekali** di `__init__` dan menyimpan `neighbor_indices` (tanpa self).
   * Urutan tick harian: `SanitationAgent.step()` -> `HouseholdAgent` via `agents_by_type[HouseholdAgent].shuffle_do("step")` -> `update_subjective_norms()` setiap kelipatan `norm_update_interval_days` -> `DataCollector.collect(self)`.
   * `update_subjective_norms()`: fraksi tetangga berbobot `weight` yang `last_action == "tps"` dibagi total bobot tetangga; komponen netral `0.5` bila tidak ada tetangga atau belum ada tetangga bertindak; `SN = max(0, komponen - dirty_river_alpha * C_sungai)`; `C_sungai = clip(cumulative_waste_segmen / dirty_ref_kg_per_segment, 0, 1)` atau `0.0` bila `nearest_river_segment_id is None`; guard `dirty_ref_kg_per_segment <= 0` memakai fallback 100 kg.
   * `river_waste_local_kg` mencatat buangan per segmen; `compute_cumulative_river_waste()` mempropagasi hulu -> hilir mengikuti `downstream_segment_id` dengan *visited/cycle guard*.
   * `DataCollector` harian mencatat `day`, `waste_to_tps_kg`, `waste_to_river_kg`, `overflow_events`, `overflow_waste_kg`, `mean_p_tps`, `river_disposal_share`, `tps_utilization_mean`, `tps_disposals`, `river_disposals`. Metrik `overflow_events`/`tps_disposals`/`river_disposals` dalam satuan rumah (`weight`), volume dalam kg.
   * `get_river_results()` menambahkan `local_waste_kg`, `cumulative_waste_kg`, dan `bottleneck_risk_score = cumulative_waste_kg * (1.0 jika kandidat bottleneck, 0.25 jika bukan)`; `get_summary()` mengembalikan ringkasan JSON-serializable termasuk parameter, seed, total kg, overflow, share, dan sisa sampah.
4. **Orkestrator CLI (`run_sim.py`)**
   * CLI: `python -m src.simulation.run_sim --in-dir <folder_fase2> [--days 30] [--seed 42] [--config ...]`; membaca `households_spatial.parquet`, `tps.parquet`, `river_bottleneck.parquet`, `aoi_utm.geojson` (zone_type), dan `config/default_params.yaml`.
   * Menyimpan `sim_daily.parquet`, `sim_households.parquet`, `sim_river_bottleneck.parquet`, dan `sim_summary.json` ke `--in-dir`.
5. **Unit Test (`tests/test_abm.py`)**
   * 6 test: `test_tpb_math_and_sigmoid_bounds`, `test_no_tps_and_no_river_edge_case`, `test_overflow_feedback`, `test_isolated_neighbor_and_super_agent_weight`, `test_cumulative_river_waste_and_cycle_guard`, `test_simulation_speed_1000_agents`.

### Guard Wajib Fase 3 (dari audit Fase 2)

* **Kasus tanpa DEM / `inf`:** di `data/processed_tanpa_dem` (358 rumah, 0 TPS, 0 sungai) PBC = `0.0` tanpa pembagian; simulasi selesai tanpa `NaN`/crash dan seluruh 26.850 kg buangan tercatat ke sungai.
* **Super-Agent (`weight > 1`):** `daily_waste_kg` memakai `est_occupants` agregat Fase 2; `storage_capacity_kg` dan voting tetangga `SN_i(t)` dikalikan `weight`; statistik event dicatat berbobot rumah.
* **Kapasitas TPS Jagabaya II:** baseline 30 hari mencatat 4.239 kejadian overflow berbobot rumah dan 187.200 kg ke sungai - sesuai catatan kapasitas TPS Kali Raman 1.000 kg vs timbulan 6.572,5 kg/hari; dianalisis pada skenario Fase 4 (§6: S1 menurunkan overflow ke 3.374,8 kejadian dan sungai 8,41%; S3 sungai 8,91% dengan overflow 4.340,0 karena kapasitas 3.000 kg masih di bawah timbulan harian).
* **Skala AOI kota:** pilot Kedaton (559) dan Jagabaya II (2.629) dipakai untuk pengembangan & validasi Fase 3-4; AOI kota masih 44.440 Super-Agent.

### Kriteria Verifikasi (Definition of Done)

* [x] Simulasi 30 hari untuk $1.000$ agen selesai dalam $< 5\text{ detik}$. **Bukti:** `test_simulation_speed_1000_agents` lulus; pilot Kedaton 0,9507 s (559 agen), Jagabaya II 3,5715 s (2.629 agen), tanpa DEM 0,4993 s (358 agen).
* [x] Volume sampah terakumulasi per segmen sungai tercatat dengan benar untuk perhitungan *bottleneck*. **Bukti:** `test_cumulative_river_waste_and_cycle_guard` lulus; `sim_river_bottleneck.parquet` pilot berisi `local_waste_kg`, `cumulative_waste_kg`, `bottleneck_risk_score` (Kedaton 49 segmen, Jagabaya II 13 segmen; tanpa DEM 0 segmen dengan skema kolom lengkap).

## 6. Fase 4: Monte Carlo Runner & Skenario What-If ✅ SELESAI

**Target File:** `src/simulation/scenarios.py`, `src/experiments/monte_carlo.py`, `src/experiments/run_experiments.py`, `tests/test_experiments.py`

### Tugas (sesuai implementasi aktual)

1. **Definisi Skenario & Optimasi TPS (`scenarios.py`)**
   * Dataclass `ScenarioSpec(name, label, description, households_spatial, tps, river_bottleneck, params, recommended_tps)`.
   * `select_new_tps_locations()` greedy iteratif: skor hotspot aman terhadap `inf` (`d_eff_sungai` non-finite -> berbasis `d_eff_tps`; `d_eff_tps` non-finite -> `1e6 / max(d_eff_sungai, 1.0)`; keduanya non-finite -> `0.0`), `used_nodes` mencegah TPS menumpuk di node yang sama, jarak minimum opsional `min_distance_m` (default 100 m dari config `s1_min_distance_m`, fallback bila semua kandidat terlalu dekat), TPS ditempatkan di node graf terdekat, dan `compute_spatial_distances()` dipanggil ulang setiap iterasi untuk memperbarui `d_eff_tps`/`nearest_tps_id`. TPS baru: `tps_id="TPS-NEW-01"` dst., `capacity_kg`, `pickup_interval` default, `is_recommended=True`, metadata kolom eksplisit (StringDtype/bool/kapasitas), `hotspot_score`, `street_node` bertipe node graf, `snap_distance_m=0.0`, `isolated=False`, `geometry=Point(x_node, y_node)`; TPS eksisting kosong tetap mewarisi CRS rumah dan tipe node graf.
   * `build_scenarios()` menghasilkan `S0` (baseline), `S1` (+2 TPS baru, kapasitas 1.000 kg), `S2` (`pickup_interval=1`), `S3` (`S1 + S2 + attitude_by_zone[zone_type].mean + 0.15`, klip `<= 1.0`; bila profil `zone_type` belum ada, menyalin fallback `dense` agar boost aktif); seluruh `params` di-`copy.deepcopy` per skenario; `recommended_tps` kosong selalu berskema lengkap + CRS UTM.
2. **Monte Carlo Engine (`monte_carlo.py`)**
   * `_run_single(scenario, days, seed, zone_type)` menjalankan `WasteSimulationModel(...).run(days)` dengan `copy.deepcopy(params)` per run dan mengembalikan ringkasan tanpa `params`, dataframe harian, serta hasil sungai per segmen bertanda `scenario`/`seed`.
   * `run_monte_carlo()` memakai paired deterministic seeds `[base_seed + i for i in range(n_runs)]` untuk semua skenario; backend `threads` (default, `Parallel(n_jobs=n_jobs, prefer="threads")`), `loky`, atau `sequential`.
   * Agregasi: `runs_df` (1 baris per `(scenario, seed)`), `daily_df` (mean/std per `(scenario, day)`), `summary_df` (mean/std/median/ci95 untuk `total_waste_to_river_kg`, `total_waste_to_tps_kg`, `river_disposal_share`, `total_overflow_events`, `mean_p_tps`, plus `river_reduction_pct` paired vs `S0` dengan safeguard pembagi nol), `river_df` (mean/std `local_waste_kg`/`cumulative_waste_kg`/`bottleneck_risk_score` per segmen sungai), `recommended_tps`, `duration_s`, dan `backend`.
3. **Orkestrator CLI (`run_experiments.py`)**
   * CLI: `python -m src.experiments.run_experiments --in-dir <folder_fase2> --n-runs 30 --days 30 --backend threads`; membaca `road_network.graphml`, `households_spatial.parquet`, `tps.parquet`, `river_bottleneck.parquet`, `aoi_utm.geojson` (`zone_type`), dan `config/default_params.yaml`; argumen override `--s1-new-tps`, `--s1-capacity-kg`, `--s1-min-distance-m` diteruskan ke `build_scenarios()` dan dicatat di metadata `scenario_overrides`.
   * Menyimpan ke `--in-dir`: `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, `experiments_metadata.json`; mencatat durasi + backend dan memberi warning bila MC > 30 s.
4. **Unit Test (`tests/test_experiments.py`)**
   * 13 test: 5 test inti (`test_s1_greedy_adds_non_overlapping_tps`, `test_s2_and_s3_parameter_overrides`, `test_monte_carlo_paired_seeds_and_aggregation`, `test_monte_carlo_no_tps_no_river_edge_case`, `test_monte_carlo_speed_1000_agents`) + 5 test perbaikan/opsi (`test_s1_min_distance_and_fallback`, `test_s3_missing_zone_profile_uses_dense_fallback`, `test_zero_baseline_river_reduction_safeguard`, `test_build_scenarios_empty_tps_dtypes_and_recommended_schema`, `test_run_experiments_outputs_and_cli_overrides`) + 3 test hardening edge case (`test_monte_carlo_single_run_std_zero_not_nan`, `test_select_new_tps_empty_households_guard`, `test_invalid_street_node_falls_back_to_geometry`).

### Bukti Output Pilot (30 run x 30 hari, paired seeds 42-71, `backend="threads"`)

| Pilot / Skenario | Sampah ke sungai (kg, μ ± σ) | Sampah ke TPS (kg, μ ± σ) | Overflow events (μ ± σ) | mean_p_tps (μ ± σ) | Reduksi sungai vs S0 (%, μ ± σ) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Kedaton S0 (Baseline) | 27.672,75 ± 389,89 | 14.252,25 ± 389,89 | 0 ± 0 | 0,3470 ± 0,0044 | 0 |
| Kedaton S1 (Tambah TPS) | 25.133,25 ± 378,89 | 16.791,75 ± 378,89 | 0 ± 0 | 0,4069 ± 0,0050 | 9,18 ± 0,57 |
| Kedaton S2 (Percepat Angkut) | 27.672,75 ± 389,89 | 14.252,25 ± 389,89 | 0 ± 0 | 0,3470 ± 0,0044 | 0 |
| Kedaton S3 (Kombinasi + Edukasi) | 21.537,50 ± 416,05 | 20.387,50 ± 416,05 | 0 ± 0 | 0,4908 ± 0,0049 | 22,17 ± 0,93 |
| Jagabaya II S0 (Baseline) | 187.200,00 ± 0,00 | 9.975,00 ± 0,00 | 4.287,9 ± 67,0 | 0,2826 ± 0,0008 | 0 |
| Jagabaya II S1 (Tambah TPS) | 171.461,00 ± 183,44 | 25.714,00 ± 183,44 | 3.374,8 ± 60,3 | 0,3231 ± 0,0009 | 8,41 ± 0,10 |
| Jagabaya II S2 (Percepat Angkut) | 187.200,00 ± 0,00 | 9.975,00 ± 0,00 | 4.287,9 ± 67,0 | 0,3002 ± 0,0008 | 0 |
| Jagabaya II S3 (Kombinasi + Edukasi) | 170.529,25 ± 185,88 | 26.645,75 ± 185,88 | 4.340,0 ± 68,7 | 0,3899 ± 0,0009 | 8,91 ± 0,10 |

* Rekomendasi TPS (`recommended_tps.parquet`): 2 titik per pilot, yaitu `TPS-NEW-01` & `TPS-NEW-02` di node jalan berbeda (Kedaton: node `6128889769` skor 17,1217 dan `6731310681` skor 13,5100; Jagabaya II: node `6128239720` skor 8,8713 dan `6128089534` skor 4,5471).
* Catatan jujur pilot perumahan: 2 TPS baru menambah 2.000 kg kapasitas sehingga S1 menurunkan overflow dari 4.287,9 ke 3.374,8 kejadian dan sungai 8,41%; S3 menurunkan sungai 8,91% tetapi overflow 4.340,0 karena total kapasitas 3.000 kg masih di bawah timbulan 6.572,5 kg/hari dan edukasi meningkatkan percobaan buang ke TPS.
* Durasi CLI (run verifikasi setelah perbaikan): Kedaton build 0,3009 s + MC 15,0719 s (total 16,0917 s); Jagabaya II build 1,1257 s + MC 72,2906 s (total 73,7208 s). Seluruh 6 output `mc_summary.csv` (mean/std/median/ci95), `mc_runs.parquet` (120 baris), `mc_daily.parquet` (120 baris), `mc_river_bottleneck.parquet` (196 & 52 baris), `recommended_tps.parquet`, `experiments_metadata.json` tersimpan di kedua folder pilot tanpa `NaN`/`Inf` pada metrik utama.
* Optimasi hot-path Fase 3 (penggantian `np.clip`/`iterrows` dengan `math`/`min`-`max`, cache tetangga, `to_dict("records")`) mempertahankan hasil seed 42 identik (0 selisih metrik utama) dan mempercepat simulasi tunggal menjadi 0,185 s / 0,7408 s / 0,0983 s (Kedaton / Jagabaya II / tanpa DEM).

### Kriteria Verifikasi (Definition of Done)

* [x] 30 *Monte Carlo runs* (1.000 agen, 30 hari) selesai dalam $< 30\text{ detik}$. **Bukti:** `test_monte_carlo_speed_1000_agents` lulus dalam **9,02 s** (1 skenario, `backend="threads"`); `pytest -q` -> **72 passed** (60 test Fase 0-4 + 12 test Fase 5).

## 7. Fase 5: Dashboard Interaktif & Ekspor GIS ✅ SELESAI

**Target File:** `app/dashboard.py`, `src/export/gis_exporter.py`, `src/export/run_export.py`, `tests/test_export.py`

### Tugas

1. **Ekspor ke QGIS (`gis_exporter.py` + CLI `run_export.py`)**
   * Ekspor 4 layer siap cetak dalam `EPSG:4326`: `risk_map.geojson`, `recommended_tps.geojson`, `bottleneck_map.geojson`, dan `isochrones.geojson` (buffer UTM lokal 50/100/200 m), dengan sanitasi strict JSON (`NaN`/`Infinity` → `null`), fallback per layer, dan filter skenario.
2. **Streamlit Dashboard (`dashboard.py`)**
   * **Sidebar:** Upload `aoi.geojson` & `dem.tif` (opsional), *slider* bobot TPB ($w_1, w_2, w_3$), penalti tanjakan ($\beta$), kapasitas TPS, dan jadwal angkut, dengan tombol **Jalankan Simulasi Ulang** (hasil live di `st.session_state`, tidak menulis disk).
   * **Main Panel:** 4 tab — Peta interaktif (`Folium`) dengan toggle layer *Risk Map*, *TPS Eksisting/Rekomendasi*, *River Bottleneck Segments*, *Isochrone*; Analisis Skenario (`Plotly`) dengan error bar `std`/`ci95`; Perbandingan 2 Pilot; Upload AOI/DEM & unduh GeoJSON/CSV per skenario.

### Bukti Implementasi

* `gis_exporter.py` & `run_export.py`: ekspor manual 4 file valid JSON strict `EPSG:4326` pada pilot dense S0 (risk 559, TPS 4, bottleneck 49 hanya `S0`, isochrone 3 `tps_count=2`), dense S1 (isochrone `tps_count=4`), residential S1 (risk 2.629, TPS 3, bottleneck 13, isochrone 3), `tanpa_dem` (risk 358 dengan `d_eff_*` null; 3 layer lain kosong berskema), dan `data/processed` (risk 44.440, TPS 75, bottleneck 1.104, isochrone 3).
* `dashboard.py`: AppTest smoke lulus untuk pilot dense, `tanpa_dem`, dan `data/processed` tanpa exception; server Streamlit headless health `ok`; folder besar `data/processed` memakai tombol ekspor lazy (tidak auto-ekspor 44.440 titik).
* Live simulation: bobot TPB dinormalisasi + fallback config; `β` menghitung ulang `compute_spatial_distances()` pada salinan `households_spatial` (diverifikasi `d_eff_tps` berubah 862,2 → 884,7 → 951,3 m); kapasitas/jadwal mengubah kolom `capacity_kg`/`pickup_interval` salinan TPS skenario; seluruh file folder pilot tidak berubah.
* Upload AOI/DEM/TPS: validasi `region_name`/`zone_type`/CRS DEM/skema TPS, workspace `tempfile.mkdtemp(prefix="abm_upload_")`, orkestrasi Fase 1→4 (`backend="sequential"`, `n_jobs=1`, progress log), guard path repo, dan pembersihan saat proses selesai.

### Kriteria Verifikasi (Definition of Done)

* [x] `streamlit run app/dashboard.py` berjalan lancar dan menampilkan lapisan *bottleneck* saat `dem.tif` diunggah; seluruh fallback (`tanpa_dem`, `data/processed`) aman.
* [x] 4 layer GeoJSON valid untuk pilot, `tanpa_dem`, dan `data/processed`; tidak ada token `Infinity`/`NaN`; semua layer `EPSG:4326`; unduhan mengikuti skenario terpilih.
* [x] Simulasi live bereaksi terhadap bobot TPB, `β`, kapasitas, dan jadwal tanpa menimpa output disk.
* [x] Upload terisolasi tidak menulis ke `data/processed*` repo.
* [x] `pytest -q -p no:cacheprovider` -> **72 passed** (60 test Fase 0-4 + 12 test Fase 5).

## 8. Fase 6: Testing & Pengujian 2 Lokasi Pilot

**Target File:** `tests/test_abm.py`, `tests/test_spatial.py`

### Tugas

1. **Automated Unit Tests (`pytest`)**
   * `test_tpb_math`, `test_no_tps_edge_case`, `test_overflow_feedback`, `test_isolated_neighbor`.
   * `test_slope_weighting`: pastikan jalan menanjak ($\text{grade} > 0$) memiliki `effective_length > length`, sedangkan jalan menurun ($\text{grade} < 0$) tetap `effective_length == length`.
   * `test_missing_dem_fallback`: pastikan pipeline tidak *crash* saat `dem.tif = None`.
   * Test Fase 2–6 lain: clustering >5.000 agen (radius 25 m) dan `d_eff` fallback Euclidean ×1,3 untuk `isolated`, orientasi hulu→hilir segmen sungai dan *bottleneck* saat `has_dem=false`, Monte Carlo seed/agregasi.
2. **Studi Kasus 2 Wilayah Pilot**
   * Jalankan *pipeline* penuh (termasuk DEMNAS) pada 1 area **Padat Penduduk** dan 1 area **Perumahan Teratur**, simpan hasil grafik dan peta untuk laporan akhir.
   * **Pilot final (sudah diproses Fase 1, siap dipakai Fase 2–6):**
     - **Area padat — Kel. Kedaton, Kec. Kedaton** (`data/raw/aoi_kedaton.geojson`, `region_name=kedaton`, `zone_type=dense`; output `data/processed_pilot_dense/`): 1,07 km²; 559 household (118 isolated / 21%); 328 node / 766 edge; 49 segmen sungai (1,924 km, 19 segmen `|slope|<1%`); 2 TPS (TPS Lapangan Sidorahayu, TPS MBK II; @4.000 kg); elevasi 96–112 m.
     - **Area perumahan — Kel. Jagabaya II, Kec. Way Halim** (`data/raw/aoi_jagabaya_ii.geojson`, `region_name=jagabaya_ii`, `zone_type=residential`; output `data/processed_pilot_residential/`): 0,85 km²; 2.629 household (368 isolated / 14%); 251 node / 610 edge; 13 segmen sungai (439 m, 6 segmen `|slope|<1%`); 1 TPS (TPS Kali Raman; 1.000 kg default karena satuan "1 Container"); elevasi 80–84 m.
   * Alasan pemilihan: keduanya memiliki sungai OSM, TPS eksisting, dan cakupan DEMNAS penuh. Kedaton dipilih atas Garuntang (0 TPS, 89,7% isolated), Talang (0 sungai), dan Kangkung (40,8% isolated); Jagabaya II atas Perumnas Way Kandis (0 TPS), Perumnas Way Halim (0 sungai), dan Jagabaya III (51% isolated).
   * Catatan skala: jumlah agen kedua pilot (559 & 2.629) di bawah 5.000, sehingga *spatial clustering* belum terpaksa aktif pada pilot; clustering tetap diuji unit test dan pada AOI kota (146.249 household).

### Kriteria Verifikasi (Definition of Done)

* [ ] Seluruh *unit test* (`pytest`) lulus 100%.
* [ ] Laporan perbandingan 2 lokasi pilot (termasuk peta *bottleneck*) selesai dan tervalidasi.

---

## 9. Pemetaan Fase PRD v1.5 vs Implementation Plan

PRD v1.5 memakai 4 fase (Minggu 1–4), sedangkan implementation plan ini memecahnya menjadi Fase 0–6:

| PRD v1.5 (4 fase) | Implementation Plan (6 fase) | Status |
| :--- | :--- | :--- |
| **Fase 1 (Minggu 1)** — Setup, *Data Contract*, Auto-CRS, OSM, DEMNAS | Fase 0 — Setup environment & config | ✅ Selesai |
| | Fase 1 — Data ingestion, elevasi, preprocessing pipeline | ✅ Selesai |
| **Fase 2 (Minggu 2)** — *Spatial Network Engine* & *bottleneck* sungai | Fase 2 — Spatial network & bottleneck engine | Selesai |
| **Fase 3 (Minggu 3)** — *ABM Engine* (`Mesa`), *overflow*, Monte Carlo | Fase 3 — ABM core engine (TPB) | ✅ Selesai |
| | Fase 4 — Monte Carlo runner & skenario *what-if* | ✅ Selesai |
| **Fase 4 (Minggu 4)** — Dashboard `Streamlit` + `Folium`, validasi 2 pilot, ekspor QGIS | Fase 5 — Dashboard interaktif & ekspor GIS | ✅ Selesai |
| | Fase 6 — Testing & pengujian 2 pilot | ⬜ Belum |