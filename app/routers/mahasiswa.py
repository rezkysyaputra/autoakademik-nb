"""Router portal Mahasiswa (memerlukan sesi login):
- Dashboard (info singkat + kontak bot WhatsApp)
- Profil (ganti password)
- Layanan surat (generate PDF langsung)
"""

import os
from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Mahasiswa
from app.auth import require_user, hash_password, verify_password
from app.config import settings
from app.pdf_generator import generate_surat_pdf


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(prefix="/mahasiswa", tags=["Portal Mahasiswa"])


def _ambil_profil(user, db):
    """Ambil data Mahasiswa berdasarkan NIM user (kalau ada)."""
    if not user.nim:
        return None
    return db.query(Mahasiswa).filter(Mahasiswa.nim == user.nim).first()


def _data_surat(mahasiswa) -> dict:
    """Bangun dict data yang dibutuhkan generator PDF."""
    return {
        "nim": mahasiswa.nim,
        "nama": mahasiswa.nama,
        "prodi": mahasiswa.program_studi.nama_prodi if mahasiswa.program_studi else "Teknik Informatika",
        "fakultas": mahasiswa.program_studi.fakultas if mahasiswa.program_studi else "Fakultas Teknik",
        "semester": str(mahasiswa.semester or 6),
        "tempat_lahir": mahasiswa.tempat_lahir or "Makassar",
        "tanggal_lahir": str(mahasiswa.tanggal_lahir or "15 Mei 2002"),
        "alamat": mahasiswa.alamat or "-",
    }


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    """Halaman utama: info mahasiswa + nomor bot WhatsApp."""
    user = require_user(request, db)
    return templates.TemplateResponse(
        request=request,
        name="mahasiswa/dashboard.html",
        context={
            "user": user,
            "mahasiswa": _ambil_profil(user, db),
            "bot_wa_number": settings.BOT_WA_NUMBER,
        },
    )


@router.get("/profile", response_class=HTMLResponse)
def halaman_profil(request: Request, db: Session = Depends(get_db)):
    """Halaman profil + form ganti password."""
    user = require_user(request, db)
    return templates.TemplateResponse(
        request=request,
        name="mahasiswa/profile.html",
        context={
            "user": user,
            "mahasiswa": _ambil_profil(user, db),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/profile/change-password")
def ganti_password(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...),
    db: Session = Depends(get_db),
):
    """Ganti password akun (wajib isi password lama)."""
    user = require_user(request, db)
    if not verify_password(old_password, user.password):
        return RedirectResponse(
            url="/mahasiswa/profile?error=Password+lama+salah!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if len(new_password) < 6:
        return RedirectResponse(
            url="/mahasiswa/profile?error=Password+baru+minimal+6+karakter!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    user.password = hash_password(new_password)
    db.commit()
    return RedirectResponse(
        url="/mahasiswa/profile?success=Password+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/surat", response_class=HTMLResponse)
def halaman_surat(request: Request, db: Session = Depends(get_db)):
    """Halaman form generate PDF langsung oleh mahasiswa."""
    user = require_user(request, db)
    return templates.TemplateResponse(
        request=request,
        name="mahasiswa/surat.html",
        context={
            "user": user,
            "mahasiswa": _ambil_profil(user, db),
            "bot_wa_number": settings.BOT_WA_NUMBER,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/surat/generate")
def generate_surat_mahasiswa(
    request: Request,
    jenis_surat: str = Form("1"),
    db: Session = Depends(get_db),
):
    """Generate PDF surat untuk mahasiswa yang sedang login."""
    user = require_user(request, db)
    if not user.nim:
        return RedirectResponse(
            url="/mahasiswa/surat?error=NIM+tidak+terdaftar+pada+akun+Anda!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    mahasiswa = _ambil_profil(user, db)
    if not mahasiswa:
        return RedirectResponse(
            url="/mahasiswa/surat?error=Data+mahasiswa+tidak+ditemukan+di+database!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    generate_surat_pdf(_data_surat(mahasiswa), jenis_surat=jenis_surat)
    return RedirectResponse(
        url="/mahasiswa/surat?success=Dokumen+berhasil+diterbitkan!+Silakan+hubungi+Admin+untuk+mengunduh.",
        status_code=status.HTTP_303_SEE_OTHER,
    )