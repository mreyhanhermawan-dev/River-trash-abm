# Laporan Proyek: Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial (Model v2.3)

Laporan ini disusun dalam **7 bab terpisah** yang seluruh analisis dan pembahasannya mengacu pada implementasi aktual dan data hasil simulasi **Model `v2.3` (Skenario `S0`–`S7`)** pada dua wilayah pilot di Kota Bandar Lampung: **Kelurahan Kedaton (`dense`)** dan **Kelurahan Jagabaya II (`residential`)**.

## Daftar Isi

1. [Bab 1 — Penjelasan Setiap Fase Proyek](01_penjelasan_fase.md)
   Menjelaskan secara rinci apa yang dikerjakan pada Fase 0 sampai Fase 6, arsitektur modul, input–proses–output, dan transisi ke model `v2.3`.
2. [Bab 2 — Latar Belakang](02_latar_belakang.md)
   Menjelaskan urgensi permasalahan pembuangan sampah rumah tangga ke sungai di perkotaan dan relevansi pendekatan berbasis spasial, topografi (`DEMNAS`), serta *Agent-Based Modeling* (ABM).
3. [Bab 3 — Rumusan Masalah, Tujuan, Manfaat, dan Batasan Penelitian](03_rumusan_tujuan_manfaat_batasan.md)
   Merumuskan pertanyaan penelitian, tujuan yang hendak dicapai, manfaat teoritis maupun praktis, serta batasan sistem dan ruang lingkup studi.
4. [Bab 4 — Tinjauan Pustaka dan Kebaruan Penelitian](04_tinjauan_pustaka.md)
   Menyajikan landasan teori *Theory of Planned Behavior* (TPB), studi ABM pengelolaan sampah sebelumnya, serta tabel perbandingan kebaruan terhadap penelitian terdahulu.
5. [Bab 5 — Metode Penelitian](05_metode_penelitian.md)
   Menjelaskan sumber data, kontrak data, prapemrosesan Auto-UTM dan `DEMNAS`, model matematis `v2.3`, desain 8 skenario (`S0`–`S7`), eksperimen Monte Carlo (`n = 30`, *paired seeds*), serta evaluasi GIS dan dashboard.
6. [Bab 6 — Pembahasan dan Hasil](06_pembahasan_dan_hasil.md)
   Menyajikan seluruh hasil kuantitatif aktual `v2.3` (`S0`–`S7`) pada kedua pilot, perbandingan beban sampah sungai dan *overflow*, profil risiko *bottleneck* sungai berskala global, serta interpretasi temuan.
7. [Bab 7 — Kesimpulan dan Saran Pengembangan](07_kesimpulan_dan_saran.md)
   Menyimpulkan temuan utama yang menjawab rumusan masalah, rekomendasi kebijakan per tipologi wilayah, dan saran pengembangan lanjutan.

---

## Ringkasan Dataset Acuan (`v2.3`)

| Pilot | Folder Data | Tipe Wilayah (`zone_type`) | Jumlah Rumah Tangga | TPS Eksisting | Segmen Sungai Mengalir | Jumlah Skenario | Pengulangan Monte Carlo |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: |
| **Kel. Kedaton** | `data/processed_pilot_dense_v2.3/` | `dense` | 559 | 2 (`@4.000 kg`) | 49 | `S0`–`S7` | 30 |
| **Kel. Jagabaya II** | `data/processed_pilot_residential_v2.3/` | `residential` | 2.629 | 1 (`1.000 kg` default) | 13 | `S0`–`S7` | 30 |
