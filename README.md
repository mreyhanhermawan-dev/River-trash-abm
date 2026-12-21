# River Waste ABM & TPS Optimization

Simulasi Perilaku Pembuangan Sampah Sungai & Optimasi Penempatan TPS Berbasis Spasial & Kontur (DEMNAS).

Spesifikasi lengkap:
- `docs/prd_spesifikasi_teknis_simulasi_sampah_sungai_optimasi_tps (2).md` (PRD v1.4)
- `docs/implementation_plan_simulasi_sampah_sungai_optimasi_tps (1).md`

## Struktur

```text
config/default_params.yaml     # Parameter global TPB, bobot tanjakan, batas performa
data/raw/                      # Input AOI (.geojson), DEM (.tif), titik TPS eksisting
data/processed/                # Cache graph jalan (.graphml) & matriks jarak (.parquet)
src/data_pipeline/             # crs_utils, osm_fetcher, elevation, cleaner
src/spatial/                   # network_analysis, bottleneck, clustering
src/simulation/                # agents, model, scenarios
src/experiments/               # monte_carlo
src/export/                    # gis_exporter
app/dashboard.py               # Streamlit + Folium
tests/                         # pytest
```

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Data Resmi (Ina-Geoportal)

1. Unduh dari `tanahair.indonesia.go.id` lalu letakkan di `data/data download/`:
   - batas wilayah (FileGDB `BATASWILAYAH_*`), 
   - tile DEMNAS (`DEMNAS_*.tif`),
   - `Profil_TPS_Bandar_Lampung.xlsx`.
2. Siapkan AOI (default: Kota Bandar Lampung) + gabungkan tile DEMNAS (CRS diisi EPSG:4326,
   crop ke AOI, area di luar cakupan tile ditambal DEM cadangan `data/raw/dem_bandar_lampung.tif`):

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
