# Backlog & Dokumentasi Ticket Pekerjaan Frontend

Folder ini berisi rincian lengkap analisis kebutuhan, daftar backlog, detail setiap ticket pekerjaan frontend (`FE-01` s.d. `FE-15`), serta urutan pengerjaan dan rekomendasi pembagian tim untuk pengembangan aplikasi WebGIS simulasi sampah harian.

## Struktur Folder

- [`01-analisis-kebutuhan.md`](./01-analisis-kebutuhan.md) — Analisis kebutuhan, alur interaksi, kondisi responsif & edge cases, asumsi yang perlu dikonfirmasi, dan gambaran modul.
- [`02-backlog-ringkasan.md`](./02-backlog-ringkasan.md) — Tabel ringkasan seluruh backlog (`FE-01` s.d. `FE-15`) lengkap dengan prioritas, estimasi, dan dependencies.
- [`03-urutan-pengerjaan-dan-pembagian-tim.md`](./03-urutan-pengerjaan-dan-pembagian-tim.md) — Urutan fase implementasi (*critical path*) dan opsi pembagian kerja untuk 2 maupun 3 Frontend Developer.
- `tickets/` — File Markdown terpisah untuk masing-masing ticket siap dimasukkan ke GitHub Issues, Jira, Linear, atau Notion.

## Daftar Ticket

| ID | Judul Ticket | Kategori | Prioritas | Estimasi | File |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FE-01** | Inisialisasi Proyek Frontend, Arsitektur Folder, dan Design Tokens | Project Setup | Critical | 3 SP (~1–2 hari) | [FE-01](./tickets/FE-01-project-setup-dan-design-tokens.md) |
| **FE-02** | Bangun App Shell, Navigasi Utama, dan Layout Workspace Peta | Layout & Navigation | Critical | 3 SP (~1–2 hari) | [FE-02](./tickets/FE-02-app-shell-navigasi-dan-layout-workspace.md) |
| **FE-03** | Buat Paket Komponen UI Dasar Reusable dan State Feedback | UI Components | High | 5 SP (~2–3 hari) | [FE-03](./tickets/FE-03-komponen-ui-dasar-dan-state-feedback.md) |
| **FE-04** | Siapkan State Management Global, Kontrak Tipe Data, dan Mock API Client | State Management | Critical | 5 SP (~2–3 hari) | [FE-04](./tickets/FE-04-state-management-kontrak-tipe-dan-mock-api.md) |
| **FE-05** | Implementasikan Kanvas Peta Interaktif WebGL dan Kontrol Layer Spasial | Page Development | Critical | 8 SP (~3–4 hari) | [FE-05](./tickets/FE-05-kanvas-peta-webgl-dan-kontrol-layer.md) |
| **FE-06** | Bangun Fitur Pencarian Kelurahan/Kecamatan dengan Autocomplete dan Auto-Zoom | User Interaction | Critical | 5 SP (~2 hari) | [FE-06](./tickets/FE-06-pencarian-kelurahan-kecamatan-autocomplete.md) |
| **FE-07** | Implementasikan Kontrol Timeline Harian dan Animasi Pergerakan Simulasi di Peta | User Interaction | Critical | 8 SP (~4–5 hari)* | [FE-07](./tickets/FE-07-timeline-harian-dan-animasi-pergerakan.md) |
| **FE-08** | Bangun Panel Analitik KPI, Grafik Harian, dan Status Kapasitas TPS Sinkron Waktu | Page Development | High | 5 SP (~2–3 hari) | [FE-08](./tickets/FE-08-panel-analitik-kpi-grafik-dan-status-tps.md) |
| **FE-09** | Buat Form Konfigurasi Parameter Simulasi S0–S7 dan Eksekusi Simulasi Asinkron | Form & Validation | High | 5 SP (~2–3 hari) | [FE-09](./tickets/FE-09-form-parameter-simulasi-s0-s7-dan-eksekusi.md) |
| **FE-10** | Integrasikan Seluruh Endpoint Backend (Wilayah, Tile MVT/COG, dan Job Simulasi) | API Integration | Critical | 5 SP (~2–3 hari)* | [FE-10](./tickets/FE-10-integrasi-endpoint-backend-dan-tile-server.md) |
| **FE-11** | Bangun Halaman Perbandingan Antar-Skenario dan Antar-Wilayah | Page Development | Medium | 5 SP (~2–3 hari) | [FE-11](./tickets/FE-11-halaman-perbandingan-skenario-dan-wilayah.md) |
| **FE-12** | Bangun Modul Ekspor GIS (GeoJSON) dan Peta Layout Kartografi Cetak (PNG 300 DPI / PDF) | User Interaction | High | 5 SP (~2–3 hari) | [FE-12](./tickets/FE-12-modul-ekspor-gis-dan-peta-layout-kartografi.md) |
| **FE-13** | Implementasikan Penyesuaian Responsif (Desktop, Tablet, Mobile) dan Aksesibilitas Dasar | Responsive Design | Medium | 5 SP (~2 hari) | [FE-13](./tickets/FE-13-responsif-dan-aksesibilitas-dasar.md) |
| **FE-14** | Optimasi Performa Rendering Peta Animasi, Caching Data, dan Bundle Splitting | Optimization | Medium | 5 SP (~2 hari) | [FE-14](./tickets/FE-14-optimasi-performa-rendering-dan-caching.md) |
| **FE-15** | Pengujian Unit, Integrasi, E2E Alur Utama, dan Perbaikan Bug Konsistensi UI | Testing & Bug Fixing | High | 5 SP (~2–3 hari) | [FE-15](./tickets/FE-15-testing-dan-bug-fixing.md) |

**Total Estimasi:** 77 Story Points
