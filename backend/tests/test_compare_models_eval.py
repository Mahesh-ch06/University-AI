"""The model comparison (evals/compare_models.py): its questions are usable and its table is fair."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))
import compare_models as cm  # noqa: E402
from run_eval import reference_file  # noqa: E402


def test_questions_exist_once_and_name_a_handbook_file():
    items = cm.questions()
    assert len({i["id"] for i in items}) == len(items)
    assert set(cm.LIGHT_GOLDEN) <= {i["id"] for i in items}
    for item in items:
        if item["id"].startswith(("two-", "case-")):
            source = reference_file(item)
            assert source and item["expect"], item["id"]
            for pattern in (*item["expect"], *item.get("must_not", [])):
                re.compile(pattern)


def test_every_setting_goes_first_equally_often():
    names = list(cm.SETTINGS)
    assert sorted(cm.order(i, names)[0] for i in range(8)) == sorted(names * 2)


def test_only_questions_answered_with_every_setting_are_counted():
    row = dict(error=None, seconds=2.0, thinking=0, words=10)
    rows = [dict(row, id="a", setting="light", passed=True), dict(row, id="a", setting="standard", passed=False),
            dict(row, id="b", setting="light", passed=True),
            dict(row, id="c", setting="light", passed=True), dict(row, id="c", setting="standard", passed=True, error="busy")]
    lines = cm.table(rows, ["light", "standard"])
    assert lines[0].startswith("1 questions") and "1/1" in lines[1] and "0/1" in lines[2]
