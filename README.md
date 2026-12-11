<<<<<<< HEAD
# IntraSocial - LAN Internal Social Media Platform

IntraSocial is a self-hosted, LAN-based internal social media and encrypted messaging platform built with Python.

## Python Concept Mapping

| Concept | Module | Functionality |
|---|---|---|
| **OOP** | `intrasocial/models/entities.py` | `BaseEntity`, `User`, `Post`, `Comment`, `Message` classes with encapsulation, validation, and serialization. |
| **Decorators** | `intrasocial/core/decorators.py` | `@require_auth`, `@require_role`, and `@audit_action` for token authentication, RBAC, and audit logging. |
| **Generators** | `intrasocial/services/feed_service.py` | `iter_filtered_posts`, `stream_feed_batches`, and `async_stream_feed` for lazy paginated feed loading. |
| **Async I/O** | `intrasocial/core/database.py`, `intrasocial/ui/api_client.py`, `intrasocial/services/integration_service.py` | Non-blocking `aiosqlite`, concurrent `asyncio.gather` API snapshots, and parallel outbound webhook dispatch. |
| **REST API** | `intrasocial/api/` | FastAPI endpoints for auth, profiles, posts, comments, ciphertext-only messages, and external integrations. |
| **Streamlit** | `intrasocial/ui/app.py` | Responsive, mobile-friendly, zero-emoji web interface. |

## Security & End-to-End Encryption

- Passwords are hashed using **PBKDF2-HMAC-SHA256** (310,000 iterations with random 16-byte salts).
- API sessions use **HMAC-SHA256 signed JWT tokens**.
- Direct messages use **X25519 ECDH + HKDF-SHA256 + AES-256-GCM**. Each user's private key is encrypted at rest with a passphrase-derived key and unlocked only inside their client session. The FastAPI backend and SQLite database store ciphertext and nonces only.

## Running the Project (Windows CMD / PowerShell)

### One-Command Launcher
In Windows CMD:
```cmd
run.bat
```
In PowerShell:
```powershell
.\start_lan.ps1
```

### Manual Two-Terminal Setup
1. Sync dependencies:
```cmd
uv sync
```
2. Start the FastAPI REST API on LAN (`0.0.0.0:8000`):
```cmd
uv run uvicorn intrasocial.api.main:app --host 0.0.0.0 --port 8000
```
3. Start the Streamlit Web UI on LAN (`0.0.0.0:8501`):
```cmd
uv run streamlit run intrasocial/ui/app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
```

## Accessing Over LAN / Mobile
- Local UI: `http://localhost:8501`
- Mobile / LAN Peers: `http://<YOUR-LAN-IP>:8501`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`

## Running Tests
```cmd
uv run pytest -v
```

## Seeded Demo Accounts (Fresh Database)
| Username | Password | Role | Department |
|---|---|---|---|
| `admin` | `Admin@1234` | admin | Operations |
| `alice` | `Alice@1234` | member | Engineering |
| `bob` | `Bob@1234` | member | Security |
=======
# Antigravity
My Antigravity
>>>>>>> 8624e3b0b2bd3b310c4406327a72a7cb30bba01d
