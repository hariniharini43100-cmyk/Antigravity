"""Authentication, user directory, and profile management services."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from intrasocial.core.database import get_db
from intrasocial.core.security import (
    AuthenticationError,
    create_access_token,
    generate_e2ee_keypair,
    hash_password,
)
from intrasocial.models.entities import User


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def register_user(
    username: str,
    display_name: str,
    email: str,
    password: str,
    department: str = "General",
    bio: str = "",
    role: str = "member",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new user, provision PBKDF2 hash and X25519 E2EE keypair, and return auth payload."""
    pw_hash, pw_salt = hash_password(password)
    key_bundle = generate_e2ee_keypair(password)
    user = User(
        username=username,
        display_name=display_name,
        email=email,
        department=department,
        bio=bio,
        role=role,
        public_key_b64=key_bundle["public_key_b64"],
        password_hash=pw_hash,
        password_salt=pw_salt,
        encrypted_private_key_b64=key_bundle["encrypted_private_key_b64"],
        key_salt_b64=key_bundle["key_salt_b64"],
        key_nonce_b64=key_bundle["key_nonce_b64"],
        created_at=_utc_now_iso(),
    )
    user.validate()

    async with get_db(db_path) as db:
        cur = await db.execute(
            "SELECT id FROM users WHERE username = ?",
            (user.username,),
        )
        if await cur.fetchone():
            raise ValueError(f"Username '{user.username}' is already taken.")

        insert_cur = await db.execute(
            """
            INSERT INTO users (
                username, display_name, email, department, bio, role,
                password_hash, password_salt,
                public_key_b64, encrypted_private_key_b64, key_salt_b64, key_nonce_b64,
                is_active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                user.username,
                user.display_name,
                user.email,
                user.department,
                user.bio,
                user.role,
                pw_hash,
                pw_salt,
                key_bundle["public_key_b64"],
                key_bundle["encrypted_private_key_b64"],
                key_bundle["key_salt_b64"],
                key_bundle["key_nonce_b64"],
                user.created_at,
            ),
        )
        await db.commit()
        user.id = insert_cur.lastrowid

    token = create_access_token(user_id=user.id, username=user.username, role=user.role)  # type: ignore[arg-type]
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user.to_dict(),
        "key_bundle": user.to_key_bundle(),
    }


async def authenticate_user(
    username: str,
    password: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Verify credentials and return a signed Bearer token and encrypted E2EE key bundle."""
    normalized = username.strip().lower()
    async with get_db(db_path) as db:
        cur = await db.execute("SELECT * FROM users WHERE username = ?", (normalized,))
        row = await cur.fetchone()
    if not row:
        raise AuthenticationError("Invalid username or password.")
    user = User.from_row(row)
    if not user.is_active:
        raise AuthenticationError("This account has been deactivated by an administrator.")
    if not user.check_password(password):
        raise AuthenticationError("Invalid username or password.")

    token = create_access_token(user_id=user.id, username=user.username, role=user.role)  # type: ignore[arg-type]
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user.to_dict(),
        "key_bundle": user.to_key_bundle(),
    }


async def get_user_by_id(user_id: int, db_path: Path | None = None) -> User | None:
    """Retrieve a User entity by ID."""
    async with get_db(db_path) as db:
        cur = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = await cur.fetchone()
    return User.from_row(row) if row else None


async def list_users(
    department: str | None = None,
    search: str | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return all active team directory profiles, optionally filtered."""
    query = "SELECT * FROM users WHERE is_active = 1"
    params: list[Any] = []
    if department and department.lower() != "all":
        query += " AND LOWER(department) = LOWER(?)"
        params.append(department.strip())
    if search:
        like_val = f"%{search.strip()}%"
        query += " AND (LOWER(username) LIKE LOWER(?) OR LOWER(display_name) LIKE LOWER(?) OR LOWER(department) LIKE LOWER(?))"
        params.extend([like_val, like_val, like_val])
    query += " ORDER BY display_name ASC"

    async with get_db(db_path) as db:
        cur = await db.execute(query, params)
        rows = await cur.fetchall()
    return [User.from_row(r).to_dict() for r in rows]


async def update_user_profile(
    user_id: int,
    display_name: str | None = None,
    department: str | None = None,
    bio: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Update mutable profile attributes for a user."""
    user = await get_user_by_id(user_id, db_path=db_path)
    if not user:
        raise ValueError("User not found.")

    new_display = display_name.strip() if display_name is not None else user.display_name
    new_dept = department.strip() if department is not None else user.department
    new_bio = bio.strip() if bio is not None else user.bio

    user.display_name = new_display
    user.department = new_dept or "General"
    user.bio = new_bio
    user.validate()

    async with get_db(db_path) as db:
        await db.execute(
            "UPDATE users SET display_name = ?, department = ?, bio = ? WHERE id = ?",
            (user.display_name, user.department, user.bio, user_id),
        )
        await db.commit()
    return user.to_dict()


async def update_user_role(
    target_user_id: int,
    new_role: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Admin-only role update for a user."""
    user = await get_user_by_id(target_user_id, db_path=db_path)
    if not user:
        raise ValueError("User not found.")
    user.role = new_role.strip().lower()
    user.validate()

    async with get_db(db_path) as db:
        await db.execute("UPDATE users SET role = ? WHERE id = ?", (user.role, target_user_id))
        await db.commit()
    return user.to_dict()
