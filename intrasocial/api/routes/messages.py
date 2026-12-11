"""Ciphertext-only E2EE direct messaging routes."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request, status

from intrasocial.api.schemas import EncryptedMessageCreateRequest
from intrasocial.core.decorators import AuthContext, require_auth
from intrasocial.services import message_service

router = APIRouter(prefix="/api/v1/messages", tags=["Encrypted Messages"])


@router.post("", status_code=status.HTTP_201_CREATED)
@require_auth
async def send_encrypted_message(
    payload: EncryptedMessageCreateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await message_service.store_encrypted_message(
            sender_id=current_user.user_id,  # type: ignore[union-attr]
            recipient_id=payload.recipient_id,
            ciphertext_b64=payload.ciphertext_b64,
            nonce_b64=payload.nonce_b64,
            aad=payload.aad,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/unread")
@require_auth
async def get_unread_counts(
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    return await message_service.get_unread_summary(
        user_id=current_user.user_id,  # type: ignore[union-attr]
        db_path=db_path,
    )


@router.get("/conversation/{peer_id}")
@require_auth
async def fetch_conversation(
    peer_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> list[dict]:
    db_path = getattr(request.app.state, "db_path", None)
    return await message_service.get_conversation(
        user_id=current_user.user_id,  # type: ignore[union-attr]
        peer_id=peer_id,
        mark_read=True,
        db_path=db_path,
    )
