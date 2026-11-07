"""Helper pencatatan & penerbitan surat berbasis master template.

Semua surat (bawaan maupun custom) kini lahir dari master template
(`surat_template`) — PDF dibuat oleh `surat_service.generate_custom_pdf`
dan catatannya masuk `surat_terbit` dengan `template_id` terisi.
"""

from app.models import SuratStatus, SuratTerbit


def catat_surat_template(
    db,
    mahasiswa,
    template,
    nomor_surat: str,
    nama_file: str,
    path_file: str,
    issued_by: int | None = None,
    kanal: str = "Web",
    jenis_bawaan: str | None = None,
) -> SuratTerbit:
    """Tambahkan record riwayat surat berbasis master template (belum commit)."""
    data_mahasiswa = {
        "nim": getattr(mahasiswa, "nim", ""),
        "nama": getattr(mahasiswa, "nama", ""),
        "prodi": (
            mahasiswa.program_studi.nama_prodi
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "fakultas": (
            mahasiswa.program_studi.fakultas
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
    }

    surat = SuratTerbit(
        template_id=getattr(template, "id", None),
        mahasiswa_id=getattr(mahasiswa, "id", None),
        template_kode=getattr(template, "kode", "SURAT"),
        judul=getattr(template, "judul", "") or getattr(template, "nama", "Surat"),
        nomor_surat=nomor_surat,
        data_json={
            "jenis_surat": str(jenis_bawaan) if jenis_bawaan else None,
            "kanal": kanal,
            "mahasiswa": data_mahasiswa,
            "file_url": "",  # file privat → unduh lewat route ber-auth
        },
        file_name=nama_file,
        file_path=path_file,
        issued_by=issued_by,
        status=SuratStatus.issued,
    )
    db.add(surat)
    return surat


def terbitkan_surat_bawaan(
    db,
    mahasiswa,
    kode_jenis: str,
    issued_by: int | None = None,
    kanal: str = "Web",
) -> SuratTerbit:
    """Terbitkan surat bawaan (jenis 1-4) dari master template-nya.

    Semua kanal (web mahasiswa, web admin, bot WhatsApp) memakai fungsi ini
    supaya PDF selalu konsisten dengan Master Template: kop, nomor otomatis,
    penandatangan, logo kampus, dan gambar tanda tangan.

    Raise ValueError kalau template untuk jenis tersebut tidak ada / nonaktif."""
    from app.models import SuratTemplate
    from app.surat_catalog import JENIS_SURAT_MAP
    from app.surat_service import generate_custom_pdf, nomor_surat_otomatis

    kode_jenis = str(kode_jenis or "1")
    meta = JENIS_SURAT_MAP.get(kode_jenis, JENIS_SURAT_MAP["1"])

    data_mahasiswa = {
        "nim": getattr(mahasiswa, "nim", ""),
        "nama": getattr(mahasiswa, "nama", ""),
        "prodi": (
            mahasiswa.program_studi.nama_prodi
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "fakultas": (
            mahasiswa.program_studi.fakultas
            if getattr(mahasiswa, "program_studi", None)
            else ""
        ),
        "semester": str(getattr(mahasiswa, "semester", "") or ""),
        "tempat_lahir": getattr(mahasiswa, "tempat_lahir", "") or "",
        "tanggal_lahir": getattr(mahasiswa, "tanggal_lahir", "") or "",
        "alamat": getattr(mahasiswa, "alamat", "") or "",
    }

    template = (
        db.query(SuratTemplate)
        .filter(
            SuratTemplate.kode == meta["singkat"],
            SuratTemplate.aktif.is_(True),
        )
        .first()
    )

    if template is None:
        raise ValueError(
            f"Template surat '{meta['singkat']}' tidak ditemukan atau nonaktif."
        )

    nomor = nomor_surat_otomatis(db, template)
    nama_file, path_file = generate_custom_pdf(
        template, data_mahasiswa, custom_fields={}, nomor_surat=nomor,
        tanggal_surat=None,
    )
    surat = catat_surat_template(
        db, mahasiswa, template, nomor, nama_file, path_file,
        issued_by=issued_by, kanal=kanal, jenis_bawaan=kode_jenis,
    )
    db.commit()
    db.refresh(surat)
    return surat
