"""Assert-based self-check for the 3 custom letter features:
1. Field mahasiswa filtering
2. Rich text formatting parser (HTML -> ReportLab Flowables)
3. Multi-penandatangan side-by-side layout
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from types import SimpleNamespace
from app.surat_service import (
    field_tabel_terpilih,
    _html_ke_flowables,
    _gaya_dokumen,
    generate_custom_pdf,
)

# 1. Check Field Mahasiswa Filtering
tpl_fields = SimpleNamespace(tabel_mahasiswa_field=["nim", "nama", "prodi"])
terpilih = field_tabel_terpilih(tpl_fields)
assert [k for k, _, _ in terpilih] == ["nim", "nama", "prodi"], f"Unexpected fields: {terpilih}"

# 2. Check Rich Text / Word-like Parser
gaya = _gaya_dokumen()
html_sample = (
    "<p>Menerangkan <b>tebal</b>, <i>miring</i>, <u>garis bawah</u>.</p>"
    "<p style='text-align: center'>Teks di tengah</p>"
    "<ul><li>Item 1</li><li>Item 2</li></ul>"
)
flowables = _html_ke_flowables(html_sample, gaya)
assert len(flowables) >= 3, f"Expected at least 3 flowables (2 Paragraphs + 1 ListFlowable), got {len(flowables)}"

# 3. Check Multi-penandatangan & Overlay PDF Generation (Must be 1 page)
import pypdf

tpl_multi = SimpleNamespace(
    kode="TEST_MULTI",
    nama="Surat Multi Signer",
    kop_surat="KEMENTERIAN\nUNIVERSITAS CONTOH\nFAKULTAS TEKNIK",
    tampilkan_logo=False,
    path_logo=None,
    judul_surat="SURAT KETERANGAN RESMI",
    tampilkan_nomor=True,
    format_nomor="{seq}/UNIV/{thn}",
    isi_template=html_sample,
    tampilkan_tabel_mahasiswa=True,
    tabel_mahasiswa_field=["nim", "nama", "prodi"],
    kalimat_penutup="<p>Demikian surat ini dibuat dengan sebenarnya.</p>",
    kota_terbit="Jakarta",
    penandatangan_list=[
        {"jabatan": "Ketua Jurusan", "nama": "Dr. Pertama, M.T.", "nip": "19800101"},
        {"jabatan": "Dekan", "nama": "Prof. Kedua, Ph.D.", "nip": "19750101"},
    ],
    jabatan_penandatangan="Dekan",
    nama_penandatangan="Prof. Kedua, Ph.D.",
    nomor_induk_penandatangan="19750101",
    scan_ttd_path=None,
)

mhs = {
    "nim": "210101001",
    "nama": "Budi Santoso",
    "prodi": "Teknik Informatika",
}

nama_file, path_file = generate_custom_pdf(tpl_multi, mhs, nomor_surat="001/UNIV/2026")
assert os.path.exists(path_file), f"PDF was not created: {path_file}"
assert os.path.getsize(path_file) > 1000, f"PDF file size is suspiciously small: {os.path.getsize(path_file)}"

# Verify PDF is strictly 1 single page
reader = pypdf.PdfReader(path_file)
assert len(reader.pages) == 1, f"Expected 1 page, got {len(reader.pages)}"
os.remove(path_file)

print("ALL ASSERT CHECKS PASSED: field_tabel, rich_text parser, overlay ttd, 1-page PDF OK.")
