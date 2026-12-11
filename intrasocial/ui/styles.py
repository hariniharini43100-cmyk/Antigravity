"""Minimalist, mobile-friendly, emoji-free CSS styling for IntraSocial."""

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
    --bg-page: #f4f6f9;
    --bg-card: #ffffff;
    --border-subtle: #e2e8f0;
    --text-primary: #0f172a;
    --text-secondary: #475569;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --success-bg: #ecfdf5;
    --success-text: #065f46;
}

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}

.stApp {
    background-color: var(--bg-page);
    color: var(--text-primary);
}

.block-container {
    max-width: 920px;
    padding-top: 1.25rem;
    padding-bottom: 2.5rem;
}

/* Header bar */
.intra-header {
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    padding: 0.9rem 1.2rem;
    margin-bottom: 0.9rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
}

.intra-brand {
    font-size: 1.2rem;
    font-weight: 700;
    color: var(--text-primary);
    letter-spacing: -0.02em;
}

.intra-subtitle {
    font-size: 0.82rem;
    color: var(--text-secondary);
}

.intra-badge {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    font-size: 0.72rem;
    font-weight: 600;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
    border: 1px solid #bfdbfe;
}

.intra-badge-secure {
    background: var(--success-bg);
    color: var(--success-text);
    border: 1px solid #a7f3d0;
}

/* Post and directory cards */
.intra-card {
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: 10px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.65rem;
}

.intra-card-title {
    font-size: 1.04rem;
    font-weight: 600;
    color: var(--text-primary);
    margin: 0.35rem 0 0.4rem 0;
}

.intra-card-meta {
    font-size: 0.8rem;
    color: var(--text-secondary);
}

.intra-card-body {
    font-size: 0.94rem;
    line-height: 1.55;
    color: #1e293b;
    white-space: pre-wrap;
    word-break: break-word;
}

.intra-tag {
    display: inline-block;
    font-size: 0.73rem;
    color: var(--text-secondary);
    background: #f1f5f9;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 0.12rem 0.45rem;
    margin-right: 0.35rem;
    margin-top: 0.45rem;
}

/* Encrypted DM bubbles */
.dm-thread {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    margin: 0.6rem 0 1rem 0;
}

.dm-bubble {
    max-width: 82%;
    padding: 0.65rem 0.9rem;
    border-radius: 10px;
    font-size: 0.92rem;
    line-height: 1.45;
    word-break: break-word;
}

.dm-mine {
    align-self: flex-end;
    background: #1e40af;
    color: #ffffff;
}

.dm-theirs {
    align-self: flex-start;
    background: #ffffff;
    color: var(--text-primary);
    border: 1px solid var(--border-subtle);
}

.dm-meta {
    font-size: 0.72rem;
    opacity: 0.78;
    margin-top: 0.25rem;
}

/* Touch-friendly controls & mobile responsiveness */
.stButton > button {
    min-height: 40px;
    border-radius: 8px;
    font-weight: 500;
}

@media (max-width: 768px) {
    .block-container {
        padding-left: 0.75rem;
        padding-right: 0.75rem;
        padding-top: 0.75rem;
    }
    .stButton > button {
        width: 100%;
        min-height: 44px;
    }
    .dm-bubble {
        max-width: 94%;
    }
}
</style>
"""
