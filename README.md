# River Waste ABM & TPS Optimization

Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial & Kontur (DEMNAS).

Spesifikasi:
- `docs/prd_spesifikasi_teknis_simulasi_sampah_sungai_optimasi_tps_v1.5.md` (PRD v1.5)
- `docs/implementation_plan_simulasi_sampah_sungai_optimasi_tps (1).md`
- Ringkasan perbaikan: `docs/perbaikan/perbaikan_simulasi_telemetri_animasi_perbandingan.md`

## Stack

Python 3.12, library yang dipinned di `requirements.txt`:
`osmnx`, `networkx`, `geopandas`, `shapely`, `rasterio`, `mesa`, `numpy`, `pandas`, `scipy`, `pyyaml`, `openpyxl`, `joblib`, `pyarrow`, `streamlit`, `folium`, `streamlit-folium`, `plotly`, `pytest`.

## Struktur

```text
config/default_params.yaml     # Parameter global (TPB, bobot tanjakan, ambang bottleneck, burn-in, dll.)
data/raw/                      # Input AOI (.geojson), DEM (.tif), titik TPS eksisting
data/processed*/               # Output pipeline (cache graph, jarak, simulasi, MC)
src/data_pipeline/             # pipeline Fase 1 (AOI/DEM/raw tiles → layer parquet)
src/spatial/                   # jaringan, jarak efektif, bottleneck, klaster
src/simulation/               # ABM: agents, model, scenarios, telemetry harian
src/experiments/              # Monte Carlo (S0–S3), konvergensi, selisih berpasangan, sensitivitas, coverage
src/export/                   # ekspor GIS (GeoJSON strict, EPSG:4326)
src/regions.py                # metadata wilayah, multi-kelurahan AOI, validasi TPS, persistensi wilayah baru
app/dashboard.py              # Streamlit dashboard (peta, analisis skenario, perbandingan dinamis, upload)
tests/                        # pytest
```

## Setup

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## Data Resmi (Ina-Geoportal)

1. Unduh dari `tanahair.indonesia.go.id` lalu letakkan di `data/data download/`:
   - batas wilayah (FileGDB `BATASWILAYAH_*`),
   - tile DEMNAS (`DEMNAS_*.tif`),
   - `Profil_TPS_Bandar_Lampung.xlsx`.
2. Siapkan AOI (default: Kota Bandar Lampung) + gabungkan tile DEMNAS (CRS EPSG:4326,
   crop ke AOI; area di luar cakupan tile ditambal DEM cadangan `data/raw/dem_bandar_lampung.tif`):

```powershell
.\.venv\Scripts\python.exe scripts\siapkan_data_tanahair.py
```

Untuk kelurahan pilot (AOI lebih kecil, mis. 1 kelurahan):

```powershell
.\.venv\Scripts\python.exe scripts\siapkan_data_tanahair.py --level desa --name "Kedaton" --zone-type dense --skip-dem
```

3. Konversi data TPS dari Excel (75 titik; 12 titik bersatuan non-ton memakai kapasitas default
   dan ditandai `kapasitas_terbaca=false`; filter ke AOI dilakukan otomatis oleh pipeline):

```powershell
.\.venv\Scripts\python.exe scripts\import_tps_xlsx.py
```

4. Jalankan pipeline Fase 1:

```powershell
.\.venv\Scripts\python.exe -m src.data_pipeline.pipeline --aoi data/raw/aoi_bandar_lampung.geojson --dem data/raw/demnas_bandar_lampung.tif
```

5. Jalankan pipeline Fase 4 (Monte Carlo S0–S7 v2.3; `--backend sequential` default, atau `--backend loky --n-jobs -1` untuk multi-proses):

```powershell
.\.venv\Scripts\python.exe -m src.experiments.run_experiments --in-dir data/processed_pilot_dense_v2.3 --config config/default_params_v2_3.yaml --backend sequential
```

6. Jalankan dashboard (Streamlit):

```powershell
.\.venv\Scripts\python.exe -m streamlit run app/dashboard.py
```

## Perintah test

```bash
.\.venv\Scripts\python.exe -m pytest -q
```

(Atau `python -m pytest -q`.)

## Fitur utama

- **Dashboard** (4 tab): peta interaktif (folium), analisis skenario S0–S3, perbandingan dinamis lintas wilayah (2+ wilayah, dengan normalisasi per rumah dan peringatan bila metadata berbeda), upload AOI/DEM/TPS terisolasi, ekspor GIS.
- **Animasi Level 1**: aktivitas harian (event `tps`/`river`/`overflow`) dengan selector hari; frame telemetri disimpan sebagai `sim_events.parquet`, `sim_tps_daily.parquet`, `sim_river_daily.parquet`.
- **Perbandingan lintas kelurahan**: pilih 2+ wilayah (folder pilot, `data/regions`, upload) dari metadata `read_region_metadata`.
- **Analisis Monte Carlo lanjasan**: `mc_convergence.parquet` (running mean/std/CI95), `mc_paired_diffs.parquet` (selisih berpasangan per seed), `scenario_coverage.parquet` (coverage di threshold 50 m + p-median dari `d_eff_tps` per skenario).
- **Sensitivitas satu parameter** (default 7 parameter: attitude mean, sigmoid theta, w3_pbc, timbulan per orang, kapasitas tong, kapasitas TPS, beta tanjakan; via `--run-sensitivity`).
- **Recency norma sosial**, **fallback TPS** (`fallback_next_tps`), dan **burn-in** (`burn_in_days`) di model.

## Keterbatasan yang perlu diketahui

- Parameter TPB, theta, k, rata-rata sikap adalah asumsi awal; tidak divalidasi terhadap data lapangan tanpa survei kecil.
- TPS dengan `kapasitas_terbaca=false` memakai kapasitas default dan tercatat sebagai tidak terbaca (peringatan dicetak saat model dibangun).
- Deteksi bottleneck hanya untuk segmen dengan panjang ≥ 50 m dan slope < ambang (default 1%).
- Aliran sungai mengikuti `downstream_segment_id`; link lintas `river_id` kini dipertahankan oleh `detect_bottleneck_candidates`.
- "Optimasi TPS" (S1) adalah greedy berbasis hotspot `d_eff_tps / d_eff_sungai`, bukan p-median/maximal coverage.

## Lisensi

Lihat `LICENSE`.
