# [FE-08] Bangun Panel Analitik KPI, Grafik Harian, dan Status Kapasitas TPS Sinkron Waktu

- **Kategori:** Page Development
- **Prioritas:** High
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-02, FE-03, FE-04, FE-07

## Deskripsi Pekerjaan
Membangun panel analitik di sisi kanan Workspace Peta yang menampilkan ringkasan metrik KPI v2.3, grafik deret waktu harian dengan penanda hari berjalan, dan daftar status kapasitas TPS yang seluruhnya sinkron dengan `currentDay`, mode harian/kumulatif, serta hasil simulasi aktif (baseline maupun live).

## Tujuan Pekerjaan
Melengkapi visualisasi peta dengan data kuantitatif yang akurat dan memperbaiki kelemahan dashboard lama (di mana metrik v2.3 belum tampil lengkap pada hasil live, panel aksi tidak sinkron dengan pilihan hari, dan daftar TPS terpotong di 20 item tanpa informasi).

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Langsung melihat dampak angka (kg sampah ke sungai, *wash-off*, *trash rack*, *overflow* TPS) secara real-time saat memutar animasi harian tanpa perlu berpindah halaman.
- **Bagi administrator atau pengelola:** Memudahkan pemantauan TPS mana yang paling cepat penuh dan verifikasi konsistensi model (*mass balance error*).
- **Bagi sistem atau pengembangan aplikasi:** Menyediakan komponen visualisasi metrik dan grafik yang dapat dipakai ulang pada halaman perbandingan (`FE-11`).

## Ruang Lingkup Pekerjaan (Scope)
- **Bagian KPI Utama & Rincian v2.3:**
  - Metrik inti: Total Sampah ke Sungai (kg), Total Timbulan (kg), Kejadian Overflow TPS, dan Persentase ke Sungai (*River Disposal Share*).
  - Rincian v2.3 (ditampilkan adaptif bila field tersedia): Langsung ke Sungai, *Indirect Wash-Off*, Masuk Drainase/Selokan, Dibakar, Tertangkap *Trash Rack*, Tambahan Overflow TPS, serta *Max Mass Balance Error*.
  - Indikator sumber data aktif (Baseline vs Hasil Simulasi Live) dan mode (Hari ke-N vs Kumulatif).
- **Grafik Tren Harian:**
  - Grafik garis/area interaktif menampilkan dinamika harian (total ke sungai + rincian jalur bila tersedia) dengan garis vertikal penanda `currentDay`.
  - Mengklik titik hari pada grafik akan langsung memindahkan *playhead* `TimelinePlayer` ke hari tersebut.
- **Daftar Status Kapasitas TPS:**
  - Daftar progress bar utilisasi kapasitas TPS pada hari aktif, dapat diurutkan (paling penuh dulu / alfabetis) dan dicari berdasarkan nama/ID TPS.
  - Menampilkan indikator jelas jumlah total TPS dan paginasi/"Tampilkan lainnya" (tidak memotong diam-diam di 20 baris).
  - Penanda visual khusus untuk TPS berstatus *Overflow* dan TPS rekomendasi baru (`TPS-NEW-01/02`).

## Acceptance Criteria
- [ ] Nilai KPI, posisi garis penanda pada grafik, dan bar utilisasi TPS otomatis berubah mengikuti `currentDay` dan toggle Harian/Kumulatif dari `FE-07`.
- [ ] Mengklik sebuah hari di grafik tren harian menggeser timeline animasi dan peta ke hari yang diklik.
- [ ] Seluruh metrik v2.3 tampil rapi dengan satuan yang benar; jika suatu field tidak ada (mis. dataset versi lebih lama), bagian tersebut disembunyikan atau menampilkan `"—"` tanpa error.
- [ ] Daftar TPS menampilkan jumlah total TPS (mis. "Menampilkan 20 dari 45 TPS") dengan pencarian dan tombol muat lebih banyak/paginasi.
- [ ] Jika hari yang dipilih tidak ditemukan pada data event mentah, panel melakukan *snap* aman ke hari terakhir yang tersedia dengan keterangan jelas.

## Catatan Teknis
Gunakan library chart berbasis SVG/Canvas yang ringan dan responsif (mis. Recharts atau ECharts). Memoize perhitungan agregasi kumulatif per hari menggunakan `useMemo` agar perpindahan hari saat animasi berjalan tetap cepat.

## Out of Scope
Perbandingan lintas skenario/lintas wilayah dalam satu grafik (`FE-11`) dan perhitungan ulang model di sisi klien.
