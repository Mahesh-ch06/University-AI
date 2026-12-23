"""Only bounded, pseudonymous UI signals. Saved messages and leads remain authoritative."""

import re
from urllib.parse import urlsplit

from sqlalchemy import text

from app.config import settings
from app.schemas.crm import Batch
from app.schemas.lead import LeadAttribution


def host_of(url: str | None) -> str:
    try:
        name = urlsplit(url or "").hostname or ""
    except ValueError:
        return ""
    return name if re.fullmatch(r"[a-z0-9.-]{1,253}", name) else ""


def allowed(host: str) -> bool:
    return bool(host) and any(
        host == item or (item.startswith("*.") and host.endswith(item[1:]))
        for item in (v.strip().lower() for v in settings.CRM_HOSTS.split(","))
    )


def tag(s: str | None):
    return (
        s
        if s and re.fullmatch(r"[a-zA-Z0-9_ .-]{1,80}", s) and not re.search(r"(?:\d[ .-]?){7}", s)
        else None
    )


def page_kind(url: str | None) -> str:
    """Path with public page names only: never account IDs, email, arbitrary paths or query values."""
    path = urlsplit(url or "").path
    public = {
        "admission",
        "admissions",
        "courses",
        "engineering",
        "programmes",
        "fees",
        "apply",
        "scholarship",
        "btech",
        "mba",
        "cse",
        "hostel",
        "sru-srbuddy-widget",
        "widget",
        "index.html",
    }
    path = "/".join(p if p.lower() in public or not p else "_" for p in path.split("/")[:5])
    return path[:200] or "/"


def dimensions(a: LeadAttribution | None):
    if not settings.CRM_TRACKING or not a or not a.visit_id or not a.channel:
        return {}
    host = host_of(a.page_url)
    if a.page_url and not host:
        return {}
    if host and not allowed(host):
        return {}
    return {
        "visit_id": a.visit_id,
        "host": host or "Unknown",
        "path": page_kind(a.page_url),
        "placement": tag(a.placement) or a.channel,
        "surface": a.channel,
        "landing": host_of(a.landing_url),
        "referral": host_of(a.referrer),
        "source": tag(a.utm_source),
        "medium": tag(a.utm_medium),
        "campaign": tag(a.utm_campaign),
    }


def origin(a: LeadAttribution | None, sender: str = "") -> dict:
    """Where a chat message was written, saved with it so the chat never loses its website.

    Without a visit id (Do Not Track, Global Privacy Control, an older copy of the widget) only the page is kept:
    no visit, referrer or campaign. `sender` is the site the browser says it sends from: a chat page we do not list
    in CRM_HOSTS still counts under its own name, while any other unlisted name is not believed."""
    if not settings.CRM_TRACKING or not a:
        return {}
    if found := dimensions(a):
        return found
    host = host_of(a.page_url)
    if not host or not (allowed(host) or host == sender):
        return {}
    return {
        "host": host,
        "path": page_kind(a.page_url),
        "placement": tag(a.placement) or a.channel,
        "surface": a.channel,
    }


async def ingest(db, batch: Batch):
    for e in batch.events:
        data = dimensions(e.attribution)
        if not data:
            continue
        if e.kind == "heartbeat":
            await db.execute(
                text("""INSERT INTO crm_presence(visit_id) VALUES (:visit_id)
                ON CONFLICT (visit_id) DO UPDATE SET seen_at=clock_timestamp()"""),
                data,
            )
            await db.execute(text("DELETE FROM crm_presence WHERE seen_at < now() - interval '90 seconds'"))
            continue
        if e.kind == "close":
            await db.execute(text("DELETE FROM crm_presence WHERE visit_id=:visit_id"), data)
        await db.execute(
            text("""INSERT INTO crm_events
              (id,visit_id,kind,action,host,surface,placement,path,landing,referral,source,medium,campaign)
              VALUES (:id,:visit_id,:kind,:action,:host,:surface,:placement,:path,:landing,:referral,:source,:medium,:campaign)
              ON CONFLICT (id) DO NOTHING"""),
            dict(data, id=e.id, kind=e.kind, action=e.action),
        )
