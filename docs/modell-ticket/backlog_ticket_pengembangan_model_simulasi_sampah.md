# Backlog & Perincian Ticket Pekerjaan Model Development — WebGIS Simulasi Aliran Sampah Harian

---

## A. Ringkasan Pengembangan Model

### 1. Analisis Kebutuhan Model
* **Permasalahan yang Ingin Diselesaikan:** Memodelkan dan memprediksi dinamika aliran sampah rumah tangga harian di tingkat kelurahan/kecamatan—mulai dari timbulan sampah, perilaku pembuangan (ke TPS, selokan/drainase, dibakar, atau langsung ke sungai), penumpukan & *overflow* TPS, limpasan tidak langsung saat hujan (*indirect wash-off*), penangkapan *trash rack*, hingga identifikasi segmen *bottleneck* sungai dan rekomendasi lokasi TPS baru (`S1`, `S3`).
* **Tujuan Model dalam Aplikasi:** Menjadi mesin simulasi inti ("model permainan") yang berdiri di dalam folder/package Python mandiri (`simulation/`), bebas dari ketergantungan UI/web (Streamlit/FastAPI), dan menghasilkan:
  1. Metrik kuantitatif harian dan kumulatif v2.3 (`summary` & `daily_series`).
  2. Status kapasitas dan kejadian *overflow* per TPS harian (`tps_daily`).
  3. Titik hotspot risiko rumah tangga, segmen *bottleneck* sungai, dan lokasi TPS rekomendasi.
  4. Data trajektori & kejadian harian ber-timestamp relatif yang siap dianimasikan di peta WebGL (Deck.gl `TripsLayer` & `DataFilterExtension`).
* **Pendekatan Model (Fakta vs Rekomendasi):**
  * **Pendekatan Aktual:** *Spatial Agent-Based Modeling (ABM)* & *Stochastic Environmental/Hydrological Simulation* berbasis graf jaringan jalan/sungai (model `WasteSimulationModel` v2.3), dipadukan dengan *Spatial Location-Allocation / Network Optimization* untuk rekomendasi TPS (`S1`, `S3`).
  * **Catatan Penting:** Proyek ini **tidak membutuhkan** Deep Learning, NLP, Computer Vision, maupun LLM. Pengembangan difokuskan pada akurasi mekanisme ABM, kalibrasi parameter empiris, reproduktibilitas eksperimen Monte Carlo multi-seed, dan efisiensi eksekusi di CPU.
* **Dataset yang Diperlukan:**
  * Data vektor spasial dari PostGIS/ETL (`BE-03`): batas kelurahan/kecamatan (`BATAS_DESAKEL_AR`), jaringan jalan, jaringan sungai, selokan/drainase, titik TPS eksisting, dan sebaran rumah tangga/bangunan.
  * Data raster elevasi: DEMNAS BIG (COG) untuk sampling elevasi, kemiringan (*slope*), dan arah aliran (*catchment/runoff proxy*).
  * Data pilot eksisting: `processed_pilot_dense_v2.3` dan `processed_pilot_residential_v2.3` sebagai acuan kalibrasi dan validasi regresi.
* **Keterkaitan dengan Backend dan Frontend:**
  * **Backend (`BE-06`, `BE-07`):** Mengimpor `simulation/` sebagai library Python lokal (`pip install -e ./simulation`) dan mengeksekusinya secara asinkron di dalam Celery Worker.
  * **Frontend (`FE-07`, `FE-08`, `FE-09`):** Tidak mengakses model secara langsung; menerima hasil terstruktur via REST API untuk memutar animasi harian, menampilkan KPI v2.3, dan membandingkan skenario `S0`–`S7`.

### 2. Kebutuhan yang Belum Jelas & Asumsi (Perlu Dikonfirmasi)
1. **Data Observasi Lapangan (*Ground Truth*):** Belum diketahui apakah tersedia data pengukuran aktual volume sampah di sungai atau survei perilaku warga untuk kalibrasi empiris. Sementara ini, validasi difokuskan pada **konservasi massa (*mass balance error* $\approx 0$)**, konsistensi arah dampak antar-skenario (`S0`–`S7`), dan analisis sensitivitas.
2. **Adopsi Framework ABM:** Belum diputuskan apakah tetap menggunakan engine Python kustom `WasteSimulationModel` eksisting atau bermigrasi ke `Mesa 3` + `Mesa-Geo`. Backlog ini memprioritaskan refactoring modular dari engine eksisting agar cepat siap produksi tanpa risiko *rewrite* total.
3. **Target Latensi Eksekusi:** Diasumsikan target waktu eksekusi 1 skenario (30 hari) per kelurahan di CPU standar adalah `< 10–15 detik` agar pengalaman simulasi live asinkron di frontend tetap responsif.
4. **Jumlah Developer Model:** Belum ditentukan; bagian D menyediakan opsi pembagian kerja untuk 1 dan 2 AI/ML/Simulation Engineer.

---

## B. Daftar Backlog Ticket

| ID | Judul Ticket | Kategori | Modul | Tujuan/Kegunaan | Prioritas | Estimasi | Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **ML-01** | Inisialisasi Package Mandiri `simulation/`, Desain Arsitektur ABM, dan Spesifikasi Evaluasi | Problem Definition & Model Research | Core Package | Memisahkan kode model dari UI/web serta menetapkan standar skenario `S0`–`S7` dan metrik validasi | Critical | 3 SP (~1–2 hari) | Tidak ada |
| **ML-02** | Bangun Pipeline Persiapan & Validasi Dataset Spasial Input Model | Data Collection & Dataset Preparation | Data Adapter | Memastikan seluruh input spasial (batas, sungai, jalan, TPS, DEMNAS) valid sebelum masuk simulasi | Critical | 5 SP (~2 hari) | ML-01, BE-03 (atau data pilot lokal) |
| **ML-03** | Implementasikan Ekstraksi Fitur Spasial, Graf Jaringan, dan Sampling Elevasi DEMNAS | Data Preprocessing & Feature Engineering | Spatial Features | Menghasilkan fitur jarak rumah-ke-TPS/sungai/selokan, graf rute, dan *runoff proxy* dari DEMNAS | Critical | 8 SP (~3–4 hari) | ML-02 |
| **ML-04** | Refactor & Implementasikan Inti `WasteSimulationModel` v2.3 dan Aturan Skenario `S0`–`S7` | Model Architecture & Algorithm Development | Core ABM Engine | Membangun mesin simulasi harian bersih yang menyelesaikan bug `rain_mode` dan menjaga *mass balance* | Critical | 8 SP (~4–5 hari) | ML-01, ML-03 |
| **ML-05** | Implementasikan Modul Optimasi Rekomendasi Lokasi TPS (`S1`, `S3`) dan Analisis Bottleneck Sungai | Model Architecture & Algorithm Development | Spatial Optimization | Menentukan titik TPS baru paling efektif dan memetakan segmen sungai berisiko tinggi secara deterministik | High | 5 SP (~2–3 hari) | ML-03, ML-04 |
| **ML-06** | Bangun Pipeline Kalibrasi Parameter, Analisis Sensitivitas, dan Eksperimen Monte Carlo Multi-Seed | Model Training & Experimentation | Experimentation | Mengukur kestabilan hasil stokastik, sensitivitas parameter v2.3, dan mendokumentasikan konfigurasi default | High | 5 SP (~2–3 hari)* | ML-04, ML-05 |
| **ML-07** | Lakukan Evaluasi Mass Balance, Validasi Skenario `S0`–`S7`, dan Analisis Keterbatasan Model | Model Evaluation & Validation | Validation | Memastikan akurasi fisika/logika model, konsistensi perbandingan skenario, dan memetakan keterbatasan | High | 5 SP (~2 hari) | ML-06 |
| **ML-08** | Optimasi Performa Eksekusi Simulasi, Caching Graf Jaringan, dan Kompresi Output Harian | Model Optimization | Performance | Mempercepat eksekusi simulasi di CPU dan menekan ukuran payload animasi harian | Medium | 5 SP (~2–3 hari) | ML-04, ML-07 |
| **ML-09** | Bangun Antarmuka Inference Publik & Generator Payload Animasi Harian (Deck.gl Ready) | Model Inference & Serving Preparation | Inference Interface | Menyediakan fungsi entry-point tunggal tervalidasi beserta format output siap animasi bagi backend | Critical | 5 SP (~2 hari) | ML-04, ML-05, ML-08 |
| **ML-10** | Integrasikan Kontrak Package `simulation/` dengan Celery Worker Backend & Validasi End-to-End | Model Integration | Backend Integration | Memastikan pemanggilan model dari `BE-06` berjalan mulus tanpa error tipe data atau kebocoran memori | Critical | 3 SP (~1–2 hari) | ML-09, BE-06 |
| **ML-11** | Bangun Suite Pengujian Reproducibility, Edge Case, dan Dokumentasi Model Card | Testing & Documentation | QA & Docs | Menjamin hasil deterministik per seed, ketahanan pada wilayah tanpa sungai/TPS, dan dokumentasi lengkap | High | 5 SP (~2 hari) | ML-07, ML-09, ML-10 |

*\*Catatan estimasi: `ML-06` memiliki ketidakpastian sedang bila tim memutuskan menambah kalibrasi terhadap data survei lapangan baru.*

---

## C. Detail Setiap Ticket

### [ML-01] Inisialisasi Package Mandiri `simulation/`, Desain Arsitektur ABM, dan Spesifikasi Evaluasi

**Kategori:** Problem Definition & Model Research
**Modul:** Core Package
**Prioritas:** Critical
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Menyiapkan struktur package Python mandiri di folder `simulation/` dengan `pyproject.toml` sendiri, memisahkan komponen inti (agen, lingkungan spasial, skenario, analitik, inference) tanpa impor web/UI apa pun, serta menyusun dokumen spesifikasi metodologi ABM v2.3, definisi skenario `S0`–`S7`, dan metrik evaluasi yang digunakan.

**Tujuan Pekerjaan:**
Menjawab kebutuhan arsitektur agar "model permainan" berdiri di foldernya sendiri sehingga dapat dikembangkan, diuji, dan dipakai ulang oleh backend, CLI, maupun notebook riset secara independen.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Menjamin hasil simulasi konsisten dan dapat dipertanggungjawabkan secara metodologis.
* **Bagi backend developer:** Mendapat package Python yang mudah diinstal (`pip install -e ./simulation`) dengan batas antarmuka jelas.
* **Bagi sistem secara keseluruhan:** Mencegah *tight coupling* antara logika simulasi dengan FastAPI atau Streamlit.
* **Bagi pengembangan model:** Memudahkan eksperimen dan versioning model (`model_version = "2.3.x"`).

**Ruang Lingkup Pekerjaan (Scope):**
* Struktur folder `simulation/`: `src/simulation/{core,scenarios,spatial,optimization,inference,schemas}`, `tests/`, `experiments/`, `configs/`, `pyproject.toml`.
* Penetapan aturan ketat: nol impor `fastapi`, `streamlit`, `celery`, atau `sqlalchemy` di dalam `simulation/`.
* Dokumentasi definisi resmi 8 skenario (`S0`–`S7`), termasuk skenario mana yang memiliki TPS rekomendasi (`S1`, `S3`) dan aturan `rain_mode` untuk `S4`–`S7`.
* Penetapan metrik evaluasi inti: *Mass Balance Error* (target $< 10^{-6}$ kg), konsistensi monotonisitas intervensi, stabilitas varians antar-seed, dan waktu eksekusi.

**Data Specification:**
Tidak berlaku (tahap definisi arsitektur & spesifikasi).

**Model Specification:**
| Elemen | Detail |
|---|---|
| Model/Algorithm | Spatial Agent-Based Model (ABM) + Stochastic Waste Flow Simulation (`v2.3`) |
| Input | Geometri spasial wilayah + konfigurasi skenario & parameter v2.3 |
| Output | Ringkasan KPI v2.3, deret waktu harian, status TPS harian, hotspot/bottleneck, dan trajektori animasi |
| Framework | Python 3.11+, NumPy, Pandas, GeoPandas, NetworkX, Shapely, Rasterio, Pydantic |
| Hyperparameters | Didefinisikan eksplisit pada schema `SimulationConfigV23` |
| Training Method | Simulasi berbasis aturan & parameter stokastik (bukan supervised gradient training) |
| Model Artifact | Python package terversi (`simulation`) + file konfigurasi parameter default (`configs/v2.3.yaml`) |

**Eksperimen dan Evaluasi:**
* Baseline: Skenario `S0` (*Business as Usual* tanpa intervensi tambahan).
* Kriteria keberhasilan desain: seluruh parameter v2.3 dan aturan `S0`–`S7` terdokumentasi tanpa ambiguitas.

**Acceptance Criteria:**
* [ ] Package `simulation/` dapat diinstal dengan `pip install -e ./simulation` di environment Python bersih.
* [ ] Pemeriksaan statis memastikan tidak ada impor library web/UI di dalam `simulation/src/`.
* [ ] Dokumen spesifikasi skenario `S0`–`S7` dan metrik evaluasi disetujui oleh tim Model & Backend.

**Dependencies:**
Tidak ada.

**Deliverables:**
* Struktur package `simulation/` + `pyproject.toml`.
* Dokumen `simulation/docs/methodology-and-scenarios.md`.
* File konfigurasi default `simulation/configs/v2.3.yaml`.

**Catatan Teknis:**
Gunakan Pydantic v2 di `simulation/schemas/` untuk memvalidasi input konfigurasi dan output simulasi sehingga kontrak data otomatis terjamin.

**Out of Scope:**
Implementasi endpoint FastAPI (`BE-07`) dan migrasi database PostGIS (`BE-02`).

---

### [ML-02] Bangun Pipeline Persiapan & Validasi Dataset Spasial Input Model

**Kategori:** Data Collection & Dataset Preparation
**Modul:** Data Adapter
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Membuat modul *data loader* dan *data validator* di dalam `simulation/` yang menerima data spasial wilayah (dari GeoParquet, GeoJSON, atau GeoDataFrame yang diteruskan backend dari PostGIS + DEMNAS COG), melakukan pembersihan geometri, pengecekan CRS, penanganan nilai kosong/duplikat, serta validasi kelengkapan layer sebelum simulasi dijalankan.

**Tujuan Pekerjaan:**
Mencegah kegagalan simulasi atau hasil bias akibat data spasial mentah yang memiliki geometri rusak, sistem koordinat tidak seragam, kapasitas TPS negatif/kosong, atau wilayah tanpa segmen sungai.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Simulasi tidak crash mendadak saat dijalankan pada kelurahan baru yang datanya tidak sesempurna wilayah pilot.
* **Bagi backend developer:** Cukup mengirimkan GeoDataFrame/path file sesuai kontrak; validasi domain spasial ditangani rapi oleh `simulation/`.
* **Bagi sistem secara keseluruhan:** Menjamin integritas data input sebelum komputasi berat dijalankan.
* **Bagi pengembangan model:** Memastikan dataset pilot (`dense` & `residential`) dan wilayah baru diproses lewat gerbang validasi yang identik.

**Ruang Lingkup Pekerjaan (Scope):**
* Modul `SpatialDatasetValidator` yang memeriksa:
  * Keberadaan dan validitas poligon batas wilayah (`make_valid`), konversi otomatis ke CRS metrik lokal (UTM) untuk perhitungan jarak akurat dan penyimpanan referensi `EPSG:4326`.
  * Penanganan *missing values* (mis. kapasitas TPS kosong diisi default terdokumentasi + dicatat sebagai warning) dan deduplikasi ID rumah tangga/TPS.
  * Penanganan *edge case* sah: wilayah tanpa segmen sungai atau tanpa selokan tetap dapat divalidasi dengan flag `has_river=False` / `has_drain=False`.
  * Pengecekan ketersediaan & cakupan (*overlap*) raster DEMNAS terhadap bounding box wilayah.

**Data Specification:**
| Elemen | Detail |
|---|---|
| Sumber Data | PostGIS (via Backend `BE-03`), GeoParquet pilot (`processed_pilot_*_v2.3`), COG DEMNAS BIG |
| Input Features | Poligon AOI, titik rumah tangga/bangunan, garis jalan, garis sungai, garis selokan, titik TPS eksisting, raster elevasi DEMNAS |
| Target/Label | Tidak berlaku (input lingkungan simulasi) |
| Data Format | GeoDataFrame / GeoParquet / GeoJSON + GeoTIFF (COG) |
| Data Size | Skala kelurahan (~500–15.000 rumah tangga per wilayah) |
| Data Split | Tidak berlaku |
| Preprocessing | Reproyeksi UTM otomatis, `make_valid`, deduplikasi ID, imputasi aman nilai default |

**Model Specification:**
Tidak berlaku (tahap persiapan data).

**Eksperimen dan Evaluasi:**
* Pengujian pada 2 dataset pilot (`processed_pilot_dense_v2.3`, `processed_pilot_residential_v2.3`) serta 2 dataset sintetis rusak (geometri invalid, tanpa sungai, CRS berbeda).

**Acceptance Criteria:**
* [ ] Dataset pilot lulus validasi 100% dan menghasilkan laporan ringkas (jumlah rumah tangga, panjang sungai, jumlah TPS, cakupan DEMNAS).
* [ ] Input dengan CRS berbeda (`EPSG:4326` vs UTM) otomatis diseragamkan tanpa distorsi jarak.
* [ ] Wilayah tanpa segmen sungai tidak melempar exception fatal, melainkan mengembalikan warning terstruktur.
* [ ] Data dengan nilai ilegal (mis. `capacity_kg <= 0` atau batas wilayah kosong) ditolak dengan `InvalidSpatialInputError` yang jelas.

**Dependencies:**
ML-01, ketersediaan dataset pilot / output ETL `BE-03`.

**Deliverables:**
* Modul `simulation/src/simulation/spatial/loader.py` & `validator.py`.
* Laporan profil distribusi dataset pilot (`simulation/docs/pilot-dataset-profile.md`).

**Catatan Teknis:**
Gunakan proyeksi UTM otomatis berdasarkan centroid wilayah (`pyproj` / `GeoDataFrame.estimate_utm_crs()`) agar seluruh perhitungan jarak meter akurat di seluruh Indonesia (dari Sabang sampai Merauke).

**Out of Scope:**
Proses ETL mentah dari SHP BIG ke PostGIS (`BE-03`).

---

### [ML-03] Implementasikan Ekstraksi Fitur Spasial, Graf Jaringan, dan Sampling Elevasi DEMNAS

**Kategori:** Data Preprocessing & Feature Engineering
**Modul:** Spatial Features
**Prioritas:** Critical
**Estimasi:** 8 Story Points (~3–4 hari)

**Deskripsi Pekerjaan:**
Membangun pipeline *feature engineering* spasial yang menghitung fitur lingkungan untuk setiap agen rumah tangga dan segmen sungai: jarak jaringan (*network distance*) ke TPS terdekat, jarak ke selokan (`proxy_drain_road_m`), jarak ke sungai, sampling elevasi & kemiringan (*slope*) dari raster DEMNAS, serta pemetaan arah aliran limpasan menuju segmen sungai penerima.

**Tujuan Pekerjaan:**
Menyediakan fitur spasial fisik yang realistis agar keputusan agen rumah tangga dan mekanisme *indirect wash-off* saat hujan benar-benar mencerminkan kondisi topografi (DEMNAS) dan aksesibilitas jalan setempat.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Hasil simulasi mencerminkan kondisi nyata wilayah (area curam dekat sungai memiliki risiko *wash-off* lebih tinggi dibanding area datar jauh dari sungai).
* **Bagi backend developer:** Pipeline fitur dapat di-cache per `region_id` sehingga eksekusi simulasi berulang untuk skenario berbeda jauh lebih cepat.
* **Bagi sistem secara keseluruhan:** Memisahkan komputasi spasial berat (graf & DEMNAS) dari loop simulasi harian.
* **Bagi pengembangan model:** Memudahkan penambahan fitur spasial baru tanpa mengubah inti loop ABM.

**Ruang Lingkup Pekerjaan (Scope):**
* Pembangunan graf jaringan jalan (`NetworkX`) dan perhitungan *shortest path* / isochrone dari rumah tangga ke TPS eksisting (dan kandidat TPS baru).
* Perhitungan jarak Euclidean/jaringan rumah tangga ke segmen sungai dan selokan (mendukung parameter sensitivitas `proxy_drain_road_m`).
* Sampling nilai elevasi dan estimasi *local slope* dari COG DEMNAS (via `rasterio`) pada titik rumah tangga, selokan, dan segmen sungai; fallback aman ke nilai default bila DEMNAS tidak tersedia pada wilayah uji.
* Pemetaan setiap rumah tangga/selokan ke `nearest_river_segment_id` untuk mendukung pelacakan *bottleneck* dan pembuatan lintasan animasi.

**Data Specification:**
| Elemen | Detail |
|---|---|
| Sumber Data | Output tervalidasi dari `ML-02` |
| Input Features | Geometri rumah tangga, jalan, sungai, selokan, TPS, raster DEMNAS |
| Target/Label | Tidak berlaku |
| Data Format | Matriks fitur NumPy/Pandas + objek graf NetworkX |
| Data Size | 500–15.000 baris fitur rumah tangga per kelurahan |
| Data Split | Tidak berlaku |
| Preprocessing | Normalisasi faktor lereng/jarak, pembangunan indeks spasial `STRtree` |

**Model Specification:**
Tidak berlaku (tahap *feature engineering*).

**Eksperimen dan Evaluasi:**
* Verifikasi distribusi jarak ke TPS/sungai dan nilai elevasi DEMNAS pada 2 wilayah pilot.
* Pengukuran waktu pembangunan fitur per kelurahan (baseline performa sebelum optimasi `ML-08`).

**Acceptance Criteria:**
* [ ] Setiap agen rumah tangga memiliki fitur lengkap: `dist_to_tps_m`, `dist_to_river_m`, `dist_to_drain_m`, `elevation_m`, `slope_factor`, dan `target_river_segment_id`.
* [ ] Tidak ada nilai `NaN` atau `Inf` pada matriks fitur keluaran.
* [ ] Jika DEMNAS tidak tersedia/nodata di titik tertentu, sistem mengisi dengan fallback terkendali dan mencatat warning tanpa crash.
* [ ] Fitur konsisten (deterministik) saat dijalankan ulang pada dataset yang sama.

**Dependencies:**
ML-02.

**Deliverables:**
* Modul `simulation/src/simulation/spatial/features.py`, `network.py`, `demnas.py`.
* Unit test ekstraksi fitur & sampling DEMNAS.

**Catatan Teknis:**
Gunakan `shapely.STRtree` atau `scipy.spatial.cKDTree` untuk pencarian tetangga terdekat (sungai/selokan) dan `networkx.multi_source_dijkstra` untuk menghitung jarak jalan dari seluruh TPS sekaligus dalam satu pass (jauh lebih cepat daripada loop per rumah tangga).

**Out of Scope:**
Penyajian raster DEMNAS sebagai tile PNG di peta (`BE-04`).

---

### [ML-04] Refactor & Implementasikan Inti `WasteSimulationModel` v2.3 dan Aturan Skenario `S0`–`S7`

**Kategori:** Model Architecture & Algorithm Development
**Modul:** Core ABM Engine
**Prioritas:** Critical
**Estimasi:** 8 Story Points (~4–5 hari)

**Deskripsi Pekerjaan:**
Merefaktor dan menyempurnakan engine inti `WasteSimulationModel` v2.3 beserta definisi skenario `S0`–`S7` di dalam package `simulation/`, memastikan seluruh jalur aliran sampah (TPS, langsung ke sungai, drainase, dibakar, *indirect wash-off*, *trash rack*, *overflow* TPS) mematuhi hukum konservasi massa (*mass balance*) dan memperbaiki inkonsistensi konfigurasi `rain_mode` pada `S4`–`S7`.

**Tujuan Pekerjaan:**
Menjadi "model permainan" utama yang bersih, deterministik per *random seed*, bebas bug konfigurasi lama, serta mampu merekam jejak peristiwa harian yang dibutuhkan oleh analitik dan animasi peta.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat simulasi skenario `S0`–`S7` yang akurat, transparan (mengetahui parameter efektif yang dipakai), dan konsisten antara angka harian vs kumulatif.
* **Bagi backend developer:** Dapat memanggil satu fungsi simulasi terstandar untuk seluruh skenario tanpa perlu *patching* parameter di luar model.
* **Bagi sistem secara keseluruhan:** Menutup bug kritis sebelumnya (konflik `rain_mode` top-level vs `rain.mode` dan duplikasi hari).
* **Bagi pengembangan model:** Arsitektur modular memudahkan penambahan skenario `S8+` di masa depan.

**Ruang Lingkup Pekerjaan (Scope):**
* Implementasi kelas `WasteSimulationModel` v2.3 dengan *random number generator* terisolasi (`numpy.random.Generator(PCG64(seed))`) — tanpa menyentuh global random state.
* Penyelarasan aturan skenario `S0`–`S7`:
  * `S0`: Baseline.
  * `S1`–`S3`: Intervensi kapasitas/penambahan TPS rekomendasi (`S1`, `S3`) & perubahan perilaku/layanan.
  * `S4`–`S7`: Intervensi hidrologi/hujan (*stochastic rain*), pembersihan drainase (`drain_cleanup_rate`), *trash rack*, dan kombinasi kebijakan — dengan resolusi eksplisit `effective_params` untuk `rain_mode`.
* Pencatatan metrik v2.3 lengkap per hari dan kumulatif: `total_generated_kg`, `total_direct_river_waste_kg`, `total_indirect_washoff_kg`, `total_drain_disposed_kg`, `total_burned_kg`, `total_trash_rack_captured_kg`, `tps_overflow_events`, `total_waste_to_river_kg`, `river_disposal_share`, dan `mass_balance_error_kg`.
* Pencatatan *event log* harian terstruktur (asal, tujuan, volume, hari, status hujan) untuk diubah menjadi payload animasi di `ML-09`.

**Data Specification:**
Menggunakan matriks fitur spasial dari `ML-03` dan konfigurasi `SimulationConfigV23`.

**Model Specification:**
| Elemen | Detail |
|---|---|
| Model/Algorithm | Discrete-Time Daily Spatial ABM (`WasteSimulationModel` v2.3) |
| Input | `SpatialFeatureBundle` + `SimulationConfigV23` (`scenario_id`, `days`, `seed`, parameter v2.3) |
| Output | `SimulationRawResult` (summary v2.3, daily DataFrame, TPS daily status, event log harian, `effective_params`) |
| Framework | Python, NumPy (vektorisasi), Pandas |
| Hyperparameters | `rain_mode`, `proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`, bobot keputusan |
| Training Method | Rule-based + stochastic transition probabilities |
| Model Artifact | Modul Python `simulation.core.model` |

**Eksperimen dan Evaluasi:**
* Pengujian determinisme: dua run dengan `seed` identik harus menghasilkan angka identik 100%.
* Pengecekan *mass balance* di setiap hari simulasi ($|\text{Input} - \text{Output} - \Delta\text{Storage}| < 10^{-6}$ kg).

**Acceptance Criteria:**
* [ ] Seluruh skenario `S0`–`S7` berjalan sukses dan mengembalikan seluruh field metrik v2.3 tanpa `NaN`.
* [ ] `max_mass_balance_error_kg` di bawah $10^{-6}$ kg pada seluruh skenario uji.
* [ ] `effective_params` mencerminkan nilai aktual yang dieksekusi (tidak ada konflik `rain_mode` yang diam-diam terabaikan).
* [ ] Daftar hari keluaran selalu unik dan terurut `1..N`.

**Dependencies:**
ML-01, ML-03.

**Deliverables:**
* Modul `simulation/src/simulation/core/model.py` dan `simulation/src/simulation/scenarios/registry.py`.
* Unit test konservasi massa dan skenario `S0`–`S7`.

**Catatan Teknis:**
Vektorisasikan transisi harian agen menggunakan NumPy array (hindari loop Python murni per rumah tangga per hari) agar simulasi 10.000 rumah tangga selama 30 hari tetap selesai dalam hitungan detik.

**Out of Scope:**
Optimasi penentuan lokasi TPS rekomendasi (`ML-05`) dan pembuatan endpoint REST API (`BE-07`).

---

### [ML-05] Implementasikan Modul Optimasi Rekomendasi Lokasi TPS (`S1`, `S3`) dan Analisis Bottleneck Sungai

**Kategori:** Model Architecture & Algorithm Development
**Modul:** Spatial Optimization
**Prioritas:** High
**Estimasi:** 5 Story Points (~2–3 hari)

**Deskripsi Pekerjaan:**
Membangun modul optimasi spasial yang memilih lokasi kandidat TPS rekomendasi baru (mis. `TPS-NEW-01`, `TPS-NEW-02`) pada skenario `S1` dan `S3` berdasarkan cakupan rumah tangga berisiko tinggi dan jarak jaringan, serta menghitung skor risiko *bottleneck* per segmen sungai dan poligon isochrone cakupan TPS.

**Tujuan Pekerjaan:**
Memberikan rekomendasi intervensi infrastruktur berbasis data yang dapat langsung divisualisasikan di peta interaktif (`FE-05`) dan peta cetak kartografi (`BE-10`), serta menangani skenario tanpa TPS rekomendasi (`S4`–`S7`) secara aman.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Pengambil keputusan langsung melihat titik prioritas pembangunan TPS baru beserta estimasi penurunan beban sampah ke sungai.
* **Bagi backend developer:** Mendapat daftar fitur geometri TPS rekomendasi, isochrone, dan segmen *bottleneck* siap ekspor ke GeoJSON/peta cetak.
* **Bagi sistem secara keseluruhan:** Menjaga konsistensi jumlah TPS rekomendasi (`> 0` pada `S1`/`S3` jika layak, dan `0` pada `S4`–`S7` tanpa error).

**Ruang Lingkup Pekerjaan (Scope):**
* Algoritma pemilihan lokasi TPS baru (mis. *Greedy Maximum Coverage / Weighted P-Median* pada kandidat node jaringan jalan yang berada di area *underserved* & hotspot buang ke sungai).
* Penghitungan poligon/buffer jaringan *isochrone* cakupan layanan TPS eksisting & rekomendasi.
* Agregasi beban sampah masuk per segmen sungai dan klasifikasi tingkat risiko *bottleneck* (Rendah, Sedang, Tinggi).
* Penanganan aman untuk skenario `S0`, `S2`, `S4`–`S7` (`recommended_tps = []`, `recommended_tps_count = 0`).

**Data Specification:**
Menggunakan graf jaringan & fitur rumah tangga (`ML-03`) serta hasil agregasi beban dari `ML-04`.

**Model Specification:**
| Elemen | Detail |
|---|---|
| Model/Algorithm | Spatial Location-Allocation (Greedy Coverage / Weighted Facility Location) + Segment Risk Aggregation |
| Input | Graf jalan, titik hotspot rumah tangga, TPS eksisting, konfigurasi jumlah TPS baru |
| Output | GeoDataFrame `recommended_tps`, `isochrones`, dan `river_bottleneck` |
| Framework | NetworkX, Shapely, GeoPandas, NumPy |
| Hyperparameters | `max_new_tps`, `service_radius_m`, `min_separation_m` |
| Training Method | Optimasi kombinatorial deterministik |
| Model Artifact | Modul Python `simulation.optimization` |

**Eksperimen dan Evaluasi:**
* Bandingkan penurunan sampah ke sungai antara penempatan TPS acak (*random baseline*) vs penempatan hasil modul optimasi pada 2 wilayah pilot.

**Acceptance Criteria:**
* [ ] Pada skenario `S1` dan `S3`, modul menghasilkan lokasi TPS rekomendasi yang berada di dalam batas wilayah dan terhubung ke jaringan jalan.
* [ ] Penempatan hasil optimasi memberikan pengurangan sampah ke sungai lebih baik daripada penempatan acak pada wilayah pilot.
* [ ] Pada skenario `S4`–`S7`, modul mengembalikan struktur kosong yang valid (`recommended_tps_count = 0`) tanpa exception.
* [ ] Segmen sungai terklasifikasi tingkat risiko *bottleneck*-nya secara deterministik.

**Dependencies:**
ML-03, ML-04.

**Deliverables:**
* Modul `simulation/src/simulation/optimization/tps_locator.py` dan `bottleneck.py`.
* Laporan perbandingan efektivitas penempatan TPS pada wilayah pilot.

**Catatan Teknis:**
Gunakan *tie-breaking* deterministik (berdasarkan ID node/koordinat) saat skor dua kandidat lokasi identik agar hasil rekomendasi tidak berubah-ubah antar-eksekusi.

**Out of Scope:**
Verifikasi status kepemilikan lahan aktual (perlu dicatat sebagai keterbatasan model di Model Card `ML-11`).

---

### [ML-06] Bangun Pipeline Kalibrasi Parameter, Analisis Sensitivitas, dan Eksperimen Monte Carlo Multi-Seed

**Kategori:** Model Training & Experimentation
**Modul:** Experimentation
**Prioritas:** High
**Estimasi:** 5 Story Points (~2–3 hari; dapat bertambah bila ada dataset survei lapangan baru)

**Deskripsi Pekerjaan:**
Membangun script dan notebook eksperimen terstruktur untuk menjalankan simulasi Monte Carlo multi-seed pada 2 wilayah pilot (`dense` & `residential`), melakukan analisis sensitivitas parameter v2.3 (`proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `rain_mode`), serta menetapkan nilai parameter default yang paling stabil dan realistis.

**Tujuan Pekerjaan:**
Memastikan parameter default yang tampil di form simulasi (`FE-09`) dan dipakai untuk data baseline (`BE-05`) bukan angka tebakan sembarangan, melainkan didukung eksperimen yang terukur dan dapat direproduksi.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat nilai parameter default yang masuk akal secara ilmiah serta memahami parameter mana yang paling berpengaruh terhadap pengurangan sampah ke sungai.
* **Bagi backend developer:** Mendapat file konfigurasi parameter default final (`configs/v2.3.yaml`) untuk menghasilkan data baseline di database.
* **Bagi pengembangan model:** Memiliki rekam jejak eksperimen (*experiment log*) untuk perbandingan saat versi model `v2.4+` dikembangkan.

**Ruang Lingkup Pekerjaan (Scope):**
* Runner eksperimen Monte Carlo (mis. $N = 10$–$30$ seed per skenario `S0`–`S7`) yang menghitung mean, standar deviasi, dan interval kepercayaan metrik utama.
* Analisis sensitivitas *One-at-a-Time (OAT)* untuk parameter kunci v2.3.
* Pencatatan konfigurasi eksperimen, seed, versi kode, dan hasil ke format terstruktur (CSV/JSON/Markdown report).
* Penetapan parameter default final di `configs/v2.3.yaml`.

**Data Specification:**
Dataset pilot `processed_pilot_dense_v2.3` dan `processed_pilot_residential_v2.3`.

**Model Specification:**
Menggunakan `WasteSimulationModel` v2.3 (`ML-04`) dan `tps_locator` (`ML-05`).

**Eksperimen dan Evaluasi:**
* **Baseline:** Skenario `S0` dengan konfigurasi awal v2.3.
* **Metode yang dibandingkan:** Seluruh skenario `S0`–`S7` dan variasi parameter sensitivitas.
* **Metrik:** Mean & std `total_waste_to_river_kg`, `river_disposal_share`, `tps_overflow_events`, `total_trash_rack_captured_kg`, dan *coefficient of variation (CV)* antar-seed.
* **Kriteria pemilihan default:** Parameter menghasilkan perilaku fisik wajar, varians antar-seed terkendali, dan *mass balance error* $\approx 0$.

**Acceptance Criteria:**
* [ ] Script eksperimen Monte Carlo dapat dijalankan ulang dengan satu perintah CLI dan menghasilkan laporan ringkas.
* [ ] Tersedia tabel sensitivitas parameter v2.3 terhadap total sampah ke sungai pada kedua wilayah pilot.
* [ ] File `configs/v2.3.yaml` diperbarui dengan parameter default tervalidasi beserta komentar alasan pemilihannya.

**Dependencies:**
ML-04, ML-05.

**Deliverables:**
* Script `simulation/experiments/run_monte_carlo.py` & `run_sensitivity.py`.
* Laporan eksperimen `simulation/docs/experiment-report-v2.3.md` + log CSV/JSON.
* Konfigurasi terkalibrasi `simulation/configs/v2.3.yaml`.

**Catatan Teknis:**
Gunakan `multiprocessing` / `ProcessPoolExecutor` di script eksperimen agar eksekusi multi-seed memanfaatkan seluruh core CPU lokal.

**Out of Scope:**
Pelatihan model neural network atau pengumpulan data survei lapangan baru.

---

### [ML-07] Lakukan Evaluasi Mass Balance, Validasi Skenario `S0`–`S7`, dan Analisis Keterbatasan Model

**Kategori:** Model Evaluation & Validation
**Modul:** Validation
**Prioritas:** High
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Menjalankan evaluasi menyeluruh terhadap model v2.3 pada seluruh skenario `S0`–`S7` di wilayah pilot dan kasus uji ekstrem, memeriksa konsistensi logika antar-skenario, melakukan *error analysis* pada anomali (seperti lonjakan *overflow* atau *wash-off*), serta mendokumentasikan keterbatasan model secara jujur.

**Tujuan Pekerjaan:**
Memastikan hasil model layak dijadikan dasar visualisasi dan rekomendasi kebijakan di aplikasi, serta mencegah klaim akurasi berlebihan yang tidak didukung data observasi.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Memahami arti metrik dan batas validitas hasil simulasi (mis. sifat stokastik dan asumsi perilaku).
* **Bagi backend & frontend developer:** Mengetahui rentang nilai wajar setiap metrik untuk keperluan skala grafik dan peringatan UI.
* **Bagi pengembangan model:** Menjadi daftar prioritas perbaikan ilmiah untuk rilis berikutnya.

**Ruang Lingkup Pekerjaan (Scope):**
* Verifikasi *sanity check* antar-skenario (mis. penambahan TPS di `S1` menurunkan jarak rata-rata ke TPS dan *overflow* dibanding `S0`; aktifnya *trash rack* mengurangi sampah lolos ke hilir).
* Evaluasi perilaku pada kondisi ekstrem: hujan ekstrem, kapasitas TPS sangat kecil, wilayah sangat padat vs jarang, dan wilayah tanpa sungai.
* Analisis error dan penyusunan daftar keterbatasan model (mis. belum memodelkan jadwal pengangkutan truk dinamis atau data survei lapangan aktual).

**Data Specification:**
Hasil eksperimen `ML-06` + dataset uji ekstrem sintetis.

**Model Specification:**
Evaluasi terhadap `simulation` v2.3.

**Eksperimen dan Evaluasi:**
* **Metrik Evaluasi:** `max_mass_balance_error_kg`, arah perubahan (*directional consistency*) antar-skenario terhadap `S0`, rentang distribusi harian, dan kestabilan numerik pada kondisi ekstrem.
* **Target:** `max_mass_balance_error_kg < 1e-6`, nol `NaN`/`Inf`, dan 100% lulus *directional sanity checks*.

**Acceptance Criteria:**
* [ ] Laporan evaluasi mencakup perbandingan lengkap `S0`–`S7` pada minimal 2 wilayah pilot.
* [ ] Seluruh pengujian kondisi ekstrem lulus tanpa crash atau angka negatif yang mustahil secara fisik (mis. volume sampah < 0).
* [ ] Daftar keterbatasan model dan rekomendasi kalibrasi lapangan terdokumentasi jelas.

**Dependencies:**
ML-06.

**Deliverables:**
* Laporan evaluasi `simulation/docs/evaluation-report-v2.3.md`.
* Script verifikasi otomatis `simulation/experiments/validate_scenarios.py`.

**Catatan Teknis:**
Jangan mencampuradukkan metrik klasifikasi ML (seperti F1-score/ROC-AUC) yang tidak relevan; gunakan metrik validasi simulasi fisik/ABM yang tepat.

**Out of Scope:**
Pengujian performa API HTTP (`BE-13`) dan pengujian UI (`FE-15`).

---

### [ML-08] Optimasi Performa Eksekusi Simulasi, Caching Graf Jaringan, dan Kompresi Output Harian

**Kategori:** Model Optimization
**Modul:** Performance
**Prioritas:** Medium
**Estimasi:** 5 Story Points (~2–3 hari)

**Deskripsi Pekerjaan:**
Melakukan *profiling* CPU dan memori pada pipeline fitur (`ML-03`) dan eksekusi simulasi (`ML-04`, `ML-05`), lalu mengoptimalkan bottleneck utama melalui vektorisasi NumPy lanjutan, serialisasi/caching graf jaringan per wilayah, serta penyederhanaan/sampling cerdas payload lintasan animasi agar ringan dikirim ke browser.

**Tujuan Pekerjaan:**
Memastikan simulasi live asinkron selesai dalam hitungan detik di CPU server (target `< 10–15 detik` per kelurahan untuk 30 hari) dan payload animasi tidak membebani memori browser pengguna.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Waktu tunggu saat menekan *Jalankan Simulasi* singkat dan animasi harian di peta berjalan mulus.
* **Bagi backend developer:** Worker Celery dapat memproses lebih banyak antrean simulasi secara bersamaan dengan konsumsi RAM rendah.
* **Bagi sistem secara keseluruhan:** Menekan biaya infrastruktur komputasi (tidak perlu GPU atau server ber-RAM raksasa).

**Ruang Lingkup Pekerjaan (Scope):**
* Profiling waktu eksekusi (`cProfile` / `pyinstrument`) pada kelurahan padat (~10.000+ rumah tangga, 30 hari).
* Mekanisme *precomputed spatial cache* (menyimpan graf jaringan & matriks jarak statis per `region_id` ke disk/pickle/parquet sehingga run skenario berikutnya melewati fase pembangunan graf).
* Optimasi agregasi lintasan animasi (`TripsLayer`): pengelompokan aliran rumah tangga yang berbagi jalur menuju segmen sungai/TPS yang sama (*flow bundling/aggregation*) agar jumlah objek animasi tetap ringan namun representatif secara visual.
* Pembulatan presisi koordinat (5–6 angka desimal) dan angka metrik untuk memperkecil ukuran JSON.

**Data Specification:**
Dataset pilot padat (`processed_pilot_dense_v2.3`) dan dataset sintetis skala besar (15.000 rumah tangga).

**Model Specification:**
Optimasi runtime tanpa mengubah akurasi numerik (selisih metrik KPI sebelum vs sesudah optimasi $< 10^{-9}$).

**Eksperimen dan Evaluasi:**
* Benchmark sebelum vs sesudah optimasi: waktu eksekusi (detik), puncak memori RAM (MB), dan ukuran payload JSON animasi (KB/MB).

**Acceptance Criteria:**
* [ ] Waktu eksekusi simulasi 30 hari pada wilayah pilot (dengan graf ter-cache) memenuhi target `< 10 detik` di CPU standar.
* [ ] Hasil KPI v2.3 sebelum dan sesudah optimasi identik (toleransi numerik $< 10^{-9}$).
* [ ] Ukuran payload animasi 30 hari per kelurahan terkendali (target `< 2–3 MB` sebelum GZip).

**Dependencies:**
ML-04, ML-07.

**Deliverables:**
* Patch optimasi pada `simulation/src/simulation/spatial/` dan `core/`.
* Laporan benchmark performa `simulation/docs/performance-benchmark.md`.

**Catatan Teknis:**
Pastikan *cache key* graf menyertakan hash versi fitur/data wilayah agar cache otomatis diperbarui bila data SHP/DEMNAS di-update lewat ETL.

**Out of Scope:**
Caching Redis pada endpoint REST API (`BE-12`) dan optimasi WebGL frontend (`FE-14`).

---

### [ML-09] Bangun Antarmuka Inference Publik & Generator Payload Animasi Harian (Deck.gl Ready)

**Kategori:** Model Inference & Serving Preparation
**Modul:** Inference Interface
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Membangun modul antarmuka publik (`simulation.inference`) sebagai satu-satunya pintu masuk bagi backend untuk menjalankan simulasi, lengkap dengan validasi input ketat, *postprocessing* output menjadi skema JSON terstandar, dan generator payload animasi harian yang kompatibel langsung dengan Deck.gl `TripsLayer` (timestamp relatif `0..N`) dan `DataFilterExtension`.

**Tujuan Pekerjaan:**
Mengubah kumpulan modul riset/engine internal menjadi komponen *serving-ready* dengan kontrak input-output yang bersih, stabil, dan terdokumentasi.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat animasi pergerakan harian yang mulus dan angka KPI yang sinkron.
* **Bagi backend developer:** Cukup memanggil satu fungsi `run_region_simulation(spatial_bundle, config)` tanpa perlu memahami detail internal ABM.
* **Bagi frontend developer:** Mendapat jaminan format `animation_frames` (timestamp relatif float 32-bit aman, hari terdeduplikasi) yang langsung cocok dengan `FE-07`.

**Ruang Lingkup Pekerjaan (Scope):**
* Fungsi publik `run_region_simulation(spatial_input, config_dict, progress_callback=None) -> SimulationOutputSchema`.
* Dukungan `progress_callback(percent, stage_name)` agar Celery worker (`BE-06`) dapat melaporkan progres real-time ke database.
* Postprocessing output:
  * `summary`: seluruh metrik v2.3 + `model_version` + `effective_params`.
  * `daily`: deret waktu harian terurut & terdeduplikasi.
  * `tps_daily`: status kapasitas dan *overflow* per TPS per hari.
  * `animation_frames`: array `trips` (`path`, `timestamps` relatif `0..N`, `volume_kg`, `pathway`) dan `daily_points` (`lon`, `lat`, `day`, `type`, `volume_kg`).
  * `warnings`: daftar peringatan non-fatal (mis. tanpa sungai, tanpa DEMNAS, 0 TPS rekomendasi).
* Validasi input Pydantic dan pemetaan error ke hierarki exception bersih (`SimulationInputError`, `SimulationExecutionError`).

**Data Specification:**
Input & output divalidasi dengan Pydantic v2 (`SimulationInputSchema`, `SimulationOutputSchema`).

**Model Specification:**
| Elemen | Detail |
|---|---|
| Model/Algorithm | Wrapper Inference `WasteSimulationModel` v2.3 + `tps_locator` |
| Input | `SpatialInput` + `SimulationConfigV23` |
| Output | `SimulationOutputSchema` (JSON-serializable dict/Pydantic model) |
| Framework | Pydantic v2, Python 3.11+ |
| Hyperparameters | Diteruskan & divalidasi via `SimulationConfigV23` |
| Training Method | Tidak berlaku (inference/execution) |
| Model Artifact | Entry-point `simulation.inference.run_region_simulation` |

**Eksperimen dan Evaluasi:**
* Pengujian *schema round-trip* (serialisasi ke JSON dan deserialisasi ulang) tanpa kehilangan tipe data atau error `NaN`.

**Acceptance Criteria:**
* [ ] `run_region_simulation(...)` menghasilkan objek yang 100% JSON-serializable (tidak ada `NaN`, `Infinity`, atau tipe NumPy mentah).
* [ ] `progress_callback` terpanggil bertahap (mis. 10%, 30%, 70%, 95%, 100%) selama eksekusi.
* [ ] Input tidak valid (skenario `S9`, nilai negatif) langsung ditolak oleh validator sebelum simulasi berjalan.
* [ ] Contoh kontrak input-output JSON terdokumentasi lengkap untuk tim Backend & Frontend.

**Dependencies:**
ML-04, ML-05, ML-08.

**Deliverables:**
* Modul `simulation/src/simulation/inference/runner.py` dan `animation_formatter.py`.
* Dokumen kontrak `simulation/docs/inference-contract.md` beserta contoh JSON.

**Catatan Teknis:**
Pastikan timestamp pada `trips` memakai angka relatif kecil (mis. `day_index * 24 + hour_offset`, rentang `0.0`–`720.0` untuk 30 hari) agar tidak terkena masalah presisi float 32-bit di GPU WebGL Deck.gl.

**Out of Scope:**
Pembuatan task Celery (`BE-06`) dan endpoint HTTP FastAPI (`BE-07`).

---

### [ML-10] Integrasikan Kontrak Package `simulation/` dengan Celery Worker Backend & Validasi End-to-End

**Kategori:** Model Integration
**Modul:** Backend Integration
**Prioritas:** Critical
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Berkolaborasi dengan tim Backend (`BE-06`) untuk memverifikasi instalasi package `simulation/` di dalam container Celery Worker, menyelaraskan pemetaan data PostGIS -> `SpatialInput`, serta melakukan pengujian integrasi end-to-end dari pengajuan parameter hingga terbentuknya file output JSON siap konsumsi frontend.

**Tujuan Pekerjaan:**
Menutup celah miskomunikasi skema data, versi library (GDAL/Shapely/NumPy), dan penanganan error antara tim Model dan tim Backend sebelum masuk ke tahap integrasi frontend.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Alur simulasi dari klik tombol hingga tampil animasi berjalan mulus tanpa error kompatibilitas.
* **Bagi backend developer:** Mendapat pendampingan langsung dalam menyambungkan `BE-06` ke `simulation.inference`.
* **Bagi sistem secara keseluruhan:** Memastikan versi dependency C-level (GDAL/PROJ/GEOS) di Docker image worker tidak berbenturan.

**Ruang Lingkup Pekerjaan (Scope):**
* Verifikasi `pip install -e ./simulation` di dalam Dockerfile/environment backend.
* Pengujian adapter konversi query PostGIS -> `SpatialInput` pada 2 wilayah pilot.
* Verifikasi propagasi `progress_callback` dan penanganan exception (`SimulationInputError` -> status `FAILED` dengan pesan ramah).
* Pengujian *memory cleanup* setelah 10 kali pemanggilan beruntun di worker yang sama.

**Data Specification:**
Data aktual dari tabel PostGIS (`BE-03`) + COG DEMNAS.

**Model Specification:**
Package `simulation` v2.3 terinstal di environment worker.

**Eksperimen dan Evaluasi:**
* Uji integrasi 8 skenario (`S0`–`S7`) melalui worker dan verifikasi kecocokan skema JSON terhadap kontrak `FE-04`/`FE-07`.

**Acceptance Criteria:**
* [ ] Package `simulation/` terinstal bersih di container worker tanpa konflik versi dependency.
* [ ] Eksekusi `S0`–`S7` lewat worker menghasilkan file output valid sesuai `SimulationOutputSchema`.
* [ ] Tidak ada pertumbuhan memori RAM tak terkendali pada 10 eksekusi beruntun.
* [ ] Kontrak versi model (`model_version`) tercatat konsisten hingga respons API `BE-07`.

**Dependencies:**
ML-09, BE-06.

**Deliverables:**
* Integration test `simulation/tests/test_worker_integration.py` (atau bersama repo backend).
* Catatan keselarasan kontrak versi & dependency.

**Catatan Teknis:**
Kunci rentang versi major dependency spasial (`shapely`, `geopandas`, `pyproj`, `numpy`) di `simulation/pyproject.toml` agar kompatibel dengan environment FastAPI/Celery.

**Out of Scope:**
Pengembangan endpoint REST API (`BE-07`) dan UI frontend (`FE-10`).

---

### [ML-11] Bangun Suite Pengujian Reproducibility, Edge Case, dan Dokumentasi Model Card

**Kategori:** Testing & Documentation
**Modul:** QA & Docs
**Prioritas:** High
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Melengkapi suite pengujian otomatis `pytest` khusus folder `simulation/` (unit test preprocessing, inference, reproducibility multi-run, dan *edge case*) serta menyusun **Model Card** resmi yang menjelaskan tujuan, asumsi ilmiah, parameter, metrik evaluasi, keterbatasan, dan panduan penggunaan package bagi developer lain.

**Tujuan Pekerjaan:**
Menjamin kualitas jangka panjang package `simulation/` dan menghilangkan ketergantungan pengetahuan pada satu orang developer (*bus factor*).

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Transparansi penuh mengenai cara kerja model, arti setiap metrik, dan batasan interpretasinya.
* **Bagi backend developer:** Memiliki panduan jelas cara meng-upgrade versi model dan menangani error.
* **Bagi pengembangan model:** Mencegah regresi ilmiah/numerik di setiap perubahan kode lewat CI otomatis.

**Ruang Lingkup Pekerjaan (Scope):**
* Suite `pytest` di `simulation/tests/` (berjalan mandiri tanpa PostGIS/Redis):
  * `test_validator.py` & `test_features.py` (geometri invalid, CRS, tanpa sungai, tanpa DEMNAS).
  * `test_model_v23.py` (*mass balance* < $10^{-6}$, aturan `S0`–`S7`, sinkronisasi `rain_mode`).
  * `test_reproducibility.py` (seed sama -> output bit-for-bit identik; seed berbeda -> distribusi wajar).
  * `test_inference_contract.py` (JSON-serializable, timestamp relatif Deck.gl, error handling input ilegal).
* Penyusunan `simulation/MODEL_CARD.md` (ringkasan model, skenario `S0`–`S7`, asumsi & keterbatasan, metrik evaluasi wilayah pilot, panduan instalasi & penggunaan).

**Data Specification:**
Fixture mini-dataset spasial sintetis (< 200 KB) di `simulation/tests/fixtures/` agar test berjalan cepat (< 15 detik).

**Model Specification:**
Mencakup seluruh modul `simulation` v2.3.

**Eksperimen dan Evaluasi:**
* Verifikasi *reproducibility* lintas eksekusi dan cakupan kode (*code coverage* >= 80%).

**Acceptance Criteria:**
* [ ] `pytest` di dalam folder `simulation/` lulus 100% secara mandiri tanpa membutuhkan database atau internet.
* [ ] Seluruh *edge case* kritis (0 TPS rekomendasi pada `S4`–`S7`, tanpa sungai, tanpa DEMNAS, `S9` ditolak) tercakup dalam test otomatis.
* [ ] `MODEL_CARD.md` lengkap, jelas, dan memuat bagian khusus *Keterbatasan Model & Asumsi*.

**Dependencies:**
ML-07, ML-09, ML-10.

**Deliverables:**
* Suite test lengkap `simulation/tests/`.
* Dokumen `simulation/MODEL_CARD.md` dan `simulation/README.md`.

**Catatan Teknis:**
Integrasikan `pytest simulation/tests` ke pipeline CI yang sama atau terpisah agar setiap PR ke folder `simulation/` otomatis terverifikasi.

**Out of Scope:**
Pengujian E2E browser Playwright (`FE-15`) dan pengujian API FastAPI (`BE-13`).

---

## D. Urutan Pengerjaan & Pembagian Tim Model

### 1. Fase Implementasi & Alasan Urutan

```text
Fase 1 (Definisi & Struktur):     ML-01
                                    │
Fase 2 (Data & Fitur Spasial):    ML-02 ──► ML-03
                                              │
Fase 3 (Inti ABM & Optimasi):               ML-04 ──► ML-05
                                              │         │
Fase 4 (Eksperimen & Validasi):               └──► ML-06 ──► ML-07
                                                               │
Fase 5 (Optimasi & Serving):                                 ML-08 ──► ML-09
                                                                         │
Fase 6 (Integrasi & QA):                                               ML-10 ──► ML-11
```

* **Blocker Utama:**
  1. `ML-01` wajib selesai pertama untuk mengunci struktur package `simulation/` dan definisi skenario `S0`–`S7`.
  2. `ML-02` dan `ML-03` menjadi *blocker* bagi `ML-04` karena engine ABM membutuhkan matriks fitur spasial dan graf jaringan yang sudah tervalidasi.
  3. `ML-04` (Inti ABM v2.3) adalah *blocker* sentral bagi optimasi TPS (`ML-05`), eksperimen (`ML-06`), dan inference (`ML-09`).
  4. `ML-09` (Antarmuka Inference & Payload Animasi) adalah *blocker* langsung bagi integrasi Backend (`BE-06`) dan Animasi Frontend (`FE-07`, `FE-10`).

### 2. Rekomendasi Pembagian Kerja Tim Model

Total estimasi backlog: **57 Story Points** (~3–4 sprint untuk 1 engineer, ~2 sprint untuk 2 engineer dengan asumsi 1 sprint = 2 minggu).

#### Opsi A: 1 Simulation / ML Engineer (Solo)
Mengerjakan berurutan mengikuti jalur kritis: `ML-01` -> `ML-02` -> `ML-03` -> `ML-04` -> `ML-05` -> `ML-09` (rilis awal agar Backend `BE-06` bisa mulai integrasi paralel) -> `ML-06` -> `ML-07` -> `ML-08` -> `ML-10` -> `ML-11`.

#### Opsi B: Tim 2 Engineer (Optimal untuk Paralelisasi)
| Peran | Fokus Utama | Urutan Ticket | Total Beban |
| :--- | :--- | :--- | :--- |
| **Engineer 1 (Spatial Data & Optimization)** | Setup package, Data Validator, Fitur Spasial/DEMNAS, Optimasi TPS/Bottleneck, Optimasi Performa | `ML-01` -> `ML-02` -> `ML-03` -> `ML-05` -> `ML-08` | 29 SP |
| **Engineer 2 (ABM Core, Experimentation & Integration)** | Inti `WasteSimulationModel` v2.3, Monte Carlo & Sensitivitas, Evaluasi, Inference & Animasi, Integrasi Backend & QA Docs | `ML-04` -> `ML-06` -> `ML-07` -> `ML-09` -> `ML-10` -> `ML-11` | 28 SP |

*Catatan paralelisasi:* Saat Engineer 1 mengerjakan `ML-02`/`ML-03`, Engineer 2 sudah dapat mulai merancang dan mengimplementasikan inti `ML-04` menggunakan fixture matriks fitur tiruan sesuai kontrak dari `ML-01`.

---

## E. Kebutuhan Integrasi Tim

| Modul / Fitur | Ticket Model | Output Model | Kebutuhan Backend | Kebutuhan Frontend | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Konfigurasi & Parameter v2.3** | `ML-01`, `ML-06` | `configs/v2.3.yaml`, `SimulationConfigV23`, `effective_params` | `BE-06`, `BE-07` (validasi Pydantic & default parameter) | `FE-09` (rentang slider, default per skenario, info `rain_mode`) | **Perlu Disepakati Awal** |
| **Data Input Spasial** | `ML-02`, `ML-03` | `SpatialInput` schema & precomputed graph cache | `BE-03`, `BE-06` (adapter PostGIS + COG DEMNAS -> `SpatialInput`) | Tidak langsung (lewat MVT/COG `FE-05`) | **Perlu Disepakati Awal** |
| **Hasil KPI & Status TPS Harian** | `ML-04`, `ML-09` | `summary` (metrik v2.3), `daily`, `tps_daily`, `model_version` | `BE-05`, `BE-07`, `BE-08` (simpan baseline & sajikan di API) | `FE-08` (panel KPI/TPS sinkron hari), `FE-11` (perbandingan) | **Kritis — Wajib Disepakati Awal** |
| **Animasi Pergerakan Harian** | `ML-04`, `ML-08`, `ML-09` | `animation_frames` (`trips` timestamp relatif `0..N` + `daily_points`) | `BE-06`, `BE-07` (simpan JSON & kirim terkompresi GZip) | `FE-07` (`TripsLayer` + `DataFilterExtension`), `FE-10` | **Kritis — Wajib Disepakati Awal** |
| **TPS Rekomendasi & Bottleneck** | `ML-05`, `ML-09` | `recommended_tps` (kosong di `S4`–`S7`), `isochrones`, `river_bottleneck` | `BE-09` (ekspor GeoJSON), `BE-10` (peta layout 300 DPI) | `FE-05` (layer peta), `FE-12` (modul ekspor) | **Perlu Disepakati** sebelum `BE-09`/`BE-10` |
| **Progres, Warning & Error** | `ML-09`, `ML-10` | `progress_callback`, `warnings` (tanpa sungai/DEMNAS), typed exceptions | `BE-06`, `BE-07` (update progres DB & status `FAILED`) | `FE-09` (progress bar job), `FE-12` (banner warning) | **Perlu Disepakati Awal** |