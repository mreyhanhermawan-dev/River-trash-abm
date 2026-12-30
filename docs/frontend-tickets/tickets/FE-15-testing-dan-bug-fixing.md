# [FE-15] Pengujian Unit, Integrasi, E2E Alur Utama, dan Perbaikan Bug Konsistensi UI

- **Kategori:** Testing & Bug Fixing
- **Prioritas:** High
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-10, FE-11, FE-12, FE-13, FE-14

## Deskripsi Pekerjaan
Menulis rangkaian pengujian otomatis (unit, integrasi komponen, dan End-to-End) untuk seluruh fitur kritis frontend serta melakukan *bug bash* lintas browser untuk memverifikasi konsistensi UI, skenario `S0`–`S7`, dan seluruh kondisi khusus (*loading*, *empty*, *error*, *validation*).

## Tujuan Pekerjaan
Mencegah regresi pada alur penting—seperti bug skenario `S4`–`S7`, duplikasi hari timeline, atau kebocoran state simulasi yang pernah terjadi pada prototipe lama—sebelum aplikasi dirilis ke pengguna.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Mendapat aplikasi yang stabil, minim bug visual, dan dapat diandalkan saat melakukan analisis maupun mengunduh peta laporan.
- **Bagi administrator atau pengelola:** Meningkatkan kepercayaan diri saat merilis pembaruan fitur berikutnya karena regresi otomatis terdeteksi di CI.
- **Bagi sistem atau pengembangan aplikasi:** Menyediakan jaring pengaman (*regression test suite*) untuk pengembangan jangka panjang.

## Ruang Lingkup Pekerjaan (Scope)
- **Unit & Component Tests (Vitest + React Testing Library):**
  - Store state management (`FE-04`): reset state saat ganti wilayah/skenario, deduplikasi hari timeline.
  - Validasi form parameter v2.3 & aturan `S0`–`S7` (`FE-09`).
  - `RegionSearchBar` (`FE-06`): debounce, navigasi keyboard, empty/error state.
  - `KpiCard` & formatter angka (`FE-03`, `FE-08`): ketahanan terhadap `null`/`NaN` dan data v2.3 parsial.
  - Reset state ekspor saat opsi berubah (`FE-12`).
- **E2E Tests (Playwright, berjalan dengan Mock API / staging):**
  - Alur 1: Cari kelurahan -> peta zoom -> pilih skenario `S0` dan `S5` -> putar animasi harian (Play/Pause/Scrubber) -> verifikasi angka KPI berubah.
  - Alur 2: Ubah parameter -> jalankan simulasi live -> verifikasi notifikasi sukses & update tampilan.
  - Alur 3: Buka `/compare` -> bandingkan `S0`, `S1`, `S5` -> cek grafik & tabel.
  - Alur 4: Buka `/export` -> generate peta cetak PNG 300 DPI untuk `S5` (0 TPS rekomendasi) -> pastikan tombol unduh muncul & tidak error.
- **Cross-browser QA & Bug Fixing:** Verifikasi di Chrome, Edge, dan Firefox (termasuk pemeriksaan kondisi jaringan lambat/gagal API).

## Acceptance Criteria
- [ ] Seluruh unit test dan component test lulus (`npm run test`) dan siap dijalankan di pipeline CI.
- [ ] Minimal 4 skenario E2E alur utama (termasuk cakupan skenario `S4`–`S7` dan kasus 0 TPS rekomendasi) lulus konsisten tanpa *flaky test*.
- [ ] Tidak ada bug tingkat Critical atau High yang tersisa pada daftar temuan QA lintas browser.
- [ ] Seluruh kondisi *loading*, *empty*, *error*, dan *validation* telah diverifikasi secara manual dan/atau otomatis.

## Catatan Teknis
Untuk E2E test Playwright pada peta WebGL, fokuskan asersi pada state UI, request jaringan yang di-intercept, kontrol timeline, dan metrik sinkron (bukan perbandingan piksel peta yang rapuh terhadap variasi GPU). Pastikan mock fixture menyertakan data `S0`–`S7` lengkap.

## Out of Scope
Pengujian unit engine Python `simulation/` (`pytest`) dan *load testing* infrastruktur backend.
