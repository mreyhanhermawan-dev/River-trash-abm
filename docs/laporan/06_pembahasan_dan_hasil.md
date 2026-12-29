# Bab 6 — Pembahasan dan Hasil

Seluruh angka pada bab ini diambil langsung dari output eksperimen **Model `v2.3` (`n = 30` run Monte Carlo × `30` hari)** pada folder `data/processed_pilot_dense_v2.3/` (**Kel. Kedaton**) dan `data/processed_pilot_residential_v2.3/` (**Kel. Jagabaya II**).

---

## 6.1 Profil Spasial Dua Wilayah Pilot

| Indikator Spasial | Kel. Kedaton (`dense`) | Kel. Jagabaya II (`residential`) |
| :--- | ---: | ---: |
| CRS UTM Lokal | `EPSG:32748` | `EPSG:32748` |
| Cakupan `DEMNAS` (`has_dem`) | `True` | `True` |
| Node / Edge Graf Jalan | 328 / 766 | 251 / 610 |
| Jumlah Rumah Tangga (Agen) | 559 (`0` *Super-Agent*) | 2.629 (`0` *Super-Agent*) |
| Rumah `isolated` ($> 50\text{ m}$ dari jalan) | 118 (21,1%) | 368 (14,0%) |
| Segmen Sungai Mengalir | 49 | 13 |
| TPS Eksisting | 2 (`@4.000 kg`) | 1 (`1.000 kg` default) |
| TPS `isolated` / Jarak *snap* maks | 0 / `48,57 m` | 0 / `31,07 m` |
| Waktu Eksekusi Fase 2 (`duration_s`) | `2,05 s` | `4,56 s` |

Titik rekomendasi TPS baru hasil algoritma *greedy iteratif* (`S1`/`S3`):
* **Kel. Kedaton:** `TPS-NEW-01` (`hotspot_score = 17,12`, `1.000 kg`) dan `TPS-NEW-02` (`hotspot_score = 13,51`, `1.000 kg`).
* **Kel. Jagabaya II:** `TPS-NEW-01` (`hotspot_score = 8,87`, `1.000 kg`) dan `TPS-NEW-02` (`hotspot_score = 4,55`, `1.000 kg`).

---

## 6.2 Hasil Monte Carlo (`S0`–`S7`) — Kel. Kedaton (`dense`)

| Skenario | Sampah ke Sungai ($\text{kg}$, $\mu \pm \sigma$) | `CI95` Sungai | Sampah ke TPS ($\text{kg}$) | Pangsa ke Sungai | *Overflow* | Reduksi vs `S0` ($\mu \pm \sigma$) |
| :---: | :---: | :---: | ---: | ---: | ---: | :---: |
| **`S0`** | `2.341,10 ± 113,64` | `40,67` | `11.431,04` | `17,00%` | `0,0` | `0,00% ± 0,00%` |
| **`S1`** | `2.143,57 ± 107,60` | `38,50` | `12.450,80` | `14,69%` | `0,0` | `+8,24% ± 6,20%` |
| **`S2`** | `2.341,10 ± 113,64` | `40,67` | `11.431,04` | `17,00%` | `0,0` | `0,00% ± 0,00%` |
| **`S3`** | `1.898,31 ± 106,55` | `38,13` | `15.257,82` | `11,07%` | `0,0` | `+18,81% ± 4,74%` |
| **`S4`** | **`680,84 ± 79,04`** | `28,29` | **`32.629,63`** | **`2,04%`** | `0,0` | **`+70,90% ± 3,16%`** |
| **`S5`** | `19.387,04 ± 3.787,81` | `1.355,45` | `11.464,04` | `62,29%` | `0,0` | **`-726,99% ± 149,45%`** |
| **`S6`** | `6.607,61 ± 967,03` | `346,05` | `11.502,79` | `36,31%` | `0,0` | `-182,01% ± 36,92%` |
| **`S7`** | `2.080,90 ± 307,45` | `110,02` | `32.853,38` | `5,95%` | `0,0` | `+11,21% ± 11,57%` |

*(Catatan: tanda positif pada kolom Reduksi berarti sampah ke sungai berkurang; tanda negatif berarti meningkat dibanding `S0`.)*

---

## 6.3 Hasil Monte Carlo (`S0`–`S7`) — Kel. Jagabaya II (`residential`)

| Skenario | Sampah ke Sungai ($\text{kg}$, $\mu \pm \sigma$) | `CI95` Sungai | Sampah ke TPS ($\text{kg}$) | Pangsa ke Sungai | *Overflow* | Reduksi vs `S0` ($\mu \pm \sigma$) |
| :---: | :---: | :---: | ---: | ---: | ---: | :---: |
| **`S0`** | `3.274,75 ± 153,81` | `55,04` | `16.000,00` | `16,98%` | `3.975,3` | `0,00% ± 0,00%` |
| **`S1`** | `2.134,74 ± 173,29` | `62,01` | `39.793,87` | `5,09%` | `3.010,6` | **`+34,72% ± 5,51%`** |
| **`S2`** | `3.040,22 ± 134,58` | `48,16` | `30.000,00` | `9,20%` | `3.312,3` | `+6,99% ± 5,52%` |
| **`S3`** | **`1.417,17 ± 111,07`** | `39,75` | **`66.408,00`** | **`2,09%`** | **`2.911,7`** | **`+56,64% ± 3,88%`** |
| **`S4`** | `3.263,24 ± 126,84` | `45,39` | `16.000,00` | `16,94%` | `4.121,2` | `+0,14% ± 6,10%` |
| **`S5`** | `45.655,51 ± 9.590,75` | `3.432,01` | `16.000,00` | `73,40%` | `3.981,8` | **`-1.297,24% ± 296,42%`** |
| **`S6`** | `13.920,79 ± 2.417,24` | `865,00` | `16.000,00` | `46,18%` | `3.981,1` | `-325,95% ± 75,05%` |
| **`S7`** | `13.829,88 ± 2.436,65` | `871,94` | `16.000,00` | `46,01%` | `4.124,4` | `-323,21% ± 75,96%` |

---

## 6.4 Distribusi Risiko *Bottleneck* Sungai (Skala Global `S0`–`S7`)

Setelah normalisasi skor risiko diubah ke **skala maksimum global lintas skenario (`S0`–`S7`)**, perbedaan beban sungai terlihat tajam di peta:

| Skenario | Kedaton: `cum_max` (kg) | Kedaton: `risk_score_max` | Kedaton: Distribusi Level | Jagabaya II: `cum_max` (kg) | Jagabaya II: `risk_score_max` | Jagabaya II: Distribusi Level |
| :---: | ---: | ---: | :--- | ---: | ---: | :--- |
| **`S0`** | `426,3` | `0,0639` | `Low: 49` | `885,0` | `0,0296` | `Low: 13` |
| **`S1`** | `411,2` | `0,0617` | `Low: 49` | `697,4` | `0,0234` | `Low: 13` |
| **`S2`** | `426,3` | `0,0639` | `Low: 49` | `808,2` | `0,0271` | `Low: 13` |
| **`S3`** | `389,4` | `0,0584` | `Low: 49` | `581,6` | `0,0195` | `Low: 13` |
| **`S4`** | **`115,7`** | **`0,0174`** | `Low: 49` | `864,2` | `0,0289` | `Low: 13` |
| **`S5`** | **`6.667,1`** | **`1,0000`** | `Low: 40, Med: 1, High: 3, Crit: 5` | **`29.859,9`** | **`1,0000`** | `Low: 12, Crit: 1` |
| **`S6`** | `1.752,6` | `0,2629` | `Low: 47, Med: 2` | `8.033,3` | `0,2690` | `Low: 12, Med: 1` |
| **`S7`** | `552,4` | `0,0828` | `Low: 49` | `7.979,6` | `0,2672` | `Low: 12, Med: 1` |

---

## 6.5 Pembahasan & Analisis Kritis

1. **Strategi paling efektif sangat bergantung pada kapasitas TPS eksisting:**
   * Di **Kel. Kedaton (`dense`)**, 2 TPS eksisting (`@4.000 kg`) tidak pernah penuh (`0` *overflow*). Karena masalah utamanya adalah akses dan kebiasaan, **perluasan layanan gerobak (`S4`)** memberikan penurunan paling besar (**`-70,90%`**), sedangkan percepatan angkut (`S2`) tidak mengubah hasil (`0,00%`).
   * Di **Kel. Jagabaya II (`residential`)**, 1 TPS eksisting (`1.000 kg` default) mengalami *overflow* masif (`3.975,3` kejadian di `S0`). Karena TPS menjadi *bottleneck* fisik, `S4` saja hampir tidak berpengaruh (**`-0,14%`**, *overflow* justru naik ke `4.121,2`). Sebaliknya, **kombinasi tambah TPS + angkut harian + edukasi (`S3`)** menghasilkan penurunan terbaik (**`-56,64%`**), diikuti penambahan TPS saja (`S1`, **`-34,72%`**).
2. **Dampak ekstrem hujan (*washoff*) terhadap beban sungai:**
   * Pada skenario hujan stokastik tanpa perlindungan (`S5`), sampah yang sebelumnya tertahan di selokan tersapu masuk ke sungai sehingga beban sungai melonjak **`+726,99%`** di Kedaton (`19.387,04 kg`) dan **`+1.297,24%`** di Jagabaya II (`45.655,51 kg`).
3. **Efektivitas mitigasi *trash rack* dan gerobak saat musim hujan:**
   * Pemasangan *trash rack* (`S6`) memangkas lonjakan `S5` sebesar ~66% di Kedaton (`19.387 kg` $\rightarrow$ `6.608 kg`) dan ~70% di Jagabaya II (`45.656 kg` $\rightarrow$ `13.921 kg`).
   * Ketika *trash rack* digabungkan dengan perluasan gerobak (`S7`) di **Kedaton**, total sampah sungai tetap **lebih rendah `11,21%` dibanding baseline kering `S0`**, meskipun dalam kondisi hujan! Di **Jagabaya II**, efek `S7` tertahan oleh *overflow* TPS (`4.124,4` kejadian), membuktikan bahwa **kapasitas TPS adalah prasyarat utama**.
