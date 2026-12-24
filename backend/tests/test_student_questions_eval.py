"""The 500-question run and the keyless index rebuild (evals/student_questions.py, scripts/rebuild_handbook_index.py).
Offline: no model, no key."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))


@pytest.fixture(scope="module")
def runner():
    import student_questions
    return student_questions


def test_the_questions_cover_many_topics_and_languages_in_every_part(runner):
    chats = runner.load(runner.QUESTIONS.read_text(encoding="utf-8"))
    assert sum(len(chat["turns"]) for chat in chats) >= 500
    assert all(chat["turns"] for chat in chats)
    assert {"en", "te-Latn", "te-Telu", "hi-Latn", "hi-Deva", "ta-Latn"} == {chat["language"] for chat in chats}
    parts = [chats[i::4] for i in range(4)]
    assert sum(map(len, parts)) == len(chats)
    for part in parts:
        assert len({chat["topic"] for chat in part}) >= 15


def test_the_chats_with_a_faulty_answer_can_be_asked_alone(runner):
    chats = runner.load(runner.QUESTIONS.read_text(encoding="utf-8"))
    again = [chat for chat in chats if chat["again"]]
    assert 20 <= len(again) <= 40 and len({chat["topic"] for chat in again}) >= 15
    assert runner.parse_args(["--again"]).again and not runner.parse_args([]).again


def test_the_chats_on_the_universitys_corrections_can_be_asked_alone(runner):
    owner = [chat for chat in runner.load(runner.QUESTIONS.read_text(encoding="utf-8")) if chat["owner"]]
    assert len(owner) >= 15 and len({chat["topic"] for chat in owner}) >= 6 and {"en", "te-Latn"} < {c["language"] for c in owner}
    assert runner.parse_args(["--owner"]).owner and not runner.parse_args(["--again"]).owner


def test_the_ranking_chats_cover_every_script_and_point_to_mixed_ranks(runner):
    ranking = [chat for chat in runner.load(runner.QUESTIONS.read_text(encoding="utf-8")) if chat["ranking"]]
    assert len(ranking) >= 10 and {"en", "te-Latn", "te-Telu", "hi-Latn", "hi-Deva"} <= {chat["language"] for chat in ranking}
    assert runner.parse_args(["--ranking"]).ranking and not runner.parse_args([]).ranking

    def mixed(answer):
        return "ranks_mixed" in runner.checks(answer, question="rank?", expected=None, language="en", number=False, cards=[],
                                              before=[], detected="en")
    assert mixed("SRU is 7th in India and in the 801–1000 band.")
    assert not mixed("- **Global ranking:** 801–1000 band worldwide.\n- **National category ranking:** 7th among state private universities.")


def test_no_question_holds_a_number_that_could_be_a_real_mobile(runner):
    from run_eval import PHONE_RE
    assert not PHONE_RE.search(runner.QUESTIONS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("answer,flag", [
    ("The gym is beside Block 3.", "gym_place"),
    ("The badminton court is beside the SRiX Block.", "sports_place"),
    ("", "empty"),
    ("The bus leaves at 7:30 AM.", "bus_time"),
    ("Cricket and football [10. Sports & Recreation Facilities | id: P1ab7].", "passage_heading"),
    ("The tuition is ₹1,70,000 a semester.", "fee_without_number"),
])
def test_wrong_answers_are_pointed_out(runner, answer, flag):
    found = runner.checks(answer, question="What is the fee?", expected=None, language="en", number=False, cards=[],
                          before=[], detected="en")
    assert flag in found


def test_the_correct_places_are_not_pointed_out(runner):
    found = runner.checks("The gym is beside **Block 1** and the badminton court is beside **Block 3**.",
                          question="Where is the gym?", expected="Block 1", language="en", number=False, cards=[], before=[],
                          detected="en")
    assert found == []


def test_vectors_survive_a_job_log_and_a_broken_one_is_left_out():
    from scripts.rebuild_handbook_index import read_vectors, vector_lines
    vector = [i / 4096 for i in range(3072)]
    lines = vector_lines("Gym beside Block 1", vector)
    assert max(map(len, lines)) < 4096
    log = "\n".join(f"2026-12-23T10:00:00.0000000Z {line}" for line in lines)
    (back,) = read_vectors(log).values()
    assert back == vector
    assert read_vectors("\n".join(log.splitlines()[:-1])) == {}
