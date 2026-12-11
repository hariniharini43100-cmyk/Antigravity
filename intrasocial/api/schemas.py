"""Pydantic request schemas for the IntraSocial REST API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    display_name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    department: str = Field(default="General", max_length=60)
    bio: str = Field(default="", max_length=400)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=80)
    department: str | None = Field(default=None, max_length=60)
    bio: str | None = Field(default=None, max_length=400)


class RoleUpdateRequest(BaseModel):
    role: str = Field(..., pattern="^(member|admin)$")


class PostCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=160)
    content: str = Field(..., min_length=3, max_length=5000)
    department: str = Field(default="General", max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=10)


class CommentCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class EncryptedMessageCreateRequest(BaseModel):
    recipient_id: int = Field(..., gt=0)
    ciphertext_b64: str = Field(..., min_length=4)
    nonce_b64: str = Field(..., min_length=4)
    aad: str = Field(default="")


class IntegrationCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    target_url: str = Field(..., min_length=8, max_length=300)
    event_type: str = Field(default="post.created", max_length=60)
