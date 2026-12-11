"""Async httpx client for the IntraSocial Streamlit frontend using asyncio.gather."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from intrasocial.config import settings


def run_async(coro: Any) -> Any:
    """Execute an async coroutine safely from Streamlit's synchronous script thread."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Fallback when an event loop is already bound to the thread
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class ApiError(Exception):
    """Raised when the REST API returns a non-2xx response or cannot be reached."""


def _headers(token: str | None = None) -> dict[str, str]:
    hdrs = {"Accept": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    return hdrs


async def _request(
    method: str,
    path: str,
    token: str | None = None,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
) -> Any:
    url = f"{settings.api_base_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.request(
                method,
                url,
                headers=_headers(token),
                json=json_body,
                params=params,
            )
    except httpx.HTTPError as exc:
        raise ApiError(f"Cannot reach IntraSocial API at {settings.api_base_url}: {exc}") from exc

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        raise ApiError(str(detail))
    return resp.json()


async def login(username: str, password: str) -> dict[str, Any]:
    return await _request("POST", "/api/v1/auth/login", json_body={"username": username, "password": password})


async def register(
    username: str,
    display_name: str,
    email: str,
    password: str,
    department: str,
    bio: str,
) -> dict[str, Any]:
    return await _request(
        "POST",
        "/api/v1/auth/register",
        json_body={
            "username": username,
            "display_name": display_name,
            "email": email,
            "password": password,
            "department": department,
            "bio": bio,
        },
    )


async def fetch_workspace_snapshot(
    token: str,
    page: int = 1,
    page_size: int = 10,
    department: str | None = None,
    tag: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Concurrently load feed, team directory, unread DMs, and integrations via asyncio.gather."""
    feed_params: dict[str, Any] = {"page": page, "page_size": page_size}
    if department and department != "All":
        feed_params["department"] = department
    if tag:
        feed_params["tag"] = tag
    if query:
        feed_params["q"] = query

    async with httpx.AsyncClient(timeout=8.0) as client:
        hdrs = _headers(token)
        base = settings.api_base_url.rstrip("/")

        async def _get(path: str, params: dict[str, Any] | None = None) -> Any:
            resp = await client.get(f"{base}{path}", headers=hdrs, params=params)
            if resp.status_code >= 400:
                try:
                    detail = resp.json().get("detail", resp.text)
                except Exception:
                    detail = resp.text
                raise ApiError(str(detail))
            return resp.json()

        try:
            feed, users, unread, integrations = await asyncio.gather(
                _get("/api/v1/posts", params=feed_params),
                _get("/api/v1/users"),
                _get("/api/v1/messages/unread"),
                _get("/api/v1/integrations"),
            )
        except httpx.HTTPError as exc:
            raise ApiError(f"Cannot reach IntraSocial API at {settings.api_base_url}: {exc}") from exc

    return {
        "feed": feed,
        "users": users,
        "unread": unread,
        "integrations": integrations,
    }


async def create_post(token: str, title: str, content: str, department: str, tags: list[str]) -> dict[str, Any]:
    return await _request(
        "POST",
        "/api/v1/posts",
        token=token,
        json_body={"title": title, "content": content, "department": department, "tags": tags},
    )


async def delete_post(token: str, post_id: int) -> dict[str, Any]:
    return await _request("DELETE", f"/api/v1/posts/{post_id}", token=token)


async def toggle_like(token: str, post_id: int) -> dict[str, Any]:
    return await _request("POST", f"/api/v1/posts/{post_id}/like", token=token)


async def fetch_comments(token: str, post_id: int) -> list[dict[str, Any]]:
    return await _request("GET", f"/api/v1/posts/{post_id}/comments", token=token)


async def add_comment(token: str, post_id: int, content: str) -> dict[str, Any]:
    return await _request(
        "POST",
        f"/api/v1/posts/{post_id}/comments",
        token=token,
        json_body={"content": content},
    )


async def fetch_conversation(token: str, peer_id: int) -> list[dict[str, Any]]:
    return await _request("GET", f"/api/v1/messages/conversation/{peer_id}", token=token)


async def send_encrypted_message(
    token: str,
    recipient_id: int,
    ciphertext_b64: str,
    nonce_b64: str,
    aad: str,
) -> dict[str, Any]:
    return await _request(
        "POST",
        "/api/v1/messages",
        token=token,
        json_body={
            "recipient_id": recipient_id,
            "ciphertext_b64": ciphertext_b64,
            "nonce_b64": nonce_b64,
            "aad": aad,
        },
    )


async def update_profile(token: str, display_name: str, department: str, bio: str) -> dict[str, Any]:
    return await _request(
        "PATCH",
        "/api/v1/users/me",
        token=token,
        json_body={"display_name": display_name, "department": department, "bio": bio},
    )


async def update_user_role(token: str, user_id: int, role: str) -> dict[str, Any]:
    return await _request(
        "PATCH",
        f"/api/v1/users/{user_id}/role",
        token=token,
        json_body={"role": role},
    )


async def create_integration(token: str, name: str, target_url: str, event_type: str) -> dict[str, Any]:
    return await _request(
        "POST",
        "/api/v1/integrations",
        token=token,
        json_body={"name": name, "target_url": target_url, "event_type": event_type},
    )


async def delete_integration(token: str, integration_id: int) -> dict[str, Any]:
    return await _request("DELETE", f"/api/v1/integrations/{integration_id}", token=token)


async def run_integrations_health_check(token: str) -> list[dict[str, Any]]:
    return await _request("POST", "/api/v1/integrations/health-check", token=token)
