"""Async SQLite connection management and schema initialization."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

import aiosqlite

from intrasocial.config import settings
from intrasocial.core.security import generate_e2ee_keypair, hash_password

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    email TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'General',
    bio TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'member',
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    public_key_b64 TEXT NOT NULL,
    encrypted_private_key_b64 TEXT NOT NULL,
    key_salt_b64 TEXT NOT NULL,
    key_nonce_b64 TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'General',
    tags_json TEXT NOT NULL DEFAULT '[]',
    likes_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (author_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS post_likes (
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (post_id, user_id),
    FOREIGN KEY (post_id) REFERENCES posts (id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (post_id) REFERENCES posts (id) ON DELETE CASCADE,
    FOREIGN KEY (author_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL,
    ciphertext_b64 TEXT NOT NULL,
    nonce_b64 TEXT NOT NULL,
    aad TEXT NOT NULL DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (sender_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (recipient_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS integrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    target_url TEXT NOT NULL,
    event_type TEXT NOT NULL DEFAULT 'post.created',
    is_enabled INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    last_status TEXT NOT NULL DEFAULT 'Not tested',
    last_checked_at TEXT,
    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_posts_created_at ON posts (created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments (post_id, id ASC);
CREATE INDEX IF NOT EXISTS idx_messages_pair ON messages (sender_id, recipient_id, id ASC);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def get_db(db_path: Path | None = None) -> AsyncIterator[aiosqlite.Connection]:
    """Yield an async SQLite connection configured with WAL and foreign keys."""
    resolved = db_path or settings.db_path
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(str(resolved))
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    await conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
    finally:
        await conn.close()


async def init_database(db_path: Path | None = None, seed_demo: bool | None = None) -> None:
    """Create tables and optionally seed initial non-emoji LAN demo data."""
    should_seed = (
        seed_demo
        if seed_demo is not None
        else os.getenv("INTRASOCIAL_SEED_DEMO", "1") != "0"
    )
    async with get_db(db_path) as db:
        await db.executescript(SCHEMA_SQL)
        await db.commit()

        if not should_seed:
            return

        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM users")
        row = await cursor.fetchone()
        if row and int(row["cnt"]) > 0:
            return

        now = _utc_now_iso()
        demo_accounts = [
            (
                "admin",
                "Elena Vance",
                "elena.vance@intrasocial.local",
                "Operations",
                "Platform administrator and internal communications lead.",
                "admin",
                "Admin@1234",
            ),
            (
                "alice",
                "Alice Chen",
                "alice.chen@intrasocial.local",
                "Engineering",
                "Backend systems architect focused on internal LAN tooling.",
                "member",
                "Alice@1234",
            ),
            (
                "bob",
                "Bob Patel",
                "bob.patel@intrasocial.local",
                "Security",
                "Network security analyst overseeing zero-trust messaging.",
                "member",
                "Bob@1234",
            ),
        ]

        user_ids: dict[str, int] = {}
        for username, display_name, email, dept, bio, role, password in demo_accounts:
            pw_hash, pw_salt = hash_password(password)
            key_bundle = generate_e2ee_keypair(password)
            cur = await db.execute(
                """
                INSERT INTO users (
                    username, display_name, email, department, bio, role,
                    password_hash, password_salt,
                    public_key_b64, encrypted_private_key_b64, key_salt_b64, key_nonce_b64,
                    is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    username,
                    display_name,
                    email,
                    dept,
                    bio,
                    role,
                    pw_hash,
                    pw_salt,
                    key_bundle["public_key_b64"],
                    key_bundle["encrypted_private_key_b64"],
                    key_bundle["key_salt_b64"],
                    key_bundle["key_nonce_b64"],
                    now,
                ),
            )
            user_ids[username] = cur.lastrowid  # type: ignore[assignment]

        sample_posts = [
            (
                user_ids["admin"],
                "Welcome to IntraSocial LAN Workspace",
                "IntraSocial is now live on the internal network. Use the Feed for department updates, Directory for team contacts, and Direct Messages for end-to-end encrypted conversations.",
                "Operations",
                json.dumps(["announcement", "onboarding"]),
            ),
            (
                user_ids["alice"],
                "Release Notes: Internal API v1.0",
                "The local REST API is accepting authenticated webhook integrations at /api/v1/integrations. OpenAPI documentation is available on port 8000.",
                "Engineering",
                json.dumps(["api", "release"]),
            ),
            (
                user_ids["bob"],
                "End-to-End Encryption Verification",
                "All direct messages are encrypted client-side using X25519 key agreement and AES-256-GCM before leaving your browser session.",
                "Security",
                json.dumps(["security", "e2ee"]),
            ),
        ]
        for author_id, title, content, dept, tags_json in sample_posts:
            await db.execute(
                """
                INSERT INTO posts (author_id, title, content, department, tags_json, likes_count, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (author_id, title, content, dept, tags_json, now),
            )

        await db.execute(
            """
            INSERT INTO comments (post_id, author_id, content, created_at)
            VALUES (1, ?, 'Confirmed connectivity from Engineering subnet.', ?)
            """,
            (user_ids["alice"], now),
        )
        await db.commit()
