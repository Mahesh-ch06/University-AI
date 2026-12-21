"""Operators can verify the widget configuration without printing arbitrary values."""
import logging

from app.main import _log_buddy_settings
from app.sru_agent import config


def test_runtime_reports_effective_buddy_settings(monkeypatch, caplog):
    monkeypatch.setattr(config, "AGENT_MODEL_TIERING", True)
    monkeypatch.setattr(config, "AGENT_MODEL", "gemini-3.6-flash")
    monkeypatch.setattr(config, "AGENT_LITE_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "strict")
    monkeypatch.setattr(config, "AGENT_LOCAL_CACHE", False)
    with caplog.at_level(logging.INFO, logger="app.main"):
        _log_buddy_settings()
    assert "gemini_route=direct-google" in caplog.text
    assert "tiering=True model=gemini-3.6-flash lite=gemini-3.5-flash-lite fee_policy=strict local_cache=False" in caplog.text


def test_runtime_hides_invalid_settings(monkeypatch, caplog):
    for field in ("AGENT_MODEL", "AGENT_LITE_MODEL", "FEE_CONTACT_POLICY", "GEMINI_API_KEY", "REDIS_URL"):
        monkeypatch.setattr(config, field, "private-value")
    with caplog.at_level(logging.INFO, logger="app.main"):
        _log_buddy_settings()
    assert "model=custom lite=custom fee_policy=strict (fallback)" in caplog.text
    assert "private-value" not in caplog.text
