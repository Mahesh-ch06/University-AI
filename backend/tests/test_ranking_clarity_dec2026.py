"""A national place is never shown where it reads like a world rank (docs/121).

24 Dec 2026: "World University Rankings 2027: 7th among private universities in India; 801-1000 band" was read as 7th in
the world. Every answer about a ranking now gives the global (or Asia) result and the national one on separate lines,
with the exact category and, where only SR University reports it, "as reported by SR University"."""
import json
import re
from pathlib import Path

import pytest

from app.services import card_service
from app.sru_agent import agent, fact_service, focused_answers, next_question, policy_engine, prompt, rankings, responses, wording
from tests.journeys import Chat, public_chat  # noqa: F401

BACKEND = Path(__file__).resolve().parents[1]
GLOBAL = "- **Global ranking:** 801–1000 band worldwide."
NATIONAL = "- **National category ranking:** 7th among state private universities in India, as reported by SR University."
OWNER_FORMAT = (f"According to the **Times Higher Education (THE) World University Rankings 2027**:\n\n{GLOBAL}\n{NATIONAL}")
one_loop = pytest.mark.asyncio(loop_scope="session")

MIXED = re.compile(r"(?=.*(?:801\s*[–-]\s*1000|701\s*[–-]\s*710))(?=.*(?:\b7th\b|\b19th\b|#7\b|#19\b))", re.I)
BESIDE = re.compile(r"(?:University Rankings?|\bTHE\b|\bQS\b)[^\w\n]*(?:Asia[^\w\n]*)?(?:20\d\d)?[^\w\n]{0,8}(?:ranked\s+|rank\s+)?"
                    r"(?:#\s?7\b|7th|#\s?19\b|19th)")


def clear(text: str) -> None:
    """No sentence holds both results, and no national place follows the ranking's name."""
    assert not BESIDE.search(text.replace("*", "")), text
    for line in text.replace("*", "").split("\n"):
        for sentence in re.split(r"(?<=[.!?;])\s+", line):
            assert not MIXED.search(sentence), sentence
            if re.search(r"\b(?:7th|19th)\b", sentence):
                assert "India" in sentence, sentence


def said(question: str) -> str:
    reply = focused_answers.read(question, [], source="typed")
    assert reply and reply.sources, question
    return reply.text


@pytest.mark.parametrize("question", [
    "What is the THE ranking of SRU?", "What is SR University's Times Higher Education ranking?", "What is SRU's world ranking?",
    "What is the global rank of SR University?", "SRU global ranking", "SRU rank in the world", "SRU world rank entha?",
    "THE World University Rankings 2027 SRU rank", "Tell me the worldwide ranking of SR University"])
def test_a_world_ranking_question_gets_the_owners_format(question):
    assert said(question) == OWNER_FORMAT


@pytest.mark.parametrize("question", ["What is SRU ranking?", "SRU rankings", "Tell me about SR University rankings", "Is SRU ranked?",
                                      "What are SRU's national rankings?", "SRU ki ranking kya hai?", "SRU ranking enti?",
                                      "WHAT IS THE RANKING OF SRU"])
def test_the_overview_keeps_every_ranking_and_scope_apart(question):
    text = said(question)
    clear(text)
    for name in ("### National Institutional Ranking Framework (NIRF) 2025\n", "### Times Higher Education (THE) World University Rankings 2027\n",
                 "### QS World University Rankings: Asia 2027\n"):          # headings, so the chat shows all three alike
        assert name in text
    assert GLOBAL in text and NATIONAL in text
    assert "- **National ranking, Engineering category:** 91st in India." in text
    assert "- **Asia ranking:** 701–710 band in Asia." in text
    assert "globally" not in text                       # QS Asia is not a world ranking


@pytest.mark.parametrize("question, shows, hides", [
    ("QS ranking of SRU", "701–710 band in Asia", "801"), ("What is SRU's NIRF rank?", "101–150 band in India", "801"),
    ("What is SRU's rank among private universities in India?", "19th among state private universities in India", "NIRF"),
    ("THE Asia ranking of SRU", "351–400 band in Asia", "801"), ("SRU GreenMetric rank", "16th among Indian institutions", "801"),
    ("What is SRU's subject ranking in computer science?", "21st among Indian universities", "801"),
    ("What is SRU's rank in research quality?", "6th in India, as reported by SR University", "801")])
def test_only_the_ranking_asked_about_is_given(question, shows, hides):
    text = said(question)
    clear(text)
    assert shows in text and hides not in text


@pytest.mark.parametrize("question, place, area", [
    ("Is SRU 7th in the world?", "7th", "a world rank"), ("Is SR University ranked 7th globally?", "7th", "a world rank"),
    ("SRU is 7th rank in world?", "7th", "a world rank"), ("Is SRU 19th in Asia?", "19th", "an Asia rank")])
def test_a_national_place_taken_for_a_world_rank_is_put_right_first(question, place, area):
    text = said(question)
    assert text.startswith(f"{place} is SR University’s place in a category within India, not {area}.")
    clear(text.split("\n\n", 1)[1])


@pytest.mark.parametrize("question", [
    "Why is SRU ranking low?", "Is SRU better than VIT in ranking?", "My JEE rank is 25000", "EAMCET rank for CSE", "rank card",
    "Is my rank ok for SRU?", "NIRF 2024 rank of SRU", "SRU rank in Telangana?", "cutoff rank for CSE", "Is SRU 91st in the world?",
    "What is the world record?", "position", "Which band is it?", "What is the position of the hostel?"])
def test_other_questions_about_ranks_are_not_taken_over(question):
    assert rankings.asked(question) is None


def test_every_stored_result_says_where_and_in_which_category():
    assert set(rankings.MAIN) < set(rankings.tables())
    for table in rankings.tables().values():
        fact = fact_service.get_fact(table.fact_id)
        assert table.rows and re.search(r"20\d\d", table.body) or table.key == "the_research_quality"
        for row in table.rows:
            assert re.match(r"(?:Global|Asia|National)(?: category)? ranking", row.label), row
            assert re.search(r"worldwide$" if row.label.startswith("Global") else r"Asia$" if row.label.startswith("Asia")
                             else r"India", row.value), row
            assert re.match(r"[\d–]+", row.value)[0] in fact.statement, (table.key, row)
        clear(fact.statement)
        clear(fact.metadata["short"])
    assert not rankings.tables()["the_world"].rows[0].by_sru           # THE's own page shows the band
    assert rankings.tables()["the_world"].rows[1].by_sru               # only the university reports the 7th place


def test_every_text_written_ahead_keeps_them_apart():
    from types import SimpleNamespace
    tour = json.dumps(card_service.CAMPUS_TOUR_CARD, ensure_ascii=False)
    offline = policy_engine._synthesize_guided_response(SimpleNamespace(intent_id="WHY_CHOOSE_SRU"), [], "Why SRU?", "s")
    texts = [agent._ABOUT_SRU_TEXT, agent._WHY_CHOOSE_SRU_TEXT, tour, offline]
    facts = fact_service.retrieve("SRU rankings", k=4)
    texts.append(responses.facts_reply("SRU rankings", facts, "s", ["rankings"])[0])
    for text in texts:
        clear(text)
        assert "801" in text and "as reported by SR University" in text


def test_the_handbook_and_prompts_keep_them_apart():
    files = [*(BACKEND / "data/handbook").glob("*.md"), *(BACKEND / "app/sru_agent/knowledge_base").glob("*.md"),
             BACKEND / "prompts/system.md", BACKEND / "prompts/rag.md"]
    for path in files:
        for line in path.read_text(encoding="utf-8").split("\n"):
            if re.search(r"THE|Times Higher|\bQS\b", line) and re.search(r"\b(?:7th|19th)\b", line):
                clear(line)
                assert re.search(r"as (?:reported|stated)", line), (path.name, line)
            assert not re.search(r"(?:701\W{1,4}710|QS)[^.\n]{0,60}(?:globally|worldwide)", line), (path.name, line)


# ---- the model's own wording ---------------------------------------------------------------------------------------
def test_the_model_gets_the_rule_with_the_facts():
    note = fact_service.format_facts_for_prompt(fact_service.retrieve("Why is SRU ranking low?"))
    assert "Never put a national place next to the ranking's name" in note and "as reported by SR University" in note
    assert "global/national results on separate bullets" in prompt.build_system_prompt()


@pytest.mark.parametrize("question", ["ప్రపంచంలో SRU ర్యాంక్ ఎంత?", "SRU की रैंकिंग क्या है?", "SRU ரேங்க் என்ன?"])
def test_a_rank_question_in_another_script_finds_the_ranking_facts(question):
    ids = [f.fact_id for f in fact_service.retrieve(question)]
    assert "fact.rankings.the_2027_research" in ids and "fact.rankings.nirf_engineering_2025" in ids


@pytest.mark.parametrize("text", [
    "SR University is in the Times Higher Education World University Rankings 2027: 7th among private universities in India and 801–1000 band globally.",
    "SRU ranks 7th in the THE World University Rankings 2027.",
    "In the THE World University Rankings 2027, SRU is #7 among private universities in India (801-1000 band).",
    "According to Times Higher Education, SRU is ranked seventh."])
def test_a_misleading_sentence_of_the_model_is_replaced(text):
    out = rankings.separate(f"Good question. {text} It also has 39 student clubs.")
    assert out.startswith("Good question.") and out.endswith("It also has 39 student clubs.")
    assert OWNER_FORMAT in out
    clear(out)


def test_misleading_bullets_become_two_sentences():
    out = rankings.separate("- **THE World University Rankings 2027:** 7th among private universities in India; 801-1000 band\n"
                            "- **QS Asia 2027:** 19th among State Private Universities in India (701–710 band)\n- **NIRF 2025:** 91st in Engineering")
    rows = out.split("\n")
    assert len(rows) == 3 and rows[2] == "- **NIRF 2025:** 91st in India in Engineering"
    assert "Global ranking: 801–1000 band worldwide. National category ranking: 7th" in rows[0]
    assert "Asia ranking: 701–710 band in Asia. National category ranking: 19th" in rows[1]


@pytest.mark.parametrize("text", [
    OWNER_FORMAT,
    "SRU reports that it is 7th among state private universities in India in that ranking. Worldwide it is in the 801–1000 band.",
    "The 7th semester has a project.", "The THE World University Rankings 2027 put SRU in the 801–1000 band worldwide.",
    "SRU ranks 7th in India for Decent Work and Economic Growth (SDG 8).",
    "| Ranking | Result |\n|---|---|\n| THE 2027 | 801–1000 band; 7th among private universities in India |",
    "THE ranks SRU 7th and 95% of students were placed."])
def test_clear_sentences_tables_and_other_figures_stay(text):
    assert rankings.separate(text) == text


# ---- sentences the real model wrote on 24 Dec 2026 ----------------------------------------------------------------
def test_an_asia_band_is_not_labelled_global():
    out = rankings.separate("According to the QS World University Rankings: Asia 2027:\n- **Global ranking:** 701–710 band in Asia.\n"
                            "- **National category ranking:** 19th among State Private Universities in India, as reported by SR University.")
    assert "- **Asia ranking:** 701–710 band in Asia." in out and "Global" not in out


def test_a_place_only_sru_states_says_so():
    poster = rankings.separate("That 7th rank on the poster refers to SR University's position as 7th among state private universities in "
                               "India, according to the Times Higher Education World University Rankings 2027.")
    assert poster.endswith("SR University reports that place within India.")
    rows = rankings.separate("According to the UI GreenMetric World University Rankings 2026:\n- **Global ranking:** 540th worldwide.\n"
                             "- **National category ranking:** 16th among Indian institutions.").split("\n")
    assert rows[2] == "- **National category ranking:** 16th among Indian institutions, as reported by SR University."


@pytest.mark.parametrize("said", [
    "SR University reports these results in the **UI GreenMetric World University Rankings 2026**:\n\n- **Global ranking:** 540th "
    "worldwide.\n- **National ranking:** 16th among Indian institutions.",
    "No, that 7th rank is national rather than global, placing SR University 7th among state private universities in India, as reported "
    "by SR University. Its global ranking sits in the 801–1000 band worldwide.",
    "Responsible Consumption and Production (SDG 12): 76th worldwide and 2nd in India, as reported by SR University."])
def test_a_place_already_credited_stays(said):
    assert rankings.separate(said) == said


def test_every_ranking_keeps_its_two_results_apart():
    subject = rankings.separate("According to the THE World University Rankings by Subject 2026, for Computer Science, SR University is placed "
                                "in the 601–800 band worldwide and 21st among Indian universities as reported by SR University.")
    assert "- **Global ranking, Computer Science:** 601–800 band worldwide." in subject
    assert "- **National ranking, Computer Science:** 21st among Indian universities." in subject and "Engineering" not in subject
    green = rankings.separate("SRU is 540th worldwide and 16th among Indian institutions in UI GreenMetric 2026.")
    assert "- **Global ranking:** 540th worldwide.\n- **National ranking:** 16th among Indian institutions." in green


@pytest.mark.parametrize("message, key, place", [
    ("ప్రపంచంలో SRU ర్యాంక్ ఎంత?", "the_world", False), ("SRU ప్రపంచంలో 7వ ర్యాంకా?", "the_world", True),
    ("SRU కి NIRF ర్యాంక్ ఎంత?", "nirf", False), ("SRU ర్యాంకింగ్స్ గురించి చెప్పండి", "nirf the_world qs_asia", False),
    ("SRU की रैंकिंग क्या है?", "nirf the_world qs_asia", False), ("क्या SRU दुनिया में सातवें नंबर पर है?", "the_world", True),
    ("SRU ki world lo enno rank?", "the_world", False), ("Kya SRU duniya mein 7th hai?", "the_world", True)])
def test_telugu_and_hindi_questions_get_the_same_answer(message, key, place):
    text, chosen = rankings.answer(message)
    assert [t.key for t in chosen] == key.split()
    assert text.startswith("7th is SR University’s place in a category within India") is place
    clear(text)


@pytest.mark.parametrize("message", ["मेरी JEE रैंक 25000 है", "VIT की रैंकिंग क्या है?", "నా EAPCET ర్యాంక్ 20000", "SRU ర్యాంక్ ఎందుకు తక్కువ?"])
def test_other_telugu_and_hindi_questions_go_to_the_model(message):
    assert rankings.answer(message) is None


def test_enno_is_telugu():
    from app.sru_agent import language
    assert language.detect("SRU ki world lo enno rank?") == language.detect("enno courses unnayi?") == language.TELUGU
    assert language.detect("SRU yude rank ethra?") == "ml"


def test_a_word_written_twice_in_a_translation_is_refused():
    from app.sru_agent.lingo import localize
    said = "**National Institutional Ranking Framework (NIRF) 2025**: 91st in India."
    assert "twice" in localize.why_invalid(said, "**National Institutional Institutional Ranking Framework (NIRF) 2025** lo: India lo 91st.", "Latn")
    assert localize.why_invalid(said, "**National Institutional Ranking Framework (NIRF) 2025** prakaram: India lo 91st.", "Latn") is None


def _facts() -> list[str]:
    return [fact_service.format_facts_for_prompt([f for f in fact_service.get_all_facts() if "rankings" in f.fact_id])]


def test_a_rank_of_another_university_needs_a_source():
    said = ("According to the NIRF 2025 rankings:\n- **Engineering Category:** SR University is ranked 91st in India, whereas VIT (Vellore "
            "Institute of Technology) is ranked 11th in India.\n- **University Category:** SR University falls in the 101–150 rank band in "
            "India, while VIT is ranked 10th in India.\n\nWhile VIT is older, SR University has NBA Tier-I accreditation for five branches.")
    out, names = rankings.only_known(said, "Is SRU better than VIT in ranking?", _facts())
    assert names == ["VIT"] and "11th" not in out and "10th" not in out
    assert "- **Engineering Category:** SR University is ranked 91st in India.\n" in out
    assert "While VIT is older, SR University has NBA Tier-I accreditation for five branches." in out
    assert out.endswith("I have verified ranking figures only for SR University, so please check VIT on the ranking’s own website.")
    assert rankings.only_known(said, "Is SRU better than VIT in ranking?", ["VIT is ranked 11th in India and 10th in India (NIRF 2025)"]) == (said, [])


@pytest.mark.parametrize("message, said", [
    ("What JEE rank is needed?", "EAPCET ranks 1–10,000 get a scholarship and a JEE Main rank 1000 gets 100%."),
    ("SRU rankings", "SR University is ranked 91st in India in Engineering and is in the 101–150 band in the University category."),
    ("SRU rankings", OWNER_FORMAT), ("Is VIT better?", "I can speak for SR University, and VIT publishes its own results."),
    ("Which fest is in the 7th semester?", "Sparkrill is on 26th January and Vaagdevi College joins on the 27th.")])
def test_other_figures_are_not_taken_for_a_rank_of_another_university(message, said):
    assert rankings.only_known(said, message, _facts()) == (said, [])


def test_a_sentence_with_more_figures_still_keeps_the_two_scopes_apart():
    out = rankings.separate("According to the THE Sustainability Impact Ratings 2026, it is placed in the 401–600 band globally and 24th among "
                            "Indian institutions, with a rank of 2nd in India for Responsible Consumption and Production (SDG 12).")
    assert "401–600 band globally. Within India, it is 24th among Indian institutions, with a rank of 2nd in India for" in out


def test_who_gave_the_rank_is_answered_and_a_band_is_not_said_twice():
    who = "That 7th rank was reported by SR University, based on the Times Higher Education (THE) World University Rankings 2027."
    assert rankings.separate(who) == who
    twice = rankings.separate("It is SRU's 7th place in the THE World University Rankings 2027, with the 801–1000 band worldwide. Globally, it "
                              "is placed in the 801–1000 band worldwide.")
    assert twice == OWNER_FORMAT


def test_who_gave_the_rank_does_not_credit_the_ranking_body_with_the_place_in_india():
    said = "That rank was published by Times Higher Education (THE) in their World University Rankings 2027."
    out = rankings.who_states(said, "Who gave that rank?", OWNER_FORMAT)
    assert out == ("The ranking is the **Times Higher Education (THE) World University Rankings 2027**. The place within India, 7th among state "
                   "private universities in India, is SR University’s own statement, based on that ranking.")
    assert rankings.separate(out) == out
    assert rankings.who_states(said, "Who gave that rank?", "SR University is 91st in India in Engineering (NIRF 2025).") == said
    assert rankings.who_states(said, "Tell me the rank", OWNER_FORMAT) == said
    before = "SR University holds the 7th national category rank among state private universities in India, as reported by SR University."
    for other in ("The Times Higher Education organisation published that rank.", "Times Higher Education (THE), a UK magazine, gave it."):
        assert rankings.who_states(other, "Who gave that rank?", before) == out


def test_a_missing_figure_of_another_university_is_one_line_without_a_call():
    from app.sru_agent import counsellor_updates
    said = ("According to the **NIRF 2025 Rankings**:\n- **SR University:** Ranked 91st in the Engineering category and in the 101–150 band in "
            "the University category.\n- **VIT:** We don't have a confirmed update from SR University on VIT's specific NIRF figures.\n\n"
            "VIT's THE position is not listed in the facts.")
    out, names = rankings.only_known(said, "Is SRU better than VIT in ranking?", _facts())
    line = "I have verified ranking figures only for SR University, so please check VIT on the ranking’s own website."
    assert names == ["VIT"] and out.endswith(f"- **VIT:** {line}") and out.count(line) == 1
    assert not counsellor_updates.needs_update(counsellor_updates.polish(out, "Is SRU better than VIT in ranking?"))
    assert "Ranked 91st in India in the Engineering category and in the 101–150 band" in rankings.separate(out)


@pytest.mark.parametrize("said, shown", [
    ("NIRF 2025 (91st in Engineering) looks at research.", "NIRF 2025 (91st in India in Engineering) looks at research."),
    ("Rankings such as NIRF 2025 (91st in Engineering) or THE show its standing across national and global measures.",
     "Rankings such as NIRF 2025 (91st in India in Engineering) or THE show its standing across national and global measures."),
    ("According to the National Institutional Ranking Framework (NIRF) 2024, it secured the 98th rank in the Engineering category.",
     "According to the National Institutional Ranking Framework (NIRF) 2024, it secured the 98th rank in India in the Engineering category."),
    ("It is ranked 91st in India in the Engineering category by NIRF 2025, and placed in the 801–1000 band worldwide by THE.",
     "It is ranked 91st in India in the Engineering category by NIRF 2025. It is placed in the 801–1000 band worldwide by THE."),
    ("**91st** for engineering in NIRF 2025.", "**91st** in India for engineering in NIRF 2025."),
    ("In India it is 91st in Engineering (NIRF 2025).", "In India it is 91st in Engineering (NIRF 2025)."),
    ("Globally, it occupies the 801–1000 band in THE and the 701–710 band in the QS World University Rankings: Asia 2027.",
     "Globally, it occupies the 801–1000 band in THE and, within Asia, the 701–710 band in the QS World University Rankings: Asia 2027."),
    ("It is in the 801–1000 band worldwide and the 701–710 band in Asia.",
     "It is in the 801–1000 band worldwide and the 701–710 band in Asia."),
    ("Meera was 4th in Engineering Drawing.", "Meera was 4th in Engineering Drawing."),
    ("- **National ranking (NIRF 2025):** 91st in Engineering.", "- **National ranking (NIRF 2025):** 91st in Engineering.")])
def test_the_nirf_place_always_says_india(said, shown):
    assert rankings.separate(said) == shown


def test_only_is_not_moved_over_to_nba():
    from app.sru_agent import postprocess
    assert postprocess.accreditation_wording("including being the only private university in Telangana with NBA Tier-I accreditation.") \
        == "including being a private university in Telangana with NBA Tier-I accreditation."
    own = "SR University describes itself as India’s youngest and only private university in Telangana to achieve national and global ranks."
    assert postprocess.accreditation_wording(own) == own


def test_no_answer_starts_with_however():
    from app.sru_agent import counsellor_updates
    said = "SR University does not have an official state-level rank for Telangana listed in its records. However, it is 91st in India in Engineering."
    assert counsellor_updates.polish(said, "SRU rank in Telangana?", single=True) == "It is 91st in India in Engineering."
    named = "I don’t have a rank for SR University within Telangana. It is 91st in India in Engineering (NIRF 2025)."
    assert counsellor_updates.polish(named, "SRU rank in Telangana?", single=True) == named


def test_roman_telugu_has_no_marks_on_its_letters():
    from app.sru_agent.lingo import localize
    assert localize._plain("India lo unnā state, Café", "Café", "Latn") == "India lo unna state, Café"
    assert localize._plain("India lo unnā", "", "Telu") == "India lo unnā"


def test_the_rule_names_who_states_the_place_and_no_state_rank():
    assert "asked who gave it, say that" in fact_service.RANKINGS_RULE and "a rank within a state" in fact_service.RANKINGS_RULE
    assert "no rank of another university" in fact_service.RANKINGS_RULE


# ---- in the chat ---------------------------------------------------------------------------------------------------
@one_loop
async def test_the_chat_shows_the_expected_answer(public_chat):
    chat = Chat()
    await chat.give(name="Asha")
    shown = await chat.say("What is SRU's world ranking?")
    assert shown.text == (OWNER_FORMAT + "\n\nWhat matters most to you when choosing a university: placements, academic quality, "
                                         "research opportunities, or campus life?"), shown.text
    assert shown.chips == ["Placements at SRU", "Research & innovation", "Campus life"] and shown.streamed == shown.text


def test_the_closing_question_is_the_same_in_every_language():
    lines = wording.book(next_question.BOOK)["lines"]["matters"]
    assert lines["en"].startswith("What matters most to you when choosing a university: placements, academic quality,")
    assert all(text.count(",") >= 2 for text in lines.values())


def test_the_approved_why_sru_answers_are_untouched():
    import hashlib
    drafts = (BACKEND / "app/sru_agent/knowledge_base/why_sru_drafts.json").read_bytes()
    assert hashlib.sha256(drafts).hexdigest() == "062711b07033f105f1471b5da9b52812090393301224d089eebc13798f33917f"
