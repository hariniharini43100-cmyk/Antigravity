"""Service layer for ciphertext-only E2EE direct messaging."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from intrasocial.core.database import get_db
from intrasocial.models.entities import Message


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def store_encrypted_message(
    sender_id: int,
    recipient_id: int,
    ciphertext_b64: str,
    nonce_b64: str,
    aad: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist an already-encrypted direct message envelope (server never sees plaintext)."""
    msg = Message(
        sender_id=sender_id,
        recipient_id=recipient_id,
        ciphertext_b64=ciphertext_b64,
        nonce_b64=nonce_b64,
        aad=aad,
        created_at=_utc_now_iso(),
    )
    msg.validate()

    async with get_db(db_path) as db:
        rec_cur = await db.execute(
            "SELECT id FROM users WHERE id = ? AND is_active = 1",
            (recipient_id,),
        )
        if not await rec_cur.fetchone():
            raise ValueError("Recipient user not found.")

        cur = await db.execute(
            """
            INSERT INTO messages (sender_id, recipient_id, ciphertext_b64, nonce_b64, aad, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (
                msg.sender_id,
                msg.recipient_id,
                msg.ciphertext_b64,
                msg.nonce_b64,
                msg.aad,
                msg.created_at,
            ),
        )
        await db.commit()
        message_id = cur.lastrowid

        row_cur = await db.execute(
            """
            SELECT
                m.*,
                su.username AS sender_username,
                ru.username AS recipient_username
            FROM messages m
            JOIN users su ON su.id = m.sender_id
            JOIN users ru ON ru.id = m.recipient_id
            WHERE m.id = ?
            """,
            (message_id,),
        )
        row = await row_cur.fetchone()
    return Message.from_row(row).to_dict()  # type: ignore[arg-type]


async def get_conversation(
    user_id: int,
    peer_id: int,
    mark_read: bool = True,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return encrypted message envelopes between two peers and optionally mark incoming read."""
    async with get_db(db_path) as db:
        if mark_read:
            await db.execute(
                """
                UPDATE messages
                SET is_read = 1
                WHERE sender_id = ? AND recipient_id = ? AND is_read = 0
                """,
                (peer_id, user_id),
            )
            await db.commit()

        cur = await db.execute(
            """
            SELECT
                m.*,
                su.username AS sender_username,
                ru.username AS recipient_username
            FROM messages m
            JOIN users su ON su.id = m.sender_id
            JOIN users ru ON ru.id = m.recipient_id
            WHERE (m.sender_id = ? AND m.recipient_id = ?)
               OR (m.sender_id = ? AND m.recipient_id = ?)
            ORDER BY m.created_at ASC, m.id ASC
            """,
            (user_id, peer_id, peer_id, user_id),
        )
        rows = await cur.fetchall()
    return [Message.from_row(r).to_dict() for r in rows]


async def get_unread_summary(user_id: int, db_path: Path | None = None) -> dict[str, Any]:
    """Return total and per-sender unread message counts for a user."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT sender_id, COUNT(*) AS unread_count
            FROM messages
            WHERE recipient_id = ? AND is_read = 0
            GROUP BY sender_id
            """,
            (user_id,),
        )
        rows = await cur.fetchall()
    by_sender = {int(r["sender_id"]): int(r["unread_count"]) for r in rows}
    return {
        "total_unread": sum(by_sender.values()),
        "by_sender": by_sender,
    }
