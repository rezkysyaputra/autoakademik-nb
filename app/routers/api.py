"""API publik untuk n8n (tanpa sesi login): intent, sesi chatbot,
sapaan/pengajuan surat, catat perbaikan, dan penerbitan PDF + kirim via WAHA.
"""

import hashlib
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    PredictRequest, PredictResponse, GeneratePDFRequest,
    SessionStateRequest, SessionStateResponse, UpdateStateRequest, RecordPerbaikanRequest
)
from app.ml_service import ml_service
from app.surat_history import terbitkan_surat_bawaan
from app.surat_catalog import JENIS_SURAT_MAP
from app.models import Mahasiswa, SessionChat, PesanChat, PermintaanPerbaikan, PerbaikanStatus, SuratTerbit


router = APIRouter(prefix="/api/v1", tags=["API AutoAkademik"])

# JID default bot (dipakai kalau pesan masuk tanpa wa_id)
DEFAULT_BOT_JID = "6285177450629@c.us"
SESSION_TTL_HOURS = 24

# Rule-based keywords: model Naive Bayes sering keliru pada kalimat panjang
# yang memuat dua jenis kata sekaligus
KONFIRMASI_KEYWORDS = ["benar", "iya", "ya", "sesuai", "betul", "bener", "ok", "oke", "sudah benar", "udah benar"]
KOREKSI_KEYWORDS = ["salah", "ganti", "ubah", "perbaiki", "koreksi", "beda", "keliru", "tidak benar", "belum benar", "judul", "skripsi"]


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


def _ekstrak_revisi_judul(teks: str) -> Optional[str]:
    """Ekstrak judul baru jika user mengirim pesan 'judul: ...' atau 'revisi judul: ...'."""
    pola = (
        r"^(?:revisi\s+judul|ubah\s+judul|ganti\s+judul|isi\s+judul)"
        r"(?:\s+(?:penelitian|skripsi|riset|ta))?\s*[:=\-]?\s*(.+)$"
        r"|^(?:judul)(?:\s+(?:penelitian|skripsi|riset|ta))?\s*[:=\-]\s*(.+)$"
    )
    m = re.match(pola, (teks or "").strip(), re.IGNORECASE)
    if m:
        val = (m.group(1) or m.group(2) or "").strip().strip('"\'')
        return val if len(val) >= 3 else None
    return None


# ---------- Helper: Kirim ke WAHA ----------

def _log_pesan(db: Optional[Session], wa_id: str, pengirim: str, isi: str, tipe: str = "teks") -> None:
    """Simpan isi percakapan ke tabel pesan_chat (panel chat admin).
    Abaikan kalau db tidak tersedia atau isi kosong — logging tidak boleh
    menggagalkan alur utama bot."""
    if db is None or not isi:
        return
    try:
        db.add(PesanChat(wa_id=wa_id, pengirim=pengirim, isi=isi, tipe=tipe))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[Log Pesan] Gagal menyimpan pesan: {e}")


def _kirim_teks_wa(jid_tujuan: str, teks: str, db: Optional[Session] = None) -> int:
    """Kirim pesan teks via WAHA Core API. Return HTTP status (500 = gagal)."""
    url = "http://waha:3000/api/sendText"
    body = {"session": "default", "chatId": jid_balasan(jid_tujuan), "text": teks}
    req = urllib.request.Request(url, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Api-Key", "admin")
    try:
        with urllib.request.urlopen(req, data=json.dumps(body).encode("utf-8")) as resp:
            print(f"[WAHA] Teks terkirim ke {jid_tujuan}")
            _log_pesan(db, jid_tujuan, "bot", teks)
            return resp.status
    except Exception as e:
        print(f"[WAHA Error] Gagal kirim teks ke {jid_tujuan}: {e}")
        _log_pesan(db, jid_tujuan, "bot", teks)
        return 500


def _kirim_file_wa(jid_tujuan: str, url_file: str, nama_file: str, caption: str, db: Optional[Session] = None) -> int:
    """Kirim file via WAHA sendFile. URL ke klien memakai localhost:8000,
    tapi WAHA di compose network hanya mengenali service 'web_api' — host diganti."""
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
            _log_pesan(db, jid_tujuan, "bot", f"{caption}\n📄 {nama_file}", tipe="file")
            return resp.status
    except Exception as e:
        print(f"[WAHA Error] Gagal kirim file ke {jid_tujuan}: {e}")
        _log_pesan(db, jid_tujuan, "bot", f"{caption}\n📄 {nama_file}", tipe="file")
        return 500


# ---------- Menu surat dinamis (Master Template) ----------

def _daftar_template_bot(db: Session) -> list:
    """Master template yang boleh diterbitkan bot (aktif + bisa_via_bot).
    Urutan ini juga menentukan penomoran menu WhatsApp."""
    from app.models import SuratTemplate

    return (
        db.query(SuratTemplate)
        .filter(SuratTemplate.aktif.is_(True), SuratTemplate.bisa_via_bot.is_(True))
        .order_by(SuratTemplate.id.asc())
        .all()
    )


def _teks_menu_surat(db: Session) -> str:
    """Menu layanan surat bot — dibangun dinamis dari master template."""
    daftar = _daftar_template_bot(db)
    if not daftar:
        return "Belum ada layanan surat yang tersedia. Silakan hubungi Admin Akademik."
    baris = "\n".join(
        f"{i}. {t.nama} ({t.kode})" for i, t in enumerate(daftar, 1)
    )
    return (
        "📜 *Layanan Surat Tersedia:*\n"
        f"{baris}\n\n"
        "Balas dengan nomor pilihan atau nama surat untuk memilih."
    )


def _kirim_menu_pilihan(jid_tujuan: str, pesan_pembuka: str, db: Optional[Session] = None) -> int:
    """Kirim pesan berisi menu pilihan layanan surat."""
    menu = _teks_menu_surat(db) if db is not None else ""
    return _kirim_teks_wa(jid_tujuan, f"{pesan_pembuka}\n\n{menu}", db=db)


KATA_PENGISI = {
    "surat", "minta", "mau", "min", "halo", "hai", "tolong", "dong", "kak",
    "buat", "bisa", "mohon", "yang", "untuk", "dengan", "saya", "aku", "nih",
    "ya", "pilih", "kode", "nomor", "no",
}


def _pilih_template_dari_teks(db: Session, teks: str):
    """Cocokkan pesan WhatsApp dengan satu master template bot.

    Urutan: nomor posisi menu ("2" → entri ke-2 daftar) → skoring kata
    bermakna ("surat aktif kuliah" vs "Surat Keterangan Aktif Kuliah" =
    2 kata sama). Return None kalau tidak ada yang cocok."""
    import re

    daftar = _daftar_template_bot(db)
    if not daftar:
        return None
    t = (teks or "").lower().strip()
    if not t:
        return None

    # 1) Pilihan eksplisit lewat nomor urut menu
    cocok_angka = re.search(r"\b(\d{1,2})\b", t)
    if cocok_angka:
        posisi = int(cocok_angka.group(1))
        if 1 <= posisi <= len(daftar):
            return daftar[posisi - 1]
        return None

    # 2) Kode template ditulis langsung
    for template in daftar:
        if template.kode and template.kode.lower() in t:
            return template

    # 3) Skoring kemiripan kata bermakna (abaikan kata pengisi)
    kata_teks = set(re.findall(r"[a-z]+", t)) - KATA_PENGISI
    terbaik, skor_terbaik = None, 0
    for template in daftar:
        kata_nama = set(re.findall(r"[a-z]+", f"{template.nama} {template.judul}".lower()))
        skor = len(kata_teks & kata_nama)
        if skor > skor_terbaik:
            terbaik, skor_terbaik = template, skor
    return terbaik if skor_terbaik >= 2 else None


def _template_dari_referensi(db: Session, referensi: str):
    """Resolve referensi template dari state sesi / parameter API.
    Mendukung kode template (SKAK) dan jenis bawaan lama ("1"-"4")."""
    if not referensi:
        return None
    r = str(referensi).strip()
    from app.models import SuratTemplate

    dasar = db.query(SuratTemplate).filter(
        SuratTemplate.aktif.is_(True), SuratTemplate.bisa_via_bot.is_(True),
    )
    template = dasar.filter(SuratTemplate.kode == r.upper()).first()
    if template is None and r in JENIS_SURAT_MAP:
        template = dasar.filter(
            SuratTemplate.kode == JENIS_SURAT_MAP[r]["singkat"]
        ).first()
    return template


def _terbitkan_dan_kirim(
    db: Session,
    request: Request,
    mahasiswa: Mahasiswa,
    template,
    jid_tujuan: str,
    sesi: Optional[SessionChat],
) -> dict:
    """Terbitkan PDF dari template terpilih, kirim via WAHA, lalu state sesi → 'Selesai'.
    Dipakai /surat/generate-pdf dan cabang 'Pilih Surat' di /send-reply."""
    from app.surat_service import generate_custom_pdf, nomor_surat_otomatis
    from app.surat_history import catat_surat_template

    data_mahasiswa = {
        "nim": mahasiswa.nim,
        "nama": mahasiswa.nama,
        "prodi": mahasiswa.program_studi.nama_prodi if mahasiswa.program_studi else "",
        "fakultas": mahasiswa.program_studi.fakultas if mahasiswa.program_studi else "",
        "semester": str(mahasiswa.semester or ""),
        "tempat_lahir": mahasiswa.tempat_lahir or "",
        "tanggal_lahir": mahasiswa.tanggal_lahir or "",
        "alamat": mahasiswa.alamat or "",
        "judul_penelitian": mahasiswa.judul_penelitian or "",
    }

    nomor = nomor_surat_otomatis(db, template)
    nama_file, path_file = generate_custom_pdf(
        template, data_mahasiswa,
        custom_fields={}, nomor_surat=nomor, tanggal_surat=None,
    )
    surat = catat_surat_template(
        db, mahasiswa, template, nomor, nama_file, path_file,
        issued_by=None, kanal="WhatsApp",
    )
    db.commit()
    db.refresh(surat)

    # PDF privat — WAHA unduh lewat endpoint ber-token ini (tanpa login web)
    url_lengkap = f"{str(request.base_url).rstrip('/')}/api/v1/surat/unduh/{surat.id}?token={_token_unduh(surat)}"

    status_kirim = _kirim_file_wa(
        jid_tujuan,
        url_lengkap,
        surat.file_name,
        f"📄 Dokumen *{template.nama}* Anda telah berhasil diterbitkan oleh Sistem AutoAkademik.\n\n"
        "Silakan unduh dokumen di atas. Ketik 'surat' jika ingin mengajukan surat lainnya.",
        db=db,
    )

    if sesi:
        sesi.state = "Selesai"
        sesi.field_update = None
    db.commit()

    return {
        "status": "success",
        "url": url_lengkap,
        "filename": surat.file_name,
        "message": f"Dokumen PDF {template.nama} berhasil diterbitkan secara otomatis.",
        "status_wa": status_kirim,
    }


def _token_unduh(surat: SuratTerbit) -> str:
    """Token unduh untuk akses PDF privat via WAHA (deterministik dari id+file+waktu)."""
    bahan = f"autoakademik-nb:{surat.id}:{surat.file_name}:{surat.created_at}"
    return hashlib.sha256(bahan.encode("utf-8")).hexdigest()[:16]


@router.api_route("/surat/unduh/{surat_id}", methods=["GET"])
def unduh_surat_bot(
    surat_id: int,
    token: str = "",
    db: Session = Depends(get_db),
):
    """Unduh PDF surat untuk pengiriman bot WhatsApp (validasi token)."""
    surat = db.query(SuratTerbit).filter(SuratTerbit.id == surat_id).first()
    if not surat or not token or token != _token_unduh(surat):
        return JSONResponse(status_code=404, content={"detail": "File tidak ditemukan."})
    if not surat.file_path or not os.path.exists(surat.file_path):
        return JSONResponse(status_code=404, content={"detail": "File PDF tidak ada di server."})
    return FileResponse(surat.file_path, media_type="application/pdf", filename=surat.file_name)


# ---------- Endpoint: Prediksi Intent ----------

@router.api_route("/predict/model-1", methods=["GET", "POST"], response_model=PredictResponse)
def prediksi_intent_model_1(
    request: Request,
    body: Optional[PredictRequest] = None,
    text: Optional[str] = None,
):
    """Prediksi intent utama: 'sapaan' / 'pengajuan_surat' / 'unknown'."""
    teks = text or (body.text if body else None) or request.query_params.get("text", "")
    return PredictResponse(intent=ml_service.prediksi_intent_utama(teks))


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
    if _ekstrak_revisi_judul(teks) or any(k in t for k in KOREKSI_KEYWORDS):
        return PredictResponse(intent="koreksi_data")
    if any(k in t for k in KONFIRMASI_KEYWORDS):
        return PredictResponse(intent="konfirmasi")
    return PredictResponse(intent=ml_service.prediksi_validasi_data(teks))


# ---------- Endpoint: Sesi Chatbot ----------

@router.api_route("/session/get-state", methods=["GET", "POST"], response_model=SessionStateResponse)
def ambil_state_sesi(
    request: Request,
    body: Optional[SessionStateRequest] = None,
    wa_id: Optional[str] = None,
    text: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Ambil state sesi; belum ada → buat 'Awal'. Sapaan saat Koreksi/Selesai
    → reset ke 'Awal' supaya user bisa mulai ulang."""
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    raw_text = (text or request.query_params.get("text", "")).lower().strip()
    jid = format_jid(raw_wa_id)

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
    kata_sapaan = ["halo", "selamat", "permisi", "pagi", "siang", "sore", "malam", "ping", "salam", "assalam", "minta", "surat"]
    kata_reset = ["batal", "reset", "ulang", "cancel", "menu", "mulai ulang"]
    sapaan_terdeteksi = any(k in raw_text for k in kata_sapaan)
    reset_terdeteksi = any(k in raw_text for k in kata_reset)

    # ponytail: TTL 24 jam berbasis updated_at; upgrade ke Redis jika skala multi-instansi bertambah.
    kadaluarsa = False
    if sesi and sesi.updated_at:
        now = datetime.now(sesi.updated_at.tzinfo) if sesi.updated_at.tzinfo else datetime.now()
        if (now - sesi.updated_at) > timedelta(hours=SESSION_TTL_HOURS):
            kadaluarsa = True

    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Awal")
        db.add(sesi)
        db.commit()
        db.refresh(sesi)
    elif kadaluarsa or reset_terdeteksi or (sapaan_terdeteksi and sesi.state in ["Koreksi Data", "Selesai"]):
        sesi.state = "Awal"
        sesi.field_update = None
        db.commit()

    # Pesan masuk selalu lewat endpoint ini (dipanggil n8n sekali per pesan) — catat ke panel admin
    if raw_text:
        _log_pesan(db, jid, "mahasiswa", raw_text)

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
    """Sapaan + alur pengajuan surat (dipanggil n8n).

    - Pilih Surat  → pesan dianggap pilihan layanan (nomor/kode/nama surat)
      → terbitkan PDF, state 'Selesai'; keyword koreksi → 'Koreksi Data';
      selain itu → kirim ulang menu.
    - Selesai      → basa-basi saja tanpa pengajuan baru (baru di-reset get-state).
    - Koreksi Data → info sedang ditinjau admin; alur tidak direset.
    - Lainnya      → alur baru: tampil data diri + menu surat dinamis,
      state 'Validasi Data Diri' (field_update = kode template, boleh None).
    """
    raw_wa_id = wa_id or request.query_params.get("wa_id", "")
    raw_text = text or request.query_params.get("text", "")
    jid = format_jid(raw_wa_id)

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()

    # --- Cabang 1: menunggu pilihan jenis surat ---
    if sesi and sesi.state == "Pilih Surat":
        judul_baru = _ekstrak_revisi_judul(raw_text)
        if judul_baru:
            mhs_judul = cari_mahasiswa(db, jid)
            if mhs_judul:
                mhs_judul.judul_penelitian = judul_baru
                db.commit()
                msg = (
                    f"✅ Judul penelitian Anda berhasil diperbarui menjadi:\n\n"
                    f"*{judul_baru}*\n\n"
                    f"{_teks_menu_surat(db)}\n\n"
                    "Silakan balas dengan nomor atau nama layanan surat yang diinginkan."
                )
                status = _kirim_teks_wa(jid, msg, db=db)
                return {"status": status, "wa_id": jid, "revisi_judul": True, "judul": judul_baru}

        template_pilihan = _pilih_template_dari_teks(db, raw_text)
        mhs_pilih = cari_mahasiswa(db, jid)

        if template_pilihan and mhs_pilih:
            hasil = _terbitkan_dan_kirim(db, request, mhs_pilih, template_pilihan, jid, sesi)
            return {"status": hasil["status"], "wa_id": jid, "state": "Selesai", "template": template_pilihan.kode}

        if any(k in raw_text.lower() for k in KOREKSI_KEYWORDS):
            db.add(PermintaanPerbaikan(wa_id=jid, pesan_perbaikan=raw_text, status=PerbaikanStatus.pending))
            if sesi:
                sesi.state = "Koreksi Data"
                sesi.field_update = None
            db.commit()
            _kirim_teks_wa(
                jid,
                "Permintaan perbaikan data Anda telah dicatat. Petugas admin "
                "akademik akan segera meninjaunya.", db=db)
            return {"status": 200, "wa_id": jid, "state": "Koreksi Data"}

        _kirim_menu_pilihan(jid, "Maaf, pilihan belum dikenali. Silakan pilih layanan surat yang diinginkan:")
        return {"status": 200, "wa_id": jid, "state": "Pilih Surat", "template": None}

    # --- Cabang 2: sesi selesai, balasan basa-basi tanpa pengajuan baru ---
    sapaan_murni = any(k in raw_text.lower() for k in ["halo", "hallo", "selamat", "pagi", "siang", "sore", "malam", "assalam", "permisi"])
    if sesi and sesi.state == "Selesai" and not _pilih_template_dari_teks(db, raw_text) and not sapaan_murni:
        _kirim_teks_wa(
            jid,
            "Terima kasih telah menggunakan layanan AutoAkademik. "
            "Ketik 'surat' bila ingin mengajukan surat lainnya.", db=db)
        return {"status": 200, "wa_id": jid, "state": "Selesai"}

    # --- Cabang 3: koreksi sedang diproses admin, jangan mulai alur baru ---
    judul_baru = _ekstrak_revisi_judul(raw_text)
    if judul_baru:
        mhs_judul = cari_mahasiswa(db, jid)
        if mhs_judul:
            mhs_judul.judul_penelitian = judul_baru
            if sesi:
                sesi.state = "Awal"
            db.commit()
            msg = (
                f"✅ Judul penelitian Anda berhasil diperbarui menjadi:\n\n"
                f"*{judul_baru}*\n\n"
                "Ketik 'surat' atau nama surat untuk melanjutkan pengajuan surat."
            )
            status = _kirim_teks_wa(jid, msg, db=db)
            return {"status": status, "wa_id": jid, "revisi_judul": True, "judul": judul_baru}

    if sesi and sesi.state == "Koreksi Data":
        _kirim_teks_wa(
            jid,
            "Permintaan perbaikan data Anda sedang ditinjau oleh Admin Akademik. "
            "Anda akan diberi tahu setelah data diperbarui.", db=db)
        return {"status": 200, "wa_id": jid, "state": "Koreksi Data"}

    # --- Cabang 4: alur pengajuan baru ---
    template_terdeteksi = _pilih_template_dari_teks(db, raw_text)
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
        status = _kirim_teks_wa(jid, msg, db=db)
        return {"status": status, "registered": False, "wa_id": jid}

    pilihan_surat = (
        f"Layanan Surat yang Anda pilih:\n👉 *{template_terdeteksi.nama}* ({template_terdeteksi.kode})\n\n"
        if template_terdeteksi
        else ""
    )
    info_judul = (
        f"• Judul Penelitian: *{mhs.judul_penelitian}*\n"
        if mhs.judul_penelitian
        else "• Judul Penelitian: _(Belum diisi - ketik 'judul: <judul Anda>')_\n"
    )
    sapaan = (
        f"Halo *{mhs.nama}*! Selamat datang di Pelayanan Administrasi Akademik AutoAkademik.\n\n"
        "📋 *Data Mahasiswa Anda:*\n"
        f"• NIM: {mhs.nim}\n"
        f"• Nama: {mhs.nama}\n"
        f"• Prodi: {mhs.program_studi.nama_prodi if mhs.program_studi else '-'}\n"
        f"{info_judul}\n"
        f"{pilihan_surat}"
        f"{_teks_menu_surat(db)}\n\n"
        "Apakah data diri Anda di atas sudah sesuai?\n"
        "👉 Ketik *benar* untuk konfirmasi dan terbitkan surat\n"
        "👉 Ketik *judul: <judul Anda>* untuk mengisi/memperbarui judul\n"
        "👉 Ketik *perbaikan* jika terdapat kesalahan data\n"
        "_(Ketik 'batal' untuk mengulang dari awal)_"
    )
    status = _kirim_teks_wa(jid, sapaan, db=db)

    # simpan template terpilih untuk langkah berikutnya (konfirmasi / terbitkan)
    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Validasi Data Diri", field_update=template_terdeteksi.kode if template_terdeteksi else None)
        db.add(sesi)
    else:
        sesi.state = "Validasi Data Diri"
        sesi.field_update = template_terdeteksi.kode if template_terdeteksi else None
    db.commit()

    return {"status": status, "wa_id": jid, "state": "Validasi Data Diri", "template": template_terdeteksi.kode if template_terdeteksi else None}


# ---------- Endpoint: Catat Permintaan Perbaikan Data ----------

@router.api_route("/perbaikan/record", methods=["GET", "POST"])
def catat_perbaikan(
    request: Request,
    body: Optional[RecordPerbaikanRequest] = None,
    wa_id: Optional[str] = None,
    pesan_perbaikan: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Catat permintaan perbaikan; state sesi → 'Koreksi Data'."""
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    jid = format_jid(raw_wa_id)
    pesan = (
        pesan_perbaikan
        or (body.pesan_perbaikan if body else None)
        or request.query_params.get("pesan_perbaikan", "Permintaan perbaikan data")
    )

    sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()

    # Cek apakah pesan sebenarnya revisi judul penelitian langsung
    judul_baru = _ekstrak_revisi_judul(pesan)
    if judul_baru:
        mhs_koreksi = cari_mahasiswa(db, jid)
        if mhs_koreksi:
            mhs_koreksi.judul_penelitian = judul_baru
            template_aktif = _template_dari_referensi(db, sesi.field_update) if (sesi and sesi.field_update) else None
            if template_aktif:
                pesan_lanjut = (
                    f"Layanan surat Anda: {template_aktif.nama} ({template_aktif.kode}).\n\n"
                    "Apakah data diri Anda sekarang sudah sesuai? Ketik 'benar' untuk menerbitkan surat, "
                    "atau pilih layanan surat lainnya."
                )
                if sesi:
                    sesi.state = "Validasi Data Diri"
            else:
                pesan_lanjut = (
                    "Data Anda telah diperbarui.\n\n"
                    f"{_teks_menu_surat(db)}\n\n"
                    "Silakan balas dengan nomor atau nama layanan surat yang diinginkan."
                )
                if sesi:
                    sesi.state = "Pilih Surat"
            db.commit()
            _kirim_teks_wa(
                jid,
                f"✅ Judul penelitian Anda berhasil diperbarui menjadi:\n\n"
                f"*{judul_baru}*\n\n"
                f"{pesan_lanjut}",
                db=db,
            )
            return {"pesan": "Judul penelitian diperbarui", "wa_id": jid, "judul": judul_baru}

    # Guard: saat validasi data, pesan yang jelas memilih jenis surat bukan
    # permintaan koreksi — perbarui pilihan lalu tunggu konfirmasi ulang
    if sesi and sesi.state == "Validasi Data Diri":
        template_pilihan = _pilih_template_dari_teks(db, pesan)
        if template_pilihan:
            sesi.field_update = template_pilihan.kode
            db.commit()
            _kirim_teks_wa(
                jid,
                f"Layanan surat diperbarui ke: {template_pilihan.nama} ({template_pilihan.kode}).\n\n"
                "Apakah data diri Anda sudah sesuai? Ketik 'benar' untuk "
                "menerbitkan surat, atau tuliskan perbaikan bila ada data keliru.", db=db)
            return {"pesan": "Layanan surat diperbarui", "wa_id": jid, "template": template_pilihan.kode}

    db.add(PermintaanPerbaikan(wa_id=jid, pesan_perbaikan=pesan, status=PerbaikanStatus.pending))

    if not sesi:
        sesi = SessionChat(wa_id=jid, state="Koreksi Data")
        db.add(sesi)
    else:
        sesi.state = "Koreksi Data"
        sesi.field_update = None
    db.commit()

    _kirim_teks_wa(
        jid,
        "Permintaan perbaikan data Anda telah dicatat oleh sistem. Petugas admin "
        "akademik akan segera meninjau dan memperbarui data Anda.", db=db)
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
    """Generate PDF surat, kirim ke WhatsApp. Dipanggil pakai NIM (admin) atau wa_id (bot).

    Template di-resolve dari parameter eksplisit (kode / jenis bawaan "1"-"4")
    → field_update sesi. Kalau keduanya kosong, jangan menebak: kirim menu dan
    set state 'Pilih Surat' (alur lanjut lewat /send-reply)."""
    target_nim = (nim or (body.nim if body else None) or request.query_params.get("nim", "") or "").strip()
    raw_wa_id = wa_id or (body.wa_id if body else None) or request.query_params.get("wa_id", "")
    jid = format_jid(raw_wa_id) if raw_wa_id else ""

    # jenis surat: parameter eksplisit → field_update sesi
    target_jenis = (
        jenis_surat
        or (body.jenis_surat if body is not None else None)
        or request.query_params.get("jenis_surat", "")
        or ""
    )
    sesi = None
    if jid:
        sesi = db.query(SessionChat).filter(SessionChat.wa_id == jid).first()
        if sesi and sesi.field_update and not target_jenis:
            target_jenis = sesi.field_update

    # mahasiswa: by NIM (admin) atau by wa_id (bot)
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
                "Mahasiswa. Silakan hubungi Admin Akademik terlebih dahulu.", db=db)
        return {
            "status": "unregistered",
            "url": "",
            "filename": "",
            "message": "Mahasiswa belum terdaftar di database.",
        }

    # Resolve master template terpilih
    template = _template_dari_referensi(db, target_jenis)
    if template is None:
        if jid:
            _kirim_menu_pilihan(jid, "Data Anda telah dikonfirmasi. Silakan pilih layanan surat yang diinginkan:", db=db)
            if sesi:
                sesi.state = "Pilih Surat"
                sesi.field_update = None
                db.commit()
        return {
            "status": "pilih_surat",
            "url": "",
            "filename": "",
            "message": "Layanan surat belum dipilih; menu pilihan telah dikirim.",
        }

    hasil = _terbitkan_dan_kirim(db, request, mahasiswa, template, jid, sesi)
    return hasil