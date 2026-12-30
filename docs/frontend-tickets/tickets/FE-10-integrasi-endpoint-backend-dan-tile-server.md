# [FE-10] Integrasikan Seluruh Endpoint Backend (Wilayah, Tile MVT/COG, dan Job Simulasi)

- **Kategori:** API Integration
- **Prioritas:** Critical
- **Estimasi:** 5 Story Points (~2–3 hari; estimasi bergantung stabilitas dan ketersediaan endpoint backend)
- **Dependencies:** FE-04, FE-05, FE-06, FE-07, FE-09, serta ketersediaan endpoint backend (FastAPI, Martin/`pg_tileserv`, TiTiler)

## Deskripsi Pekerjaan
Menyambungkan seluruh lapisan layanan frontend dari Mock API ke endpoint backend aktual: FastAPI (pencarian kelurahan/kecamatan, baseline wilayah, eksekusi & polling simulasi asinkron, hasil frame harian), server Vector Tiles (Martin/`pg_tileserv` untuk layer SHP/PostGIS), serta server Raster Tiles (TiTiler untuk DEMNAS COG).

## Tujuan Pekerjaan
Mengubah aplikasi dari prototipe berbasis data tiruan menjadi aplikasi WebGIS produksi yang menyajikan data spasial dan hasil simulasi nyata dari backend.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Mendapatkan data kelurahan/kecamatan, elevasi DEMNAS, jaringan sungai, dan hasil simulasi yang nyata dan terbaru.
- **Bagi administrator atau pengelola:** Pembaruan data di database PostGIS/COG langsung tercermin di aplikasi tanpa perlu *re-deploy* frontend.
- **Bagi sistem atau pengembangan aplikasi:** Memastikan ketahanan komunikasi client-server (penanganan timeout, pembatalan request, format error, dan pemetaan skema data).

## Ruang Lingkup Pekerjaan (Scope)
- Implementasi adapter API produksi di `src/services/api/`:
  - `searchRegions(query, signal)` -> endpoint pencarian `pg_trgm`.
  - `getRegionBaseline(regionId, scenarioId, signal)` -> batas, summary baseline, TPS, dan URL/filter tile.
  - `submitSimulation(regionId, scenarioId, params)` -> menerima `task_id`.
  - `pollSimulationStatus(taskId, signal)` -> polling dengan interval terkontrol (mis. 1.5–3 detik, backoff ringan, berhenti saat selesai/gagal/unmount).
  - `getSimulationResult(taskId, signal)` -> mengambil summary v2.3, data harian, status TPS, dan payload animasi.
- Penyambungan URL dinamis untuk layer MVT (PostGIS) dan COG tiles (TiTiler DEMNAS) pada `FE-05` menggunakan variabel environment.
- Lapisan normalisasi/mapper respons (mis. menangani kompatibilitas nama kolom v2.3 seperti `river_waste_total_kg_mean` / `total_waste_to_river_kg`).
- Penanganan error jaringan (4xx, 5xx, timeout, offline) yang diterjemahkan ke pesan ramah bahasa Indonesia.

## Acceptance Criteria
- [ ] Dengan `VITE_USE_MOCK_API=false`, seluruh alur utama (cari wilayah -> muat peta MVT & DEMNAS -> jalankan simulasi -> putar animasi -> lihat KPI) berjalan memakai data aktual backend.
- [ ] Berpindah wilayah secara cepat membatalkan request sebelumnya (`AbortController`) tanpa menimbulkan error tak tertangani atau data tertukar.
- [ ] Polling job simulasi otomatis berhenti ketika status `SUCCESS`/`FAILED`, saat komponen unmount, atau saat batas timeout tercapai.
- [ ] Skenario `S4`–`S7` yang memiliki 0 TPS rekomendasi ditangani mulus tanpa error parsing.
- [ ] Mode `VITE_USE_MOCK_API=true` tetap berfungsi sebagai fallback untuk pengembangan lokal dan pengujian otomatis.

## Catatan Teknis
Pisahkan fungsi *data mapper* (DTO backend -> model domain frontend) di `src/services/mappers/` sehingga bila ada perubahan kecil nama field di backend, perubahan frontend cukup dilakukan di satu file. Pastikan CORS dan header caching tile telah diverifikasi bersama tim backend.

## Out of Scope
Pembuatan endpoint FastAPI, penyusunan pipeline ETL SHP/DEMNAS, dan konfigurasi server PostgreSQL/Redis.
