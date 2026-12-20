# Implementation Plan: River Waste ABM & TPS Optimization

Dokumen ini adalah panduan implementasi teknis (*AI-Ready & Developer-Friendly Blueprint*) untuk membangun sistem **Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial & Kontur (DEMNAS)** sesuai spesifikasi pada `prd_simulasi_sampah_sungai.md` (Versi 1.4).

## 1. Struktur Direktori Proyek

Buat struktur folder berikut sebelum mulai menulis kode:

```text
river-waste-abm/
├── config/
│   └── default_params.yaml       # Parameter global TPB, bobot tanjakan, & batas performa
├── data/
│   ├── raw/                      # Input AOI (.geojson), DEM (.tif), & titik TPS eksisting
│   └── processed/                # Cache graph jalan (.graphml) & matriks jarak (.parquet)
├── src/
│   ├── data_pipeline/
│   │   ├── crs_utils.py          # Auto-deteksi & konversi vektor/raster ke UTM lokal
│   │   ├── osm_fetcher.py        # Tarik jalan, sungai, & bangunan via OSMnx
│   │   ├── elevation.py          # Ekstraksi elevasi DEMNAS/SRTM ke node jalan & sungai
│   │   └── cleaner.py            # Snap bangunan ke jalan & penanganan disconnected graph
│   ├── spatial/
│   │   ├── network_analysis.py   # Hitung d_eff_tps & d_eff_sungai (slope-weighted Dijkstra)
│   │   ├── bottleneck.py         # Analisis arah aliran & titik rawan sumbatan sungai
│   │   └── clustering.py         # Super-agent clustering jika bangunan > 5.000
│   ├── simulation/
│   │   ├── agents.py             # HouseholdAgent, TPSAgent, SanitationAgent (Mesa)
│   │   ├── model.py              # WasteSimulationModel (TPB math & tick lifecycle)
│   │   └── scenarios.py          # Definisi skenario What-If & optimasi titik TPS
│   ├── experiments/
│   │   └── monte_carlo.py        # Runner 30-50x iterasi + agregasi mean/std
│   └── export/
│       └── gis_exporter.py       # Ekspor risk_map, recommended_tps, & bottleneck_map ke GeoJSON
├── app/
│   └── dashboard.py              # Antarmuka interaktif (Streamlit + Folium)
├── tests/                        # Unit test (pytest)
├── requirements.txt
└── README.md
```

## 2. Fase 0: Setup Environment & Konfigurasi

**Tujuan:** Menyiapkan *environment* Python yang terisolasi dan file konfigurasi terpusat agar tidak ada angka *hardcoded* di dalam kode.

### Tugas

1. **Inisialisasi Virtual Environment & Dependencies**
   * Gunakan **Python 3.10+**.
   * Isi `requirements.txt` dengan library inti (termasuk `rasterio` untuk membaca DEMNAS):
     ```text
     osmnx>=1.9.0
     networkx>=3.2
     geopandas>=0.14.0
     shapely>=2.0.0
     rasterio>=1.3.0
     mesa>=2.3.0
     numpy>=1.26.0
     pandas>=2.2.0
     scipy>=1.12.0
     pyyaml>=6.0
     streamlit>=1.35.0
     folium>=0.16.0
     streamlit-folium>=0.20.0
     plotly>=5.20.0
     pytest>=8.0.0
     ```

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
     ```

### Kriteria Verifikasi (Definition of Done)

* [ ] `pip install -r requirements.txt` berhasil tanpa konflik dependensi (termasuk `rasterio`).
* [ ] `config/default_params.yaml` dapat dimuat oleh Python menggunakan `yaml.safe_load`.

## 3. Fase 1: Data Ingestion, Elevasi (DEMNAS), & Preprocessing Pipeline

**Target File:** `src/data_pipeline/crs_utils.py`, `osm_fetcher.py`, `elevation.py`, `cleaner.py`

### Tugas

1. **Auto-UTM Projection (`crs_utils.py`)**
   * Buat fungsi `to_local_utm(gdf)`: baca *centroid* dari poligon AOI (`EPSG:4326`), hitung kode EPSG UTM lokal secara otomatis menggunakan `gdf.estimate_utm_crs()`, lalu proyeksikan seluruh layer ke satuan **meter**.
2. **Ekstraksi Data Spasial (`osm_fetcher.py`)**
   * Input: 1 file poligon batas wilayah (`aoi.geojson`).
   * Tarik **jaringan jalan & gang** via `osmnx.graph_from_polygon(aoi, network_type='walk')`.
   * Tarik **poligon bangunan** via `osmnx.features_from_polygon(aoi, tags={'building': True})`, ubah menjadi *centroid* (`building_id`, `geometry`).
   * Tarik **sungai** via `osmnx.features_from_polygon(aoi, tags={'waterway': ['river', 'stream', 'canal']})`.
3. **Integrasi Elevasi & Kemiringan (`elevation.py`)**
   * Buat fungsi `attach_elevation_to_graph(G, dem_path)`:
     * Jika `dem_path` ada: gunakan `osmnx.elevation.add_node_elevations_raster(G, dem_path)` lalu `osmnx.elevation.add_edge_grades(G)` untuk menghitung `grade` ($\Delta z / L$) pada tiap ruas jalan.
     * Jika `dem_path` kosong (`None`): set atribut `grade = 0.0` pada semua *edge* dan tampilkan *warning log* (mode medan datar).
   * Buat fungsi `sample_river_elevation(river_gdf, dem_path)`: ekstrak nilai elevasi di sepanjang titik-titik segmen sungai menggunakan `rasterio` untuk menentukan arah aliran (hulu ke hilir).
4. **Data Cleaning & Edge Cases (`cleaner.py`)**
   * **Disconnected Graph:** Ambil komponen graf terbesar (`weakly_connected_components`).
   * **Snapping:** Hubungkan titik rumah dan TPS ke *node* jalan terdekat (`ox.distance.nearest_nodes`). Jika jarak $> 50\text{ m}$, tandai `isolated = True` dan gunakan *fallback* jarak Euclidean $\times 1.3$.
   * **Sungai Poligon:** Konversi poligon sungai ke garis tepi (`boundary`).

### Kriteria Verifikasi (Definition of Done)

* [ ] Memasukkan `aoi.geojson` + `dem.tif` berhasil menghasilkan `road_network.graphml` (dengan atribut `elevation` dan `grade`), `households.parquet`, dan `river.parquet` di `data/processed/`.
* [ ] Jika `dem.tif` tidak diberikan, sistem tetap berjalan lancar dengan `grade = 0.0`.

## 4. Fase 2: Spatial Network & Bottleneck Engine

**Target File:** `src/spatial/network_analysis.py`, `src/spatial/bottleneck.py`, `src/spatial/clustering.py`

### Tugas

1. **Spatial Clustering Fallback (`clustering.py`)**
   * Jika `len(households) > 5000`, gabungkan rumah berdekatan dalam radius $25\text{ m}$ menjadi *Super-Agent* dengan atribut `weight`.
2. **Perhitungan Jarak Efektif Berbobot Tanjakan (`network_analysis.py`)**
   * Untuk setiap ruas jalan (*edge*) $e$, hitung bobot jarak efektif:
     $$L_{\text{eff}}(e) = L_e \cdot \left(1 + \beta \cdot \max(0, \text{grade}_e)\right)$$
     *(Jalan menanjak diberi penalti $\beta$, jalan menurun tetap menggunakan panjang asli $L_e$).*
   * Hitung **`d_eff_tps`** dan **`d_eff_sungai`** menggunakan *Multi-Source Dijkstra* (`nx.multi_source_dijkstra_path_length`) dengan parameter `weight='effective_length'`.
   * *Edge Case:* Jika belum ada TPS, set `d_eff_tps = float('inf')`.
3. **Deteksi Titik Rawan Sumbatan Sungai (`bottleneck.py`)**
   * Bagi garis sungai menjadi segmen-segmen (misal per $50\text{ meter}$).
   * Hitung kemiringan (*river slope*) tiap segmen dari data elevasi `dem.tif` dan tentukan urutan hulu ke hilir.
   * Tandai segmen dengan kemiringan $< \text{bottleneck\_slope\_threshold}$ (area landai/cekungan) sebagai **kandidat bottleneck**. Setelah simulasi ABM selesai, gabungkan dengan total volume sampah yang masuk di hulu/segmen tersebut untuk menghitung skor risiko sumbatan.

### Kriteria Verifikasi (Definition of Done)

* [ ] Rute menanjak menghasilkan `d_eff_tps` yang lebih besar dibandingkan panjang jalan 2D.
* [ ] Setiap rumah tangga memiliki nilai `d_eff_tps`, `d_eff_sungai`, dan `nearest_river_segment_id` bebas `NaN`.
* [ ] Waktu eksekusi untuk $1.000$ agen selesai dalam $\le 20\text{ detik}$.

## 5. Fase 3: ABM Core Engine (Theory of Planned Behavior)

**Target File:** `src/simulation/agents.py`, `src/simulation/model.py`

### Tugas

1. **Definisikan 3 Kelas Agen (`agents.py`)**
   * **`HouseholdAgent`:**
     * Atribut: `unique_id`, `pos`, `d_eff_tps`, `d_eff_sungai`, `nearest_river_segment_id`, `attitude` ($ATT \in [0,1]$), `daily_waste_kg`, `storage_capacity_kg`, `current_waste_kg`, `last_action`.
     * Metode `step()`:
       1. Tambah `current_waste_kg += daily_waste_kg`.
       2. Jika `current_waste_kg >= storage_capacity_kg`, hitung $SN_i(t)$, $PBC_i(t)$ (menggunakan `d_eff_tps` & `d_eff_sungai`), $I_{\text{TPS}}$, dan $P_{\text{TPS}}$.
       3. Undi angka acak $r \in [0, 1]$:
          * Jika $r \le P_{\text{TPS}}$: buang ke TPS terdekat (jika penuh/overflow, paksa buang ke sungai, beri penalti kepercayaan, catat `overflow_event += 1`).
          * Jika $r > P_{\text{TPS}}$: buang ke sungai, tambahkan `current_waste_kg` ke akumulator segmen sungai `nearest_river_segment_id`, lalu reset `current_waste_kg = 0`.
   * **`TPSAgent` & `SanitationAgent`:** Kelola kapasitas TPS (`1.0`, `0.2`, `0.0`) dan pengosongan berkala sesuai `pickup_interval`.
2. **Orkestrasi Model (`model.py`)**
   * Gunakan `Mesa` `DataCollector` untuk mencatat metrik harian dan `scipy.spatial.KDTree` untuk pencarian tetangga dalam radius $40\text{ m}$.

### Kriteria Verifikasi (Definition of Done)

* [ ] Simulasi 30 hari untuk $1.000$ agen selesai dalam $< 5\text{ detik}$.
* [ ] Volume sampah terakumulasi per segmen sungai tercatat dengan benar untuk perhitungan *bottleneck*.

## 6. Fase 4: Monte Carlo Runner & Skenario What-If

**Target File:** `src/experiments/monte_carlo.py`, `src/simulation/scenarios.py`

### Tugas

1. **Monte Carlo Engine (`monte_carlo.py`)**
   * Jalankan `n_runs=30` dengan `seed` berbeda secara paralel (`joblib` / `multiprocessing`), lalu agregasi nilai **Mean ($\mu$)** dan **Standard Deviation ($\sigma$)**.
2. **Skenario Eksperimen (`scenarios.py`)**
   * Siapkan 4 skenario standar: `S0 (Baseline)`, `S1 (Tambah TPS di hotspot rasio d_eff_tps / d_eff_sungai tertinggi)`, `S2 (Percepat Angkut)`, dan `S3 (Kombinasi + Edukasi)`.

### Kriteria Verifikasi (Definition of Done)

* [ ] 30 *Monte Carlo runs* (1.000 agen, 30 hari) selesai dalam $< 30\text{ detik}$.

## 7. Fase 5: Dashboard Interaktif & Ekspor GIS

**Target File:** `app/dashboard.py`, `src/export/gis_exporter.py`

### Tugas

1. **Ekspor ke QGIS (`gis_exporter.py`)**
   * Ekspor 3 layer siap cetak: `risk_map.geojson`, `recommended_tps.geojson`, dan `bottleneck_map.geojson`.
2. **Streamlit Dashboard (`dashboard.py`)**
   * **Sidebar:** Upload `aoi.geojson` & `dem.tif` (opsional), *slider* bobot TPB ($w_1, w_2, w_3$), penalti tanjakan ($\beta$), kapasitas TPS, dan jadwal angkut.
   * **Main Panel:** Peta interaktif (`Folium`) dengan toggle layer *Risk Map*, *TPS Markers*, dan *River Bottleneck Segments*, grafik perbandingan skenario (`Plotly`), serta tombol unduh GeoJSON & CSV.

### Kriteria Verifikasi (Definition of Done)

* [ ] `streamlit run app/dashboard.py` berjalan lancar dan menampilkan lapisan *bottleneck* saat `dem.tif` diunggah.

## 8. Fase 6: Testing & Pengujian 2 Lokasi Pilot

**Target File:** `tests/test_abm.py`, `tests/test_spatial.py`

### Tugas

1. **Automated Unit Tests (`pytest`)**
   * `test_tpb_math`, `test_no_tps_edge_case`, `test_overflow_feedback`, `test_isolated_neighbor`.
   * `test_slope_weighting`: pastikan jalan menanjak ($\text{grade} > 0$) memiliki `effective_length > length`, sedangkan jalan menurun ($\text{grade} < 0$) tetap `effective_length == length`.
   * `test_missing_dem_fallback`: pastikan pipeline tidak *crash* saat `dem.tif = None`.
2. **Studi Kasus 2 Wilayah Pilot**
   * Jalankan *pipeline* penuh (termasuk DEMNAS) pada 1 area **Padat Penduduk** dan 1 area **Perumahan Teratur**, simpan hasil grafik dan peta untuk laporan akhir.

### Kriteria Verifikasi (Definition of Done)

* [ ] Seluruh *unit test* (`pytest`) lulus 100%.
* [ ] Laporan perbandingan 2 lokasi pilot (termasuk peta *bottleneck*) selesai dan tervalidasi.