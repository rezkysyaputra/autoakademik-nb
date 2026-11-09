"""Generator PDF surat custom dari master template (ReportLab).

File PDF disimpan di `storage/surat_custom/` (privat — unduh hanya via
route ber-auth, bukan folder static).
"""

import html
import os
import re
import uuid
from datetime import date, datetime
from typing import Any, Mapping, Optional

from reportlab.lib import colors
from html.parser import HTMLParser

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Flowable, HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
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

# Surat resmi: semua teks hitam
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
    """Ganti {{key}} dengan nilai konteks; teks di-escape dulu supaya admin
    tidak bisa menyisipkan markup berbahaya ke PDF. Placeholder asing → kosong."""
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
        "judul_penelitian": str(_ambil(data_mahasiswa, "judul_penelitian", "") or ""),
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
    """Nomor surat otomatis dari placeholder {seq}/{tahun}/{kode}/{bulan}.

    {seq} = urut per template per tahun, mencakup riwayat lama (template_kode)
    & baru (template_id) supaya tidak dobel setelah transisi generator bawaan."""
    from sqlalchemy import func, or_
    from app.models import SuratTerbit

    # Tahun/bulan cetak pakai WIB (TZ container); filter DB pakai UTC (created_at tersimpan UTC)
    tahun = datetime.now().year
    jumlah = (
        db.query(SuratTerbit)
        .filter(
            or_(
                SuratTerbit.template_id == template.id,
                SuratTerbit.template_kode == getattr(template, "kode", ""),
            ),
            func.year(SuratTerbit.created_at) == datetime.utcnow().year,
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
    """Gaya surat resmi: seluruh teks Times serif hitam (ala kop UHO FMIPA)."""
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
            spaceAfter=8, leading=14,
        ),
        "isi": ParagraphStyle(
            "Isi", parent=dasar["Normal"], fontName="Times-Roman",
            fontSize=11.5, alignment=TA_JUSTIFY, textColor=WARNA_HITAM,
            leading=16, spaceAfter=8,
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



# ---------- Field identitas tabel surat (key → label & konteks) ----------

FIELD_IDENTITAS = {
    "nama": ("Nama Lengkap", "nama"),
    "nim": ("NIM", "nim"),
    "ttl": ("Tempat, Tgl Lahir", "tempat_tanggal_lahir"),
    "prodi": ("Program Studi", "prodi"),
    "fakultas": ("Fakultas", "fakultas"),
    "semester": ("Semester", "semester"),
    "alamat": ("Alamat Domisili", "alamat"),
    "email": ("Email", "email"),
    "no_hp": ("No. WhatsApp", "no_hp"),
    "judul_penelitian": ("Judul Penelitian", "judul_penelitian"),
}

FIELD_IDENTITAS_DEFAULT = ["nama", "nim", "ttl", "prodi", "fakultas", "semester", "alamat"]


def field_tabel_terpilih(template) -> list[tuple[str, str, str]]:
    """Daftar (key, label, konteks_key) field identitas yang ditampilkan
    di tabel surat — dari kolom tabel_mahasiswa_field (fallback default lama)."""
    dipilih = _ambil(template, "tabel_mahasiswa_field", None)
    if not dipilih:
        dipilih = FIELD_IDENTITAS_DEFAULT
    hasil = []
    for k in dipilih:
        info = FIELD_IDENTITAS.get(str(k))
        if info:
            hasil.append((str(k), info[0], info[1]))
    return hasil


def render_placeholder_html(teks: Optional[str], konteks: Mapping[str, Any]) -> str:
    """Ganti {{key}} pada RICH TEXT (HTML) tanpa meng-escape tag editor.

    Nilai placeholder tetap di-escape sehingga data mahasiswa tidak bisa
    menyuntik markup ke PDF."""
    if not teks:
        return ""

    def _ganti(match: re.Match) -> str:
        nilai = konteks.get(match.group(1), "")
        return escape_teks(nilai).replace("\n", "<br/>")

    return PLACEHOLDER_RE.sub(_ganti, teks)


# ---------- Parser HTML sederhana (TinyMCE → flowable ReportLab) ----------

_RE_TAG_RICH = re.compile(
    r"<\s*(/?)\s*(p|div|br|b|strong|i|em|u|s|strike|del|sub|sup|ul|ol|li|h[1-6])\b",
    re.IGNORECASE,
)


def _apakah_rich_text(teks: str) -> bool:
    """True kalau teks mengandung tag editor rich (bukan teks polos lama)."""
    return bool(teks and _RE_TAG_RICH.search(teks))


class _ParserIsi(HTMLParser):
    """Ubah HTML editor menjadi segmen paragraf: (html_inline, align, bullet, level).

    Hanya tag aman yang diterima; tag lain diabaikan tapi teksnya tetap masuk."""
    INLINE = {
        "b": "b", "strong": "b", "i": "i", "em": "i", "u": "u",
        "s": "strike", "strike": "strike", "del": "strike",
        "sub": "sub", "sup": "super",
    }
    BLOK = {"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.segmen: list[dict] = []
        self._buf: list[str] = []
        self._align = None
        self._bold = False
        self._list_stack: list[str] = []
        self._ol_no: list[int] = []

    def _align_style(self, attrs) -> None:
        for k, v in attrs:
            if k and k.lower() == "style" and v:
                v = v.lower().replace(" ", "")
                for a in ("center", "right", "justify", "left"):
                    if f"text-align:{a}" in v:
                        self._align = a if a != "left" else None
                        return

    def _flush(self):
        teks = "".join(self._buf).strip()
        if teks:
            if self._bold:
                teks = f"<b>{teks}</b>"
            bullet = None
            level = 0
            if self._list_stack:
                level = len(self._list_stack) - 1
                if self._list_stack[-1] == "ol" and self._ol_no:
                    bullet = f"{self._ol_no[-1]}."
                else:
                    bullet = "\u2022"
            self.segmen.append({"teks": teks, "align": self._align, "bullet": bullet, "level": level})
        self._buf = []
        self._align = None
        self._bold = False

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "br":
            self._buf.append("<br/>")
        elif t in self.INLINE:
            self._buf.append(f"<{self.INLINE[t]}>")
        elif t in ("ul", "ol"):
            self._flush()
            self._list_stack.append(t)
            self._ol_no.append(0)
        elif t == "li":
            self._flush()
            if self._list_stack and self._list_stack[-1] == "ol" and self._ol_no:
                self._ol_no[-1] += 1
        elif t in self.BLOK:
            self._flush()
            self._align_style(attrs)
            if t.startswith("h"):
                self._bold = True

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self.INLINE:
            self._buf.append(f"</{self.INLINE[t]}>")
        elif t in ("ul", "ol"):
            self._flush()
            if self._list_stack:
                self._list_stack.pop()
            if self._ol_no:
                self._ol_no.pop()
        elif t in self.BLOK:
            self._flush()

    def handle_data(self, data):
        if data:
            self._buf.append(escape_teks(data))

    def selesai(self):
        self.close()
        self._flush()


_ALIGN_MAP = {"center": TA_CENTER, "right": TA_RIGHT, "justify": TA_JUSTIFY}


def _html_ke_flowables(html: str, gaya: dict) -> list:
    """Konversi HTML editor menjadi daftar flowable ReportLab."""
    parser = _ParserIsi()
    parser.feed(html)
    parser.selesai()

    hasil = []
    for seg in parser.segmen:
        if seg["bullet"]:
            level = seg["level"]
            gaya_seg = ParagraphStyle(
                f"li{level}",
                parent=gaya["isi"],
                leftIndent=18 * (level + 1) + 14,
                bulletIndent=18 * (level + 1),
            )
            hasil.append(Paragraph(seg["teks"], gaya_seg, bulletText=seg["bullet"]))
        else:
            align = _ALIGN_MAP.get(seg["align"])
            if align is not None:
                gaya_seg = ParagraphStyle(f"p{seg['align']}", parent=gaya["isi"], alignment=align)
                hasil.append(Paragraph(seg["teks"], gaya_seg))
            else:
                hasil.append(Paragraph(seg["teks"], gaya["isi"]))
    return hasil


def render_bagian_surat(teks: Optional[str], konteks: Mapping[str, Any], gaya: dict) -> list:
    """Render satu bagian surat (pembuka/isi/penutup) jadi flowables.

    Rich text dari editor diparse sebagai HTML; teks polos lama tetap lewat
    jalur escape + newline→<br/> agar template lama tidak berubah tampilan."""
    if not teks:
        return []
    if _apakah_rich_text(teks):
        html = render_placeholder_html(teks, konteks)
        return _html_ke_flowables(html, gaya)
    polos = render_placeholder(teks, konteks)
    return [Paragraph(polos, gaya["isi"])] if polos else []


# ---------- Blok tanda tangan (dukungan multi penandatangan) ----------

def _daftar_penandatangan(template, konteks) -> list[dict]:
    """List penandatangan: kolom penandatangan_list (baru) → fallback kolom lama."""
    daftar = [d for d in (_ambil(template, "penandatangan_list", None) or []) if isinstance(d, dict) and d.get("nama")]
    if daftar:
        return daftar
    legacy = {
        "nama": konteks.get("penandatangan_nama", ""),
        "nip": konteks.get("penandatangan_nip", ""),
        "pangkat_gol": konteks.get("penandatangan_pangkat_gol", ""),
        "jabatan": konteks.get("penandatangan_jabatan", ""),
        "atas_nama": konteks.get("penandatangan_atas_nama", ""),
        "ttd_path": _ambil(template, "tanda_tangan_path", None),
    }
    return [legacy] if legacy["nama"] else []


class TtdOverlay(Flowable):
    """Flowable yang menumpuk (overlay) gambar tanda tangan di atas nama
    pejabat tanpa memakan ruang vertikal berlebih (hemat ~35-40pt).
    Memastikan dokumen surat resmi muat dalam 1 halaman."""

    def __init__(
        self,
        ttd_path: Optional[str],
        nama_par: Paragraph,
        nip_par: Optional[Paragraph] = None,
        lebar_ttd: float = 110,
        tinggi_ttd: float = 46,
    ):
        super().__init__()
        self.ttd_path = ttd_path
        self.nama_par = nama_par
        self.nip_par = nip_par
        self.lebar_ttd = lebar_ttd
        self.tinggi_ttd = tinggi_ttd

    def wrap(self, availWidth, availHeight):
        self.availWidth = availWidth
        _, self.nama_h = self.nama_par.wrap(availWidth, availHeight)
        self.nip_h = self.nip_par.wrap(availWidth, availHeight)[1] if self.nip_par else 0
        has_ttd = bool(self.ttd_path and os.path.exists(self.ttd_path))
        # ponytail: overlay memangkas gap vertikal 55pt menjadi ~18pt, cukup untuk tumpukan visual.
        self.gap_atas = (self.tinggi_ttd * 0.42) if has_ttd else 24
        self.total_h = self.gap_atas + self.nama_h + self.nip_h + 2
        return availWidth, self.total_h

    def draw(self):
        canv = self.canv
        if self.nip_par:
            self.nip_par.drawOn(canv, 0, 0)
        self.nama_par.drawOn(canv, 0, self.nip_h)

        if self.ttd_path and os.path.exists(self.ttd_path):
            canv.saveState()
            w = min(self.lebar_ttd, self.availWidth * 0.85)
            h = self.tinggi_ttd
            x = (self.availWidth - w) / 2
            # Posisi Y: menumpuk sedikit di atas nama pejabat (overlay tanda tangan)
            y = self.nip_h + max(0, self.nama_h * 0.15)
            try:
                canv.drawImage(self.ttd_path, x, y, width=w, height=h, mask="auto", preserveAspectRatio=True)
            except Exception:
                pass
            canv.restoreState()


def _kolom_penandatangan(data: dict, gaya: dict) -> list:
    """Isi satu kolom tanda tangan: atas nama, jabatan, nama + NIP + overlay ttd."""
    flows = []
    if data.get("atas_nama"):
        flows.append(Paragraph(escape_teks(data["atas_nama"]), gaya["ttd"]))
    if data.get("jabatan"):
        flows.append(Paragraph(escape_teks(data["jabatan"]), gaya["ttd"]))
    path_ttd = data.get("ttd_path") or data.get("scan_ttd_path")
    nama_par = Paragraph(f"<b>{escape_teks(data.get('nama', ''))}</b>", gaya["ttd"])
    nip_par = Paragraph(f"NIP. {escape_teks(data['nip'])}", gaya["ttd"]) if data.get("nip") else None
    flows.append(TtdOverlay(path_ttd, nama_par, nip_par))
    return flows


def _blok_penandatangan(template, konteks, gaya: dict, baris_tanggal: str):
    """Bangun blok tanda tangan: satu penandatangan tetap di kanan seperti
    biasa; lebih dari satu ditata berdampingan (kolom sama lebar)."""
    daftar = _daftar_penandatangan(template, konteks)
    if not daftar:
        return None

    if len(daftar) == 1:
        isi = []
        if baris_tanggal:
            isi.append(Paragraph(escape_teks(baris_tanggal), gaya["ttd"]))
            isi.append(Spacer(1, 2))
        isi.extend(_kolom_penandatangan(daftar[0], gaya))
        tabel = Table([["", isi]], colWidths=[250, 245])
        tabel.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        return tabel

    lebar = 495 / len(daftar)
    baris_atas = [""] * len(daftar)
    if baris_tanggal:
        baris_atas[-1] = Paragraph(escape_teks(baris_tanggal), gaya["ttd"])
    baris_ttd = [_kolom_penandatangan(d, gaya) for d in daftar]
    tabel = Table(
        [baris_atas, baris_ttd],
        colWidths=[lebar] * len(daftar),
    )
    tabel.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, 0), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
    ]))
    return tabel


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
    """Render surat custom → PDF. Return (nama_file, path absolut).
    File disimpan di folder privat storage/surat_custom/."""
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
        rightMargin=45, leftMargin=45, topMargin=35, bottomMargin=35,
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
        cerita.append(Spacer(1, 4))
        cerita.append(HRFlowable(width="100%", thickness=2.2, color=WARNA_HITAM, spaceAfter=0))
        cerita.append(Spacer(1, 1.2))
        cerita.append(HRFlowable(width="100%", thickness=0.6, color=WARNA_HITAM, spaceAfter=8))

    # 2. JUDUL & NOMOR
    judul = escape_teks(_ambil(template, "judul", "") or "")
    cerita.append(Paragraph(f"<u>{judul}</u>", gaya["judul"]))
    if nomor_surat:
        cerita.append(Paragraph(f"Nomor: {escape_teks(nomor_surat)}", gaya["nomor"]))
    else:
        cerita.append(Spacer(1, 8))

    # 3. PEMBUKA (rich text bila dari editor)
    flows_pembuka = render_bagian_surat(_ambil(template, "pembuka", ""), konteks, gaya)
    cerita.extend(flows_pembuka)
    if flows_pembuka:
        cerita.append(Spacer(1, 3))

    # 4. TABEL IDENTITAS — hanya field yang dipilih admin
    if _ambil(template, "tampilkan_tabel_mahasiswa", True):
        baris_identitas = []
        for _key, label, konteks_key in field_tabel_terpilih(template):
            nilai = escape_teks(konteks.get(konteks_key) or "")
            if konteks_key == "semester":
                nilai = f"Semester {nilai}"
            if konteks_key == "nama":
                nilai = f"<b>{nilai}</b>"
            baris_identitas.append([
                Paragraph(label, gaya["label"]),
                Paragraph(":", gaya["label"]),
                Paragraph(nilai, gaya["nilai"]),
            ])
        if baris_identitas:
            tabel_identitas = Table(baris_identitas, colWidths=[130, 15, 360])
            tabel_identitas.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
            ]))
            cerita.append(tabel_identitas)
            cerita.append(Spacer(1, 6))

    # 5. ISI BEBAS (rich text bila dari editor)
    cerita.extend(render_bagian_surat(_ambil(template, "isi_template", ""), konteks, gaya))

    # 6. PENUTUP (rich text bila dari editor)
    cerita.extend(render_bagian_surat(_ambil(template, "penutup", ""), konteks, gaya))

    cerita.append(Spacer(1, 10))

    # 7. TANDA TANGAN (satu atau beberapa penandatangan berdampingan)
    tempat_surat = konteks.get("tempat_surat") or ""
    tanggal_teks = konteks.get("tanggal_surat") or ""
    baris_tanggal = ", ".join(bagian for bagian in (tempat_surat, tanggal_teks) if bagian)

    blok_ttd = _blok_penandatangan(template, konteks, gaya, baris_tanggal)
    if blok_ttd is not None:
        cerita.append(blok_ttd)

    dokumen.build(cerita)
    return nama_file, path_file
