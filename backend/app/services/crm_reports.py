"""Aggregate in PostgreSQL. No visitor or session identifiers leave the service."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.schemas.crm import Metric, Report

IST = ZoneInfo("Asia/Kolkata")


def bounds(start: date | None, end: date | None, now: datetime):
    today = now.astimezone(IST).date()
    first, last = start or today, end or today
    if first > last or last > today or (last - first).days >= 366:
        raise HTTPException(422, "Choose up to 366 calendar days ending today or earlier.")
    return (
        datetime.combine(first, time.min, IST),
        min(now, datetime.combine(last + timedelta(days=1), time.min, IST)),
    )


# Reuse this expression for filtering legacy and newly captured leads.
LEAD_HOST = """coalesce(substring(lower(metadata->'attribution'->>'page_url')
                     from '^https?://([a-z0-9.-]+)'), 'Unknown')"""
FACTS = (
    """
WITH facts AS (
 SELECT occurred_at AS ts, kind, action, visit_id::text AS visit, host, placement,
        path, referral, campaign, source, medium, surface, landing,
        NULL::text AS sid, NULL::uuid AS conv
 FROM crm_events WHERE occurred_at >= :start AND occurred_at < :end
 UNION ALL
 SELECT m.created_at, m.role, NULL, o->>'visit_id', coalesce(o->>'host','Unknown'),
        o->>'placement', o->>'path', o->>'referral', o->>'campaign',o->>'source',o->>'medium',
        o->>'surface',o->>'landing', c.session_id,c.id
 FROM messages m JOIN conversations c ON m.conversation_id=c.id
 CROSS JOIN LATERAL (SELECT m.metadata->'origin' AS o) ctx
 WHERE m.created_at>=:start AND m.created_at<:end AND m.metadata->>'superseded' IS DISTINCT FROM 'true'
 UNION ALL
 SELECT created_at,'lead',metadata->>'request_type',a->>'visit_id',"""
    + LEAD_HOST
    + """,
        coalesce(a->>'placement',a->>'channel'),
        CASE WHEN a->>'page_url' IS NOT NULL THEN coalesce(substring(lower(a->>'page_url')
          from '^https?://[a-z0-9.:-]+(/(admissions?|courses|fees|apply|hostel|widget|sru-srbuddy-widget))(/|[?]|$)'),'/') END,
        substring(lower(a->>'referrer') from '^https?://([a-z0-9.-]+)'),
        a->>'utm_campaign',a->>'utm_source',a->>'utm_medium',a->>'channel',
        substring(lower(a->>'landing_url') from '^https?://([a-z0-9.-]+)'),NULL,NULL
 FROM prospective_leads CROSS JOIN LATERAL (SELECT metadata->'attribution' AS a) ctx
 WHERE created_at>=:start AND created_at<:end
), filtered AS (
 SELECT * FROM facts WHERE (:host = '' OR host = :host)
)
"""
)
GROUPS = {
    "host": "host",
    "placement": "placement",
    "surface": "surface",
    "page": "host || path",
    "campaign": "campaign",
    "referral": "referral",
    "medium": "medium",
    "source": "source",
    "landing": "landing",
}
METRICS = """
 count(DISTINCT visit) FILTER(WHERE kind='open') opened,
 count(*) FILTER(WHERE kind='open') opens,
 count(*) FILTER(WHERE kind='open' AND action='automatic') automatic,
 count(DISTINCT visit) FILTER(WHERE kind='seen') seen,
 count(*) FILTER(WHERE kind='launcher') launcher_clicks,
 count(DISTINCT visit) FILTER(WHERE kind='click') clicked,
 count(*) FILTER(WHERE kind='click') clicks,
 count(DISTINCT sid) FILTER(WHERE kind='user') chats,
 count(DISTINCT sid) FILTER(WHERE kind='user' AND ts>=:recent) active,
 count(DISTINCT sid) FILTER(WHERE kind='user' AND visit IN
   (SELECT visit_id::text FROM crm_presence WHERE seen_at>=:live)) live,
 count(DISTINCT conv) FILTER(WHERE kind='user') conversations,
 count(*) FILTER(WHERE kind='user') messages,
 count(*) FILTER(WHERE kind='assistant') replies,
 count(*) FILTER(WHERE kind='lead') leads,
 count(*) FILTER(WHERE kind='lead' AND action='callback') callbacks,
 count(*) FILTER(WHERE kind='lead' AND action='campus_visit') visits
"""
FUNNEL = """
, starts AS (
 SELECT visit,min(ts) FILTER(WHERE kind='open') opened,min(ts) FILTER(WHERE kind='seen') seen
 FROM filtered WHERE visit IS NOT NULL GROUP BY visit
), steps AS (
 SELECT visit, seen, opened, min(ts) FILTER(WHERE kind='user' AND ts>=opened) chatted,
        min(ts) FILTER(WHERE kind='launcher' AND ts>=seen) launched
 FROM filtered JOIN starts USING(visit) GROUP BY visit,seen,opened
), results AS (
 SELECT visit,seen,opened,chatted,launched,
    bool_or(kind='lead' AND ts>=chatted) converted,
    bool_or(kind='open' AND ts>=launched) discovered
 FROM filtered JOIN steps USING(visit) GROUP BY visit,seen,opened,chatted,launched
)
SELECT count(seen) seen, count(launched) launched, count(*) FILTER(WHERE discovered) discovered,
 count(opened) opened, count(chatted) chatted, count(*) FILTER(WHERE converted) converted FROM results
"""


async def report(db, start: date | None, end: date | None, group: str, host: str) -> Report:
    now = datetime.now(UTC)
    lo, hi = bounds(start, end, now)
    dimension = GROUPS.get(group)
    if group in {"source", "campaign", "medium", "placement"}:
        field = GROUPS[group]
        dimension = f"CASE WHEN {field} ~ '^[a-zA-Z0-9_ .-]{{1,80}}$' AND {field} !~ '([0-9][ .-]?){{7}}' THEN {field} END"
    if not dimension:
        raise HTTPException(422, "Unknown grouping.")
    day = (end or now.astimezone(IST).date()) == lo.date()
    unit = "hour" if day else "day"
    params = {
        "start": lo,
        "end": hi,
        "recent": now - timedelta(minutes=5),
        "live": now - timedelta(seconds=90),
        "host": host,
    }
    # Every identifier interpolated here is a code constant. User values are bound.
    query = (
        FACTS
        + f"""
    , grouped AS (
      SELECT *, date_trunc('{unit}',ts AT TIME ZONE 'Asia/Kolkata') AS bucket,
             coalesce(nullif({dimension},''),'Unknown') AS dim,
             CASE WHEN kind='click' THEN coalesce(action,'Other') END AS button
      FROM filtered
    )
    SELECT CASE WHEN grouping(bucket)=0 THEN 'series' WHEN grouping(dim)=0 THEN 'source'
                WHEN grouping(button)=0 THEN 'action' ELSE 'total' END AS section,
           coalesce(to_char(bucket,'YYYY-MM-DD HH24'),dim,button,'Total') AS label, {METRICS}
    FROM grouped GROUP BY GROUPING SETS ((), (bucket), (dim), (button))
    HAVING grouping(button)=1 OR button IS NOT NULL
    ORDER BY opened DESC, leads DESC, clicks DESC, label
    """
    )
    rows = (await db.execute(text(query), params)).mappings().all()
    series = {r["label"]: Metric(**r) for r in rows if r["section"] == "series"}
    cursor = lo
    filled = []
    while cursor < hi:
        key = cursor.strftime("%Y-%m-%d %H")
        filled.append(
            series.get(key) or Metric(label=key, **{k: 0 for k in Metric.model_fields if k != "label"})
        )
        cursor += timedelta(hours=1) if day else timedelta(days=1)
    funnel = (await db.execute(text(FACTS + FUNNEL), params)).mappings().one()
    work = (
        (
            await db.execute(
                text("""
      SELECT count(*) FILTER(WHERE w.owner IS NULL AND l.status IN ('new','interested')
              AND l.created_at >= :start AND l.created_at < :end) unassigned,
             count(*) FILTER(WHERE w.due_at >= :start AND w.due_at < :next
                  AND (l.metadata ? 'consent' OR l.metadata ? 'consent_given')
                  AND (NOT (l.metadata ? 'consent') OR l.metadata @> '{"consent": true}')
                  AND (NOT (l.metadata ? 'consent_given') OR l.metadata @> '{"consent_given": true}')) due,
             (SELECT count(*) FROM counsellor_followups f JOIN prospective_leads p ON p.id=f.lead_id
              WHERE f.resolved_at IS NULL AND f.created_at >= :start AND f.created_at < :end
              AND p.source='chat_inquiry' AND p.metadata->>'request_type'='callback' AND p.status <> 'do_not_contact' AND p.metadata @> '{"consent": true}'
              AND p.metadata->>'cancelled_at' IS NULL) pending
      FROM prospective_leads l LEFT JOIN crm_work w ON w.lead_id=l.id
      WHERE l.status NOT IN ('lost','do_not_contact','enrolled') AND l.metadata->>'cancelled_at' IS NULL
    """),
                {"start": lo, "end": hi, "next": lo + timedelta(days=1)},
            )
        )
        .mappings()
        .one()
    )
    since = await db.scalar(
        text("SELECT min(occurred_at) FROM crm_events WHERE :site='' OR host=:site"), {"site": host}
    )
    work = dict(work)
    work["repeats"] = await db.scalar(
        text("""SELECT count(*) FROM crm_activity WHERE kind='Repeat'
         AND created_at>=:start AND created_at<:end"""),
        {"start": lo, "end": hi},
    )
    work["permitted"] = await db.scalar(
        text(
            """SELECT count(*) FROM prospective_leads
        WHERE created_at>=:start AND created_at<:end AND (:host='' OR """
            + LEAD_HOST
            + """=:host)
        AND status <> 'do_not_contact' AND NOT (metadata ? 'cancelled_at')
        AND (metadata ? 'consent' OR metadata ? 'consent_given')
        AND (NOT (metadata ? 'consent') OR metadata @> '{"consent": true}')
        AND (NOT (metadata ? 'consent_given') OR metadata @> '{"consent_given": true}')"""
        ),
        params,
    )
    return Report(
        start=lo,
        end=hi,
        as_of=now,
        tracking=settings.CRM_TRACKING,
        tracking_since=since,
        total=next(Metric(**r) for r in rows if r["section"] == "total"),
        series=filled,
        sources=[Metric(**r) for r in rows if r["section"] == "source"],
        actions=[Metric(**r) for r in rows if r["section"] == "action"],
        funnel=dict(funnel),
        work=dict(work),
    )
