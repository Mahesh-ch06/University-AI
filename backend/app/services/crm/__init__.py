"""SR University CRM access for the online application journey (docs/96).

get_crm() returns the adapter the settings choose, or None when the journey must not run:
  * CRM_MODE "off" (the default): None.
  * CRM_MODE "mock": the in-memory sandbox (crm/mock.py), refused on a production server so a real applicant never
    meets it.
  * CRM_MODE "live": the live adapter (crm/live.py). Until the CRM contract is supplied it refuses every call.
"""
from __future__ import annotations

import logging

from app import security
from app.config import settings

from .contract import (CrmAdapter, CrmError, CrmNotConfigured, CrmRejected,  # noqa: F401  (re-exported)
                       CrmUnavailable)

log = logging.getLogger(__name__)
_override: CrmAdapter | None = None
_warned = {"mock": False}


def mode() -> str:
    return (settings.CRM_MODE or "off").strip().lower()


def get_crm() -> CrmAdapter | None:
    if _override is not None:
        return _override
    chosen = mode()
    if chosen == "mock":
        if security.is_production():
            if not _warned["mock"]:
                log.error("CRM_MODE=mock is refused on a production server: the sandbox CRM is for development and "
                          "tests only. The online application journey stays off.")
                _warned["mock"] = True
            return None
        from .mock import SANDBOX
        return SANDBOX
    if chosen == "live":
        from .live import LiveCrmAdapter
        return LiveCrmAdapter()
    return None


def set_for_tests(adapter: CrmAdapter | None) -> None:
    """Tests choose the adapter (usually the sandbox); None returns to the settings."""
    global _override
    _override = adapter
