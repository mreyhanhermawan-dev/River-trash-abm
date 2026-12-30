# API Contract — WebGIS Simulasi Aliran Sampah Harian (v1)

Dokumen ini merupakan kontrak komunikasi resmi antara **Frontend** (`FE-01`–`FE-15`), **Backend FastAPI & Tile Servers** (`BE-01`–`BE-14`), dan **Model Simulasi** (`ML-01`–`ML-11`).

---

## 1. Informasi Umum & Konvensi

* **Base URL API:** `{API_BASE_URL}/api/v1` (contoh lokal: `http://localhost:8000/api/v1`)
* **Content-Type:** `application/json` (kecuali endpoint unduhan biner & tile)
* **Kompresi:** Mendukung `Accept-Encoding: gzip` (sangat disarankan untuk `/simulations/{task_id}/result`)
* **Autentikasi:** Tidak diperlukan pada rilis v1 (publik/jaringan internal)
* **Tracing Header:** Setiap respons menyertakan `X-Request-ID` (UUID)
* **CORS:** Dibatasi ke `ALLOWED_ORIGINS` pada environment produksi
* **Rate Limiting:**
  * Endpoint baca (`GET`): `120 req/menit/IP`
  * Endpoint berat (`POST /simulations`, `POST /exports/map-layout`): `10 req/menit/IP`
  * Melebihi batas mengembalikan `429 Too Many Requests` dengan header `Retry-After` (detik).

### Format Error Standar
Seluruh error (`4xx` dan `5xx`) menggunakan struktur JSON berikut:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Parameter simulasi tidak valid.",
    "details": [
      {
        "field": "scenario_id",
        "issue": "Harus salah satu dari S0, S1, S2, S3, S4, S5, S6, S7"
      }
    ],
    "request_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"
  }
}
```

**Kode Error Umum:** `VALIDATION_ERROR` (422), `NOT_FOUND` (404), `JOB_NOT_READY` (409), `RATE_LIMITED` (429), `INTERNAL_ERROR` (500), `SERVICE_UNAVAILABLE` (503).

---

## 2. Enum & Tipe Data Bersama

* **`ScenarioId`:** `"S0" | "S1" | "S2" | "S3" | "S4" | "S5" | "S6" | "S7"`
  * Skenario dengan TPS rekomendasi aktif: `S1`, `S3`
  * Skenario tanpa TPS rekomendasi (`recommended_tps_count = 0`): `S0`, `S2`, `S4`, `S5`, `S6`, `S7`
* **`JobStatus`:** `"QUEUED" | "RUNNING" | "SUCCESS" | "FAILED"`
* **`RainMode`:** `"off" | "stochastic"`
* **`ExportFormat`:** `"png" | "pdf"`
* **`BBox`:** `[min_lon, min_lat, max_lon, max_lat]` dalam `EPSG:4326`

---

## 3. Health Check

### 3.1 Liveness Check
* **Endpoint:** `GET /api/v1/health`
* **Response `200 OK`:**
```json
{
  "status": "ok",
  "version": "1.0.0",
  "timestamp": "2026-12-29T15:30:00Z"
}
```

### 3.2 Readiness Check
* **Endpoint:** `GET /api/v1/health/ready`
* **Response `200 OK` / `503 Service Unavailable`:**
```json
{
  "status": "ready",
  "checks": {
    "postgres": "ok",
    "redis": "ok",
    "storage": "ok"
  }
}
```

---

## 4. Tile Servers (MVT & Raster DEMNAS)

### 4.1 Vector Tiles (Martin / `pg_tileserv`)
* **URL Template:** `{MVT_BASE_URL}/{layer_name}/{z}/{x}/{y}`
* **Layer Tersedia:**
  * `vw_mvt_regions` — Batas kelurahan/kecamatan (`id`, `kelurahan`, `kecamatan`, `level`)
  * `vw_mvt_rivers` — Jaringan sungai & bottleneck (`id`, `region_id`, `name`, `is_bottleneck`, `risk_level`)
  * `vw_mvt_drains` — Selokan/drainase (`id`, `region_id`, `drain_id`)
  * `vw_mvt_tps` — Titik TPS eksisting & rekomendasi (`id`, `region_id`, `tps_code`, `name`, `capacity_kg`, `is_recommended`, `scenario_id`)
* **Response:** `200 OK` (`application/x-protobuf`) atau `204 No Content`.

### 4.2 Raster Tiles DEMNAS (TiTiler COG)
* **URL Template:** `{TITILER_BASE_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url={ENCODED_COG_URL}&colormap_name=terrain&rescale=0,500`
* **Response:** `200 OK` (`image/png`) dengan area *nodata* transparan.

---

## 5. Wilayah & Baseline (`BE-05`, `FE-06`, `FE-08`)

### 5.1 Pencarian Kelurahan / Kecamatan
* **Endpoint:** `GET /api/v1/regions/search`
* **Query Params:**
  * `q` (string, wajib, min 2 karakter)
  * `level` (string, opsional: `"kelurahan"` | `"kecamatan"`)
  * `limit` (int, opsional, default `10`, max `20`)
* **Response `200 OK`:**
```json
{
  "items": [
    {
      "id": 101,
      "kode_wilayah": "1871011001",
      "kelurahan": "Teluk Betung",
      "kecamatan": "Teluk Betung Selatan",
      "kabupaten": "Kota Bandar Lampung",
      "level": "kelurahan",
      "area_km2": 1.42,
      "bbox": [105.2512, -5.4581, 105.2689, -5.4420],
      "centroid": [105.2601, -5.4501]
    }
  ],
  "total": 1
}
```

### 5.2 Data Baseline Wilayah
* **Endpoint:** `GET /api/v1/regions/{region_id}/baseline`
* **Query Params:** `scenario` (enum `S0`–`S7`, default `"S0"`)
* **Response `200 OK`:**
```json
{
  "region": {
    "id": 101,
    "kelurahan": "Teluk Betung",
    "kecamatan": "Teluk Betung Selatan",
    "kabupaten": "Kota Bandar Lampung",
    "bbox": [105.2512, -5.4581, 105.2689, -5.4420],
    "area_km2": 1.42
  },
  "scenario": "S0",
  "model_version": "2.3.0",
  "available_scenarios": ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"],
  "recommended_tps_count": 0,
  "summary": {
    "total_generated_kg": 42500.5,
    "total_waste_to_river_kg": 6120.4,
    "total_direct_river_waste_kg": 4810.2,
    "total_indirect_washoff_kg": 1310.2,
    "total_drain_disposed_kg": 3950.0,
    "total_burned_kg": 2100.0,
    "total_trash_rack_captured_kg": 0.0,
    "tps_overflow_events": 14,
    "river_disposal_share": 0.144,
    "max_mass_balance_error_kg": 0.0000001
  },
  "daily": [
    {
      "day": 1,
      "is_rainy": false,
      "generated_kg": 1416.7,
      "waste_to_river_kg": 195.2,
      "direct_river_kg": 160.1,
      "indirect_washoff_kg": 35.1,
      "drain_disposed_kg": 131.5,
      "trash_rack_captured_kg": 0.0,
      "tps_overflow_count": 0
    }
  ],
  "tps_list": [
    {
      "tps_code": "TPS-01",
      "name": "TPS Pasar Baru",
      "capacity_kg": 2500.0,
      "is_recommended": false,
      "lon": 105.2612,
      "lat": -5.4495
    }
  ]
}
```

---

## 6. Simulasi Harian Asinkron (`BE-06`, `BE-07`, `FE-07`, `FE-08`, `FE-09`)

### 6.1 Ajukan Job Simulasi
* **Endpoint:** `POST /api/v1/simulations`
* **Request Body:**
```json
{
  "region_id": 101,
  "scenario_id": "S5",
  "params": {
    "days": 30,
    "seed": 42,
    "rain_mode": "stochastic",
    "proxy_drain_road_m": 25.0,
    "river_visual_flush_rate": 0.35,
    "drain_cleanup_rate": 0.25,
    "randomize_initial_storage": true
  }
}
```
* **Response `202 Accepted`:**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "QUEUED",
  "region_id": 101,
  "scenario_id": "S5"
}
```

### 6.2 Polling Status Simulasi
* **Endpoint:** `GET /api/v1/simulations/{task_id}/status`
* **Response `200 OK`:**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "RUNNING",
  "progress": 70,
  "stage": "running_abm",
  "error_message": null,
  "updated_at": "2026-12-29T15:31:12Z"
}
```

### 6.3 Ambil Hasil Simulasi & Frame Animasi
* **Endpoint:** `GET /api/v1/simulations/{task_id}/result`
* **Query Params:** `include_frames` (boolean, default `true`)
* **Error Khusus:** `409 Conflict` jika status belum `SUCCESS`.
* **Response `200 OK`:**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "region_id": 101,
  "scenario_id": "S5",
  "model_version": "2.3.0",
  "warnings": [],
  "effective_params": {
    "days": 30,
    "seed": 42,
    "rain_mode": "stochastic",
    "proxy_drain_road_m": 25.0,
    "river_visual_flush_rate": 0.35,
    "drain_cleanup_rate": 0.25,
    "randomize_initial_storage": true
  },
  "summary": {
    "total_generated_kg": 42500.5,
    "total_waste_to_river_kg": 3890.1,
    "total_direct_river_waste_kg": 2910.0,
    "total_indirect_washoff_kg": 980.1,
    "total_drain_disposed_kg": 2840.0,
    "total_burned_kg": 1950.0,
    "total_trash_rack_captured_kg": 820.5,
    "tps_overflow_events": 6,
    "river_disposal_share": 0.0915,
    "max_mass_balance_error_kg": 0.0000001
  },
  "daily": [
    {
      "day": 1,
      "is_rainy": true,
      "generated_kg": 1416.7,
      "waste_to_river_kg": 128.4,
      "direct_river_kg": 92.0,
      "indirect_washoff_kg": 36.4,
      "drain_disposed_kg": 94.1,
      "trash_rack_captured_kg": 28.0,
      "tps_overflow_count": 0
    }
  ],
  "tps_daily": [
    {
      "day": 1,
      "tps_code": "TPS-01",
      "name": "TPS Pasar Baru",
      "stored_kg": 1650.0,
      "capacity_kg": 2500.0,
      "utilization_pct": 66.0,
      "is_overflow": false,
      "is_recommended": false
    }
  ],
  "animation_frames": {
    "time_unit": "relative_hours",
    "min_time": 0.0,
    "max_time": 720.0,
    "trips": [
      {
        "id": "trip-1-001",
        "day": 1,
        "pathway": "river_direct",
        "volume_kg": 12.5,
        "path": [
          [105.2581, -5.4482],
          [105.2590, -5.4489],
          [105.2602, -5.4494]
        ],
        "timestamps": [8.0, 8.5, 9.2]
      }
    ],
    "daily_points": [
      {
        "day": 1,
        "lon": 105.2602,
        "lat": -5.4494,
        "type": "river_hotspot",
        "volume_kg": 45.2
      }
    ]
  }
}
```
*Catatan Deck.gl:* `timestamps` menggunakan angka relatif `0..N` (jam relatif dari Hari 1 jam 00:00) agar aman dari presisi float 32-bit GPU WebGL.

---

## 7. Perbandingan Skenario & Wilayah (`BE-08`, `FE-11`)

### 7.1 Bandingkan Skenario atau Wilayah
* **Endpoint:** `POST /api/v1/comparisons`
* **Request Body (Mode Skenario):**
```json
{
  "mode": "scenarios",
  "region_ids": [101],
  "scenario_ids": ["S0", "S1", "S5"]
}
```
* **Request Body (Mode Wilayah):**
```json
{
  "mode": "regions",
  "region_ids": [101, 102],
  "scenario_ids": ["S0"]
}
```
* **Response `200 OK`:**
```json
{
  "mode": "scenarios",
  "baseline_reference": "S0",
  "items": [
    {
      "region_id": 101,
      "region_label": "Teluk Betung, Teluk Betung Selatan",
      "scenario_id": "S0",
      "model_version": "2.3.0",
      "available": true,
      "summary": { "total_waste_to_river_kg": 6120.4, "tps_overflow_events": 14 },
      "delta_vs_baseline": { "total_waste_to_river_pct": 0.0, "tps_overflow_pct": 0.0 },
      "daily": []
    },
    {
      "region_id": 101,
      "region_label": "Teluk Betung, Teluk Betung Selatan",
      "scenario_id": "S5",
      "model_version": "2.3.0",
      "available": true,
      "summary": { "total_waste_to_river_kg": 3890.1, "tps_overflow_events": 6 },
      "delta_vs_baseline": { "total_waste_to_river_pct": -36.44, "tps_overflow_pct": -57.14 },
      "daily": []
    }
  ]
}
```

---

## 8. Modul Ekspor GIS & Peta Layout Cetak (`BE-09`, `BE-10`, `FE-12`)

### 8.1 Daftar Layer GeoJSON Tersedia
* **Endpoint:** `GET /api/v1/exports/geojson/layers`
* **Query Params:** `region_id`, `scenario_id` (`S0`–`S7`), `task_id` (opsional)
* **Response `200 OK`:**
```json
{
  "region_id": 101,
  "scenario_id": "S5",
  "layers": [
    { "key": "boundary", "label": "Batas Wilayah", "feature_count": 1, "available": true },
    { "key": "rivers", "label": "Jaringan Sungai & Bottleneck", "feature_count": 24, "available": true },
    { "key": "risk", "label": "Hotspot Risiko Rumah Tangga", "feature_count": 120, "available": true },
    { "key": "recommended_tps", "label": "TPS Rekomendasi", "feature_count": 0, "available": false },
    { "key": "isochrones", "label": "Isochrone Cakupan TPS", "feature_count": 6, "available": true }
  ]
}
```

### 8.2 Unduh Layer GeoJSON / ZIP
* **Endpoint:** `GET /api/v1/exports/geojson/download`
* **Query Params:** `region_id`, `scenario_id` (`S0`–`S7`), `layer` (`boundary` | `rivers` | `bottleneck` | `risk` | `recommended_tps` | `isochrones` | `all`), `task_id` (opsional)
* **Response `200 OK`:** Binary stream `application/geo+json` atau `application/zip` dengan `Content-Disposition: attachment; filename="gis_teluk_betung_S5_rivers.geojson"`.

### 8.3 Ajukan Pembuatan Peta Layout Kartografi Cetak (PNG 300 DPI / PDF)
* **Endpoint:** `POST /api/v1/exports/map-layout`
* **Request Body:**
```json
{
  "region_id": 101,
  "scenario_id": "S5",
  "task_id": null,
  "format": "png",
  "include_inset": true,
  "inset_mode": "auto",
  "custom_title": "Peta Risiko Aliran Sampah — Kel. Teluk Betung (S5)"
}
```
* **Response `202 Accepted`:**
```json
{
  "export_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "status": "QUEUED"
}
```

### 8.4 Polling Status Peta Layout Cetak
* **Endpoint:** `GET /api/v1/exports/{export_id}/status`
* **Response `200 OK`:**
```json
{
  "export_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "status": "SUCCESS",
  "format": "png",
  "file_size_bytes": 2485120,
  "warnings": ["recommended_tps_empty_for_scenario"],
  "download_url": "/api/v1/exports/7c9e6679-7425-40de-944b-e07fc1f90ae7/download",
  "expires_at": "2026-12-30T15:35:00Z"
}
```

### 8.5 Unduh File Peta Layout Cetak
* **Endpoint:** `GET /api/v1/exports/{export_id}/download`
* **Response `200 OK`:** Binary `image/png` atau `application/pdf` dengan `Content-Disposition: attachment; filename="peta_layout_teluk_betung_S5_300dpi.png"`.
* **Error Khusus:** `404 Not Found` (kedaluwarsa / tidak ada), `409 Conflict` (masih diproses).

---

## 9. Kontrak Internal Backend <-> Model (`simulation/`)

Backend (`BE-06`) memanggil package `simulation/` melalui satu fungsi publik (`ML-09`):

```python
from simulation.inference import run_region_simulation

result = run_region_simulation(
    spatial_input=spatial_bundle,   # GeoDataFrames (boundary, households, roads, rivers, drains, tps) + demnas_cog_path
    config_dict=validated_params,   # Sesuai SimulationRequest.params + scenario_id
    progress_callback=on_progress,  # Callable[[int, str], None] -> update DB progress
)
```

* **Return Value:** Objek `SimulationOutputSchema` (Pydantic v2) yang 100% JSON-serializable (`result.model_dump(mode="json")`), langsung sesuai dengan struktur `summary`, `effective_params`, `daily`, `tps_daily`, `animation_frames`, dan `warnings` pada bagian **6.3**.
* **Exception Terstandar:** `SimulationInputError` (input/geometri ilegal) dan `SimulationExecutionError` (kegagalan komputasi internal).