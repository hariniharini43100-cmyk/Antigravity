"""Authentication, role-based access control, and audit logging decorators."""

from __future__ import annotations

import functools
import inspect
import logging
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import HTTPException, Request, status

from intrasocial.core.security import AuthenticationError, decode_access_token

logger = logging.getLogger("intrasocial.audit")


@dataclass(frozen=True)
class AuthContext:
    """Authenticated caller identity extracted from a verified Bearer token."""

    user_id: int
    username: str
    role: str


def _extract_bearer_token(kwargs: dict[str, Any]) -> str | None:
    """Locate a Bearer token from explicit token kwarg, authorization header, or FastAPI Request."""
    direct_token = kwargs.get("token")
    if isinstance(direct_token, str) and direct_token.strip():
        return direct_token.strip()

    auth_header = kwargs.get("authorization")
    if isinstance(auth_header, str) and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()

    request = kwargs.get("request")
    if isinstance(request, Request):
        header_val = request.headers.get("authorization", "")
        if header_val.lower().startswith("bearer "):
            return header_val[7:].strip()

    for value in kwargs.values():
        if isinstance(value, Request):
            header_val = value.headers.get("authorization", "")
            if header_val.lower().startswith("bearer "):
                return header_val[7:].strip()
    return None


def _resolve_auth_context(kwargs: dict[str, Any]) -> AuthContext:
    existing = kwargs.get("current_user")
    if isinstance(existing, AuthContext):
        return existing

    token = _extract_bearer_token(kwargs)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(token)
        return AuthContext(
            user_id=int(payload["sub"]),
            username=str(payload["username"]),
            role=str(payload["role"]),
        )
    except (AuthenticationError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_auth(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator enforcing Bearer JWT authentication and injecting `current_user`."""
    sig = inspect.signature(func)
    accepts_current_user = "current_user" in sig.parameters

    @functools.wraps(func)
    async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
        auth_ctx = _resolve_auth_context(kwargs)
        if accepts_current_user:
            kwargs["current_user"] = auth_ctx
        return await func(*args, **kwargs)

    @functools.wraps(func)
    def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
        auth_ctx = _resolve_auth_context(kwargs)
        if accepts_current_user:
            kwargs["current_user"] = auth_ctx
        return func(*args, **kwargs)

    wrapper = async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper
    # Preserve parameter signature without forcing FastAPI to expect a body field for `current_user`
    filtered_params = [
        param for name, param in sig.parameters.items() if name != "current_user"
    ]
    wrapper.__signature__ = sig.replace(parameters=filtered_params)  # type: ignore[attr-defined]
    return wrapper


def require_role(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator enforcing role-based access control on top of authentication."""
    allowed = set(allowed_roles)

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(func)
        accepts_current_user = "current_user" in sig.parameters

        @functools.wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            auth_ctx = _resolve_auth_context(kwargs)
            if auth_ctx.role not in allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Insufficient permissions. Required role: {', '.join(sorted(allowed))}.",
                )
            if accepts_current_user:
                kwargs["current_user"] = auth_ctx
            return await func(*args, **kwargs)

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            auth_ctx = _resolve_auth_context(kwargs)
            if auth_ctx.role not in allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Insufficient permissions. Required role: {', '.join(sorted(allowed))}.",
                )
            if accepts_current_user:
                kwargs["current_user"] = auth_ctx
            return func(*args, **kwargs)

        wrapper = async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper
        filtered_params = [
            param for name, param in sig.parameters.items() if name != "current_user"
        ]
        wrapper.__signature__ = sig.replace(parameters=filtered_params)  # type: ignore[attr-defined]
        return wrapper

    return decorator


def audit_action(action_name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator recording structured audit logs for sensitive operations."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(func)

        @functools.wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            actor = kwargs.get("current_user")
            actor_label = actor.username if isinstance(actor, AuthContext) else "anonymous"
            try:
                result = await func(*args, **kwargs)
                logger.info("action=%s actor=%s status=success", action_name, actor_label)
                return result
            except Exception as exc:
                logger.warning(
                    "action=%s actor=%s status=failed reason=%s",
                    action_name,
                    actor_label,
                    type(exc).__name__,
                )
                raise

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            actor = kwargs.get("current_user")
            actor_label = actor.username if isinstance(actor, AuthContext) else "anonymous"
            try:
                result = func(*args, **kwargs)
                logger.info("action=%s actor=%s status=success", action_name, actor_label)
                return result
            except Exception as exc:
                logger.warning(
                    "action=%s actor=%s status=failed reason=%s",
                    action_name,
                    actor_label,
                    type(exc).__name__,
                )
                raise

        wrapper = async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper
        wrapper.__signature__ = sig  # type: ignore[attr-defined]
        return wrapper

    return decorator
