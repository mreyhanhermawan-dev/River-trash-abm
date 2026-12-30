# A. Ringkasan Pekerjaan & Analisis Kebutuhan

## 1. Analisis Kebutuhan

### Tujuan dan Fungsi Utama Aplikasi
Aplikasi WebGIS interaktif untuk memodelkan, mensimulasikan, menganalisis, dan mengekspor dinamika aliran sampah rumah tangga menuju TPS, selokan/drainase, dan sungai pada tingkat kelurahan/kecamatan. Pengembangan ini mentransformasi dashboard prototipe Streamlit eksisting menjadi aplikasi frontend modern yang mendukung animasi simulasi harian secara mulus, pencarian wilayah administratif secara cepat, visualisasi data spasial siap pakai dari backend (SHP batas wilayah, sungai, jalan, DEMNAS), perbandingan skenario (`S0`–`S7`), serta ekspor data GIS dan peta layout kartografi siap cetak.

### Jenis Pengguna dan Hak Akses
- **Pengguna Analis / Perencana / Peneliti (Utama):** Mencari wilayah kelurahan/kecamatan, mengeksplorasi layer peta spasial, menjalankan simulasi harian dengan parameter kustom untuk skenario `S0`–`S7`, memutar animasi pergerakan harian, membandingkan hasil antar-skenario/wilayah, dan mengunduh hasil (GeoJSON & peta cetak PNG/PDF).
- **Pengelola / Pengambil Keputusan (Pemda / Dinas Terkait):** Melihat ringkasan KPI, titik hotspot/bottleneck sungai, rekomendasi lokasi TPS (`S1`, `S3`), serta mengunduh peta kartografi siap masuk laporan.
- *Catatan Hak Akses:* Tidak ditemukan kebutuhan login atau pembedaan hak akses berbasis peran (*RBAC*) pada dokumentasi/kode saat ini, sehingga kategori *Authentication & Authorization* tidak dimasukkan ke backlog.

### Fitur dan Modul yang Dibutuhkan
1. **Pencarian Wilayah (Kelurahan/Kecamatan):** *Autocomplete* berbasis query untuk menemukan wilayah administratif dan mengarahkan kamera peta ke batas wilayah tersebut.
2. **Kanvas Peta WebGL & Layer Spasial:** Menampilkan basemap terang/satelit, batas wilayah, sungai & bottleneck, TPS eksisting/rekomendasi, isochrone, selokan, hotspot rumah tangga, dan layer elevasi DEMNAS.
3. **Simulasi Harian & Animasi Pergerakan:** Pemutar *timeline* harian (*Play/Pause*, *scrubber*, kecepatan putar, mode harian vs kumulatif) yang menggerakkan aliran/kejadian sampah langsung di atas peta.
4. **Konfigurasi Parameter & Eksekusi Live Simulasi:** Form pemilihan skenario `S0`–`S7` dan parameter v2.3 (`rain_mode`, `proxy_drain_road_m`, `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`, dan bobot) yang memicu proses simulasi asinkron di backend.
5. **Panel Analitik KPI & Status TPS:** Kartu metrik v2.3 (total ke sungai, langsung ke sungai, *wash-off*, drainase, terbakar, tertangkap *trash rack*, *overflow* TPS, *river disposal share*, *mass balance error*), grafik tren harian, dan progres kapasitas TPS yang sinkron dengan hari aktif.
6. **Perbandingan Skenario & Wilayah:** Komparasi visual (grafik batang, tren harian, tabel ringkasan) antar-skenario `S0`–`S7` maupun antar-kelurahan.
7. **Ekspor GIS & Peta Kartografi Cetak:** Unduhan GeoJSON untuk seluruh skenario `S0`–`S7` dan generator unduhan peta statis bergaya kartografi cetak (PNG 300 DPI / PDF) dengan opsi inset satelit.

### Alur Interaksi Pengguna (User Flow)
1. Pengguna membuka aplikasi -> melihat peta utama dengan *search bar* kelurahan/kecamatan dan panduan awal (*empty/onboarding state*) sebelum wilayah dipilih.
2. Pengguna mengetik nama kelurahan/kecamatan -> memilih hasil *autocomplete* -> peta *auto-zoom* ke `bbox` wilayah, memuat layer baseline (batas, sungai, DEMNAS, TPS) dan data skenario default (`S0`).
3. Pengguna menekan *Play* pada *timeline* bawah untuk mengamati animasi pergerakan harian sekaligus perubahan KPI/status TPS.
4. Pengguna membuka panel parameter -> memilih skenario (`S0`–`S7`) atau mengubah parameter v2.3 -> menekan *Jalankan Simulasi* -> melihat status antrean/progres -> hasil simulasi baru otomatis menggantikan data animasi di peta.
5. Pengguna berpindah ke tampilan *Perbandingan* untuk membandingkan dampak antar-skenario/wilayah, atau membuka modul *Ekspor* untuk mengunduh GeoJSON dan peta layout kartografi PNG 300 DPI / PDF.

### Halaman dan Komponen UI yang Diperlukan
- **Tampilan Utama (Workspace Peta):** Topbar dengan Search Bar wilayah & selector skenario, Sidebar kiri collapsible (Layer Control + Parameter Simulasi), Kanvas Peta full-bleed (dengan Legend mengambang, basemap switcher, tooltip), Timeline Player bawah, dan Panel Analitik kanan collapsible (KPI, grafik harian, status TPS).
- **Tampilan Perbandingan:** Selector multi-skenario/multi-wilayah, grafik perbandingan berwarna konsisten `S0`–`S7`, grafik tren harian, tabel metrik.
- **Tampilan/Modal Ekspor:** Panel unduh GeoJSON dan panel generator peta layout cetak (format PNG 300 DPI / PDF, opsi inset satelit, tombol *Generate* lalu *Download*).

### Integrasi Frontend dengan API/Backend
- **REST API (FastAPI):** Pencarian kelurahan/kecamatan (`GET`), data baseline wilayah (`GET`), pengajuan simulasi asinkron (`POST`), *polling* status & hasil frame harian (`GET`), permintaan ekspor GeoJSON & peta layout cetak (`POST`/`GET`).
- **Tile Server:** Vector Tiles (MVT via Martin/`pg_tileserv`) untuk layer vektor SHP/PostGIS dan Raster Tiles (COG via TiTiler) untuk DEMNAS/elevasi.

### Kondisi Responsif
- **Desktop (>= 1280px):** Sidebar kontrol kiri + kanvas peta utama + drawer analitik kanan dapat terbuka bersamaan.
- **Tablet (768px–1279px):** Kanvas peta penuh; sidebar kontrol dan panel analitik tampil sebagai *overlay drawer* agar peta tidak terjepit.
- **Mobile (< 768px):** Kanvas peta dominan; kontrol pencarian kompak di atas, timeline ringkas ramah sentuhan di bawah, dan panel analitik/parameter berupa *bottom sheet*.

### Kondisi Khusus (Edge Cases & Feedback)
- **Loading:** Skeleton pada kartu KPI & daftar hasil pencarian, spinner/progress bar untuk eksekusi job simulasi asinkron dan pembuatan peta cetak 300 DPI.
- **Empty State:** Belum ada wilayah dipilih; hasil pencarian tidak ditemukan; skenario tanpa TPS rekomendasi (`S4`–`S7` memiliki 0 TPS rekomendasi); layer hotspot/sungai kosong pada wilayah tertentu.
- **Error State:** Gagal terhubung ke API/Tile Server (termasuk tile basemap offline), simulasi gagal di worker, atau timeout ekspor peta — semua wajib menampilkan pesan jelas dengan tombol *Coba Lagi*.
- **Success State:** Notifikasi toast saat simulasi selesai atau file ekspor siap diunduh.
- **Validation:** Validasi rentang numerik parameter simulasi sebelum dikirim ke server dan penolakan skenario di luar `S0`–`S7`.

---

## 2. Kebutuhan yang Belum Jelas & Asumsi (Perlu Dikonfirmasi)

1. **Tech Stack Frontend:** Belum dikunci secara formal. Backlog ini menggunakan asumsi **React 18+ + TypeScript + Vite + Tailwind CSS + MapLibre GL JS + Deck.gl + TanStack Query + Zustand**.
2. **Desain UI/UX (Figma):** Belum tersedia wireframe/design system final (mengacu referensi tata letak peta cetak kartografi dan fungsionalitas dashboard lama). Estimasi mengasumsikan tim FE memakai token desain internal yang disepakati pada `FE-01`.
3. **Kontrak API Backend & Format Frame Harian:** Endpoint FastAPI, struktur payload animasi harian (`TripsLayer` vs titik per hari), dan URL tile MVT/COG masih dalam tahap perancangan. Pengerjaan FE dipisahkan antara lapisan *Mock API* (`FE-04`) dan *Integrasi API Aktual* (`FE-10`).
4. **Status Fitur Upload AOI Kustom:** Karena backend baru menyediakan data SHP dan DEMNAS siap pakai, fitur upload AOI kustom dari dashboard Streamlit lama diasumsikan **tidak termasuk** dalam fase ini kecuali diminta kembali.
5. **Autentikasi & Hak Akses:** Diasumsikan aplikasi tidak memerlukan halaman login/register pada rilis ini.
6. **Jumlah Developer Frontend:** Belum ditentukan; dokumen `03-urutan-pengerjaan-dan-pembagian-tim.md` menyediakan skenario pembagian kerja untuk 2 dan 3 developer frontend.

---

## 3. Gambaran Modul Frontend

| Modul | Ticket | Tujuan Utama di Aplikasi |
| :--- | :--- | :--- |
| **Fondasi & Sistem Desain** | `FE-01`, `FE-02`, `FE-03`, `FE-04` | Menyiapkan struktur proyek yang rapi, layout workspace peta, komponen UI seragam, dan manajemen state yang mencegah kebocoran data lintas wilayah/skenario. |
| **Peta WebGL & Pencarian Wilayah** | `FE-05`, `FE-06` | Memungkinkan pengguna menemukan kelurahan/kecamatan spesifik dan mengeksplorasi seluruh layer spasial (vektor & DEMNAS) secara interaktif. |
| **Animasi Simulasi & Analitik Harian** | `FE-07`, `FE-08`, `FE-09` | Menghidupkan hasil model simulasi menjadi animasi pergerakan harian yang sinkron dengan KPI, kapasitas TPS, serta kontrol parameter skenario `S0`–`S7`. |
| **Integrasi Backend, Perbandingan & Ekspor** | `FE-10`, `FE-11`, `FE-12` | Menyambungkan frontend ke backend/tile server aktual, membandingkan dampak antar-skenario/wilayah, dan menghasilkan unduhan GIS serta peta kartografi cetak. |
| **Kualitas, Responsivitas & Performa** | `FE-13`, `FE-14`, `FE-15` | Memastikan aplikasi nyaman dipakai di berbagai ukuran layar, ringan saat memutar animasi berulang, dan teruji sebelum rilis. |
