"""Retry guidance shared by the direct REST and SDK clients."""
import re
import time
from email.utils import parsedate_to_datetime

import httpx


def daily_limit(details) -> bool:
    text = str(details).lower().replace(" ", "").replace("_", "")
    return "perday" in text or "daily" in text


def retry_after(response, details) -> float:
    """Use the longest server minimum, including Google RPC fractional seconds."""
    value = str(getattr(response, "headers", {}).get("Retry-After", "")).strip()
    delay = 0.0
    if value:
        try:
            delay = float(value) if value.isdecimal() else parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            pass
    if isinstance(details, dict):
        error = details.get("error", details)
        records = error.get("details") if isinstance(error, dict) else None
        for item in records if isinstance(records, list) else []:
            if isinstance(item, dict):
                match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(item.get("retryDelay", "")))
                if match:
                    delay = max(delay, float(match[1]))
    return max(0.0, delay)


async def rest_delay(response: httpx.Response, default: float) -> float:
    """Stop instead of sleeping through a long provider cooldown."""
    if not isinstance(response, httpx.Response):
        return default
    try:
        await response.aread()
        details = response.json()
    except ValueError:
        details = {}
    delay = max(default, retry_after(response, details))
    if delay > 15 or (response.status_code == 429 and daily_limit(details)):
        response.raise_for_status()
    return delay
