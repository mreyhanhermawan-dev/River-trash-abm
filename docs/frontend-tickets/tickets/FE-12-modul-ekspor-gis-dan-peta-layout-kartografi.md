# [FE-12] Bangun Modul Ekspor GIS (GeoJSON) dan Peta Layout Kartografi Cetak (PNG 300 DPI / PDF)

- **Kategori:** User Interaction
- **Prioritas:** High
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-02, FE-03, FE-04, FE-10, serta endpoint backend ekspor

## Deskripsi Pekerjaan
Membangun tampilan/panel Ekspor (`/export` atau modal terintegrasi) yang menyediakan: (1) unduhan layer GIS (GeoJSON) untuk skenario aktif `S0`–`S7`, dan (2) antarmuka generator peta layout kartografi siap cetak (**PNG 300 DPI** dan **PDF**) bergaya publikasi (frame graticule 4 sisi, inset citra satelit dengan kotak merah, panah utara, skala batang, dan legenda multi-kolom) melalui pola dua langkah (*Generate* lalu *Download*).

## Tujuan Pekerjaan
Memenuhi kebutuhan laporan, presentasi, dan publikasi ilmiah pengguna tanpa mengorbankan kenyamanan peta interaktif utama—serta memastikan ekspor berjalan mulus untuk seluruh skenario `S0`–`S7`.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Mendapatkan file GeoJSON siap buka di QGIS/ArcGIS maupun peta cetak resolusi tinggi siap tempel ke dokumen hanya dengan beberapa klik.
- **Bagi administrator atau pengelola:** Menghindari beban server yang tidak perlu karena proses render 300 DPI hanya dijalankan ketika pengguna secara eksplisit menekan tombol *Generate*.
- **Bagi sistem atau pengembangan aplikasi:** Memisahkan alur unduhan berat dari siklus render peta interaktif harian.

## Ruang Lingkup Pekerjaan (Scope)
- **Bagian 1 — Ekspor Data GIS (GeoJSON):**
  - Daftar layer yang tersedia untuk wilayah & skenario aktif (`S0`–`S7`): batas wilayah, sungai & bottleneck, risiko rumah tangga, TPS rekomendasi (ditandai tidak tersedia bila 0 pada `S4`–`S7`), isochrone.
  - Tombol unduh per layer atau bundel ZIP (sesuai kontrak backend) dengan status loading per tombol.
- **Bagian 2 — Ekspor Peta Layout Kartografi Cetak:**
  - Ringkasan konteks yang akan diekspor: nama kelurahan/kecamatan, skenario aktif (`S0`–`S7`), dan judul peta kustom opsional.
  - Opsi konfigurasi:
    - Format output: `PNG (300 DPI)` atau `PDF`.
    - Checkbox: *Tampilkan Inset Citra Satelit* (default aktif).
    - Pilihan fokus area inset: *Otomatis (Klaster Hotspot / TPS Rekomendasi)* vs *Seluruh Wilayah*.
  - Pola dua langkah: tombol **Buat Peta Layout** -> loading/spinner (atau polling job jika backend asinkron) -> tampilkan pratinjau/info file (ukuran, format, timestamp) + tombol **Unduh File**.
  - Jika backend mengembalikan peringatan mode fallback (mis. basemap offline / tidak ada TPS rekomendasi), tampilkan banner info non-blocking.
  - Otomatis mereset hasil siap-unduh apabila pengguna mengubah wilayah, skenario, format, atau opsi inset agar pengguna tidak keliru mengunduh file lama.

## Acceptance Criteria
- [ ] Seluruh skenario `S0`–`S7` didukung penuh tanpa validasi frontend yang menolak `S4`–`S7`.
- [ ] Proses pembuatan peta cetak tidak berjalan otomatis saat halaman dibuka atau opsi diganti; hanya berjalan saat tombol **Buat Peta Layout** ditekan.
- [ ] Mengubah wilayah, skenario, format, atau opsi inset otomatis membersihkan tombol *Unduh File* lama dan meminta pengguna menekan *Buat Peta Layout* kembali.
- [ ] File yang diunduh memiliki penamaan rapi dan deskriptif (mis. `peta_layout_<kelurahan>_<skenario>_300dpi.png` / `.pdf`).
- [ ] Error saat generate/download (timeout, server error) menampilkan pesan jelas dan tombol *Coba Lagi* tanpa menghilangkan opsi yang sudah dipilih pengguna.

## Catatan Teknis
Gunakan `Blob` + `URL.createObjectURL` untuk mengunduh file biner secara aman dan pastikan selalu memanggil `URL.revokeObjectURL` setelah unduhan dipicu atau saat state di-reset agar tidak terjadi kebocoran memori browser. Untuk format PNG, tampilkan thumbnail pratinjau sebelum pengguna mengunduh.

## Out of Scope
Implementasi engine rendering kartografi `matplotlib`/`geopandas`/`contextily` (`map_layout.py`) dan perbaikan `VALID_SCENARIOS` di kode Python backend.
