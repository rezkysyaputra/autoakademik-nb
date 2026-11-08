"""Aset branding surat: logo kampus (global) & tanda tangan (per template).

File disimpan di `storage/branding/` (volume Docker) supaya tidak hilang saat
container di-recreate dan tidak bisa diakses publik — preview hanya lewat
route admin yang terproteksi.
"""

import os
import uuid

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRANDING_DIR = os.path.join(BASE_DIR, "storage", "branding")
os.makedirs(BRANDING_DIR, exist_ok=True)

EKSTENSI_GAMBAR = {".png", ".jpg", ".jpeg"}
UKURAN_MAKS = 2 * 1024 * 1024  # 2 MB


def _ekstensi_aman(nama_file: str) -> str | None:
    """Ambil ekstensi file jika termasuk gambar yang diizinkan."""
    ext = os.path.splitext(nama_file or "")[1].lower()
    return ext if ext in EKSTENSI_GAMBAR else None


def _cari_terbaru(prefix: str) -> str | None:
    """Path file branding terbaru dengan prefix tertentu (mis. 'logo_kampus.')."""
    if not os.path.isdir(BRANDING_DIR):
        return None
    kandidat = [
        f for f in os.listdir(BRANDING_DIR)
        if f.startswith(prefix) and os.path.splitext(f)[1].lower() in EKSTENSI_GAMBAR
    ]
    if not kandidat:
        return None
    terbaru = max(kandidat, key=lambda f: os.path.getmtime(os.path.join(BRANDING_DIR, f)))
    return os.path.join(BRANDING_DIR, terbaru)


def simpan_gambar(file_bytes: bytes, nama_file_asli: str, prefix: str) -> str:
    """Simpan gambar upload dengan prefix tertentu. Return path absolut.
    Raise ValueError bila file kosong / ekstensi / ukuran tidak sesuai."""
    if not file_bytes:
        raise ValueError("File kosong — unggah ulang gambarnya.")
    ext = _ekstensi_aman(nama_file_asli)
    if not ext:
        raise ValueError("Format harus PNG, JPG, atau JPEG.")
    if len(file_bytes) > UKURAN_MAKS:
        raise ValueError("Ukuran file maksimal 2 MB.")

    # Hapus file lama dengan prefix sama supaya tidak menumpuk
    for old in os.listdir(BRANDING_DIR):
        if old.startswith(prefix):
            try:
                os.remove(os.path.join(BRANDING_DIR, old))
            except OSError:
                pass

    path = os.path.join(BRANDING_DIR, f"{prefix}{uuid.uuid4().hex[:8]}{ext}")
    with open(path, "wb") as f:
        f.write(file_bytes)
    return path


def path_logo() -> str | None:
    """Path logo kampus global (kalau sudah diunggah)."""
    return _cari_terbaru("logo_kampus.")


def hapus_logo() -> bool:
    """Hapus logo kampus global. Return True kalau ada yang terhapus."""
    path = path_logo()
    if path and os.path.exists(path):
        os.remove(path)
        return True
    return False
