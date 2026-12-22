"""Outbound AI clients. Gemini credentials and prompts may go only to Google."""
from __future__ import annotations

import httpx

from app.config import require_gemini_key

GEMINI_HOST = "generativelanguage.googleapis.com"
GEMINI_ORIGIN = f"https://{GEMINI_HOST}"
GEMINI_REST = f"{GEMINI_ORIGIN}/v1beta"


def _check_google(request: httpx.Request) -> None:
    # Check the final request too, including any per-request SDK override.
    if (request.url.scheme, request.url.host, request.url.port) != (
        "https", GEMINI_HOST, None
    ):
        raise ValueError("Gemini requires the direct Google API endpoint")


async def _check_google_async(request: httpx.Request) -> None:
    _check_google(request)


def direct_ai_http(*, base_url: str, timeout: httpx.Timeout, **kwargs) -> httpx.AsyncClient:
    """Keep proxy settings out of REST clients, including optional non-Gemini providers."""
    host = httpx.URL(base_url).host.lower().rstrip(".")
    if host == "workers.dev" or host.endswith(".workers.dev"):
        raise ValueError("Cloudflare Workers cannot be AI endpoints")
    return httpx.AsyncClient(
        base_url=base_url, timeout=timeout, trust_env=False, follow_redirects=False,
        event_hooks={"request": [_check_google_async]} if base_url == GEMINI_REST else {},
        **kwargs,
    )


def create_gemini_client(key: str, *, timeout_ms: int | None = None):
    """One direct SDK configuration for the agent, judges, benchmarks and catalogue."""
    from google import genai
    from google.genai import types

    # Supplying a transport keeps google-genai on HTTPX even when aiohttp is
    # installed. Its optional aiohttp session otherwise enables trust_env.
    return genai.Client(
        api_key=require_gemini_key(key),
        vertexai=False,
        http_options=types.HttpOptions(
            base_url=GEMINI_ORIGIN,
            timeout=timeout_ms,
            # The application owns retries and the deadline, including transport errors.
            retry_options=types.HttpRetryOptions(attempts=1),
            client_args={
                "trust_env": False, "follow_redirects": False,
                "event_hooks": {"request": [_check_google]},
            },
            async_client_args={
                "trust_env": False, "follow_redirects": False,
                "transport": httpx.AsyncHTTPTransport(trust_env=False),
                "event_hooks": {"request": [_check_google_async]},
            },
        ),
    )
