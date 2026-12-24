"""Only store copy changes. Secrets, tickets, recipient addresses and HTML stay out of revisions."""

import json

from fastapi import HTTPException
from sqlalchemy import text

from app.schemas.staff import MailRevision
from app.services import mail_catalog as catalog


async def installed(db):
    return bool(
        await db.scalar(
            text("SELECT to_regclass('public.crm_mail_versions') IS NOT NULL")
        )
    )


async def current(db, key):
    if not await installed(db):
        return 0, {}
    row = (
        await db.execute(
            text("""SELECT revision,changes FROM public.crm_mail_versions
        WHERE template_key=:key ORDER BY revision DESC LIMIT 1"""),
            {"key": key},
        )
    ).first()
    return (row.revision, row.changes) if row else (0, {})


async def library(db):
    if not await installed(db):
        return catalog.catalog()
    rows = await db.execute(
        text("""SELECT DISTINCT ON (template_key) template_key, revision,changes
        FROM public.crm_mail_versions ORDER BY template_key,revision DESC""")
    )
    return catalog.catalog(
        {r.template_key: (r.revision, r.changes) for r in rows}, True
    )


async def history(db, key):
    base = catalog.defaults(key)
    if not await installed(db):
        return []
    rows = await db.execute(
        text("""SELECT v.revision,v.created_at,v.changes,u.handle
        FROM public.crm_mail_versions v JOIN public.crm_users u ON u.id=v.editor
        WHERE v.template_key=:key ORDER BY v.revision DESC LIMIT 50"""),
        {"key": key},
    )
    return [
        MailRevision(
            revision=r.revision,
            created_at=r.created_at,
            editor=r.handle,
            content=base.model_copy(update=r.changes),
        )
        for r in rows
    ]


async def publish(db, who, key, data, ip):
    from app.services import staff_access, staff_management

    catalog.check(key, data.content)
    if not await installed(db):
        raise HTTPException(
            409, "Apply the CRM email library migration before editing."
        )
    await staff_management.authorize(db, who, data.code, ip)
    revision, _ = await current(db, key)
    if revision != data.revision:
        raise HTTPException(
            409,
            "Another administrator saved a change. Reload the library before editing.",
        )
    base = catalog.defaults(key).model_dump()
    changes = {k: v for k, v in data.content.model_dump().items() if v != base[k]}
    await db.execute(
        text("""INSERT INTO public.crm_mail_versions (template_key,revision,changes,editor)
       VALUES(:key,:rev,CAST(:changes AS jsonb),:actor)"""),
        {
            "key": key,
            "rev": revision + 1,
            "changes": json.dumps(changes),
            "actor": who.uid,
        },
    )
    await staff_access.event(db, "mail_saved_" + key, who.uid)
    await db.commit()
    return {"revision": revision + 1}
