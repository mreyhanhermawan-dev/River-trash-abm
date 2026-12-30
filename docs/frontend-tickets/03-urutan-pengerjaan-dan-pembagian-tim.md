# D. Urutan Pengerjaan & Pembagian Tim

## 1. Fase Implementasi & Alasan Urutan

```text
Fase 1 (Fondasi):        FE-01 ─┬─► FE-02 ─┐
                                ├─► FE-03 ─┼─► Fase 2 (Peta & Interaksi Inti)
                                └─► FE-04 ─┘
Fase 2 (Peta & Inti):    FE-05 ─┬─► FE-06 ──► FE-09 ──┐
                                └─► FE-07 ──► FE-08 ──┼─► Fase 3 (Integrasi & Modul Lanjutan)
Fase 3 (Integrasi/Fitur):       FE-10 ──► FE-12       │
                                FE-11 (paralel) ──────┘
Fase 4 (Polish & Rilis): FE-13 ──► FE-14 ──► FE-15
```

1. **Fase 1 — Fondasi (`FE-01` -> `FE-02`, `FE-03`, `FE-04`):**
   - **Harus selesai pertama:** `FE-01` membuka jalan bagi semua pekerjaan lain. Setelahnya, `FE-02` (App Shell), `FE-03` (UI Kit), dan `FE-04` (Store & Mock API) wajib diselesaikan sebelum masuk ke halaman fitur agar tidak terjadi duplikasi komponen dan seluruh developer bekerja menggunakan kontrak tipe data yang sama.
2. **Fase 2 — Peta, Pencarian, Animasi & Simulasi (`FE-05` -> `FE-06`, `FE-07` -> `FE-08`, `FE-09`):**
   - **Jalur kritis (*critical path*):** `FE-05` (Kanvas Peta WebGL) menjadi fondasi wajib bagi `FE-06` (Search & Auto-Zoom) dan `FE-07` (Animasi Timeline Harian).
   - `FE-08` (Panel Analitik Sinkron) mengikuti `FE-07` agar sinkronisasi `currentDay` langsung teruji end-to-end dengan *playhead* animasi.
   - `FE-09` (Form Parameter & Live Simulasi) mengikuti `FE-06` karena eksekusi simulasi membutuhkan konteks kelurahan aktif yang dipilih dari fitur pencarian.
3. **Fase 3 — Integrasi Backend, Perbandingan & Ekspor (`FE-10`, `FE-11`, `FE-12`):**
   - `FE-10` menyatukan seluruh alur inti dengan backend FastAPI dan Tile Server aktual begitu endpoint backend siap.
   - `FE-11` (Perbandingan) dapat dikerjakan paralel begitu `FE-08` selesai karena memanfaatkan komponen chart/KPI yang sama.
   - `FE-12` (Ekspor GIS & Peta Layout Cetak) paling efektif dikerjakan setelah `FE-10` (atau paralel dengan mock terlebih dahulu lalu disambung ke endpoint ekspor) agar alur unduhan file biner PNG 300 DPI / PDF dan GeoJSON teruji penuh terhadap backend.
4. **Fase 4 — Stabilisasi & Rilis (`FE-13`, `FE-14`, `FE-15`):**
   - `FE-13` (Responsif & Aksesibilitas) dan `FE-14` (Optimasi Performa) dilakukan setelah seluruh fitur fungsional terbentuk agar penyesuaian layout dan *profiling* WebGL mencerminkan beban produksi sebenarnya.
   - `FE-15` (Testing & Bug Fixing) menutup rangkaian sebelum rilis (catatan: penulisan unit test ringan tetap dianjurkan paralel di tiap ticket, lalu `FE-15` melengkapi integrasi, E2E, dan QA lintas browser).

---

## 2. Rekomendasi Pembagian Kerja Tim Frontend

Total estimasi backlog: **77 Story Points** (~4–5 sprint untuk 1 developer, ~2–3 sprint untuk 2–3 developer dengan asumsi 1 sprint = 2 minggu).

### Opsi A: Tim 2 Frontend Developer

| Developer | Fokus Utama | Urutan Ticket | Total Beban |
| :--- | :--- | :--- | :--- |
| **FE Dev 1 (Spasial & WebGL)** | Fondasi, Peta WebGL, Animasi Harian, Integrasi Tile/API, Optimasi | `FE-01` -> `FE-04` -> `FE-05` -> `FE-07` -> `FE-10` -> `FE-14` | 34 SP |
| **FE Dev 2 (UI, Interaksi & Analitik)** | App Shell, UI Kit, Search, Form Simulasi, Analitik, Perbandingan, Ekspor, Responsif & QA | `FE-02` -> `FE-03` -> `FE-06` -> `FE-09` -> `FE-08` -> `FE-11` -> `FE-12` -> `FE-13` -> `FE-15` | 43 SP* |

*\*Catatan penyeimbangan: pada Fase 4, FE Dev 1 dapat mengambil porsi E2E/unit test peta & animasi di `FE-15` agar beban akhir seimbang (~38–39 SP per developer).*

### Opsi B: Tim 3 Frontend Developer (Paling Ideal untuk Paralelisasi)

| Developer | Fokus Utama | Urutan Ticket | Total Beban |
| :--- | :--- | :--- | :--- |
| **FE Dev 1 (Lead / GIS & Animasi)** | Setup, Kanvas WebGL, Animasi `TripsLayer`/GPU, Optimasi WebGL | `FE-01` -> `FE-05` -> `FE-07` -> `FE-14` | 24 SP |
| **FE Dev 2 (Data, State & Integrasi)** | State & Mock API, Pencarian Wilayah, Form Simulasi Asinkron, Integrasi Backend, Ekspor | `FE-04` -> `FE-06` -> `FE-09` -> `FE-10` -> `FE-12` | 25 SP |
| **FE Dev 3 (UI System, Analitik & QA)** | App Shell, UI Kit, Panel KPI/TPS, Perbandingan Skenario, Responsif, E2E & QA | `FE-02` -> `FE-03` -> `FE-08` -> `FE-11` -> `FE-13` -> `FE-15` | 28 SP |
