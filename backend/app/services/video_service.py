"""Video service — pure dense semantic vector recommendations for official SR University YouTube media.

Zero keyword matching:
All relevance and topic boundaries (including natural exclusion of bus facilities,
attendance rules, exam grading, etc.) are governed strictly by ChromaDB dense cosine distance.
"""

from __future__ import annotations
import hashlib
import json
import logging
import random
from pathlib import Path
import re

logger = logging.getLogger(__name__)

_VIDEOS_FILE = Path(__file__).resolve().parent.parent / "data" / "university_videos.json"
_CACHED_VIDEOS: list[dict] | None = None

VIDEO_SEMANTIC_COLLECTION = "university_videos_semantic"

# Strict semantic distance thresholds for pure cosine similarity (1 - cosine_similarity)
DEFAULT_MAX_SEMANTIC_DISTANCE = 0.28  # Slightly relaxed from 0.25 to improve recall
EXPLICIT_MAX_SEMANTIC_DISTANCE = 0.38  # Relaxed when user explicitly asks for video

# ---------------------------------------------------------------------------
# Single source-of-truth for explicit video intent detection.
# chat_service and card_service must import and call is_explicit_video_query()
# rather than maintaining their own keyword lists.
# ---------------------------------------------------------------------------
_EXPLICIT_VIDEO_CUES = (
    "video",
    "videos",
    "youtube",
    "yt",
    "shorts",
    "watch a video",
    "show me a video",
    "show a video",
    "video tour",
    "video walkthrough",
    "campus tour",
    "hostel tour",
    "campus walkthrough",
    "hostel walkthrough",
    "drone video",
    "see the campus",
    "see the hostel",
    "see the rooms",
    "see the lab",
    "what does the campus look like",
    "what does the hostel look like",
    "drone view",
    "visual",
    "clip",
    "shorts",
    "short",
    "show me",
    "can i see",
)

_VIDEO_TOPIC_CUES = (
    "university",
    "campus",
    "college",
    "sru",
    "hostel",
    "accommodation",
    "hostel life",
    "placement",
    "recruiter",
    "career",
    "job",
    "sports",
    "athletics",
    "club",
    "clubs",
    "startup",
    "startups",
    "srix",
    "incubator",
    "innovation",
    "cultural",
    "culture",
    "fest",
    "festival",
    "event",
    "events",
    "library",
)

_VIDEO_TOPIC_EXCLUSIONS = (
    "fee",
    "fees",
    "cost",
    "scholarship",
    "admission",
    "eligibility",
    "cutoff",
    "percentage",
    "marks",
    "attendance",
    "exam",
    "examination",
    "syllabus",
    "curriculum",
    "transport",
    "bus",
    "application",
)

_VIDEO_OFFER_REGEX = re.compile(
    r"(?:watch\s+(?:a\s+)?(?:short\s+)?video|video\s+tour|video\s+walkthrough|\(yes\s*/\s*no\))",
    re.I,
)

# Broader affirmative regex — covers natural language affirmatives
_AFFIRMATIVE_VIDEO_REGEX = re.compile(
    r"^\s*(?:"
    r"yes|yeah|yep|sure|definitely|absolutely|ok|okay|"
    r"show\s+me|yes[,\s]+please|please\s+show|why\s+not|"
    r"go\s+ahead|sounds\s+good|let'?s\s+(?:go|see|watch)|"
    r"yes\s+show|show\s+it|show\s+me\s+(?:the\s+)?video|"
    r"i\s+want\s+to\s+(?:see|watch)|"
    r"🎥\s*yes[,\s]+(?:watch|show)\s+video|watch\s+video|show\s+video"
    r")[.!?\s]*$",
    re.I,
)

# Broader negative regex — covers natural language declines
_NEGATIVE_VIDEO_REGEX = re.compile(
    r"^\s*(?:"
    r"no|nope|no[,\s]+thanks|nah|not\s+now|no\s+need|don'?t|"
    r"skip|not\s+interested|i'?m\s+(?:good|fine|ok|alright)|"
    r"pass|that'?s\s+(?:ok|okay|fine|alright)|"
    r"❌\s*no[,\s]+thanks"
    r")[.!?\s]*$",
    re.I,
)


def load_videos(force_reload: bool = False) -> list[dict]:
    """Load and cache university video metadata from JSON."""
    global _CACHED_VIDEOS
    if _CACHED_VIDEOS is not None and not force_reload:
        return _CACHED_VIDEOS

    try:
        if _VIDEOS_FILE.exists():
            with open(_VIDEOS_FILE, "r", encoding="utf-8") as f:
                _CACHED_VIDEOS = json.load(f)
                return _CACHED_VIDEOS
        else:
            logger.warning("University videos file not found: %s", _VIDEOS_FILE)
            return []
    except Exception as e:
        logger.error("Error loading university videos: %s", e)
        return []


def catalog() -> list[dict]:
    """The videos the chat may show: the official list (app/data/university_videos.json) with the admin panel's
    changes applied (Admin -> Campus media -> Videos): hidden videos left out, topics changed, added videos
    included. Never raises; without settings it is the file as it is."""
    videos = load_videos()
    try:
        from app.services import app_settings
        changes = app_settings.get("videos") or {}
    except Exception:
        return videos
    hidden = set(changes.get("hidden") or [])
    topics = changes.get("topics") or {}
    out = []
    for v in videos:
        if v.get("id") in hidden:
            continue
        out.append({**v, "category": topics[v["id"]]} if v.get("id") in topics else v)
    known = {v.get("id") for v in videos}
    for a in changes.get("added") or []:
        if a.get("id") in hidden or a.get("id") in known:
            continue
        vid = a["id"]
        short = a.get("type") == "short"
        out.append({
            "id": vid, "platform": "youtube", "type": a.get("type") or "video", "title": a.get("title") or "",
            "category": topics.get(vid) or a.get("category") or "Campus Life & Fests",
            "url": f"https://www.youtube.com/shorts/{vid}" if short else f"https://www.youtube.com/watch?v={vid}",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "channel_name": "SR University Official", "channel_url": "https://www.youtube.com/@SRUniversity/videos",
            "keywords": [k.strip().lower() for k in (a.get("keywords") or "").split(",") if k.strip()],
        })
    return out


def video_by_id(video_id: str) -> dict | None:
    """One video the chat may show (see catalog()), or None when hidden or unknown."""
    return next((v for v in catalog() if v.get("id") == video_id), None)


def _get_video_collection():
    """Retrieve ChromaDB collection for semantic video embeddings."""
    try:
        from app.db.chroma import get_chroma_client

        client = get_chroma_client()
        return client.get_or_create_collection(
            name=VIDEO_SEMANTIC_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as e:
        logger.debug("Could not connect to ChromaDB for video semantic search: %s", e)
        return None


def _compute_videos_hash(videos: list[dict]) -> str:
    """Compute a stable SHA-256 hash of the full video catalog for change detection."""
    canonical = json.dumps(videos, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


async def sync_video_vectors(embedding_provider=None) -> int:
    """Ensure all curated university videos are embedded and indexed in ChromaDB.

    Uses content-hash comparison instead of count-only check, so edits to
    video titles/keywords in the JSON file trigger a full re-sync automatically.
    """
    try:
        from app.db.chroma import run_chroma

        collection = await run_chroma(_get_video_collection)
        if not collection:
            return 0
        videos = load_videos()
        if not videos:
            return 0

        new_hash = _compute_videos_hash(videos)
        stored_hash = (await run_chroma(lambda: collection.metadata or {})).get("content_hash", "")
        count = await run_chroma(collection.count)
        if stored_hash == new_hash and count == len(videos):
            logger.info(
                "ChromaDB '%s' collection has %d video vectors. Up to date (hash match).",
                VIDEO_SEMANTIC_COLLECTION,
                count,
            )
            return count

        if not embedding_provider:
            from app.providers.factory import create_embedding_provider

            embedding_provider = create_embedding_provider()

        texts = [
            f"{v['title']}. Category: {v['category']}. Keywords: {', '.join(v.get('keywords', []))}"
            for v in videos
        ]
        embeddings = await embedding_provider.embed(texts)
        ids = [v["id"] for v in videos]
        metadatas = [
            {
                "id": v["id"],
                "platform": "youtube",
                "title": v["title"],
                "category": v["category"],
                "url": v["url"],
                "thumbnail_url": v["thumbnail_url"],
                "type": v.get("type", "video"),
                "channel_name": v.get("channel_name", "SR University Official"),
                "channel_url": v.get("channel_url", "https://www.youtube.com/@SRUniversity/videos"),
            }
            for v in videos
        ]
        await run_chroma(
            collection.upsert,
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )
        # Store the new hash in collection metadata so the next startup skips re-sync
        try:
            curr_meta = dict(await run_chroma(lambda: collection.metadata or {}))
            curr_meta["content_hash"] = new_hash
            curr_meta.pop("hnsw:space", None)
            await run_chroma(collection.modify, metadata=curr_meta)
        except Exception as meta_err:
            logger.debug("Could not persist content_hash to ChromaDB metadata: %s", meta_err)
        logger.info(
            "Synced %d video vectors into ChromaDB collection '%s'.",
            len(ids),
            VIDEO_SEMANTIC_COLLECTION,
        )
        return await run_chroma(collection.count)
    except Exception as e:
        logger.warning("Failed to sync video vectors into ChromaDB: %s", e)
        return 0


# Whole words (Dec 2026): the cues used to be matched inside other words, so "anything else?" ("yt") and "in short"
# counted as asking for videos, and "show me the fee structure" too.
_EXPLICIT_VIDEO_RX = re.compile(
    r"\b(?:videos?|youtube|yt|shorts|clips?|visuals?|drone\s+(?:videos?|view|shots?)|video\s+(?:tour|walkthrough)|"
    r"(?:campus|hostel)\s+(?:tour|walkthrough)|watch\s+(?:a\s+)?(?:video|clip)|"
    r"(?:see|show\s+me|watch)\s+(?:the\s+|a\s+|your\s+|sru'?s?\s+)?(?:campus|hostels?|rooms?|labs?|library|grounds?|"
    r"sports|fests?|events?|classrooms?|infrastructure|mess|dining)|"
    r"what\s+does\s+the\s+(?:campus|hostel|room|library)\s+look\s+like)\b", re.I)


def is_explicit_video_query(message: str) -> bool:
    """Return True if message explicitly asks to watch or see videos/tours. "I came across SRU on YouTube" says where
    the student found SRU, not that they want videos (16 Dec 2026)."""
    from app.sru_agent.intents import without_source_mention
    return bool(_EXPLICIT_VIDEO_RX.search(without_source_mention(message or "")))


def is_video_topic_query(message: str) -> bool:
    """Return whether the question is within an approved university media topic."""
    msg_lower = message.lower().strip()
    if any(cue in msg_lower for cue in _VIDEO_TOPIC_EXCLUSIONS):
        return False
    return any(cue in msg_lower for cue in _VIDEO_TOPIC_CUES)


def has_recent_video_offer(
    recent_messages: list[dict],
    lookback: int = 20,
) -> bool:
    """Return whether the recent conversation already offered or showed a video."""
    for message in reversed(recent_messages[-lookback:]):
        if message.get("role") != "assistant":
            continue
        metadata = message.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        if metadata.get("video_offer") or any(
            isinstance(card, dict) and card.get("type") == "video_recommendations"
            for card in metadata.get("cards", [])
            if isinstance(metadata.get("cards"), list)
        ):
            return True
    return False


def should_retrieve_video_matches(
    user_message: str,
    intent: str,
    recent_messages: list[dict],
    contextual_offer_allowed: bool,
) -> bool:
    """Gate expensive video retrieval to explicit requests or one contextual offer."""
    if is_explicit_video_query(user_message) and is_video_topic_query(user_message):
        return True
    return (
        intent == "UNIVERSITY"
        and contextual_offer_allowed
        and not has_recent_video_offer(recent_messages)
    )


def should_display_videos(message: str) -> bool:
    """Return True if message naturally welcomes visual video recommendations (campus, hostel, fests, placements, facilities)."""
    if is_explicit_video_query(message):
        return True

    msg = message.lower()

    # Disallow video displays on purely transactional, numerical, or regulatory queries
    disallowed_keywords = (
        "fee", "fees", "cost", "scholarship", "cutoff", "percentage", "marks", "rank",
        "eligibility", "eligible", "syllabus", "curriculum", "transport", "bus", "route",
        "instagram", "attendance", "rules", "regulations", "mistake", "wrong",
    )
    # v4.15.1: whole words only ("interview" is not "view", "rules" not inside another word)
    def _has(words) -> bool:
        return any(re.search(r"\b" + re.escape(k) + r"\b", msg) for k in words)

    if _has(disallowed_keywords):
        return False

    facility_keywords = (
        "campus", "campus life", "hostel", "hostels", "hostel rooms", "dining", "mess",
        "srix", "incubator", "sports", "grounds", "labs", "infrastructure", "infra",
        "facility", "facilities", "amenities", "tour", "walkthrough", "glimpse", "view",
        "life at sru", "fest", "events", "activities", "placement", "placements",
        "about sru", "tell me about sru", "about sr university", "why sru",
        "what is sru", "about sr", "know about sru", "what is sr university",
        "tell me about the university", "describe sru", "overview of sru",
    )
    return _has(facility_keywords)


_EVENT_FEST_KEYWORDS = (
    "fest", "fests", "bathukamma", "sparkill", "sparkrill", "ramp walk",
    "singer", "concert", "performance", "swagatam", "freshers", "celebration",
    "celebrations", "annual day", "sports day", "cultural", "navadhara",
    "lumina", "luminia", "hostel night", "diwali", "deepavali", "bonalu", "junoon", "flash mob", "convocation",
)


def is_event_or_fest_video(video: dict) -> bool:
    """Return True if video is an event, fest, or festival celebration rather than campus tour/living."""
    title = (video.get("title") or "").lower()
    keywords = [str(k).lower() for k in video.get("keywords", [])]
    if any(k in title for k in _EVENT_FEST_KEYWORDS):
        return True
    if any(any(k in kw for k in _EVENT_FEST_KEYWORDS) for kw in keywords):
        return True
    return False


def is_about_sru_or_campus_query(message: str) -> bool:
    """Return True if message asks generally about SRU, university overview, or campus life without focusing on a specific sub-topic like hostels, fests, or placements."""
    msg = message.lower().strip()

    # If the user specifically asks for hostels, dining, mess, rooms -> NOT a generic about-sru query
    if any(k in msg for k in ("hostel", "hostels", "mess", "dining", "room", "rooms", "boarding", "stay", "accommodation", "food")):
        return False

    # If the user specifically asks for fests, events, celebrations, concerts -> NOT a generic about-sru query
    if any(k in msg for k in ("fest", "fests", "event", "events", "celebration", "celebrations", "sparkrill", "sparkill", "navadhara", "bathukamma", "cultural", "ramp walk", "concert", "performance", "swagatam", "freshers", "annual day")):
        return False

    # If the user specifically asks for placements -> NOT a generic about-sru query
    if any(k in msg for k in ("placement", "placements", "package", "packages", "salary", "job", "jobs", "career", "careers", "recruiter", "recruiters", "highest package", "average package", "placed")):
        return False

    # If the user specifically asks for sports -> NOT a generic about-sru query
    if any(k in msg for k in ("sport", "sports", "cricket", "basketball", "athletics", "gym", "football", "badminton", "ground", "grounds")):
        return False

    # If the user specifically asks for startups / incubation -> NOT a generic about-sru query
    if any(k in msg for k in ("startup", "startups", "srix", "incubator", "incubation", "entrepreneur", "entrepreneurship")):
        return False

    # Check for general SRU / campus / university inquiry cues
    about_cues = (
        "about sru", "tell me about sru", "about sr university", "about sr", "what is sru",
        "what is sr university", "know about sru", "tell me about the university",
        "describe sru", "overview of sru", "why sru", "why choose sru", "how is sru",
        "life at sru", "campus life", "campus", "how is the campus", "campus tour",
        "campus walkthrough", "see the campus", "campus facilities", "infrastructure",
        "infra", "sru overview", "about this college", "about this university",
        "about college", "sru details", "sru university", "join sru", "interested in sru",
        "campus environment", "how is the university", "campus glimpse", "campus view",
        "campus look like", "look of campus", "show campus", "walkthrough", "tour the campus",
        "tell me about sru buddy", "tell me about this university",
    )
    if any(cue in msg for cue in about_cues):
        return True
    if msg in ("sru", "campus", "infra", "about", "university", "college", "sr university", "sru buddy"):
        return True
    return False


async def get_semantic_videos(
    query_embedding: list[float] | None,
    limit: int = 2,
    max_distance: float = DEFAULT_MAX_SEMANTIC_DISTANCE,
    exclude_categories: set[str] | list[str] | None = None,
    preferred_categories: set[str] | list[str] | None = None,
    exclude_events: bool = False,
    exclude_hostels: bool = False,
) -> list[dict]:
    """Run semantic retrieval through the serialized Chroma worker thread."""
    if not query_embedding:
        return []

    try:
        from app.db.chroma import run_chroma

        collection = await run_chroma(_get_video_collection)
        if not collection:
            return []
        count = await run_chroma(collection.count)
        if count == 0:
            return []
        results = await run_chroma(
            collection.query,
            query_embeddings=[query_embedding],
            n_results=min(max(limit * 8, 30), count),
            include=["metadatas", "distances"],
        )
        return _select_semantic_results(
            results, limit, max_distance, exclude_categories, preferred_categories,
            exclude_events, exclude_hostels,
        )
    except Exception as e:
        logger.debug("Semantic video retrieval error: %s", e)
        return []


def _select_semantic_results(
    results: dict,
    limit: int,
    max_distance: float,
    exclude_categories: set[str] | list[str] | None,
    preferred_categories: set[str] | list[str] | None,
    exclude_events: bool,
    exclude_hostels: bool,
) -> list[dict]:
    if not results.get("metadatas") or not results["metadatas"][0]:
        return []

    candidates = []
    seen_ids: set[str] = set()
    for meta, dist in zip(results["metadatas"][0], results["distances"][0]):
        if not isinstance(meta, dict):
            continue
        if dist is not None and dist <= max_distance:
            cat = meta.get("category", "")
            if exclude_categories and cat in exclude_categories:
                continue
            if exclude_hostels and (cat == "Hostels & Living" or "hostel" in meta.get("title", "").lower()):
                continue
            if exclude_events and is_event_or_fest_video(meta):
                continue
            vid_id = meta.get("id") or meta.get("url", "")
            if vid_id not in seen_ids:
                seen_ids.add(vid_id)
                candidates.append((dist, meta))

    if not candidates:
        return []

    candidates.sort(key=lambda x: x[0])

    if preferred_categories:
        pref = [c for c in candidates if c[1].get("category") in preferred_categories]
        if len(pref) >= limit:
            candidates = pref
        else:
            other = [c for c in candidates if c[1].get("category") not in preferred_categories]
            candidates = pref + other

    matched: list[dict] = []
    seen_categories: set[str] = set()
    for _, meta in candidates:
        cat = meta.get("category", "")
        if cat not in seen_categories:
            seen_categories.add(cat)
            matched.append(meta)
            if len(matched) == limit:
                break

    if len(matched) < limit:
        for _, meta in candidates:
            if meta not in matched:
                matched.append(meta)
                if len(matched) == limit:
                    break

    return matched[:limit]


# ---- Keyword matching (no AI call) ----------------------------------------------------------
# The semantic search above needs a Gemini embedding for every question and for every video at
# start-up. When that quota is used up there are no vectors, and an explicit "show me a video"
# used to fall back to the first two videos in the file, whatever they were about. This matcher
# works from each video's own title, category and keywords, so a relevant video is always found.
# v4.15.1: whole words only ("airport" is not "ai", "label" is not "lab", "roommate" is not "room"), and the more
# specific topic first ("hostel night" is an event, "placements for CSE" is placements).
RANKINGS_TOPIC = "Rankings & Achievements"
FOUNDER_TOPIC = "Founder & Leadership"
CAMPUS_TOPIC = "Campus Tour & Infrastructure"
_TOPIC_CATEGORIES = (
    # 15 Dec 2026: ranking questions got no video at all (no such topic, and "rank" or a year blocked videos)
    (r"\b(?:rankings?|ranked|nirf|qs\s+(?:asia|world|rank\w*)|times\s+higher(?:\s+education)?|greenmetric|"
     r"green\s*metric|impact\s+ratings?|sdgs?|(?:sru|sr\s+university|university|college|national|global|world|india)'?s?"
     r"\s+rank|rank\s+of\s+(?:sru|sr\s+university|the\s+(?:university|college)|this\s+(?:university|college))|"
     r"achievements?\s+of\s+(?:sru|sr\s+university|the\s+university)|"
     r"(?:sru|sr\s+university|university)'?s?\s+achievements?)\b", RANKINGS_TOPIC),
    (r"\b(?:founders?|founded|chairman|(?<!vice[- ])(?<!pro[- ])chancellor(?!'?s?\s+(?:merit|scholarship))|"
     r"varad(?:h)?a\s+reddy)\b", FOUNDER_TOPIC),
    (r"\b(?:fests?|festivals?|events?|cultural|sparkrill|navadhara|navdhara|swagatam|freshers?|celebrat\w*|lumina|"
     r"bathukamma|diwali|deepavali|bonalu|dussehra|mun|model\s+united\s+nations|junoon|hostel\s+night|flash\s*mob|"
     r"convocation|graduation\s+day|dance|music\s+night)\b", "Campus Life & Fests"),
    (r"\b(?:startups?|srix|innovation|incubat\w*|entrepreneur\w*|project\s+expo|yantra)\b", "Startups & Innovation"),
    (r"\b(?:placements?|placed|packages?|salary|salaries|jobs?|lpa|recruit\w*|careers?|internships?|companies|"
     r"industrial\s+visit)\b", "Placements & Careers"),
    (r"\b(?:agri\w*|farm\w*|icar|b\.?\s?sc\s+ag\w*|horticulture)\b", "School of Agriculture"),
    (r"\b(?:mba|bba|business|(?<!hotel )(?<!event )management)\b", "MBA & Business"),
    (r"\b(?:cse|computer\s+science|ai|aiml|ai\s*&\s*ml|machine\s+learning|robotics|coding|hackathons?|technology|"
     r"data\s+science|cyber\s*security)\b", "CS, AI & Technology"),
    (r"\b(?:sports?|games|athletics?|gym|cricket|football|basketball|volleyball|kabaddi)\b", "Sports & Activities"),
    (r"\b(?:international\s+students?|foreign\s+students?|students?\s+from\s+(?:other\s+countries|abroad)|nri)\b",
     "International Student Experience"),
    (r"\b(?:study\s+abroad|iep|twinning|2\s*\+\s*2|3\s*\+\s*1|abroad|foreign\s+universit\w*)\b", "International Programs"),
    # 25 Dec 2026: "what is student life like?", "how is the first year experience?": the campus tour a student gives
    (r"\b(?:student\s+life|(?:first|1st)[- ]year\s+(?:students?\s+)?(?:experiences?|life))\b", CAMPUS_TOPIC),
    (r"\b(?:reviews?|testimonials?|student\s+voices?|experiences?|parents?\s+(?:say|reviews?|opinion)|why\s+(?:sru|choose)|"
     r"worth\s+it|toppers?|gold\s+medal\w*|rank\s+holders?|academic\s+excellence|achievers?|"
     # 16 Dec 2026: "is SRU good?", "should I join SRU?" ask what students and parents think: their own words, not a
     # campus drone video
     r"(?:is|was)\s+(?:sru|sr\s+university|this\s+(?:university|college)|the\s+(?:university|college))\s+"
     r"(?:really\s+)?(?:good|worth\w*|nice|great|any\s+good|ok(?:ay)?)|"
     r"how\s+good\s+is\s+(?:sru|sr\s+university|the\s+(?:university|college))|"
     r"should\s+i\s+(?:join|choose|pick)\s+(?:sru|sr\s+university)|"
     r"(?:do|would)\s+you\s+recommend\s+(?:me\s+)?(?:to\s+join\s+)?(?:sru|sr\s+university))\b",
     "Testimonials & Reviews"),
    (r"\b(?:hostels?|mess|food|dining|rooms?|accommodation|stay(?:ing)?\s+(?:on|in)\s+campus)\b", "Hostels & Living"),
    (r"\b(?:campus|tour|infrastructure|buildings?|library|labs?|laborator\w*|classrooms?|green\s+campus|night\s+view)\b",
     CAMPUS_TOPIC),
)
_TOPIC_RX = [(re.compile(rx, re.IGNORECASE), cat) for rx, cat in _TOPIC_CATEGORIES]
# Questions that are about a fee, an application, an eligibility check or a request are not answered with videos.
_NO_VIDEO_Q = re.compile(
    r"\b(?:fees?|fess|cost|tuition|scholarships?|concessions?|discount|eligib\w*|cut-?off|seats?|apply|application|"
    r"admissions?|lateral|visa|"
    r"admission\s+process|documents?|refund|loan|callback|call\s+me|counsell?or|phone|number|marks?|percent\w*|rank|"
    r"percentile|safe(?:ty)?|security|ragging|curfew|timings?|in-?time|near|nearest|distance|reach|airport|railway|"
    r"station|bus\s+stand|located|location|address|map|route)\b|\d", re.IGNORECASE)
# Weighing one course against another: the comparison is the help, a video on one of them interrupts it (Dec 2026).
_WEIGHING_UP = re.compile(r"\b(?:compar\w*|differen(?:ce|t|ces)|versus|vs|better|confus\w*|(?:un)?decided|choose\s+between|"
                          r"which\s+(?:one|is\s+best|should\s+i))\b", re.IGNORECASE)


PLACEMENTS_TOPIC = "Placements & Careers"
TESTIMONIALS_TOPIC = "Testimonials & Reviews"
COMPUTING_TOPIC = "CS, AI & Technology"
_RANK_AND_NUMBERS = re.compile(r"\brank\w*|\d[\d,.\-–]*", re.IGNORECASE)
# In a placement question numbers and percentages are the topic ("highest package in 2025", "51 LPA", "placement
# percentage"), not the student's marks (16 Dec 2026).
_PLACEMENT_NUMBERS = re.compile(r"\bpercent\w*|\d[\d,.\-–]*\s*(?:%|lpa|lakhs?|l\b)?", re.IGNORECASE)
_STUDENT_SCORE = re.compile(r"\b(?:i|my|me)\b[^.?!]{0,30}\b(?:got|scored?|have|marks?|rank|percent\w*)\b|"
                            r"\d+\s*%\s*(?:in|marks)", re.IGNORECASE)


def no_video_question(text: str) -> bool:
    """True for a fee / application / request / location question, which is answered without videos. In a question
    about the university's rankings the word "rank" and numbers ("NIRF 2025", "801-1000") are part of the topic, not
    an EAPCET rank or marks (15 Dec 2026); in a placement question so are years, packages and percentages, unless the
    student is giving their own marks or rank (16 Dec 2026)."""
    text = text or ""
    topic = video_topic(text)
    if topic == RANKINGS_TOPIC:
        text = _RANK_AND_NUMBERS.sub(" ", text)
    elif topic == PLACEMENTS_TOPIC and not _STUDENT_SCORE.search(text):
        text = _PLACEMENT_NUMBERS.sub(" ", text)
    elif topic == COMPUTING_TOPIC and _WEIGHING_UP.search(text):
        return True
    elif topic == CAMPUS_TOPIC:
        text = re.sub(r"\b1st(?=[- ]year\b)", " ", text, flags=re.IGNORECASE)     # a year of study, not marks
    return bool(_NO_VIDEO_Q.search(text))


def video_topic(text: str) -> str | None:
    """The one video topic (catalog category) a question is about, or None (v4.15.1)."""
    for rx, cat in _TOPIC_RX:
        if rx.search(text or ""):
            return cat
    return None


def _same_category(video_category: str, wanted: str) -> bool:
    a, b = (video_category or "").lower(), (wanted or "").lower()
    return bool(a) and bool(b) and (a.startswith(b[:14]) or b.startswith(a[:14]))


def lead_video(topic: str, exclude: "set[str] | frozenset[str]" = frozenset()) -> dict | None:
    """The topic's lead video ("featured" in the catalog), or None when staff have hidden it or it is excluded."""
    return next((v for v in catalog() if v.get("featured") and _same_category(v.get("category"), topic)
                 and v.get("id") not in exclude), None)


def topic_videos(question: str, exclude: "set[str] | frozenset[str]" = frozenset(), limit: int = 2, *,
                 about_sru: bool = False) -> tuple[str | None, list[dict]]:
    """(topic, up to `limit` videos) for an informational question, only from that topic's own videos; (None, [])
    when the question is about a fee / application / request or has no clear video topic (v4.15.1).
    about_sru: a general question about the university ("why this university?", "is SRU good?"). It gets the campus
    tour (SRU, 25 Dec 2026), and beside it what a student or parent says when the question asks for an opinion."""
    if no_video_question(question):
        return None, []
    topic = video_topic(question)
    if about_sru and topic in (None, TESTIMONIALS_TOPIC):
        tour = lead_video(CAMPUS_TOPIC, exclude)
        if topic is None:
            return (CAMPUS_TOPIC, [tour]) if tour else (None, [])
        if tour:
            return topic, [tour, *topic_videos(question, exclude, limit)[1]][:limit]
    if not topic:
        return None, []
    words = [w for w in re.findall(r"[a-z0-9]{3,}", (question or "").lower()) if w not in _VIDEO_STOP and _rare(w)]
    named = lambda v: any(re.search(rf"\b{w}", (v.get("title") or "").lower() + " " +  # noqa: E731
                                    " ".join(v.get("keywords") or []).lower()) for w in words)
    # Only the topic's own videos (Dec 2026): a word shared with another topic's video title ("research", "labs",
    # "through") is not a reason to show it ("what research labs are there?" got Agriculture videos).
    vids = [v for v in get_keyword_videos(question, limit=limit + 4, exclude=exclude)
            if _same_category(v.get("category"), topic)]
    if words and any(named(v) for v in vids):
        vids = [v for v in vids if named(v)]   # "what is lumina": the LUMINA videos, not other events
    else:
        # A general question about the topic ("how are placements?"): the topic's featured video first (marked
        # "featured" in the catalog: for placements the three-year highlights, the same story as the poster), then
        # one of the others at random (16 Dec 2026).
        lead = lead_video(topic, exclude)
        if lead:
            vids = [lead] + [v for v in vids if v.get("id") != lead.get("id")]
    fresh = [v for v in vids if v.get("id") not in exclude]
    return topic, fresh[:limit]


_rng = random.Random()
_VIDEO_STOP = frozenset("a an the of in on at to for from with and or is are me my show video videos watch see "
                        "any some about sru sr university please can you i want tell give link clip "
                        # question words are never a video's name (v4.15.1: "how is the classroom" is not
                        # "How is SRU Hostel Life?")
                        "how what why when where which who whom whose there this that these those does did have has "
                        # "why choose SRU": the reason words are not a video's name either
                        "choose chose choosing pick join reasons reason should would best good "
                        "had good best nice great like know more need would could should get your their our its "
                        "was were will much many very really also just only even ever".split())


_DF_CACHE: dict = {}


def _rare(word: str) -> bool:
    """A word that appears in the titles / keywords of at most 4 videos (a name: an event, a company, a place)."""
    key = len(catalog())
    df = _DF_CACHE.get(key)
    if df is None:
        df = {}
        for video in catalog():
            text = ((video.get("title") or "") + " " + " ".join(video.get("keywords") or [])).lower()
            for w in set(re.findall(r"[a-z0-9]{3,}", text)):
                df[w] = df.get(w, 0) + 1
        _DF_CACHE.clear()
        _DF_CACHE[key] = df
    return len(word) >= 3 and word not in _VIDEO_STOP and 0 < df.get(word, 0) <= 4


# Videos about one programme: shown only when that programme (or its topic) is asked about.
_PROGRAMME_CATEGORIES = {"School of Agriculture", "MBA & Business", "CS, AI & Technology"}


def get_keyword_videos(text: str, limit: int = 2, prefer_campus: bool = False,
                       exclude: "set[str] | frozenset[str]" = frozenset()) -> list[dict]:
    """Videos whose title, category or keywords match the request. No AI call, never irrelevant:
    returns [] when nothing matches (the caller decides on a campus-tour fallback)."""
    if no_video_question(text) and not is_explicit_video_query(text or ""):
        return []          # a fee, location, safety or request question: no videos (v4.15.1)
    low = " " + re.sub(r"[^a-z0-9& ]+", " ", (text or "").lower()) + " "
    words = [w for w in low.split() if w not in _VIDEO_STOP and len(w) > 2]
    topic = video_topic(text)
    wanted = {topic} if topic else set()
    if prefer_campus and not wanted:
        wanted = {CAMPUS_TOPIC}
    events_asked = topic == "Campus Life & Fests"
    scored = []
    for order, video in enumerate(catalog()):
        category = (video.get("category") or "")
        title = (video.get("title") or "").lower()
        keywords = " ".join(k.lower() for k in (video.get("keywords") or []))
        score = 0.0
        named_hit = False
        in_topic = any(category.startswith(w[:14]) or w.startswith(category[:14]) for w in wanted)
        if in_topic:
            score += 4
        for w in words:
            in_kw = bool(re.search(rf"\b{re.escape(w)}", keywords))
            in_title = bool(re.search(rf"\b{re.escape(w)}", title))
            score += 2 * in_kw + in_title
            if (in_kw or in_title) and _rare(w):
                score += 6      # a name only a few videos have ("lumina", "junoon", "mun", "convocation"): that one
                named_hit = True
        if (prefer_campus or (wanted and not events_asked)) and not in_topic and is_event_or_fest_video(video):
            score -= 3          # a party / fest video only when events were asked about
        if "/shorts/" in (video.get("url") or ""):
            score -= 0.5          # prefer full videos over shorts when equally relevant
        if wanted and not prefer_campus and not (in_topic or named_hit):
            continue            # a clear topic was asked: only its videos (or one named in the question)
        if not topic and category in _PROGRAMME_CATEGORIES and not named_hit:
            continue            # v4.15.1: "why choose SRU" is general, not an Agriculture / MBA / CS video
        if score >= 2:
            scored.append((-score, order, video))
    scored.sort(key=lambda item: item[:2])
    # Not the same videos every time (v4.14.0): every video about as relevant as the best one (its topic, or
    # nearly as many matching words) is a candidate, and `limit` of them are picked at random. Videos already
    # shown in this conversation (`exclude`) are used only when there are not enough others.
    if scored:
        top = -scored[0][0]
        pool = [item for item in scored if -item[0] >= max(2.0, top - 2)]
        fresh = [item for item in pool if item[2].get("id") not in exclude] or pool
        rest = [item for item in pool if item not in fresh]
        picked = _rng.sample(fresh, min(limit, len(fresh)))
        # "Show me the campus" opens with the campus tour; "the campus at night" keeps the videos that show that.
        tour = next((item for item in fresh if item[2].get("featured")
                     and _same_category(item[2].get("category"), CAMPUS_TOPIC)), None) if CAMPUS_TOPIC in wanted else None
        if tour:
            picked = [tour, *(item for item in picked if item is not tour)][:limit]
        scored = picked + rest + [item for item in scored if item not in picked and item not in rest]
    seen, out = set(), []
    for _score, _order, video in scored:
        if video.get("url") in seen:
            continue
        seen.add(video.get("url"))
        out.append(video)
        if len(out) >= limit:
            break
    return out


async def get_relevant_videos(
    user_message: str = "",
    answer: str = "",
    sources: list[dict] | None = None,
    limit: int = 2,
    query_embedding: list[float] | None = None,
    is_explicit: bool = False,
) -> list[dict]:
    """Pure semantic video retrieval without any keyword matching.

    Rejection of unrelated topics (transport, attendance, fees, condonation)
    is handled naturally by dense vector distance in ChromaDB.
    """
    if _NO_VIDEO_Q.search(user_message or "") and not is_explicit_video_query(user_message or ""):
        return []          # v4.15.1: a fee, location, safety or request question gets no videos
    msg_lower = user_message.lower().strip()
    ans_lower = answer.lower()

    # Greetings / basic pleasantries
    if msg_lower in ("hi", "hello", "hey", "hola", "good morning", "good evening", "thanks", "thank you", "bye"):
        return []

    # Unverified / error fallback
    if "could not be verified" in ans_lower or "insufficient evidence" in ans_lower:
        return []

    if not is_explicit:
        is_explicit = is_explicit_video_query(user_message)

    is_visual_target = is_explicit or should_display_videos(user_message)
    max_dist = EXPLICIT_MAX_SEMANTIC_DISTANCE if is_visual_target else DEFAULT_MAX_SEMANTIC_DISTANCE

    # Check if this is an "about sru" / general campus query
    is_about_sru = is_about_sru_or_campus_query(user_message)
    is_generic_video = is_explicit and not any(
        k in msg_lower for k in (
            "hostel", "mess", "food", "dining", "room",
            "fest", "event", "celebration", "cultural",
            "placement", "package", "salary", "job",
            "sport", "startup", "srix"
        )
    )
    should_prefer_campus = is_about_sru or is_generic_video

    pref_cats = {"Campus Tour & Infrastructure"} if should_prefer_campus else None
    excl_hostels = should_prefer_campus
    excl_events = should_prefer_campus

    if query_embedding:
        vids = await get_semantic_videos(
            query_embedding,
            limit=limit,
            max_distance=max_dist,
            preferred_categories=pref_cats,
            exclude_hostels=excl_hostels,
            exclude_events=excl_events,
        )
        if not vids and is_explicit:
            matched = get_keyword_videos(user_message, limit=limit, prefer_campus=should_prefer_campus)
            if matched:
                return matched
            all_vids = catalog()
            if should_prefer_campus:
                campus_vids = [v for v in all_vids if v.get("category") == "Campus Tour & Infrastructure"]
                return campus_vids[:limit] if campus_vids else all_vids[:limit]
            return all_vids[:limit] if all_vids else []
        return vids

    # When query_embedding is not precomputed, look up using embedding provider
    if user_message:
        try:
            from app.providers.factory import create_embedding_provider

            provider = create_embedding_provider()
            embs = await provider.embed([user_message])
            if embs:
                return await get_semantic_videos(
                    embs[0],
                    limit=limit,
                    max_distance=max_dist,
                    preferred_categories=pref_cats,
                    exclude_hostels=excl_hostels,
                    exclude_events=excl_events,
                )
        except Exception:
            pass

    # No embedding available (quota used up, or deliberately not requested to save a model call):
    # match on the videos' own titles and keywords. Only when the student wants to SEE something.
    if is_visual_target:
        return get_keyword_videos(user_message, limit=limit, prefer_campus=should_prefer_campus)
    return []


_TRAILING_VIDEO_OFFER_PATTERN = re.compile(
    r"\n*(?:Would you like|Do you want|Should we|Feel free to|Let me know if you would like)[^\n?]*video[^\n?]*\??(?:\s*\([^\)]*\))?\s*$",
    re.I,
)


def strip_video_offer_prompt(answer: str) -> str:
    """Remove any trailing video offer question from answer string."""
    return _TRAILING_VIDEO_OFFER_PATTERN.sub("", answer).strip()


def sanitize_answer_video_prompts(answer: str) -> str:
    """Remove any hallucinated video tour prompts when no video is being offered."""
    disclaimer = ""
    cleaned = answer.strip()
    disclaimer_match = re.search(r"(\n*> ⚠️\s*\*May contain inaccuracies[^\n]*\*)\s*$", cleaned, re.I)
    if disclaimer_match:
        disclaimer = disclaimer_match.group(1)
        cleaned = cleaned[:disclaimer_match.start()].strip()

    cleaned = strip_video_offer_prompt(cleaned)
    if disclaimer:
        cleaned = f"{cleaned}\n{disclaimer}"
    return cleaned


def format_video_offer_prompt(answer: str, category_name: str = "this") -> str:
    """Ensure answer ends with a clean Yes/No video offer invitation using the semantically matched video category."""
    offer_question = f"Would you like to watch a short video tour of {category_name}? (Yes / No)"

    disclaimer = ""
    cleaned = answer.strip()

    # Extract trailing disclaimer if already present
    disclaimer_match = re.search(r"(\n*> ⚠️\s*\*May contain inaccuracies[^\n]*\*)\s*$", cleaned, re.I)
    if disclaimer_match:
        disclaimer = disclaimer_match.group(1)
        cleaned = cleaned[:disclaimer_match.start()].strip()

    # Strip any existing video offer so we never duplicate or retain a stale category
    cleaned = strip_video_offer_prompt(cleaned)

    # Also replace any trailing conversational follow-up question so there are never double questions
    trailing_pattern = re.compile(
        r"\n*(?:Would you like|Do you want|Should we|Feel free to|Let me know if you would like)[^\n?]+\?\s*$",
        re.I,
    )
    if trailing_pattern.search(cleaned):
        cleaned = trailing_pattern.sub("", cleaned).strip()

    result = f"{cleaned}\n\n{offer_question}"
    if disclaimer:
        result = f"{result}\n{disclaimer}"
    return result


def check_video_affirmative_or_negative(
    user_message: str,
    recent_messages: list[dict],
) -> tuple[bool, bool]:
    """Check if user_message confirms or declines a prior video offer."""
    if not recent_messages:
        return False, False

    msg = user_message.strip()

    history = recent_messages
    if history and history[-1].get("role") == "user" and history[-1].get("content") == user_message:
        history = history[:-1]

    last_assistant_msg = None
    for m in reversed(history):
        if m.get("role") == "assistant":
            last_assistant_msg = m
            break

    if not last_assistant_msg:
        if "🎥" in msg and "watch video" in msg.lower():
            return True, False
        return False, False

    assistant_content = last_assistant_msg.get("content", "") if isinstance(last_assistant_msg, dict) else ""
    raw_meta = last_assistant_msg.get("metadata") if isinstance(last_assistant_msg, dict) else {}
    metadata = raw_meta if isinstance(raw_meta, dict) else {}
    suggestions = metadata.get("suggestions") if isinstance(metadata.get("suggestions"), list) else []

    video_offered = (
        bool(_VIDEO_OFFER_REGEX.search(assistant_content))
        or any("video" in str(s).lower() for s in suggestions)
    )

    if not video_offered:
        if "🎥" in msg and "watch video" in msg.lower():
            return True, False
        return False, False

    if _AFFIRMATIVE_VIDEO_REGEX.match(msg):
        return True, False

    if _NEGATIVE_VIDEO_REGEX.match(msg):
        return False, True

    return False, False


def get_post_video_suggestions(category_name: str = "") -> list[str]:
    """Return contextual suggestion chips after video recommendation is shown."""
    return [
        "🍽️ Mess & Food Quality",
        "🕒 Hostel Timings & Rules",
        "💰 Fee Structure",
        "📋 How to Apply",
    ]


_TOPIC_TITLES = {
    "Hostels & Living": "Hostel life at SRU", "Placements & Careers": "Placements & careers at SRU",
    "School of Agriculture": "School of Agriculture", "MBA & Business": "Business school at SRU",
    "Campus Life & Fests": "Campus life & events", "Sports & Activities": "Sports at SRU",
    "Startups & Innovation": "Startups & innovation (SRiX)", "International Student Experience": "International students at SRU",
    "International Programs": "Study abroad pathways", "Testimonials & Reviews": "Students & parents on SRU",
    "CS, AI & Technology": "CSE, AI & technology at SRU", "Campus Tour & Infrastructure": "Campus tour",
    RANKINGS_TOPIC: "SRU rankings", FOUNDER_TOPIC: "SRU's founder and Chancellor",
}


def create_video_card(videos: list[dict], is_explicit: bool = False, topic: str | None = None) -> dict:
    """Format structured official YouTube video recommendation card."""
    if not topic and videos:
        topic = videos[0].get("category")
    title = next((t for k, t in _TOPIC_TITLES.items() if topic and _same_category(topic, k)), None) \
        or ("Official SR University videos" if is_explicit else "Official SRU videos")
    # Videos hidden in the admin panel are never shown, whichever search found them; topic changes apply.
    allowed = {v.get("id"): v for v in catalog()}
    videos = [allowed[v.get("id")] for v in videos if v.get("id") in allowed]

    card = {
        "type": "video_recommendations",
        "title": title,
        "channel_name": "SR University Official",
        "channel_url": "https://www.youtube.com/@SRUniversity/videos",
        "videos": videos,
    }
    if is_explicit:
        card["asked"] = True   # the student asked to see videos: the reply's first card (card_budget)
    return card
