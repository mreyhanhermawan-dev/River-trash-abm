# [FE-14] Optimasi Performa Rendering Peta Animasi, Caching Data, dan Bundle Splitting

- **Kategori:** Optimization
- **Prioritas:** Medium
- **Estimasi:** 5 Story Points (~2 hari)
- **Dependencies:** FE-07, FE-10, FE-11, FE-12

## Deskripsi Pekerjaan
Melakukan audit performa dan optimasi teknis pada rendering animasi WebGL/Deck.gl, manajemen memori saat berpindah wilayah berulang, strategi caching request API, serta pemecahan bundle JavaScript (*code-splitting*).

## Tujuan Pekerjaan
Memastikan aplikasi tetap mulus (target ~60 FPS saat animasi harian berjalan), tidak mengalami *memory leak* WebGL pada sesi kerja panjang, dan memiliki waktu muat awal yang ringan.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Animasi simulasi harian berjalan halus bahkan pada kelurahan berpenduduk padat dengan ribuan titik/segmen, dan perpindahan halaman terasa instan.
- **Bagi administrator atau pengelola:** Mengurangi beban permintaan berulang ke backend dan tile server melalui caching sisi klien yang cerdas.
- **Bagi sistem atau pengembangan aplikasi:** Meningkatkan ketahanan aplikasi pada perangkat spesifikasi menengah dan menjaga ukuran bundle produksi tetap terkendali.

## Ruang Lingkup Pekerjaan (Scope)
- **Code-Splitting:** Lazy load route `/compare` dan `/export` (`React.lazy` + `Suspense`) serta pisahkan chunk library berat (`maplibre-gl`, `deck.gl`, chart library) di `vite.config.ts`.
- **Optimasi Animasi Deck.gl:**
  - Gunakan `updateTriggers` yang presisi dan hindari membuat ulang objek array data layer setiap frame animasi.
  - Throttle pembaruan komponen non-peta saat kecepatan animasi `4x`.
  - Pastikan buffer/layer Deck.gl dibersihkan dengan benar saat berganti kelurahan agar tidak terjadi kebocoran memori GPU/WebGL.
- **Caching & Prefetching:** Konfigurasi `staleTime` dan `gcTime` TanStack Query untuk hasil pencarian wilayah dan baseline skenario agar pengguna yang bolak-balik antar 2 kelurahan tidak mengunduh ulang data sama terus-menerus.

## Acceptance Criteria
- [ ] Pengujian profil performa browser menunjukkan animasi harian berjalan stabil (target >= 50–60 FPS di perangkat desktop standar) pada dataset padat.
- [ ] Berpindah antara 5 wilayah secara bergantian tidak menyebabkan lonjakan memori JS/WebGL yang terus naik tanpa turun (*no memory leak* signifikan pada Chrome DevTools Memory snapshot).
- [ ] Bundle awal halaman utama tidak memuat kode halaman `/compare` dan `/export` sebelum rute tersebut dikunjungi (terverifikasi melalui laporan build Vite).
- [ ] Membuka kembali wilayah dan skenario yang baru saja dilihat memanfaatkan cache klien tanpa memicu loading penuh yang tidak perlu.

## Catatan Teknis
Gunakan `rollup-plugin-visualizer` saat build untuk memeriksa ukuran chunk terbesar. Pertimbangkan penggunaan Web Worker (bila hasil profiling menunjukkan parsing JSON/agregasi harian > 50 ms di main thread) agar animasi tidak mengalami *frame drop*.

## Out of Scope
Optimasi query SQL PostGIS, pembuatan piramida COG DEMNAS, dan peningkatan performa eksekusi Python di folder `simulation/`.
