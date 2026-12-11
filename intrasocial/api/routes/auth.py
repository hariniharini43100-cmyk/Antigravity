"""Authentication and session routes."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request, status

from intrasocial.api.schemas import LoginRequest, RegisterRequest
from intrasocial.core.decorators import AuthContext, audit_action, require_auth
from intrasocial.core.security import AuthenticationError
from intrasocial.services import auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
@audit_action("user.register")
async def register(payload: RegisterRequest, request: Request) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await auth_service.register_user(
            username=payload.username,
            display_name=payload.display_name,
            email=payload.email,
            password=payload.password,
            department=payload.department,
            bio=payload.bio,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/login")
@audit_action("user.login")
async def login(payload: LoginRequest, request: Request) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await auth_service.authenticate_user(
            username=payload.username,
            password=payload.password,
            db_path=db_path,
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.get("/me")
@require_auth
async def get_current_profile(
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    user = await auth_service.get_user_by_id(current_user.user_id, db_path=db_path)  # type: ignore[union-attr]
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user.to_dict()
