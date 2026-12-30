# [FE-11] Bangun Halaman Perbandingan Antar-Skenario dan Antar-Wilayah

- **Kategori:** Page Development
- **Prioritas:** Medium
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-02, FE-03, FE-04, FE-08

## Deskripsi Pekerjaan
Membangun tampilan `/compare` yang memungkinkan pengguna membandingkan kinerja antar-skenario (`S0`–`S7`) dalam satu wilayah maupun membandingkan beberapa wilayah secara berdampingan melalui grafik batang, grafik tren harian *overlay*, dan tabel metrik yang dapat diurutkan.

## Tujuan Pekerjaan
Membantu pengguna menilai seberapa besar pengurangan sampah ke sungai dan penurunan *overflow* TPS dari setiap skenario intervensi tanpa harus mencatat angka secara manual satu per satu, sekaligus memperbaiki kekurangan versi lama (duplikasi warna `S4`–`S7` dan absennya metadata versi model).

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat langsung melihat skenario mana yang paling efektif untuk sebuah kelurahan atau membandingkan profil risiko antara kelurahan padat dan residensial.
- **Bagi administrator atau pengelola:** Mempermudah penyusunan rekomendasi kebijakan berbasis perbandingan angka objektif.
- **Bagi sistem atau pengembangan aplikasi:** Menggunakan ulang komponen grafik dan pemformatan metrik dari `FE-03` dan `FE-08`.

## Ruang Lingkup Pekerjaan (Scope)
- Dua mode tab/toggle: **Bandingkan Skenario** (1 wilayah, pilih 2–8 skenario dari `S0`–`S7`) dan **Bandingkan Wilayah** (pilih 2–4 kelurahan via search selector untuk skenario terpilih).
- Grafik batang perbandingan total sampah ke sungai & rincian v2.3 dengan palet warna konsisten dan unik untuk seluruh `S0`–`S7`.
- Grafik garis *overlay* tren harian untuk membandingkan pola kenaikan/penurunan harian antar-pilihan.
- Tabel ringkasan perbandingan yang dapat diurutkan (*sorting* per kolom metrik), menampilkan delta persentase terhadap baseline (`S0`) dan metadata versi model (`model_version`).
- Penanganan *empty state* (saat baru < 2 item dipilih) dan *loading/error state* per item tanpa mematahkan item lain yang berhasil dimuat.

## Acceptance Criteria
- [ ] Seluruh skenario `S0`–`S7` memiliki warna yang berbeda dan konsisten dengan legenda/badge di halaman peta.
- [ ] Pengguna dapat memilih dan menghapus skenario/wilayah yang dibandingkan, lalu grafik dan tabel langsung diperbarui.
- [ ] Tabel menampilkan kolom delta relatif terhadap `S0` (bila `S0` ikut dipilih) serta kolom `model_version` dan dapat diurutkan naik/turun.
- [ ] Jika salah satu skenario/wilayah belum memiliki data simulasi, ditampilkan indikator status yang jelas tanpa memicu crash pada tampilan perbandingan.

## Catatan Teknis
Gunakan `useQueries` (TanStack Query) untuk memuat beberapa skenario/wilayah secara paralel sehingga pemuatan lebih cepat dan memanfaatkan cache dari eksplorasi sebelumnya. Pastikan nama wilayah duplikat (misalnya kelurahan bernama sama di kecamatan berbeda) dibedakan menggunakan `regionId` dan label lengkap `Kelurahan, Kecamatan`.

## Out of Scope
Ekspor file Excel/CSV laporan komparasi (kecuali ditambahkan pada fase berikutnya) dan perbandingan peta *split-screen* dua kanvas WebGL bersamaan.
