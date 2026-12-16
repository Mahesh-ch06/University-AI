"""Script to ingest SR University Student Handbook markdown documents into ChromaDB & PostgreSQL.

A refresh replaces each handbook document by its source identity (file) and version (content hash): the new
version is indexed and verified before the old one is retired, so a failure part-way (embedding quota) leaves the
previous knowledge searchable, and a retry does not duplicate anything. Nothing is removed because of words in its
text: other uploads are never touched. See refresh_handbook().
"""

import asyncio
import hashlib
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add backend directory to sys.path
_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import select
from app.config import settings
from app.db.session import async_session_factory
from app.models.document import Document, DocumentVersion
from app.providers.factory import create_embedding_provider
from app.services.ingestion_service import IngestionService
from app.services.rag_service import COLLECTION_NAME

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")
logger = logging.getLogger(__name__)

HANDBOOK_DOCS = [
    {
        "file": "01_campus_life_and_facilities.md",
        "title": "SRU Student Handbook — Campus Life, Facilities & Contacts",
        "document_type": "handbook",
        "department": "Student Affairs",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "02_academic_regulations_and_examinations.md",
        "title": "SRU Student Handbook — Academic Regulations & Examinations",
        "document_type": "regulation",
        "department": "Academic Affairs",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "03_phd_and_research_regulations.md",
        "title": "SRU Student Handbook — Ph.D. Regulations & Research",
        "document_type": "regulation",
        "department": "Research & Development",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "04_hostels_rules_and_discipline_code.md",
        "title": "SRU Student Handbook — Hostel Rules & Discipline Code",
        "document_type": "regulation",
        "department": "Student Welfare",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "05_career_and_placement_policy.md",
        "title": "SRU Student Handbook — Placement & Career Policy",
        "document_type": "policy",
        "department": "Centre for Student Services and Placements",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "06_curricula_and_course_structures.md",
        "title": "SRU Student Handbook — Curricula & Course Structures",
        "document_type": "curriculum",
        "department": "Academic Affairs",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "07_attendance_and_detention_policy.md",
        "title": "SRU Student Handbook — Attendance Regulations & Condonation",
        "document_type": "policy",
        "department": "Academic Affairs",
        "effective_date": datetime(2023, 8, 1, tzinfo=timezone.utc),
    },
    {
        "file": "08_admissions_fees_scholarships_and_eligibility.md",
        "title": "SRU Student Handbook — Admissions, Fees, Scholarships & Eligibility",
        "document_type": "admissions_policy",
        "department": "Admissions & Financial Aid",
        "effective_date": datetime(2026, 6, 1, tzinfo=timezone.utc),
    },
    {
        "file": "09_verified_sru_facts.md",
        "title": "SRU Verified Knowledge Registry — Official Facts & Standards",
        "document_type": "registry",
        "department": "Admissions & University Administration",
        "effective_date": datetime(2026, 10, 30, tzinfo=timezone.utc),
    },
    {
        "file": "10_admissions_presentation_oct2026.md",
        "title": "SRU Admissions Presentation Facts (30 Oct 2026)",
        "document_type": "admissions_deck",
        "department": "Admissions & Marketing",
        "effective_date": datetime(2026, 10, 30, tzinfo=timezone.utc),
    },
    {
        "file": "11_official_website_facts_nov2026.md",
        "title": "SRU Official Website Facts (checked 17 Nov 2026)",
        "document_type": "registry",
        "department": "Admissions & University Administration",
        "effective_date": datetime(2026, 11, 17, tzinfo=timezone.utc),
    },
    {
        "file": "12_strengths_faculty_and_visits_nov2026.md",
        "title": "SRU Strengths, Faculty and Campus Visits (checked 17 Nov 2026)",
        "document_type": "registry",
        "department": "Admissions & University Administration",
        "effective_date": datetime(2026, 11, 17, tzinfo=timezone.utc),
    },
    {
        "file": "13_laboratories_and_research_centers.md",
        "title": "SRU Student Handbook — Laboratories & Research Centers",
        "document_type": "handbook",
        "department": "Research & Development",
        "effective_date": datetime(2026, 11, 20, tzinfo=timezone.utc),
    },
    {
        "file": "14_university_overview_and_institutional_profile.md",
        "title": "SRU University Overview & Institutional Profile",
        "document_type": "registry",
        "department": "Admissions & University Administration",
        "effective_date": datetime(2026, 11, 20, tzinfo=timezone.utc),
    },
    {
        "file": "15_events_clubs_and_student_life_nov2026.md",
        "title": "SRU Events, Clubs & Student Life (Nov 2026)",
        "document_type": "handbook",
        "department": "Student Affairs",
        "effective_date": datetime(2026, 11, 20, tzinfo=timezone.utc),
    },
    {
        "file": "16_university_library_profile_2025_26.md",
        "title": "SRU University Library Profile 2025-26",
        "document_type": "handbook",
        "department": "University Library",
        "effective_date": datetime(2025, 4, 1, tzinfo=timezone.utc),
    },
    {
        "file": "17_international_engineering_programme_iep_2026.md",
        "title": "SRU International Engineering Programme (IEP) 2026",
        "document_type": "brochure",
        "department": "Admissions & International Affairs",
        "effective_date": datetime(2026, 12, 12, tzinfo=timezone.utc),
    },
    {
        "file": "18_education_loans_pm_vidyalaxmi.md",
        "title": "Education Loans and Financial Assistance (PM-Vidyalaxmi, Banks, Government Schemes)",
        "document_type": "policy",
        "department": "Admissions & Finance",
        "effective_date": datetime(2026, 12, 12, tzinfo=timezone.utc),
    },
    {
        "file": "19_clubs_and_fests_details_dec2026.md",
        "title": "SR University Clubs and Fests in Detail (technical clubs, coding communities, events)",
        "document_type": "handbook",
        "department": "Student Affairs",
        "effective_date": datetime(2026, 12, 14, tzinfo=timezone.utc),
    },
    {
        "file": "20_rankings_achievements_and_founder_2025_26.md",
        "title": "SR University Rankings, Achievements and Founder 2025-26 (NIRF, QS, THE, SDG impact, GreenMetric)",
        "document_type": "handbook",
        "department": "Office of the Registrar",
        "effective_date": datetime(2026, 12, 15, tzinfo=timezone.utc),
    },
]


class HandbookRefreshError(RuntimeError):
    """Some handbook files could not be re-indexed; their previous version is still in the index."""


def file_version(content: bytes) -> str:
    """The version of a handbook file: its content hash (a changed file is a new version)."""
    return hashlib.sha256(content).hexdigest()[:16]


def _chunk_ids(collection, where: dict) -> list[str]:
    try:
        return list((collection.get(where=where) or {}).get("ids") or [])
    except Exception as err:  # an unknown metadata key in an old index
        logger.warning("  Chroma lookup %s failed: %s", where, err)
        return []


def _old_handbook_chunk_ids(collection, spec: dict, keep_document_id: str, old_document_ids: set[str]) -> list[str]:
    """Every chunk of this handbook source except the new version's: found by source identity only (the file's
    source metadata, the old document rows' ids, or the handbook title stamped on legacy chunks), never by words in
    the text, so an unrelated upload that mentions "2025-26" is never touched."""
    ids: set[str] = set()
    for where in ({"source_file": spec["file"]}, {"title": spec["title"][:100]}):
        ids.update(_chunk_ids(collection, where))
    for doc_id in old_document_ids:
        ids.update(_chunk_ids(collection, {"document_id": doc_id}))
    keep = set(_chunk_ids(collection, {"document_id": keep_document_id}))
    return sorted(ids - keep)


def _verify_new_version(collection, document_id: str, expected_chunks: int, version: str) -> None:
    """The replacement must be complete and searchable before the old version is retired."""
    got = (collection.get(where={"document_id": document_id}, include=["embeddings", "metadatas"]) or {})
    ids = got.get("ids") or []
    if expected_chunks <= 0 or len(ids) != expected_chunks:
        raise HandbookRefreshError(f"new version has {len(ids)} chunks in the index, expected {expected_chunks}")
    if any((m or {}).get("source_version") != version for m in got.get("metadatas") or []):
        raise HandbookRefreshError("new chunks carry the wrong source version")
    embeddings = got.get("embeddings")
    probe = embeddings[0] if embeddings is not None and len(embeddings) else None
    if probe is None:
        raise HandbookRefreshError("new chunks have no embeddings")
    hits = collection.query(query_embeddings=[list(probe)], n_results=1, where={"document_id": document_id})
    if not (hits.get("ids") or [[]])[0]:
        raise HandbookRefreshError("new version is not searchable")


async def _active_documents(db, title: str) -> list[tuple[Document, DocumentVersion | None]]:
    docs = (await db.execute(select(Document).where(Document.title == title, Document.status == "active")))
    out = []
    for doc in docs.scalars().all():
        ver = (await db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                                .order_by(DocumentVersion.version.desc()))).scalars().first()
        out.append((doc, ver))
    return out


async def _retire(db, collection, spec: dict, keep_document_id: str, old_docs: list) -> int:
    from app.db.chroma import run_chroma
    old_ids = {str(d.id) for d, _ in old_docs if str(d.id) != keep_document_id}
    stale = await run_chroma(_old_handbook_chunk_ids, collection, spec, keep_document_id, old_ids)
    if stale:
        await run_chroma(collection.delete, ids=stale)
    for doc, ver in old_docs:
        if str(doc.id) == keep_document_id:
            continue
        doc.status = "inactive"  # kept for the record, like other retired documents; no longer in the index
        if ver is not None:
            ver.active = False
    await db.commit()
    return len(stale)


async def refresh_handbook(db, collection, ingestion_service: IngestionService, handbook_dir: Path,
                           docs: list[dict] = HANDBOOK_DOCS, pause_seconds: float = 0.0) -> dict:
    """Replace each handbook document whose file changed, one file at a time.

    For each file: (1) skip it when the active document already holds this exact version and all its chunks are in
    the index (a retry never duplicates); (2) otherwise index the new version beside the old one; (3) verify the
    new chunks are complete and searchable; (4) only then retire the old version's chunks and mark its document
    inactive. If indexing a file fails (embedding quota, network), the new partial version is removed, the old
    version stays searchable, the remaining files are still tried, and HandbookRefreshError is raised at the end so
    the caller does not record the refresh as done.
    """
    summary = {"replaced": [], "unchanged": [], "failed": [], "retired_chunks": 0}
    for spec in docs:
        path = handbook_dir / spec["file"]
        if not path.exists():
            logger.warning("File not found: %s; skipping", path)
            continue
        content = path.read_bytes()
        version = file_version(content)
        old_docs = await _active_documents(db, spec["title"])
        current = None  # the active document already holding this exact version, fully indexed
        for d, v in old_docs:
            if v is None or not v.chunk_count:
                continue
            from app.db.chroma import run_chroma
            ids = await run_chroma(_chunk_ids, collection, {"document_id": str(d.id)})
            if len(ids) == v.chunk_count and hashlib.sha256(content).hexdigest() == v.checksum:
                current = d
                break
        if current is not None:
            summary["retired_chunks"] += await _retire(db, collection, spec, str(current.id), old_docs)
            summary["unchanged"].append(spec["file"])
            continue

        logger.info("Indexing new version of %s (%s)", spec["file"], version)
        old_doc_ids = [str(d.id) for d, _ in old_docs]  # read now: a rollback expires the loaded rows
        new_doc_id = None
        try:
            doc = await ingestion_service.ingest_document(
                db=db, file_bytes=content, filename=spec["file"], title=spec["title"],
                document_type=spec["document_type"], department=spec["department"],
                effective_date=spec["effective_date"],
                extra_metadata={"source_kind": "handbook", "source_file": spec["file"], "source_version": version},
            )
            new_doc_id = str(doc.id)
            ver = (await db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id))).scalars().first()
            from app.db.chroma import run_chroma
            await run_chroma(_verify_new_version, collection, new_doc_id, int(ver.chunk_count or 0), version)
            await db.commit()  # the new version is now the active one
        except Exception as err:
            logger.error("  Could not index %s; its previous version stays in the index: %s", spec["file"], err)
            await db.rollback()
            def _cleanup_leftovers():
                leftovers = set(_chunk_ids(collection, {"source_version": version}))
                if new_doc_id:
                    leftovers.update(_chunk_ids(collection, {"document_id": new_doc_id}))
                keep = {cid for doc_id in old_doc_ids for cid in _chunk_ids(collection, {"document_id": doc_id})}
                leftovers -= keep
                if leftovers:
                    collection.delete(ids=sorted(leftovers))
            from app.db.chroma import run_chroma
            await run_chroma(_cleanup_leftovers)
            summary["failed"].append(spec["file"])
            continue

        summary["retired_chunks"] += await _retire(db, collection, spec, new_doc_id, old_docs)
        summary["replaced"].append(spec["file"])
        logger.info("  [OK] %s is now document_id=%s", spec["file"], new_doc_id)
        if pause_seconds:
            await asyncio.sleep(pause_seconds)

    if summary["failed"]:
        raise HandbookRefreshError(f"handbook files not re-indexed (old version kept): {', '.join(summary['failed'])}")
    return summary


async def ingest_handbook():
    import chromadb

    handbook_dir = settings.DATA_DIR / "handbook"
    if not handbook_dir.exists():
        logger.error("Handbook directory not found: %s", handbook_dir)
        return

    embedding_provider = create_embedding_provider()
    ingestion_service = IngestionService(embedding_provider)

    from app.db.chroma import get_chroma_client, run_chroma
    chroma_client = get_chroma_client()
    collection = await run_chroma(
        chroma_client.get_or_create_collection,
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    failure = None
    try:
        async with async_session_factory() as db:
            summary = await refresh_handbook(db, collection, ingestion_service, handbook_dir, pause_seconds=5.0)
        logger.info("Handbook refresh: %d replaced, %d unchanged, %d old chunks retired",
                    len(summary["replaced"]), len(summary["unchanged"]), summary["retired_chunks"])
    except HandbookRefreshError as err:
        failure = err  # files that were replaced stay replaced; the rest keep their old version
    finally:
        await embedding_provider.close()

    await _bump_index_version()
    if failure is not None:
        raise failure
    logger.info("Successfully ingested all SRU Student Handbook sections!")


async def _bump_index_version() -> None:
    """Invalidate cached answers (cache keys include index_version), as the admin upload path does."""
    try:
        import redis.asyncio as aioredis
        from app.services.cache_service import bump_index_version

        redis_client = aioredis.from_url(settings.REDIS_URL)
        try:
            await bump_index_version(redis_client)
        finally:
            await redis_client.aclose()
        logger.info("index_version bumped in Redis; cached answers invalidated.")
    except Exception as exc:
        logger.warning("Could not bump index_version in Redis (restart Redis or bump manually): %s", exc)


if __name__ == "__main__":
    asyncio.run(ingest_handbook())
