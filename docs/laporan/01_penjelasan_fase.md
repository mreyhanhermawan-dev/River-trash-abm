# Bab 1 — Penjelasan Setiap Fase Proyek

Proyek **River Waste ABM & TPS Optimization** dibangun secara bertahap menggunakan arsitektur *pipeline Full-Python* yang modular agar dapat direplikasi di wilayah mana saja hanya dengan mengganti data spasial inputnya. Seluruh proses dibagi menjadi **7 fase (Fase 0–6)** sebagaimana digambarkan pada diagram alur berikut.

```mermaid
flowchart TD
    F0["Fase 0: Setup Environment & Konfigurasi<br/>requirements.txt, config/default_params_v2_3.yaml"] --> F1["Fase 1: Data Pipeline Spasial<br/>OSM, Ina-Geoportal, DEMNAS, TPS, Auto-UTM"]
    F1 --> F2["Fase 2: Spatial Network & Bottleneck Engine<br/>Clustering KDTree, Dijkstra berbobot tanjakan, hulu→hilir"]
    F2 --> F3["Fase 3: ABM Core Engine (Mesa 3.5.4)<br/>HouseholdAgent, TPSAgent, SanitationAgent (v2.3)"]
    F3 --> F4["Fase 4: Monte Carlo & Skenario What-If<br/>30 run/skenario, paired seeds, S0–S7"]
    F4 --> F5["Fase 5: Dashboard Interaktif & Ekspor GIS<br/>Streamlit, Folium, Plotly, GeoJSON + Isochrone"]
    F5 --> F6["Fase 6: Pengujian & Validasi 2 Pilot<br/>Kedaton (dense) vs Jagabaya II (residential)"]
```

---

## 1.1 Fase 0 — Setup Environment & Konfigurasi

**Tujuan:** Menyiapkan lingkungan Python yang terisolasi, terkunci versinya, dan memusatkan seluruh parameter simulasi di luar kode agar eksperimen dapat direproduksi.

* **File utama:** `requirements.txt`, `pytest.ini`, `config/default_params_v2_3.yaml`.
* **Aktivitas:**
  * Mengonfigurasi virtual environment Python 3.12 (`.venv`) dengan pustaka spasial & ABM (`osmnx`, `networkx`, `geopandas`, `shapely`, `rasterio`, `mesa 3.5.4`, `scipy`, `joblib`, `pyarrow`, `streamlit`, `folium`, `streamlit-folium`, `plotly`, `pytest`).
  * Menyimpan parameter TPB, fungsi keputusan, bobot tanjakan ($\beta = 5.0$), ambang kemiringan *bottleneck* (`0.01`), akses drainase/selokan, hujan (*washoff*), *trash rack*, dan definisi skenario `S0`–`S7` di `config/default_params_v2_3.yaml`.

---

## 1.2 Fase 1 — Data Ingestion, Elevasi (DEMNAS), & Preprocessing Pipeline

**Tujuan:** Mengubah data mentah dari berbagai sumber (Ina-Geoportal BIG, `DEMNAS`, OpenStreetMap, dan Excel TPS) menjadi lapisan data spasial yang bersih, satuannya seragam dalam **meter (UTM lokal)**, terhubung secara topologi, dan memiliki atribut elevasi.

* **File utama:** `scripts/siapkan_data_tanahair.py`, `scripts/import_tps_xlsx.py`, `src/data_pipeline/schema.py`, `crs_utils.py`, `osm_fetcher.py`, `elevation.py`, `cleaner.py`, `pipeline.py`.
* **Aktivitas:**
  * Validasi kontrak data (CRS dan kolom wajib) untuk setiap layer (`aoi`, `buildings`, `roads`, `rivers`, `tps_points`).
  * Deteksi otomatis zona UTM lokal (`EPSG:32748` untuk Kota Bandar Lampung) dan reproyeksi seluruh vektor & raster `DEMNAS` ke satuan meter.
  * Pengambilan jaringan jalan, bangunan, dan sungai dari OpenStreetMap dengan mekanisme *chunking* (grid $\le 25\text{ km}^2$), *retry*, dan *cache*, serta dukungan *override* file lokal (`.geojson`, `.gpkg`, `.shp`).
  * Pengambilan elevasi ke node jalan (`elevation`, `grade`) dan segmen sungai (`elev_start`, `elev_end`, `slope`), termasuk *fallback* medan datar apabila `dem.tif` tidak tersedia.
  * Pemotongan garis sungai menjadi segmen $\pm 50\text{ m}$ dengan `part_id` dan `segment_id` unik, klasifikasi `water_type` (`river`, `stream`, `canal`, vs badan air tertutup `water`), serta *snapping* bangunan dan TPS ke node jalan terdekat.
* **Output:** `road_network.graphml`, `households.parquet`, `river.parquet`, `tps.parquet`, `dem_utm.tif`, `aoi_utm.geojson`, dan `run_metadata.json`.

---

## 1.3 Fase 2 — Spatial Network & Bottleneck Engine

**Tujuan:** Menghitung jarak tempuh efektif berbobot kemiringan jalan bagi setiap rumah tangga menuju TPS dan sungai, serta menyiapkan topologi aliran sungai hulu→hilir untuk analisis *bottleneck*.

* **File utama:** `src/spatial/clustering.py`, `network_analysis.py`, `bottleneck.py`, `run_spatial.py`.
* **Aktivitas:**
  * **Spatial Clustering:** Apabila jumlah bangunan $> 5.000$ (kasus skala kota `146.249` rumah), titik berdekatan dalam radius `25 m` digabung secara deterministik memakai *Greedy KDTree* menjadi *Super-Agent* dengan atribut `weight` dan `est_occupants` agregat.
  * **Slope-Weighted Multi-Source Dijkstra:** Menghitung bobot jarak efektif $L_{\text{eff}}(e) = L_e \cdot (1 + \beta \cdot \max(0, \text{grade}_e))$ pada graf terbalik `G.reverse()` agar arah bobot sesuai perjalanan **rumah $\rightarrow$ TPS/sungai**. Titik `isolated` ($> 50\text{ m}$ dari jalan) memakai *offset hybrid* $\text{snap\_distance\_m} \times 1{,}3$.
  * **Orientasi & Kandidat *Bottleneck*:** Mengecualikan badan air tertutup (`water_type == "water"`), mengorientasikan setiap potongan sungai `(river_id, part_id)` dari hulu ke hilir berdasarkan elevasi ujung awal dan akhir, menyambungkan `downstream_segment_id`, serta menandai segmen landai ($|\text{flow\_slope}| < 0{,}01$) sebagai kandidat *bottleneck*.
* **Output:** `households_spatial.parquet`, `river_bottleneck.parquet`, dan `spatial_metadata.json`.

---

## 1.4 Fase 3 — ABM Core Engine (Mesa 3.5.4, Model `v2.3`)

**Tujuan:** Mensimulasikan dinamika keputusan pembuangan sampah rumah tangga harian beserta interaksi sosial, kapasitas TPS, limpahan (*overflow*), drainase/selokan, dan hujan (*washoff*).

* **File utama:** `src/simulation/agents.py`, `model.py`, `run_sim.py`.
* **Aktivitas:**
  * Mendefinisikan tiga kelas agen (`HouseholdAgent`, `TPSAgent`, `SanitationAgent`) berbasis API **Mesa 3.5.4**.
  * Pada model `v2.3`, agen rumah tangga memilih jalur pembuangan berdasarkan *utility*/*nested softmax* (TPS, sungai, selokan, atau bakar sesuai profil zona `dense` vs `residential`), dipengaruhi sikap (*Attitude*), norma sosial tetangga dalam radius `40 m` (*Subjective Norm*, diperbarui tiap 7 hari), dan aksesibilitas berbobot tanjakan (*Perceived Behavioral Control*).
  * Mengakomodasi layanan gerobak (*door-to-door*), dinamika hujan (*washoff* sampah dari selokan ke sungai), efisiensi *trash rack*, penalti *overflow* TPS, serta propagasi kumulatif sampah sungai dari hulu ke hilir.
* **Output:** `sim_daily.parquet`, `sim_households.parquet`, `sim_river_bottleneck.parquet`, dan `sim_summary.json`.

---

## 1.5 Fase 4 — Monte Carlo Runner & Skenario What-If (`S0`–`S7`)

**Tujuan:** Mengevaluasi efektivitas berbagai intervensi kebijakan secara statistik menggunakan pengulangan stokastik dengan *paired random seeds*.

* **File utama:** `src/simulation/scenarios.py`, `src/experiments/monte_carlo.py`, `src/experiments/run_experiments.py`.
* **Aktivitas:**
  * Membangun 8 skenario standar `v2.3`: `S0` (Baseline), `S1` (Tambah 2 TPS baru secara *greedy iteratif*), `S2` (Percepat angkut harian), `S3` (Kombinasi `S1+S2+Edukasi`), `S4` (Perluasan gerobak), `S5` (Baseline + Hujan), `S6` (Hujan + *Trash Rack*), dan `S7` (Gerobak + *Trash Rack* + Hujan).
  * Menjalankan `n_runs = 30` pengulangan per skenario (30 hari simulasi) dengan *seed* deterministik yang sama antar-skenario (`paired comparison`), lalu mengagregasi *mean*, *std*, *median*, `ci95`, dan persentase reduksi sampah ke sungai terhadap `S0`.
* **Output:** `mc_summary.csv`, `mc_runs.parquet`, `mc_daily.parquet`, `mc_river_bottleneck.parquet`, `recommended_tps.parquet`, dan `experiments_metadata.json`.

---

## 1.6 Fase 5 — Dashboard Interaktif & Ekspor GIS

**Tujuan:** Menyajikan hasil simulasi dan analisis spasial dalam antarmuka web interaktif sekaligus menyediakan file GeoJSON siap cetak untuk QGIS.

* **File utama:** `src/export/gis_exporter.py`, `src/export/run_export.py`, `app/dashboard.py`, serta modul UI di `app/ui/`.
* **Aktivitas:**
  * Mengekspor 4 layer GeoJSON berstandar `EPSG:4326` bebas `NaN`/`Infinity`: `risk_map.geojson`, `recommended_tps.geojson`, `bottleneck_map.geojson` (dengan **skala normalisasi risiko global lintas skenario `S0`–`S7`**), dan `isochrones.geojson` (zona jangkauan TPS `50 m`, `100 m`, `200 m`).
  * Membangun dashboard Streamlit (`streamlit 1.68.0`, `folium 0.20.0`, `streamlit-folium 0.28.1`, `plotly 7.2.0`) dengan prioritas default ke folder pilot **`v2.3`**, kontrol skenario `S0`–`S7`, simulasi *live*, perbandingan 2 pilot, serta fitur unduh GeoJSON/CSV.

---

## 1.7 Fase 6 — Pengujian Otomatis & Validasi 2 Wilayah Pilot

**Tujuan:** Memastikan seluruh modul stabil secara matematis dan menghasilkan perbandingan empiris pada dua tipologi kawasan nyata di Kota Bandar Lampung: **Kel. Kedaton (`dense`)** dan **Kel. Jagabaya II (`residential`)**. Hasil pengujian dibahas lengkap pada [Bab 6 — Pembahasan dan Hasil](06_pembahasan_dan_hasil.md).
