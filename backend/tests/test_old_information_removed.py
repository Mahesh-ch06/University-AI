"""Information that newer approved data replaced is deleted, not only hidden (docs/129)."""
import re

import chromadb
import pytest

from app.config import settings
from app.services import auto_seed
from app.services.exemplar_service import is_obsolete_answer
from app.sru_agent import fact_service, knowledge

# Wording that only the replaced lines had: earlier editions of a ranking, old averages, the 2023-24 club list,
# the older SRiX figure, and the programme list from before the 2027-28 fee card.
OLD_LINES = ("ARIIA", "98th", "Rank **98**", "GreenMetric World University Rankings 2025", "UI GreenMetric 2025",
             "every year since 2021", "₹76+", "₹13.57", "6 LPA** across graduating", "average package of **6.5 LPA**",
             "Average package: 6.5 LPA", "Active Directory 2023", "20+ active Student Clubs", "37+ clubs", "superseded for 2027-28",
             "THE World University Rankings 2026**")


def _passages():
    knowledge._ensure_loaded()
    return [c["text"] for c in knowledge._chunks]


def _plain(text):
    return re.sub(r"\s+", " ", text.lower().replace("’", "'"))


@pytest.mark.parametrize("old", OLD_LINES)
def test_no_old_line_is_left_in_the_knowledge(old):
    assert [t[:90] for t in _passages() if old in t] == []
    assert [f.fact_id for f in fact_service.get_all_facts() if old in f.statement] == []


def test_no_prompt_tells_the_model_an_old_figure():
    for path in settings.PROMPTS_DIR.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        for old in ("ARIIA 2020", "₹76+", "20+ clubs", "2,900+ Patents", "every year since 2021", "real date (November 2026)"):
            assert old not in text, (path.name, old)


def test_the_faq_document_holds_no_replaced_answer():
    from scripts.parse_university_docx import parse_university_docx
    entries = parse_university_docx(settings.DATA_DIR / "SRU Agentic AI.docx")
    assert [e.question for e in entries if not knowledge.still_valid(e.chunk_text)] == []
    assert {"What is the university's NIRF ranking?", "Is parking available on campus for students and visitors?"} <= \
        {e.question for e in entries}


def test_the_newer_information_is_there():
    text = "\n".join(_passages())
    for new in ("**91st rank in NIRF", "World University Rankings 2027", "540th worldwide", "39 student clubs",
                "₹105 crore+", "Google Developers", "Breakfast: 7:30 AM"):
        assert new in text, new


@pytest.mark.asyncio
async def test_start_up_deletes_a_replaced_answer_from_a_live_index(tmp_path, monkeypatch):
    client = chromadb.PersistentClient(path=str(tmp_path))
    monkeypatch.setattr(auto_seed, "get_chroma_client", lambda: client)
    col = client.get_or_create_collection(name=auto_seed.COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    col.add(ids=["old", "current"], embeddings=[[0.1, 0.2], [0.3, 0.3]],
            documents=["Section: Placements\nQ: What is the average package?\nA: The average placement package across graduating students is 6 LPA.",
                       "Section: Rankings\nQ: What is the university's NIRF ranking?\nA: SR University is ranked 91st in the NIRF 2025 Engineering category."],
            metadatas=[{"title": "University FAQ — Placements"}, {"title": "University FAQ — Rankings"}])
    assert await auto_seed.retire_obsolete_fee_knowledge() == 1
    assert col.get()["ids"] == ["current"]
    assert await auto_seed.retire_obsolete_fee_knowledge() == 0


def test_a_saved_answer_with_an_old_figure_is_not_reused():
    assert is_obsolete_answer("SRiX supports 171+ startups with ₹76+ Cr in funding.")
    assert not is_obsolete_answer("SRiX startups raised ₹105 crore+.")
