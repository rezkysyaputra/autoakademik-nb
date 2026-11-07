"""Katalog jenis surat bawaan yang dipakai UI admin & mahasiswa.

Dipisah dari `pdf_generator` supaya metadata UI (ikon, deskripsi, teks WA)
tidak mengotori modul pembuat PDF.
"""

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

