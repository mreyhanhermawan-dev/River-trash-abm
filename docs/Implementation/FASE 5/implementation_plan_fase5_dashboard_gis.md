# Implementation Plan: Fase 5 — Dashboard Interaktif & Ekspor GIS

> **Status revisi:** Plan ini sudah diperbarui dengan hasil audit silang terhadap kode dan data aktual Fase 0–4 (model ABM, spatial network, pipeline, output pilot, `data/processed`, `data/processed_tanpa_dem`, serta versi library terpasang).
>
> **Status implementasi:** **SELESAI & TERVERIFIKASI (23 Desember 2026)** — `src/export/gis_exporter.py`, `src/export/run_export.py`, `app/dashboard.py`, dan `tests/test_export.py` (12 test) sudah diimplementasikan. `pytest -q -p no:cacheprovider` → **72 passed** (60 test Fase 0–4 + 12 test Fase 5). Ekspor manual 4 layer pada pilot dense S0/S1, pilot residential S1, `tanpa_dem`, dan `data/processed` menghasilkan JSON strict valid EPSG:4326 dengan filter skenario konsisten; simulasi live mengubah `d_eff_tps`/hasil tanpa menulis disk; server Streamlit headless terverifikasi sehat (`/_stcore/health` → `ok`).

## Goal Description

Mengimplementasikan **Fase 5** (`src/export/gis_exporter.py`, `src/export/run_export.py`, `app/dashboard.py`, dan `tests/test_export.py`) sesuai keputusan `/grill-me`, PRD v1.5, dan **kompatibilitas library aktual yang terpasang** (`streamlit 1.68.0`, `folium 0.20.0`, `streamlit-folium 0.28.1`, `plotly 7.2.0`).

### Keputusan Desain (Hasil `/grill-me` + Revisi Audit)

1. **Mode kerja Dashboard (`app/dashboard.py`):**
   - **Default:** memuat hasil *pre-computed* dari `data/processed_pilot_dense`, `data/processed_pilot_residential`, `data/processed_tanpa_dem`, `data/processed`, dan folder upload aktif di sesi berjalan. Dashboard harus tetap bisa dibuka untuk folder yang belum memiliki output Fase 3/4.
   - **Simulasi *live*:** sidebar berisi slider bobot TPB (`w1`, `w2`, `w3`), penalti tanjakan (`β`), kapasitas TPS, jadwal angkut, serta tombol **"Jalankan Simulasi Ulang"** (tidak dijalankan otomatis setiap geser slider).
     - Bobot TPB dinormalisasi ke jumlah `1.0` sebelum dipakai.
     - `β` **tidak** cukup dimasukkan ke `params`; jarak efektif harus dihitung ulang dengan `compute_spatial_distances()` pada salinan `households_spatial` (lihat Audit #12).
     - Kapasitas dan jadwal angkut **tidak** cukup diubah di `params`; nilai kolom `capacity_kg` dan `pickup_interval` pada GeoDataFrame TPS skenario harus diubah (lihat Audit #13).
     - Live run dieksekusi 1 run (`seed=42`, jumlah hari dari config/opsi UI), hasil disimpan di `st.session_state`, dan **tidak menimpa** file `sim_*`/`mc_*` di disk.
   - **Upload AOI/DEM baru:** diletakkan di tab/expander terpisah dan diproses di folder sementara terisolasi (`tempfile.mkdtemp()` / subfolder UUID), bukan folder bersama di dalam repo. Form menyediakan `region_name` dan `zone_type` (`dense`/`residential`) agar AOI polos tetap plug-and-play. Opsional: upload `tps_points.geojson`; bila tidak ada, pipeline dijalankan dengan 0 TPS sesuai edge case yang sudah didukung.
2. **Ekspor GIS (`gis_exporter.py`):**
   - 3 layer inti: `risk_map.geojson`, `recommended_tps.geojson`, `bottleneck_map.geojson`.
   - Plus **layer ke-4: `isochrones.geojson`** (zona jangkauan TPS `50 m`, `100 m`, `200 m` berbobot tanjakan dari graf efektif terbalik, menggunakan *edge/node buffer* di UTM lokal lalu reproyeksi ke `EPSG:4326`).
   - `recommended_tps.geojson` memuat **TPS eksisting + TPS rekomendasi** dengan skema seragam dan penanda `is_recommended`/`tps_type`/`active_in_scenario`.
   - `isochrones.geojson` mengikuti skenario: `S0`/`S2` memakai TPS eksisting; `S1`/`S3` memakai TPS eksisting + rekomendasi.
3. **Sumber `bottleneck_map.geojson`:**
   - Utama: `mc_river_bottleneck.parquet` (agregasi 30 run Monte Carlo per skenario, difilter sesuai `scenario`, default `S0`).
   - Fallback: `sim_river_bottleneck.parquet` (baseline 1 run Fase 3) → `river_bottleneck.parquet` (kandidat bottleneck Fase 2).
   - Jika file utama ada tetapi hasil filter skenario kosong, jangan diam-diam memakai skenario lain; kembalikan layer kosong ber-skema untuk skenario tersebut (lihat Audit #15).
4. **Perbandingan 2 Pilot:**
   - Sediakan **tab khusus perbandingan berdampingan** (`Kedaton` vs `Jagabaya II`) berisi tabel `mc_summary.csv` & grafik Plotly untuk siap dipakai di laporan akhir Fase 6.
   - Karena skala timbulan kedua pilot sangat berbeda, tampilkan perbandingan absolut **dan** persentase reduksi; beri guard bila file MC salah satu pilot tidak tersedia.
5. **Konsistensi skenario:**
   - Pilihan skenario di sidebar harus berlaku konsisten untuk peta bottleneck, layer TPS/isochrone, ekspor, dan tombol unduh. Jangan memakai file bottleneck `S0` untuk tampilan `S1`–`S3`.
   - `risk_map` adalah peta risiko **baseline single-run Fase 3** (atau proxy jarak bila Fase 3 belum dijalankan), bukan peta per-skenario Monte Carlo; labeli ini jelas di UI dan metadata.

```mermaid
flowchart LR
    DATA["data/processed*<br/>opsional: sim_households, households_spatial,<br/>tps, recommended_tps, road_network.graphml,<br/>mc_summary, mc_daily, mc_river_bottleneck,<br/>sim_river_bottleneck, river_bottleneck"] --> EXP["gis_exporter.py<br/>EPSG:4326 + sanitize NaN/Inf<br/>fallback per layer + isochrones 50/100/200 m"]
    EXP --> GJ["exports/*.geojson<br/>risk_map, recommended_tps,<br/>bottleneck_map, isochrones"]
    DATA --> DASH["app/dashboard.py<br/>Streamlit 1.68 + Folium 0.20 + Plotly 7.2"]
    EXP --> DASH
    DASH --> TAB1["Tab 1: Peta Interaktif"]
    DASH --> TAB2["Tab 2: Grafik Skenario (S0–S3)"]
    DASH --> TAB3["Tab 3: Perbandingan 2 Pilot"]
    DASH --> TAB4["Tab 4: Upload AOI/DEM & Unduh"]
```

---

## Audit Potensi Bug Fase 5 & Strategi Pencegahan (Agar Tidak 2× Kerja)

1. **[Tinggi] Infinite rerun loop pada `streamlit-folium 0.28.1`:**
   - Secara default `st_folium()` mengembalikan event *pan/zoom/click* setiap kali peta digeser → seluruh skrip Streamlit di-rerun terus menerus.
   - **Fix:** panggil `st_folium(m, key="peta_utama", height=560, returned_objects=[], use_container_width=True)` (atau `width=None`; pada `streamlit-folium 0.28.1` keduanya valid).
2. **[Tinggi] `inf` / `-inf` / `NaN` di GeoJSON:**
   - `households_spatial.parquet` dan `sim_households.parquet` dapat memiliki `d_eff_tps = inf` (contoh nyata: `data/processed_tanpa_dem`).
   - **Fix:** `sanitize_for_geojson(gdf)` menyalin GDF, mereproyeksi ke `EPSG:4326`, dan mengganti nilai non-finite pada kolom numerik menjadi `None` pada kolom object/nullable. **Jangan** hanya melakukan `df.loc[mask, col] = None` pada kolom `float64`, karena pandas menyimpannya kembali sebagai `NaN`. Validasi hasil tulis dengan `json.loads(..., parse_constant=...)` agar token `Infinity`/`NaN` benar-benar tidak ada.
   - Catatan pengujian cepat: `pyogrio 0.13.0` menulis GeoJSON valid tetapi dapat menghilangkan properti bernilai `Infinity`; sanitasi eksplisit diperlukan agar semua properti konsisten menjadi `null` untuk QGIS/Folium.
3. **[Tinggi] Salah CRS (`EPSG:32748` UTM vs `EPSG:4326` WGS84):**
   - Pipeline location-agnostic dapat menghasilkan UTM berbeda dari `EPSG:32748`; jangan hardcode `32748` untuk AOI baru.
   - **Fix:** tentukan CRS proyeksi lokal dari `G.graph["crs"]`/`tps.crs` (atau estimasi UTM dari data WGS84), lakukan buffer/isochrone di CRS terproyeksi tersebut, lalu reproyeksi semua layer ke `EPSG:4326` sebelum ditulis.
4. **[Tinggi] `streamlit 1.68.0`, caching, dan state:**
   - `width="stretch"` adalah default yang didukung untuk `st.plotly_chart` dan `st.dataframe`; `use_container_width` tidak perlu dipakai.
   - Gunakan `@st.cache_data` untuk parquet/CSV/GeoJSON dan `@st.cache_resource` untuk graf, tetapi **cache key harus memuat `(path, mtime_ns, size)`** atau cache dibersihkan setelah upload/ekspor ulang; jika tidak, data basi tetap tampil.
   - Graf yang di-cache harus diperlakukan immutable; helper seperti `_to_effective_digraph()` saat ini memanggil `add_effective_length(G, beta)` yang memutasi `G`. Selalu operasikan pada salinan graf atau perbaiki helper agar tidak memutasi input.
5. **[Tinggi] Slider bobot TPB tidak selalu berjumlah 1:**
   - **Fix:** `w_sum = w1 + w2 + w3`; jika `w_sum <= 0`, pakai default dari `config/default_params.yaml` (`tpb_weights`), bukan hardcode; selain itu normalisasi `w_i / w_sum` dan tampilkan nilai efektifnya.
6. **[Sedang] Upload `aoi.geojson` + `dem.tif` di Windows:**
   - Tulis upload ke folder sementara unik; baca byte melalui `UploadedFile.getvalue()`, tulis file, dan pastikan handle tertutup sebelum `rasterio.open()`/`run_pipeline()`.
   - Folder bersama `data/processed_upload/` tidak di-ignore `.gitignore` (yang di-ignore hanya `data/processed/*`), berisiko mencampur sesi dan mengotori repo. Gunakan `tempfile.mkdtemp(prefix="abm_upload_")` dan bersihkan setelah sesi selesai.
   - Validasi AOI: wajib ada `region_name` dan `zone_type` ∈ {`dense`, `residential`}; sediakan form untuk mengisi/menimpa atribut ini sebelum pipeline. Validasi DEM: CRS tidak boleh kosong, raster valid, dan tangkap `ValueError`/error rasterio dengan `st.error()`.
7. **[Sedang] `risk_map.geojson` besar / lambat di Folium:**
   - `data/processed` memiliki 44.440 super-agent; merender semuanya sebagai `CircleMarker` akan berat.
   - **Fix:** file ekspor tetap menyimpan seluruh data; di dashboard jika > 5.000 titik, tampilkan peringatan dan sampling deterministik (mis. 1.000 risiko tertinggi + sampel acak ber-seed hingga maksimum 3.000) dengan keterangan jumlah ditampilkan/total. Pertimbangkan `MarkerCluster`/`FastMarkerCluster` untuk marker.
8. **[Sedang] GeoDataFrame kosong / geometri kosong:**
   - `to_file()` bisa gagal atau tidak konsisten untuk 0 baris; `tanpa_dem` memiliki 0 TPS dan 0 segmen sungai.
   - **Fix:** `write_geojson()` menulis `FeatureCollection` kosong secara eksplisit untuk 0 baris; semua builder mengembalikan skema kolom yang tetap dan CRS yang benar; dashboard menampilkan badge info dan melewati layer kosong.
9. **[Sedang] Multi-skenario di `mc_river_bottleneck.parquet`:**
   - File berisi `S0`–`S3` (49 segmen × 4 di Kedaton; 13 × 4 di Jagabaya II). Tanpa filter, satu segmen digambar 4 kali.
   - **Fix:** filter `scenario == selected_scenario`; jika tidak ada baris untuk skenario tersebut, kembalikan layer kosong, bukan fallback ke skenario lain. Tambahkan test jumlah baris unik per `segment_id`.
10. **[Sedang] `recommended_tps.parquet` vs `tps.parquet`:**
    - `tps.parquet` **tidak** memiliki kolom `is_recommended`/`hotspot_score`; kedua kolom hanya ada di `recommended_tps.parquet`.
    - **Fix:** sediakan `build_recommended_tps()` yang menggabungkan keduanya dengan skema seragam, mengisi default untuk TPS eksisting, dan tetap berfungsi jika `recommended_tps.parquet` hilang/kosong. Warna/ikon Folium: biru = eksisting, hijau/bintang = rekomendasi.
11. **[Sedang] `isochrones` kosong / edge case graf:**
    - Jika `tps` kosong, `G` kosong, tidak ada TPS yang node-nya ditemukan, atau seluruh sumber terbuang oleh cutoff → kembalikan GeoDataFrame kosong dengan kolom `distance_m`, `tps_count`, `geometry` dan `crs=4326`; jangan memanggil `union_all()` pada daftar kosong.
12. **[Tinggi] `uphill_penalty_beta` adalah no-op bila hanya diubah di params:**
    - `WasteSimulationModel` tidak membaca `topography.uphill_penalty_beta`; nilai `d_eff_tps`/`d_eff_sungai` sudah dibekukan di `households_spatial.parquet` oleh Fase 2.
    - **Fix:** live run harus memanggil ulang `compute_spatial_distances(households_spatial.copy(), scenario_tps, river_df, G_copy, beta=beta, isolated_factor=...)` sebelum membuat model, atau slider dinonaktifkan dengan penjelasan. Gunakan `river.parquet` bila tersedia (fallback `river_bottleneck.parquet`) dan tampilkan spinner/peringatan performa untuk AOI besar.
13. **[Tinggi] `tps_capacity_scale` / `pickup_interval_days` adalah no-op bila hanya diubah di params:**
    - Model mengambil `capacity_kg` dan `pickup_interval` dari baris GeoDataFrame TPS, bukan dari `simulation.default_tps_capacity_kg`/`default_pickup_interval_days`.
    - **Fix:** buat salinan TPS skenario, kalikan `capacity_kg` dengan `tps_capacity_scale`, set `pickup_interval = pickup_interval_days`, dan tetap isi fallback default untuk kolom yang hilang. Skenario dasar live run harus eksplisit: gunakan skenario terpilih (`S0`–`S3`) sebagai basis (termasuk TPS rekomendasi untuk S1/S3 dan boost attitude S3) sebelum override slider diterapkan.
14. **[Tinggi] Upload “pipeline Fase 1→4” belum terdefinisi dan berisiko salah folder/data:**
    - `run_pipeline()` default `out_dir="data/processed"`; dashboard **wajib** mengirim `out_dir` sementara yang unik.
    - `raw_dir` juga harus folder upload terisolasi agar tidak mengambil `data/raw/tps_points.geojson` (Bandar Lampung) atau layer lokal lama untuk AOI baru. Opsional sediakan upload `tps_points.geojson`; jika tidak ada, sediakan opsi sadar “jalankan dengan 0 TPS”.
    - Orkestrasi konkret: `run_pipeline(...)` → `run_spatial(out_dir, config)` → `run_simulation(out_dir, days, seed, config)` → `run_experiments(out_dir, n_runs, days, base_seed=42, backend="sequential", n_jobs=1, config_path=config)`. Jalankan hanya setelah tombol ditekan, dengan `st.status`/spinner, log progres, try/except, dan opsi parameter (`n_runs`, `days`) yang ditampilkan.
    - Gunakan `zone_type` hasil form (disuntikkan ke atribut AOI) agar `run_spatial`/`run_simulation`/`run_experiments` membaca zona yang benar.
15. **[Tinggi] Asumsi ketersediaan output tidak cocok dengan data aktual:**
    - `data/processed` hanya punya output Fase 1–2 (tidak ada `sim_*`, `mc_*`, `recommended_tps.parquet`).
    - `data/processed_tanpa_dem` punya `sim_*` tetapi tidak ada `mc_*`/`recommended_tps.parquet`; `tps.parquet` dan sungai kosong.
    - `mc_summary.csv` tidak punya `total_waste_generated_kg*`; gunakan `mc_runs.parquet` (mean `total_waste_generated_kg`) atau fallback `sim_summary.json`/jumlah `river + tps`.
    - `mc_daily.parquet` memakai nama `waste_to_river_kg_mean`/`waste_to_river_kg_std` (bukan awalan `total_`); `mc_summary` memakai `_mean/_std/_median/_ci95`, dengan `_ci95` adalah setengah lebar interval (simetris), bukan lower/upper bound.
    - **Fix:** buat loader dengan flag ketersediaan data dan fallback UI eksplisit (lihat tabel di bawah).
16. **[Tinggi] Skor risiko bottleneck belum konsisten:**
    - `mc_river_bottleneck` memakai `bottleneck_risk_score_mean` (satuan kg), `sim_river_bottleneck` memakai `bottleneck_risk_score`, sedangkan `river_bottleneck` tidak punya skor risiko.
    - **Fix:** petakan semua sumber ke `risk_raw`, lalu normalisasi ke `risk_score` 0–1 (mis. `raw / max(raw)` untuk `raw > 0`, selain itu 0), pertahankan kolom raw, dan gunakan threshold `Low < 0.25`, `Medium < 0.5`, `High < 0.75`, `Critical >= 0.75` (semua nol → `Low`). Untuk fallback `river_bottleneck`, gunakan `is_bottleneck_candidate` (1/0) sebagai dasar atau dokumentasikan metrik pengganti. Jangan menerapkan threshold 0–1 langsung ke nilai kg.
17. **[Tinggi] Formula `risk_score` risk map dapat menghasilkan NaN:**
    - `total_waste_to_river / (total_waste_to_river + total_waste_to_tps)` dapat `0/0`; fallback `d_eff_tps / (d_eff_tps + d_eff_sungai)` dapat `inf/inf` atau `inf / (inf + finite)` (nyata di `data/processed_tanpa_dem`).
    - **Fix:** definisikan guard eksplisit: bila kedua total nol → `0.0`; jarak: TPS tak hingga & sungai finite → `1.0`, sungai tak hingga & TPS finite → `0.0`, keduanya tak hingga → `0.5` (unknown), selain itu rasio; clamp ke `[0, 1]`. `risk_level` memakai threshold yang sama dengan bottleneck.
18. **[Sedang] Cache, unduhan, dan konsistensi skenario:**
    - File ekspor default di `<in_dir>/exports/` dapat menulis ke folder pilot yang tracked; test wajib memakai `tmp_path`.
    - Tombol unduh harus mengekspor/meng-cache **per skenario terpilih** (bukan file `bottleneck_map.geojson` S0 yang sama untuk semua skenario), dan menonaktifkan unduhan `mc_summary.csv` dengan pesan jelas bila MC belum tersedia.
    - Setelah upload/ekspor ulang, bersihkan cache data graf/GeoJSON agar tidak menyajikan hasil lama.

---

## Kontrak Data & Fallback per Layer

| Layer | Sumber utama | Fallback | Perilaku jika kosong/tidak ada |
| :--- | :--- | :--- | :--- |
| `risk_map` | `sim_households.parquet` (baseline 1 run Fase 3) | `households_spatial.parquet` (proxy rasio `d_eff_tps`/`d_eff_sungai`) | Tetap buat file dengan skema + CRS 4326; `risk_score` finite; label sumber di UI |
| `recommended_tps` | `tps.parquet` + `recommended_tps.parquet` | `tps.parquet` saja | File valid dengan skema seragam; jika TPS juga tidak ada → FeatureCollection kosong |
| `bottleneck_map` | `mc_river_bottleneck.parquet` difilter `scenario` | `sim_river_bottleneck.parquet` → `river_bottleneck.parquet` | Jika MC ada tetapi skenario tidak ada baris → FeatureCollection kosong (tidak fallback ke skenario lain); jika semua sumber hilang → kosong berskema |
| `isochrones` | TPS eksisting + rekomendasi bila `scenario in {S1,S3}` | TPS eksisting saja | Kosong berskema (`distance_m`, `tps_count`, `geometry`, CRS 4326) jika TPS/G kosong |
| MC/KPI/grafik | `mc_summary.csv`/`mc_daily.parquet` | `sim_summary.json`/`sim_daily.parquet` untuk metrik single-run | Tampilkan info “MC belum tersedia”; `% reduksi` = N/A bila baseline tidak ada |

### Aturan Turunan Dashboard/Ekspor

- **KPI:** `Total Sampah` = mean `mc_runs.total_waste_generated_kg` (fallback `river_mean + tps_mean`, lalu `sim_summary.total_waste_generated_kg`); `Sampah ke Sungai` = `total_waste_to_river_kg_mean`; `% Reduksi` = `river_reduction_pct_mean` (sudah persen, jangan dikali 100 lagi); `Overflow Events` = `total_overflow_events_mean`. Tanpa MC, tampilkan metrik `sim_summary` dan `% Reduksi = N/A`.
- **Grafik error bar:** gunakan `std` atau `ci95` sebagai **setengah lebar** `yerr`; jangan menganggap `_ci95` sebagai lower/upper bound. Tangani `NaN`/baseline nol (Phase 4 safeguard) dengan label N/A, bukan crash.
- **`risk_level`:** `Low < 0.25`, `Medium < 0.5`, `High < 0.75`, `Critical >= 0.75`; semua nilai non-finite disanitasi lebih dulu.
- **Skenario isochrone:** `S0`/`S2` → TPS eksisting; `S1`/`S3` → TPS eksisting + `recommended_tps` (jika ada). Parameter isochrone diambil dari config (`topography.uphill_penalty_beta`, `spatial.isolated_euclidean_factor`, `spatial.isochrone_distances_m`) dengan override argumen fungsi/CLI.
- **Upload:** semua artefak upload berada di folder sementara unik; tidak ada penulisan ke `data/processed*` repo. Tampilkan hasil upload di sesi aktif dan masukkan folder itu ke pilihan data (session state).

---

## Proposed Changes

### 1. Ekspor GIS & Isochrone (`src/export/gis_exporter.py` & `src/export/run_export.py`)

#### [MODIFY] [gis_exporter.py](file:///d:/ILKOM/project%20abm%20sampah/src/export/gis_exporter.py)

- **`sanitize_for_geojson(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame`**:
  - Salin GDF (tidak memutasi input); reproyeksi ke `EPSG:4326` bila belum (error jelas bila CRS `None`).
  - Ganti `inf`/`-inf`/`NaN` pada kolom numerik/float menjadi `None` pada kolom object/nullable; jangan andalkan assignment `None` ke dtype `float64`.
- **`write_geojson(gdf: gpd.GeoDataFrame, out_path: Path) -> Path`**:
  - Buat parent directory; terapkan sanitasi; simpan GeoJSON valid (termasuk 0 baris → `FeatureCollection` kosong) dan validasi strict JSON (`parse_constant` menolak NaN/Infinity).
- **`build_risk_map(households_df: gpd.GeoDataFrame) -> gpd.GeoDataFrame`**:
  - Hitung `risk_score` (0–1) dari fraksi sampah ke sungai bila kolom total tersedia; fallback rasio jarak dengan guard non-finite/denominator nol (lihat Audit #17); tambahkan `risk_level` dengan threshold tetap dan kolom sumber risiko.
  - Tangani kolom yang hilang/tipe object tanpa `KeyError`.
- **`build_recommended_tps(tps: gpd.GeoDataFrame, recommended_tps: gpd.GeoDataFrame | None, scenario: str = "S0") -> gpd.GeoDataFrame`**:
  - Gabungkan TPS eksisting + rekomendasi dengan skema seragam: `tps_id`, `capacity_kg`, `pickup_interval`, `street_node`, `geometry`, `is_recommended`, `hotspot_score`, `tps_type`, `active_in_scenario`.
  - `active_in_scenario`: TPS eksisting selalu `True`; TPS rekomendasi `True` untuk `S1`/`S3`, `False` untuk `S0`/`S2` (tetap ditampilkan sebagai referensi). Jika file rekomendasi hilang/kosong → TPS eksisting saja.
- **`build_bottleneck_map(river_df: gpd.GeoDataFrame, scenario: str = "S0") -> gpd.GeoDataFrame`**:
  - Filter `scenario` jika kolom ada (dan jangan fallback ke skenario lain bila hasil filter kosong); petakan `bottleneck_risk_score_mean` / `bottleneck_risk_score` / `is_bottleneck_candidate` ke `risk_raw`; normalisasi ke `risk_score` 0–1 + `risk_level`; pertahankan kolom asli.
  - Kembalikan GDF kosong dengan kolom standar + CRS bila input kosong/skenario tidak ada.
- **`compute_tps_isochrones(G, tps, distances_m=None, beta=None, buffer_m=15.0, isolated_factor=1.3) -> gpd.GeoDataFrame`**:
  - Ambil `distances_m`/`beta`/`isolated_factor` dari config bila argumen `None`. Tentukan CRS proyeksi lokal dari G/tps; proyeksikan koordinat/geometri sebelum buffer.
  - Bangun graf efektif terbalik pada **salinan** graf; pastikan graf undirected dikonversi ke directed dua arah (atau perbaiki `_to_effective_digraph` agar tidak hanya menambah satu arah).
  - Resolve `street_node` TPS dengan `_resolve_node_map()`/`_lookup_node()`; pakai offset `_point_offset(row, isolated_factor)` (termasuk faktor `1.3` untuk `isolated=True`), bukan hanya `snap_distance_m`; skip TPS/node invalid tanpa crash.
  - Jalankan Dijkstra ber-cutoff untuk tiap jarak (atau sekali hingga jarak maksimum lalu turunkan himpunan bertingkat); ambil node dan edge yang kedua ujungnya terjangkau; edge tanpa geometri memakai garis lurus antar koordinat node; buffer dengan `buffer_m`, `union_all()` satu poligon per jarak.
  - Output kolom `distance_m`, `tps_count` (jumlah sumber valid yang terjangkau), `geometry`; reproyeksi akhir ke `EPSG:4326`; kosong → GDF kosong berskema + CRS 4326.
- **`export_all_gis(in_dir, out_dir=None, scenario="S0", config_path=DEFAULT_CONFIG, distances_m=None, beta=None) -> dict[str, Path]`**:
  - Validasi `scenario` ∈ `S0`–`S3`; baca file dengan fallback table di atas; ekspor 4 file ke `<in_dir>/exports/` atau `out_dir` (buat direktori); kembalikan dict path 4 layer; tanggal error input tidak ada.
  - Jangan memutasi data sumber; gunakan `build_recommended_tps`, `build_risk_map`, `build_bottleneck_map`, `compute_tps_isochrones`, `sanitize_for_geojson`, `write_geojson`.

#### [NEW] [run_export.py](file:///d:/ILKOM/project%20abm%20sampah/src/export/run_export.py)

- CLI:
  ```powershell
  .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed_pilot_dense --scenario S0
  .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed_pilot_dense --scenario S1 --out-dir data/processed_pilot_dense/exports/S1
  ```
- Argumen: `--in-dir` (wajib), `--scenario` (`S0`–`S3`, default `S0`), `--out-dir` (opsional), `--config` (default config proyek), `--distances-m` (opsional, mis. `50,100,200`), `--beta` (opsional). Log path hasil dan error input dengan pesan informatif.

---

### 2. Dashboard Interaktif (`app/dashboard.py`)

#### [MODIFY] [dashboard.py](file:///d:/ILKOM/project%20abm%20sampah/app/dashboard.py)

- **Struktur & bootstrap:** tambahkan root repo ke `sys.path` agar `streamlit run app/dashboard.py` dari root selalu bisa import `src.*`; pisahkan `main()` dan helper pure-function agar mudah diuji; panggil `st.set_page_config` di dalam `main()`.
- **Sidebar:**
  - Pilih folder wilayah dari daftar dinamis: pilot dense, pilot residential, `data/processed_tanpa_dem`, `data/processed`, dan folder upload sesi aktif; tampilkan label ringkas + status ketersediaan MC/DEM.
  - Pilih skenario peta (`S0`–`S3`).
  - Toggle layer Folium: *Risk Map (baseline)*, *TPS Eksisting*, *TPS Rekomendasi*, *River Bottleneck*, *Isochrone 50/100/200 m*.
  - Slider parameter *live simulation*: `w1_attitude`, `w2_norm`, `w3_pbc` (tampilkan bobot efektif hasil normalisasi), `uphill_penalty_beta`, `tps_capacity_scale`, `pickup_interval_days`, jumlah hari; tombol **"Jalankan Simulasi Ulang"**.
  - Slider beta/ kapasitas/ jadwal wajib memetakan ke override yang benar: recompute `compute_spatial_distances` untuk beta, salin+modifikasi kolom TPS untuk kapasitas/jadwal. Base scenario = skenario terpilih (gunakan `build_scenarios` atau parameter skenario yang setara). Tampilkan spinner dan peringatan durasi untuk AOI > 10.000 agen.
  - Simpan hasil live di `st.session_state["live_result"]`; jangan menulis `sim_*.parquet`/`mc_*` ke disk.
- **Tab 1 — Peta Interaktif (`Folium`):**
  - `st_folium(..., returned_objects=[])`; layer kontrol/legenda jelas; badge `has_dem=False` (bottleneck nonaktif) dan badge/peringatan nilai `inf`.
  - KPI di atas peta sesuai aturan sumber/fallback (lihat “Aturan Turunan Dashboard/Ekspor”); label `S0`/`S1`/`S2`/`S3` dan label bahwa risk map adalah baseline single-run.
  - Warna TPS eksisting vs rekomendasi berbeda; warna/legenda bottleneck berdasarkan `risk_level`; sampling deterministik top-risk + acak untuk > 5.000 titik; skip layer kosong dengan info.
  - Risk map memakai sumber/fallback sesuai tabel; pilihan skenario tetap memengaruhi bottleneck/isochrone/TPS.
- **Tab 2 — Analisis Skenario (`Plotly`):**
  - Grafik batang `S0`–`S3` dengan error bar `std`/`ci95` (setengah lebar) untuk `total_waste_to_river_kg_mean` dan `river_reduction_pct_mean`; tangani NaN/zero-baseline sebagai N/A.
  - Grafik garis harian dari `mc_daily.parquet` (`waste_to_river_kg_mean`/`_std` atau metrik terpilih); jika tidak ada, tampilkan info dan fallback single-run `sim_daily.parquet` bila tersedia.
  - Jangan crash untuk `data/processed` dan `data/processed_tanpa_dem` yang tidak punya file MC.
- **Tab 3 — Perbandingan 2 Pilot (`Kedaton` vs `Jagabaya II`):**
  - Tabel berdampingan `mc_summary.csv` kedua pilot + grafik Plotly reduksi sampah ke sungai & overflow (absolut dan persen); guard file hilang; catatan perbedaan baseline/skala.
- **Tab 4 — Upload AOI/DEM Baru & Unduh:**
  - Form upload `aoi.geojson` (wajib), `dem.tif` (opsional), `tps_points.geojson` (opsional), `region_name`, `zone_type`; validasi ekstensi/CRS/kolom dan tampilkan error informatif.
  - Tulis upload ke folder sementara unik; tutup handle; jalankan orkestrasi Fase 1→4 ke `out_dir` sementara dengan parameter yang ditampilkan (`n_runs`, `days`, `seed`, backend sequential); progress/log dan try/except; hasil langsung tersedia di sesi dan folder upload masuk daftar pilihan.
  - Tombol `st.download_button` untuk 4 GeoJSON (dihasilkan/di-cache per skenario terpilih, key unik) dan `mc_summary.csv` (nonaktif dengan keterangan bila belum ada).

---

### 3. Unit Tests (`tests/test_export.py`)

- `test_sanitize_and_write_geojson_handles_inf_nan_and_empty`: JSON strict valid, nilai non-finite menjadi `null`/properti lengkap, CRS 4326, GeoDataFrame 0 baris valid.
- `test_build_risk_map_guards_nonfinite_and_thresholds`: rasio total kosong/`inf`/`inf`, fallback jarak, `risk_level` sesuai threshold, kolom hilang aman.
- `test_build_recommended_tps_merges_and_handles_missing`: gabungan eksisting + rekomendasi, skema seragam, `active_in_scenario`, fallback tanpa rekomendasi.
- `test_build_bottleneck_map_filters_scenario_and_normalizes`: filter satu skenario, jumlah baris unik (bukan 4×), normalisasi `risk_score` 0–1, fallback `sim_river_bottleneck`/`river_bottleneck`, skenario kosong.
- `test_compute_tps_isochrones_crs_and_distances`: CRS 4326, area dihitung setelah proyeksi UTM `200 >= 100 >= 50`, TPS kosong/G kosong mengembalikan skema kosong, beta menanjak memengaruhi jangkauan, TPS `isolated=True` memakai faktor `1.3`, node tidak ditemukan aman, graf undirected benar.
- `test_export_all_gis_pilot_dense_and_tanpa_dem`: memakai `tmp_path`, 4 file valid JSON strict, bottleneck dense hanya 1 skenario (49 baris unik untuk S0), fallback `tanpa_dem` menghasilkan 4 file valid tanpa crash.
- `test_dashboard_helpers_weight_normalize_and_live_overrides`: normalisasi bobot + fallback config, override kapasitas/pickup mengubah baris TPS, beta memicu recompute jarak, base scenario S1/S3 memasukkan TPS rekomendasi.
- `test_dashboard_apptest_smoke` / `test_dashboard_imports_cleanly`: import bersih dan smoke test `streamlit.testing.v1.AppTest` untuk folder pilot, `data/processed`, `tanpa_dem` tanpa exception (mock komponen berat bila perlu).
- `test_run_export_cli`: parsing argumen `--scenario`, `--out-dir`, `--distances-m`, `--beta` dan menjalankan ekspor ke `tmp_path`.
- `test_upload_orchestration_isolated`: mock `run_pipeline`/`run_spatial`/`run_simulation`/`run_experiments`, pastikan `out_dir`/`raw_dir` sementara terisolasi, validasi `zone_type`, dan tidak menulis ke `data/processed*` repo.

---

## Verification Plan

### Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Target: seluruh test lulus; tambahan test Fase 5 mencakup skenario fallback, sanitasi strict JSON, isochrone, rekomendasi TPS, live override, upload terisolasi, dan smoke test dashboard.

### Manual Verification

1. Jalankan ekspor GIS pada kedua pilot, `tanpa_dem`, dan `data/processed` (gunakan `--out-dir` sementara untuk menghindari mengotori folder pilot):
   ```powershell
   .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed_pilot_dense --scenario S0 --out-dir data/processed_pilot_dense/exports/S0
   .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed_pilot_residential --scenario S1 --out-dir data/processed_pilot_residential/exports/S1
   .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed_tanpa_dem --scenario S0 --out-dir data/processed_tanpa_dem/exports/S0
   .\.venv\Scripts\python.exe -m src.export.run_export --in-dir data/processed --scenario S0 --out-dir data/exports_kota/S0
   ```
   Verifikasi: 4 file ada, JSON strict valid, CRS 4326, bottleneck satu skenario, risk map/fallback tanpa MC, TPS gabungan, isochrone masuk akal.
2. Verifikasi visual dashboard:
   ```powershell
   .\.venv\Scripts\streamlit.exe run app/dashboard.py
   ```
   Pastikan peta Folium tidak berkedip/looping saat di-pan/zoom, semua 4 tab terbuka tanpa error untuk pilot, `tanpa_dem`, dan `data/processed`, pilihan skenario konsisten dengan layer/unduhan, serta tombol download GeoJSON/CSV bekerja.
3. Verifikasi live simulation: ubah `β` → `d_eff_tps` berubah; ubah kapasitas/jadwal → hasil live berubah; ubah bobot → bobot efektif berjumlah 1; hasil live tidak menulis file ke disk.
4. Verifikasi upload plug-and-play: upload AOI kecil + DEM (dan varian tanpa DEM/TPS), isi `region_name`/`zone_type`, jalankan pipeline Fase 1→4, pastikan folder sementara terisolasi, progress tampil, error validasi informatif, dan Windows tidak mengalami `PermissionError`.
5. Verifikasi konsistensi unduhan: ekspor/unduh untuk `S0` vs `S1`/`S3` menghasilkan `bottleneck_map` dan `isochrones` yang berbeda sesuai skenario, tanpa menimpa file folder pilot.

### Checklist Penerimaan

- [x] `risk_map.geojson`, `recommended_tps.geojson`, `bottleneck_map.geojson`, `isochrones.geojson` valid untuk pilot, `tanpa_dem`, dan `data/processed`.
- [x] Tidak ada `Infinity`/`NaN` token di GeoJSON; semua layer `EPSG:4326`.
- [x] `pytest` lulus 100% termasuk test baru Fase 5 (`72 passed`: 60 test Fase 0–4 + 12 test Fase 5).
- [x] `streamlit run app/dashboard.py` berjalan lancar, tidak loop, dan seluruh tab/fallback data aman (AppTest 3 folder + health check server Streamlit).
- [x] Upload AOI/DEM berjalan tanpa mengubah/menimpa data hasil Fase 1–4 yang sudah ada (validasi + orkestrasi Fase 1→4 terisolasi di folder sementara; diuji dengan mock runner dan guard path repo).
