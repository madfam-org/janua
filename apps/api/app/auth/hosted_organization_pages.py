"""HTML and copy of the hosted «create your organization» page.

The routes are in `hosted_organization.py`. Pages use the strict issuer-owned
style and CSP of the other hosted security pages (`hosted_page_style`): no
script, no remote resource, nothing the request carries printed as markup. The
security-headers middleware keeps that CSP and widens only its ``form-action``
to the central trusted-origin list, so the post-submit redirect to a product's
return page is followed by the browser.

Spanish speaks ``tú``, like every hosted page (see `hosted_locale`). English is
the default when the request names no supported language.
"""

from __future__ import annotations

import html
from typing import Dict, Optional

from fastapi.responses import HTMLResponse

from app.auth.hosted_locale import DEFAULT_HOSTED_LOCALE, UI_LOCALES_PARAM, html_lang
from app.auth.hosted_page_style import SECURITY_CSP, SECURITY_CSS

#: The form's action (the POST half of the route pair).
FORM_PATH = "/api/v1/auth/organization/new"

#: Longest organization name the form accepts (the API's OrganizationCreateRequest).
NAME_MAX = 200

COPY: Dict[str, Dict[str, str]] = {
    "en": {
        "page_title": "Create an organization - Janua",
        "title": "Create your organization",
        "intro": (
            "{app} needs an organization for your account before you continue. "
            "You will be its administrator."
        ),
        "account": "Signed in as <strong>{email}</strong>",
        "name_label": "Organization name",
        "name_hint": "Your company or team name. You can change it later.",
        "submit": "Create organization and continue",
        "cancel": "Cancel and go back to {app}",
        "name_required": "Enter the organization's name.",
        "name_too_long": "Use at most 200 characters.",
        "name_unusable": "Use at least one letter or number in the name.",
        "create_failed": "We could not create the organization. Please try again.",
        "already_title": "You already belong to an organization",
        "already_body": (
            "Your account is already a member of an organization, so nothing was "
            "created. Continue to {app} to choose it."
        ),
        "continue": "Continue to {app}",
        "verify_title": "Confirm your email first",
        "verify_body": (
            "Before you create an organization, confirm your email address with the "
            "link we sent you. Then start again from {app}."
        ),
        "back": "Go back to {app}",
        "invalid_title": "This link can't be used",
        "invalid_body": (
            "The link to create an organization is incomplete or was not issued by a "
            "registered application. Nothing was changed. Go back to the application "
            "and start again."
        ),
        "expired_title": "This form expired",
        "expired_body": (
            "The form was already sent, expired, or belongs to another session. "
            "Nothing was changed."
        ),
        "restart": "Start again",
        "inactive_title": "This account is not active",
        "inactive_body": "Nothing was changed.",
        "signed_out_title": "Your session ended",
        "signed_out_body": "Sign in again to create the organization. Nothing was changed.",
        "sign_in_again": "Sign in again",
        "reference": "Reference",
    },
    "es": {
        "page_title": "Crear una organización - Janua",
        "title": "Crea tu organización",
        "intro": (
            "{app} necesita una organización para tu cuenta antes de continuar. "
            "Tú serás quien la administre."
        ),
        "account": "Sesión iniciada como <strong>{email}</strong>",
        "name_label": "Nombre de la organización",
        "name_hint": "El nombre de tu empresa o equipo. Puedes cambiarlo después.",
        "submit": "Crear organización y continuar",
        "cancel": "Cancelar y volver a {app}",
        "name_required": "Escribe el nombre de la organización.",
        "name_too_long": "Usa como máximo 200 caracteres.",
        "name_unusable": "Incluye al menos una letra o un número en el nombre.",
        "create_failed": "No pudimos crear la organización. Inténtalo de nuevo.",
        "already_title": "Ya perteneces a una organización",
        "already_body": (
            "Tu cuenta ya es miembro de una organización, así que no se creó ninguna. "
            "Continúa a {app} para elegirla."
        ),
        "continue": "Continuar a {app}",
        "verify_title": "Primero confirma tu correo",
        "verify_body": (
            "Antes de crear una organización, confirma tu dirección de correo con el "
            "enlace que te enviamos. Después vuelve a empezar desde {app}."
        ),
        "back": "Volver a {app}",
        "invalid_title": "Este enlace no se puede usar",
        "invalid_body": (
            "El enlace para crear una organización está incompleto o no lo emitió una "
            "aplicación registrada. No se cambió nada. Vuelve a la aplicación y empieza "
            "de nuevo."
        ),
        "expired_title": "Este formulario venció",
        "expired_body": (
            "El formulario ya se envió, venció o pertenece a otra sesión. No se cambió nada."
        ),
        "restart": "Volver a empezar",
        "inactive_title": "Esta cuenta no está activa",
        "inactive_body": "No se cambió nada.",
        "signed_out_title": "Tu sesión terminó",
        "signed_out_body": (
            "Inicia sesión de nuevo para crear la organización. No se cambió nada."
        ),
        "sign_in_again": "Iniciar sesión de nuevo",
        "reference": "Referencia",
    },
}


def copy_for(locale: str) -> Dict[str, str]:
    return COPY.get(locale, COPY[DEFAULT_HOSTED_LOCALE])


def _esc(value: Optional[str]) -> str:
    return html.escape(value or "", quote=True)


def page(
    locale: str, title: str, body: str, *, status_code: int = 200, no_referrer: bool = True
) -> HTMLResponse:
    """A strict hosted page: fixed CSS, the issuer-owned CSP, never cached.

    ``no_referrer=False`` is for the FORM page only. Under ``no-referrer`` a
    browser's form POST carries ``Origin: null`` and no ``Referer``, and the POST's
    same-origin check refuses that; without the header the security-headers
    middleware applies ``strict-origin-when-cross-origin``, which sends this
    origin on the same-origin POST and only the origin cross-site.
    """
    copy = copy_for(locale)
    markup = (
        f'<!doctype html><html lang="{html_lang(locale)}"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f"<title>{copy['page_title']}</title><style>{SECURITY_CSS}</style>"
        f"<body><main><h1>{title}</h1>{body}</main></body></html>"
    )
    headers = {"Cache-Control": "no-store", "Content-Security-Policy": SECURITY_CSP}
    if no_referrer:
        headers["Referrer-Policy"] = "no-referrer"
    return HTMLResponse(markup, status_code=status_code, headers=headers)


def link(href: str, label: str) -> str:
    return f'<p><a href="{_esc(href)}">{label}</a></p>'


def form_page(
    *,
    locale: str,
    app_name: str,
    email: Optional[str],
    csrf_token: str,
    client_id: str,
    return_to: str,
    state: Optional[str],
    cancel_url: str,
    name: str = "",
    error_key: Optional[str] = None,
    status_code: int = 200,
) -> HTMLResponse:
    """The creation form. Every value printed is escaped; the copy is fixed."""
    copy = copy_for(locale)
    app = _esc(app_name)
    body = f"<p>{copy['intro'].format(app=app)}</p>"
    if email:
        body += f"<p>{copy['account'].format(email=_esc(email))}</p>"
    if error_key:
        body += f'<p role="alert">{copy[error_key]}</p>'
    hidden = (
        f'<input type="hidden" name="csrf_token" value="{_esc(csrf_token)}">'
        f'<input type="hidden" name="client_id" value="{_esc(client_id)}">'
        f'<input type="hidden" name="return_to" value="{_esc(return_to)}">'
    )
    if state:
        hidden += f'<input type="hidden" name="state" value="{_esc(state)}">'
    if locale != DEFAULT_HOSTED_LOCALE:
        hidden += f'<input type="hidden" name="{UI_LOCALES_PARAM}" value="{_esc(locale)}">'
    body += (
        f'<form method="post" action="{FORM_PATH}">{hidden}'
        f"<label>{copy['name_label']}"
        f'<input name="name" required maxlength="{NAME_MAX}" autocomplete="organization"'
        f' value="{_esc(name)}"></label>'
        f"<p><small>{copy['name_hint']}</small></p>"
        f"<button>{copy['submit']}</button></form>"
    )
    body += link(cancel_url, copy["cancel"].format(app=app))
    return page(locale, copy["title"], body, status_code=status_code, no_referrer=False)


def notice_page(
    *,
    locale: str,
    title_key: str,
    body_key: str,
    app_name: Optional[str] = None,
    action_url: Optional[str] = None,
    action_key: Optional[str] = None,
    reference: Optional[str] = None,
    status_code: int = 200,
) -> HTMLResponse:
    """A page with fixed copy and at most one link (a validated URL only)."""
    copy = copy_for(locale)
    app = _esc(app_name)
    body = f"<p>{copy[body_key].format(app=app)}</p>"
    if action_url and action_key:
        body += link(action_url, copy[action_key].format(app=app))
    if reference:
        body += f"<p><small>{copy['reference']}: <code>{_esc(reference)}</code></small></p>"
    return page(locale, copy[title_key], body, status_code=status_code)
