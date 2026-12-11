"""Streamlit web application for IntraSocial (mobile-friendly, zero-emoji, E2EE)."""

from __future__ import annotations

import hashlib
import threading
import time
from datetime import datetime
from typing import Any

import httpx
import streamlit as st
import uvicorn

from intrasocial.config import settings
from intrasocial.core.security import (
    EncryptionError,
    decrypt_direct_message,
    encrypt_direct_message,
    sanitize_text,
    unlock_private_key,
)
from intrasocial.ui import api_client
from intrasocial.ui.api_client import ApiError, run_async
from intrasocial.ui.styles import CUSTOM_CSS

DEPARTMENTS = ["All", "Operations", "Engineering", "Security", "Product", "General"]
POST_DEPARTMENTS = ["General", "Operations", "Engineering", "Security", "Product"]


@st.cache_resource
def _ensure_local_api_started() -> bool:
    """Start the FastAPI backend in-process if running Streamlit standalone on localhost."""
    base = settings.api_base_url.rstrip("/")
    health_url = f"{base}/health"
    try:
        resp = httpx.get(health_url, timeout=1.0)
        if resp.status_code == 200:
            return True
    except httpx.HTTPError:
        pass

    if "127.0.0.1" not in base and "localhost" not in base:
        return False

    class _ThreadedUvicornServer(uvicorn.Server):
        def install_signal_handlers(self) -> None:
            # Signal handlers can only be registered on the main interpreter thread.
            return None

    config = uvicorn.Config(
        "intrasocial.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        log_level="warning",
    )
    server = _ThreadedUvicornServer(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(30):
        try:
            resp = httpx.get(health_url, timeout=0.5)
            if resp.status_code == 200:
                return True
        except httpx.HTTPError:
            time.sleep(0.2)
    return False


def _format_timestamp(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_str[:16]


def _key_fingerprint(public_key_b64: str) -> str:
    if not public_key_b64:
        return "Unavailable"
    digest = hashlib.sha256(public_key_b64.encode("ascii")).hexdigest().upper()
    return ":".join(digest[i : i + 4] for i in range(0, 16, 4))


def _clear_session() -> None:
    for key in [
        "auth_token",
        "current_user",
        "private_key_b64",
        "feed_page",
        "active_nav",
        "open_comments_post_id",
    ]:
        st.session_state.pop(key, None)


def _store_auth_session(auth_payload: dict[str, Any], raw_password: str) -> None:
    bundle = auth_payload["key_bundle"]
    priv_key = unlock_private_key(
        passphrase=raw_password,
        encrypted_private_key_b64=bundle["encrypted_private_key_b64"],
        key_salt_b64=bundle["key_salt_b64"],
        key_nonce_b64=bundle["key_nonce_b64"],
    )
    st.session_state["auth_token"] = auth_payload["access_token"]
    st.session_state["current_user"] = auth_payload["user"]
    st.session_state["private_key_b64"] = priv_key
    st.session_state["feed_page"] = 1


def _render_auth_screen() -> None:
    st.markdown(
        """
        <div class="intra-header">
            <div>
                <div class="intra-brand">IntraSocial</div>
                <div class="intra-subtitle">LAN Internal Social &amp; Encrypted Messaging Platform</div>
            </div>
            <span class="intra-badge intra-badge-secure">E2EE Enabled</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_login, tab_register = st.tabs(["Sign In", "Create Account"])

    with tab_login:
        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("Username", placeholder="e.g. alice")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

        if submitted:
            if not username.strip() or not password:
                st.error("Enter both username and password.")
            else:
                try:
                    auth_data = run_async(api_client.login(username.strip(), password))
                    _store_auth_session(auth_data, password)
                    st.rerun()
                except (ApiError, EncryptionError) as exc:
                    st.error(str(exc))

        with st.expander("Demo LAN Accounts"):
            st.markdown(
                "| Username | Password | Role | Department |\n"
                "|---|---|---|---|\n"
                "| `admin` | `Admin@1234` | admin | Operations |\n"
                "| `alice` | `Alice@1234` | member | Engineering |\n"
                "| `bob` | `Bob@1234` | member | Security |"
            )

    with tab_register:
        with st.form("register_form", clear_on_submit=False):
            reg_user = st.text_input("Username", placeholder="3-32 chars (letters, numbers, _ . -)")
            reg_name = st.text_input("Display Name", placeholder="Full name")
            reg_email = st.text_input("Internal Email", placeholder="name@intrasocial.local")
            reg_dept = st.selectbox("Department", POST_DEPARTMENTS)
            reg_bio = st.text_area("Short Bio", height=80, placeholder="Role or team focus")
            reg_pw = st.text_input("Password (min 6 chars)", type="password")
            reg_pw2 = st.text_input("Confirm Password", type="password")
            reg_submit = st.form_submit_button("Create Account & Generate E2EE Keys", type="primary", use_container_width=True)

        if reg_submit:
            if reg_pw != reg_pw2:
                st.error("Passwords do not match.")
            else:
                try:
                    auth_data = run_async(
                        api_client.register(
                            username=reg_user.strip(),
                            display_name=reg_name.strip(),
                            email=reg_email.strip(),
                            password=reg_pw,
                            department=reg_dept,
                            bio=reg_bio.strip(),
                        )
                    )
                    _store_auth_session(auth_data, reg_pw)
                    st.rerun()
                except (ApiError, EncryptionError) as exc:
                    st.error(str(exc))


def _reset_feed_page() -> None:
    st.session_state["feed_page"] = 1


def _render_feed_view(token: str, me: dict[str, Any], feed_data: dict[str, Any]) -> None:
    with st.expander("New Post", expanded=False):
        with st.form("create_post_form", clear_on_submit=True):
            title = st.text_input("Title", placeholder="Concise update headline")
            col_a, col_b = st.columns(2)
            with col_a:
                dept = st.selectbox("Department", POST_DEPARTMENTS, index=0)
            with col_b:
                tags_raw = st.text_input("Tags (comma separated)", placeholder="release, ops, security")
            content = st.text_area("Content", height=110, placeholder="Share an update with the team...")
            post_btn = st.form_submit_button("Publish Post", type="primary", use_container_width=True)

        if post_btn:
            tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
            try:
                run_async(api_client.create_post(token, title, content, dept, tags))
                st.session_state["feed_page"] = 1
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))

    # Filter bar
    f_col1, f_col2, f_col3 = st.columns([1.2, 1.5, 1])
    with f_col1:
        st.selectbox("Department", DEPARTMENTS, key="filter_department", on_change=_reset_feed_page)
    with f_col2:
        st.text_input("Search", placeholder="Filter by keyword...", key="filter_query", on_change=_reset_feed_page)
    with f_col3:
        st.text_input("Tag", placeholder="e.g. api", key="filter_tag", on_change=_reset_feed_page)

    items = feed_data.get("items", [])
    if not items:
        st.info("No posts match the current filters.")
        return

    open_comments_id = st.session_state.get("open_comments_post_id")

    for post in items:
        author_name = sanitize_text(post.get("author_display_name") or post.get("author_username", "Unknown"))
        author_handle = sanitize_text(post.get("author_username", ""))
        dept_safe = sanitize_text(post.get("department", "General"))
        title_safe = sanitize_text(post.get("title", ""))
        content_safe = sanitize_text(post.get("content", ""))
        created_safe = sanitize_text(_format_timestamp(post.get("created_at", "")))
        tags_html = "".join(f'<span class="intra-tag">#{sanitize_text(t)}</span>' for t in post.get("tags", []))

        st.markdown(
            f"""
            <div class="intra-card">
                <div class="intra-card-meta">
                    <strong>{author_name}</strong> (@{author_handle}) &middot;
                    <span class="intra-badge">{dept_safe}</span> &middot; {created_safe}
                </div>
                <div class="intra-card-title">{title_safe}</div>
                <div class="intra-card-body">{content_safe}</div>
                <div>{tags_html}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        can_delete = post["author_id"] == me["id"] or me.get("role") == "admin"
        like_label = f"Endorsed ({post['likes_count']})" if post.get("liked_by_me") else f"Endorse ({post['likes_count']})"
        comment_label = f"Comments ({post.get('comments_count', 0)})"

        if can_delete:
            b1, b2, b3 = st.columns([1, 1, 0.8])
        else:
            b1, b2 = st.columns(2)
            b3 = None

        with b1:
            if st.button(like_label, key=f"like_{post['id']}", use_container_width=True):
                try:
                    run_async(api_client.toggle_like(token, post["id"]))
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))

        with b2:
            if st.button(comment_label, key=f"toggle_comments_{post['id']}", use_container_width=True):
                st.session_state["open_comments_post_id"] = None if open_comments_id == post["id"] else post["id"]
                st.rerun()

        if b3 is not None:
            with b3:
                if st.button("Delete", key=f"del_{post['id']}", use_container_width=True):
                    try:
                        run_async(api_client.delete_post(token, post["id"]))
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

        if open_comments_id == post["id"]:
            try:
                comments = run_async(api_client.fetch_comments(token, post["id"]))
                if comments:
                    for c in comments:
                        c_author = sanitize_text(c.get("author_display_name") or c.get("author_username", ""))
                        c_text = sanitize_text(c.get("content", ""))
                        c_time = sanitize_text(_format_timestamp(c.get("created_at", "")))
                        st.markdown(
                            f"<div class='intra-card' style='margin-left:1rem; padding:0.7rem 0.9rem;'>"
                            f"<div class='intra-card-meta'><strong>{c_author}</strong> &middot; {c_time}</div>"
                            f"<div class='intra-card-body'>{c_text}</div></div>",
                            unsafe_allow_html=True,
                        )
                else:
                    st.caption("No comments yet.")

                with st.form(f"comment_form_{post['id']}", clear_on_submit=True):
                    new_comment = st.text_input("Add a comment", placeholder="Write a concise reply...")
                    send_c = st.form_submit_button("Post Comment", use_container_width=True)
                if send_c:
                    if not new_comment.strip():
                        st.warning("Comment cannot be empty.")
                    else:
                        run_async(api_client.add_comment(token, post["id"], new_comment.strip()))
                        st.rerun()
            except ApiError as exc:
                st.error(str(exc))

    # Pagination controls powered by generator backend
    p_col1, p_col2, p_col3 = st.columns([1, 1, 1])
    current_page = st.session_state.get("feed_page", 1)
    with p_col1:
        if current_page > 1 and st.button("Previous Page", use_container_width=True):
            st.session_state["feed_page"] = current_page - 1
            st.rerun()
    with p_col2:
        st.markdown(f"<div style='text-align:center; padding-top:0.5rem;'>Page {current_page}</div>", unsafe_allow_html=True)
    with p_col3:
        if feed_data.get("has_more") and st.button("Next Page", use_container_width=True):
            st.session_state["feed_page"] = current_page + 1
            st.rerun()


def _render_messages_view(
    token: str,
    me: dict[str, Any],
    users: list[dict[str, Any]],
    unread_summary: dict[str, Any],
) -> None:
    st.markdown(
        "<div class='intra-card'>"
        "<span class='intra-badge intra-badge-secure'>End-to-End Encrypted</span> "
        "<span class='intra-card-meta'>X25519 ECDH + HKDF-SHA256 + AES-256-GCM. "
        "Messages are encrypted and decrypted inside your session; the server stores ciphertext only.</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    own_priv = st.session_state.get("private_key_b64")
    if not own_priv:
        st.warning("Your E2EE key is locked. Sign out and sign back in to unlock messaging.")
        return

    peers = [u for u in users if u["id"] != me["id"]]
    if not peers:
        st.info("No other team members have registered yet.")
        return

    unread_by_sender = unread_summary.get("by_sender", {})
    peer_labels = {}
    for p in peers:
        count = unread_by_sender.get(str(p["id"]), unread_by_sender.get(p["id"], 0))
        suffix = f" ({count} unread)" if count else ""
        peer_labels[p["id"]] = f"{p['display_name']} (@{p['username']} - {p['department']}){suffix}"

    selected_peer_id = st.selectbox(
        "Select Colleague",
        options=[p["id"] for p in peers],
        format_func=lambda pid: peer_labels[pid],
    )
    peer = next(p for p in peers if p["id"] == selected_peer_id)
    st.caption(f"Peer E2EE Key Fingerprint: {_key_fingerprint(peer.get('public_key_b64', ''))}")

    try:
        envelopes = run_async(api_client.fetch_conversation(token, peer["id"]))
    except ApiError as exc:
        st.error(str(exc))
        return

    if not envelopes:
        st.info(f"No messages with {peer['display_name']} yet. Start an encrypted conversation below.")
    else:
        bubbles_html = ["<div class='dm-thread'>"]
        for env in envelopes:
            is_mine = env["sender_id"] == me["id"]
            try:
                plaintext = decrypt_direct_message(
                    ciphertext_b64=env["ciphertext_b64"],
                    nonce_b64=env["nonce_b64"],
                    own_private_key_b64=own_priv,
                    peer_public_key_b64=peer["public_key_b64"],
                    aad_context=env.get("aad", ""),
                )
            except EncryptionError:
                plaintext = "[Unable to decrypt message with current session key]"

            safe_text = sanitize_text(plaintext)
            safe_time = sanitize_text(_format_timestamp(env.get("created_at", "")))
            sender_label = "You" if is_mine else sanitize_text(peer["display_name"])
            cls_name = "dm-bubble dm-mine" if is_mine else "dm-bubble dm-theirs"
            bubbles_html.append(
                f"<div class='{cls_name}'>"
                f"<div>{safe_text}</div>"
                f"<div class='dm-meta'>{sender_label} &middot; {safe_time}</div>"
                f"</div>"
            )
        bubbles_html.append("</div>")
        st.markdown("".join(bubbles_html), unsafe_allow_html=True)

    with st.form("send_dm_form", clear_on_submit=True):
        msg_text = st.text_area("Encrypted Message", height=80, placeholder=f"Message {peer['display_name']}...")
        c1, c2 = st.columns([3, 1])
        with c1:
            send_btn = st.form_submit_button("Encrypt & Send", type="primary", use_container_width=True)
        with c2:
            refresh_btn = st.form_submit_button("Refresh", use_container_width=True)

    if refresh_btn:
        st.rerun()

    if send_btn:
        if not msg_text.strip():
            st.error("Message cannot be empty.")
        else:
            try:
                aad_context = f"{me['id']}:{peer['id']}"
                encrypted = encrypt_direct_message(
                    plaintext=msg_text.strip(),
                    sender_private_key_b64=own_priv,
                    recipient_public_key_b64=peer["public_key_b64"],
                    aad_context=aad_context,
                )
                run_async(
                    api_client.send_encrypted_message(
                        token=token,
                        recipient_id=peer["id"],
                        ciphertext_b64=encrypted["ciphertext_b64"],
                        nonce_b64=encrypted["nonce_b64"],
                        aad=encrypted["aad"],
                    )
                )
                st.rerun()
            except (ApiError, EncryptionError) as exc:
                st.error(str(exc))


def _render_directory_view(token: str, me: dict[str, Any], users: list[dict[str, Any]]) -> None:
    search = st.text_input("Search Directory", placeholder="Filter by name, username, or department...")
    q = search.strip().lower()
    filtered = [
        u
        for u in users
        if not q
        or q in u["display_name"].lower()
        or q in u["username"].lower()
        or q in u["department"].lower()
    ]

    if not filtered:
        st.info("No matching team members found.")
        return

    for u in filtered:
        name_safe = sanitize_text(u["display_name"])
        user_safe = sanitize_text(u["username"])
        dept_safe = sanitize_text(u["department"])
        role_safe = sanitize_text(u["role"].upper())
        email_safe = sanitize_text(u["email"])
        bio_safe = sanitize_text(u.get("bio") or "No bio provided.")
        fp_safe = sanitize_text(_key_fingerprint(u.get("public_key_b64", "")))

        st.markdown(
            f"""
            <div class="intra-card">
                <div class="intra-card-meta">
                    <span class="intra-badge">{dept_safe}</span>
                    <span class="intra-badge">{role_safe}</span>
                </div>
                <div class="intra-card-title">{name_safe} (@{user_safe})</div>
                <div class="intra-card-body">{bio_safe}</div>
                <div class="intra-card-meta" style="margin-top:0.5rem;">
                    Email: {email_safe} &middot; E2EE Key: <code>{fp_safe}</code>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if me.get("role") == "admin" and u["id"] != me["id"]:
            target_role = "admin" if u["role"] == "member" else "member"
            if st.button(f"Set Role to {target_role.upper()}", key=f"role_{u['id']}"):
                try:
                    run_async(api_client.update_user_role(token, u["id"], target_role))
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))


def _render_integrations_view(
    token: str,
    me: dict[str, Any],
    integrations: list[dict[str, Any]],
) -> None:
    st.markdown(
        "<div class='intra-card'>"
        "<div class='intra-card-title'>External LAN Webhooks &amp; Service Integrations</div>"
        "<div class='intra-card-meta'>Outbound event hooks run concurrently via Async I/O when new posts are published.</div>"
        "</div>",
        unsafe_allow_html=True,
    )

    if st.button("Run Concurrent Health Check", use_container_width=True):
        try:
            results = run_async(api_client.run_integrations_health_check(token))
            if not results:
                st.info("No integrations configured yet.")
            else:
                st.success(f"Checked {len(results)} integration(s) concurrently.")
                st.rerun()
        except ApiError as exc:
            st.error(str(exc))

    if me.get("role") == "admin":
        with st.expander("Register New Integration (Admin)", expanded=not integrations):
            st.caption("Local test webhook endpoint: http://127.0.0.1:8000/api/v1/integrations/webhook-echo")
            with st.form("create_integration_form", clear_on_submit=True):
                name = st.text_input("Integration Name", placeholder="Engineering Slack Bridge")
                url = st.text_input("Target Webhook URL", placeholder="http://127.0.0.1:8000/api/v1/integrations/webhook-echo")
                event_type = st.selectbox("Trigger Event", ["post.created", "*"])
                create_btn = st.form_submit_button("Add Integration", type="primary", use_container_width=True)
            if create_btn:
                try:
                    run_async(api_client.create_integration(token, name, url, event_type))
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))
    else:
        st.caption("Only administrators can register or remove external webhooks.")

    for item in integrations:
        name_safe = sanitize_text(item["name"])
        url_safe = sanitize_text(item["target_url"])
        event_safe = sanitize_text(item["event_type"])
        status_safe = sanitize_text(item.get("last_status", "Not tested"))
        st.markdown(
            f"""
            <div class="intra-card">
                <div class="intra-card-meta">
                    <span class="intra-badge">{event_safe}</span>
                    <span class="intra-badge">{status_safe}</span>
                </div>
                <div class="intra-card-title">{name_safe}</div>
                <div class="intra-card-meta">{url_safe}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if me.get("role") == "admin":
            if st.button("Remove Integration", key=f"del_int_{item['id']}"):
                try:
                    run_async(api_client.delete_integration(token, item["id"]))
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))


def _render_profile_view(token: str, me: dict[str, Any]) -> None:
    st.markdown(
        f"""
        <div class="intra-card">
            <div class="intra-card-meta">Account Security &amp; Key Identity</div>
            <div class="intra-card-title">{sanitize_text(me['display_name'])} (@{sanitize_text(me['username'])})</div>
            <div class="intra-card-meta">
                Role: <strong>{sanitize_text(me['role'].upper())}</strong> &middot;
                E2EE Public Key Fingerprint: <code>{sanitize_text(_key_fingerprint(me.get('public_key_b64', '')))}</code>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("edit_profile_form"):
        display_name = st.text_input("Display Name", value=me["display_name"])
        dept_idx = POST_DEPARTMENTS.index(me["department"]) if me["department"] in POST_DEPARTMENTS else 0
        department = st.selectbox("Department", POST_DEPARTMENTS, index=dept_idx)
        bio = st.text_area("Bio", value=me.get("bio", ""), height=100)
        save_btn = st.form_submit_button("Save Profile", type="primary", use_container_width=True)

    if save_btn:
        try:
            updated = run_async(api_client.update_profile(token, display_name, department, bio))
            st.session_state["current_user"] = updated
            st.success("Profile updated.")
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))


def main() -> None:
    st.set_page_config(
        page_title="IntraSocial - LAN Workspace",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    _ensure_local_api_started()

    token = st.session_state.get("auth_token")
    me = st.session_state.get("current_user")

    if not token or not me:
        _render_auth_screen()
        return

    page_num = st.session_state.get("feed_page", 1)
    filter_dept = st.session_state.get("filter_department", "All")
    filter_tag = st.session_state.get("filter_tag", "")
    filter_query = st.session_state.get("filter_query", "")

    try:
        snapshot = run_async(
            api_client.fetch_workspace_snapshot(
                token=token,
                page=page_num,
                page_size=6,
                department=filter_dept,
                tag=filter_tag.strip() or None,
                query=filter_query.strip() or None,
            )
        )
    except ApiError as exc:
        st.error(f"Session or API error: {exc}")
        if st.button("Return to Sign In"):
            _clear_session()
            st.rerun()
        return

    unread_total = snapshot["unread"].get("total_unread", 0)
    unread_label = f"Messages ({unread_total})" if unread_total else "Messages"

    h_left, h_right = st.columns([4, 1])
    with h_left:
        st.markdown(
            f"""
            <div class="intra-header">
                <div>
                    <div class="intra-brand">IntraSocial</div>
                    <div class="intra-subtitle">
                        Signed in as <strong>{sanitize_text(me['display_name'])}</strong>
                        ({sanitize_text(me['department'])} &middot; {sanitize_text(me['role'].upper())})
                    </div>
                </div>
                <span class="intra-badge intra-badge-secure">E2EE Unlocked</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h_right:
        st.write("")
        if st.button("Sign Out", use_container_width=True):
            _clear_session()
            st.rerun()

    nav_options = ["Feed", "Messages", "Directory", "Integrations", "Profile"]
    selected_nav = st.radio(
        "Navigation",
        options=nav_options,
        format_func=lambda item: unread_label if item == "Messages" else item,
        horizontal=True,
        key="nav_section",
        label_visibility="collapsed",
    )

    if selected_nav == "Feed":
        _render_feed_view(token, me, snapshot["feed"])
    elif selected_nav == "Messages":
        _render_messages_view(token, me, snapshot["users"], snapshot["unread"])
    elif selected_nav == "Directory":
        _render_directory_view(token, me, snapshot["users"])
    elif selected_nav == "Integrations":
        _render_integrations_view(token, me, snapshot["integrations"])
    else:
        _render_profile_view(token, me)


if __name__ == "__main__":
    main()
