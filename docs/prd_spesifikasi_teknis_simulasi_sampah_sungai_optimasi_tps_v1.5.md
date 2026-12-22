# Product Requirements Document (PRD)

## Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial

**Versi:** 1.5 (Production-Ready + Integrasi Kontur/DEMNAS + Penyelarasan Implementasi Fase 1)

**Status:** Fase 0-3 selesai & terverifikasi; siap lanjut Fase 4

**Arsitektur Wilayah:** Sistem Generik (*Location-Agnostic*) dengan 2 Lokasi Studi Kasus (*Pilot*) untuk Laporan

> **Catatan Revisi v1.5:** Menyelaraskan PRD dengan hasil implementasi Fase 0-3: sumber data resmi Ina-Geoportal (BIG), penanganan tile DEMNAS tanpa CRS dan celah wilayah selatan, kontrak data aktual, aturan pemotongan (*clipping*) layer ke AOI, mekanisme *chunking* & cache OSM, *edge case* yang terverifikasi, penetapan 2 lokasi pilot, implementasi Spatial Network & Bottleneck Engine, implementasi ABM Core Engine (TPB, overflow feedback, akumulasi sampah sungai, guard `inf`, dan runner CLI), serta pemetaan fase PRD terhadap implementation plan. Dokumen v1.4 tetap diarsipkan tanpa perubahan.

---

## 1. Ringkasan Eksekutif & Latar Belakang

### 1.1 Masalah

Pembuangan sampah rumah tangga ke sungai di wilayah perkotaan sering kali bukan semata-mata masalah kesadaran, melainkan interaksi kompleks antara **aksesibilitas spasial** (jarak dan kemiringan jalan), **norma sosial lingkungan**, dan **kapasitas infrastruktur**. Di area padat penduduk dengan gang sempit dan topografi miring menuju lembah sungai, berjalan menanjak menuju Tempat Pembuangan Sementara (TPS) terasa jauh lebih berat dibandingkan berjalan menurun menuju bantaran sungai.

### 1.2 Tujuan Proyek

1. Membangun **alur kerja (*workflow*) dan *engine* simulasi generik** yang dapat diterapkan di wilayah mana saja hanya dengan mengganti data input spasial (vektor & raster elevasi) serta parameter lokalnya.
2. Memetakan dan mensimulasikan perilaku pembuangan sampah rumah tangga (ke sungai vs. ke TPS) secara probabilistik berdasarkan **jarak tempuh efektif berbobot kemiringan (*slope-weighted network distance*)**, kapasitas TPS, kesadaran individu, dan pengaruh tetangga.
3. Menentukan **titik penempatan TPS/bak sampah komunal paling optimal** beserta jadwal pengangkutannya untuk meminimalkan volume sampah yang masuk ke sungai.
4. Memetakan **titik rawan sumbatan sampah (*bottleneck*)** di sepanjang aliran sungai berdasarkan profil kontur/kemiringan sungai dan akumulasi titik pembuangan warga.
5. Menguji dan memvalidasi model pada **2 lokasi studi kasus (*pilot*)** untuk laporan, guna membandingkan efektivitas skenario antara **Area Padat Penduduk** dan **Area Perumahan**.

---

## 2. Ruang Lingkup Proyek (*Scope Management*)

### ✅ In-Scope (Fokus Utama / MVP)

* **Desain Model Generik (*Reusable*):** Struktur folder data, *data contract*, dan *pipeline* Python dibuat modular agar *plug-and-play* untuk daerah mana pun.
* **Analisis Spasial, Jaringan Jalan, & Kontur (DEMNAS):** Pemetaan jaringan jalan/gang, poligon bangunan, garis/poligon sungai, serta integrasi data raster elevasi (DEMNAS/SRTM) untuk menghitung kemiringan jalan (*slope*) dan radius jangkauan TPS (*Isochrone*).
* **Optimasi Lokasi:** Penentuan titik rekomendasi TPS baru berdasarkan jarak efektif jalan kaki terpendek.
* **Simulasi Dinamis (ABM):** Simulasi skenario *what-if* berbasis *Theory of Planned Behavior* (penambahan TPS, perubahan kapasitas, jadwal angkut, dan intervensi norma sosial) dengan pengulangan Monte Carlo.
* **Pemetaan Titik Sumbatan (*Bottleneck*):** Menggunakan data kontur/elevasi sungai untuk menentukan arah aliran (hulu ke hilir) dan menandai segmen landai/cekungan yang berisiko menumpuk sampah.
* **Studi Kasus Laporan (Pilot):** Penerapan dan validasi model pada 2 tipologi wilayah nyata (1 Area Padat Penduduk vs. 1 Area Perumahan).

### ❌ Out-of-Scope (Di Luar Cakupan)

* *Early Warning System* (EWS) banjir skala penuh berbasis debit air hulu *real-time* dan curah hujan hidrometeorologi.
* Pemodelan kualitas air, kimia tanah, dan dampak ekosistem biologis (membutuhkan *software* hidrologi khusus seperti HEC-RAS/SWAT).

---

## 3. Target Pengguna & Output (*Deliverables*)

### 3.1 Target Pengguna

* Akademisi / Penguji (tugas akhir/skripsi/publikasi).
* Pemerintah Daerah, Dinas Lingkungan Hidup (DLH), atau perangkat RT/RW setempat di berbagai wilayah.

### 3.2 Output yang Dihasilkan

1. **Aplikasi / Pipeline Simulasi Generik:** Repositori Python modular (+ antarmuka interaktif berbasis Streamlit/Web) yang siap pakai untuk wilayah lain.
2. **Peta Zona Rawan Buang Sampah (*Risk Map*):** Gradasi warna risiko per blok bangunan.
3. **Peta Rekomendasi Titik TPS Optimal & Area Jangkauan (*Isochrone*):** Radius jangkauan efektif $50\text{ m}$, $100\text{ m}$, dan $200\text{ m}$ mengikuti jalur gang/jalan dan kontur.
4. **Peta Titik Rawan Sumbatan (*Bottleneck Map*):** Menandai segmen sungai hilir dengan kemiringan landai yang menerima beban buangan sampah tinggi dari simulasi.
5. **Grafik Perbandingan Skenario (*What-If*):** Metrik rata-rata dan standar deviasi dari hasil Monte Carlo (misal: *"Penambahan 3 titik TPS dan jadwal angkut harian mengurangi potensi sampah ke sungai sebesar $X\% \pm Y\%$."*).

---

## 4. Kebutuhan Data & Kontrak Data (*Data Contract*)

### 4.1 Sumber Data Gratis

| Jenis Data | Sumber | Format | Kegunaan |
| :--- | :--- | :--- | :--- |
| **Jaringan Jalan, Gang, & Sungai** | OpenStreetMap (via `OSMnx`, `network_type='walk'`) | `.graphml` / `.geojson` / `.gpkg` | Menghitung *Network Distance* (jarak tempuh asli). Dapat di-override dengan file lokal `data/raw/buildings.geojson` dan `data/raw/rivers.geojson`. |
| **Data Kontur / Elevasi (DEM)** | **DEMNAS (BIG)**; cadangan SRTM 30m / Copernicus GLO-30 | `.tif` (GeoTIFF, `float32`, meter) | Menghitung kemiringan jalan (*slope*) dan profil elevasi sungai (*bottleneck*). |
| **Batas Wilayah Resmi** | **Ina-Geoportal BIG (Peta RBI)** — FileGDB `BATASWILAYAH_*` | `.gdb` → `.geojson` | Batas area studi (*Area of Interest / AOI*). Layer: `BATAS_KABKOTA_AR`, `BATAS_KECAMATAN_AR`, `BATAS_DESAKEL_AR`; field acuan: `WADMKK`, `WADMKC`, `NAMOBJ`, `WADMPR`; CRS asal compound `WGS 84 + EGM2008 height`. |
| **Poligon Bangunan / Rumah** | OSM (aktual) / Google Open Buildings (opsi cadangan) | `.geojson` / `.parquet` | Proksi agen rumah tangga (1 bangunan = 1 agen). |
| **Titik TPS Eksisting** | Data TPS daerah (`Profil_TPS_Bandar_Lampung.xlsx`) | `.xlsx` → `tps_points.geojson` | Titik TPS eksisting & kapasitas; kolom tambahan: `nama_tps`, `jenis`, `kecamatan`, `alamat`, `kapasitas_asli`, `kapasitas_terbaca`, `timbulan_asli`. |
| **Kepadatan Penduduk** | Meta HRSL (HDX) / WorldPop | `.tif` (Raster) | Estimasi penduduk per $30 \times 30\text{ m}$ jika data bangunan kurang. |
| **Data Statistik Penduduk** | BPS (*Kecamatan Dalam Angka*) | `.pdf` / `.xlsx` | Validasi total penduduk & asumsi timbulan sampah ($\approx 0.5\text{–}0.7\text{ kg/orang/hari}$). |

**Catatan operasional data aktual (Fase 1):**

* **Batas wilayah:** Gunakan pencocokan persis, mis. `WADMKK = 'Kota Bandar Lampung'` (case-sensitive; `LIKE '%BANDAR LAMPUNG%'` tidak menemukan baris). FileGDB hasil ekstrak dapat bertingkat di dalam folder `.gdb`; script `scripts/siapkan_data_tanahair.py` mencarinya otomatis. Kota Bandar Lampung: 20 kecamatan, 126 kelurahan, luas resmi ±183,57 km², batas `EPSG:4326` `[105.1784, −5.5183, 105.3507, −5.3265]`, UTM lokal `EPSG:32748`.
* **DEMNAS:** Tile `DEMNAS_1110-41_v1.0.tif` (105,0–105,25° BT) dan `DEMNAS_1110-42_v1.0.tif` (105,25–105,5° BT), lintang −5,5° s.d. −5,25°, resolusi ±7,5×10⁻⁵° (±8,1 m). **File tile tidak menyimpan CRS** → wajib di-assign `EPSG:4326` sebelum digabung. Kedua tile tidak mencakup sebagian kecil wilayah selatan (Kel. Srengsem, −5,5° s.d. −5,518° LS, ±1,4% luas kota); area tersebut ditambal dari Copernicus GLO-30 (datum vertikal sama, EGM2008) dan sudah menyatu di `data/raw/demnas_bandar_lampung.tif` (0 piksel kosong). Untuk cakupan 100% DEMNAS, unduh tile selatan tambahan lalu jalankan ulang script penyiapan.
* **TPS:** `scripts/import_tps_xlsx.py` menghasilkan `data/raw/tps_points.geojson`: 75 titik unik (1 duplikat persis dibuang). Kapasitas "N Ton" dikonversi ke kg; 12 titik bersatuan non-ton (`-`, `1 Container`, `2 Dumtruck`, `300/500 M3`) memakai default 1.000 kg dan ditandai `kapasitas_terbaca=false`. Total kapasitas eksisting 565.500 kg. `pickup_interval` default 2 hari (dari `config/default_params.yaml`).
* **Sungai:** Tag OSM yang ditarik: `waterway=river|stream|canal|riverbank` dan `natural=water`. Poligon sungai/badan air dikonversi ke garis tepi (*boundary*) sebelum disegmentasi.

### 4.2 Standar Skema Data (*Data Contract*)

Agar *engine* simulasi tidak *error* saat berpindah lokasi, seluruh file input wajib memenuhi skema berikut:

| Layer Input | Tipe Geometri / Format | Kolom Wajib (`Tipe Data`) | Keterangan |
| :--- | :--- | :--- | :--- |
| `aoi.geojson` | `Polygon` / `MultiPolygon` | `region_name (str)`, `zone_type (str)` | `zone_type`: `"dense"` (padat) atau `"residential"` (perumahan). Validasi via `src/data_pipeline/schema.py`. Untuk query OSM, dipakai bagian poligon terbesar. |
| `dem.tif` | `Raster (GeoTIFF)` | Band 1: Elevasi (`float32`, meter), CRS wajib ada | Data kontur/ketinggian (DEMNAS/SRTM). Opsional (memiliki *fallback* datar). Jika CRS kosong (kasus tile DEMNAS), assign `EPSG:4326` lebih dulu. |
| `buildings.geojson` | `Polygon` / `Point` | `building_id (str)`, `est_occupants (int)` | Opsional (override OSM). Jika `est_occupants` kosong, diisi default 4. |
| `roads.geojson` | `LineString` / `MultiLineString` | `road_id (str)`, `highway (str)`, `length_m (float)` | Opsional (override OSM; mendukung `.geojson`/`.gpkg`/`.shp`). Diasumsikan sudah terpotong di persimpangan (*topologically noded*). |
| `rivers.geojson` | `LineString` / `MultiLineString` / `Polygon` / `MultiPolygon` | `river_id (str)`, `river_name (str)` | Opsional (override OSM). Badan air target potensi pembuangan ilegal. |
| `tps_points.geojson` | `Point` | `tps_id (str)`, `capacity_kg (float)`, `pickup_interval (int)` | Titik TPS eksisting atau kandidat skenario. Kolom tambahan (nama, jenis, kecamatan, dll.) diizinkan dan dipertahankan. |

**Aturan filter ke AOI:** semua layer input lokal (`buildings`, `roads`, `rivers`, `tps_points` dalam format `.geojson`/`.gpkg`/`.shp`) otomatis dipotong/difilter ke dalam geometri AOI — bangunan & TPS dengan `intersects`, jalan & sungai dengan `intersection` geometri (jalan yang melintasi batas AOI ikut dipotong). Ini penting agar AOI kelurahan tidak menarik seluruh TPS/sungai/jalan kota (contoh: 75 TPS kota menjadi 2 TPS di Kel. Kedaton dan 1 TPS di Kel. Jagabaya II).

### 4.3 Aturan Pembersihan Data (*Preprocessing Rules*)

1. **Auto-CRS Projection:** Sistem mendeteksi *centroid* dari `aoi.geojson` (`EPSG:4326`), menghitung zona **UTM lokal** dengan `GeoPandas.estimate_utm_crs()` (Kota Bandar Lampung → `EPSG:32748`), lalu memproyeksikan seluruh layer vektor. `prepare_dem()` memotong & memproyeksikan DEM ke grid UTM lokal (`data/processed/dem_utm.tif`).
2. **Integrasi Elevasi ke Jaringan Jalan:** Nilai elevasi dari `dem.tif` diekstrak ke setiap *node* jaringan jalan menggunakan `osmnx.elevation.add_node_elevations_raster(..., cpus=1)`, node yang tidak mendapat elevasi valid diisi median elevasi node valid, lalu `add_edge_grades` menghitung `grade` & `grade_abs`. Piksel `NoData` DEM diisi dari piksel valid terdekat (*nearest*).
3. **Elevasi & Slope Sungai:** Setiap segmen sungai (±50 m) diberi `elev_start`, `elev_end`, dan `slope = (elev_end − elev_start) / length_m` dari elevasi titik awal/akhir segmen. Sampel di luar DEM diisi elevasi titik valid terdekat (KDTree). **Penentuan urutan hulu→hilir** baru dilakukan pada Fase 2 (analisis bottleneck).
4. **Perbaikan Topologi Jalan:** Mengambil *largest weakly connected component* dari graf jaringan jalan agar tidak ada rute putus (*disconnected graph*).
5. **Snapping Otomatis:** Titik *centroid* bangunan dan titik TPS di-*snap* ke *node* jalan terdekat. Pipeline mencatat `street_node`, `snap_distance_m`, dan `isolated = (snap_distance_m > 50 m)`. *Fallback* jarak Euclidean × 1,3 untuk agen `isolated` digunakan pada perhitungan jarak Fase 2/3, bukan di pipeline Fase 1.
6. **Ketahanan Fetch OSM:** Query Overpass untuk area besar dipecah otomatis menjadi grid ≤25 km²; bila timeout/HTTP 413, area dipecah lagi ke sub-grid. Hasil digabung & dideduplikasi. Cache OSMnx disimpan di `<out-dir>/osm_cache`; endpoint mirror dapat diatur lewat environment variable `OSM_OVERPASS_URL` (default `https://overpass.openstreetmap.fr/api`). File lokal di `data/raw/<layer>.geojson` selalu diprioritaskan di atas fetch OSM.

---

## 5. Arsitektur Sistem & *Pipeline Full-Python*

Untuk mendukung penggunaan berulang (*production-ready*) tanpa ketergantungan klik manual di QGIS, seluruh proses komputasi dipindahkan ke dalam **Pipeline Full-Python**. QGIS tetap digunakan hanya untuk inspeksi awal atau pembuatan peta cetak resolusi tinggi untuk laporan.

### 5.1 Alur *End-to-End Pipeline*

```text
[Input: AOI .geojson + DEM .tif + Parameter Skenario]
          │
          ▼
1. Data Ingestion, Elevation & Preprocessing (OSMnx + GeoPandas + Rasterio)
   - Tarik jalan, bangunan, sungai otomatis dari OSM (atau baca file lokal)
   - Auto-reproject ke UTM + Ekstrak elevasi DEM ke node jalan & sungai
          │
          ▼
2. Spatial Network & Bottleneck Engine (NetworkX)
   - Hitung bobot jarak efektif berbobot tanjakan (slope-weighted distance)
   - Hitung matriks jarak terpendek (d_tps & d_sungai) per bangunan
   - Identifikasi arah aliran & segmen landai sungai (kandidat bottleneck)
          │
          ▼
3. ABM Simulation Engine (Python Mesa)
   - Jalankan model perilaku TPB + Overflow Feedback
   - Eksekusi Monte Carlo (N = 30 run per skenario) secara paralel
          │
          ▼
4. Output & Visualization Layer (Streamlit + Folium + Plotly)
   - Dashboard interaktif (ubah slider bobot, tambah titik TPS di peta)
   - Ekspor risk_map, recommended_tps, & bottleneck_map ke .geojson (untuk QGIS)
```

**Implementasi Fase 1 (aktual):** orkestrator ada di `src/data_pipeline/pipeline.py` dan dijalankan via CLI:

```powershell
.\.venv\Scripts\python.exe -m src.data_pipeline.pipeline --aoi data/raw/aoi_bandar_lampung.geojson --dem data/raw/demnas_bandar_lampung.tif
```

Output di `data/processed/`: `road_network.graphml`, `households.parquet`, `river.parquet`, `tps.parquet`, `dem_utm.tif`, `aoi_utm.geojson`, `run_metadata.json`, dan `osm_cache/`. Persiapan data resmi menggunakan `scripts/siapkan_data_tanahair.py` (batas wilayah BIG → AOI, DEMNAS → raster siap pakai) dan `scripts/import_tps_xlsx.py` (Excel TPS → `tps_points.geojson`). Untuk beberapa AOI pilot, gunakan `--out-dir` terpisah per AOI.

**Implementasi Fase 2 (aktual):** orkestrator ada di `src/spatial/run_spatial.py` dan dijalankan setelah pipeline Fase 1:

```powershell
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_dense
```

Output tambahan di folder yang sama: `households_spatial.parquet` (`weight`, `is_super_agent`, `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`), `river_bottleneck.parquet` (`flow_order`, `elev_up`, `elev_down`, `flow_slope`, `downstream_segment_id`, `is_bottleneck_candidate`, `bottleneck_enabled`), dan `spatial_metadata.json` (`counts`, `isolated_tps`, `max_tps_snap_m`, `unreachable_tps_households`, `unreachable_river_households`, `duration_s`, `has_dem`).

Keputusan desain Fase 2 yang diterapkan: (a) `water_type == "water"` dikecualikan konsisten di perhitungan `d_eff_sungai`/`nearest_river_segment_id` maupun `river_bottleneck.parquet` (Opsi A); (b) graf jalan `MultiDiGraph` diringkas menjadi `DiGraph` ringan berbobot `effective_length` minimum per pasangan node sebelum Multi-Source Dijkstra pada `G.reverse(copy=False)`; (c) `street_node` dinormalisasi untuk mendukung node `int`, `str`, dan tuple GraphML; (d) `flow_slope = (elev_down - elev_up) / length_m` dan kandidat bottleneck memakai `abs(flow_slope) < slope_threshold`; (e) tanpa DEM/TPS/sungai, jarak jaringan bernilai `inf`/`None` tanpa `NaN` dengan warning log; (f) clustering memakai greedy `cKDTree` radius 25 m dan mencatat warning bila hasil masih >5.000 Super-Agent.

**Implementasi Fase 3 (aktual):** orkestrator ada di `src/simulation/run_sim.py` dan dijalankan setelah Fase 2:

```powershell
.\.venv\Scripts\python.exe -m src.simulation.run_sim --in-dir data/processed_pilot_dense --days 30 --seed 42
```

Output tambahan di folder yang sama: `sim_daily.parquet` (`day`, `waste_to_tps_kg`, `waste_to_river_kg`, `overflow_events`, `mean_p_tps`, `river_disposal_share`, `tps_utilization_mean`, `tps_disposals`, `river_disposals`, `overflow_waste_kg`), `sim_households.parquet` (state akhir agen termasuk `attitude`, `subjective_norm`, `total_waste_to_tps_kg`, `total_waste_to_river_kg`, `overflow_count`), `sim_river_bottleneck.parquet` (`local_waste_kg`, `cumulative_waste_kg`, `bottleneck_risk_score`), dan `sim_summary.json` (parameter, seed, durasi, total kg, overflow, share sungai).

Keputusan desain Fase 3 yang diterapkan: (a) `daily_waste_kg = est_occupants * waste_per_occupant_kg` (`0,625` kg/orang/hari; `est_occupants` Super-Agent sudah dijumlahkan pada clustering Fase 2) dan `storage_capacity_kg = default_storage_capacity_kg * weight`; (b) status kapasitas TPS `S_TPS(t)` memakai ambang `<80% -> 1.0`, `80-99.9% -> 0.2`, `>=100% -> 0.0`; (c) PBC memakai guard `inf`: `d_eff_tps` tak hingga -> `0.0`, `d_eff_sungai` tak hingga -> `1.0 * S_TPS`, jumlah nol -> `0.5 * S_TPS`, selain itu rasio jarak dikali `S_TPS`; penalti overflow mengalikan PBC dengan `pbc_penalty_multiplier` selama `penalty_steps_left > 0` dan `penalty_steps_left` hanya dikurangi pada siklus pembuangan (`current_waste_kg >= storage_capacity_kg`, bukan per hari); guard `TPSAgent.status_factor()` mengembalikan `0.0` bila `capacity_kg <= 0` dan `dirty_ref_kg_per_segment <= 0` memakai fallback 100 kg; (d) sigmoid mengklip eksponen ke `[-60, 60]`; (e) norma sosial diperbarui setiap `norm_update_interval_days = 7` hari dengan voting tetangga berbobot `weight`, komponen netral `0.5` bila belum ada tetangga bertindak, dan pengurangan `dirty_river_alpha * C_sungai`; (f) akumulasi sampah sungai kumulatif hulu -> hilir mengikuti `downstream_segment_id` dengan *cycle guard*; (g) KDTree tetangga radius 40 m dibangun sekali di `__init__`; (h) `bottleneck_risk_score = cumulative_waste_kg * (1.0 jika kandidat bottleneck, 0.25 jika bukan)`. Tanpa TPS/sungai/DEM, simulasi tetap berjalan tanpa `NaN` dan seluruh buangan tercatat ke sungai (segmen tidak tersedia bila tidak ada sungai).

### 5.2 *Tech Stack* Utama

* **Bahasa & Lingkungan:** Python 3.10+
* **Spasial, Raster, & Jaringan:** `GeoPandas`, `Shapely`, `Rasterio`, `OSMnx`, `NetworkX`, `SciPy` (untuk *KDTree* pencarian tetangga cepat).
* **Simulasi ABM:** `Mesa` (Python Agent-Based Modeling framework).
* **Komputasi Paralel:** `joblib` atau `multiprocessing` (untuk mempercepat *Monte Carlo runs*).
* **Antarmuka & Visualisasi:** `Streamlit` (aplikasi web interaktif), `Folium` / `Leafmap` (peta interaktif), `Plotly` (grafik skenario).
* **Pemetaan Cetak (Opsional):** QGIS LTR (dengan plugin `QuickMapServices` & `QuickOSM`).

---

## 6. Spesifikasi Model Simulasi (ABM Berbasis TPB & Topografi)

### 6.1 Landasan Teori

Perilaku agen dimodelkan secara probabilistik dengan menggabungkan **Theory of Planned Behavior (TPB)**, **Norma Sosial (*Social Impact*)**, dan **Hambatan Spasial-Topografi**:

* **Pilar TPB:** Keputusan rumah tangga dipengaruhi oleh Sikap (*Attitude*), Norma Subjektif (*Subjective Norm*), dan Persepsi Kemudahan Akses (*Perceived Behavioral Control*).
* **Efek Topografi (*Slope Effort*):** Membawa sampah rumah tangga menanjak memerlukan usaha fisik lebih besar dibandingkan berjalan datar atau menurun ke arah sungai.
* **Efek Lingkungan & Tetangga:** Agen mengamati perilaku tetangga sekitar dan kondisi kebersihan bantaran sungai.
* **Ambang Jarak Spasial:** Mengacu pada temuan empiris pembuangan sampah ilegal di Indonesia bahwa mayoritas titik pembuangan ilegal berada dalam radius kritis $0\text{–}136\text{ meter}$ dari permukiman.

### 6.2 Model Matematis Keputusan Agen

Setiap kali agen harus membuang sampah, ia menghitung skor intensi membuang ke TPS ($I_{\text{TPS}}$):

$$I_{\text{TPS}} = w_1 \cdot ATT_i + w_2 \cdot SN_i(t) + w_3 \cdot PBC_i(t)$$

Dengan $w_1 + w_2 + w_3 = 1$ sebagai bobot faktor. Skor intensi diubah menjadi **probabilitas** agen $i$ memilih TPS pada waktu $t$ menggunakan fungsi logistik/sigmoid:

$$P_{\text{TPS}} = \frac{1}{1 + e^{-k(I_{\text{TPS}} - \theta)}}$$

Di mana $k$ adalah tingkat ketajaman keputusan dan $\theta$ adalah ambang batas keputusan.

**Rincian Tiga Komponen Utama:**

1. **Attitude ($ATT_i \in [0, 1]$):** Kesadaran lingkungan internal rumah tangga, diinisialisasi mengikuti distribusi normal sesuai profil area studi.
2. **Subjective Norm ($SN_i(t) \in [0, 1]$):** Pengaruh $N_{\text{tetangga}}$ dalam radius interaksi ($30\text{–}50\text{ m}$) dan kondisi kebersihan sungai terdekat ($C_{\text{sungai}} \in [0, 1]$):
   $$SN_i(t) = \max\left(0, \frac{\text{Jumlah tetangga yang buang ke TPS}}{N_{\text{tetangga}}} - \alpha \cdot C_{\text{sungai}}\right)$$
3. **Perceived Behavioral Control ($PBC_i(t) \in [0, 1]$):** Kemudahan akses spasial berdasarkan **jarak efektif berbobot kemiringan** ($d_{\text{eff, sungai}}, d_{\text{eff, TPS}}$) dan status kapasitas TPS ($S_{\text{TPS}}(t) \in \{1, 0.2, 0\}$):
   $$PBC_i(t) = \left( \frac{d_{\text{eff, sungai}}}{d_{\text{eff, sungai}} + d_{\text{eff, TPS}}} \right) \cdot S_{\text{TPS}}(t)$$
   Di mana jarak efektif rute ($d_{\text{eff}}$) sepanjang segmen jalan $e$ dihitung dengan penalti tanjakan ($\beta$):
   $$d_{\text{eff}} = \sum_{e \in \text{path}} L_e \cdot \left(1 + \beta \cdot \max(0, \text{grade}_e)\right)$$
   *(Dengan $L_e$ adalah panjang segmen jalan dalam meter, $\text{grade}_e = \frac{\Delta z}{L_e}$ adalah kemiringan jalan, dan $\beta$ adalah koefisien penalti tanjakan, default $\beta = 5.0$. Jalan menurun tidak mendapat penalti).*

### 6.3 Alur Siklus Hidup Agen (Per *Tick* / Hari)

1. **Akumulasi Sampah:** Rumah tangga menghasilkan sampah harian $g_i$ hingga mencapai batas kapasitas wadah rumah (`storage_capacity`).
2. **Pemicu Keputusan (*Disposal Trigger*):** Saat wadah penuh, agen menghitung $P_{\text{TPS}}$.
3. **Eksekusi & *Overflow Feedback*:** Agen mengundi angka acak $r \in [0, 1]$. Jika $r \le P_{\text{TPS}}$, agen menuju TPS; jika tidak, agen membuang ke sungai (dan volume sampah dicatat pada segmen sungai terdekat untuk analisis *bottleneck*). Jika TPS penuh/meluap, agen membuang ke sungai dan nilai $PBC$ mendapat penalti pada siklus berikutnya.
4. **Pembaruan Sistem:** Agen *Sanitation* mengosongkan TPS sesuai `pickup_interval`. Setiap akhir minggu, agen memperbarui nilai $SN_i(t)$ dari tetangganya.

---

## 7. Strategi Kalibrasi, Validasi, & Uji Stokastik

1. **Monte Carlo Simulation:** Setiap skenario wajib dijalankan minimal **$N = 30$ kali pengulangan** dengan *random seed* berbeda. Output yang dilaporkan adalah **nilai rata-rata ($\mu$) dan standar deviasi ($\sigma$)**.
2. **Sensitivity Analysis (OAT — *One-at-a-Time*):** Menguji perubahan output saat parameter kunci ($w_1, w_2, w_3, k, \theta, \alpha, \beta$) dinaikkan atau diturunkan sebesar $\pm 20\%$.
3. **Validasi Empiris pada Lokasi Pilot:** Membandingkan *hotspot* pembuangan sampah dan titik *bottleneck* hasil simulasi dengan observasi lapangan / citra satelit serta data resmi BPS/DLH setempat.

### 7.1 Lokasi Pilot Terpilih (Revisi v1.5)

Dua pilot ditetapkan dari Kelurahan di Kota Bandar Lampung yang memiliki **sungai OSM, TPS eksisting, dan cakupan DEMNAS penuh**, lalu diproses pada Fase 1:

| Pilot | Kelurahan / Kecamatan | `region_name` / `zone_type` | Luas | Household | Segmen sungai (total) | TPS eksisting | Isolated |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Area padat | Kel. Kedaton, Kec. Kedaton | `kedaton` / `dense` | 1,07 km² | 559 | 49 (1,924 km; 19 segmen landai <1%) | 2 (TPS Lapangan Sidorahayu, TPS MBK II; @4.000 kg) | 118 (21%) |
| Area perumahan | Kel. Jagabaya II, Kec. Way Halim | `jagabaya_ii` / `residential` | 0,85 km² | 2.629 | 13 (439 m; 6 segmen landai <1%) | 1 (TPS Kali Raman; 1.000 kg default) | 368 (14%) |

**Alasan pemilihan:**

* **Kedaton (padat):** kawasan pusat kota/permukiman padat dengan 2 TPS eksisting, jaringan jalan OSM relatif lengkap, dan sungai yang panjang (1,928 km). Kandidat padat lain tersingkir karena tidak punya sungai (Talang), tidak punya TPS & 89,7% bangunan isolated (Garuntang), atau bangunan isolated tinggi (Kangkung 40,8%).
* **Jagabaya II (perumahan):** kawasan perumahan terencana di Way Halim; punya TPS dan sungai; jumlah agen 2.629 cukup untuk Monte Carlo namun tetap <5.000 (belum memaksa clustering). Perumnas Way Kandis (isolated 2%) tidak dipilih karena 0 TPS; Perumnas Way Halim (isolated 4%) tidak dipilih karena 0 sungai OSM.
* Keduanya berada di dalam cakupan tile DEMNAS (tidak terkena tambalan Copernicus di selatan) dan tidak memiliki `NaN` pada atribut jarak/slope hasil pipeline.
* Statistik pilot dapat berubah bila data OSM diperbarui; AOI pilot dapat diganti dengan menjalankan ulang `scripts/siapkan_data_tanahair.py` (level `desa`) dan pipeline dengan `--out-dir` terpisah.

---

## 8. *Non-Functional Requirements* (NFR) & Performa

* **Batas Skala Komputasi:** Maksimal **$\le 5.000$ agen bangunan** per simulasi. Jika $> 5.000$, sistem otomatis melakukan *Spatial Clustering* (radius $25\text{ m}$) menjadi *Super-Agent*.
* **Target Waktu Eksekusi:**
  * Preprocessing, ekstraksi DEM, & perhitungan matriks jarak jaringan (`NetworkX`): $\le 20\text{ detik}$ untuk $1.000$ agen.
  * Eksekusi 1 skenario simulasi (30 hari, 1.000 agen): $\le 5\text{ detik}$ (atau $\le 30\text{ detik}$ untuk 30 *Monte Carlo runs* paralel).
  * **Catatan Fase 1:** target preprocessing di atas berlaku setelah data OSM tersedia/cache. Pengambilan OSM pertama untuk AOI kota besar (183,57 km²) membutuhkan beberapa menit dan bergantung pada beban server Overpass; hasilnya di-cache di `<out-dir>/osm_cache` untuk eksekusi berikutnya.
* **Reproducibility:** Setiap eksekusi pipeline menyimpan `run_metadata.json` (parameter dari config, path AOI/DEM, `has_dem`, CRS UTM, dan jumlah fitur); eksekusi simulasi menyimpan *config file* (`.json`) berisi parameter dan *random seed*.

---

## 9. Penanganan *Edge Cases* (Kasus Ekstrem)

1. **File DEM (`dem.tif`) Tidak Tersedia, CRS Kosong, atau Ada Piksel `NoData`:**
   * Jika `dem.tif` tidak diunggah: node jalan `elevation = 0`, semua edge `grade = 0.0` & `grade_abs = 0.0`, `slope` sungai `NaN`, `has_dem = false`, layer *bottleneck* dinonaktifkan, dan *warning log* dicatat. **Terverifikasi Fase 1:** uji `aoi_uji_kecil.geojson` tanpa `--dem` → 34 node / 72 edge, seluruh 72 edge `grade = 0.0`, `has_dem = false`.
   * Jika tile DEMNAS tidak punya CRS: assign `EPSG:4326` sebelum dipakai (sudah otomatis di `scripts/siapkan_data_tanahair.py`); pipeline menolak raster tanpa CRS dengan pesan jelas.
   * Jika ada piksel `NoData` di dalam raster: diisi dari piksel valid terdekat (*nearest*). Celah di luar cakupan tile DEMNAS (selatan Srengsem) ditambal dari DEM cadangan pada tahap penyiapan data; setelah itu `demnas_bandar_lampung.tif` memiliki 0 piksel `NaN`.
2. **Tidak Ada TPS Eksisting ($d_{\text{eff, TPS}} = \infty$):**
   * Sistem otomatis menetapkan $PBC_i(t) = 0$ tanpa *division-by-zero error*.
   * Pipeline tetap menghasilkan `tps.parquet` kosong dengan kolom wajib; AOI tanpa TPS dipakai untuk menguji edge case ini, sedangkan **pilot dipilih yang memiliki ≥1 TPS** agar baseline bermakna.
3. **Sungai Berbentuk Poligon Lebar:**
   * Jarak $d_{\text{eff, sungai}}$ dihitung menuju **garis tepi (*boundary*) terdekat**, bukan titik tengah sungai. Poligon dikonversi ke garis tepi sebelum disegmentasi.
4. **Bangunan Terisolasi ($> 50\text{ m}$ dari jalan):**
   * Fase 1 menandai `isolated = true` dan menyimpan `snap_distance_m`; *fallback* jarak Euclidean $\times 1.3$ digunakan saat perhitungan jarak Fase 2/3 dan dicatat di *warning log*. Proporsi aktual pilot: Kedaton 21%, Jagabaya II 14%.
5. **Agen Tanpa Tetangga ($N_{\text{tetangga}} = 0$):**
   * Komponen tetangga pada $SN_i(t)$ diatur ke nilai netral ($0.5$).
6. **OSM Tidak Mengembalikan Sungai / Overpass Timeout / HTTP 413:**
   * Query area besar dipecah per grid ≤25 km² dan otomatis dipecah lagi bila gagal; hasil digabung dan dideduplikasi.
   * Jika OSM tidak mengembalikan sungai untuk AOI (contoh: Kel. Talang), pipeline tetap selesai dengan `river.parquet` kosong (0 segmen); AOI seperti ini tidak dipilih sebagai pilot.
7. **Kapasitas TPS Non-Numerik / Duplikat:**
   * Excel TPS dengan satuan non-ton (`-`, `1 Container`, `2 Dumtruck`, `300/500 M3`) memakai `default_tps_capacity_kg` (1.000 kg) dan ditandai `kapasitas_terbaca=false`; duplikat titik persis dibuang saat konversi (75 titik unik dari 76 baris).
8. **DEMNAS Wilayah Selatan Tidak Tercakup Tile:**
   * Bagian selatan lintang −5,5° (Kel. Srengsem, ±1,4% luas kota) ditambal dari Copernicus GLO-30 pada tahap penyiapan (966.628 piksel) dan didokumentasikan di metadata/README; solusi permanen adalah mengunduh tile DEMNAS selatan tambahan.

---

## 10. *Acceptance Criteria* (*Definition of Done*)

* [ ] **Plug-and-Play:** Mengunggah `aoi.geojson` (dengan atau tanpa `dem.tif`) dari lokasi baru langsung memproses peta dan menjalankan simulasi tanpa ubah kode.
* [ ] **Integrasi Kontur Aktif:** Rute menanjak menuju TPS terbukti menghasilkan $d_{\text{eff, TPS}}$ lebih besar dibanding jarak 2D, dan peta `bottleneck_map.geojson` berhasil dihasilkan.
* [ ] **Stabilitas Matematis:** Tidak ada *error* `NaN`, `Infinity`, atau *crash* pada seluruh skenario *Edge Cases*.
* [ ] **Validitas Monte Carlo:** Dashboard menampilkan hasil $\mu \pm \sigma$ dari minimal 30 kali pengulangan per skenario.
* [ ] **Performa Terpenuhi:** 30 *runs* paralel untuk 1.000 agen selama 30 hari selesai dalam $< 30\text{ detik}$.

> **Status Fase 1 (v1.5):** kriteria khusus pipeline Fase 1 sudah terpenuhi dan terverifikasi — (a) run dengan AOI + DEMNAS menghasilkan `road_network.graphml` (30.644 node / 77.184 edge dengan `elevation` & `grade`), `households.parquet` (146.249), `river.parquet` (1.309 segmen, slope valid), `tps.parquet` (75); (b) run tanpa DEM berjalan dengan `grade = 0.0`; (c) `pytest -q` → 47 passed; (d) 2 AOI pilot (Kedaton 559 household / 49 segmen / 2 TPS; Jagabaya II 2.629 / 13 / 1) berhasil diproses.

> **Status Fase 2 (v1.5):** kriteria Fase 2 sudah terpenuhi dan terverifikasi - (a) `households_spatial.parquet` kedua pilot 0 `NaN`/`Inf` pada `d_eff_tps`/`d_eff_sungai`; (b) `river_bottleneck.parquet` 49 & 13 segmen dengan 19 & 6 kandidat bottleneck; (c) run `data/processed_tanpa_dem` menghasilkan `inf`/`None` bersih tanpa crash; (d) 205 segmen `water_type == "water"` pada AOI kota dikecualikan dan 0 `nearest_river_segment_id` merujuk ke segmen `water`; (e) durasi 0,5547 s (559 agen), 1,0011 s (2.629 agen), dan 0,0323 s (358 agen tanpa DEM); (f) `pytest -q` -> 47 passed.

> **Status Fase 3 (v1.5):** kriteria Fase 3 sudah terpenuhi dan terverifikasi - (a) simulasi 30 hari pilot Kedaton (559 agen) dan Jagabaya II (2.629 agen) berjalan tanpa `NaN`; (b) run `data/processed_tanpa_dem` (358 agen, 0 TPS, 0 sungai) selesai dengan PBC `0.0` dan seluruh buangan tercatat ke sungai; (c) volume sampah kumulatif per segmen sungai tersimpan di `sim_river_bottleneck.parquet` dengan *cycle guard*; (d) overflow TPS dan penalti PBC terverifikasi pada pilot Jagabaya II (4.239 kejadian overflow berbobot rumah) dan unit test, dengan penalti hanya berkurang pada siklus pembuangan; (e) durasi 0,9507 s (Kedaton), 3,5715 s (Jagabaya II), dan 0,4993 s (tanpa DEM), serta test kecepatan 1.000 agen x 30 hari < 5 detik lulus; (f) `pytest -q` -> 47 passed.

---

## 11. Tahapan Pengerjaan (*Roadmap*) & Pemetaan Fase

| PRD (4 fase) | Implementation Plan (6 fase) | Status |
| :--- | :--- | :--- |
| **Fase 1 (Minggu 1):** Setup repositori, *Data Contract*, Auto-CRS, penarikan OSM, dan ekstraksi elevasi DEMNAS (`rasterio` + `OSMnx`). | Fase 0 — Setup environment & config | ✅ Selesai |
| | Fase 1 — Data ingestion, elevasi, preprocessing pipeline | ✅ Selesai |
| **Fase 2 (Minggu 2):** *Spatial Network Engine* (bobot jarak tanjakan) dan modul deteksi *bottleneck* sungai. | Fase 2 — Spatial network & bottleneck engine | Selesai |
| **Fase 3 (Minggu 3):** *ABM Engine* (`Mesa`), mekanisme *overflow*, dan *Monte Carlo runner* paralel. | Fase 3 — ABM core engine (TPB) | Selesai |
| | Fase 4 — Monte Carlo runner & skenario *what-if* | Belum |
| **Fase 4 (Minggu 4):** Dashboard `Streamlit` + `Folium`, validasi 2 lokasi pilot, dan ekspor peta QGIS. | Fase 5 — Dashboard interaktif & ekspor GIS | Belum |
| | Fase 6 — Testing & pengujian 2 pilot | Belum |

**Bukti penyelesaian Fase 1:**

* Pipeline kota: `data/processed/run_metadata.json` → `has_dem: true`, `utm_crs: EPSG:32748`, 30.644 node / 77.184 edge, 146.249 household (23.977 isolated), 1.309 segmen sungai, 75 TPS; elevasi node −1,2 s.d. 505,2 m; `|grade|` rata-rata 0,0285.
* Uji tanpa DEM: `data/processed_tanpa_dem/run_metadata.json` → `has_dem: false`, 72 edge dengan `grade = 0.0`.
* Pilot: `data/processed_pilot_dense` (Kedaton) dan `data/processed_pilot_residential` (Jagabaya II).
* Test: `pytest -q` -> 47 passed (config, schema, CRS, cleaner, elevation, Overpass chunking, persiapan DEM, pesan AOI hilang, test Fase 2 di `tests/test_spatial.py`, serta test Fase 3 di `tests/test_abm.py`).

**Bukti penyelesaian Fase 2:**

* Pilot Kedaton (`data/processed_pilot_dense`): 559 -> 559 agen (0 `NaN`/`Inf`), 49 segmen sungai, 19 kandidat bottleneck, durasi 0,5547 s.
* Pilot Jagabaya II (`data/processed_pilot_residential`): 2.629 -> 2.629 agen (0 `NaN`/`Inf`), 13 segmen sungai, 6 kandidat bottleneck, durasi 1,0011 s.
* Tanpa DEM (`data/processed_tanpa_dem`): 358 agen, `d_eff_tps`/`d_eff_sungai` = `inf` dan `nearest_*` = `null`, 0 kandidat bottleneck, durasi 0,0323 s.
* AOI kota (`data/processed`): 146.249 -> 44.440 Super-Agent (warning masih >5.000 tercatat), 205 segmen `water` dikecualikan, 0 referensi ke segmen `water`, 411 kandidat bottleneck.
* Test Fase 2: `tests/test_spatial.py` (9 test tambahan) mencakup slope/parallel edge, tie-breaker, edge case kosong, isolated offset, clustering, bottleneck flat/terbalik/water-only, dan normalisasi node.

**Bukti penyelesaian Fase 3:**

* Pilot Kedaton (`data/processed_pilot_dense`, 30 hari, seed 42): 559 agen; 14.205 kg ke TPS dan 27.720 kg ke sungai (66,1% *river disposal share*); 0 overflow; `mean_p_tps` 0,3430; durasi 0,9507 s; 49 segmen sungai dengan `local_waste_kg`/`cumulative_waste_kg`/`bottleneck_risk_score` terisi.
* Pilot Jagabaya II (`data/processed_pilot_residential`, 30 hari, seed 42): 2.629 agen; 9.975 kg ke TPS dan 187.200 kg ke sungai (94,9%); 4.239 kejadian overflow berbobot rumah (konsisten dengan kapasitas TPS Kali Raman 1.000 kg vs timbulan 6.572,5 kg/hari); `mean_p_tps` 0,2814; durasi 3,5715 s.
* Tanpa DEM (`data/processed_tanpa_dem`, 30 hari, seed 42): 358 agen; 0 TPS, 0 segmen sungai; 26.850 kg tercatat ke sungai (100%); 0 overflow; tidak ada `NaN`/crash; durasi 0,4993 s.
* Unit test Fase 3 (`tests/test_abm.py`, 6 test): matematika TPB & batas sigmoid (termasuk guard `capacity_kg <= 0` dan `dirty_ref_kg_per_segment <= 0`), edge case tanpa TPS/sungai (`inf`), overflow feedback (termasuk penalti hanya berkurang pada siklus pembuangan), tetangga terisolasi & bobot Super-Agent, akumulasi sungai + *cycle guard*, dan performa 1.000 agen x 30 hari (< 5 detik).
* `pytest -q` -> 47 passed.

---

## 12. Referensi Ilmiah

1. **Theory of Planned Behavior (TPB) dalam ABM Sampah:** Pemodelan perilaku pembuangan sampah rumah tangga berbasis agen dengan integrasi *Attitude*, *Subjective Norm*, dan *Perceived Behavioral Control* (*Sustainability*, MDPI, 2023).
2. **Implementasi Norma Sosial & TPB pada ABM:** Scalco, A., et al. — Studi pemodelan pengaruh tetangga dan tekanan sosial dalam keputusan pengelolaan sampah rumah tangga berbasis ABM.
3. **Konteks Bantaran Sungai Indonesia:** Simulasi *Agent-Based Modeling* perilaku pembuangan sampah di bantaran Sungai Cikapundung, Bandung (Bandung Fe Institute).
4. **Ambang Batas Jarak Spasial Pembuangan Ilegal:** Studi analisis spasial pembuangan sampah plastik ilegal di Indonesia (2024) yang mengidentifikasi radius kritis $0\text{–}136\text{ meter}$ dari permukiman menuju titik buang ilegal dan badan air.