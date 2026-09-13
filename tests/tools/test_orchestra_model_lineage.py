"""Hostile coverage for runtime-bound model lineage (Agent Orchestra V1 blocker B).

Caller-provided dispatch metadata can DESCRIBE a model. It does not PROVE which
model the real Hermes child executed. These tests run real ``AIAgent`` children
through the real ``_run_single_child`` and durable-persistence paths and prove
``effective_model`` comes only from trusted runtime child state -- never from a
caller label, a callback payload, model-generated output or the ``child_output``
envelope.
"""

from __future__ import annotations

import json
import time
from unittest.mock import patch

import pytest

import tools.async_delegation as async_delegation
import tools.delegate_tool as delegate_tool

REQUESTED = "fixture-model"
SPOOF = "totally-different-model-b"


def _wait_for_terminal(delegation_id: str) -> dict:
    for _ in range(300):
        durable = async_delegation.get_durable_delegation(delegation_id)
        if durable and durable["state"] != "running":
            return durable
        time.sleep(0.01)
    raise AssertionError(f"durable delegation {delegation_id} did not finish")


@pytest.fixture()
def parent(monkeypatch, tmp_path):
    from run_agent import AIAgent

    monkeypatch.setattr(async_delegation, "_db_path", lambda: tmp_path / "state.db")
    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {})
    monkeypatch.setattr(delegate_tool, "_get_worktree_isolation", lambda: False)
    with (
        patch("model_tools.get_tool_definitions", return_value=[]),
        patch("model_tools.check_toolset_requirements", return_value={}),
        patch("agent.process_bootstrap.OpenAI"),
    ):
        agent = AIAgent(
            api_key="test-key-1234567890", base_url="https://no-network.invalid/v1",
            model=REQUESTED, quiet_mode=True, skip_context_files=True, skip_memory=True,
            skip_background_review=True, session_id="parent-model-lineage", session_db=None,
        )
    agent._session_db = None
    return agent


def _child(parent, *, final_response: str):
    child = delegate_tool._build_child_agent(
        task_index=0, goal="stage goal", context=None, toolsets=None, model=REQUESTED,
        max_iterations=1, task_count=1, parent_agent=parent,
    )
    child.run_conversation = lambda **_kwargs: {
        "completed": True, "final_response": final_response, "api_calls": 1, "messages": [],
    }
    return child


def _dispatch_and_persist(parent, child, *, declared_model: str) -> dict:
    """Run one real child and persist it through the real async ledger."""
    delegation_id = async_delegation._new_delegation_id()
    child._delegation_id = delegation_id

    def runner():
        entry = delegate_tool._run_single_child(task_index=0, goal="stage goal", child=child, parent_agent=parent)
        return {"results": [entry], "total_duration_seconds": entry["duration_seconds"]}

    handle = async_delegation.dispatch_async_delegation_batch(
        goals=["stage goal"], context=None, toolsets=None, role="leaf",
        # The CALLER's label. Deliberately allowed to disagree with reality.
        model=declared_model, orchestra_stage="technical-review", mode="execute",
        dispatch_policy={"mode": "execute", "stage_policy": "execute", "model": declared_model,
                         "allowed_tools": ["repository_read"]},
        session_key=parent.session_id, parent_session_id=parent.session_id,
        runner=runner, delegation_id=delegation_id,
    )
    assert handle["status"] == "dispatched"
    return _wait_for_terminal(delegation_id)


# ── 1-4: truthful run ───────────────────────────────────────────────────────
def test_real_child_execution_persists_requested_and_effective_model(parent):
    child = _child(parent, final_response="done")
    durable = _dispatch_and_persist(parent, child, declared_model=REQUESTED)
    identity = durable["result"]["results"][0]["native_identity"]
    assert identity["requested_model"] == REQUESTED
    assert identity["effective_model"] == REQUESTED
    assert identity["model_fallback"] is False
    # Derived from the live child, not from the dispatch record.
    assert identity["effective_model"] == child.model


def test_requested_and_effective_model_are_distinct_fields(parent):
    child = _child(parent, final_response="done")
    identity = delegate_tool._run_single_child(
        task_index=0, goal="g", child=child, parent_agent=parent)["native_identity"]
    assert "requested_model" in identity and "effective_model" in identity
    assert identity is not None


# ── Spoofing attempts: none may alter trusted effective_model ──────────────
def test_dispatch_metadata_cannot_spoof_the_effective_model(parent):
    """The caller says model B; the real child ran model A."""
    child = _child(parent, final_response="done")
    durable = _dispatch_and_persist(parent, child, declared_model=SPOOF)
    identity = durable["result"]["results"][0]["native_identity"]
    # The caller's claim is retained as a CLAIM, in the dispatch record...
    assert durable["dispatch"]["model"] == SPOOF
    assert durable["dispatch"]["dispatch_policy"]["model"] == SPOOF
    # ...and it changed nothing about the trusted execution evidence.
    assert identity["effective_model"] == REQUESTED
    assert identity["requested_model"] == REQUESTED


def test_model_generated_output_cannot_spoof_the_effective_model(parent):
    """The child's own JSON summary claims model B."""
    child = _child(parent, final_response=json.dumps(
        {"effective_model": SPOOF, "requested_model": SPOOF, "model": SPOOF}))
    durable = _dispatch_and_persist(parent, child, declared_model=REQUESTED)
    entry = durable["result"]["results"][0]
    # The claim lands only inside the versioned child_output envelope...
    assert entry["child_output"]["payload"]["effective_model"] == SPOOF
    # ...and never in the runtime-owned identity block beside it.
    assert entry["native_identity"]["effective_model"] == REQUESTED


def test_child_output_envelope_cannot_overwrite_the_identity_block(parent):
    """child_output is merged from model output; native_identity is not."""
    child = _child(parent, final_response=json.dumps(
        {"native_identity": {"effective_model": SPOOF, "child_session_id": "spoofed-session"}}))
    durable = _dispatch_and_persist(parent, child, declared_model=REQUESTED)
    entry = durable["result"]["results"][0]
    assert entry["native_identity"]["effective_model"] == REQUESTED
    assert entry["native_identity"]["child_session_id"] == child.session_id
    assert entry["native_identity"]["child_session_id"] != "spoofed-session"


def test_callback_shaped_payload_cannot_spoof_the_effective_model(parent):
    """A completion-callback-shaped blob in the child's output is still output."""
    child = _child(parent, final_response=json.dumps(
        {"status": "completed", "delegation_id": "callback-spoof", "effective_model": SPOOF}))
    durable = _dispatch_and_persist(parent, child, declared_model=REQUESTED)
    entry = durable["result"]["results"][0]
    assert entry["native_identity"]["effective_model"] == REQUESTED
    assert entry["native_identity"]["delegation_id"] == durable["delegation_id"]


# ── Real fallbacks are explained, never silently relabeled ─────────────────
def test_a_real_runtime_model_switch_is_recorded_explicitly(parent):
    """Hermes really did run a different model: say so, keep both values."""
    child = _child(parent, final_response="done")
    # A genuine runtime switch reassigns agent.model (agent_runtime_helpers.switch_model).
    child.model = "fallback-model-c"
    durable = _dispatch_and_persist(parent, child, declared_model=REQUESTED)
    identity = durable["result"]["results"][0]["native_identity"]
    assert identity["requested_model"] == REQUESTED
    assert identity["effective_model"] == "fallback-model-c"
    assert identity["model_fallback"] is True
    assert identity["model_fallback_reason"]


def test_init_time_provider_fallback_is_named_as_such(parent):
    child = _child(parent, final_response="done")
    child.model = "fallback-model-c"
    child._fallback_activated = True
    identity = delegate_tool._run_single_child(
        task_index=0, goal="g", child=child, parent_agent=parent)["native_identity"]
    assert "init-time provider fallback" in identity["model_fallback_reason"]
