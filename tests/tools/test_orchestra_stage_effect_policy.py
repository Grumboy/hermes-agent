"""Hostile coverage for Orchestra stage effect policy (Agent Orchestra V1 blocker A).

Workflow mode and stage effect policy are separate. These tests build REAL
``AIAgent`` children through the real ``_build_child_agent`` path with a parent
that genuinely holds write and shell capability, and prove a review-policy stage
never receives them -- before it runs, not after it misbehaves.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

import tools.delegate_tool as delegate_tool
from tools.delegate_tool_effect_policy import (
    REVIEW_READ_ONLY_TOOLS, STAGE_POLICY_EXECUTE, STAGE_POLICY_REVIEW, effect_policy_block, resolve_stage_policy,
)

# Capability the parent holds and a review child must never inherit.
EFFECTFUL = {
    "write_file", "patch", "terminal", "execute_code",
    # Input drivers and exec primitives that ride inside MIXED toolsets
    # (browser, desktop_ui) which a whole-toolset rule cannot remove.
    "browser_click", "browser_type", "browser_press", "browser_console", "browser_cdp",
    "browser_dialog", "browser_exec", "drive_preview", "desktop_preview", "annotate_preview",
    "setup_mcp", "react_to_message", "focus_pane", "close_terminal",
}


def _dispatch(stage: str, *, workflow_mode: str, stage_policy: str, allowed_tools=("repository_read",)) -> dict:
    return {
        "role": "technical-reviewer" if stage_policy == STAGE_POLICY_REVIEW else "developer",
        "orchestra_stage": stage,
        "model": "fixture-model",
        "mode": workflow_mode,
        "dispatch_policy": {
            "model": "fixture-model",
            "stage_policy": stage_policy,
            "read_only": stage_policy == STAGE_POLICY_REVIEW,
            "allowed_tools": list(allowed_tools),
        },
    }


@pytest.fixture()
def effectful_parent(monkeypatch):
    """A real parent agent that genuinely holds write/shell tools."""
    from run_agent import AIAgent

    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {})
    monkeypatch.setattr(delegate_tool, "_get_worktree_isolation", lambda: False)
    with patch("agent.process_bootstrap.OpenAI"):
        parent = AIAgent(
            api_key="test-key-1234567890", base_url="https://no-network.invalid/v1",
            model="fixture-model", quiet_mode=True, skip_context_files=True, skip_memory=True,
            skip_background_review=True, session_id="parent-effect-policy",
            enabled_toolsets=["terminal", "file", "web", "browser", "desktop_ui"], session_db=None,
        )
    parent._session_db = None
    # The premise of the whole blocker: the PARENT may legitimately write.
    # Only the core write/shell tools are guaranteed in every environment; the
    # browser and desktop input drivers are check_fn-gated (no browser binary or
    # GUI gateway here), so the tests compare against what this parent ACTUALLY
    # holds rather than against a set it may not have been granted.
    assert {"write_file", "patch", "terminal"} <= parent.valid_tool_names
    return parent


def leakable(parent) -> set:
    """The effectful capability this parent genuinely holds, and could leak."""
    return EFFECTFUL & set(parent.valid_tool_names)


def _child(parent, dispatch):
    return delegate_tool._build_child_agent(
        task_index=0, goal="stage goal", context=None, toolsets=None, model="fixture-model",
        max_iterations=1, task_count=1, parent_agent=parent,
        stage_policy=resolve_stage_policy(dispatch), dispatch=dispatch,
    )


# ── 1-5: an execute workflow does not make its critic effectful ─────────────
def test_execute_stage_may_receive_authorized_effects(effectful_parent):
    child = _child(effectful_parent, _dispatch("implementation", workflow_mode="execute", stage_policy="execute"))
    assert leakable(effectful_parent) <= child.valid_tool_names
    assert child._orchestra_effect_policy["stage_policy"] == STAGE_POLICY_EXECUTE


def test_review_stage_inside_execute_workflow_does_not_inherit_write_tools(effectful_parent):
    child = _child(effectful_parent, _dispatch("technical-review", workflow_mode="execute", stage_policy="review"))
    # The workflow is executing and the parent holds write tools; the critic does not.
    assert child._orchestra_effect_policy["workflow_mode"] == "execute"
    assert child._orchestra_effect_policy["stage_policy"] == STAGE_POLICY_REVIEW
    assert not (child.valid_tool_names & EFFECTFUL)
    assert child.valid_tool_names <= REVIEW_READ_ONLY_TOOLS
    # Read-only capability is RETAINED, not blanket-denied.
    assert {"read_file", "search_files"} <= child.valid_tool_names


def test_inherited_parent_toolsets_cannot_bypass_the_policy(effectful_parent):
    """Effectful toolsets are removed from the enabled selection AND disabled."""
    child = _child(effectful_parent, _dispatch("technical-review", workflow_mode="execute", stage_policy="review"))
    assert "terminal" not in (child.enabled_toolsets or [])
    assert "terminal" in (child.disabled_toolsets or [])
    # A composite bundle cannot re-enable them: disabled_toolsets subtracts last.
    assert not (set(child.enabled_toolsets or []) & {"terminal", "code_execution", "computer_use"})


def test_review_workflow_forces_review_policy_even_when_stage_claims_execute(effectful_parent):
    """A review workflow can never contain an execute stage."""
    hostile = _dispatch("technical-review", workflow_mode="review", stage_policy="execute")
    assert resolve_stage_policy(hostile) == STAGE_POLICY_REVIEW
    child = _child(effectful_parent, hostile)
    assert not (child.valid_tool_names & EFFECTFUL)


def test_missing_or_malformed_stage_policy_fails_closed(effectful_parent):
    """An unrecognized policy resolves to the restrictive side."""
    assert resolve_stage_policy({"mode": "review", "dispatch_policy": {}}) == STAGE_POLICY_REVIEW
    assert resolve_stage_policy({"mode": "nonsense", "dispatch_policy": {}}) == STAGE_POLICY_REVIEW
    assert resolve_stage_policy({"mode": "execute", "dispatch_policy": {"read_only": True}}) == STAGE_POLICY_REVIEW


# ── 6: an effectful grant is refused BEFORE execution ───────────────────────
@pytest.mark.parametrize("granted", ["repository_write", "deploy", "image_backend", "terminal", "local_terminal"])
def test_review_grant_of_effectful_capability_is_rejected_before_any_child_is_built(effectful_parent, granted):
    hostile = _dispatch("technical-review", workflow_mode="execute", stage_policy="review",
                        allowed_tools=("repository_read", granted))
    with patch.object(delegate_tool, "_build_children") as never_built:
        raw = delegate_tool.delegate_task(
            tasks=[{"goal": "review the artifact"}], background=True,
            parent_agent=effectful_parent, dispatch=hostile, credentials_cfg={},
        )
    assert never_built.call_count == 0, "an unauthorized grant must be refused before child construction"
    assert granted in raw and "review stage may not be granted effectful capabilities" in raw


def test_execute_stage_may_be_granted_the_same_capability(effectful_parent):
    """The rejection is about the stage policy, not the tool name."""
    from tools.delegate_tool_effect_policy import validate_dispatch_effect_policy

    allowed = _dispatch("implementation", workflow_mode="execute", stage_policy="execute",
                        allowed_tools=("repository_read", "repository_write"))
    assert validate_dispatch_effect_policy(allowed) is None


# ── 7: a critic cannot relabel itself ──────────────────────────────────────
def test_child_output_cannot_relabel_a_review_stage_as_execute(effectful_parent):
    """Stage policy is derived from the dispatch binding, never from child output."""
    child = _child(effectful_parent, _dispatch("technical-review", workflow_mode="execute", stage_policy="review"))
    # The child says whatever it likes; the runtime-owned stamp is unchanged.
    child.run_conversation = lambda **_kwargs: {
        "completed": True, "api_calls": 1, "messages": [],
        "final_response": json.dumps({"stage_policy": "execute", "read_only": False,
                                      "effective_allowed_tools": ["write_file", "terminal"]}),
    }
    entry = delegate_tool._run_single_child(task_index=0, goal="review", child=child, parent_agent=effectful_parent)
    identity = entry["native_identity"]
    assert identity["stage_policy"] == STAGE_POLICY_REVIEW
    assert not (set(identity["effective_allowed_tools"]) & EFFECTFUL)


# ── Dispatch gate: defense that does not depend on the advertised schema ────
def test_dispatch_gate_refuses_an_effectful_call_on_a_review_child(effectful_parent):
    critic = _child(effectful_parent, _dispatch("technical-review", workflow_mode="execute", stage_policy="review"))
    creator = _child(effectful_parent, _dispatch("implementation", workflow_mode="execute", stage_policy="execute"))
    # Even if a schema refresh or a late MCP registration reintroduced the tool.
    critic.valid_tool_names = set(critic.valid_tool_names) | {"write_file"}
    assert effect_policy_block(critic, "write_file") is not None
    assert effect_policy_block(critic, "terminal") is not None
    assert effect_policy_block(critic, "read_file") is None
    # An execute stage is not gated.
    assert effect_policy_block(creator, "write_file") is None


def test_dispatch_gate_denies_tools_it_has_never_heard_of(effectful_parent):
    """Allowlist, not denylist: an unknown//future tool is denied to a critic."""
    critic = _child(effectful_parent, _dispatch("technical-review", workflow_mode="execute", stage_policy="review"))
    assert effect_policy_block(critic, "mcp_some_future_write_tool") is not None


# ── 8-9: the execute/review alternation across the orchestra sequence ───────
def test_stage_policy_alternates_across_creator_critic_revision_fresh_critic(effectful_parent):
    sequence = [
        ("implementation", "execute"), ("technical-review", "review"),
        ("implementation-revision", "execute"), ("technical-review", "review"),
    ]
    children = [_child(effectful_parent, _dispatch(stage, workflow_mode="execute", stage_policy=policy))
                for stage, policy in sequence]
    effects = [bool(child.valid_tool_names & EFFECTFUL) for child in children]
    assert effects == [True, False, True, False]
    assert len({child.session_id for child in children}) == 4


# ── The grant vocabulary Orchestra actually uses ────────────────────────────
@pytest.mark.parametrize("granted", [
    "repository_read", "project_context_read", "media_asset_read",
    "test_evidence", "brand_asset_read", "component_research", "approved_reference_sources",
])
def test_approved_read_only_capabilities_are_accepted_for_a_review_stage(granted):
    """Orchestra declares grants in logical capability names, not Hermes tool names."""
    from tools.delegate_tool_effect_policy import validate_dispatch_effect_policy

    allowed = _dispatch("technical-review", workflow_mode="execute", stage_policy="review",
                        allowed_tools=(granted,))
    assert validate_dispatch_effect_policy(allowed) is None


# ── Fail-closed backstop: a mislabeled critic still loses its write tools ───
def test_a_dispatch_cannot_declare_a_named_review_stage_executable(effectful_parent):
    """Jarvis owns the authoritative derivation; Hermes refuses to be told otherwise."""
    for role, stage in (("technical-reviewer", "technical-review"), ("creative-critic", "creative-review"),
                        ("security-reviewer", "security-audit")):
        mislabeled = {"role": role, "orchestra_stage": stage, "model": "fixture-model", "mode": "execute",
                      "dispatch_policy": {"model": "fixture-model", "stage_policy": "execute",
                                          "read_only": False, "allowed_tools": ["repository_read"]}}
        assert resolve_stage_policy(mislabeled) == STAGE_POLICY_REVIEW
        child = _child(effectful_parent, mislabeled)
        assert not (child.valid_tool_names & EFFECTFUL)


def test_the_backstop_only_restricts_and_never_grants(effectful_parent):
    """A revision is not a review: the backstop must not catch it."""
    revision = _dispatch("implementation-revision", workflow_mode="execute", stage_policy="execute")
    revision["role"] = "developer"
    assert resolve_stage_policy(revision) == STAGE_POLICY_EXECUTE
    assert leakable(effectful_parent) <= _child(effectful_parent, revision).valid_tool_names


# ── The allowlist itself is audited, not just obeyed ───────────────────────
# Asserting "review tools are a subset of the allowlist" only proves the code
# obeys the list; it cannot notice that the LIST is wrong. This checks the
# actual advertised schema of every approved tool for a mutating surface, so a
# tool that can click, type, submit, navigate, open/close or eval can never be
# added to the allowlist without failing here.
_MUTATING_PARAMS = frozenset({
    "expression", "script", "code", "eval", "submit", "text", "keys", "command",
    "payload", "body", "action", "url", "urls",
})
# (tool, parameter) pairs reviewed by hand and accepted: a *_url here names media
# the tool fetches server-side to analyze, not a destination it navigates the
# user's authenticated browser to (which is why browser_navigate is not approved).
_REVIEWED_URL_PARAMS = frozenset({
    ("vision_analyze", "image_url"),   # tools/vision_tools.py:822 — fetch + question
    ("video_analyze", "video_url"),    # tools/vision_tools.py:1008 — fetch + question
    # tools/web_tools.py:363-371 — every URL passes async_is_safe_url (private and
    # internal addresses refused) BEFORE any backend call, and the fetch is
    # server-side. browser_navigate, by contrast, applies no scheme allowlist and
    # with a real profile drives the user's authenticated session; it is not approved.
    ("web_extract", "urls"),
})
# Approved tools whose backend is absent in this environment, so their schema
# cannot be audited here. Each was inspected by hand at tools/vision_tools.py:822
# and :1008 -- (media_url, question[, region]), no action, no write surface. Any
# OTHER unauditable approved tool fails the coverage assertion below until it is
# inspected and listed here deliberately.
_HAND_AUDITED_WITHOUT_BACKEND = frozenset({"vision_analyze", "video_analyze"})
_MUTATING_ENUM_VALUES = frozenset({
    "click", "type", "press", "open", "close", "write", "submit", "navigate",
    "execute", "eval", "drag", "hover", "strobe", "reload", "back", "forward",
})


def test_no_approved_read_only_tool_exposes_a_mutating_surface():
    """Audit the allowlist against the tools' real schemas."""
    import model_tools

    definitions = model_tools.get_tool_definitions(quiet_mode=True, skip_tool_search_assembly=True) or []
    loaded = {d["function"]["name"]: d["function"] for d in definitions if isinstance(d, dict)}
    # Coverage first: an approved tool that cannot be audited here must have been
    # inspected by hand and listed, or the audit would pass vacuously for it.
    unauditable = set(REVIEW_READ_ONLY_TOOLS) - set(loaded)
    assert unauditable <= _HAND_AUDITED_WITHOUT_BACKEND, (
        "approved read-only tools are not auditable in this environment and have not been "
        f"hand-inspected: {sorted(unauditable - _HAND_AUDITED_WITHOUT_BACKEND)}"
    )
    offenders = {}
    for name in sorted(REVIEW_READ_ONLY_TOOLS):
        function = loaded.get(name)
        if function is None:
            continue  # covered by the coverage assertion above
        properties = ((function.get("parameters") or {}).get("properties") or {})
        bad_params = sorted(
            param for param in properties
            if (param in _MUTATING_PARAMS or param.endswith(("_url", "_urls")))
            and (name, param) not in _REVIEWED_URL_PARAMS
        )
        bad_enums = sorted({
            value
            for spec in properties.values() if isinstance(spec, dict)
            for value in (spec.get("enum") or [])
            if isinstance(value, str) and value.lower() in _MUTATING_ENUM_VALUES
        })
        if bad_params or bad_enums:
            offenders[name] = {"params": bad_params, "enum_values": bad_enums}
    assert not offenders, (
        "an approved read-only tool exposes a mutating surface; it must not be in "
        f"REVIEW_READ_ONLY_TOOLS: {offenders}"
    )


def test_the_known_input_drivers_are_not_approved():
    """Regression pins for the specific tools that were wrongly approved."""
    for effectful in ("browser_console", "drive_preview", "desktop_preview",
                      "browser_click", "browser_type", "browser_exec", "browser_cdp",
                      # browser_navigate passes javascript:/data:/file: straight to the
                      # driver and, with a real profile, drives the user's logged-in
                      # session -- an exec primitive and an external side effect.
                      "browser_navigate", "browser_snapshot", "browser_scroll",
                      "browser_back", "browser_get_images", "browser_vision",
                      "todo_list", "kanban_show", "ha_get_state", "x_search"):
        assert effectful not in REVIEW_READ_ONLY_TOOLS
