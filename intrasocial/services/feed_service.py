"""Feed service featuring Python generators for lazy, memory-efficient feed streaming."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Iterator

from intrasocial.core.database import get_db
from intrasocial.models.entities import Comment, Post


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def iter_filtered_posts(
    posts: Iterable[Post],
    department: str | None = None,
    tag: str | None = None,
    query: str | None = None,
) -> Iterator[Post]:
    """Lazy generator yielding posts matching department, tag, and text search criteria."""
    for post in posts:
        if post.matches_filter(department=department, tag=tag, query=query):
            yield post


def stream_feed_batches(
    posts: Iterable[Post],
    batch_size: int = 10,
) -> Iterator[list[Post]]:
    """Lazy generator slicing any iterable of Post entities into fixed-size feed batches."""
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")
    batch: list[Post] = []
    for post in posts:
        batch.append(post)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


async def async_stream_feed(
    viewer_id: int,
    batch_size: int = 10,
    department: str | None = None,
    tag: str | None = None,
    query: str | None = None,
    db_path: Path | None = None,
) -> AsyncIterator[list[Post]]:
    """Async generator yielding paginated feed batches lazily from SQLite."""
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    offset = 0
    chunk_limit = max(batch_size * 2, 20)

    while True:
        async with get_db(db_path) as db:
            sql = """
                SELECT
                    p.*,
                    u.username AS author_username,
                    u.display_name AS author_display_name,
                    (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comments_count,
                    EXISTS(
                        SELECT 1 FROM post_likes pl WHERE pl.post_id = p.id AND pl.user_id = ?
                    ) AS liked_by_me
                FROM posts p
                JOIN users u ON u.id = p.author_id
                ORDER BY p.created_at DESC, p.id DESC
                LIMIT ? OFFSET ?
            """
            cur = await db.execute(sql, (viewer_id, chunk_limit, offset))
            rows = await cur.fetchall()

        if not rows:
            break

        hydrated = [Post.from_row(r) for r in rows]
        filtered_iter = iter_filtered_posts(
            hydrated,
            department=department,
            tag=tag,
            query=query,
        )
        for batch in stream_feed_batches(filtered_iter, batch_size=batch_size):
            yield batch

        if len(rows) < chunk_limit:
            break
        offset += chunk_limit


async def get_feed_page(
    viewer_id: int,
    page: int = 1,
    page_size: int = 10,
    department: str | None = None,
    tag: str | None = None,
    query: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Consume the feed generator up to the requested page while reporting if more pages exist."""
    if page < 1:
        raise ValueError("page must be >= 1.")

    collected: list[Post] = []
    target_count = page * page_size
    has_more = False

    async for batch in async_stream_feed(
        viewer_id=viewer_id,
        batch_size=page_size,
        department=department,
        tag=tag,
        query=query,
        db_path=db_path,
    ):
        for post in batch:
            if len(collected) < target_count:
                collected.append(post)
            else:
                has_more = True
                break
        if has_more:
            break

    start_idx = (page - 1) * page_size
    page_items = collected[start_idx : start_idx + page_size]
    return {
        "page": page,
        "page_size": page_size,
        "has_more": has_more,
        "items": [p.to_dict() for p in page_items],
    }


async def create_post(
    author_id: int,
    title: str,
    content: str,
    department: str = "General",
    tags: list[str] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Validate and persist a new internal feed post."""
    post = Post(
        author_id=author_id,
        title=title,
        content=content,
        department=department,
        tags=tags or [],
        created_at=_utc_now_iso(),
    )
    post.validate()

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO posts (author_id, title, content, department, tags_json, likes_count, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (
                post.author_id,
                post.title,
                post.content,
                post.department,
                json.dumps(post.tags),
                post.created_at,
            ),
        )
        await db.commit()
        post_id = cur.lastrowid

        row_cur = await db.execute(
            """
            SELECT
                p.*,
                u.username AS author_username,
                u.display_name AS author_display_name,
                0 AS comments_count,
                0 AS liked_by_me
            FROM posts p
            JOIN users u ON u.id = p.author_id
            WHERE p.id = ?
            """,
            (post_id,),
        )
        row = await row_cur.fetchone()
    return Post.from_row(row).to_dict()  # type: ignore[arg-type]


async def delete_post(
    post_id: int,
    actor_id: int,
    actor_role: str,
    db_path: Path | None = None,
) -> bool:
    """Delete a post if caller is the author or an administrator."""
    async with get_db(db_path) as db:
        cur = await db.execute("SELECT author_id FROM posts WHERE id = ?", (post_id,))
        row = await cur.fetchone()
        if not row:
            raise ValueError("Post not found.")
        if int(row["author_id"]) != actor_id and actor_role != "admin":
            raise PermissionError("Only the post author or an admin can delete this post.")
        await db.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        await db.commit()
    return True


async def toggle_like(
    post_id: int,
    user_id: int,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Toggle a user's endorsement/like on a post and return updated counts."""
    async with get_db(db_path) as db:
        post_cur = await db.execute("SELECT id FROM posts WHERE id = ?", (post_id,))
        if not await post_cur.fetchone():
            raise ValueError("Post not found.")

        like_cur = await db.execute(
            "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        already_liked = await like_cur.fetchone() is not None
        if already_liked:
            await db.execute(
                "DELETE FROM post_likes WHERE post_id = ? AND user_id = ?",
                (post_id, user_id),
            )
            await db.execute(
                "UPDATE posts SET likes_count = MAX(likes_count - 1, 0) WHERE id = ?",
                (post_id,),
            )
            liked_now = False
        else:
            await db.execute(
                "INSERT INTO post_likes (post_id, user_id, created_at) VALUES (?, ?, ?)",
                (post_id, user_id, _utc_now_iso()),
            )
            await db.execute(
                "UPDATE posts SET likes_count = likes_count + 1 WHERE id = ?",
                (post_id,),
            )
            liked_now = True

        await db.commit()
        count_cur = await db.execute("SELECT likes_count FROM posts WHERE id = ?", (post_id,))
        count_row = await count_cur.fetchone()

    return {
        "post_id": post_id,
        "likes_count": int(count_row["likes_count"]),  # type: ignore[index]
        "liked_by_me": liked_now,
    }


async def add_comment(
    post_id: int,
    author_id: int,
    content: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Add a validated comment to a post."""
    comment = Comment(
        post_id=post_id,
        author_id=author_id,
        content=content,
        created_at=_utc_now_iso(),
    )
    comment.validate()

    async with get_db(db_path) as db:
        post_cur = await db.execute("SELECT id FROM posts WHERE id = ?", (post_id,))
        if not await post_cur.fetchone():
            raise ValueError("Post not found.")

        cur = await db.execute(
            "INSERT INTO comments (post_id, author_id, content, created_at) VALUES (?, ?, ?, ?)",
            (comment.post_id, comment.author_id, comment.content, comment.created_at),
        )
        await db.commit()
        comment_id = cur.lastrowid

        row_cur = await db.execute(
            """
            SELECT c.*, u.username AS author_username, u.display_name AS author_display_name
            FROM comments c
            JOIN users u ON u.id = c.author_id
            WHERE c.id = ?
            """,
            (comment_id,),
        )
        row = await row_cur.fetchone()
    return Comment.from_row(row).to_dict()  # type: ignore[arg-type]


async def list_comments(post_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    """List comments for a post in chronological order."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT c.*, u.username AS author_username, u.display_name AS author_display_name
            FROM comments c
            JOIN users u ON u.id = c.author_id
            WHERE c.post_id = ?
            ORDER BY c.created_at ASC, c.id ASC
            """,
            (post_id,),
        )
        rows = await cur.fetchall()
    return [Comment.from_row(r).to_dict() for r in rows]
