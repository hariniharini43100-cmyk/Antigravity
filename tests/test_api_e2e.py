"""End-to-end async integration tests for the IntraSocial REST API."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from intrasocial.api.main import create_app
from intrasocial.core.database import init_database
from intrasocial.core.security import (
    decrypt_direct_message,
    encrypt_direct_message,
    unlock_private_key,
)


@pytest.mark.asyncio
async def test_full_end_to_end_platform_flow(tmp_path: Path) -> None:
    db_file = tmp_path / "test_intrasocial.db"
    await init_database(db_path=db_file, seed_demo=True)
    app = create_app(db_path=db_file, seed_demo=True)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Health check
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # 2. Register a new member (Carol)
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "username": "carol",
                "display_name": "Carol Lin",
                "email": "carol@intrasocial.local",
                "password": "CarolPassword1",
                "department": "Engineering",
                "bio": "Platform engineer",
            },
        )
        assert reg.status_code == 201, reg.text
        carol_auth = reg.json()
        carol_token = carol_auth["access_token"]
        carol_headers = {"Authorization": f"Bearer {carol_token}"}
        carol_priv = unlock_private_key(
            "CarolPassword1",
            carol_auth["key_bundle"]["encrypted_private_key_b64"],
            carol_auth["key_bundle"]["key_salt_b64"],
            carol_auth["key_bundle"]["key_nonce_b64"],
        )

        # 3. Sign in as Bob (seeded user)
        bob_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "bob", "password": "Bob@1234"},
        )
        assert bob_login.status_code == 200
        bob_auth = bob_login.json()
        bob_headers = {"Authorization": f"Bearer {bob_auth['access_token']}"}
        bob_priv = unlock_private_key(
            "Bob@1234",
            bob_auth["key_bundle"]["encrypted_private_key_b64"],
            bob_auth["key_bundle"]["key_salt_b64"],
            bob_auth["key_bundle"]["key_nonce_b64"],
        )

        # 4. Create a post, toggle like, add comment, verify generator-backed feed
        post_resp = await client.post(
            "/api/v1/posts",
            headers=carol_headers,
            json={
                "title": "Zero-Trust LAN Rollout",
                "content": "Completed initial subnet validation.",
                "department": "Engineering",
                "tags": ["lan", "rollout"],
            },
        )
        assert post_resp.status_code == 201
        created_post = post_resp.json()

        like_resp = await client.post(
            f"/api/v1/posts/{created_post['id']}/like",
            headers=bob_headers,
        )
        assert like_resp.status_code == 200
        assert like_resp.json()["likes_count"] == 1

        comment_resp = await client.post(
            f"/api/v1/posts/{created_post['id']}/comments",
            headers=bob_headers,
            json={"content": "Verified from Security node."},
        )
        assert comment_resp.status_code == 201

        feed_resp = await client.get(
            "/api/v1/posts",
            headers=bob_headers,
            params={"page": 1, "page_size": 2, "department": "Engineering"},
        )
        assert feed_resp.status_code == 200
        feed_json = feed_resp.json()
        assert feed_json["items"][0]["title"] == "Zero-Trust LAN Rollout"
        assert feed_json["items"][0]["comments_count"] == 1

        # 5. End-to-End Encrypted Direct Message from Carol to Bob
        bob_id = bob_auth["user"]["id"]
        carol_id = carol_auth["user"]["id"]
        plaintext_dm = "Meet in server room B at 16:00."
        encrypted = encrypt_direct_message(
            plaintext=plaintext_dm,
            sender_private_key_b64=carol_priv,
            recipient_public_key_b64=bob_auth["user"]["public_key_b64"],
            aad_context=f"{carol_id}:{bob_id}",
        )
        dm_resp = await client.post(
            "/api/v1/messages",
            headers=carol_headers,
            json={
                "recipient_id": bob_id,
                "ciphertext_b64": encrypted["ciphertext_b64"],
                "nonce_b64": encrypted["nonce_b64"],
                "aad": encrypted["aad"],
            },
        )
        assert dm_resp.status_code == 201
        assert plaintext_dm not in dm_resp.text

        unread = await client.get("/api/v1/messages/unread", headers=bob_headers)
        assert unread.status_code == 200
        assert unread.json()["total_unread"] == 1

        conv = await client.get(f"/api/v1/messages/conversation/{carol_id}", headers=bob_headers)
        assert conv.status_code == 200
        envelopes = conv.json()
        assert len(envelopes) == 1
        decrypted = decrypt_direct_message(
            ciphertext_b64=envelopes[0]["ciphertext_b64"],
            nonce_b64=envelopes[0]["nonce_b64"],
            own_private_key_b64=bob_priv,
            peer_public_key_b64=carol_auth["user"]["public_key_b64"],
            aad_context=envelopes[0]["aad"],
        )
        assert decrypted == plaintext_dm

        # 6. RBAC verification: non-admin cannot register webhook, admin can
        denied = await client.post(
            "/api/v1/integrations",
            headers=carol_headers,
            json={
                "name": "Unauthorized Hook",
                "target_url": "http://127.0.0.1:8000/api/v1/integrations/webhook-echo",
                "event_type": "post.created",
            },
        )
        assert denied.status_code == 403

        admin_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Admin@1234"},
        )
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
        allowed = await client.post(
            "/api/v1/integrations",
            headers=admin_headers,
            json={
                "name": "Local Echo Receiver",
                "target_url": "http://127.0.0.1:8000/api/v1/integrations/webhook-echo",
                "event_type": "post.created",
            },
        )
        assert allowed.status_code == 201
