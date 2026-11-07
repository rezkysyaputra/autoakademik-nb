"""Generator PDF surat akademik (ReportLab).

Mendukung 4 jenis surat:
- "1" Surat Keterangan Aktif Kuliah
- "2" Surat Izin Penelitian & Riset
- "3" Surat Keterangan Mahasiswa
- "4" Surat Pelayanan Administratif Kemahasiswaan

Output: PDF di app/static/surat/ dengan nama unik per penerbitan (UUID).
Return: (url_relatif, nama_file)
"""

import os
import uuid
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT


from app import branding
from app.surat_service import _kop_dengan_logo


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_SURAT_DIR = os.path.join(BASE_DIR, "app", "static", "surat")
os.makedirs(STATIC_SURAT_DIR, exist_ok=True)


# Mapping kode jenis surat → (judul, kode singkat, paragraf pembuka)
DAFTAR_JENIS_SURAT = {
    "1": ("SURAT KETERANGAN AKTIF KULIAH", "AKTIF", "menerangkan bahwa mahasiswa berikut terdaftar dan aktif berkuliah"),
    "2": ("SURAT IZIN PENELITIAN & RISET", "RISET", "memberikan izin penelitian dan pengumpulan data akademis kepada"),
    "3": ("SURAT KETERANGAN MAHASISWA", "KET", "menerangkan status dan kelakuan baik mahasiswa"),
    "4": ("SURAT PELAYANAN ADMINISTRATIF KEMAHASISWAAN", "ADM", "menerangkan pelayanan administratif kemahasiswaan terintegrasi untuk"),
}


def generate_surat_pdf(data_mahasiswa: dict, jenis_surat: str = "1") -> tuple[str, str]:
    """Generate PDF surat sesuai `jenis_surat`. Return (path URL relatif, nama file)."""
    nim = data_mahasiswa.get("nim", "00000000")
    nama = data_mahasiswa.get("nama", "Mahasiswa")
    prodi = data_mahasiswa.get("prodi", "Teknik Informatika")
    fakultas = data_mahasiswa.get("fakultas", "Fakultas Teknik")
    semester = data_mahasiswa.get("semester", "6")
    ttl = f"{data_mahasiswa.get('tempat_lahir', 'Makassar')}, {data_mahasiswa.get('tanggal_lahir', '15 Mei 2002')}"
    alamat = data_mahasiswa.get("alamat", "-")

    judul_surat, kode_surat, pembuka = DAFTAR_JENIS_SURAT.get(str(jenis_surat), DAFTAR_JENIS_SURAT["1"])

    # UUID di nama file → reissue tak timpa file lama & cache browser selalu fetch file baru
    nama_file = f"surat_{kode_surat.lower()}_{nim}_{uuid.uuid4().hex[:8]}.pdf"
    path_file = os.path.join(STATIC_SURAT_DIR, nama_file)

    dokumen = SimpleDocTemplate(
        path_file,
        pagesize=A4,
        rightMargin=50, leftMargin=50, topMargin=40, bottomMargin=40,
    )
    gaya = getSampleStyleSheet()

    gaya_kop_univ = ParagraphStyle("KopUniv", parent=gaya["Normal"], fontName="Helvetica-Bold", fontSize=14, alignment=TA_CENTER, textColor=colors.black, leading=18)
    gaya_kop_sub = ParagraphStyle("KopSub", parent=gaya["Normal"], fontName="Helvetica", fontSize=10, alignment=TA_CENTER, textColor=colors.black, leading=14)
    gaya_judul = ParagraphStyle("Judul", parent=gaya["Normal"], fontName="Helvetica-Bold", fontSize=13, alignment=TA_CENTER, textColor=colors.black, spaceAfter=2, leading=16)
    gaya_nomor = ParagraphStyle("Nomor", parent=gaya["Normal"], fontName="Helvetica", fontSize=10, alignment=TA_CENTER, textColor=colors.black, spaceAfter=15, leading=14)
    gaya_isiteks = ParagraphStyle("Isi", parent=gaya["Normal"], fontName="Helvetica", fontSize=10, alignment=TA_JUSTIFY, textColor=colors.black, leading=15, spaceAfter=10)
    gaya_label_tabel = ParagraphStyle("LabelTbl", parent=gaya["Normal"], fontName="Helvetica-Bold", fontSize=10, textColor=colors.black, leading=14)
    gaya_nilai_tabel = ParagraphStyle("NilaiTbl", parent=gaya["Normal"], fontName="Helvetica", fontSize=10, textColor=colors.black, leading=14)
    gaya_ttd = ParagraphStyle("TTD", parent=gaya["Normal"], fontName="Helvetica", fontSize=10, alignment=TA_LEFT, textColor=colors.black, leading=14)

    cerita = []

    # 1. KOP SURAT (logo kampus di kiri kalau sudah diunggah admin)
    paragraf_kop = [
        Paragraph("KEMENTERIAN PENDIDIKAN, KEBUDAYAAN, RISET, DAN TEKNOLOGI", gaya_kop_sub),
        Paragraph("UNIVERSITAS AUTOAKADEMIK INDONESIA", gaya_kop_univ),
        Paragraph(f"{fakultas.upper()}", gaya_kop_sub),
        Paragraph("Jl. Perintis Kemerdekaan KM. 10 Makassar 90245 | Website: autoakademik.ac.id", gaya_kop_sub),
    ]
    path_logo = branding.path_logo()
    if path_logo:
        cerita.append(_kop_dengan_logo(path_logo, paragraf_kop))
    else:
        cerita.extend(paragraf_kop)
    cerita.append(Spacer(1, 8))
    cerita.append(HRFlowable(width="100%", thickness=2, color=colors.black, spaceAfter=15))

    # 2. JUDUL & NOMOR SURAT
    nomor_surat = f"B/{kode_surat}/{nim}/UN.AUTO/{datetime.now().strftime('%Y')}"
    cerita.append(Paragraph(f"<u>{judul_surat}</u>", gaya_judul))
    cerita.append(Paragraph(f"Nomor: {nomor_surat}", gaya_nomor))

    # 3. PARAGRAF PEMBUKA
    cerita.append(Paragraph(
        f"Yang bertanda tangan di bawah ini, Dekan / Wakil Dekan Bidang Akademik Kemahasiswaan Universitas AutoAkademik Indonesia, {pembuka}:",
        gaya_isiteks,
    ))

    # 4. TABEL IDENTITAS MAHASISWA
    baris_identitas = [
        [Paragraph("Nama Lengkap", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(f"<b>{nama}</b>", gaya_nilai_tabel)],
        [Paragraph("NIM", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(nim, gaya_nilai_tabel)],
        [Paragraph("Tempat, Tgl Lahir", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(ttl, gaya_nilai_tabel)],
        [Paragraph("Program Studi", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(prodi, gaya_nilai_tabel)],
        [Paragraph("Fakultas", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(fakultas, gaya_nilai_tabel)],
        [Paragraph("Semester", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(f"Semester {semester}", gaya_nilai_tabel)],
        [Paragraph("Alamat Domisili", gaya_label_tabel), Paragraph(":", gaya_label_tabel), Paragraph(alamat, gaya_nilai_tabel)],
    ]
    tabel_identitas = Table(baris_identitas, colWidths=[130, 15, 330])
    tabel_identitas.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    cerita.append(tabel_identitas)
    cerita.append(Spacer(1, 10))

    # 5. PARAGRAF PENUTUP
    cerita.append(Paragraph(
        f"Demikian {judul_surat.title()} ini diterbitkan secara resmi melalui sistem otomasi <b>AutoAkademik-NB</b> untuk dipergunakan sebagaimana mestinya.",
        gaya_isiteks,
    ))
    cerita.append(Spacer(1, 20))

    # 6. TANDA TANGAN & STEMPEL DIGITAL
    gaya_stempel = ParagraphStyle("Stempel", parent=gaya["Normal"], fontSize=8)
    tabel_ttd = [
        ["", Paragraph(f"Makassar, {datetime.now().strftime('%d %B %Y')}", gaya_ttd)],
        ["", Paragraph("a.n. Dekan,<br/>Wakil Dekan Bidang Akademik", gaya_ttd)],
        ["", Spacer(1, 35)],
        ["", Paragraph("<b>Dr. Ir. H. Muhammad Arifin, M.T.</b><br/>NIP. 19780312 200501 1 002", gaya_ttd)],
        ["", Paragraph("<i>[Dokumen ini telah disahkan secara digital oleh AutoAkademik-NB System]</i>", gaya_stempel)],
    ]
    tabel_ttd_layout = Table(tabel_ttd, colWidths=[250, 225])
    tabel_ttd_layout.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    cerita.append(tabel_ttd_layout)

    # Render PDF
    dokumen.build(cerita)
    return f"/static/surat/{nama_file}", nama_file


def generate_surat_aktif_kuliah(data_mahasiswa: dict) -> tuple[str, str]:
    """Shortcut untuk Surat Aktif Kuliah (jenis 1)."""
    return generate_surat_pdf(data_mahasiswa, jenis_surat="1")