# [FE-13] Implementasikan Penyesuaian Responsif (Desktop, Tablet, Mobile) dan Aksesibilitas Dasar

- **Kategori:** Responsive Design
- **Prioritas:** Medium
- **Estimasi:** 5 Story Points (~2 hari)
- **Dependencies:** FE-05, FE-06, FE-07, FE-08, FE-09, FE-11, FE-12

## Deskripsi Pekerjaan
Menyesuaikan tata letak, interaksi sentuh, dan aksesibilitas dasar seluruh tampilan aplikasi (Workspace Peta, Pencarian, Timeline, Panel Analitik, Form Simulasi, Perbandingan, dan Ekspor) agar berfungsi optimal pada viewport Desktop (>= 1280px), Tablet (768–1279px), dan Mobile (< 768px).

## Tujuan Pekerjaan
Memastikan aplikasi tidak hanya bisa dipakai di layar monitor besar, tetapi juga tetap fungsional saat ditinjau di tablet atau ponsel di lapangan oleh petugas maupun pengambil keputusan.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Tetap dapat mencari kelurahan, memutar animasi harian, dan membaca KPI penting di layar tablet/ponsel tanpa elemen saling tumpang tindih.
- **Bagi administrator atau pengelola:** Memperluas adopsi aplikasi saat rapat lapangan atau peninjauan langsung di lokasi.
- **Bagi sistem atau pengembangan aplikasi:** Meningkatkan kualitas standar aksesibilitas dan mencegah regresi tata letak pada resolusi non-standar.

## Ruang Lingkup Pekerjaan (Scope)
- **Desktop (>= 1280px):** Sidebar kiri dan panel analitik kanan bisa dibuka berdampingan dengan peta utama.
- **Tablet (768px–1279px):** Sidebar kiri dan panel analitik kanan berubah menjadi *slide-over overlay* (hanya satu terbuka dalam satu waktu) agar area peta tetap lapang.
- **Mobile (< 768px):**
  - Header kompak (Search Bar penuh lebar + tombol menu navigasi).
  - Kontrol Layer, Parameter Simulasi, dan Panel Analitik diakses lewat *bottom sheet* yang dapat ditarik/tutup.
  - `TimelinePlayer` tampil dalam mode ringkas (Play/Pause, slider, hari aktif; opsi kecepatan ditaruh di popover) dengan area sentuh minimal 44x44px.
  - Tabel pada halaman Perbandingan dapat digulir horizontal dengan kolom nama metrik *sticky*.
- **Aksesibilitas dasar:** Rasio kontras warna teks minimal WCAG AA (termasuk label di atas badge warna `S0`–`S7`), urutan *tab* keyboard logis, serta `aria-label` pada seluruh tombol ikon (Play, Pause, Zoom, Close drawer).

## Acceptance Criteria
- [ ] Tidak ada *horizontal overflow* yang tidak diinginkan pada lebar viewport `375px` (mobile), `768px` (tablet), dan `1440px` (desktop).
- [ ] Pada mobile dan tablet, peta tetap dapat digeser (*pan*) dan di-zoom dengan jari tanpa terhalang panel atau tooltip yang macet.
- [ ] Seluruh tombol ikon dan kontrol utama dapat diakses via keyboard (`Tab`/`Enter`/`Space`) dan memiliki label ARIA yang deskriptif.
- [ ] Pengujian kontras warna pada teks utama, tombol, dan badge skenario memenuhi standar minimal 4.5:1 (atau 3:1 untuk teks besar/ikon UI).

## Catatan Teknis
Gunakan *media query hook* ringan atau kelas responsif Tailwind (`md:`, `lg:`, `xl:`) dan hindari menyembunyikan kanvas peta dengan `display: none` yang dapat mengacaukan ukuran canvas WebGL—panggil `map.resize()` ketika transisi drawer selesai.

## Out of Scope
Pengembangan aplikasi mobile native (Android/iOS) dan dukungan mode offline PWA penuh.
