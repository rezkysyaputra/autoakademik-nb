"""Model ORM (SQLAlchemy) + enum.

Tabel:
- program_studi: daftar program studi + fakultas
- users: akun login (admin / mahasiswa)
- mahasiswa: profil mahasiswa + wa_id (JID untuk chatbot)
- session_chat: state mesin chatbot per wa_id (primary key = wa_id)
- permintaan_perbaikan: catatan permintaan perbaikan data dari WA
- surat_template: master template surat custom (kop, isi, pejabat, custom field)
- surat_terbit: riwayat penerbitan surat custom (snapshot data + file PDF)
"""

import enum
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, Date, DateTime, ForeignKey,
    Enum as SQLEnum, JSON, func,
)
from sqlalchemy.orm import relationship

from app.database import Base


# ---------- Enum ----------

class UserRole(str, enum.Enum):
    admin = "admin"
    mahasiswa = "mahasiswa"


class PerbaikanStatus(str, enum.Enum):
    pending = "pending"
    selesai = "selesai"


class SuratStatus(str, enum.Enum):
    issued = "issued"
    revoked = "revoked"


# ---------- Tabel ----------

class ProgramStudi(Base):
    __tablename__ = "program_studi"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nama_prodi = Column(String(100), nullable=False)
    fakultas = Column(String(100), nullable=False)

    mahasiswa_list = relationship("Mahasiswa", back_populates="program_studi")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nim = Column(String(20), unique=True, nullable=True)  # null untuk admin
    username = Column(String(50), unique=True, nullable=False)
    password = Column(String(255), nullable=False)
    role = Column(SQLEnum(UserRole), default=UserRole.mahasiswa)
    created_at = Column(DateTime, server_default=func.now())


class Mahasiswa(Base):
    __tablename__ = "mahasiswa"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nim = Column(String(20), unique=True, nullable=False)
    nama = Column(String(100), nullable=False)
    tempat_lahir = Column(String(50), nullable=True)
    tanggal_lahir = Column(Date, nullable=True)
    program_studi_id = Column(Integer, ForeignKey("program_studi.id", ondelete="SET NULL"), nullable=True)
    semester = Column(Integer, nullable=True)
    alamat = Column(Text, nullable=True)
    email = Column(String(100), nullable=True)
    no_hp = Column(String(20), nullable=False)
    status_mahasiswa = Column(Boolean, default=True)
    wa_id = Column(String(50), unique=True, nullable=True)  # JID untuk chatbot (bisa @c.us atau @lid)

    program_studi = relationship("ProgramStudi", back_populates="mahasiswa_list")


class SessionChat(Base):
    __tablename__ = "session_chat"

    wa_id = Column(String(50), primary_key=True)  # PK = wa_id (lookup by JID)
    state = Column(String(50), default="Awal")    # Awal / Validasi Data Diri / Pilih Surat / Koreksi Data / Selesai
    field_update = Column(String(100), nullable=True)  # kode master template surat yang dipilih
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class PesanChat(Base):
    """Log isi percakapan WhatsApp (mahasiswa ↔ bot) untuk panel chat admin."""
    __tablename__ = "pesan_chat"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    wa_id = Column(String(50), nullable=False, index=True)
    pengirim = Column(String(20), nullable=False)      # 'mahasiswa' / 'bot'
    isi = Column(Text, nullable=False)
    tipe = Column(String(20), default="teks")          # 'teks' / 'file'
    created_at = Column(DateTime, server_default=func.now())


class PermintaanPerbaikan(Base):
    __tablename__ = "permintaan_perbaikan"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    wa_id = Column(String(50), nullable=False, index=True)
    pesan_perbaikan = Column(Text, nullable=False)
    status = Column(SQLEnum(PerbaikanStatus), default=PerbaikanStatus.pending)
    created_at = Column(DateTime, server_default=func.now())


class SuratTemplate(Base):
    """Master template surat custom yang dikelola admin.

    Isi surat mendukung placeholder: {{nama}}, {{nim}}, {{prodi}}, {{fakultas}},
    {{semester}}, {{tempat_lahir}}, {{tanggal_lahir}}, {{alamat}}, {{email}},
    {{no_hp}}, {{nomor_surat}}, {{tanggal_surat}}, {{tempat_surat}},
    {{penandatangan_nama}}, {{penandatangan_nip}}, {{penandatangan_pangkat_gol}},
    {{penandatangan_jabatan}}, dan custom field {{field.<key>}}.
    """

    __tablename__ = "surat_template"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    kode = Column(String(50), unique=True, nullable=False, index=True)
    nama = Column(String(150), nullable=False)
    kategori = Column(String(50), nullable=True)

    judul = Column(String(200), nullable=False)
    kop_baris = Column(JSON, nullable=True)  # list[str] baris kop surat

    format_nomor = Column(String(150), nullable=True)  # {seq}, {tahun}, {kode}
    tempat_surat = Column(String(100), nullable=True)

    pembuka = Column(Text, nullable=True)
    isi_template = Column(Text, nullable=True)
    penutup = Column(Text, nullable=True)

    penandatangan_nama = Column(String(150), nullable=True)
    penandatangan_nip = Column(String(50), nullable=True)
    penandatangan_pangkat_gol = Column(String(100), nullable=True)
    penandatangan_jabatan = Column(String(150), nullable=True)
    penandatangan_atas_nama = Column(String(100), nullable=True)  # mis. "a.n. Dekan"
    tanda_tangan_path = Column(String(255), nullable=True)  # gambar scan tanda tangan (storage/branding/)

    tampilkan_tabel_mahasiswa = Column(Boolean, default=True)
    custom_fields = Column(JSON, nullable=True)  # list[dict] key/label/tipe/wajib

    aktif = Column(Boolean, default=True, nullable=False)
    untuk_mahasiswa = Column(Boolean, default=False)  # disiapkan untuk fase lanjutan
    bisa_via_bot = Column(Boolean, default=False)     # disiapkan untuk fase lanjutan

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    terbitan = relationship("SuratTerbit", back_populates="template")


class SuratTerbit(Base):
    """Riwayat penerbitan surat custom (immutable snapshot + lokasi file PDF)."""

    __tablename__ = "surat_terbit"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    template_id = Column(Integer, ForeignKey("surat_template.id", ondelete="SET NULL"), nullable=True)
    mahasiswa_id = Column(Integer, ForeignKey("mahasiswa.id", ondelete="SET NULL"), nullable=True)

    template_kode = Column(String(50), nullable=False)
    judul = Column(String(200), nullable=False)
    nomor_surat = Column(String(150), nullable=False, index=True)

    data_json = Column(JSON, nullable=True)  # snapshot data mahasiswa + custom field
    file_name = Column(String(200), nullable=False)
    file_path = Column(String(500), nullable=False)

    issued_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(SQLEnum(SuratStatus), default=SuratStatus.issued)
    created_at = Column(DateTime, server_default=func.now())

    template = relationship("SuratTemplate", back_populates="terbitan")
    mahasiswa = relationship("Mahasiswa")
    penerbit = relationship("User", foreign_keys=[issued_by])