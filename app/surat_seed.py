"""Seed template surat custom bawaan.

- "Surat Keterangan Bebas Akademik" mengikuti format contoh surat
  Universitas Halu Oleo.
- 4 surat bawaan (SKAK/SIP/SKM/SAP) dibuat sebagai master template supaya
  layanan surat mahasiswa & bot menerbitkan PDF dari template yang sama
  dengan surat custom (kop, nomor, penandatangan, logo, tanda tangan).

Idempotent: tidak menimpa kalau kode sudah ada.
"""

from app.models import SuratTemplate


KODE_TEMPLATE_BEBAS_AKADEMIK = "BEBAS_AKADEMIK"

# (kode, singkat, judul, isi surat)
_TEMPLATE_SURAT_BAWAAN = [
    ("SKAK", "Surat Keterangan Aktif Kuliah",
     "Mahasiswa tersebut adalah mahasiswa aktif Program Studi {{prodi}}, "
     "{{fakultas}}, yang terdaftar pada Semester {{semester}} dan sedang "
     "menjalani proses perkuliahan pada semester berjalan. Surat keterangan "
     "ini diterbitkan untuk memenuhi keperluan administrasi mahasiswa "
     "yang bersangkutan."),
    ("SIP", "Surat Izin Penelitian & Riset",
     "Program Studi {{prodi}}, {{fakultas}} memberikan izin kepada mahasiswa "
     "tersebut untuk melaksanakan penelitian dan pengambilan data akademis "
     "dalam rangka menyelesaikan tugas akhir, dengan tetap memperhatikan "
     "peraturan dan etika penelitian yang berlaku di lokasi penelitian."),
    ("SKM", "Surat Keterangan Mahasiswa",
     "Mahasiswa tersebut adalah benar mahasiswa Program Studi {{prodi}}, "
     "{{fakultas}}, berstatus aktif dan memiliki kelakuan baik di lingkungan "
     "kampus. Surat keterangan ini diterbitkan untuk keperluan administrasi "
     "yang bersangkutan."),
    ("SAP", "Surat Pelayanan Administratif",
     "Surat pengantar ini diterbitkan sebagai dokumen pelayanan administratif "
     "kemahasiswaan terintegrasi bagi mahasiswa Program Studi {{prodi}}, "
     "{{fakultas}}, untuk dipergunakan sesuai kebutuhan layanan yang dituju."),
]

_KOP_DEFAULT = [
    "KEMENTERIAN PENDIDIKAN, KEBUDAYAAN, RISET, DAN TEKNOLOGI",
    "UNIVERSITAS AUTOAKADEMIK INDONESIA",
    "BIRO ADMINISTRASI AKADEMIK & KEMAHASISWAAN",
    "Jl. Perintis Kemerdekaan KM. 10 Makassar 90245 | Website: autoakademik.ac.id",
]


def seed_template_surat_bawaan(db) -> list[str]:
    """Buat 4 master template surat bawaan kalau belum ada. Return kode yang baru dibuat."""
    dibuat: list[str] = []
    for kode, judul, isi in _TEMPLATE_SURAT_BAWAAN:
        sudah_ada = db.query(SuratTemplate).filter(SuratTemplate.kode == kode).first()
        if sudah_ada:
            continue
        db.add(SuratTemplate(
            kode=kode,
            nama=judul,
            kategori="Keterangan" if kode != "SIP" else "Izin",
            judul=judul.upper(),
            kop_baris=list(_KOP_DEFAULT),
            format_nomor="{seq}/{kode}/{bulan}/{tahun}",
            tempat_surat="Makassar",
            pembuka=(
                "Yang bertanda tangan di bawah ini:\n"
                "Nama : {{penandatangan_nama}}\n"
                "NIP : {{penandatangan_nip}}\n"
                "Jabatan : {{penandatangan_jabatan}}\n"
                "\n"
                "Menerangkan bahwa:"
            ),
            isi_template=isi,
            penutup=(
                "Demikian surat ini diterbitkan secara resmi melalui sistem "
                "otomasi AutoAkademik-NB untuk dipergunakan sebagaimana mestinya."
            ),
            penandatangan_nama="Dr. Ir. H. Muhammad Arifin, M.T.",
            penandatangan_nip="19780312 200501 1 002",
            penandatangan_jabatan="Wakil Dekan Bidang Akademik Kemahasiswaan",
            penandatangan_atas_nama="a.n. Dekan,",
            tanda_tangan_path=None,
            tampilkan_tabel_mahasiswa=True,
            custom_fields=[],
            aktif=True,
            untuk_mahasiswa=True,
            bisa_via_bot=True,
        ))
        dibuat.append(kode)
    if dibuat:
        db.commit()
    return dibuat


def seed_template_bebas_akademik(db) -> bool:
    """Buat template Bebas Akademik kalau belum ada. Return True jika dibuat."""
    sudah_ada = (
        db.query(SuratTemplate)
        .filter(SuratTemplate.kode == KODE_TEMPLATE_BEBAS_AKADEMIK)
        .first()
    )
    if sudah_ada:
        return False

    db.add(SuratTemplate(
        kode=KODE_TEMPLATE_BEBAS_AKADEMIK,
        nama="Surat Keterangan Bebas Akademik",
        kategori="Keterangan",
        judul="SURAT KETERANGAN BEBAS AKADEMIK",
        kop_baris=[
            "KEMENTERIAN PENDIDIKAN TINGGI, SAINS, DAN TEKNOLOGI",
            "UNIVERSITAS HALU OLEO",
            "FAKULTAS MATEMATIKA DAN ILMU PENGETAHUAN ALAM",
            "Kampus Hijau Bumi Tridharma Anduonohu, Jalan H.E.A Mokodompit",
            "Email infomipa@uho.ac.id Laman https://fmipa.uho.ac.id",
        ],
        format_nomor="{seq}/DST/UN29.12.2/DT.02.01/{tahun}",
        tempat_surat="Kendari",
        pembuka=(
            "Yang bertanda tangan di bawah ini:\n"
            "Nama : {{penandatangan_nama}}\n"
            "NIP : {{penandatangan_nip}}\n"
            "Pangkat/Gol/Ruang : {{penandatangan_pangkat_gol}}\n"
            "Jabatan : {{penandatangan_jabatan}}\n"
            "Fakultas : {{fakultas}}\n"
            "\n"
            "Menerangkan bahwa:"
        ),
        isi_template=(
            "Mahasiswa tersebut benar-benar telah melaksanakan semua kewajibannya "
            "dan telah diyudisium dengan nomor SK: {{field.sk_nomor}}, tanggal "
            "{{field.sk_tanggal}}, sehingga dinyatakan bebas akademik dan dapat "
            "didaftarkan sebagai wisudawan."
        ),
        penutup=(
            "Demikian surat ini dibuat dengan sebenarnya, untuk digunakan "
            "sebagaimana mestinya."
        ),
        penandatangan_nama="Dr. Sc. Harisma, S.T., M.T",
        penandatangan_nip="19850601 201504 1 002",
        penandatangan_pangkat_gol="Penata Tingkat I/III/d",
        penandatangan_jabatan="Wakil Dekan Bidang Akademik dan Kerjasama,",
        penandatangan_atas_nama="a.n. Dekan",
        tampilkan_tabel_mahasiswa=True,
        custom_fields=[
            {"key": "sk_nomor", "label": "Nomor SK Yudisium", "tipe": "text", "wajib": True},
            {"key": "sk_tanggal", "label": "Tanggal SK Yudisium", "tipe": "date", "wajib": True},
        ],
        aktif=True,
        untuk_mahasiswa=False,
        bisa_via_bot=False,
    ))
    db.commit()
    return True
