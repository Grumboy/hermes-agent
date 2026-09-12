import json
from types import SimpleNamespace

from tools.delegate_tool_child_run import _native_child_identity


def _child(**overrides):
    values = {"_delegation_id": "deleg_runtime", "_subagent_id": "sa-0-runtime", "session_id": "child-runtime-session", "_parent_session_id": "parent-runtime-session"}
    values.update(overrides)
    return SimpleNamespace(**values)


def test_native_identity_comes_only_from_the_hermes_child_object():
    assert _native_child_identity(_child(), 0) == {"task_index": 0, "delegation_id": "deleg_runtime", "subagent_id": "sa-0-runtime", "child_session_id": "child-runtime-session", "parent_session_id": "parent-runtime-session"}


def test_native_identity_never_accepts_caller_payload_values():
    caller_payload = {"delegation_id": "deleg_spoof", "subagent_id": "sa-spoof", "child_session_id": "session-spoof", "parent_session_id": "parent-spoof"}
    assert _native_child_identity(_child(), 3) != {"task_index": 3, **caller_payload}


def test_native_identity_survives_async_result_persistence(tmp_path, monkeypatch):
    import tools.async_delegation as ad
    monkeypatch.setattr(ad, "_db_path", lambda: tmp_path / "state.db")
    identity = _native_child_identity(_child(), 0)
    handle = ad.dispatch_async_delegation(goal="bounded test", context=None, toolsets=None, role="leaf", model="m", session_key="parent-runtime-session", parent_session_id="parent-runtime-session", runner=lambda: {"status": "completed", "native_identity": identity})
    assert handle["status"] == "dispatched"
    for _ in range(100):
        with ad._connect() as conn:
            row = conn.execute("SELECT result_json FROM async_delegations WHERE delegation_id=?", (handle["delegation_id"],)).fetchone()
        if row and row[0]:
            break
    assert row and json.loads(row[0])["native_identity"] == identity
