# Implementation Plan: Fase 2 (Hasil Audit Potensi Bug)

> **Status: SELESAI & TERVERIFIKASI** - seluruh 8 temuan audit sudah ditangani di kode dan diuji (`pytest -q` -> 41 passed). Keputusan Open Question: **Opsi A** (`water_type == "water"` dikecualikan di `network_analysis.py` dan `bottleneck.py`). Terverifikasi pada pilot Kedaton, Jagabaya II, `data/processed_tanpa_dem`, dan AOI kota.

## Goal Description

Hasil pemeriksaan terhadap **rencana Fase 2** ([implementation_plan_fase2_spatial.md](file:///C:/Users/M.%20Ilham%20Firdaus/.gemini/antigravity/brain/b6db8a91-5604-4107-a636-77d3b76f707c/implementation_plan_fase2_spatial.md)) dan **output aktual Fase 1** (`data/processed`, `data/processed_pilot_dense`, `data/processed_pilot_residential`, `data/processed_tanpa_dem`) menemukan **8 potensi bug nyata / celah desain** yang harus diantisipasi langsung di kode Fase 2 agar tidak menjadi error atau ketidakkonsistenan data di Fase 3.

### Bukti Pemeriksaan Data Aktual Fase 1

| Dataset | Node / Edge (`weak`/`strong`) | `street_node` hilang | `water_type` | Flowing parts (`reversed` / `flat_ends`) |
| :--- | :--- | :---: | :--- | :--- |
| `kota` (`data/processed`) | 30.644 / 77.184 (`1` / `1`) | HH: 0, TPS: 0 | `stream: 739`, `river: 365`, `water: 205` | 45 (`9` / `1`) |
| `kedaton` (`pilot_dense`) | 328 / 766 (`1` / `1`) | HH: 0, TPS: 0 | `stream: 49` | 17 (`6` / `0`) |
| `jagabaya_ii` (`pilot_residential`) | 251 / 610 (`1` / `1`) | HH: 0, TPS: 0 | `stream: 13` | 9 (`3` / `0`) |
| `tanpa_dem` | 34 / 72 (`1` / `1`) | HH: 0, TPS: 0 | kosong (`0` segmen) | 0 (`0` / `0`) |

---

## Ringkasan Potensi Bug Fase 2

1. **[Tinggi] Ketidakcocokan filter `water_type` antara `network_analysis.py` dan `bottleneck.py`**
   - Pada `data/processed/river.parquet`, ada **205 segmen `water_type == "water"`**.
   - Jika `network_analysis.py` memakai semua baris `river.parquet` sementara `bottleneck.py` membuang `water_type == "water"`, maka `nearest_river_segment_id` beberapa rumah tangga dapat merujuk ke segmen `"water"` yang **tidak ada di `river_bottleneck.parquet`**. Di Fase 3, sampah dari rumah tersebut akan hilang diam-diam (*silent drop*) saat di-join atau memicu `KeyError`.
2. **[Tinggi] Iterasi edge paralel pada `MultiDiGraph.reverse(copy=False)`**
   - `road_network.graphml` dimuat sebagai **`MultiDiGraph`**. Pada `G_rev.adj[u]`, nilai untuk setiap tetangga `v` adalah dict `{edge_key: attr_dict}`, bukan langsung `attr_dict`.
   - Jika Dijkstra manual membaca `data["effective_length"]` tanpa loop `key`, akan langsung crash `KeyError`.
3. **[Tinggi] Tie-breaker `heapq` di `_multi_source_dijkstra_with_offsets()`**
   - Jika dua sumber (mis. 2 segmen sungai atau 2 TPS) ter-snap ke node yang sama dengan offset yang sama, Python membandingkan elemen tuple berikutnya (`node` atau `source_id`). Bila tipe `source_id` campur (`str`/`None`) atau `node` berupa `tuple`/`str` dari jalan lokal, akan crash **`TypeError`**.
4. **[Sedang] `flowing.empty` setelah filter `water_type != "water"`**
   - Rencana awal hanya mengecek `if rivers.empty:`. Jika suatu AOI hanya punya kolam/danau (`water_type == "water"`), dataframe hasil filter menjadi kosong dan `groupby`/`elev_start.iloc[0]` bisa error.
5. **[Sedang] Tipe `street_node` & node dari `roads.geojson` lokal**
   - Pada data OSM semua ID node bertipe `int` (sesuai `int64` di Parquet). Namun jika user memakai `roads.geojson`/`.shp` lokal, node berupa *tuple* koordinat yang saat disimpan/dimuat ulang lewat GraphML berubah menjadi *string* `"(105.2, -5.4)"`. Tanpa normalisasi/validasi keanggotaan `node in G`, seluruh rumah bisa mendapat jarak `inf`.
6. **[Sedang] `inf / inf = NaN` (dan kasus `data/processed_tanpa_dem`)**
   - `data/processed_tanpa_dem` memiliki **0 TPS dan 0 sungai** → `d_eff_tps = inf` dan `d_eff_sungai = inf`. Fase 2 harus mengembalikan `inf` dan `None` secara bersih (tanpa `NaN` atau crash pada `interpolate()`/`nearest_nodes()`), dan Fase 3 harus mengecek `np.isinf(d_eff_tps)` lebih dulu (`PBC = 0.0`) sebelum membagi.
7. **[Sedang] Konvensi tanda `flow_slope` & kasus `flat_ends` (`e1 == e0`)**
   - Di `kota`, ada `9` *flowing parts* yang terbalik (`e1 > e0`) dan `1` part datar (`721516638,0`, `e0 = e1 = 4.02`). Setelah diorientasikan hulu→hilir, `elev_down <= elev_up` sehingga `(elev_down - elev_up) / length_m` bernilai **negatif**.
   - Jika kode membandingkan `flow_slope < 0.01` tanpa `abs()`, **semua** segmen menurun terjal akan salah ditandai sebagai *bottleneck*. Wajib memakai `abs(flow_slope) < slope_threshold`.
   - Selain itu, 5 part di `kota` memiliki mayoritas segmen pendek yang sedikit naik/turun berlawanan dengan tren ujung (`e0` vs `e1`) akibat *noise* DEMNAS, namun selisih bersih ujung (`sum_dz`) tetap paling stabil (mis. `562389697,0` turun `-1.92 m` meski 6/10 segmen terpengaruh *noise*).
8. **[Rendah / Skala] Hasil clustering 25 m pada AOI kota masih > 5.000 agen**
   - Uji coba cepat pada `data/processed/households.parquet` menunjukkan *Greedy KDTree* radius 25 m sangat cepat (**0,54 detik**), tetapi hasilnya **146.249 → 44.413 *Super-Agent*** (masih jauh di atas batas NFR 5.000 agen). Kedua pilot (Kedaton `559`, Jagabaya II `2.629`) aman karena di bawah 5.000.

> [!NOTE]
> Catatan penting: 18/75 TPS di `data/processed` berstatus `isolated = True` (jarak snap terjauh **464,4 m** → offset hybrid **603,7 m**). Ini bukan bug kode, tetapi perlu dicatat di `spatial_metadata.json` dan warning log.

---

## Open Questions

> [!IMPORTANT]
> **Sudah diputuskan user: Opsi A** - segmen `water_type == "water"` (kolam/danau/`boatyard`) **dikecualikan juga** dari `d_eff_sungai` dan `nearest_river_segment_id` agar 100% sinkron dengan `river_bottleneck.parquet`.

---

## Proposed Changes

### 1. Spatial Clustering (`src/spatial/clustering.py`)
#### [MODIFY] [clustering.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/clustering.py)
- Gunakan `cKDTree` dengan loop hanya pada titik yang belum diklaim (`claimed` mask) — jangan `query_ball_tree` — agar memori rendah dan eksekusi AOI kota ~0,5 detik.
- Urutkan input berdasarkan `building_id` agar deterministik; simpan `crs` UTM; re-snap via `snap_points_to_graph()`.
- Pertahankan kolom `weight` (jumlah rumah), `est_occupants` (total penghuni), dan `is_super_agent`.
- Catat *warning log* jika hasil clustering masih `> max_agents` (kasus AOI kota: 44.413 *Super-Agent*).

---

### 2. Slope-Weighted Network Analysis (`src/spatial/network_analysis.py`)
#### [MODIFY] [network_analysis.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/network_analysis.py)
- **`add_effective_length(G, beta=5.0)`**: validasi `length` & `grade` *finite*, lalu bangun **`DiGraph` ringan** dengan bobot `effective_length` minimum di antara edge paralel `(u, v)` (menghindari bug `KeyError` pada `MultiDiGraph.reverse()` dan mempercepat Dijkstra).
- **Normalisasi `street_node`**: buat helper `_resolve_node_map(nodes, G)` yang memastikan kecocokan tipe data (`int`/`str`) dan memberi error/fallback jelas jika node tidak ditemukan di `G`.
- **`_multi_source_dijkstra_with_offsets(G_rev, sources)`**: gunakan tuple heap `(dist, tie_idx, node, source_id)` dengan counter monoton `tie_idx` (mencegah `TypeError` saat jarak & node sama) dan lewati entri usang (`if d > best_dist[u]: continue`).
- **Konsistensi filter sungai**: jika disetujui di Open Question, saring `water_type != "water"` sebelum menghitung `d_eff_sungai` & `nearest_river_segment_id`; tangani juga geometri kosong/0-panjang sebelum `interpolate(0.5, normalized=True)`.
- **Edge cases**: `G` kosong, `tps` kosong, `rivers` kosong (seperti `data/processed_tanpa_dem`), dan node unreachable (`np.isinf`) dicatat di *warning log*.

---

### 3. River Orientation & Bottleneck Detection (`src/spatial/bottleneck.py`)
#### [MODIFY] [bottleneck.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/bottleneck.py)
- Tangani baik `rivers.empty` **maupun** `flowing.empty` (setelah filter `water_type != "water"`).
- Orientasikan tiap `(river_id, part_id)` berdasarkan `elev_start` segmen pertama vs `elev_end` segmen terakhir; jika `elev_end_part == elev_start_part` (*flat*), pertahankan urutan asli tanpa error.
- Tetapkan kolom eksplisit: `elev_up`, `elev_down`, `flow_slope` (`(elev_down - elev_up) / length_m`), `flow_order`, `downstream_segment_id`, `is_bottleneck_candidate = flow_slope.abs() < slope_threshold`, dan `bottleneck_enabled`.
- Jika `has_dem` bernilai `False`: log *warning*, set `is_bottleneck_candidate = False`, `bottleneck_enabled = False`.

---

### 4. Orkestrator CLI (`src/spatial/run_spatial.py`)
#### [NEW] [run_spatial.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/run_spatial.py)
- Membaca output Fase 1 + `config/default_params.yaml`, memakai `graph_has_dem(G, meta)`.
- Menjalankan `cluster_households()` → `compute_spatial_distances()` → `detect_bottleneck_candidates()`.
- Menyimpan `households_spatial.parquet`, `river_bottleneck.parquet`, dan `spatial_metadata.json` (mencatat `counts`, `isolated_tps`, `max_tps_snap_m`, `unreachable_tps_households`, `unreachable_river_households`, `duration_s`, `has_dem`).

---

### 5. Unit Tests (`tests/test_spatial.py`)
#### [NEW] [test_spatial.py](file:///d:/ILKOM/project%20abm%20sampah/tests/test_spatial.py)
- `test_slope_weighting_direction_and_parallel_edges`: menguji `MultiDiGraph` dengan edge paralel dan membuktikan rute menanjak rumah→TPS memiliki `d_eff_tps > length`, sedangkan rute menurun tetap `effective_length == length`.
- `test_dijkstra_tie_breaker_same_node`: 2 TPS/sungai pada `street_node` & offset identik tidak memicu `TypeError`.
- `test_no_tps_and_no_river_edge_case`: keduanya kosong → `inf`/`None` tanpa `NaN`/crash.
- `test_isolated_hybrid_offset`: rumah & TPS `isolated=True` mendapat faktor `1.3`.
- `test_clustering_above_threshold`: `weight` konservatif dan hasil deterministik.
- `test_bottleneck_orientation_flat_and_water_only`: menangani part terbalik, part datar (`e1 == e0`), input yang seluruhnya `water_type == "water"`, dan `has_dem=False`.

---

## Verification Plan

### Automated Tests
```powershell
.\.venv\Scripts\pytest.exe -q
```

### Manual Verification
Jalankan `run_spatial.py` pada kedua pilot **dan** `data/processed_tanpa_dem` untuk memastikan semua kasus nyata lulus tanpa `NaN`/crash (target ≤ 20 detik untuk 1.000 agen):
```powershell
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_dense
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_residential
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_tanpa_dem
```
