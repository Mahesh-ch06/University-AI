"""The live SR University CRM adapter (docs/96): deliberately not implemented yet.

Its endpoints, authentication, schemas, duplicate rules, OTP, offer configuration, Easebuzz payment-link API, payment
status API, webhook signature, receipt and portal access are not documented yet (the CRM dashboard URL is not an API).
Rather than guess them, every call refuses with CrmNotConfigured, so the journey tells the student the online
application is not available and offers the admissions team instead. docs/96 lists what the CRM team must supply;
the adapter is written against crm/contract.py once that arrives, and tested against the CRM's sandbox first.
"""
from __future__ import annotations

from .contract import CrmNotConfigured

_WHY = "The live CRM integration is not configured yet (docs/96: API contract, sandbox and credentials needed)."


class LiveCrmAdapter:
    name = "live"
    is_sandbox = False

    def __getattr__(self, operation: str):
        if operation.startswith("__"):
            raise AttributeError(operation)

        async def refuse(*_args, **_kwargs):
            raise CrmNotConfigured(_WHY)
        return refuse
