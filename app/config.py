"""Konfigurasi aplikasi (sumber: environment variable).

Semua nilai punya default supaya bisa jalan lokal tanpa .env,
tapi di production WAJIB di-override (terutama SECRET_KEY).
"""

import os


class Settings:
    # Identitas aplikasi
    PROJECT_NAME: str = "AutoAkademik-NB"
    VERSION: str = "1.0.0"

    # Koneksi MySQL
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: str = os.getenv("DB_PORT", "3306")  # port internal container; compose map 3307→3306 untuk host
    DB_USER: str = os.getenv("DB_USER", "root")
    DB_PASS: str = os.getenv("DB_PASS", "root")
    DB_NAME: str = os.getenv("DB_NAME", "db_autoakademik_nb")

    # Bot WhatsApp (untuk ditampilkan di portal mahasiswa)
    BOT_WA_NUMBER: str = os.getenv("BOT_WA_NUMBER", "6285177450629")

    # JWT & session cookie
    # NOTE: SECRET_KEY default hanya untuk development. Set SECRET_KEY env di production!
    SECRET_KEY: str = os.getenv("SECRET_KEY", "autoakademik_nb_dev_secret_change_me")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))
    # Hanya kirim cookie lewat HTTPS. Set SECURE_COOKIE=true saat deploy ke production (HTTPS).
    SECURE_COOKIE: bool = os.getenv("SECURE_COOKIE", "false").lower() in ("1", "true", "yes")

    @property
    def DATABASE_URL(self) -> str:
        return f"mysql+pymysql://{self.DB_USER}:{self.DB_PASS}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"


settings = Settings()