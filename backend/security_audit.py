
# backend/security_audit.py
"""Post-startup production hardening audit.

Runs after the database-backed settings have been loaded, so every check reads
the values the server is *actually* running with — admin settings saved in the
database (overridden by real environment variables) — instead of stale dotenv
placeholders.

Advisory only: it never blocks startup. Set ``LOLLMS_SUPPRESS_CONFIG_WARNINGS=1``
to silence it.
"""
from __future__ import annotations

import os
from typing import List

from ascii_colors import ASCIIColors

# Published/default values that must never be accepted as a real secret.
PLACEHOLDER_SECRETS = frozenset({
    "",
    "admin",
    "changeme",
    "change_me",
    "change-me",
    "password",
    "my_super_secret_safe_store_key_CHANGE_ME",
    "my_super_secret_safe_store_key",
    "a_very_secret_key_for_flask_sessions_or_jwt",
    "a_very_secret_key_that_should_be_changed_for_production",
})

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DEFAULT_ADMIN_PASSWORDS = ("admin", "password", "changeme", "change_me")


def is_placeholder_secret(value: object) -> bool:
    """Return True when *value* is empty or a publicly known placeholder."""
    if value is None:
        return True
    text = str(value).strip()
    return text == "" or text.lower() in PLACEHOLDER_SECRETS


def _as_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def _effective_host(server_config: dict) -> str:
    """Effective bind host: the admin DB setting wins over SERVER_HOST."""
    from backend import settings as settings_module

    value = settings_module.settings.get("host")
    if value:
        return str(value)
    return str(server_config.get("host", "127.0.0.1"))


def _explicit_allowed_hosts() -> List[str]:
    """Hosts explicitly configured by the operator (env ALLOWED_HOSTS)."""
    raw = os.getenv("ALLOWED_HOSTS", "")
    return [h.strip() for h in raw.split(",") if h.strip()]


def _admin_default_credentials(db) -> List[str]:
    """Flag admin accounts that still accept a shipped default password.

    Uses a raw SQL query on purpose: the audit runs during startup, and going
    through the ORM would require every model module to be imported first (the
    User mapper resolves relationships lazily). Raw SQL is order-independent.
    """
    from sqlalchemy import text

    from backend.security import verify_password

    findings: List[str] = []
    try:
        rows = db.execute(
            text("SELECT username, hashed_password FROM users WHERE is_admin = :is_admin"),
            {"is_admin": True},
        ).fetchall()
    except Exception:
        return findings

    for username, hashed in rows:
        if not hashed:
            continue
        for default_pw in _DEFAULT_ADMIN_PASSWORDS:
            try:
                if verify_password(default_pw, hashed):
                    findings.append(
                        f"The administrator account '{username}' still uses the "
                        "default password. Change it from Account Settings now."
                    )
                    break
            except Exception:
                # Some legacy hashes (e.g. argon2_hash:-prefixed) need the login
                # path's upgrade logic; do not flag what we cannot verify here.
                break
    return findings


def _safestore_key_issue() -> List[str]:
    """Warn only when the effective SafeStore encryption key is a placeholder."""
    from backend import settings as settings_module

    effective = settings_module.settings.get("encryption_key")
    if effective is None:
        effective = os.getenv("SAFESTORE_ENCRYPTION_KEY") or os.getenv("ENCRYPTION_KEY")
    if effective and not is_placeholder_secret(effective):
        return []
    return [
        "The SafeStore encryption key is unset or uses a public placeholder. "
        "Generate one with `python -c \"import secrets;print(secrets.token_urlsafe(32))\"` "
        "and set SAFESTORE_ENCRYPTION_KEY (existing encrypted datastores must be re-ingested)."
    ]


def collect_issues(server_config: dict) -> List[str]:
    """Return the list of hardening issues for the current effective config."""
    from backend import settings as settings_module

    state = settings_module.settings
    issues: List[str] = []

    host = _effective_host(server_config)
    exposed = host not in _LOOPBACK_HOSTS

    https_enabled = _as_bool(state.get("https_enabled", server_config.get("https_enabled", False)))
    secure_cookies = _as_bool(
        state.get("secure_cookies", server_config.get("secure_cookies", https_enabled))
    )
    if exposed and not https_enabled and not secure_cookies:
        issues.append(
            f"The server is exposed on '{host}' with HTTPS disabled. Terminate TLS at a "
            "reverse proxy and enable HTTPS_ENABLED (or SECURE_COOKIES), otherwise session "
            "cookies and API keys travel in clear text."
        )

    # The Host allow-list accepts loopback, the machine's own name/IPs and any
    # explicit ALLOWED_HOSTS. A configured public domain name is also honoured by
    # the middleware (see main.py::_allowed_hosts), so it counts as configured.
    public_domain = ""
    for candidate in (os.getenv("PUBLIC_DOMAIN_NAME"), state.get("public_domain_name")):
        text = str(candidate or "").strip()
        if text:
            public_domain = text
            break
    allowed_configured = (
        bool(_explicit_allowed_hosts())
        or bool(state.get("allowed_hosts"))
        or bool(public_domain)
    )
    if exposed and not allowed_configured:
        issues.append(
            "ALLOWED_HOSTS is not set while the server is exposed on a non-loopback address. "
            "Set it to your public hostname(s) (comma-separated) so forged Host headers "
            "cannot be used in password-reset and SSO links."
        )

    registrations = _as_bool(state.get("allow_new_registrations"), False)
    registration_mode = str(state.get("registration_mode", "admin_approval")).lower()
    if registrations and registration_mode != "admin_approval":
        issues.append(
            f"Open signup is enabled (allow_new_registrations=true, registration_mode="
            f"'{registration_mode}'). On a public deployment disable public registration or "
            "keep REGISTRATION_MODE='admin_approval'."
        )

    issues.extend(_safestore_key_issue())

    try:
        from backend.db import session as db_session_module

        if db_session_module.SessionLocal is not None:
            db = db_session_module.SessionLocal()
            try:
                issues.extend(_admin_default_credentials(db))
            finally:
                db.close()
    except Exception:
        # The audit must never break startup if the database is unavailable here.
        pass

    return issues


def run_security_audit(server_config: dict | None = None) -> List[str]:
    """Compute and print the production security warnings; return the issues found."""
    from backend.config import SERVER_CONFIG

    if _as_bool(os.getenv("LOLLMS_SUPPRESS_CONFIG_WARNINGS", False)):
        return []

    issues = collect_issues(server_config or SERVER_CONFIG)
    if not issues:
        return []

    lines = "\n".join(f"  - {issue}" for issue in issues)
    ASCIIColors.panel(
        "[bold red]PRODUCTION SECURITY WARNINGS[/bold red]\n"
        f"{lines}\n\n"
        "  (set LOLLMS_SUPPRESS_CONFIG_WARNINGS=1 to hide this panel)",
        title="Security",
    )
    return issues


__all__ = ["run_security_audit", "collect_issues", "is_placeholder_secret"]
