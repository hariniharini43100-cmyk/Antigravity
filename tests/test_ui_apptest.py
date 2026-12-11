"""Streamlit AppTest end-to-end UI verification against a live FastAPI server."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from streamlit.testing.v1 import AppTest

from intrasocial import config
from intrasocial.api.main import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_streamlit_ui_end_to_end(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "ui_test.db"
    port = _find_free_port()
    app = create_app(db_path=db_file, seed_demo=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)

    monkeypatch.setattr(
        config,
        "settings",
        config.Settings(api_base_url=base_url, db_path=db_file),
    )

    try:
        at = AppTest.from_file("intrasocial/ui/app.py", default_timeout=15)
        at.run()
        assert not at.exception

        # Sign in as alice
        at.text_input[0].set_value("alice")
        at.text_input[1].set_value("Alice@1234")
        at.button[0].click()
        at.run()
        assert not at.exception
        assert at.session_state["current_user"]["username"] == "alice"

        # Switch across every navigation section
        for section in ["Messages", "Directory", "Integrations", "Profile", "Feed"]:
            at.radio(key="nav_section").set_value(section)
            at.run()
            assert not at.exception, f"Exception in section {section}: {at.exception}"

        # Send an encrypted DM to bob in Messages tab
        at.radio(key="nav_section").set_value("Messages")
        at.run()
        assert not at.exception
        at.text_area[0].set_value("Encrypted UI test message for Bob")
        at.button[1].click()  # Encrypt & Send form submit
        at.run()
        assert not at.exception
    finally:
        server.should_exit = True
        thread.join(timeout=3)
