"""Feed posts, generator-backed pagination, comments, and likes routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Header, HTTPException, Query, Request, status

from intrasocial.api.schemas import CommentCreateRequest, PostCreateRequest
from intrasocial.core.decorators import AuthContext, audit_action, require_auth
from intrasocial.services import feed_service, integration_service

router = APIRouter(prefix="/api/v1/posts", tags=["Posts & Feed"])


@router.get("")
@require_auth
async def get_feed(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    department: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    return await feed_service.get_feed_page(
        viewer_id=current_user.user_id,  # type: ignore[union-attr]
        page=page,
        page_size=page_size,
        department=department,
        tag=tag,
        query=q,
        db_path=db_path,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
@require_auth
@audit_action("post.create")
async def create_feed_post(
    payload: PostCreateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        created = await feed_service.create_post(
            author_id=current_user.user_id,  # type: ignore[union-attr]
            title=payload.title,
            content=payload.content,
            department=payload.department,
            tags=payload.tags,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # Fire registered post.created webhooks asynchronously without blocking the response
    asyncio.create_task(
        integration_service.dispatch_event_webhooks(
            event_type="post.created",
            payload={
                "post_id": created["id"],
                "title": created["title"],
                "author": created["author_username"],
                "department": created["department"],
            },
            db_path=db_path,
        )
    )
    return created


@router.delete("/{post_id}")
@require_auth
@audit_action("post.delete")
async def remove_post(
    post_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        await feed_service.delete_post(
            post_id=post_id,
            actor_id=current_user.user_id,  # type: ignore[union-attr]
            actor_role=current_user.role,  # type: ignore[union-attr]
            db_path=db_path,
        )
        return {"deleted": True, "post_id": post_id}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/{post_id}/like")
@require_auth
async def like_post(
    post_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await feed_service.toggle_like(
            post_id=post_id,
            user_id=current_user.user_id,  # type: ignore[union-attr]
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{post_id}/comments")
@require_auth
async def get_post_comments(
    post_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> list[dict]:
    db_path = getattr(request.app.state, "db_path", None)
    return await feed_service.list_comments(post_id=post_id, db_path=db_path)


@router.post("/{post_id}/comments", status_code=status.HTTP_201_CREATED)
@require_auth
async def create_post_comment(
    post_id: int,
    payload: CommentCreateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    current_user: AuthContext | None = None,
) -> dict:
    db_path = getattr(request.app.state, "db_path", None)
    try:
        return await feed_service.add_comment(
            post_id=post_id,
            author_id=current_user.user_id,  # type: ignore[union-attr]
            content=payload.content,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
