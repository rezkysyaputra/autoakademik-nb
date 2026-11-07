"""Katalog jenis surat bawaan yang dipakai UI admin & mahasiswa.

Dipisah dari `pdf_generator` supaya metadata UI (ikon, deskripsi, teks WA)
tidak mengotori modul pembuat PDF.
"""

import re

JENIS_SURAT = [
    {
        "kode": "1",
        "singkat": "SKAK",
        "judul": "Surat Keterangan Aktif Kuliah",
        "deskripsi": "Surat resmi keterangan mahasiswa terdaftar dan aktif berkuliah pada semester berjalan.",
        "wa_text": "halo min mau minta surat aktif kuliah",
        "icon": "description",
    },
    {
        "kode": "2",
        "singkat": "SIP",
        "judul": "Surat Izin Penelitian & Riset",
        "deskripsi": "Surat izin pengambilan data, wawancara, observasi, dan riset untuk keperluan tugas akhir.",
        "wa_text": "halo min mau minta surat izin penelitian",
        "icon": "science",
    },
    {
        "kode": "3",
        "singkat": "SKM",
        "judul": "Surat Keterangan Mahasiswa",
        "deskripsi": "Surat rujukan resmi status mahasiswa dan kelakuan baik untuk berbagai keperluan administrasi.",
        "wa_text": "halo min mau minta surat keterangan mahasiswa",
        "icon": "badge",
    },
    {
        "kode": "4",
        "singkat": "SAP",
        "judul": "Surat Pelayanan Administratif",
        "deskripsi": "Dokumen pengantar pelayanan administratif kemahasiswaan terintegrasi.",
        "wa_text": "halo min mau pelayanan administratif",
        "icon": "folder_managed",
    },
]

JENIS_SURAT_MAP = {item["kode"]: item for item in JENIS_SURAT}


def judul_dari_jenis(kode: str) -> str:
    """Judul panjang untuk kode jenis surat (fallback ke jenis 1)."""
    return JENIS_SURAT_MAP.get(str(kode), JENIS_SURAT_MAP["1"])["judul"]


# Kata kunci pesan WhatsApp per jenis surat. Diurutkan dari yang paling
# spesifik: "surat keterangan aktif kuliah" harus ke jenis 1, bukan jenis 3
# yang juga mengandung kata "keterangan". Kode singkat (SKAK/SIP/SKM/SAP)
# sengaja tidak dipakai sebagai kata kunci karena rawan salah tangkap
# (mis. balasan "sip" yang berarti oke).
_KATA_KUNCI_JENIS = [
    ("1", ["aktif kuliah", "aktif berkuliah"]),
    ("2", ["izin penelitian", "penelitian", "riset", "peneliti"]),
    ("3", ["keterangan mahasiswa", "surat keterangan"]),
    ("4", ["pelayanan administratif", "pelayanan administrasi", "administratif"]),
]


def deteksi_dari_teks(teks: str) -> str | None:
    """Deteksi kode jenis surat dari pesan WhatsApp mahasiswa.

    Urutan pengecekan: pilihan angka eksplisit ("pilih 2", "surat 2", "2")
    lalu kata kunci frasa per jenis. Return None kalau tidak ada kecocokan —
    pemanggil memutuskan langkah berikutnya (minta pilihan, jangan menebak).
    """
    if not teks:
        return None
    t = teks.lower()

    # 1) Pilihan eksplisit lewat angka 1-4 (dipisah kata agar "2026" tak terbaca)
    cocok_angka = re.search(r"(?:surat|kode|pilih|nomor|no)\s*[:\-]?\s*([1-4])\b", t)
    if cocok_angka:
        return cocok_angka.group(1)
    angka_lepas = re.search(r"\b([1-4])\b", t)
    if angka_lepas:
        return angka_lepas.group(1)

    # 2) Frasa khas tiap jenis surat
    for kode, kata_kunci in _KATA_KUNCI_JENIS:
        if any(k in t for k in kata_kunci):
            return kode
    return None
