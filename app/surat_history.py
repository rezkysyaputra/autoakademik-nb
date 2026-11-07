"""Helper pencatatan surat bawaan (jenis 1–4) ke tabel `surat_terbit`.

Tabel `surat_terbit` awalnya dipakai untuk surat custom. Supaya riwayat surat
di dashboard admin & mahasiswa juga mencakup surat bawaan, penerbitan surat
bawaan ikut dicatat di sini dengan `template_id = None`.
"""

import os
from datetime import date

from sqlalchemy import func

from app.models import SuratTerbit, SuratStatus
from app.surat_catalog import JENIS_SURAT_MAP


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BULAN_ROMAWI = [
    "I", "II", "III", "IV", "V", "VI",
    "VII", "VIII", "IX", "X", "XI", "XII",
]


def path_absolut_dari_url(url_relatif: str) -> str:
    """Ubah `/static/surat/file.pdf` menjadi path absolut di disk."""
    relative = (url_relatif or "").lstrip("/").replace("/", os.sep)
    return os.path.join(BASE_DIR, "app", relative)


def nomor_surat_bawaan(db, kode_jenis: str) -> str:
    """Nomor urut per jenis surat per tahun, mis. `001/SKAK/XI/2026`."""
    meta = JENIS_SURAT_MAP.get(str(kode_jenis), JENIS_SURAT_MAP["1"])
    hari_ini = date.today()
    jumlah = (
        db.query(SuratTerbit)
        .filter(
            SuratTerbit.template_kode == meta["singkat"],
            func.year(SuratTerbit.created_at) == hari_ini.year,
        )
        .count()
    )
    return f"{jumlah + 1:03d}/{meta['singkat']}/{BULAN_ROMAWI[hari_ini.month - 1]}/{hari_ini.year}"


def catat_surat_bawaan(
    db,
    mahasiswa,
    kode_jenis: str,
    url_relatif: str,
    nama_file: str,
    issued_by: int | None = None,
    kanal: str = "Web",
) -> SuratTerbit:
    """Tambahkan record riwayat surat bawaan ke session (belum commit)."""
    meta = JENIS_SURAT_MAP.get(str(kode_jenis), JENIS_SURAT_MAP["1"])
    data_mahasiswa = {
        "nim": getattr(mahasiswa, "nim", ""),
        "nama": getattr(mahasiswa, "nama", ""),
        "prodi": (
            mahasiswa.program_studi.nama_prodi
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "fakultas": (
            mahasiswa.program_studi.fakultas
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
    }

    surat = SuratTerbit(
        template_id=None,
        mahasiswa_id=getattr(mahasiswa, "id", None),
        template_kode=meta["singkat"],
        judul=meta["judul"],
        nomor_surat=nomor_surat_bawaan(db, kode_jenis),
        data_json={
            "jenis_surat": str(kode_jenis),
            "kanal": kanal,
            "mahasiswa": data_mahasiswa,
            "file_url": url_relatif,
        },
        file_name=nama_file,
        file_path=path_absolut_dari_url(url_relatif),
        issued_by=issued_by,
        status=SuratStatus.issued,
    )
    db.add(surat)
    return surat


def catat_surat_template(
    db,
    mahasiswa,
    template,
    nomor_surat: str,
    nama_file: str,
    path_file: str,
    issued_by: int | None = None,
    kanal: str = "Web",
    jenis_bawaan: str | None = None,
) -> SuratTerbit:
    """Tambahkan record riwayat surat berbasis master template (belum commit)."""
    data_mahasiswa = {
        "nim": getattr(mahasiswa, "nim", ""),
        "nama": getattr(mahasiswa, "nama", ""),
        "prodi": (
            mahasiswa.program_studi.nama_prodi
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "fakultas": (
            mahasiswa.program_studi.fakultas
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
    }

    surat = SuratTerbit(
        template_id=getattr(template, "id", None),
        mahasiswa_id=getattr(mahasiswa, "id", None),
        template_kode=getattr(template, "kode", "SURAT"),
        judul=getattr(template, "judul", "") or getattr(template, "nama", "Surat"),
        nomor_surat=nomor_surat,
        data_json={
            "jenis_surat": str(jenis_bawaan) if jenis_bawaan else None,
            "kanal": kanal,
            "mahasiswa": data_mahasiswa,
            "file_url": "",  # file privat → unduh lewat route ber-auth
        },
        file_name=nama_file,
        file_path=path_file,
        issued_by=issued_by,
        status=SuratStatus.issued,
    )
    db.add(surat)
    return surat


def terbitkan_surat_bawaan(
    db,
    mahasiswa,
    kode_jenis: str,
    issued_by: int | None = None,
    kanal: str = "Web",
) -> SuratTerbit:
    """Terbitkan surat bawaan (jenis 1-4) dari master template-nya.

    Semua kanal (web mahasiswa, web admin, bot WhatsApp) memakai fungsi ini
    supaya PDF selalu konsisten dengan Master Template: kop, nomor otomatis,
    penandatangan, logo kampus, dan gambar tanda tangan.

    Kalau template dengan kode singkat jenis (SKAK/SIP/SKM/SAP) belum ada /
    tidak aktif, fallback ke generator bawaan lama."""
    from app.models import SuratTemplate
    from app.pdf_generator import generate_surat_pdf
    from app.surat_service import generate_custom_pdf, nomor_surat_otomatis

    kode_jenis = str(kode_jenis or "1")
    meta = JENIS_SURAT_MAP.get(kode_jenis, JENIS_SURAT_MAP["1"])

    data_mahasiswa = {
        "nim": getattr(mahasiswa, "nim", ""),
        "nama": getattr(mahasiswa, "nama", ""),
        "prodi": (
            mahasiswa.program_studi.nama_prodi
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "fakultas": (
            mahasiswa.program_studi.fakultas
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "semester": str(getattr(mahasiswa, "semester", "") or ""),
        "tempat_lahir": getattr(mahasiswa, "tempat_lahir", "") or "",
        "tanggal_lahir": getattr(mahasiswa, "tanggal_lahir", "") or "",
        "alamat": getattr(mahasiswa, "alamat", "") or "",
    }

    template = (
        db.query(SuratTemplate)
        .filter(
            SuratTemplate.kode == meta["singkat"],
            SuratTemplate.aktif.is_(True),
        )
        .first()
    )

    if template is None:
        # Fallback: generator bawaan (tanpa logo/tanda tangan template)
        url_relatif, nama_file = generate_surat_pdf(data_mahasiswa, jenis_surat=kode_jenis)
        surat = catat_surat_bawaan(
            db, mahasiswa, kode_jenis, url_relatif, nama_file,
            issued_by=issued_by, kanal=kanal,
        )
        db.commit()
        db.refresh(surat)
        return surat

    nomor = nomor_surat_otomatis(db, template)
    nama_file, path_file = generate_custom_pdf(
        template, data_mahasiswa, custom_fields={}, nomor_surat=nomor,
        tanggal_surat=None,
    )
    surat = catat_surat_template(
        db, mahasiswa, template, nomor, nama_file, path_file,
        issued_by=issued_by, kanal=kanal, jenis_bawaan=kode_jenis,
    )
    db.commit()
    db.refresh(surat)
    return surat
