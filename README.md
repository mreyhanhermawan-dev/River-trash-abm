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
