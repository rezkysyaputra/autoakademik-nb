"""Entry point FastAPI AutoAkademik-NB.

Saat startup:
1. Auto-create tabel (kalau belum ada)
2. Seed data default: 3 program studi, akun admin, akun mahasiswa demo + profil + sesi chatbot

Root path '/' → redirect ke halaman login.
"""

import os
from datetime import date
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine, Base, SessionLocal
from app.models import User, ProgramStudi, Mahasiswa, UserRole, SessionChat
from app.auth import hash_password
from app.surat_seed import seed_template_bebas_akademik, seed_template_surat_bawaan
from app.routers import api, auth, mahasiswa, admin


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Sistem Otomasi Layanan Akademik Kemahasiswaan Berbasis Naive Bayes & n8n",
)

# CORS: same-origin web UI, jadi tidak perlu wildcard. Hanya izinkan host lokal dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (PDF surat, css, js)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
for sub in ("surat", "css", "js"):
    os.makedirs(os.path.join(STATIC_DIR, sub), exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Router API + Web
app.include_router(api.router)
app.include_router(auth.router)
app.include_router(mahasiswa.router)
app.include_router(admin.router)


# ---------- Startup: tabel + seed ----------

@app.on_event("startup")
def on_startup():
    """Pastikan tabel ada, lalu isi data default kalau DB masih kosong."""
    try:
        Base.metadata.create_all(bind=engine)
        _migrasi_kolom()
        print("[Startup] Tabel database siap.")
    except Exception as e:
        print(f"[Startup Error] Gagal create tabel: {e}")

    try:
        _seed_data_default()
    except Exception as e:
        print(f"[Startup Warning] Gagal seed data: {e}")


def _migrasi_kolom():
    """Migrasi ringan untuk DB lama (create_all tidak menambah kolom baru)."""
    from sqlalchemy import text

    migrasi = [
        "ALTER TABLE surat_template ADD COLUMN tanda_tangan_path VARCHAR(255) NULL",
    ]
    with engine.connect() as koneksi:
        for perintah in migrasi:
            try:
                koneksi.execute(text(perintah))
                koneksi.commit()
                print(f"[Startup] Migrasi: {perintah[:52]}...")
            except Exception:
                pass  # kolom sudah ada — abaikan


def _seed_data_default():
    """Seed 3 program studi, akun admin, akun + profil mahasiswa demo, sesi chatbot."""
    # Logo kampus bawaan (logo UHO) → storage/branding kalau belum ada upload
    _seed_logo_default()

    db = SessionLocal()
    try:
        # 1. Program Studi default
        if db.query(ProgramStudi).count() == 0:
            db.add_all([
                ProgramStudi(id=1, nama_prodi="Teknik Informatika", fakultas="Fakultas Teknik"),
                ProgramStudi(id=2, nama_prodi="Sistem Informasi", fakultas="Fakultas Ilmu Komputer"),
                ProgramStudi(id=3, nama_prodi="Teknik Elektro", fakultas="Fakultas Teknik"),
            ])
            db.commit()

        # 2. Akun admin default (ganti password setelah deploy!)
        if db.query(User).filter(User.username == "admin").first() is None:
            db.add(User(
                username="admin",
                password=hash_password("admin123"),
                role=UserRole.admin,
            ))
            db.commit()
            print("[Startup] Seed akun admin (admin/admin123) — ganti setelah deploy!")

        # 3. Akun Mahasiswa default (NIM 210101001)
        #    Hanya di-seed kalau benar-benar kosong — jangan ganggu data dummy.
        if (
            db.query(Mahasiswa).count() == 0
            and db.query(User).filter(User.role == UserRole.mahasiswa).count() == 0
            and db.query(User).filter(User.username == "210101001").first() is None
        ):
            db.add(User(
                username="210101001",
                password=hash_password("mahasiswa123"),
                role=UserRole.mahasiswa,
                nim="210101001",
            ))
            db.commit()
            print("[Startup] Seed akun mahasiswa demo (210101001/mahasiswa123).")

        # 4. Profil Mahasiswa default (jalur ini hanya menyala saat DB kosong)
        prodi_demo = db.query(ProgramStudi).filter(ProgramStudi.nama_prodi == "Teknik Informatika").first()
        if (
            prodi_demo
            and db.query(User).filter(User.username == "210101001").first() is not None
            and db.query(Mahasiswa).filter(Mahasiswa.nim == "210101001").first() is None
        ):
            db.add(Mahasiswa(
                nim="210101001",
                nama="Muh. Rezky Syaputra",
                tempat_lahir="Makassar",
                tanggal_lahir=date(2002, 5, 15),
                program_studi_id=prodi_demo.id,
                semester=6,
                alamat="Jl. Perintis Kemerdekaan KM 10, Makassar",
                email="rezky@student.ac.id",
                no_hp="6285219331476",
                status_mahasiswa=True,
                wa_id="203950867378424@lid",  # LID contoh — update via admin setelah WAHA terkoneksi
            ))
            db.commit()
        # else: jangan overwrite wa_id — admin/user bisa sudah update ke JID sebenarnya

        # 5. Sesi chatbot default untuk LID demo (hanya saat DB masih kosong)
        demo_jid = "203950867378424@lid"
        if (
            db.query(Mahasiswa).filter(Mahasiswa.nim == "210101001").first() is not None
            and db.query(SessionChat).filter(SessionChat.wa_id == demo_jid).first() is None
        ):
            db.add(SessionChat(wa_id=demo_jid, state="Awal"))
            db.commit()

        # 6. Template surat custom bawaan (Bebas Akademik + 4 surat bawaan)
        if seed_template_bebas_akademik(db):
            print("[Startup] Seed template surat: BEBAS_AKADEMIK.")
        for kode in seed_template_surat_bawaan(db):
            print(f"[Startup] Seed template surat bawaan: {kode}.")

        print("[Startup] Seed data lengkap.")
    finally:
        db.close()


def _seed_logo_default():
    """Copy logo kampus bawaan (repo: app/static/branding/logo_uho.png) ke
    storage/branding (volume) kalau admin belum mengunggah logo."""
    import shutil

    from app.branding import BRANDING_DIR, path_logo

    if path_logo():
        return
    sumber = os.path.join(BASE_DIR, "static", "branding", "logo_uho.png")
    if os.path.exists(sumber):
        os.makedirs(BRANDING_DIR, exist_ok=True)
        shutil.copy(sumber, os.path.join(BRANDING_DIR, "logo_kampus.default.png"))
        print("[Startup] Logo kampus bawaan disalin ke storage/branding.")


@app.get("/")
def root():
    """Root path: redirect ke halaman login."""
    return RedirectResponse(url="/login")