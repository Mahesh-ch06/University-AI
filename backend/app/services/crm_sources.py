"""One rule for "which website did this come from", shared by the report, the chat list, the worklist and the exports.

A row on the dashboard must open exactly the chats and leads it counted, so all of them use the SQL below. The site is
read from what was saved, in this order, and is never guessed:

1. the page saved with the message (metadata.origin) or with the lead (metadata.attribution);
2. for a message or reply saved without a page: the nearest earlier page in the same conversation, else its first one,
   else the page of the lead that belongs to the conversation (and the other way round for a lead);
3. on the SRU Buddy page only: the address where the same browser wrote another chat. A browser keeps its session id in
   the storage of one web address, so the id cannot come from a second one;
4. the kind of page only: each saved reply says whether the chat ran on the SRU Buddy page or in the chat button on a
   website (metadata.channel, since 11 December 2026);
5. a plain reason: the row is older than source tracking, or the browser did not share the page.

Every string here is a code constant. Values from a request are always bound parameters.
"""

PAGE = "SRU Buddy page"
WIDGET = "Website chat button"
EARLIER = "Before tracking started"
UNSHARED = "Website not shared"
# What the dashboard shows when no website is known. None of them can be a hostname (they have spaces).
LABELS = (PAGE, WIDGET, EARLIER, UNSHARED)

# The first recorded visit: PostgreSQL reads it once for the whole query.
SINCE = "(SELECT min(occurred_at) FROM crm_events)"


def page_host(meta: str) -> str:
    """Hostname of the page saved with a lead."""
    return f"substring(lower({meta}->'attribution'->>'page_url') from '^https?://([a-z0-9.-]+)')"


def _kind(column: str) -> str:
    return f"CASE {column} WHEN 'web' THEN '{PAGE}' WHEN 'page' THEN '{PAGE}' WHEN 'widget' THEN '{WIDGET}' END"


def missing(when: str) -> str:
    """Why no page is known for a row saved at `when`."""
    return f"CASE WHEN {when} >= {SINCE} THEN '{UNSHARED}' ELSE '{EARLIER}' END"


def _known(meta: str) -> str:
    return f"CASE WHEN {meta}->'origin'->>'host' <> 'Unknown' THEN {meta}->'origin' END"


def _browser(session: str) -> str:
    """The address of the SRU Buddy page this browser session wrote from in any of its chats."""
    return f"""(SELECT wrote.metadata->'origin'->>'host' FROM conversations own
  JOIN messages wrote ON wrote.conversation_id=own.id AND wrote.role='user'
  WHERE own.session_id={session} AND wrote.metadata->'origin'->>'surface'='page'
    AND {_known("wrote.metadata")} IS NOT NULL
  ORDER BY wrote.created_at LIMIT 1)"""


def message_sites(scope: str) -> str:
    """CTEs ending in `sited`: every message of the conversations in `scope` (SQL that selects conversation ids), with
    its website `host`, the saved page it belongs to (`o`, null when none is known) and the kind of page (`place`).

    For speed (docs/120): `metadata` is a json text that can hold whole cards, so it is read once per message, not once
    per value. `homes`, `browsers` and `sited` are MATERIALIZED: PostgreSQL cannot estimate the rows of these steps,
    and without the word it repeated the search for a browser's address for every single message."""
    return f"""
spoken AS (
 SELECT m.id, m.conversation_id AS conv, c.session_id AS sid, m.created_at AS ts, m.role,
        coalesce(saved.superseded,'') = 'true' AS superseded,
        CASE WHEN m.role='user' THEN saved.origin->>'visit_id' END AS visit,
        CASE WHEN m.role='user' AND saved.origin->>'host' <> 'Unknown' THEN saved.origin END AS page,
        CASE WHEN m.role='assistant' THEN saved.channel END AS channel
 FROM messages m JOIN conversations c ON c.id=m.conversation_id
 LEFT JOIN LATERAL json_to_record(CASE WHEN json_typeof(m.metadata)='object' THEN m.metadata END)
   AS saved(superseded text, origin json, channel text) ON true
 WHERE m.conversation_id IN ({scope})
), parted AS (
 SELECT *, count(page) OVER (PARTITION BY conv ORDER BY ts, role DESC, id) AS part,
        max(channel) OVER (PARTITION BY conv) AS place
 FROM spoken
), placed AS (
 SELECT id, conv, sid, ts, role, superseded, visit, place,
        coalesce(first_value(page) OVER (PARTITION BY conv, part ORDER BY ts, role DESC, id),
                 first_value(page) OVER (PARTITION BY conv ORDER BY page IS NULL, ts, id)) AS o
 FROM parted
), homes AS MATERIALIZED (
 SELECT DISTINCT ON (conversation_id) conversation_id, {page_host("metadata")} AS home
 FROM prospective_leads WHERE conversation_id IS NOT NULL AND {page_host("metadata")} IS NOT NULL
 ORDER BY conversation_id, created_at
), browsers AS MATERIALIZED (
 SELECT sid AS browser, {_browser("sid")} AS address
 FROM (SELECT DISTINCT sid FROM placed WHERE place='web' AND o IS NULL) unnamed
), sited AS MATERIALIZED (
 SELECT placed.*, coalesce(o->>'host', home, CASE WHEN place='web' THEN address END,
                           {_kind("place")}, {missing("ts")}) AS host
 FROM placed LEFT JOIN homes ON homes.conversation_id=placed.conv LEFT JOIN browsers ON browser=placed.sid
)"""


# The page of a lead saved without one: the nearest message of its own conversation that has a page.
LEAD_ORIGIN = f"""(SELECT said.metadata->'origin' FROM messages said
  WHERE said.conversation_id=prospective_leads.conversation_id AND said.role='user'
    AND {_known("said.metadata")} IS NOT NULL
  ORDER BY abs(extract(epoch FROM said.created_at - prospective_leads.created_at)) LIMIT 1)"""
LEAD_KIND = f"""coalesce({_kind("prospective_leads.metadata->'attribution'->>'channel'")},
  {_kind('''(SELECT max(said.metadata->>'channel') FROM messages said
  WHERE said.conversation_id=prospective_leads.conversation_id AND said.role='assistant')''')})"""
LEAD_SITE = f"""coalesce({page_host("prospective_leads.metadata")}, {LEAD_ORIGIN}->>'host',
  CASE WHEN {LEAD_KIND}='{PAGE}' THEN (SELECT {_browser("mine.session_id")} FROM conversations mine
    WHERE mine.id=prospective_leads.conversation_id) END, {LEAD_KIND}, {missing("prospective_leads.created_at")})"""


def conversations_from(start, until) -> str:
    """Condition on `conversations`: the student wrote from website :site in the period (the bound values used are
    :site, and :since / :until when that end of the period is given)."""
    period = "".join([" AND {t} >= :since" if start else "", " AND {t} < :until" if until else ""])
    spoke = period.format(t="created_at") if period else ""
    # ARRAY: worked out once for the whole list. As a plain IN the planner started again for every conversation.
    return f"""conversations.id = ANY(ARRAY(WITH {message_sites(
        "SELECT conversation_id FROM messages WHERE role='user'" + spoke)}
      SELECT DISTINCT conv FROM sited WHERE role='user' AND NOT superseded AND host=:site{period.format(t="ts")}))"""


# Newest first: the website shown on each chat of the list.
CHAT_SITES = f"""WITH {message_sites("SELECT unnest(cast(:ids AS uuid[]))")}
SELECT DISTINCT ON (conv) conv, host FROM sited WHERE role='user' AND NOT superseded
 AND (cast(:since AS timestamptz) IS NULL OR ts >= :since) AND (cast(:until AS timestamptz) IS NULL OR ts < :until)
ORDER BY conv, ts DESC"""

# The websites staff can choose in a filter: seen in visits or on leads, then the labels in use without a website.
SITES = f"""SELECT host FROM crm_events WHERE host <> 'Unknown'
 UNION SELECT {page_host("metadata")} FROM prospective_leads WHERE {page_host("metadata")} IS NOT NULL
 ORDER BY 1 LIMIT 100"""
