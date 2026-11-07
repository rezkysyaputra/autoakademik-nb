"""Seed template surat custom bawaan (format Universitas Halu Oleo FMIPA).

Semua template mengikuti kop resmi dari contoh "FORMAT BEBAS AKADEMIK":
KEMENTERIAN PENDIDIKAN TINGGI, SAINS, DAN TEKNOLOGI → UNIVERSITAS HALU OLEO →
FAKULTAS MATEMATIKA DAN ILMU PENGETAHUAN ALAM → alamat → email/laman.

- BEBAS_AKADEMIK: isi surat disalin dari contoh resmi.
- SKAK/SIP/SKM/SAP: 4 surat bawaan untuk layanan mahasiswa & bot WhatsApp.

Idempotent: tidak menimpa kalau kode sudah ada.
"""

from app.models import SuratTemplate


KODE_TEMPLATE_BEBAS_AKADEMIK = "BEBAS_AKADEMIK"

KOP_UHO_FMIPA = [
    "KEMENTERIAN PENDIDIKAN TINGGI, SAINS, DAN TEKNOLOGI",
    "UNIVERSITAS HALU OLEO",
    "FAKULTAS MATEMATIKA DAN ILMU PENGETAHUAN ALAM",
    "Kampus Hijau Bumi Tridharma Anduonohu, Jalan H.E.A Mokodompit",
    "Email infomipa@uho.ac.id Laman https://fmipa.uho.ac.id",
]

PENANDATANGAN_WADEK_AKADEMIK = {
    "penandatangan_nama": "Dr. Sc. Harisma, S.T., M.T",
    "penandatangan_nip": "19850601 201504 1 002",
    "penandatangan_pangkat_gol": "Penata Tingkat I/III/d",
    "penandatangan_jabatan": "Wakil Dekan Bidang Akademik dan Kerjasama",
}

_PEMBUKA_YANG_BERTANDA_TANGAN = (
    "Yang bertanda tangan di bawah ini:\n"
    "Nama : {{penandatangan_nama}}\n"
    "NIP : {{penandatangan_nip}}\n"
    "Pangkat/Gol/Ruang : {{penandatangan_pangkat_gol}}\n"
    "Jabatan : {{penandatangan_jabatan}}\n"
    "Fakultas : {{fakultas}}\n"
    "\n"
    "Menerangkan bahwa:"
)

_PENUTUP_STANDAR = (
    "Demikian surat ini dibuat dengan sebenarnya, untuk digunakan "
    "sebagaimana mestinya."
)

# (kode, nama, kategori, isi surat)
_TEMPLATE_SURAT_BAWAAN = [
    ("SKAK", "Surat Keterangan Aktif Kuliah", "Keterangan",
     "Mahasiswa tersebut adalah mahasiswa aktif Jurusan/Program Studi "
     "{{prodi}}, {{fakultas}}, yang terdaftar pada Semester {{semester}} dan "
     "sedang menjalani proses perkuliahan pada semester berjalan. Surat "
     "keterangan ini diterbitkan untuk memenuhi keperluan administrasi "
     "mahasiswa yang bersangkutan."),
    ("SIP", "Surat Izin Penelitian & Riset", "Izin",
     "Jurusan/Program Studi {{prodi}}, {{fakultas}} memberikan izin kepada "
     "mahasiswa tersebut untuk melaksanakan penelitian dan pengambilan data "
     "akademis dalam rangka menyelesaikan tugas akhir, dengan tetap "
     "memperhatikan peraturan dan etika penelitian yang berlaku di lokasi "
     "penelitian."),
    ("SKM", "Surat Keterangan Mahasiswa", "Keterangan",
     "Mahasiswa tersebut adalah benar mahasiswa Jurusan/Program Studi "
     "{{prodi}}, {{fakultas}}, berstatus aktif dan memiliki kelakuan baik di "
     "lingkungan kampus. Surat keterangan ini diterbitkan untuk keperluan "
     "administrasi yang bersangkutan."),
    ("SAP", "Surat Pelayanan Administratif", "Pelayanan",
     "Surat pengantar ini diterbitkan sebagai dokumen pelayanan administratif "
     "kemahasiswaan terintegrasi bagi mahasiswa Jurusan/Program Studi "
     "{{prodi}}, {{fakultas}}, untuk dipergunakan sesuai kebutuhan layanan "
     "yang dituju."),
]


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
        kop_baris=list(KOP_UHO_FMIPA),
        format_nomor="{seq}/DST/UN29.12.2/DT.02.01/{tahun}",
        tempat_surat="Kendari",
        pembuka=_PEMBUKA_YANG_BERTANDA_TANGAN,
        isi_template=(
            "Mahasiswa tersebut benar-benar telah melaksanakan semua "
            "kewajibannya dan telah di yudisium dengan nomor SK: "
            "{{field.sk_nomor}}, tanggal {{field.sk_tanggal}}, sehingga "
            "dinyatakan bebas akademik dan dapat didaftarkan sebagai wisudawan."
        ),
        penutup=_PENUTUP_STANDAR,
        tanda_tangan_path=None,
        tampilkan_tabel_mahasiswa=True,
        custom_fields=[
            {"key": "sk_nomor", "label": "Nomor SK Yudisium", "tipe": "text", "wajib": True},
            {"key": "sk_tanggal", "label": "Tanggal SK Yudisium", "tipe": "date", "wajib": True},
        ],
        aktif=True,
        untuk_mahasiswa=True,
        bisa_via_bot=False,
        **PENANDATANGAN_WADEK_AKADEMIK,
    ))
    db.commit()
    return True


def seed_template_surat_bawaan(db) -> list[str]:
    """Buat 4 master template surat bawaan kalau belum ada. Return kode yang baru dibuat."""
    dibuat: list[str] = []
    for kode, nama, kategori, isi in _TEMPLATE_SURAT_BAWAAN:
        sudah_ada = db.query(SuratTemplate).filter(SuratTemplate.kode == kode).first()
        if sudah_ada:
            continue
        db.add(SuratTemplate(
            kode=kode,
            nama=nama,
            kategori=kategori,
            judul=nama.upper(),
            kop_baris=list(KOP_UHO_FMIPA),
            format_nomor="{seq}/{kode}/UN29.12.2/DT.02.01/{tahun}",
            tempat_surat="Kendari",
            pembuka=_PEMBUKA_YANG_BERTANDA_TANGAN,
            isi_template=isi,
            penutup=_PENUTUP_STANDAR,
            tanda_tangan_path=None,
            tampilkan_tabel_mahasiswa=True,
            custom_fields=[],
            aktif=True,
            untuk_mahasiswa=True,
            bisa_via_bot=True,
            **PENANDATANGAN_WADEK_AKADEMIK,
        ))
        dibuat.append(kode)
    if dibuat:
        db.commit()
    return dibuat
