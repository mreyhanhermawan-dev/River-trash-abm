# [FE-07] Implementasikan Kontrol Timeline Harian dan Animasi Pergerakan Simulasi di Peta

- **Kategori:** User Interaction
- **Prioritas:** Critical
- **Estimasi:** 8 Story Points (~4–5 hari; ketidakpastian sedang bergantung struktur final payload trajektori harian dari backend)
- **Dependencies:** FE-04, FE-05

## Deskripsi Pekerjaan
Membangun pemutar *timeline* harian interaktif di bagian bawah kanvas peta beserta layer animasi Deck.gl yang memvisualisasikan pergerakan aliran sampah (rumah tangga -> selokan/TPS -> sungai) serta perubahan intensitas titik hotspot/overflow dari hari ke hari secara mulus.

## Tujuan Pekerjaan
Menjawab kebutuhan utama proyek untuk menampilkan simulasi per hari dalam bentuk animasi yang benar-benar bergerak—hal yang tidak dapat dicapai secara mulus oleh rerun server di Streamlit.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat mengamati secara visual kapan dan di jalur mana penumpukan sampah, *overflow* TPS, serta limpasan ke sungai mulai terjadi seiring berjalannya hari (misalnya saat hari hujan pada skenario *stochastic*).
- **Bagi administrator atau pengelola:** Menjadi alat komunikasi visual yang sangat kuat saat mempresentasikan dampak skenario intervensi (`S0`–`S7`) kepada pemangku kepentingan.
- **Bagi sistem atau pengembangan aplikasi:** Memanfaatkan akselerasi GPU (WebGL2/Deck.gl) sehingga animasi ribuan titik dan jalur tetap responsif tanpa membebani CPU.

## Ruang Lingkup Pekerjaan (Scope)
- Komponen `TimelinePlayer` mengambang di bawah peta:
  - Tombol *Play / Pause*, *Step Previous Day*, *Step Next Day*, dan *Reset ke Hari 1*.
  - Slider *scrubber* rentang hari simulasi (menggunakan daftar hari terdeduplikasi) dengan penanda hari kejadian penting (mis. hari hujan/puncak overflow bila tersedia pada data).
  - Selector kecepatan putar (`0.5x`, `1x`, `2x`, `4x`) dan toggle loop.
  - Toggle mode tampilan: **Harian (Per Hari)** vs **Kumulatif (s.d. Hari ke-N)**.
  - Indikator teks hari aktif (mis. `Hari 12 / 30`) dan status cuaca/hujan hari tersebut jika tersedia.
- Layer animasi WebGL di Deck.gl:
  - `TripsLayer` untuk animasi lintasan/aliran bergerak menggunakan `currentTime` berbasis waktu relatif (bukan raw Unix epoch, untuk menghindari masalah presisi float 32-bit).
  - `ScatterplotLayer` / `GeoJsonLayer` dengan `DataFilterExtension` di GPU untuk menampilkan/memudarkan titik kejadian buang sampah, hotspot, dan TPS *overflow* sesuai rentang hari aktif.
- *Animation loop* berbasis `requestAnimationFrame` dengan delta waktu (*frame-rate independent*) yang berhenti otomatis saat tab browser tidak aktif (`visibilitychange`) atau saat pengguna menggeser *scrubber* secara manual.

## Acceptance Criteria
- [ ] Menekan *Play* menjalankan animasi lintasan bergerak dan pembaruan titik hotspot di peta secara mulus tanpa lag UI berarti; menekan *Pause* menghentikan tepat di posisi saat ini.
- [ ] Menggeser slider *scrubber* atau menekan tombol *Step Prev/Next* langsung memperbarui posisi animasi peta dan nilai `currentDay` di store global.
- [ ] Tidak ada duplikasi pilihan hari pada slider maupun indikator timeline.
- [ ] Mengganti kecepatan putar (`0.5x`–`4x`) dan mode **Harian vs Kumulatif** langsung terlihat efeknya pada visualisasi peta.
- [ ] Jika dataset simulasi tidak memiliki data trajektori (hanya titik harian) atau kosong, animasi tetap berjalan aman tanpa error dan menampilkan pesan info yang sesuai.

## Catatan Teknis
Gunakan timestamp relatif `0..N` (mis. `day * 24 + hour` dalam skala float kecil) untuk `TripsLayer`. Hindari memanggil `setState` React pada 60 Hz untuk seluruh halaman; pisahkan waktu sub-harian (`animationTime` untuk smooth interpolation di Deck.gl) dari `currentDay` (integer hari) sehingga komponen analitik (`FE-08`) hanya re-render saat bilangan bulat hari berubah.

## Out of Scope
Pembuatan data lintasan/simulasi di engine Python `simulation/` dan rendering video MP4/GIF dari animasi.
