"""Helper autentikasi:
- Hash & verify password (bcrypt)
- JWT access token (HS256)
- Baca user dari cookie HttpOnly
- Dependency guards: require_user / require_admin (keduanya redirect 303, bukan 307)
"""

from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User


def _redirect_ke_login(url: str) -> HTTPException:
    """Guard abort: lempar HTTPException 303 + Location header supaya browser benar-benar
    melakukan redirect (307 polos tanpa header Location tidak akan di-follow)."""
    return HTTPException(
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Location": url},
    )


def hash_password(password: str) -> str:
    """Hash password dengan bcrypt (salt random)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password_plain: str, password_hash: str) -> bool:
    """Cocokkan password plain dengan hash bcrypt. False kalau error (mis. format hash salah)."""
    try:
        return bcrypt.checkpw(password_plain.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def buat_token_akses(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Buat JWT access token (HS256). Default kadaluarsa mengikuti settings."""
    payload = data.copy()
    kadaluarsa = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload["exp"] = kadaluarsa
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def ambil_user_dari_cookie(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    """Decode JWT dari cookie 'access_token' dan kembalikan User. None kalau gagal/expired."""
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        if token.startswith("Bearer "):
            token = token.split(" ", 1)[1]
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username = payload.get("sub")
        if not username:
            return None
        return db.query(User).filter(User.username == username).first()
    except JWTError:
        return None


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency: pastikan ada user login, kalau tidak → redirect ke /login."""
    user = ambil_user_dari_cookie(request, db)
    if not user:
        raise _redirect_ke_login("/login")
    return user


def require_admin(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency: pastikan user login DAN role admin."""
    user = require_user(request, db)
    if user.role.value != "admin":
        raise _redirect_ke_login("/mahasiswa/dashboard")
    return user