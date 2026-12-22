# Panduan Lengkap & Rinci Fase 1: Data Pipeline Spasial

Dokumen ini menjelaskan secara menyeluruh **apa yang dikerjakan di Fase 1**, **peran masing-masing file**, serta **setiap fungsi di dalam file tersebut dan kegunaannya**. Semua isi disusun sesuai kondisi kode aktual di repositori.

---

## 1. Gambaran Besar: Apa Tujuan Fase 1?

Fase 1 bertugas **menyiapkan "peta dunia" yang bersih, seragam satuannya (meter / UTM lokal), terhubung secara topologi, dan memiliki informasi ketinggian (DEM)** sebelum dipakai oleh mesin analisis jaringan (Fase 2) dan simulasi agen (Fase 3).

```mermaid
flowchart TD
    subgraph S["Persiapan Data Resmi (Opsional / Sekali Jalan)"]
        GDB["FileGDB Ina-Geoportal<br/>(BATASWILAYAH_*)"] --> S1["scripts/siapkan_data_tanahair.py"]
        DEMT["Tile DEMNAS_*.tif<br/>(+ Copernicus Cadangan)"] --> S1
        XLSX["Profil_TPS_Bandar_Lampung.xlsx"] --> S2["scripts/import_tps_xlsx.py"]
        S1 --> AOI["data/raw/aoi_*.geojson"]
        S1 --> DEM["data/raw/demnas_*.tif"]
        S2 --> TPS["data/raw/tps_points.geojson"]
    end

    subgraph P["Orkestrator Fase 1: src/data_pipeline/pipeline.py"]
        AOI --> A1["1. load_aoi() + schema.validate_layer()"]
        A1 --> A2["2. crs_utils.get_local_utm() & to_local_utm()"]
        A2 --> A3["3. osm_fetcher.load_or_fetch_roads()<br/>+ cleaner.keep_largest_component()"]
        DEM --> A4["4. crs_utils.prepare_dem()<br/>+ elevation.attach_elevation_to_graph()"]
        A3 --> A4
        A4 --> A5["5. osm_fetcher.load_or_fetch('buildings')<br/>+ cleaner.snap_points_to_graph()"]
        A4 --> A6["6. osm_fetcher.load_or_fetch('rivers')<br/>+ cleaner.rivers_to_lines()<br/>+ cleaner.segment_rivers()<br/>+ elevation.sample_river_elevation()"]
        TPS --> A7["7. osm_fetcher.load_tps_layer()<br/>+ cleaner.snap_points_to_graph()"]
    end

    A5 --> OUT["data/processed*/<br/>road_network.graphml, households.parquet,<br/>river.parquet, tps.parquet, dem_utm.tif,<br/>aoi_utm.geojson, run_metadata.json"]
    A6 --> OUT
    A7 --> OUT
```

---

## 2. Ringkasan Semua File di Fase 1

| File | Lokasi | Peran Utama |
| :--- | :--- | :--- |
| **`schema.py`** | `src/data_pipeline/schema.py` | Validasi "kontrak data" (CRS & kolom wajib) untuk setiap layer input. |
| **`crs_utils.py`** | `src/data_pipeline/crs_utils.py` | Mendeteksi zona UTM lokal, memproyeksikan vektor ke meter, serta membersihkan & memproyeksikan raster DEM. |
| **`osm_fetcher.py`** | `src/data_pipeline/osm_fetcher.py` | Membaca file lokal (`.geojson`/`.gpkg`/`.shp`) atau mengambil data jalan, bangunan, dan sungai dari OpenStreetMap (OSM) secara tahan timeout (*chunking* & *retry*). |
| **`elevation.py`** | `src/data_pipeline/elevation.py` | Menempelkan elevasi & kemiringan (`grade` / `slope`) dari DEM ke jaringan jalan dan segmen sungai, termasuk *fallback* medan datar jika DEM tidak ada. |
| **`cleaner.py`** | `src/data_pipeline/cleaner.py` | Merapikan topologi jaringan jalan, mengubah poligon sungai jadi garis, memotong sungai menjadi segmen ±50 m dengan ID unik, dan menempelkan (*snap*) titik rumah/TPS ke node jalan. |
| **`pipeline.py`** | `src/data_pipeline/pipeline.py` | Orkestrator utama (CLI) yang memanggil seluruh modul di atas secara berurutan lalu menyimpan hasilnya ke `data/processed*/`. |
| **`siapkan_data_tanahair.py`** | `scripts/siapkan_data_tanahair.py` | Script bantu mengubah data resmi Ina-Geoportal (FileGDB batas wilayah & tile DEMNAS) menjadi `aoi_*.geojson` dan `demnas_*.tif` siap pakai. |
| **`import_tps_xlsx.py`** | `scripts/import_tps_xlsx.py` | Script bantu mengubah Excel daftar TPS menjadi `data/raw/tps_points.geojson`. |

---

## 3. Penjelasan Rinci Per File & Setiap Fungsinya

---

### A. `src/data_pipeline/schema.py`
**Peran:** Penjaga gerbang kualitas data (*Data Contract*). Memastikan setiap layer vektor yang masuk ke pipeline punya sistem koordinat (CRS) dan nama kolom wajib sesuai PRD v1.5 agar tidak error di tengah jalan.

#### Konstanta
* `REQUIRED_COLUMNS`: *Dictionary* berisi kolom wajib untuk masing-masing layer:
  * `"aoi"`: `region_name`, `zone_type`
  * `"buildings"`: `building_id`, `est_occupants`
  * `"roads"`: `road_id`, `highway`, `length_m`
  * `"rivers"`: `river_id`, `river_name`
  * `"tps_points"`: `tps_id`, `capacity_kg`, `pickup_interval`
* `ZONE_TYPES`: `{"dense", "residential"}` — nilai `zone_type` yang diizinkan untuk AOI.

#### Fungsi
1. **`validate_layer(gdf: gpd.GeoDataFrame, layer: str) -> None`**
   * **Kegunaan:** Memeriksa apakah `gdf` memenuhi kontrak skema `layer`.
   * **Yang dilakukan:**
     1. Jika `gdf.crs is None` → melempar `ValueError` (layer tidak punya CRS).
     2. Mengecek apakah ada kolom wajib di `REQUIRED_COLUMNS[layer]` yang hilang → melempar `ValueError`.
     3. Khusus `layer == "aoi"`, memvalidasi semua nilai `zone_type` hanya `"dense"` atau `"residential"`.

---

### B. `src/data_pipeline/crs_utils.py`
**Peran:** Mengurus semua urusan **proyeksi koordinat (CRS)** dan **pra-pemrosesan raster DEM**. Data mentah biasanya berformat lintang/bujur (`EPSG:4326`, satuan derajat), padahal perhitungan jarak & kemiringan butuh satuan **meter** (UTM lokal, mis. `EPSG:32748` untuk Kota Bandar Lampung).

#### Fungsi
1. **`get_local_utm(aoi_gdf: gpd.GeoDataFrame) -> CRS`**
   * **Kegunaan:** Menentukan zona UTM lokal secara otomatis dari posisi geografis wilayah kajian (AOI), sehingga pipeline bisa dipakai di kota mana saja di Indonesia/dunia.
   * **Cara kerja:** Memvalidasi AOI punya CRS, mengonversi sementara ke `EPSG:4326`, lalu memanggil `estimate_utm_crs()`.
2. **`to_local_utm(gdf: gpd.GeoDataFrame, crs: CRS | str | None = None) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Mengubah proyeksi layer vektor (`GeoDataFrame`) ke CRS UTM target agar koordinat dan panjang ber-satuan meter.
   * **Cara kerja:** Jika `crs` diberikan, reproyeksi ke `crs`; jika tidak, pakai `estimate_utm_crs()`. Melempar `ValueError` jika CRS kosong.
3. **`_fill_nearest(arr: np.ndarray, valid_mask: np.ndarray) -> np.ndarray`** *(helper internal)*
   * **Kegunaan:** Menambal piksel kosong/`NoData` pada array raster DEM menggunakan nilai piksel valid terdekat.
   * **Cara kerja:** Menggunakan `scipy.ndimage.distance_transform_edt(~valid_mask, return_indices=True)` untuk mencari indeks piksel valid terdekat.
4. **`prepare_dem(dem_path, dst_crs, out_path, fill_nodata: bool = True) -> Path | None`**
   * **Kegunaan:** Membersihkan `NoData` dan memproyeksikan file DEM (`.tif`) ke CRS UTM lokal sehingga siap dipakai untuk ekstraksi elevasi jalan & sungai.
   * **Cara kerja:**
     1. Membuka `dem_path` dengan `rasterio`; melempar `ValueError` jika DEM tidak punya CRS.
     2. Jika seluruh piksel kosong/`NoData` → log *warning* dan kembalikan `None` (*fallback* medan datar).
     3. Mengisi piksel kosong dengan `_fill_nearest()` bila `fill_nodata=True`.
     4. Menghitung grid baru di `dst_crs` dan melakukan `reproject(..., resampling=Resampling.bilinear)` ke `out_path` (tipe `float32`, `nodata=np.nan`).
     5. Menambal ulang piksel tepi yang mungkin menjadi `NaN` akibat reproyeksi, lalu menulis hasil akhir ke `out_path`.

---

### C. `src/data_pipeline/osm_fetcher.py`
**Peran:** Mengambil semua layer spasial (**AOI, jalan, bangunan, sungai, TPS**). Modul ini memprioritaskan file lokal (`.geojson` → `.gpkg` → `.shp`) jika tersedia di `data/raw/`, dan jika tidak ada akan mengunduhnya otomatis dari OpenStreetMap (OSM) menggunakan `osmnx` dengan perlindungan *chunking*, *retry*, dan *cache*.

#### Konstanta Utama
* `DEFAULT_OCCUPANTS = 4` — jumlah penghuni default per bangunan jika atribut `est_occupants` tidak ada.
* `RIVER_TAGS` — tag OSM yang diambil: `waterway=[river, stream, canal, riverbank]` dan `natural=water`.
* `LINEAR_WATERWAYS = {"river", "stream", "canal"}` — tipe perairan yang benar-benar berupa aliran sungai linear (bukan kolam/danau/`boatyard`/`riverbank`).
* `FETCH_MAX_AREA_KM2 = 25.0` & `FETCH_MIN_AREA_KM2 = 2.0` — batas luas grid pemecahan query Overpass agar tidak timeout/HTTP 413.
* `DEFAULT_OVERPASS_URL` — mirror server Overpass (`https://overpass.openstreetmap.fr/api`), bisa di-override via environment variable `OSM_OVERPASS_URL`.

#### Fungsi
1. **`configure_osm_cache(cache_folder) -> None`**
   * **Kegunaan:** Mengaktifkan cache disk OSMnx di `<out-dir>/osm_cache`, mengatur `requests_timeout=120`, dan mengatur endpoint Overpass agar pengambilan ulang berjalan cepat dan tidak membebani server.
2. **`load_aoi(path) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Membaca file batas wilayah kajian (AOI), memastikan ber-CRS `EPSG:4326`, dan memvalidasinya dengan `validate_layer(..., "aoi")`.
   * **Fitur bantu:** Jika file tidak ditemukan, pesan error akan menampilkan daftar file `aoi*.geojson` yang tersedia di `data/raw/`.
3. **`_polygon_of(aoi_wgs84)`** *(helper internal)*
   * **Kegunaan:** Mengekstrak satu `Polygon` utama dari AOI untuk keperluan query ke Overpass. Jika AOI berupa `MultiPolygon` (>1 bagian), akan mencatat *warning* dan mengambil bagian dengan luas terbesar.
4. **`_polygon_parts(geom) -> list`** *(helper internal)*
   * **Kegunaan:** Meratakan (`flatten`) geometri `Polygon` / `MultiPolygon` / `GeometryCollection` menjadi list `Polygon` berluas > 0.
5. **`_area_km2(poly) -> float`** *(helper internal)*
   * **Kegunaan:** Menghitung luas poligon (`EPSG:4326`) dalam satuan km² dengan memproyeksikannya sementara ke UTM lokal.
6. **`_split_polygon(poly, max_area_km2=25.0) -> list`** *(helper internal)*
   * **Kegunaan:** Memecah poligon AOI besar menjadi grid kotak-kotak yang luas per selnya ≤ `max_area_km2` agar query Overpass tidak gagal karena ukuran respons terlalu besar.
7. **`_split_in_half(poly) -> list`** *(helper internal)*
   * **Kegunaan:** Membelah satu poligon menjadi 2 bagian (memotong pada sisi yang lebih panjang). Dipakai saat query satu sel grid tetap gagal/timeout.
8. **`_fetch_features_once(poly, tags: dict) -> gpd.GeoDataFrame`** *(helper internal)*
   * **Kegunaan:** Mengambil fitur vektor OSM (`ox.features.features_from_polygon`) pada satu poligon. Jika terjadi error jaringan/timeout/HTTP 413 (selain rate-limit 429) dan luas area masih > `FETCH_MIN_AREA_KM2`, poligon dibelah dua dengan `_split_in_half()` lalu dicoba lagi secara rekursif.
9. **`_fetch_features_chunked(poly, tags: dict, max_area_km2=25.0) -> gpd.GeoDataFrame`** *(helper internal)*
   * **Kegunaan:** Menjalankan `_fetch_features_once()` untuk seluruh sel grid hasil `_split_polygon()`, menggabungkan hasilnya (`pd.concat`), dan membuang fitur duplikat berdasarkan index OSM.
10. **`_fetch_road_graph_once(poly, network_type="walk", max_retries=3)`** *(helper internal)*
    * **Kegunaan:** Mengunduh graf jalan OSM (`ox.graph.graph_from_polygon`) dengan percobaan ulang hingga `max_retries` kali. Jika masih gagal pada area > `FETCH_MIN_AREA_KM2` (selain HTTP 429), area dipecah dua dengan `_split_in_half()` lalu subgraf digabungkan dengan `nx.compose_all()`.
11. **`fetch_road_graph(aoi_wgs84, network_type="walk", max_retries=3)`**
    * **Kegunaan:** Antarmuka publik untuk mengunduh graf jaringan jalan kaki (`network_type="walk"`) dari OSM untuk AOI yang diberikan.
12. **`load_or_fetch_roads(raw_dir, aoi_wgs84, network_type="walk")`**
    * **Kegunaan:** Memuat jaringan jalan dari file lokal `data/raw/roads.(geojson|gpkg|shp)` jika ada; jika tidak ada, memanggil `fetch_road_graph()`.
    * **Pemrosesan file lokal:**
      * Memvalidasi kolom wajib `"roads"` via `validate_layer()`.
      * Memotong jalan yang melintasi batas AOI (`intersection(aoi_geom)`) dan membuang jalan di luar AOI serta geometri non-garis (`LineString`/`MultiLineString`).
      * Menghitung ulang `length_m` dalam UTM lokal dari geometri hasil *clipping*.
      * Membangun `nx.MultiDiGraph` bolak-balik (`u→v` dan `v→u`). *(Catatan: file jalan lokal diasumsikan sudah terpotong di setiap persimpangan / topologically noded.)*
13. **`fetch_buildings(aoi_wgs84, default_occupants=4) -> gpd.GeoDataFrame`**
    * **Kegunaan:** Mengambil seluruh fitur bangunan (`{"building": True}`) dari OSM menggunakan `_fetch_features_chunked()`.
    * **Pemrosesan:** Mengubah `Polygon`/`MultiPolygon` bangunan menjadi satu titik representatif (`representative_point()`), menetapkan kolom `building_id` dan `est_occupants` (diisi `default_occupants` bila kosong).
14. **`fetch_rivers(aoi_wgs84) -> gpd.GeoDataFrame`**
    * **Kegunaan:** Mengambil sungai & badan air dari OSM menggunakan `RIVER_TAGS`.
    * **Pemrosesan penting:** Menetapkan kolom `river_id`, `river_name`, dan `water_type`. Hanya nilai `waterway` yang termasuk `LINEAR_WATERWAYS` (`river`, `stream`, `canal`) yang dipertahankan sebagai aliran; selain itu (termasuk `natural=water`, `boatyard`, `riverbank`) diklasifikasikan sebagai `"water"` agar Fase 2 tidak salah menganggapnya sebagai sungai mengalir.
15. **`_find_local_vector(raw_dir, stem: str) -> Path | None`** *(helper internal)*
    * **Kegunaan:** Mencari file vektor lokal berdasarkan urutan prioritas format: `.geojson` → `.gpkg` → `.shp`.
16. **`load_or_fetch(layer: str, raw_dir, aoi_wgs84, fetch_fn) -> gpd.GeoDataFrame`**
    * **Kegunaan:** Fungsi serbaguna untuk `buildings` dan `rivers`. Jika file lokal ada (`.geojson`/`.gpkg`/`.shp`), file lokal dibaca dan diubah ke `EPSG:4326`; jika tidak ada, menjalankan `fetch_fn(aoi_wgs84)` untuk fetch dari OSM.
17. **`load_tps_layer(raw_dir) -> gpd.GeoDataFrame`**
    * **Kegunaan:** Membaca file lokal `tps_points.(geojson|gpkg|shp)`. Jika tidak tersedia, mengembalikan `GeoDataFrame` kosong berkolom wajib (`tps_id`, `capacity_kg`, `pickup_interval`) dan mencatat *warning* (mendukung *edge case* 0 TPS).

---

### D. `src/data_pipeline/elevation.py`
**Peran:** Menghubungkan data ketinggian tanah (DEM) dengan jaringan jalan dan segmen sungai, serta menyediakan *fallback* medan datar jika file DEM tidak diberikan/hilang.

#### Fungsi
1. **`_parse_bool(val) -> bool`** *(helper internal)*
   * **Kegunaan:** Mengonversi nilai boolean maupun string (`"true"`, `"1"`, `"yes"`, `"False"`) secara aman ke `bool`.
2. **`graph_has_dem(G, metadata: dict | None = None) -> bool`**
   * **Kegunaan:** Membaca status `has_dem` secara aman. Ini penting karena format file `.graphml` menyimpan boolean sebagai string (`'True'`/`'False'`); di Python, `bool('False')` akan salah bernilai `True` jika tidak diparsing dulu.
3. **`attach_elevation_to_graph(G, dem_path=None)`**
   * **Kegunaan:** Menambahkan atribut `elevation` (meter) pada setiap *node* jalan dan `grade` / `grade_abs` (kemiringan per arah ruas jalan) pada setiap *edge*.
   * **Cara kerja:**
     * **Tanpa DEM:** semua `elevation=0.0`, `grade=0.0`, `grade_abs=0.0`, dan `G.graph["has_dem"] = False`.
     * **Dengan DEM:** memanggil `ox.elevation.add_node_elevations_raster(G, str(dem_path), cpus=1)` (`cpus=1` agar stabil di Windows), menambal node yang bernilai non-finite dengan median elevasi valid, memanggil `ox.elevation.add_edge_grades(G)`, lalu set `G.graph["has_dem"] = True`.
4. **`_sample_raster_points(dem_path, xs, ys) -> np.ndarray`** *(helper internal)*
   * **Kegunaan:** Mengambil nilai elevasi raster pada sekumpulan koordinat titik `(xs, ys)` menggunakan `rasterio.sample()`. Jika ada titik bernilai `NoData`/`NaN`, diisi dari titik valid terdekat memakai `scipy.spatial.cKDTree`.
5. **`sample_river_elevation(segments: gpd.GeoDataFrame, dem_path=None) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Mengambil elevasi titik awal (`elev_start`) dan titik akhir (`elev_end`) tiap segmen sungai, lalu menghitung kemiringan geometris:
     `slope = (elev_end - elev_start) / length_m`.
   * **Tanpa DEM:** kolom `elev_start`, `elev_end`, dan `slope` diisi `NaN` (analisis *bottleneck* sungai dinonaktifkan di Fase 2).

---

### E. `src/data_pipeline/cleaner.py`
**Peran:** Membersihkan topologi dan struktur geometri agar siap dipakai untuk perhitungan rute terpendek dan akumulasi sampah per segmen sungai.

#### Fungsi
1. **`keep_largest_component(G)`**
   * **Kegunaan:** Membuang ruas jalan kecil yang terputus/terisolasi dari jaringan utama dengan mengambil komponen terlemah-terhubung terbesar (`nx.weakly_connected_components`). Harus dijalankan **sebelum** proses *snapping* rumah/TPS agar tidak ada agen yang menempel ke pulau jalan terputus.
2. **`rivers_to_lines(rivers: gpd.GeoDataFrame) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Mengonversi fitur sungai berbentuk poligon (`Polygon`/`MultiPolygon`) menjadi garis tepi (`boundary`) lalu memecahnya (`explode`) menjadi `LineString`. Ini sesuai aturan PRD bahwa jarak warga ke sungai lebar dihitung ke **garis tepi terdekat**, bukan ke tengah sungai.
3. **`segment_rivers(lines: gpd.GeoDataFrame, step_m=50.0, min_segment_length_m=5.0) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Memotong setiap garis sungai menjadi segmen-segmen kecil sepanjang ±`step_m` meter (default 50 m) menggunakan `shapely.ops.substring`.
   * **Detail penting:**
     * Melewati potongan garis (*sliver*) yang lebih pendek dari `min_segment_length_m` (default 5 m) agar sampel `slope` DEMNAS tidak bising.
     * Memberikan **`part_id`** per potongan sungai dan **`segment_id` yang dijamin unik** (`{river_id}_p{part_id:02d}_{seq:04d}`) sehingga tidak terjadi tabrakan ID ketika satu sungai terpotong oleh batas AOI.
     * Mempertahankan atribut `river_name` dan `water_type` bila tersedia.
4. **`snap_points_to_graph(points: gpd.GeoDataFrame, G, max_snap_distance_m: float, id_col: str) -> gpd.GeoDataFrame`**
   * **Kegunaan:** Menempelkan (*snap*) setiap titik bangunan atau TPS ke *node* jaringan jalan terdekat (`ox.distance.nearest_nodes`).
   * **Output kolom tambahan:**
     * `street_node`: ID node jalan terdekat.
     * `snap_distance_m`: jarak titik ke node tersebut (meter).
     * `isolated`: bernilai `True` jika `snap_distance_m > max_snap_distance_m` (default 50 m), untuk ditangani dengan *fallback* Euclidean × 1,3 di Fase 2/3.

---

### F. `src/data_pipeline/pipeline.py`
**Peran:** Orkestrator utama yang menyatukan seluruh langkah Fase 1 dari input mentah hingga output bersih di `data/processed*/`.

#### Fungsi
1. **`load_params(path=DEFAULT_CONFIG) -> dict`**
   * **Kegunaan:** Membaca parameter global dari `config/default_params.yaml` menggunakan `yaml.safe_load`.
2. **`run_pipeline(aoi_path, dem_path=None, raw_dir="data/raw", out_dir="data/processed", config_path=DEFAULT_CONFIG, river_step_m=50.0) -> dict`**
   * **Kegunaan:** Menjalankan seluruh alur Fase 1 secara berurutan:
     1. Memuat & memvalidasi AOI, menentukan CRS UTM lokal, dan memproyeksikan AOI ke UTM.
     2. Mengatur cache OSM, memuat/mengunduh graf jalan (`load_or_fetch_roads`), memproyeksikan graf ke UTM, lalu mengambil komponen terbesar (`keep_largest_component`).
     3. Memeriksa `dem_path` (jika file tidak ada → *warning* dan *fallback* medan datar), memproyeksikan DEM ke UTM (`prepare_dem`), lalu memasang elevasi & grade ke graf jalan (`attach_elevation_to_graph`).
     4. Memuat/mengunduh bangunan, memvalidasi skema, memfilter yang beririsan dengan AOI, mengisi `est_occupants`, dan men-*snap* ke graf jalan.
     5. Memuat/mengunduh sungai, memvalidasi skema, memotong (`intersection`) ke AOI, me-`explode`, mengubah ke garis (`rivers_to_lines`), memotong menjadi segmen dengan `min_seg_m = min(min_river_segment_m, river_step_m)` (`segment_rivers`), lalu mengambil elevasi/slope (`sample_river_elevation`).
     6. Memuat TPS lokal (`load_tps_layer`), memvalidasi skema, memfilter ke AOI, dan men-*snap* ke graf jalan.
     7. Menyimpan seluruh output ke `out_dir` dan mengembalikan dictionary metadata (`run_metadata.json`, termasuk `has_dem` lewat `graph_has_dem(G)` dan `counts.isolated_tps`).
3. **`_parse_args()`** *(helper internal)*
   * **Kegunaan:** Membaca argumen baris perintah (`--aoi`, `--dem`, `--raw-dir`, `--out-dir`, `--config`, `--river-step-m`).
4. **`main()`**
   * **Kegunaan:** Titik masuk saat dijalankan lewat CLI (`python -m src.data_pipeline.pipeline ...`), mengonfigurasi format *logging* lalu memanggil `run_pipeline()`.

---

### G. Script Persiapan Data Resmi (`scripts/`)

#### 1. `scripts/siapkan_data_tanahair.py`
**Peran:** Menyiapkan AOI resmi dari File Geodatabase (`BATASWILAYAH_*`) Ina-Geoportal BIG dan menggabungkan/memotong tile `DEMNAS_*.tif` (yang file aslinya belum menyimpan CRS) + menambal celah dengan DEM cadangan.

* **`resolve_gdb(base_dir: Path, kind: str) -> Path`**: Mencari folder `.gdb` asli (termasuk jika terekstrak bertingkat) untuk jenis batas (`KABKOTA`, `KECAMATAN`, `DESA`).
* **`select_aoi(base_dir, level, name, kecamatan, kota) -> gpd.GeoDataFrame`**: Membaca fitur poligon batas wilayah yang cocok persis (`WADMKK` / `WADMKC` / `NAMOBJ`) dengan `pyogrio`; jika tidak ketemu, memberi saran nama yang mirip (*fuzzy match*).
* **`write_aoi(g, out_path, region_name, zone_type) -> gpd.GeoDataFrame`**: Menggabungkan geometri menjadi 2D (`force_2d`), menambah kolom wajib `region_name` & `zone_type`, memvalidasi skema `"aoi"`, lalu menyimpan GeoJSON (`EPSG:4326`).
* **`_fill_nearest(arr, valid) -> np.ndarray`**: Menambal sisa piksel `NaN` dengan tetangga terdekat.
* **`_open_with_crs(path, memfiles)`**: Membuka file raster; jika CRS kosong (kasus tile DEMNAS), menyalinnya ke `MemoryFile` dengan CRS `EPSG:4326`.
* **`build_dem(base_dir, aoi, out_path, fallback_dem, buffer_deg=0.01) -> dict`**: Menggabungkan semua tile `DEMNAS_*.tif`, memotong sesuai bbox AOI + buffer, menambal piksel di luar cakupan tile dengan DEM cadangan (Copernicus GLO-30), dan menyimpan GeoTIFF `float32` terkompresi (`deflate`, `tiled`) ber-CRS `EPSG:4326`.
* **`list_names(base_dir, level, kecamatan, kota) -> None`**: Mencetak daftar nama resmi kabkota/kecamatan/desa dari FileGDB (`--list`).
* **`main()`**: Antarmuka CLI untuk menjalankan `select_aoi`, `write_aoi`, dan `build_dem`.

#### 2. `scripts/import_tps_xlsx.py`
**Peran:** Mengonversi daftar TPS dari file Excel (`Profil_TPS_Bandar_Lampung.xlsx`) menjadi `data/raw/tps_points.geojson` sesuai skema `"tps_points"`.

* **`parse_capacity_to_kg(text, default_kg) -> tuple[float, bool]`**: Membaca teks kapasitas seperti `"8 Ton"` → `(8000.0, True)` atau `"2,5 Ton/hari"` → `(2500.0, True)`. Satuan non-ton/kosong memakai `default_kg` (1.000 kg) dengan flag `kapasitas_terbaca=False`.
* **`main()`**: Membaca sheet `"Data TPS"` (`header=1`), memvalidasi koordinat `lat`/`lon`, membuang duplikat persis (`Nama TPS` + `lat` + `lon`), membuat `tps_id` (`TPS-01`, dst.), menetapkan `pickup_interval` dari `config/default_params.yaml`, mempertahankan kolom metadata TPS, lalu menyimpan sebagai GeoJSON (`EPSG:4326`).

---

## 4. Output yang Dihasilkan Fase 1 (`data/processed*/`)

| File Output | Format / CRS | Isi / Kolom Utama | Kegunaan di Fase Berikutnya |
| :--- | :--- | :--- | :--- |
| **`road_network.graphml`** | GraphML (UTM) | Node: `x`, `y`, `elevation`; Edge: `length`, `grade`, `grade_abs`; Graf: `has_dem` | Fase 2: menghitung jarak efektif berbobot tanjakan (*slope-weighted Dijkstra*). |
| **`households.parquet`** | GeoParquet (UTM) | `building_id`, `est_occupants`, `street_node`, `snap_distance_m`, `isolated`, `geometry` | Fase 2–3: proksi agen rumah tangga (titik awal perjalanan & tetangga). |
| **`river.parquet`** | GeoParquet (UTM) | `river_id`, `part_id`, `segment_id` (unik), `segment_seq`, `length_m`, `river_name`, `water_type`, `elev_start`, `elev_end`, `slope`, `geometry` | Fase 2–3: target buangan sungai, akumulasi sampah per segmen, dan deteksi *bottleneck* (kecualikan `water_type == "water"`). |
| **`tps.parquet`** | GeoParquet (UTM) | `tps_id`, `capacity_kg`, `pickup_interval`, metadata TPS, `street_node`, `snap_distance_m`, `isolated`, `geometry` | Fase 2–3: lokasi TPS tujuan warga & kapasitas penampungan harian. |
| **`dem_utm.tif`** | GeoTIFF (UTM) | Raster elevasi `float32` (meter) | Referensi elevasi UTM / inspeksi QGIS (tidak dibuat bila tanpa DEM). |
| **`aoi_utm.geojson`** | GeoJSON (UTM) | Batas wilayah kajian dalam UTM | Referensi batas wilayah pada visualisasi/ekspor. |
| **`run_metadata.json`** | JSON | `generated_at`, `aoi_path`, `utm_crs`, `has_dem`, `dem_source`, `counts` (termasuk `isolated_tps`), `params` | Reproduksibilitas & sumber kebenaran `has_dem` untuk Fase 2–5. |
| **`osm_cache/`** | Folder JSON | Cache respons Overpass/OSMnx | Mempercepat eksekusi ulang tanpa mengunduh lagi dari internet. |

---

## 5. Cara Menjalankan Fase 1

```powershell
# 1. Jalankan untuk seluruh Kota Bandar Lampung + DEMNAS
.\.venv\Scripts\python.exe -m src.data_pipeline.pipeline `
  --aoi data/raw/aoi_bandar_lampung.geojson `
  --dem data/raw/demnas_bandar_lampung.tif `
  --out-dir data/processed

# 2. Jalankan untuk wilayah pilot (contoh: Kel. Kedaton)
.\.venv\Scripts\python.exe -m src.data_pipeline.pipeline `
  --aoi data/raw/aoi_kedaton.geojson `
  --dem data/raw/demnas_bandar_lampung.tif `
  --out-dir data/processed_pilot_dense

# 3. Jalankan tanpa DEM (fallback medan datar)
.\.venv\Scripts\python.exe -m src.data_pipeline.pipeline `
  --aoi data/raw/aoi_uji_kecil.geojson `
  --out-dir data/processed_tanpa_dem

# 4. Jalankan seluruh unit test Fase 0-1
.\.venv\Scripts\pytest.exe -q
```
