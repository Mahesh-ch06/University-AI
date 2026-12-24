"""Aggregate in PostgreSQL. No visitor or session identifiers leave the service."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.schemas.crm import Metric, Report
from app.services import crm_sources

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


# Bot replies belong to the same website as the message they answer, so every row has one (crm_sources).
FACTS = f"""
WITH {crm_sources.message_sites(
    "SELECT conversation_id FROM messages WHERE created_at>=:start AND created_at<:end")},
-- A message proves that the chat was open, also when the browser sent no visit (Do Not Track, a blocked request, a tab
-- from before an update). A new visit starts after 30 minutes, as in the browser (frontend/src/utils/attribution.ts).
unseen AS (
 SELECT sited.*, coalesce(visit,sid) AS visitor,
        lag(ts) OVER (PARTITION BY coalesce(visit,sid) ORDER BY ts) AS before
 FROM sited WHERE role='user' AND NOT superseded AND ts >= {crm_sources.SINCE}
   AND coalesce(visit,'') NOT IN (SELECT visit_id::text FROM crm_events WHERE kind='open')
),
facts AS (
 SELECT occurred_at AS ts, kind, action, visit_id::text AS visit,
        coalesce(nullif(host,'Unknown'),'{crm_sources.UNSHARED}') AS host, placement,
        path, referral, campaign, source, medium, surface, landing, true AS known,
        NULL::text AS sid, NULL::uuid AS conv
 FROM crm_events WHERE occurred_at >= :start AND occurred_at < :end
 UNION ALL
 SELECT ts, role, NULL, visit, sited.host,
        page.placement, page.path, page.referral, page.campaign, page.source, page.medium,
        coalesce(page.surface, CASE place WHEN 'web' THEN 'page' ELSE place END), page.landing,
        o IS NOT NULL, sid, conv
 FROM sited LEFT JOIN LATERAL json_to_record(o) AS page(placement text, path text, referral text, campaign text,
   source text, medium text, surface text, landing text) ON true
 WHERE ts>=:start AND ts<:end AND NOT superseded
 UNION ALL
 SELECT ts, 'entered', NULL, visitor || ts, host,
        o->>'placement', o->>'path', o->>'referral', o->>'campaign',o->>'source',o->>'medium',
        coalesce(o->>'surface', CASE place WHEN 'web' THEN 'page' ELSE place END),o->>'landing',
        o IS NOT NULL, NULL, NULL
 FROM unseen WHERE ts>=:start AND ts<:end AND (before IS NULL OR ts - before > interval '30 minutes')
 UNION ALL
 SELECT created_at,'lead',metadata->>'request_type',coalesce(a->>'visit_id',o->>'visit_id'),
        {crm_sources.LEAD_SITE},
        coalesce(a->>'placement',a->>'channel',o->>'placement'),
        CASE WHEN a->>'page_url' IS NOT NULL THEN coalesce(substring(lower(a->>'page_url')
          from '^https?://[a-z0-9.:-]+(/(admissions?|courses|fees|apply|hostel|widget|sru-srbuddy-widget))(/|[?]|$)'),'/')
          ELSE o->>'path' END,
        coalesce(substring(lower(a->>'referrer') from '^https?://([a-z0-9.-]+)'),o->>'referral'),
        coalesce(a->>'utm_campaign',o->>'campaign'),coalesce(a->>'utm_source',o->>'source'),
        coalesce(a->>'utm_medium',o->>'medium'),coalesce(a->>'channel',o->>'surface'),
        coalesce(substring(lower(a->>'landing_url') from '^https?://([a-z0-9.-]+)'),o->>'landing'),
        a->>'page_url' IS NOT NULL OR o IS NOT NULL,NULL,NULL
 FROM prospective_leads CROSS JOIN LATERAL (SELECT metadata->'attribution' AS a) saved
 CROSS JOIN LATERAL (SELECT CASE WHEN a->>'page_url' IS NULL THEN {crm_sources.LEAD_ORIGIN} END AS o) chat
 WHERE created_at>=:start AND created_at<:end
), filtered AS (
 SELECT * FROM facts WHERE (:host = '' OR host = :host)
)
"""
GROUPS = {
    "host": "host",
    "placement": "placement",
    "surface": f"CASE surface WHEN 'page' THEN '{crm_sources.PAGE}' WHEN 'widget' THEN '{crm_sources.WIDGET}' END",
    "page": "coalesce(host || path, host)",
    "campaign": "campaign",
    "referral": "referral",
    "medium": "medium",
    "source": "source",
    "landing": "landing",
}
# What a row without this detail is called. A row whose page was never saved keeps the reason instead (crm_sources).
EMPTY = {
    "placement": "No placement label",
    "campaign": "No campaign tag",
    "referral": "Direct or not shared",
    "medium": "No medium tag",
    "source": "No source tag",
    "landing": "Landing page not saved",
}
METRICS = """
 count(DISTINCT visit) FILTER(WHERE kind IN ('open','entered')) opened,
 count(*) FILTER(WHERE kind IN ('open','entered')) opens,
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
), funnel AS (
 SELECT count(seen) seen, count(launched) launched, count(*) FILTER(WHERE discovered) discovered,
  count(opened) opened, count(chatted) chatted, count(*) FILTER(WHERE converted) converted FROM results
)
"""
# What the staff have to do, with the first recorded visit and the students who may be contacted.
WORK = f"""
, open_work AS (
 SELECT count(*) FILTER(WHERE w.owner IS NULL AND l.status IN ('new','interested')
         AND l.created_at >= :start AND l.created_at < :end) unassigned,
        count(*) FILTER(WHERE w.due_at >= :start AND w.due_at < :next
             AND (l.metadata ? 'consent' OR l.metadata ? 'consent_given')
             AND (NOT (l.metadata ? 'consent') OR l.metadata @> '{{"consent": true}}')
             AND (NOT (l.metadata ? 'consent_given') OR l.metadata @> '{{"consent_given": true}}')) due
 FROM prospective_leads l LEFT JOIN crm_work w ON w.lead_id=l.id
 WHERE l.status NOT IN ('lost','do_not_contact','enrolled') AND l.metadata->>'cancelled_at' IS NULL
), work AS (
 SELECT open_work.*,
  (SELECT count(*) FROM counsellor_followups f JOIN prospective_leads p ON p.id=f.lead_id
   WHERE f.resolved_at IS NULL AND f.created_at >= :start AND f.created_at < :end
    AND p.source='chat_inquiry' AND p.metadata->>'request_type'='callback' AND p.status <> 'do_not_contact'
    AND p.metadata @> '{{"consent": true}}' AND p.metadata->>'cancelled_at' IS NULL) pending,
  (SELECT count(*) FROM crm_activity WHERE kind='Repeat' AND created_at>=:start AND created_at<:end) repeats,
  (SELECT count(*) FROM prospective_leads
   WHERE created_at>=:start AND created_at<:end AND (:host='' OR {crm_sources.LEAD_SITE}=:host)
    AND status <> 'do_not_contact' AND NOT (metadata ? 'cancelled_at')
    AND (metadata ? 'consent' OR metadata ? 'consent_given')
    AND (NOT (metadata ? 'consent') OR metadata @> '{{"consent": true}}')
    AND (NOT (metadata ? 'consent_given') OR metadata @> '{{"consent_given": true}}')) permitted
 FROM open_work
)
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
    label = dimension
    if group in EMPTY:
        label = f"""CASE WHEN known THEN coalesce(nullif({dimension},''),'{EMPTY[group]}')
             ELSE {crm_sources.missing("ts")} END"""
    elif group == "surface":
        label = f"coalesce({dimension},{crm_sources.missing('ts')})"
    day = (end or now.astimezone(IST).date()) == lo.date()
    unit = "hour" if day else "day"
    params = {
        "start": lo,
        "end": hi,
        "recent": now - timedelta(minutes=5),
        "live": now - timedelta(seconds=90),
        "host": host,
        "next": lo + timedelta(days=1),
        "seen_host": "Unknown" if host == crm_sources.UNSHARED else host,
    }
    # One statement, so one trip to the database: the visits and messages are worked out once for the whole screen.
    # Every identifier interpolated here is a code constant. User values are bound.
    query = (
        FACTS
        + FUNNEL
        + WORK
        + f"""
    , grouped AS (
      SELECT *, date_trunc('{unit}',ts AT TIME ZONE 'Asia/Kolkata') AS bucket,
             {label} AS dim,
             CASE WHEN kind='click' THEN coalesce(action,'Other') END AS button
      FROM filtered
    )
    , metrics AS (
    SELECT CASE WHEN grouping(bucket)=0 THEN 'series' WHEN grouping(dim)=0 THEN 'source'
                WHEN grouping(button)=0 THEN 'action' ELSE 'total' END AS section,
           coalesce(to_char(bucket,'YYYY-MM-DD HH24'),dim,button,'Total') AS label, {METRICS}
    FROM grouped GROUP BY GROUPING SETS ((), (bucket), (dim), (button))
    HAVING grouping(button)=1 OR button IS NOT NULL
    )
    SELECT metrics.*, CASE WHEN section='total' THEN (SELECT to_json(funnel) FROM funnel) END AS funnel,
           CASE WHEN section='total' THEN (SELECT to_json(work) FROM work) END AS work,
           CASE WHEN section='total' THEN (SELECT min(occurred_at) FROM crm_events
                                           WHERE :seen_host='' OR host=:seen_host) END AS since
    FROM metrics ORDER BY opened DESC, leads DESC, clicks DESC, label
    """
    )
    rows = [dict(r) for r in (await db.execute(text(query), params)).mappings()]
    extras = [(r.pop("funnel"), r.pop("work"), r.pop("since")) for r in rows]
    funnel, work, since = next(extra for r, extra in zip(rows, extras) if r["section"] == "total")
    series = {r["label"]: Metric(**r) for r in rows if r["section"] == "series"}
    cursor = lo
    filled = []
    while cursor < hi:
        key = cursor.strftime("%Y-%m-%d %H")
        filled.append(
            series.get(key) or Metric(label=key, **{k: 0 for k in Metric.model_fields if k != "label"})
        )
        cursor += timedelta(hours=1) if day else timedelta(days=1)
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
        funnel=funnel,
        work=work,
    )


async def sites(db) -> list[str]:
    """The choices of a "Website" filter: every website seen so far, then the labels used when none was saved."""
    return [*(await db.scalars(text(crm_sources.SITES))).all(), *crm_sources.LABELS]
