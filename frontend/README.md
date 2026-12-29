# Frontend (React / Next.js + MapLibre GL JS + Deck.gl)

Kerangka antarmuka web modern untuk menggantikan/melengkapi dashboard Streamlit (`app/dashboard.py`):
- `src/components/`: `SearchBar` kelurahan (memanggil `/search/wilayah`), `TimelinePlayer` (Play/Pause/Speed).
- `src/layers/`: `TripsLayer` (aliran sampah), `ScatterplotLayer` + `DataFilterExtension`.
