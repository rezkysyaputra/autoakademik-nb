"""Seed 2 master template surat resmi UHO FMIPA sesuai contoh di folder surat/:
1. BEBAS_AKADEMIK (Surat Keterangan Bebas Akademik)
2. SKL (Surat Keterangan Lulus)
"""

from app.models import SuratTemplate, SuratTerbit


KODE_TEMPLATE_BEBAS_AKADEMIK = "BEBAS_AKADEMIK"
KODE_TEMPLATE_SKL = "SKL"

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
    "penandatangan_atas_nama": "a.n. Dekan",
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


def _definisi_dua_template() -> list[dict]:
    """Definisi tepat 2 template surat dari folder surat/."""
    return [
        {
            "kode": KODE_TEMPLATE_BEBAS_AKADEMIK,
            "nama": "Surat Keterangan Bebas Akademik",
            "kategori": "Keterangan",
            "judul": "SURAT KETERANGAN BEBAS AKADEMIK",
            "kop_baris": list(KOP_UHO_FMIPA),
            "format_nomor": "{seq}/DST/UN29.12.2/DT.02.01/{tahun}",
            "tempat_surat": "Kendari",
            "pembuka": _PEMBUKA_YANG_BERTANDA_TANGAN,
            "isi_template": (
                "Mahasiswa tersebut benar-benar telah melaksanakan semua "
                "kewajibannya dan telah di yudisium dengan nomor SK: "
                "{{field.sk_nomor}}, tanggal {{field.sk_tanggal}}, sehingga "
                "dinyatakan bebas akademik dan dapat didaftarkan sebagai wisudawan."
            ),
            "penutup": _PENUTUP_STANDAR,
            "tanda_tangan_path": None,
            "tampilkan_tabel_mahasiswa": True,
            "tabel_mahasiswa_field": ["nama", "ttl", "nim", "prodi", "fakultas"],
            "custom_fields": [
                {"key": "sk_nomor", "label": "Nomor SK Yudisium", "tipe": "text", "wajib": True},
                {"key": "sk_tanggal", "label": "Tanggal SK Yudisium", "tipe": "date", "wajib": True},
            ],
            "aktif": True,
            "untuk_mahasiswa": False,
            "bisa_via_bot": True,
            **PENANDATANGAN_WADEK_AKADEMIK,
        },
        {
            "kode": KODE_TEMPLATE_SKL,
            "nama": "Surat Keterangan Lulus",
            "kategori": "Keterangan",
            "judul": "SURAT KETERANGAN LULUS",
            "kop_baris": list(KOP_UHO_FMIPA),
            "format_nomor": "{seq}/DST/UN29.12.2/AL.02.01/{tahun}",
            "tempat_surat": "Kendari",
            "pembuka": _PEMBUKA_YANG_BERTANDA_TANGAN,
            "isi_template": (
                "Mahasiswa tersebut benar telah menyelesaikan seluruh proses akademik "
                "dan dinyatakan LULUS berdasarkan Surat Keputusan Yudisium Nomor: "
                "{{field.sk_nomor}}, tanggal {{field.sk_tanggal}}."
            ),
            "penutup": _PENUTUP_STANDAR,
            "tanda_tangan_path": None,
            "tampilkan_tabel_mahasiswa": True,
            "tabel_mahasiswa_field": ["nama", "ttl", "nim", "prodi", "fakultas"],
            "custom_fields": [
                {"key": "jenis_kelamin", "label": "Jenis Kelamin", "tipe": "text", "wajib": False},
                {"key": "ipk", "label": "IPK", "tipe": "text", "wajib": False},
                {"key": "predikat", "label": "Predikat", "tipe": "text", "wajib": False},
                {"key": "lama_studi", "label": "Lama Studi", "tipe": "text", "wajib": False},
                {"key": "sk_nomor", "label": "Nomor SK Yudisium", "tipe": "text", "wajib": True},
                {"key": "sk_tanggal", "label": "Tanggal SK Yudisium", "tipe": "date", "wajib": True},
            ],
            "aktif": True,
            "untuk_mahasiswa": False,
            "bisa_via_bot": True,
            **PENANDATANGAN_WADEK_AKADEMIK,
        },
    ]


def seed_dua_template_surat(db) -> list[str]:
    """Pastikan hanya 2 template resmi (BEBAS_AKADEMIK & SKL) yang aktif di DB."""
    kode_resmi = {KODE_TEMPLATE_BEBAS_AKADEMIK, KODE_TEMPLATE_SKL}

    # Bersihkan template lama: hapus yang belum pernah dipakai, nonaktifkan yang sudah punya riwayat
    for tpl in db.query(SuratTemplate).filter(~SuratTemplate.kode.in_(kode_resmi)).all():
        dipakai = db.query(SuratTerbit).filter(SuratTerbit.template_id == tpl.id).first()
        if dipakai:
            tpl.aktif = False
            tpl.untuk_mahasiswa = False
            tpl.bisa_via_bot = False
        else:
            db.delete(tpl)

    dibuat: list[str] = []
    for data in _definisi_dua_template():
        existing = db.query(SuratTemplate).filter(SuratTemplate.kode == data["kode"]).first()
        if existing:
            for k, v in data.items():
                setattr(existing, k, v)
        else:
            db.add(SuratTemplate(**data))
            dibuat.append(data["kode"])

    db.commit()
    return dibuat
