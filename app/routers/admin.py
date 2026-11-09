"""Panel admin (butuh login): dashboard, data mahasiswa, perbaikan, sesi chat,
kelola akun, surat langsung, dan surat custom (master template + riwayat).
"""

import csv
import io
import os
import re
from types import SimpleNamespace
from datetime import date, datetime, timedelta
from typing import List, Optional
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, Request, Form, File, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    User, Mahasiswa, ProgramStudi, PermintaanPerbaikan,
    SessionChat, PesanChat, UserRole, PerbaikanStatus,
    SuratTemplate, SuratTerbit, SuratStatus,
)
from app.auth import require_admin, hash_password
from app.routers.api import format_jid
from app.surat_catalog import JENIS_SURAT
from app.surat_history import terbitkan_surat_bawaan
from app import branding
from app.surat_service import (
    build_context,
    format_tanggal_indonesia,
    generate_custom_pdf,
    nomor_surat_otomatis,
    parse_kop_baris,
    render_placeholder,
)


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(prefix="/admin", tags=["Panel Admin"])


# ---------- Helper surat custom ----------

def _parse_custom_fields(
    keys: Optional[List[str]],
    labels: Optional[List[str]],
    types: Optional[List[str]],
    wajib: Optional[List[str]],
) -> tuple[list[dict], str]:
    """Gabungkan input form dinamis → list custom field. Return (fields, pesan_error)."""
    results: list[dict] = []
    seen: set[str] = set()
    for index, key_raw in enumerate(keys or []):
        key = (key_raw or "").strip().lower()
        label = (labels[index] if labels and index < len(labels) else "").strip()
        tipe = (types[index] if types and index < len(types) else "text").strip() or "text"
        if not key and not label:
            continue  # baris kosong diabaikan
        if not key or not label:
            return results, "Key dan label custom field wajib diisi."
        if not re.fullmatch(r"[a-z0-9_]+", key):
            return results, f"Key '{key}' hanya boleh huruf kecil, angka, dan underscore."
        if key in seen:
            return results, f"Key '{key}' dipakai lebih dari sekali."
        seen.add(key)
        nilai_wajib = wajib[index] if wajib and index < len(wajib) else ""
        results.append({
            "key": key,
            "label": label,
            "tipe": tipe if tipe in ("text", "date", "textarea") else "text",
            "wajib": str(nilai_wajib).strip().lower() in ("1", "true", "on", "yes"),
        })
    return results, ""


def _penandatangan_dari_template(template: Optional[SuratTemplate]) -> list[dict]:
    """List penandatangan untuk form editor: kolom baru, fallback kolom lama."""
    if not template:
        return []
    daftar = [d for d in (template.penandatangan_list or []) if isinstance(d, dict)]
    if daftar:
        return daftar
    if template.penandatangan_nama:
        return [{
            "nama": template.penandatangan_nama,
            "nip": template.penandatangan_nip or "",
            "pangkat_gol": template.penandatangan_pangkat_gol or "",
            "jabatan": template.penandatangan_jabatan or "",
            "atas_nama": template.penandatangan_atas_nama or "",
            "ttd_path": template.tanda_tangan_path or "",
        }]
    return []


def _nilai_template(template: Optional[SuratTemplate]) -> dict:
    """Nilai form template (dari ORM atau default kosong)."""
    default_fields = ["nama", "nim", "ttl", "prodi", "fakultas", "semester", "alamat"]
    default_signer = [{"nama": "", "nip": "", "pangkat_gol": "", "jabatan": "", "atas_nama": "", "ttd_path": ""}]
    if not template:
        return {
            "kode": "", "nama": "", "kategori": "", "judul": "",
            "kop_baris": "", "format_nomor": "B/{seq}/{kode}/UN.AUTO/{tahun}",
            "tempat_surat": "", "pembuka": "", "isi_template": "", "penutup": "",
            "penandatangan_nama": "", "penandatangan_nip": "",
            "penandatangan_pangkat_gol": "", "penandatangan_jabatan": "",
            "penandatangan_atas_nama": "",
            "tampilkan_tabel_mahasiswa": True,
            "aktif": True,
            "untuk_mahasiswa": False,
            "bisa_via_bot": False,
            "tanda_tangan_path": "",
            "tabel_field": default_fields,
            "penandatangan": default_signer,
        }
    kop = template.kop_baris or []
    if isinstance(kop, str):
        kop = parse_kop_baris(kop)
    daftar_ttd = _penandatangan_dari_template(template)
    return {
        "kode": template.kode or "",
        "nama": template.nama or "",
        "kategori": template.kategori or "",
        "judul": template.judul or "",
        "kop_baris": "\n".join(kop),
        "format_nomor": template.format_nomor or "",
        "tempat_surat": template.tempat_surat or "",
        "pembuka": template.pembuka or "",
        "isi_template": template.isi_template or "",
        "penutup": template.penutup or "",
        "penandatangan_nama": template.penandatangan_nama or "",
        "penandatangan_nip": template.penandatangan_nip or "",
        "penandatangan_pangkat_gol": template.penandatangan_pangkat_gol or "",
        "penandatangan_jabatan": template.penandatangan_jabatan or "",
        "penandatangan_atas_nama": template.penandatangan_atas_nama or "",
        "tampilkan_tabel_mahasiswa": bool(template.tampilkan_tabel_mahasiswa),
        "aktif": bool(template.aktif),
        "untuk_mahasiswa": bool(template.untuk_mahasiswa),
        "bisa_via_bot": bool(template.bisa_via_bot),
        "tanda_tangan_path": template.tanda_tangan_path or "",
        "tabel_field": template.tabel_mahasiswa_field if template.tabel_mahasiswa_field is not None else default_fields,
        "penandatangan": daftar_ttd or default_signer,
    }


def _daftar_template_editor(db: Session) -> list[SuratTemplate]:
    """Template untuk kolom kiri editor 3-kolom, lengkap dengan jumlah pemakaian."""
    templates_db = (
        db.query(SuratTemplate)
        .order_by(SuratTemplate.aktif.desc(), SuratTemplate.nama.asc())
        .all()
    )
    pemakaian = dict(
        db.query(SuratTerbit.template_id, func.count(SuratTerbit.id))
        .filter(SuratTerbit.template_id.isnot(None))
        .group_by(SuratTerbit.template_id)
        .all()
    )
    for template in templates_db:
        template.jumlah_dipakai = pemakaian.get(template.id, 0)
    return templates_db


@router.post("/surat/template/preview")
async def pratinjau_template_pdf(request: Request, db: Session = Depends(get_db)):
    """Pratinjau PDF asli dari isi form editor — pakai data contoh,
    hasil identik dengan surat yang benar-benar diterbitkan."""
    require_admin(request, db)
    form = await request.form()
    teks = lambda k: (form.get(k) or "").strip()

    template_id = teks("template_id")

    def _ambil_list(nama_field):
        nilai = form.getlist(nama_field) if hasattr(form, "getlist") else []
        return [v for v in nilai if v]

    tabel_field = _ambil_list("tabel_field")
    td_nama = _ambil_list("td_nama")
    td_nip = _ambil_list("td_nip")
    td_pangkat = _ambil_list("td_pangkat")
    td_jabatan = _ambil_list("td_jabatan")
    td_atas_nama = _ambil_list("td_atas_nama")
    td_ttd_path = _ambil_list("td_ttd_path")
    penandatangan = []
    ttd_tersimpan = {}
    if template_id.isdigit():
        tersimpan = db.query(SuratTemplate).filter(SuratTemplate.id == int(template_id)).first()
        if tersimpan:
            ttd_tersimpan = {
                i: d.get("ttd_path", "")
                for i, d in enumerate(
                    [d for d in (tersimpan.penandatangan_list or []) if isinstance(d, dict)]
                )
            }
    for i, nama in enumerate(td_nama):
        if not (nama or "").strip():
            continue
        ttd = (td_ttd_path[i] if i < len(td_ttd_path) else "") or ttd_tersimpan.get(i, "") or ""
        penandatangan.append({
            "nama": (nama or "").strip(),
            "nip": (td_nip[i] if i < len(td_nip) else "").strip(),
            "pangkat_gol": (td_pangkat[i] if i < len(td_pangkat) else "").strip(),
            "jabatan": (td_jabatan[i] if i < len(td_jabatan) else "").strip(),
            "atas_nama": (td_atas_nama[i] if i < len(td_atas_nama) else "").strip(),
            "ttd_path": ttd,
        })
    if not penandatangan and teks("penandatangan_nama"):
        penandatangan.append({
            "nama": teks("penandatangan_nama"),
            "nip": teks("penandatangan_nip"),
            "pangkat_gol": teks("penandatangan_pangkat_gol"),
            "jabatan": teks("penandatangan_jabatan"),
            "atas_nama": teks("penandatangan_atas_nama"),
            "ttd_path": "",
        })

    template_uji = SimpleNamespace(
        kode=teks("kode") or "TEMPLATE",
        judul=teks("judul") or "JUDUL SURAT",
        kop_baris=parse_kop_baris(teks("kop_baris")),
        format_nomor=teks("format_nomor"),
        tempat_surat=teks("tempat_surat"),
        pembuka=teks("pembuka"),
        isi_template=teks("isi_template"),
        penutup=teks("penutup"),
        penandatangan_nama=teks("penandatangan_nama"),
        penandatangan_nip=teks("penandatangan_nip"),
        penandatangan_pangkat_gol=teks("penandatangan_pangkat_gol"),
        penandatangan_jabatan=teks("penandatangan_jabatan"),
        penandatangan_atas_nama=teks("penandatangan_atas_nama"),
        tampilkan_tabel_mahasiswa=bool(form.get("tampilkan_tabel_mahasiswa")),
        custom_fields=[],
        tanda_tangan_path=penandatangan[0]["ttd_path"] if penandatangan else None,
        tabel_mahasiswa_field=tabel_field or None,
        penandatangan_list=penandatangan or None,
    )

    kode = template_uji.kode.upper()
    format_nomor = template_uji.format_nomor or "B/{seq}/{kode}/UN.AUTO/{tahun}"
    tanggal = date.today()
    bulan_romawi = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"][tanggal.month - 1]
    nomor = (
        str(format_nomor)
        .replace("{seq}", "001")
        .replace("{tahun}", str(tanggal.year))
        .replace("{kode}", kode)
        .replace("{bulan}", bulan_romawi)
    )

    contoh_mahasiswa = {
        "nim": "F1A122025",
        "nama": "Rizky Andryani",
        "prodi": "Matematika",
        "fakultas": "Fakultas Matematika dan Ilmu Pengetahuan Alam",
        "semester": "7",
        "tempat_lahir": "Kendari",
        "tanggal_lahir": date(2003, 11, 27),
        "alamat": "Jl. H.E.A Mokodompit No. 12, Kendari",
        "email": "rizky.andryani@student.uho.ac.id",
        "no_hp": "628510000000001",
    }

    from app.surat_service import generate_custom_pdf

    nama_file, path_file = generate_custom_pdf(
        template_uji, contoh_mahasiswa,
        custom_fields={}, nomor_surat=nomor, tanggal_surat=tanggal,
    )
    return FileResponse(path_file, media_type="application/pdf", filename="pratinjau-surat.pdf")


def _render_form_template(
    request: Request,
    admin: User,
    values: dict,
    fields: Optional[list[dict]] = None,
    template_id: Optional[int] = None,
    error: str = "",
    db: Optional[Session] = None,
):
    fields = fields or []
    return templates.TemplateResponse(
        request=request,
        name="admin/surat_template_form.html",
        context={
            "user": admin,
            "values": values,
            "fields": fields,
            "template_id": template_id,
            "error": error,
            "template_list": _daftar_template_editor(db) if db else [],
        },
    )


def _peta_mahasiswa(db: Session, wa_ids: list[str]) -> dict[str, Mahasiswa]:
    """Map wa_id / NIM → Mahasiswa untuk halaman perbaikan & chat."""
    daftar = {w for w in wa_ids if w}
    if not daftar:
        return {}
    hasil = {}
    rows = (
        db.query(Mahasiswa)
        .filter(or_(Mahasiswa.wa_id.in_(daftar), Mahasiswa.nim.in_(daftar)))
        .all()
    )
    for mahasiswa in rows:
        if mahasiswa.wa_id:
            hasil[mahasiswa.wa_id] = mahasiswa
        hasil[mahasiswa.nim] = mahasiswa
    return hasil


def _data_mahasiswa_lengkap(mahasiswa: Mahasiswa) -> dict:
    """Dict data mahasiswa untuk generator PDF (surat custom)."""
    return {
        "nim": mahasiswa.nim,
        "nama": mahasiswa.nama,
        "prodi": mahasiswa.program_studi.nama_prodi if mahasiswa.program_studi else "Teknik Informatika",
        "fakultas": mahasiswa.program_studi.fakultas if mahasiswa.program_studi else "Fakultas Teknik",
        "semester": str(mahasiswa.semester or ""),
        "tempat_lahir": mahasiswa.tempat_lahir or "",
        "tanggal_lahir": str(mahasiswa.tanggal_lahir or ""),
        "alamat": mahasiswa.alamat or "",
        "email": mahasiswa.email or "",
        "no_hp": mahasiswa.no_hp or "",
    }


# ---------- Dashboard ----------

@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_admin(request: Request, db: Session = Depends(get_db)):
    """Ringkasan layanan: statistik, tren surat, distribusi sesi, surat terbaru."""
    admin = require_admin(request, db)

    # Sapaan pakai WIB (TZ container); created_at DB tersimpan UTC → filter pakai utcnow
    sekarang = datetime.now()
    waktu_db = datetime.utcnow()
    hari_ini = date.today()
    awal_tren = hari_ini - timedelta(days=6)

    total_surat_bulan = (
        db.query(SuratTerbit)
        .filter(
            func.year(SuratTerbit.created_at) == waktu_db.year,
            func.month(SuratTerbit.created_at) == waktu_db.month,
        )
        .count()
    )
    pengajuan_aktif = (
        db.query(SessionChat)
        .filter(
            SessionChat.state.in_(
                ["Validasi Data Diri", "Pilih Surat", "Koreksi Data"]
            )
        )
        .count()
    )
    koreksi_pending = (
        db.query(PermintaanPerbaikan)
        .filter(PermintaanPerbaikan.status == PerbaikanStatus.pending)
        .count()
    )
    sesi_hari_ini = (
        db.query(SessionChat)
        .filter(func.date(SessionChat.updated_at) == hari_ini)
        .count()
    )

    # Tren 7 hari terakhir
    rows = (
        db.query(func.date(SuratTerbit.created_at), func.count(SuratTerbit.id))
        .filter(
            SuratTerbit.created_at
            >= datetime.combine(awal_tren, datetime.min.time())
        )
        .group_by(func.date(SuratTerbit.created_at))
        .all()
    )
    jumlah_per_hari = {str(row[0]): int(row[1]) for row in rows}
    nama_hari = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
    tren_labels = []
    tren_values = []
    for i in range(7):
        tanggal = awal_tren + timedelta(days=i)
        tren_labels.append(nama_hari[tanggal.weekday()])
        tren_values.append(jumlah_per_hari.get(str(tanggal), 0))

    # Distribusi state sesi chatbot
    state_meta = {
        "Awal": ("Menunggu", "#a3a3a3"),
        "Validasi Data Diri": ("Validasi Data", "#2563eb"),
        "Pilih Surat": ("Pilih Surat", "#16a34a"),
        "Koreksi Data": ("Koreksi Data", "#f59e0b"),
        "Selesai": ("Selesai", "#0a0a0a"),
    }
    jumlah_state = dict(
        db.query(SessionChat.state, func.count(SessionChat.wa_id))
        .group_by(SessionChat.state)
        .all()
    )
    total_sesi = sum(jumlah_state.values())
    distribusi = []
    for state, jumlah in jumlah_state.items():
        label, warna = state_meta.get(state, (state or "Lainnya", "#737373"))
        persen = (jumlah * 100 / total_sesi) if total_sesi else 0
        distribusi.append({
            "label": label,
            "jumlah": jumlah,
            "persen": round(persen),
            "persen_raw": persen,
            "warna": warna,
        })
    distribusi.sort(key=lambda item: item["jumlah"], reverse=True)

    potongan = []
    akumulasi = 0.0
    for index, item in enumerate(distribusi):
        batas = 100.0 if index == len(distribusi) - 1 else akumulasi + item["persen_raw"]
        potongan.append(f"{item['warna']} {akumulasi:.2f}% {batas:.2f}%")
        akumulasi = batas
    donut_style = (
        "conic-gradient(" + ", ".join(potongan) + ")"
        if potongan
        else "conic-gradient(#e5e5e5 0% 100%)"
    )

    recent_letters = (
        db.query(SuratTerbit)
        .order_by(SuratTerbit.created_at.desc(), SuratTerbit.id.desc())
        .limit(6)
        .all()
    )

    jam = sekarang.hour
    if jam < 11:
        sapaan = "Selamat pagi"
    elif jam < 15:
        sapaan = "Selamat siang"
    elif jam < 19:
        sapaan = "Selamat sore"
    else:
        sapaan = "Selamat malam"

    layanan = [
        {"nama": "WAHA Gateway", "host": "waha:3000", "status": "Terhubung"},
        {"nama": "n8n Workflow", "host": "n8n:5678", "status": "Aktif"},
        {"nama": "FastAPI", "host": "web_api:8000", "status": "Online"},
        {"nama": "MySQL", "host": "mysql:3306", "status": "Online"},
    ]

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "user": admin,
            "sapaan": sapaan,
            "total_surat_bulan": total_surat_bulan,
            "pengajuan_aktif": pengajuan_aktif,
            "koreksi_pending": koreksi_pending,
            "sesi_hari_ini": sesi_hari_ini,
            "tren_labels": tren_labels,
            "tren_values": tren_values,
            "distribusi": distribusi,
            "donut_style": donut_style,
            "total_sesi": total_sesi,
            "recent_letters": recent_letters,
            "layanan": layanan,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


# ---------- Data Mahasiswa ----------

@router.get("/mahasiswa", response_class=HTMLResponse)
def halaman_mahasiswa(request: Request, db: Session = Depends(get_db)):
    """Tabel data mahasiswa dengan pencarian & filter program studi."""
    admin = require_admin(request, db)
    q = (request.query_params.get("q") or "").strip()
    prodi_filter = (request.query_params.get("prodi") or "").strip()

    query = db.query(Mahasiswa)
    if q:
        pola = f"%{q}%"
        query = query.filter(
            or_(
                Mahasiswa.nim.ilike(pola),
                Mahasiswa.nama.ilike(pola),
                Mahasiswa.no_hp.ilike(pola),
            )
        )
    if prodi_filter.isdigit():
        query = query.filter(Mahasiswa.program_studi_id == int(prodi_filter))
    daftar_mahasiswa = query.order_by(Mahasiswa.nama.asc()).all()

    permintaan_pending = (
        db.query(PermintaanPerbaikan)
        .filter(PermintaanPerbaikan.status == PerbaikanStatus.pending)
        .all()
    )
    permintaan_per_jid: dict[str, list[PermintaanPerbaikan]] = {}
    for permintaan in permintaan_pending:
        permintaan_per_jid.setdefault(permintaan.wa_id, []).append(permintaan)

    baris_tabel = []
    for mahasiswa in daftar_mahasiswa:
        catatan = permintaan_per_jid.get(mahasiswa.wa_id, []) if mahasiswa.wa_id else []
        baris_tabel.append({
            "object": mahasiswa,
            "has_pending_perbaikan": bool(catatan),
            "pending_notes": catatan,
        })

    edit_id = request.query_params.get("edit")
    edit_student = None
    if edit_id and edit_id.isdigit():
        edit_student = (
            db.query(Mahasiswa).filter(Mahasiswa.id == int(edit_id)).first()
        )

    return templates.TemplateResponse(
        request=request,
        name="admin/mahasiswa.html",
        context={
            "user": admin,
            "students": baris_tabel,
            "prodi_list": db.query(ProgramStudi).order_by(ProgramStudi.nama_prodi.asc()).all(),
            "q": q,
            "prodi_filter": prodi_filter,
            "edit_student": edit_student,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


# ---------- Permintaan Perbaikan ----------

@router.get("/perbaikan", response_class=HTMLResponse)
def halaman_perbaikan(request: Request, db: Session = Depends(get_db)):
    """Kartu permintaan koreksi data dari chatbot / portal mahasiswa."""
    admin = require_admin(request, db)
    status_filter = (request.query_params.get("status") or "semua").lower()

    query = db.query(PermintaanPerbaikan)
    if status_filter == "baru":
        query = query.filter(PermintaanPerbaikan.status == PerbaikanStatus.pending)
    elif status_filter == "selesai":
        query = query.filter(PermintaanPerbaikan.status == PerbaikanStatus.selesai)
    else:
        status_filter = "semua"

    records = (
        query.order_by(
            PermintaanPerbaikan.created_at.desc(),
            PermintaanPerbaikan.id.desc(),
        )
        .limit(200)
        .all()
    )

    peta = _peta_mahasiswa(db, [record.wa_id for record in records])
    items = []
    for record in records:
        mahasiswa = peta.get(record.wa_id)
        label = "Catatan Perbaikan"
        pesan = record.pesan_perbaikan or ""
        if pesan.startswith("[") and "]" in pesan:
            akhir = pesan.index("]")
            label = pesan[1:akhir].strip().upper() or label
            pesan = pesan[akhir + 1:].strip()
        items.append({
            "record": record,
            "mahasiswa": mahasiswa,
            "label": label,
            "pesan": pesan,
        })

    jumlah = {
        "semua": db.query(PermintaanPerbaikan).count(),
        "baru": (
            db.query(PermintaanPerbaikan)
            .filter(PermintaanPerbaikan.status == PerbaikanStatus.pending)
            .count()
        ),
        "selesai": (
            db.query(PermintaanPerbaikan)
            .filter(PermintaanPerbaikan.status == PerbaikanStatus.selesai)
            .count()
        ),
    }

    edit_id = request.query_params.get("edit")
    edit_student = None
    if edit_id and edit_id.isdigit():
        edit_student = (
            db.query(Mahasiswa).filter(Mahasiswa.id == int(edit_id)).first()
        )

    return templates.TemplateResponse(
        request=request,
        name="admin/perbaikan.html",
        context={
            "user": admin,
            "items": items,
            "status_filter": status_filter,
            "jumlah": jumlah,
            "prodi_list": db.query(ProgramStudi).order_by(ProgramStudi.nama_prodi.asc()).all(),
            "edit_student": edit_student,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


# ---------- Sesi Chat Bot ----------

@router.get("/chat", response_class=HTMLResponse)
def halaman_chat(request: Request, db: Session = Depends(get_db)):
    """Daftar sesi chatbot + transkrip percakapan (bubble WhatsApp)."""
    admin = require_admin(request, db)
    sessions = (
        db.query(SessionChat)
        .order_by(SessionChat.updated_at.desc())
        .all()
    )
    peta = _peta_mahasiswa(db, [sesi.wa_id for sesi in sessions])

    selected_wa = (request.query_params.get("wa_id") or "").strip()
    selected = next((sesi for sesi in sessions if sesi.wa_id == selected_wa), None)
    if not selected and sessions:
        selected = sessions[0]

    # Pesan terakhir tiap sesi (preview daftar kiri)
    peta_pesan_terakhir: dict[str, PesanChat] = {}
    if sessions:
        id_terakhir = (
            db.query(func.max(PesanChat.id))
            .group_by(PesanChat.wa_id)
            .all()
        )
        id_list = [row[0] for row in id_terakhir if row[0]]
        if id_list:
            for pesan in db.query(PesanChat).filter(PesanChat.id.in_(id_list)).all():
                peta_pesan_terakhir[pesan.wa_id] = pesan

    # Transkrip sesi terpilih (200 pesan terakhir, urut waktu naik)
    transcript: list[PesanChat] = []
    if selected:
        baris = (
            db.query(PesanChat)
            .filter(PesanChat.wa_id == selected.wa_id)
            .order_by(PesanChat.id.desc())
            .limit(200)
            .all()
        )
        transcript = list(reversed(baris))

    return templates.TemplateResponse(
        request=request,
        name="admin/chat.html",
        context={
            "user": admin,
            "sessions": sessions,
            "peta": peta,
            "pesan_terakhir": peta_pesan_terakhir,
            "selected": selected,
            "selected_mahasiswa": peta.get(selected.wa_id) if selected else None,
            "transcript": transcript,
            "state_steps": ["Awal", "Validasi Data Diri", "Pilih Surat", "Selesai"],
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/chat/reset")
def reset_chat(
    request: Request,
    wa_id: str = Form(...),
    db: Session = Depends(get_db),
):
    """Reset state sesi chatbot ke Awal."""
    require_admin(request, db)
    sesi = db.query(SessionChat).filter(SessionChat.wa_id == wa_id).first()
    if sesi:
        sesi.state = "Awal"
        sesi.field_update = None
        db.commit()
    return RedirectResponse(
        url=f"/admin/chat?wa_id={quote_plus(wa_id)}&success=State+sesi+direset+ke+Awal!",
        status_code=status.HTTP_303_SEE_OTHER,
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
    judul_penelitian: Optional[str] = Form(None),
    password: Optional[str] = Form(None),
    next: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Tambah mahasiswa baru. Otomatis buat akun portal (NIM/password admin atau default)."""
    require_admin(request, db)
    nim_bersih = nim.strip()
    if db.query(Mahasiswa).filter(Mahasiswa.nim == nim_bersih).first():
        return RedirectResponse(
            url="/admin/mahasiswa?error=NIM+sudah+terdaftar!",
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
        judul_penelitian=judul_penelitian.strip() if (judul_penelitian and judul_penelitian.strip()) else None,
    ))

    # Auto-buat akun portal Mahasiswa dengan password yang diset admin (default 'mahasiswa123')
    pass_final = password.strip() if (password and password.strip()) else "mahasiswa123"
    akun_lama = db.query(User).filter(User.username == nim_bersih).first()
    if not akun_lama:
        db.add(User(
            username=nim_bersih,
            password=hash_password(pass_final),
            role=UserRole.mahasiswa,
            nim=nim_bersih,
        ))
    else:
        akun_lama.password = hash_password(pass_final)

    # Inisialisasi sesi chatbot
    if jid_wa and not db.query(SessionChat).filter(SessionChat.wa_id == jid_wa).first():
        db.add(SessionChat(wa_id=jid_wa, state="Awal"))

    db.commit()
    tujuan = next if next and next.startswith("/admin/") else "/admin/mahasiswa"
    return RedirectResponse(
        url=f"{tujuan}?success=Data+Mahasiswa+baru+dan+Akun+Portal+berhasil+ditambahkan!",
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
    judul_penelitian: Optional[str] = Form(None),
    password: Optional[str] = Form(None),
    resolve_perbaikan: Optional[bool] = Form(False),
    next: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Edit data mahasiswa & judul penelitian serta reset password akun login."""
    require_admin(request, db)
    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.id == id).first()
    if not mahasiswa:
        return RedirectResponse(
            url="/admin/mahasiswa?error=Mahasiswa+tidak+ditemukan!",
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
    mahasiswa.judul_penelitian = judul_penelitian.strip() if (judul_penelitian and judul_penelitian.strip()) else None

    # Update password akun portal jika diisi
    if password and password.strip():
        user_mhs = db.query(User).filter(
            (User.username == mahasiswa.nim) | (User.nim == mahasiswa.nim)
        ).first()
        if user_mhs:
            user_mhs.password = hash_password(password.strip())
        else:
            db.add(User(
                username=mahasiswa.nim,
                password=hash_password(password.strip()),
                role=UserRole.mahasiswa,
                nim=mahasiswa.nim,
            ))

    if resolve_perbaikan and mahasiswa.wa_id:
        db.query(PermintaanPerbaikan).filter(
            PermintaanPerbaikan.wa_id == mahasiswa.wa_id,
            PermintaanPerbaikan.status == PerbaikanStatus.pending,
        ).update({"status": PerbaikanStatus.selesai})
        db.query(SessionChat).filter(
            SessionChat.wa_id == mahasiswa.wa_id
        ).update({"state": "Awal"})

    db.commit()
    tujuan = next if next and next.startswith("/admin/") else "/admin/mahasiswa"
    return RedirectResponse(
        url=f"{tujuan}?success=Data+mahasiswa+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/perbaikan/resolve")
def selesaikan_perbaikan(
    request: Request,
    wa_id: str = Form(...),
    next: Optional[str] = Form(None),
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
    tujuan = next if next and next.startswith("/admin/") else "/admin/perbaikan"
    return RedirectResponse(
        url=f"{tujuan}?success=Permintaan+perbaikan+telah+diselesaikan!",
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
            "jenis_surat_list": JENIS_SURAT,
            "custom_templates": db.query(SuratTemplate).filter(SuratTemplate.aktif.is_(True)).all(),
            "jumlah_riwayat": db.query(SuratTerbit).count(),
            "issued": request.query_params.get("issued"),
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
    admin = require_admin(request, db)
    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.nim == nim).first()
    if not mahasiswa:
        return RedirectResponse(
            url="/admin/surat?error=Mahasiswa+dengan+NIM+tersebut+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        surat = terbitkan_surat_bawaan(
            db, mahasiswa, jenis_surat, issued_by=admin.id, kanal="Web",
        )
    except ValueError as e:
        return RedirectResponse(
            url=f"/admin/surat?error={quote_plus(str(e))}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=(
            f"/admin/surat?success=Dokumen+Surat+NIM+{mahasiswa.nim}"
            f"+berhasil+diterbitkan!&issued={surat.id}"
        ),
        status_code=status.HTTP_303_SEE_OTHER,
        # NOTE: query params PDF dihapus — sebelumnya bocor URL ke klien lain
    )


# ---------- Surat Custom: Master Template ----------

def _terapkan_form_template(template: SuratTemplate, values: dict, fields: list[dict]) -> None:
    """Salin nilai form ke object ORM template."""
    template.kode = values["kode"]
    template.nama = values["nama"]
    template.kategori = values["kategori"] or None
    template.judul = values["judul"]
    template.kop_baris = parse_kop_baris(values["kop_baris"])
    template.format_nomor = values["format_nomor"] or None
    template.tempat_surat = values["tempat_surat"] or None
    template.pembuka = values["pembuka"] or None
    template.isi_template = values["isi_template"] or None
    template.penutup = values["penutup"] or None
    template.penandatangan_nama = values["penandatangan_nama"] or None
    template.penandatangan_nip = values["penandatangan_nip"] or None
    template.penandatangan_pangkat_gol = values["penandatangan_pangkat_gol"] or None
    template.penandatangan_jabatan = values["penandatangan_jabatan"] or None
    template.penandatangan_atas_nama = values["penandatangan_atas_nama"] or None
    template.tampilkan_tabel_mahasiswa = values["tampilkan_tabel_mahasiswa"]
    template.aktif = values["aktif"]
    template.untuk_mahasiswa = values.get("untuk_mahasiswa", False)
    template.bisa_via_bot = values.get("bisa_via_bot", False)
    template.tabel_mahasiswa_field = values.get("tabel_field") or None
    template.penandatangan_list = values.get("penandatangan") or None
    if values.get("penandatangan"):
        p0 = values["penandatangan"][0]
        template.penandatangan_nama = p0.get("nama") or template.penandatangan_nama
        template.penandatangan_nip = p0.get("nip") or template.penandatangan_nip
        template.penandatangan_pangkat_gol = p0.get("pangkat_gol") or template.penandatangan_pangkat_gol
        template.penandatangan_jabatan = p0.get("jabatan") or template.penandatangan_jabatan
        template.penandatangan_atas_nama = p0.get("atas_nama") or template.penandatangan_atas_nama
        if p0.get("ttd_path"):
            template.tanda_tangan_path = p0.get("ttd_path")
    template.custom_fields = fields


def _values_form_template(
    kode: str, nama: str, kategori: str, judul: str, kop_baris: str,
    format_nomor: str, tempat_surat: str, pembuka: str, isi_template: str,
    penutup: str, penandatangan_nama: str, penandatangan_nip: str,
    penandatangan_pangkat_gol: str, penandatangan_jabatan: str,
    penandatangan_atas_nama: str, tampilkan_tabel_mahasiswa: bool,
    aktif: bool, untuk_mahasiswa: bool = False, bisa_via_bot: bool = False,
) -> dict:
    return {
        "kode": (kode or "").strip().upper(),
        "nama": (nama or "").strip(),
        "kategori": (kategori or "").strip(),
        "judul": (judul or "").strip(),
        "kop_baris": kop_baris or "",
        "format_nomor": (format_nomor or "").strip(),
        "tempat_surat": (tempat_surat or "").strip(),
        "pembuka": pembuka or "",
        "isi_template": isi_template or "",
        "penutup": penutup or "",
        "penandatangan_nama": (penandatangan_nama or "").strip(),
        "penandatangan_nip": (penandatangan_nip or "").strip(),
        "penandatangan_pangkat_gol": (penandatangan_pangkat_gol or "").strip(),
        "penandatangan_jabatan": (penandatangan_jabatan or "").strip(),
        "penandatangan_atas_nama": (penandatangan_atas_nama or "").strip(),
        "tampilkan_tabel_mahasiswa": tampilkan_tabel_mahasiswa,
        "aktif": aktif,
        "untuk_mahasiswa": untuk_mahasiswa,
        "bisa_via_bot": bisa_via_bot,
    }


def _parse_penandatangan(namas, nips, pangkats, jabatans, atas_namas, ttd_paths):
    """Rakit list penandatangan dari input array td_nama[] dst. Abaikan baris tanpa nama."""
    hasil = []
    if not namas:
        return hasil
    for i, nama in enumerate(namas):
        nama = (nama or "").strip()
        if not nama:
            continue
        ambil = (lambda arr, idx: (arr[idx].strip() if arr and idx < len(arr) else ""))
        hasil.append({
            "nama": nama,
            "nip": ambil(nips, i),
            "pangkat_gol": ambil(pangkats, i),
            "jabatan": ambil(jabatans, i),
            "atas_nama": ambil(atas_namas, i),
            "ttd_path": ambil(ttd_paths, i),
        })
    return hasil


def _validasi_values_template(values: dict) -> str:
    if not values["nama"] or not values["judul"]:
        return "Nama template dan judul surat wajib diisi."
    if not values["kode"]:
        return "Kode template wajib diisi."
    if not re.fullmatch(r"[A-Z0-9_]+", values["kode"]):
        return "Kode template hanya boleh huruf, angka, dan underscore (contoh: BEBAS_AKADEMIK)."
    return ""


@router.get("/surat/template", response_class=HTMLResponse)
def halaman_template_surat(request: Request, db: Session = Depends(get_db)):
    """Daftar master template surat custom."""
    admin = require_admin(request, db)
    daftar = (
        db.query(SuratTemplate)
        .order_by(SuratTemplate.aktif.desc(), SuratTemplate.nama.asc())
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="admin/surat_template_list.html",
        context={
            "user": admin,
            "templates": daftar,
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.get("/surat/template/new", response_class=HTMLResponse)
def form_template_baru(request: Request, db: Session = Depends(get_db)):
    """Form buat template baru (bisa clone dari ?clone=<id>)."""
    admin = require_admin(request, db)
    clone_id = request.query_params.get("clone")
    sumber = None
    if clone_id and clone_id.isdigit():
        sumber = db.query(SuratTemplate).filter(SuratTemplate.id == int(clone_id)).first()

    values = _nilai_template(sumber)
    if sumber:
        values["kode"] = ""
        values["nama"] = f"{values['nama']} (copy)"
    return _render_form_template(request, admin, values, _custom_fields_dari(sumber), db=db)


def _custom_fields_dari(template: Optional[SuratTemplate]) -> list[dict]:
    if not template or not template.custom_fields:
        return []
    return [dict(f) for f in template.custom_fields if isinstance(f, dict)]


@router.post("/surat/template/new")
def simpan_template_baru(
    request: Request,
    kode: str = Form(""),
    nama: str = Form(""),
    kategori: str = Form(""),
    judul: str = Form(""),
    kop_baris: str = Form(""),
    format_nomor: str = Form(""),
    tempat_surat: str = Form(""),
    pembuka: str = Form(""),
    isi_template: str = Form(""),
    penutup: str = Form(""),
    penandatangan_nama: str = Form(""),
    penandatangan_nip: str = Form(""),
    penandatangan_pangkat_gol: str = Form(""),
    penandatangan_jabatan: str = Form(""),
    penandatangan_atas_nama: str = Form(""),
    tampilkan_tabel_mahasiswa: Optional[str] = Form(None),
    aktif: Optional[str] = Form(None),
    untuk_mahasiswa: Optional[str] = Form(None),
    bisa_via_bot: Optional[str] = Form(None),
    tabel_field: Optional[List[str]] = Form(None),
    td_nama: Optional[List[str]] = Form(None),
    td_nip: Optional[List[str]] = Form(None),
    td_pangkat: Optional[List[str]] = Form(None),
    td_jabatan: Optional[List[str]] = Form(None),
    td_atas_nama: Optional[List[str]] = Form(None),
    field_key: Optional[List[str]] = Form(None),
    field_label: Optional[List[str]] = Form(None),
    field_tipe: Optional[List[str]] = Form(None),
    field_wajib: Optional[List[str]] = Form(None),
    db: Session = Depends(get_db),
):
    """Simpan template surat custom baru."""
    admin = require_admin(request, db)
    values = _values_form_template(
        kode, nama, kategori, judul, kop_baris, format_nomor, tempat_surat,
        pembuka, isi_template, penutup, penandatangan_nama, penandatangan_nip,
        penandatangan_pangkat_gol, penandatangan_jabatan,
        penandatangan_atas_nama, bool(tampilkan_tabel_mahasiswa), bool(aktif),
        bool(untuk_mahasiswa), bool(bisa_via_bot),
    )
    values["tabel_field"] = [f for f in (tabel_field or []) if f]
    values["penandatangan"] = _parse_penandatangan(td_nama, td_nip, td_pangkat, td_jabatan, td_atas_nama, None)
    fields, error = _parse_custom_fields(field_key, field_label, field_tipe, field_wajib)
    if not error:
        error = _validasi_values_template(values)
    if not error and db.query(SuratTemplate).filter(SuratTemplate.kode == values["kode"]).first():
        error = f"Kode template '{values['kode']}' sudah dipakai."
    if error:
        return _render_form_template(request, admin, values, fields, error=error, db=db)

    template = SuratTemplate()
    _terapkan_form_template(template, values, fields)
    db.add(template)
    db.commit()
    return RedirectResponse(
        url="/admin/surat/template?success=Template+surat+berhasil+dibuat!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/surat/template/{template_id}/edit", response_class=HTMLResponse)
def form_edit_template(request: Request, template_id: int, db: Session = Depends(get_db)):
    """Form edit template surat custom."""
    admin = require_admin(request, db)
    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if not template:
        return RedirectResponse(
            url="/admin/surat/template?error=Template+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return _render_form_template(
        request, admin, _nilai_template(template),
        _custom_fields_dari(template), template_id=template.id, db=db,
    )


@router.post("/surat/template/{template_id}/edit")
def update_template(
    request: Request,
    template_id: int,
    kode: str = Form(""),
    nama: str = Form(""),
    kategori: str = Form(""),
    judul: str = Form(""),
    kop_baris: str = Form(""),
    format_nomor: str = Form(""),
    tempat_surat: str = Form(""),
    pembuka: str = Form(""),
    isi_template: str = Form(""),
    penutup: str = Form(""),
    penandatangan_nama: str = Form(""),
    penandatangan_nip: str = Form(""),
    penandatangan_pangkat_gol: str = Form(""),
    penandatangan_jabatan: str = Form(""),
    penandatangan_atas_nama: str = Form(""),
    tampilkan_tabel_mahasiswa: Optional[str] = Form(None),
    aktif: Optional[str] = Form(None),
    untuk_mahasiswa: Optional[str] = Form(None),
    bisa_via_bot: Optional[str] = Form(None),
    tabel_field: Optional[List[str]] = Form(None),
    td_nama: Optional[List[str]] = Form(None),
    td_nip: Optional[List[str]] = Form(None),
    td_pangkat: Optional[List[str]] = Form(None),
    td_jabatan: Optional[List[str]] = Form(None),
    td_atas_nama: Optional[List[str]] = Form(None),
    td_ttd_path: Optional[List[str]] = Form(None),
    field_key: Optional[List[str]] = Form(None),
    field_label: Optional[List[str]] = Form(None),
    field_tipe: Optional[List[str]] = Form(None),
    field_wajib: Optional[List[str]] = Form(None),
    db: Session = Depends(get_db),
):
    """Update template surat custom. Flag akses (untuk_mahasiswa/bisa_via_bot)
    ikut dikirim form — tanpa ini setiap Simpan me-reset flag ke False."""
    admin = require_admin(request, db)
    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if not template:
        return RedirectResponse(
            url="/admin/surat/template?error=Template+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    values = _values_form_template(
        kode, nama, kategori, judul, kop_baris, format_nomor, tempat_surat,
        pembuka, isi_template, penutup, penandatangan_nama, penandatangan_nip,
        penandatangan_pangkat_gol, penandatangan_jabatan,
        penandatangan_atas_nama, bool(tampilkan_tabel_mahasiswa), bool(aktif),
        bool(untuk_mahasiswa), bool(bisa_via_bot),
    )
    values["tabel_field"] = [f for f in (tabel_field or []) if f]
    values["penandatangan"] = _parse_penandatangan(td_nama, td_nip, td_pangkat, td_jabatan, td_atas_nama, td_ttd_path)
    fields, error = _parse_custom_fields(field_key, field_label, field_tipe, field_wajib)
    if not error:
        error = _validasi_values_template(values)
    if not error:
        bentrok = db.query(SuratTemplate).filter(
            SuratTemplate.kode == values["kode"],
            SuratTemplate.id != template.id,
        ).first()
        if bentrok:
            error = f"Kode template '{values['kode']}' sudah dipakai."
    if error:
        return _render_form_template(
            request, admin, values, fields, template_id=template.id, error=error, db=db,
        )

    _terapkan_form_template(template, values, fields)
    db.commit()
    return RedirectResponse(
        url="/admin/surat/template?success=Template+surat+berhasil+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _simpan_upload_gambar(file_bytes: bytes, nama_file: str, prefix: str) -> str:
    """Simpan upload gambar via app.branding (raise ValueError bila tak valid)."""
    from app.branding import simpan_gambar

    return simpan_gambar(file_bytes, nama_file, prefix)


@router.get("/surat/template/{template_id}/ttd")
def pratinjau_tanda_tangan(request: Request, template_id: int, db: Session = Depends(get_db)):
    """Sajikan gambar tanda tangan template untuk pratinjau admin (dukung ?idx=N)."""
    require_admin(request, db)
    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if not template:
        return Response(status_code=404)
    idx_raw = request.query_params.get("idx")
    path = None
    if idx_raw is not None and idx_raw.isdigit():
        idx = int(idx_raw)
        daftar = [d for d in (template.penandatangan_list or []) if isinstance(d, dict)]
        if idx < len(daftar):
            path = daftar[idx].get("ttd_path")
    if not path:
        path = template.tanda_tangan_path
    if not path or not os.path.exists(path):
        return Response(status_code=404)
    return FileResponse(path)


@router.post("/surat/template/{template_id}/upload-ttd")
async def upload_tanda_tangan(
    request: Request,
    template_id: int,
    db: Session = Depends(get_db),
):
    """Unggah gambar tanda tangan penandatangan ke-?idx= (PNG/JPG, maks 2 MB).

    idx = nomor baris penandatangan di form; tanpa idx dianggap penandatangan
    pertama (kompatibilitas)."""
    require_admin(request, db)
    form = await request.form()
    file = form.get("file")
    idx_raw = (form.get("idx") or "0").strip()
    idx = int(idx_raw) if idx_raw.isdigit() else 0

    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if not template or file is None or not hasattr(file, "file"):
        return RedirectResponse(
            url="/admin/surat/template?error=Template+atau+file+tidak+valid!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        path = _simpan_upload_gambar(file.file.read(), file.filename or "ttd.png", f"ttd_{template_id}_{idx}.")
    except ValueError as e:
        return RedirectResponse(
            url=f"/admin/surat/template/{template_id}/edit?error={quote_plus(str(e))}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    daftar = [d for d in (template.penandatangan_list or []) if isinstance(d, dict)]
    while len(daftar) <= idx:
        daftar.append({"nama": "", "nip": "", "pangkat_gol": "", "jabatan": "", "atas_nama": "", "ttd_path": ""})
    daftar[idx]["ttd_path"] = path
    template.penandatangan_list = daftar
    if idx == 0 and not template.tanda_tangan_path:
        template.tanda_tangan_path = path  # kompatibilitas: ttd utama
    db.commit()
    return RedirectResponse(
        url=f"/admin/surat/template/{template_id}/edit?success=Gambar+tanda+tangan+tersimpan!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/surat/template/{template_id}/hapus-ttd")
async def hapus_tanda_tangan(
    request: Request,
    template_id: int,
    db: Session = Depends(get_db),
):
    """Hapus gambar tanda tangan penandatangan ke-?idx=."""
    require_admin(request, db)
    form = await request.form()
    idx_raw = (form.get("idx") or "0").strip()
    idx = int(idx_raw) if idx_raw.isdigit() else 0

    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if template:
        daftar = [d for d in (template.penandatangan_list or []) if isinstance(d, dict)]
        if idx < len(daftar):
            path = daftar[idx].get("ttd_path")
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
            daftar[idx]["ttd_path"] = ""
            template.penandatangan_list = daftar
        if template.tanda_tangan_path and not os.path.exists(template.tanda_tangan_path):
            template.tanda_tangan_path = None
        db.commit()
    return RedirectResponse(
        url=f"/admin/surat/template/{template_id}/edit?success=Gambar+tanda+tangan+dihapus!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/branding/logo")
def unggah_logo_kampus(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Unggah logo kampus global untuk kop surat (PNG/JPG, maks 2 MB)."""
    require_admin(request, db)
    try:
        _simpan_upload_gambar(file.file.read(), file.filename or "logo.png", "logo_kampus.")
    except ValueError as e:
        return RedirectResponse(
            url=f"/admin/surat/template?error={quote_plus(str(e))}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/admin/surat/template?success=Logo+kampus+tersimpan!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/branding/logo")
def pratinjau_logo_kampus(request: Request, db: Session = Depends(get_db)):
    """Sajikan file logo untuk pratinjau di panel admin (butuh login admin)."""
    require_admin(request, db)
    path = branding.path_logo()
    if not path or not os.path.exists(path):
        return Response(status_code=404)
    return FileResponse(path)


@router.post("/branding/logo/hapus")
def hapus_logo_kampus(request: Request, db: Session = Depends(get_db)):
    """Hapus logo kampus global."""
    require_admin(request, db)
    branding.hapus_logo()
    return RedirectResponse(
        url="/admin/surat/template?success=Logo+kampus+dihapus!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/surat/template/{template_id}/toggle")
def toggle_template(
    request: Request,
    template_id: int,
    db: Session = Depends(get_db),
):
    """Aktifkan / nonaktifkan template (soft delete, riwayat tetap aman)."""
    require_admin(request, db)
    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if template:
        template.aktif = not template.aktif
        db.commit()
    return RedirectResponse(
        url="/admin/surat/template?success=Status+template+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# ---------- Surat Custom: Penerbitan ----------

@router.get("/surat/custom", response_class=HTMLResponse)
def halaman_surat_custom(request: Request, db: Session = Depends(get_db)):
    """Form terbitkan surat custom: pilih template + mahasiswa + custom field."""
    admin = require_admin(request, db)
    daftar_template = (
        db.query(SuratTemplate)
        .filter(SuratTemplate.aktif.is_(True))
        .order_by(SuratTemplate.nama.asc())
        .all()
    )

    template_id = request.query_params.get("template_id")
    template_terpilih = None
    if template_id and template_id.isdigit():
        template_terpilih = next(
            (t for t in daftar_template if t.id == int(template_id)), None
        )
    if not template_terpilih and daftar_template:
        template_terpilih = daftar_template[0]

    nim = (request.query_params.get("nim") or "").strip()
    mahasiswa_terpilih = (
        db.query(Mahasiswa).filter(Mahasiswa.nim == nim).first() if nim else None
    )

    nomor_default = (
        nomor_surat_otomatis(db, template_terpilih) if template_terpilih else ""
    )

    return templates.TemplateResponse(
        request=request,
        name="admin/surat_custom_form.html",
        context={
            "user": admin,
            "templates": daftar_template,
            "template_terpilih": template_terpilih,
            "students": db.query(Mahasiswa).all(),
            "mahasiswa_terpilih": mahasiswa_terpilih,
            "nomor_default": nomor_default,
            "tanggal_hari_ini": date.today().isoformat(),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/surat/custom/generate")
async def generate_surat_custom(
    request: Request,
    template_id: int = Form(...),
    mahasiswa_id: int = Form(...),
    nomor_surat: str = Form(""),
    tanggal_surat: str = Form(""),
    db: Session = Depends(get_db),
):
    """Generate PDF surat custom, simpan ke riwayat, lalu redirect ke riwayat."""
    admin = require_admin(request, db)

    template = db.query(SuratTemplate).filter(SuratTemplate.id == template_id).first()
    if not template or not template.aktif:
        return RedirectResponse(
            url="/admin/surat/custom?error=Template+tidak+ditemukan+atau+tidak+aktif!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.id == mahasiswa_id).first()
    if not mahasiswa:
        return RedirectResponse(
            url="/admin/surat/custom?error=Mahasiswa+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    form = await request.form()
    custom_values: dict[str, str] = {}
    for field in (template.custom_fields or []):
        if not isinstance(field, dict):
            continue
        key = str(field.get("key") or "").strip()
        if not key:
            continue
        nilai = str(form.get(f"cf_{key}", "") or "").strip()
        if field.get("wajib") and not nilai:
            return RedirectResponse(
                url=(
                    f"/admin/surat/custom?template_id={template.id}"
                    f"&nim={mahasiswa.nim}&error="
                    + quote_plus(f"Field '{field.get('label', key)}' wajib diisi.")
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        custom_values[key] = nilai

    tanggal = date.today()
    if tanggal_surat:
        try:
            tanggal = datetime.strptime(tanggal_surat, "%Y-%m-%d").date()
        except ValueError:
            return RedirectResponse(
                url=(
                    f"/admin/surat/custom?template_id={template.id}"
                    f"&nim={mahasiswa.nim}&error=Format+tanggal+surat+tidak+valid!"
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    nomor_final = (nomor_surat or "").strip() or nomor_surat_otomatis(db, template)
    data_mahasiswa = _data_mahasiswa_lengkap(mahasiswa)

    nama_file, path_file = generate_custom_pdf(
        template, data_mahasiswa, custom_values, nomor_final, tanggal,
    )

    surat = SuratTerbit(
        template_id=template.id,
        mahasiswa_id=mahasiswa.id,
        template_kode=template.kode,
        judul=template.judul,
        nomor_surat=nomor_final,
        data_json={
            "mahasiswa": data_mahasiswa,
            "custom_fields": custom_values,
            "template": {"kode": template.kode, "nama": template.nama, "judul": template.judul},
            "nomor_surat": nomor_final,
            "tanggal_surat": tanggal.isoformat(),
            "tempat_surat": template.tempat_surat or "",
            "kanal": "Web",
        },
        file_name=nama_file,
        file_path=path_file,
        issued_by=admin.id,
        status=SuratStatus.issued,
    )
    db.add(surat)
    db.commit()
    db.refresh(surat)

    return RedirectResponse(
        url=f"/admin/surat/riwayat?success=Surat+berhasil+diterbitkan!&issued={surat.id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# ---------- Surat Custom: Riwayat & Download ----------

def _query_riwayat(
    db: Session,
    q: str = "",
    status_filter: str = "semua",
    kanal_filter: str = "semua",
) -> list[SuratTerbit]:
    """Ambil riwayat surat dengan filter pencarian, status, dan kanal."""
    query = db.query(SuratTerbit)
    if q:
        pola = f"%{q}%"
        query = query.outerjoin(
            Mahasiswa, SuratTerbit.mahasiswa_id == Mahasiswa.id
        ).filter(
            or_(
                SuratTerbit.nomor_surat.ilike(pola),
                SuratTerbit.judul.ilike(pola),
                SuratTerbit.template_kode.ilike(pola),
                Mahasiswa.nama.ilike(pola),
                Mahasiswa.nim.ilike(pola),
            )
        )
    if status_filter == "issued":
        query = query.filter(SuratTerbit.status == SuratStatus.issued)
    elif status_filter == "revoked":
        query = query.filter(SuratTerbit.status == SuratStatus.revoked)

    rows = (
        query.order_by(SuratTerbit.created_at.desc(), SuratTerbit.id.desc())
        .limit(500)
        .all()
    )
    if kanal_filter in ("Web", "WhatsApp"):
        rows = [
            surat
            for surat in rows
            if ((surat.data_json or {}).get("kanal") or "Web") == kanal_filter
        ]
    return rows


@router.get("/surat/riwayat", response_class=HTMLResponse)
def halaman_riwayat_surat(request: Request, db: Session = Depends(get_db)):
    """Riwayat penerbitan surat + filter + tombol download/revoke/export."""
    admin = require_admin(request, db)
    q = (request.query_params.get("q") or "").strip()
    status_filter = (request.query_params.get("status") or "semua").lower()
    if status_filter not in ("issued", "revoked"):
        status_filter = "semua"
    kanal_filter = (request.query_params.get("kanal") or "semua")
    if kanal_filter not in ("Web", "WhatsApp"):
        kanal_filter = "semua"

    return templates.TemplateResponse(
        request=request,
        name="admin/surat_riwayat.html",
        context={
            "user": admin,
            "riwayat": _query_riwayat(db, q, status_filter, kanal_filter),
            "q": q,
            "status_filter": status_filter,
            "kanal_filter": kanal_filter,
            "issued_id": request.query_params.get("issued"),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@router.get("/surat/riwayat/export")
def ekspor_riwayat_surat(request: Request, db: Session = Depends(get_db)):
    """Ekspor riwayat surat (mengikuti filter aktif) sebagai CSV."""
    require_admin(request, db)
    q = (request.query_params.get("q") or "").strip()
    status_filter = (request.query_params.get("status") or "semua").lower()
    if status_filter not in ("issued", "revoked"):
        status_filter = "semua"
    kanal_filter = (request.query_params.get("kanal") or "semua")
    if kanal_filter not in ("Web", "WhatsApp"):
        kanal_filter = "semua"

    buffer = io.StringIO()
    penulis = csv.writer(buffer, delimiter=";")
    penulis.writerow([
        "Nomor Surat", "Jenis Surat", "Kode Template", "Mahasiswa",
        "NIM", "Tanggal", "Kanal", "Status", "File PDF",
    ])
    for surat in _query_riwayat(db, q, status_filter, kanal_filter):
        data = surat.data_json or {}
        mahasiswa = data.get("mahasiswa") or {}
        nama = surat.mahasiswa.nama if surat.mahasiswa else (mahasiswa.get("nama") or "")
        nim = surat.mahasiswa.nim if surat.mahasiswa else (mahasiswa.get("nim") or "")
        penulis.writerow([
            surat.nomor_surat,
            surat.judul,
            surat.template_kode,
            nama,
            nim,
            surat.created_at.strftime("%Y-%m-%d %H:%M") if surat.created_at else "",
            data.get("kanal") or "Web",
            surat.status.value,
            surat.file_name,
        ])

    konten = "\ufeff" + buffer.getvalue()
    return Response(
        content=konten,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f"attachment; filename=riwayat_surat_{date.today().isoformat()}.csv"
            )
        },
    )


@router.get("/surat/download/{surat_id}")
def download_surat_custom(
    request: Request,
    surat_id: int,
    db: Session = Depends(get_db),
):
    """Download PDF surat custom (hanya admin yang login)."""
    require_admin(request, db)
    surat = db.query(SuratTerbit).filter(SuratTerbit.id == surat_id).first()
    if not surat:
        return RedirectResponse(
            url="/admin/surat/riwayat?error=Data+surat+tidak+ditemukan!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if not surat.file_path or not os.path.exists(surat.file_path):
        return RedirectResponse(
            url="/admin/surat/riwayat?error=File+PDF+tidak+ditemukan+di+server!",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return FileResponse(
        surat.file_path,
        media_type="application/pdf",
        filename=surat.file_name,
    )


@router.post("/surat/riwayat/{surat_id}/status")
def ubah_status_surat(
    request: Request,
    surat_id: int,
    status_baru: str = Form(...),
    db: Session = Depends(get_db),
):
    """Tandai surat sebagai issued / revoked (pembatalan)."""
    require_admin(request, db)
    surat = db.query(SuratTerbit).filter(SuratTerbit.id == surat_id).first()
    if surat:
        surat.status = (
            SuratStatus.revoked if status_baru == "revoked" else SuratStatus.issued
        )
        db.commit()
    return RedirectResponse(
        url="/admin/surat/riwayat?success=Status+surat+diperbarui!",
        status_code=status.HTTP_303_SEE_OTHER,
    )