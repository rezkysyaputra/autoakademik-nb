"""Reset total data & seed dummy baru sesuai sistem terbaru (tema UHO FMIPA).

Dipakai sekali untuk merapikan data lama:
- Hapus: surat_terbit, pesan_chat, permintaan_perbaikan, session_chat,
  mahasiswa, program_studi, user mahasiswa (akun admin dipertahankan),
  dan master template surat (di-seed ulang otomatis saat startup).
- Buat: 5 prodi FMIPA, 6 mahasiswa dummy + akun login, sesi chat + transkrip
  demo, contoh permintaan perbaikan, dan beberapa riwayat surat sungguhan
  (PDF benar-benar diterbitkan lewat master template).

Jalankan di dalam container: docker compose exec web_api python scripts/seed_data_dummy.py
"""

import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import (
    Mahasiswa, PermintaanPerbaikan, PerbaikanStatus, PesanChat,
    ProgramStudi, SessionChat, SuratTemplate, SuratTerbit,
    User, UserRole,
)
from app.auth import hash_password
from app.branding import BRANDING_DIR
from app.surat_history import terbitkan_surat_bawaan
from app.surat_seed import seed_template_bebas_akademik, seed_template_surat_bawaan


FAKULTAS_FMIPA = "Fakultas Matematika dan Ilmu Pengetahuan Alam"

PRODI_FMIPA = [
    "Matematika",
    "Ilmu Komputer",
    "Biologi",
    "Kimia",
    "Fisika",
]

# (nim, nama, prodi, semester, no_hp, wa_id, alamat, email, status)
MAHASISWA_DUMMY = [
    ("F1A122025", "Rizky Andryani", "Matematika", 7, "628510000000001", "628510000000001@c.us",
     "Jl. H.E.A Mokodompit No. 12, Kendari", "rizky.andryani@student.uho.ac.id", True),
    ("F1A122001", "Andi Pratama", "Ilmu Komputer", 7, "628510000000002", "628510000000002@c.us",
     "Jl. Laute No. 45, Kendari", "andi.pratama@student.uho.ac.id", True),
    ("F1C122014", "Siti Rahmawati", "Biologi", 5, "628510000000003", "628510000000003@c.us",
     "Jl. Gandasali No. 8, Kendari", "siti.rahmawati@student.uho.ac.id", True),
    ("F1B122018", "Budi Santoso", "Kimia", 5, "628510000000004", "628510000000004@c.us",
     "Jl. Pohon P Linda No. 3, Kendari", "budi.santoso@student.uho.ac.id", True),
    ("F1D122030", "Nurul Fadilah", "Fisika", 3, "628510000000005", "628510000000005@c.us",
     "Jl. Taman Cempaka No. 21, Kendari", "nurul.fadilah@student.uho.ac.id", True),
    ("F1A121011", "Dewi Lestari", "Matematika", 9, "628510000000006", "628510000000006@c.us",
     "Jl. Bugis No. 9, Kendari", "dewi.lestari@student.uho.ac.id", True),
]

# Transkrip demo per mahasiswa (pengirim, isi) — state sesi mengikuti akhir transkrip
TRANSKRIP_DEMO = {
    "F1A122001": (  # Validasi Data Diri — menunggu konfirmasi
        ("mahasiswa", "halo min mau minta surat aktif kuliah"),
        ("bot", "Halo Andi Pratama! Selamat datang di Pelayanan Administrasi Akademik Kemahasiswaan AutoAkademik-NB.\n\nData Mahasiswa Anda:\n• NIM: F1A122001\n• Nama: Andi Pratama\n• Prodi: Ilmu Komputer\n\nLayanan Surat yang Anda pilih:\n👉 Surat Keterangan Aktif Kuliah\n\nLayanan Surat tersedia:\n1. Surat Keterangan Aktif Kuliah\n2. Surat Izin Penelitian & Riset\n3. Surat Keterangan Mahasiswa\n4. Surat Pelayanan Administratif\n\nBalas dengan kode (1-4) atau ketik nama suratnya untuk memilih.\n\nApakah data diri Anda di atas sudah sesuai/benar? (Ketik 'benar' / 'sesuai' untuk penerbitan surat, atau ketik perbaikan jika ada kesalahan data)."),
    ),
    "F1B122018": (  # Selesai — PDF sudah terbit
        ("mahasiswa", "min, minta surat keterangan mahasiswa dong"),
        ("bot", "Halo Budi Santoso! Selamat datang di Pelayanan Administrasi Akademik Kemahasiswaan AutoAkademik-NB.\n\nData Mahasiswa Anda:\n• NIM: F1B122018\n• Nama: Budi Santoso\n• Prodi: Kimia\n\nLayanan Surat yang Anda pilih:\n👉 Surat Keterangan Mahasiswa\n\nApakah data diri Anda sudah sesuai? Ketik 'benar' untuk menerbitkan surat."),
        ("mahasiswa", "benar"),
        ("bot", "Surat Keterangan Mahasiswa Anda telah diterbitkan secara otomatis oleh Sistem AutoAkademik-NB.\n📄 surat_ket_F1B122018.pdf"),
    ),
    "F1C122014": (  # Koreksi Data — menunggu admin
        ("mahasiswa", "halo min, tanggal lahir saya salah"),
        ("bot", "Permintaan perbaikan data Anda telah dicatat oleh sistem. Petugas admin akademik akan segera meninjau dan memperbarui data Anda."),
    ),
}

STATE_AKHIR_TRANSCRIP = {
    "F1A122001": ("Validasi Data Diri", "1"),
    "F1B122018": ("Selesai", None),
    "F1C122014": ("Koreksi Data", None),
}

# Riwayat surat dummy: (nim, kode_jenis, kanal)
RIWAYAT_DUMMY = [
    ("F1A122025", "1", "WhatsApp"),
    ("F1A122025", "3", "Web"),
    ("F1A122001", "1", "Web"),
    ("F1C122014", "2", "WhatsApp"),
    ("F1B122018", "3", "WhatsApp"),
    ("F1A121011", "4", "Web"),
]


def bersihkan(db) -> None:
    """Hapus semua data transaksional + mahasiswa + template (admin dipertahankan)."""
    print("[1/4] Menghapus data lama...")
    db.query(SuratTerbit).delete(synchronize_session=False)
    db.query(PesanChat).delete(synchronize_session=False)
    db.query(PermintaanPerbaikan).delete(synchronize_session=False)
    db.query(SessionChat).delete(synchronize_session=False)
    db.query(Mahasiswa).delete(synchronize_session=False)
    db.query(User).filter(User.role != UserRole.admin).delete(synchronize_session=False)
    db.query(ProgramStudi).delete(synchronize_session=False)

    # Template surat lama dihapus → di-seed ulang startup (format UHO baru)
    for template in db.query(SuratTemplate).all():
        if template.tanda_tangan_path and os.path.exists(template.tanda_tangan_path):
            try:
                os.remove(template.tanda_tangan_path)
            except OSError:
                pass
    db.query(SuratTemplate).delete(synchronize_session=False)

    # Sisa gambar tanda tangan di storage/branding
    if os.path.isdir(BRANDING_DIR):
        for nama in os.listdir(BRANDING_DIR):
            if nama.startswith("ttd_"):
                try:
                    os.remove(os.path.join(BRANDING_DIR, nama))
                except OSError:
                    pass

    db.commit()
    print("      Data lama bersih (akun admin dipertahankan).")


def seed_prodi_dan_mahasiswa(db) -> dict[str, Mahasiswa]:
    print("[1b] Seed ulang master template surat (format UHO FMIPA)...")
    if seed_template_bebas_akademik(db):
        print("      BEBAS_AKADEMIK dibuat.")
    kode_baru = seed_template_surat_bawaan(db)
    print(f"      Template bawaan dibuat: {', '.join(kode_baru) if kode_baru else '(sudah ada)'}")

    print("[2/4] Membuat prodi FMIPA + mahasiswa dummy...")
    prodi_map = {}
    for nama in PRODI_FMIPA:
        prodi = ProgramStudi(nama_prodi=nama, fakultas=FAKULTAS_FMIPA)
        db.add(prodi)
        db.flush()
        prodi_map[nama] = prodi

    admin = db.query(User).filter(User.role == UserRole.admin).first()
    hasil = {}
    for nim, nama, prodi, semester, no_hp, wa_id, alamat, email, status_mhs in MAHASISWA_DUMMY:
        if db.query(User).filter(User.username == nim).first() is None:
            db.add(User(username=nim, password=hash_password("mahasiswa123"),
                        role=UserRole.mahasiswa, nim=nim))
        mhs = Mahasiswa(
            nim=nim, nama=nama,
            tempat_lahir="Kendari",
            tanggal_lahir=date(2003, 11, 27) if nim == "F1A122025" else date(2004, 3, 21),
            program_studi_id=prodi_map[prodi].id,
            semester=semester, alamat=alamat, email=email,
            no_hp=no_hp, wa_id=wa_id, status_mahasiswa=status_mhs,
        )
        db.add(mhs)
        db.flush()
        hasil[nim] = mhs
    db.commit()
    print(f"      {len(hasil)} mahasiswa + akun portal siap (password: mahasiswa123).")
    return hasil


def seed_sesi_dan_pesan(db, mahasiswa_map) -> None:
    print("[3/4] Membuat sesi chatbot + transkrip demo...")
    dasar = datetime.now().replace(second=0, microsecond=0)
    for nim, transkrip in TRANSKRIP_DEMO.items():
        mhs = mahasiswa_map[nim]
        state, field_update = STATE_AKHIR_TRANSCRIP[nim]
        sesi = SessionChat(wa_id=mhs.wa_id, state=state, field_update=field_update)
        db.add(sesi)
        db.flush()

        jumlah = len(transkrip)
        for indeks, (pengirim, isi) in enumerate(transkrip):
            db.add(PesanChat(
                wa_id=mhs.wa_id, pengirim=pengirim, isi=isi,
                tipe="file" if "📄" in isi else "teks",
                created_at=dasar - timedelta(minutes=(jumlah - indeks) * 3),
            ))
    # Sesi kosong untuk mahasiswa lain (state Awal)
    for nim in ("F1A122025", "F1D122030", "F1A121011"):
        db.add(SessionChat(wa_id=mahasiswa_map[nim].wa_id, state="Awal"))
    db.commit()
    print(f"      {len(TRANSKRIP_DEMO)} transkrip + sesi Awal dibuat.")


def seed_perbaikan(db, mahasiswa_map) -> None:
    print("[4a] Membuat contoh permintaan perbaikan...")
    dasar = datetime.now().replace(second=0, microsecond=0)
    db.add(PermintaanPerbaikan(
        wa_id=mahasiswa_map["F1D122030"].wa_id,
        pesan_perbaikan="Tanggal lahir saya seharusnya 12 Maret 2004, bukan 21 Maret.",
        status=PerbaikanStatus.pending,
        created_at=dasar - timedelta(hours=2),
    ))
    db.add(PermintaanPerbaikan(
        wa_id=mahasiswa_map["F1A121011"].wa_id,
        pesan_perbaikan="[NAMA] Ejaan nama benar: Dewi Lestari.",
        status=PerbaikanStatus.selesai,
        created_at=dasar - timedelta(days=2),
    ))
    db.commit()


def seed_riwayat_surat(db, mahasiswa_map) -> None:
    print("[4b] Menerbitkan riwayat surat dummy via master template...")
    admin = db.query(User).filter(User.role == UserRole.admin).first()
    kanal_map = {"Web": "Web", "WhatsApp": "WhatsApp"}
    for nim, kode_jenis, kanal in RIWAYAT_DUMMY:
        terbitkan_surat_bawaan(
            db, mahasiswa_map[nim], kode_jenis,
            issued_by=admin.id if admin else None,
            kanal=kanal_map[kanal],
        )
    jumlah = db.query(SuratTerbit).count()
    print(f"      {jumlah} surat tercatat di riwayat (PDF asli dari master template).")


def main():
    db = SessionLocal()
    try:
        bersihkan(db)
        mahasiswa_map = seed_prodi_dan_mahasiswa(db)
        seed_sesi_dan_pesan(db, mahasiswa_map)
        seed_perbaikan(db, mahasiswa_map)
        seed_riwayat_surat(db, mahasiswa_map)
        print("\nSEED DATA DUMMY SELESAI ✅")
        print("  Login admin : admin / admin123")
        print("  Login mhs   : F1A122025 / mahasiswa123 (misal)")
        print("  Semua layanan siap — buka http://localhost:8000")
    finally:
        db.close()


if __name__ == "__main__":
    main()
