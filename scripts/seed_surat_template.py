"""Seed manual template surat custom bawaan (Bebas Akademik).

Jalankan setelah database siap:
    python scripts/seed_surat_template.py

Catatan: aplikasi juga menjalankan seed ini otomatis saat startup.
Script ini berguna kalau ingin seed tanpa menyalakan web server.
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from app.database import SessionLocal  # noqa: E402
from app.surat_seed import seed_template_bebas_akademik  # noqa: E402


def main() -> None:
    db = SessionLocal()
    try:
        dibuat = seed_template_bebas_akademik(db)
        if dibuat:
            print("[Seed] Template BEBAS_AKADEMIK berhasil dibuat.")
        else:
            print("[Seed] Template BEBAS_AKADEMIK sudah ada, tidak diubah.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
