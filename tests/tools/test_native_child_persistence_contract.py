"""No-network persistence contract for native delegated-child lifecycle.

This deliberately exercises the real ``_build_child_agent`` and
``_run_single_child`` paths with real ``AIAgent`` parent/children.  Only the
model boundary (``run_conversation``) is replaced, so no provider/network
call is possible.
"""

from __future__ import annotations

import time
from unittest.mock import patch

import tools.async_delegation as async_delegation
import tools.delegate_tool as delegate_tool


def _wait_for_terminal(delegation_id: str) -> dict:
    for _ in range(200):
        durable = async_delegation.get_durable_delegation(delegation_id)
        if durable and durable["state"] != "running":
            return durable
        time.sleep(0.01)
    raise AssertionError(f"durable delegation {delegation_id} did not finish")


def _real_parent():
    """Construct a production AIAgent without tool loading or a network client."""
    from run_agent import AIAgent

    with (
        patch("model_tools.get_tool_definitions", return_value=[]),
        patch("model_tools.check_toolset_requirements", return_value={}),
        patch("agent.process_bootstrap.OpenAI"),
    ):
        parent = AIAgent(
            api_key="test-key-1234567890",
            base_url="https://no-network.invalid/v1",
            model="fixture-model",
            quiet_mode=True,
            skip_context_files=True,
            skip_memory=True,
            skip_background_review=True,
            session_id="parent-orchestra-session",
            session_db=None,
        )
    parent._session_db = None
    return parent


def _dispatch_native_stage(parent, *, stage: str, summary: str) -> dict:
    """Build, stamp, run, and durably dispatch one real Hermes child."""
    from run_agent import AIAgent

    child = delegate_tool._build_child_agent(
        task_index=0,
        goal=f"{stage}: {summary}",
        context="native persistence contract",
        toolsets=None,
        model="fixture-model",
        max_iterations=1,
        task_count=1,
        parent_agent=parent,
    )
    assert isinstance(child, AIAgent)
    delegation_id = async_delegation._new_delegation_id()
    child._delegation_id = delegation_id

    # This is the LLM boundary. _ChildRun still creates its worker, seeds the
    # child, records its native identity, emits completion, and cleans up.
    child.run_conversation = lambda **_kwargs: {
        "completed": True,
        "final_response": summary,
        "api_calls": 1,
        "messages": [],
    }

    def runner():
        entry = delegate_tool._run_single_child(
            task_index=0, goal=f"{stage}: {summary}", child=child, parent_agent=parent,
        )
        return {"results": [entry], "total_duration_seconds": entry["duration_seconds"]}

    handle = async_delegation.dispatch_async_delegation_batch(
        goals=[stage],
        context="native persistence contract",
        toolsets=None,
        role="leaf",
        model="fixture-model",
        orchestra_stage=stage,
        mode="execute",
        dispatch_policy={"mode": "execute", "allowed_tools": ["repository_read"], "review_only": False},
        session_key=parent.session_id,
        parent_session_id=parent.session_id,
        runner=runner,
        delegation_id=delegation_id,
    )
    assert handle == {"status": "dispatched", "delegation_id": delegation_id}
    return _wait_for_terminal(delegation_id)


def test_creator_critic_revision_and_fresh_critic_native_results_are_durable(tmp_path, monkeypatch):
    """Each orchestra stage has a real fresh child and durable native lineage."""
    monkeypatch.setattr(async_delegation, "_db_path", lambda: tmp_path / "state.db")
    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {})
    monkeypatch.setattr(delegate_tool, "_get_worktree_isolation", lambda: False)
    parent = _real_parent()
    from run_agent import AIAgent

    assert isinstance(parent, AIAgent)

    creator = _dispatch_native_stage(parent, stage="creator", summary="artifact version one")
    critic = _dispatch_native_stage(parent, stage="critic", summary="FAIL: revise artifact")
    revision = _dispatch_native_stage(parent, stage="revision", summary="artifact version two")
    fresh_critic = _dispatch_native_stage(parent, stage="fresh-critic", summary="PASS")

    stages = (creator, critic, revision, fresh_critic)
    entries = [stage["result"]["results"][0] for stage in stages]
    identities = [entry["native_identity"] for entry in entries]

    assert [stage["dispatch"]["orchestra_stage"] for stage in stages] == [
        "creator", "critic", "revision", "fresh-critic",
    ]
    assert all(stage["dispatch"]["mode"] == "execute" for stage in stages)
    assert all(stage["dispatch"]["dispatch_policy"] == {"mode": "execute", "allowed_tools": ["repository_read"], "review_only": False} for stage in stages)
    assert [entry["child_output"]["payload"]["summary"] for entry in entries] == [
        "artifact version one", "FAIL: revise artifact", "artifact version two", "PASS",
    ]
    assert all(entry["child_output"]["schema_version"] == "hermes.delegate_task.child_output/v1" for entry in entries)
    assert all(entry["child_output"]["status"] == "completed" for entry in entries)
    assert all(identity["parent_session_id"] == parent.session_id for identity in identities)
    assert len({identity["child_session_id"] for identity in identities}) == 4
    assert len({identity["subagent_id"] for identity in identities}) == 4
    assert [identity["delegation_id"] for identity in identities] == [stage["delegation_id"] for stage in stages]
