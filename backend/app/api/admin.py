"""Validation des comptes par l'administrateur (ADMIN_EMAIL)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import mail
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import require_admin

router = APIRouter(prefix="/admin", tags=["admin"])


def _target(user_id: int, admin: User, db: Session) -> User:
    user = db.get(User, user_id)
    if user is None or user.id == admin.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return user


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    users = db.scalars(select(User).where(User.id != admin.id)
                       .order_by(User.approved, User.created_at.desc()))
    return [{"id": u.id, "email": u.email, "created_at": u.created_at,
             "email_verified": u.email_verified, "approved": u.approved} for u in users]


@router.post("/users/{user_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> None:
    user = _target(user_id, admin, db)
    if not user.email_verified:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "L'adresse e-mail n'est pas encore confirmée")
    if not user.approved:
        user.approved = True
        db.commit()
        mail(user.email, "PEA Radar : compte validé",
             f"Votre compte est validé. Connectez-vous sur {get_settings().app_url}")


@router.post("/users/{user_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> None:
    """Refuse une demande, ou retire l'accès à un compte existant (ses données sont supprimées)."""
    db.delete(_target(user_id, admin, db))
    db.commit()
