# [FE-04] Siapkan State Management Global, Kontrak Tipe Data, dan Mock API Client

- **Kategori:** State Management
- **Prioritas:** Critical
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-01

## Deskripsi Pekerjaan
Merancang kontrak tipe data TypeScript untuk seluruh domain aplikasi, mengonfigurasi *store* global (wilayah aktif, skenario aktif, state timeline/animasi, visibilitas layer, status simulasi live), serta membangun lapisan HTTP client dan *Mock API adapter* agar seluruh fitur frontend dapat dikembangkan dan diuji sebelum backend siap.

## Tujuan Pekerjaan
Menjadi sumber kebenaran tunggal (*single source of truth*) bagi status aplikasi dan mencegah bug kebocoran state lintas wilayah/skenario (seperti hasil simulasi live sebelumnya yang tetap tampil saat wilayah atau skenario diganti).

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Data di peta, KPI, grafik, dan panel ekspor selalu sinkron dengan kelurahan dan skenario yang sedang dipilih—tidak pernah menampilkan angka dari wilayah lain.
- **Bagi administrator atau pengelola:** Mempercepat proses validasi tampilan dan alur aplikasi di tahap awal tanpa harus menunggu backend selesai 100%.
- **Bagi sistem atau pengembangan aplikasi:** Membuka jalur pengerjaan paralel antara tim frontend dan backend melalui kontrak tipe data yang eksplisit.

## Ruang Lingkup Pekerjaan (Scope)
- Kontrak tipe TypeScript (`src/types/`):
  - `RegionItem` (`id`, `kelurahan`, `kecamatan`, `kabupaten`, `bbox`, `centroid`, `areaKm2`).
  - `ScenarioId` (`"S0" | "S1" | "S2" | "S3" | "S4" | "S5" | "S6" | "S7"`).
  - `SimulationParamsV23` (`rain_mode`, `proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`, bobot).
  - `SimulationDailyFrame`, `SimulationSummaryV23`, `TpsDailyStatus`, `SimulationJobStatus`, `ExportJobResult`.
- Store global (mis. Zustand) dengan *action* terstruktur:
  - Pemilihan wilayah (`selectRegion`) wajib otomatis mereset `activeLiveSimulation`, mereset `currentDay` ke hari awal, dan membersihkan state ekspor sebelumnya.
  - Pemilihan skenario (`selectScenario`) wajib memvalidasi `S0`–`S7` dan memastikan data live dari skenario lama tidak bocor ke tampilan baru.
- Konfigurasi HTTP client (timeout, parsing error standar, dukungan `AbortSignal`) dan TanStack Query untuk caching data server.
- Mock data realistis (minimal 2 wilayah contoh dan skenario `S0`–`S7`, termasuk kondisi `recommended_tps_count = 0` untuk `S4`–`S7` dan multi-hari untuk animasi) yang aktif saat `VITE_USE_MOCK_API=true`.

## Acceptance Criteria
- [ ] Mengganti wilayah atau skenario di store secara otomatis menonaktifkan/mereset hasil simulasi live dan status ekspor yang tidak cocok dengan pasangan `(regionId, scenarioId)` aktif.
- [ ] Daftar hari unik dari dataset simulasi selalu terdeduplikasi dan terurut menaik di selector/store (mencegah bug duplikasi hari).
- [ ] Aplikasi dapat mengambil data wilayah, baseline, simulasi, dan status job dari Mock API saat `VITE_USE_MOCK_API=true`.
- [ ] Kontrak API sementara (endpoint, request, response) terdokumentasi di `frontend/docs/api-contract.md` sebagai acuan penyelarasan dengan tim backend.

## Catatan Teknis
Simpan state server (hasil pencarian, data baseline, hasil simulasi) di TanStack Query dengan `queryKey` yang menyertakan `regionId` dan `scenarioId`, sedangkan state UI/interaksi sinkron (seperti `currentDay`, `isPlaying`, `playbackSpeed`, `layerVisibility`, `selectedRegion`) di Zustand. Gunakan *selector* granular agar perubahan `currentDay` 60 kali per detik tidak memicu re-render komponen yang tidak membutuhkannya.

## Out of Scope
Implementasi endpoint backend aktual dan pemanggilan server produksi (integrasi aktual ada di `FE-10`).
