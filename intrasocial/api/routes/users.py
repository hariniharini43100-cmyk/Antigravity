"""Team directory and user profile routes."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Query, Request, status

from intrasocial.api.schemas import ProfileUpdateRequest, RoleUpdateRequest
from intrasocial.core.decorators import AuthContext, audit_action, require_auth, require_role
from intrasocial.services import auth_service

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


@router.get("")
@require_auth
async def list_directory(
    request: Request,
    department: str | None = Query(default=None),
    search: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> list[dict]:
    db_path = getattr(request.app.state, "db_path", None)
    return await auth_service.list_users(department=department, search=search, db_path=db_path)


@router.patch("/me")
@require_auth
@audit_action("user.profile_update")
async def update_my_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await auth_service.update_user_profile(
            user_id=current_user.user_id,  # type: ignore[union-attr]
            display_name=payload.display_name,
            department=payload.department,
            bio=payload.bio,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{user_id}/public-key")
@require_auth
async def get_user_public_key(
    user_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    user = await auth_service.get_user_by_id(user_id, db_path=db_path)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {
        "user_id": user.id,
        "username": user.username,
        "public_key_b64": user.public_key_b64,
    }


@router.patch("/{user_id}/role")
@require_role("admin")
@audit_action("admin.role_update")
async def set_user_role(
    user_id: int,
    payload: RoleUpdateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await auth_service.update_user_role(
            target_user_id=user_id,
            new_role=payload.role,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
