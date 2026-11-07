"""Pydantic schema untuk request/response body endpoint API publik.

Dipakai sebagai tipe opsional di router (juga menerima query params).
"""

from typing import Optional
from pydantic import BaseModel


# ---------- Machine Learning ----------

class PredictRequest(BaseModel):
    text: str


class PredictResponse(BaseModel):
    intent: str


# ---------- Generate PDF ----------

class GeneratePDFRequest(BaseModel):
    nim: Optional[str] = None
    wa_id: Optional[str] = None
    jenis_surat: Optional[str] = None  # 1 Aktif Kuliah, 2 Izin Penelitian, 3 Keterangan Mahasiswa, 4 Pelayanan Administratif


# ---------- Sesi Chatbot ----------

class SessionStateRequest(BaseModel):
    wa_id: str


class SessionStateResponse(BaseModel):
    state: str


class UpdateStateRequest(BaseModel):
    wa_id: str
    state: str


class RecordPerbaikanRequest(BaseModel):
    wa_id: str
    pesan_perbaikan: str


# ---------- Akun / Mahasiswa (referensi, tidak dipakai langsung oleh router) ----------

class UserLoginRequest(BaseModel):
    username: str
    password: str


class UserCreateRequest(BaseModel):
    username: str
    password: str
    role: str = "mahasiswa"
    nim: Optional[str] = None


class UserUpdateRequest(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    role: Optional[str] = None
    nim: Optional[str] = None


class MahasiswaEditRequest(BaseModel):
    nama: str
    tempat_lahir: Optional[str] = None
    tanggal_lahir: Optional[str] = None
    program_studi_id: Optional[int] = None
    semester: Optional[int] = None
    alamat: Optional[str] = None
    email: Optional[str] = None
    no_hp: str
    wa_id: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str