# [FE-06] Bangun Fitur Pencarian Kelurahan/Kecamatan dengan Autocomplete dan Auto-Zoom

- **Kategori:** User Interaction
- **Prioritas:** Critical
- **Estimasi:** 5 Story Points (~2 hari)
- **Dependencies:** FE-02, FE-04, FE-05

## Deskripsi Pekerjaan
Membangun fitur pencarian query spesifik untuk kelurahan dan kecamatan di bilah atas peta dengan mekanisme *autocomplete* ber-debounce, tampilan hierarki wilayah administratif, navigasi keyboard, dan aksi *auto-zoom* pada peta saat wilayah dipilih.

## Tujuan Pekerjaan
Menggantikan mekanisme pemilihan folder lokal yang kaku pada dashboard lama menjadi pencarian wilayah berbasis nama yang cepat dan intuitif sesuai kebutuhan pengguna operasional.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat langsung menemukan kelurahan atau kecamatan yang ingin dianalisis dalam hitungan detik—bahkan dengan potongan nama atau sedikit salah ketik (ketika terhubung ke pencarian backend)—lalu peta otomatis mengarah ke lokasi tersebut.
- **Bagi administrator atau pengelola:** Memudahkan eksplorasi data skala kota/kabupaten hingga nasional tanpa harus membuat dropdown ribuan baris yang berat.
- **Bagi sistem atau pengembangan aplikasi:** Mengurangi beban data karena aplikasi hanya memuat layer dan simulasi untuk wilayah yang dipilih pengguna.

## Ruang Lingkup Pekerjaan (Scope)
- Komponen `RegionSearchBar` di topbar Workspace Peta:
  - Input pencarian dengan *debounce* (250–300 ms), tombol *clear*, dan indikator loading kecil di dalam input.
  - Dropdown hasil pencarian menampilkan: Nama Kelurahan (atau Kecamatan), informasi induk administratif (`Kecamatan, Kab/Kota`), serta badge tingkat wilayah.
  - *Highlight* bagian teks yang cocok dengan query pengguna.
  - Navigasi keyboard penuh (`ArrowDown`, `ArrowUp`, `Enter` untuk memilih, `Escape` untuk menutup).
- State khusus:
  - Minimum karakter pencarian (mis. >= 2 karakter) dengan teks bantuan singkat.
  - *Empty state*: pesan "Wilayah tidak ditemukan" beserta saran pengejaan.
  - *Error state*: pesan gagal memuat hasil pencarian dengan tombol *Coba Lagi*.
  - Opsional: daftar 3–5 pencarian terakhir (*recent searches* di `localStorage`) saat input difokuskan dalam keadaan kosong.
- Integrasi dengan peta dan state global:
  - Saat item dipilih -> update `selectedRegion` di store -> peta menjalankan `fitBounds` dengan padding yang memperhitungkan panel terbuka -> memicu pemuatan baseline wilayah tersebut.

## Acceptance Criteria
- [ ] Mengetik query hanya memicu pemanggilan fungsi pencarian setelah jeda debounce (tidak menembak request pada setiap ketukan tombol).
- [ ] Request pencarian lama yang masih berjalan dibatalkan (`AbortController`) saat pengguna mengetik query baru agar hasil tidak tertukar (*race condition*).
- [ ] Hasil pencarian dapat dinavigasi dan dipilih sepenuhnya menggunakan keyboard maupun klik mouse.
- [ ] Memilih kelurahan/kecamatan membuat peta otomatis *zoom* tepat ke bounding box wilayah tersebut dengan batas wilayah tersorot jelas, serta mereset state simulasi dari wilayah sebelumnya.
- [ ] Kondisi *loading*, *no results*, dan *error* tampil rapi di dalam dropdown tanpa menggeser layout header.

## Catatan Teknis
Gunakan atribut ARIA combobox (`role="combobox"`, `aria-expanded`, `aria-activedescendant`, `role="listbox"`) demi aksesibilitas. Pastikan sanitasi/escape karakter regex saat membuat highlight teks agar query berisi karakter khusus (seperti `(` atau `.`) tidak menyebabkan error.

## Out of Scope
Implementasi indeks `pg_trgm` dan query SQL pencarian di database PostGIS (pekerjaan backend).
