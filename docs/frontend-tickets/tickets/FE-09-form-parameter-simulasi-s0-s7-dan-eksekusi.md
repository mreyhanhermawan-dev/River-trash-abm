# [FE-09] Buat Form Konfigurasi Parameter Simulasi S0–S7 dan Eksekusi Simulasi Asinkron

- **Kategori:** Form & Validation
- **Prioritas:** High
- **Estimasi:** 5 Story Points (~2–3 hari)
- **Dependencies:** FE-03, FE-04, FE-06

## Deskripsi Pekerjaan
Membangun panel formulir konfigurasi skenario (`S0`–`S7`) dan parameter simulasi v2.3 beserta validasi input, penjelasan perilaku parameter per skenario, tombol eksekusi simulasi live asinkron, indikator progres antrean job, dan ringkasan parameter efektif yang dipakai.

## Tujuan Pekerjaan
Memungkinkan pengguna melakukan eksperimen *what-if* langsung dari frontend tanpa kebingungan soal parameter yang berlaku pada tiap skenario—sekaligus memperbaiki isu UX sebelumnya (seperti typo label `"proxy_drain_road_m (sensasi)"` dan ketidaksesuaian perilaku `rain_mode` pada skenario `S4`–`S7`).

## Kegunaan / Manfaat
- **Bagi pengguna aplikasi:** Dapat mengubah parameter intervensi secara aman dengan umpan balik validasi instan, memahami parameter mana yang dikunci/diatur oleh skenario tertentu, dan melihat progres simulasi tanpa layar membeku.
- **Bagi administrator atau pengelola:** Mencegah pengiriman parameter tidak valid ke worker simulasi yang dapat memboroskan sumber daya server.
- **Bagi sistem atau pengembangan aplikasi:** Memisahkan siklus pengajuan form dari pemrosesan berat melalui pola job asinkron (`task_id`).

## Ruang Lingkup Pekerjaan (Scope)
- Selector skenario `S0`–`S7` dilengkapi deskripsi singkat tiap skenario (mis. penanda bahwa `S1` & `S3` mencakup penambahan TPS rekomendasi, sedangkan `S4`–`S7` berfokus pada dinamika hujan/*trash rack*/intervensi lainnya).
- Kontrol parameter simulasi v2.3 (menggunakan `RangeSliderWithInput`, `Select`, `ToggleSwitch`):
  - `rain_mode` (`off` / `stochastic` / sesuai definisi config) — dengan catatan/state *disabled* atau info jelas apabila skenario tertentu (`S4`–`S7`) secara aturan model memaksakan mode hujan tertentu, sehingga pilihan pengguna tidak diam-diam diabaikan.
  - `proxy_drain_road_m` (label bersih: `"proxy_drain_road_m (sensitivitas)"`).
  - `river_visual_flush_rate`, `drain_cleanup_rate`, `randomize_initial_storage`, dan parameter bobot/durasi hari simulasi sesuai kontrak API.
- Validasi input real-time (rentang min/max, angka valid, normalisasi/validasi jumlah bobot bila ada) beserta pesan error spesifik per field.
- Tombol **Jalankan Simulasi** (nonaktif saat form tidak valid, wilayah belum dipilih, atau job sedang berjalan) dan tombol **Reset ke Default Skenario**.
- Indikator status job asinkron: `Queued` -> `Running` (dengan progress bar/estimasi jika disediakan backend) -> `Completed` / `Failed` (dengan tombol *Coba Lagi* dan *Batalkan Pemantauan*).
- Panel ringkas **"Parameter Efektif Terpakai"** setelah simulasi selesai agar pengguna tahu persis nilai parameter yang dieksekusi model.

## Acceptance Criteria
- [ ] Seluruh skenario `S0`–`S7` dapat dipilih; parameter default otomatis menyesuaikan skenario terpilih saat pertama kali dipilih atau saat tombol Reset ditekan.
- [ ] Input di luar batas validasi menampilkan pesan kesalahan di bawah field terkait dan menonaktifkan tombol *Jalankan Simulasi*.
- [ ] Jika suatu skenario memiliki override aturan `rain_mode`, UI menampilkannya secara transparan (tidak menerima input diam-diam lalu diabaikan).
- [ ] Menekan *Jalankan Simulasi* memicu alur job asinkron, menampilkan status progres, dan saat selesai otomatis memperbarui peta animasi (`FE-07`) serta panel analitik (`FE-08`) sambil menampilkan toast sukses.
- [ ] Jika pengguna mengganti kelurahan saat job lama masih dipantau, hasil job lama tidak menimpa data kelurahan baru.

## Catatan Teknis
Gunakan React Hook Form + Zod (atau validator schema setara) untuk validasi deklaratif yang sinkron dengan tipe `SimulationParamsV23`. Simpan `jobRegionId` dan `jobScenarioId` bersama `task_id` agar callback saat polling selesai bisa memverifikasi relevansi konteks sebelum memperbarui store.

## Out of Scope
Implementasi Celery worker, Redis broker, dan logika perhitungan model `WasteSimulationModel` di folder `simulation/`.
