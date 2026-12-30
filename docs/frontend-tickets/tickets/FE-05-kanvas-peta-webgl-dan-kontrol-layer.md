# [FE-05] Implementasikan Kanvas Peta Interaktif WebGL dan Kontrol Layer Spasial

- **Kategori:** Page Development
- **Prioritas:** Critical
- **Estimasi:** 8 Story Points (~3–4 hari)
- **Dependencies:** FE-02, FE-03, FE-04

## Deskripsi Pekerjaan
Membangun kanvas peta interaktif menggunakan MapLibre GL JS dan overlay Deck.gl yang mampu merender layer vektor (batas kelurahan/AOI, jaringan sungai & bottleneck, TPS eksisting, TPS rekomendasi untuk `S1`/`S3`, isochrone, selokan) serta layer raster DEMNAS (COG tile), dilengkapi pengalih basemap, panel kontrol layer, legenda mengambang, skala peta, dan tooltip interaktif.

## Tujuan Pekerjaan
Menghadirkan media eksplorasi spasial berkinerja tinggi yang mampu memuat data SHP/PostGIS dan DEMNAS secara halus di browser tanpa membekukan UI.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat melihat keterkaitan spasial antara topografi (DEMNAS), jaringan sungai, area rawan/bottleneck, dan cakupan TPS secara jernih serta menyalakan/mematikan layer sesuai kebutuhan analisis.
- **Bagi administrator atau pengelola:** Layer spasial dapat disajikan secara bertingkat (zoom-dependent) tanpa perlu mengirimkan file GeoJSON raksasa ke klien.
- **Bagi sistem atau pengembangan aplikasi:** Menyediakan kanvas WebGL tunggal yang siap ditumpangi layer animasi harian (`FE-07`) dan navigasi hasil pencarian (`FE-06`).

## Ruang Lingkup Pekerjaan (Scope)
- Integrasi MapLibre GL JS dengan `MapLibreOverlay` dari Deck.gl.
- Pengalih basemap: Terang/Topografi (default) dan Citra Satelit, dengan fallback warna latar aman jika tile basemap gagal dimuat (offline/timeout).
- Dukungan sumber layer:
  - Vektor (MVT atau GeoJSON saat mock mode): Batas Wilayah, Jaringan Sungai, Segmen Bottleneck Sungai, Selokan/Drainase, Isochrone TPS, Titik TPS Eksisting, Titik TPS Rekomendasi (`S1`, `S3`), Titik Hotspot/Risiko Rumah Tangga.
  - Raster (tile URL dari TiTiler/mock): Overlay elevasi DEMNAS dengan kontrol transparansi (*opacity slider*).
- Widget kontrol peta: Zoom In/Out, Reset Bearing/North, Scale Bar satuan meter/km, tombol *Fit to Region*, Panel Layer Control (toggle on/off + opacity), dan Floating Legend dinamis yang hanya menampilkan simbol layer yang aktif & memiliki data.
- Interaksi hover & klik pada fitur peta (sungai, TPS, bottleneck) menampilkan tooltip/popover dengan atribut utama.

## Acceptance Criteria
- [ ] Peta merender mulus dengan interaksi pan, zoom, dan rotate tanpa console error WebGL.
- [ ] Pengguna dapat mengganti basemap terang vs satelit serta menyalakan/mematikan setiap layer dan mengatur opacity layer DEMNAS.
- [ ] Jika skenario aktif tidak memiliki TPS rekomendasi (`S4`–`S7`) atau segmen sungai kosong, peta tidak crash dan legenda menyesuaikan tanpa entri rusak.
- [ ] Hover/klik pada TPS atau segmen sungai menampilkan tooltip dengan data akurat dan tidak terpotong di tepi layar.
- [ ] Jika tile basemap atau raster gagal dimuat, peta tetap interaktif dan menampilkan notifikasi peringatan non-blocking.

## Catatan Teknis
Gunakan satu instance MapLibre yang dibersihkan dengan benar pada `useEffect` cleanup (`map.remove()`). Sediakan custom hook atau ref controller (`useMapController`) untuk aksi imperatif seperti `fitBounds(bbox)` yang akan dipanggil oleh fitur pencarian (`FE-06`).

## Out of Scope
Animasi pergerakan harian (`FE-07`), pencarian wilayah (`FE-06`), dan konfigurasi server Martin/TiTiler di sisi backend.
