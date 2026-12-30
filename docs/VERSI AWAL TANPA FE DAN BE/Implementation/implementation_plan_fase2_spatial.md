# Implementation Plan: Fase 2 — Spatial Network & Bottleneck Engine

## Goal Description

Mengimplementasikan **Fase 2** (`src/spatial/`) untuk mengolah output Fase 1 (`road_network.graphml`, `households.parquet`, `river.parquet`, `tps.parquet`, `run_metadata.json`) menjadi input spasial siap pakai bagi simulasi ABM Fase 3:
- **`households_spatial.parquet`** — memuat `d_eff_tps`, `d_eff_sungai`, `nearest_tps_id`, `nearest_river_segment_id`, `weight`, dan metadata snap/cluster.
- **`river_bottleneck.parquet`** — segmen sungai mengalir yang sudah diorientasikan hulu→hilir per `(river_id, part_id)` dan ditandai kandidat rawan sumbatan (`is_bottleneck_candidate`).
- **`spatial_metadata.json`** — ringkasan eksekusi Fase 2 (jumlah agen sebelum/sesudah clustering, `has_dem`, jumlah `isolated`, jumlah kandidat bottleneck, waktu eksekusi).

```mermaid
flowchart LR
    IN["Output Fase 1<br/>road_network.graphml, households.parquet,<br/>river.parquet, tps.parquet, run_metadata.json"] --> C["clustering.py<br/>Greedy KDTree 25 m<br/>(jika > 5.000 rumah)"]
    C --> N["network_analysis.py<br/>effective_length + G.reverse()<br/>Multi-Source Dijkstra + hybrid isolated"]
    IN --> B["bottleneck.py<br/>Orientasi (river_id, part_id)<br/>kecualikan water_type == 'water'"]
    N --> R["run_spatial.py (CLI)"]
    B --> R
    R --> OUT["households_spatial.parquet<br/>river_bottleneck.parquet<br/>spatial_metadata.json"]
```

---

## Status Implementasi (Revisi Audit)

> **Status:** SELESAI & TERVERIFIKASI (41 passed). Keputusan Open Question: **Opsi A** - `water_type == "water"` dikecualikan di `network_analysis.py` dan `bottleneck.py`.
>
> Perbaikan audit yang sudah diterapkan: (1) `water_type == "water"` disaring konsisten sebelum `d_eff_sungai`/`nearest_river_segment_id` dan deteksi bottleneck; (2) `MultiDiGraph` diringkas menjadi `DiGraph` ringan dengan bobot `effective_length` minimum antar-edge paralel; (3) tie-breaker heap memakai counter monoton; (4) kondisi kosong setelah filter water dan `G`/TPS/sungai kosong ditangani dengan `inf`/`None` tanpa `NaN`; (5) `street_node` dinormalisasi untuk node `int`/`str`/tuple GraphML; (6) `flow_slope = (elev_down - elev_up) / length_m` dengan `abs(flow_slope) < slope_threshold`, part flat dipertahankan urutannya; (7) clustering mencatat warning bila masih `> max_agents`; (8) `spatial_metadata.json` mencatat `counts`, `isolated_tps`, `max_tps_snap_m`, `unreachable_tps_households`, `unreachable_river_households`, `duration_s`, `has_dem`.

---

## Proposed Changes

### 1. Spatial Clustering (`src/spatial/clustering.py`)
#### [MODIFY] [clustering.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/clustering.py)
- Fungsi `cluster_households(households, G, max_agents=5000, radius_m=25.0, max_snap_distance_m=50.0) -> gpd.GeoDataFrame`:
  - Jika `len(households) <= max_agents`: kembalikan salinan dengan `weight = 1` dan `is_super_agent = False`.
  - Jika `len(households) > max_agents`:
    - Bangun `scipy.spatial.cKDTree` dari koordinat `(x, y)` UTM (urutan deterministik berdasarkan `building_id`).
    - Greedy clustering: untuk setiap titik yang belum diklaim, ambil semua tetangga belum diklaim dalam `radius_m`, hitung centroid rata-rata, `weight = jumlah rumah`, `est_occupants = total penghuni`, dan `building_id = f"CL-{idx:05d}"`.
    - Re-snap centroid *Super-Agent* ke graf `G` menggunakan `snap_points_to_graph(..., max_snap_distance_m, id_col="building_id")`.

---

### 2. Slope-Weighted Network Analysis (`src/spatial/network_analysis.py`)
#### [MODIFY] [network_analysis.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/network_analysis.py)
- Fungsi `add_effective_length(G, beta: float = 5.0)`:
  - Untuk setiap edge `(u, v, k, data)`:
    ```python
    grade = float(data.get("grade", 0.0) or 0.0)
    length = float(data.get("length", 0.0) or 0.0)
    data["effective_length"] = length * (1.0 + beta * max(0.0, grade))
    ```
- Helper `_multi_source_dijkstra_with_offsets(G_rev, sources: list[tuple[int, str, float]], weight="effective_length")`:
  - Menggunakan `heapq` dengan tuple `(dist, tie_idx, node, source_id)` dan counter monoton untuk menjalankan Dijkstra multi-sumber dengan **offset awal** per sumber (jarak *snap* TPS atau titik tengah segmen sungai), sehingga mengembalikan `(dist_map, source_id_map)` yang akurat untuk **jarak efektif minimum** beserta **ID sumber terdekat** (`tps_id` / `segment_id`) — pada **`G.reverse(copy=False)`** agar bobot mencerminkan perjalanan **rumah → TPS/sungai**.
- Helper `_point_offset(row, isolated_factor=1.3) -> float`:
  - `snap_distance_m * isolated_factor` jika `isolated == True`, else `snap_distance_m`.
- Fungsi `compute_spatial_distances(households, tps, rivers, G, beta=5.0, isolated_factor=1.3) -> gpd.GeoDataFrame`:
  - Membangun `DiGraph` ringan (`_to_effective_digraph`) dan menormalisasi `street_node` via `_resolve_node_map()`; node tidak ditemukan/unreachable -> `inf`/`None` + warning.
  - Menyaring `water_type == "water"` serta geometri kosong/0-panjang sebelum interpolasi titik tengah segmen sungai (Opsi A).
  - **`d_eff_tps` & `nearest_tps_id`**:
    - Jika `tps` kosong → `d_eff_tps = float("inf")`, `nearest_tps_id = None` (tanpa error).
    - Jika ada TPS → hitung offset tiap TPS via `_point_offset`, jalankan `_multi_source_dijkstra_with_offsets(G_rev, ...)`, lalu tambahkan offset tiap rumah via `_point_offset`.
  - **`d_eff_sungai` & `nearest_river_segment_id`**:
    - Jika `rivers` kosong → `d_eff_sungai = float("inf")`, `nearest_river_segment_id = None`.
    - Jika ada sungai → ambil titik tengah (`interpolate(0.5, normalized=True)`) setiap segmen sungai, *snap* ke node terdekat di `G` (`ox.distance.nearest_nodes`), jalankan `_multi_source_dijkstra_with_offsets(G_rev, ...)`, lalu tambahkan offset tiap rumah.
  - Catat *warning log* jika terdapat rumah atau TPS `isolated = True`.

---

### 3. River Orientation & Bottleneck Detection (`src/spatial/bottleneck.py`)
#### [MODIFY] [bottleneck.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/bottleneck.py)
- Fungsi `detect_bottleneck_candidates(rivers, has_dem: bool, slope_threshold: float = 0.01) -> gpd.GeoDataFrame`:
  - Menangani input kosong maupun kosong setelah filter `water_type != "water"`; kolom `flow_slope = (elev_down - elev_up) / length_m`.
  - Jika `rivers` kosong: kembalikan GeoDataFrame kosong dengan kolom output lengkap.
  - Kecualikan badan air tertutup: `water_type != "water"` (jika kolom `water_type` ada).
  - Untuk setiap grup `(river_id, part_id)` (urut `segment_seq`):
    - Bandingkan `elev_start` segmen pertama vs `elev_end` segmen terakhir (jika `has_dem` dan kedua nilai *finite*).
    - Jika `elev_end_part > elev_start_part`, balik urutan aliran (`flow_order` hulu→hilir) dan balik tanda `slope` serta `elev_start`/`elev_end` yang berorientasi aliran (`elev_up`, `elev_down`, `flow_slope`).
    - Tetapkan `downstream_segment_id` ke segmen berikutnya di dalam part tersebut (`None` untuk segmen paling hilir).
  - Jika `has_dem` bernilai `True`: `is_bottleneck_candidate = flow_slope.abs() < slope_threshold`.
  - Jika `has_dem` bernilai `False`: log *warning*, set `is_bottleneck_candidate = False`, `bottleneck_enabled = False`.

---

### 4. Orkestrator CLI (`src/spatial/run_spatial.py`)
#### [NEW] [run_spatial.py](file:///d:/ILKOM/project%20abm%20sampah/src/spatial/run_spatial.py)
- CLI:
  ```powershell
  .\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_dense
  ```
- Membaca `road_network.graphml`, `households.parquet`, `river.parquet`, `tps.parquet`, `run_metadata.json`, dan `config/default_params.yaml`.
- Menggunakan `graph_has_dem(G, meta)` dari `src.data_pipeline.elevation`.
- Menjalankan `cluster_households()` → `compute_spatial_distances()` → `detect_bottleneck_candidates()`.
- Menyimpan ke folder `--in-dir`: `households_spatial.parquet`, `river_bottleneck.parquet`, dan `spatial_metadata.json`.

---

### 5. Unit Tests (`tests/test_spatial.py`)
#### [NEW] [test_spatial.py](file:///d:/ILKOM/project%20abm%20sampah/tests/test_spatial.py)
- `test_slope_weighting_direction_and_parallel_edges`: pastikan rute menanjak (`grade > 0`) dari rumah ke TPS memiliki `d_eff_tps > length`, rute menurun tetap `effective_length == length`, dan edge paralel memakai bobot minimum.
- `test_dijkstra_tie_breaker_same_node`, `test_node_normalization_mixed_types`: menguji tie-breaker node/offset sama dan normalisasi node `int`/string/tuple.
- `test_no_tps_edge_case`: jika `tps` kosong → `d_eff_tps == inf`, `nearest_tps_id is None`, bebas `NaN`/error.
- `test_isolated_hybrid_offset`: pastikan rumah `isolated=True` mendapat penalti `snap_distance_m * 1.3`.
- `test_clustering_above_threshold`: pastikan `> max_agents` digabung menjadi *Super-Agent* dengan total `weight` == jumlah rumah awal.
- `test_bottleneck_orientation_and_water_filter`: pastikan `(river_id, part_id)` terbalik diorientasikan hulu→hilir, `water_type == "water"` dikecualikan, dan `has_dem=False` menonaktifkan kandidat bottleneck.

---

## Verification Plan

### Automated Tests
```powershell
.\.venv\Scripts\pytest.exe -q
```

### Manual Verification
Jalankan `run_spatial.py` pada kedua lokasi pilot dan verifikasi hasilnya (tidak ada `NaN` pada `d_eff_tps`/`d_eff_sungai`/`nearest_river_segment_id`, waktu eksekusi jauh di bawah batas ≤ 20 detik untuk 1.000 agen):
```powershell
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_dense
.\.venv\Scripts\python.exe -m src.spatial.run_spatial --in-dir data/processed_pilot_residential
```
