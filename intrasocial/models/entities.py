"""Domain entity classes demonstrating OOP encapsulation, validation, and serialization."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Mapping

from intrasocial.core.security import (
    decrypt_direct_message,
    encrypt_direct_message,
    verify_password,
)

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
_VALID_ROLES = {"member", "admin"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class BaseEntity(ABC):
    """Abstract base class for all persistent IntraSocial domain entities."""

    def __init__(self, entity_id: int | None = None, created_at: str | None = None) -> None:
        self.id = entity_id
        self.created_at = created_at or _utc_now_iso()

    @abstractmethod
    def validate(self) -> None:
        """Validate entity invariants, raising ValueError if invalid."""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """Serialize public entity fields to a JSON-compatible dictionary."""

    @classmethod
    @abstractmethod
    def from_row(cls, row: Mapping[str, Any]) -> BaseEntity:
        """Hydrate an entity instance from a database row."""


class User(BaseEntity):
    """Represents a LAN platform member with RBAC role and E2EE key material."""

    def __init__(
        self,
        username: str,
        display_name: str,
        email: str,
        department: str = "General",
        bio: str = "",
        role: str = "member",
        public_key_b64: str = "",
        password_hash: str = "",
        password_salt: str = "",
        encrypted_private_key_b64: str = "",
        key_salt_b64: str = "",
        key_nonce_b64: str = "",
        is_active: bool = True,
        entity_id: int | None = None,
        created_at: str | None = None,
    ) -> None:
        super().__init__(entity_id=entity_id, created_at=created_at)
        self.username = username.strip().lower()
        self.display_name = display_name.strip()
        self.email = email.strip().lower()
        self.department = department.strip() or "General"
        self.bio = bio.strip()
        self.role = role.strip().lower() or "member"
        self.public_key_b64 = public_key_b64
        self._password_hash = password_hash
        self._password_salt = password_salt
        self._encrypted_private_key_b64 = encrypted_private_key_b64
        self._key_salt_b64 = key_salt_b64
        self._key_nonce_b64 = key_nonce_b64
        self.is_active = bool(is_active)

    def validate(self) -> None:
        if not _USERNAME_RE.match(self.username):
            raise ValueError("Username must be 3-32 characters (letters, numbers, _, ., -).")
        if not self.display_name or len(self.display_name) < 2:
            raise ValueError("Display name must be at least 2 characters.")
        if "@" not in self.email or len(self.email) < 5:
            raise ValueError("A valid internal email address is required.")
        if self.role not in _VALID_ROLES:
            raise ValueError(f"Role must be one of: {', '.join(sorted(_VALID_ROLES))}.")

    def is_admin(self) -> bool:
        return self.role == "admin"

    def check_password(self, raw_password: str) -> bool:
        return verify_password(raw_password, self._password_hash, self._password_salt)

    def to_dict(self) -> dict[str, Any]:
        """Return safe public profile fields without credential hashes or private keys."""
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "email": self.email,
            "department": self.department,
            "bio": self.bio,
            "role": self.role,
            "public_key_b64": self.public_key_b64,
            "is_active": self.is_active,
            "created_at": self.created_at,
        }

    def to_key_bundle(self) -> dict[str, str]:
        """Return the encrypted private key envelope so the client can unlock it locally."""
        return {
            "public_key_b64": self.public_key_b64,
            "encrypted_private_key_b64": self._encrypted_private_key_b64,
            "key_salt_b64": self._key_salt_b64,
            "key_nonce_b64": self._key_nonce_b64,
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> User:
        return cls(
            entity_id=row["id"],
            username=row["username"],
            display_name=row["display_name"],
            email=row["email"],
            department=row["department"],
            bio=row["bio"],
            role=row["role"],
            public_key_b64=row["public_key_b64"],
            password_hash=row["password_hash"],
            password_salt=row["password_salt"],
            encrypted_private_key_b64=row["encrypted_private_key_b64"],
            key_salt_b64=row["key_salt_b64"],
            key_nonce_b64=row["key_nonce_b64"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
        )


class Post(BaseEntity):
    """Represents an internal feed post published by a team member."""

    def __init__(
        self,
        author_id: int,
        title: str,
        content: str,
        department: str = "General",
        tags: list[str] | None = None,
        likes_count: int = 0,
        comments_count: int = 0,
        author_username: str = "",
        author_display_name: str = "",
        liked_by_me: bool = False,
        entity_id: int | None = None,
        created_at: str | None = None,
    ) -> None:
        super().__init__(entity_id=entity_id, created_at=created_at)
        self.author_id = author_id
        self.title = title.strip()
        self.content = content.strip()
        self.department = department.strip() or "General"
        self.tags = [t.strip().lower() for t in (tags or []) if t.strip()]
        self.likes_count = int(likes_count)
        self.comments_count = int(comments_count)
        self.author_username = author_username
        self.author_display_name = author_display_name
        self.liked_by_me = bool(liked_by_me)

    def validate(self) -> None:
        if self.author_id <= 0:
            raise ValueError("Post requires a valid author_id.")
        if not self.title or len(self.title) < 3:
            raise ValueError("Post title must be at least 3 characters.")
        if len(self.title) > 160:
            raise ValueError("Post title cannot exceed 160 characters.")
        if not self.content or len(self.content) < 3:
            raise ValueError("Post content cannot be empty.")
        if len(self.content) > 5000:
            raise ValueError("Post content cannot exceed 5000 characters.")

    def matches_filter(
        self,
        department: str | None = None,
        tag: str | None = None,
        query: str | None = None,
    ) -> bool:
        """Return True if this post satisfies the provided feed filter criteria."""
        if department and department.lower() != "all":
            if self.department.lower() != department.lower():
                return False
        if tag:
            normalized_tag = tag.strip().lower()
            if normalized_tag not in self.tags:
                return False
        if query:
            q = query.strip().lower()
            haystack = f"{self.title} {self.content} {self.author_display_name} {' '.join(self.tags)}".lower()
            if q not in haystack:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "author_id": self.author_id,
            "author_username": self.author_username,
            "author_display_name": self.author_display_name,
            "title": self.title,
            "content": self.content,
            "department": self.department,
            "tags": list(self.tags),
            "likes_count": self.likes_count,
            "comments_count": self.comments_count,
            "liked_by_me": self.liked_by_me,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Post:
        raw_tags = row["tags_json"] if "tags_json" in row.keys() else "[]"
        try:
            tags = json.loads(raw_tags) if isinstance(raw_tags, str) else list(raw_tags)
        except Exception:
            tags = []
        keys = set(row.keys())
        return cls(
            entity_id=row["id"],
            author_id=row["author_id"],
            title=row["title"],
            content=row["content"],
            department=row["department"],
            tags=tags,
            likes_count=row["likes_count"],
            comments_count=row["comments_count"] if "comments_count" in keys else 0,
            author_username=row["author_username"] if "author_username" in keys else "",
            author_display_name=row["author_display_name"] if "author_display_name" in keys else "",
            liked_by_me=bool(row["liked_by_me"]) if "liked_by_me" in keys else False,
            created_at=row["created_at"],
        )


class Comment(BaseEntity):
    """Represents a discussion comment attached to a feed post."""

    def __init__(
        self,
        post_id: int,
        author_id: int,
        content: str,
        author_username: str = "",
        author_display_name: str = "",
        entity_id: int | None = None,
        created_at: str | None = None,
    ) -> None:
        super().__init__(entity_id=entity_id, created_at=created_at)
        self.post_id = post_id
        self.author_id = author_id
        self.content = content.strip()
        self.author_username = author_username
        self.author_display_name = author_display_name

    def validate(self) -> None:
        if self.post_id <= 0 or self.author_id <= 0:
            raise ValueError("Comment requires valid post_id and author_id.")
        if not self.content:
            raise ValueError("Comment content cannot be empty.")
        if len(self.content) > 2000:
            raise ValueError("Comment content cannot exceed 2000 characters.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "post_id": self.post_id,
            "author_id": self.author_id,
            "author_username": self.author_username,
            "author_display_name": self.author_display_name,
            "content": self.content,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Comment:
        keys = set(row.keys())
        return cls(
            entity_id=row["id"],
            post_id=row["post_id"],
            author_id=row["author_id"],
            content=row["content"],
            author_username=row["author_username"] if "author_username" in keys else "",
            author_display_name=row["author_display_name"] if "author_display_name" in keys else "",
            created_at=row["created_at"],
        )


class Message(BaseEntity):
    """Represents an end-to-end encrypted direct message between two users."""

    def __init__(
        self,
        sender_id: int,
        recipient_id: int,
        ciphertext_b64: str,
        nonce_b64: str,
        aad: str = "",
        is_read: bool = False,
        sender_username: str = "",
        recipient_username: str = "",
        entity_id: int | None = None,
        created_at: str | None = None,
    ) -> None:
        super().__init__(entity_id=entity_id, created_at=created_at)
        self.sender_id = sender_id
        self.recipient_id = recipient_id
        self.ciphertext_b64 = ciphertext_b64
        self.nonce_b64 = nonce_b64
        self.aad = aad
        self.is_read = bool(is_read)
        self.sender_username = sender_username
        self.recipient_username = recipient_username

    def validate(self) -> None:
        if self.sender_id <= 0 or self.recipient_id <= 0:
            raise ValueError("Message requires valid sender_id and recipient_id.")
        if self.sender_id == self.recipient_id:
            raise ValueError("Cannot send a direct message to yourself.")
        if not self.ciphertext_b64 or not self.nonce_b64:
            raise ValueError("Encrypted message requires ciphertext_b64 and nonce_b64.")

    @classmethod
    def create_encrypted(
        cls,
        sender_id: int,
        recipient_id: int,
        plaintext: str,
        sender_private_key_b64: str,
        recipient_public_key_b64: str,
    ) -> Message:
        """Factory constructing a validated Message with client-side E2EE ciphertext."""
        aad_context = f"{sender_id}:{recipient_id}"
        encrypted = encrypt_direct_message(
            plaintext=plaintext,
            sender_private_key_b64=sender_private_key_b64,
            recipient_public_key_b64=recipient_public_key_b64,
            aad_context=aad_context,
        )
        msg = cls(
            sender_id=sender_id,
            recipient_id=recipient_id,
            ciphertext_b64=encrypted["ciphertext_b64"],
            nonce_b64=encrypted["nonce_b64"],
            aad=encrypted["aad"],
        )
        msg.validate()
        return msg

    def decrypt(self, own_private_key_b64: str, peer_public_key_b64: str) -> str:
        """Decrypt this message locally using the user's unlocked private key."""
        return decrypt_direct_message(
            ciphertext_b64=self.ciphertext_b64,
            nonce_b64=self.nonce_b64,
            own_private_key_b64=own_private_key_b64,
            peer_public_key_b64=peer_public_key_b64,
            aad_context=self.aad,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "sender_id": self.sender_id,
            "recipient_id": self.recipient_id,
            "sender_username": self.sender_username,
            "recipient_username": self.recipient_username,
            "ciphertext_b64": self.ciphertext_b64,
            "nonce_b64": self.nonce_b64,
            "aad": self.aad,
            "is_read": self.is_read,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Message:
        keys = set(row.keys())
        return cls(
            entity_id=row["id"],
            sender_id=row["sender_id"],
            recipient_id=row["recipient_id"],
            ciphertext_b64=row["ciphertext_b64"],
            nonce_b64=row["nonce_b64"],
            aad=row["aad"],
            is_read=bool(row["is_read"]),
            sender_username=row["sender_username"] if "sender_username" in keys else "",
            recipient_username=row["recipient_username"] if "recipient_username" in keys else "",
            created_at=row["created_at"],
        )
