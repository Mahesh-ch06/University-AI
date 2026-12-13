"""Write the fee engine's answers that the browser tests replay (frontend/e2e/fixtures/engine-btech-cse-92.json).

The browser tests mock the backend, but every rupee they check must come from the fee engine. This script records
`fees.calculate_fee` for B.Tech CSE at 92% (State Board) as a day scholar and with each hostel room, exactly as
POST /api/v1/agent/calculate returns them. tests/test_e2e_fee_fixture.py fails if the file and the engine disagree,
so after a fee change run:   python scripts/export_e2e_fee_fixture.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.sru_agent import fees  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "fixtures" / "engine-btech-cse-92.json"
HOSTELS = ("none", "non_ac_4", "non_ac_3", "ac_4", "ac_3", "ac_2")


def build() -> dict:
    return {
        "_about": "fees.calculate_fee('btech_cse', percent=92, board='state_board', hostel=...) - "
                  "regenerate with backend/scripts/export_e2e_fee_fixture.py",
        "request": {"program": "btech_cse", "percent": 92, "board": "state_board"},
        "by_hostel": {h: fees.calculate_fee("btech_cse", percent=92, board="state_board", hostel=h) for h in HOSTELS},
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
