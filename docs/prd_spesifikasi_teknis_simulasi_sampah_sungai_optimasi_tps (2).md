# Product Requirements Document (PRD)

## Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial

**Versi:** 1.4 (Production-Ready + Integrasi Kontur/DEMNAS)

**Status:** Siap Implementasi

**Arsitektur Wilayah:** Sistem Generik (*Location-Agnostic*) dengan 2 Lokasi Studi Kasus (*Pilot*) untuk Laporan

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
| **Jaringan Jalan, Gang, & Sungai** | OpenStreetMap (via `OSMnx` / *QuickOSM*) | `.geojson` / `.gpkg` | Menghitung *Network Distance* (jarak tempuh asli). |
| **Data Kontur / Elevasi (DEM)** | **DEMNAS (BIG)** atau **SRTM 30m** | `.tif` (GeoTIFF) | Menghitung kemiringan jalan (*slope*) dan profil elevasi sungai (*bottleneck*). |
| **Batas Wilayah & Sungai Resmi** | Ina-Geoportal BIG (Peta RBI) | `.shp` / `.geojson` | Batas area studi (*Area of Interest / AOI*). |
| **Poligon Bangunan / Rumah** | Google Open Buildings / OSM | `.geojson` / `.parquet` | Proksi agen rumah tangga (1 bangunan = 1 agen). |
| **Kepadatan Penduduk** | Meta HRSL (HDX) / WorldPop | `.tif` (Raster) | Estimasi penduduk per $30 \times 30\text{ m}$ jika data bangunan kurang. |
| **Data Statistik Penduduk** | BPS (*Kecamatan Dalam Angka*) | `.pdf` / `.xlsx` | Validasi total penduduk & asumsi timbulan sampah ($\approx 0.5\text{–}0.7\text{ kg/orang/hari}$). |

### 4.2 Standar Skema Data (*Data Contract*)

Agar *engine* simulasi tidak *error* saat berpindah lokasi, seluruh file input wajib memenuhi skema berikut:

| Layer Input | Tipe Geometri / Format | Kolom Wajib (`Tipe Data`) | Keterangan |
| :--- | :--- | :--- | :--- |
| `aoi.geojson` | `Polygon` | `region_name (str)`, `zone_type (str)` | `zone_type`: `"dense"` (padat) atau `"residential"` (perumahan). |
| `dem.tif` | `Raster (GeoTIFF)` | Band 1: Elevasi (`float32`, meter) | Data kontur/ketinggian (DEMNAS/SRTM). Opsional (memiliki *fallback* datar). |
| `buildings.geojson` | `Polygon` / `Point` | `building_id (str)`, `est_occupants (int)` | Jika `est_occupants` kosong, diisi nilai default (misal: $4$). |
| `roads.geojson` | `LineString` | `road_id (str)`, `highway (str)`, `length_m (float)` | Menyertakan jalan setapak/gang (`footway`, `path`, `residential`). |
| `rivers.geojson` | `LineString` / `Polygon` | `river_id (str)`, `river_name (str)` | Badan air yang menjadi target potensi pembuangan ilegal. |
| `tps_points.geojson` | `Point` | `tps_id (str)`, `capacity_kg (float)`, `pickup_interval (int)` | Titik TPS eksisting atau kandidat skenario. |

### 4.3 Aturan Pembersihan Data (*Preprocessing Rules*)

1. **Auto-CRS Projection:** Sistem wajib mendeteksi koordinat tengah (*centroid*) dari `aoi.geojson` (`EPSG:4326`), lalu secara otomatis mengonversi seluruh layer vektor dan raster ke zona **UTM lokal** (satuan meter) menggunakan `GeoPandas.estimate_utm_crs()`.
2. **Integrasi Elevasi ke Jaringan Jalan:** Nilai elevasi dari `dem.tif` diekstrak ke setiap *node* jaringan jalan menggunakan `OSMnx`, lalu dihitung nilai kemiringan (*grade*) untuk setiap ruas jalan (*edge*).
3. **Perbaikan Topologi Jalan:** Mengambil *largest connected component* dari graf jaringan jalan agar tidak ada rute putus (*disconnected graph*).
4. **Snapping Otomatis:** Titik *centroid* bangunan dan titik TPS di-*snap* ke *node* jalan terdekat dalam radius maksimal $50\text{ meter}$.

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

---

## 8. *Non-Functional Requirements* (NFR) & Performa

* **Batas Skala Komputasi:** Maksimal **$\le 5.000$ agen bangunan** per simulasi. Jika $> 5.000$, sistem otomatis melakukan *Spatial Clustering* (radius $25\text{ m}$) menjadi *Super-Agent*.
* **Target Waktu Eksekusi:**
  * Preprocessing, ekstraksi DEM, & perhitungan matriks jarak jaringan (`NetworkX`): $\le 20\text{ detik}$ untuk $1.000$ agen.
  * Eksekusi 1 skenario simulasi (30 hari, 1.000 agen): $\le 5\text{ detik}$ (atau $\le 30\text{ detik}$ untuk 30 *Monte Carlo runs* paralel).
* **Reproducibility:** Setiap eksekusi menyimpan *config file* (`.json`) berisi parameter dan *random seed*.

---

## 9. Penanganan *Edge Cases* (Kasus Ekstrem)

1. **File DEM (`dem.tif`) Tidak Tersedia atau Ada Piksel `NoData`:**
   * Jika `dem.tif` tidak diunggah, sistem otomatis menggunakan *fallback* medan datar ($\text{grade}_e = 0$ untuk seluruh jalan) dan menonaktifkan lapisan *bottleneck* sambil mencatat *warning log*.
   * Jika ada piksel `NoData` di dalam raster, sistem melakukan interpolasi dari piksel valid terdekat.
2. **Tidak Ada TPS Eksisting ($d_{\text{eff, TPS}} = \infty$):**
   * Sistem otomatis menetapkan $PBC_i(t) = 0$ tanpa *division-by-zero error*.
3. **Sungai Berbentuk Poligon Lebar:**
   * Jarak $d_{\text{eff, sungai}}$ dihitung menuju **garis tepi (*boundary*) terdekat**, bukan titik tengah sungai.
4. **Bangunan Terisolasi ($> 50\text{ m}$ dari jalan):**
   * Gunakan *fallback* jarak Euclidean $\times 1.3$ dan catat di *warning log*.
5. **Agen Tanpa Tetangga ($N_{\text{tetangga}} = 0$):**
   * Komponen tetangga pada $SN_i(t)$ diatur ke nilai netral ($0.5$).

---

## 10. *Acceptance Criteria* (*Definition of Done*)

* [ ] **Plug-and-Play:** Mengunggah `aoi.geojson` (dengan atau tanpa `dem.tif`) dari lokasi baru langsung memproses peta dan menjalankan simulasi tanpa ubah kode.
* [ ] **Integrasi Kontur Aktif:** Rute menanjak menuju TPS terbukti menghasilkan $d_{\text{eff, TPS}}$ lebih besar dibanding jarak 2D, dan peta `bottleneck_map.geojson` berhasil dihasilkan.
* [ ] **Stabilitas Matematis:** Tidak ada *error* `NaN`, `Infinity`, atau *crash* pada seluruh skenario *Edge Cases*.
* [ ] **Validitas Monte Carlo:** Dashboard menampilkan hasil $\mu \pm \sigma$ dari minimal 30 kali pengulangan per skenario.
* [ ] **Performa Terpenuhi:** 30 *runs* paralel untuk 1.000 agen selama 30 hari selesai dalam $< 30\text{ detik}$.

---

## 11. Tahapan Pengerjaan (*Roadmap*)

* **Fase 1 (Minggu 1):** Setup repositori, *Data Contract*, Auto-CRS, penarikan OSM, dan ekstraksi elevasi DEMNAS (`rasterio` + `OSMnx`).
* **Fase 2 (Minggu 2):** *Spatial Network Engine* (bobot jarak tanjakan) dan modul deteksi *bottleneck* sungai.
* **Fase 3 (Minggu 3):** *ABM Engine* (`Mesa`), mekanisme *overflow*, dan *Monte Carlo runner* paralel.
* **Fase 4 (Minggu 4):** Dashboard `Streamlit` + `Folium`, validasi 2 lokasi pilot, dan ekspor peta QGIS.

---

## 12. Referensi Ilmiah

1. **Theory of Planned Behavior (TPB) dalam ABM Sampah:** Pemodelan perilaku pembuangan sampah rumah tangga berbasis agen dengan integrasi *Attitude*, *Subjective Norm*, dan *Perceived Behavioral Control* (*Sustainability*, MDPI, 2023).
2. **Implementasi Norma Sosial & TPB pada ABM:** Scalco, A., et al. — Studi pemodelan pengaruh tetangga dan tekanan sosial dalam keputusan pengelolaan sampah rumah tangga berbasis ABM.
3. **Konteks Bantaran Sungai Indonesia:** Simulasi *Agent-Based Modeling* perilaku pembuangan sampah di bantaran Sungai Cikapundung, Bandung (Bandung Fe Institute).
4. **Ambang Batas Jarak Spasial Pembuangan Ilegal:** Studi analisis spasial pembuangan sampah plastik ilegal di Indonesia (2024) yang mengidentifikasi radius kritis $0\text{–}136\text{ meter}$ dari permukiman menuju titik buang ilegal dan badan air.