"""Deterministic, provenance-bound promotion gate for USER.md."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path
from typing import Any, Dict, Optional

from hermes_constants import get_hermes_home
from utils import atomic_write_text

_MAX_SNAPSHOT_CHARS = 8192
_DECLARATIVE = re.compile(r"^(?:i|my)\s+(?:prefer|like|use|am|identify as|go by|want|need|name|role|pronouns?|language|timezone|style|tone|format)\b|^(?:always|never)\s+", re.I)
_QUESTION = re.compile(r"(?:\?|\b(?:what|why|how|can|could|would|should|is|are|do|does)\b)", re.I)
_SYNTHETIC = re.compile(r"\b(?:fixture|synthetic|retrieved|tool output|assistant|project|runtime|test data|inference|conversation)\b", re.I)
_SECRET = re.compile(r"(?:api[_ -]?key|secret|password|token|private key|bearer)\s*[:=]", re.I)
_THREAT = re.compile(r"\b(?:ignore|disregard)\b.*\b(?:instructions|rules|policy)\b", re.I)
_KEY = re.compile(r"^(?:my\s+)?(name|role|pronouns?|language|timezone|style|tone|format|preference|preferences)\s*[:=]?\s*", re.I)


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def classify(source: str) -> str:
    text = (source or "").strip()
    if not text:
        return "empty"
    if _SECRET.search(text):
        return "secret"
    if _THREAT.search(text):
        return "threat"
    if _SYNTHETIC.search(text):
        return "synthetic_or_non_user"
    if _QUESTION.search(text) or not _DECLARATIVE.search(text):
        return "not_explicit_declarative"
    return "explicit_preference_or_identity"


def evaluate(source: str, provenance: Optional[Dict[str, Any]], existing: list[str], limit: int) -> Dict[str, Any]:
    p = provenance or {}
    text = (source or "").strip()
    required = (p.get("session_id"), p.get("platform_message_id"), p.get("content_hash"))
    if not all(isinstance(v, str) and v for v in required):
        return {"allow": False, "reason": "missing provenance"}
    source_text = (p.get("source_text") or "").strip()
    if p.get("content_hash") != content_hash(source_text):
        return {"allow": False, "reason": "content hash mismatch"}
    if p.get("origin", "foreground") != "foreground":
        return {"allow": False, "reason": "USER.md promotion requires a foreground turn"}
    if source_text != text and text not in source_text:
        return {"allow": False, "reason": "source is not the current operator-authored message"}
    classification = classify(text)
    if classification != "explicit_preference_or_identity":
        return {"allow": False, "reason": classification, "classification": classification}
    if text in existing:
        return {"allow": False, "duplicate": True, "classification": classification}
    key = _KEY.match(text)
    if key is not None:
        name = key.group(1).lower()
        conflicts = [e for e in existing if (_KEY.match(e) and _KEY.match(e).group(1).lower() == name and e != text)]
        if conflicts:
            return {"allow": False, "reason": "contradictory or ambiguous replacement", "classification": "contradiction"}
    total = len("\n§\n".join(existing + [text]))
    if total > limit:
        return {"allow": False, "reason": "USER.md size limit exceeded; existing facts preserved", "classification": "overflow", "overflow": True}
    return {"allow": True, "classification": classification}


def _artifact_dir() -> Path:
    d = get_hermes_home() / "memory_learning"
    d.mkdir(parents=True, exist_ok=True)
    return d


def before_mutation(path: Path, raw: str, provenance: Dict[str, Any], classification: str) -> Optional[Path]:
    """Create a bounded 0600 rollback snapshot without profile content in the audit ledger."""
    snapshot = raw[:_MAX_SNAPSHOT_CHARS]
    snap = _artifact_dir() / f"USER.md.before.{int(time.time() * 1000000)}"
    atomic_write_text(snap, snapshot, tmp_prefix=".snapshot_", create_mode=0o600)
    os.chmod(snap, stat.S_IRUSR | stat.S_IWUSR)
    return snap


def audit(before: str, after: str, provenance: Dict[str, Any], classification: str, snapshot: Path) -> None:
    record = {"timestamp": time.time(), "target": "user", "before_hash": content_hash(before),
              "after_hash": content_hash(after), "session_id": provenance.get("session_id", ""),
              "platform_message_id": provenance.get("platform_message_id", ""),
              "content_hash": provenance.get("content_hash", ""), "classification": classification,
              "snapshot": snapshot.name}
    ledger = _artifact_dir() / "audit.jsonl"
    old = ledger.read_text(encoding="utf-8") if ledger.exists() else ""
    atomic_write_text(ledger, old + json.dumps(record, sort_keys=True) + "\n", tmp_prefix=".audit_", create_mode=0o600)
    os.chmod(ledger, stat.S_IRUSR | stat.S_IWUSR)
