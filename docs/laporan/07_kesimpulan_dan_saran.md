# Bab 7 — Kesimpulan dan Saran Pengembangan

## 7.1 Kesimpulan

Berdasarkan hasil perancangan, implementasi, dan pengujian model `v2.3` (`S0`–`S7`) melalui 30 pengulangan Monte Carlo pada dua wilayah pilot di Kota Bandar Lampung, diperoleh kesimpulan berikut:

1. **Pipeline spasial generik berhasil mengintegrasikan data terbuka & topografi:** Seluruh tahapan dari prapemrosesan `Ina-Geoportal`, `DEMNAS`, `OSM`, dan Excel TPS (Fase 1), perhitungan jarak efektif berbobot tanjakan serta orientasi aliran sungai hulu→hilir (Fase 2), simulasi ABM `Mesa 3.5.4` (Fase 3), eksperimen Monte Carlo `paired seeds` (Fase 4), hingga dashboard interaktif `Streamlit` + ekspor QGIS `EPSG:4326` (Fase 5) berjalan terintegrasi tanpa ketergantungan pada satu lokasi tertentu.
2. **Tidak ada satu kebijakan tunggal yang optimal untuk semua tipologi kawasan:**
   * Pada wilayah padat dengan kapasitas TPS memadai (**Kel. Kedaton**, `0` *overflow*), **perluasan layanan gerobak (`S4`)** adalah intervensi paling efektif, menurunkan sampah ke sungai sebesar **`70,90% ± 3,16%`** (`2.341,10 kg` $\rightarrow$ `680,84 kg`), sedangkan percepatan angkut (`S2`) tidak memberikan dampak (`0,00%`).
   * Pada wilayah perumahan dengan TPS terbatas (**Kel. Jagabaya II**, `3.975,3` *overflow* di `S0`), **kombinasi tambah TPS, percepatan angkut harian, dan edukasi (`S3`)** memberikan hasil terbaik dengan penurunan **`56,64% ± 3,88%`** (`3.274,75 kg` $\rightarrow$ `1.417,17 kg`), sedangkan perluasan gerobak saja (`S4`) hampir tidak berdampak (`0,14%`).
3. **Limpasan hujan (*washoff*) adalah faktor pengali risiko sungai terbesar:** Skenario hujan tanpa *trash rack* (`S5`) meningkatkan beban sampah sungai hingga **`19.387,04 kg` (`+726,99%`)** di Kedaton dan **`45.655,51 kg` (`+1.297,24%`)** di Jagabaya II. Di Kedaton, kombinasi gerobak + *trash rack* (`S7`) mampu menekan beban musim hujan hingga tetap **11,21% di bawah baseline kering (`S0`)**.
4. **Normalisasi skala risiko global krusial untuk analisis visual:** Memakai skala maksimum global lintas skenario (`S0`–`S7`) pada `bottleneck_map` memperlihatkan secara jelas lonjakan segmen sungai berstatus `Critical` pada `S5` dibandingkan kondisi aman (`Low`) pada `S0`–`S4`.

---

## 7.2 Rekomendasi Kebijakan

* **Untuk kawasan tipe `dense` (seperti Kel. Kedaton):** Prioritaskan perluasan layanan gerobak/*door-to-door* (`S4`) dan pemasangan *trash rack* di segmen sungai hilir (`S7`) sebelum menambah jadwal truk pengangkut.
* **Untuk kawasan tipe `residential` dengan TPS kritis (seperti Kel. Jagabaya II):** Prioritaskan **penambahan kapasitas/jumlah TPS** dan **percepatan pengangkutan harian** (`S1`/`S3`) terlebih dahulu untuk menghilangkan *overflow*, kemudian lanjutkan dengan perluasan gerobak dan *trash rack*.

---

## 7.3 Saran Pengembangan Lanjutan

1. **Verifikasi Kapasitas TPS Lapangan:** Melakukan survei kapasitas aktual untuk 12 titik TPS di Kota Bandar Lampung yang masih bersatuan non-ton (termasuk TPS Kali Raman `"1 Container"` di Jagabaya II) agar estimasi *overflow* semakin presisi.
2. **Integrasi Data Kependudukan Per-Bangunan:** Mengganti nilai default `est_occupants = 4` dengan data WorldPop/HRSL atau pendataan RT/RW agar distribusi timbulan sampah lebih akurat secara spasial.
3. **Optimasi Skala Kota:** Meningkatkan metode *clustering* atau performa komputasi agar run penuh seluruh Kota Bandar Lampung (`146.249` rumah / `44.440` *Super-Agent*) dapat menjalankan Monte Carlo `S0`–`S7` secara efisien.
4. **Kalibrasi Empiris & Data Hidrologi:** Memvalidasi parameter *washoff*, bobot TPB, dan lokasi *bottleneck* dengan data survei perilaku warga, catatan pengangkutan DLH, serta data curah hujan harian BMKG setempat.
