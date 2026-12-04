"""Issuer-owned presentation for reviewed hosted OAuth callback registrations."""

import base64
import html
import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import OAuthClient

MADFAM_ERP_NAME = "MADFAM ERP"
MADFAM_ERP_CALLBACK = "https://erp.madfam.io/api/auth/callback/janua"


def _matches_madfam_erp_request(params: object) -> bool:
    return (
        isinstance(params, dict)
        and bool(settings.HOSTED_MADFAM_ERP_CLIENT_ID)
        and params.get("response_type") == "code"
        and params.get("client_id") == settings.HOSTED_MADFAM_ERP_CLIENT_ID
        and params.get("redirect_uri") == MADFAM_ERP_CALLBACK
    )


def is_madfam_erp_presentation(params: object, client: OAuthClient | None) -> bool:
    return (
        _matches_madfam_erp_request(params)
        and client is not None
        and client.is_active is True
        and client.client_id == settings.HOSTED_MADFAM_ERP_CLIENT_ID
        and isinstance(client.redirect_uris, list)
        and MADFAM_ERP_CALLBACK in client.redirect_uris
    )


async def madfam_erp_presentation_for_pending_request(
    pending: str | bytes | None, db: AsyncSession, *, request_client_id: str | None
) -> bool:
    """Read the exact registered pair from Janua's stored authorize request."""
    if not pending or request_client_id != settings.HOSTED_MADFAM_ERP_CLIENT_ID:
        return False
    try:
        params = json.loads(pending)
    except (ValueError, TypeError):
        return False
    if not _matches_madfam_erp_request(params):
        return False

    from app.routers.v1.oauth_provider_shared import _get_oauth_client

    try:
        client = await _get_oauth_client(settings.HOSTED_MADFAM_ERP_CLIENT_ID, db)
    except SQLAlchemyError:
        return False
    return is_madfam_erp_presentation(params, client)


@lru_cache(maxsize=1)
def madfam_erp_mark_html() -> str:
    mark = Path(__file__).resolve().parents[1] / "static" / "brand" / "madfam-logo.png"
    try:
        encoded = base64.b64encode(mark.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f'<img class="erp-mark" alt="" width="40" height="40" src="data:image/png;base64,{encoded}">'


def madfam_erp_heading_html(title: str) -> str:
    return (
        f'{madfam_erp_mark_html()}<p class="erp-brand-label">{MADFAM_ERP_NAME}</p>'
        f"<h1>{html.escape(title)}</h1>"
    )


MADFAM_ERP_LOGIN_CSS = """
body { background: #edf2e9; color: #16261e; padding: clamp(.75rem, 4vw, 2rem); }
.login-container { padding: clamp(1.25rem, 5vw, 2.5rem); box-shadow: 0 16px 42px #16261e22; }
.logo h1 { color: #16261e; overflow-wrap: anywhere; }
.erp-mark { display: block; object-fit: contain; margin: 0 auto .75rem; }
.logo p, .footer { color: #46574b; }
.erp-brand-label { color: #46574b; text-align: center; font-size: .875rem; font-weight: 700; margin-bottom: .25rem; }
.app-info { background: #edf2e9; }
input[type="email"], input[type="password"] { min-height: 44px; border-color: #68796e; }
input:focus { border-color: #24612f; box-shadow: none; }
input::placeholder { color: #59695e; }
button { min-height: 44px; background: #24612f; }
button:hover { background: #194b22; box-shadow: 0 4px 12px #16261e33; }
.aux-link a, .switch a, .privacy-notice a, .lead a { color: #24612f; text-decoration: underline; }
.aux-link a, .switch a { display: inline-flex; min-height: 44px; align-items: center; }
:focus-visible, input:focus-visible { outline: 2px solid #24612f; outline-offset: 2px; }
@media (max-height: 38rem) { .logo, .form-group { margin-bottom: 1rem; } .footer { margin-top: 1rem; } }
@media (prefers-reduced-motion: reduce) { button, input { transition: none; } button:hover { transform: none; } }
"""
