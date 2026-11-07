"""Router panel admin (memerlukan sesi login admin):
- Dashboard mahasiswa (lihat, tambah, edit, tandai selesai perbaikan)
- Kelola akun user (admin/mahasiswa)
- Generate surat PDF langsung (tanpa via WhatsApp)
"""

import os
from typing import Optional
from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    User, Mahasiswa, ProgramStudi, PermintaanPerbaikan,
    SessionChat, UserRole, PerbaikanStatus,
)
from app.auth import require_admin, hash_password
from app.routers.api import format_jid
from app.pdf_generator import generate_surat_pdf


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(prefix="/admin", tags=["Panel Admin"])


# ---------- Dashboard Mahasiswa ----------

@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_mahasiswa(request: Request, db: Session = Depends(get_db)):
    """Tampilkan tabel seluruh mahasiswa + indikator permintaan perbaikan."""
    admin = require_admin(request, db)

    daftar_mahasiswa = db.query(Mahasiswa).all()
    daftar_prodi = db.query(ProgramStudi).all()
    permintaan_pending = db.query(PermintaanPerbaikan).filter(
        PermintaanPerbaikan.status == PerbaikanStatus.pending
    ).all()

    # Kelompokkan permintaan pending per wa_id
    permintaan_per_jid = {}
    for p in permintaan_pending:
        permintaan_per_jid.setdefault(p.wa_id, []).append(p)

    # Susun data untuk view (dengan flag status badge)
    baris_tabel = []
    for m in daftar_mahasiswa:
        punya_pending = bool(m.wa_id and permintaan_per_jid.get(m.wa_id))
        baris_tabel.append({
            "object": m,
            "has_pending_perbaikan": punya_pending,
            "pending_notes": permintaan_per_jid.get(m.wa_id, []) if m.wa_id else [],
            "status_badge": "red" if punya_pending else "green",
        })

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "user": admin,
            "students": baris_tabel,
            "prodi_list": daftar_prodi,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/mahasiswa/add")
def tambah_mahasiswa(
    request: Request,
    nim: str = Form(...),
    nama: str = Form(...),
    tempat_lahir: Optional[str] = Form(None),
    tanggal_lahir: Optional[str] = Form(None),
    program_studi_id: Optional[int] = Form(None),
    semester: Optional[int] = Form(None),
    alamat: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    no_hp: str = Form(...),
    wa_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Tambah mahasiswa baru. Otomatis buat akun portal (NIM/password default)."""
    require_admin(request, db)
    nim_bersih = nim.strip()
    if db.query(Mahasiswa).filter(Mahasiswa.nim == nim_bersih).first():
        return RedirectResponse(
            url="/admin/dashboard?error=NIM+sudah+terdaftar!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    jid_wa = format_jid(wa_id) if (wa_id and wa_id.strip()) else format_jid(no_hp)

    db.add(Mahasiswa(
        nim=nim_bersih,
        nama=nama.strip(),
        tempat_lahir=tempat_lahir.strip() if tempat_lahir else None,
        tanggal_lahir=tanggal_lahir if tanggal_lahir else None,
        program_studi_id=program_studi_id,
        semester=semester,
        alamat=alamat.strip() if alamat else None,
        email=email.strip() if email else None,
        no_hp=no_hp.strip(),
        status_mahasiswa=True,
        wa_id=jid_wa,
    ))

    # Auto-buat akun portal Mahasiswa dengan password default
    if not db.query(User).filter(User.username == nim_bersih).first():
        db.add(User(
            username=nim_bersih,
            password=hash_password("mahasiswa123"),
            role=UserRole.mahasiswa,
            nim=nim_bersih,
        ))

    # Inisialisasi sesi chatbot
    if jid_wa and not db.query(SessionChat).filter(SessionChat.wa_id == jid_wa).first():
        db.add(SessionChat(wa_id=jid_wa, state="Awal"))

    db.commit()
    return RedirectResponse(
        url="/admin/dashboard?success=Data+Mahasiswa+baru+dan+Akun+Portal+berhasil+ditambahkan!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/mahasiswa/edit")
def edit_mahasiswa(
    request: Request,
    id: int = Form(...),
    nama: str = Form(...),
    tempat_lahir: Optional[str] = Form(None),
    tanggal_lahir: Optional[str] = Form(None),
    program_studi_id: Optional[int] = Form(None),
    semester: Optional[int] = Form(None),
    alamat: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    no_hp: str = Form(...),
    wa_id: Optional[str] = Form(None),
    resolve_perbaikan: Optional[bool] = Form(False),
    db: Session = Depends(get_db),
):
    """Edit data mahasiswa. Jika checkbox 'resolve_perbaikan' dicentang,
    tandai semua permintaan pending jadi selesai dan reset state sesi."""
    require_admin(request, db)
    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.id == id).first()
    if not mahasiswa:
        return RedirectResponse(
            url="/admin/dashboard?error=Mahasiswa+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    mahasiswa.nama = nama
    mahasiswa.tempat_lahir = tempat_lahir
    if tanggal_lahir:
        mahasiswa.tanggal_lahir = tanggal_lahir
    mahasiswa.program_studi_id = program_studi_id
    mahasiswa.semester = semester
    mahasiswa.alamat = alamat
    mahasiswa.email = email
    mahasiswa.no_hp = no_hp
    if wa_id:
        mahasiswa.wa_id = wa_id

    if resolve_perbaikan and mahasiswa.wa_id:
        db.query(PermintaanPerbaikan).filter(
            PermintaanPerbaikan.wa_id == mahasiswa.wa_id,
            PermintaanPerbaikan.status == PerbaikanStatus.pending,
        ).update({"status": PerbaikanStatus.selesai})
        db.query(SessionChat).filter(
            SessionChat.wa_id == mahasiswa.wa_id
        ).update({"state": "Awal"})

    db.commit()
    return RedirectResponse(
        url="/admin/dashboard?success=Data+mahasiswa+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/perbaikan/resolve")
def selesaikan_perbaikan(
    request: Request,
    wa_id: str = Form(...),
    db: Session = Depends(get_db),
):
    """Tandai permintaan perbaikan selesai (via tombol cepat di tabel)."""
    require_admin(request, db)
    db.query(PermintaanPerbaikan).filter(
        PermintaanPerbaikan.wa_id == wa_id,
        PermintaanPerbaikan.status == PerbaikanStatus.pending,
    ).update({"status": PerbaikanStatus.selesai})

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == wa_id).first()
    if sesi:
        sesi.state = "Awal"

    db.commit()
    return RedirectResponse(
        url="/admin/dashboard?success=Permintaan+perbaikan+telah+diselesaikan!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# ---------- Kelola Akun ----------

@router.get("/accounts", response_class=HTMLResponse)
def halaman_akun(request: Request, db: Session = Depends(get_db)):
    """Tampilkan daftar akun user + mahasiswa untuk referensi."""
    admin = require_admin(request, db)
    return templates.TemplateResponse(
        request=request,
        name="admin/accounts.html",
        context={
            "user": admin,
            "users": db.query(User).all(),
            "mahasiswa_list": db.query(Mahasiswa).all(),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/accounts/create")
def buat_akun(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form("mahasiswa"),
    nim: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Buat akun baru (admin / mahasiswa)."""
    require_admin(request, db)
    if db.query(User).filter(User.username == username).first():
        return RedirectResponse(
            url="/admin/accounts?error=Username+sudah+digunakan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    db.add(User(
        username=username,
        password=hash_password(password),
        role=UserRole.admin if role == "admin" else UserRole.mahasiswa,
        nim=nim if nim else None,
    ))
    db.commit()
    return RedirectResponse(
        url="/admin/accounts?success=Akun+berhasil+dibuat!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/accounts/edit")
def edit_akun(
    request: Request,
    id: int = Form(...),
    username: str = Form(...),
    password: Optional[str] = Form(None),
    role: str = Form(...),
    nim: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Edit username / role / password akun (password opsional)."""
    require_admin(request, db)
    akun = db.query(User).filter(User.id == id).first()
    if not akun:
        return RedirectResponse(
            url="/admin/accounts?error=Akun+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    akun.username = username
    akun.role = UserRole.admin if role == "admin" else UserRole.mahasiswa
    akun.nim = nim if nim else None
    if password and password.strip():
        akun.password = hash_password(password.strip())
    db.commit()
    return RedirectResponse(
        url="/admin/accounts?success=Akun+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/accounts/delete")
def hapus_akun(
    request: Request,
    id: int = Form(...),
    db: Session = Depends(get_db),
):
    """Hapus akun. Admin tidak dapat menghapus dirinya sendiri."""
    admin_sekarang = require_admin(request, db)
    if admin_sekarang.id == id:
        return RedirectResponse(
            url="/admin/accounts?error=Anda+tidak+dapat+menghapus+akun+sendiri!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    akun = db.query(User).filter(User.id == id).first()
    if akun:
        db.delete(akun)
        db.commit()
    return RedirectResponse(
        url="/admin/accounts?success=Akun+berhasil+dihapus!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# ---------- Generate Surat (langsung, tanpa WhatsApp) ----------

@router.get("/surat", response_class=HTMLResponse)
def halaman_surat(request: Request, db: Session = Depends(get_db)):
    """Halaman form generate surat PDF langsung (untuk admin)."""
    admin = require_admin(request, db)
    return templates.TemplateResponse(
        request=request,
        name="admin/surat.html",
        context={
            "user": admin,
            "students": db.query(Mahasiswa).all(),
            "pdf_url": request.query_params.get("pdf_url"),
            "pdf_name": request.query_params.get("pdf_name"),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/surat/generate")
def generate_surat_admin(
    request: Request,
    nim: str = Form(...),
    jenis_surat: str = Form("1"),
    db: Session = Depends(get_db),
):
    """Generate PDF surat langsung dari panel admin (tanpa kirim WA)."""
    require_admin(request, db)
    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.nim == nim).first()
    if not mahasiswa:
        return RedirectResponse(
            url="/admin/surat?error=Mahasiswa+dengan+NIM+tersebut+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    prodi_nama = mahasiswa.program_studi.nama_prodi if mahasiswa.program_studi else "Teknik Informatika"
    fakultas_nama = mahasiswa.program_studi.fakultas if mahasiswa.program_studi else "Fakultas Teknik"
    data_mahasiswa = {
        "nim": mahasiswa.nim,
        "nama": mahasiswa.nama,
        "prodi": prodi_nama,
        "fakultas": fakultas_nama,
        "semester": str(mahasiswa.semester or 6),
        "tempat_lahir": mahasiswa.tempat_lahir or "Makassar",
        "tanggal_lahir": str(mahasiswa.tanggal_lahir or "15 Mei 2002"),
        "alamat": mahasiswa.alamat or "-",
    }
    url_relatif, nama_file = generate_surat_pdf(data_mahasiswa, jenis_surat=jenis_surat)
    return RedirectResponse(
        url=f"/admin/surat?success=Dokumen+Surat+NIM+{mahasiswa.nim}+berhasil+diterbitkan!",
        status_code=status.HTTP_303_SEE_OTHER,
        # NOTE: query params PDF dihapus — sebelumnya bocor URL ke klien lain
    )