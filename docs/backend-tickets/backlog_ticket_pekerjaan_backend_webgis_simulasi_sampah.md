# Backlog & Perincian Ticket Pekerjaan Backend — WebGIS Simulasi Aliran Sampah Harian

---

## A. Ringkasan Arsitektur dan Modul Backend

### 1. Analisis Kebutuhan Sistem
* **Tujuan dan Fungsi Utama:** Menyediakan fondasi data spasial siap pakai (SHP batas administratif, jaringan sungai, jalan, selokan, TPS, dan raster elevasi DEMNAS), layanan pencarian wilayah administratif cepat, orkestrasi eksekusi model simulasi sampah harian (`S0`–`S7`) secara asinkron tanpa memblokir server, serta layanan ekspor data GIS (GeoJSON) dan peta layout kartografi siap cetak (PNG 300 DPI / PDF).
* **Jenis Pengguna & Hak Akses:**
  * **Analis / Peneliti / Perencana & Pengambil Keputusan (Pemda/Dinas):** Mengakses pencarian wilayah, layer peta, eksekusi simulasi, perbandingan skenario, dan ekspor file.
  * **Asumsi Hak Akses (Perlu Dikonfirmasi):** Belum terdapat kebutuhan login/registrasi maupun RBAC pada rilis ini. Kategori *Authentication & Authorization* tidak dimasukkan ke backlog; seluruh endpoint bersifat publik/internal jaringan dengan proteksi *rate limiting* dan CORS.
* **Kondisi Aktual vs Rekomendasi Arsitektur:**
  * **Kondisi Aktual:** Logika simulasi (`WasteSimulationModel`, `scenarios.py`, `network_analysis.py`) dan ekspor (`gis_exporter.py`) masih terikat pada prototipe Streamlit dengan pembacaan file lokal (`parquet`), serta memiliki beberapa celah teknis (seperti `VALID_SCENARIOS` di `gis_exporter.py` yang baru mencakup `S0`–`S3` dan konflik `rain_mode` antara top-level key vs `rain.mode`).
  * **Rekomendasi Arsitektur (3-Layer Decoupled):**
    1. **API Gateway (`FastAPI`):** Menangani validasi request (Pydantic), pencarian wilayah, metadata baseline, pengajuan & pemantauan job simulasi/ekspor, serta dokumentasi OpenAPI otomatis.
    2. **Database Spasial (`PostgreSQL + PostGIS`):** Menyimpan data vektor siap pakai (`BATAS_DESAKEL_AR`, sungai, bottleneck, selokan, TPS) dengan indeks `GIST` dan `pg_trgm`, serta tabel metadata job simulasi & ekspor.
    3. **Tile Servers:** **Martin** (atau `pg_tileserv`) untuk menyajikan *Mapbox Vector Tiles (MVT)* langsung dari PostGIS, dan **TiTiler** untuk menyajikan *Cloud Optimized GeoTIFF (COG)* dari data DEMNAS BIG.
    4. **Asynchronous Worker (`Celery + Redis`):** Menjalankan proses berat secara *background* — memanggil package mandiri `simulation/` (folder model permainan terpisah) dan generator peta cetak `map_layout.py` — lalu menyimpan hasil harian/ekspor ke penyimpanan bersama (*local volume* / *object storage*).

### 2. Komponen & Modul Backend yang Dikembangkan
| Modul | Peran dalam Sistem |
| :--- | :--- |
| **Fondasi & Arsitektur (`BE-01`)** | Kerangka FastAPI, konfigurasi environment, koneksi DB/Redis, global error handler, structured logging, dan Docker Compose lokal. |
| **Database & ETL Spasial (`BE-02`, `BE-03`)** | Skema PostGIS, indeks spasial + `pg_trgm`, serta pipeline ETL untuk memuat SHP batas desa/kelurahan, sungai/jalan, dan konversi DEMNAS menjadi COG. |
| **Tile Serving (`BE-04`)** | Konfigurasi penyajian layer vektor MVT (PostGIS) dan raster DEMNAS (TiTiler) untuk dikonsumsi langsung oleh MapLibre/Deck.gl. |
| **Pencarian & Baseline Wilayah (`BE-05`)** | Endpoint pencarian kelurahan/kecamatan toleran salah ketik (`pg_trgm`) dan pengambilan data baseline wilayah + `bbox`. |
| **Orkestrasi Simulasi Asinkron (`BE-06`, `BE-07`)** | Antrean Celery/Redis yang memanggil package `simulation/` (skenario `S0`–`S7` & parameter v2.3), menyimpan frame harian untuk animasi Deck.gl, dan API trigger/polling/hasil. |
| **Perbandingan & Ekspor (`BE-08`, `BE-09`, `BE-10`)** | Endpoint agregasi perbandingan lintas skenario/wilayah, ekspor GeoJSON (`S0`–`S7`), dan generator peta layout kartografi 300 DPI (PNG/PDF) dengan fallback offline. |
| **Keamanan, Performa, QA & Deployment (`BE-11`, `BE-12`, `BE-13`, `BE-14`)** | Rate limiting, CORS, proteksi file download, Redis caching, connection pooling, automated testing (`pytest`), dan kesiapan deployment/health check. |

### 3. Kebutuhan yang Belum Jelas & Asumsi (Perlu Dikonfirmasi)
1. **Lokasi Penyimpanan Output Simulasi & Ekspor:** Diasumsikan menggunakan *shared local volume* (dengan abstraksi storage agar mudah dipindah ke S3/MinIO) dan masa retensi file sementara (mis. 24 jam).
2. **Skema Payload Animasi Harian:** Format pasti data trajektori (`TripsLayer`) dari folder `simulation/` perlu disepakati bersama tim Frontend (`FE-04`, `FE-07`) dan tim Model Simulasi.
3. **Sumber Data SHP & DEMNAS Awal:** Diasumsikan file mentah `BATAS_DESAKEL_AR` (BIG/Satu Data), jaringan sungai/jalan RBI, dan GeoTIFF DEMNAS untuk wilayah pilot sudah tersedia untuk diproses pipeline ETL (`BE-03`).
4. **Jumlah Developer Backend:** Belum ditentukan; bagian D menyediakan opsi pembagian kerja untuk 2 dan 3 Backend Developer.

---

## B. Daftar Backlog Ticket

| ID | Judul Ticket | Kategori | Modul | Tujuan/Kegunaan | Prioritas | Estimasi | Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **BE-01** | Inisialisasi Proyek Backend FastAPI, Arsitektur Layer, Global Error Handling, dan Docker Compose | Project Setup & Architecture | Core Backend | Menyiapkan fondasi backend terstruktur, environment terkendali, logging, dan stack lokal (PostGIS, Redis) | Critical | 3 SP (~1–2 hari) | Tidak ada |
| **BE-02** | Rancang Skema Database PostGIS, Migration Alembic, dan Indexing (`GIST` & `pg_trgm`) | Database Development | Spatial & Job DB | Menyimpan data spasial siap pakai dan metadata job simulasi/ekspor secara terintegrasi dan cepat dicari | Critical | 5 SP (~2–3 hari) | BE-01 |
| **BE-03** | Bangun Pipeline ETL Data Spasial Siap Pakai (SHP Administrasi, Sungai/Jalan, dan COG DEMNAS) | Database Development | Data Pipeline | Mengonversi data mentah SHP dan DEMNAS menjadi tabel PostGIS terindeks dan raster COG siap layan | Critical | 8 SP (~3–4 hari)* | BE-02 |
| **BE-04** | Konfigurasi Vector Tile Server (MVT) dan Raster Tile Server (TiTiler DEMNAS) | External Service Integration | Tile Serving | Menyajikan layer peta vektor dan elevasi DEMNAS secara ringan berbasis tile tanpa mengirim GeoJSON/GeoTIFF mentah | Critical | 5 SP (~2 hari) | BE-02, BE-03 |
| **BE-05** | Bangun API Pencarian Wilayah Kelurahan/Kecamatan (`pg_trgm`) dan Baseline Wilayah | API Development | Region & Search | Memungkinkan frontend mencari wilayah spesifik dengan cepat dan langsung memuat batas, metadata, serta ringkasan baseline | Critical | 5 SP (~2 hari) | BE-02, BE-03 |
| **BE-06** | Implementasikan Celery Worker, Integrasi Package `simulation/`, dan Generator Payload Animasi Harian | Notification & Background Processing | Simulation Engine | Menjalankan simulasi `S0`–`S7` secara asinkron tanpa memblokir API serta memformat output harian untuk animasi Deck.gl | Critical | 8 SP (~4–5 hari)* | BE-01, BE-02, Package `simulation/` |
| **BE-07** | Bangun API Pengajuan Simulasi, Polling Status Job, dan Pengambilan Hasil Simulasi v2.3 | API Development | Simulation API | Menyediakan antarmuka REST tervalidasi bagi frontend untuk memicu simulasi kustom, memantau progres, dan mengambil hasil | Critical | 5 SP (~2–3 hari) | BE-02, BE-06 |
| **BE-08** | Bangun API Perbandingan Antar-Skenario (`S0`–`S7`) dan Antar-Wilayah | API Development | Comparison | Menyediakan data agregasi terstruktur untuk membandingkan kinerja skenario dan profil risiko antar-kelurahan | Medium | 3 SP (~1–2 hari) | BE-05, BE-07 |
| **BE-09** | Refactor & Integrasikan Layanan Ekspor GIS (GeoJSON) untuk Skenario `S0`–`S7` | File & Media Management | GIS Export | Memperbaiki batasan `VALID_SCENARIOS` lama dan menyediakan unduhan layer GIS valid untuk seluruh skenario `S0`–`S7` | High | 5 SP (~2 hari) | BE-02, BE-07 |
| **BE-10** | Bangun Layanan & API Generator Peta Layout Kartografi Cetak (PNG 300 DPI / PDF) | File & Media Management | Map Layout Export | Menghasilkan peta publikasi (graticule, inset satelit, scale bar, legenda) secara asinkron dengan fallback offline aman | High | 8 SP (~3–4 hari) | BE-06, BE-09 |
| **BE-11** | Implementasikan Keamanan API (CORS, Rate Limiting, Input Sanitization, dan Proteksi Unduhan) | Security & Data Protection | Security | Melindungi endpoint berat (simulasi & ekspor 300 DPI) dari penyalahgunaan serta mencegah celah SQL injection dan path traversal | High | 3 SP (~1–2 hari) | BE-05, BE-07, BE-09, BE-10 |
| **BE-12** | Implementasikan Caching Redis, Optimasi Query PostGIS, dan Cleanup File Sementara | Performance & Optimization | Performance | Mempercepat respons pencarian/baseline, menjaga kestabilan koneksi DB, dan mencegah disk penuh akibat file ekspor lama | Medium | 5 SP (~2 hari) | BE-05, BE-07, BE-10 |
| **BE-13** | Bangun Suite Pengujian Otomatis (Unit, Integration, API, dan Regresi `S0`–`S7`) | Testing & Quality Assurance | QA & Testing | Memastikan keandalan kontrak API, validasi bisnis, dan mencegah regresi pada skenario `S0`–`S7` sebelum rilis | High | 5 SP (~2–3 hari) | BE-05, BE-07, BE-08, BE-09, BE-10, BE-11 |
| **BE-14** | Siapkan Konfigurasi Production, Health Check, Monitoring Logging, dan CI/CD Readiness | Deployment & Infrastructure | Deployment | Memastikan seluruh layanan backend dapat dijalankan, dipantau kesehatannya, dan di-deploy secara konsisten | Medium | 3 SP (~1–2 hari) | BE-01, BE-04, BE-11, BE-12, BE-13 |

*\*Catatan estimasi: `BE-03` dan `BE-06` memiliki ketidakpastian sedang bergantung pada kebersihan data mentah SHP/DEMNAS dan kesepakatan akhir skema output dari folder mandiri `simulation/`.*

---

## C. Detail Setiap Ticket

### [BE-01] Inisialisasi Proyek Backend FastAPI, Arsitektur Layer, Global Error Handling, dan Docker Compose

**Kategori:** Project Setup & Architecture
**Modul:** Core Backend
**Prioritas:** Critical
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Menyiapkan struktur proyek backend berbasis Python + FastAPI dengan pemisahan layer yang jelas (`api/routers`, `schemas`, `services`, `repositories`, `models`, `core`, `workers`), konfigurasi `pydantic-settings` untuk environment variables, global exception handler dengan format error JSON terstandar, structured logging, serta `docker-compose.yml` lokal (PostgreSQL+PostGIS, Redis, FastAPI, Celery Worker).

**Tujuan Pekerjaan:**
Membangun fondasi backend yang bersih, terisolasi dari folder `simulation/` dan `frontend/`, serta mudah dijalankan oleh seluruh developer dalam satu perintah.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat respons error yang konsisten dan tidak pernah melihat *stack trace* mentah saat terjadi gangguan.
* **Bagi frontend developer:** Memiliki base URL, versi API (`/api/v1`), dokumentasi OpenAPI (`/docs`), dan format error standar sejak hari pertama.
* **Bagi administrator/pengelola:** Memudahkan pengelolaan konfigurasi antar-lingkungan melalui `.env` tanpa mengubah kode.
* **Bagi integritas & pemeliharaan sistem:** Menjaga *separation of concerns* dan memudahkan pelacakan insiden melalui *request ID* pada log.

**Ruang Lingkup Pekerjaan (Scope):**
* Struktur folder `backend/` dengan `pyproject.toml` / `requirements.txt`.
* Konfigurasi `core/config.py` (database URL, Redis URL, path storage, CORS origins, tile server URLs).
* Global exception handler untuk `RequestValidationError` (422), `HTTPException`, dan `Exception` umum (500) dengan format `{ "error": { "code", "message", "details", "request_id" } }`.
* Middleware structured logging (JSON log berisi method, path, status code, duration ms, request_id).
* Endpoint dasar `GET /api/v1/health` (liveness check).
* File `docker-compose.yml` dan `.env.example` untuk menjalankan stack lokal.

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `GET` |
| Endpoint | `/api/v1/health` |
| Authentication | Not Required |
| Authorization | Public |
| Request | Tidak ada parameter |
| Response | `200 OK`: `{ "status": "ok", "version": "1.0.0", "timestamp": "..." }` |
| Error Response | `503 Service Unavailable` bila dependensi kritis gagal (diperluas di `BE-14`) |

**Database Changes:**
Tidak ada (koneksi DB disiapkan, migrasi tabel di `BE-02`).

**Business Logic:**
1. Request masuk ke FastAPI dan diberi `X-Request-ID`.
2. Middleware mencatat waktu mulai request.
3. Router memproses endpoint; jika terjadi exception, global handler menangkap dan memetakan ke format error standar tanpa membocorkan detail internal.
4. Response dikembalikan beserta header `X-Request-ID`.

**Acceptance Criteria:**
* [ ] `docker compose up` berhasil menjalankan FastAPI, PostGIS, dan Redis tanpa error.
* [ ] `GET /api/v1/health` mengembalikan `200 OK` dan `/docs` menampilkan Swagger UI.
* [ ] Error validasi (422) dan error tak terduga (500) mengembalikan format JSON standar tanpa *stack trace* pada mode non-debug.
* [ ] Linter (`ruff`/`flake8`) dan formatter terkonfigurasi dan lulus.

**Dependencies:**
Tidak ada.

**Catatan Teknis:**
Gunakan SQLAlchemy 2.0 (async atau sync dengan pool terukur) + GeoAlchemy2. Pastikan package `simulation/` dipasang sebagai dependency lokal editable (`pip install -e ../simulation`) agar tidak ada copy-paste kode model ke dalam `backend/`.

**Out of Scope:**
Pembuatan tabel database (`BE-02`), endpoint bisnis (`BE-05`–`BE-10`), dan konfigurasi production CI/CD (`BE-14`).

---

### [BE-02] Rancang Skema Database PostGIS, Migration Alembic, dan Indexing (`GIST` & `pg_trgm`)

**Kategori:** Database Development
**Modul:** Spatial & Job DB
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2–3 hari)

**Deskripsi Pekerjaan:**
Merancang skema database relasional-spasial di PostgreSQL + PostGIS menggunakan Alembic migrations, mencakup tabel data spasial siap pakai (wilayah administratif, jaringan sungai, selokan, jalan, TPS eksisting) dan tabel operasional (ringkasan baseline per skenario, job simulasi asinkron, dan job ekspor), lengkap dengan ekstensi `postgis` dan `pg_trgm` serta indeks spasial dan teks.

**Tujuan Pekerjaan:**
Menggantikan penyimpanan berbasis folder file lokal (`parquet`) dengan basis data spasial terindeks yang mendukung query pencarian teks cepat, pemotongan spasial (*spatial join/clip*), dan pelacakan status job secara konsisten.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Pencarian kelurahan/kecamatan dan pemuatan data wilayah berlangsung dalam hitungan milidetik.
* **Bagi frontend developer:** Mendapat struktur `region_id`, `bbox`, dan status job yang konsisten dan terjamin integritasnya.
* **Bagi administrator/pengelola:** Riwayat skema database tercatat rapi melalui migrasi yang dapat di-rollback.
* **Bagi integritas sistem:** Mencegah data yatim (*orphan*), duplikasi kode wilayah, dan anomali status job melalui constraint database.

**Ruang Lingkup Pekerjaan (Scope):**
* Inisialisasi Alembic dengan dukungan tipe geometri GeoAlchemy2.
* Aktivasi ekstensi PostgreSQL: `CREATE EXTENSION IF NOT EXISTS postgis;` dan `CREATE EXTENSION IF NOT EXISTS pg_trgm;`.
* Pembuatan model ORM dan migrasi awal untuk tabel spasial dan operasional.
* Penambahan indeks `GIST` pada seluruh kolom `geom` dan indeks `GIN (gin_trgm_ops)` pada kolom nama wilayah untuk pencarian *fuzzy/autocomplete*.

**Spesifikasi API:**
Tidak berlaku.

**Database Changes:**
* `regions` (`id` PK, `kode_wilayah` UNIQUE, `kelurahan`, `kecamatan`, `kabupaten`, `provinsi`, `level` ['kelurahan'|'kecamatan'], `area_km2`, `bbox` JSONB/float[4], `centroid` Geometry(Point, 4326), `geom` Geometry(MultiPolygon, 4326), `search_text` TEXT). Index: `GIST(geom)`, `GIN(search_text gin_trgm_ops)`.
* `rivers` (`id` PK, `region_id` FK -> `regions.id`, `name`, `water_type`, `is_bottleneck` BOOLEAN, `risk_level`, `geom` Geometry(MultiLineString, 4326)). Index: `GIST(geom)`, `BTREE(region_id)`.
* `drains` (`id` PK, `region_id` FK, `drain_id`, `geom` Geometry(MultiLineString, 4326)). Index: `GIST(geom)`, `BTREE(region_id)`.
* `tps_locations` (`id` PK, `region_id` FK, `tps_code`, `name`, `capacity_kg`, `is_recommended` BOOLEAN, `scenario_id` VARCHAR(4) NULL, `geom` Geometry(Point, 4326)). Index: `GIST(geom)`, `BTREE(region_id, scenario_id)`.
* `region_baselines` (`id` PK, `region_id` FK, `scenario_id` VARCHAR(4) CHECK IN ('S0'..'S7'), `model_version`, `summary_json` JSONB, `daily_json` JSONB, `updated_at`, UNIQUE(`region_id`, `scenario_id`)).
* `simulation_jobs` (`id` UUID PK, `region_id` FK, `scenario_id` VARCHAR(4), `params_json` JSONB, `effective_params_json` JSONB, `status` VARCHAR(20) ['QUEUED'|'RUNNING'|'SUCCESS'|'FAILED'], `progress` INT, `result_path` TEXT, `error_message` TEXT, `created_at`, `updated_at`). Index: `BTREE(region_id, scenario_id, created_at DESC)`.
* `export_jobs` (`id` UUID PK, `region_id` FK, `scenario_id` VARCHAR(4), `export_type` VARCHAR(20) ['GEOJSON'|'MAP_PNG'|'MAP_PDF'], `options_json` JSONB, `status` VARCHAR(20), `file_path` TEXT, `warnings_json` JSONB, `expires_at`, `created_at`).
* Dampak data eksisting: Skema baru (greenfield DB), tidak merusak data lama.

**Business Logic:**
1. Alembic menjalankan migrasi secara berurutan pada database kosong.
2. Seluruh geometri distandardisasi ke SRID `4326` (WGS84) untuk penyimpanan utama.
3. Constraint `CHECK` membatasi `scenario_id` hanya pada `S0`–`S7`.

**Acceptance Criteria:**
* [ ] `alembic upgrade head` dan `alembic downgrade base` berjalan sukses tanpa error pada DB kosong.
* [ ] Ekstensi `postgis` dan `pg_trgm` aktif otomatis melalui migrasi.
* [ ] `EXPLAIN ANALYZE` pada query pencarian `search_text % 'query'` dan `ST_Intersects` menunjukkan penggunaan indeks `GIN` dan `GIST`.
* [ ] Insert `scenario_id = 'S9'` ditolak oleh constraint database.

**Dependencies:**
BE-01.

**Catatan Teknis:**
Gunakan `ST_MakeValid` pada tahap ETL sebelum insert agar tidak ada geometri poligon invalid. Pastikan kolom `search_text` menggabungkan `kelurahan + ' ' + kecamatan + ' ' + kabupaten` dalam huruf kecil untuk akurasi pencarian `pg_trgm`.

**Out of Scope:**
Pengisian data aktual dari file SHP/DEMNAS (`BE-03`) dan pembuatan endpoint API (`BE-05`).

---

### [BE-03] Bangun Pipeline ETL Data Spasial Siap Pakai (SHP Administrasi, Sungai/Jalan, dan COG DEMNAS)

**Kategori:** Database Development
**Modul:** Data Pipeline
**Prioritas:** Critical
**Estimasi:** 8 Story Points (~3–4 hari; bergantung variasi atribut & kebersihan file SHP/DEMNAS mentah)

**Deskripsi Pekerjaan:**
Membuat script ETL terotomasi (`data_pipeline/`) yang dapat dijalankan ulang secara idempoten untuk: (1) mengimpor SHP batas desa/kelurahan (`BATAS_DESAKEL_AR`), jaringan sungai, selokan, dan TPS ke PostGIS, serta (2) menggabungkan (*mosaic*) dan mengonversi GeoTIFF DEMNAS (BIG) menjadi **Cloud Optimized GeoTIFF (COG)** berpiramida siap pakai untuk TiTiler dan sampling elevasi.

**Tujuan Pekerjaan:**
Menyediakan data spasial siap pakai di backend agar aplikasi tidak lagi bergantung pada upload shapefile manual setiap kali pengguna ingin menganalisis kelurahan tertentu.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Kelurahan dan kecamatan sudah langsung tersedia saat dicari lengkap dengan batas, sungai, dan kontur/elevasi DEMNAS.
* **Bagi frontend developer:** Layer peta MVT dan raster DEMNAS langsung memiliki data nyata untuk diuji.
* **Bagi administrator/pengelola:** Pembaruan data peta dari BIG atau Pemda cukup dilakukan dengan menjalankan ulang script ETL secara terkontrol.
* **Bagi integritas sistem:** Memastikan seluruh geometri valid (`ST_MakeValid`), bersistem koordinat seragam (`EPSG:4326`), dan metadata `bbox`/`area_km2` terhitung otomatis.

**Ruang Lingkup Pekerjaan (Scope):**
* `data_pipeline/ingest_admin.py`: Membaca SHP/GeoPackage `BATAS_DESAKEL_AR`, menormalisasi nama kolom (`WADMKD`/`kelurahan`, `WADMKC`/`kecamatan`, `WADMKK`/`kabupaten`), memperbaiki geometri, menghitung `bbox`, `centroid`, `area_km2`, dan `search_text`, lalu *upsert* ke tabel `regions`.
* `data_pipeline/ingest_spatial_layers.py`: Memuat jaringan sungai, selokan, dan titik TPS (termasuk dari data pilot eksisting `processed_pilot_dense_v2.3` dan `processed_pilot_residential_v2.3`), mengaitkan `region_id` via *spatial join*, dan melakukan *upsert*.
* `data_pipeline/build_demnas_cog.py`: Menggunakan GDAL / `rio-cogeo` untuk mengonversi GeoTIFF DEMNAS menjadi COG (kompresi `DEFLATE`/`LZW`, internal tiling `512x512`, *overviews*) dan memvalidasi hasil dengan `rio cogeo validate`.
* Logging ringkasan jumlah fitur masuk, fitur dilewati/diperbaiki, dan durasi eksekusi.

**Spesifikasi API:**
Tidak berlaku (CLI / batch script).

**Database Changes:**
Mengisi/memperbarui baris pada tabel `regions`, `rivers`, `drains`, `tps_locations`, dan `region_baselines` (untuk data pilot awal).

**Business Logic:**
1. Script membaca file sumber dari direktori input yang ditentukan via CLI argument.
2. Validasi CRS; jika bukan `EPSG:4326`, lakukan reproyeksi otomatis.
3. Validasi geometri (`make_valid`) dan normalisasi atribut teks.
4. Jalankan *upsert* dalam transaksi batch (mis. per 1.000 baris) agar memori stabil dan proses bersifat idempoten.
5. Untuk DEMNAS, konversi ke COG dan simpan ke direktori raster yang dibaca TiTiler.

**Acceptance Criteria:**
* [ ] Menjalankan script ETL dua kali berturut-turut (*re-run*) tidak menciptakan baris duplikat di PostGIS.
* [ ] Seluruh poligon di tabel `regions` memiliki `ST_IsValid(geom) = true`, `bbox` terisi 4 elemen `[minx, miny, maxx, maxy]`, dan `search_text` tidak kosong.
* [ ] File DEMNAS hasil konversi lulus validasi COG (`rio cogeo validate`).
* [ ] Minimal 2 wilayah pilot (`processed_pilot_dense_v2.3` dan `processed_pilot_residential_v2.3`) berhasil termuat lengkap ke database.

**Dependencies:**
BE-02, ketersediaan file mentah SHP & DEMNAS wilayah pilot.

**Catatan Teknis:**
Gunakan `geopandas` + `pyogrio` untuk pembacaan SHP cepat dan `psycopg` / `SQLAlchemy` untuk batch insert. Untuk DEMNAS, pastikan nilai `nodata` dipertahankan agar TiTiler merender area di luar batas sebagai transparan.

**Out of Scope:**
Pengunduhan otomatis dari portal Ina-Geoportal BIG (file diasumsikan sudah diunduh ke folder sumber) dan pembuatan endpoint API.

---

### [BE-04] Konfigurasi Vector Tile Server (MVT) dan Raster Tile Server (TiTiler DEMNAS)

**Kategori:** External Service Integration
**Modul:** Tile Serving
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Mengintegrasikan dan mengonfigurasi **Martin** (atau `pg_tileserv`) untuk menyajikan tabel spasial PostGIS (`regions`, `rivers`, `drains`, `tps_locations`) sebagai *Mapbox Vector Tiles (MVT)*, serta **TiTiler** untuk menyajikan raster COG DEMNAS sebagai tile PNG/WebP dan endpoint elevasi titik.

**Tujuan Pekerjaan:**
Memungkinkan frontend merender peta interaktif ribuan fitur spasial dan elevasi DEMNAS pada 60 FPS tanpa harus mengunduh file GeoJSON/GeoTIFF raksasa.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Peta tampil cepat saat di-zoom dan digeser pada level kecamatan maupun kelurahan.
* **Bagi frontend developer:** Mendapat URL template tile standar (`/{z}/{x}/{y}.pbf` dan `/{z}/{x}/{y}.png`) yang langsung kompatibel dengan MapLibre GL JS (`FE-05`).
* **Bagi sistem:** Mengurangi konsumsi bandwidth dan beban memori API FastAPI utama karena lalu lintas tile ditangani server khusus.

**Ruang Lingkup Pekerjaan (Scope):**
* Penambahan service `martin` (atau `pg_tileserv`) dan `titiler` pada `docker-compose.yml`.
* Pembuatan *database view* atau *PostgreSQL function* bila diperlukan untuk memfilter layer MVT berdasarkan `region_id` / `scenario_id` dan membatasi kolom atribut yang dikirim ke klien.
* Konfigurasi TiTiler menunjuk ke direktori/URL COG DEMNAS dengan *colormap* elevasi default (mis. `terrain`) dan parameter rescale.
* Konfigurasi header CORS dan `Cache-Control` pada tile server.

**Spesifikasi API (Kontrak Tile yang Disepakati):**
| Elemen | Detail |
|---|---|
| Method | `GET` |
| Endpoint | MVT: `{MVT_BASE_URL}/{layer_name}/{z}/{x}/{y}` <br> COG: `{TITILER_BASE_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=...&colormap_name=terrain` |
| Authentication | Not Required |
| Authorization | Public |
| Request | Path params `z`, `x`, `y`; query filter opsional sesuai konfigurasi |
| Response | `200 OK`: `application/x-protobuf` (MVT) / `image/png` (TiTiler); `204 No Content` jika tile kosong |
| Error Response | `400 Bad Request` / `404 Not Found` bila layer atau COG tidak ditemukan |

**Database Changes:**
Opsional: penambahan SQL Views (mis. `vw_mvt_regions`, `vw_mvt_rivers`, `vw_mvt_tps`) untuk menyederhanakan kolom atribut yang diekspos ke MVT.

**Business Logic:**
1. Frontend meminta tile `{z}/{x}/{y}` sesuai viewport peta aktif.
2. Martin mengonversi geometri PostGIS dalam amplop tile menjadi MVT biner (`ST_AsMVT`).
3. TiTiler membaca *HTTP range* / blok internal COG DEMNAS untuk zoom tersebut dan merender PNG berwarna.

**Acceptance Criteria:**
* [ ] Endpoint MVT mengembalikan tile valid (`application/x-protobuf`) untuk layer `regions`, `rivers`, `drains`, dan `tps_locations`.
* [ ] Endpoint TiTiler merender tile DEMNAS PNG valid dengan area *nodata* transparan.
* [ ] Header CORS mengizinkan origin frontend lokal dan header `Cache-Control` terpasang.
* [ ] Dokumentasi URL template tile tersedia untuk tim frontend (`FE-05`, `FE-10`).

**Dependencies:**
BE-02, BE-03.

**Catatan Teknis:**
Batasi properti yang dimasukkan ke MVT (hanya ID, nama, tipe, status bottleneck/risiko) agar ukuran tiap tile tetap kecil (< 100 KB). Pastikan `SRID 3857` digunakan pada fungsi MVT sesuai standar Web Mercator.

**Out of Scope:**
Implementasi styling layer MapLibre di sisi frontend (`FE-05`).

---

### [BE-05] Bangun API Pencarian Wilayah Kelurahan/Kecamatan (`pg_trgm`) dan Baseline Wilayah

**Kategori:** API Development
**Modul:** Region & Search
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Membuat endpoint pencarian wilayah administratif berbasis query teks menggunakan PostgreSQL `pg_trgm` (*autocomplete* cepat & toleran *typo*) serta endpoint pengambilan data baseline wilayah (metadata, `bbox`, ringkasan skenario `S0`–`S7`, dan daftar TPS).

**Tujuan Pekerjaan:**
Menjadi pintu masuk utama interaksi pengguna di frontend (`FE-06`) untuk menemukan kelurahan/kecamatan spesifik dan memuat konteks spasial serta data awalnya.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Dapat menemukan kelurahan/kecamatan dengan cepat meski hanya mengetik sebagian nama atau ada salah ketik ringan.
* **Bagi frontend developer:** Mendapat `bbox` presisi untuk *auto-zoom* peta dan data baseline siap tampil untuk panel KPI/TPS.
* **Bagi sistem:** Membatasi jumlah hasil pencarian via `limit` agar query tetap ringan pada database ribuan kelurahan.

**Ruang Lingkup Pekerjaan (Scope):**
* Repository query `pg_trgm` menggabungkan prefix match (`ILIKE 'q%'`) dan `word_similarity` untuk peringkat relevansi terbaik.
* Endpoint `GET /api/v1/regions/search`.
* Endpoint `GET /api/v1/regions/{region_id}/baseline?scenario=S0`.
* Validasi query parameter (panjang minimum `q >= 2`, `limit` 1–20, `scenario` dalam `S0`–`S7`).

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `GET` |
| Endpoint | 1. `/api/v1/regions/search` <br> 2. `/api/v1/regions/{region_id}/baseline` |
| Authentication | Not Required |
| Authorization | Public |
| Request | 1. Query: `q` (str, min 2), `level` (optional: `kelurahan`\|`kecamatan`), `limit` (int, default 10, max 20) <br> 2. Path: `region_id` (int/str); Query: `scenario` (default `S0`, enum `S0`–`S7`) |
| Response | 1. `200 OK`: `{ "items": [{ "id", "kelurahan", "kecamatan", "kabupaten", "level", "bbox", "centroid", "area_km2" }], "total": int }` <br> 2. `200 OK`: `{ "region": {...}, "scenario": "S0", "model_version": "2.3", "summary": {...}, "daily": [...], "tps_list": [...], "available_scenarios": ["S0".."S7"] }` |
| Error Response | `400`/`422` (query terlalu pendek atau skenario tidak valid), `404 Not Found` (`region_id` tidak ada) |

**Database Changes:**
Tidak ada (menggunakan tabel `regions`, `region_baselines`, `tps_locations` dari `BE-02`).

**Business Logic:**
1. Request diterima dan divalidasi oleh Pydantic.
2. Pada `/search`, query dibersihkan (trim, lowercase), lalu dijalankan query terparameterisasi menggunakan `pg_trgm` yang mengurutkan exact/prefix match di atas *fuzzy match*.
3. Pada `/baseline`, ambil metadata wilayah; jika tidak ada kembalikan `404`. Ambil ringkasan `region_baselines` untuk `(region_id, scenario)` dan daftar TPS terkait (termasuk TPS rekomendasi hanya bila skenario `S1`/`S3`, dan list kosong aman untuk `S4`–`S7`).
4. Format respons sesuai skema standar dan kembalikan `200 OK`.

**Acceptance Criteria:**
* [ ] Pencarian dengan potongan kata atau 1 huruf salah ketik mengembalikan kelurahan/kecamatan relevan dalam < 200 ms.
* [ ] Query `< 2` karakter mengembalikan `422 Unprocessable Entity` dengan pesan jelas.
* [ ] Nama kelurahan yang sama di kecamatan berbeda tetap dibedakan oleh `id` dan informasi `kecamatan`/`kabupaten`.
* [ ] Endpoint baseline mendukung `S0`–`S7` dan menolak `S9` dengan `422`; pada `S4`–`S7` tetap sukses meski `recommended_tps_count = 0`.

**Dependencies:**
BE-02, BE-03.

**Catatan Teknis:**
Gunakan *bound parameters* SQLAlchemy (jangan pernah string interpolation) untuk mencegah SQL injection. Pastikan respons baseline menyertakan daftar hari yang sudah terdeduplikasi dan terurut menaik.

**Out of Scope:**
Implementasi komponen *autocomplete* UI (`FE-06`) dan caching Redis (`BE-12`).

---

### [BE-06] Implementasikan Celery Worker, Integrasi Package `simulation/`, dan Generator Payload Animasi Harian

**Kategori:** Notification & Background Processing
**Modul:** Simulation Engine
**Prioritas:** Critical
**Estimasi:** 8 Story Points (~4–5 hari; bergantung penyesuaian antarmuka akhir folder mandiri `simulation/`)

**Deskripsi Pekerjaan:**
Membangun worker asinkron berbasis Celery + Redis yang menerima parameter simulasi, memanggil engine model di folder mandiri `simulation/` untuk skenario `S0`–`S7` (memastikan sinkronisasi `rain_mode` dan parameter v2.3), mengonversi output harian menjadi format JSON/GeoJSON ringan siap animasi Deck.gl (`TripsLayer` + titik harian), serta memperbarui status dan progres job di database.

**Tujuan Pekerjaan:**
Memisahkan eksekusi komputasi berat model simulasi dari proses HTTP API agar server tidak pernah *hang* atau *timeout* saat banyak pengguna menjalankan simulasi.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Dapat menjalankan simulasi kustom dengan aman, melihat progres, dan langsung memutar animasi pergerakan harian di peta.
* **Bagi frontend developer:** Mendapat payload animasi terstruktur dengan timestamp relatif (`0..N`) yang langsung siap dikonsumsi `TripsLayer` dan `DataFilterExtension` (`FE-07`).
* **Bagi sistem:** Menjaga independensi folder `simulation/` (tanpa impor FastAPI/UI) dan mengisolasi kegagalan komputasi di dalam worker.

**Ruang Lingkup Pekerjaan (Scope):**
* Konfigurasi Celery app (`backend/workers/celery_app.py`) dengan Redis sebagai broker dan result backend.
* Task `run_simulation_task(job_id)`:
  * Memuat data spasial wilayah dari PostGIS (atau cache lokal per wilayah) ke format input yang dibutuhkan `simulation/`.
  * Menyelaraskan parameter v2.3 (`rain_mode` sinkron di `rain.mode` dan top-level, `proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`) dan mencatat `effective_params` aktual.
  * Menjalankan `WasteSimulationModel` untuk skenario `S0`–`S7`.
  * Membangun output terstruktur: `summary_v23` (seluruh metrik v2.3 + alias `total_waste_to_river_kg`), `daily_series`, `tps_daily`, dan `animation_frames` (lintasan dengan timestamp relatif float kecil + event titik harian terdeduplikasi).
  * Menyimpan output ke storage (`result_path`) dan memperbarui status `simulation_jobs` (`RUNNING` -> `SUCCESS` / `FAILED`).
* Penanganan *retry* terbatas untuk error sementara, *soft/hard time limit* task, dan logging error terstruktur.

**Spesifikasi API:**
Tidak berlaku langsung (dipanggil oleh endpoint di `BE-07`).

**Database Changes:**
Memperbarui kolom `status`, `progress`, `effective_params_json`, `result_path`, `error_message`, dan `updated_at` pada tabel `simulation_jobs`.

**Business Logic:**
1. Worker menerima `job_id` dari antrean Redis dan mengubah status DB menjadi `RUNNING` (`progress = 10`).
2. Worker memuat geometri & jaringan wilayah dari PostGIS (`progress = 30`).
3. Worker memanggil fungsi publik package `simulation/` dengan parameter tervalidasi (`progress = 70`).
4. Output dikonversi menjadi payload animasi Deck.gl (timestamp relatif, hari terdeduplikasi) dan disimpan ke file JSON terkompresi/storage (`progress = 95`).
5. Status DB diperbarui menjadi `SUCCESS` (`progress = 100`). Jika gagal, catat `error_message` aman di DB dan ubah status menjadi `FAILED`.

**Acceptance Criteria:**
* [ ] Celery worker berhasil mengeksekusi simulasi untuk seluruh skenario `S0`–`S7` dan menghasilkan file hasil lengkap.
* [ ] Parameter efektif yang benar-benar dipakai model (termasuk aturan `rain_mode` untuk `S4`–`S7`) tersimpan di `effective_params_json`.
* [ ] Timestamp pada payload `TripsLayer` menggunakan angka relatif `0..N` (bukan Unix epoch) dan daftar hari tidak memiliki duplikasi.
* [ ] Jika terjadi exception atau timeout di dalam model, status job di DB berubah menjadi `FAILED` dengan pesan error terkendali tanpa mematikan worker.

**Dependencies:**
BE-01, BE-02, ketersediaan antarmuka publik package `simulation/`.

**Catatan Teknis:**
Pastikan worker tidak memuat ulang graf jaringan jalan/sungai dari nol jika sudah ada *precomputed graph* per `region_id` di disk/storage. Tangani kasus wilayah tanpa segmen sungai secara eksplisit agar peringatan `"Tidak ada segmen sungai aliran"` dicatat sebagai metadata/warning, bukan crash.

**Out of Scope:**
Modifikasi rumus inti fisika/perilaku agen di dalam folder `simulation/` dan pembuatan endpoint HTTP (`BE-07`).

---

### [BE-07] Bangun API Pengajuan Simulasi, Polling Status Job, dan Pengambilan Hasil Simulasi v2.3

**Kategori:** API Development
**Modul:** Simulation API
**Prioritas:** Critical
**Estimasi:** 5 Story Points (~2–3 hari)

**Deskripsi Pekerjaan:**
Menyediakan 3 endpoint REST untuk siklus hidup simulasi asinkron: pengajuan job simulasi baru dengan validasi parameter v2.3 yang ketat, pemantauan status/progres job, dan pengambilan hasil lengkap (KPI v2.3, data harian, status TPS, dan frame animasi).

**Tujuan Pekerjaan:**
Menjadi jembatan komunikasi resmi antara form konfigurasi simulasi (`FE-09`) & pemutar animasi (`FE-07`, `FE-08`) di frontend dengan Celery worker (`BE-06`).

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat umpan balik instan saat mengajukan simulasi, progres yang transparan, serta hasil metrik v2.3 dan animasi yang akurat.
* **Bagi frontend developer:** Mendapat kontrak API yang deterministik untuk polling status dan rendering hasil.
* **Bagi keamanan & integritas sistem:** Memastikan validasi rentang parameter dilakukan di server (tidak hanya mengandalkan validasi frontend).

**Ruang Lingkup Pekerjaan (Scope):**
* Pydantic schema validasi `SimulationRequest` (`region_id`, `scenario_id` in `S0`–`S7`, rentang nilai valid untuk `proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `rain_mode`, `days`, dan bobot).
* Endpoint `POST /api/v1/simulations` (menciptakan record `simulation_jobs` -> enqueue `run_simulation_task` -> return `202 Accepted` + `task_id`).
* Endpoint `GET /api/v1/simulations/{task_id}/status`.
* Endpoint `GET /api/v1/simulations/{task_id}/result` (mendukung filter opsional mis. `include_frames=true|false` agar panel analitik bisa mengambil ringkasan tanpa payload animasi jika diperlukan).

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `POST` / `GET` / `GET` |
| Endpoint | 1. `/api/v1/simulations` <br> 2. `/api/v1/simulations/{task_id}/status` <br> 3. `/api/v1/simulations/{task_id}/result` |
| Authentication | Not Required |
| Authorization | Public (dilindungi rate limit di `BE-11`) |
| Request | 1. Body JSON: `{ "region_id", "scenario_id", "params": { ... } }` <br> 2. Path: `task_id` (UUID) <br> 3. Path: `task_id` (UUID); Query: `include_frames` (bool, default `true`) |
| Response | 1. `202 Accepted`: `{ "task_id", "status": "QUEUED", "region_id", "scenario_id" }` <br> 2. `200 OK`: `{ "task_id", "status", "progress", "error_message", "updated_at" }` <br> 3. `200 OK`: `{ "task_id", "region_id", "scenario_id", "effective_params", "summary", "daily", "tps_daily", "animation_frames" }` |
| Error Response | `404 Not Found` (`region_id` atau `task_id` tidak ada), `409 Conflict` (meminta `/result` saat status belum `SUCCESS`), `422 Unprocessable Entity` (parameter di luar batas) |

**Database Changes:**
Insert pada `simulation_jobs` (oleh `POST`) dan pembacaan pada `GET`.

**Business Logic:**
1. `POST`: Validasi `region_id` ada di tabel `regions` dan seluruh parameter valid -> buat record `simulation_jobs` berstatus `QUEUED` -> kirim task ke Celery -> kembalikan `202`.
2. `GET /status`: Cari `task_id` di DB -> kembalikan status dan progres terbaru.
3. `GET /result`: Cek status job; jika belum `SUCCESS` kembalikan `409 Conflict` (atau `500`/`422` info gagal jika `FAILED`); jika `SUCCESS`, baca file hasil dari `result_path` dan kembalikan respons terstruktur.

**Acceptance Criteria:**
* [ ] Pengajuan parameter valid mengembalikan `202 Accepted` dengan `task_id` UUID dan langsung memicu eksekusi worker.
* [ ] Pengajuan parameter di luar rentang atau `scenario_id` tidak valid (mis. `S9`) ditolak dengan `422`.
* [ ] Meminta `/result` sebelum job selesai mengembalikan `409 Conflict` dengan status terkini.
* [ ] Respons `/result` menyertakan seluruh metrik v2.3 (`total_direct_river_waste_kg`, `total_indirect_washoff_kg`, `total_drain_disposed_kg`, `total_trash_rack_captured_kg`, `max_mass_balance_error_kg`, dll.) serta `effective_params`.

**Dependencies:**
BE-02, BE-06.

**Catatan Teknis:**
Gunakan kompresi `GZipMiddleware` di FastAPI karena payload `animation_frames` untuk 30 hari bisa berukuran beberapa ratus KB hingga beberapa MB.

**Out of Scope:**
Implementasi UI form (`FE-09`) dan polling client (`FE-10`).

---

### [BE-08] Bangun API Perbandingan Antar-Skenario (`S0`–`S7`) dan Antar-Wilayah

**Kategori:** API Development
**Modul:** Comparison
**Prioritas:** Medium
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Membuat endpoint agregasi perbandingan yang menerima daftar skenario untuk satu wilayah atau daftar beberapa wilayah untuk satu skenario, lalu mengembalikan metrik terstandar, `model_version`, tren harian, serta perhitungan delta relatif terhadap baseline (`S0`).

**Tujuan Pekerjaan:**
Menyediakan data siap tampil bagi halaman perbandingan (`FE-11`) dalam satu panggilan API yang konsisten tanpa memaksa frontend melakukan banyak perhitungan agregasi dan normalisasi nama kolom.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Dapat langsung melihat perbandingan persentase penurunan sampah ke sungai antar-skenario maupun antar-kelurahan secara akurat.
* **Bagi frontend developer:** Mengurangi kompleksitas logic di klien dan memastikan perhitungan delta terhadap `S0` seragam.
* **Bagi sistem:** Meminimalkan jumlah round-trip HTTP dari halaman perbandingan.

**Ruang Lingkup Pekerjaan (Scope):**
* Endpoint `POST /api/v1/comparisons` (atau `GET` dengan query parameter array) mendukung dua mode: `mode="scenarios"` (1 `region_id`, 2–8 `scenario_ids`) dan `mode="regions"` (2–4 `region_ids`, 1 `scenario_id`).
* Perhitungan otomatis delta (%) terhadap `S0` saat `S0` termasuk dalam perbandingan.
* Penyertaan metadata `model_version` dan nama lengkap wilayah (`Kelurahan, Kecamatan`) agar wilayah bernama sama tidak tertukar.

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `POST` |
| Endpoint | `/api/v1/comparisons` |
| Authentication | Not Required |
| Authorization | Public |
| Request | Body JSON: `{ "mode": "scenarios"\|"regions", "region_ids": [...], "scenario_ids": [...] }` |
| Response | `200 OK`: `{ "mode", "baseline_reference": "S0"\|null, "items": [{ "region_id", "region_label", "scenario_id", "model_version", "available": bool, "summary": {...}, "delta_vs_baseline": {...}, "daily": [...] }] }` |
| Error Response | `422 Unprocessable Entity` (jumlah item < 2 atau melebihi batas, skenario tidak valid) |

**Database Changes:**
Tidak ada (membaca `regions` dan `region_baselines`).

**Business Logic:**
1. Validasi jumlah `region_ids` dan `scenario_ids` sesuai mode.
2. Ambil seluruh baris `region_baselines` yang cocok dalam satu query batch (`WHERE (region_id, scenario_id) IN ...`).
3. Jika ada kombinasi yang belum memiliki baseline, tandai `available: false` (jangan gagalkan seluruh respons).
4. Hitung `delta_vs_baseline` untuk metrik utama bila data referensi `S0` tersedia dan tidak nol.
5. Kembalikan respons terurut.

**Acceptance Criteria:**
* [ ] Mode `scenarios` mengembalikan data lengkap hingga 8 skenario (`S0`–`S7`) dalam satu request.
* [ ] Mode `regions` membedakan kelurahan bernama sama menggunakan `region_id` dan `region_label` lengkap.
* [ ] Setiap item menyertakan `model_version` dan perhitungan delta yang aman dari pembagian nol (*division by zero*).
* [ ] Jika 1 dari 3 item tidak memiliki data baseline, 2 item lain tetap dikembalikan dengan status `available: true` dan 1 item bertanda `available: false`.

**Dependencies:**
BE-05, BE-07.

**Catatan Teknis:**
Gunakan satu query SQL `IN` daripada loop query per item (menghindari masalah *N+1 query*).

**Out of Scope:**
Ekspor tabel perbandingan ke Excel/CSV dan implementasi grafik UI (`FE-11`).

---

### [BE-09] Refactor & Integrasikan Layanan Ekspor GIS (GeoJSON) untuk Skenario `S0`–`S7`

**Kategori:** File & Media Management
**Modul:** GIS Export
**Prioritas:** High
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Memperbaiki batasan `VALID_SCENARIOS` (dari `S0`–`S3` menjadi `S0`–`S7` dengan `ACTIVE_RECOMMENDED_SCENARIOS = {"S1", "S3"}`) serta membangun service dan endpoint unduhan layer GIS berformat GeoJSON (per layer atau bundel ZIP) untuk wilayah dan skenario aktif (baik baseline maupun hasil simulasi live `task_id`).

**Tujuan Pekerjaan:**
Menyelesaikan bug kritis ekspor skenario `S4`–`S7` yang ditemukan pada kode lama (`src/export/gis_exporter.py`) sekaligus menyediakan layanan unduhan GIS yang aman dan terstandar untuk frontend (`FE-12`).

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Dapat mengunduh seluruh layer hasil analisis (`S0`–`S7`) dalam format GeoJSON standar untuk dibuka di QGIS/ArcGIS.
* **Bagi frontend developer:** Mendapat daftar layer tersedia (beserta jumlah fitur) dan URL unduhan langsung yang bersih.
* **Bagi sistem:** Memastikan sanitasi geometri dan penamaan file aman serta konsisten.

**Ruang Lingkup Pekerjaan (Scope):**
* Perbaikan `VALID_SCENARIOS = ("S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7")` dan sanitasi CRS (`EPSG:4326`) pada modul ekspor GIS.
* Endpoint `GET /api/v1/exports/geojson/layers` (melihat daftar layer tersedia + jumlah fitur untuk `region_id` & `scenario_id` / `task_id`).
* Endpoint `GET /api/v1/exports/geojson/download` (mengunduh 1 layer GeoJSON atau `layer=all` sebagai ZIP) dengan header `Content-Disposition: attachment; filename=...`.

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `GET` |
| Endpoint | 1. `/api/v1/exports/geojson/layers` <br> 2. `/api/v1/exports/geojson/download` |
| Authentication | Not Required |
| Authorization | Public |
| Request | Query: `region_id`, `scenario_id` (`S0`–`S7`), `task_id` (optional), `layer` (`boundary`\|`rivers`\|`bottleneck`\|`risk`\|`recommended_tps`\|`isochrones`\|`all`) |
| Response | 1. `200 OK`: `{ "layers": [{ "key", "label", "feature_count", "available" }] }` <br> 2. `200 OK`: stream `application/geo+json` atau `application/zip` |
| Error Response | `404 Not Found` (wilayah/layer tidak ada), `422 Unprocessable Entity` (skenario di luar `S0`–`S7`) |

**Database Changes:**
Tidak ada (membaca PostGIS dan/atau hasil `simulation_jobs`).

**Business Logic:**
1. Validasi `region_id`, `scenario_id` (`S0`–`S7`), dan `layer`.
2. Ambil fitur spasial dari PostGIS (atau hasil simulasi jika `task_id` diberikan).
3. Untuk `recommended_tps` pada `S4`–`S7`, kembalikan `FeatureCollection` kosong yang valid (bukan error).
4. Pastikan proyeksi `EPSG:4326`, sanitasi properti non-JSON (mis. `NaN`/`Timestamp`), lalu stream sebagai response file.

**Acceptance Criteria:**
* [ ] Ekspor GeoJSON berjalan sukses untuk seluruh skenario `S0`–`S7`, sementara `S9` ditolak dengan `422`.
* [ ] File GeoJSON yang diunduh valid dibuka di QGIS/validator GeoJSON tanpa nilai `NaN`/`Infinity`.
* [ ] Penamaan file unduhan tersanitasi (hanya alfanumerik, `-`, `_`) dan menyertakan nama wilayah + skenario.
* [ ] Skenario `S4`–`S7` dengan 0 TPS rekomendasi tidak memicu `ValueError` maupun `500 Internal Server Error`.

**Dependencies:**
BE-02, BE-07.

**Catatan Teknis:**
Gunakan `StreamingResponse` FastAPI agar pengunduhan file ZIP/GeoJSON besar tidak menahan seluruh buffer di RAM secara berlebihan.

**Out of Scope:**
Rendering peta gambar PNG/PDF (`BE-10`) dan UI tombol ekspor (`FE-12`).

---

### [BE-10] Bangun Layanan & API Generator Peta Layout Kartografi Cetak (PNG 300 DPI / PDF)

**Kategori:** File & Media Management
**Modul:** Map Layout Export
**Prioritas:** High
**Estimasi:** 8 Story Points (~3–4 hari)

**Deskripsi Pekerjaan:**
Membangun modul rendering peta kartografi (`map_layout.py`) yang dijalankan melalui Celery worker serta endpoint API dua langkah (*generate* lalu *download*) untuk menghasilkan peta publikasi landscape beresolusi tinggi (**PNG 300 DPI** dan **PDF**) lengkap dengan frame graticule 4 sisi, inset citra satelit + kotak merah locator, scale bar terkalibrasi, panah utara, judul/metadata, dan legenda multi-kolom.

**Tujuan Pekerjaan:**
Menyediakan hasil unduhan peta siap masuk laporan/jurnal (mengacu desain referensi `Capture.jpg`) secara asinkron agar proses render 300 DPI dan pengunduhan tile basemap tidak memblokir API utama.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mendapat peta cetak profesional siap presentasi/publikasi hanya dengan satu klik generate.
* **Bagi frontend developer:** Mendapat alur job asinkron yang seragam dengan simulasi (`FE-12`) serta info warning bila terjadi fallback offline.
* **Bagi sistem:** Menjamin keandalan render meskipun akses internet ke server tile basemap sedang terputus.

**Ruang Lingkup Pekerjaan (Scope):**
* Modul `map_layout.py` (`geopandas` + `matplotlib` + `pyproj` + `contextily`):
  * Reproyeksi layer ke `EPSG:3857` (untuk basemap) sambil menghitung label graticule 4 sisi dari `EPSG:4326`.
  * Auto-bbox kotak merah inset dari klaster hotspot tertinggi / TPS rekomendasi (fallback ke pusat wilayah bila kosong).
  * Scale bar satuan m/km dengan koreksi distorsi lintang `EPSG:3857` (atau jarak geodesik/UTM lokal), panah utara, dan legenda multi-kolom adaptif (hanya menampilkan layer yang ada).
  * `try/except` pada unduhan tile `contextily` dengan fallback latar polos/grid abu-abu muda + catatan warning `"basemap_offline_fallback"`.
* Celery task `generate_map_layout_task(export_id)` yang menyimpan file ke storage dan memperbarui `export_jobs` (`expires_at = now + 24h`).
* Endpoint:
  * `POST /api/v1/exports/map-layout` (mengajukan job -> `202 Accepted` + `export_id`).
  * `GET /api/v1/exports/{export_id}/status`.
  * `GET /api/v1/exports/{export_id}/download` (mengunduh file PNG/PDF).

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `POST` / `GET` / `GET` |
| Endpoint | 1. `/api/v1/exports/map-layout` <br> 2. `/api/v1/exports/{export_id}/status` <br> 3. `/api/v1/exports/{export_id}/download` |
| Authentication | Not Required |
| Authorization | Public (dilindungi rate limit di `BE-11`) |
| Request | 1. Body JSON: `{ "region_id", "scenario_id", "task_id"?, "format": "png"\|"pdf", "include_inset": bool, "inset_mode": "auto"\|"full", "custom_title"? }` <br> 2–3. Path: `export_id` (UUID) |
| Response | 1. `202 Accepted`: `{ "export_id", "status": "QUEUED" }` <br> 2. `200 OK`: `{ "export_id", "status", "file_size_bytes", "warnings": [...], "download_url" }` <br> 3. `200 OK`: binary `image/png` atau `application/pdf` |
| Error Response | `404 Not Found` (`export_id` tidak ada atau file sudah kedaluwarsa), `409 Conflict` (belum selesai), `422` (opsi tidak valid) |

**Database Changes:**
Insert/Update pada tabel `export_jobs`.

**Business Logic:**
1. API memvalidasi opsi format (`png`/`pdf`), `scenario_id` (`S0`–`S7`), dan panjang `custom_title`, lalu membuat record `export_jobs` dan mengirim task ke Celery.
2. Worker memuat layer spasial wilayah/simulasi, memanggil `map_layout.py`, merender PNG 300 DPI atau PDF, dan menyimpannya ke storage dengan nama berbasis UUID.
3. Status `export_jobs` diperbarui ke `SUCCESS` beserta `warnings` (bila basemap offline atau 0 TPS rekomendasi).
4. Endpoint `/download` memverifikasi `export_id` valid & belum kedaluwarsa, lalu mengirim file dengan `Content-Disposition` aman.

**Acceptance Criteria:**
* [ ] Output PNG (300 DPI) dan PDF berhasil dibuat untuk seluruh skenario `S0`–`S7` (termasuk `S4`–`S7` tanpa TPS rekomendasi).
* [ ] Saat koneksi tile basemap dimatikan/gagal, render tetap berhasil dengan latar fallback abu-abu muda dan mengembalikan warning di `/status`.
* [ ] Akurasi scale bar terverifikasi terhadap jarak geodesik/UTM lokal (tidak memakai jarak mentah `EPSG:3857`).
* [ ] Meminta `/download` pada `export_id` yang kedaluwarsa atau belum selesai mengembalikan `404`/`409` yang sesuai.

**Dependencies:**
BE-06, BE-09.

**Catatan Teknis:**
Gunakan backend Matplotlib non-interaktif (`matplotlib.use("Agg")`) di worker dan selalu panggil `plt.close(fig)` di blok `finally` untuk mencegah kebocoran memori RAM pada worker.

**Out of Scope:**
Antarmuka pemilihan opsi dan tombol download di frontend (`FE-12`).

---

### [BE-11] Implementasikan Keamanan API (CORS, Rate Limiting, Input Sanitization, dan Proteksi Unduhan)

**Kategori:** Security & Data Protection
**Modul:** Security
**Prioritas:** High
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Menerapkan lapisan pengamanan pada seluruh endpoint backend meliputi konfigurasi CORS ketat berbasis environment, *rate limiting* berbasis Redis (khususnya pada endpoint berat seperti `POST /simulations` dan `POST /exports/map-layout`), sanitasi input teks/nama file, dan proteksi *path traversal* pada endpoint unduhan file.

**Tujuan Pekerjaan:**
Melindungi server dari penyalahgunaan sumber daya (spam job simulasi/render 300 DPI), mencegah kebocoran file sistem, dan memenuhi standar keamanan dasar aplikasi web produksi.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Layanan tetap responsif dan tidak tumbang akibat lonjakan permintaan abnormal dari satu klien.
* **Bagi administrator/pengelola:** Mengendalikan beban CPU/RAM worker dan membatasi akses lintas-domain hanya untuk frontend resmi.
* **Bagi keamanan sistem:** Menutup celah umum OWASP (Injection, Path Traversal, Unrestricted Resource Consumption).

**Ruang Lingkup Pekerjaan (Scope):**
* Konfigurasi `CORSMiddleware` dengan daftar origin eksplisit dari `ALLOWED_ORIGINS` (bukan wildcard `*` di production).
* Integrasi rate limiter berbasis Redis (mis. `slowapi` atau middleware kustom):
  * Endpoint pencarian/baca (`GET`): batas longgar (mis. 120 req/menit/IP).
  * Endpoint berat (`POST /simulations`, `POST /exports/map-layout`): batas ketat (mis. 10 req/menit/IP) dengan respons `429 Too Many Requests` + header `Retry-After`.
* Proteksi endpoint `/download`: verifikasi bahwa `Path(file_path).resolve()` selalu berada di dalam `EXPORT_STORAGE_DIR.resolve()` sebelum membaca file.
* Sanitasi `custom_title` dan parameter teks dari karakter kontrol berbahaya; penambahan security headers dasar (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`).

**Spesifikasi API:**
Berlaku lintas seluruh endpoint `/api/v1/*`. Error tambahan: `429 Too Many Requests` dengan format JSON error standar.

**Database Changes:**
Tidak ada.

**Business Logic:**
1. Request melewati middleware CORS dan security headers.
2. Rate limiter mengecek kuota IP di Redis; jika melebihi batas, langsung tolak dengan `429`.
3. Pada unduhan file, resolve path absolut dan tolak dengan `403`/`404` bila berada di luar direktori storage yang diizinkan.

**Acceptance Criteria:**
* [ ] Request melebihi kuota pada `POST /api/v1/simulations` mengembalikan `429 Too Many Requests` beserta header `Retry-After`.
* [ ] Origin yang tidak terdaftar pada `ALLOWED_ORIGINS` ditolak oleh kebijakan CORS.
* [ ] Uji coba *path traversal* pada fungsi baca file storage selalu ditolak.
* [ ] Seluruh respons API menyertakan `X-Content-Type-Options: nosniff`.

**Dependencies:**
BE-05, BE-07, BE-09, BE-10.

**Catatan Teknis:**
Pastikan rate limiter membaca IP klien dengan benar di balik reverse proxy (`X-Forwarded-For` hanya dari proxy tepercaya) dan dapat dinonaktifkan/dikonfigurasi lewat env saat menjalankan test suite.

**Out of Scope:**
Implementasi autentikasi user/JWT/OAuth (tidak masuk kebutuhan rilis saat ini) dan konfigurasi WAF tingkat cloud/jaringan.

---

### [BE-12] Implementasikan Caching Redis, Optimasi Query PostGIS, dan Cleanup File Sementara

**Kategori:** Performance & Optimization
**Modul:** Performance
**Prioritas:** Medium
**Estimasi:** 5 Story Points (~2 hari)

**Deskripsi Pekerjaan:**
Menambahkan lapisan caching Redis untuk endpoint baca yang sering diakses (pencarian wilayah dan baseline skenario), mengoptimalkan *connection pooling* SQLAlchemy ke PostGIS, serta membuat *scheduled task* (Celery Beat) untuk membersihkan file ekspor dan hasil simulasi sementara yang telah kedaluwarsa.

**Tujuan Pekerjaan:**
Menjaga latensi API tetap rendah saat banyak pengguna mengeksplorasi wilayah yang sama serta mencegah kapasitas disk server penuh akibat akumulasi file PNG/PDF/JSON hasil job lama.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Pemuatan ulang wilayah dan pencarian yang sering dilakukan terasa instan.
* **Bagi administrator/pengelola:** Pemakaian disk storage dan beban CPU database tetap terkendali otomatis tanpa pembersihan manual.
* **Bagi sistem:** Meningkatkan kapasitas *concurrent requests* tanpa harus langsung menaikkan spesifikasi server.

**Ruang Lingkup Pekerjaan (Scope):**
* Caching Redis dengan TTL terukur:
  * Hasil `GET /api/v1/regions/search` (TTL mis. 10 menit, key ternormalisasi).
  * Hasil `GET /api/v1/regions/{region_id}/baseline` (TTL mis. 30 menit).
  * Strategi invalidasi cache saat ETL data wilayah dijalankan ulang.
* Penyetelan SQLAlchemy connection pool (`pool_size`, `max_overflow`, `pool_pre_ping=True`) agar tahan terhadap koneksi DB idle yang terputus.
* Penambahan Celery Beat task harian (`cleanup_expired_artifacts`) yang menghapus file di disk dan menandai/menghapus record `export_jobs` / `simulation_jobs` yang melewati `expires_at`.

**Spesifikasi API:**
Tidak ada perubahan kontrak API (opsional header debug `X-Cache: HIT|MISS` pada mode non-production).

**Database Changes:**
Tidak ada perubahan skema (opsional indeks pada `export_jobs(expires_at)` jika belum ada).

**Business Logic:**
1. Pada endpoint ter-cache, cek Redis terlebih dahulu; jika *hit*, langsung kembalikan JSON; jika *miss*, query PostGIS lalu simpan ke Redis dengan TTL.
2. Jika Redis sementara tidak tersedia, lakukan *graceful fallback* langsung ke PostGIS tanpa menyebabkan error `500`.
3. Celery Beat berjalan terjadwal setiap hari (mis. pukul 02.00 WIB) untuk menyapu file kedaluwarsa dan mencatat jumlah file/byte yang dibebaskan ke log.

**Acceptance Criteria:**
* [ ] Pemanggilan kedua untuk query `/regions/search` dan `/baseline` yang sama dilayani dari Redis dengan penurunan latensi terukur.
* [ ] Mematikan sementara koneksi Redis pada endpoint baca tidak membuat API crash (tetap melayani dari PostGIS).
* [ ] Task `cleanup_expired_artifacts` berhasil menghapus file ekspor yang sudah melewati `expires_at` tanpa menyentuh file yang masih aktif.

**Dependencies:**
BE-05, BE-07, BE-10.

**Catatan Teknis:**
Gunakan prefix key Redis yang jelas (mis. `cache:v1:search:{hash}`) agar mudah di-flush selektif tanpa mengganggu antrean broker Celery (atau pisahkan Redis DB index: DB 0 untuk Celery broker, DB 1 untuk cache).

**Out of Scope:**
Optimasi bundle frontend (`FE-14`) dan *auto-scaling* klaster Kubernetes.

---

### [BE-13] Bangun Suite Pengujian Otomatis (Unit, Integration, API, dan Regresi `S0`–`S7`)

**Kategori:** Testing & Quality Assurance
**Modul:** QA & Testing
**Prioritas:** High
**Estimasi:** 5 Story Points (~2–3 hari)

**Deskripsi Pekerjaan:**
Menyusun rangkaian pengujian otomatis menggunakan `pytest` yang mencakup unit test service/validasi, integration test database PostGIS, API contract test (`TestClient`/`httpx`), serta pengujian regresi khusus untuk skenario `S0`–`S7`, fallback offline peta cetak, dan penanganan error.

**Tujuan Pekerjaan:**
Menjamin seluruh kontrak API, aturan bisnis, dan integritas data berjalan sesuai spesifikasi serta mencegah terulangnya bug regresi (seperti penolakan `S4`–`S7` atau konflik `rain_mode`) saat kode berkembang.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Mengurangi risiko bug fungsional dan crash saat menggunakan fitur simulasi maupun ekspor.
* **Bagi frontend developer:** Memberi jaminan bahwa struktur respons API tidak berubah diam-diam.
* **Bagi tim backend:** Memungkinkan *refactoring* dengan percaya diri karena setiap perubahan diverifikasi otomatis.

**Ruang Lingkup Pekerjaan (Scope):**
* Fixture `pytest` untuk database PostGIS test terisolasi, mock Celery eager mode (`task_always_eager=True`), dan data seed minimal 2 kelurahan.
* **API & Validation Tests:**
  * Pencarian wilayah (exact, partial, typo, query < 2 char, hasil kosong).
  * Baseline & perbandingan (`S0`–`S7`, penolakan `S9`, nama kelurahan duplikat di kecamatan berbeda).
  * Siklus simulasi (`POST 202` -> `/status` -> `/result 200`, `409` saat belum selesai, `422` parameter invalid).
  * Ekspor GeoJSON (`S0`–`S7`, validasi JSON tanpa `NaN`, 0 TPS rekomendasi pada `S4`–`S7`).
  * Ekspor peta layout PNG/PDF (mock basemap offline -> tetap sukses + ada `warnings`).
* **Security & Error Tests:** Rate limiting (`429`), path traversal ditolak, format JSON error standar konsisten.

**Spesifikasi API:**
Memverifikasi seluruh spesifikasi API dari `BE-01`, `BE-05`, `BE-07`, `BE-08`, `BE-09`, `BE-10`, dan `BE-11`.

**Database Changes:**
Menggunakan database test terpisah (tidak menyentuh data development/production).

**Business Logic:**
1. Test suite menjalankan migrasi Alembic pada DB test dan mengisi fixture wilayah pilot.
2. Menjalankan seluruh kasus uji positif, negatif, dan edge case.
3. Membersihkan transaksi/storage sementara setelah suite selesai.

**Acceptance Criteria:**
* [ ] `pytest` berjalan penuh dan seluruh test lulus dengan cakupan (*coverage*) minimal 80% pada layer `api/`, `services/`, dan `schemas/`.
* [ ] Pengujian regresi secara eksplisit memverifikasi seluruh skenario `S0`–`S7` sukses dan `S9` ditolak pada baseline, simulasi, perbandingan, GeoJSON, dan peta layout.
* [ ] Test ekspor peta cetak berjalan cepat dan deterministik tanpa membutuhkan koneksi internet (basemap di-mock).

**Dependencies:**
BE-05, BE-07, BE-08, BE-09, BE-10, BE-11.

**Catatan Teknis:**
Pisahkan marker `@pytest.mark.unit` dan `@pytest.mark.integration` agar developer dapat menjalankan unit test dalam hitungan detik sebelum commit, dan menjalankan integration test penuh di CI.

**Out of Scope:**
Pengujian E2E browser Playwright (`FE-15`) dan pengujian *load testing* skala besar.

---

### [BE-14] Siapkan Konfigurasi Production, Health Check, Monitoring Logging, dan CI/CD Readiness

**Kategori:** Deployment & Infrastructure
**Modul:** Deployment
**Prioritas:** Medium
**Estimasi:** 3 Story Points (~1–2 hari)

**Deskripsi Pekerjaan:**
Menyiapkan Dockerfile multi-stage siap produksi untuk FastAPI dan Celery Worker, memperluas endpoint health check (*readiness* memeriksa PostGIS, Redis, dan disk storage), menyiapkan template konfigurasi reverse proxy/HTTPS, serta workflow CI (GitHub Actions) untuk lint, type-check, dan `pytest`.

**Tujuan Pekerjaan:**
Memastikan aplikasi backend siap dijalankan secara andal di lingkungan staging/production dengan visibilitas kesehatan layanan yang jelas.

**Kegunaan / Manfaat:**
* **Bagi pengguna aplikasi:** Ketersediaan layanan (*uptime*) lebih terjaga dan pembaruan rilis berjalan mulus.
* **Bagi administrator/pengelola:** Mudah memantau status DB/Redis/Worker lewat endpoint readiness dan log terstruktur.
* **Bagi tim pengembang:** Setiap Pull Request otomatis diuji oleh CI sebelum di-merge.

**Ruang Lingkup Pekerjaan (Scope):**
* `Dockerfile` produksi (non-root user, multi-stage build, `gunicorn` + `uvicorn.workers.UvicornWorker` untuk FastAPI).
* Perluasan `GET /api/v1/health/ready` yang mengecek konektivitas PostGIS (`SELECT 1`), Redis (`PING`), dan ketersediaan direktori storage; mengembalikan `503` bila salah satu gagal.
* Konfigurasi `docker-compose.prod.yml` (FastAPI, Celery Worker, Celery Beat, PostGIS, Redis, Martin, TiTiler) + panduan backup `pg_dump` berkala.
* Workflow CI `.github/workflows/backend-ci.yml` menjalankan linter, Alembic check, dan `pytest`.

**Spesifikasi API:**
| Elemen | Detail |
|---|---|
| Method | `GET` |
| Endpoint | `/api/v1/health/ready` |
| Authentication | Not Required |
| Authorization | Public / Internal Monitoring |
| Request | Tidak ada |
| Response | `200 OK`: `{ "status": "ready", "checks": { "postgres": "ok", "redis": "ok", "storage": "ok" } }` |
| Error Response | `503 Service Unavailable`: `{ "status": "degraded", "checks": { ... } }` |

**Database Changes:**
Tidak ada.

**Business Logic:**
1. Endpoint `/health/ready` menjalankan pengecekan ringan ke PostGIS, Redis, dan writability folder storage dengan timeout singkat (mis. 2 detik).
2. Jika semua sehat -> `200 OK`; jika ada yang gagal -> `503 Service Unavailable` dengan rincian komponen yang bermasalah.

**Acceptance Criteria:**
* [ ] Image Docker produksi berhasil di-build dan berjalan sebagai non-root user.
* [ ] `/api/v1/health/ready` mengembalikan `200 OK` saat semua layanan aktif dan `503` saat Redis atau PostGIS dimatikan.
* [ ] Pipeline CI berjalan otomatis pada Pull Request dan memblokir merge bila lint atau `pytest` gagal.
* [ ] Dokumentasi deployment dan prosedur backup/restore database tersedia di `backend/docs/deployment.md`.

**Dependencies:**
BE-01, BE-04, BE-11, BE-12, BE-13.

**Catatan Teknis:**
Jangan pernah menyertakan file `.env` berisi kredensial ke dalam image Docker atau repositori Git; seluruh secret disuntikkan via environment runtime.

**Out of Scope:**
Pengadaan server cloud/VPS, pembelian domain, dan manajemen infrastruktur tingkat organisasi.

---

## D. Urutan Pengerjaan & Pembagian Tim Backend

### 1. Fase Implementasi & Alasan Urutan

```text
Fase 1 (Foundation):         BE-01
                               │
Fase 2 (Database & ETL):     BE-02 ──► BE-03 ──► BE-04 (Tile Servers)
                               │         │
Fase 3 (Core API & Worker):    │         └──► BE-05 (Search & Baseline)
                               └──► BE-06 (Celery + simulation/) ──► BE-07 (Sim API)
                                                                       │
Fase 4 (Fitur Lanjutan):                                     ┌─────────┴─────────┐
                                                             ▼                   ▼
                                                          BE-08 (Compare)     BE-09 (GeoJSON) ──► BE-10 (Map Layout)
                                                             │                   │                   │
Fase 5 (Hardening & QA):                                     └─────────┬─────────┘───────────────────┘
                                                                       ▼
                                                            BE-11 (Security) & BE-12 (Perf) ──► BE-13 (QA) ──► BE-14 (Deploy)
```

* **Blocker Utama:**
  1. `BE-01` dan `BE-02` adalah *blocker* absolut bagi seluruh ticket lain karena menentukan struktur proyek dan skema PostGIS.
  2. `BE-03` (ETL SHP/DEMNAS) menjadi *blocker* bagi `BE-04` (Tile Server) dan `BE-05` (Search/Baseline) agar keduanya bisa diuji dengan data spasial nyata.
  3. `BE-06` (Celery Worker + integrasi `simulation/`) menjadi *blocker* bagi `BE-07` (Simulation API) dan `BE-10` (Map Layout worker).
* **Catatan Fase:** Fase *Authentication & Authorization* dilewati karena tidak ada kebutuhan login pada rilis ini.

### 2. Rekomendasi Pembagian Kerja Tim Backend

Total estimasi backlog: **69 Story Points** (~4 sprint untuk 1 developer, ~2–3 sprint untuk 2–3 developer dengan asumsi 1 sprint = 2 minggu).

#### Opsi A: Tim 2 Backend Developer
| Developer | Fokus Utama | Urutan Ticket | Total Beban |
| :--- | :--- | :--- | :--- |
| **BE Dev 1 (GIS, Data & Tile)** | Setup, Skema PostGIS, ETL SHP/DEMNAS, Martin/TiTiler, Search/Baseline, GeoJSON, Map Layout | `BE-01` -> `BE-02` -> `BE-03` -> `BE-04` -> `BE-05` -> `BE-09` -> `BE-10` | 39 SP |
| **BE Dev 2 (Worker, API & Platform)** | Celery + `simulation/`, Simulation API, Comparison, Security, Caching/Perf, QA Suite, Deployment | `BE-06` -> `BE-07` -> `BE-08` -> `BE-11` -> `BE-12` -> `BE-13` -> `BE-14` | 30 SP* |

*\*Catatan penyeimbangan: BE Dev 2 dapat membantu `BE-01`/`BE-02` di minggu pertama dan mengambil porsi test `BE-09`/`BE-10` di `BE-13` sehingga beban akhir seimbang (~34–35 SP).*

#### Opsi B: Tim 3 Backend Developer (Optimal untuk Paralelisasi)
| Developer | Fokus Utama | Urutan Ticket | Total Beban |
| :--- | :--- | :--- | :--- |
| **BE Dev 1 (GIS & Data Engineer)** | Skema PostGIS, ETL SHP/DEMNAS, Martin/TiTiler, Map Layout Kartografi | `BE-02` -> `BE-03` -> `BE-04` -> `BE-10` | 26 SP |
| **BE Dev 2 (Simulation & Core API)** | Project Setup, Celery + `simulation/`, Simulation API, GeoJSON Export | `BE-01` -> `BE-06` -> `BE-07` -> `BE-09` | 21 SP |
| **BE Dev 3 (API, Security, Perf & QA)** | Search/Baseline API, Comparison API, Security, Redis Cache/Cleanup, Testing & Deployment | `BE-05` -> `BE-08` -> `BE-11` -> `BE-12` -> `BE-13` -> `BE-14` | 22 SP |

---

## E. Kebutuhan Integrasi Frontend dan Backend

| Modul | Ticket Backend | Endpoint / Layanan | Kebutuhan Frontend | Status Kontrak API |
| :--- | :--- | :--- | :--- | :--- |
| **Tile Spasial & DEMNAS** | `BE-04` | `GET {MVT}/{layer}/{z}/{x}/{y}` & `GET {TITILER}/cog/tiles/...` | `FE-05` (Kanvas Peta WebGL & Layer Control), `FE-10` | **Perlu Disepakati Awal** (nama layer MVT & colormap DEMNAS) |
| **Pencarian Wilayah** | `BE-05` | `GET /api/v1/regions/search?q=&level=&limit=` | `FE-06` (Autocomplete & Auto-Zoom), `FE-10` | **Perlu Disepakati Awal** (struktur `bbox` & hierarki label) |
| **Baseline Wilayah** | `BE-05` | `GET /api/v1/regions/{region_id}/baseline?scenario=` | `FE-04`, `FE-05`, `FE-08`, `FE-10` | **Perlu Disepakati Awal** (skema `summary` v2.3 & `tps_list`) |
| **Simulasi Asinkron** | `BE-06`, `BE-07` | `POST /api/v1/simulations`, `GET .../status`, `GET .../result` | `FE-07` (Animasi `TripsLayer`), `FE-08` (KPI/TPS), `FE-09` (Form), `FE-10` | **Kritis — Wajib Disepakati Awal** (format `animation_frames` & `effective_params`) |
| **Perbandingan** | `BE-08` | `POST /api/v1/comparisons` | `FE-11` (Halaman Perbandingan Skenario & Wilayah) | **Perlu Disepakati** sebelum implementasi `FE-11` |
| **Ekspor GIS (GeoJSON)** | `BE-09` | `GET /api/v1/exports/geojson/layers`, `GET .../download` | `FE-12` (Modul Ekspor GIS) | **Perlu Disepakati** (daftar key layer & dukungan `S0`–`S7`) |
| **Ekspor Peta Cetak** | `BE-10` | `POST /api/v1/exports/map-layout`, `GET .../status`, `GET .../download` | `FE-12` (Generator Peta Layout PNG 300 DPI / PDF) | **Perlu Disepakati** (opsi inset & format array `warnings`) |
| **Health & Error Standar** | `BE-01`, `BE-11`, `BE-14` | `GET /api/v1/health`, format error JSON, `429 Retry-After` | `FE-04` (HTTP Client & Error Parser), `FE-10` | **Perlu Disepakati Awal** (struktur `{ error: { code, message } }`) |