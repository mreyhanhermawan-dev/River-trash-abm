# [FE-02] Bangun App Shell, Navigasi Utama, dan Layout Workspace Peta

- **Kategori:** Layout & Navigation
- **Prioritas:** Critical
- **Estimasi:** 3 Story Points (~1–2 hari)
- **Dependencies:** FE-01

## Deskripsi Pekerjaan
Membuat kerangka tata letak (*App Shell*) aplikasi yang terdiri dari bilah atas (*topbar*), navigasi antar-tampilan utama (*Eksplorasi Peta*, *Perbandingan*, *Ekspor*), panel samping kiri yang dapat dibuka-tutup (*collapsible sidebar*), area konten utama *full-bleed* untuk peta, serta slot panel analitik kanan yang dapat diperluas atau disembunyikan.

## Tujuan Pekerjaan
Memberikan struktur navigasi yang intuitif dan memaksimalkan ruang layar untuk peta interaktif, mengatasi keterbatasan tata letak Streamlit yang kaku saat elemen kontrol dan visualisasi bertambah banyak.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat langsung fokus pada peta luas tanpa terganggu panel kontrol yang memakan tempat, serta berpindah cepat antara mode eksplorasi, perbandingan, dan ekspor.
- **Bagi administrator atau pengelola:** Memudahkan penambahan menu atau modul baru di masa depan tanpa merombak tata letak utama.
- **Bagi sistem atau pengembangan aplikasi:** Menyediakan wadah standar bagi seluruh fitur halaman sehingga komponen fitur dapat dikembangkan secara independen.

## Ruang Lingkup Pekerjaan (Scope)
- Komponen `AppShell` dengan header/topbar (logo/judul proyek, slot Search Bar wilayah, indikator wilayah & skenario aktif, tab/navigasi tampilan).
- Routing ke 3 tampilan utama: `/` (Workspace Peta), `/compare` (Perbandingan Skenario & Wilayah), `/export` (Ekspor GIS & Peta Cetak) beserta halaman fallback 404.
- Panel kiri *collapsible* (untuk kontrol layer & parameter simulasi) dan panel kanan *collapsible* (untuk analitik KPI/TPS) pada tampilan Workspace Peta.
- Transisi halus saat panel dibuka/tutup serta pemicuan event resize agar kanvas peta menyesuaikan ukuran otomatis.

## Acceptance Criteria
- [ ] Navigasi antar-tampilan (`/`, `/compare`, `/export`) berfungsi tanpa *full page reload* dan menandai menu aktif secara jelas.
- [ ] Panel kiri dan kanan di Workspace Peta dapat dibuka dan ditutup lewat tombol toggle dengan label aksesibel (`aria-expanded`).
- [ ] Area peta mengisi 100% sisa tinggi dan lebar viewport tanpa memunculkan *double scrollbar* di desktop.
- [ ] URL yang tidak dikenal menampilkan halaman fallback ramah pengguna dengan tautan kembali ke Workspace Peta.

## Catatan Teknis
Gunakan `h-dvh overflow-hidden` pada container Workspace Peta agar peta tidak bergeser pada browser modern. Pastikan state buka/tutup panel disimpan terpisah atau tidak memicu *unmount* komponen peta saat berpindah tab (atau sediakan mekanisme mempertahankan posisi kamera peta).

## Out of Scope
Isi detail komponen Search Bar, kanvas peta MapLibre, panel analitik, serta penyesuaian khusus mobile *bottom sheet* (dikerjakan di `FE-13`).
