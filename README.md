# 🎓 AutoAkademik-NB: Sistem Otomasi Layanan Akademik Kemahasiswaan Berbasis Naive Bayes & n8n

Sistem otomasi pelayanan administrasi akademik kemahasiswaan berbasis WhatsApp Bot (Surat Keterangan Aktif Kuliah, Surat Izin Penelitian & Riset, Surat Keterangan Mahasiswa, serta Pelayanan Administratif Kemahasiswaan Lainnya) yang mengombinasikan **Workflow Automation (n8n)**, **Engine WhatsApp Gateway (WAHA)**, **2-Stage Intent Classifier (Multinomial Naive Bayes)**, serta **Web Management Dashboard** untuk Admin dan Mahasiswa.

---

## 🛠️ Tech Stack Architecture

* **Backend & API:** FastAPI (Python 3.12)
* **Frontend Dashboard:** Jinja2 + Tailwind CSS (Glassmorphic Modern UI)
* **Database:** MySQL 8.0 (Docker)
* **WA Gateway:** WAHA Engine (WhatsApp HTTP API Docker)
* **Orchestrator:** n8n Workflow Automation (Self-Hosted)
* **Machine Learning:** Scikit-Learn + Joblib (Multinomial Naive Bayes + CountVectorizer)
* **PDF Generator:** ReportLab

---

## 🚀 Cara Menjalankan Aplikasi

### 📍 Pilihan 1: Pengujian Web Dashboard & API (Lokal Tanpa Docker)

Gunakan cara ini untuk mencoba antarmuka **Web Dashboard Mahasiswa**, **Web Dashboard Admin**, dan **Swagger API Testing** secara langsung:

```bash
# 1. Install dependensi Python
pip install -r requirements.txt

# 2. Latih & Buat File Model Machine Learning (.pkl)
python scripts/train_models.py

# 3. Jalankan Server FastAPI
python -m uvicorn app.main:app --reload --port 8000
```

#### Akses Aplikasi:
* 🌐 **Web Dashboard Login:** [http://localhost:8000/login](http://localhost:8000/login)
* 📑 **Dokumentasi & Uji API Interaktif (Swagger UI):** [http://localhost:8000/docs](http://localhost:8000/docs)

#### 🔐 Akun Pengujian (Demo):
* **Akun Mahasiswa:** Username: `210101001` | Password: `mahasiswa123`
* **Akun Administrator:** Username: `admin` | Password: `admin123`

---

### 📍 Pilihan 2: Panduan Menyalakan Bot WhatsApp Otomatis (Full-Stack Docker Deployment)

Untuk mengaktifkan fitur **Balas Pesan Otomatis & Kirim PDF Surat via WhatsApp Bot**, ikuti 3 langkah mudah berikut:

#### **Langkah 1: Jalankan Container Docker**
Buka terminal di folder proyek, lalu jalankan:
```bash
docker-compose up -d --build
```
*Perintah ini akan menyalakan container `waha` (port 3000), `n8n` (port 5678), `web_api` (port 8000), dan `mysql_db` (port 3306).*

#### **Langkah 2: Tautkan Nomor WhatsApp Bot (Scan QR Code via WAHA Swagger UI)**
1. Buka control panel WAHA di browser: 👉 **`http://localhost:3000/`**
2. Masukkan **Username:** `admin` dan **Password:** `admin` pada popup autentikasi.
3. Di halaman Swagger UI (`http://localhost:3000/`):
   * Gulir ke bagian **`Sessions`** $\rightarrow$ Klik **`POST /api/sessions`** $\rightarrow$ Klik **Try it out** $\rightarrow$ Masukkan `{"name": "default"}` $\rightarrow$ Klik **Execute**.
   * Buka **`GET /api/sessions/default/auth/qr`** (atau **`GET /api/screenshot`**) $\rightarrow$ Klik **Try it out** $\rightarrow$ **Execute**.
   * **Scan QR Code** yang tampil menggunakan aplikasi WhatsApp di HP Anda.

#### **Langkah 3: Impor & Aktifkan Workflow di n8n**
1. Buka dashboard n8n di browser: 👉 **`http://localhost:5678`**
2. Pilih menu **Workflows** $\rightarrow$ **Import from File**.
3. Pilih file **`n8n_workflow.json`** dari repositori ini.
4. Klik tombol **Toggle Active (ON)** pada pojok kanan atas workflow n8n.

---

## 🤖 Logika Percakapan State Machine (2-Stage NLP)

```text
[WAHA Message Event] -> [n8n Trigger] -> [Cek State di MySQL]
                                              |
                      +-----------------------+-----------------------+
                      v                                               v
              [State = 'Awal']                            [State = 'Validasi Data Diri']
                      |
         (Panggil FastAPI Model 1)                     (Panggil FastAPI Model 2)
                      |
     +----------------+----------------+                   +-----------+----------+
     v                v                v                   v                      v
[sapaan]     [pengajuan_surat]     [unknown]         [konfirmasi]           [koreksi_data]
     |                |                |                   |                      |
Balas Sapaan  Kirim Data Diri      Balas Belum     Update State           Update State
              Update State         Tersedia        ('Pilih Surat')        ('Koreksi Data')
             ('Validasi Data')                         |                      |
                                                   Generate PDF           Catat Pengajuan
                                                   Kirim File WA          Admin Edit Data
```

---

## 🧪 Skema Basis Data (Tables)

1. `program_studi`: Menyimpan daftar program studi & fakultas.
2. `users`: Menyimpan kredensial autentikasi pengguna (Admin & Mahasiswa).
3. `mahasiswa`: Menyimpan identitas lengkap mahasiswa (NIM, Nama, Prodi, No. HP, `wa_id`).
4. `session_chat`: Mengelola state percakapan WhatsApp Bot (`Awal`, `Validasi Data Diri`, `Pilih Surat`, `Koreksi Data`).
5. `permintaan_perbaikan`: Mencatat pesan koreksi data diri dari mahasiswa untuk ditindaklanjuti Admin.
6. `surat_template`: Master template surat custom (kop, isi, penandatangan, custom field).
7. `surat_terbit`: Riwayat penerbitan surat custom (snapshot data + lokasi file PDF).

---

## 📝 Fitur Surat Custom (Template + Placeholder)

Admin dapat membuat jenis surat baru tanpa mengubah kode:

1. Buka **Cetak Surat → Master Template Surat** (`/admin/surat/template`).
2. Buat template: kop, judul, format nomor, paragraf pembuka/isi/penutup, penandatangan, dan custom field.
3. Gunakan placeholder di isi surat, contoh:
   - Data mahasiswa: `{{nama}}`, `{{nim}}`, `{{prodi}}`, `{{fakultas}}`, `{{semester}}`, `{{tempat_tanggal_lahir}}`, `{{alamat}}`
   - Meta surat: `{{nomor_surat}}`, `{{tanggal_surat}}`, `{{tempat_surat}}`
   - Custom field: `{{field.sk_nomor}}`, `{{field.sk_tanggal}}`
4. Terbitkan lewat **Cetak Surat → Terbitkan Surat Custom** (`/admin/surat/custom`).
5. Unduh ulang / batalkan surat lewat **Riwayat Surat** (`/admin/surat/riwayat`).

Template bawaan **BEBAS_AKADEMIK** di-seed otomatis saat aplikasi startup (atau manual: `python scripts/seed_surat_template.py`).
File PDF custom disimpan di folder privat `storage/surat_custom/` dan hanya bisa diunduh lewat route admin yang terproteksi login.
