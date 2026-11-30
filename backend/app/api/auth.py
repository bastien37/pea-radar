"""Comptes : inscription sur validation de l'administrateur, e-mail confirmé, mot de passe oublié."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import (
    clear_session_cookie,
    client_ip,
    create_token,
    get_current_user,
    hash_password,
    is_admin,
    rate_limiter,
    set_session_cookie,
    user_from_token,
    verify_password,
)
from app.services.alerts import try_send

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)
VERIFY_MINUTES = 48 * 60
RESET_MINUTES = 60


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(max_length=1000)
    password: str = Field(min_length=12, max_length=128)


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def _throttle(request: Request, email: str) -> None:
    s = get_settings()
    rate_limiter.check(f"ip:{client_ip(request)}", s.login_max_attempts * 4, s.login_window_seconds)
    rate_limiter.check(f"mail:{email}", s.login_max_attempts, s.login_window_seconds)


def mail(to: str, subject: str, body: str) -> None:
    if try_send(to, subject, body) is not None and get_settings().environment == "dev":
        log.warning("E-mail non envoyé (SMTP absent) à %s : %s\n%s", to, subject, body)


def _user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "is_admin": is_admin(user)}


def _send_verification(user: User) -> None:
    link = f"{get_settings().app_url}/api/auth/verify?token={create_token(user, 'verify', VERIFY_MINUTES)}"
    mail(user.email, "PEA Radar : confirmez votre adresse e-mail",
         f"Pour confirmer votre adresse, ouvrez ce lien (valable 48 heures) :\n{link}")


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: Credentials, request: Request, db: Session = Depends(get_db)) -> dict:
    email = body.email.lower()
    _throttle(request, email)
    if not get_settings().allowed(email):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cette adresse n'est pas autorisée à s'inscrire")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Inscription impossible avec cet e-mail")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    _send_verification(user)
    return {"detail": "Compte créé. Confirmez votre adresse avec le lien reçu par e-mail."}


@router.get("/verify", include_in_schema=False)
def verify(token: str, db: Session = Depends(get_db)) -> RedirectResponse:
    user = user_from_token(token, "verify", db)
    if user is None:
        return RedirectResponse("/?verified=0", status.HTTP_303_SEE_OTHER)
    if not user.email_verified:
        user.email_verified = True
        user.approved = user.approved or is_admin(user)
        db.commit()
        admin = get_settings().admin_email
        if not user.approved and admin:
            mail(admin, f"PEA Radar : demande de compte de {user.email}",
                 f"{user.email} demande l'accès. Pour valider ou refuser :\n{get_settings().app_url}/admin")
    return RedirectResponse("/?verified=1", status.HTTP_303_SEE_OTHER)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    email = body.email.lower()
    _throttle(request, email)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Identifiants invalides")
    if not user.email_verified:
        _send_verification(user)
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Adresse non confirmée : un nouveau lien vient de vous être envoyé")
    if not user.approved:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Votre compte attend la validation de l'administrateur")
    set_session_cookie(response, create_token(user))
    return _user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)) -> None:
    user.token_version += 1  # invalide tous les jetons déjà émis
    db.merge(user)
    db.commit()
    clear_session_cookie(response)


@router.post("/forgot", status_code=status.HTTP_204_NO_CONTENT)
def forgot(body: EmailIn, request: Request, db: Session = Depends(get_db)) -> None:
    """Répond toujours pareil, pour ne pas révéler quelles adresses ont un compte."""
    email = body.email.lower()
    _throttle(request, email)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        link = f"{get_settings().app_url}/?reset={create_token(user, 'reset', RESET_MINUTES)}"
        mail(user.email, "PEA Radar : nouveau mot de passe",
             f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 1 heure) :\n{link}\n\n"
             "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.")


@router.post("/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset(body: ResetIn, request: Request, db: Session = Depends(get_db)) -> None:
    rate_limiter.check(f"ip:{client_ip(request)}", get_settings().login_max_attempts * 4,
                       get_settings().login_window_seconds)
    user = user_from_token(body.token, "reset", db)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien invalide ou expiré")
    user.password_hash = hash_password(body.password)
    user.token_version += 1  # lien à usage unique, et toutes les sessions sont fermées
    db.commit()


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChange, request: Request, response: Response,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    _throttle(request, user.email)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Mot de passe actuel incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le nouveau mot de passe doit être différent")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # déconnecte toutes les autres sessions
    db.merge(user)
    db.commit()
    set_session_cookie(response, create_token(user))  # et conserve celle-ci


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(body: PasswordIn, request: Request, response: Response,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Supprime le compte et, par cascade, portefeuille, alertes et backtests."""
    _throttle(request, user.email)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Mot de passe incorrect")
    db.delete(db.merge(user))
    db.commit()
    clear_session_cookie(response)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return _user_out(user)
