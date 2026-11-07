"""Service pembuatan surat custom dari master template.

Fitur:
- Render placeholder {{...}} dengan escaping aman (anti markup injection).
- Format tanggal Indonesia.
- Builder PDF ReportLab: kop per template, judul/nomor, pembuka,
  tabel identitas mahasiswa, isi bebas, penutup, dan blok tanda tangan.
- Penomoran otomatis per template (bisa dioverride admin).

PENTING: file PDF custom disimpan di `storage/surat_custom/` (bukan folder
static) supaya hanya bisa diunduh lewat route admin yang terproteksi login.
"""

import html
import os
import re
import uuid
from datetime import date, datetime
from typing import Any, Mapping, Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app import branding


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORAGE_DIR = os.path.join(BASE_DIR, "storage", "surat_custom")
os.makedirs(STORAGE_DIR, exist_ok=True)

PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")

BULAN_INDONESIA = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]

FORMAT_NOMOR_DEFAULT = "B/{seq}/{kode}/UN.AUTO/{tahun}"

BULAN_ROMAWI = [
    "I", "II", "III", "IV", "V", "VI",
    "VII", "VIII", "IX", "X", "XI", "XII",
]

# Semua teks surat hitam penuh sesuai ketentuan dokumen resmi.
WARNA_HITAM = colors.black


# ---------- Helper umum ----------

def _ambil(obj: Any, key: str, default: Any = None) -> Any:
    """Ambil nilai dari dict atau object (ORM/SimpleNamespace)."""
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def format_tanggal_indonesia(nilai: Any) -> str:
    """Format date/datetime/string menjadi '30 September 2026'.

    String yang tidak bisa diparse dikembalikan apa adanya supaya admin
    tetap bisa menulis tanggal bebas.
    """
    if nilai is None or nilai == "":
        return ""
    if isinstance(nilai, datetime):
        return f"{nilai.day} {BULAN_INDONESIA[nilai.month - 1]} {nilai.year}"
    if isinstance(nilai, date):
        return f"{nilai.day} {BULAN_INDONESIA[nilai.month - 1]} {nilai.year}"

    teks = str(nilai).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            d = datetime.strptime(teks, fmt)
            return f"{d.day} {BULAN_INDONESIA[d.month - 1]} {d.year}"
        except ValueError:
            continue
    return teks


def escape_teks(nilai: Any) -> str:
    """Escape karakter XML agar aman dipakai di Paragraph ReportLab."""
    if nilai is None:
        return ""
    return html.escape(str(nilai), quote=False)


def render_placeholder(teks: Optional[str], konteks: Mapping[str, Any]) -> str:
    """Ganti {{key}} dengan nilai dari `konteks` (di-escape + newline jadi <br/>).

    Teks template di-escape lebih dulu, jadi admin tidak bisa menyisipkan
    markup berbahaya yang merusak PDF. Placeholder yang tidak dikenal
    diganti string kosong.
    """
    if not teks:
        return ""

    aman = escape_teks(teks).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>")

    def _ganti(match: re.Match) -> str:
        nilai = konteks.get(match.group(1), "")
        return escape_teks(nilai).replace("\n", "<br/>")

    return PLACEHOLDER_RE.sub(_ganti, aman)


def parse_kop_baris(teks: Optional[str]) -> list[str]:
    """Ubah textarea kop (satu baris = satu baris kop) menjadi list bersih."""
    if not teks:
        return []
    return [baris.strip() for baris in teks.replace("\r\n", "\n").split("\n") if baris.strip()]


def _sanitize_bagian(nilai: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(nilai or "surat")).strip("-").lower() or "surat"


# ---------- Konteks placeholder ----------

def build_context(
    data_mahasiswa: Mapping[str, Any],
    template: Any,
    nomor_surat: str,
    tanggal_surat: Any,
    custom_fields: Optional[Mapping[str, Any]] = None,
) -> dict[str, str]:
    """Bangun kamus placeholder dari data mahasiswa + template + custom field."""
    custom_fields = custom_fields or {}

    tempat_lahir = str(_ambil(data_mahasiswa, "tempat_lahir", "") or "")
    tanggal_lahir_raw = _ambil(data_mahasiswa, "tanggal_lahir", "")
    tanggal_lahir = format_tanggal_indonesia(tanggal_lahir_raw)
    tempat_tanggal_lahir = ", ".join(
        bagian for bagian in (tempat_lahir, tanggal_lahir) if bagian
    )

    konteks = {
        "nama": str(_ambil(data_mahasiswa, "nama", "") or ""),
        "nim": str(_ambil(data_mahasiswa, "nim", "") or ""),
        "prodi": str(_ambil(data_mahasiswa, "prodi", "") or ""),
        "fakultas": str(_ambil(data_mahasiswa, "fakultas", "") or ""),
        "semester": str(_ambil(data_mahasiswa, "semester", "") or ""),
        "tempat_lahir": tempat_lahir,
        "tanggal_lahir": tanggal_lahir,
        "tempat_tanggal_lahir": tempat_tanggal_lahir,
        "alamat": str(_ambil(data_mahasiswa, "alamat", "") or ""),
        "email": str(_ambil(data_mahasiswa, "email", "") or ""),
        "no_hp": str(_ambil(data_mahasiswa, "no_hp", "") or ""),
        "nomor_surat": nomor_surat or "",
        "tanggal_surat": format_tanggal_indonesia(tanggal_surat),
        "tempat_surat": str(_ambil(template, "tempat_surat", "") or ""),
        "judul_surat": str(_ambil(template, "judul", "") or ""),
        "penandatangan_nama": str(_ambil(template, "penandatangan_nama", "") or ""),
        "penandatangan_nip": str(_ambil(template, "penandatangan_nip", "") or ""),
        "penandatangan_pangkat_gol": str(_ambil(template, "penandatangan_pangkat_gol", "") or ""),
        "penandatangan_jabatan": str(_ambil(template, "penandatangan_jabatan", "") or ""),
        "penandatangan_atas_nama": str(_ambil(template, "penandatangan_atas_nama", "") or ""),
    }

    # Custom field: {{field.<key>}}
    for field in (_ambil(template, "custom_fields", None) or []):
        if not isinstance(field, Mapping):
            continue
        key = str(field.get("key") or "").strip()
        if not key:
            continue
        nilai = custom_fields.get(key, "")
        if field.get("tipe") == "date":
            nilai = format_tanggal_indonesia(nilai)
        konteks[f"field.{key}"] = str(nilai or "")

    return konteks


def nomor_surat_otomatis(db, template) -> str:
    """Nomor urut per template per tahun: {seq} mulai 0001. Bisa dioverride admin.

    Placeholder: {seq}, {tahun}, {kode}, {bulan} (angka romawi).
    Penghitungan mencakup riwayat lama (template_kode) & baru (template_id)
    supaya nomor tidak dobel saat transisi dari generator bawaan."""
    # import lokal agar modul ini tetap ringan saat diimpor tanpa DB
    from sqlalchemy import func, or_

    from app.models import SuratTerbit

    tahun = datetime.now().year
    jumlah = (
        db.query(SuratTerbit)
        .filter(
            or_(
                SuratTerbit.template_id == template.id,
                SuratTerbit.template_kode == getattr(template, "kode", ""),
            ),
            func.year(SuratTerbit.created_at) == tahun,
        )
        .count()
    )
    format_nomor = getattr(template, "format_nomor", None) or FORMAT_NOMOR_DEFAULT
    kode = _sanitize_bagian(getattr(template, "kode", "surat")).upper()
    bulan_romawi = BULAN_ROMAWI[datetime.now().month - 1]

    return (
        str(format_nomor)
        .replace("{seq}", f"{jumlah + 1:04d}")
        .replace("{tahun}", str(tahun))
        .replace("{kode}", kode)
        .replace("{bulan}", bulan_romawi)
    )


# ---------- Builder PDF ----------

def _gaya_dokumen():
    """Gaya surat resmi: seluruh teks memakai keluarga Times (serif), hitam,
    dengan kop rapat mengikuti contoh surat UHO FMIPA."""
    dasar = getSampleStyleSheet()
    return {
        "kop_sub": ParagraphStyle(
            "KopSub", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, alignment=TA_CENTER, textColor=WARNA_HITAM, leading=14,
        ),
        "kop_univ": ParagraphStyle(
            "KopUniv", parent=dasar["Normal"], fontName="Times-Bold",
            fontSize=15, alignment=TA_CENTER, textColor=WARNA_HITAM, leading=17,
        ),
        "kop_fakultas": ParagraphStyle(
            "KopFakultas", parent=dasar["Normal"], fontName="Times-Bold",
            fontSize=12.5, alignment=TA_CENTER, textColor=WARNA_HITAM, leading=15,
        ),
        "judul": ParagraphStyle(
            "Judul", parent=dasar["Normal"], fontName="Times-Bold",
            fontSize=13.5, alignment=TA_CENTER, textColor=WARNA_HITAM,
            spaceAfter=2, leading=16,
        ),
        "nomor": ParagraphStyle(
            "Nomor", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, alignment=TA_CENTER, textColor=WARNA_HITAM,
            spaceAfter=14, leading=14,
        ),
        "isi": ParagraphStyle(
            "Isi", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, alignment=TA_JUSTIFY, textColor=WARNA_HITAM,
            leading=16, spaceAfter=10,
        ),
        "label": ParagraphStyle(
            "LabelTbl", parent=dasar["Normal"], fontName="Times-Bold",
            fontSize=11.5, textColor=WARNA_HITAM, leading=15,
        ),
        "nilai": ParagraphStyle(
            "NilaiTbl", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, textColor=WARNA_HITAM, leading=15,
        ),
        "ttd": ParagraphStyle(
            "TTD", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, alignment=TA_LEFT, textColor=WARNA_HITAM, leading=15,
        ),
        "stempel": ParagraphStyle(
            "Stempel", parent=dasar["Normal"], fontName="Times-Italic",
            fontSize=8.5, textColor=WARNA_HITAM,
        ),
    }


def _gambar_dengan_lebar(path: str, lebar: float = 64, tinggi_maks: float = 64):
    """Flowable Image dengan rasio aspek asli, dibatasi lebar & tinggi maksimum.
    Return None kalau file tidak bisa dibaca."""
    try:
        pembaca = ImageReader(path)
        lebar_asli, tinggi_asli = pembaca.getSize()
        skala = min(lebar / lebar_asli, tinggi_maks / tinggi_asli, 1.0)
        return Image(path, width=lebar_asli * skala, height=tinggi_asli * skala)
    except Exception as e:
        print(f"[Branding] Gagal memuat gambar {path}: {e}")
        return None


def _kop_dengan_logo(path_logo: str, paragraf_kop: list) -> Table:
    """Kop surat dengan logo kampus di kiri dan baris kop di tengah kolom teks."""
    logo = _gambar_dengan_lebar(path_logo, lebar=74, tinggi_maks=74)
    tabel = Table(
        [[logo if logo else "", paragraf_kop]],
        colWidths=[95, 400],
    )
    tabel.setStyle(TableStyle([
        ("VALIGN", (0, 0), (0, 0), "MIDDLE"),
        ("VALIGN", (1, 0), (1, 0), "TOP"),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tabel


def generate_custom_pdf(
    template,
    data_mahasiswa: Mapping[str, Any],
    custom_fields: Optional[Mapping[str, Any]] = None,
    nomor_surat: str = "",
    tanggal_surat: Any = None,
) -> tuple[str, str]:
    """Render surat custom menjadi PDF.

    Return `(nama_file, path_absolut)`. File disimpan di folder privat
    `storage/surat_custom/`.
    """
    tanggal_surat = tanggal_surat or date.today()
    konteks = build_context(data_mahasiswa, template, nomor_surat, tanggal_surat, custom_fields)
    gaya = _gaya_dokumen()

    nim = konteks.get("nim") or "00000000"
    kode = _sanitize_bagian(_ambil(template, "kode", "surat"))
    nama_file = f"surat_{kode}_{_sanitize_bagian(nim)}_{uuid.uuid4().hex[:8]}.pdf"
    path_file = os.path.join(STORAGE_DIR, nama_file)

    dokumen = SimpleDocTemplate(
        path_file,
        pagesize=A4,
        rightMargin=50, leftMargin=50, topMargin=40, bottomMargin=40,
    )

    cerita = []

    # 1. KOP (baris ke-2 dianggap nama universitas → bold besar; logo kampus di kiri)
    kop_baris = _ambil(template, "kop_baris", None) or []
    if isinstance(kop_baris, str):
        kop_baris = parse_kop_baris(kop_baris)
    paragraf_kop = []
    for indeks, baris in enumerate(kop_baris):
        teks = escape_teks(baris)
        if indeks == 1:
            paragraf_kop.append(Paragraph(teks, gaya["kop_univ"]))
        elif indeks == 2:
            paragraf_kop.append(Paragraph(teks, gaya["kop_fakultas"]))
        else:
            paragraf_kop.append(Paragraph(teks, gaya["kop_sub"]))

    path_logo = branding.path_logo()
    if path_logo and paragraf_kop:
        cerita.append(_kop_dengan_logo(path_logo, paragraf_kop))
    else:
        cerita.extend(paragraf_kop)
    if kop_baris:
        cerita.append(Spacer(1, 6))
        cerita.append(HRFlowable(width="100%", thickness=2.4, color=WARNA_HITAM, spaceAfter=0))
        cerita.append(Spacer(1, 1.5))
        cerita.append(HRFlowable(width="100%", thickness=0.7, color=WARNA_HITAM, spaceAfter=14))

    # 2. JUDUL & NOMOR
    judul = escape_teks(_ambil(template, "judul", "") or "")
    cerita.append(Paragraph(f"<u>{judul}</u>", gaya["judul"]))
    if nomor_surat:
        cerita.append(Paragraph(f"Nomor: {escape_teks(nomor_surat)}", gaya["nomor"]))
    else:
        cerita.append(Spacer(1, 12))

    # 3. PEMBUKA
    pembuka = render_placeholder(_ambil(template, "pembuka", ""), konteks)
    if pembuka:
        cerita.append(Paragraph(pembuka, gaya["isi"]))
        cerita.append(Spacer(1, 4))

    # 4. TABEL IDENTITAS MAHASISWA
    if _ambil(template, "tampilkan_tabel_mahasiswa", True):
        baris_identitas = [
            [Paragraph("Nama Lengkap", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(f"<b>{escape_teks(konteks.get('nama'))}</b>", gaya["nilai"])],
            [Paragraph("NIM", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(escape_teks(konteks.get("nim")), gaya["nilai"])],
            [Paragraph("Tempat, Tgl Lahir", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(escape_teks(konteks.get("tempat_tanggal_lahir")), gaya["nilai"])],
            [Paragraph("Program Studi", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(escape_teks(konteks.get("prodi")), gaya["nilai"])],
            [Paragraph("Fakultas", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(escape_teks(konteks.get("fakultas")), gaya["nilai"])],
            [Paragraph("Semester", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(f"Semester {escape_teks(konteks.get('semester'))}", gaya["nilai"])],
            [Paragraph("Alamat Domisili", gaya["label"]), Paragraph(":", gaya["label"]),
             Paragraph(escape_teks(konteks.get("alamat")), gaya["nilai"])],
        ]
        tabel_identitas = Table(baris_identitas, colWidths=[130, 15, 330])
        tabel_identitas.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
        ]))
        cerita.append(tabel_identitas)
        cerita.append(Spacer(1, 10))

    # 5. ISI BEBAS
    isi = render_placeholder(_ambil(template, "isi_template", ""), konteks)
    if isi:
        cerita.append(Paragraph(isi, gaya["isi"]))

    # 6. PENUTUP
    penutup = render_placeholder(_ambil(template, "penutup", ""), konteks)
    if penutup:
        cerita.append(Paragraph(penutup, gaya["isi"]))

    cerita.append(Spacer(1, 20))

    # 7. TANDA TANGAN
    tempat_surat = konteks.get("tempat_surat") or ""
    tanggal_teks = konteks.get("tanggal_surat") or ""
    baris_tanggal = ", ".join(bagian for bagian in (tempat_surat, tanggal_teks) if bagian)

    kolom_ttd = []
    if baris_tanggal:
        kolom_ttd.append(Paragraph(escape_teks(baris_tanggal), gaya["ttd"]))
    if konteks.get("penandatangan_atas_nama"):
        kolom_ttd.append(Paragraph(escape_teks(konteks["penandatangan_atas_nama"]), gaya["ttd"]))
    if konteks.get("penandatangan_jabatan"):
        kolom_ttd.append(Paragraph(escape_teks(konteks["penandatangan_jabatan"]), gaya["ttd"]))

    # Gambar tanda tangan (upload admin) menggantikan ruang kosong tanda tangan
    path_ttd = _ambil(template, "tanda_tangan_path", None)
    if path_ttd and os.path.exists(path_ttd):
        gambar_ttd = _gambar_dengan_lebar(path_ttd, lebar=110, tinggi_maks=55)
        if gambar_ttd:
            kolom_ttd.append(gambar_ttd)
            kolom_ttd.append(Spacer(1, 4))
    else:
        kolom_ttd.append(Spacer(1, 35))

    if konteks.get("penandatangan_nama"):
        kolom_ttd.append(Paragraph(f"<b>{escape_teks(konteks['penandatangan_nama'])}</b>", gaya["ttd"]))
    if konteks.get("penandatangan_nip"):
        kolom_ttd.append(Paragraph(f"NIP. {escape_teks(konteks['penandatangan_nip'])}", gaya["ttd"]))
    kolom_ttd.append(Paragraph(
        "<i>[Dokumen ini telah disahkan secara digital oleh AutoAkademik-NB System]</i>",
        gaya["stempel"],
    ))

    tabel_ttd = [[ "", flow ] for flow in kolom_ttd]
    tabel_ttd_layout = Table(tabel_ttd, colWidths=[250, 225])
    tabel_ttd_layout.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    cerita.append(tabel_ttd_layout)

    dokumen.build(cerita)
    return nama_file, path_file
