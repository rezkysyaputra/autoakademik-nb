# 🎓 AutoAkademik-NB: Sistem Otomasi Layanan Akademik Kemahasiswaan Berbasis Naive Bayes & n8n

Sistem pelayanan administrasi akademik kemahasiswaan berbasis WhatsApp Bot yang mengombinasikan **Workflow Automation (n8n)**, **WhatsApp Gateway (WAHA)**, **2-Stage Intent Classifier (Multinomial Naive Bayes)**, serta **Web Portal** untuk Admin dan Mahasiswa.

Seluruh surat — baik yang diterbitkan mahasiswa, admin, maupun bot — lahir dari **Master Template** yang dikelola admin: kop surat berlogo kampus, penomoran otomatis, penandatangan beserta gambar tanda tangan, dan body surat ber-font Times resmi.

---

## 🛠️ Tech Stack

* **Backend & API:** FastAPI (Python 3.12)
* **Frontend:** Jinja2 + Tailwind CSS (UI monokrom ala shadcn/zinc)
* **Database:** MySQL 8.0 (Docker)
* **WA Gateway:** WAHA Engine (WhatsApp HTTP API)
* **Orchestrator:** n8n Workflow Automation (Self-Hosted)
* **Machine Learning:** Scikit-Learn + Joblib (2× Multinomial Naive Bayes + CountVectorizer)
* **PDF Generator:** ReportLab (font Times, output privat di `storage/`)

---

## 🚀 Cara Menjalankan

### 📍 Pilihan 1: Web Dashboard & API (Lokal Tanpa Docker)

```bash
pip install -r requirements.txt
python scripts/train_models.py
python -m uvicorn app.main:app --reload --port 8000
```

* 🌐 **Login:** [http://localhost:8000/login](http://localhost:8000/login)
* 📑 **Swagger API:** [http://localhost:8000/docs](http://localhost:8000/docs)

> ⚠️ Mode lokal memerlukan MySQL yang dapat diakses (lihat `docker-compose.yml`). Untuk uji penuh disarankan Pilihan 2.

### 📍 Pilihan 2: Full-Stack Docker (Bot WhatsApp Aktif)

#### **Langkah 0: Buat File `.env`** (wajib, tidak ikut di repo)
Buat file `.env` di root project:

```env
# Nomor WhatsApp yang dipakai sebagai bot (format internasional tanpa +)
BOT_WA_NUMBER=62812xxxxxxxxx

# Secret JWT sesi login web — WAJIB ganti ke nilai acak sendiri!
SECRET_KEY=ganti-dengan-string-acak-panjang
# false = HTTP lokal (http://localhost); true hanya jika sudah pakai HTTPS/domain
SECURE_COOKIE=false

# Gateway WAHA (nilai bawaan cukup untuk server internal/LAN)
WAHA_API_KEY=admin
WAHA_DASHBOARD_USERNAME=admin
WAHA_DASHBOARD_PASSWORD=admin
WHATSAPP_DASHBOARD_USERNAME=admin
WHATSAPP_DASHBOARD_PASSWORD=admin
WHATSAPP_SWAGGER_USERNAME=admin
WHATSAPP_SWAGGER_PASSWORD=admin
WHATSAPP_SWAGGER_ENABLED=true
WHATSAPP_SWAGGER_NO_PASSWORD=true
WAHA_DASHBOARD_ENABLED=true
WAHA_SECURITY_MODE=none
```

> Tanpa file `.env` ini, `docker compose up` akan gagal (service `waha` menuntut `env_file`).

#### **Langkah 1: Jalankan Container**
```bash
docker compose up -d --build
```
Menyalakan `waha` (3000), `n8n` (5678), `web_api` (8000), dan `mysql_db` (3306 → host 3307).

#### **Langkah 2: Sambungkan WhatsApp (Scan QR)**
1. Buka **`http://localhost:3000/`** (login `admin`/`admin`).
2. **Sessions → POST /api/sessions** dengan `{"name": "default"}` → Execute.
3. **GET /api/sessions/default/`auth/qr`** → Execute → **scan QR** dari aplikasi WhatsApp.

#### **Langkah 3: Impor Workflow n8n**
1. Buka **`http://localhost:5678`** → **Workflows → Import from File** → pilih `n8n_workflow.json`.
2. Aktifkan workflow (Toggle ON). *Re-import setiap file JSON diperbarui.*

#### **Langkah 4: Data Dummy (opsional)**
```bash
docker compose exec web_api python scripts/seed_data_dummy.py
```
Reset total data lalu isi: prodi FMIPA UHO, 6 mahasiswa + akun portal, transkrip chat demo, contoh permintaan perbaikan, dan riwayat surat asli.

---

## 🔐 Akun Demo

| Peran | Username | Password |
|---|---|---|
| Administrator | `admin` | `admin123` |
| Mahasiswa | `F1A122025` | `mahasiswa123` |

---

## 🤖 Alur Bot (State Machine)

State sesi: **Awal → Validasi Data Diri → Pilih Surat → Selesai** (+ **Koreksi Data**).

```text
[WAHA] → [n8n] → [get-state] ── Selesai/Koreksi + sapaan baru → reset ke Awal
                     |
        State = Validasi Data Diri?
           | ya                  | tidak
           v                     v
   [Model 2: konfirmasi?]   [Model 1: pengajuan?]
     | ya          | tidak        | pengajuan          | unknown
     v             v              v                    v
 [generate-pdf] [perbaikan/   [send-reply: data diri  [send-reply]
  terbit PDF    record]        + menu layanan DINAMIS  (sapaan ramah,
  state Selesai (Koreksi       dari Master Template    tidak diam)
                Data)          state Validasi]
```

* Menu layanan bot **dinamis dari Master Template** (flag *bisa via bot WhatsApp*).
* Pilihan mahasiswa dikenali dari **nomor urut menu, kode template (SKAK), atau nama surat** (skoring kata).
* PDF dikirim via WAHA memakai URL unduh **ber-token** (file privat, tanpa login web).
* Semua pesan masuk/keluar **tercatat** di tabel `pesan_chat` → tampil sebagai transkrip bubble di **Sesi Chat Bot** (admin).

---

## 🗃️ Skema Basis Data

1. `program_studi` — daftar program studi & fakultas.
2. `users` — kredensial login (Admin & Mahasiswa).
3. `mahasiswa` — identitas mahasiswa (NIM, Prodi, No. HP, `wa_id`).
4. `session_chat` — state percakapan bot + kode template terpilih (`field_update`).
5. `pesan_chat` — log isi percakapan WhatsApp (transkrip panel admin).
6. `permintaan_perbaikan` — permintaan koreksi data dari mahasiswa/bot.
7. `surat_template` — master surat: kop, format nomor, isi + placeholder, penandatangan, gambar tanda tangan, flag akses (`aktif`, `untuk_mahasiswa`, `bisa_via_bot`).
8. `surat_terbit` — riwayat penerbitan (snapshot data + lokasi PDF privat).

---

## 📝 Master Template Surat

Admin membuat jenis surat baru **tanpa mengubah kode** lewat **Master Template** (`/admin/surat/template`):

1. Isi judul, kop (satu baris = satu baris kop), format nomor, pembuka/isi/penutup, dan penandatangan.
2. Sisipkan placeholder dengan klik chip:
   - Data: `{{nama}}`, `{{nim}}`, `{{prodi}}`, `{{fakultas}}`, `{{semester}}`, `{{tempat_tanggal_lahir}}`, `{{alamat}}`, `{{email}}`, `{{no_hp}}`
   - Meta: `{{nomor_surat}}`, `{{tanggal_surat}}`, `{{tempat_surat}}`, `{{penandatangan_*}}`
   - Custom field: `{{field.sk_nomor}}` dst.
3. Unggah **Logo Kampus** (global) dan **Gambar Tanda Tangan** per template (PNG/JPG, maks 2 MB) → otomatis masuk PDF.
4. Atur akses lewat checkbox: **Tersedia untuk mahasiswa** (muncul di portal) dan **Bisa via bot WhatsApp**.
5. **Pratinjau PDF asli** tampil di bawah form — identik dengan hasil unduhan — dengan tombol **Layar Penuh**.

**Format nomor** mendukung placeholder: `{seq}` (urut per template per tahun), `{kode}`, `{bulan}` (romawi), `{tahun}`.

Template bawaan di-seed otomatis saat startup (format kop UHO FMIPA):
| Kode | Surat | Mahasiswa | Bot |
|---|---|---|---|
| SKAK | Surat Keterangan Aktif Kuliah | ✅ | ✅ |
| SIP | Surat Izin Penelitian & Riset | ✅ | ✅ |
| SKM | Surat Keterangan Mahasiswa | ✅ | ✅ |
| SAP | Surat Pelayanan Administratif | ✅ | ✅ |
| BEBAS_AKADEMIK | Surat Keterangan Bebas Akademik | — (field wajib diisi admin) | — |

*Template dengan **custom field wajib** tidak tampil di portal mahasiswa (penerbitan satu-klik tidak punya form) — terbitkan lewat **Surat Terbit → Cetak Surat** atau halaman Terbitkan Surat Custom.*

---

## 🖥️ Peta Menu Web

**Admin:** Dashboard · Data Mahasiswa · Permintaan Perbaikan · Master Template · Surat Terbit · Sesi Chat Bot
**Mahasiswa:** Beranda (ajukan surat + koreksi data + riwayat) · halaman Layanan Surat & Profil terjangkau dari Beranda

---

## 🧪 Verifikasi

```bash
docker compose exec web_api python scripts/test_app.py
```
Memeriksa: prediksi 2 model NLP, pembuatan PDF dari template (placeholder + escaping), endpoint API utama, dan render halaman login.
