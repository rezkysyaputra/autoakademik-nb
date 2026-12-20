"""Katalog jenis surat bawaan (2 surat resmi fakultas: Bebas Akademik & SKL)."""

JENIS_SURAT = [
    {
        "kode": "1",
        "singkat": "BEBAS_AKADEMIK",
        "judul": "Surat Keterangan Bebas Akademik",
        "deskripsi": "Surat keterangan bebas akademik bagi mahasiswa yang telah yudisium untuk pendaftaran wisuda.",
        "wa_text": "halo min mau minta surat bebas akademik",
        "icon": "description",
    },
    {
        "kode": "2",
        "singkat": "SKL",
        "judul": "Surat Keterangan Lulus",
        "deskripsi": "Surat keterangan lulus resmi berdasarkan Surat Keputusan Yudisium mahasiswa.",
        "wa_text": "halo min mau minta surat keterangan lulus",
        "icon": "school",
    },
]

JENIS_SURAT_MAP = {item["kode"]: item for item in JENIS_SURAT}
