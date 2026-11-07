"""Model ORM (SQLAlchemy) + enum.

Tabel:
- program_studi: daftar program studi + fakultas
- users: akun login (admin / mahasiswa)
- mahasiswa: profil mahasiswa + wa_id (JID untuk chatbot)
- session_chat: state mesin chatbot per wa_id (primary key = wa_id)
- permintaan_perbaikan: catatan permintaan perbaikan data dari WA
"""

import enum
from sqlalchemy import Column, Integer, String, Text, Boolean, Date, DateTime, ForeignKey, Enum as SQLEnum, func
from sqlalchemy.orm import relationship

from app.database import Base


# ---------- Enum ----------

class UserRole(str, enum.Enum):
    admin = "admin"
    mahasiswa = "mahasiswa"


class PerbaikanStatus(str, enum.Enum):
    pending = "pending"
    selesai = "selesai"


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
    state = Column(String(50), default="Awal")    # Awal / Validasi Data Diri / Koreksi Data / Selesai
    field_update = Column(String(100), nullable=True)  # kode jenis surat yang dipilih
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class PermintaanPerbaikan(Base):
    __tablename__ = "permintaan_perbaikan"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    wa_id = Column(String(50), nullable=False, index=True)
    pesan_perbaikan = Column(Text, nullable=False)
    status = Column(SQLEnum(PerbaikanStatus), default=PerbaikanStatus.pending)
    created_at = Column(DateTime, server_default=func.now())