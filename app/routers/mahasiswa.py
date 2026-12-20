"""Portal mahasiswa (butuh login): dashboard, profil, dan riwayat surat."""

import os
from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Mahasiswa, PermintaanPerbaikan, PerbaikanStatus,
    SessionChat, SuratTerbit,
)
from app.auth import require_user, verify_password, hash_password
from app.config import settings


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(prefix="/mahasiswa", tags=["Portal Mahasiswa"])


def _ambil_profil(user, db):
    """Ambil data Mahasiswa berdasarkan NIM user (kalau ada)."""
    if not user.nim:
        return None
    return db.query(Mahasiswa).filter(Mahasiswa.nim == user.nim).first()


def _riwayat_surat(db: Session, mahasiswa) -> list[SuratTerbit]:
    """Riwayat surat milik mahasiswa (maksimal 20 terbaru)."""
    if not mahasiswa:
        return []
    return (
        db.query(SuratTerbit)
        .filter(SuratTerbit.mahasiswa_id == mahasiswa.id)
        .order_by(SuratTerbit.created_at.desc(), SuratTerbit.id.desc())
        .limit(20)
        .all()
    )


def _boleh_unduh(surat: SuratTerbit, user, mahasiswa) -> bool:
    """Cek apakah user berhak mengunduh surat ini."""
    if mahasiswa and surat.mahasiswa_id == mahasiswa.id:
        return True
    data = surat.data_json or {}
    nim_surat = (data.get("mahasiswa") or {}).get("nim")
    return bool(user.nim and nim_surat and nim_surat == user.nim)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    """Halaman utama mahasiswa: profil ringkas, riwayat surat, dan pengajuan koreksi data."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    koreksi_terakhir = None
    if mahasiswa:
        wa_key = mahasiswa.wa_id or mahasiswa.nim
        koreksi_terakhir = (
            db.query(PermintaanPerbaikan)
            .filter(PermintaanPerbaikan.wa_id == wa_key)
            .order_by(PermintaanPerbaikan.created_at.desc(), PermintaanPerbaikan.id.desc())
            .first()
        )

    return templates.TemplateResponse(
        request=request,
        name="mahasiswa/dashboard.html",
        context={
            "user": user,
            "mahasiswa": mahasiswa,
            "bot_wa_number": settings.BOT_WA_NUMBER,
            "riwayat": _riwayat_surat(db, mahasiswa),
            "koreksi_terakhir": koreksi_terakhir,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/koreksi")
def ajukan_koreksi(
    request: Request,
    data_field: str = Form("Nama"),
    data_benar: str = Form(...),
    db: Session = Depends(get_db),
):
    """Catat permintaan koreksi data dari dashboard mahasiswa."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    if not mahasiswa:
        return RedirectResponse(
            url="/mahasiswa/dashboard?error=Data+mahasiswa+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    isi = (data_benar or "").strip()
    if len(isi) < 3:
        return RedirectResponse(
            url="/mahasiswa/dashboard?error=Tuliskan+data+yang+benar+minimal+3+karakter!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    wa_id = mahasiswa.wa_id or mahasiswa.nim
    label = (data_field or "Data").strip().upper()
    db.add(PermintaanPerbaikan(
        wa_id=wa_id,
        pesan_perbaikan=f"[{label}] {isi}",
        status=PerbaikanStatus.pending,
    ))

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == wa_id).first()
    if sesi:
        sesi.state = "Koreksi Data"
    else:
        db.add(SessionChat(wa_id=wa_id, state="Koreksi Data"))

    db.commit()
    return RedirectResponse(
        url="/mahasiswa/dashboard?success=Permintaan+koreksi+data+berhasil+dikirim!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/profile", response_class=HTMLResponse)
def halaman_profil(request: Request, db: Session = Depends(get_db)):
    """Halaman profil data akademik & ganti password akun."""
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
    password_lama: str = Form(...),
    password_baru: str = Form(...),
    konfirmasi_password: str = Form(...),
    db: Session = Depends(get_db),
):
    """Mahasiswa mengganti password akun login sendiri."""
    user = require_user(request, db)
    if not verify_password(password_lama, user.password):
        return RedirectResponse(
            url="/mahasiswa/profile?error=Password+lama+tidak+sesuai!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    pw_baru = (password_baru or "").strip()
    if len(pw_baru) < 6:
        return RedirectResponse(
            url="/mahasiswa/profile?error=Password+baru+minimal+6+karakter!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if pw_baru != (konfirmasi_password or "").strip():
        return RedirectResponse(
            url="/mahasiswa/profile?error=Konfirmasi+password+baru+tidak+cocok!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    user.password = hash_password(pw_baru)
    db.commit()
    return RedirectResponse(
        url="/mahasiswa/profile?success=Password+berhasil+diperbarui!+Gunakan+password+baru+saat+login+berikutnya.",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/surat/download/{surat_id}")
def download_surat_mahasiswa(
    request: Request,
    surat_id: int,
    db: Session = Depends(get_db),
):
    """Unduh PDF surat milik mahasiswa yang sedang login."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    surat = db.query(SuratTerbit).filter(SuratTerbit.id == surat_id).first()
    if not surat or not _boleh_unduh(surat, user, mahasiswa):
        return RedirectResponse(
            url="/mahasiswa/dashboard?error=Surat+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if not surat.file_path or not os.path.exists(surat.file_path):
        return RedirectResponse(
            url="/mahasiswa/dashboard?error=File+PDF+tidak+ditemukan+di+server!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return FileResponse(
        surat.file_path,
        media_type="application/pdf",
        filename=surat.file_name,
    )
