"""External LAN integrations and concurrent webhook routes."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request, status

from intrasocial.api.schemas import IntegrationCreateRequest
from intrasocial.core.decorators import AuthContext, audit_action, require_auth, require_role
from intrasocial.services import integration_service

router = APIRouter(prefix="/api/v1/integrations", tags=["External Integrations"])


@router.get("")
@require_auth
async def list_configured_integrations(
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> list[dict]:
    db_path = getattr(request.app.state, "db_path", None)
    return await integration_service.list_integrations(db_path=db_path)


@router.post("", status_code=status.HTTP_201_CREATED)
@require_role("admin")
@audit_action("integration.create")
async def register_integration(
    payload: IntegrationCreateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await integration_service.create_integration(
            name=payload.name,
            target_url=payload.target_url,
            event_type=payload.event_type,
            created_by=current_user.user_id,  # type: ignore[union-attr]
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{integration_id}")
@require_role("admin")
@audit_action("integration.delete")
async def remove_integration(
    integration_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        await integration_service.delete_integration(integration_id=integration_id, db_path=db_path)
        return {"deleted": True, "integration_id": integration_id}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/health-check")
@require_auth
async def run_concurrent_health_check(
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> list[dict]:
    db_path = getattr(request.app.state, "db_path", None)
    return await integration_service.check_all_integrations_health(db_path=db_path)


@router.post("/webhook-echo")
async def webhook_echo_receiver(payload: dict) -> dict:
    """Built-in LAN test receiver endpoint to verify outbound webhook delivery."""
    return {"received": True, "event": payload.get("event", "unknown")}
