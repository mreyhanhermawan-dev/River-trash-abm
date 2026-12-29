# Bab 5 — Metode Penelitian

## 5.1 Sumber Data dan Kontrak Data

Seluruh data yang digunakan pada penelitian ini bersumber dari repositori terbuka dan data resmi daerah:

| Jenis Data | Sumber | Format | Peran |
| :--- | :--- | :--- | :--- |
| **Batas Wilayah (AOI)** | Ina-Geoportal BIG (`BATASWILAYAH_*`) | FileGDB $\rightarrow$ `.geojson` | Menentukan batas **Kel. Kedaton (`dense`)** dan **Kel. Jagabaya II (`residential`)**. |
| **Elevasi / Kontur (DEM)** | `DEMNAS` (BIG; cadangan Copernicus GLO-30) | GeoTIFF `float32` | Ekstraksi elevasi node jalan (`grade`) dan kemiringan sungai (`slope`). |
| **Jaringan Jalan, Bangunan, Sungai** | OpenStreetMap (via `OSMnx`) | GraphML / GeoParquet | Graf jalan kaki (`network_type='walk'`), titik agen rumah tangga, dan segmen sungai. |
| **Titik TPS Eksisting** | `Profil_TPS_Bandar_Lampung.xlsx` | `.xlsx` $\rightarrow$ `.geojson` | Lokasi, kapasitas (`capacity_kg`), dan jadwal angkut TPS. |

Seluruh layer input divalidasi oleh `src/data_pipeline/schema.py` untuk menjamin ketersediaan CRS dan kolom wajib sebelum diproses.

---

## 5.2 Prapemrosesan Spasial & Jaringan Berbobot Tanjakan

1. **Auto-UTM Projection:** Centroid AOI (`EPSG:4326`) digunakan untuk mendeteksi zona UTM lokal otomatis (`EPSG:32748` untuk Kota Bandar Lampung). Seluruh vektor dan raster `DEMNAS` diproyeksikan ke satuan meter.
2. **Pembersihan Topologi & *Snapping*:** Graf jalan mengambil komponen terlemah-terhubung terbesar (`weakly_connected_components`). Bangunan dan TPS di-*snap* ke node jalan terdekat; titik dengan jarak $> 50\text{ m}$ ditandai `isolated = True` dan diberi *offset hybrid* $\text{snap\_distance\_m} \times 1{,}3$.
3. **Jarak Efektif Berbobot Tanjakan:** Pada setiap ruas jalan $e$, dihitung bobot:
   $$L_{\text{eff}}(e) = L_e \cdot \left(1 + \beta \cdot \max(0, \text{grade}_e)\right)$$
   dengan penalti tanjakan default $\beta = 5{,}0$ (jalan menurun tidak dikenai penalti). *Multi-Source Dijkstra* dijalankan pada graf terbalik `G.reverse()` agar arah bobot sesuai perjalanan **rumah $\rightarrow$ TPS / sungai**.
4. **Orientasi Sungai Hulu→Hilir:** Segmen sungai $\pm 50\text{ m}$ yang mengalir (`water_type != "water"`) diorientasikan per potongan `(river_id, part_id)` berdasarkan elevasi ujung awal vs ujung akhir, membentuk rantai `downstream_segment_id`.

---

## 5.3 Model Simulasi ABM Berbasis TPB (`v2.3`)

Simulasi dijalankan menggunakan **Mesa 3.5.4** dengan tiga jenis agen:
1. **`HouseholdAgent`:** Menghasilkan sampah harian $\text{daily\_waste\_kg} = \text{est\_occupants} \times 0{,}625\text{ kg/orang/hari}$ (default $4 \times 0{,}625 = 2{,}5\text{ kg/rumah/hari}$) dan membuang saat wadah penuh (`7,5 kg`).
   * Bobot TPB default: $w_1 = 0{,}3$ (*Attitude*), $w_2 = 0{,}3$ (*Subjective Norm*), $w_3 = 0{,}4$ (*Perceived Behavioral Control*).
   * Profil sikap awal: `dense` ($\mu = 0{,}45, \sigma = 0{,}15$), `residential` ($\mu = 0{,}65, \sigma = 0{,}15$).
   * Norma sosial (`SN`) diperbarui setiap **7 hari** dari tetangga dalam radius `40 m`.
   * Pada model **`v2.3`**, pemilihan jalur memakai mekanisme ***nested softmax*** (`softmax_tau = 6.0`) yang mencakup TPS, sungai (`delta_sungai = -0.05`), selokan (`delta_selokan = -0.25`), dan pembakaran (`delta_bakar = -0.25`, hanya aktif pada zona `residential` dengan `allow_burning = true`).
2. **`TPSAgent`:** Mengelola kapasitas dinamis ($S_{\text{TPS}} = 1{,}0$ jika $< 80\%$, $0{,}2$ jika $80\text{–}99{,}9\%$, $0{,}0$ jika $\ge 100\%$). Saat *overflow*, agen terpaksa membuang ke jalur alternatif dan menerima penalti PBC (`×0,5` selama `3` siklus pembuangan).
3. **`SanitationAgent`:** Mengosongkan TPS sesuai `pickup_interval`.

Pada mode hujan (`S5`–`S7`), probabilitas hujan harian adalah `0,25` (`intensity_min = 0,3`, `intensity_max = 1,0`) dengan *washoff* dasar `0,40` dari selokan ke sungai.

---

## 5.4 Desain 8 Skenario Eksperimen (`S0`–`S7`)

| Kode | Nama Skenario | Deskripsi Intervensi Utama (`v2.3`) |
| :---: | :--- | :--- |
| **`S0`** | Baseline | Data & parameter eksisting tanpa hujan (`rain.mode = "off"`). |
| **`S1`** | Tambah TPS | Menambah `2` TPS baru (`@1.000 kg`, jarak min `100 m`) secara *greedy iteratif* di hotspot rasio `d_eff_tps / d_eff_sungai` tertinggi. |
| **`S2`** | Percepat Angkut | Jadwal pengangkutan harian (`pickup_interval = 1` hari) untuk semua TPS. |
| **`S3`** | Kombinasi + Edukasi | `S1 + S2` + peningkatan sikap lingkungan (`attitude.mean + 0,15`). |
| **`S4`** | Perluasan Gerobak | Peningkatan cakupan layanan *door-to-door* (gerobak). |
| **`S5`** | Baseline + Hujan | Kondisi `S0` dengan simulasi hujan stokastik (`probability = 0,25/hari`, *washoff* aktif, `trash_rack = 0`). |
| **`S6`** | Hujan + *Trash Rack* | Kondisi `S5` ditambah pemasangan *trash rack* pada saluran/sungai untuk menahan sampah *washoff*. |
| **`S7`** | Gerobak + *Trash Rack* + Hujan | Kombinasi perluasan gerobak, *trash rack*, dan kondisi hujan stokastik. |

---

## 5.5 Evaluasi Monte Carlo & Normalisasi Risiko Global

Setiap skenario dijalankan sebanyak **$n = 30$ pengulangan Monte Carlo** (durasi `30` hari) dengan ***paired random seeds*** yang sama di semua skenario agar perbandingan antar-skenario adil. Metrik yang dilaporkan mencakup **Mean ($\mu$)**, **Standard Deviation ($\sigma$)**, **Median**, **95% Confidence Interval (`ci95`)**, dan **persentase reduksi sampah ke sungai terhadap `S0`**.

Pada visualisasi GIS (`src/export/gis_exporter.py`), skor risiko *bottleneck* sungai dinormalisasi terhadap **nilai maksimum global lintas seluruh skenario (`S0`–`S7`)**, sehingga perbedaan tingkat risiko antar-skenario terlihat secara konsisten pada peta Folium dan ekspor QGIS (`EPSG:4326`).
