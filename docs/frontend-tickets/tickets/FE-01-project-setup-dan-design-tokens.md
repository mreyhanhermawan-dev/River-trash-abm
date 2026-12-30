# [FE-01] Inisialisasi Proyek Frontend, Arsitektur Folder, dan Design Tokens

- **Kategori:** Project Setup
- **Prioritas:** Critical
- **Estimasi:** 3 Story Points (~1–2 hari)
- **Dependencies:** Tidak ada

## Deskripsi Pekerjaan
Menyiapkan repositori dan struktur proyek frontend berbasis React, TypeScript, Vite, dan Tailwind CSS, mengonfigurasi routing dasar, ESLint/Prettier, variabel environment (`.env.example`) untuk URL API dan Tile Server, serta mendefinisikan *design tokens* termasuk palet warna tetap untuk skenario `S0`–`S7` dan status risiko.

## Tujuan Pekerjaan
Membangun fondasi teknis yang bersih, terstandar, dan terpisah dari folder backend maupun folder model simulasi agar seluruh tim frontend dapat bekerja serempak tanpa konflik konfigurasi.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Menjamin tampilan visual yang konsisten (misalnya warna tiap skenario `S0`–`S7` selalu sama di peta, grafik, dan legenda) serta waktu muat awal yang cepat.
- **Bagi administrator atau pengelola:** Mempermudah perpindahan konfigurasi antar-lingkungan (*development*, *staging*, *production*) cukup melalui variabel environment.
- **Bagi sistem atau pengembangan aplikasi:** Mengurangi utang teknis sejak awal, mempercepat *onboarding* developer, dan memastikan standar penulisan kode terjaga otomatis lewat linter dan type-checking.

## Ruang Lingkup Pekerjaan (Scope)
- Inisialisasi proyek Vite + React + TypeScript di direktori `frontend/`.
- Struktur folder berbasis fitur (`src/features/{map,search,timeline,simulation,analytics,comparison,export}`, `src/components/ui`, `src/services`, `src/stores`, `src/types`).
- Instalasi dependency inti: `maplibre-gl`, `@deck.gl/core`, `@deck.gl/layers`, `@deck.gl/geo-layers`, `@deck.gl/extensions`, `@deck.gl/mapbox` (atau `@deck.gl/maplibre`), `tailwindcss`, router, dan library chart.
- Definisi design tokens: tipografi, spacing, z-index layer peta/overlay, dan peta warna tetap untuk 8 skenario (`S0`–`S7`) sehingga tidak ada warna duplikat.
- Konfigurasi `.env.example` (`VITE_API_BASE_URL`, `VITE_MVT_TILE_URL`, `VITE_TITILER_URL`, `VITE_USE_MOCK_API`).

## Acceptance Criteria
- [ ] Proyek dapat dijalankan dengan perintah `npm run dev` dan di-build tanpa error TypeScript (`npm run build`).
- [ ] Linter (`npm run lint`) dan type-check (`npm run typecheck`) berjalan lancar tanpa error.
- [ ] Struktur folder modular dan file `.env.example` terdokumentasi di `frontend/README.md`.
- [ ] Palet warna unik untuk `S0`–`S7` serta token warna semantik (error, warning, success, info) tersedia terpusat dan siap dipakai lintas komponen.

## Catatan Teknis
Gunakan strict mode TypeScript (`"strict": true`) dan path alias `@/` di `tsconfig.json` & `vite.config.ts`. Siapkan z-index skala terukur (mis. map: 0, floating controls: 10, sidebar/drawer: 20, dropdown search: 30, modal/toast: 40–50) agar overlay peta tidak saling menutupi.

## Out of Scope
Implementasi halaman bisnis, pemanggilan API aktual, konfigurasi Docker backend, dan implementasi UI komponen kompleks.
