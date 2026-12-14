"""Fixes from the 14 Dec 2026 student chats (besides the programme count and the language script check, which have
their own files): rankings summed up as "top national and global rankings", the student behind the highest package
not named although the handbook names them, and "sru lo join avvala vadda" read as English."""
from app.sru_agent import fact_service
from app.sru_agent.lingo.detect import detect


# ---- "how many ranking do sru have" -> "SR University holds top national and global rankings, ..." -----------------
def test_ranking_facts_carry_the_no_summing_up_rule():
    facts = fact_service.retrieve("how many ranking do sru have", k=6)
    assert any(f.category.value == "rankings" for f in facts)
    note = fact_service.format_facts_for_prompt(facts)
    assert note.endswith(fact_service.RANKINGS_RULE)
    assert "top national and global" in fact_service.RANKINGS_RULE and "attributed" in fact_service.RANKINGS_RULE


def test_other_facts_do_not_get_the_rankings_rule():
    facts = fact_service.retrieve("hostel facilities", k=6)
    assert not any(f.category.value == "rankings" for f in facts)
    assert "RANKINGS:" not in fact_service.format_facts_for_prompt(facts)


# ---- "who is the student scored highest package" ------------------------------------------------------------------
def test_the_highest_package_fact_names_the_students_from_the_handbook():
    facts = fact_service.retrieve("who is the student scored highest package", k=6)
    placement = next(f for f in facts if f.fact_id == "fact.placements.packages_and_averages")
    for name, company in (("B. Shiva Krishna", "Microsoft"), ("Kencha Bhavana", "Amazon"),
                          ("Mohammed Akramuddin", "ServiceNow")):
        assert name in placement.statement
        assert {"name": name, "company": company}.items() <= next(
            s for s in placement.metadata["superstars"] if s["company"] == company).items()
    assert "offers, not students placed" in placement.statement          # rule 22 wording kept


# ---- Roman Telugu read as English ----------------------------------------------------------------------------------
def test_join_question_in_roman_telugu_is_telugu():
    assert detect("sru lo join avvala vadda").language == "te"
    for english in ("will u recommend me to join sru", "should i join sru or not"):
        assert detect(english).language == "en"
