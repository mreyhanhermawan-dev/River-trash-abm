# [FE-03] Buat Paket Komponen UI Dasar Reusable dan State Feedback

- **Kategori:** UI Components
- **Prioritas:** High
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-01

## Deskripsi Pekerjaan
Membangun pustaka komponen UI dasar yang dapat digunakan ulang di seluruh aplikasi beserta pola standar untuk menampilkan *loading state*, *empty state*, *error state*, dan *toast notification*.

## Tujuan Pekerjaan
Menghindari duplikasi kode UI antar-developer, menjamin konsistensi interaksi di setiap form dan panel, serta memastikan setiap kondisi gagal atau data kosong selalu tertangani dengan baik.

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Mendapat pengalaman antarmuka yang familier, responsif, dan informatif ketika sistem sedang memuat data, menemukan kesalahan, atau menampilkan data kosong.
- **Bagi administrator atau pengelola:** Tampilan aplikasi terlihat profesional dan siap dipresentasikan ke pemangku kepentingan.
- **Bagi sistem atau pengembangan aplikasi:** Mempercepat pengerjaan tiket halaman (`FE-05` s.d. `FE-12`) karena blok bangunan UI sudah tersedia, teruji, dan memiliki kontrak props yang jelas.

## Ruang Lingkup Pekerjaan (Scope)
- Komponen input & aksi: `Button` (primary, secondary, ghost, danger, loading state), `Select/Dropdown`, `RangeSliderWithInput` (slider sinkron dengan input angka untuk parameter simulasi), `ToggleSwitch`, `Checkbox`, `SearchInput`.
- Komponen tampilan: `KpiCard` (label, nilai terformat, delta opsional, tooltip penjelasan metrik), `ScenarioBadge` (warna otomatis sesuai `S0`–`S7`), `ProgressBar`, `Tabs`, `Modal/Dialog`, `Tooltip`.
- Komponen feedback: `SkeletonLoader`, `SpinnerOverlay`, `EmptyState` (ikon, judul, deskripsi, tombol aksi opsional), `ErrorBanner` (pesan error + tombol *Coba Lagi*), dan sistem `Toast` (success, error, warning, info).
- Utilitas pemformatan angka konsisten (`fmtNumber`, `fmtPercent`, `fmtKg`) agar tidak menampilkan `NaN` atau `undefined` saat nilai `null`.

## Acceptance Criteria
- [ ] Seluruh komponen mendukung state `disabled`, `loading` (jika relevan), dan fokus keyboard (`focus-visible`).
- [ ] `KpiCard` dan helper pemformatan angka menampilkan `"—"` secara aman untuk nilai `null`, `undefined`, atau `NaN`.
- [ ] `Modal` dapat ditutup dengan tombol `Esc` maupun klik overlay, dan mengembalikan fokus secara wajar.
- [ ] `Toast` mendukung penutupan manual dan *auto-dismiss* yang dapat dikonfigurasi.
- [ ] `RangeSliderWithInput` menjaga nilai tetap berada di dalam rentang `min`/`max` dan mendukung step desimal.

## Catatan Teknis
Dapat menggunakan primitif headless ringan (seperti Radix UI atau Headless UI) untuk `Modal`, `Select`, dan `Tooltip` agar aksesibilitas ARIA dan manajemen fokus terjamin tanpa menulis dari nol. Pisahkan komponen di `src/components/ui/`.

## Out of Scope
Komponen spesifik domain seperti `TimelinePlayer`, `MapCanvas`, atau `ScenarioComparisonChart`.
