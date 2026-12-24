"""Outbound requests are confined to Supabase Auth and the official Resend API."""

import asyncio
import re
from uuid import UUID

import httpx
import resend
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from resend.exceptions import ResendError

from app.config import settings
from app.services import mail_catalog


def _key_present(value: str) -> bool:
    return bool(value and not re.search(r"""[\s'"]""", value))


def email_configuration_errors() -> list[str]:
    """Return safe operator messages, never values or provider responses."""
    errors = []
    if not _key_present(settings.RESEND_API_KEY):
        errors.append("RESEND_API_KEY is missing or contains whitespace or quotes.")
    try:
        sender = validate_email(settings.RESEND_FROM_EMAIL, check_deliverability=False)
        valid_sender = sender.ascii_email
    except EmailNotValidError:
        valid_sender = None
    if not valid_sender:
        errors.append("RESEND_FROM_EMAIL must be a bare sender address.")
    if not mail_catalog.staff_login_url():
        errors.append(
            "CRM_LOGIN_URL must be https://crm.srubuddy.in or a valid HTTPS staff URL "
            "with a #route. Remove quotes and query parameters."
        )
    return errors


def provider_configuration_errors() -> list[str]:
    errors = []
    if not re.fullmatch(
        r"https://[a-z0-9-]+[.]supabase[.]co/?", settings.CRM_SUPABASE_URL
    ):
        errors.append("CRM_SUPABASE_URL must be https://<project-ref>.supabase.co.")
    if not _key_present(settings.CRM_SUPABASE_SECRET_KEY):
        errors.append(
            "CRM_SUPABASE_SECRET_KEY is missing or contains whitespace or quotes."
        )
    return errors


def email_ready():
    return not email_configuration_errors()


def provider_ready():
    return not provider_configuration_errors()


async def send(
    email,
    kind,
    token,
    attempt,
    *,
    name="",
    role="",
    message="",
    test=False,
    changes=None,
):
    if not email_ready() or kind not in mail_catalog.STAFF:
        return None
    params = {"from": f"SRU Buddy <{settings.RESEND_FROM_EMAIL}>", "to": [email]}
    params.update(
        mail_catalog.compose(kind, email, name, role, token, message, test, changes)
    )
    resend.api_key = settings.RESEND_API_KEY
    resend.default_http_client = resend.http_client_requests.RequestsClient(timeout=6)
    for i in range(3):
        delay = 2**i
        try:
            result = await asyncio.to_thread(
                resend.Emails.send, params, {"idempotency_key": f"crm-{kind}/{attempt}"}
            )
            return str(UUID(result["id"]))
        except ResendError as exc:
            status = str(exc.code)
            if (
                getattr(exc, "error_type", "") != "HttpClientError"
                and status != "429"
                and not status.startswith("5")
                and status not in {"0", "None"}
            ):
                break
            headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
            after = headers.get("retry-after", "")
            if after:
                if not after.isdigit() or int(after) > 10:
                    break
                delay = max(delay, int(after))
        except (TimeoutError, OSError, httpx.TransportError):
            pass
        except (RuntimeError, KeyError, ValueError, TypeError):
            break  # Never log provider payloads, keys or action links.
        if i < 2:
            await asyncio.sleep(delay)
    return None


async def auth_request(method, path, payload):
    error = HTTPException(
        503, "Account service unavailable. Check backend configuration."
    )
    if not provider_ready():
        raise error
    key = settings.CRM_SUPABASE_SECRET_KEY
    headers = {"apikey": key}
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = "Bearer " + key
    try:
        async with httpx.AsyncClient(
            timeout=9, follow_redirects=False, trust_env=False
        ) as client:
            response = await client.request(
                method,
                settings.CRM_SUPABASE_URL.rstrip("/") + "/auth/v1/" + path,
                json=payload,
                headers=headers,
            )
        if response.status_code in (400, 401, 403, 409, 422):
            return None
        if not response.is_success:
            raise error
        data = response.json()
        user = data.get("user", data)
        if not user.get("email_confirmed_at") or not user.get("email"):
            return None
        return UUID(user["id"]), user["email"].lower()
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
        raise error from None


async def credentials(email, password):
    return await auth_request(
        "POST", "token?grant_type=password", {"email": email, "password": password}
    )


async def set_password(member, password):
    email = member.email
    if member.auth_id:
        # Do not reset a different or renamed Auth identity.
        path = f"admin/users/{member.auth_id}"
        if await auth_request("GET", path, None) != (member.auth_id, email):
            raise HTTPException(409, "Account link changed. Contact the primary owner.")
        identity = await auth_request("PUT", path, {"password": password})
    else:
        identity = await auth_request(
            "POST",
            "admin/users",
            {"email": email, "password": password, "email_confirm": True},
        )
        if identity is None:
            # A pre-existing Supabase account must prove its current password too.
            identity = await credentials(email, password)
    if (
        not identity
        or identity[1] != email
        or (member.auth_id and identity[0] != member.auth_id)
    ):
        raise HTTPException(
            409,
            "Could not link this account. Check the password policy or use the existing verified account password.",
        )
    return identity[0]
