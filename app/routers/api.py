"""Router API publik untuk n8n (endpoint tanpa sesi login).

Berisi:
- Prediksi intent (Model 1 & Model 2)
- Manajemen sesi chatbot (get / update state)
- Sapaan / Penerbitan PDF / Catat permintaan perbaikan data
- Pembuatan surat PDF + kirim ke WhatsApp via WAHA
"""

import json
import urllib.request
from typing import Optional
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    PredictRequest, PredictResponse, GeneratePDFRequest,
    SessionStateRequest, SessionStateResponse, UpdateStateRequest, RecordPerbaikanRequest
)
from app.ml_service import ml_service
from app.pdf_generator import generate_surat_pdf
from app.models import Mahasiswa, SessionChat, PermintaanPerbaikan, PerbaikanStatus


router = APIRouter(prefix="/api/v1", tags=["API AutoAkademik"])

# JID default bot (dipakai kalau pesan masuk tanpa wa_id)
DEFAULT_BOT_JID = "6285177450629@c.us"

# Daftar kata kunci lokal untuk deteksi intent konfirmasi / koreksi tanpa tanya model
# (model Naive Bayes sering keliru pada kalimat panjang yang mengandung dua jenis kata)
KONFIRMASI_KEYWORDS = ["benar", "iya", "ya", "sesuai", "betul", "bener", "ok", "oke", "sudah benar", "udah benar"]
KOREKSI_KEYWORDS = ["salah", "ganti", "ubah", "perbaiki", "koreksi", "beda", "keliru", "tidak benar", "belum benar"]


# ---------- Helper: Format & lookup ----------

def format_jid(nomor_wa: str) -> str:
    """Normalisasi nomor WA ke format JID resmi.
    - Input kosong → JID bot default
    - Input sudah JID (@c.us / @lid) → kembalikan apa adanya
    - Input nomor polos (08xx / 628xx) → format 628xx@c.us
    """
    if not nomor_wa:
        return DEFAULT_BOT_JID
    if "@" in nomor_wa:
        return nomor_wa
    digits = "".join(filter(str.isdigit, nomor_wa))
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    return f"{digits}@c.us"


def jid_balasan(nomor_wa: str) -> str:
    """JID tujuan balasan: pakai JID pengirim apa adanya supaya WAHA sampai ke user yang sama."""
    return format_jid(nomor_wa) if nomor_wa else DEFAULT_BOT_JID


def cari_mahasiswa(db: Session, nomor_wa: str):
    """Cari mahasiswa berdasarkan wa_id (LID atau nomor telepon).
    Urutan cek: 1) exact match wa_id, 2) fallback LIKE no_hp.
    """
    raw = nomor_wa or ""
    mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.wa_id == raw).first()
    if mahasiswa:
        return mahasiswa
    digits = "".join(filter(str.isdigit, raw))
    if not digits:
        return None
    short = digits[2:] if digits.startswith("62") else (digits[1:] if digits.startswith("0") else digits)
    if len(short) < 8:
        return None
    return db.query(Mahasiswa).filter(
        Mahasiswa.no_hp.contains(short) | Mahasiswa.no_hp.contains(digits)
    ).first()


def deteksi_jenis_surat(teks: str) -> str:
    """Deteksi kode jenis surat dari teks (kalau model preprocessor hilangkan angka).
    Default ke '1' (Surat Aktif Kuliah) kalau tidak ada kecocokan."""
    if not teks:
        return "1"
    t = teks.lower()
    if "2" in t or "bebas" in t or "pustaka" in t or "penelitian" in t or "riset" in t:
        return "2"
    if "3" in t or "beasiswa" in t or "rekomendasi" in t or "keterangan" in t:
        return "3"
    if "4" in t or "admin" in t or "layanan" in t or "pelayanan" in t:
        return "4"
    return "1"


def judul_jenis_surat(kode: str) -> str:
    """Mapping kode jenis surat → judul lengkap."""
    return {
        "1": "Surat Keterangan Aktif Kuliah",
        "2": "Surat Izin Penelitian & Riset",
        "3": "Surat Keterangan Mahasiswa",
        "4": "Surat Pelayanan Administratif Kemahasiswaan",
    }.get(str(kode), "Surat Keterangan Aktif Kuliah")


# ---------- Helper: Kirim ke WAHA ----------

def _kirim_teks_wa(jid_tujuan: str, teks: str) -> int:
    """Kirim pesan teks via WAHA Core API. Return HTTP status (500 = gagal)."""
    url = "http://waha:3000/api/sendText"
    body = {"session": "default", "chatId": jid_balasan(jid_tujuan), "text": teks}
    req = urllib.request.Request(url, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Api-Key", "admin")
    try:
        with urllib.request.urlopen(req, data=json.dumps(body).encode("utf-8")) as resp:
            print(f"[WAHA] Teks terkirim ke {jid_tujuan}")
            return resp.status
    except Exception as e:
        print(f"[WAHA Error] Gagal kirim teks ke {jid_tujuan}: {e}")
        return 500


def _kirim_file_wa(jid_tujuan: str, url_file: str, nama_file: str, caption: str) -> int:
    """Kirim file PDF via WAHA Core API. URL host diganti ke web_api (compose network)."""
    # Browser ngakses PDF via localhost:8000, tapi container WAHA ada di compose network
    # dan hanya mengenali service name 'web_api' — bukan localhost.
    url_internal = url_file.replace("localhost:8000", "web_api:8000").replace("127.0.0.1:8000", "web_api:8000")
    url = "http://waha:3000/api/sendFile"
    body = {
        "session": "default",
        "chatId": jid_balasan(jid_tujuan),
        "file": {"url": url_internal, "filename": nama_file},
        "caption": caption,
    }
    req = urllib.request.Request(url, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Api-Key", "admin")
    try:
        with urllib.request.urlopen(req, data=json.dumps(body).encode("utf-8")) as resp:
            print(f"[WAHA] File {nama_file} terkirim ke {jid_tujuan}")
            return resp.status
    except Exception as e:
        print(f"[WAHA Error] Gagal kirim file ke {jid_tujuan}: {e}")
        return 500


# ---------- Endpoint: Prediksi Intent ----------

@router.api_route("/predict/model-1", methods=["GET", "POST"], response_model=PredictResponse)
def prediksi_intent_model_1(
    request: Request,
    body: Optional[PredictRequest] = None,
    text: Optional[str] = None,
):
    """Prediksi intent utama: 'sapaan' / 'pengajuan_surat' / 'unknown'."""
    teks = text or (body.text if body else None) or request.query_params.get("text", "")
    return PredictResponse(intent=ml_service.predict_model1(teks))


@router.api_route("/predict/model-2", methods=["GET", "POST"], response_model=PredictResponse)
def prediksi_intent_model_2(
    request: Request,
    body: Optional[PredictRequest] = None,
    text: Optional[str] = None,
):
    """Prediksi intent validasi data: 'konfirmasi' / 'koreksi_data'.
    Pakai keyword rule-based dulu untuk kalimat panjang — model sering keliru."""
    teks = text or (body.text if body else None) or request.query_params.get("text", "")
    t = teks.lower()
    if any(k in t for k in KOREKSI_KEYWORDS):
        return PredictResponse(intent="koreksi_data")
    if any(k in t for k in KONFIRMASI_KEYWORDS):
        return PredictResponse(intent="konfirmasi")
    return PredictResponse(intent=ml_service.predict_model2(teks))


# ---------- Endpoint: Sesi Chatbot ----------

@router.api_route("/session/get-state", methods=["GET", "POST"], response_model=SessionStateResponse)
def ambil_state_sesi(
    request: Request,
    body: Optional[SessionStateRequest] = None,
    wa_id: Optional[str] = None,
    text: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Ambil state sesi chatbot untuk wa_id tertentu.
    Kalau belum ada → buat baru di state 'Awal'. Kalau sapaan masuk saat
    state Koreksi/Selesai → reset ke Awal agar user bisa mulai ulang."""
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    raw_text = (text or request.query_params.get("text", "")).lower().strip()
    jid = format_jid(raw_wa_id)

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
    kata_sapaan = ["halo", "selamat", "permisi", "pagi", "siang", "sore", "malam", "ping", "salam", "assalam", "minta", "surat"]
    sapaan_terdeteksi = any(k in raw_text for k in kata_sapaan)

    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Awal")
        db.add(sesi)
        db.commit()
        db.refresh(sesi)
    elif sapaan_terdeteksi and sesi.state in ["Koreksi Data", "Selesai"]:
        sesi.state = "Awal"
        sesi.field_update = None
        db.commit()

    return SessionStateResponse(state=sesi.state or "Awal")


@router.api_route("/session/update-state", methods=["GET", "POST"])
def update_state_sesi(
    request: Request,
    body: Optional[UpdateStateRequest] = None,
    wa_id: Optional[str] = None,
    state: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Set state sesi chatbot secara manual (untuk kasus branching n8n yang kompleks)."""
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    jid = format_jid(raw_wa_id)
    target_state = state or (body.state if body else None) or request.query_params.get("state", "Awal")

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
    if not sesi:
        sesi = SessionChat(wa_id=jid, state=target_state)
        db.add(sesi)
    else:
        sesi.state = target_state
    db.commit()
    return {"pesan": "State sesi diperbarui", "wa_id": jid, "state": target_state}


# ---------- Endpoint: Sapaan / Pengajuan Surat ----------

@router.api_route("/send-reply", methods=["GET", "POST"])
def kirim_sapaan(
    request: Request,
    wa_id: Optional[str] = None,
    text: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Endpoint sapaan + pilih surat.
    - Kalau mahasiswa terdaftar → tampilkan data + tanya konfirmasi
    - Kalau tidak → balas info belum terdaftar
    State sesi di-set ke 'Validasi Data Diri' dengan field_update = kode surat."""
    raw_wa_id = wa_id or request.query_params.get("wa_id", "")
    raw_text = text or request.query_params.get("text", "")
    jid = format_jid(raw_wa_id)

    jenis_surat = deteksi_jenis_surat(raw_text)
    judul = judul_jenis_surat(jenis_surat)
    mhs = cari_mahasiswa(db, jid)

    if not mhs:
        nomor_tampil = "".join(filter(str.isdigit, jid)) or jid
        msg = (
            f"Mohon maaf, nomor WhatsApp Anda ({nomor_tampil}) belum terdaftar di "
            "Sistem Pelayanan Akademik.\n\n"
            "Silakan hubungi Petugas Admin Akademik untuk mendaftarkan nomor "
            "WhatsApp Anda, atau lakukan pengkinian data melalui Portal Mahasiswa "
            "agar data NIM Anda terhubung."
        )
        status = _kirim_teks_wa(jid, msg)
        return {"status": status, "registered": False, "wa_id": jid}

    sapaan = (
        f"Halo {mhs.nama}! Selamat datang di Pelayanan Administrasi Akademik "
        "Kemahasiswaan AutoAkademik-NB.\n\n"
        "Data Mahasiswa Anda:\n"
        f"• NIM: {mhs.nim}\n"
        f"• Nama: {mhs.nama}\n"
        f"• Prodi: {mhs.program_studi.nama_prodi if mhs.program_studi else '-'}\n\n"
        f"Layanan Surat yang Anda Pilih:\n👉 {judul} (Kode: {jenis_surat})\n\n"
        "Atau pilih jenis surat lainnya:\n"
        "1. Surat Keterangan Aktif Kuliah\n"
        "2. Surat Keterangan Bebas Pustaka\n"
        "3. Surat Rekomendasi Beasiswa\n\n"
        "Apakah data diri Anda di atas sudah sesuai/benar? (Ketik 'benar' / 'sesuai' "
        "untuk penerbitan surat, atau ketik perbaikan jika ada kesalahan data)."
    )
    status = _kirim_teks_wa(jid, sapaan)

    # Simpan state sesi untuk diproses langkah berikutnya (konfirmasi / generate PDF)
    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Validasi Data Diri", field_update=jenis_surat)
        db.add(sesi)
    else:
        sesi.state = "Validasi Data Diri"
        sesi.field_update = jenis_surat
    db.commit()

    return {"status": status, "wa_id": jid, "state": "Validasi Data Diri", "jenis_surat": jenis_surat}


# ---------- Endpoint: Catat Permintaan Perbaikan Data ----------

@router.api_route("/perbaikan/record", methods=["GET", "POST"])
def catat_perbaikan(
    request: Request,
    body: Optional[RecordPerbaikanRequest] = None,
    wa_id: Optional[str] = None,
    pesan_perbaikan: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Catat permintaan perbaikan data dari user.
    Set state sesi ke 'Koreksi Data' agar admin tahu ada yang perlu ditangani."""
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    jid = format_jid(raw_wa_id)
    pesan = (
        pesan_perbaikan
        or (body.pesan_perbaikan if body else None)
        or request.query_params.get("pesan_perbaikan", "Permintaan perbaikan data")
    )

    db.add(PermintaanPerbaikan(wa_id=jid, pesan_perbaikan=pesan, status=PerbaikanStatus.pending))

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Koreksi Data")
        db.add(sesi)
    else:
        sesi.state = "Koreksi Data"
    db.commit()

    _kirim_teks_wa(
        jid,
        "Permintaan perbaikan data Anda telah dicatat oleh sistem. Petugas admin "
        "akademik akan segera meninjau dan memperbarui data Anda.",
    )
    return {"pesan": "Permintaan perbaikan tercatat", "wa_id": jid}


# ---------- Endpoint: Generate & Kirim PDF ----------

@router.api_route("/surat/generate-pdf", methods=["GET", "POST"])
def generate_dan_kirim_pdf(
    request: Request,
    body: Optional[GeneratePDFRequest] = None,
    nim: Optional[str] = None,
    wa_id: Optional[str] = None,
    jenis_surat: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Generate PDF surat, simpan ke static, kirim ke WhatsApp.
    Bisa dipanggil dengan NIM (admin) atau wa_id (bot).
    Setelah berhasil, state sesi di-reset ke 'Awal'."""
    target_nim = (nim or (body.nim if body else None) or request.query_params.get("nim", "") or "").strip()
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    jid = format_jid(raw_wa_id) if raw_wa_id else ""

    # Ambil jenis surat: dari parameter eksplisit → dari state sesi → default '1'
    target_jenis = (
        jenis_surat
        or (body.jenis_surat if body else None)
        or request.query_params.get("jenis_surat", "")
        or ""
    )
    sesi = None
    if jid:
        sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
        if sesi and sesi.field_update and not target_jenis:
            target_jenis = sesi.field_update
    if not target_jenis:
        target_jenis = "1"
    judul = judul_jenis_surat(str(target_jenis))

    # Cari mahasiswa: by NIM (admin) atau by wa_id (bot)
    mahasiswa = None
    if target_nim:
        mahasiswa = db.query(Mahasiswa).filter(Mahasiswa.nim == target_nim).first()
    elif jid:
        mahasiswa = cari_mahasiswa(db, jid)

    if not mahasiswa:
        if jid:
            _kirim_teks_wa(
                jid,
                "Mohon maaf, nomor WhatsApp Anda belum terdaftar di database "
                "Mahasiswa. Silakan hubungi Admin Akademik terlebih dahulu.",
            )
        return {
            "status": "unregistered",
            "url": "",
            "filename": "",
            "message": "Mahasiswa belum terdaftar di database.",
        }

    prodi_nama = mahasiswa.program_studi.nama_prodi if mahasiswa.program_studi else "Teknik Informatika"
    fakultas_nama = mahasiswa.program_studi.fakultas if mahasiswa.program_studi else "Fakultas Teknik"

    data_mahasiswa = {
        "nim": mahasiswa.nim,
        "nama": mahasiswa.nama,
        "prodi": prodi_nama,
        "fakultas": fakultas_nama,
        "semester": str(mahasiswa.semester or 6),
        "tempat_lahir": mahasiswa.tempat_lahir or "Makassar",
        "tanggal_lahir": str(mahasiswa.tanggal_lahir or "15 Mei 2002"),
        "alamat": mahasiswa.alamat or "-",
    }

    url_relatif, nama_file = generate_surat_pdf(data_mahasiswa, jenis_surat=str(target_jenis))
    url_lengkap = f"{str(request.base_url).rstrip('/')}{url_relatif}"

    if jid:
        _kirim_file_wa(
            jid,
            url_lengkap,
            nama_file,
            f"{judul} Anda telah diterbitkan secara otomatis oleh Sistem AutoAkademik-NB.",
        )

    if sesi:
        sesi.state = "Awal"
        sesi.field_update = None
        db.commit()

    return {
        "status": "success",
        "url": url_lengkap,
        "filename": nama_file,
        "message": f"Dokumen PDF {judul} berhasil diterbitkan secara otomatis.",
    }