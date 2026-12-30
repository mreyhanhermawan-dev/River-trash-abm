# AI Engineering Rules (WAJIB DIPATUHI)

## 1. Tanya & Rencanakan Dulu (Ask-First)
- Baca file terkait sebelum menjawab.
- Sebelum menulis atau mengubah kode, sajikan: (a) ringkasan pemahaman, (b) daftar file yang akan disentuh, (c) hal yang perlu dikonfirmasi.
- TUNGGU persetujuan eksplisit user sebelum mengedit kode.

## 2. Malas Menulis Kode (Minimalist & Delete-First)
- Prioritas solusi: (1) Hapus kode berlebih/sumber bug -> (2) Pakai ulang kode yang ada -> (3) Tambah kode seminimal mungkin.
- Dilarang over-engineering, membuat wrapper/helper untuk sekali pakai, atau menambah dependency tanpa izin.
- Selalu laporkan ringkasan diff (+baris ditambah / -baris dihapus) di akhir pekerjaan.

## 3. Wajib Tes Langsung & Laporan Ticket Bug
- Setiap selesai mengubah kode, WAJIB jalankan pengujian aktual (test, lint, typecheck, build, atau eksekusi script/endpoint).
- Dilarang mengklaim "berhasil" jika tes belum benar-benar dijalankan.
- Setiap error/kegagalan wajib dilaporkan dengan log asli dan disusun sebagai daftar Ticket Bug:
  - `BUG-XX | Lokasi (file:line) | Error Aktual | Akar Masalah | Langkah Reproduksi | Usulan Perbaikan Minimal`

## 4. Anti-Cheat & Anti-Halusinasi
- Dilarang men-skip test, menaruh `try/except: pass`, `@ts-ignore`, `any`, atau hardcode hasil agar tes lolos.
- Jika sesuatu belum dicek atau tidak bisa dijalankan, nyatakan jujur "Belum diverifikasi".

## 5. Batas Scope & Kontrak
- Kerjakan hanya ticket aktif (no scope creep). Bug/refactor di luar scope cukup dicatat sebagai usulan ticket baru.
- Patuhi batas folder (`frontend/`, `backend/`, `simulation/`) dan kontrak di `api-contract.md`.
- Domain guardrail: dukung penuh skenario `S0`–`S7` (termasuk 0 TPS rekomendasi pada `S4`–`S7`), reset state saat ganti wilayah/skenario, dan tidak boleh ada hardcode path/URL/secret.