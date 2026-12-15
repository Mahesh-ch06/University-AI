"""Fee stages (docs/99, 14 Dec 2026): the fee is shown as three cards made from ONE calculator snapshot.

Stage 1 `fee_tuition` (tuition per semester), stage 2 `fee_schedule` (Semester 1 + Semester 2 + first-year total),
stage 3 `fee_summary` (the complete breakdown). Every stage carries the same data, so a test that reads the
student's fee (rows, scholarship, totals) accepts any of the three.
"""

FEE_STAGE_CARDS = ("fee_tuition", "fee_schedule", "fee_summary")


def is_card(card_type: str | None, kind: str) -> bool:
    """`kind="fee_summary"` matches any fee stage card; other kinds match exactly."""
    return card_type in FEE_STAGE_CARDS if kind == "fee_summary" else card_type == kind


def fee_card(done: dict) -> dict | None:
    """The fee stage card of a reply (or None)."""
    return next((c for c in done.get("cards") or [] if c.get("type") in FEE_STAGE_CARDS), None)
