# Bab 3 — Rumusan Masalah, Tujuan, Manfaat, dan Batasan Penelitian

## 3.1 Rumusan Masalah

1. Bagaimana merancang *pipeline* pemrosesan data spasial dan topografi (`DEMNAS` + `OpenStreetMap` + batas wilayah `Ina-Geoportal`) yang generik untuk menghitung jarak tempuh efektif berbobot kemiringan jalan (*slope-weighted network distance*) serta mengidentifikasi segmen sungai rawan sumbatan (*bottleneck*)?
2. Bagaimana memodelkan perilaku pembuangan sampah rumah tangga ke berbagai jalur (TPS, sungai, selokan, dan pembakaran) menggunakan *Agent-Based Modeling* (ABM) berbasis *Theory of Planned Behavior* (TPB) dengan mempertimbangkan pengaruh tetangga, kapasitas/limpahan TPS, layanan gerobak, dan dinamika hujan (*washoff*)?
3. Bagaimana efektivitas masing-masing skenario intervensi (`S0`–`S7`) dalam menurunkan volume sampah ke sungai, kejadian *overflow* TPS, serta risiko *bottleneck* sungai pada wilayah padat penduduk (**Kel. Kedaton**) dibandingkan wilayah perumahan (**Kel. Jagabaya II**)?

---

## 3.2 Tujuan Penelitian

1. Membangun *pipeline Full-Python* modular dan generik (Fase 0–5) yang mampu mengintegrasikan data batas wilayah, DEM, jaringan jalan, bangunan, sungai, dan TPS menjadi simulasi ABM dan peta risiko interaktif.
2. Menghitung jarak efektif berbobot tanjakan menuju TPS dan sungai, serta memetakan urutan aliran hulu→hilir dan kandidat segmen sungai rawan sumbatan.
3. Mengkuantifikasi dampak delapan skenario kebijakan (`S0`–`S7`) melalui simulasi Monte Carlo (`n = 30` pengulangan ber-*seed* berpasangan) pada dua wilayah pilot berbeda karakteristik.
4. Menyediakan dashboard web interaktif berbasis `Streamlit` + `Folium` + `Plotly` dan ekspor GeoJSON berstandar `EPSG:4326` (termasuk *isochrone* jangkauan TPS `50 m`, `100 m`, `200 m`) untuk mendukung pengambilan keputusan.

---

## 3.3 Manfaat Penelitian

* **Manfaat Teoritis / Akademis:** Memberikan kontribusi metodologis berupa integrasi *Theory of Planned Behavior* (TPB) ke dalam ABM spasial berbasis *slope-weighted network distance*, propagasi beban sampah hulu→hilir, dan mekanisme *washoff* drainase saat hujan.
* **Manfaat Praktis:** Membantu Pemerintah Daerah, Dinas Lingkungan Hidup (DLH), akademisi, maupun perangkat RT/RW dalam mengevaluasi lokasi penambahan TPS baru, efektivitas jadwal pengangkutan, perluasan layanan gerobak, dan pemasangan *trash rack* berbasis data kuantitatif sebelum investasi fisik dilakukan.

---

## 3.4 Batasan Penelitian

1. **Cakupan Data Terbuka:** Jaringan jalan, bangunan, dan sungai bersumber dari OpenStreetMap (OSM). Wilayah atau gang yang belum terpetakan di OSM menghasilkan bangunan berstatus `isolated` ($> 50\text{ m}$ dari node jalan), yang ditangani dengan *offset* Euclidean $\times 1{,}3$.
2. **Asumsi Jumlah Penghuni:** Apabila atribut kependudukan per bangunan belum tersedia, pipeline memakai nilai default `est_occupants = 4` orang/bangunan dengan timbulan `0,625 kg/orang/hari` (`2,5 kg/rumah/hari`).
3. **Kapasitas TPS Non-Ton:** Pada data `Profil_TPS_Bandar_Lampung.xlsx`, TPS yang mencantumkan kapasitas bersatuan non-ton (seperti `"1 Container"` pada TPS Kali Raman di Jagabaya II) memakai kapasitas default `1.000 kg` dan ditandai `kapasitas_terbaca = false`.
4. **Di Luar Cakupan (*Out-of-Scope*):** Sistem tidak memodelkan *Early Warning System* (EWS) banjir berbasis debit air *real-time* maupun pemodelan kualitas air/kimia tanah seperti HEC-RAS atau SWAT.
5. **Skala Pengujian Pilot:** Analisis mendalam Monte Carlo `v2.3` (`S0`–`S7`) difokuskan pada dua kelurahan pilot (`Kedaton` 559 rumah dan `Jagabaya II` 2.629 rumah); data seluruh Kota Bandar Lampung (`146.249` rumah / `44.440` *Super-Agent*) baru diproses hingga tahap spasial (Fase 2).
