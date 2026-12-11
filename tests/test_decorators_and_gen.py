"""Unit tests for authentication/RBAC decorators and generator-based feed loading."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from intrasocial.core.decorators import AuthContext, require_auth, require_role
from intrasocial.core.security import create_access_token
from intrasocial.models.entities import Post
from intrasocial.services.feed_service import iter_filtered_posts, stream_feed_batches


def test_require_auth_decorator_blocks_missing_and_allows_valid_token() -> None:
    @require_auth
    async def protected_action(authorization: str | None = None, current_user: AuthContext | None = None) -> str:
        return f"{current_user.username}:{current_user.role}"  # type: ignore[union-attr]

    import asyncio

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(protected_action(authorization=None))
    assert exc_info.value.status_code == 401

    token = create_access_token(user_id=7, username="alice", role="member")
    result = asyncio.run(protected_action(authorization=f"Bearer {token}"))
    assert result == "alice:member"


def test_require_role_decorator_enforces_admin() -> None:
    @require_role("admin")
    async def admin_only(authorization: str | None = None, current_user: AuthContext | None = None) -> str:
        return current_user.username  # type: ignore[union-attr]

    import asyncio

    member_token = create_access_token(user_id=2, username="bob", role="member")
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(admin_only(authorization=f"Bearer {member_token}"))
    assert exc_info.value.status_code == 403

    admin_token = create_access_token(user_id=1, username="admin", role="admin")
    assert asyncio.run(admin_only(authorization=f"Bearer {admin_token}")) == "admin"


def test_feed_generators_stream_and_filter_lazily() -> None:
    posts = [
        Post(
            entity_id=i,
            author_id=1,
            title=f"Update {i}",
            content=f"Details for item {i}",
            department="Engineering" if i % 2 == 0 else "Security",
            tags=["api"] if i % 3 == 0 else ["general"],
        )
        for i in range(1, 12)
    ]

    filtered_gen = iter_filtered_posts(posts, department="Engineering")
    batches = list(stream_feed_batches(filtered_gen, batch_size=2))
    # Even IDs in 1..11 are 2, 4, 6, 8, 10 -> 5 items -> batches of [2, 2, 1]
    assert [len(b) for b in batches] == [2, 2, 1]
    assert [p.id for b in batches for p in b] == [2, 4, 6, 8, 10]
