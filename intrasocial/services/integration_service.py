"""Async external LAN integrations and concurrent webhook dispatch service."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from intrasocial.core.database import get_db


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_webhook_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Integration target_url must be a valid http:// or https:// URL.")
    return cleaned


async def create_integration(
    name: str,
    target_url: str,
    event_type: str,
    created_by: int,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new external LAN webhook integration."""
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise ValueError("Integration name must be at least 2 characters.")
    clean_url = _validate_webhook_url(target_url)
    clean_event = event_type.strip() or "post.created"
    now = _utc_now_iso()

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO integrations (name, target_url, event_type, is_enabled, created_by, created_at)
            VALUES (?, ?, ?, 1, ?, ?)
            """,
            (clean_name, clean_url, clean_event, created_by, now),
        )
        await db.commit()
        integration_id = cur.lastrowid
        row_cur = await db.execute("SELECT * FROM integrations WHERE id = ?", (integration_id,))
        row = await row_cur.fetchone()
    return dict(row)  # type: ignore[arg-type]


async def list_integrations(db_path: Path | None = None) -> list[dict[str, Any]]:
    """List configured external webhook integrations."""
    async with get_db(db_path) as db:
        cur = await db.execute("SELECT * FROM integrations ORDER BY id DESC")
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def delete_integration(integration_id: int, db_path: Path | None = None) -> bool:
    """Remove a configured external integration."""
    async with get_db(db_path) as db:
        cur = await db.execute("DELETE FROM integrations WHERE id = ?", (integration_id,))
        await db.commit()
        if cur.rowcount == 0:
            raise ValueError("Integration not found.")
    return True


async def _send_single_webhook(
    client: httpx.AsyncClient,
    integration: dict[str, Any],
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    try:
        resp = await client.post(
            integration["target_url"],
            json={"event": event_type, "timestamp": _utc_now_iso(), "data": payload},
        )
        return {
            "id": integration["id"],
            "name": integration["name"],
            "status": f"HTTP {resp.status_code}",
            "ok": 200 <= resp.status_code < 300,
        }
    except Exception as exc:
        return {
            "id": integration["id"],
            "name": integration["name"],
            "status": f"Unreachable ({type(exc).__name__})",
            "ok": False,
        }


async def dispatch_event_webhooks(
    event_type: str,
    payload: dict[str, Any],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Concurrently fire outbound HTTP webhooks to all enabled matching integrations."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            "SELECT * FROM integrations WHERE is_enabled = 1 AND (event_type = ? OR event_type = '*')",
            (event_type,),
        )
        rows = [dict(r) for r in await cur.fetchall()]

    if not rows:
        return []

    async with httpx.AsyncClient(timeout=3.0) as client:
        results = await asyncio.gather(
            *[_send_single_webhook(client, item, event_type, payload) for item in rows]
        )

    now = _utc_now_iso()
    async with get_db(db_path) as db:
        for res in results:
            await db.execute(
                "UPDATE integrations SET last_status = ?, last_checked_at = ? WHERE id = ?",
                (res["status"], now, res["id"]),
            )
        await db.commit()
    return list(results)


async def check_all_integrations_health(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Concurrently probe all registered integrations using asyncio.gather and httpx."""
    integrations = await list_integrations(db_path=db_path)
    if not integrations:
        return []

    async def probe(client: httpx.AsyncClient, item: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await client.get(item["target_url"])
            status_str = f"Reachable (HTTP {resp.status_code})"
        except Exception as exc:
            status_str = f"Unreachable ({type(exc).__name__})"
        return {"id": item["id"], "name": item["name"], "status": status_str}

    async with httpx.AsyncClient(timeout=2.5) as client:
        results = await asyncio.gather(*[probe(client, item) for item in integrations])

    now = _utc_now_iso()
    async with get_db(db_path) as db:
        for res in results:
            await db.execute(
                "UPDATE integrations SET last_status = ?, last_checked_at = ? WHERE id = ?",
                (res["status"], now, res["id"]),
            )
        await db.commit()
    return list(results)
