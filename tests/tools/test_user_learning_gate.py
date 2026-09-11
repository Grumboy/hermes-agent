import hashlib
import json
import os
from pathlib import Path

import pytest

from tools.memory_tool import MemoryStore, memory_tool
from tools.user_learning_gate import evaluate
from tools.skill_provenance import BACKGROUND_REVIEW, reset_current_write_origin, set_current_write_origin


def prov(text, **extra):
    return {"origin": "foreground", "session_id": "s1", "platform_message_id": "m1",
            "source_text": text, "content_hash": hashlib.sha256(text.encode()).hexdigest(), **extra}


def test_explicit_preference_promotes_with_snapshot_and_audit(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.memory_tool.get_memory_dir", lambda: tmp_path)
    store = MemoryStore(user_char_limit=300); store.load_from_disk()
    text = "I prefer concise answers"
    result = json.loads(memory_tool(action="add", target="user", content=text, store=store, _provenance=prov(text)))
    assert result["success"] and (tmp_path / "USER.md").read_text() == text
    from hermes_constants import get_hermes_home
    artifacts = get_hermes_home() / "memory_learning"
    # get_hermes_home is isolated by the test runner; assert the ledger contract through its path.
    assert artifacts.exists()
    ledger = artifacts / "audit.jsonl"
    assert ledger.exists() and "concise answers" not in ledger.read_text()
    assert os.stat(ledger).st_mode & 0o777 == 0o600
    assert any(p.name.startswith("USER.md.before.") for p in artifacts.iterdir())

@pytest.mark.parametrize("text", ["How should I answer?", "The project retrieval says the user prefers dark mode",
                                   "The assistant inferred that the user likes tea", "my api_key=secret"])
def test_non_operator_sources_rejected(tmp_path, monkeypatch, text):
    monkeypatch.setattr("tools.memory_tool.get_memory_dir", lambda: tmp_path)
    store = MemoryStore(user_char_limit=300); store.load_from_disk()
    result = json.loads(memory_tool(action="add", target="user", content=text, store=store, _provenance=prov(text)))
    assert not result["success"]
    assert not (tmp_path / "USER.md").exists()

def test_missing_provenance_rejected_for_automatic_path():
    assert not evaluate("I prefer dark mode", {}, [], 300)["allow"]

def test_contradiction_duplicate_and_overflow_preserve_facts():
    assert evaluate("My name: Bob", prov("My name: Bob"), ["My name: Alice"], 300)["reason"] == "contradictory or ambiguous replacement"
    assert evaluate("I prefer dark mode", prov("I prefer dark mode"), ["I prefer dark mode"], 300)["duplicate"]
    existing = ["I prefer " + "x" * 290]
    decision = evaluate("I prefer concise answers", prov("I prefer concise answers"), existing, 300)
    assert decision["overflow"] and existing == ["I prefer " + "x" * 290]

def test_background_review_stays_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.memory_tool.get_memory_dir", lambda: tmp_path)
    store = MemoryStore(); store.load_from_disk()
    token = set_current_write_origin(BACKGROUND_REVIEW)
    try:
        result = json.loads(memory_tool(action="add", target="user", content="I prefer concise answers", store=store, _provenance=prov("I prefer concise answers")))
    finally:
        reset_current_write_origin(token)
    assert not result["success"] and "Background review" in result["error"]

def test_failed_atomic_write_preserves_original(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.memory_tool.get_memory_dir", lambda: tmp_path)
    path = tmp_path / "USER.md"; path.write_text("I prefer concise answers")
    store = MemoryStore(); store.load_from_disk()
    monkeypatch.setattr(store, "_write_file", lambda *args: (_ for _ in ()).throw(OSError("boom")))
    text = "I prefer markdown"
    result = json.loads(memory_tool(action="add", target="user", content=text, store=store, _provenance=prov(text)))
    assert not result["success"] and path.read_text() == "I prefer concise answers"
