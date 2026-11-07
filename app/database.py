"""Koneksi database (SQLAlchemy + PyMySQL).
- engine: pool koneksi MySQL dengan pre-ping (auto-reconnect kalau conn mati)
- SessionLocal: factory sesi per-request
- get_db: dependency FastAPI (otomatis close setelah request selesai)
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings


Base = declarative_base()

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,   # cek koneksi sebelum dipakai (atasi MySQL 'server gone away')
    pool_recycle=3600,    # recycle koneksi tiap 1 jam
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Create semua tabel kalau belum ada (dipanggil saat startup)."""
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as e:
        print(f"[Database Error] Gagal create tabel: {e}")


# Inisialisasi saat modul di-import
init_db()


def get_db():
    """Dependency: buka sesi DB, otomatis close setelah selesai."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()