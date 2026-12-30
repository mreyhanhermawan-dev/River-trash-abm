# Product Requirements Document (PRD)

## Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial

**Versi:** 2.3 (Research Prototype — drain per wilayah, mass balance harian, flush visual `C_sungai`, S0–S7)

**Status:** Siap Implementasi / Eksperimental (Research Prototype)

**Arsitektur Wilayah:** Sistem Generik (*Location-Agnostic*) dengan 2 Lokasi Studi Kasus (*Pilot*)

---

## 1. Ringkasan Eksekutif & Latar Belakang

### 1.1 Masalah

Pembuangan sampah rumah tangga ke sungai di wilayah perkotaan tidak hanya berasal dari warga bantaran sungai (*Direct Dumping*), melainkan juga dari warga zona dalam yang membuang ke selokan/tumpukan liar lalu hanyut saat hujan (*Indirect Leakage*). Keputusan rumah tangga dipengaruhi oleh interaksi kompleks antara aksesibilitas spasial (jarak, kemiringan jalan, dan layanan gerobak), kapasitas TPS, serta norma sosial dan kebersihan lingkungan sekitar.

### 1.2 Tujuan Proyek

1. Membangun alur kerja (*workflow*) dan *engine* simulasi generik yang dapat diterapkan di wilayah mana saja dengan mengganti data input spasial serta profil parameter zona lokalnya.
2. Mensimulasikan perilaku pembuangan sampah rumah tangga menggunakan **Model Keputusan 2-Tahap (*Nested Decision*)**: Tahap 1 memilih jalur Resmi (`TPS/Gerobak`) vs. `Informal`, dan Tahap 2 memilih lokasi informal (`SUNGAI`, `SELOKAN`, atau `BAKAR`) berbasis **Softmax** sesuai jarak efektif berbobot tanjakan (*slope-weighted distance*).
3. Memisahkan kontribusi **Direct Dumping**, **Indirect Leakage** (*wash-off* selokan & luberan TPS saat hujan), dan **Trapped Drainage Waste** dengan jaminan **konservasi massa (*mass balance*)** setiap hari.
4. Memisahkan efek intervensi infrastruktur (penambahan TPS, jadwal angkut, gerobak) dari efek cuaca hujan melalui desain skenario terpisah (`S0`–`S4` kering, `S5`–`S7` hujan).
5. Menerapkan model pada 2 lokasi studi kasus (*Pilot*) dengan output tersimpan di folder terpisah `*_v2.3` (tanpa menimpa baseline v1.5).

---

## 2. Ringkasan 12 Keputusan Desain Final (v2.3)

| No | Aspek | Keputusan Desain Final (v2.3) |
| :--- | :--- | :--- |
| **1** | **Struktur Keputusan** | **Model 2-Tahap (*Nested Decision*):** Tahap 1 Sigmoid (`Resmi` vs. `Informal`), Tahap 2 Softmax (`SUNGAI`, `SELOKAN`, `BAKAR`) — bebas *Dynamic Choice Set Bias*. |
| **2** | **Fallback Selokan Per-Wilayah** | Jika `drains.parquet` kosong atau `osm_drain_coverage < 0.50`, seluruh wilayah memakai **proxy** (`10 m` untuk non-isolated, `min(snap, 30 m)` untuk isolated). Jika `>= 0.50`, seluruh wilayah memakai OSM (`d_eff_drain_osm`) tanpa cutoff lompat ke 10 m; isolated/tak terjangkau tetap fallback ke `Euclidean * 1.3`. |
| **3** | **Overflow TPS & `last_action_shares`** | Kegagalan formal (TPS penuh + overflow) tetap dicatat sebagai aksi terpisah `tps_overflow`, tetapi pada `last_action_shares` digabung ke kunci `"tps"` (sama-sama upaya jalur formal). Efek negatif luberan tetap tercermin lewat penalti PBC individu dan kenaikan `C_lokal` dari `tps_overflow_pile_kg`. |
| **4** | **Layanan Gerobak** | Atribut `has_door_to_door` membuat jarak jalan kaki `d_eff_tps = 0`; gerobak tetap menyetor ke `TPSAgent` terdekat. |
| **5** | **Kekotoran Lingkungan** | `C_lokal` didefinisikan dari stok drain per agen + tetangga ≤40 m + `tps_overflow_pile_kg` TPS ≤40 m; `C_sungai` memakai `river_visual_load_kg` (bukan kumulatif mentah) dengan flush harian. |
| **6** | **Skema Catchment** | `catchment_source` bernilai `dem_elevation_proxy`, `road_flat_proxy`, atau `unconnected`; semuanya adalah proksi jarak jaringan & beda elevasi, bukan konektivitas hidrolis gorong-gorong nyata. |
| **7** | **Super-Agent** | `weight` harus integer ≥1; keputusan dibagi dengan `Binomial` (Tahap 1) + `Multinomial` (Tahap 2). `tps_overflow` digabung ke `"tps"` dalam `last_action_shares`. |
| **8** | **Adaptasi & Default Hujan** | `rain_mode` ∈ {"off", "stochastic", "constant"}; default `"off"` (baseline kering). |
| **9** | **Skenario Terpisah** | `S0`–`S4` kering, `S5`–`S7` hujan. |
| **10** | **Output & Metrik** | `mean_sn` adalah alias `mean_sn_formal`; kolom tambahan `mean_sn_formal`, `mean_sn_river`, `mean_sn_drain`. |
| **11** | **Rekomendasi TPS** | "Optimasi TPS" diganti menjadi **Rekomendasi kandidat titik TPS berbasis heuristik greedy hotspot**; p-median/MCLP ditulis sebagai pengembangan lanjasan. |
| **12** | **Neraca Massa Harian** | Ada ledger mass balance per hari, tick order tetap, dan flush visual untuk `C_sungai`; stok awal tong didefinisikan via `randomize_initial_storage`. |

---

## 3. Ruang Lingkup Proyek (*Scope Management*)

### ✅ In-Scope (Fokus Utama v2.3)

* Desain model generik (*reusable*).
* Analisis spasial, drainase, dan kontur DEMNAS.
* Simulasi dinamis ABM v2.3 (nested decision, overflow pile, door-to-door, wash-off, super-agent, visual flush).
* Dashboard & ekspor GIS.
* Studi kasus 2 pilot (Kedaton = padat, Jagabaya II = perumahan) dengan output di folder terpisah `*_v2.3`.

### ❌ Out-of-Scope

* Early Warning System (EWS) skala penuh berbasis debit air hulu *real-time* dan hidraulika 2D.
* Pemodelan kualitas air, kimia tanah, dan dampak ekosistem biologis (HEC-RAS/SWAT).

---

## 4. Kebutuhan Data & Kontrak Data (*Data Contract*)

| Layer Input | Tipe Geometri / Format | Kolom Wajib | Keterangan |
| :--- | :--- | :--- | :--- |
| `aoi.geojson` | Polygon/MultiPolygon | `region_name`, `zone_type` | `zone_type`: `"dense"`, `"residential"`. |
| `dem.tif` | Raster (GeoTIFF) | Band 1: elevasi (`float32`) | Opsional (*fallback* medan datar. |
| `buildings.geojson` | Polygon/Point | `building_id`, `est_occupants` | Default `est_occupants = 4`. |
| `roads.geojson` | LineString | `road_id`, `highway`, `length_m` | Termasuk gang/jalan setapak (`walk`). |
| `rivers.geojson` | LineString/Polygon | `river_id`, `river_name` | Badan air utama target direct dumping & bottleneck. |
| `drains.parquet` *(opsional)* | LineString | `drain_id`, `waterway`, `geometry` | Hasil fetch OSM `waterway=drain|ditch`; boleh kosong berskema. |
| `tps_points.geojson` | Point | `tps_id`, `capacity_kg`, `pickup_interval` | Titik TPS eksisting atau kandidat. |

**Aturan Preprocessing:**
1. **Auto-CRS** ke UTM lokal.
2. **Fallback drain per wilayah** (lihat §5).
3. **Snapping** bangunan & TPS ke node jalan terdekat (maks 50 m; di atas itu `isolated = True`).

---

## 5. Preprocessing & Fallback Per-Wilayah

### 5.1 Hitung `d_eff_drain_osm`
- Snap titik drain ke node graf.
- Jalankan Multi-Source Dijkstra dari titik drain ke rumah (pakai jarak jaringan jalan).
- Untuk `isolated`, gunakan Euclidean × `isolated_factor` (`1.3`) sebagai fallback.

### 5.2 Aturan region-level `drain_source`
Hitung `osm_drain_coverage = proporsi rumah non-isolated dengan `d_eff_drain_osm <= 50 m` (jika `drains.parquet` kosong, coverage = 0).

- Jika `drains.parquet` kosong atau `osm_drain_coverage < 0.50`:
  - `region_drain_mode = "proxy"`
  - Seluruh wilayah memakai proxy: `d_eff_selokan = 10.0 m` untuk rumah non-isolated; `min(snap_distance_m, 30.0)` untuk `isolated`.
  - `drain_source = "proxy"` untuk semua agen.
- Jika `osm_drain_coverage >= 0.50`:
  - `region_drain_mode = "osm"`
  - Gunakan `d_eff_drain_osm` langsung untuk rumah non-isolated (tanpa cutoff lompat ke 10 m).
  - Rumah isolated atau yang tidak terjangkau ke drain OSM tetap fallback ke `Euclidean * 1.3`.

### 5.3 `C_lokal`
Untuk setiap agen `i`:
`W_lokal_i(t) = drain_stock_i(t) + sum(drain_stock_j for tetangga j dengan jarak Euclidean <= 40 m) + sum(tps_overflow_pile_kg untuk TPS dengan jarak Euclidean <= 40 m)`

`C_lokal_i(t) = clip(W_lokal_i(t) / local_dirty_ref_kg, 0, 1)`

### 5.4 Catchment & `catchment_source`
`catchment_source` memakai tiga nilai eksplisit:

- `dem_elevation_proxy`: `has_dem == True`, elevasi titik > elevasi segmen sungai terdekat, dan jarak ≤500 m; `drain_slope_proxy = max(0.0, (elev_point - elev_river) / max(d_net, 1.0))`.
- `road_flat_proxy`: fallback saat `has_dem == False` atau area datar (`elev_point <= elev_river`); `drain_slope_proxy = 0.0`.
- `unconnected`: tidak ada sungai atau jarak >500 m; `target_river_segment_id = None`.

Semua ini adalah proksi jarak jaringan & beda elevasi, bukan bukti konektivitas hidrolis gorong-gorong.

---

## 6. Spesifikasi Model Matematis (ABM v2.3)

### 6.1 Model Keputusan 2-Tahap

Bobot pilar TPB `(w1, w2, w3)` sama untuk Tahap 1 dan Tahap 2 (`sum = 1`, default `0.30, 0.30, 0.40`).

#### Tahap 1: Resmi vs. Informal (Sigmoid)

`I_formal = w1*ATT + w2*SN_formal + w3*PBC_TPS`

`P(Formal) = 1 / (1 + exp(-k*(I_formal - theta)))`

- Jika tidak ada TPS (`d_eff_tps == inf`): `P(Formal) = 0.0`.
- Jika `has_door_to_door == True`: `PBC_TPS = 1.0 * S_TPS * rho_pen`.
- Jika antar mandiri: `PBC_TPS = exp(-d_eff_tps / lambda_tps) * S_TPS * rho_pen`.

#### Tahap 2: Lokasi Informal (Softmax)

Pilihan valid:
- `river`: hanya aktif jika `d_eff_sungai <= d_max_river_m` (default 200 m).
- `drain`: selalu aktif.
- `burn`: aktif jika `allow_burning == True`.

Probabilitas dengan *log-sum-exp trick*.

### 6.2 Norma Sosial dengan Recency Decay & Indeks Kekotoran

1. Tetangga aktif jika `last_action_day is not None` dan `age = day - last_action_day <= norm_action_memory_days`. Bobot: `omega_j = weight_j * 0.5^(age_j / half_life)`.
2. Proporsi aksi:
   `f_a = sum(omega_j * last_action_shares_j[a]) / sum(omega_j)` untuk tetangga aktif.
3. Cold-start / tanpa tetangga aktif: `f_tps = 0.50`, sisanya dibagi rata ke opsi informal yang aktif.
4. `SN_formal = clip(f_tps - alpha*C_env, 0, 1)`
5. `SN_river = clip(f_river + alpha*C_sungai, 0, 1)`
6. `SN_drain = clip(f_drain + alpha*C_lokal, 0, 1)`
7. `SN_burn = clip(f_burn, 0, 1)`

`C_env = max(C_sungai, C_lokal)` jika `d_eff_sungai <= 200 m`, selain itu `C_lokal`.

### 6.3 `C_sungai` & Visual Flush

- `river_waste_cumulative_kg[s]` adalah kumulatif massa (untuk mass balance & bottleneck).
- `river_visual_load_kg[s]` adalah load visual (khusus C_sungai).
- Setiap hari: `V_s(t) = (1 - river_visual_flush_rate) * V_s(t-1) + W_river_in_s(t)`, dengan `river_visual_flush_rate` default 0.15.
- `C_sungai_i = clip(river_visual_load_kg[nearest_river_segment_id_i] / dirty_ref_kg_per_segment, 0, 1)`; 0.0 jika `nearest_river_segment_id_i is None`.

### 6.4 Urutan Tick Harian & Mass Balance

1. **Pickup TPS** (jika `day > 0 and day % pickup_interval == 0`): kosongkan `current_load_kg` → `tps_collected_cum`; bersihkan `tps_overflow_pile_kg * overflow_cleanup_ratio` → `overflow_collected_cum`.
2. **Akumulasi & disposal agen**: tambahkan `daily_waste_kg` ke `current_waste_kg`; jika memenuhi kapasitas, jalankan keputusan 2-tahap, bagi volume via Binomial/Multinomial, reset `current_waste_kg = 0.0`.
3. **Hujan & wash-off** (jika `R_rain(day) > 0`): dari `drain_stock_kg` dan `tps_overflow_pile_kg`; potong dengan `trash_rack_efficiency`; sisanya masuk sungai (`indirect_washoff_cum`).
4. **Visual decay & update norma**: jika `day > 0 and day % norm_update_interval_days == 0`, update `C_sungai`, `C_lokal`, `SN`, dan adaptive attitude. Jika `drain_cleanup_rate > 0`, aplikasikan decay stok drain.
5. **Verifikasi mass balance & telemetri**.

`overflow_cleanup_ratio` di-clip ke `[0, 1]`.

### 6.5 Stok Awal
- `initial_home_storage_kg = sum(initial current_waste_kg)`; setiap rumah menginisialisasi `current_waste_kg` dari `Uniform(0, storage_capacity_kg)` jika `randomize_initial_storage: True`; jika `False`, semua 0.0.
- `initial_tps_bin = initial_tps_overflow_pile = initial_drain_stock = 0.0`.

### 6.6 Persamaan Massa Harian

`sum_i W_init_home_i + W_init_tps_bin + W_init_overflow_pile + W_init_drain_stock + sum_{k=1..t} W_gen(k)`

= `W_tps_collected + W_tps_in_bin + W_overflow_collected + W_overflow_pile_rem + W_direct_river + W_indirect_washoff + W_trash_rack_captured + W_drain_stock_rem + W_burned + sum_i W_home_storage_i`

---

## 7. Kontrak Skema Output v2.3

### `sim_daily` / `mc_daily`
Kolom wajib:
`day, direct_river_waste_kg, indirect_washoff_kg, river_waste_total_kg, waste_to_tps_official_kg, tps_overflow_added_kg, tps_overflow_pile_kg, tps_overflow_collected_kg, drain_disposed_kg, trapped_drain_stock_kg, trash_rack_captured_kg, burned_waste_kg, rain_intensity, mean_p_formal, mean_sn_formal, mean_sn_river, mean_sn_drain`

### `sim_events.parquet`
Setiap baris: `(day, agent_id, action, house_count, waste_kg, x, y)` dengan aksi: `tps`, `tps_overflow`, `river`, `drain`, `burn`.

### `households_spatial.parquet` kolom tambahan
`d_eff_selokan, drain_source, drain_target_river_segment_id, catchment_source, drain_slope_proxy`

`catchment_source` memakai: `dem_elevation_proxy`, `road_flat_proxy`, `unconnected`.

### Nilai `mean_sn`
`mean_sn = mean_sn_formal` (berbobot `weight`).

---

## 8. Skenario Eksperimen, Sensitivitas, & Keterbatasan

### 8.1 Skenario
- `S0`: Baseline kering
- `S1`: + TPS heuristik greedy, kering
- `S2`: Percepat angkut, kering
- `S3`: S1 + S2 + edukasi, kering
- `S4`: Perluasan gerobak saja, kering (tanpa trash rack)
- `S5`: Baseline + hujan
- `S6`: Baseline + hujan + trash rack 0.75
- `S7`: Gerobak + trash rack + hujan

### 8.2 Sensitivitas
| Parameter | Nilai Default | Uji |
| :--- | :--- | :--- |
| `attitude_mean` | dense 0.45 / residential 0.65 | ±0.10 |
| `sigmoid_theta` | 0.5 | ±0.10 |
| `w3_pbc` | 0.4 | ±0.10 |
| `waste_per_occupant_kg` | 0.625 | ±0.125 |
| `storage_capacity_kg` | 7.5 | ±1.5 |
| `default_tps_capacity_kg` | 1000 | ±10% |
| `uphill_penalty_beta` | 5.0 | ±0.5 |
| `softmax_tau` | 6.0 | ±0.5 |
| `proxy_drain_road_m` | 10.0 | 10 / 50 / 150 m |
| `d_max_river_m` | 200.0 | 136 / 200 / 300 m |
| `door_to_door_coverage` | dense 0.10 / residential 0.70 | ±0.20 |
| `washoff_base_rate` | 0.40 | ±20% |
| `overflow_washoff_rate` | 0.25 | ±20% |
| `trash_rack_efficiency` | 0.0 | ±0.20 |
| `river_visual_flush_rate` | 0.15 | ±0.05 |
| `lambda_drain_m` | 50.0 | 25 / 50 / 100 m |
| `dirty_env_alpha` | 0.2 | ±0.1 |
| `dirty_ref_kg_per_segment` | 100.0 | ±20% |
| `local_dirty_ref_kg` | 50.0 | ±20% |
| `rain_probability_per_day` | 0.25 | 0.15 / 0.25 / 0.35 |
| `rain_intensity_min` | 0.3 | 0.2 / 0.3 / 0.4 |
| `rain_intensity_max` | 1.0 | 0.8 / 1.0 / 1.2 |

### 8.3 Keterbatasan Model (wajib ditampilkan)
- Drain per wilayah bisa berupa proxy; bukan konektivitas hidrolis gorong-gorong nyata.
- Catchment hanya proksi jarak jaringan & beda elevasi.
- `C_sungai` memakai visual load dengan flush; ini memecah loop positif tetapi mengubah interpretasi kotoran sungai.
- TPS dengan `kapasitas_terbaca=False` (mis. TPS Kali Raman 1000 kg vs timbulan 5 ton/hari) tetap perlu validasi lapangan.
- Parameter TPB, theta, k, rata-rata sikap adalah asumsi awal; tidak divalidasi tanpa survei.

---

## 9. Protokol Ringkas Observasi Lapangan

Data yang dibutuhkan untuk validasi:
- Survei perilaku pembuangan sampah (pemilihan aksi TPS/selokan/sungai/bakar per KK).
- Data timbulan, kapasitas, dan muatan TPS harian.
- Data drainase/selokan (atau pengakuan lapangan bahwa drain belum tersedia).
- Data DEM untuk menilai arah aliran sederhana.
- Perilaku kelorongan/ikatan tong rumah untuk memvalidasi `initial_home_storage` dan siklus pembuangan.

---

## 10. Status

**Status:** Siap Implementasi / Eksperimental (Research Prototype)
