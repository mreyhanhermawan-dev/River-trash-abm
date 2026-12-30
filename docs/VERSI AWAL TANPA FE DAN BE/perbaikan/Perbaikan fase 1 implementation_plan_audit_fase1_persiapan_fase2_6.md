# Rencana Perbaikan & Penambahan Sebelum Masuk Fase 2–6

## Goal Description

Hasil audit terhadap kode Fase 1 (`src/data_pipeline/`), output aktual di `data/processed*/`, `config/default_params.yaml`, `.gitignore`, dan rancangan Fase 2–6 pada [implementation_plan_simulasi_sampah_sungai_optimasi_tps (1).md](file:///d:/ILKOM/project%20abm%20sampah/docs/implementation_plan_simulasi_sampah_sungai_optimasi_tps%20(1).md) serta [prd_spesifikasi_teknis_simulasi_sampah_sungai_optimasi_tps_v1.5.md](file:///d:/ILKOM/project%20abm%20sampah/docs/prd_spesifikasi_teknis_simulasi_sampah_sungai_optimasi_tps_v1.5.md) menemukan **2 bug data nyata yang sudah terjadi di output pilot**, **3 celah desain berisiko tinggi pada transisi ke Fase 2–3**, serta beberapa kelengkapan konfigurasi/repositori yang perlu ditambahkan agar tidak menjadi kendala saat membangun Fase 2–6.

```mermaid
flowchart LR
    A["Phase 1: pipeline.py<br/>intersection + explode"] -->|"Bug: river_id sama<br/>i reset ke 0"| B["river.parquet<br/>Kedaton: 16 duplikat segment_id<br/>Jagabaya II: 15 duplikat"]
    B -->|"Tabrakan key dict"| C["Phase 2-3<br/>Akumulasi sampah & orientasi hulu->hilir salah"]
    D["road_network.graphml"] -->|"Bug: has_dem jadi str 'False'"| E["bool('False') == True<br/>bottleneck tetap aktif tanpa DEM"]
    F["Multi-Source Dijkstra"] -->|"Bug arah tanjakan"| G["Harus G.reverse() agar<br/>bobot = rumah -> TPS/sungai"]
```

---

## User Review Required

> [!CAUTION]
> **Bug nyata terverifikasi di data pilot saat ini:**
> 1. **Duplikat `segment_id` di `river.parquet`:**
>    - `data/processed_pilot_dense/river.parquet` (Kedaton): **51 baris, 16 duplikat `segment_id`** (mis. `465132578_0000` muncul berkali-kali dengan `length_m` berbeda).
>    - `data/processed_pilot_residential/river.parquet` (Jagabaya II): **17 baris, 15 duplikat `segment_id`** (dari 1 `river_id`).
>    - Penyebab: `intersection(aoi_geom)` + `explode()` memecah satu sungai menjadi banyak potongan dengan `river_id` sama, lalu `segment_rivers()` di [cleaner.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/cleaner.py#L48-L69) mereset `i = 0` untuk tiap potongan.
> 2. **`has_dem` di `road_network.graphml` termuat sebagai string (`'True'` / `'False'`):**
>    - Saat dibaca ulang dengan `ox.io.load_graphml()`, `G.graph.get("has_dem")` bertipe `str`, bukan `bool`.
>    - Akibatnya, pengecekan `if G.graph.get("has_dem"):` akan bernilai **`True` bahkan ketika `has_dem` adalah `'False'`**.

> [!WARNING]
> **Folder hasil pilot & `osm_cache` terlanjur ikut ter-track di Git:**
> [.gitignore](file:///d:/ILKOM/project%20abm%20sampah/.gitignore#L15-L18) hanya mengabaikan `data/processed/*`, sehingga `data/processed_pilot_dense/` (termasuk `dem_utm.tif` dan `osm_cache/*.json`) sudah tercatat di Git. Perlu keputusan apakah tetap disimpan di Git (untuk reproduksibilitas pilot) atau dikeluarkan dari tracking (`git rm -r --cached`).

> [!IMPORTANT]
> **Temuan skala kapasitas TPS di pilot Jagabaya II:**
> Dengan `default_daily_waste_kg: 2.5` per rumah tangga, Jagabaya II menghasilkan `2.629 × 2.5 = 6.572,5 kg/hari`, sedangkan satu-satunya TPS (`TPS Kali Raman`) hanya memakai default `1.000 kg` (karena satuan Excel `"1 Container"`). Artinya TPS akan *overflow* hampir setiap hari. Di laporan/simulasi, ini perlu didokumentasikan jelas (atau dikalibrasi/diverifikasi kapasitas container sebenarnya).

---

## Open Questions (Sudah Diputuskan User)

1. **Perbaikan `segment_id` & re-run pilot:** ✅ **Disetujui** — perbaiki `segment_rivers()` agar `segment_id` unik (`part_id`) lalu jalankan ulang pilot Kedaton & Jagabaya II.
2. **Dukungan `.shp` / `.gpkg` & `roads.geojson`:** ✅ **Disetujui** — tambahkan dukungan `.shp`/`.gpkg` di `load_or_fetch()` & `load_tps_layer()`, serta loader lokal opsional `roads.geojson`/`.shp`.
3. **Tracking Git untuk `data/processed_pilot_*/` & `data/processed_tanpa_dem/`:** ✅ **Tetap disimpan di Git** — tidak ada perubahan pada `.gitignore`.
4. **Parameter default Fase 3 di `default_params.yaml`:** ✅ **Disetujui** — gunakan nilai default (`attitude_by_zone`, `overflow_feedback`, `river_pollution`, `spatial` tambahan).

---

## Proposed Changes

### 1. Perbaikan Kritis Fase 1 (Wajib sebelum Fase 2)

#### [MODIFY] [cleaner.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/cleaner.py)
- **`segment_rivers()`**: Buat `segment_id` dijamin unik lintas potongan sungai hasil `explode()` menggunakan counter per `river_id` (dan simpan kolom `part_id` agar Fase 2 bisa menyambungkan segmen yang benar-benar bertetangga dalam satu potongan garis tanpa melompat ke potongan lain yang terputus AOI).
- **Filter sliver terlalu pendek**: Opsi `min_segment_length_m` (mis. default `5.0` m atau merge sisa pendek ke segmen sebelumnya) karena saat ini ada segmen `1,04 m` (Jagabaya II) dan `1,46 m` (Kedaton) yang jauh lebih kecil dari resolusi DEMNAS (~8,1 m) sehingga nilai `slope`-nya sangat bising (kota memiliki rentang slope `-0.21` hingga `+0.15`).

```python
# Contoh struktur kolom baru segment_rivers:
# river_id, part_id, segment_id (unik!), segment_seq, length_m, geometry
```

#### [MODIFY] [osm_fetcher.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/osm_fetcher.py)
- **Pertahankan `river_name` dan `water_type`** (`waterway` vs `natural=water`) di `fetch_rivers()` → ikut diteruskan ke `river.parquet`, supaya Fase 2 bisa:
  - membedakan sungai mengalir (`river`/`stream`/`canal`) vs danau/kolam tertutup (`natural=water`) saat analisis hulu→hilir *bottleneck*, dan
  - menampilkan nama sungai pada peta `bottleneck_map.geojson` & dashboard.
- **Ketahanan `fetch_road_graph()` & `MultiPolygon`**: Tambahkan penanganan error/retry atau chunking bila Overpass timeout/HTTP 413 (saat ini hanya `fetch_buildings` dan `fetch_rivers` yang memakai `_fetch_features_chunked`). Catat *warning* bila `_polygon_of()` membuang bagian kecil dari `MultiPolygon`.
- **Dukungan `.shp`, `.gpkg`, & `roads` lokal:** Perluas `load_or_fetch()` dan `load_tps_layer()` agar otomatis mencari `.geojson`, `.gpkg`, dan `.shp` (prioritas `.geojson` → `.gpkg` → `.shp`), serta tambahkan loader lokal opsional untuk `roads` (`roads.geojson`/`.gpkg`/`.shp`) sesuai kontrak di `schema.py`.

#### [MODIFY] [elevation.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/elevation.py)
- Dokumentasikan & tambahkan helper pembacaan flag boolean `graph_has_dem(G, metadata=None) -> bool` yang aman untuk string `'True'`/`'False'` hasil reload GraphML (dan jadikan `run_metadata.json["has_dem"]` sebagai sumber kebenaran utama).

#### [MODIFY] [pipeline.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/pipeline.py)
- Teruskan kolom `river_name` (dan `water_type` jika ada) ke `rivers_to_lines()` → `segment_rivers()`.
- Simpan `run_metadata.json` juga dengan ringkasan peringatan (jumlah TPS `isolated`, jumlah `river_segments` unik vs sliver, dll.) — saat ini **18 dari 75 TPS kota berstatus `isolated = True`** (jarak snap terjauh **464,4 m**), dan itu penting terlihat oleh pengguna.

---

### 2. Penyelarasan Konfigurasi & Parameter Fase 2–4

#### [MODIFY] [default_params.yaml](file:///d:/ILKOM/project%20abm%20sampah/config/default_params.yaml)
Tambahkan parameter yang sudah dirujuk oleh PRD v1.5 / Implementation Plan Fase 2–5 tetapi belum ada di YAML (agar tidak *hardcoded* di kode), dan perbarui komentar header dari `PRD v1.4` → `PRD v1.5`:

```yaml
attitude_by_zone:
  dense:
    mean: 0.45
    std: 0.15
  residential:
    mean: 0.65
    std: 0.15

overflow_feedback:
  pbc_penalty_multiplier: 0.5   # Penalti PBC saat TPS overflow (atau nilai absolut)
  penalty_duration_steps: 3     # Durasi efek penalti dalam siklus keputusan

river_pollution:
  dirty_ref_kg_per_segment: 100.0  # Referensi normalisasi C_sungai = min(1, volume / ref)

spatial:
  neighbor_radius_m: 40.0
  max_snap_distance_m: 50.0
  max_agents_before_cluster: 5000
  cluster_radius_m: 25.0
  isochrone_distances_m: [50, 100, 200]
  isolated_euclidean_factor: 1.3
  min_river_segment_m: 5.0

waste_model:
  waste_per_occupant_kg: 0.625  # Opsional jika ingin hitung dari est_occupants vs default_daily_waste_kg
```

---

### 3. Klarifikasi & Safeguard Teknis di Dokumen Implementation Plan (Fase 2–5)

#### [MODIFY] [implementation_plan_simulasi_sampah_sungai_optimasi_tps (1).md](file:///d:/ILKOM/project%20abm%20sampah/docs/implementation_plan_simulasi_sampah_sungai_optimasi_tps%20(1).md)
Tambahkan catatan kontrak teknis penting untuk mencegah bug saat implementasi Fase 2–5:

1. **Fase 2 (`network_analysis.py`) — Arah Graf Dijkstra:**
   - Karena penalti tanjakan `max(0, grade_e)` bersifat asimetris, `nx.multi_source_dijkstra` **wajib dijalankan pada `G.reverse(copy=False)`** agar bobot yang dijumlahkan adalah rute **rumah → TPS** dan **rumah → sungai** (bukan sebaliknya!).
   - Gunakan `nx.multi_source_dijkstra` (atau mapping source node / Voronoi) untuk mendapatkan **bukan hanya jarak**, tetapi juga `nearest_tps_id` dan `nearest_river_segment_id`.
   - Tambahkan `snap_distance_m` pada perhitungan jarak untuk konsistensi antara agen normal dan `isolated` (serta aturan eksplisit untuk TPS yang `isolated = True`, 18 TPS pada data kota).
2. **Fase 2 (`bottleneck.py`) — Nilai Absolut & Filter Badan Air:**
   - Gunakan `abs(slope) < bottleneck_slope_threshold` (atau pastikan orientasi hulu→hilir sudah benar sebelum membandingkan `slope < 0.01`), dan kecualikan poligon danau/kolam tertutup (`natural=water`) jika ada.
   - Konektivitas segmen harus memakai `(river_id, part_id)` + kedekatan endpoint spasial, bukan `river_id` saja.
3. **Fase 2–3 (`clustering.py` & `agents.py`) — Aturan Bobot `Super-Agent`:**
   - Ketika `len(households) > 5000` di-cluster dengan `weight`, pastikan `daily_waste_kg`, `storage_capacity_kg`, `current_waste_kg`, voting tetangga `SN_i(t)`, dan statistik `overflow_event` **dikalikan `weight`**, supaya total timbulan sampah kota tetap konservatif/akurat.
4. **Fase 3 (`agents.py`, `model.py`) — Kompatibilitas Mesa 3.5+:**
   - `requirements.txt` mem-pin `mesa>=3.5,<4`. Di Mesa 3.x, `RandomActivation`/`TimeActivation` sudah **dihapus** — gunakan `self.agents.shuffle_do("step")` (AgentSet API) dan `rng=` seed model sesuai API Mesa 3.5.
5. **Fase 4 (`monte_carlo.py`) — Guard Windows + Streamlit:**
   - Untuk Windows & Streamlit, pastikan benchmark `joblib` `prefer="threads"` vs backend `loky` (hindari overhead spawn proses yang lebih lama dari simulasi 30 hari / 1.000 agen).
6. **Fase 5 (`gis_exporter.py`, `dashboard.py`) — Reproyeksi ke `EPSG:4326`:**
   - Semua output Fase 1–3 berada dalam UTM (`EPSG:32748`), sedangkan Folium dan standar GeoJSON (RFC 7946) mewajibkan **`EPSG:4326`**. Tambahkan langkah `.to_crs(4326)` eksplisit pada saat ekspor dan render peta.

---

### 4. Kebersihan Repositori & Dokumentasi

*(Tidak ada perubahan pada `.gitignore` sesuai keputusan user untuk tetap menyimpan hasil pilot di Git.)*

#### [MODIFY] [schema.py](file:///d:/ILKOM/project%20abm%20sampah/src/data_pipeline/schema.py)
- Perbarui docstring `PRD v1.4` → `PRD v1.5`.
- Jika `segment_rivers` ditambah `part_id` dan `river_name` dipertahankan, dokumentasikan pada kontrak output Fase 1.

---

## Verification Plan

### Automated Tests
Setelah perubahan diterapkan (dan disetujui):
1. Tambah unit test di `tests/test_cleaner.py`:
   - `test_segment_rivers_unique_ids_after_explode`: memastikan 1 `river_id` yang terdiri dari ≥2 potongan `LineString` menghasilkan `segment_id` 100% unik dan `part_id` berbeda.
   - `test_segment_rivers_filters_short_slivers`: memastikan potongan sliver sangat pendek ditangani tanpa menghasilkan `length_m` ~1 m yang merusak slope.
2. Tambah unit test di `tests/test_elevation.py`:
   - `test_has_dem_survives_graphml_roundtrip`: simpan graf tanpa DEM ke `.graphml`, muat ulang dengan `ox.io.load_graphml()`, pastikan helper `graph_has_dem(G)` mengembalikan `False` (bukan `True` karena string `'False'`).
3. Jalankan seluruh suite test:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q
   ```

### Manual Verification
1. Jalankan ulang pipeline pada 2 pilot (memakai `osm_cache` lokal, cepat) dan verifikasi tidak ada duplikat `segment_id`:
   ```powershell
   .\.venv\Scripts\python.exe -m src.data_pipeline.pipeline --aoi data/raw/aoi_kedaton.geojson --dem data/raw/demnas_bandar_lampung.tif --out-dir data/processed_pilot_dense
   .\.venv\Scripts\python.exe -m src.data_pipeline.pipeline --aoi data/raw/aoi_jagabaya_ii.geojson --dem data/raw/demnas_bandar_lampung.tif --out-dir data/processed_pilot_residential
   ```
2. Cek ulang `segment_id.duplicated().sum() == 0`, panjang segmen minimum, dan `river_name` terisi di kedua file `river.parquet`.
3. Cek `git status` agar tidak ada file cache/raster besar yang tidak diinginkan ikut ter-stage.
