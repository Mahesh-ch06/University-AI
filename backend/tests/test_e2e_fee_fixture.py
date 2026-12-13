"""The fee answers replayed by the browser tests (frontend/e2e) are the engine's own, never hand-written."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_e2e_fee_fixture.py"


def _exporter():
    spec = importlib.util.spec_from_file_location("export_e2e_fee_fixture", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_browser_fixture_matches_the_fee_engine():
    mod = _exporter()
    on_disk = json.loads(mod.OUT.read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(mod.build(), ensure_ascii=False)), \
        "run: python scripts/export_e2e_fee_fixture.py"


def test_audited_regression_amounts():
    by = json.loads(_exporter().OUT.read_text(encoding="utf-8"))["by_hostel"]
    assert by["none"]["scholarship_percent"] == 30 and by["none"]["first_year_total_payable"] == "₹2,63,000"
    # fee card of 12 Dec 2026: ₹2,63,000 + Non-AC 4-sharing ₹1,20,000 + one-time hostel charges ₹15,000
    # (registration ₹5,000, Non-AC electricity deposit ₹5,000, refundable caution deposit ₹5,000)
    assert by["non_ac_4"]["first_year_total_payable"] == "₹3,98,000"
    # AC rooms carry the ₹10,000 AC electricity deposit: ₹2,63,000 + ₹1,60,000 + ₹20,000
    assert by["ac_2"]["first_year_total_payable"] == "₹4,43,000"
