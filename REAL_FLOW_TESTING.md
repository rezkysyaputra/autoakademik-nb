# Panduan Testing Real Flow & Dokumentasi Skenario Chatbot AutoAkademik-NB

Dokumen ini menjelaskan alur pengujian nyata (*Real Flow Simulation*) untuk sistem **AutoAkademik-NB** yang mengintegrasikan **WAHA (WhatsApp Gateway)**, **n8n Workflow Engine**, **FastAPI Backend**, **Model Machine Learning (Naive Bayes)**, dan **PDF Generator**.

---

## 1. Ringkasan Arsitektur Flow

```
[Pengguna WA] ──> WAHA Gateway ──(Webhook HTTP POST)──> n8n Workflow
                                                            │
    ┌───────────────────────────────────────────────────────┘
    ▼
[1. Get Session State] (/api/v1/session/get-state)
    │
    ├───> jika State = 'Awal':
    │       1. Predict Intent Model 1 (/api/v1/predict/model-1)
    │       2. Kirim Sapaan & Detail Data (/api/v1/send-reply)
    │       3. Transisi State -> 'Validasi Data Diri'
    │
    └───> jika State = 'Validasi Data Diri':
            1. Predict Intent Model 2 (/api/v1/predict/model-2)
            2. Jika Intent = 'konfirmasi':
                 - Terbitkan & Kirim Dokumen PDF (/api/v1/surat/generate-pdf)
                 - Transisi State -> 'Awal'
            3. Jika Intent = 'koreksi_data':
                 - Catat Laporan Perbaikan Data (/api/v1/perbaikan/record)
                 - Transisi State -> 'Koreksi Data' (Menunggu Admin)
```

---

## 2. Skenario Pengujian Real Flow

### Skenario 1: Penerbitan Surat Berhasil (Happy Path)

| Langkah | Aktor | Pesan / Aksi | Respon Sistem / Endpoint API | State Baru |
|---|---|---|---|---|
| **1** | Mahasiswa | *"Halo min, mau minta surat keterangan aktif kuliah dong"* | `POST /webhook/wa-incoming`<br>➔ `GET /api/v1/session/get-state` (Result: `Awal`)<br>➔ `GET /api/v1/predict/model-1` (Result: `pengajuan_surat`)<br>➔ `GET /api/v1/send-reply` | `Validasi Data Diri` |
| **2** | Bot (WAHA) | *Balasan Otomatis* | *"Halo Muh. Rezky Syaputra! Data Mahasiswa Anda: NIM 210101001 ... Layanan Surat: Surat Keterangan Aktif Kuliah. Apakah data diri Anda sudah benar?"* | `Validasi Data Diri` |
| **3** | Mahasiswa | *"iya data saya sudah benar min"* | `POST /webhook/wa-incoming`<br>➔ `GET /api/v1/session/get-state` (Result: `Validasi Data Diri`)<br>➔ `GET /api/v1/predict/model-2` (Result: `konfirmasi`)<br>➔ `GET /api/v1/surat/generate-pdf` | `Awal` |
| **4** | Bot (WAHA) | *Kirim File PDF* | Send Document `surat_aktif_210101001.pdf` dengan caption *"Surat Keterangan Aktif Kuliah Anda telah diterbitkan..."* | `Awal` |

---

### Skenario 2: Permintaan Koreksi / Perbaikan Data

| Langkah | Aktor | Pesan / Aksi | Respon Sistem / Endpoint API | State Baru |
|---|---|---|---|---|
| **1** | Mahasiswa | *"Halo admin mau urus surat bebas pustaka"* | `POST /webhook/wa-incoming`<br>➔ `GET /api/v1/session/get-state` (Result: `Awal`)<br>➔ `GET /api/v1/send-reply` | `Validasi Data Diri` |
| **2** | Bot (WAHA) | *Balasan Otomatis* | *"Halo Muh. Rezky Syaputra! ... Layanan Surat: Surat Keterangan Bebas Pustaka ... Apakah data sudah benar?"* | `Validasi Data Diri` |
| **3** | Mahasiswa | *"nama saya salah min, seharusnya Muh. Rezky S."* | `POST /webhook/wa-incoming`<br>➔ `GET /api/v1/session/get-state` (Result: `Validasi Data Diri`)<br>➔ `GET /api/v1/predict/model-2` (Result: `koreksi_data`)<br>➔ `GET /api/v1/perbaikan/record` | `Koreksi Data` |
| **4** | Bot (WAHA) | *Balasan Notifikasi* | *"Permintaan perbaikan data Anda telah dicatat oleh sistem. Petugas admin akademik akan segera meninjau..."* | `Koreksi Data` |
| **5** | Admin | *Resolusi via Portal Admin* | Admin login ke Dashboard Admin (`/admin/dashboard`), memperbarui data mahasiswa, lalu mencentang **Selesaikan Perbaikan**. Sistem mereset `SessionChat` ke `Awal`. | `Awal` |

---

## 3. Cara Menjalankan Simulation Script

Untuk memverifikasi alur simulasi secara otomatis tanpa harus menghubungkan ke WhatsApp HP fisik:

```bash
python scripts/simulate_real_flow.py
```

### Hasil Log Eksekusi Simulation Script:

```text
==================================================================
 SIMULASI REAL FLOW BOT WHATSAPP AUTOAKADEMIK-NB & STATE MACHINE
==================================================================

>>> SCENARIO 1: Pengajuan Surat & Konfirmasi Penerbitan PDF

[USER -> BOT]: 'Halo min, mau minta surat keterangan aktif kuliah dong'
[n8n Check State]: State saat ini = 'Awal'
[n8n Model 1 Predict]: Intent = 'pengajuan_surat'

[BOT -> WAHA TO 6285219331476@c.us]:
- Halo Muh. Rezky Syaputra! Selamat datang di Pelayanan Administrasi Akademik...
[n8n Send Reply Result]: State baru = 'Validasi Data Diri'

[USER -> BOT]: 'iya data saya sudah benar min'
[n8n Check State]: State saat ini = 'Validasi Data Diri'
[n8n Model 2 Predict]: Intent = 'konfirmasi'

[BOT -> WAHA FILE TO 6285219331476@c.us]:
- File URL : http://testserver/static/surat/surat_aktif_210101001.pdf
- Filename : surat_aktif_210101001.pdf
[n8n Generate PDF Result]: Dokumen PDF Surat Keterangan Aktif Kuliah berhasil diterbitkan...
[Final Session State]: 'Awal' (Harus 'Awal')

==================================================================

>>> SCENARIO 2: Pengajuan Surat & Koreksi Data (Perbaikan)

[USER -> BOT]: 'Halo admin mau urus surat bebas pustaka'
[USER -> BOT]: 'nama saya salah min, seharusnya Muh. Rezky S.'
[n8n Model 2 Predict]: Intent = 'koreksi_data'

[BOT -> WAHA TO 6285219331476@c.us]:
- Permintaan perbaikan data Anda telah dicatat oleh sistem...
[n8n Record Perbaikan Result]: Permintaan perbaikan tercatat
[Final Session State]: 'Koreksi Data' (Harus 'Koreksi Data')

SIMULASI REAL FLOW BERHASIL SEPENUHNYA PASSED!
```
