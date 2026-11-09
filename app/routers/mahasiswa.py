"""Portal mahasiswa (butuh login): dashboard, profil, dan layanan surat."""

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
from app.models import SuratTemplate
from app.surat_history import catat_surat_template
from app.surat_service import generate_custom_pdf, nomor_surat_otomatis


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
        "judul_penelitian": mahasiswa.judul_penelitian or "",
    }


def _template_mahasiswa(db: Session) -> list[SuratTemplate]:
    """Template aktif untuk portal mahasiswa.

    Yang punya custom field wajib dikecualikan — alur portal satu-klik tanpa
    form, field wajib harus diisi admin lewat 'Terbitkan Surat Custom'."""
    daftar = (
        db.query(SuratTemplate)
        .filter(SuratTemplate.aktif.is_(True), SuratTemplate.untuk_mahasiswa.is_(True))
        .order_by(SuratTemplate.id.asc())
        .all()
    )
    return [
        t for t in daftar
        if not any(f.get("wajib") for f in (t.custom_fields or []) if isinstance(f, dict))
    ]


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
    """Halaman utama: profil, katalog surat, riwayat, dan form koreksi."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    koreksi_terakhir = None
    if mahasiswa and mahasiswa.wa_id:
        koreksi_terakhir = (
            db.query(PermintaanPerbaikan)
            .filter(PermintaanPerbaikan.wa_id == mahasiswa.wa_id)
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
            "template_list": _template_mahasiswa(db),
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
    """Catat permintaan koreksi data dari portal mahasiswa."""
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
    """Halaman profil data akademik & info akun."""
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


@router.post("/profile/update-judul")
def update_judul_penelitian(
    request: Request,
    judul_penelitian: str = Form(""),
    db: Session = Depends(get_db),
):
    """Mahasiswa memperbarui judul penelitian / skripsi sendiri via portal web."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    if not mahasiswa:
        return RedirectResponse(
            url="/mahasiswa/profile?error=Data+mahasiswa+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    mahasiswa.judul_penelitian = judul_penelitian.strip() or None
    db.commit()
    return RedirectResponse(
        url="/mahasiswa/profile?success=Judul+penelitian+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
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


@router.get("/surat", response_class=HTMLResponse)
def halaman_surat(request: Request, db: Session = Depends(get_db)):
    """Halaman form generate PDF langsung oleh mahasiswa."""
    user = require_user(request, db)
    mahasiswa = _ambil_profil(user, db)
    return templates.TemplateResponse(
        request=request,
        name="mahasiswa/surat.html",
        context={
            "user": user,
            "mahasiswa": mahasiswa,
            "bot_wa_number": settings.BOT_WA_NUMBER,
            "template_list": _template_mahasiswa(db),
            "riwayat": _riwayat_surat(db, mahasiswa),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/surat/generate")
def generate_surat_mahasiswa(
    request: Request,
    template_id: int = Form(...),
    db: Session = Depends(get_db),
):
    """Terbitkan PDF surat dari master template untuk mahasiswa yang login."""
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

    template = (
        db.query(SuratTemplate)
        .filter(
            SuratTemplate.id == template_id,
            SuratTemplate.aktif.is_(True),
            SuratTemplate.untuk_mahasiswa.is_(True),
        )
        .first()
    )
    if not template:
        return RedirectResponse(
            url="/mahasiswa/surat?error=Template+surat+tidak+ditemukan+atau+tidak+aktif!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    nomor = nomor_surat_otomatis(db, template)
    nama_file, path_file = generate_custom_pdf(
        template, _data_surat(mahasiswa),
        custom_fields={}, nomor_surat=nomor, tanggal_surat=None,
    )
    surat = catat_surat_template(
        db,
        mahasiswa,
        template,
        nomor,
        nama_file,
        path_file,
        issued_by=user.id,
        kanal="Web",
    )
    db.commit()
    db.refresh(surat)

    return RedirectResponse(
        url=(
            f"/mahasiswa/surat?success=Dokumen+berhasil+diterbitkan!&issued={surat.id}"
        ),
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
            url="/mahasiswa/surat?error=Surat+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if not surat.file_path or not os.path.exists(surat.file_path):
        return RedirectResponse(
            url="/mahasiswa/surat?error=File+PDF+tidak+ditemukan+di+server!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return FileResponse(
        surat.file_path,
        media_type="application/pdf",
        filename=surat.file_name,
    )
