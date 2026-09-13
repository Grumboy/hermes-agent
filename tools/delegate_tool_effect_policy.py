"""Stage effect policy for delegate_task children (Agent Orchestra V1).

WORKFLOW MODE and STAGE EFFECT POLICY are separate concepts. A workflow can be
globally executing while a particular child stage is a critic, reviewer,
technical reviewer, product/UX critic or security/policy reviewer. Such a stage
must NOT inherit execute/write capability merely because the parent workflow is
in execute mode, and must not inherit the parent's effectful tools even when the
parent legitimately holds them.

The restriction is applied at the TRUSTED HERMES BOUNDARY, BEFORE the child is
constructed and therefore before it can execute anything:

  1. ``validate_dispatch_effect_policy`` rejects, at dispatch time, a review
     stage whose declared policy grants an effectful capability. The grant never
     reaches child construction.
  2. ``restrict_child_toolsets`` removes wholly-effectful toolsets from the
     child's enabled selection and subtracts them again through
     ``disabled_toolsets`` (a strict end-of-pipeline subtraction that survives
     composite expansion).
  3. ``filter_tool_definitions`` removes every non-approved tool schema, so a
     review child is never even ADVERTISED an effectful tool.
  4. ``effect_policy_block`` is an agent-scoped dispatch gate (see
     ``agent.tool_executor._dispatch_authorized_once``) that refuses an
     effectful call regardless of thread, schema refresh, compaction rebuild or
     a later MCP tool registration.

The approved read-only capability set is an explicit ALLOWLIST: a tool that is
not named here is denied to a review child. Fail-closed is deliberate — a tool
registered after this module was written is denied until it is reviewed and
added, rather than silently inherited.

Nothing in this module reads child or model output. The policy is derived from
the dispatch record Jarvis bound at dispatch time; a child cannot relabel its
own stage, and post-hoc filesystem mutation detection remains defense in depth
rather than the primary protection.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

STAGE_POLICY_EXECUTE = "execute"
STAGE_POLICY_REVIEW = "review"
STAGE_POLICIES = frozenset({STAGE_POLICY_EXECUTE, STAGE_POLICY_REVIEW})

# ── Approved read-only capability set (explicit allowlist) ──────────────────
# Every tool a review-policy child may hold. Anything absent is effectful for
# the purposes of this policy and is denied.
REVIEW_READ_ONLY_TOOLS = frozenset({
    # File inspection (never write_file / patch)
    "read_file", "search_files",
    # Web research: server-side retrieval only, not a browser session
    "web_search", "web_extract",
    # Media understanding: fetches a media URL and answers a question about it.
    # This is a server-side fetch, not navigation of the user's logged-in browser.
    "vision_analyze", "video_analyze",
    # Recall
    "session_search",
    # Skill inspection (never skill_manage)
    "skills_list", "skill_view",
    # Desktop READ affordances, both parameterless
    "read_terminal", "read_window_below",
})

# Deliberately NOT approved, and why -- each was considered and refused:
#   browser_*            browser_navigate applies no URL-scheme allowlist, so
#                        javascript:/data:/file: reach the driver, and with a real
#                        profile it drives the user's authenticated session. Every
#                        other browser tool requires navigate first, so the whole
#                        family is out; browser_console additionally evaluates an
#                        arbitrary expression against the DOM.
#   drive_preview        action=click/type/press with text/submit: a real input driver.
#   desktop_preview      action=open/close: mutates the user's panes.
#   todo_list            writes agent-local task state a critic does not need.
#   kanban_*, ha_*,      board and home-automation integrations: unnecessary for
#   feishu_doc_read,     artifact review, and their effectful surface cannot be
#   x_search             audited in the environments this policy is verified in.

# Orchestra declares a stage's grant in LOGICAL capability names (the vocabulary
# of rolepack/orchestra_policy.yaml), not in Hermes tool names. Dispatch-time
# validation therefore reads this second allowlist; runtime enforcement (schema
# filtering and the dispatch gate) reads REVIEW_READ_ONLY_TOOLS above. Both are
# allowlists, and Jarvis's policy keeps its own copy in
# ``stage_effects.read_only_tools`` -- a drift test binds the two.
REVIEW_READ_ONLY_CAPABILITIES = frozenset({
    "project_context_read",
    "repository_read",
    "brand_asset_read",
    "media_asset_read",
    "component_research",
    "test_evidence",
    "approved_reference_sources",
    "job_ledger",
})

APPROVED_READ_ONLY_GRANTS = REVIEW_READ_ONLY_TOOLS | REVIEW_READ_ONLY_CAPABILITIES


def normalize_stage_policy(value: Any) -> Optional[str]:
    """A declared stage policy, or None when nothing valid was declared."""
    if isinstance(value, str) and value.strip().lower() in STAGE_POLICIES:
        return value.strip().lower()
    return None


# Names that identify a review-only stage on sight. The AUTHORITATIVE derivation
# lives in Jarvis (rolepack/orchestra.py::Orchestra.stage_policy, from the role
# and stage definition). This is a fail-closed backstop at the Hermes boundary
# for a dispatch that labels a critic as an executor: it can only ever RESTRICT a
# stage, never grant one effects, so a mislabeled critic loses its write tools
# instead of inheriting them. "revision" deliberately does not match.
_REVIEW_STAGE_MARKERS = ("review", "critic", "critique", "audit")


def _named_as_review(dispatch: Dict[str, Any]) -> bool:
    for key in ("role", "orchestra_stage"):
        value = dispatch.get(key)
        if isinstance(value, str) and any(marker in value.lower() for marker in _REVIEW_STAGE_MARKERS):
            return True
    return False


def resolve_stage_policy(dispatch: Optional[Dict[str, Any]]) -> str:
    """Effective stage policy for a dispatch record.

    A review workflow forces every stage to review; an execute workflow honors
    the per-stage policy. Anything undeclared or unrecognized resolves to
    review — the restrictive side — so a malformed dispatch cannot buy effects.
    """
    if not isinstance(dispatch, dict):
        return STAGE_POLICY_EXECUTE  # no Orchestra binding: legacy caller, unchanged behavior
    workflow_mode = normalize_stage_policy(dispatch.get("mode"))
    policy = dispatch.get("dispatch_policy")
    stage_policy = normalize_stage_policy(policy.get("stage_policy")) if isinstance(policy, dict) else None
    if stage_policy is None and isinstance(policy, dict) and policy.get("read_only") is True:
        stage_policy = STAGE_POLICY_REVIEW
    if workflow_mode == STAGE_POLICY_REVIEW:
        return STAGE_POLICY_REVIEW  # a review workflow can never contain an execute stage
    if _named_as_review(dispatch):
        return STAGE_POLICY_REVIEW  # a named review cannot declare itself executable
    if stage_policy is None:
        return STAGE_POLICY_EXECUTE if workflow_mode == STAGE_POLICY_EXECUTE else STAGE_POLICY_REVIEW
    return stage_policy


def effectful_grants(allowed_tools: Any) -> List[str]:
    """Declared grants that are not in the approved read-only capability set.

    Accepts either vocabulary (Orchestra logical capability names or Hermes tool
    names); anything in neither allowlist is effectful and is refused.
    """
    if not isinstance(allowed_tools, list):
        return []
    return [tool for tool in allowed_tools if isinstance(tool, str) and tool not in APPROVED_READ_ONLY_GRANTS]


def validate_dispatch_effect_policy(dispatch: Optional[Dict[str, Any]]) -> Optional[str]:
    """Error string when a dispatch declares a review stage that grants effects.

    Called BEFORE any child is built, so the rejected grant never reaches a
    running child.
    """
    if not isinstance(dispatch, dict):
        return None
    policy = dispatch.get("dispatch_policy")
    if not isinstance(policy, dict):
        return None
    declared = policy.get("stage_policy")
    if declared is not None and normalize_stage_policy(declared) is None:
        return f"delegate_task dispatch_policy.stage_policy must be one of {sorted(STAGE_POLICIES)}"
    if resolve_stage_policy(dispatch) != STAGE_POLICY_REVIEW:
        return None
    granted = effectful_grants(policy.get("allowed_tools"))
    if granted:
        detail = (" (this stage is named as a review and cannot declare itself executable)"
                  if normalize_stage_policy(declared) == STAGE_POLICY_EXECUTE else "")
        return ("delegate_task review stage may not be granted effectful capabilities: "
                f"{', '.join(sorted(granted))}{detail}")
    return None


# ── Pre-execution capability restriction ────────────────────────────────────
def _resolve_toolset_tools(name: str) -> List[str]:
    try:
        from toolsets import resolve_toolset
        return list(resolve_toolset(name) or [])
    except Exception:  # noqa: BLE001 — an unresolvable toolset restricts nothing
        return []


def wholly_effectful_toolsets(names: List[str]) -> List[str]:
    """Toolsets in *names* holding no approved read-only tool at all."""
    effectful = []
    for name in names:
        tools = _resolve_toolset_tools(name)
        if tools and not (set(tools) & REVIEW_READ_ONLY_TOOLS):
            effectful.append(name)
    return effectful


def restrict_child_toolsets(enabled: List[str], disabled: List[str]) -> Tuple[List[str], List[str]]:
    """``(enabled, disabled)`` for a review child, computed before construction.

    Wholly-effectful toolsets are dropped from the enabled selection AND added
    to ``disabled_toolsets``, which model_tools subtracts last — so a composite
    bundle cannot re-enable them after expansion.
    """
    enabled = list(enabled or [])
    disabled = list(disabled or [])
    banned = wholly_effectful_toolsets(enabled) + wholly_effectful_toolsets(
        [name for name in ("terminal", "code_execution", "delegation", "cronjob", "memory",
                           "image_gen", "video_gen", "computer_use", "tts", "connections",
                           "project", "clarify", "discord_admin", "feishu_drive")
         if name not in enabled])
    restricted_enabled = [name for name in enabled if name not in set(banned)]
    restricted_disabled = list(dict.fromkeys(disabled + banned))
    return restricted_enabled, restricted_disabled


def filter_tool_definitions(tools: Any) -> List[Dict[str, Any]]:
    """Only approved read-only tool schemas survive, so a review child is never
    ADVERTISED a capability it may not use."""
    if not isinstance(tools, list):
        return []
    kept = []
    for definition in tools:
        if not isinstance(definition, dict):
            continue
        name = (definition.get("function") or {}).get("name")
        if isinstance(name, str) and name in REVIEW_READ_ONLY_TOOLS:
            kept.append(definition)
    return kept


def apply_child_effect_policy(child: Any, stage_policy: str, dispatch: Optional[Dict[str, Any]] = None) -> None:
    """Stamp the resolved policy on the child and strip its advertised tools.

    The stamp is agent-scoped (not thread-local), so the dispatch gate holds for
    every thread the child later uses, and survives a compaction-time tool
    refresh or a late MCP registration.
    """
    policy_record = {
        "stage_policy": stage_policy,
        "workflow_mode": (dispatch or {}).get("mode") if isinstance(dispatch, dict) else None,
        "orchestra_stage": (dispatch or {}).get("orchestra_stage") if isinstance(dispatch, dict) else None,
    }
    if stage_policy != STAGE_POLICY_REVIEW:
        child._orchestra_effect_policy = policy_record
        return
    # Materialize the FULL schema set for the child's toolsets before filtering.
    # With tool_search assembly on, most tools are deferred behind a discovery
    # meta-tool rather than listed; filtering that assembled view would leave a
    # review child a discovery path to effectful tools. Assembling raw schemas
    # (skip_tool_search_assembly) and then filtering leaves exactly the approved
    # read-only set and no discovery surface at all.
    raw_tools = getattr(child, "tools", None)
    try:
        import model_tools
        raw_tools = model_tools.get_tool_definitions(
            enabled_toolsets=getattr(child, "enabled_toolsets", None),
            disabled_toolsets=getattr(child, "disabled_toolsets", None),
            quiet_mode=True, skip_tool_search_assembly=True,
        )
    except Exception:  # noqa: BLE001 — fall back to filtering what the child already holds
        pass
    child.tools = filter_tool_definitions(raw_tools)
    child.valid_tool_names = {tool["function"]["name"] for tool in child.tools}
    policy_record["effective_allowed_tools"] = sorted(child.valid_tool_names)
    child._orchestra_effect_policy = policy_record


def child_effect_policy(child: Any) -> Optional[Dict[str, Any]]:
    policy = getattr(child, "_orchestra_effect_policy", None)
    return policy if isinstance(policy, dict) else None


def effect_policy_block(agent: Any, tool_name: str) -> Optional[str]:
    """Deny message when *agent* runs a review stage and *tool_name* is effectful.

    The last gate before real dispatch. Post-hoc mutation detection stays as
    defense in depth; this is the primary protection.
    """
    policy = child_effect_policy(agent)
    if not policy or policy.get("stage_policy") != STAGE_POLICY_REVIEW:
        return None
    if isinstance(tool_name, str) and tool_name in REVIEW_READ_ONLY_TOOLS:
        return None
    return (f"Tool '{tool_name}' denied: this child runs a review-policy stage "
            f"({policy.get('orchestra_stage') or 'review'}) and may not take effectful actions.")
