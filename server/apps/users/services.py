from pathlib import Path

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.utils import IntegrityError

from apps.core.exceptions import AppError

from .models import Role, User


def list_users(page: int, limit: int) -> tuple[list[User], int]:
    qs = User.objects.all()
    offset = (page - 1) * limit
    return list(qs[offset : offset + limit]), qs.count()


def get_user(user_id) -> User:
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise AppError.not_found("USER_NOT_FOUND", "User not found")
    return user


def _ensure_email_free(email: str, exclude_id=None) -> None:
    qs = User.objects.filter(email=email)
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise AppError.conflict("EMAIL_EXISTS", "Email already in use")


def create_user(*, name: str, email: str, password: str, role: str = Role.USER) -> User:
    _ensure_email_free(email)
    try:
        return User.objects.create(
            name=name, email=email, role=role, password_hash=make_password(password)
        )
    except IntegrityError as exc:
        raise AppError.conflict("EMAIL_EXISTS", "Email already in use") from exc


def update_user(user_id, changes: dict) -> User:
    user = get_user(user_id)
    if "email" in changes:
        _ensure_email_free(changes["email"], exclude_id=user.pk)
    for field, value in changes.items():
        setattr(user, field, value)
    try:
        user.save()
    except IntegrityError as exc:
        raise AppError.conflict("EMAIL_EXISTS", "Email already in use") from exc
    return user


def delete_user(user_id) -> dict:
    from apps.intake.models import Artifact

    with transaction.atomic():
        user = get_user(user_id)
        artifact_paths = list(
            Artifact.objects.filter(owner_id=user.pk).values_list("storage_path", flat=True)
        )
        user.delete()
        if artifact_paths:
            transaction.on_commit(
                lambda: [Path(p).unlink(missing_ok=True) for p in artifact_paths if p]
            )
    return {"id": str(user_id)}


def verify_credentials(email: str, password: str) -> User | None:
    user = User.objects.filter(email=email).first()
    return user if user and check_password(password, user.password_hash) else None
