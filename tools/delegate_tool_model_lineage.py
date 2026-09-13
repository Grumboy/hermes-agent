"""Runtime-bound model lineage for delegate_task children (Agent Orchestra V1).

``requested_model`` and ``effective_model`` are distinct and are NOT the same
kind of claim:

  requested_model  what the runtime was asked to build the child with. Recorded
                   by the runtime at construction, from the resolved credential
                   route -- not copied from a caller label.

  effective_model  the model/configuration the REAL Hermes child actually holds,
                   read from the live child agent at result time so a mid-run
                   provider/model switch or an init-time fallback is captured
                   rather than hidden.

``effective_model`` is derived ONLY from trusted runtime child state. It is
never derived from caller labels, dispatch metadata, callback payloads,
model-generated output, or the ``child_output`` envelope: those are all
downstream of the model and could be authored by it. The durable async record
persists this trusted value inside ``native_identity``, which
``_push_completion_event`` strips out of the child payload before the child's
own JSON summary is merged in -- so model output cannot overwrite it.

When Hermes really does fall back, the difference is recorded explicitly
(``model_fallback`` plus a reason) instead of silently rewriting
``requested_model`` to match. Jarvis consumes the pair and fails closed on an
unauthorized mismatch.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def _text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def stamp_child_model_lineage(child: Any, *, requested_model: Optional[str]) -> None:
    """Record, on the real child, what the runtime was asked to build.

    Called at construction with the model the credential resolution selected,
    before the child has run anything and before any model output exists.
    """
    # No fallback to the child's own model: defaulting the REQUEST to whatever ran
    # would make requested == effective by construction and hide the very
    # difference this module exists to expose. An unknown request stays None and
    # Jarvis fails the stage closed.
    child._orchestra_requested_model = _text(requested_model)
    child._orchestra_requested_provider = _text(getattr(child, "provider", None))


def child_model_lineage(child: Any) -> Dict[str, Any]:
    """Trusted model lineage read from the live child runtime.

    Read at result time, never at dispatch time: an init-time fallback
    (``_fallback_activated``) or a mid-run ``switch_model`` both reassign
    ``agent.model``, and the evidence must show what actually executed.
    """
    requested = _text(getattr(child, "_orchestra_requested_model", None))
    effective = _text(getattr(child, "model", None))
    effective_provider = _text(getattr(child, "provider", None))
    lineage: Dict[str, Any] = {
        "requested_model": requested,
        "effective_model": effective,
        "effective_provider": effective_provider,
        "model_fallback": bool(requested and effective and requested != effective),
    }
    if lineage["model_fallback"]:
        lineage["model_fallback_reason"] = (
            "runtime activated an init-time provider fallback"
            if getattr(child, "_fallback_activated", False)
            else "runtime switched the child's model during execution"
        )
    return lineage
