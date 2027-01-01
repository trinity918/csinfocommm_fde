"""Gemini is the default primary provider; PRIMARY_PROVIDER still overrides it."""

import pytest

from backend.inference import configured


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g-test")
    monkeypatch.setenv("GEMINI_API_KEY", "m-test")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    return monkeypatch


def test_gemini_first_by_default(keys):
    keys.delenv("PRIMARY_PROVIDER", raising=False)
    assert [p.name for p in configured()] == ["gemini", "groq"]
    keys.setenv("PRIMARY_PROVIDER", "")
    assert [p.name for p in configured()] == ["gemini", "groq"]


def test_primary_is_configurable(keys):
    keys.setenv("PRIMARY_PROVIDER", "groq")
    assert [p.name for p in configured()] == ["groq", "gemini"]
    keys.setenv("PRIMARY_PROVIDER", "other")
    with pytest.raises(ValueError):
        configured()


def test_single_key_still_works(keys):
    keys.delenv("GEMINI_API_KEY")
    keys.delenv("PRIMARY_PROVIDER", raising=False)
    assert [p.name for p in configured()] == ["groq"]
