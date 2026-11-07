"""Router autentikasi web (login/logout).
JWT disimpan sebagai HttpOnly cookie agar tidak bisa diakses JavaScript.
"""

import os
from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, UserRole
from app.auth import verify_password, buat_token_akses, ambil_user_dari_cookie


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(tags=["Autentikasi Web"])


def _redirect_ke(role: str) -> RedirectResponse:
    """Redirect ke dashboard sesuai role (admin / mahasiswa)."""
    tujuan = "/admin/dashboard" if role == UserRole.admin.value else "/mahasiswa/dashboard"
    return RedirectResponse(url=tujuan, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/login", response_class=HTMLResponse)
def halaman_login(request: Request, db: Session = Depends(get_db)):
    """Halaman login. Kalau sudah login, langsung redirect ke dashboard sesuai role."""
    user = ambil_user_dari_cookie(request, db)
    if user:
        return _redirect_ke(user.role.value)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None},
    )


@router.post("/login")
def proses_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    """Proses login: cocokkan username/password, set cookie JWT."""
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Username atau Password salah!"},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    token = buat_token_akses(data={"sub": user.username, "role": user.role.value})
    response = _redirect_ke(user.role.value)
    response.set_cookie(
        key="access_token",
        value=f"Bearer {token}",
        httponly=True,
        secure=settings.SECURE_COOKIE,  # aktifkan saat HTTPS (env SECURE_COOKIE=true)
        max_age=86400,                   # 24 jam
        samesite="lax",
    )
    return response


@router.get("/logout")
def logout():
    """Hapus cookie → kembali ke halaman login."""
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie("access_token")
    return response